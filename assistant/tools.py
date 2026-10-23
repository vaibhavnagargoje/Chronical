"""
Read-only tools the model may call. Every district is re-checked against the
Scope here, and every result is registered as a citable source (S#).
"""
import logging

from charthandler.services import stats
from home.models import District
from knowledge.retrieval import search
from statistic.models import DynamicChartBlock

from .llm import ToolSpec
from .scope import ALL

logger = logging.getLogger(__name__)

MAX_POINTS = 70

_FILTERS_SCHEMA = {
    'type': 'array',
    'description': "Optional breakdown values, e.g. [{\"breakdown\": \"Taluka\", \"value\": \"Aheri\"}]. "
                   'Omit to get district totals.',
    'items': {
        'type': 'object',
        'properties': {'breakdown': {'type': 'string'}, 'value': {'type': 'string'}},
        'required': ['breakdown', 'value'],
    },
}

TOOL_SPECS = [
    ToolSpec(
        name='search_content',
        description='Search IndianDistricts culture and statistics content (passages, chart descriptions, '
                    'district profiles, glossary). Returns citable sources.',
        schema={
            'type': 'object',
            'properties': {
                'query': {'type': 'string', 'description': 'A clear standalone search query.'},
                'districts': {'type': 'array', 'items': {'type': 'string'},
                              'description': 'District names to search. Omit to use the current scope.'},
                'kinds': {'type': 'array', 'items': {'type': 'string', 'enum': ['narrative', 'chart', 'profile', 'glossary']},
                          'description': 'Only these kinds of content.'},
            },
            'required': ['query'],
        },
    ),
    ToolSpec(
        name='get_chart_data',
        description='Exact yearly values of a chart (by its chart_id) for one or more districts.',
        schema={
            'type': 'object',
            'properties': {
                'chart_id': {'type': 'string', 'description': 'The chart_id shown on a chart source.'},
                'districts': {'type': 'array', 'items': {'type': 'string'}},
                'filters': _FILTERS_SCHEMA,
                'year_from': {'type': 'integer'},
                'year_to': {'type': 'integer'},
            },
            'required': ['chart_id', 'districts'],
        },
    ),
    ToolSpec(
        name='rank_districts',
        description='Rank all districts of the state by one series of a chart for one year '
                    '(default: the latest year). Only available in All mode.',
        schema={
            'type': 'object',
            'properties': {
                'chart_id': {'type': 'string'},
                'series': {'type': 'string', 'description': 'Series name, e.g. "Irrigated Area". Default: the first.'},
                'year': {'type': 'integer'},
                'filters': _FILTERS_SCHEMA,
                'order': {'type': 'string', 'enum': ['highest_first', 'lowest_first']},
                'limit': {'type': 'integer'},
            },
            'required': ['chart_id'],
        },
    ),
]

STATUS_TEXT = {
    'search_content': 'Searching…',
    'get_chart_data': 'Reading chart data…',
    'rank_districts': 'Comparing districts…',
}


class ToolRunner:
    def __init__(self, scope, registry):
        self.scope = scope
        self.registry = registry
        self.log = []   # [{name, args, summary}] for the Message record

    def run(self, name, args):
        handler = getattr(self, f'tool_{name}', None)
        try:
            result = handler(**args) if handler else {'error': f'Unknown tool {name}.'}
        except stats.ChartQueryError as exc:
            result = {'error': str(exc)}
        except TypeError as exc:
            result = {'error': f'Bad arguments: {exc}'}
        except Exception as exc:  # a tool failure must not end the conversation
            logger.exception('Tool %s failed', name)
            result = {'error': f'The tool failed: {exc}'}
        self.log.append({'name': name, 'args': args, 'error': result.get('error', '')})
        return result

    # Tools ---------------------------------------------------------------------

    def tool_search_content(self, query, districts=None, kinds=None, k=6):
        district_slugs = self._district_slugs(districts)
        hits = search(
            query,
            state=self.scope.search_state,
            districts=district_slugs,
            kinds=[k_ for k_ in (kinds or []) if k_ in ('narrative', 'chart', 'profile', 'glossary')] or None,
            k=max(1, min(int(k or 6), 8)),
            boost_chapter=(self.scope.app, self.scope.chapter) if self.scope.chapter else None,
        )
        sources = [self.registry.add_hit(hit) for hit in hits]
        if not sources:
            return {'results': [], 'note': 'Nothing found.'}
        return {'results': [
            {'id': s.id, 'kind': s.kind, 'district': s.district, 'where': ' > '.join(s.breadcrumb),
             'chart_id': s.chart_slug or None, 'text': s.text[:1200]}
            for s in sources
        ]}

    def tool_get_chart_data(self, chart_id, districts, filters=None, year_from=None, year_to=None):
        # District mode: only the page's state's charts; All mode: any state's
        template = stats.get_template(chart_id, self.scope.state if self.scope.search_state else None)
        if template is None:
            return {'error': f"No chart with chart_id '{chart_id}'."}
        allowed = self.scope.allow(districts or ([self.scope.district.name] if self.scope.district else []))
        if not allowed:
            if not districts:
                return {'error': 'Name the district(s) to get this chart for.'}
            return {'error': f'None of these districts are in scope ({self.scope.label()}).'}
        result = stats.query_chart(template, [d.name for d in allowed], _filters(filters), year_from, year_to)
        source = self.registry.add(
            ('chart-data', template.slug, tuple(d.pk for d in allowed), repr(filters), year_from, year_to),
            kind='chart data',
            title=template.title,
            breadcrumb=[template.get_chapter_type_display(), template.title],
            district=', '.join(d.name for d in allowed),
            url=_chart_url(template, allowed[0]),
            chart_slug=template.slug,
        )
        return {
            'id': source.id,
            'chart': template.title,
            'unit': result.unit,
            'x_axis': result.x_label,
            'source_of_data': template.description,
            'series': [
                {'district': s.district, 'series': s.label, 'values': [[x, _round(v)] for x, v in s.points[-MAX_POINTS:]]}
                for s in result.series
            ],
            'breakdowns_available': result.breakdowns,
            'notes': result.notes,
        }

    def tool_rank_districts(self, chart_id, series=None, year=None, filters=None, order='highest_first', limit=10):
        if self.scope.mode != ALL:
            return {'error': 'Ranking all districts is only available in "All" mode. '
                             'Tell the user to switch the search to "All".'}
        template = stats.get_template(chart_id)
        if template is None:
            return {'error': f"No chart with chart_id '{chart_id}'."}
        labels = stats.series_labels(template)
        column = next((c for c, label in labels.items() if series and label.lower() == str(series).lower()), None)
        names = list(District.objects.filter(state=template.state).values_list('name', flat=True))
        x_value, label, ranking, result = stats.rank_districts(
            template, names, column=column, x_value=year, filters=_filters(filters),
            descending=order != 'lowest_first',
        )
        limit = max(1, min(int(limit or 10), 36))
        source = self.registry.add(
            ('ranking', template.slug, label, x_value, repr(filters), order),
            kind='chart data',
            title=f'{template.title} — all districts',
            breadcrumb=[template.get_chapter_type_display(), template.title],
            district='All districts',
            chart_slug=template.slug,
        )
        return {
            'id': source.id,
            'chart': template.title,
            'series': label,
            'unit': result.unit,
            'year': x_value,
            'ranking': [{'district': d, 'value': _round(v)} for d, v in ranking[:limit]],
            'districts_with_data': len(ranking),
            'notes': result.notes,
        }

    # Helpers -------------------------------------------------------------------

    def _district_slugs(self, names):
        if names:
            allowed = self.scope.allow(names)
            if allowed:
                return [d.slug for d in allowed]
        districts = self.scope.districts
        return [d.slug for d in districts] if districts else None


def _filters(filters):
    if isinstance(filters, dict):
        return filters
    return {f.get('breakdown'): f.get('value') for f in (filters or []) if isinstance(f, dict) and f.get('breakdown')}


def _chart_url(template, district):
    block = (
        DynamicChartBlock.objects.filter(chart_template=template, chapter__district=district)
        .select_related('chapter__district__state').first()
    )
    return f'{block.chapter.get_absolute_url()}#chart-{template.slug}' if block else ''


def _round(value):
    if value is None:
        return None
    if isinstance(value, float):
        return round(value, 2) if abs(value) < 1000 else round(value)
    return value
