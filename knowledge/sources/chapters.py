from charthandler.models import ChartTemplate
from culture.models import CulturalChapter
from statistic.models import StatisticalChapter

from .base import Document, SourceAdapter, register
from .blocks import BlockWalker, block_type, ordered_blocks


class ChapterSource(SourceAdapter):
    """A culture or statistic chapter: its narrative sections (and chart cards)."""

    model = None
    app = ''

    def iter_keys(self, state=None, district=None):
        chapters = self.model.objects.filter(district__isnull=False)
        if state is not None:
            chapters = chapters.filter(district__state=state)
        if district is not None:
            chapters = chapters.filter(district=district)
        for pk in chapters.order_by('pk').values_list('pk', flat=True):
            yield self.key_for(pk)

    def build(self, key):
        pk = int(key.rpartition(':')[2])
        chapter = (
            self.model.objects.select_related('district__state')
            .filter(pk=pk, district__isnull=False)
            .first()
        )
        if chapter is None:
            return None
        district = chapter.district
        doc = Document(
            source_type=self.source_type,
            source_key=key,
            title=f'{chapter.name} – {district.name}',
            url=chapter.get_absolute_url(),
            app=self.app,
            state_id=district.state_id,
            state=district.state.slug,
            state_name=district.state.name,
            district_id=district.pk,
            district=district.slug,
            district_name=district.name,
            chapter=chapter.slug,
            chapter_name=chapter.name,
        )
        blocks, references = ordered_blocks(chapter)
        _attach_chart_templates(blocks)
        doc.sections = BlockWalker(doc, chapter).walk(blocks)
        doc.stats['references'] += len(references)
        return doc


@register
class CulturalChapterSource(ChapterSource):
    source_type = 'culture.chapter'
    model = CulturalChapter
    app = 'culture'


@register
class StatisticalChapterSource(ChapterSource):
    source_type = 'statistic.chapter'
    model = StatisticalChapter
    app = 'statistic'


def _attach_chart_templates(blocks):
    """Load the chart templates of all dynamic chart blocks in one query."""
    charts = [b for b in blocks if block_type(b) == 'dynamicchartblock']
    if not charts:
        return
    templates = ChartTemplate.objects.in_bulk({b.chart_template_id for b in charts})
    for block in charts:
        block.chart_template = templates[block.chart_template_id]
