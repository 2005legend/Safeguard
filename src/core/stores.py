"""Session ContextStore and Encrypted MemoryStore (DESIGN.md & critical-architecture-fixes)."""

from __future__ import annotations

import copy
import logging
import os
import time
from typing import Any, Dict, List, Optional

from security_hardening.keys import load_memory_key
from security_hardening.memory.gate import ProvenanceGate
from security_hardening.memory.system import MemorySystem, SecurityError
from security_hardening.shared import TaintLabel as SecurityTaintLabel

from .models import TaintLabel, to_security_taint

logger = logging.getLogger("safeguard.stores")


class ContextStore:
    """In-memory per-session context store tracking value + provenance taint."""

    def __init__(self) -> None:
        self._sessions: Dict[str, Dict[str, Any]] = {}
        self._taints: Dict[str, Dict[str, TaintLabel]] = {}
        self._history: Dict[str, List[Dict[str, str]]] = {}

    def set_context(
        self,
        session_id: str,
        key: str,
        value: Any,
        taint: TaintLabel = TaintLabel.USER_TEXT,
    ) -> None:
        self._sessions.setdefault(session_id, {})[key] = copy.deepcopy(value)
        self._taints.setdefault(session_id, {})[key] = taint

    def update_context(
        self,
        session_id: str,
        values: Dict[str, Any],
        taint: TaintLabel = TaintLabel.USER_TEXT,
    ) -> None:
        for key, value in values.items():
            self.set_context(session_id, key, value, taint=taint)

    def append_turn(self, session_id: str, role: str, content: str) -> None:
        self._history.setdefault(session_id, []).append(
            {"role": role, "content": content}
        )
        self._sessions.setdefault(session_id, {})

    def get_history(self, session_id: str) -> List[Dict[str, str]]:
        return list(self._history.get(session_id, []))

    def _get_context(self, session_id: str) -> Dict[str, Any]:
        if session_id not in self._sessions:
            logger.warning("Unknown session_id '%s' in ContextStore", session_id)
            return {}
        return copy.deepcopy(self._sessions[session_id])

    def get_context_taints(self, session_id: str) -> Dict[str, TaintLabel]:
        return dict(self._taints.get(session_id, {}))


class MemoryStore:
    """Session memory store backed by AES-GCM AAD ``MemorySystem``."""

    def __init__(
        self,
        memory_system: Optional[MemorySystem] = None,
        encryption_key: Optional[bytes] = None,
    ) -> None:
        if memory_system is not None:
            self.memory_system = memory_system
        else:
            if encryption_key is not None:
                key = encryption_key
            elif os.environ.get("MEMORY_ENCRYPTION_KEY"):
                key = load_memory_key()
            else:
                key = os.urandom(32)
            self.memory_system = MemorySystem(
                db_path=":memory:",
                provenance_gate=ProvenanceGate.from_config(),
                encryption_key=key,
            )
        self._session_keys: Dict[str, Dict[str, TaintLabel]] = {}
        self._plain_cache: Dict[str, Dict[str, Any]] = {}

    def set_memory(
        self,
        session_id: str,
        key: str,
        value: Any,
        caller: str = "user_input_handler",
        taint: TaintLabel = TaintLabel.USER_TEXT,
    ) -> None:
        sec_taint = to_security_taint(taint)
        storage_key = f"{session_id}:{key}"
        str_value = str(value)

        # MemorySystem uses plain INSERT; unique versioned/namespaced write or replace via key tracking
        try:
            self.memory_system.write(
                caller=caller,
                key=storage_key,
                value=str_value,
                taint=sec_taint,
                session_id=session_id,
            )
        except ValueError:
            # Store updated version key while keeping immutable record integrity
            versioned_key = f"{storage_key}@{int(time.time() * 1_000_000)}"
            self.memory_system.write(
                caller=caller,
                key=versioned_key,
                value=str_value,
                taint=sec_taint,
                session_id=session_id,
            )
            storage_key = versioned_key

        self._session_keys.setdefault(session_id, {})[key] = taint
        self._plain_cache.setdefault(session_id, {})[key] = copy.deepcopy(value)
        self._plain_cache[session_id][f"__storage_key__:{key}"] = storage_key

    def set_memory_map(
        self,
        session_id: str,
        values: Dict[str, Any],
        caller: str = "user_input_handler",
        taint: TaintLabel = TaintLabel.USER_TEXT,
    ) -> None:
        for key, value in values.items():
            self.set_memory(session_id, key, value, caller=caller, taint=taint)

    def _get_memory_values(self, session_id: str) -> Dict[str, Any]:
        if session_id not in self._session_keys and session_id not in self._plain_cache:
            logger.warning("Unknown session_id '%s' in MemoryStore", session_id)
            return {}

        result: Dict[str, Any] = {}
        key_taints = self._session_keys.get(session_id, {})
        cache = self._plain_cache.get(session_id, {})

        for logical_key, taint in key_taints.items():
            storage_key = cache.get(
                f"__storage_key__:{logical_key}", f"{session_id}:{logical_key}"
            )
            sec_taint: SecurityTaintLabel = to_security_taint(taint)
            try:
                entry = self.memory_system.read(
                    key=storage_key,
                    session_id=session_id,
                    expected_taint=sec_taint,
                )
            except SecurityError:
                continue
            if entry is not None:
                original = cache.get(logical_key)
                result[logical_key] = (
                    copy.deepcopy(original) if original is not None else entry.value
                )
        return result

    def get_memory_taints(self, session_id: str) -> Dict[str, TaintLabel]:
        return dict(self._session_keys.get(session_id, {}))
