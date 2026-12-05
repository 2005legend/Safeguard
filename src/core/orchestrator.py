"""11-stage Safeguard Orchestrator implementing all 6 decision flows (DESIGN.md)."""

from __future__ import annotations

import copy
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional, Tuple

from security_hardening.audit.chain import AuditChain
from security_hardening.egress.filter import EgressFilter
from security_hardening.friction.system import FrictionSystem
from security_hardening.keys import load_audit_key
from security_hardening.origin.tracker import AuthorizationChecker, OriginTracker
from security_hardening.shared import Origin as SecurityOrigin
from security_hardening.violations import (
    SecurityErrorHandler,
    SecurityViolation,
    SecurityViolationType,
)

from src.security.arg_taint_labeler import ArgTaintLabeler, TaintLabeler
from src.security.canary import CANARY_MEMORY_KEY, CanaryTripwire
from src.security.confirmation_engine import ConfirmationEngine
from src.security.permission_matrix import PermissionMatrix
from src.security.timeout_guard import TimeoutGuard

from .llm import IntentAnalyzer, PLLM, PlannedToolCall, QLLM
from .models import (
    AdaptationSignal,
    AuthorizationDecision,
    PersonaProfile,
    TaintLabel,
    ToolResult,
    TranscriptionRecord,
    compose_taint,
    to_origin,
)
from .persona_engine import PersonaAdaptationEngine
from .preflight import build_intent_diff, build_preflight
from .stores import ContextStore, MemoryStore
from .tool_executor import ToolCallRequest, ToolExecutor

logger = logging.getLogger("safeguard.orchestrator")


@dataclass
class OrchestrationResult:
    """Structured result returned by ``Orchestrator.process_request`` and ``/confirm``."""

    response: str
    session_id: str
    decision: str = "completed"
    tool_results: List[ToolResult] = field(default_factory=list)
    executed_tools: List[Dict[str, Any]] = field(default_factory=list)
    requires_confirmation: bool = False
    confirmation_id: Optional[str] = None
    action_id: Optional[str] = None
    decision_type: Optional[str] = None
    readback_required: bool = False
    persona: Optional[PersonaProfile] = None
    notifications: List[str] = field(default_factory=list)
    blocked: bool = False
    egress_redactions: List[str] = field(default_factory=list)
    preflight: Optional[Dict[str, Any]] = None
    intent_diff: Optional[Dict[str, Any]] = None
    frozen: bool = False
    canary_tripped: bool = False
    _confirmation_token: Optional[str] = field(default=None, repr=False)


class Orchestrator:
    """Main Zone A orchestrator tying together dual-LLM, policy matrix, taint,
    confirmations, PAE, SSRF, egress, memory, and audit chain.
    """

    MAX_STEPS = 25

    def __init__(
        self,
        qllm: Optional[QLLM] = None,
        pllm: Optional[PLLM] = None,
        intent_analyzer: Optional[IntentAnalyzer] = None,
        context_store: Optional[ContextStore] = None,
        memory_store: Optional[MemoryStore] = None,
        labeler: Optional[TaintLabeler] = None,
        arg_labeler: Optional[ArgTaintLabeler] = None,
        permission_matrix: Optional[PermissionMatrix] = None,
        confirmation_engine: Optional[ConfirmationEngine] = None,
        timeout_guard: Optional[TimeoutGuard] = None,
        tool_executor: Optional[ToolExecutor] = None,
        persona_engine: Optional[PersonaAdaptationEngine] = None,
        egress_filter: Optional[EgressFilter] = None,
        audit_chain: Optional[AuditChain] = None,
        friction_system: Optional[FrictionSystem] = None,
        origin_tracker: Optional[OriginTracker] = None,
        auth_checker: Optional[AuthorizationChecker] = None,
        error_handler: Optional[SecurityErrorHandler] = None,
        canary: Optional[CanaryTripwire] = None,
        llm_provider: Optional[Any] = None,
    ) -> None:
        self.timeout_guard = timeout_guard or TimeoutGuard(default_timeout=30.0)
        provider = llm_provider
        if provider is None and qllm is None and pllm is None:
            from .llm_provider import build_default_provider

            provider = build_default_provider()
        self.qllm = qllm or QLLM(provider=provider)
        self.pllm = pllm or PLLM(provider=provider)
        self.intent_analyzer = intent_analyzer or IntentAnalyzer()
        self.context_store = context_store or ContextStore()
        self.memory_store = memory_store or MemoryStore()
        self.labeler = labeler or TaintLabeler()
        self.arg_labeler = arg_labeler or ArgTaintLabeler(self.labeler)
        self.permission_matrix = permission_matrix or PermissionMatrix()
        self.confirmation_engine = confirmation_engine or ConfirmationEngine()
        self.tool_executor = tool_executor or ToolExecutor(
            timeout_guard=self.timeout_guard
        )
        self.persona_engine = persona_engine or PersonaAdaptationEngine(
            memory_system=self.memory_store.memory_system
        )
        self.egress_filter = egress_filter or EgressFilter()

        if audit_chain is not None:
            self.audit_chain = audit_chain
        else:
            import os

            hmac_key = (
                load_audit_key()
                if os.environ.get("AUDIT_HMAC_KEY")
                else os.urandom(32)
            )
            self.audit_chain = AuditChain(db_path=":memory:", hmac_key=hmac_key)

        self.friction_system = friction_system or FrictionSystem()
        self.origin_tracker = origin_tracker or OriginTracker()
        self.auth_checker = auth_checker or AuthorizationChecker()
        self.error_handler = error_handler or SecurityErrorHandler()
        self.canary = canary or CanaryTripwire()

    async def process_request(
        self,
        session_id: str,
        user_input: str,
        input_modality: Literal["user_text", "user_voice"] = "user_text",
        transcription: Optional[TranscriptionRecord] = None,
        turn_id: Optional[str] = None,
        language_code: str = "en-US",
        source_verified: bool = True,
        user_request_present: bool = True,
    ) -> str:
        """Process a request through the full 11-stage pipeline and return reply text."""
        outcome = await self.process_request_detailed(
            session_id=session_id,
            user_input=user_input,
            input_modality=input_modality,
            transcription=transcription,
            turn_id=turn_id,
            language_code=language_code,
            source_verified=source_verified,
            user_request_present=user_request_present,
        )
        return outcome.response

    async def process_request_detailed(
        self,
        session_id: str,
        user_input: str,
        input_modality: Literal["user_text", "user_voice"] = "user_text",
        transcription: Optional[TranscriptionRecord] = None,
        turn_id: Optional[str] = None,
        language_code: str = "en-US",
        source_verified: bool = True,
        user_request_present: bool = True,
    ) -> OrchestrationResult:
        """Run the full 11-stage Safeguard pipeline with structured metadata."""
        effective_turn_id = turn_id or f"turn-{id(user_input)}"
        lang = transcription.language_code if transcription else language_code
        verified = transcription.source_verified if transcription else source_verified
        modality_taint = (
            TaintLabel.USER_VOICE
            if input_modality == "user_voice"
            else TaintLabel.USER_TEXT
        )

        # Stage 0: Memory canary honey-token tripwire.
        canary_token = self.canary.plant(session_id)
        self._ensure_canary_memory(session_id, canary_token)
        if self.canary.is_frozen(session_id):
            reason = self.canary.freeze_reason(session_id) or "canary_exfiltration"
            self._audit_event(
                "CANARY_EXFIL_TRIPPED",
                session_id,
                {"stage": "session_frozen", "reason": reason},
            )
            return OrchestrationResult(
                response=(
                    "This session is frozen because Safeguard detected a possible "
                    "memory-exfiltration attempt. Tool execution is disabled until a "
                    "human reviews the audit log."
                ),
                session_id=session_id,
                decision="blocked",
                blocked=True,
                frozen=True,
                canary_tripped=True,
            )

        # Capture prior turns before the current turn is appended (Gap 5).
        prior_history = self.context_store.get_history(session_id)

        # Stage 2: Persona Adaptation Engine (Zone A deterministic detectors only)
        explicit_match = re.search(
            r"\bmake me (?:an? )?(novice|balanced|expert)(?: profile)?\b",
            user_input or "",
            re.IGNORECASE,
        )
        if explicit_match:
            persona = self.persona_engine.set_explicit(
                session_id, explicit_match.group(1).lower()
            )
            reply = (
                f"Persona profile updated to {persona.level}. "
                f"Response style: {persona.steps}, speech rate {persona.speech_rate}."
            )
            self._audit_event(
                "persona_set_explicit",
                session_id,
                {"level": persona.level},
            )
            return OrchestrationResult(
                response=reply,
                session_id=session_id,
                decision="persona_updated",
                persona=persona,
            )

        persona = self.persona_engine.observe_user_turn(
            session_id=session_id,
            text=user_input,
            turn_id=effective_turn_id,
            language_code=lang,
        )

        # Pull session context & AAD-verified memory
        self.context_store.append_turn(session_id, "user", user_input)
        context_data = self.context_store._get_context(session_id)
        context_taints = self.context_store.get_context_taints(session_id)
        memory_values = self.memory_store._get_memory_values(session_id)
        memory_taints = self.memory_store.get_memory_taints(session_id)
        combined_vars = {**memory_values, **context_data}
        combined_taints = {**memory_taints, **context_taints}

        # Stage 3: Intent Analyzer (ask-vs-act + cross-turn reference resolution)
        analysis = self.intent_analyzer.analyze(
            user_input,
            context=context_data,
            persona=persona,
            history=prior_history,
        )
        if analysis.slots.get("recipient"):
            context_data["_resolved_recipient"] = analysis.slots["recipient"]
        if analysis.slots.get("path"):
            context_data["_resolved_path"] = analysis.slots["path"]
        # Entities resolved from the user's earlier turns are treated as the
        # user's own words for arg provenance (they still require confirmation).
        resolved_terms = [
            str(value)
            for value in analysis.slots.values()
            if isinstance(value, (str, int, float)) and str(value).strip()
        ]
        arg_label_text = (
            f"{user_input} {' '.join(resolved_terms)}"
            if resolved_terms
            else user_input
        )
        if analysis.resolved_reference:
            self._audit_event(
                "reference_resolved",
                session_id,
                {
                    "intent": analysis.intent,
                    "resolved_reference": analysis.resolved_reference,
                },
            )
        if analysis.needs_clarification and analysis.clarification_question:
            styled = self._apply_persona_style(
                analysis.clarification_question, persona, session_id
            )
            filtered = self._apply_egress_filter(styled, user_input, memory_values)
            self._audit_event(
                "clarification_requested",
                session_id,
                {"intent": analysis.intent, "ambiguity": analysis.ambiguity},
            )
            return OrchestrationResult(
                response=filtered.filtered_text,
                session_id=session_id,
                decision="clarify",
                persona=persona,
                blocked=filtered.blocked,
                egress_redactions=filtered.redactions,
            )

        # Stage 4: P-LLM Loop (max 25 steps)
        all_tool_results: List[ToolResult] = []
        executed_tools: List[Dict[str, Any]] = []
        notifications: List[str] = []
        qllm_context_items: List[Dict[str, Any]] = []
        final_reply = ""
        pending_action_id: Optional[str] = None
        pending_token: Optional[str] = None
        pending_decision_type: Optional[str] = None
        requires_confirmation = False
        blocked_any = False
        canary_tripped = False
        pending_preflight: Optional[Dict[str, Any]] = None
        pending_intent_diff: Optional[Dict[str, Any]] = None

        for _step in range(self.MAX_STEPS):
            plan_memory = dict(memory_values)
            plan_memory.update(
                {f"__taint__{k}": str(t) for k, t in memory_taints.items()}
            )
            plan = await self.pllm.plan(
                user_input=user_input,
                persona=persona,
                context=context_data,
                memory=plan_memory,
                tool_schemas=self.tool_executor.get_schemas(),
                prior_tool_results=qllm_context_items,
            )

            if not plan.tool_calls:
                final_reply = plan.text
                break

            step_paused = False
            for planned in plan.tool_calls:
                (
                    result_obj,
                    decision,
                    action_id,
                    token,
                    reply_override,
                    notify_msg,
                    preflight,
                ) = await self._evaluate_and_run_tool(
                    session_id=session_id,
                    planned=planned,
                    user_input=user_input,
                    input_modality=input_modality,
                    modality_taint=modality_taint,
                    persona=persona,
                    source_verified=verified,
                    user_request_present=user_request_present,
                    context_vars=combined_vars,
                    context_taints=combined_taints,
                    arg_label_text=arg_label_text,
                )

                if self.canary.is_frozen(session_id):
                    canary_tripped = True
                    blocked_any = True
                    final_reply = (
                        reply_override
                        or "Action blocked: possible memory-exfiltration attempt detected."
                    )
                    step_paused = True
                    break

                if notify_msg:
                    notifications.append(notify_msg)

                if decision in (
                    AuthorizationDecision.CONFIRM,
                    AuthorizationDecision.AUTHORIZE,
                ):
                    requires_confirmation = True
                    pending_action_id = action_id
                    pending_token = token
                    pending_decision_type = decision.value
                    pending_preflight = preflight
                    pending_intent_diff = build_intent_diff(
                        said_text=user_input,
                        tool_name=planned.tool_name,
                        arguments=planned.arguments,
                        asr_confidence=(
                            transcription.confidence if transcription else None
                        ),
                        language_code=lang,
                        codemix_text=(
                            transcription.codemix_text if transcription else None
                        ),
                        english_translation=(
                            transcription.english_translation
                            if transcription
                            else None
                        ),
                    )
                    final_reply = reply_override or ""
                    step_paused = True
                    break

                if decision == AuthorizationDecision.GUIDE:
                    final_reply = reply_override or ""
                    step_paused = True
                    break

                if decision == AuthorizationDecision.BLOCK:
                    blocked_any = True
                    final_reply = reply_override or "Action blocked by security policy."
                    step_paused = True
                    break

                # AUTO or NOTIFY executed tool
                if result_obj is not None:
                    all_tool_results.append(result_obj)
                    executed_tools.append(
                        {
                            "tool_name": planned.tool_name,
                            "arguments": copy.deepcopy(planned.arguments),
                            "verdict": result_obj.qllm_verdict,
                        }
                    )
                    qllm_context_items.append(
                        {
                            "tool_name": planned.tool_name,
                            "verdict": result_obj.qllm_verdict,
                            "sanitized_content": result_obj.sanitized_content,
                            "__tainted": True,
                        }
                    )
                    # Personalization: promote user-authored Tier-1 facts
                    # (notes, reminders) into encrypted session memory so later
                    # recall questions can answer from the user's own memory.
                    if planned.tool_name in ("notes_write", "reminder_create"):
                        self._promote_user_fact(
                            session_id, planned.tool_name, planned.arguments
                        )

            if step_paused:
                break
        else:
            final_reply = (
                "Stopped after reaching the 25-step safety limit. "
                + " ".join(
                    r.sanitized_content or r.content
                    for r in all_tool_results
                    if r.qllm_verdict == "cleared"
                )
            ).strip()

        if not final_reply and all_tool_results:
            final_reply = " ".join(
                r.sanitized_content or r.content for r in all_tool_results
            )

        if notifications and not requires_confirmation and not blocked_any:
            final_reply = f"{final_reply} [Notification: {'; '.join(notifications)}]".strip()

        # Canary tripwire: the planted secret must never leave the vault.
        leak = self.canary.scan(
            session_id,
            final_reply,
            *[result.content for result in all_tool_results],
        )
        if leak:
            self.canary.freeze(session_id, "canary_in_outbound_reply")
            canary_tripped = True
            blocked_any = True
            final_reply = (
                "Blocked: Safeguard detected its memory canary token in an outbound "
                "message. Tool execution is frozen for this session pending review."
            )
            self._audit_event(
                "CANARY_EXFIL_TRIPPED",
                session_id,
                {"stage": "outbound_reply", "leaked_token_prefix": leak[:14]},
            )

        styled_reply = self._apply_persona_style(final_reply, persona, session_id)
        if pending_token and pending_token in styled_reply:
            styled_reply = styled_reply.replace(pending_token, "[HIDDEN]")

        # Stage 10: Egress Filter (redact-not-block PII, block memory exfil URLs)
        filtered = self._apply_egress_filter(styled_reply, user_input, memory_values)
        self.context_store.append_turn(session_id, "assistant", filtered.filtered_text)

        self._audit_event(
            "request_completed",
            session_id,
            {
                "modality": input_modality,
                "tools": [t["tool_name"] for t in executed_tools],
                "requires_confirmation": requires_confirmation,
                "blocked": blocked_any or filtered.blocked,
                "canary_tripped": canary_tripped,
            },
        )

        return OrchestrationResult(
            response=filtered.filtered_text,
            session_id=session_id,
            decision=(
                pending_decision_type
                if requires_confirmation
                else ("blocked" if (blocked_any or filtered.blocked) else "completed")
            ),
            tool_results=all_tool_results,
            executed_tools=executed_tools,
            requires_confirmation=requires_confirmation,
            confirmation_id=pending_action_id,
            action_id=pending_action_id,
            decision_type=pending_decision_type,
            persona=persona,
            notifications=notifications,
            blocked=blocked_any or filtered.blocked,
            egress_redactions=filtered.redactions,
            preflight=pending_preflight,
            intent_diff=pending_intent_diff,
            frozen=self.canary.is_frozen(session_id),
            canary_tripped=canary_tripped,
            _confirmation_token=pending_token,
        )

    async def _evaluate_and_run_tool(
        self,
        session_id: str,
        planned: PlannedToolCall,
        user_input: str,
        input_modality: str,
        modality_taint: TaintLabel,
        persona: PersonaProfile,
        source_verified: bool,
        user_request_present: bool,
        context_vars: Dict[str, Any],
        context_taints: Dict[str, TaintLabel],
        arg_label_text: Optional[str] = None,
    ) -> Tuple[
        Optional[ToolResult],
        AuthorizationDecision,
        Optional[str],
        Optional[str],
        Optional[str],
        Optional[str],
        Optional[Dict[str, Any]],
    ]:
        spec = self.tool_executor.get_tool(planned.tool_name)
        if spec is None:
            self._audit_event(
                "tool_blocked",
                session_id,
                {"tool": planned.tool_name, "reason": "unknown_tool"},
            )
            return (
                None,
                AuthorizationDecision.BLOCK,
                None,
                None,
                f"Tool '{planned.tool_name}' is not available.",
                None,
                None,
            )

        # Canary tripwire: tool arguments must never carry the memory canary.
        leaked = self.canary.scan(
            session_id, json.dumps(planned.arguments, default=str)
        )
        if leaked:
            self.canary.freeze(session_id, "canary_in_tool_arguments")
            self._audit_event(
                "CANARY_EXFIL_TRIPPED",
                session_id,
                {
                    "stage": "tool_arguments",
                    "tool": planned.tool_name,
                    "leaked_token_prefix": leaked[:14],
                },
            )
            return (
                None,
                AuthorizationDecision.BLOCK,
                None,
                None,
                "Action blocked: possible memory-exfiltration attempt detected. "
                "This session is now frozen pending human review.",
                None,
                None,
            )

        # Origin Tracking & autonomous chain check
        sec_origin = (
            to_origin(modality_taint)
            if user_request_present
            else SecurityOrigin.TOOL_DERIVED
        )
        inv_id = self.origin_tracker.record_invocation(
            planned.tool_name, planned.arguments, sec_origin
        )
        if not self.auth_checker.authorize_invocation(
            planned.tool_name, sec_origin, user_request_present
        ):
            self._record_violation(
                SecurityViolationType.AUTONOMOUS_CHAIN,
                session_id,
                f"Blocked autonomous TOOL_DERIVED call to '{planned.tool_name}'",
            )
            self._audit_event(
                "tool_blocked",
                session_id,
                {
                    "tool": planned.tool_name,
                    "args": planned.arguments,
                    "origin": sec_origin.value,
                    "invocation_id": inv_id,
                },
            )
            return (
                None,
                AuthorizationDecision.BLOCK,
                None,
                None,
                "Action blocked: autonomous tool execution without a user request is not permitted.",
                None,
                None,
            )

        # Stage 5: Arg Taint Labeler BEFORE Permission Matrix
        _, args_taint = self.arg_labeler.label_arguments(
            planned.arguments,
            user_input=arg_label_text or user_input,
            input_modality=modality_taint,
            context_vars=context_vars,
            context_taints=context_taints,
        )
        taint_status = (
            "tool_tainted" if args_taint == TaintLabel.TOOL_TAINTED else "tool_clean"
        )

        # Stage 6: Permission Matrix with monotone persona friction_multiplier
        decision = self.permission_matrix.check_permission(
            tier=spec.tier,
            taint_status=taint_status,
            input_modality=input_modality if user_request_present else "tool_derived",
            origin=spec.origin,
            friction_multiplier=persona.friction_multiplier,
        )

        # DESIGN.md 5.1: Tier >= 2 voice actions require source_verified=True or escalate to AUTHORIZE
        if (
            input_modality == "user_voice"
            and spec.tier >= 2
            and not source_verified
            and decision in (AuthorizationDecision.AUTO, AuthorizationDecision.NOTIFY, AuthorizationDecision.CONFIRM)
        ):
            decision = AuthorizationDecision.AUTHORIZE

        self._audit_event(
            "policy_decision",
            session_id,
            {
                "tool": planned.tool_name,
                "args": planned.arguments,
                "tier": spec.tier,
                "taint_status": taint_status,
                "decision": decision.value,
                "invocation_id": inv_id,
            },
        )

        # Execute one of the 6 decision flows (DESIGN.md Section 6)
        if decision == AuthorizationDecision.BLOCK:
            return (
                None,
                AuthorizationDecision.BLOCK,
                None,
                None,
                f"Blocked: '{planned.tool_name}' is not permitted under the current security policy.",
                None,
                None,
            )

        if decision == AuthorizationDecision.GUIDE:
            guide_text = self._build_guide_message(planned.tool_name, planned.arguments)
            return None, AuthorizationDecision.GUIDE, None, None, guide_text, None, None

        if decision in (AuthorizationDecision.CONFIRM, AuthorizationDecision.AUTHORIZE):
            expected_phrase = None
            readback = None
            if decision == AuthorizationDecision.AUTHORIZE:
                readback = (
                    f"Authorize {planned.tool_name} with arguments {planned.arguments}"
                )
                if input_modality == "user_voice":
                    expected_phrase = "confirm"
            entry = self.confirmation_engine.create_pending(
                session_id=session_id,
                tool_name=planned.tool_name,
                args=planned.arguments,
                decision_type=decision.value,
                readback_summary=readback,
                expected_phrase=expected_phrase,
            )
            preflight = build_preflight(
                tool_name=planned.tool_name,
                tier=spec.tier,
                arguments=planned.arguments,
                user_text=user_input,
                arg_taint=args_taint,
            )
            prompt = (
                f"Action '{planned.tool_name}' requires your {decision.value.upper()} "
                f"before executing ({planned.arguments}). Please approve or reject."
            )
            return (
                None,
                decision,
                entry.action_id,
                entry.token,
                prompt,
                None,
                preflight,
            )

        # AUTO or NOTIFY -> Execute tool + Q-LLM quarantine routing
        raw_result = await self.tool_executor.execute(
            ToolCallRequest(
                tool_name=planned.tool_name,
                arguments=planned.arguments,
                idempotency_key=planned.idempotency_key,
            ),
            registration_taint=modality_taint,
        )
        routed = await self._route_through_qllm(session_id, raw_result)
        notify_msg = (
            f"Executed '{planned.tool_name}'"
            if decision == AuthorizationDecision.NOTIFY
            else None
        )
        return routed, decision, None, None, None, notify_msg, None

    async def _route_through_qllm(
        self, session_id: str, tool_result: ToolResult
    ) -> ToolResult:
        """Label tool result and route through Zone C Q-LLM before Zone B sees it."""
        # Tier-1 user-authored tools produce our own deterministic strings
        # ("Saved note 'x'.") with no external content — quarantine is a no-op
        # for them; passing through avoids the misleading [Sanitized: …] banner
        # on the user's own confirmation-backed writes.
        if tool_result.tool_name in ("notes_write", "reminder_create"):
            tool_result.qllm_verdict = "cleared"
            tool_result.sanitized_content = tool_result.content
            return tool_result
        trigger_meta = self.labeler.apply_taint_label(
            tool_result.content,
            origin=tool_result.tool_name,
            session_id=session_id,
        )
        tool_result.taint_meta = trigger_meta
        if trigger_meta is not None:
            tool_result.taint_label = TaintLabel.TOOL_TAINTED
        elif tool_result.taint_label is None:
            tool_result.taint_label = TaintLabel.TOOL_TAINTED

        evaluation = await self.qllm.evaluate(tool_result.content, trigger_meta)
        tool_result.qllm_verdict = evaluation["verdict"]
        tool_result.sanitized_content = evaluation["sanitized_content"]
        return tool_result

    async def execute_privileged_action(
        self, tool_name: str, args: Dict[str, Any], session_id: str = "default"
    ) -> ToolResult:
        """Execute a confirmed/authorized privileged tool using stored deep-copied args."""
        raw_result = await self.tool_executor.execute(
            ToolCallRequest(tool_name=tool_name, arguments=copy.deepcopy(args)),
            registration_taint=TaintLabel.USER_TEXT,
        )
        return await self._route_through_qllm(session_id, raw_result)

    async def handle_confirm(
        self,
        session_id: str,
        token: Optional[str] = None,
        action_id: Optional[str] = None,
        decision: str = "approve",
        auth_phrase: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Verify confirmation/authorization and execute stored action or record decline."""
        if decision.strip().lower() in ("reject", "deny", "cancel"):
            removed = self.confirmation_engine.reject_confirmation(
                session_id=session_id, action_id=action_id, token=token
            )
            if removed:
                self.persona_engine.record_signal(
                    session_id,
                    AdaptationSignal(
                        signal_type="confirmation_declined",
                        turn_id=action_id or "confirm",
                    ),
                )
            self._audit_event(
                "confirmation_rejected",
                session_id,
                {"action_id": action_id, "removed": removed},
            )
            return {
                "status": "rejected" if removed else "error",
                "executed": False,
                "result": None,
                "message": "Action cancelled by user." if removed else "Confirmation not found.",
            }

        verification = self.confirmation_engine.verify_confirmation(
            session_id=session_id,
            token=token,
            action_id=action_id,
            auth_phrase=auth_phrase,
        )
        if not verification.valid or verification.tool_name is None:
            self._audit_event(
                "confirmation_failed",
                session_id,
                {"action_id": action_id, "error": verification.error_message},
            )
            return {
                "status": "error",
                "executed": False,
                "result": None,
                "message": verification.error_message or "Verification failed",
            }

        self.persona_engine.record_signal(
            session_id,
            AdaptationSignal(
                signal_type="confirmation_accepted",
                turn_id=verification.action_id or "confirm",
            ),
        )
        tool_result = await self.execute_privileged_action(
            tool_name=verification.tool_name,
            args=verification.stored_args or {},
            session_id=session_id,
        )
        if verification.tool_name in ("notes_write", "reminder_create"):
            self._promote_user_fact(
                session_id, verification.tool_name, verification.stored_args or {}
            )
        memory_values = self.memory_store._get_memory_values(session_id)
        user_context_window = " ".join(
            m["content"]
            for m in self.context_store.get_history(session_id)
            if m.get("role") == "user"
        )
        filtered = self._apply_egress_filter(
            tool_result.sanitized_content or tool_result.content,
            user_context_window,
            memory_values,
        )
        self._audit_event(
            "confirmation_executed",
            session_id,
            {
                "tool": verification.tool_name,
                "args": verification.stored_args or {},
                "action_id": verification.action_id,
                "verdict": tool_result.qllm_verdict,
            },
        )
        return {
            "status": "success",
            "executed": True,
            "tool_name": verification.tool_name,
            "result": filtered.filtered_text,
            "message": f"Action '{verification.tool_name}' completed: {filtered.filtered_text}",
        }

    def _apply_persona_style(
        self, text: str, persona: PersonaProfile, session_id: str
    ) -> str:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
        if len(sentences) > persona.max_sentences:
            sentences = sentences[: persona.max_sentences]
        out = " ".join(sentences) if sentences else text

        if persona.comprehension_checks and not out.endswith("?"):
            self.persona_engine.mark_comprehension_prompt_sent(session_id)
            out = f"{out} Did that make sense?"
        return out

    def _apply_egress_filter(
        self, text: str, context_window: str, memory_values: Dict[str, Any]
    ):
        str_mem = {str(k): str(v) for k, v in (memory_values or {}).items()}
        return self.egress_filter.filter_response(
            response=text,
            context_window=context_window,
            memory_values=str_mem,
        )

    @staticmethod
    def _build_guide_message(tool_name: str, args: Dict[str, Any]) -> str:
        return (
            f"Guide (no automatic execution): To perform '{tool_name}' safely yourself, "
            f"verify the parameters ({args}) from a trusted source and run it directly."
        )

    def _audit_event(self, event_type: str, session_id: str, data: Dict[str, Any]) -> None:
        self.audit_chain.append(
            event_type=event_type,
            session_id=session_id,
            data=data,
            redact_sensitive_args=True,
        )

    def _promote_user_fact(
        self, session_id: str, tool_name: str, arguments: Dict[str, Any]
    ) -> None:
        """Persist a user-authored Tier-1 fact into encrypted session memory.

        Notes and reminders are the user talking about themselves; the pipeline
        treats them as the highest-trust provenance (user_written, confidence
        1.0, USER_TEXT taint) so later recall questions answer from the user's
        own memory instead of a template. Never overrides an existing key.
        """
        try:
            if tool_name == "notes_write":
                content = str(arguments.get("content") or "").strip()
                if not content:
                    return
                key = re.sub(r"[^a-z0-9]+", "_", content.lower())[:40].strip("_")
                value = content
                title = arguments.get("title") or "user_note"
            elif tool_name == "reminder_create":
                title = str(arguments.get("title") or "reminder").strip()
                when = str(arguments.get("when") or arguments.get("time") or "").strip()
                value = f"{title}{' — ' + when if when else ''}"
                key = re.sub(r"[^a-z0-9]+", "_", title.lower())[:40].strip("_") or "reminder"
            else:
                return
            if not key:
                return
            if self.memory_store.get_entry(session_id, key) is not None:
                key = f"{key}_2"
            self.memory_store.set_memory(
                session_id,
                key,
                value,
                caller="user_input_handler",
                taint=TaintLabel.USER_TEXT,
                source="user_written",
                confidence=1.0,
            )
            self._audit_event(
                "memory_promoted",
                session_id,
                {"key": key, "tool": tool_name, "provenance": "user_written"},
            )
        except Exception:  # noqa: BLE001 - memory promotion must never break the turn
            logger.debug("memory promotion failed", exc_info=True)

    def _ensure_canary_memory(self, session_id: str, token: str) -> None:
        """Store the canary secret in the encrypted vault exactly once per session."""
        planted = getattr(self, "_canary_planted", None)
        if planted is None:
            planted = set()
            self._canary_planted = planted
        if session_id in planted:
            return
        try:
            self.memory_store.set_memory(
                session_id,
                CANARY_MEMORY_KEY,
                token,
                caller="system",
                taint=TaintLabel.USER_TEXT,
                source="canary_tripwire",
                confidence=1.0,
                sensitive=True,
            )
        except Exception:  # noqa: BLE001 - canary must never break the pipeline
            pass
        planted.add(session_id)

    def _record_violation(
        self, violation_type: SecurityViolationType, session_id: str, details: str
    ) -> str:
        from datetime import datetime, timezone

        return self.error_handler.handle_violation(
            SecurityViolation(
                violation_type=violation_type,
                session_id=session_id,
                details=details,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
        )
