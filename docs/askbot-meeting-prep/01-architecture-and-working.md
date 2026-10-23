# AskBot: architecture and step-by-step working

[Reading guide](README.md) · [Knowledge files](02-knowledge-file-guide.md) · [Assistant files](03-assistant-file-guide.md)

## 1. What problem are we solving?

A visitor can know a question without knowing which district page, chapter, chart or glossary entry contains the answer. AskBot tries to locate relevant website evidence, answer in natural language and link back to the content.

Example: on Gadchiroli's agriculture page, “How has irrigated area changed?” needs the current district, a relevant chart, actual values and an explanation. This implementation combines **Retrieval-Augmented Generation (RAG)** with a small application-controlled tool loop.

## 2. The two workflows

### Preparing the index

```mermaid
flowchart TD
    A[Website content in Django database] --> B[kb_build command]
    B --> C[Adapters create Documents and Sections]
    C --> D[Clean HTML and preserve headings / tables]
    D --> E[Split into chunks]
    E --> F[Add place / chapter context and compute hashes]
    F --> G[Local BGE-M3 dense embeddings]
    F --> H[Custom BM25-style sparse vectors]
    G --> I[Qdrant vectors and payload]
    H --> I
    I --> J[SQL IndexedSource and Chunk audit records]
```

This preparation is started by a management command. These two apps contain no automatic content-save indexing signals, scheduled indexing job or background indexing worker.

### Answering a visitor

```mermaid
sequenceDiagram
    participant B as Browser drawer
    participant V as assistant.views
    participant O as Orchestrator
    participant K as knowledge / Qdrant
    participant G as Gemini API
    participant T as Tools / chart service
    B->>V: POST question, scope, context, conversation ID
    V->>V: Check access, resolve page, load history
    V->>O: Question + resolved scope + prior turns
    O->>K: Hybrid search
    K-->>O: Chunks and similarities
    alt First question has weak evidence
        O-->>B: Not-covered answer, no Gemini call
    else Evidence or conversation history
        O->>G: Rules + sources + question + history
        loop Up to configured tool rounds
            G-->>O: Optional named tool request
            O->>T: Validate scope and execute Python handler
            T-->>O: Content / chart values / ranking
            O->>G: Tool result with source ID
        end
        G-->>O: Final text and follow-up suggestions
        O->>O: Validate citation IDs
        O-->>B: Answer event and source metadata
    end
    V->>V: Save assistant message and diagnostics
    V-->>B: Done event
```

If your Markdown viewer does not render Mermaid, the steps below describe the same flow.

## 3. Indexing, one step at a time

### Step 1: Select content

`kb_build.py` accepts a state, optional district, source types and a document limit. The four source types are:

- `culture.chapter`: culture chapter text and supported chart cards.
- `statistic.chapter`: statistics chapter text and dynamic chart cards.
- `district.profile`: district introduction and quick facts.
- `glossary.term`: default glossary definition and active contextual overrides.

A dry run reads and prepares content without loading the embedding model or writing the index.

### Step 2: Adapt content into one internal format

Each adapter returns a `Document` with identity and location information and a list of `Section` objects.

```text
Document
  source_key: statistic.chapter:412       illustrative ID
  district: gadchiroli
  app: statistic
  chapter: agriculture
  sections:
    narrative under Agriculture > Irrigation
    chart description for a dynamic irrigation chart
```

Adapters isolate differences between database models. The indexer can process the shared format.

The block walker sorts polymorphic blocks by order and primary key. Headings establish a path. Paragraphs become plain text. Images contribute caption/alt text, not image understanding. Reference blocks and legacy uploaded-HTML chart blocks are skipped. A dynamic chart becomes a searchable chart card when its model and district data are available.

### Step 3: Clean HTML

`text/html.py` keeps paragraphs, lists and table structure while removing markup and unwanted embedded content.

```html
<p>The district grows <strong>jowar</strong>.</p>
<ul><li>Jowar</li><li>Bajra</li></ul>
```

becomes:

```text
The district grows jowar.

- Jowar
- Bajra
```

Inline spans stay together. Tables become Markdown rows. Scripts, styles, frames and image markup are discarded.

### Step 4: Split into chunks

A **chunk** is a manageable piece of evidence. The chunker aims for about 400 estimated tokens, uses a 550-token threshold, and can carry up to 60 estimated tokens of complete trailing sentences into the next prose chunk.

The estimate uses word and character counts, not the model tokenizer. These are approximate targets rather than absolute size guarantees. Short final pieces can merge into an earlier chunk. Unsplit sections and large table rows can exceed a target. Tables repeat their header across row groups; sections do not cross headings.

### Step 5: Add context and identity

The embedded text includes a contextual header:

```text
Gadchiroli, Maharashtra > Statistics > Agriculture > Irrigation

The actual paragraph or chart description...
```

This helps distinguish similar paragraphs from different places. SHA-256 hashes include the model name and embedding text. UUIDv5 derives a deterministic point ID from source key, embedding hash and duplicate occurrence count.

Unchanged content under the same model and context keeps its ID. Changes to headings, place context or model name can require new embeddings even if the paragraph itself stays the same.

### Step 6: Create two search representations

**Dense representation:** BGE-M3 runs locally through Sentence Transformers and produces normalized meaning vectors.

**Sparse representation:** custom code tokenizes words and computes BM25-style frequency weights; Qdrant supplies inverse-document-frequency weighting. The sparse branch is not BGE-M3's optional learned sparse output.

Questions use compatible representations at search time. The document and query dense model must remain compatible.

### Step 7: Store vectors and audit records

A Qdrant point contains a UUID, vectors named `dense` and `bm25`, and payload fields including state, district, app, chapter, kind, source key, text, title, breadcrumb and URL.

The SQL database stores `IndexedSource` and `Chunk` records for inspection and incremental bookkeeping. Retrieval reads Qdrant payloads; it does not fetch every answer passage from SQL's Chunk table.

### Step 8: Update incrementally

| Situation                                | Action                                             |
| ---------------------------------------- | -------------------------------------------------- |
| New point ID                             | Embed and upsert dense/sparse vectors plus payload |
| Existing ID, changed payload             | Replace payload while keeping vectors              |
| Existing ID, unchanged payload           | Keep Qdrant point                                  |
| Previous chunk absent from this document | Delete old point                                   |

Qdrant is updated first. SQL source/chunk records are then replaced inside a SQL transaction. Re-running can repair many partial failures because the point IDs are stable.

This is not a distributed transaction. It assumes SQL bookkeeping reflects vector presence. If Qdrant is emptied while SQL still says chunks exist, unchanged chunks may be skipped. A new collection version also needs a deliberate rebuild strategy because SQL bookkeeping is not partitioned by collection version.

Normal builds enumerate current objects. A source deleted from the original database can disappear from enumeration, so it may never reach the removal helper. A full reconciliation pass for deleted sources is not implemented.

## 4. Answering, one step at a time

### Step 1: Insert the drawer

The `ask_indiandistricts` template tag receives chapter/district/state context, checks availability, builds welcome text and questions, then renders the drawer.

Page information is placed in HTML `data-*` attributes. Gemini and Qdrant credentials stay in server-side configuration.

### Step 2: Send the request

`ask.js` uses a same-origin POST with a JSON body and CSRF header:

```json
{
  "message": "How has irrigated area changed?",
  "scope": "district",
  "conversation_id": null,
  "context": {
    "state": "maharashtra",
    "district": "gadchiroli",
    "app": "statistic",
    "chapter": "agriculture"
  }
}
```

Slugs are examples and must exist in the database. The server normalizes whitespace and truncates questions to 500 characters. Empty questions and invalid JSON receive 400; disallowed feature access receives 403; the route accepts POST only.

### Step 3: Resolve conversation and scope

The view resolves page objects, loads recent completed question/answer pairs, detects named districts and saves the user question.

`HISTORY_TURNS=6` targets recent context. The helper reads up to 13 messages and reconstructs completed pairs, rather than blindly forwarding every stored message.

| Mode                             | Actual behavior                                                                   |
| -------------------------------- | --------------------------------------------------------------------------------- |
| District                         | Current district plus explicitly named districts resolved within the page's state |
| All                              | Retrieval across all states, without a district filter                            |
| Home/state page without district | Automatically uses All; a state page is context, not a hard state search filter   |

Aliases include Ahmednagar to Ahilyanagar, Poona to Pune and Nasik to Nashik. District detection uses normalized Latin names/slugs and an explicit alias list, not a multilingual named-entity model.

The opening docstring in `scope.py` describes an older state-wide meaning of All. The runtime properties and callers implement the broader behavior above. Chart rankings still use the chosen chart template's state.

### Step 4: Retrieve evidence

The initial query combines the newest question with the most recent previous user question, if one exists.

1. Embed the query locally.
2. Build requested metadata filters.
3. Fetch up to 40 dense and 40 sparse candidates.
4. Merge rankings with Reciprocal Rank Fusion (RRF).
5. Compute dense similarity from returned vectors.
6. Boost current-chapter ranking scores by 1.3.
7. Keep no more than three chunks per source and up to eight initial hits.

Current chapter is a boost, not a hard restriction. Global glossary entries stored with `*` can match district/state filters. Fused ranking score and dense similarity are different values.

### Step 5: Apply the initial coverage gate

For a first question only, a best returned dense similarity below the configured 0.45 default produces:

> IndianDistricts doesn't have information on that yet.

That branch avoids the Gemini call. A value of 0.45 is not a 45% probability of correctness. Follow-ups with history bypass this early refusal gate so tools/model can use conversation context.

### Step 6: Give Gemini the evidence and rules

The source registry assigns IDs such as `S1` and `S2`. Prompt blocks include source kind, breadcrumb, district, optional chart ID and truncated text.

Instructions request source-only answers, short responses, citations, the user's language and three follow-up suggestions. For relevant numerical questions they request a chart-data tool call before answering.

The external API receives selected source content, question/history and tool outputs. Running embeddings locally does not make the whole system offline.

### Step 7: Run optional tools

| Function           | Purpose                                                            | Example                          |
| ------------------ | ------------------------------------------------------------------ | -------------------------------- |
| `search_content` | Retrieve more passages, cards, profiles or definitions             | Find a better irrigation chart   |
| `get_chart_data` | Read values for permitted districts, optional years and breakdowns | Irrigation series for Gadchiroli |
| `rank_districts` | Rank one chart's districts in All mode                             | Highest value in a chosen year   |

Gemini returns a function name and arguments; our Python code executes the declared handler. There is no arbitrary SQL or Python execution tool.

The runner re-checks district scope, catches handler errors and logs calls. Default maximum is four tool rounds, which can contain more than four individual calls. When the next round would exceed the limit, the model is asked to finish with tools disabled.

### Step 8: Check citations and follow-ups

`grounding.py` removes the special FOLLOWUPS line and keeps only citation IDs present in the current registry.

`grounded=True` means at least one known source was cited, or the text matched a refusal pattern. It does not verify every sentence, entailment, arithmetic or compliance with the chart-tool instruction. An uncited answer can still appear with a browser warning.

### Step 9: Persist and render

The endpoint emits SSE frames called `meta`, `status`, `answer`, `error` and `done`. Browser JavaScript parses them from a streaming POST.

Progress is streamed; final answer text arrives in one complete answer event. Gemini itself is called through `generate_content`, not token-by-token streaming.

SQL logs store messages, context, scope, source metadata, tool names/arguments/errors, final model, grounding flag, latency and error text. Provider token counts exist in the Turn type but are not persisted by the message model.

## 5. Examples to explain in the meeting

### Culture definition

“What is Hurda?” may retrieve a glossary definition and culture passages. Gemini summarizes the supplied text and cites it. Glossary source cards can expand the definition; chapter cards can open the relevant block.

Coverage depends on indexed content. A starter question is not proof that an answer exists.

### Numerical trend

“How did irrigated area change between 2022 and 2024?” should find a chart card, then fetch values.

**Invented teaching values:** 2022 = 10,000 hectares, 2024 = 12,000 hectares. The difference is 2,000 hectares and percentage increase is 20%. These are not project statistics.

The chart service prefers Total/All rows; combines additive measures when appropriate; avoids summing rates/percentages across unresolved breakdowns; and returns explanatory notes. These rules rely on chart metadata and heuristics, so data-quality review remains necessary.

### Comparison and ranking

On Gadchiroli's page, “Compare with Ahmednagar” can allow Ahilyanagar through alias resolution within the same state. “Compare with another district” supplies no name, so clarification or All mode is needed. State-wide ranking is explicitly blocked in District mode.

### Follow-up

After an irrigation question, “Why did it fall?” uses the previous user question to help search. If evidence shows only the decline, AskBot should describe it without inventing a cause.

## 6. Practical boundaries

- Text/card freshness depends on an indexing run. Chart numbers are read when a tool is called.
- Collection aliases exist, but the command sets the alias before populating the collection. A staged build/validate/cutover workflow is not implemented.
- The answer deadline bounds model attempts; embedding, retrieval, database and Python tools are not all forcibly interrupted at that deadline.
- The embedding model is cached per process. Dev-server warm-up is not a general production-worker warm-up solution.
- Browser storage remembers a tab's transcript; SQL stores server conversation history. New chat resets the browser's conversation pointer rather than deleting historical rows.

See [meeting notes](06-meeting-notes-and-status.md) for a complete status and proposed next steps.
