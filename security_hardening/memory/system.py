"""Encrypted memory storage with provenance checks and AES-GCM AAD binding."""

import logging
import os
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator, Optional, Union

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..keys import load_memory_key
from ..shared import TaintLabel
from .gate import ProvenanceGate

NONCE_SIZE_BYTES = 12
TAG_SIZE_BYTES = 16

logger = logging.getLogger("security.memory")


class SecurityError(Exception):
    """Raised when a security validation fails (AAD mismatch, tampering)."""


@dataclass(frozen=True)
class MemoryEntry:
    key: str
    value: str
    taint: TaintLabel
    session_id: str
    encryption_key_id: int


class MemorySystem:
    """Encrypted key-value store.

    The taint label is never stored as a plaintext column; it is bound to the
    ciphertext through AES-GCM Additional Authenticated Data, so swapping
    ciphertexts or downgrading taint labels is detected on read.
    """

    def __init__(
        self,
        db_path: str = ":memory:",
        provenance_gate: Optional[ProvenanceGate] = None,
        encryption_key: Optional[bytes] = None,
        encryption_key_id: int = 1,
    ) -> None:
        self.db_path = db_path
        self.provenance_gate = provenance_gate or ProvenanceGate.from_config()

        key = encryption_key if encryption_key is not None else load_memory_key()
        if not isinstance(key, (bytes, bytearray)) or len(key) != 32:
            raise ValueError("Memory encryption key must be 32 bytes (256 bits)")
        self.aesgcm = AESGCM(bytes(key))
        self.encryption_key_id = int(encryption_key_id)

        self._lock = threading.RLock()
        self._persistent_conn: Optional[sqlite3.Connection] = (
            sqlite3.connect(db_path, check_same_thread=False)
            if db_path == ":memory:"
            else None
        )
        self._init_db()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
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
        with self._connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memory (
                    key TEXT PRIMARY KEY,
                    ciphertext BLOB NOT NULL,
                    nonce BLOB NOT NULL,
                    tag BLOB NOT NULL,
                    session_id TEXT NOT NULL,
                    encryption_key_id INTEGER NOT NULL
                )
                """
            )
            conn.commit()

    def _build_aad(
        self, session_id: str, encryption_key_id: int, taint: TaintLabel
    ) -> bytes:
        return f"{session_id}||{int(encryption_key_id)}||{taint.value}".encode("utf-8")

    def write(
        self,
        caller: str,
        key: str,
        value: str,
        taint: TaintLabel,
        session_id: str,
    ) -> None:
        """Encrypt and store a value after provenance authorization.

        Raises:
            PermissionError: caller lacks authority for the taint label.
            ValueError: key already exists (no silent overwrite).
        """
        if not isinstance(taint, TaintLabel):
            raise ValueError(f"taint must be a TaintLabel, got {taint!r}")

        if not self.provenance_gate.authorize_write(caller, taint):
            logger.warning(
                "Provenance violation: caller '%s' attempted to write %s "
                "for key '%s'",
                caller,
                taint.name,
                key,
            )
            raise PermissionError(
                f"Caller '{caller}' not authorized to write {taint.name}"
            )

        aad = self._build_aad(session_id, self.encryption_key_id, taint)
        nonce = os.urandom(NONCE_SIZE_BYTES)
        ciphertext_and_tag = self.aesgcm.encrypt(
            nonce, str(value).encode("utf-8"), aad
        )
        ciphertext = ciphertext_and_tag[:-TAG_SIZE_BYTES]
        tag = ciphertext_and_tag[-TAG_SIZE_BYTES:]

        with self._connection() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO memory
                        (key, ciphertext, nonce, tag, session_id, encryption_key_id)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        key,
                        ciphertext,
                        nonce,
                        tag,
                        session_id,
                        self.encryption_key_id,
                    ),
                )
                conn.commit()
            except sqlite3.IntegrityError as exc:
                conn.rollback()
                raise ValueError(
                    f"Key '{key}' already exists. Use update() to modify."
                ) from exc

    def read(
        self,
        key: str,
        session_id: str,
        expected_taint: TaintLabel,
    ) -> Optional[MemoryEntry]:
        """Read and decrypt an entry, verifying the AAD.

        Raises:
            SecurityError: session/key/taint AAD verification failed.
        """
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT ciphertext, nonce, tag, session_id, encryption_key_id
                FROM memory
                WHERE key = ?
                """,
                (key,),
            ).fetchone()

        if row is None:
            return None

        ciphertext, nonce, tag, stored_session_id, stored_key_id = row

        if stored_session_id != session_id:
            logger.warning(
                "AAD verification failed for key '%s': session_id mismatch",
                key,
            )
            raise SecurityError(
                f"AAD verification failed for key '{key}': session_id mismatch"
            )
        if int(stored_key_id) != int(self.encryption_key_id):
            logger.warning(
                "AAD verification failed for key '%s': encryption_key_id "
                "mismatch",
                key,
            )
            raise SecurityError(
                f"AAD verification failed for key '{key}': encryption_key_id mismatch"
            )

        aad = self._build_aad(stored_session_id, stored_key_id, expected_taint)
        try:
            plaintext = self.aesgcm.decrypt(nonce, ciphertext + tag, aad)
        except Exception as exc:  # noqa: BLE001 - all failures are tamper evidence
            logger.warning(
                "AAD verification failed for key '%s': %s", key, exc
            )
            raise SecurityError(
                f"AAD verification failed for key '{key}': {exc}"
            ) from exc

        return MemoryEntry(
            key=key,
            value=plaintext.decode("utf-8"),
            taint=expected_taint,
            session_id=stored_session_id,
            encryption_key_id=int(stored_key_id),
        )

    def delete(self, key: str) -> bool:
        """Delete a key. Returns ``True`` when a row was removed."""
        with self._connection() as conn:
            cursor = conn.execute("DELETE FROM memory WHERE key = ?", (key,))
            conn.commit()
            return cursor.rowcount > 0
