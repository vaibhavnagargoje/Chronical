"""
Qdrant access for the knowledge index.

Points are written to a versioned collection ('id_chunks_v1'); searches go through
the alias ('id_chunks'), so a full rebuild can be swapped in without downtime.
Each point has a dense bge-m3 vector and a sparse BM25 vector.
"""
import threading

from django.conf import settings
from qdrant_client import QdrantClient, models

DENSE = 'dense'
SPARSE = 'bm25'
PAYLOAD_INDEXES = ('state', 'district', 'app', 'chapter', 'kind', 'source_type', 'source_key')
WRITE_BATCH = 64

_lock = threading.Lock()
_client = None


def get_client():
    global _client
    with _lock:
        if _client is None:
            config = settings.KNOWLEDGE
            _client = QdrantClient(url=config['QDRANT_URL'], api_key=config['QDRANT_API_KEY'], timeout=60)
    return _client


def alias_name():
    return settings.KNOWLEDGE['COLLECTION_ALIAS']


def collection_name():
    return f"{alias_name()}_{settings.KNOWLEDGE['COLLECTION_VERSION']}"


def ensure_collection(dim, recreate=False):
    """Create the versioned collection (if missing) and point the alias at it."""
    client = get_client()
    name = collection_name()
    if recreate and client.collection_exists(name):
        client.delete_collection(name)
    if not client.collection_exists(name):
        client.create_collection(
            collection_name=name,
            vectors_config={DENSE: models.VectorParams(size=dim, distance=models.Distance.COSINE)},
            sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
        )
        for field in PAYLOAD_INDEXES:
            client.create_payload_index(name, field_name=field, field_schema=models.PayloadSchemaType.KEYWORD)

    alias = alias_name()
    current = {a.alias_name: a.collection_name for a in client.get_aliases().aliases}
    if current.get(alias) != name:
        operations = []
        if alias in current:
            operations.append(models.DeleteAliasOperation(delete_alias=models.DeleteAlias(alias_name=alias)))
        operations.append(models.CreateAliasOperation(
            create_alias=models.CreateAlias(collection_name=name, alias_name=alias)
        ))
        client.update_collection_aliases(change_aliases_operations=operations)
    return name


def upsert(points):
    """points: iterable of (id, dense_vector, (sparse_indices, sparse_values), payload)."""
    batch = [
        models.PointStruct(
            id=str(point_id),
            vector={DENSE: dense, SPARSE: models.SparseVector(indices=sparse[0], values=sparse[1])},
            payload=payload,
        )
        for point_id, dense, sparse, payload in points
    ]
    client = get_client()
    for start in range(0, len(batch), WRITE_BATCH):
        client.upsert(collection_name(), points=batch[start:start + WRITE_BATCH], wait=True)


def set_payloads(items):
    """items: iterable of (id, payload). Replaces each point's payload, keeping its vectors."""
    operations = [
        models.OverwritePayloadOperation(overwrite_payload=models.SetPayload(payload=payload, points=[str(point_id)]))
        for point_id, payload in items
    ]
    client = get_client()
    for start in range(0, len(operations), WRITE_BATCH):
        client.batch_update_points(collection_name(), update_operations=operations[start:start + WRITE_BATCH], wait=True)


def delete_points(ids):
    ids = [str(i) for i in ids]
    if ids:
        get_client().delete(collection_name(), points_selector=models.PointIdsList(points=ids), wait=True)


def delete_source(source_key):
    get_client().delete(
        collection_name(),
        points_selector=models.FilterSelector(filter=_match_all(source_key=[source_key])),
        wait=True,
    )


def count_points(**filters):
    return get_client().count(alias_name(), count_filter=_match_all(**filters), exact=True).count


def build_filter(state=None, districts=None, apps=None, chapters=None, kinds=None):
    """
    Scope filter for searches. State- and district-independent content (stored as '*')
    always matches, e.g. glossary terms in a district-scoped search.
    """
    conditions = []
    if state:
        conditions.append(_match('state', [state, '*']))
    if districts:
        conditions.append(_match('district', list(districts) + ['*']))
    if apps:
        conditions.append(_match('app', list(apps)))
    if chapters:
        conditions.append(_match('chapter', list(chapters)))
    if kinds:
        conditions.append(_match('kind', list(kinds)))
    return models.Filter(must=conditions) if conditions else None


def hybrid_search(dense, sparse, query_filter=None, limit=20, prefetch_limit=40):
    """
    Dense + BM25 candidates fused with reciprocal rank fusion. Fused scores only
    reflect rank, so the dense vectors come back too for computing true similarity.
    """
    prefetch = [models.Prefetch(query=dense, using=DENSE, filter=query_filter, limit=prefetch_limit)]
    indices, values = sparse
    if indices:
        prefetch.append(models.Prefetch(
            query=models.SparseVector(indices=indices, values=values),
            using=SPARSE, filter=query_filter, limit=prefetch_limit,
        ))
    response = get_client().query_points(
        alias_name(),
        prefetch=prefetch,
        query=models.FusionQuery(fusion=models.Fusion.RRF),
        limit=limit,
        with_payload=True,
        with_vectors=[DENSE],
    )
    return response.points


def _match(key, values):
    return models.FieldCondition(key=key, match=models.MatchAny(any=values))


def _match_all(**filters):
    conditions = [_match(key, values) for key, values in filters.items() if values]
    return models.Filter(must=conditions) if conditions else None
