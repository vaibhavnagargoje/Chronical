# Meeting notes, implementation recap and next-step plan

[Reading guide](README.md) · [Architecture](01-architecture-and-working.md) · [Settings](05-settings-and-operations.md)

Prepared 21 October 2026 for the 22 October meeting (India time).

## 1. A 60-second explanation

> We added an Ask IndianDistricts assistant around the existing website content. The knowledge app reads culture/statistics chapters, profiles and glossary terms, cleans and splits them, and builds a searchable index. It combines a local BGE-M3 meaning vector with keyword vectors in Qdrant. The assistant receives the visitor's question and page context, retrieves evidence, and asks Gemini to write a short cited answer. For numbers, it can query the existing chart data through controlled Python tools. Conversations and diagnostics are stored in the normal relational database. The implementation exists locally; production readiness and real-answer quality still require live validation.

## 2. A five-minute presentation plan

| Time       | What to explain                                                        | Example / document            |
| ---------- | ---------------------------------------------------------------------- | ----------------------------- |
| 0:00–0:45 | Problem: users do not know which page/chart answers a question         | Agriculture trend question    |
| 0:45–1:30 | Two apps and three jobs: SQL storage, Qdrant retrieval, Gemini writing | README component table        |
| 1:30–2:15 | Indexing: adapters, cleaning, chunks, vectors, incremental update      | Architecture indexing diagram |
| 2:15–3:00 | Answering: scope, retrieval, optional tools, citations                 | Architecture sequence diagram |
| 3:00–3:45 | Why Qdrant + hybrid search + chart tools                               | Technology guide              |
| 3:45–4:30 | What is implemented and what is verified                               | Tables below                  |
| 4:30–5:00 | Main follow-up work and how to evaluate it                             | Proposed next steps           |

## 3. What is implemented in the current files?

These are **source-supported implementation milestones**, not a reconstructed chronological transcript of an earlier coding session.

| Area                  | Present behavior                                                                                   | Evidence                             |
| --------------------- | -------------------------------------------------------------------------------------------------- | ------------------------------------ |
| App registration      | Django includes knowledge and assistant                                                            | Chronical/settings.py                |
| Content adapters      | Culture chapters, statistics chapters, district profiles, glossary/default/contextual definitions  | knowledge/sources                    |
| Structured extraction | Headings, cleaned prose, image captions, supported dynamic chart descriptions                      | blocks.py, html.py, charts.py        |
| Chunking              | Approximate sizes, prose overlap, table header preservation                                        | text/chunker.py                      |
| Dense retrieval       | Local normalized embeddings; CPU/CUDA selection and optional FP16                                  | embedding/bge.py                     |
| Keyword retrieval     | Custom BM25-style hashed sparse terms with IDF in Qdrant                                           | embedding/sparse.py, store/qdrant.py |
| Search storage        | Dense+sparse points, metadata filters, alias/version naming                                        | store/qdrant.py                      |
| Incremental build     | Stable IDs, reuse vectors, replace payloads and remove disappeared chunks within processed sources | indexer.py                           |
| Operator commands     | Build/dry-run, search and status diagnostics                                                       | management/commands                  |
| Knowledge inspection  | SQL source/chunk audit models and admin screens                                                    | knowledge/models.py, admin.py        |
| Chat persistence      | Conversations and messages with context, model, citations, tools, timing and errors                | assistant/models.py                  |
| Chat endpoint         | POST route and SSE events                                                                          | assistant/urls.py, views.py          |
| Page-aware scope      | District/All mode, named-district checks and aliases                                               | assistant/scope.py                   |
| Model rules           | Source-only prompt, chart-tool instruction, brief answer and follow-ups                            | prompts.py                           |
| Controlled tools      | More search, chart values and state-specific rankings                                              | tools.py                             |
| Provider integration  | Gemini SDK, model fallback, deadline-aware calls and process-local unhealthy state                 | llm/gemini.py                        |
| Citation handling     | Per-answer source IDs and removal of unknown IDs                                                   | sources.py, grounding.py             |
| UI                    | Reusable drawer, source cards, citation navigation, starter/follow-up questions, retry, new chat   | template/tag/static files            |
| Continuity            | Per-tab browser state and server history across pages                                              | ask.js, views.py                     |
| Existing tests        | Eleven HTML/chunk/sparse-vector tests                                                              | knowledge/tests/test_text.py         |

### Configuration/integration visible in the working-tree diff

At review time, Git showed both app directories and requirements-ml.txt as untracked. The relevant tracked differences against HEAD included:

- Adding both apps and their configuration dictionaries to settings.py.
- Mounting assistant URLs under /api/assistant/.
- Adding the reusable drawer to the home page, state page, district page and culture/statistics chapter pages.
- Adding stable block anchors in both chapter templates and a chart-slug anchor in the statistics chapter template.
- Adding/changing dependency pins in requirements.txt.

The untracked chart service under charthandler/services is an integration dependency: it supplies numerical querying and aggregation behavior called by assistant tools. It was read to understand that interface; this guide does not expand into a file-by-file review of that app.

The current HEAD at inspection was **c91309f**, dated **19 October 2026**, with message “deleted unsed files form charthandler”. Both app initial migration headers are dated **20 October 2026**. These facts do not prove when every file was authored, whether the migrations ran, or what was said in a previous conversation.

Both numbered initial migrations exist locally but match the repository's migration ignore rule. An ordinary commit of the app folders may therefore omit their schema recipes unless that is deliberately handled later.

## 4. What happened in this documentation session?

1. Read the complete 55-file non-cache inventory: 32 knowledge files and 23 assistant files, including ignored local migrations and empty package markers.
2. Read AskBot settings, relevant working-tree diffs, requirements and chart-service interface.
3. Checked primary documentation for Qdrant, BGE-M3, Gemini function calling, competing search systems, RAG and supporting components.
4. Ran the existing text-processing suite: **11 passed**, with **no Django system-check issues**.
5. Created this seven-file Markdown preparation pack with diagrams, examples, a glossary, alternatives, settings and a reading/presentation plan.
6. Checked source preservation, coverage and local Markdown links; see final verification record below.

This task did not implement new AskBot behavior, install packages, build/recreate Qdrant collections, apply migrations, call Gemini, launch a browser demo, commit changes or deploy anything.

## 5. Verified versus still unverified

| Claim                                                  | Evidence in this task                                    |
| ------------------------------------------------------ | -------------------------------------------------------- |
| Source code contains the described pipeline            | Full static review of both apps and related settings     |
| Existing text-processing tests pass                    | 11 tests passed in the current venv                      |
| Django detects no system-check issues in that test run | Test command output                                      |
| Live index coverage and point counts                   | Not checked against a running Qdrant/index               |
| Gemini model availability/key/quota                    | No API call made                                         |
| Real numerical/answer correctness                      | No live end-to-end dataset evaluation performed          |
| Migrations applied to current/deployed DB              | Migration files inspected; application state not queried |
| Browser appearance, mobile behavior and navigation     | Source inspected; browser not exercised                  |
| Production deployment and throughput                   | Not checked                                              |
| Best vendor/model/lowest cost                          | No benchmark or current pricing comparison performed     |

Do not equate Django's system check with a complete security, performance or answer-quality audit.

## 6. Current limits that matter technically

These are observations from the code. They were documented, not changed.

| Observation                                                                              | Practical implication                                                                           |
| ---------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| Conversation UUID lookup has no session/user ownership filter                            | A valid supplied UUID can reuse that conversation; UUID randomness is not authorization         |
| No rate limiting/retention policy in these apps                                          | Public use needs deliberate traffic/cost and stored-message policy work                         |
| Citation check validates IDs, not factual entailment                                     | A known citation does not certify every claim; uncited output can still be shown with a warning |
| Numerical-tool usage is requested in the prompt                                          | The pipeline does not structurally reject every numerical answer that skipped a tool            |
| No automatic indexing trigger/worker                                                     | Edited text/cards can remain stale until the command is run                                     |
| Deleted original sources may disappear from enumeration                                  | The normal build can leave stale points; no full deleted-source reconciliation exists           |
| SQL/Qdrant are not one transaction                                                       | Partial updates need retry/reconciliation; existing SQL IDs do not prove Qdrant point presence  |
| SQL bookkeeping is not collection-version scoped                                         | Changing collection version alone can skip needed embeddings                                    |
| Alias is assigned before build completion                                                | Current command does not guarantee populated/validated rebuild cutover                          |
| Recreate clears all SQL index records/configured collection then rebuilds selected scope | It can remove coverage beyond the selected state/district                                       |
| kb_status mixes selected-state source enumeration with global counts                     | Its columns need interpretation for multi-state data                                            |
| Model is loaded in each Python process and also needed for query search                  | Web memory/latency depend on worker count and hardware                                          |
| Warm-up targets runserver only                                                           | Production workers can still have cold-start delays                                             |
| Model deadline does not forcibly cancel every stage                                      | Total observed answer time can exceed the nominal model budget                                  |
| All retrieval crosses states; rankings use one chart's state                             | “All” search and chart ranking are different scope operations                                 |
| Global district-name map can collide and normalizes ASCII names                          | Same-name places/non-Latin spellings need stronger resolution                                   |
| Chart values use metadata/heuristic aggregation                                          | Authoritative rows, units, Total rows and non-additive measures need evaluation                 |
| Tool results are rounded and limited to last 70 points per series                        | Long historical coverage/precision can be shortened                                             |
| Ranking defaults to newest available year across data                                    | Not every district necessarily has data in that year                                            |
| No neural reranker, formal answer verifier or assistant test suite                       | Those capabilities should not be presented as delivered                                         |
| Prompt version is a constant, token counts are transient                                 | Logs do not yet provide complete prompt/usage accounting                                        |

Also, short source-text limits can hide part of a long chunk: initial prompt sources use up to 1,500 characters and tool search text uses up to 1,200. This keeps requests smaller but can omit relevant detail.

## 7. Proposed next-step plan

This is a discussion plan, not code changed by the documentation task.

### Stage A: Establish a reproducible working baseline

- Ensure schema migrations can be delivered and applied reproducibly.
- Confirm intended configuration, Qdrant server compatibility, aliases, model account access and ML dependencies on the answer server.
- Index a controlled sample; compare SQL records, point presence and search output.
- Record real coverage counts and errors rather than estimating them.

### Stage B: Tighten correctness and isolation

- Bind conversation reuse to the intended session/user and handle invalid context explicitly.
- Define public traffic limits and message-retention expectations.
- Evaluate citation support and numerical-tool compliance; add enforcement where needed.
- Add authoritative fixture/data checks for chart Total rows, repeated values, percentages and ranking-year coverage.

### Stage C: Improve index lifecycle

- Reconcile deleted sources and missing Qdrant points.
- Make collection/version bookkeeping explicit.
- Build a staged populate/validate/cutover process before claiming seamless rebuilds.
- Add automatic refresh only after defining ownership, retries and failure visibility.

### Stage D: Measure quality and operation

- Create representative district questions, including aliases, mixed language, uncovered topics, comparisons and follow-ups.
- Measure retrieval hit rate/Recall@k, source support, numeric accuracy and refusal behavior.
- Measure cold/warm latency, memory per worker, concurrency and provider costs.
- Exercise the UI across pages/mobile, streaming proxies and service failures.
- Use those measurements to decide whether to change encoder, thresholds, search system or provider.

Suggested integration tests should validate behavior, not merely repeat implementation: cross-session conversation rejection, missing-vector recovery, deleted-source cleanup, chart non-additive handling, same-year ranking coverage and unsupported-claim behavior.

## 8. Likely meeting questions and clear answers

### What did we build?

“A page-aware district assistant with a knowledge-index pipeline, hybrid retrieval, a Gemini answer layer, chart-query tools, source links and conversation logging.”

### Why two apps?

“Knowledge prepares/searches evidence. Assistant manages the conversation and answer. That boundary lets us change sources/search independently of the chat interface and model provider.”

### Why Qdrant?

“It fits our dense-plus-keyword search, metadata filtering, incremental updates and stable collection naming. It is one reasonable choice among alternatives; we have not proved a universal performance or price advantage.”

### Why keep MySQL as well?

“SQL remains the source of truth for website data and stores index audit/chat records. Qdrant is a specialized derived search index. Their roles are different.”

### Is Qdrant the AI model?

“No. BGE-M3 converts text into vectors; Qdrant searches vectors; Gemini generates the final language.”

### Why BGE-M3?

“It offers a local multilingual embedding path that suits mixed terminology. We need project-specific evaluation before claiming it is better than another encoder.”

### Are we training the AI?

“No. We run pretrained models. Indexing creates vectors; RAG supplies relevant content at question time. Neither operation is fine-tuning.”

### Why combine keyword and meaning search?

“Meaning search catches paraphrases; keyword search catches distinctive names and terms. RRF combines their rankings.”

### Is 0.45 a 45% confidence score?

“No. It is a dense-similarity cutoff used as a heuristic on first questions. It needs calibration against real queries.”

### How do we get correct numbers?

“The model can call a restricted chart tool that reads database-backed values with units, years, filters and aggregation rules. It does not directly write SQL. The rules and final explanation still need numerical validation.”

### Why not embed every chart row?

“The index's chart card helps discover the right chart. Reading structured values on demand preserves filtering and avoids making a text index the authoritative number source.”

### Is everything live after content is edited?

“Chart tool values are read when requested. Text and chart descriptions are snapshots until indexing is refreshed. Automatic refresh is not implemented here.”

### Does a source citation guarantee correctness?

“No. It guarantees only that the ID belongs to evidence provided in this answer's registry. It does not prove that each sentence is entailed by that evidence.”

### Can the assistant invent an outside answer?

“The prompt forbids outside knowledge and the first-question gate can refuse weak evidence. Those reduce risk but do not guarantee compliance. The current grounding check is lightweight.”

### What happens when Gemini is busy?

“Eligible server/timeouts/limit failures can move to configured fallback models within a shared budget. Recent unhealthy models are skipped temporarily in that process. Some client errors stop with a plain message.”

### Is the answer streamed word by word?

“No. The HTTP stream sends progress and then a complete answer event. Current Gemini calls are synchronous generate_content requests.”

### What does All mean?

“Retrieval across all indexed states. A ranking applies to the selected chart's state. A state landing page does not currently impose a state-only retrieval filter.”

### Can users ask comparisons in District mode?

“Yes, if they explicitly name another resolvable district within that page's state. Otherwise they should name the district or use All.”

### Can we replace Gemini or Qdrant?

“Yes, with engineering work. The LLM contract isolates much of provider logic, and the storage wrapper isolates Qdrant. Tool schemas, error handling, vector compatibility, filters and rebuild behavior still need adaptation/testing.”

### Does it work offline?

“Embedding can run locally once weights are cached, and Qdrant may be local. Generation currently calls Gemini externally, so the complete assistant is not offline.”

### What has actually been tested?

“Eleven existing tests for HTML cleaning, chunking and sparse vectors passed. Live provider, vector search, charts, permissions and browser end-to-end behavior were not validated in this documentation task.”

### Is it ready for production?

“The implementation is present. I would avoid claiming production-ready until isolation, index lifecycle, live end-to-end behavior, capacity and accuracy have evidence.”

## 9. Capacity and cost talking points

Do not invent an operating budget. Relevant drivers are:

- Number/length of chunks and how often content changes.
- Embedding CPU/GPU time, model memory and per-worker duplication.
- Qdrant vectors, sparse terms, payload, indexes, storage and service operation.
- Number of model requests per answer, context/history sizes and retries.
- SQL message growth and retention.
- Concurrent streamed requests and worker/proxy behavior.

A simple arithmetic example: a 1,024-dimensional float32 dense vector is 1,024 × 4 = **4,096 bytes** before metadata, sparse vectors, graph/index structures, SQL duplication or service overhead. This is not a complete memory estimate.

Incremental indexing reduces repeated embedding work. The initial refusal gate can avoid a model request. These are mechanisms visible in code; no measured savings amount was established.

## 10. Final revision plan before the meeting

- [ ] Explain SQL, BGE-M3, Qdrant and Gemini without confusing their jobs.
- [ ] Trace one culture question and one chart question through the system.
- [ ] Review both file guides, focusing on files that own behavior rather than memorizing every line.
- [ ] Know every key in the settings tables and which ones have no environment override.
- [ ] Separate implemented, verified and proposed work when speaking.
- [ ] Use invented teaching numbers only as examples; use real figures only after a live data check.
- [ ] Be ready to state the main current limits and the next validation steps.

## 11. Final verification record

- Existing suite: **11 tests passed**; Django system check: **no issues**.
- Source preservation: SHA-256 comparison passed for **56 original files** (55 app files plus settings.py); **zero changed files**.
- Documentation: **7 Markdown files**; all **55 app files** linked and explained; all **20 AskBot settings keys** present; **zero broken local links** and **zero unbalanced code-fence files**.
- Live external-service, database migration-state and browser checks: not performed.
