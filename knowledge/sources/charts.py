"""
Chart cards: one searchable description per DynamicChartBlock on a district's page.

A card says what the chart shows, its series, unit, axis range and breakdowns, so
"which chart shows ...?" questions find it. It holds no aggregated numbers: exact
values are queried live from the chart tables (round 2 adds a trend summary).
"""
import re

from django.db.models import Count, Max, Min

from charthandler.views import _get_model_class

from .base import CHART, Section

MAX_LISTED_OPTIONS = 12


def build_chart_card(doc, chapter, block, path, context=''):
    template = block.chart_template
    title = block.get_chart_title()

    model = _get_model_class(template.data_source_table)
    if model is None:
        doc.stats['chart_card:no_model'] += 1
        doc.stats[f'chart_card:no_model:{template.slug} ({template.data_source_table})'] += 1
        return None

    rows = model.objects.filter(state_id=template.state_id)
    if template.main_filter_column:
        rows = rows.filter(**{f'{template.main_filter_column}__iexact': doc.district_name})
    options = template.chart_options or {}
    if options.get('fixed_filters'):
        rows = rows.filter(**options['fixed_filters'])

    x = template.x_column
    summary = rows.aggregate(n=Count('pk'), lo=Min(x), hi=Max(x))
    if not summary['n']:
        doc.stats['chart_card:no_data'] += 1
        doc.stats[f'chart_card:no_data:{template.slug}'] += 1
        return None

    lines = [f'Chart: {title}']
    description = context or template.additional_info
    if description:
        lines.append(f'What it shows: {description}')
    if context and template.additional_info:
        lines.append(f'Note: {template.additional_info}')
    lines.append('Series: ' + '; '.join(_series_labels(template)))

    y_title = _axis_title(options, 'y')
    if y_title:
        lines.append(f'Measured as: {y_title}')
    if options.get('is_percentage_format') or template.chart_type == 'percentStackedBar':
        lines.append('Values are percentages.')

    x_title = _axis_title(options, 'x') or _label(x)
    if x == 'year':
        coverage = f"{summary['lo']} to {summary['hi']}" if summary['lo'] != summary['hi'] else f"{summary['lo']}"
        lines.append(f'{x_title}: {coverage}')
    else:
        lines.append(f'{x_title}: {_list_options(rows, x)}')

    breakdowns = [
        f'{_label(column)} ({_list_options(rows, column)})'
        for column in (template.filter1_column, template.filter2_column) if column
    ]
    if breakdowns:
        lines.append('Breakdowns: ' + '; '.join(breakdowns))
    lines.append(f'Chart type: {template.get_chart_type_display().lower()}')
    if template.description:
        lines.append(f'Source: {template.description}')

    return Section(
        kind=CHART,
        text='\n'.join(lines),
        path=list(path),
        anchor=f'chart-{template.slug}',
        title=title,
        split=False,
        extra={
            'chart_slug': template.slug,
            'x_column': x,
            'x_from': summary['lo'] if x == 'year' else None,
            'x_to': summary['hi'] if x == 'year' else None,
        },
    )


def _series_labels(template):
    configs = template.dataset_config or []
    labels = []
    for i, column in enumerate(template.y_columns or []):
        config = configs[i] if i < len(configs) else {}
        labels.append(config.get('label') or _label(column))
    return labels


def _axis_title(options, axis):
    title = ((options.get('scales') or {}).get(axis) or {}).get('title') or {}
    text = title.get('text') if isinstance(title, dict) else None
    return ' '.join(str(text).split()) if text else ''


def _list_options(rows, column):
    values = [v for v in rows.values_list(column, flat=True).distinct().order_by(column) if v not in (None, '')]
    shown = ', '.join(str(v) for v in values[:MAX_LISTED_OPTIONS])
    if len(values) > MAX_LISTED_OPTIONS:
        shown += f', … (+{len(values) - MAX_LISTED_OPTIONS} more)'
    return shown


def _label(column):
    return re.sub(r'_+', ' ', column or '').strip().title()
