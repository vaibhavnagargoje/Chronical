"""
Walks a chapter's ordered polymorphic content blocks and turns them into Sections.

Culture and statistic chapters use the same block vocabulary (HeadingBlockOne/Two/
Three, ParagraphBlock, ImageBlock, ReferenceBlock, ChartBlock and, in statistic,
DynamicChartBlock), so BLOCK_HANDLERS is keyed by the concrete model name and
serves both apps. Supporting a new block type means adding one handler.
"""
import logging

from .base import NARRATIVE, Section
from .charts import build_chart_card
from ..text.html import html_to_text

logger = logging.getLogger(__name__)

# A paragraph this short, sitting right before a chart, describes that chart
# ("This graph shows ..."): it goes into the chart card instead of the narrative.
CHART_CONTEXT_MAX_WORDS = 120


def block_type(block):
    return type(block)._meta.model_name


def ordered_blocks(chapter):
    """
    The chapter's blocks in page order, with reference blocks moved out, as the
    chapter views do. Ties on `order` are broken by pk so builds are deterministic.
    """
    blocks = sorted(chapter.content_blocks.all(), key=lambda b: (b.order, b.pk))
    references = [b for b in blocks if block_type(b) == 'referenceblock']
    others = [b for b in blocks if block_type(b) != 'referenceblock']
    return others, references


class BlockWalker:
    def __init__(self, doc, chapter=None):
        self.doc = doc
        self.chapter = chapter
        self.sections = []
        self.headings = []          # current [H1, H2, H3] path
        self.parts = []             # (block_pk, text) of the open section
        self.anchor = ''            # anchor of the open section
        self.chart_context = None   # (block_pk, text) of a paragraph that may describe the next chart

    def walk(self, blocks):
        for block in blocks:
            name = block_type(block)
            handler = BLOCK_HANDLERS.get(name)
            if handler is None:
                if not self.doc.stats[f'unknown_block:{name}']:
                    logger.warning('Skipping unknown block type %s in %s', name, self.doc.source_key)
                self.doc.stats[f'unknown_block:{name}'] += 1
                continue
            handler(self, block)
        self.flush()
        return self.sections

    # Handlers -----------------------------------------------------------------

    def heading(self, level, block):
        self.flush()
        text = (block.text or '').strip()
        self.headings = self.headings[:level - 1] + [text]
        self.anchor = f'block-{block.pk}'
        self.chart_context = None

    def paragraph(self, block):
        text = html_to_text(block.content)
        if not text:
            return
        self.add(block.pk, text)
        self.chart_context = (block.pk, text) if len(text.split()) <= CHART_CONTEXT_MAX_WORDS else None

    def image(self, block):
        caption = ' '.join((block.caption or block.alt_text or '').split())
        if not caption:
            return
        source = ' '.join((block.img_ref or '').split())
        self.add(block.pk, f'[Image: {caption}' + (f' (Source: {source})' if source else '') + ']')
        self.chart_context = None

    def dynamic_chart(self, block):
        consumed = None
        if self.chart_context and self.parts and self.parts[-1] == self.chart_context:
            consumed = self.parts.pop()
        self.chart_context = None
        card = build_chart_card(self.doc, self.chapter, block, self.path, consumed[1] if consumed else '')
        if card is not None:
            self.sections.append(card)
        elif consumed:
            self.parts.append(consumed)  # no card for this chart: keep its description as narrative

    def skip(self, block):
        self.doc.stats[f'skipped_block:{block_type(block)}'] += 1

    # Helpers ------------------------------------------------------------------

    @property
    def path(self):
        return [h for h in self.headings if h]

    def add(self, pk, text):
        if not self.parts and not self.anchor:
            self.anchor = f'block-{pk}'
        self.parts.append((pk, text))

    def flush(self):
        if self.parts:
            text = '\n\n'.join(text for _, text in self.parts)
            self.sections.append(Section(kind=NARRATIVE, text=text, path=self.path, anchor=self.anchor))
        self.parts = []
        self.anchor = ''


BLOCK_HANDLERS = {
    'headingblockone': lambda w, b: w.heading(1, b),
    'headingblocktwo': lambda w, b: w.heading(2, b),
    'headingblockthree': lambda w, b: w.heading(3, b),
    'paragraphblock': BlockWalker.paragraph,
    'imageblock': BlockWalker.image,
    'dynamicchartblock': BlockWalker.dynamic_chart,
    # Legacy uploaded-HTML charts are being replaced by DynamicChartBlock: not indexed.
    'chartblock': BlockWalker.skip,
    # Reference blocks are pulled out by ordered_blocks(); kept here for safety.
    'referenceblock': BlockWalker.skip,
}
