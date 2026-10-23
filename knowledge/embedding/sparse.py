"""
BM25-style sparse vectors for keyword matching in Qdrant.

The document side carries the BM25 term-frequency part; Qdrant's IDF modifier on
the 'bm25' sparse vector supplies the inverse document frequency at query time.
Tokens are hashed to uint32 ids, so no vocabulary has to be stored.

Latin diacritics are folded ("ghodā" matches "ghoda"); Indic scripts are kept
whole, including their vowel signs, which a plain \\w+ would split off.
"""
import re
import unicodedata
import zlib
from collections import Counter

K1 = 1.2
B = 0.75
AVG_DOC_TOKENS = 250

# Word characters plus combining diacritics and the Indic blocks (Devanagari … Malayalam)
_TOKEN = re.compile(r'[\ẁ-ͯऀ-෿]+')
_STOPWORDS = frozenset(
    'a an and are as at be been but by for from had has have in into is it its of on or '
    'such that the their there these they this to was were which while will with'.split()
)


def tokenize(text):
    tokens = []
    for match in _TOKEN.finditer(text.lower()):
        token = _fold(match.group(0))
        if len(token) > 1 and token not in _STOPWORDS:
            tokens.append(token)
    return tokens


def document_vector(text):
    """(indices, values) for a document chunk."""
    counts = Counter(_token_id(token) for token in tokenize(text))
    length = sum(counts.values()) or 1
    norm = K1 * (1 - B + B * length / AVG_DOC_TOKENS)
    indices = sorted(counts)
    values = [counts[i] * (K1 + 1) / (counts[i] + norm) for i in indices]
    return indices, values


def query_vector(text):
    """(indices, values) for a search query: each distinct term weighs 1."""
    indices = sorted({_token_id(token) for token in tokenize(text)})
    return indices, [1.0] * len(indices)


def _fold(token):
    stripped = ''.join(c for c in unicodedata.normalize('NFKD', token) if not unicodedata.combining(c))
    return stripped if stripped.isascii() else token


def _token_id(token):
    return zlib.crc32(token.encode('utf-8')) & 0xFFFFFFFF
