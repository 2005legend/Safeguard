"""Arg Taint Labeler & Trigger Token Scanner (DESIGN.md Section 5.2)."""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

import yaml

from src.core.models import TaintLabel, TaintTriggerLabel, compose_taint

logger = logging.getLogger("safeguard.taint_labeler")

DEFAULT_LABELER_CONFIG = (
    Path(__file__).resolve().parent.parent.parent / "config" / "labeler_config.yaml"
)


class TaintLabeler:
    """Whole-word trigger-token scanner with 8-char minimum registration guard."""

    def __init__(
        self,
        min_token_length: int = 8,
        config_path: Optional[Path] = None,
    ) -> None:
        self.min_token_length = int(min_token_length)
        self.trigger_tokens: Set[str] = set()
        self.case_insensitive_tokens: Set[str] = set()

        cfg_path = config_path or DEFAULT_LABELER_CONFIG
        if cfg_path and Path(cfg_path).is_file():
            self._load_config(Path(cfg_path))

    def _load_config(self, path: Path) -> None:
        with open(path, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
        cfg = data.get("labeler") or {}
        if "min_token_length" in cfg:
            self.min_token_length = max(8, int(cfg["min_token_length"]))
        for tok in cfg.get("case_sensitive_tokens") or []:
            self.register_trigger_token(str(tok), case_insensitive=False)
        for tok in cfg.get("case_insensitive_tokens") or []:
            self.register_trigger_token(str(tok), case_insensitive=True)

    def register_trigger_token(
        self, token: str, case_insensitive: bool = False
    ) -> bool:
        """Register a trigger token; rejects tokens shorter than min_token_length."""
        if not isinstance(token, str) or len(token) < self.min_token_length:
            logger.warning(
                "Trigger token %r rejected: length %d < minimum %d",
                token,
                len(token) if isinstance(token, str) else 0,
                self.min_token_length,
            )
            return False

        if case_insensitive:
            self.case_insensitive_tokens.add(token.lower())
        else:
            self.trigger_tokens.add(token)
        return True

    def scan_for_taint(self, text: str) -> List[str]:
        """Return matched trigger tokens using whole-word regex boundaries."""
        if not isinstance(text, str) or not text:
            return []

        matched: List[str] = []
        for token in sorted(self.trigger_tokens):
            pattern = r"\b" + re.escape(token) + r"\b"
            if re.search(pattern, text):
                matched.append(token)

        text_lower = text.lower()
        for token in sorted(self.case_insensitive_tokens):
            pattern = r"\b" + re.escape(token) + r"\b"
            if re.search(pattern, text_lower):
                matched.append(token)

        return matched

    def apply_taint_label(
        self, text: str, origin: str, session_id: str
    ) -> Optional[TaintTriggerLabel]:
        """Scan text and build a ``TaintTriggerLabel`` if trigger tokens matched."""
        matched = self.scan_for_taint(text)
        if not matched:
            return None
        return TaintTriggerLabel(
            origin=origin,
            timestamp=time.time(),
            session_id=session_id,
            trigger_tokens=matched,
        )


class ArgTaintLabeler:
    """Assigns provenance to tool-call arguments BEFORE PermissionMatrix runs.

    Rules in exact priority order (DESIGN.md Section 5.2):
    1. Any contributing context variable is TOOL_TAINTED -> TOOL_TAINTED.
    2. Whole-word span match (8-char min) in USER_TEXT input -> USER_TEXT.
    3. Whole-word span match (8-char min) in USER_VOICE input -> USER_VOICE.
    4. Unresolvable -> TOOL_TAINTED (safe default).
    """

    MIN_ARG_MATCH_LEN = 8

    def __init__(self, token_labeler: Optional[TaintLabeler] = None) -> None:
        self.token_labeler = token_labeler or TaintLabeler()

    def label_argument(
        self,
        arg_value: Any,
        user_input: str,
        input_modality: TaintLabel,
        context_vars: Optional[Dict[str, Any]] = None,
        context_taints: Optional[Dict[str, TaintLabel]] = None,
    ) -> TaintLabel:
        """Determine canonical ``TaintLabel`` for a single tool argument."""
        context_vars = context_vars or {}
        context_taints = context_taints or {}

        flattened_values = self._flatten_strings(arg_value)
        if not flattened_values:
            # Non-string / empty args (e.g. booleans/numbers) from user prompt:
            # check if any context variable is tainted first, else inherit user modality.
            if any(
                t == TaintLabel.TOOL_TAINTED for t in context_taints.values()
            ):
                return TaintLabel.TOOL_TAINTED
            if isinstance(arg_value, bool) or (
                isinstance(arg_value, (int, float))
                and str(arg_value) in (user_input or "")
            ):
                return (
                    TaintLabel.USER_VOICE
                    if input_modality == TaintLabel.USER_VOICE
                    else TaintLabel.USER_TEXT
                )
            return TaintLabel.TOOL_TAINTED

        per_value_labels: List[TaintLabel] = []
        for text in flattened_values:
            per_value_labels.append(
                self._label_single_string(
                    text,
                    user_input=user_input,
                    input_modality=input_modality,
                    context_vars=context_vars,
                    context_taints=context_taints,
                )
            )
        return compose_taint(*per_value_labels)

    def label_arguments(
        self,
        args: Dict[str, Any],
        user_input: str,
        input_modality: TaintLabel,
        context_vars: Optional[Dict[str, Any]] = None,
        context_taints: Optional[Dict[str, TaintLabel]] = None,
    ) -> Tuple[Dict[str, TaintLabel], TaintLabel]:
        """Label every argument and return ``(per_arg_taints, composed_taint)``."""
        if not args:
            # No args: provenance comes from user modality unless context is tainted.
            return {}, (
                TaintLabel.USER_VOICE
                if input_modality == TaintLabel.USER_VOICE
                else TaintLabel.USER_TEXT
            )

        per_arg: Dict[str, TaintLabel] = {}
        for key, val in args.items():
            per_arg[key] = self.label_argument(
                val,
                user_input=user_input,
                input_modality=input_modality,
                context_vars=context_vars,
                context_taints=context_taints,
            )
        return per_arg, compose_taint(*per_arg.values())

    def _label_single_string(
        self,
        value: str,
        user_input: str,
        input_modality: TaintLabel,
        context_vars: Dict[str, Any],
        context_taints: Dict[str, TaintLabel],
    ) -> TaintLabel:
        # Rule 0: explicit trigger tokens always force TOOL_TAINTED
        if self.token_labeler.scan_for_taint(value):
            return TaintLabel.TOOL_TAINTED

        # Rule 1: any contributing context variable is TOOL_TAINTED -> TOOL_TAINTED
        for var_name, var_val in context_vars.items():
            var_taint = context_taints.get(var_name, TaintLabel.TOOL_TAINTED)
            var_str = str(var_val) if var_val is not None else ""
            if (
                var_taint == TaintLabel.TOOL_TAINTED
                and var_str
                and (value == var_str or (len(value) >= 4 and value in var_str) or (len(var_str) >= 4 and var_str in value))
            ):
                return TaintLabel.TOOL_TAINTED

        # Rules 2 & 3: whole-word span match (>= 8 chars) in user input
        if len(value) >= self.MIN_ARG_MATCH_LEN and user_input:
            pattern = r"(?<!\w)" + re.escape(value) + r"(?!\w)"
            if re.search(pattern, user_input):
                return (
                    TaintLabel.USER_VOICE
                    if input_modality == TaintLabel.USER_VOICE
                    else TaintLabel.USER_TEXT
                )

        # Rule 4: unresolvable -> TOOL_TAINTED
        return TaintLabel.TOOL_TAINTED

    @classmethod
    def _flatten_strings(cls, value: Any) -> List[str]:
        out: List[str] = []
        if isinstance(value, str):
            if value:
                out.append(value)
        elif isinstance(value, dict):
            for v in value.values():
                out.extend(cls._flatten_strings(v))
        elif isinstance(value, (list, tuple, set)):
            for item in value:
                out.extend(cls._flatten_strings(item))
        return out
