"""
Which districts a question may draw on.

"This District" mode allows the page's district plus any district the user names
(so "compare with Ahilyanagar" works); "All Districts" allows every district of
the state. Tools re-check every district against this, so the model cannot
widen the scope on its own.
"""
import re
from dataclasses import dataclass, field

from home.models import District

# Old or alternative names people use, mapped to the district's current name
ALIASES = {
    'ahmednagar': 'Ahilyanagar',
    'ahmadnagar': 'Ahilyanagar',
    'aurangabad': 'Chh. Sambhaji Nagar',
    'chhatrapati sambhaji nagar': 'Chh. Sambhaji Nagar',
    'chhatrapati sambhajinagar': 'Chh. Sambhaji Nagar',
    'sambhajinagar': 'Chh. Sambhaji Nagar',
    'sambhaji nagar': 'Chh. Sambhaji Nagar',
    'osmanabad': 'Dharashiv',
    'bombay': 'Mumbai',
    'greater bombay': 'Mumbai',
    'mumbai city': 'Mumbai',
    'buldana': 'Buldhana',
    'garhchiroli': 'Gadchiroli',
    'amarawati': 'Amravati',
    'gondiya': 'Gondia',
    'poona': 'Pune',
    'nasik': 'Nashik',
}

DISTRICT = 'district'
ALL = 'all'


@dataclass
class Scope:
    mode: str                      # DISTRICT or ALL
    state: object = None           # home.State; None on the home page (every state)
    district: object = None        # the page's District (None on home and state pages)
    app: str = ''                  # 'culture' | 'statistic' | 'home' | ''
    chapter: str = ''              # chapter slug of the page
    chapter_name: str = ''
    mentioned: list = field(default_factory=list)   # Districts named in the conversation

    @property
    def search_state(self):
        """
        State slug searches are limited to: the page's state in district mode;
        None (every state) in All mode, so All keeps meaning "everything" as states are added.
        """
        return self.state.slug if self.state and self.mode == DISTRICT else None

    @property
    def districts(self):
        """Districts this question may use, or None for every district."""
        if self.mode == ALL or self.district is None:
            return None
        return [self.district] + [d for d in self.mentioned if d != self.district]

    def allow(self, names):
        """Resolve names to allowed Districts. Unknown or out-of-scope names are dropped."""
        resolved = resolve_districts(names, self.state if self.mode == DISTRICT else None)
        allowed = self.districts
        if allowed is None:
            return resolved
        return [d for d in resolved if d in allowed]

    def label(self):
        districts = self.districts
        return ', '.join(d.name for d in districts) if districts else 'all districts'


def resolve_districts(names, state):
    if not names:
        return []
    by_key = _district_index(state)
    found = []
    for name in names:
        key = _normalize(str(name))
        district = by_key.get(key) or by_key.get(_normalize(ALIASES.get(key, '')))
        if district and district not in found:
            found.append(district)
    return found


def find_mentioned(text, state):
    """Districts named anywhere in the text (longest names first, so 'Mumbai Suburban' beats 'Mumbai')."""
    by_key = _district_index(state)
    keys = sorted(set(by_key) | {k for k, v in ALIASES.items() if _normalize(v) in by_key}, key=len, reverse=True)
    found, remaining = [], f' {_normalize(text)} '
    for key in keys:
        if f' {key} ' in remaining:
            district = by_key.get(key) or by_key.get(_normalize(ALIASES.get(key, '')))
            if district and district not in found:
                found.append(district)
            remaining = remaining.replace(f' {key} ', ' ')
    return found


def _district_index(state):
    """Name/slug -> District, within one state or (state=None) across all states."""
    districts = District.objects.filter(state=state) if state is not None else District.objects.all()
    index = {}
    for district in districts.select_related('state'):
        index[_normalize(district.name)] = district
        index[_normalize(district.slug)] = district
    return index


def _normalize(text):
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', text.lower()).split())
