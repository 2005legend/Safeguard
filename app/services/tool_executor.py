"""App-level ToolExecutor adapter backed by src.core.tool_executor."""

from __future__ import annotations

import copy
from typing import Any, Callable, Dict

from src.core.tool_executor import ToolCallRequest
from src.core.tool_executor import ToolExecutor as CoreToolExecutor


class ToolExecutor:
    """Synchronous + async tool executor enforcing deep-copy argument isolation."""

    def __init__(self, core: CoreToolExecutor | None = None) -> None:
        self._core = core or CoreToolExecutor()

    def register_tool(self, name: str, fn: Callable[..., Any], tier: int = 1) -> None:
        self._core.register_tool(name=name, fn=fn, tier=tier)

    def execute(self, request: ToolCallRequest) -> Any:
        """Deep-copy arguments and execute the registered tool handler."""
        return self._core.execute_sync(
            ToolCallRequest(
                tool_name=request.tool_name,
                arguments=copy.deepcopy(request.arguments),
                idempotency_key=request.idempotency_key,
            )
        )

    async def execute_async(self, request: ToolCallRequest) -> Any:
        res = await self._core.execute(request)
        return res.raw_data if res.raw_data is not None else res.content


__all__ = ["ToolCallRequest", "ToolExecutor"]
