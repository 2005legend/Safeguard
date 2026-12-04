"""Provenance gate: authority checks for taint labels on memory writes."""

from typing import Dict, Iterable, List, Optional, Union
from pathlib import Path

from ..config import load_config_if_exists, load_yaml
from ..shared import TaintLabel


class ProvenanceGate:
    """Validates that a caller is allowed to write a given taint label."""

    DEFAULT_WRITE_AUTHORITY: Dict[str, List[TaintLabel]] = {
        "user_input_handler": [TaintLabel.USER_TEXT],
        "tool_executor": [TaintLabel.TOOL_TAINTED, TaintLabel.TOOL_DERIVED],
        "system": [
            TaintLabel.USER_TEXT,
            TaintLabel.TOOL_TAINTED,
            TaintLabel.TOOL_DERIVED,
        ],
    }

    def __init__(
        self,
        write_authority: Optional[Dict[str, Iterable[TaintLabel]]] = None,
        enabled: bool = True,
    ) -> None:
        source = write_authority or self.DEFAULT_WRITE_AUTHORITY
        self.write_authority: Dict[str, List[TaintLabel]] = {
            caller: list(labels) for caller, labels in source.items()
        }
        self.enabled = enabled

    def authorize_write(self, caller: str, taint: TaintLabel) -> bool:
        if not self.enabled:
            return True
        if not isinstance(taint, TaintLabel):
            return False
        return taint in self.write_authority.get(caller, [])

    @classmethod
    def from_config(
        cls, path: Optional[Union[str, Path]] = None
    ) -> "ProvenanceGate":
        """Build the gate from ``config/memory_config.yaml``.

        Falls back to the design's default authority map if the config file is
        unavailable.
        """
        try:
            if path is None:
                config = load_config_if_exists("memory_config.yaml")
            else:
                config = load_yaml(path)
        except Exception:  # noqa: BLE001 - config is optional
            return cls()

        if not config:
            return cls()

        try:
            provenance = config["memory"]["provenance"]
            enabled = bool(provenance.get("enabled", True))
            raw_authority = provenance["write_authority"]
            authority: Dict[str, List[TaintLabel]] = {}
            for caller, labels in raw_authority.items():
                authority[caller] = [
                    label if isinstance(label, TaintLabel) else TaintLabel[label]
                    for label in labels
                ]
            return cls(authority, enabled=enabled)
        except (KeyError, TypeError, ValueError):
            return cls()
