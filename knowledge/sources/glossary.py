from django.db.models import Q

from sidepanal.models import SidePanelTerm

from .base import GLOSSARY, Document, Section, SourceAdapter, register


@register
class GlossarySource(SourceAdapter):
    """
    A side-panel glossary term. Its default definition applies everywhere; each
    active chapter-specific override becomes its own section scoped to that chapter.
    """

    source_type = 'glossary.term'

    def iter_keys(self, state=None, district=None):
        terms = SidePanelTerm.objects.all()
        if district is not None:
            # A district-limited build only covers terms overridden in that district
            terms = terms.filter(
                Q(contextual_definitions__cultural_chapter__district=district)
                | Q(contextual_definitions__statistical_chapter__district=district)
            ).distinct()
        for pk in terms.order_by('pk').values_list('pk', flat=True):
            yield self.key_for(pk)

    def build(self, key):
        pk = int(key.rpartition(':')[2])
        term = SidePanelTerm.objects.filter(pk=pk).first()
        if term is None:
            return None
        doc = Document(
            source_type=self.source_type,
            source_key=key,
            title=term.term,
            url='',
            app='glossary',
            chapter_name='Glossary',
        )
        definition = ' '.join((term.default_definition or '').split())
        if definition:
            doc.sections.append(Section(kind=GLOSSARY, text=f'{term.term}: {definition}', path=[term.term]))

        overrides = term.contextual_definitions.filter(is_active=True).exclude(override_definition='').select_related(
            'cultural_chapter__district__state', 'statistical_chapter__district__state'
        )
        for override in overrides.order_by('pk'):
            chapter = override.cultural_chapter or override.statistical_chapter
            if chapter is None or chapter.district is None:
                continue
            district = chapter.district
            text = ' '.join(override.override_definition.split())
            doc.sections.append(Section(
                kind=GLOSSARY,
                text=f'{term.term} (in {chapter.name}, {district.name}): {text}',
                path=[term.term],
                state=district.state.slug,
                district=district.slug,
                district_name=district.name,
                app='culture' if override.cultural_chapter_id else 'statistic',
                chapter=chapter.slug,
                chapter_name=chapter.name,
                url=chapter.get_absolute_url(),
            ))
        return doc

