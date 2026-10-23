"""
Splits a section's text into chunks of roughly TARGET_TOKENS.

Sections never cross a heading (the walker already cut them there). A long section
is split at paragraph boundaries, then at sentences; markdown tables are split by
row groups with the header repeated. Each new chunk starts with the last
OVERLAP_TOKENS of prose from the previous one.
"""
import re

TARGET_TOKENS = 400
MAX_TOKENS = 550
OVERLAP_TOKENS = 60
MIN_TAIL_TOKENS = 80

_SENTENCE_END = re.compile(r'(?<=[.!?।])\s+')  # । = Devanagari danda


def estimate_tokens(text):
    """Cheap token estimate: bge-m3 averages about 1.3 tokens per English word."""
    return max(int(len(text.split()) * 1.3), len(text) // 4)


def split_text(text, split=True):
    text = text.strip()
    if not text:
        return []
    if not split or estimate_tokens(text) <= MAX_TOKENS:
        return [text]

    chunks = []
    current, current_tokens = [], 0
    for unit, is_table in _units(text):
        tokens = estimate_tokens(unit)
        if current and current_tokens + tokens > TARGET_TOKENS:
            chunks.append('\n\n'.join(current))
            tail = _overlap_tail(current[-1]) if not _is_table(current[-1]) else ''
            current = [tail] if tail and not is_table else []
            current_tokens = estimate_tokens(tail) if current else 0
        current.append(unit)
        current_tokens += tokens
    if current:
        last = '\n\n'.join(current)
        if chunks and estimate_tokens(last) < MIN_TAIL_TOKENS and \
                estimate_tokens(chunks[-1]) + estimate_tokens(last) <= MAX_TOKENS * 1.2:
            chunks[-1] = chunks[-1] + '\n\n' + last
        else:
            chunks.append(last)
    return chunks


def _units(text):
    """Yield (unit, is_table) pieces, each at most about MAX_TOKENS."""
    for paragraph in re.split(r'\n{2,}', text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if _is_table(paragraph):
            for piece in _split_table(paragraph):
                yield piece, True
        elif estimate_tokens(paragraph) <= MAX_TOKENS:
            yield paragraph, False
        else:
            for piece in _split_sentences(paragraph):
                yield piece, False


def _is_table(text):
    return text.startswith('|')


def _split_table(table):
    lines = table.split('\n')
    if estimate_tokens(table) <= MAX_TOKENS or len(lines) <= 3:
        return [table]
    header, rows = lines[:2], lines[2:]
    pieces, group = [], []
    for row in rows:
        if group and estimate_tokens('\n'.join(header + group + [row])) > TARGET_TOKENS:
            pieces.append('\n'.join(header + group))
            group = []
        group.append(row)
    if group:
        pieces.append('\n'.join(header + group))
    return pieces


def _split_sentences(paragraph):
    pieces, current = [], ''
    for sentence in _SENTENCE_END.split(paragraph):
        for part in _hard_split(sentence):
            candidate = f'{current} {part}'.strip()
            if current and estimate_tokens(candidate) > TARGET_TOKENS:
                pieces.append(current)
                current = part
            else:
                current = candidate
    if current:
        pieces.append(current)
    return pieces


def _hard_split(sentence):
    """Split a run-on 'sentence' (no punctuation) by words."""
    if estimate_tokens(sentence) <= MAX_TOKENS:
        return [sentence]
    words = sentence.split()
    step = int(TARGET_TOKENS / 1.3)
    return [' '.join(words[i:i + step]) for i in range(0, len(words), step)]


def _overlap_tail(text):
    """The last few sentences of text, up to OVERLAP_TOKENS."""
    tail = []
    for sentence in reversed(_SENTENCE_END.split(text)):
        if estimate_tokens(' '.join([sentence] + tail)) > OVERLAP_TOKENS:
            break
        tail.insert(0, sentence)
    return ' '.join(tail)
