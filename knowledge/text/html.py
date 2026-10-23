"""
HTML → plain text for paragraphs written in TinyMCE or imported from Google Docs.

Google-Docs exports wrap every run of text in <span class="cN">, so inline tags are
joined without breaks, block tags become paragraphs, list items become '- ' lines
and tables become markdown tables.
"""
import re

from bs4 import BeautifulSoup, Comment, NavigableString

_BLOCK_TAGS = {
    'p', 'div', 'section', 'article', 'blockquote', 'pre', 'ul', 'ol',
    'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'figure', 'figcaption',
}
_DROP_TAGS = {'script', 'style', 'noscript', 'iframe', 'img', 'svg'}
_SPACES = re.compile(r'[ \t ​  ]+')


def html_to_text(html):
    if not html:
        return ''
    soup = BeautifulSoup(html, 'html.parser')
    parts = []
    _walk(soup, parts)
    return _normalize(''.join(parts))


def inline_text(node):
    """Text of an element on one line (used for table cells and captions)."""
    return ' '.join(node.get_text(' ').split())


def _walk(node, out):
    for child in node.children:
        if isinstance(child, Comment):
            continue
        if isinstance(child, NavigableString):
            # Source-formatting newlines inside inline text are just spaces
            out.append(re.sub(r'\s+', ' ', str(child)))
            continue
        name = child.name
        if name in _DROP_TAGS:
            continue
        if name == 'br':
            out.append('\n')
        elif name == 'table':
            out.append('\n\n' + table_to_markdown(child) + '\n\n')
        elif name == 'li':
            # An item may wrap its text in <p>s or hold a nested list: keep it on consecutive lines
            inner = []
            _walk(child, inner)
            item = re.sub(r'\n{2,}', '\n', _normalize(''.join(inner)))
            out.append('\n- ' + item.replace('\n', '\n  '))
        elif name in _BLOCK_TAGS:
            out.append('\n\n')
            _walk(child, out)
            out.append('\n\n')
        else:
            _walk(child, out)


def table_to_markdown(table):
    rows = []
    for tr in table.find_all('tr'):
        if tr.find_parent('table') is not table:
            continue  # rows of a nested table are flattened into their cell
        cells = [inline_text(cell).replace('|', '/') for cell in tr.find_all(['td', 'th'], recursive=False)]
        if any(cells):
            rows.append(cells)
    if not rows:
        return ''
    width = max(len(row) for row in rows)
    if width == 1:
        return '\n'.join(row[0] for row in rows)
    rows = [row + [''] * (width - len(row)) for row in rows]
    lines = ['| ' + ' | '.join(rows[0]) + ' |', '|' + ' --- |' * width]
    lines += ['| ' + ' | '.join(row) + ' |' for row in rows[1:]]
    return '\n'.join(lines)


def _normalize(text):
    lines = [_SPACES.sub(' ', line).strip() for line in text.split('\n')]
    text = '\n'.join(lines)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()
