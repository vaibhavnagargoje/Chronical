"""
Numbered sources for one answer. Everything the model may cite gets an id
(S1, S2, ...): retrieved passages and chart cards, and chart data from tools.
"""
from dataclasses import asdict, dataclass, field

MAX_SOURCE_CHARS = 1500


@dataclass
class Source:
    id: str
    kind: str
    title: str
    breadcrumb: list = field(default_factory=list)
    district: str = ''
    url: str = ''
    chart_slug: str = ''
    text: str = ''

    def public(self):
        """What the browser gets: no source text, except a definition's own words (shown when expanded)."""
        data = asdict(self)
        text = data.pop('text')
        if self.kind == 'glossary':
            # Stored as 'Term: definition' or 'Term (in Chapter, District): definition'
            data['snippet'] = text.split(': ', 1)[-1][:500]
        return data

    def prompt_block(self):
        place = f', {self.district}' if self.district else ''
        lines = [f'[{self.id}] ({self.kind}{place}) {" > ".join(self.breadcrumb) or self.title}']
        if self.chart_slug:
            lines.append(f'chart_id: {self.chart_slug}')
        lines.append(self.text[:MAX_SOURCE_CHARS])
        return '\n'.join(lines)


class SourceRegistry:
    def __init__(self):
        self.sources = {}
        self._by_key = {}

    def add(self, key, **fields):
        if key in self._by_key:
            return self._by_key[key]
        source = Source(id=f'S{len(self.sources) + 1}', **fields)
        self.sources[source.id] = source
        self._by_key[key] = source
        return source

    def add_hit(self, hit):
        p = hit.payload
        return self.add(
            ('chunk', hit.id),
            kind=p.get('kind', ''),
            title=p.get('title', ''),
            breadcrumb=p.get('breadcrumb') or [],
            district=p.get('district_name') or '',
            url=p.get('url') or '',
            chart_slug=p.get('chart_slug') or '',
            text=p.get('text', ''),
        )

    def get(self, source_id):
        return self.sources.get(source_id)
