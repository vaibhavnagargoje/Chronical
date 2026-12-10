"""
Source adapters turn site content into Documents for the knowledge index.

Each adapter handles one source type (e.g. 'statistic.chapter'). Source keys are
'<source_type>:<pk>', so any key can be routed back to its adapter.
"""
from collections import Counter
from dataclasses import dataclass, field

# Placeholder for content that is not tied to one state or district (e.g. glossary terms).
ANY = '*'

# Kinds of indexed content
NARRATIVE = 'narrative'
CHART = 'chart'
PROFILE = 'profile'
GLOSSARY = 'glossary'

APP_LABELS = {
    'culture': 'Culture',
    'statistic': 'Statistics',
    'home': 'District profile',
    'glossary': 'Glossary',
}


@dataclass
class Section:
    """A run of text under one heading path. The chunker may split it further."""

    kind: str
    text: str
    path: list[str] = field(default_factory=list)
    anchor: str = ''           # element id on the page, e.g. 'block-123' or 'chart-<slug>'
    title: str = ''            # display title; defaults to the last path item
    split: bool = True         # False keeps the section as a single chunk
    extra: dict = field(default_factory=dict)  # kind-specific payload, e.g. chart_slug
    # Optional per-section scope, overriding the document's (glossary overrides)
    state: str | None = None
    district: str | None = None
    district_name: str | None = None
    app: str | None = None
    chapter: str | None = None
    chapter_name: str | None = None
    url: str | None = None


@dataclass
class Document:
    source_type: str
    source_key: str
    title: str
    url: str
    app: str
    state_id: int | None = None
    state: str = ANY           # state slug
    state_name: str = ''
    district_id: int | None = None
    district: str = ANY        # district slug
    district_name: str = ''
    chapter: str = ''          # chapter slug
    chapter_name: str = ''
    sections: list[Section] = field(default_factory=list)
    stats: Counter = field(default_factory=Counter)  # diagnostics for kb_build


class SourceAdapter:
    source_type: str = ''

    def iter_keys(self, state=None, district=None):
        """Yield the source keys of every document, optionally limited to one state/district."""
        raise NotImplementedError

    def build(self, key):
        """Return the Document for a key, or None if its object no longer exists."""
        raise NotImplementedError

    def key_for(self, pk):
        return f'{self.source_type}:{pk}'


_REGISTRY: dict[str, SourceAdapter] = {}


def register(cls):
    _REGISTRY[cls.source_type] = cls()
    return cls


def get_adapter(source_type):
    return _REGISTRY[source_type]


def all_adapters():
    return list(_REGISTRY.values())


def adapter_for_key(source_key):
    return _REGISTRY[split_key(source_key)[0]]


def split_key(source_key):
    source_type, _, pk = source_key.rpartition(':')
    return source_type, int(pk)
