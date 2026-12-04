"""Tamper-evident audit chain with full-field hashing and tail detection."""

import copy
import hashlib
import hmac
import json
import logging
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, Optional, Set, Union

from ..config import load_config_if_exists, load_yaml
from ..keys import load_audit_key

logger = logging.getLogger("security.audit")

ZERO_HASH = "0" * 64


class AuditChain:
    """HMAC-SHA256 hash chain over all audit event fields."""

    DEFAULT_SENSITIVE_KEYS = frozenset(
        {"email_body", "message", "password", "token", "secret", "api_key"}
    )

    def __init__(
        self,
        db_path: str = ":memory:",
        hmac_key: Optional[bytes] = None,
        sensitive_keys: Optional[Iterable[str]] = None,
        tail_detection: bool = True,
        verify_on_startup: bool = False,
    ) -> None:
        self.db_path = db_path
        self.hmac_key = hmac_key if hmac_key is not None else load_audit_key()
        if not isinstance(self.hmac_key, (bytes, bytearray)) or not self.hmac_key:
            raise ValueError("Audit HMAC key must be non-empty bytes")

        self.sensitive_keys: Set[str] = set(
            self.DEFAULT_SENSITIVE_KEYS if sensitive_keys is None else sensitive_keys
        )
        self.tail_detection = tail_detection
        self.last_verification_error: Optional[str] = None

        self._lock = threading.RLock()
        self._persistent_conn: Optional[sqlite3.Connection] = (
            sqlite3.connect(db_path, check_same_thread=False)
            if db_path == ":memory:"
            else None
        )
        self.expected_next_id: int = 1
        self._init_db()

        self.startup_verification_passed: Optional[bool] = None
        if verify_on_startup:
            self.startup_verification_passed = self.verify_chain()
            if not self.startup_verification_passed:
                logger.critical(
                    "Audit chain verification failed on startup: %s",
                    self.last_verification_error,
                )

    @classmethod
    def from_config(
        cls,
        path: Optional[Union[str, Path]] = None,
        hmac_key: Optional[bytes] = None,
    ) -> "AuditChain":
        """Build the chain from ``config/audit_config.yaml``."""
        try:
            if path is None:
                config = load_config_if_exists("audit_config.yaml")
            else:
                config = load_yaml(path)
        except Exception:  # noqa: BLE001 - config is optional
            return cls(hmac_key=hmac_key)

        try:
            chain_config = config["audit"]["chain"]
            redaction = chain_config.get("redaction") or {}
            tail = chain_config.get("tail_detection") or {}
            return cls(
                db_path=chain_config.get("database_path", ":memory:"),
                hmac_key=hmac_key,
                sensitive_keys=redaction.get("sensitive_keys"),
                tail_detection=bool(tail.get("enabled", True)),
                verify_on_startup=bool(tail.get("verify_on_startup", False)),
            )
        except (KeyError, TypeError, ValueError):
            return cls(hmac_key=hmac_key)

    @contextmanager
    def _get_connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a connection that is always closed, including on early exits."""
        if self._persistent_conn is not None:
            with self._lock:
                yield self._persistent_conn
            return
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    data_blob TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    chain_hash TEXT NOT NULL
                )
                """
            )
            conn.commit()
            row = conn.execute("SELECT COALESCE(MAX(id), 0) FROM audit_log").fetchone()
            self.expected_next_id = int(row[0]) + 1

    def append(
        self,
        event_type: str,
        session_id: str,
        data: Dict[str, Any],
        redact_sensitive_args: bool = True,
    ) -> str:
        """Append an event and return its chain hash."""
        with self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT chain_hash FROM audit_log ORDER BY id DESC LIMIT 1"
                ).fetchone()
                prev_hash = row[0] if row else ZERO_HASH

                if redact_sensitive_args:
                    data = self._redact_sensitive_data(data)

                timestamp = datetime.now(timezone.utc).isoformat()
                data_blob = json.dumps(data, sort_keys=True, default=str)

                chain_hash = self._compute_hash(
                    timestamp, event_type, session_id, data_blob, prev_hash
                )

                conn.execute(
                    """
                    INSERT INTO audit_log
                        (timestamp, event_type, session_id, data_blob,
                         prev_hash, chain_hash)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        timestamp,
                        event_type,
                        session_id,
                        data_blob,
                        prev_hash,
                        chain_hash,
                    ),
                )
                conn.commit()
                self.expected_next_id += 1
                return chain_hash
            except Exception:
                conn.rollback()
                raise

    def verify_chain(self) -> bool:
        """Recompute every hash and detect tail deletion."""
        self.last_verification_error = None

        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT id, timestamp, event_type, session_id, data_blob,
                       prev_hash, chain_hash
                FROM audit_log
                ORDER BY id
                """
            ).fetchall()

        expected_prev_hash = ZERO_HASH
        last_id = 0

        for (
            entry_id,
            timestamp,
            event_type,
            session_id,
            data_blob,
            prev_hash,
            chain_hash,
        ) in rows:
            if prev_hash != expected_prev_hash:
                self._fail(
                    f"Chain break before entry {entry_id}: prev_hash does not "
                    f"match the preceding chain hash"
                )
                return False

            expected_hash = self._compute_hash(
                timestamp, event_type, session_id, data_blob, prev_hash
            )
            if not hmac.compare_digest(chain_hash, expected_hash):
                self._fail(f"Hash mismatch at entry {entry_id}")
                return False

            expected_prev_hash = chain_hash
            last_id = int(entry_id)

        if self.tail_detection and last_id != self.expected_next_id - 1:
            self._fail(
                f"Tail deletion detected: last entry id is {last_id}, "
                f"expected {self.expected_next_id - 1}"
            )
            return False

        return True

    def _compute_hash(
        self,
        timestamp: str,
        event_type: str,
        session_id: str,
        data_blob: str,
        prev_hash: str,
    ) -> str:
        chain_input = f"{timestamp}||{event_type}||{session_id}||{data_blob}||{prev_hash}"
        return hmac.new(
            self.hmac_key, chain_input.encode("utf-8"), hashlib.sha256
        ).hexdigest()

    def _fail(self, message: str) -> None:
        self.last_verification_error = message
        logger.warning("Audit chain verification failed: %s", message)

    def _redact_sensitive_data(self, data: Any) -> Any:
        if not isinstance(data, dict):
            return data

        redacted = copy.deepcopy(data)

        for key in self.sensitive_keys:
            if key in redacted:
                redacted[key] = "[REDACTED]"

        args = redacted.get("args")
        if isinstance(args, dict):
            for key in self.sensitive_keys:
                if key in args:
                    args[key] = "[REDACTED]"

        return redacted
