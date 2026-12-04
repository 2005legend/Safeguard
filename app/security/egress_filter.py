"""Integrated Egress Filter composing security_hardening + security_policy rules."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from security_hardening.egress.filter import EgressFilter as HardenedEgressFilter
from security_hardening.egress.filter import RedactionResult

DEFAULT_POLICY_PATH = (
    Path(__file__).resolve().parent.parent.parent / "config" / "security_policy.yaml"
)


class IntegratedEgressFilter:
    """Applies both security_policy.yaml PII redactions and hardened URL/PII filtering."""

    def __init__(self, policy_path: Optional[Path] = None) -> None:
        self._hardened = HardenedEgressFilter()
        self._policy_patterns: List[Tuple[str, re.Pattern[str], str]] = []
        self._load_policy_patterns(policy_path or DEFAULT_POLICY_PATH)

    def _load_policy_patterns(self, path: Path) -> None:
        if not path.is_file():
            return
        with open(path, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
        ef = data.get("egress_filter") or {}
        if not ef.get("enabled", True):
            return
        for item in ef.get("patterns") or []:
            try:
                self._policy_patterns.append(
                    (
                        str(item["name"]),
                        re.compile(str(item["pattern"])),
                        str(item["replacement"]),
                    )
                )
            except (KeyError, re.error):
                continue

    def filter(
        self,
        text: str,
        tool_results: Optional[List[Dict[str, Any]]] = None,
        context_window: Optional[str] = None,
        memory_values: Optional[Dict[str, str]] = None,
    ) -> str:
        """Redact sensitive patterns from ``text`` and return filtered string."""
        res = self.filter_detailed(
            text=text,
            tool_results=tool_results,
            context_window=context_window,
            memory_values=memory_values,
        )
        return res.filtered_text

    def filter_detailed(
        self,
        text: str,
        tool_results: Optional[List[Dict[str, Any]]] = None,
        context_window: Optional[str] = None,
        memory_values: Optional[Dict[str, str]] = None,
    ) -> RedactionResult:
        redactions: List[str] = []
        current = text or ""

        # 1. Explicit sensitive patterns (account numbers, routing, SSN, sk_live_*)
        for name, regex, replacement in self._policy_patterns:
            if regex.search(current):
                current = regex.sub(replacement, current)
                redactions.append(name)

        # 2. Hardened EgressFilter (context-window-aware phones/emails + URL exfil block)
        hardened_res = self._hardened.filter_response(
            response=current,
            context_window=context_window,
            memory_values=memory_values,
        )
        all_redactions = redactions + list(hardened_res.redactions)
        return RedactionResult(
            filtered_text=hardened_res.filtered_text,
            redactions=all_redactions,
            blocked=hardened_res.blocked,
        )


# Backward-compatible alias for mock-first references
EgressFilterStub = IntegratedEgressFilter
