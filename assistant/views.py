import json
import logging
import time

from django.conf import settings
from django.http import JsonResponse, StreamingHttpResponse
from django.views.decorators.http import require_POST

from culture.models import CulturalChapter
from home.models import District, State
from statistic.models import StatisticalChapter

from . import orchestrator
from .models import Conversation, Message
from .scope import ALL, DISTRICT, Scope, find_mentioned

logger = logging.getLogger(__name__)

MAX_QUESTION_CHARS = 500
CHAPTER_MODELS = {'culture': CulturalChapter, 'statistic': StatisticalChapter}


def assistant_enabled(request):
    config = settings.ASSISTANT
    if not config['ENABLED']:
        return False
    return config['AUDIENCE'] != 'staff' or request.user.is_staff


@require_POST
def chat(request):
    if not assistant_enabled(request):
        return JsonResponse({'error': 'Ask IndianDistricts is not available.'}, status=403)
    try:
        payload = json.loads(request.body or b'{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON.'}, status=400)

    question = ' '.join(str(payload.get('message') or '').split())[:MAX_QUESTION_CHARS]
    if not question:
        return JsonResponse({'error': 'Please type a question.'}, status=400)
    # The page the question comes from: home (no state), a state page, a district page or a chapter
    context = payload.get('context') or {}
    state = None
    if context.get('state'):
        state = State.objects.filter(slug=context['state']).first()
        if state is None:
            return JsonResponse({'error': 'Unknown state.'}, status=400)
    district = None
    if state and context.get('district'):
        district = District.objects.filter(state=state, slug=context['district']).first()
    app = context.get('app') if context.get('app') in CHAPTER_MODELS else ''
    chapter = None
    if app and district:
        chapter = CHAPTER_MODELS[app].objects.filter(district=district, slug=context.get('chapter')).first()

    conversation = _conversation(request, payload.get('conversation_id'), state, district)
    history = _history(conversation)
    mentioned_text = ' '.join([question] + [text for role, text in history if role == 'user'])
    mode = ALL if payload.get('scope') == ALL or district is None else DISTRICT
    scope = Scope(
        mode=mode,
        state=state,
        district=district,
        app=app,
        chapter=chapter.slug if chapter else '',
        chapter_name=chapter.name if chapter else '',
        mentioned=find_mentioned(mentioned_text, state if mode == DISTRICT else None),
    )
    page = {'state': state.slug if state else '', 'district': district.slug if district else '', 'app': app,
            'chapter': chapter.slug if chapter else ''}
    Message.objects.create(conversation=conversation, role=Message.USER, content=question, scope=scope.mode, context=page)

    def stream():
        started = time.monotonic()
        result = orchestrator.TurnResult()
        yield _sse('meta', {'conversation_id': str(conversation.id)})
        try:
            for event, data in orchestrator.answer(question, scope, history, result):
                yield _sse(event, data)
        except Exception as exc:
            logger.exception('Ask IndianDistricts failed')
            result.error = str(exc)
            yield _sse('error', {'message': 'Something went wrong while answering. Please try again.'})
        latency = int((time.monotonic() - started) * 1000)
        Message.objects.create(
            conversation=conversation, role=Message.ASSISTANT, content=result.text, scope=scope.mode,
            context=page, sources=result.sources, tool_calls=result.tool_calls, model=result.model,
            grounded=result.grounded, latency_ms=latency, error=result.error,
        )
        conversation.save(update_fields=['updated_at'])
        yield _sse('done', {'latency_ms': latency})

    response = StreamingHttpResponse(stream(), content_type='text/event-stream')
    response['Cache-Control'] = 'no-cache'
    response['X-Accel-Buffering'] = 'no'
    return response


def _conversation(request, conversation_id, state, district):
    if conversation_id:
        try:
            conversation = Conversation.objects.filter(pk=conversation_id).first()
        except Exception:
            conversation = None
        if conversation is not None:
            return conversation
    return Conversation.objects.create(
        session_key=request.session.session_key or '', state=state, district=district,
    )


def _history(conversation):
    """Earlier completed question/answer pairs, oldest first, as [(role, text)]."""
    turns = settings.ASSISTANT['HISTORY_TURNS']
    messages = list(conversation.messages.order_by('-created_at', '-id')[:turns * 2 + 1])[::-1]
    history, pending = [], None
    for message in messages:
        if message.role == Message.USER:
            pending = message.content
        elif pending and message.content:
            history += [('user', pending), ('assistant', message.content)]
            pending = None
    return history


def _sse(event, data):
    return f'event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n'
