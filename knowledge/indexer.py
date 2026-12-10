"""
Indexes Documents into Qdrant, re-embedding only what changed.

A chunk's point id is derived from its source key and the hash of the exact text
that gets embedded, so unchanged text keeps its id and its vector. Re-indexing a
source embeds only new ids, rewrites the payload of kept ids whose metadata
changed, and deletes ids that disappeared. Qdrant is written first and MySQL
last, so re-running after a failure repairs any partial update.
"""
import hashlib
import json
import uuid
from collections import Counter
from dataclasses import dataclass, field

from django.conf import settings
from django.db import transaction

from .embedding.sparse import document_vector
from .models import Chunk, IndexedSource
from .sources.base import ANY, APP_LABELS
from .store import qdrant as store
from .text.chunker import estimate_tokens, split_text

POINT_NAMESPACE = uuid.UUID('5b0e7f8e-3c1d-4f8a-9a52-6f1d2c7e9b41')


@dataclass
class PreparedChunk:
    id: uuid.UUID
    ordinal: int
    kind: str
    section_path: str
    anchor: str
    body: str
    embed_text: str
    embed_hash: str
    payload: dict
    payload_hash: str
    tokens: int


@dataclass
class IndexResult:
    source_key: str
    status: str
    chunks: int = 0
    embedded: int = 0
    kept: int = 0
    deleted: int = 0
    tokens: int = 0
    stats: Counter = field(default_factory=Counter)


def prepare_chunks(doc, model_name=None):
    """Split a Document into chunks with ids, embedding text and payloads. No I/O."""
    model_name = model_name or settings.KNOWLEDGE['EMBED_MODEL']
    prepared, seen = [], Counter()
    for section in doc.sections:
        for body in split_text(section.text, section.split):
            embed_text = f'{context_header(doc, section)}\n\n{body}'
            embed_hash = _sha256(f'{model_name}\n{embed_text}')
            seen[embed_hash] += 1
            point_id = uuid.uuid5(POINT_NAMESPACE, f'{doc.source_key}|{embed_hash}|{seen[embed_hash]}')
            payload = _payload(doc, section, body, point_id, len(prepared))
            prepared.append(PreparedChunk(
                id=point_id,
                ordinal=len(prepared),
                kind=section.kind,
                section_path=' › '.join(section.path),
                anchor=section.anchor,
                body=body,
                embed_text=embed_text,
                embed_hash=embed_hash,
                payload=payload,
                payload_hash=_sha256(json.dumps(payload, sort_keys=True, default=str)),
                tokens=estimate_tokens(embed_text),
            ))
    return prepared


def context_header(doc, section):
    """e.g. 'Gadchiroli, Maharashtra › Statistics › Agriculture › Graphs › Irrigation'"""
    district_name = section.district_name or doc.district_name
    place = ', '.join(p for p in (district_name, doc.state_name) if p)
    app = APP_LABELS.get(section.app or doc.app, '')
    chapter_name = section.chapter_name or doc.chapter_name
    parts = [place, app] + ([chapter_name] if chapter_name and chapter_name != app else []) + section.path
    return ' › '.join(p for p in parts if p)


def index_document(doc, embedder):
    prepared = prepare_chunks(doc, embedder.model_name)
    source = IndexedSource.objects.filter(source_key=doc.source_key).first()
    existing = {c.id: c.payload_hash for c in source.chunks.only('id', 'payload_hash')} if source else {}

    new_ids = {p.id for p in prepared}
    to_embed = [p for p in prepared if p.id not in existing]
    to_repayload = [p for p in prepared if p.id in existing and existing[p.id] != p.payload_hash]
    to_delete = [cid for cid in existing if cid not in new_ids]

    if to_embed:
        vectors = embedder.embed_documents([p.embed_text for p in to_embed])
        store.upsert(
            (p.id, vector, document_vector(p.embed_text), p.payload)
            for p, vector in zip(to_embed, vectors)
        )
    if to_repayload:
        store.set_payloads((p.id, p.payload) for p in to_repayload)
    if to_delete:
        store.delete_points(to_delete)

    status = IndexedSource.STATUS_OK if prepared else IndexedSource.STATUS_EMPTY
    with transaction.atomic():
        source, _ = IndexedSource.objects.update_or_create(
            source_key=doc.source_key,
            defaults={
                'source_type': doc.source_type,
                'state_id': doc.state_id,
                'district_id': doc.district_id,
                'app': doc.app,
                'chapter_slug': doc.chapter,
                'title': doc.title[:500],
                'url': doc.url[:500],
                'content_hash': _sha256('\n'.join(p.embed_hash + p.payload_hash for p in prepared)),
                'chunk_count': len(prepared),
                'embed_model': embedder.model_name,
                'status': status,
                'error': '',
            },
        )
        source.chunks.all().delete()
        Chunk.objects.bulk_create([
            Chunk(
                id=p.id, source=source, ordinal=p.ordinal, kind=p.kind,
                section_path=p.section_path[:1000], anchor=p.anchor[:200], text=p.body,
                embed_hash=p.embed_hash, payload_hash=p.payload_hash, token_count=p.tokens,
            )
            for p in prepared
        ])

    return IndexResult(
        source_key=doc.source_key, status=status, chunks=len(prepared),
        embedded=len(to_embed), kept=len(prepared) - len(to_embed), deleted=len(to_delete),
        tokens=sum(p.tokens for p in to_embed), stats=doc.stats,
    )


def remove_source(source_key):
    """Drop a source whose object no longer exists."""
    store.delete_source(source_key)
    IndexedSource.objects.filter(source_key=source_key).delete()


def mark_error(source_key, source_type, message):
    IndexedSource.objects.update_or_create(
        source_key=source_key,
        defaults={'source_type': source_type, 'status': IndexedSource.STATUS_ERROR, 'error': message[:5000]},
    )


def _payload(doc, section, body, point_id, ordinal):
    app = section.app or doc.app
    chapter_name = section.chapter_name or doc.chapter_name
    url = section.url if section.url is not None else doc.url
    if url and section.anchor:
        url = f'{url}#{section.anchor}'
    title = section.title or (section.path[-1] if section.path else doc.title)
    breadcrumb = ([chapter_name] if chapter_name else []) + section.path
    if section.title and section.title not in breadcrumb:
        breadcrumb.append(section.title)
    payload = {
        'chunk_id': str(point_id),
        'source_key': doc.source_key,
        'source_type': doc.source_type,
        'kind': section.kind,
        'state': section.state or doc.state or ANY,
        'district': section.district or doc.district or ANY,
        'district_name': section.district_name or doc.district_name,
        'app': app,
        'chapter': section.chapter or doc.chapter,
        'chapter_name': chapter_name,
        'title': title,
        'breadcrumb': breadcrumb,
        'url': url,
        'anchor': section.anchor,
        'ordinal': ordinal,
        'text': body,
    }
    payload.update(section.extra)
    return payload


def _sha256(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()
