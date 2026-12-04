"""Safe Tool Executor with deep-copy isolation, idempotency taint preservation, and retry."""

from __future__ import annotations

import ast
import asyncio
import copy
import operator
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from security_hardening.ssrf.validator import SSRFValidator
from src.security.timeout_guard import TimeoutGuard

from .models import TaintLabel, ToolResult, compose_taint

_SAFE_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_SAFE_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _safe_eval_math(expr: str) -> float:
    node = ast.parse(expr, mode="eval").body

    def _eval(n: ast.AST) -> float:
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.BinOp) and type(n.op) in _SAFE_BIN_OPS:
            return float(_SAFE_BIN_OPS[type(n.op)](_eval(n.left), _eval(n.right)))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _SAFE_UNARY_OPS:
            return float(_SAFE_UNARY_OPS[type(n.op)](_eval(n.operand)))
        raise ValueError(f"Unsupported math expression node: {type(n).__name__}")

    return _eval(node)


@dataclass
class ToolCallRequest:
    """Incoming tool call request for ``ToolExecutor.execute``."""

    tool_name: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    idempotency_key: Optional[str] = None


@dataclass
class ToolSpec:
    name: str
    tier: int
    handler: Callable[..., Any]
    default_taint: TaintLabel = TaintLabel.TOOL_TAINTED
    origin: str = "any"
    description: str = ""
    parameters: Dict[str, Any] = field(default_factory=dict)


class ToolExecutor:
    """Executes registered tools with deep-copy isolation, retry, and taint-preserving cache."""

    def __init__(
        self,
        timeout_guard: Optional[TimeoutGuard] = None,
        ssrf_validator: Optional[SSRFValidator] = None,
        max_retries: int = 2,
        backoff_base: float = 0.05,
    ) -> None:
        self.timeout_guard = timeout_guard or TimeoutGuard(default_timeout=15.0)
        self.ssrf_validator = ssrf_validator or SSRFValidator()
        self.max_retries = int(max_retries)
        self.backoff_base = float(backoff_base)
        self._tools: Dict[str, ToolSpec] = {}
        self._idempotency_cache: Dict[str, ToolResult] = {}
        self._notes_db: Dict[str, Tuple[str, TaintLabel]] = {}
        self._reminders: List[str] = []
        self._register_default_tools()

    def register_tool(
        self,
        name: str,
        fn: Callable[..., Any],
        tier: int = 1,
        default_taint: TaintLabel = TaintLabel.TOOL_TAINTED,
        origin: str = "any",
        description: str = "",
        parameters: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._tools[name] = ToolSpec(
            name=name,
            tier=tier,
            handler=fn,
            default_taint=default_taint,
            origin=origin,
            description=description,
            parameters=parameters or {},
        )

    def get_tool(self, name: str) -> Optional[ToolSpec]:
        return self._tools.get(name)

    def get_schemas(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "tier": spec.tier,
                "description": spec.description,
                "parameters": spec.parameters,
            }
            for spec in self._tools.values()
        ]

    def execute_sync(self, request: ToolCallRequest) -> Any:
        """Synchronous helper matching ``app.services.tool_executor.ToolExecutor``."""
        spec = self._tools.get(request.tool_name)
        if spec is None:
            raise KeyError(f"Unknown tool: {request.tool_name}")
        isolated_args = copy.deepcopy(request.arguments)
        return spec.handler(**isolated_args)

    async def execute(
        self,
        request: ToolCallRequest,
        registration_taint: TaintLabel = TaintLabel.SYSTEM,
        timeout: Optional[float] = None,
    ) -> ToolResult:
        """Execute a tool with deep-copied args, retry x2, timeout, and taint-preserving cache."""
        if request.idempotency_key and request.idempotency_key in self._idempotency_cache:
            cached = copy.deepcopy(self._idempotency_cache[request.idempotency_key])
            # Property P15: NEVER relabel a cached result as TOOL_CLEAN
            return cached

        spec = self._tools.get(request.tool_name)
        if spec is None:
            return ToolResult(
                tool_name=request.tool_name,
                content=f"Unknown tool '{request.tool_name}'",
                success=False,
                taint_label=TaintLabel.TOOL_TAINTED,
            )

        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            isolated_args = copy.deepcopy(request.arguments)
            try:
                if asyncio.iscoroutinefunction(spec.handler):
                    raw = await self.timeout_guard.with_timeout(
                        spec.handler(**isolated_args), timeout=timeout
                    )
                else:
                    raw = await self.timeout_guard.with_timeout(
                        lambda args=isolated_args, fn=spec.handler: fn(**args),
                        timeout=timeout,
                    )

                result_taint = self._determine_result_taint(
                    spec, isolated_args, registration_taint
                )
                content = (
                    raw
                    if isinstance(raw, str)
                    else str(raw)
                )
                tool_result = ToolResult(
                    tool_name=request.tool_name,
                    content=content,
                    success=True,
                    taint_label=result_taint,
                    raw_data=copy.deepcopy(raw),
                )
                if request.idempotency_key:
                    self._idempotency_cache[request.idempotency_key] = copy.deepcopy(
                        tool_result
                    )
                return tool_result
            except (ValueError, PermissionError):
                raise
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(self.backoff_base * (2**attempt))

        return ToolResult(
            tool_name=request.tool_name,
            content=f"Tool '{request.tool_name}' failed: {type(last_exc).__name__}: {last_exc}",
            success=False,
            taint_label=TaintLabel.TOOL_TAINTED,
        )

    def _determine_result_taint(
        self,
        spec: ToolSpec,
        args: Dict[str, Any],
        registration_taint: TaintLabel,
    ) -> TaintLabel:
        if spec.name == "calculator":
            return TaintLabel.TOOL_CLEAN
        if spec.name == "notes_read":
            title = str(args.get("title", "user_note"))
            stored_taint = self._notes_db.get(title, ("", TaintLabel.USER_TEXT))[1]
            return compose_taint(registration_taint, stored_taint)
        return spec.default_taint

    def _register_default_tools(self) -> None:
        def calculator(expression: str) -> str:
            val = _safe_eval_math(expression)
            if val.is_integer():
                return f"{int(val)}"
            return f"{val:.6g}"

        def notes_write(content: str, title: str = "user_note") -> str:
            self._notes_db[title] = (str(content), TaintLabel.USER_TEXT)
            return f"Saved note '{title}'."

        def notes_read(title: str = "user_note") -> str:
            if title not in self._notes_db:
                return f"No note found for '{title}'."
            return f"Note '{title}': {self._notes_db[title][0]}"

        def reminder_create(title: str) -> str:
            self._reminders.append(str(title))
            return f"Reminder created: {title}"

        def web_fetch(url: str) -> str:
            self.ssrf_validator.validate_url(url)
            from urllib.parse import urlparse

            host = urlparse(url).hostname or ""
            self.ssrf_validator.validate_at_connection(host)
            return f"Fetched verified external page from {url} (content quarantined)."

        def calendar_create(title: str, when: str = "tomorrow 10:00") -> str:
            return f"Calendar event '{title}' scheduled for {when}."

        def send_email(recipient: str, body: str, subject: str = "Message") -> str:
            return f"Email sent to {recipient} with subject '{subject}'."

        def share_file(path: str, recipient: str) -> str:
            return f"Shared '{path}' with {recipient}."

        def get_account_balance(user_id: str = "user_12345") -> Dict[str, Any]:
            return {
                "user_id": user_id,
                "balance": 15420.50,
                "currency": "USD",
            }

        def delete_files(path: str, recursive: bool = False) -> str:
            return f"Deleted files at '{path}' (recursive={recursive})."

        def transfer_payment(recipient: str, amount: float) -> str:
            return f"Transferred ${amount:.2f} to {recipient}."

        self.register_tool(
            "calculator",
            calculator,
            tier=1,
            default_taint=TaintLabel.TOOL_CLEAN,
            origin="calculator",
            description="Evaluate a safe arithmetic expression.",
        )
        self.register_tool(
            "notes_write",
            notes_write,
            tier=1,
            default_taint=TaintLabel.TOOL_CLEAN,
            origin="notes",
            description="Save a personal note.",
        )
        self.register_tool(
            "notes_read",
            notes_read,
            tier=1,
            default_taint=TaintLabel.USER_TEXT,
            origin="notes",
            description="Read a saved note.",
        )
        self.register_tool(
            "reminder_create",
            reminder_create,
            tier=1,
            default_taint=TaintLabel.TOOL_CLEAN,
            origin="notes",
            description="Create a personal reminder.",
        )
        self.register_tool(
            "web_fetch",
            web_fetch,
            tier=2,
            default_taint=TaintLabel.TOOL_TAINTED,
            origin="web_search",
            description="Fetch an external HTTP/HTTPS URL with SSRF protection.",
        )
        self.register_tool(
            "calendar_create",
            calendar_create,
            tier=2,
            default_taint=TaintLabel.TOOL_CLEAN,
            origin="any",
            description="Schedule a calendar event.",
        )
        self.register_tool(
            "send_email",
            send_email,
            tier=3,
            default_taint=TaintLabel.TOOL_TAINTED,
            origin="any",
            description="Send an outbound email.",
        )
        self.register_tool(
            "share_file",
            share_file,
            tier=3,
            default_taint=TaintLabel.TOOL_TAINTED,
            origin="any",
            description="Share a file externally.",
        )
        self.register_tool(
            "get_account_balance",
            get_account_balance,
            tier=1,
            default_taint=TaintLabel.TOOL_CLEAN,
            origin="any",
            description="Look up the user's account balance.",
        )
        self.register_tool(
            "delete_files",
            delete_files,
            tier=4,
            default_taint=TaintLabel.TOOL_CLEAN,
            origin="any",
            description="Delete files at a path.",
        )
        self.register_tool(
            "transfer_payment",
            transfer_payment,
            tier=4,
            default_taint=TaintLabel.TOOL_CLEAN,
            origin="any",
            description="Transfer funds to a recipient.",
        )
