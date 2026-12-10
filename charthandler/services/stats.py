"""
Correct, tidy queries over a ChartTemplate's data table (used by Ask IndianDistricts).

Unlike chart_data_api, which sums every column when a filter is left on "All",
this never adds up percentages, shares or rates:

- rows are scoped to the template's state, the district and any fixed_filters
- filters are named ({column: value}), not positional
- for a breakdown column the caller left open (e.g. Taluka):
    * if it has a "Total" row, only the Total rows are used
    * otherwise additive measures are summed over it, and non-additive measures
      (percentages, shares, rates, averages) are not combined at all: the result
      says which breakdown value to ask for instead
- a value repeated on every row of the same x (e.g. an annual total stored on
  each monthly row) counts once
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field

from charthandler.models import ChartTemplate
from charthandler.views import _get_model_class

TOTAL_VALUES = ('total', 'all')
# Whole words only: "per" must not match "upper", "ratio" must not match "administration"
NON_ADDITIVE = re.compile(
    r'%|(?<![a-z])(?:shares?|percent(?:age)?s?|pct|rates?|ratios?|averages?|avg|mean|per|'
    r'density|index|indices|literacy|proportions?|growth)(?![a-z])', re.I
)
MAX_OPTIONS = 40


class ChartQueryError(Exception):
    pass


@dataclass
class Series:
    label: str
    district: str
    points: list            # [(x, value)]
    additive: bool = True


@dataclass
class ChartResult:
    template: ChartTemplate
    unit: str
    x_label: str
    series: list = field(default_factory=list)
    breakdowns: dict = field(default_factory=dict)   # label -> options
    notes: list = field(default_factory=list)


def get_template(slug, state=None):
    templates = ChartTemplate.objects.filter(slug=slug)
    if state is not None:
        templates = templates.filter(state=state)
    return templates.first()


def column_label(column):
    return re.sub(r'_+', ' ', column or '').strip().title()


def series_labels(template):
    configs = template.dataset_config or []
    labels = {}
    for i, column in enumerate(template.y_columns or []):
        config = configs[i] if i < len(configs) else {}
        labels[column] = config.get('label') or column_label(column)
    return labels


def axis_title(template, axis):
    title = (((template.chart_options or {}).get('scales') or {}).get(axis) or {}).get('title') or {}
    text = title.get('text') if isinstance(title, dict) else None
    return ' '.join(str(text).split()) if text else ''


def breakdown_columns(template):
    return [c for c in (template.filter1_column, template.filter2_column) if c and c != template.x_column]


def is_additive(template, column):
    options = template.chart_options or {}
    if options.get('is_percentage_format') or template.chart_type == 'percentStackedBar':
        return False
    if NON_ADDITIVE.search(column) or NON_ADDITIVE.search(series_labels(template).get(column, '')):
        return False
    return not NON_ADDITIVE.search(axis_title(template, 'y'))


def resolve_filters(template, filters):
    """Map {breakdown label or column: value} onto breakdown columns. Unknown names raise."""
    by_name = {}
    for column in breakdown_columns(template) + [template.x_column]:
        by_name[column.lower()] = column
        by_name[column_label(column).lower()] = column
    resolved = {}
    for name, value in (filters or {}).items():
        column = by_name.get(str(name).strip().lower().replace('_', ' ')) or by_name.get(str(name).strip().lower())
        if column is None:
            names = ', '.join(column_label(c) for c in breakdown_columns(template)) or 'none'
            raise ChartQueryError(f"Unknown breakdown '{name}'. This chart's breakdowns: {names}.")
        resolved[column] = str(value).strip()
    return resolved


def query_chart(template, districts, filters=None, x_from=None, x_to=None):
    """Tidy yearly (or x-axis) values of every series for each district."""
    model = _get_model_class(template.data_source_table)
    if model is None:
        raise ChartQueryError('The data for this chart is not available.')
    filters = resolve_filters(template, filters)
    x = template.x_column
    y_columns = list(template.y_columns or [])
    labels = series_labels(template)
    result = ChartResult(template=template, unit=axis_title(template, 'y'), x_label=axis_title(template, 'x') or column_label(x))

    base = model.objects.filter(state_id=template.state_id)
    fixed = (template.chart_options or {}).get('fixed_filters') or {}
    if fixed:
        base = base.filter(**fixed)

    for district in districts:
        rows = base.filter(**{f'{template.main_filter_column}__iexact': district}) if template.main_filter_column else base
        for column, value in filters.items():
            rows = rows.filter(**{f'{column}__iexact': value})
        if x == 'year' and x_from is not None:
            rows = rows.filter(year__gte=x_from)
        if x == 'year' and x_to is not None:
            rows = rows.filter(year__lte=x_to)

        summed_over = []
        for column in breakdown_columns(template):
            if column in filters:
                continue
            options = [v for v in rows.values_list(column, flat=True).distinct().order_by(column) if v not in (None, '')]
            label = column_label(column)
            if label not in result.breakdowns:
                result.breakdowns[label] = [str(v) for v in options[:MAX_OPTIONS]]
            total = next((v for v in options if str(v).strip().lower() in TOTAL_VALUES), None)
            if total is not None:
                rows = rows.filter(**{column: total})
                _note(result, f'{label}: values are the "{total}" rows.')
            elif len(options) > 1:
                summed_over.append(label)

        grouped = defaultdict(lambda: defaultdict(list))
        for row in rows.values(x, *y_columns):
            for column in y_columns:
                if row[column] is not None:
                    grouped[row[x]][column].append(row[column])

        for column in y_columns:
            additive = is_additive(template, column)
            points, blocked = [], False
            for x_value in sorted(grouped, key=_sort_key):
                values = grouped[x_value][column]
                if not values:
                    continue
                if len(values) == 1 or (not summed_over and len(set(values)) == 1):
                    points.append((x_value, values[0]))
                elif additive:
                    points.append((x_value, sum(values)))
                else:
                    blocked = True
            if blocked:
                _note(result, f"'{labels[column]}' is a percentage/rate per {' and '.join(summed_over) or 'row'}; "
                              f"it cannot be added up. Ask again with a specific value for: {', '.join(summed_over)}.")
                points = []
            result.series.append(Series(label=labels[column], district=district, points=points, additive=additive))

        if summed_over and any(s.additive and s.points for s in result.series):
            _note(result, f"Additive values are totals over all {' and '.join(summed_over)} values.")
    return result


def rank_districts(template, district_names, column=None, x_value=None, filters=None, descending=True):
    """One value per district for one series at one x (default: the latest x with data)."""
    labels = series_labels(template)
    column = column or (template.y_columns or [None])[0]
    result = query_chart(template, district_names, filters)
    by_district = {s.district: dict(s.points) for s in result.series if s.label == labels.get(column)}
    if x_value is None:
        common = [set(points) for points in by_district.values() if points]
        candidates = set.union(*common) if common else set()
        x_value = max(candidates, key=_sort_key) if candidates else None
    ranking = [(district, points.get(x_value)) for district, points in by_district.items() if points.get(x_value) is not None]
    ranking.sort(key=lambda item: item[1], reverse=descending)
    return x_value, labels.get(column, column), ranking, result


def _note(result, text):
    if text not in result.notes:
        result.notes.append(text)


def _sort_key(value):
    return (0, value) if isinstance(value, (int, float)) else (1, str(value))
