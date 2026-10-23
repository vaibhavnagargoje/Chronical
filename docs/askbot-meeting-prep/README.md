# AskBot meeting preparation

Prepared on **21 October 2026** for the meeting on **22 October 2026** (India time).

This guide explains `assistant/`, `knowledge/`, and the settings connecting them. AskBot's name in the code and interface is **Ask IndianDistricts**. Explanations start with simple language, then connect the idea to actual files and functions.

## The explanation to remember

> Ask IndianDistricts helps visitors ask questions about the website's district culture and statistics. The knowledge app turns existing website content into searchable pieces. Qdrant retrieves useful pieces, a local embedding model helps match meaning, and Gemini writes an answer using the supplied evidence. For numerical questions, the assistant can fetch chart values directly from the chart data service. Answers include sources so visitors can inspect the underlying content.

Think of a library:

| Project part | Analogy | Actual job |
| --- | --- | --- |
| Existing Django database | Original books and statistical registers | Stores chapters, profiles, glossary, chart definitions and numerical records |
| `knowledge` | Librarian preparing a catalogue | Extracts, cleans, splits, embeds, indexes and retrieves content |
| BGE-M3 | Translator from text into meaning coordinates | Creates dense vectors for semantic search |
| BM25-style search | Word index at the back of a book | Matches distinctive terms and names |
| Qdrant | Searchable catalogue | Stores vectors and labels and runs filtered hybrid searches |
| `assistant` | Reference desk | Handles questions, page context, conversation, tools, citations and interface |
| Gemini | Writer at the reference desk | Reads supplied evidence and proposes an answer or a tool request |
| Chart service | Opening the statistical register | Retrieves values and applies aggregation rules |

## Reading plan

If you have **30 minutes**, read this page, [meeting notes](06-meeting-notes-and-status.md), the flow diagrams in [architecture](01-architecture-and-working.md), and the Qdrant explanation in [technologies](04-technologies-and-alternatives.md).

For full preparation:

| Order | Document | What you will understand |
| --- | --- | --- |
| 1 | [Architecture and working](01-architecture-and-working.md) | Indexing, retrieval, answering and worked examples |
| 2 | [Knowledge: every file](02-knowledge-file-guide.md) | All 32 knowledge files, their roles and important functions |
| 3 | [Assistant: every file](03-assistant-file-guide.md) | All 23 assistant files, including backend, frontend and migrations |
| 4 | [Technologies and alternatives](04-technologies-and-alternatives.md) | Technical terms, reasons for the choices, competitors and tradeoffs |
| 5 | [Settings and operations](05-settings-and-operations.md) | Every AskBot setting, defaults, consumers, commands and diagnosis |
| 6 | [Meeting notes and status](06-meeting-notes-and-status.md) | Implementation recap, verification, limitations, proposed next steps and likely questions |

## Structure at a glance

```text
Existing website content in Django's relational database
    |
    +-- knowledge/                 prepare and search evidence
    |     sources/                adapt the site's content formats
    |     text/                   clean HTML and split chunks
    |     embedding/              dense meaning and sparse keyword vectors
    |     store/qdrant.py          vector database access
    |     indexer.py               incremental indexing
    |     retrieval.py             hybrid search and result selection
    |     management/commands/     build, search and inspect the index
    |     models.py                SQL index audit records
    |
    +-- assistant/                 use evidence to answer visitors
          templatetags/            insert the drawer into a page
          templates/ + static/     HTML, CSS and browser JavaScript
          urls.py + views.py       accept questions and stream events
          scope.py                 determine allowed districts
          orchestrator.py          coordinate retrieval, model and tools
          prompts.py               instructions given to the model
          tools.py                 search, chart values and rankings
          llm/                     Gemini adapter and shared types
          sources.py + grounding.py source IDs and citation checks
          models.py                SQL conversation/message records

Chronical/settings.py             registers both apps and configures them
```

## Evidence and scope

- **Implemented** means visible in the reviewed files. It does not automatically mean deployed or verified against live services.
- **Verified here** means a check actually performed during this documentation task.
- **Design rationale** explains why a choice fits this implementation. With no decision record available, it is an inference rather than a claim about a past discussion.
- **Next step** means proposed work, not an existing feature.

The earlier coding conversation is not available in this turn. The recap comes from source files, migration headers, Git status and diffs against HEAD, rather than an invented session transcript. Only new Markdown documents are in this task's edit scope.

Examples are illustrative. Any sample chart numbers are explicitly labelled as invented and must not be presented as IndianDistricts statistics.

## Five distinctions to remember

1. **Qdrant retrieves; Gemini writes.** Gemini does not directly access the database.
2. **Embedding is not training.** We use pretrained models; these apps do not fine-tune Gemini or BGE-M3.
3. **Chart cards describe data; tools fetch values.** Numerical rows are queried through the chart service.
4. **Citations help traceability.** The current check validates source IDs, not every factual claim.
5. **Code present is different from production verified.** Deployed configuration, index coverage and answer quality require runtime evidence.

## Verification performed

The existing command `venv\Scripts\python.exe -B manage.py test knowledge.tests.test_text --noinput` passed **11 tests**; Django's system check reported no issues. This validates the existing HTML/chunk/sparse-vector tests, not live Gemini, Qdrant, UI or chart-answer behavior. Source-preservation and documentation checks are recorded in the final verification record in the meeting notes.
