# AskBot settings and operations

[Reading guide](README.md) · [Architecture](01-architecture-and-working.md) · [Implementation status](06-meeting-notes-and-status.md)

This reference covers settings relevant to the two apps. It intentionally omits unrelated project settings and real credential values. Defaults below come from [Chronical/settings.py](../../Chronical/settings.py), not from a live environment inspection. Actual deployment environment variables may override them.

## 1. How configuration reaches the apps

```text
Environment variables / local .env
             |
Chronical/settings.py
   +-- INSTALLED_APPS: knowledge, assistant
   +-- KNOWLEDGE dictionary
   +-- ASSISTANT dictionary
             |
Django settings object
   +-- knowledge embedder/store/indexer
   +-- assistant view/orchestrator/provider/tag
```

At startup, `load_dotenv(BASE_DIR / '.env')` loads local environment configuration. `os.getenv` reads string values; settings code converts selected values to booleans, integers, floats or a model-name list.

Do not treat a default as proof of the running service's configuration. The real .env contents were not copied into these documents.

## 2. Registering the apps

`INSTALLED_APPS` contains `knowledge` and `assistant`. This makes Django discover their models, admin registrations, commands, migrations, templates, template-tag library and static assets.

- KnowledgeConfig.ready registers the source adapters.
- AssistantConfig.ready can start embedding warm-up for the development server.
- Neither hook automatically refreshes the search index after content editing.

The new settings blocks are at the end of the file; existing template/static/session/CSRF/database settings are shared infrastructure.

## 3. Every KNOWLEDGE setting

| Dictionary key | Environment variable | Code default | Used by / role | Why and main tradeoff |
| --- | --- | --- | --- | --- |
| `QDRANT_URL` | `QDRANT_URL` | `http://127.0.0.1:6333` | store.get_client | Address of a separately running Qdrant service. Loopback means the same host/network context as Django, not automatically the developer's laptop from a remote server. |
| `QDRANT_API_KEY` | `QDRANT_API_KEY` | None | QdrantClient authentication | Allows an authenticated deployment; absent/empty becomes None. Whether a key is required depends on server setup. |
| `COLLECTION_ALIAS` | `KB_COLLECTION_ALIAS` | `id_chunks` | Reads/counts and physical name generation | Stable logical read name. Separate from the physical collection. |
| `COLLECTION_VERSION` | `KB_COLLECTION_VERSION` | `v1` | collection_name | Produces `id_chunks_v1`. Useful naming for index changes, but a safe version migration requires more than changing this variable. |
| `EMBED_MODEL` | `KB_EMBED_MODEL` | `BAAI/bge-m3` | Embedder, chunk embedding hashes and index metadata | Defines embedding space. Documents and queries need compatible vectors; changing it requires rebuilding. |
| `EMBED_DEVICE` | `KB_EMBED_DEVICE` | `auto` | SentenceTransformerEmbedder | Auto chooses CUDA when available, otherwise CPU. Explicit cpu/cuda lets the operator select hardware. |
| `EMBED_BATCH_SIZE` | `KB_EMBED_BATCH_SIZE` | 8 | model.encode | Larger batches can increase throughput and memory usage. Mainly valuable during indexing many chunks. |
| `EMBED_MAX_LENGTH` | `KB_EMBED_MAX_LENGTH` | 1024 | model.max_seq_length | Caps embedding input length. Lower can reduce work; truncation can remove evidence, especially with long unsplit sections/context. |
| `EMBED_FP16` | `KB_EMBED_FP16` | false | model.half when device is cuda | Optional half precision. Hardware-dependent performance/memory/quality tradeoff; not automatically faster. |

The standard BGE-M3 dense output is 1,024 dimensions; this is distinct from the 1,024-token input-length setting. The runtime reads the model's reported dimension when creating a new collection.

The existing settings comment describes a particular GPU's FP16 behavior. That comment is not a benchmark reproduced by this task and should not be generalized to every GPU.

### Collection-version caution

The indexer decides which vectors already exist by SQL Chunk IDs, without storing a collection version per chunk. Simply changing v1 to v2 can create an empty collection and skip vectors SQL considers unchanged. Also, the alias is assigned before the command finishes indexing.

A complete safe versioned rebuild needs explicit population, validation and cutover logic. That is proposed work, not a behavior guaranteed by these settings.

## 4. Every ASSISTANT setting

| Dictionary key | Environment variable | Code default | Consumer / purpose |
| --- | --- | --- | --- |
| `ENABLED` | `ASSISTANT_ENABLED` | true | assistant_enabled; controls endpoint/tag availability and dev warm-up |
| `AUDIENCE` | `ASSISTANT_AUDIENCE` | `public` | assistant_enabled; exact value staff requires request.user.is_staff |
| `GEMINI_API_KEY` | `GEMINI_API_KEY` | empty string | Provider authentication; value is whitespace/quote stripped |
| `LLM_MODEL` | `ASSISTANT_LLM_MODEL` | `gemini-3.5-flash-lite` | Primary model string passed to provider |
| `LLM_FALLBACK_MODELS` | `ASSISTANT_LLM_FALLBACK_MODELS` | `gemini-3.1-flash-lite,gemini-3.5-flash` | Comma-split, stripped list tried after eligible failures |
| `LLM_THINKING_LEVEL` | `ASSISTANT_LLM_THINKING_LEVEL` | None | Optional ThinkingConfig; only sent when truthy |
| `LLM_TIMEOUT_SECONDS` | `ASSISTANT_LLM_TIMEOUT_SECONDS` | 25 | Limit for an individual model HTTP call, further capped by remaining budget |
| `MAX_ANSWER_SECONDS` | `ASSISTANT_MAX_ANSWER_SECONDS` | 60 | Deadline created by orchestrator and passed to provider |
| `MIN_SIMILARITY` | `ASSISTANT_MIN_SIMILARITY` | 0.45 | Best-hit dense similarity gate for a first question |
| `MAX_TOOL_ROUNDS` | No env lookup implemented | 4 | Orchestrator tool-loop round limit |
| `HISTORY_TURNS` | No env lookup implemented | 6 | History helper's completed-pair target |

These model identifiers are **literal repository defaults**. This task did not check their availability for the configured account or send a Gemini request. Do not present them as an independently recommended current model list.

### Behavior details worth remembering

- Boolean parsing accepts a string whose lowercase form is exactly true; it does not interpret “yes” or “1” as true.
- AUDIENCE is not an enum validation layer: only the exact string staff triggers the staff check. Public is the intended other value.
- Fallback entries are split on commas, stripped and empty entries removed.
- API key missing: GeminiProvider raises an understandable configuration error when a model call is attempted.
- MIN_SIMILARITY is a relevance heuristic, not a confidence percentage and not a universal similarity threshold.
- MAX_ANSWER_SECONDS is not a hard timeout around every SQL, model-load, Qdrant or tool operation.
- MAX_TOOL_ROUNDS counts rounds, not individual calls.
- HISTORY_TURNS limits model history selection; it does not delete old database messages.
- Setting environment variables named ASSISTANT_MAX_TOOL_ROUNDS or ASSISTANT_HISTORY_TURNS would do nothing under the present code.
- Bad numeric environment values can fail settings import during startup; these settings do not add a separate validation framework.
- Cached model/client objects live per process. Restart relevant processes after configuration changes; a changed file does not automatically reconfigure every running worker.

## 5. Other existing settings these apps depend on

| Existing setting/infrastructure | Relevance |
| --- | --- |
| `DATABASES` | Original content, chart rows, SQL index audit records and conversations/messages |
| DEBUG database branch | Uses the existing local MySQL configuration |
| Non-DEBUG database branch | Reads DB_ENGINE/NAME/USER/PASSWORD/HOST/PORT; default engine remains MySQL |
| SessionMiddleware | Exposes request.session; existing view stores its key if present |
| AuthenticationMiddleware | Supplies request.user for staff-audience checks |
| CsrfViewMiddleware | Checks the browser POST's CSRF token |
| TEMPLATES with APP_DIRS | Finds assistant/_drawer.html and app template tags |
| Request context processor | Makes request available to the inclusion tag |
| django.contrib.staticfiles | Finds ask.css, ask.js and shared image assets |
| STATIC_URL/ROOT and WhiteNoise setup | Existing path for serving/collecting frontend assets |
| Root URL configuration | Includes assistant.urls under api/assistant/ |

The database configuration contains unrelated historical alternatives/comments; they are not evidence these apps run on several databases simultaneously. The SQL index and chat records use the configured default connection.

CSRF verifies a request-origin/token property, while staff access checks a user property. Neither currently binds a supplied conversation UUID to its owner. That is a separate missing check documented in [status](06-meeting-notes-and-status.md).

## 6. Configuration example, for understanding only

This is an example of variable names and intent, not a dump of the project's .env and not a change made by this task:

```dotenv
QDRANT_URL=http://127.0.0.1:6333
KB_COLLECTION_ALIAS=id_chunks
KB_COLLECTION_VERSION=v1
KB_EMBED_MODEL=BAAI/bge-m3
KB_EMBED_DEVICE=auto
KB_EMBED_BATCH_SIZE=8
KB_EMBED_MAX_LENGTH=1024
KB_EMBED_FP16=false

ASSISTANT_ENABLED=true
ASSISTANT_AUDIENCE=staff
GEMINI_API_KEY=<configured-on-server>
ASSISTANT_LLM_MODEL=<model-available-to-your-account>
ASSISTANT_LLM_FALLBACK_MODELS=<fallback-1>,<fallback-2>
ASSISTANT_LLM_TIMEOUT_SECONDS=25
ASSISTANT_MAX_ANSWER_SECONDS=60
ASSISTANT_MIN_SIMILARITY=0.45
```

The staff value above illustrates a controlled demo; it does not change the code default public. A Qdrant API key and thinking-level value may be supplied if the actual service/model requires them. Credentials belong in the deployment's configuration, not in meeting notes or browser JavaScript.

## 7. Dependencies: where they are needed

| Runtime location | Needed components |
| --- | --- |
| Index build process | Django/database access, parsing code, Qdrant client/service, local embedding model and ML stack |
| Web answer process | Django/database access, Qdrant client/service, **local query embedding model and ML stack**, Gemini SDK/API access |
| Browser | Rendered drawer, CSS, JavaScript, same-origin endpoint/session/CSRF |
| Original chart data | Existing model registry, chart templates, numerical tables and chart service |

The header in requirements-ml.txt emphasizes the build machine and a later worker/embedding server. **Current implementation also imports the local embedder during retrieval**, so web workers need that stack or a future remote-embedding adaptation. No remote embedding service is implemented in these apps.

Torch platform instructions are comments in requirements-ml.txt; torch is not included as a direct pin line in that file. A clean installation should follow and validate the actual target platform. No dependency installation was performed during this task.

## 8. Operational sequence, as a plan

The steps below explain normal preparation. They were not all executed during this documentation task.

1. Confirm the existing site's relational database and content are accessible.
2. Install the base and platform-compatible ML dependencies in the intended environment.
3. Run/provide a reachable Qdrant service with persistent storage.
4. Set server-side model/service configuration and verify provider access.
5. Ensure both apps' migrations are available and applied in the intended database.
6. Dry-run a small content slice to inspect extraction diagnostics.
7. Build that slice normally, then inspect status and retrieval.
8. Build the intended full coverage and test real questions.
9. Validate browser behavior, deployment streaming, permissions and numerical outputs before claiming production readiness.

### Commands useful for explanation and diagnosis

Run from repository root with the intended environment. These are reference commands; only the existing test command was executed for this task.

```powershell
# Check intended schema operations without applying them
.\venv\Scripts\python.exe -B manage.py migrate --plan

# Extract and prepare a limited sample without index writes
.\venv\Scripts\python.exe -B manage.py kb_build --state maharashtra --district gadchiroli --limit 2 --dry-run

# Read coverage and error reports
.\venv\Scripts\python.exe -B manage.py kb_status --state maharashtra

# Inspect retrieval without a Gemini call
.\venv\Scripts\python.exe -B manage.py kb_search "irrigated area" --state maharashtra --district gadchiroli -k 8

# Existing pure text-processing tests
.\venv\Scripts\python.exe -B manage.py test knowledge.tests.test_text --noinput
```

An ordinary build writes Qdrant and SQL:

```powershell
.\venv\Scripts\python.exe -B manage.py kb_build --state maharashtra --district gadchiroli
```

Remove the district argument to cover the selected state. `--source statistic.chapter` limits source type; repeat the source argument for more than one type. District/state slugs must exist locally.

Do not treat `--recreate` as an ordinary refresh option. Its code clears all SQL IndexedSource rows and recreates the configured collection, then only rebuilds the selected scope. The normal incremental command is the refresh path. No build, recreate, schema migration or external service mutation was run for this documentation task.

## 9. Failure diagnosis

| Symptom | Likely layer | First useful check |
| --- | --- | --- |
| Drawer absent | Feature audience, tag inclusion, request context | ENABLED/AUDIENCE and page integration |
| Endpoint 403 | Feature/staff gate or Django CSRF | Access settings, request user and token/header |
| Unknown state / empty question | Request validation | Context slugs and request body |
| First question slow | Cold embedder, hardware, model download | Model process logs/cache/device |
| Search fails | Qdrant connection/collection or local embedder | Reachability, alias, dependencies and model compatibility |
| Many “not covered” answers | Missing index, weak retrieval or threshold | kb_search scores and actual source coverage |
| Sources found but no answer | Gemini key/model/limit/timeout | Provider logs and configured account access |
| No chart found | Unsupported/missing model or no district data | kb_build diagnostics, chart template/card coverage |
| Incorrect aggregate | Chart metadata, breakdown/Total rules, data quality | Compare tool result with authoritative rows |
| Ranking has fewer districts | Missing data at selected year | districts_with_data, requested year and chart state |
| Progress appears all at once | Deployment buffering | Proxy/worker streaming behavior |
| SQL counts and points disagree | Partial update or index lifecycle issue | Status reports plus collection/version/bookkeeping |
| State coverage columns look odd | kb_status scope mismatch | Selected-state in-DB count versus global indexed/point counts |
| Conversation leaks across supplied IDs | Ownership check missing | views._conversation, not CSRF/model settings |

## 10. Verification performed here

The existing text suite passed 11 tests, and Django system checks reported no issues. That run did not build an index or call Gemini.

Not verified here: migration application, Qdrant server version/health, index size/coverage, actual .env values, API availability, deployment capacity, browser rendering or real question accuracy. These are specific remaining evidence needs, not claims that the implementation failed.
