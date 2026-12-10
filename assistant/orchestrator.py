"""
One question → one answer, as a stream of (event, data) pairs for the browser:

  status   {'text': ...}                      progress while searching / reading charts
  answer   {'text', 'sources', 'followups', 'grounded', 'model'}
  error    {'message': ...}

Flow: greetings and thanks get a direct reply (smalltalk.py) → otherwise
retrieve with the page's scope → if nothing relevant on a first question,
answer "not covered" without calling the LLM → otherwise let the model answer
from those sources, calling tools for more passages or exact chart numbers →
keep only citations of sources it was actually given.
"""
import time

from django.conf import settings

from knowledge.retrieval import search

from . import prompts, smalltalk
from .grounding import NOT_COVERED, apply_citations, is_refusal, split_followups
from .llm import LLMError, get_provider
from .sources import SourceRegistry
from .tools import STATUS_TEXT, TOOL_SPECS, ToolRunner

PRE_RETRIEVAL_K = 8


class TurnResult:
    """What gets saved for the assistant's message."""

    def __init__(self):
        self.text = ''
        self.sources = []
        self.tool_calls = []
        self.model = ''
        self.grounded = None
        self.error = ''


def answer(question, scope, history, result):
    """
    history: [(role, text)] of earlier turns, oldest first ('user' / 'assistant').
    result: a TurnResult filled in as the turn runs.
    """
    config = settings.ASSISTANT
    deadline = time.monotonic() + config['MAX_ANSWER_SECONDS']
    registry = SourceRegistry()
    runner = ToolRunner(scope, registry)

    # "hello", "thanks", "what can you do?": answered directly, no search and no model call
    small_talk = smalltalk.reply(question, scope)
    if small_talk:
        text, followups = small_talk
        result.text, result.grounded = text, True
        yield 'answer', {'text': text, 'sources': [], 'followups': followups, 'grounded': True, 'model': ''}
        return

    yield 'status', {'text': 'Searching…'}
    # A follow-up like "why did it drop?" needs the previous question to retrieve well.
    # Earlier greetings and thanks are not questions: they neither help the search nor
    # switch off the "not covered" check below.
    earlier_questions = [text for role, text in history if role == 'user' and not smalltalk.kind(text)]
    last_question = earlier_questions[-1] if earlier_questions else ''
    query = f'{last_question}\n{question}' if last_question else question
    districts = scope.districts
    hits = search(
        query,
        state=scope.search_state,
        districts=[d.slug for d in districts] if districts else None,
        k=PRE_RETRIEVAL_K,
        boost_chapter=(scope.app, scope.chapter) if scope.chapter else None,
    )
    best = max((hit.similarity for hit in hits), default=0.0)
    if not earlier_questions and best < config['MIN_SIMILARITY']:
        result.text, result.grounded = NOT_COVERED, True
        yield 'answer', {'text': NOT_COVERED, 'sources': [], 'followups': [], 'grounded': True, 'model': ''}
        return
    sources = [registry.add_hit(hit) for hit in hits]

    try:
        chat = get_provider().start(prompts.system_prompt(scope), TOOL_SPECS, history, deadline=deadline)
        yield 'status', {'text': 'Answering…'}
        turn = chat.send_user(prompts.user_message(question, sources))
        rounds = 0
        while turn.calls:
            rounds += 1
            if rounds > config['MAX_TOOL_ROUNDS']:
                turn = chat.send_user('Answer now with the sources you already have.', allow_tools=False)
                break
            results = []
            for call in turn.calls:
                yield 'status', {'text': STATUS_TEXT.get(call.name, 'Working…')}
                results.append((call, runner.run(call.name, call.args)))
            yield 'status', {'text': 'Answering…'}
            turn = chat.send_tool_results(results)
    except LLMError as exc:
        result.error = str(exc)
        result.tool_calls = runner.log
        yield 'error', {'message': str(exc)}
        return

    text, followups = split_followups(turn.text)
    text, cited = apply_citations(text, registry)
    if not text:
        text = NOT_COVERED
    grounded = bool(cited) or is_refusal(text)
    cited_sources = [registry.get(i).public() for i in cited]

    result.text = text
    result.sources = cited_sources
    result.tool_calls = runner.log
    result.model = turn.model
    result.grounded = grounded
    yield 'answer', {
        'text': text,
        'sources': cited_sources,
        'followups': followups,
        'grounded': grounded,
        'model': turn.model,
    }
