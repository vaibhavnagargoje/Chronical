"""Hybrid (dense + BM25) search over the knowledge index."""
from dataclasses import dataclass

from .embedding import get_embedder
from .embedding.sparse import query_vector
from .store import qdrant as store

CHAPTER_BOOST = 1.3


@dataclass
class Hit:
    id: str
    score: float        # fused rank score (relative within one search)
    similarity: float   # cosine similarity of query and chunk (comparable across searches)
    payload: dict

    @property
    def text(self):
        return self.payload.get('text', '')

    @property
    def title(self):
        return self.payload.get('title', '')

    @property
    def url(self):
        return self.payload.get('url', '')


def search(query, *, state=None, districts=None, apps=None, chapters=None, kinds=None,
           k=8, boost_chapter=None, per_source=3, min_similarity=None, embedder=None):
    """
    Return up to k hits for the query within the given scope.

    boost_chapter: optional (app, chapter_slug) whose hits are ranked higher, e.g.
    the chapter the user is reading. At most per_source hits come from one source.
    min_similarity: drop hits whose cosine similarity to the query is lower.
    """
    embedder = embedder or get_embedder()
    query_dense = embedder.embed_query(query)
    query_filter = store.build_filter(state=state, districts=districts, apps=apps, chapters=chapters, kinds=kinds)
    points = store.hybrid_search(query_dense, query_vector(query), query_filter, limit=max(k * 4, 20))

    hits = []
    for point in points:
        similarity = _dot(query_dense, (point.vector or {}).get(store.DENSE) or [])
        if min_similarity is not None and similarity < min_similarity:
            continue
        score = point.score
        if boost_chapter and (point.payload.get('app'), point.payload.get('chapter')) == tuple(boost_chapter):
            score *= CHAPTER_BOOST
        hits.append(Hit(id=str(point.id), score=score, similarity=similarity, payload=point.payload))
    hits.sort(key=lambda hit: hit.score, reverse=True)

    results, per_source_count = [], {}
    for hit in hits:
        key = hit.payload.get('source_key')
        if per_source_count.get(key, 0) >= per_source:
            continue
        per_source_count[key] = per_source_count.get(key, 0) + 1
        results.append(hit)
        if len(results) == k:
            break
    return results


def _dot(a, b):
    # Both vectors are L2-normalised, so the dot product is the cosine similarity
    return float(sum(x * y for x, y in zip(a, b)))
