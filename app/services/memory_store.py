"""Encrypted memory store service backed by AES-GCM AAD MemoryStore."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.core.models import TaintLabel
from src.core.stores import MemoryStore


class AppMemoryService:
    """Session memory query & update wrapper around encrypted MemoryStore."""

    def __init__(self, store: Optional[MemoryStore] = None) -> None:
        self.store = store or MemoryStore()

    def query(self, session_id: str, keys: Optional[List[str]] = None) -> Dict[str, Any]:
        values = self.store._get_memory_values(session_id)
        if not keys:
            return values
        return {k: values[k] for k in keys if k in values}

    def update(
        self,
        session_id: str,
        entries: Dict[str, Any],
        caller: str = "user_input_handler",
        taint: TaintLabel = TaintLabel.USER_TEXT,
    ) -> List[str]:
        self.store.set_memory_map(
            session_id=session_id,
            values=entries,
            caller=caller,
            taint=taint,
        )
        return list(entries.keys())

    def entries(
        self, session_id: str, include_expired: bool = False
    ) -> List[Dict[str, Any]]:
        return self.store.get_entries(
            session_id, include_expired=include_expired
        )

    def delete(self, session_id: str, key: str) -> bool:
        return self.store.delete_memory(session_id, key)
