# Knowledge app: every file explained

[Reading guide](README.md) · [Architecture](01-architecture-and-working.md) · [Assistant files](03-assistant-file-guide.md)

## What this app owns

`knowledge` prepares the website's evidence and searches it. Its main outputs are Qdrant points and SQL bookkeeping records. It has no public chat endpoint, answer-writing LLM or chat drawer.

The inventory below covers **all 32 non-cache files**, including migrations and empty package markers. Generated `__pycache__`/`.pyc` files are interpreter artifacts, not application source.

## Root files

### 1. [__init__.py](../../knowledge/__init__.py)

**Role:** empty Python package marker. It lets Python import paths such as `knowledge.retrieval`. It performs no indexing, configuration or registration itself.

### 2. [apps.py](../../knowledge/apps.py)

**Role:** Django app registration through `KnowledgeConfig`.

**How it works:** `ready()` imports `knowledge.sources`; that package imports adapter modules whose registration decorators populate an in-memory registry.

**Why:** management commands can discover supported source types without hard-coding every adapter inside the indexer. This hook registers adapters; it does not build the knowledge index at startup.

### 3. [models.py](../../knowledge/models.py)

**Role:** relational records describing what was indexed.

| Model | Stores | Why it exists |
| --- | --- | --- |
| `IndexedSource` | Unique source key/type, state/district, app/chapter, title/URL, content hash, chunk count, embedding model, status/error/time | Inspect coverage and remember the last indexing result |
| `Chunk` | UUID shared with Qdrant point, source, ordinal, kind, heading path, anchor, body text, embedding/payload hashes and estimated tokens | Compare new prepared chunks with previous ones and inspect evidence |

Statuses are `ok`, `empty` and `error`. Foreign keys to state/district use SET_NULL; deleting a source audit row cascades to its SQL chunks. SQL cascade deletion alone does not automatically remove Qdrant points.

**Example:** `statistic.chapter:412` identifies one source; several Chunk rows can represent its different sections.

**Important distinction:** these models do not store dense vectors. Qdrant stores them. The audit timestamp records indexing bookkeeping, not a guaranteed publication or content-edit time.

### 4. [admin.py](../../knowledge/admin.py)

**Role:** exposes IndexedSource and Chunk in Django admin with status filters and text search.

**Why:** an administrator can investigate missing/empty sources, inspect chunk text, and see indexing errors without directly querying tables.

The shared `ReadOnlyAdmin` disables add/change operations. It does not explicitly override delete permission, so “read-only” here is not a complete prohibition of every admin mutation. It is an inspection interface, not a build button.

### 5. [indexer.py](../../knowledge/indexer.py)

**Role:** coordinates preparation and incremental writes.

| Function/type | What it does |
| --- | --- |
| `PreparedChunk` | Carries ID, body, embedding text/hash, payload/hash, order and token estimate |
| `IndexResult` | Summarizes indexed, embedded, kept, deleted chunks and diagnostics |
| `prepare_chunks()` | Splits sections, creates contextual embedding text, stable IDs and payloads; no I/O |
| `context_header()` | Adds place, content app, chapter and heading path |
| `index_document()` | Compares IDs/hashes, writes Qdrant, then replaces SQL chunk rows in a transaction |
| `_payload()` | Builds search/display metadata, body text and deep-link URL |
| `remove_source()` | Deletes a source's Qdrant points and SQL audit record |
| `mark_error()` | Saves a failed source's diagnostic state |
| `_sha256()` | Computes deterministic content/metadata hashes |

**Why:** embedding is expensive compared with comparing hashes. Reusing unchanged vectors avoids unnecessary model work.

**Example:** changing a source URL may update payload only. Changing text, contextual heading or model name produces a different embedding hash and point ID.

The indexer writes Qdrant before a SQL transaction. This supports retry repair but not all-or-nothing consistency across both databases. SQL chunk rows are deleted/recreated even when many vectors are kept. Existing IDs are inferred from SQL; vector existence is not independently checked. Collection-version changes require care because SQL records are not version-specific.

### 6. [retrieval.py](../../knowledge/retrieval.py)

**Role:** public search function returning `Hit` objects.

**How:** `search()` embeds the question, builds a scope filter, runs dense+sparse search, computes dense dot-product similarity, optionally filters by similarity, boosts current-chapter results by **1.3**, sorts, and limits source concentration.

Defaults are `k=8` and `per_source=3`. It requests `max(k*4, 20)` fused candidates; Qdrant prefetch defaults to 40 per search branch.

**Why:** relevance needs meaning and exact words; result diversity prevents one long chapter taking every slot.

**Hit fields:** `id`, fused/boosted `score`, dense `similarity`, and `payload`. Convenience properties expose text/title/URL. Ranking score is relative to this query; similarity is not a probability or answer-quality guarantee.

## Embedding package

### 7. [embedding/__init__.py](../../knowledge/embedding/__init__.py)

**Role:** re-exports `get_embedder` from `bge.py`. Callers use one stable import path. Importing the package does not immediately load torch or model weights.

### 8. [embedding/base.py](../../knowledge/embedding/base.py)

**Role:** defines an `Embedder` Python Protocol: `model_name`, `dim`, `embed_documents()`, and `embed_query()`.

**Why:** describes the minimum interface for an embedding implementation. Another model wrapper can follow the same contract. This is a typing contract, not an instantiated model or runtime plugin-selection system.

### 9. [embedding/bge.py](../../knowledge/embedding/bge.py)

**Role:** actual local dense embedding implementation.

`SentenceTransformerEmbedder` loads the configured pretrained model. Auto device selection chooses CUDA if torch reports it available, otherwise CPU. FP16 is applied only when enabled and the device string is `cuda`. Maximum sequence length and batch size come from settings.

`embed_documents()` calls `model.encode()` with normalization, converts to float32 Python lists, and returns one vector per text. `embed_query()` uses that path for one question.

`get_embedder()` caches one model per Python process behind a threading lock. The lock protects initialization, not a distributed cache or cross-process sharing.

**Why:** normalized vectors allow cosine similarity to be computed as a dot product. Local inference avoids a hosted embedding request for each query, though downloading weights and CPU/GPU resources are still required.

**Operational detail:** this is used during search as well as indexing. Comments describing only a build machine/future worker do not change that runtime dependency. Each web worker can load its own model copy. RAM/VRAM and speed depend on hardware, batch and sequence length; comments are not a measured capacity report from this task.

### 10. [embedding/sparse.py](../../knowledge/embedding/sparse.py)

**Role:** custom keyword vectors that complement dense meaning search.

- `tokenize()`: lowercase, keep supported word/script sequences, fold Latin diacritics, remove short tokens and a small English stopword list.
- `document_vector()`: count terms and calculate BM25-style frequency/length weights.
- `query_vector()`: one weight for each distinct query term.
- `_token_id()`: CRC32 word-to-uint32 mapping, avoiding a stored vocabulary.
- `_fold()`: “ghodā” can match “ghoda” while preserving Indic combining characters.

Constants are `K1=1.2`, `B=0.75`, fixed `AVG_DOC_TOKENS=250`. Qdrant's IDF modifier supplies the rarity signal.

**Why:** names and distinctive local terms benefit from lexical matching. This is BM25-style, not a full linguistic search engine: no learned morphology, small stopword set, fixed average length, and possible hash collisions.

## Source adapter package

### 11. [sources/__init__.py](../../knowledge/sources/__init__.py)

**Role:** imports chapter, district and glossary adapters so they register; re-exports registry helpers. Chart/block helpers are used by chapter adapters, not registered as separate source types.

### 12. [sources/base.py](../../knowledge/sources/base.py)

**Role:** shared content contracts and adapter registry.

`Document` describes a source; `Section` describes a part of it and optional per-section scope overrides. Content kinds are narrative, chart, profile and glossary. `ANY='*'` marks content applicable everywhere.

`SourceAdapter` defines `iter_keys()`, `build()` and `key_for()`. The `register` decorator instantiates adapters. Helpers select an adapter by source type or a key such as `culture.chapter:123`.

**Why:** the indexer receives a uniform structure while adapters know the original Django models. Adding a new source type means implementing and importing an adapter, rather than rewriting the indexing pipeline.

### 13. [sources/chapters.py](../../knowledge/sources/chapters.py)

**Role:** adapters for CulturalChapter and StatisticalChapter.

`iter_keys()` excludes chapters without districts and applies state/district restrictions. `build()` loads the chapter and place, constructs a Document, orders blocks and runs BlockWalker. Two decorated subclasses register the two source types.

`_attach_chart_templates()` loads chart templates in bulk before walking dynamic chart blocks.

**Why:** culture/statistics share much of the extraction process. Bulk loading reduces repetitive template lookups.

**Example:** one statistics chapter produces narrative sections and chart cards, all tagged with its district, chapter slug and page URL.

### 14. [sources/blocks.py](../../knowledge/sources/blocks.py)

**Role:** translate the chapter's ordered polymorphic blocks into Sections.

| Block | Behavior |
| --- | --- |
| Heading one/two/three | Flush prose and update heading hierarchy |
| Paragraph | Convert HTML and add prose |
| Image | Index caption/alt text and optional image reference |
| Dynamic chart | Build a chart card |
| Legacy chart | Skip and count diagnostic |
| Reference | Separate/skip and count |
| Unknown type | Log a warning and count diagnostic |

A short preceding paragraph of at most **120 words** can move into the following chart card as its description. If the card cannot be built, that paragraph is restored to narrative.

`ordered_blocks()` sorts by order then PK and pulls references out. `BlockWalker` holds headings, prose parts, current anchor and possible chart context. `flush()` creates a narrative Section.

**Why:** the evidence should preserve the page's structure and source anchors. Images are not OCR'd, and embedded chart HTML is not treated as reliable structured data.

### 15. [sources/charts.py](../../knowledge/sources/charts.py)

**Role:** `build_chart_card()` creates a searchable chart description for a district's dynamic chart.

It resolves the table's Django model, filters by template state, district and fixed filters, checks rows exist, and extracts title, series, axis labels/units, x-axis range, breakdown options, chart type and data-source text. Up to **12 options** per listed breakdown are shown.

It creates one unsplit chart Section with chart slug, coverage fields and a stable `chart-<slug>` anchor.

**Why:** search needs to discover the right chart without embedding every row. Exact aggregate values come later through assistant tools. Cards include coverage metadata but no complete numerical time series.

Missing model/data creates diagnostics and skips the card. A successful build cannot guarantee every chart is searchable. “Round 2” in the module comment is a future note, not an implemented trend-summary feature.

### 16. [sources/district.py](../../knowledge/sources/district.py)

**Role:** `DistrictProfileSource` extracts a district introduction and quick facts.

It reads District plus state, cleans introduction HTML, orders quick facts by PK and produces profile Sections labelled Introduction and Quick facts.

**Why:** visitors often ask broad questions before reaching a chapter. Profiles provide that evidence with a district-page URL. This is database extraction, not scraping the rendered public webpage.

### 17. [sources/glossary.py](../../knowledge/sources/glossary.py)

**Role:** `GlossarySource` indexes SidePanelTerm definitions.

The default definition has global scope. Active nonempty contextual overrides become separate sections tagged with their chapter, district and state; they link to the chapter page. A term is one Document even if it has several override sections.

For a district-limited build, only terms with contextual relations to that district are selected. A state-only build does not similarly filter glossary term enumeration. Selected terms can still carry their global default and other active overrides.

**Why:** a word may have a general meaning and a place-specific interpretation. Section overrides let those meanings remain distinguishable in retrieval.

## Text package

### 18. [text/__init__.py](../../knowledge/text/__init__.py)

**Role:** empty package marker for HTML/chunk helpers. No startup side effects.

### 19. [text/html.py](../../knowledge/text/html.py)

**Role:** turn TinyMCE/Google Docs-style HTML into structured plain text.

`html_to_text()` parses BeautifulSoup, `_walk()` processes nodes, `table_to_markdown()` preserves rows with repeated-width cells, `inline_text()` flattens cells, and `_normalize()` tidies whitespace.

Comments and script/style/frame/image/SVG content are dropped. Block tags form paragraphs; list items form bullets. Multi-column tables use the first row as a Markdown header; this is a useful representation, not a semantic table-schema validator.

**Why:** copying raw HTML into embeddings wastes input and can break words split across spans.

### 20. [text/chunker.py](../../knowledge/text/chunker.py)

**Role:** split large text without losing too much structure.

Key functions: `estimate_tokens()`, `split_text()`, `_units()`, `_split_table()`, `_split_sentences()`, `_hard_split()` and `_overlap_tail()`.

Targets: **400** estimated tokens, **550** threshold, **60** overlap, **80** minimum tail before considering merge. Sentence recognition includes English punctuation and the Devanagari danda. Tables repeat header rows when split.

**Why:** retrieval works better with focused passages than entire chapters; overlap preserves nearby context. A section marked `split=False`, such as a chart card, remains whole. Estimates and targets are approximate and do not guarantee every chunk is below the model's actual input limit.

## Qdrant storage package

### 21. [store/__init__.py](../../knowledge/store/__init__.py)

**Role:** empty package marker. Importing it does not contact Qdrant.

### 22. [store/qdrant.py](../../knowledge/store/qdrant.py)

**Role:** all direct Qdrant access for this app.

| Function/group | Responsibility |
| --- | --- |
| `get_client()` | Cache one client per process; configured URL/key, 60-second client timeout |
| `alias_name()`, `collection_name()` | Default read alias `id_chunks`; versioned target `id_chunks_v1` |
| `ensure_collection()` | Create dense cosine + sparse IDF collection, metadata indexes and alias |
| `upsert()` | Write points in batches of 64, waiting for completion |
| `set_payloads()` | Replace payload while retaining vectors |
| `delete_points()`, `delete_source()` | Delete by point IDs or source filter |
| `count_points()` | Exact count via alias with optional filters |
| `build_filter()` | Combine state/district/app/chapter/kind conditions |
| `hybrid_search()` | Dense/sparse prefetch, RRF, payload plus dense-vector return |

Payload indexes cover state, district, app, chapter, kind, source type and source key. State/district filtering admits `*` global content.

**Why:** retrieval and indexing need one clear boundary around a separate service.

**Actual alias behavior:** collection creation and alias assignment happen before document indexing. Despite the module's intended no-downtime wording, the command does not wait for successful full population before switching. Recreate deletes the configured collection. HNSW/replicas/shards/quantization are not explicitly tuned in this file.

## Management commands

### 23. [management/__init__.py](../../knowledge/management/__init__.py)

**Role:** empty package marker for Django management utilities.

### 24. [management/commands/__init__.py](../../knowledge/management/commands/__init__.py)

**Role:** empty marker for Django's custom command discovery.

### 25. [management/commands/_console.py](../../knowledge/management/commands/_console.py)

**Role:** `tolerate_console_encoding()` configures output streams to replace unsupported characters.

**Why:** a Windows console should not crash an indexing report because content contains characters its encoding cannot print. This affects console output, not stored content. The leading underscore marks it as a helper rather than a user-facing command.

### 26. [management/commands/kb_build.py](../../knowledge/management/commands/kb_build.py)

**Role:** operator entry point for building/updating the index.

It resolves state/district, chooses adapters, optionally loads the model and ensures the collection, walks documents, prepares or indexes them, tracks errors, and prints counts/diagnostics. Progress prints every 25 documents and at the last document.

Flags: `--state`, `--district`, repeatable `--source`, `--limit`, `--dry-run`, `--recreate`.

**Why:** building the index should be explicit and inspectable. Dry-run checks extraction before expensive work. Document failures are counted and processing continues; this command does not explicitly raise an aggregate failure when some documents fail, so read its error totals.

**Limit:** `--recreate` clears SQL index records for all states and recreates the configured collection, then rebuilds only the selected state/filter. A normal limited build is not a complete reconciliation of deleted original sources.

### 27. [management/commands/kb_search.py](../../knowledge/management/commands/kb_search.py)

**Role:** exercise retrieval from a terminal without calling Gemini.

Supports query, state, repeatable districts/apps/chapters/kinds, chapter boost, minimum similarity and `-k`. Prints result kind, place, breadcrumb, fused score, dense similarity, URL and a short snippet.

**Why:** separates “did search find the evidence?” from “did the LLM explain it correctly?” The default state comes from the existing chart chapter configuration; CLI search defaults differ from browser All mode.

### 28. [management/commands/kb_status.py](../../knowledge/management/commands/kb_status.py)

**Role:** show source coverage, SQL chunk counts, Qdrant point counts and recent errors.

**Why:** a running web server does not prove content was indexed. If Qdrant is unavailable, it prints a warning and can still show SQL information.

**Limit:** its `in DB` enumeration uses the selected state, but SQL indexed/chunk/status totals and Qdrant point counts are not filtered by that state. In a multi-state index, the columns are not directly comparable as state-specific coverage.

## Migrations

### 29. [migrations/__init__.py](../../knowledge/migrations/__init__.py)

**Role:** empty marker allowing Django to discover migration modules.

### 30. [migrations/0001_initial.py](../../knowledge/migrations/0001_initial.py)

**Role:** schema recipe creating IndexedSource and Chunk, including indexes, relations and defaults. Depends on `home.0002_initial`.

Its header says Django 5.2.3 generated it on **20 October 2026 at 10:32**; that is a file header, not proof the migration was applied to any database.

**Why:** models describe the desired schema; a migration records how a database acquires it. The repository's current ignore rules ignore numbered migration files, so this local file is not automatically included when committing the untracked app.

## Existing tests

### 31. [tests/__init__.py](../../knowledge/tests/__init__.py)

**Role:** empty package marker for the test module.

### 32. [tests/test_text.py](../../knowledge/tests/test_text.py)

**Role:** 11 SimpleTestCase tests for pure text processing.

| Group | Tests cover |
| --- | --- |
| HtmlToTextTests: 4 | Google Docs spans, bullets, Markdown tables, empty/script input |
| ChunkerTests: 4 | Short section, explicit unsplit section, long prose overlap, repeated table header |
| SparseVectorTests: 3 | Determinism/diacritics, stopwords/Devanagari, distinct query weights |

**Verified during this task:** all 11 passed; Django system checks reported no issues.

These tests do not prove Qdrant compatibility, actual index coverage, retrieval quality, live chart accuracy, Gemini behavior, permission isolation or frontend behavior. No new tests or app changes were made for the documentation.

## How to trace one source through the files

```text
apps.py -> sources/__init__.py -> registered chapter adapter
kb_build.py -> chapters.py -> blocks.py -> html.py / charts.py
indexer.prepare_chunks -> chunker.py -> context + hashes + payload
indexer.index_document -> bge.py + sparse.py -> store/qdrant.py
                      -> models.py SQL bookkeeping
later: retrieval.py -> bge.py + sparse.py -> Qdrant -> Hit objects
```

For technologies and competitors, continue with [the technology guide](04-technologies-and-alternatives.md).
