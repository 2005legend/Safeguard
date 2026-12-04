"""JSON codec for audit events."""

import json
from dataclasses import asdict, dataclass
from typing import Any, Dict


@dataclass(frozen=True)
class AuditEvent:
    timestamp: str
    event_type: str
    session_id: str
    data: Dict[str, Any]


class AuditEventParser:
    def parse(self, json_str: str) -> AuditEvent:
        try:
            data: Any = json.loads(json_str)
            if not isinstance(data, dict):
                raise TypeError("expected a JSON object")
            event_data = data["data"]
            if not isinstance(event_data, dict):
                raise TypeError("'data' must be an object")
            return AuditEvent(
                timestamp=str(data["timestamp"]),
                event_type=str(data["event_type"]),
                session_id=str(data["session_id"]),
                data=event_data,
            )
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ValueError(f"Invalid audit event JSON: {exc}") from exc


class AuditEventSerializer:
    def serialize(self, event: AuditEvent) -> str:
        return json.dumps(asdict(event), sort_keys=True)
