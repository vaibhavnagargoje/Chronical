"""
Provider-neutral types. The orchestrator owns the tool loop; a provider only
runs one model turn at a time, so swapping Gemini for another LLM means
writing one more chat class with send_user / send_tool_results.
"""
from dataclasses import dataclass, field


class LLMError(Exception):
    """The model could not be reached or refused to answer."""


@dataclass
class ToolSpec:
    name: str
    description: str
    schema: dict          # JSON schema of the arguments


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class Turn:
    text: str = ''
    calls: list = field(default_factory=list)     # [ToolCall]
    model: str = ''
    input_tokens: int = 0
    output_tokens: int = 0
