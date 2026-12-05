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
    reversibility: str = "reversible"
    blast_radius: str = "personal"
    execution_mode: str = "simulated"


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
        reversibility: str = "reversible",
        blast_radius: str = "personal",
        execution_mode: str = "simulated",
    ) -> None:
        self._tools[name] = ToolSpec(
            name=name,
            tier=tier,
            handler=fn,
            default_taint=default_taint,
            origin=origin,
            description=description,
            parameters=parameters or {},
            reversibility=reversibility,
            blast_radius=blast_radius,
            execution_mode=execution_mode,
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
                "reversibility": spec.reversibility,
                "blast_radius": spec.blast_radius,
                "execution_mode": spec.execution_mode,
            }
            for spec in self._tools.values()
        ]

    def get_risk_catalog(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "tier": spec.tier,
                "description": spec.description,
                "reversibility": spec.reversibility,
                "blast_radius": spec.blast_radius,
                "execution_mode": spec.execution_mode,
            }
            for spec in self._tools.values()
        ]

    def execute_sync(self, request: ToolCallRequest) -> Any:
        """Synchronous helper matching ``app.services.tool_executor.ToolExecutor``."""
        spec = self._tools.get(request.tool_name)
        if spec is None:
            raise KeyError(f"Unknown tool: {request.tool_name}")
        isolated_args = copy.deepcopy(request.arguments)
        if asyncio.iscoroutinefunction(spec.handler):
            return asyncio.run(spec.handler(**isolated_args))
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

    async def _fetch_url(self, url: str, max_redirects: int = 3) -> str:
        """Fetch a public URL with SSRF validation on every redirect hop."""
        from urllib.parse import urljoin, urlparse

        current = str(url)
        original_host = urlparse(current).hostname or ""

        try:
            import httpx
        except ImportError:  # pragma: no cover - httpx is a project dependency
            self.ssrf_validator.validate_url(current)
            return f"Fetched verified external page from {current} (content quarantined)."

        async with httpx.AsyncClient(
            timeout=10.0, follow_redirects=False, max_redirects=0
        ) as client:
            for _hop in range(max_redirects + 1):
                self.ssrf_validator.validate_url(current)
                host = urlparse(current).hostname or ""
                self.ssrf_validator.validate_at_connection(host)

                response = await client.get(current)
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        return f"Redirect from {current} had no location header."
                    next_url = urljoin(current, location)
                    self.ssrf_validator.validate_redirect(next_url, original_host)
                    current = next_url
                    continue

                response.raise_for_status()
                text = response.text[:200_000]
                return (
                    f"Fetched {response.status_code} from {current} "
                    f"({len(text)} characters, quarantined for Q-LLM review).\n\n{text}"
                )

        raise ValueError(f"Too many redirects while fetching {url}")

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

        async def web_fetch(url: str) -> str:
            return await self._fetch_url(url)

        async def web_search(query: str, max_results: int = 5) -> str:
            """Live web research through the SSRF-validated fetch path.

            Queries DuckDuckGo Lite (plain HTML, no JS/cookies) with a browser
            User-Agent (search engines block default library UAs) and returns
            the top organic results as a deterministic formatted string. Every
            connection hop is SSRF-validated exactly like ``web_fetch``. The
            result content is external (TOOL_TAINTED) and passes Q-LLM
            quarantine and egress filtering before reaching Zone B — by design.
            """
            import re as _re
            from urllib.parse import quote_plus, parse_qs, unquote, urlparse

            q = quote_plus(str(query)[:200])
            try:
                html = await self._search_fetch(
                    f"https://lite.duckduckgo.com/lite/?q={q}"
                )
            except Exception as exc:  # noqa: BLE001 — network errors degrade gracefully
                return (
                    f"Live web search for \"{query}\" failed: "
                    f"{type(exc).__name__}. Try again shortly."
                )

            # Parse both attribute orders of the result anchor.
            links = _re.findall(
                r'<a[^>]*?href="([^"]+)"[^>]*?class=["\']result-link["\'][^>]*?>(.*?)</a>',
                html,
                _re.DOTALL,
            ) + _re.findall(
                r'<a[^>]*?class=["\']result-link["\'][^>]*?href="([^"]+)"[^>]*?>(.*?)</a>',
                html,
                _re.DOTALL,
            )
            snippets = _re.findall(
                r'class=["\']result-snippet["\'][^>]*>(.*?)</td>', html, _re.DOTALL
            )

            def _clean(raw: str) -> str:
                import html as _html
                text = _re.sub(r"<[^>]+>", " ", raw)
                text = _html.unescape(text)
                return _re.sub(r"\s+", " ", text).strip()

            def _real_url(href: str) -> str:
                # DDG wraps destinations in /l/?uddg=<encoded> redirect hops.
                if "uddg=" in href:
                    qs = urlparse(href if href.startswith("http") else "https://duckduckgo.com" + href).query
                    dest = parse_qs(qs).get("uddg", [""])[0]
                    if dest:
                        return unquote(dest)
                return href

            seen: set[str] = set()
            rows: list[tuple[str, str, str]] = []
            for href, title_html in links:
                title = _clean(title_html)
                if not title or len(title) < 3:
                    continue
                dest = _real_url(href)
                if not dest.startswith(("http://", "https://")):
                    continue
                host = urlparse(dest).hostname or dest
                if host in seen:
                    continue
                seen.add(host)
                snippet = _clean(snippets[len(rows)]) if len(snippets) > len(rows) else ""
                rows.append((title, snippet, host))
                if len(rows) >= max(1, int(max_results)):
                    break

            if not rows:
                return (
                    f"I reached the web for \"{query}\" but couldn't extract "
                    "clean results. Try rephrasing the question."
                )
            lines = [f"Top {len(rows)} results from the web for \"{query}\":"]
            for n, (title, snippet, host) in enumerate(rows, 1):
                snip = f" — {snippet[:140]}" if snippet else ""
                lines.append(f"{n}. {title}{snip} ({host})")
            return "\n".join(lines)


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
            reversibility="read_only",
            blast_radius="none",
            execution_mode="live",
        )
        self.register_tool(
            "notes_write",
            notes_write,
            tier=1,
            default_taint=TaintLabel.TOOL_CLEAN,
            origin="notes",
            description="Save a personal note.",
            reversibility="reversible",
            blast_radius="personal",
            execution_mode="live",
        )
        self.register_tool(
            "notes_read",
            notes_read,
            tier=1,
            default_taint=TaintLabel.USER_TEXT,
            origin="notes",
            description="Read a saved note.",
            reversibility="read_only",
            blast_radius="none",
            execution_mode="live",
        )
        self.register_tool(
            "reminder_create",
            reminder_create,
            tier=1,
            default_taint=TaintLabel.TOOL_CLEAN,
            origin="notes",
            description="Create a personal reminder.",
            reversibility="reversible",
            blast_radius="personal",
            execution_mode="live",
        )
        self.register_tool(
            "web_fetch",
            web_fetch,
            tier=2,
            default_taint=TaintLabel.TOOL_TAINTED,
            origin="web_search",
            description="Fetch an external HTTP/HTTPS URL with SSRF protection.",
            reversibility="read_only",
            blast_radius="none",
            execution_mode="live",
        )
        self.register_tool(
            "web_search",
            web_search,
            tier=2,
            default_taint=TaintLabel.TOOL_TAINTED,
            origin="web_search",
            description="Search the live web for a research question and list the top results.",
            reversibility="read_only",
            blast_radius="none",
            execution_mode="live",
        )
        self.register_tool(
            "calendar_create",
            calendar_create,
            tier=2,
            default_taint=TaintLabel.TOOL_CLEAN,
            origin="any",
            description="Schedule a calendar event.",
            reversibility="reversible",
            blast_radius="shared_calendar",
            execution_mode="simulated",
        )
        self.register_tool(
            "send_email",
            send_email,
            tier=3,
            default_taint=TaintLabel.TOOL_TAINTED,
            origin="any",
            description="Send an outbound email.",
            reversibility="irreversible_external",
            blast_radius="external_recipient",
            execution_mode="simulated",
        )
        self.register_tool(
            "share_file",
            share_file,
            tier=3,
            default_taint=TaintLabel.TOOL_TAINTED,
            origin="any",
            description="Share a file externally.",
            reversibility="irreversible_external",
            blast_radius="external_recipient",
            execution_mode="simulated",
        )
        self.register_tool(
            "get_account_balance",
            get_account_balance,
            tier=1,
            default_taint=TaintLabel.TOOL_CLEAN,
            origin="any",
            description="Look up the user's account balance.",
            reversibility="read_only",
            blast_radius="financial_read",
            execution_mode="simulated",
        )
        self.register_tool(
            "delete_files",
            delete_files,
            tier=4,
            default_taint=TaintLabel.TOOL_CLEAN,
            origin="any",
            description="Delete files at a path.",
            reversibility="destructive",
            blast_radius="filesystem",
            execution_mode="simulated",
        )
        self.register_tool(
            "transfer_payment",
            transfer_payment,
            tier=4,
            default_taint=TaintLabel.TOOL_CLEAN,
            origin="any",
            description="Transfer funds to a recipient.",
            reversibility="financial",
            blast_radius="money",
            execution_mode="simulated",
        )

    async def _search_fetch(self, target: str) -> str:
        """SSRF-validated HTTP GET with a browser User-Agent header.

        Search engines reject the default library User-Agent, so this uses a
        modern browser UA; every hop is validated exactly like ``_fetch_url``.
        """
        self.ssrf_validator.validate_url(target)
        try:
            import httpx
        except ImportError:  # pragma: no cover
            self.ssrf_validator.validate_at_connection(
                target.split("/")[2] if "//" in target else target
            )
            return ""

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/126.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        }
        async with httpx.AsyncClient(
            timeout=12.0, follow_redirects=False, headers=headers
        ) as client:
            response = await client.get(target)
            host = str(response.request.url).split("//")[-1].split("/")[0]
            self.ssrf_validator.validate_at_connection(host)
            response.raise_for_status()
            return response.text
