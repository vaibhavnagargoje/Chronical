"""
Gemini via the google-genai SDK (2.x).

Each GeminiChat keeps the provider's own message list. The model's reply
Content is appended unchanged, which preserves any thought signatures Gemini
needs for function calling.

Google returns 503 "high demand" (or times out) when a model is overloaded. Then
the request moves straight to the next fallback model (the SDK's own retries are
off, they took ~20 s) and the failing model is skipped for UNHEALTHY_SECONDS. If
every model fails, all are tried once more after RETRY_PAUSE_SECONDS. A 429 means
this API key's own rate or daily limit was reached.

Users only see the plain messages below; Google's raw errors go to the log.
"""
import logging
import time

import httpx
from google import genai
from google.genai import errors, types

from .base import LLMError, ToolCall, Turn

logger = logging.getLogger(__name__)

UNHEALTHY_SECONDS = 60
RETRY_PAUSE_SECONDS = 2
MIN_CALL_SECONDS = 4     # don't start a model call with less time than this left
_unhealthy_until = {}    # model -> monotonic time until which it is skipped

BUSY_MESSAGE = 'The AI service is very busy right now. Please try again in a minute.'
LIMIT_MESSAGE = 'The question limit of the AI service has been reached for now. Please try again later.'
REJECTED_MESSAGE = 'The AI service could not process this question. Please rephrase it and try again.'
EMPTY_MESSAGE = 'The AI service returned no answer. Please try again.'


class GeminiProvider:
    def __init__(self, api_key, model, fallback_models=(), thinking_level=None, timeout_seconds=45):
        if not api_key:
            raise LLMError('Ask IndianDistricts is not configured yet (GEMINI_API_KEY is missing in .env).')
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(
            timeout=timeout_seconds * 1000,
            retry_options=types.HttpRetryOptions(attempts=1),
        ))
        self.models = [model] + [m for m in fallback_models if m and m != model]
        self.thinking_level = thinking_level
        self.timeout_seconds = timeout_seconds

    def start(self, system, tools, history=(), deadline=None):
        """deadline: time.monotonic() value by which the whole answer must be done."""
        return GeminiChat(self, system, tools, history, deadline)


class GeminiChat:
    def __init__(self, provider, system, tools, history, deadline=None):
        self.provider = provider
        self.deadline = deadline or time.monotonic() + 60
        declarations = [
            types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.schema)
            for t in tools
        ]
        config = dict(
            system_instruction=system,
            tools=[types.Tool(function_declarations=declarations)] if declarations else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        if provider.thinking_level:
            config['thinking_config'] = types.ThinkingConfig(thinking_level=provider.thinking_level)
        self.config = types.GenerateContentConfig(**config)
        self.final_config = self.config.model_copy(update={
            'tool_config': types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode='NONE')),
        })
        self.contents = [
            types.Content(role='user' if role == 'user' else 'model', parts=[types.Part.from_text(text=text)])
            for role, text in history
        ]

    def send_user(self, text, allow_tools=True):
        return self._send([types.Part.from_text(text=text)], allow_tools)

    def send_tool_results(self, results):
        """results: [(ToolCall, dict)]"""
        parts = []
        for call, result in results:
            part = types.Part.from_function_response(name=call.name, response=result)
            if call.id:
                part.function_response.id = call.id
            parts.append(part)
        return self._send(parts, allow_tools=True)

    def _send(self, parts, allow_tools):
        self.contents.append(types.Content(role='user', parts=parts))
        config = self.config if allow_tools else self.final_config
        models = self.provider.models
        limited = False
        for attempt in range(2):
            if attempt:
                if self.deadline - time.monotonic() < RETRY_PAUSE_SECONDS + MIN_CALL_SECONDS:
                    break
                time.sleep(RETRY_PAUSE_SECONDS)
                candidates = models
            else:
                candidates = [m for m in models if _unhealthy_until.get(m, 0) <= time.monotonic()] or models
            for model in candidates:
                remaining = self.deadline - time.monotonic()
                if remaining < MIN_CALL_SECONDS:
                    break
                # Each call may only use the time left for this answer
                call_config = config.model_copy(update={'http_options': types.HttpOptions(
                    timeout=int(min(self.provider.timeout_seconds, remaining) * 1000),
                    retry_options=types.HttpRetryOptions(attempts=1),
                )})
                try:
                    response = self.provider.client.models.generate_content(
                        model=model, contents=self.contents, config=call_config,
                    )
                    return self._turn(response, model)
                except (errors.ServerError, httpx.TimeoutException) as exc:
                    logger.warning('Gemini %s unavailable: %s', model, exc)
                    _unhealthy_until[model] = time.monotonic() + UNHEALTHY_SECONDS
                except errors.ClientError as exc:
                    if getattr(exc, 'code', None) == 429:   # this key's rate/daily limit for the model
                        logger.warning('Gemini %s limit reached: %s', model, exc)
                        _unhealthy_until[model] = time.monotonic() + UNHEALTHY_SECONDS
                        limited = True
                        continue
                    logger.error('Gemini %s rejected the request: %s', model, exc)
                    raise LLMError(REJECTED_MESSAGE) from exc
        raise LLMError(LIMIT_MESSAGE if limited else BUSY_MESSAGE)

    def _turn(self, response, model):
        candidate = response.candidates[0] if response.candidates else None
        content = candidate.content if candidate else None
        if content is None or not content.parts:
            reason = getattr(candidate, 'finish_reason', None) if candidate else 'no candidates'
            logger.warning('Gemini %s returned no content (%s)', model, reason)
            raise LLMError(EMPTY_MESSAGE)
        self.contents.append(content)
        calls = [
            ToolCall(id=part.function_call.id or '', name=part.function_call.name, args=dict(part.function_call.args or {}))
            for part in content.parts if part.function_call
        ]
        text = ''.join(part.text for part in content.parts if part.text and not part.thought)
        usage = response.usage_metadata
        return Turn(
            text=text,
            calls=calls,
            model=response.model_version or model,
            input_tokens=getattr(usage, 'prompt_token_count', 0) or 0,
            output_tokens=getattr(usage, 'candidates_token_count', 0) or 0,
        )
