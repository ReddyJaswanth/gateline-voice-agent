from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolInvocation:
    name: str
    args: dict[str, Any]
    result: dict[str, Any]
    latency_ms: int


@dataclass
class AgentTurnResult:
    reply: str
    tool_invocations: list[ToolInvocation] = field(default_factory=list)
    should_end_call: bool = False
    transfer_requested: bool = False
    handoff_ref: str | None = None
    updated_hints: list[str] = field(default_factory=list)


ToolExecutor = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


class LlmProvider(Protocol):
    async def run_turn(
        self,
        *,
        user_text: str,
        history: list[dict[str, str]],
        session_context: dict[str, Any],
        execute_tool: ToolExecutor,
        max_tool_rounds: int = 3,
    ) -> AgentTurnResult: ...
