"""Session ContextStore and Encrypted MemoryStore (DESIGN.md & critical-architecture-fixes)."""

from __future__ import annotations

import copy
import json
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
    """Session memory store backed by AES-GCM AAD ``MemorySystem``.

    Each logical key carries a confidence-scored metadata envelope (source,
    timestamps, TTL, conflict flag). The envelope is stored in the same
    authenticated-encryption vault under a parallel ``::meta`` key, so the
    Memory Inspector can explain *why* a fact is trusted.
    """

    _INTERNAL_PREFIXES = ("__",)
    _META_SUFFIX = "::meta"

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
        self._meta: Dict[str, Dict[str, Dict[str, Any]]] = {}
        (
            self._default_ttl_days,
            self._sensitive_ttl_days,
        ) = self._load_retention_policy()

    # ------------------------------------------------------------- writes

    def set_memory(
        self,
        session_id: str,
        key: str,
        value: Any,
        caller: str = "user_input_handler",
        taint: TaintLabel = TaintLabel.USER_TEXT,
        source: Optional[str] = None,
        confidence: float = 1.0,
        ttl_days: Optional[float] = None,
        sensitive: bool = False,
    ) -> None:
        sec_taint = to_security_taint(taint)
        storage_key = f"{session_id}:{key}"
        str_value = str(value)

        existing = self._meta.get(session_id, {}).get(key)
        previous_value = existing.get("value") if existing else None
        conflict = existing is not None and str(previous_value) != str_value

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

        now = time.time()
        effective_ttl = (
            ttl_days
            if ttl_days is not None
            else (
                self._sensitive_ttl_days if sensitive else self._default_ttl_days
            )
        )
        expires_at = (
            now + float(effective_ttl) * 86400.0
            if effective_ttl and float(effective_ttl) > 0
            else None
        )
        record = {
            "key": key,
            "value": copy.deepcopy(value),
            "source": str(source or caller),
            "confidence": max(0.0, min(1.0, float(confidence))),
            "updated_at": now,
            "expires_at": expires_at,
            "taint": taint.name.lower() if isinstance(taint, TaintLabel) else str(taint),
            "conflict": conflict,
            "previous_value": copy.deepcopy(previous_value) if conflict else None,
            "sensitive": bool(sensitive),
            "storage_key": storage_key,
        }
        self._meta.setdefault(session_id, {})[key] = record
        self._persist_meta(session_id, storage_key, record)

    def set_memory_map(
        self,
        session_id: str,
        values: Dict[str, Any],
        caller: str = "user_input_handler",
        taint: TaintLabel = TaintLabel.USER_TEXT,
        source: Optional[str] = None,
        confidence: float = 1.0,
        sensitive: bool = False,
    ) -> None:
        for key, value in values.items():
            self.set_memory(
                session_id,
                key,
                value,
                caller=caller,
                taint=taint,
                source=source,
                confidence=confidence,
                sensitive=sensitive,
            )

    # -------------------------------------------------------------- reads

    def _get_memory_values(self, session_id: str) -> Dict[str, Any]:
        if session_id not in self._session_keys and session_id not in self._plain_cache:
            logger.warning("Unknown session_id '%s' in MemoryStore", session_id)
            return {}

        result: Dict[str, Any] = {}
        key_taints = self._session_keys.get(session_id, {})
        cache = self._plain_cache.get(session_id, {})
        now = time.time()

        for logical_key, taint in key_taints.items():
            if self._is_internal_key(logical_key):
                continue
            meta = self._meta.get(session_id, {}).get(logical_key)
            if meta and meta.get("expires_at") is not None:
                if now > float(meta["expires_at"]):
                    continue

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
        return {
            key: taint
            for key, taint in self._session_keys.get(session_id, {}).items()
            if not self._is_internal_key(key)
        }

    def get_entries(
        self, session_id: str, include_expired: bool = False
    ) -> List[Dict[str, Any]]:
        """Return metadata-rich entries for the Memory Inspector."""
        now = time.time()
        records: List[Dict[str, Any]] = []
        for key in self._session_keys.get(session_id, {}):
            if self._is_internal_key(key):
                continue
            meta = self._meta.get(session_id, {}).get(key)
            if meta is None:
                value = self._plain_cache.get(session_id, {}).get(key)
                meta = {
                    "key": key,
                    "value": copy.deepcopy(value),
                    "source": "unknown",
                    "confidence": 0.5,
                    "updated_at": now,
                    "expires_at": None,
                    "taint": self._session_keys[session_id][key].name.lower(),
                    "conflict": False,
                    "previous_value": None,
                    "sensitive": False,
                }
            expired = meta.get("expires_at") is not None and now > float(
                meta["expires_at"]
            )
            if expired and not include_expired:
                continue
            record = dict(meta)
            record["expired"] = bool(expired)
            record["updated_at_iso"] = _iso(record.get("updated_at"))
            record["expires_at_iso"] = _iso(record.get("expires_at"))
            records.append(record)
        records.sort(key=lambda item: float(item.get("updated_at") or 0.0), reverse=True)
        return records

    def get_entry(self, session_id: str, key: str) -> Optional[Dict[str, Any]]:
        for record in self.get_entries(session_id, include_expired=True):
            if record.get("key") == key:
                return record
        return None

    # ------------------------------------------------------------ deletes

    def delete_memory(self, session_id: str, key: str) -> bool:
        """Remove a logical key from the cache and the encrypted vault."""
        found = False
        cache = self._plain_cache.get(session_id, {})
        storage_key = cache.get(f"__storage_key__:{key}", f"{session_id}:{key}")
        for candidate in (storage_key, f"{storage_key}{self._META_SUFFIX}"):
            try:
                if self.memory_system.delete(candidate):
                    found = True
            except Exception:  # noqa: BLE001 - delete is best effort
                pass

        meta = self._meta.get(session_id, {}).pop(key, None)
        if meta and meta.get("storage_key"):
            try:
                self.memory_system.delete(meta["storage_key"])
            except Exception:  # noqa: BLE001
                pass

        if self._session_keys.get(session_id, {}).pop(key, None) is not None:
            found = True
        cache.pop(key, None)
        cache.pop(f"__storage_key__:{key}", None)
        return found

    # ---------------------------------------------------------- internals

    def _persist_meta(
        self, session_id: str, storage_key: str, record: Dict[str, Any]
    ) -> None:
        payload = json.dumps(
            {k: v for k, v in record.items() if k != "storage_key"},
            sort_keys=True,
            default=str,
        )
        meta_key = f"{storage_key}{self._META_SUFFIX}"
        try:
            self.memory_system.write(
                caller="system",
                key=meta_key,
                value=payload,
                taint=SecurityTaintLabel.USER_TEXT,
                session_id=session_id,
            )
        except ValueError:
            versioned = f"{meta_key}@{int(time.time() * 1_000_000)}"
            try:
                self.memory_system.write(
                    caller="system",
                    key=versioned,
                    value=payload,
                    taint=SecurityTaintLabel.USER_TEXT,
                    session_id=session_id,
                )
            except (ValueError, PermissionError):
                pass
        except PermissionError:
            pass

    @classmethod
    def _is_internal_key(cls, key: str) -> bool:
        return any(str(key).startswith(prefix) for prefix in cls._INTERNAL_PREFIXES)

    @staticmethod
    def _load_retention_policy() -> tuple[float, float]:
        default_days = 30.0
        sensitive_days = 7.0
        try:
            from security_hardening.config import load_config_if_exists

            cfg = load_config_if_exists("memory_config.yaml") or {}
            retention = cfg.get("retention") or {}
            default_days = float(retention.get("default_ttl_days", default_days))
            sensitive_days = float(
                retention.get("sensitive_ttl_days", sensitive_days)
            )
        except Exception:  # noqa: BLE001 - config is optional
            pass
        return default_days, sensitive_days


def _iso(timestamp: Optional[float]) -> Optional[str]:
    if timestamp is None:
        return None
    try:
        from datetime import datetime, timezone

        return datetime.fromtimestamp(float(timestamp), tz=timezone.utc).isoformat()
    except (ValueError, OSError, OverflowError):
        return None
