"""Starter questions for the drawer: built from a chapter's own headings and charts, or general ones on other pages."""
import re

SKIP_HEADINGS = {'graphs', 'sources', 'references', 'introduction', 'bibliography'}


def suggestions_for_page(chapter=None, app='', district=None, state=None):
    if chapter is not None:
        return suggestions_for(chapter, app)
    if district is not None:
        name = district.name
        return [
            f'What is {name} known for?',
            f'What are the main festivals of {name}?',
            f'Which crops are mainly grown in {name}?',
            f'Tell me about the history of {name}',
            f'What are the traditional foods of {name}?',
        ]
    where = f' in {state.name}' if state else ''
    return [
        'Which district has the highest irrigated area?',
        'What is Hurda and where is it celebrated?',
        f'Which districts{where} are known for sugarcane farming?',
        f'What are some famous forts{where}?',
        f'Which districts{where} have the most police stations?',
    ]


def suggestions_for(chapter, app, limit=5):
    district = chapter.district.name
    questions = []
    headings, charts = [], []
    for block in sorted(chapter.content_blocks.all(), key=lambda b: (b.order, b.pk)):
        name = type(block)._meta.model_name
        if name == 'headingblockone':
            text = ' '.join(block.text.split())
            if text and text.lower() not in SKIP_HEADINGS and len(text) < 70:
                headings.append(text)
        elif name == 'dynamicchartblock':
            charts.append(re.sub(r'^[A-Z]\.\s*', '', block.get_chart_title()))

    if app == 'statistic':
        questions.append(f'What does the {chapter.name} data say about {district}?')
        questions += [f'How has {title.lower()} changed over the years?' for title in charts[:2]]
        questions += [f'Tell me about {h.lower()} in {district}' for h in headings[:1]]
        questions.append(f'Compare {chapter.name.lower()} in {district} with another district')
    else:
        questions.append(f'What is special about {chapter.name.lower()} in {district}?')
        questions += [f'Tell me about {h}' for h in headings[:3]]
        questions.append(f'Which other districts have similar {chapter.name.lower()}?')
    seen, unique = set(), []
    for q in questions:
        if q.lower() not in seen:
            seen.add(q.lower())
            unique.append(q)
    return unique[:limit]
