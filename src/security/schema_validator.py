"""Schema Validator for Q-LLM typed JSON outputs (DESIGN.md Property P22)."""

from __future__ import annotations

from typing import Any, Dict, Iterable, Set


class SchemaValidator:
    """Validates typed JSON dicts, stripping undeclared fields and preserving declared ones."""

    def __init__(self, allowed_fields: Iterable[str]) -> None:
        self.allowed_fields: Set[str] = set(allowed_fields)

    def validate(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("Q-LLM output must be a JSON object")
        return {
            key: value
            for key, value in payload.items()
            if key in self.allowed_fields
        }
