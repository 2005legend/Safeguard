"""Application wiring for the security-hardening components.

There is no pre-existing application entry point in this work package, so this
module provides the integration surface: every voice/config/memory/SSRF/egress/
audit/friction/origin component is composed into one pipeline that the request
handler is expected to call.
"""

from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

from .audit.chain import AuditChain
from .egress.filter import EgressFilter, RedactionResult
from .friction.system import FrictionSystem
from .memory.system import MemorySystem
from .origin.tracker import AuthorizationChecker, OriginTracker
from .shared import Origin
from .ssrf.validator import SSRFValidator
from .violations import SecurityErrorHandler, SecurityViolation, SecurityViolationType
from .voice.api import Language, TranscriptionRecord, VoiceAPI


class SecurityPipeline:
    """Composes the hardening components into a single request path."""

    def __init__(
        self,
        voice: VoiceAPI,
        ssrf_validator: SSRFValidator,
        egress_filter: EgressFilter,
        audit_chain: AuditChain,
        friction_system: FrictionSystem,
        memory_system: Optional[MemorySystem] = None,
        origin_tracker: Optional[OriginTracker] = None,
        auth_checker: Optional[AuthorizationChecker] = None,
        error_handler: Optional[SecurityErrorHandler] = None,
    ) -> None:
        self.voice = voice
        self.ssrf = ssrf_validator
        self.egress = egress_filter
        self.audit = audit_chain
        self.friction = friction_system
        self.memory = memory_system
        self.origin_tracker = origin_tracker or OriginTracker()
        self.auth_checker = auth_checker or AuthorizationChecker()
        self.error_handler = error_handler or SecurityErrorHandler()

    # ---------------------------------------------------------------- voice

    async def transcribe(
        self, audio_blob: bytes, language: Optional[Language] = None
    ) -> Tuple[TranscriptionRecord, Optional[str]]:
        record = await self.voice.transcribe_audio(audio_blob, language)
        readback = (
            self.voice.readback_prompt(record)
            if self.voice.should_trigger_readback(record)
            else None
        )
        return record, readback

    # ----------------------------------------------------------------- SSRF

    def validate_fetch(self, url: str) -> str:
        """Validate a URL and return the hostname to re-check before connect."""
        try:
            self.ssrf.validate_url(url)
        except ValueError as exc:
            self._violation(
                SecurityViolationType.SSRF_ATTEMPT, "unknown", str(exc)
            )
            raise
        hostname = urlparse(url).hostname or ""
        return hostname

    def before_connect(self, hostname: str) -> None:
        try:
            self.ssrf.validate_at_connection(hostname)
        except ValueError as exc:
            self._violation(
                SecurityViolationType.SSRF_ATTEMPT, "unknown", str(exc)
            )
            raise

    def on_redirect(self, location: str, original_hostname: str) -> None:
        try:
            self.ssrf.validate_redirect(location, original_hostname)
        except ValueError as exc:
            self._violation(
                SecurityViolationType.SSRF_ATTEMPT, "unknown", str(exc)
            )
            raise

    # --------------------------------------------------------------- egress

    def filter_outbound(
        self,
        text: str,
        context_window: Optional[str] = None,
        memory_values: Optional[Dict[str, str]] = None,
    ) -> RedactionResult:
        result = self.egress.filter_response(text, context_window, memory_values)
        if result.blocked:
            session_id = ""
            self._violation(
                SecurityViolationType.EGRESS_BLOCK,
                session_id,
                f"Outbound URL exfiltration blocked: {result.redactions}",
            )
        return result

    # -------------------------------------------------------------- origins

    def verify_audit(self, session_id: str = "") -> bool:
        """Verify the audit chain and report tampering through the handler."""
        valid = self.audit.verify_chain()
        if not valid:
            self._violation(
                SecurityViolationType.AUDIT_TAMPER,
                session_id,
                self.audit.last_verification_error
                or "Audit chain verification failed",
            )
        return valid

    def authorize_tool(
        self,
        tool_name: str,
        origin: Origin,
        user_request_present: bool,
        session_id: str = "",
    ) -> bool:
        allowed = self.auth_checker.authorize_invocation(
            tool_name, origin, user_request_present
        )
        if not allowed:
            self._violation(
                SecurityViolationType.AUTONOMOUS_CHAIN,
                session_id,
                f"Blocked {origin.value} invocation of tool '{tool_name}'",
            )
        return allowed

    def run_tool_invocation(
        self,
        tool_name: str,
        args: Dict[str, Any],
        origin: Origin,
        user_request_present: bool,
        session_id: str,
        tier: Optional[int] = None,
        friction_multiplier: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Authorize, audit, and (optionally) delay a tool invocation.

        Raises:
            PermissionError: autonomous TOOL_DERIVED invocation without a user
                request (the invocation is still audited and logged).
        """
        invocation_id = self.origin_tracker.record_invocation(
            tool_name, args, origin
        )
        allowed = self.auth_checker.authorize_invocation(
            tool_name, origin, user_request_present
        )

        self.audit.append(
            "tool_call",
            session_id,
            {
                "tool": tool_name,
                "args": args,
                "origin": origin.value,
                "allowed": allowed,
                "invocation_id": invocation_id,
            },
        )

        if not allowed:
            self._violation(
                SecurityViolationType.AUTONOMOUS_CHAIN,
                session_id,
                f"Blocked {origin.value} invocation of tool '{tool_name}'",
            )
            raise PermissionError(
                f"Blocked {origin.value} invocation of tool '{tool_name}' "
                f"without a matching user request"
            )

        delay = None
        if tier is not None:
            delay = self.friction.calculate_delay(tier, friction_multiplier)

        return {"invocation_id": invocation_id, "delay": delay}

    # ------------------------------------------------------------- helpers

    def _violation(
        self,
        violation_type: SecurityViolationType,
        session_id: str,
        details: str,
    ) -> str:
        return self.error_handler.handle_violation(
            SecurityViolation(
                violation_type=violation_type,
                session_id=session_id,
                details=details,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
        )
