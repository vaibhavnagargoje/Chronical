"""Checks on the model's answer: citations must point at sources it was given."""
import re

NOT_COVERED = "IndianDistricts doesn't have information on that yet."

_CITATION = re.compile(r'\[\s*(S\d+(?:\s*[,;]\s*S\d+)*)\s*\]')
_FOLLOWUPS = re.compile(r'^\s*\**FOLLOW-?UPS?\**\s*:\s*(.+)$', re.IGNORECASE | re.MULTILINE)
_REFUSAL = re.compile(r"doesn.t have information|does not have information|not covered|no information (?:about|on)|can only (?:help|answer)", re.I)


def split_followups(text):
    """Remove the 'FOLLOWUPS: a | b | c' line; return (text, [questions])."""
    questions = []
    match = _FOLLOWUPS.search(text)
    if match:
        questions = [q.strip(' -*"') for q in match.group(1).split('|') if q.strip(' -*"')][:3]
        text = text[:match.start()] + text[match.end():]
    return text.strip(), questions


def apply_citations(text, registry):
    """
    Keep only citations of known sources, normalised to '[S1, S3]'.
    Returns (text, cited source ids in order of first use).
    """
    cited = []

    def replace(match):
        ids = [i.strip() for i in re.split(r'[,;]', match.group(1))]
        known = [i for i in ids if registry.get(i)]
        for i in known:
            if i not in cited:
                cited.append(i)
        return f'[{", ".join(known)}]' if known else ''

    text = _CITATION.sub(replace, text)
    text = re.sub(r'[ \t]+([.,;:])', r'\1', text)
    return text.strip(), cited


def is_refusal(text):
    return bool(_REFUSAL.search(text))
