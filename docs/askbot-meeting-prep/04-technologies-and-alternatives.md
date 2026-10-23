# Technologies: what they mean, why they fit, and alternatives

[Reading guide](README.md) · [Architecture](01-architecture-and-working.md) · [Settings](05-settings-and-operations.md)

The implementation details come from the local source. Product capability references below were checked against primary documentation on 21 October 2026. “Why it fits” is design reasoning inferred from the implementation; no comparative benchmark or historical decision record was found. Model names and dependency pins describe this repository, not a claim about the latest or best products.

## 1. Separate the three jobs

| Job                                     | Technology here                                            | What it answers                                       |
| --------------------------------------- | ---------------------------------------------------------- | ----------------------------------------------------- |
| Store authoritative content and records | Django ORM + configured relational database, default MySQL | What content, chart rows, sources and messages exist? |
| Find relevant evidence                  | BGE-M3 + custom sparse vectors + Qdrant                    | Which passages/cards are useful for this question?    |
| Explain the evidence                    | Gemini through Google Gen AI SDK                           | How can this evidence answer the user clearly?        |

A vector database, embedding model and answer-writing model are different components. Buying or replacing one does not automatically replace the other two.

## 2. RAG: Retrieval-Augmented Generation

**Easy meaning:** search the project's reference material before writing an answer. It resembles an open-book answer rather than a memory-only answer. The original RAG research combines a generator with retrieved external information; this project uses that broad pattern, not the original paper's exact training system. [Original RAG paper](https://arxiv.org/abs/2005.11401).

**Why it fits here:** district pages and data can change. We can refresh an index without retraining the answer model, keep page links, and narrow evidence by district/chapter.

**Alternative approaches:**

| Approach                        | Benefit                                          | Tradeoff here                                                                                    |
| ------------------------------- | ------------------------------------------------ | ------------------------------------------------------------------------------------------------ |
| Keyword search + links          | Small/simple; no generated-answer risk           | Visitor must read and combine sources                                                            |
| Entire chapters in every prompt | Fewer retrieval components for tiny content sets | Larger requests, unrelated context, harder scaling                                               |
| Fine-tuning                     | Can teach behavior/style or a specialized task   | Does not replace fresh source lookup or provenance; needs a separate training/evaluation process |
| Current RAG + chart tools       | Search evidence plus live structured values      | More moving parts; errors can occur in retrieval, data querying or generation                    |

We are not training Gemini on the website. We send selected content as context at inference time.

## 3. Qdrant: the detailed explanation

### What is it?

Qdrant is a search database used here to store vector representations and metadata. Its named-vector query API can combine semantic and lexical searches, and RRF merges the ranked lists. [Qdrant hybrid query documentation](https://qdrant.tech/documentation/search/hybrid-queries/).

**Plain example:** “water supplied to farmland” and “irrigation” may refer to a similar subject even without identical wording. Dense vectors help find that connection. A rare festival name may need exact keyword matching too.

### Why it fits this implementation

The actual storage wrapper uses:

1. A dense vector and a sparse vector on each point.
2. Filters for place, app, chapter, kind and source identity.
3. Search result payloads containing source text and deep links.
4. Upsert, payload replacement and deletion for incremental changes.
5. A stable read alias pointing to a versioned collection.
6. A network service that Python can access through qdrant-client.

These requirements explain the choice without claiming it was the only option.

### The vocabulary inside Qdrant

| Term                | Meaning in our project                                                       |
| ------------------- | ---------------------------------------------------------------------------- |
| Collection          | Set of searchable points with compatible vector definitions                  |
| Point               | One chunk's UUID, vectors and payload                                        |
| Named vector        | `dense` or `bm25` field on a point                                       |
| Payload             | Metadata plus source text, URL, title and breadcrumb                         |
| Payload index       | Speeds filtering on selected fields                                          |
| Upsert              | Insert a new point or replace one with the same ID                           |
| Alias               | Stable logical name, default `id_chunks`                                   |
| Physical collection | Versioned target, default `id_chunks_v1`                                   |
| Prefetch            | Retrieve candidates before final fusion                                      |
| RRF                 | Combine results by rank positions rather than adding incompatible raw scores |

Illustrative point, with shortened invented vectors:

```Markdown
id: deterministic UUID
vectors:
  dense: [0.14, -0.08, 0.31, ...]       meaning coordinates
  bm25:
    indices: [hashed word IDs]
    values: [keyword weights]
payload:
  source_key: statistic.chapter:412
  state: maharashtra
  district: gadchiroli
  app: statistic
  kind: chart
  chapter: agriculture
  title: Irrigation
  text: chart description / series / coverage...
  url: page URL with #chart-<slug>
```

### How does vector search work internally?

For dense data, Qdrant supports HNSW, a graph-based nearest-neighbor index. Think of navigating a map of nearby meaning vectors rather than comparing every item one by one. It can also choose a full scan for some small/filtered workloads. Payload indexes support filtered search. Our wrapper does not tune HNSW parameters; actual index use depends on server configuration and dataset conditions. [Qdrant indexing](https://qdrant.tech/documentation/manage-data/indexing/).

Sparse search uses active term IDs and weights. The application creates BM25-style term-frequency weights, and the collection enables Qdrant's IDF modifier. The app then asks Qdrant to fuse dense and sparse candidates.

### What Qdrant does not do here

It does not create the BGE embeddings, write natural-language answers, replace SQL's conversation tables, or act as the authoritative numerical chart database. The application does not use Qdrant-hosted inference: it supplies vectors itself.

### Why an alias?

An alias can let readers keep a stable name while an operator switches between collections. Qdrant supports atomic alias changes. [Collection alias documentation](https://qdrant.tech/documentation/manage-data/collections/#collection-aliases).

**Current implementation caveat:** our ensure_collection call points the alias at the target before the build completes. A fully staged rebuild that populates/validates a new collection and only then switches is not implemented.

### Competitors and realistic tradeoffs

The capability column comes from each project's documentation. The project-fit column is an engineering assessment, not a measured winner.

| Alternative                     | What it offers                                                                                                                                                    | What would change for AskBot                                                                                                                                                                      |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **PostgreSQL + pgvector** | Vector similarity search inside PostgreSQL. [pgvector](https://github.com/pgvector/pgvector)                                                                       | Attractive if the project standardizes on Postgres. Current default is MySQL; hybrid lexical retrieval, metadata and index lifecycle would need an adapted design. Not a drop-in MySQL extension. |
| **Weaviate**              | Hybrid vector and keyword/BM25 search. [Weaviate hybrid search](https://docs.weaviate.io/weaviate/search/hybrid)                                                   | Similar broad use case; evaluate schema, filtering, deployment and operations. Existing Qdrant wrapper/client logic would be replaced.                                                            |
| **Milvus**                | Searches multiple vector fields and combines results, including dense/sparse patterns. [Milvus multi-vector search](https://milvus.io/docs/multi-vector-search.md) | A viable vector-search alternative; compare the desired deployment mode, operational effort and actual workload performance.                                                                      |
| **Pinecone**              | Dense/keyword or sparse hybrid retrieval patterns. [Pinecone hybrid search](https://docs.pinecone.io/guides/search/hybrid-search)                                  | Consider if its service model and current plans fit the organization. Rework storage/filtering/fusion integration and assess data location and recurring costs.                                   |
| **Elasticsearch**         | Combines keyword and semantic search in a broader search platform. [Elastic hybrid search](https://www.elastic.co/docs/solutions/search/hybrid-search)             | Worth evaluating when a larger site-search platform is also required. Would need a different index mapping and query/lifecycle layer.                                                             |
| **FAISS**                 | Library for dense-vector similarity search and clustering. [FAISS repository](https://github.com/facebookresearch/faiss)                                           | Useful for local experiments. The application would need additional persistence, metadata/filtering, sparse fusion and service lifecycle behavior around it.                                      |

**Meeting answer:** “Qdrant fits our dense-plus-keyword retrieval, district metadata filters and incremental indexing needs. Several systems could do this. We have not demonstrated that Qdrant is always fastest or cheapest.”

No current pricing, capacity or SLA comparison was performed.

## 4. BGE-M3 and embeddings

### What is an embedding?

A text embedding is a list of numbers representing features useful for comparing text. A toy two-dimensional picture might place “irrigation” near “water for crops”. The real dimensions are learned features; they are not readable labels such as “agriculture=0.8”.

**BGE-M3** is the configured pretrained embedding model. Its model card describes multilingual retrieval, 1,024-dimensional vectors and up to 8,192 sequence length. Our code uses the dense Sentence Transformers path and configures a lower default maximum of 1,024 input tokens. It does not use all BGE-M3 retrieval modes. [BGE-M3 model card](https://huggingface.co/BAAI/bge-m3).

### Why it fits

- Local inference gives control over where text-to-vector processing runs.
- Multilingual capability is relevant to local terminology and mixed-language content.
- The same model can embed indexed text and questions.
- Existing code wraps it in a small Embedder interface.

These are reasons to evaluate it, not proof that every Indian language or district question retrieves accurately. The project needs its own query set and measurements.

### Sentence Transformers versus BGE versus torch

| Component               | Analogy                       | Job                                                       |
| ----------------------- | ----------------------------- | --------------------------------------------------------- |
| BGE-M3                  | Recipe/learned skill          | Pretrained model weights and architecture                 |
| Sentence Transformers   | Convenient appliance controls | Loads models and exposes encode and normalization options |
| PyTorch                 | Computation engine            | Runs tensor/model operations on CPU or supported GPU      |
| Transformers/tokenizers | Supporting machinery          | Model architecture and text-token handling                |
| Hugging Face Hub/cache  | Model store cupboard          | Downloads/caches model artifacts                          |

The encode interface and normalization options are documented by [Sentence Transformers](https://www.sbert.net/docs/package_reference/sentence_transformer/model.html). The actual device choice in our code uses torch.cuda.is_available.

### Alternatives

A multilingual E5 model is a plausible local alternative. Its input conventions and evaluation characteristics must be respected; switching model weights is not automatically a comparable retrieval result. [Multilingual E5 model card](https://huggingface.co/intfloat/multilingual-e5-large).

Other design choices include a smaller local encoder or a hosted embedding API. Smaller models may reduce memory/latency at a possible quality cost; hosted embedding moves computation off the app server while adding external requests and service cost. Neither is automatically better.

Changing embedding model requires compatible query/document vectors and a deliberate index rebuild; existing vectors cannot simply be mixed with another embedding space.

## 5. Dense, sparse, BM25, IDF and RRF

### Dense means matching meaning

The vector has a fixed length and many nonzero values. Synonyms/paraphrases can match. A weakness is confusing broadly related but factually different passages.

### Sparse means matching active terms

Only encountered term positions carry weights. This helps with district names, years, local terms and specific labels. A weakness is missing a paraphrase with different words.

### BM25-style weighting in this code

A term repeated in a document contributes a saturating frequency weight, adjusted by length:

```text
document weight =
  tf * (K1 + 1)
  -------------------------------
  tf + K1 * (1 - B + B * length / average_length)
```

Here K1 is 1.2, B is 0.75, and average_length is fixed at 250 tokens. Query distinct terms get weight 1. Qdrant IDF makes rarer terms more informative.

**TF:** how often a term appears. **IDF:** how unusual a term is across indexed documents. “District” is common; a distinctive festival term can be more discriminating.

The code calls this BM25-style because its tokenizer, fixed average length and hashed term IDs are custom. It is not BGE-M3 learned sparse inference or a fully language-aware BM25 engine.

### Why hybrid?

“Water for crops” benefits from dense meaning. “Hurda” benefits from the exact name. Combining them can cover both cases.

The app uses RRF: high positions in either/both lists improve combined rank. It does not add raw cosine values to keyword values. Current-chapter boosting and per-source limits happen after fusion in Python. [Qdrant hybrid query behavior](https://qdrant.tech/documentation/search/hybrid-queries/).

### Cosine similarity versus ranking score

For normalized vectors:

```text
cosine_similarity(query, chunk) = sum(query[i] * chunk[i])
```

This compares vector direction. A higher value can indicate semantic relatedness; it is not a correctness probability. RRF score is based on rank positions and cannot be interpreted as a probability either.

Our initial refusal uses the best dense similarity among selected hits. A very distinctive lexical match with weak dense similarity can still be refused on a first question. That is a calibration tradeoff to evaluate.

## 6. Gemini, function calling and provider boundaries

**LLM:** large language model, used here to interpret evidence and write text. **Inference:** running a pretrained model for a new input. **Prompt:** instructions and evidence supplied to that model.

Gemini's function-calling interface can return a structured request to an application-defined function. The application executes the function and sends its result back. [Google function calling documentation](https://ai.google.dev/gemini-api/docs/function-calling).

Our provider supplies the three declared read-only tools. Automatic SDK tool execution is disabled; the orchestrator owns scope checks, execution and loops.

**Why it fits:** a hosted generator avoids operating an answer-generation model server, and structured calls support chart lookups. Why a particular model/account tier was originally selected cannot be established from source alone. No price/quality benchmark was found.

**Competitor example:** Claude also provides structured tool-use interfaces. Replacing Gemini would require an adapter for history, tool schemas/results, errors and usage plus a provider-factory change. It would still need retrieval, chart logic and evaluation. [Claude tool-use documentation](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview).

A self-hosted generator is another architecture option, with model-serving/hardware responsibilities. The current code has only a Gemini adapter and fallbacks within that provider, not cross-vendor failover.

**Fallback:** another configured model is tried after relevant failures. **Timeout:** a limit on one call. **Deadline:** shared remaining budget. **Circuit-breaker-like state:** models recently failing are skipped temporarily in this process. None of these proves a service will always be available.

## 7. Django, SQL, HTML and browser technology

| Technology        | What it does here                                                    | Why it fits this project                                         |
| ----------------- | -------------------------------------------------------------------- | ---------------------------------------------------------------- |
| Python/Django     | Apps, models, admin, migrations, views, URLs, templates and commands | Builds on the existing site and content models                   |
| ORM               | Python model/query interface to relational tables                    | Reuses structured data and configured database access            |
| MySQL default     | Stores original content, index audit rows and chats                  | Existing default backend; Qdrant has a different search job      |
| BeautifulSoup     | Parses HTML into a traversable tree                                  | Handles nested exported/editor markup while preserving structure |
| Plain JavaScript  | Drawer state, Fetch, rendering, source navigation                    | Integrates with server-rendered pages                            |
| CSS               | Layout, colors, responsive behavior and animation                    | Self-contained aid-prefixed component styling                    |
| JSON              | Request bodies, event payloads and flexible model fields             | Structured, widely supported data exchange                       |
| Google Gen AI SDK | Vendor-specific model requests/responses                             | Keeps protocol details in one adapter                            |
| httpx             | HTTP exception handling used by provider                             | Recognizes timeout failures from model calls                     |
| python-dotenv     | Load environment variables from the local .env file                  | Configuration without embedding actual credentials in app logic  |

BeautifulSoup is an HTML/XML parsing library; our implementation uses its standard HTML parser and a custom tree walker. [BeautifulSoup documentation](https://www.crummy.com/software/BeautifulSoup/bs4/doc/).

Framework alternatives such as Flask/FastAPI, a separate React frontend, or an HTML parser such as lxml could serve related roles. Replacing the existing Django integration would create migration/integration work; these files contain no evidence that such alternatives were compared. A parser alternative would still need our structure-preserving extraction rules.

## 8. SSE, Fetch and sessionStorage

**SSE:** text event frames sent from server to browser over an HTTP response, using event/data lines separated by blank lines. [SSE format and behavior](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events).

This app uses Fetch POST plus a response reader to parse SSE. That supports a JSON question and CSRF header. It does not use EventSource, WebSockets or a token-streaming Gemini call.

**Why it fits:** a question travels once from browser to server, then progress and answer events return. Bidirectional WebSocket infrastructure is unnecessary for the behavior currently implemented.

| Alternative              | Tradeoff                                                                                       |
| ------------------------ | ---------------------------------------------------------------------------------------------- |
| One normal JSON response | Simplest, but no incremental progress before completion                                        |
| Polling                  | Can expose progress, but needs repeated requests and job-state storage                         |
| WebSockets               | Useful for sustained bidirectional communication; adds a different connection/server lifecycle |
| Current streaming POST   | Progress over HTTP; needs proxy/worker behavior verified                                       |

Django's StreamingHttpResponse supports streaming content; the effect on worker capacity depends on deployment mode. [Django response documentation](https://docs.djangoproject.com/en/5.2/ref/request-response/#streaminghttpresponse-objects).

**sessionStorage:** browser-side per-tab session state for the transcript, conversation ID, scope and panel position. It is not the authoritative server message history, a cache shared by users, or an authentication mechanism.

## 9. Other terms you may hear

| Term                    | Easy meaning                                                      | Where used                                      |
| ----------------------- | ----------------------------------------------------------------- | ----------------------------------------------- |
| App                     | Logical Django feature package                                    | assistant and knowledge                         |
| Adapter                 | Translator between interfaces/formats                             | Source adapters and Gemini wrapper              |
| Protocol                | Expected Python interface                                         | Embedder                                        |
| Dataclass               | Small typed data container                                        | Section, Document, Source, Hit, Turn            |
| Polymorphic block       | Related content records whose concrete types differ               | Chapter headings/paragraphs/charts              |
| Slug                    | URL-friendly identifier                                           | District/chapter/chart lookup                   |
| Breadcrumb              | Heading/location trail                                            | Embedding context and source labels             |
| Anchor/deep link        | URL fragment pointing to a page element                           | #block-PK / #chart-slug                         |
| UUID                    | Large identifier                                                  | Conversation and point identity                 |
| UUIDv5                  | Deterministic UUID from a namespace and name                      | Stable chunk point IDs                          |
| SHA-256 hash            | Fingerprint of exact input content                                | Detect embedding/payload changes                |
| CRC32 hash              | Fast word-to-integer mapping here                                 | Sparse term IDs; not a security hash            |
| Idempotent operation    | Repeating has the intended same final effect                      | Stable-ID upserts help retry behavior           |
| Transaction             | All-or-nothing changes within one database                        | SQL index bookkeeping                           |
| FK / cascade / SET_NULL | Relations and deletion rules                                      | Source/chunk and conversation/message models    |
| Migration               | Versioned database schema recipe                                  | Both apps' 0001_initial files                   |
| Token                   | Model input/output unit, not always a word                        | Chunk sizing, input limit, provider usage       |
| Context window          | Input the model can consider for a request                        | Sources, history, instructions and tool results |
| Normalization           | Rescale vectors or standardize text                               | Dense unit vectors; whitespace/name cleaning    |
| CPU / GPU / CUDA        | General processor / parallel processor / NVIDIA compute interface | Local embedding execution                       |
| RAM / VRAM              | CPU memory / GPU memory                                           | Model and inference memory                      |
| FP32 / FP16             | Full/half precision numeric formats                               | Embedding computation settings                  |
| Batch size              | How many texts encoded together                                   | Speed versus memory tradeoff                    |
| Lazy loading            | Load an expensive resource only when needed                       | Embedding model and Qdrant client               |
| Singleton per process   | Reuse one object in each running process                          | Embedder/client caches                          |
| Thread / lock / daemon  | Concurrent work / coordination / exits with process               | Dev warm-up and initialization                  |
| CSRF                    | Protection against cross-site request forgery                     | Django middleware and request header            |
| Escaping / XSS          | Treat text safely versus executable page markup                   | Browser answer rendering                        |
| Latency                 | Time to complete a response                                       | Message latency_ms                              |
| Rate limit / 429        | Service quota/rate refusal                                        | Gemini fallback logic                           |
| Hallucination           | Plausible but unsupported generated claim                         | Reason for evidence, tools and validation       |
| Grounding               | Connecting answer to supplied evidence                            | Registry/citation heuristic                     |
| Reranker                | Extra model/scoring stage after retrieval                         | No neural reranker implemented here             |
| ETL                     | Extract, transform, load                                          | Rough description of index-building pipeline    |
| Dependency pin          | Exact package version recorded for installation                   | requirements files                              |

CSRF protection does not establish conversation ownership. The feature flag, staff access, scope, CSRF and UUIDs solve different problems. [Django CSRF reference](https://docs.djangoproject.com/en/5.2/ref/csrf/).

## 10. Dependency scope and things not implemented

Relevant repository pins include Django 5.2.3, qdrant-client 1.19.1, google-genai 2.31.0, httpx 0.28.1, beautifulsoup4 4.13.4 and python-dotenv 1.1.1. The separate ML file records sentence-transformers 6.1.0, transformers 5.20.2, tokenizers 0.23.3 and huggingface-hub 1.33.0, with platform-specific torch instructions.

These are repository-declared values. This documentation did not install/upgrade packages, verify all pins in a clean environment, or determine the live Qdrant server version.

Supporting packages in the broad requirements file, such as HTTP, validation, auth and serialization libraries, can be indirect SDK dependencies. Their presence does not mean the application directly calls each one.

These two apps contain no LangChain/LlamaIndex orchestration, Redis cache, Celery worker, automatic training pipeline, image OCR, web search or graph database. A custom short tool loop fits the current three tools, but that is an architectural inference, not a recorded rejection of every framework.

## How to justify choices responsibly

Say: “This component meets these requirements, and here are the tradeoffs.”

For stronger future claims, compare candidates using actual district questions, languages, exact-name queries, chart lookups, retrieval Recall@k, citation support, numerical correctness, latency under concurrency and total operating cost. Those measurements are proposed work, not completed results.
