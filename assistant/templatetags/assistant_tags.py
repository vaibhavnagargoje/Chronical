from django import template
from django.urls import reverse

from ..suggestions import suggestions_for_page
from ..views import assistant_enabled

register = template.Library()


@register.inclusion_tag('assistant/_drawer.html', takes_context=True)
def ask_indiandistricts(context, chapter=None, app='', district=None, state=None):
    """
    The Ask IndianDistricts launcher and panel.

      {% ask_indiandistricts chapter=chapter app='statistic' %}   chapter page
      {% ask_indiandistricts district=district %}                  district introduction page
      {% ask_indiandistricts state=state %}                        state page
      {% ask_indiandistricts %}                                    home page
    """
    request = context.get('request')
    if request is None or not assistant_enabled(request):
        return {'enabled': False}
    if chapter is not None:
        if chapter.district is None:
            return {'enabled': False}
        district = chapter.district
    if district is not None:
        state = district.state

    if chapter is not None:
        welcome = f'Ask me about {chapter.name} in {district.name}, or switch to All to ask about any district.'
    elif district is not None:
        welcome = f'Ask me about {district.name}, or switch to All to ask about any district.'
    else:
        welcome = 'Ask me about the culture and statistics of any district on IndianDistricts.'

    return {
        'enabled': True,
        'csrf_token': context.get('csrf_token'),
        'chat_url': reverse('assistant:chat'),
        'state': state,
        'district': district,
        'chapter': chapter,
        'app': app if chapter is not None else ('home' if district is not None else ''),
        'welcome': welcome,
        'suggestions': suggestions_for_page(chapter, app, district, state),
    }
