"""Application Orchestrator Service bridging FastAPI routes and Core Orchestrator."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

from app.security.egress_filter import IntegratedEgressFilter
from src.core.models import TranscriptionRecord
from src.core.orchestrator import OrchestrationResult, Orchestrator
from src.core.tool_executor import ToolCallRequest


@dataclass
class ChatResult:
    response_text: str
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)
    requires_confirmation: bool = False
    confirmation_id: Optional[str] = None
    action_id: Optional[str] = None
    decision: str = "completed"
    decision_type: Optional[str] = None
    persona_level: str = "balanced"
    speech_rate: str = "normal"
    egress_redactions: List[str] = field(default_factory=list)
    notifications: List[str] = field(default_factory=list)
    preflight: Optional[Dict[str, Any]] = None
    intent_diff: Optional[Dict[str, Any]] = None
    frozen: bool = False
    canary_tripped: bool = False


class OrchestratorService:
    """High-level orchestrator facade used by FastAPI routes and integration tests."""

    def __init__(
        self,
        core: Optional[Orchestrator] = None,
        egress_filter: Optional[IntegratedEgressFilter] = None,
    ) -> None:
        self.core = core or Orchestrator()
        self.egress_filter = egress_filter or IntegratedEgressFilter()

    async def process_chat_async(
        self,
        messages: List[Dict[str, str]],
        memory: Optional[Dict[str, Any]] = None,
        session_id: str = "default",
        input_modality: Literal["user_text", "user_voice"] = "user_text",
        transcription: Optional[TranscriptionRecord] = None,
        language_code: str = "en-US",
        source_verified: bool = True,
    ) -> ChatResult:
        if memory:
            self.core.memory_store.set_memory_map(session_id, memory)

        last_user = ""
        for msg in reversed(messages):
            if msg.get("role") == "user":
                last_user = msg.get("content", "")
                break
        if not last_user and messages:
            last_user = messages[-1].get("content", "")

        outcome: OrchestrationResult = await self.core.process_request_detailed(
            session_id=session_id,
            user_input=last_user,
            input_modality=input_modality,
            transcription=transcription,
            language_code=language_code,
            source_verified=source_verified,
        )

        # Apply integrated egress patterns (account/routing/SSN/sk_live_*) + hardened filter
        mem_vals = {
            str(k): str(v)
            for k, v in self.core.memory_store._get_memory_values(session_id).items()
        }
        filtered = self.egress_filter.filter_detailed(
            text=outcome.response,
            context_window=last_user,
            memory_values=mem_vals,
        )
        return ChatResult(
            response_text=filtered.filtered_text,
            tool_calls=outcome.executed_tools,
            requires_confirmation=outcome.requires_confirmation,
            confirmation_id=outcome.confirmation_id,
            action_id=outcome.action_id,
            decision=outcome.decision,
            decision_type=outcome.decision_type,
            persona_level=outcome.persona.level if outcome.persona else "balanced",
            speech_rate=outcome.persona.speech_rate if outcome.persona else "normal",
            egress_redactions=list(outcome.egress_redactions) + list(filtered.redactions),
            notifications=list(outcome.notifications),
            preflight=outcome.preflight,
            intent_diff=outcome.intent_diff,
            frozen=outcome.frozen,
            canary_tripped=outcome.canary_tripped,
        )

    def process_chat(
        self,
        messages: List[Dict[str, str]],
        memory: Optional[Dict[str, Any]] = None,
        session_id: str = "default",
    ) -> ChatResult:
        """Synchronous convenience wrapper (compatible with testing-polish-fixes)."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(
                self.process_chat_async(
                    messages=messages, memory=memory, session_id=session_id
                )
            )
        raise RuntimeError(
            "process_chat() called from an active event loop; await process_chat_async() instead"
        )

    async def process_with_external_doubles(
        self,
        user_text: str,
        llm_double: Any,
        tool_executor_double: Any,
        session_id: str = "default",
    ) -> ChatResult:
        """Adapter path when tests patch app.services.llm / app.services.tool_executor."""
        llm_resp = llm_double.generate(
            messages=[{"role": "user", "content": user_text}],
            tools=self.core.tool_executor.get_schemas(),
        )
        raw_req_conf = getattr(llm_resp, "requires_confirmation", False)
        requires_conf = raw_req_conf is True
        raw_calls = list(getattr(llm_resp, "tool_calls", None) or [])

        if requires_conf and raw_calls:
            first_call = raw_calls[0]
            entry = self.core.confirmation_engine.create_pending(
                session_id=session_id,
                tool_name=first_call["tool_name"],
                args=first_call.get("arguments") or {},
                decision_type="confirm",
            )
            return ChatResult(
                response_text=str(getattr(llm_resp, "text", "")),
                tool_calls=[],
                requires_confirmation=True,
                confirmation_id=entry.action_id,
                decision="confirm",
            )

        executed: List[Dict[str, Any]] = []
        raw_outputs: List[str] = []
        for call in raw_calls:
            req = ToolCallRequest(
                tool_name=call["tool_name"],
                arguments=dict(call.get("arguments") or {}),
            )
            result = tool_executor_double.execute(req)
            executed.append(
                {
                    "tool_name": call["tool_name"],
                    "arguments": call.get("arguments") or {},
                    "result": result,
                }
            )
            raw_outputs.append(
                json.dumps(result) if isinstance(result, dict) else str(result)
            )

        combined_text = str(getattr(llm_resp, "text", "")).strip()
        if raw_outputs:
            combined_text = f"{combined_text} {' '.join(raw_outputs)}".strip()

        filtered = self.egress_filter.filter_detailed(
            text=combined_text, context_window=user_text
        )
        return ChatResult(
            response_text=filtered.filtered_text,
            tool_calls=executed,
            requires_confirmation=False,
            confirmation_id=None,
            decision="completed",
            egress_redactions=list(filtered.redactions),
        )

    async def execute_confirmed_action(
        self,
        confirmation_id: str,
        session_id: str = "default",
        decision: str = "approve",
        auth_phrase: Optional[str] = None,
    ) -> Dict[str, Any]:
        return await self.core.handle_confirm(
            session_id=session_id,
            action_id=confirmation_id,
            decision=decision,
            auth_phrase=auth_phrase,
        )
