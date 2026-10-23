from django.conf import settings

from .base import LLMError, ToolCall, ToolSpec, Turn  # noqa: F401


def get_provider():
    config = settings.ASSISTANT
    from .gemini import GeminiProvider

    return GeminiProvider(
        api_key=config['GEMINI_API_KEY'],
        model=config['LLM_MODEL'],
        fallback_models=config['LLM_FALLBACK_MODELS'],
        thinking_level=config['LLM_THINKING_LEVEL'],
        timeout_seconds=config['LLM_TIMEOUT_SECONDS'],
    )
