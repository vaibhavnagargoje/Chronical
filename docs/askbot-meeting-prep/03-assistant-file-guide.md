# Assistant app: every file explained

[Reading guide](README.md) · [Architecture](01-architecture-and-working.md) · [Knowledge files](02-knowledge-file-guide.md)

## What this app owns

`assistant` is the visitor-facing part of Ask IndianDistricts. It manages the drawer, HTTP request, scope, conversation history, evidence registry, Gemini calls, tools, citations and message logs.

It asks `knowledge` to find evidence. It asks `charthandler.services.stats` for numerical data. It does not train a model or let the model write arbitrary database queries.

This inventory covers **all 23 non-cache files**.

## Root files

### 1. [__init__.py](../../assistant/__init__.py)

**Role:** empty Python package marker. Enables imports such as `assistant.orchestrator`; no runtime work happens here.

### 2. [apps.py](../../assistant/apps.py)

**Role:** registers `AssistantConfig` and starts a development warm-up.

`ready()` checks for `runserver` and the active reloader process or `--noreload`. If the assistant is enabled, it starts a daemon thread calling `_warm_up()`, which loads the knowledge embedder and logs success/failure.

**Why:** first model load can delay the first question; warming it in the background reduces that development inconvenience.

**Limit:** this condition does not run for normal Gunicorn/other production worker startup. The comment's approximate load time is not a verified benchmark from this task. Daemon threads do not survive process shutdown, and each process has its own embedding model.

### 3. [models.py](../../assistant/models.py)

**Role:** persist conversations and messages.

| Model | Fields and meaning |
| --- | --- |
| `Conversation` | UUID identity; optional browser session key; state/district context; created/updated timestamps |
| `Message` | Conversation FK, user/assistant role, content, scope, page-context JSON, sources JSON, tool-calls JSON, model string, nullable grounding flag, latency, error and timestamp |

**Why:** the server needs earlier turns and maintainers need diagnostics. JSON fields support variable-shaped page context, source cards and tool call records without a table for every possible field.

Deleting a Conversation cascades to its messages. Deleting a state/district sets the Conversation FK to null rather than deleting the chat. Message order is oldest first; Conversation default order is recently updated first.

The session key is stored as a string. Its presence does not itself implement ownership checks: the lookup behavior lives in views.py. There is no token-usage/billing field, feedback rating or retention policy implemented here.

### 4. [admin.py](../../assistant/admin.py)

**Role:** inspect conversations and messages in Django admin.

`ConversationAdmin` includes a read-only message inline, state/district filters and disabled manual add. `MessageAdmin` exposes model/grounding/scope filters, content search and read-only model fields.

**Why:** a maintainer can inspect failures, sources/tool metadata on the model detail screen, and response timing.

Disabled add/read-only fields do not mean every deletion or parent Conversation edit is prohibited. This is a diagnostic admin configuration, not a comprehensive access-policy layer.

### 5. [urls.py](../../assistant/urls.py)

**Role:** defines the named `chat/` route with namespace `assistant`.

The root URL configuration mounts it at `api/assistant/`, producing:

```text
POST /api/assistant/chat/
```

**Why:** named routes let the template tag call `reverse('assistant:chat')` rather than duplicating a hard-coded path.

### 6. [views.py](../../assistant/views.py)

**Role:** HTTP entry point and streaming response persistence.

| Function | Responsibility |
| --- | --- |
| `assistant_enabled()` | Feature flag and staff-audience check |
| `chat()` | Validate/resolve question context, load history, create user message, stream orchestration, save result |
| `_conversation()` | Reuse a supplied Conversation UUID if found, otherwise create one |
| `_history()` | Reconstruct recent completed user/assistant pairs |
| `_sse()` | Encode named event + JSON data + blank line |

**Request flow:** POST only; check enabled/audience; parse JSON; normalize/truncate question to 500 chars; resolve optional state, district and chapter; compute scope/mentions; save user message; yield meta; run orchestrator; save assistant message and latency; yield done.

Unknown states return 400. An invalid district/chapter lookup can fall back to missing context rather than always being rejected; no resolved district means All mode. JSON syntax is checked, but there is no comprehensive payload schema validator for every object type.

**Why:** keep HTTP/session/logging concerns at the boundary while answer generation lives in the orchestrator.

**Streaming:** StreamingHttpResponse uses `text/event-stream`, `Cache-Control: no-cache` and `X-Accel-Buffering: no`. The latter asks compatible proxies not to buffer; actual infrastructure still matters.

**Current limitation:** supplied conversation IDs are looked up by primary key only, without checking the requesting session/user. A UUID makes guessing difficult, but it is not ownership authorization. Also, an absent Django session is not explicitly created just to populate session_key. No rate limiter is implemented in these two apps.

### 7. [scope.py](../../assistant/scope.py)

**Role:** decide which districts a question/tool is allowed to use.

`Scope` carries mode, state/district, app, chapter, chapter name and mentioned districts.

| Member/helper | Meaning |
| --- | --- |
| `search_state` | State slug only in District mode; None in All mode |
| `districts` | Current district plus mentioned districts, or None for all |
| `allow()` | Resolve requested district names and intersect with permitted districts |
| `label()` | Human-readable allowed district list |
| `resolve_districts()` | Map names/slugs/aliases to actual District objects |
| `find_mentioned()` | Find longest matching names first, avoiding Mumbai swallowing Mumbai Suburban |
| `_district_index()` | Build normalized name/slug lookup within a state or globally |
| `_normalize()` | Lowercase Latin letters/digits and normalize punctuation/spacing |

**Why:** database-backed checks matter more than asking the model politely to stay in scope.

Aliases include old spellings/names such as Ahmednagar, Aurangabad, Osmanabad, Poona and Nasik. District-mode names resolve within the current state. All mode searches across states.

The module's first docstring says All is state-wide, but `search_state` and callers implement all-state retrieval. Same-name districts across states can collide in the global lookup dictionary; non-Latin names are not fully handled by its ASCII normalization.

### 8. [orchestrator.py](../../assistant/orchestrator.py)

**Role:** main “question to answer” controller.

`TurnResult` is a mutable record filled as the generator runs so views.py can save final text, sources, model, tools, grounding and errors.

`answer()`:

1. Establishes the configured deadline and a new source registry/tool runner.
2. Searches with scope and previous-question context; initial `k=8`.
3. Returns not-covered without Gemini on a weak first question.
4. Registers evidence and starts the model chat.
5. Executes permitted tool requests and sends results back.
6. After four configured tool rounds, requests a final answer with tools disabled.
7. Extracts follow-ups, normalizes citations and emits the answer.

**Why:** there should be one place coordinating search, model behavior and sources. Provider code remains responsible for model calls, not application tool execution.

The weak-evidence gate applies only when there is no history. `grounded` is a citation/refusal heuristic. The orchestrator catches LLMError; views.py handles unexpected broader failures.

The deadline is checked in the provider, not a hard cancellation of every retrieval/tool/database operation. Multiple tool calls can occur in one round.

### 9. [prompts.py](../../assistant/prompts.py)

**Role:** text instructions and evidence formatting sent to Gemini.

`SYSTEM_TEMPLATE` introduces the site and asks the model to:

- Answer from supplied sources/tool results only.
- Cite registered IDs after claims.
- Fetch relevant chart data before giving numbers/trends/comparisons.
- Refuse uncovered or unrelated questions.
- Be brief and use the user's language.
- Finish with a specially formatted FOLLOWUPS line.

`system_prompt(scope)` adds page and scope context. `user_message()` combines prompt source blocks and the question. `PROMPT_VERSION='v2'` is a maintenance label.

**Why:** explicit instructions help define the desired product behavior and citation format.

These are instructions, not guarantees. The current pipeline does not persist PROMPT_VERSION or structurally verify every rule. Changing the constant alone does not train or version the model.

### 10. [tools.py](../../assistant/tools.py)

**Role:** declares and executes the three read-only tools the model may request.

`TOOL_SPECS` describes names, purposes and JSON argument shapes. `STATUS_TEXT` maps tool names to browser progress messages. `ToolRunner.run()` dispatches to `tool_<name>`, catches query/argument/unexpected errors and records name, args and error string.

| Handler | What happens |
| --- | --- |
| `tool_search_content()` | Applies scope, validates content kinds, retrieves 1–8 hits (default 6), registers source IDs, returns truncated evidence |
| `tool_get_chart_data()` | Resolves chart in allowed state context, validates districts, queries chart service, registers a chart-data source, returns units/axis/values/breakdowns/notes |
| `tool_rank_districts()` | Requires All mode, resolves chart, gathers that chart state's districts, selects series/year, ranks and registers a source |

Limits: chart tools expose the last **70 points per series**; ranking returns **1–36** rows (default 10). Floats below 1,000 in magnitude round to two decimals; larger floats round to whole numbers. Thus “exact data” means database-backed rather than invented; returned representation can be rounded/truncated.

Helpers `_filters()` maps argument objects into named breakdown filters, `_chart_url()` finds a dynamic chart page anchor, and `_district_slugs()` resolves requested places. An empty/invalid requested district set for search can fall back to the current scope rather than always returning no results.

**Why:** reliable numbers and scope checks belong in Python/database logic. The model chooses among narrow tools rather than generating SQL.

The external chart service uses configured models/columns; prefers Total rows; avoids aggregating unresolved percentages/rates; and deduplicates some repeated values. Those are heuristic/data-contract protections, not mathematical proof for every possible chart.

Rankings are within the template's state. The default latest x/year is the newest available across participating series, not necessarily a year present for every district. The result reports districts with data.

### 11. [sources.py](../../assistant/sources.py)

**Role:** assign citable evidence IDs within one answer.

`SourceRegistry.add()` deduplicates by a key and creates S1, S2, etc. `add_hit()` converts a knowledge Hit payload into Source fields. `get()` validates an ID.

`Source.prompt_block()` gives the model source kind/place/breadcrumb, optional chart ID and up to **1,500 characters** of text. `Source.public()` returns browser metadata while omitting source body text, except a glossary definition snippet of up to **500 characters**.

**Why:** the answer needs a controlled source vocabulary and useful links. Retrieval point IDs are not suitable human-facing citations.

Source IDs restart for every answer. Historical messages can contain old IDs, but this registry is current-turn only. Chart-data values are sent as tool results; the Source object itself does not retain the entire numerical result.

### 12. [grounding.py](../../assistant/grounding.py)

**Role:** lightweight post-processing of model text.

- `NOT_COVERED`: standard uncovered response.
- `split_followups()`: removes FOLLOWUPS and returns at most three question strings.
- `apply_citations()`: keeps known S-number IDs, normalizes grouping, lists cited IDs in first-use order.
- `is_refusal()`: checks refusal phrases using a regular expression.

**Example:** if only S1 exists, “A fact [S1, S99]” becomes “A fact [S1]”.

**Why:** invented source labels should not appear as valid citations.

It does not remove an unsupported factual sentence simply because it contains an unknown citation. It does not check source entailment or every sentence's coverage. A known citation anywhere can make the overall response grounding flag true; refusal detection can match a phrase without proving the whole answer is a valid refusal.

### 13. [suggestions.py](../../assistant/suggestions.py)

**Role:** create starter question buttons without a model call.

`suggestions_for_page()` returns general district/state/home prompts. `suggestions_for()` reads chapter headings and dynamic chart titles, removes generic headings, chooses culture/statistics wording, deduplicates and returns up to five questions.

**Why:** useful starting points make the drawer easier to use and reflect the current chapter.

These are templates based on titles/headings, not retrieval-validated answers. A proposed question can still be uncovered. No LLM cost is incurred to create these starter questions.

## LLM package

### 14. [llm/__init__.py](../../assistant/llm/__init__.py)

**Role:** re-exports shared types and constructs GeminiProvider from ASSISTANT settings.

**Why:** the orchestrator calls `get_provider()` instead of configuring a vendor client itself. Gemini is currently hard-coded here; replacing the provider means implementing its contract and adjusting this factory. There is no settings-based multi-vendor router.

### 15. [llm/base.py](../../assistant/llm/base.py)

**Role:** shared types:

| Type | Meaning |
| --- | --- |
| `LLMError` | Expected model/service failure |
| `ToolSpec` | Tool name, description and JSON schema |
| `ToolCall` | Requested function ID, name and arguments |
| `Turn` | Text, requested tools, model and input/output token counts |

**Why:** application logic should not depend on Gemini response objects. These are plain Python dataclasses, not database models. The current persistence path does not save the Turn token counts.

### 16. [llm/gemini.py](../../assistant/llm/gemini.py)

**Role:** actual Google Gen AI SDK integration and failure handling.

`GeminiProvider` validates the API key, creates the SDK client, builds primary/fallback model order and starts GeminiChat. `GeminiChat` formats history, source instructions, tool declarations, tool responses and model calls.

Automatic function execution is disabled; the orchestrator executes tools. A final-answer configuration sets function-calling mode NONE.

`_send()` tries candidate models within a monotonic deadline, limits each HTTP call to remaining time, and disables SDK retry layering with attempts=1. Server errors/timeouts and HTTP 429 mark the model unhealthy for **60 seconds** in process memory. A second pass can retry models after **2 seconds** if time remains. Calls do not start with less than **4 seconds** remaining.

Other client errors produce a plain rephrase message rather than silently trying every provider. Empty content produces an empty-answer error. Google raw errors are logged; browser-facing messages are simplified.

`_turn()` extracts visible text, tool calls, model version and token usage; thought text is excluded. The SDK call is synchronous `models.generate_content()`.

**Why:** overload and limits should have understandable behavior and bounded retries.

A new provider object is created per answer. Unhealthy model state is process-local, not a distributed circuit breaker. Default model names are configuration strings, not proof of current account access or availability. No pricing or universal model-speed claim is established by these files.

## Template integration

### 17. [templatetags/__init__.py](../../assistant/templatetags/__init__.py)

**Role:** empty package marker so Django can discover the custom tag library.

### 18. [templatetags/assistant_tags.py](../../assistant/templatetags/assistant_tags.py)

**Role:** `ask_indiandistricts` inclusion tag renders the drawer.

It checks request/feature access, derives district/state from a chapter, rejects districtless chapters, builds welcome text and starter questions, resolves the named chat route and passes context/CSRF information to the template.

Usage examples:

```django
{% load assistant_tags %}
{% ask_indiandistricts chapter=chapter app='statistic' %}
{% ask_indiandistricts district=district %}
{% ask_indiandistricts state=state %}
{% ask_indiandistricts %}
```

**Why:** pages can embed one reusable component while preserving their own district/chapter context. Existing chapter integration also uses equivalent positional arguments.

### 19. [templates/assistant/_drawer.html](../../assistant/templates/assistant/_drawer.html)

**Role:** reusable HTML structure.

Includes CSS, floating launcher, drawer header, new/close controls, district/All selector, welcome questions, live message container, 500-character input, send button and dataset disclaimer. The enabled check controls rendering.

Data attributes supply endpoint, CSRF token, page slugs and logo path. ARIA labels/live region support accessibility. An inline script restores an open desktop panel before paint; the main script loads with defer.

**Why:** keeps the UI structure in a Django template and behavior in JavaScript. The existing shared logo asset is reused. This is not a separate SPA framework.

## Browser assets

### 20. [static/assistant/js/ask.js](../../assistant/static/assistant/js/ask.js)

**Role:** all chat behavior in the browser, using plain JavaScript.

| Part | Responsibilities |
| --- | --- |
| Initialization/state | Read data attributes; restore sessionStorage; find UI elements |
| load/save | Store conversation ID, scope preference, transcript, open state and scroll |
| open/close | Apply classes, navbar offset, focus and saved open state |
| renderScope | Update selected mode and input hint |
| rendering helpers | Build messages, basic lists/bold text, source cards, follow-ups and errors |
| ask | Send POST with CSRF; parse streamed SSE frames; update progress and final display |
| source navigation | Reveal more sources, expand definitions, focus citations, jump to chart/block |
| event wiring | Submit, suggestions, retries, new chat, Escape, resize and navigation |
| restoration | Restore desktop panel/transcript/scroll and delayed chart-anchor jump |

`sessionStorage` key is `aid:chat`. It keeps up to **40 transcript entries**, not 40 complete question/answer pairs. Storage is per origin/tab session and is different from the server database. Navigation in the same tab retains the conversation. New chat clears the local pointer/transcript; it does not delete database history.

Only three source cards initially show; the rest can expand. Chart description/data cards are grouped using normalized kind, title and district, so similar sources merge only when these display keys match. Citation IDs are converted to visible source numbers.

Text is escaped before basic bold/list formatting; user/source labels use textContent. No general raw-model-HTML renderer is used. Source URLs are applied from backend metadata, so this is not a universal URL-validation boundary.

The Fetch reader buffers until blank-line SSE boundaries and handles meta/status/answer/error. The server sends done too; the browser finishes on stream completion rather than displaying done. It does not use EventSource or WebSockets. There is no explicit browser AbortController/timeout or reconnect protocol.

On wide screens the panel reopens across navigation. Mobile restoration keeps it closed initially. Chart/block links scroll/highlight and retry a jump after page load because charts can render later.

**Why:** fits a server-rendered Django website without adding a React/Vue build. Streaming progress avoids leaving the user with a static waiting screen.

### 21. [static/assistant/css/ask.css](../../assistant/static/assistant/css/ask.css)

**Role:** standalone visual styles; no Tailwind rebuild is required for this component.

Groups cover brand variables, launcher, fixed drawer, header, scope controls, messages, citations, suggestions, typing animation, source cards, chart button, follow-ups, warnings/errors, composer and anchor highlighting.

The default panel width is **400px**, constrained by viewport width. At widths at least 1280px, opening the drawer adds body padding; on small screens up to 640px, drawer placement/z-index adjusts. It uses flex layout and scrollable conversation content.

**Why:** `aid-` class names reduce collisions with the existing site's styles. State classes on the html element control open/animation behavior. This file affects presentation, not search/model behavior.

## Migrations

### 22. [migrations/__init__.py](../../assistant/migrations/__init__.py)

**Role:** empty package marker for Django migration discovery.

### 23. [migrations/0001_initial.py](../../assistant/migrations/0001_initial.py)

**Role:** creates Conversation and Message tables and their state/district/conversation relationships. Depends on `home.0002_initial`.

Header: generated by Django 5.2.3 on **20 October 2026 at 13:23**. That is source-file evidence, not proof of database application.

**Why:** persistence requires a reproducible schema change. Numbered migration files are currently ignored by the repository's migration ignore rule; their presence locally is not evidence they will be included in a normal commit.

## What is outside this app?

- Actual numerical querying and aggregation are in `charthandler/services/stats.py`; it is documented here only as an integration dependency.
- Chapters/profiles/glossary original models remain in their existing apps.
- There is no `assistant/tests/` directory in the reviewed inventory.
- No content-editing tool, internet-search tool, task queue, autonomous worker or model-training pipeline is implemented in this app.

## Trace one request through the files

```text
assistant_tags.py -> _drawer.html -> ask.css + ask.js
ask.js POST -> root URL include -> assistant/urls.py -> views.chat
views.chat -> scope.py + models.py history
           -> orchestrator.answer
              -> knowledge.retrieval
              -> sources registry + prompts
              -> llm factory -> gemini provider
              -> tools -> knowledge or chart service
              -> grounding + final answer event
views -> Message log + done
ask.js -> answer / citations / source navigation / browser storage
```
