"""JSON serializer/parser for encrypted memory entries."""

import json
from dataclasses import asdict, dataclass
from typing import Any, Dict


@dataclass(frozen=True)
class EncryptedMemoryEntry:
    key: str
    ciphertext: str  # base64-encoded
    nonce: str  # base64-encoded
    tag: str  # base64-encoded
    session_id: str
    encryption_key_id: int


class MemorySerializer:
    def serialize(self, entry: EncryptedMemoryEntry) -> str:
        return json.dumps(asdict(entry), sort_keys=True)


class MemoryParser:
    def parse(self, json_str: str) -> EncryptedMemoryEntry:
        try:
            data: Any = json.loads(json_str)
            if not isinstance(data, dict):
                raise TypeError("expected a JSON object")
            return EncryptedMemoryEntry(
                key=str(data["key"]),
                ciphertext=str(data["ciphertext"]),
                nonce=str(data["nonce"]),
                tag=str(data["tag"]),
                session_id=str(data["session_id"]),
                encryption_key_id=int(data["encryption_key_id"]),
            )
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Invalid memory entry JSON: {exc}") from exc
