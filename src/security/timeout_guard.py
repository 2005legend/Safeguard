"""Cross-platform async/sync Timeout Guard (DESIGN.md Section 5.10)."""

from __future__ import annotations

import asyncio
import inspect
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Coroutine, Optional, Union


class TimeoutGuard:
    """Enforces wall-clock deadlines on async coroutines and sync callables."""

    def __init__(self, default_timeout: float = 30.0, max_workers: int = 10) -> None:
        self.default_timeout = float(default_timeout)
        self.executor = ThreadPoolExecutor(max_workers=max_workers)

    async def with_timeout(
        self,
        operation: Union[Coroutine[Any, Any, Any], Callable[[], Any]],
        timeout: Optional[float] = None,
    ) -> Any:
        """Execute ``operation`` under ``timeout`` seconds (never uses SIGALRM)."""
        deadline = self.default_timeout if timeout is None else float(timeout)

        if inspect.iscoroutine(operation):
            return await asyncio.wait_for(operation, timeout=deadline)

        if callable(operation):
            loop = asyncio.get_running_loop()
            future = loop.run_in_executor(self.executor, operation)
            try:
                return await asyncio.wait_for(future, timeout=deadline)
            except asyncio.TimeoutError:
                future.cancel()
                raise

        raise TypeError(
            f"Operation must be coroutine or callable, got {type(operation).__name__}"
        )

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)

    def __del__(self) -> None:
        try:
            self.executor.shutdown(wait=False, cancel_futures=True)
        except Exception:  # noqa: BLE001
            pass
