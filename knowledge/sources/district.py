from home.models import District

from .base import PROFILE, Document, Section, SourceAdapter, register
from ..text.html import html_to_text


@register
class DistrictProfileSource(SourceAdapter):
    """A district's introduction and quick facts (the district landing page)."""

    source_type = 'district.profile'

    def iter_keys(self, state=None, district=None):
        districts = District.objects.all()
        if state is not None:
            districts = districts.filter(state=state)
        if district is not None:
            districts = districts.filter(pk=district.pk)
        for pk in districts.order_by('pk').values_list('pk', flat=True):
            yield self.key_for(pk)

    def build(self, key):
        pk = int(key.rpartition(':')[2])
        district = District.objects.select_related('state').filter(pk=pk).first()
        if district is None:
            return None
        doc = Document(
            source_type=self.source_type,
            source_key=key,
            title=f'{district.name} district',
            url=district.get_absolute_url(),
            app='home',
            state_id=district.state_id,
            state=district.state.slug,
            state_name=district.state.name,
            district_id=district.pk,
            district=district.slug,
            district_name=district.name,
            chapter_name='District profile',
        )
        introduction = html_to_text(district.introduction or '')
        if introduction:
            doc.sections.append(Section(kind=PROFILE, text=introduction, path=['Introduction']))
        facts = [
            f'- {fact.title}: {fact.content}'
            for fact in district.quick_facts.order_by('pk') if fact.title and fact.content
        ]
        if facts:
            doc.sections.append(Section(kind=PROFILE, text='\n'.join(facts), path=['Quick facts']))
        return doc
