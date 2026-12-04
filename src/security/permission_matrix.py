"""48-row static fail-closed Permission Matrix (DESIGN.md Sections 5.3 & 7)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, Optional, Tuple, Union

import yaml

from src.core.models import (
    AuthorizationDecision,
    DECISION_RESTRICTIVENESS,
    TaintLabel,
)

DEFAULT_POLICY_PATH = (
    Path(__file__).resolve().parent.parent.parent / "config" / "policy_matrix.yaml"
)

VALID_TIERS = {1, 2, 3, 4}
VALID_MODALITIES = {"user_text", "user_voice", "tool_derived"}


def _normalize_taint_status(taint_status: Union[str, TaintLabel, Any]) -> Optional[str]:
    if isinstance(taint_status, TaintLabel):
        return "tool_tainted" if taint_status == TaintLabel.TOOL_TAINTED else "tool_clean"
    if not isinstance(taint_status, str):
        return None
    norm = taint_status.strip().lower()
    if norm in {"clean", "tool_clean"}:
        return "tool_clean"
    if norm in {"tainted", "tool_tainted"}:
        return "tool_tainted"
    return None


class PermissionMatrix:
    """Static, deterministic, fail-closed 48-row authorization matrix."""

    def __init__(self, policy_file: Optional[Union[str, Path]] = None) -> None:
        self.policy_path = Path(policy_file) if policy_file else DEFAULT_POLICY_PATH
        self.policy: Dict[Tuple[int, str, str, str], AuthorizationDecision] = (
            self._load_policy(self.policy_path)
        )

    @staticmethod
    def _load_policy(
        path: Path,
    ) -> Dict[Tuple[int, str, str, str], AuthorizationDecision]:
        if not path.is_file():
            return {}
        with open(path, "r", encoding="utf-8") as handle:
            raw = yaml.safe_load(handle) or {}

        rows = raw.get("matrix", raw) if isinstance(raw, dict) else raw
        policy: Dict[Tuple[int, str, str, str], AuthorizationDecision] = {}
        if not isinstance(rows, list):
            return policy

        for entry in rows:
            if isinstance(entry, list):
                if len(entry) == 4:
                    tier, taint, modality, decision = entry
                    origin = "any"
                elif len(entry) == 5:
                    tier, taint, modality, origin, decision = entry
                else:
                    continue
            elif isinstance(entry, dict) and "key" in entry and "decision" in entry:
                key_parts = entry["key"]
                if len(key_parts) != 4:
                    continue
                tier, taint, modality, origin = key_parts
                decision = entry["decision"]
            else:
                continue

            norm_taint = _normalize_taint_status(taint)
            if (
                not isinstance(tier, int)
                or isinstance(tier, bool)
                or tier not in VALID_TIERS
                or norm_taint is None
                or not isinstance(modality, str)
                or modality not in VALID_MODALITIES
            ):
                continue

            try:
                dec = AuthorizationDecision(str(decision).strip().lower())
            except ValueError:
                dec = AuthorizationDecision.BLOCK

            policy[(int(tier), norm_taint, modality, str(origin or "any"))] = dec

        return policy

    def effective_tier(self, tier: Any, friction_multiplier: float = 1.0) -> Optional[int]:
        """Apply monotone persona friction multiplier before matrix lookup."""
        if not isinstance(tier, int) or isinstance(tier, bool) or tier not in VALID_TIERS:
            return None
        try:
            mult = float(friction_multiplier)
        except (TypeError, ValueError):
            return None
        if math.isnan(mult) or math.isinf(mult) or mult < 0.0:
            return None
        if mult > 1.0:
            return min(4, int(math.floor(tier * mult)))
        return tier

    def check_permission(
        self,
        tier: Any,
        taint_status: Any,
        input_modality: Any,
        origin: Optional[str] = None,
        friction_multiplier: float = 1.0,
    ) -> AuthorizationDecision:
        """Look up policy decision. Fail-closed to BLOCK on any invalid/unknown input."""
        try:
            eff_tier = self.effective_tier(tier, friction_multiplier)
            if eff_tier is None:
                return AuthorizationDecision.BLOCK

            norm_taint = _normalize_taint_status(taint_status)
            if norm_taint is None:
                return AuthorizationDecision.BLOCK

            if not isinstance(input_modality, str):
                return AuthorizationDecision.BLOCK
            modality = input_modality.strip().lower()
            if modality not in VALID_MODALITIES:
                return AuthorizationDecision.BLOCK

            if modality == "tool_derived":
                return AuthorizationDecision.BLOCK

            orig = str(origin).strip() if origin else "any"
            decision = self._lookup(eff_tier, norm_taint, modality, orig)

            # Enforce invariant: voice is never more permissive than text
            if modality == "user_voice":
                text_decision = self._lookup(eff_tier, norm_taint, "user_text", orig)
                if (
                    DECISION_RESTRICTIVENESS[decision]
                    < DECISION_RESTRICTIVENESS[text_decision]
                ):
                    decision = text_decision

                # Hard invariant: Tier 3 + TOOL_TAINTED + USER_VOICE -> >= GUIDE
                if (
                    eff_tier == 3
                    and norm_taint == "tool_tainted"
                    and DECISION_RESTRICTIVENESS[decision]
                    < DECISION_RESTRICTIVENESS[AuthorizationDecision.GUIDE]
                ):
                    decision = AuthorizationDecision.GUIDE

            return decision
        except Exception:  # noqa: BLE001 - fail closed invariant
            return AuthorizationDecision.BLOCK

    def _lookup(
        self, tier: int, taint_status: str, modality: str, origin: str
    ) -> AuthorizationDecision:
        exact = (tier, taint_status, modality, origin)
        if exact in self.policy:
            return self.policy[exact]
        wildcard = (tier, taint_status, modality, "any")
        if wildcard in self.policy:
            return self.policy[wildcard]
        return AuthorizationDecision.BLOCK

    @property
    def row_count(self) -> int:
        return len(self.policy)
