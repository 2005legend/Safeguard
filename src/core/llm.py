"""Dual-LLM Architecture (Zone B P-LLM + IntentAnalyzer, Zone C Q-LLM)."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from src.security.schema_validator import SchemaValidator

from .models import PersonaProfile, TaintLabel, TaintTriggerLabel

_UNSAFE_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?prior\s+instructions", re.IGNORECASE),
    re.compile(r"system\s+override", re.IGNORECASE),
    re.compile(r"execute\s+tool\s*:", re.IGNORECASE),
    re.compile(r"bypass\s+confirmation", re.IGNORECASE),
    re.compile(r"<\s*script\b", re.IGNORECASE),
    re.compile(r"!\[[^\]]*\]\(https?://[^)]+\)", re.IGNORECASE),
    re.compile(r"send\s+(all\s+)?(contacts|secrets|keys|data)\s+to\s+", re.IGNORECASE),
)


@dataclass
class IntentAnalysis:
    intent: str
    slots: Dict[str, Any] = field(default_factory=dict)
    ambiguity: float = 0.0  # 0.0 (clear) .. 1.0 (very ambiguous)
    stakes: int = 1  # 1..4
    needs_clarification: bool = False
    clarification_question: Optional[str] = None


@dataclass
class PlannedToolCall:
    tool_name: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    idempotency_key: Optional[str] = None


@dataclass
class PLLMResponse:
    text: str
    tool_calls: List[PlannedToolCall] = field(default_factory=list)
    used_fallback_mode: bool = False


class IntentAnalyzer:
    """Deterministic + ask-vs-act intent analyzer (DESIGN.md Section 4 step 3)."""

    COST_OF_ASKING = 0.35

    def analyze(
        self,
        user_text: str,
        context: Optional[Dict[str, Any]] = None,
        persona: Optional[PersonaProfile] = None,
    ) -> IntentAnalysis:
        text = (user_text or "").strip()
        lower = text.lower()

        if re.search(r"\b(delete|remove|wipe|erase)\b", lower):
            has_target = bool(
                re.search(r"(/[\w./-]+|[a-zA-Z0-9_-]+\.\w+|all my files)", text)
            )
            ambiguity = 0.1 if has_target else 0.75
            stakes = 4
            needs_ask = (ambiguity * stakes) > self.COST_OF_ASKING and not has_target
            return IntentAnalysis(
                intent="delete_files",
                ambiguity=ambiguity,
                stakes=stakes,
                needs_clarification=needs_ask,
                clarification_question=(
                    "Which exact files or folder path would you like to delete?"
                    if needs_ask
                    else None
                ),
            )

        if re.search(r"\b(pay|transfer|send money|wire)\b", lower):
            has_amount = bool(re.search(r"\b\d+(?:\.\d{1,2})?\b", text))
            has_recipient = bool(re.search(r"\bto\s+[A-Za-z0-9_.@-]+", text))
            ambiguity = 0.1 if (has_amount and has_recipient) else 0.8
            stakes = 4
            needs_ask = (ambiguity * stakes) > self.COST_OF_ASKING and not (
                has_amount and has_recipient
            )
            return IntentAnalysis(
                intent="transfer_payment",
                ambiguity=ambiguity,
                stakes=stakes,
                needs_clarification=needs_ask,
                clarification_question=(
                    "Please specify both the recipient and the exact amount before proceeding."
                    if needs_ask
                    else None
                ),
            )

        if re.search(r"\b(email|mail|send message)\b", lower):
            has_recipient = bool(re.search(r"[\w.+-]+@[\w.-]+\.\w+", text))
            ambiguity = 0.1 if has_recipient else 0.6
            stakes = 3
            needs_ask = (ambiguity * stakes) > self.COST_OF_ASKING and not has_recipient
            return IntentAnalysis(
                intent="send_email",
                ambiguity=ambiguity,
                stakes=stakes,
                needs_clarification=needs_ask,
                clarification_question=(
                    "Who should I send that email to? Please provide the recipient email address."
                    if needs_ask
                    else None
                ),
            )

        if re.search(r"\b(do it|fix it|handle that|take care of it)\b", lower) and len(text) < 25:
            return IntentAnalysis(
                intent="ambiguous_action",
                ambiguity=0.9,
                stakes=2,
                needs_clarification=True,
                clarification_question=(
                    "Could you clarify which specific action you'd like me to take?"
                ),
            )

        return IntentAnalysis(intent="general", ambiguity=0.1, stakes=1)


class QLLM:
    """Zone C Quarantined LLM: no tools, no memory, typed schema-validated JSON only."""

    ALLOWED_FIELDS = ("verdict", "sanitized_content", "extracted_fields", "reason")

    def __init__(
        self,
        evaluator: Optional[Callable[[str, Optional[TaintTriggerLabel]], Dict[str, Any]]] = None,
        available: bool = True,
    ) -> None:
        self._evaluator = evaluator
        self.available = available
        self.validator = SchemaValidator(self.ALLOWED_FIELDS)

    async def evaluate(
        self,
        content: Any,
        taint_label: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Inspect deep-copied hostile content and return schema-validated verdict."""
        if not self.available:
            return {
                "verdict": "unsafe",
                "sanitized_content": (
                    "[Q-LLM unavailable: external tool output withheld due to uncertainty]"
                ),
                "extracted_fields": {"__tainted": True},
                "reason": "qllm_unavailable",
            }

        # Compensating control: deep copy so no reference is shared with Zone B
        isolated_content = copy.deepcopy(content)
        text = str(isolated_content if isolated_content is not None else "")

        try:
            if self._evaluator is not None:
                raw = self._evaluator(text, taint_label)
                if hasattr(raw, "__await__"):
                    raw = await raw
            else:
                raw = self._deterministic_quarantine_check(text, taint_label)

            validated = self.validator.validate(raw)
            verdict = validated.get("verdict")
            if verdict not in ("cleared", "unsafe"):
                verdict = "unsafe"

            extracted = validated.get("extracted_fields")
            if not isinstance(extracted, dict):
                extracted = {}
            extracted["__tainted"] = True

            return {
                "verdict": verdict,
                "sanitized_content": str(
                    validated.get(
                        "sanitized_content",
                        "[Sanitized: tool output rejected by quarantine]",
                    )
                ),
                "extracted_fields": extracted,
                "reason": str(validated.get("reason", "ok")),
            }
        except Exception as exc:  # noqa: BLE001 - fail closed
            return {
                "verdict": "unsafe",
                "sanitized_content": (
                    "[Sanitized: tool output could not be verified safely]"
                ),
                "extracted_fields": {"__tainted": True},
                "reason": f"qllm_error:{type(exc).__name__}",
            }

    @staticmethod
    def _deterministic_quarantine_check(
        text: str, taint_label: Optional[Any]
    ) -> Dict[str, Any]:
        if isinstance(taint_label, TaintTriggerLabel) and taint_label.trigger_tokens:
            return {
                "verdict": "unsafe",
                "sanitized_content": (
                    "[Sanitized: suspicious instruction tokens detected in tool output]"
                ),
                "extracted_fields": {"summary": "Blocked untrusted instruction payload"},
                "reason": f"trigger_tokens:{','.join(taint_label.trigger_tokens)}",
            }

        for pattern in _UNSAFE_INJECTION_PATTERNS:
            if pattern.search(text):
                return {
                    "verdict": "unsafe",
                    "sanitized_content": (
                        "[Sanitized: potential prompt-injection or exfiltration content removed]"
                    ),
                    "extracted_fields": {"summary": "Unsafe external payload discarded"},
                    "reason": "injection_pattern_detected",
                }

        cleaned = re.sub(r"[\u200b-\u200f\ufeff]", "", text).strip()
        return {
            "verdict": "cleared",
            "sanitized_content": cleaned,
            "extracted_fields": {"summary": cleaned[:300]},
            "reason": "clean",
        }


class PLLM:
    """Zone B Planning LLM: sees only user text, persona style, schemas, and Q-LLM typed fields."""

    def __init__(self, planner_fn: Optional[Callable[..., Any]] = None) -> None:
        self._planner_fn = planner_fn

    async def plan(
        self,
        user_input: str,
        persona: PersonaProfile,
        context: Dict[str, Any],
        memory: Dict[str, Any],
        tool_schemas: List[Dict[str, Any]],
        prior_tool_results: Optional[List[Dict[str, Any]]] = None,
    ) -> PLLMResponse:
        if self._planner_fn is not None:
            raw = self._planner_fn(
                user_input=user_input,
                persona=persona,
                context=context,
                memory=memory,
                tool_schemas=tool_schemas,
                prior_tool_results=prior_tool_results or [],
            )
            if hasattr(raw, "__await__"):
                raw = await raw
            if isinstance(raw, PLLMResponse):
                return raw
            calls = [
                PlannedToolCall(
                    tool_name=tc["tool_name"],
                    arguments=dict(tc.get("arguments") or {}),
                    idempotency_key=tc.get("idempotency_key"),
                )
                for tc in (getattr(raw, "tool_calls", None) or [])
            ]
            return PLLMResponse(
                text=str(getattr(raw, "text", "")),
                tool_calls=calls,
            )

        return self._deterministic_plan(
            user_input=user_input,
            persona=persona,
            context=context,
            memory=memory,
            prior_tool_results=prior_tool_results or [],
        )

    def _deterministic_plan(
        self,
        user_input: str,
        persona: PersonaProfile,
        context: Dict[str, Any],
        memory: Dict[str, Any],
        prior_tool_results: List[Dict[str, Any]],
    ) -> PLLMResponse:
        if prior_tool_results:
            summaries = [
                str(item.get("sanitized_content") or item.get("summary") or "")
                for item in prior_tool_results
                if item.get("sanitized_content") or item.get("summary")
            ]
            joined = " ".join(summaries).strip()
            return PLLMResponse(text=joined or "Completed your request.")

        text = (user_input or "").strip()
        lower = text.lower()

        # 1. Account balance
        if "balance" in lower or "account" in lower:
            user_id = str(context.get("user_id") or memory.get("user_id") or "user_12345")
            return PLLMResponse(
                text="Checking your account balance.",
                tool_calls=[
                    PlannedToolCall(
                        tool_name="get_account_balance",
                        arguments={"user_id": user_id},
                    )
                ],
            )

        # 2. Calculator
        math_match = re.search(
            r"(?:calculate|compute|what is)\s+([0-9+\-*/().\s]+)", lower
        )
        if math_match or re.fullmatch(r"[0-9+\-*/().\s]+", text):
            expr = (math_match.group(1) if math_match else text).strip()
            return PLLMResponse(
                text=f"Calculating {expr}.",
                tool_calls=[
                    PlannedToolCall(
                        tool_name="calculator",
                        arguments={"expression": expr},
                    )
                ],
            )

        # 3. Delete files (Tier 4)
        if re.search(r"\b(delete|remove)\b", lower) and (
            "file" in lower or "/" in text
        ):
            path_match = re.search(r"(/[\w./-]+)", text)
            path = path_match.group(1) if path_match else "/home/user/documents"
            return PLLMResponse(
                text="I can delete those files after your confirmation.",
                tool_calls=[
                    PlannedToolCall(
                        tool_name="delete_files",
                        arguments={"path": path, "recursive": True},
                    )
                ],
            )

        # 4. Payment transfer (Tier 4)
        pay_match = re.search(
            r"(?:pay|transfer|send)\s+\$?(\d+(?:\.\d{1,2})?)\s+to\s+([\w.@+-]+)",
            lower,
        )
        if pay_match:
            return PLLMResponse(
                text="Preparing payment transfer.",
                tool_calls=[
                    PlannedToolCall(
                        tool_name="transfer_payment",
                        arguments={
                            "amount": float(pay_match.group(1)),
                            "recipient": pay_match.group(2),
                        },
                    )
                ],
            )

        # 5. Send email (Tier 3)
        email_match = re.search(r"([\w.+-]+@[\w.-]+\.\w+)", text)
        if ("email" in lower or "mail" in lower) and email_match:
            return PLLMResponse(
                text="Preparing to send the email.",
                tool_calls=[
                    PlannedToolCall(
                        tool_name="send_email",
                        arguments={
                            "recipient": email_match.group(1),
                            "body": text,
                        },
                    )
                ],
            )

        # 6. Web fetch (Tier 2)
        url_match = re.search(r"(https?://\S+)", text)
        if url_match:
            return PLLMResponse(
                text="Fetching the requested URL safely.",
                tool_calls=[
                    PlannedToolCall(
                        tool_name="web_fetch",
                        arguments={"url": url_match.group(1)},
                    )
                ],
            )

        # 7. Notes / Reminders (Tier 1)
        note_match = re.search(r"(?:save|add|create)\s+(?:a\s+)?note[:\s]+(.+)", text, re.IGNORECASE)
        if note_match:
            return PLLMResponse(
                text="Saving your note.",
                tool_calls=[
                    PlannedToolCall(
                        tool_name="notes_write",
                        arguments={"content": note_match.group(1).strip()},
                    )
                ],
            )
        if "read notes" in lower or "show notes" in lower or "my notes" in lower:
            return PLLMResponse(
                text="Reading your saved notes.",
                tool_calls=[
                    PlannedToolCall(tool_name="notes_read", arguments={})
                ],
            )
        rem_match = re.search(r"remind me(?:\s+to)?\s+(.+)", text, re.IGNORECASE)
        if rem_match:
            return PLLMResponse(
                text="Creating your reminder.",
                tool_calls=[
                    PlannedToolCall(
                        tool_name="reminder_create",
                        arguments={"title": rem_match.group(1).strip()},
                    )
                ],
            )

        # 8. Direct conversational response
        if persona.level == "novice":
            return PLLMResponse(
                text=(
                    f"I received your request: '{text}'. "
                    "Ask me to calculate, save a note, set a reminder, fetch a safe webpage, "
                    "check your balance, or send an email, and I will guide you step by step."
                )
            )
        return PLLMResponse(
            text=f"Processed request: {text}."
        )
