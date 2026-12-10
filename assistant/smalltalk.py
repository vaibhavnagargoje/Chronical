"""
Greetings, thanks and "what can you do?" are answered directly: no search and no
model call. Without this, "hello" fell below the similarity gate and got the
"not covered" reply, and "hi" got an uncited model reply with a warning under it.

Only a message that is small talk and nothing else counts: "hi, which crops grow
in Pune?" is a real question and takes the normal path.
"""
import re
import unicodedata

from .suggestions import suggestions_for_page

GREETING = 'greeting'
THANKS = 'thanks'
ACK = 'ack'
BYE = 'bye'
ABOUT = 'about'

_HELLO = (r'(?:h+i+|he+l+o+w?|hey+a?|hola|yo|namaste|namaskar|namaskaar|'
          r'good (?:morning|afternoon|evening|day)|नमस्ते|नमस्कार|हाय|हेलो|हॅलो|हैलो)')
_ADDRESSEE = r'(?:\s+(?:there|bot|buddy|friend|sir|madam|team|everyone|all|ji|ask indiandistricts|indiandistricts))?'
_OK = r'(?:ok|okay|k|kk|fine|great|nice|cool|good|alright|perfect|awesome|wow|got it|understood|i see|oh ok)'

_PATTERNS = [
    (GREETING, re.compile(rf'{_HELLO}(?:\s+{_HELLO})?{_ADDRESSEE}')),
    (THANKS, re.compile(
        rf'(?:{_OK}\s+)?(?:thanks|thank you|thankyou|thank u|thx|ty|many thanks|dhanyavad|dhanyawad|shukriya|'
        r'धन्यवाद|शुक्रिया)(?:\s+(?:a lot|so much|very much|bro|sir|ji))?'
    )),
    (BYE, re.compile(r'(?:ok(?:ay)?\s+)?(?:bye|bye bye|goodbye|good bye|see you|tata|good night)')),
    (ABOUT, re.compile(
        r'(?:who|what) (?:are|r) (?:you|u)|what (?:can|do) (?:you|u) do|what can i ask(?: you)?|'
        r'how (?:can|do) (?:you|u) help(?: me)?|how does this work|what is this|help|help me'
    )),
    (ACK, re.compile(rf'{_OK}|hm+|theek hai|thik hai|accha|acha|ठीक आहे|ठीक है')),
]


def kind(text):
    """GREETING, THANKS, ACK, BYE or ABOUT when the whole message is small talk, else None."""
    normalized = _normalize(text)
    if not normalized:
        return None
    for name, pattern in _PATTERNS:
        if pattern.fullmatch(normalized):
            return name
    return None


def reply(question, scope):
    """(text, follow-up questions) for a small-talk message, or None for a real question."""
    name = kind(question)
    if name is None:
        return None
    in_district = scope.district is not None and scope.districts is not None
    place = scope.district.name if in_district else 'any district on IndianDistricts'
    if name == GREETING:
        text = (f"Hello! I can answer questions about {place}'s culture and statistics from this site. "
                'What would you like to know?') if in_district else (
            'Hello! I can answer questions about the culture and statistics of any district on IndianDistricts. '
            'What would you like to know?')
    elif name == THANKS:
        text = f"You're welcome! Ask me anything else about {place}."
    elif name == ACK:
        text = f'Glad that helps. Ask me anything else about {place}.'
    elif name == BYE:
        text = f'Goodbye! Come back any time you want to know more about {place}.'
    else:
        text = ("I'm Ask IndianDistricts, the assistant of this site. I answer from its culture chapters, "
                'statistics charts, district profiles and glossary, and I show my sources. '
                f'Ask about {place}: for example a festival, a crop, or how a number changed over the years.')
    followups = []
    if name in (GREETING, ABOUT):
        followups = suggestions_for_page(district=scope.district if in_district else None, state=scope.state)[:3]
    return text, followups


def _normalize(text):
    """Lower-case, with punctuation, symbols and emoji turned into spaces (Indic vowel signs are kept)."""
    text = unicodedata.normalize('NFC', str(text or '')).lower()
    text = ''.join(' ' if unicodedata.category(ch)[0] in 'PS' else ch for ch in text)
    return ' '.join(text.split())
