import base64
import logging
import os
import sqlite3

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from security_hardening.memory.gate import ProvenanceGate
from security_hardening.memory.system import MemorySystem, SecurityError
from security_hardening.shared import TaintLabel


@pytest.fixture
def system(tmp_path):
    return MemorySystem(str(tmp_path / "memory.db"))


def test_unauthorized_caller_taint_is_rejected(system):
    with pytest.raises(PermissionError):
        system.write(
            "user_input_handler", "k", "v", TaintLabel.TOOL_TAINTED, "s1"
        )


def test_unknown_caller_is_rejected(system):
    with pytest.raises(PermissionError):
        system.write("unknown", "k", "v", TaintLabel.USER_TEXT, "s1")


def test_duplicate_key_write_fails_without_overwriting(system):
    system.write("system", "k", "first", TaintLabel.USER_TEXT, "s1")

    with pytest.raises(ValueError, match="already exists"):
        system.write("system", "k", "second", TaintLabel.USER_TEXT, "s1")

    assert system.read("k", "s1", TaintLabel.USER_TEXT).value == "first"


def test_successful_write_then_read_returns_plaintext(system):
    system.write(
        "tool_executor", "contact", "alice@example.com", TaintLabel.TOOL_TAINTED, "s1"
    )

    entry = system.read("contact", "s1", TaintLabel.TOOL_TAINTED)

    assert entry is not None
    assert entry.value == "alice@example.com"
    assert entry.taint is TaintLabel.TOOL_TAINTED
    assert entry.session_id == "s1"
    assert entry.encryption_key_id == 1


def test_missing_key_returns_none(system):
    assert system.read("missing", "s1", TaintLabel.USER_TEXT) is None


def test_read_with_wrong_taint_raises_security_error(system):
    system.write("system", "k", "v", TaintLabel.TOOL_TAINTED, "s1")

    with pytest.raises(SecurityError, match="AAD verification failed"):
        system.read("k", "s1", TaintLabel.USER_TEXT)


def test_aad_failure_is_logged_as_security_violation(system, caplog):
    system.write("system", "k", "v", TaintLabel.TOOL_TAINTED, "s1")

    with caplog.at_level(logging.WARNING, logger="security.memory"):
        with pytest.raises(SecurityError):
            system.read("k", "s1", TaintLabel.USER_TEXT)

    assert "AAD verification failed" in caplog.text


def test_provenance_violation_is_logged(system, caplog):
    with caplog.at_level(logging.WARNING, logger="security.memory"):
        with pytest.raises(PermissionError):
            system.write(
                "user_input_handler", "k", "v", TaintLabel.TOOL_TAINTED, "s1"
            )

    assert "Provenance violation" in caplog.text


def test_read_with_wrong_session_raises(system):
    system.write("system", "k", "v", TaintLabel.USER_TEXT, "s1")

    with pytest.raises(SecurityError, match="session_id mismatch"):
        system.read("k", "other-session", TaintLabel.USER_TEXT)


def test_ciphertext_swap_is_detected(system):
    system.write("system", "a", "alpha", TaintLabel.TOOL_TAINTED, "s1")
    system.write("system", "b", "beta", TaintLabel.USER_TEXT, "s1")

    conn = sqlite3.connect(system.db_path)
    stolen = conn.execute(
        "SELECT ciphertext, nonce, tag FROM memory WHERE key = 'a'"
    ).fetchone()
    conn.execute(
        "UPDATE memory SET ciphertext = ?, nonce = ?, tag = ? WHERE key = 'b'",
        stolen,
    )
    conn.commit()
    conn.close()

    with pytest.raises(SecurityError, match="AAD verification failed"):
        system.read("b", "s1", TaintLabel.USER_TEXT)


def test_aad_contains_session_key_id_and_taint(system):
    system.write("system", "k", "secret-value", TaintLabel.TOOL_TAINTED, "sess-42")

    conn = sqlite3.connect(system.db_path)
    ciphertext, nonce, tag, session_id, key_id = conn.execute(
        "SELECT ciphertext, nonce, tag, session_id, encryption_key_id "
        "FROM memory WHERE key = 'k'"
    ).fetchone()
    conn.close()

    key = base64.b64decode(os.environ["MEMORY_ENCRYPTION_KEY"])
    aad = f"{session_id}||{key_id}||tool_tainted".encode("utf-8")
    plaintext = AESGCM(key).decrypt(nonce, ciphertext + tag, aad)

    assert plaintext == b"secret-value"


def test_taint_is_not_a_plaintext_column(system):
    conn = sqlite3.connect(system.db_path)
    columns = [row[1] for row in conn.execute("PRAGMA table_info(memory)")]
    conn.close()

    assert "taint" not in columns
    assert set(columns) == {
        "key",
        "ciphertext",
        "nonce",
        "tag",
        "session_id",
        "encryption_key_id",
    }


def test_value_is_not_stored_in_plaintext(system):
    system.write("system", "k", "super-secret", TaintLabel.USER_TEXT, "s1")

    conn = sqlite3.connect(system.db_path)
    ciphertext = conn.execute(
        "SELECT ciphertext FROM memory WHERE key = 'k'"
    ).fetchone()[0]
    conn.close()

    assert b"super-secret" not in bytes(ciphertext)


def test_in_memory_database_is_supported():
    system = MemorySystem(":memory:")
    system.write("system", "k", "v", TaintLabel.USER_TEXT, "s1")

    assert system.read("k", "s1", TaintLabel.USER_TEXT).value == "v"


def test_gate_loads_authority_map_from_config():
    gate = ProvenanceGate.from_config()

    assert gate.authorize_write("user_input_handler", TaintLabel.USER_TEXT)
    assert not gate.authorize_write(
        "user_input_handler", TaintLabel.TOOL_TAINTED
    )
    assert gate.authorize_write("tool_executor", TaintLabel.TOOL_TAINTED)
    assert gate.authorize_write("tool_executor", TaintLabel.TOOL_DERIVED)
    assert not gate.authorize_write("tool_executor", TaintLabel.USER_TEXT)
    assert gate.authorize_write("system", TaintLabel.USER_TEXT)
