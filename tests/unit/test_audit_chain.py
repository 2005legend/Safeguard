import logging
import sqlite3

import pytest

from security_hardening.audit.chain import AuditChain


@pytest.fixture
def chain(tmp_path):
    return AuditChain(str(tmp_path / "audit.db"), hmac_key=b"k" * 32)


def _db(chain):
    return sqlite3.connect(chain.db_path)


def test_fresh_chain_verifies(chain):
    assert chain.verify_chain() is True


def test_appended_chain_verifies(chain):
    chain.append("tool_call", "s1", {"tool": "get_weather"})
    chain.append("confirmation", "s1", {"approved": True})
    chain.append("tool_call", "s2", {"tool": "send_email"})

    assert chain.verify_chain() is True


def test_first_entry_uses_zero_prev_hash(chain):
    chain.append("tool_call", "s1", {"tool": "x"})

    with _db(chain) as conn:
        prev_hash = conn.execute("SELECT prev_hash FROM audit_log").fetchone()[0]

    assert prev_hash == "0" * 64


@pytest.mark.parametrize("column", ["timestamp", "event_type", "session_id"])
def test_field_modification_is_detected(chain, column):
    chain.append("tool_call", "s1", {"tool": "a"})
    chain.append("tool_call", "s1", {"tool": "b"})
    chain.append("tool_call", "s1", {"tool": "c"})

    with _db(chain) as conn:
        conn.execute(
            f"UPDATE audit_log SET {column} = ? WHERE id = 2", ("tampered",)
        )
        conn.commit()

    assert chain.verify_chain() is False
    assert chain.last_verification_error is not None


def test_data_blob_modification_is_detected(chain):
    chain.append("tool_call", "s1", {"tool": "a"})
    chain.append("tool_call", "s1", {"tool": "b"})

    with _db(chain) as conn:
        conn.execute(
            "UPDATE audit_log SET data_blob = ? WHERE id = 1",
            ('{"tool": "tampered"}',),
        )
        conn.commit()

    assert chain.verify_chain() is False


def test_tail_deletion_is_detected(chain):
    for index in range(5):
        chain.append("tool_call", "s1", {"tool": f"tool-{index}"})

    with _db(chain) as conn:
        conn.execute(
            "DELETE FROM audit_log WHERE id IN "
            "(SELECT id FROM audit_log ORDER BY id DESC LIMIT 2)"
        )
        conn.commit()

    assert chain.verify_chain() is False
    assert "Tail" in (chain.last_verification_error or "")


def test_middle_deletion_is_detected(chain):
    for index in range(3):
        chain.append("tool_call", "s1", {"tool": f"tool-{index}"})

    with _db(chain) as conn:
        conn.execute("DELETE FROM audit_log WHERE id = 2")
        conn.commit()

    assert chain.verify_chain() is False


def test_sensitive_arguments_are_redacted(chain):
    chain.append(
        "tool_call",
        "s1",
        {
            "tool": "send_email",
            "args": {"to": "user@example.com", "email_body": "top secret body"},
        },
    )

    with _db(chain) as conn:
        data_blob = conn.execute("SELECT data_blob FROM audit_log").fetchone()[0]

    assert "top secret body" not in data_blob
    assert "[REDACTED]" in data_blob
    assert "user@example.com" in data_blob


def test_redaction_does_not_mutate_caller_data(chain):
    data = {"args": {"password": "hunter2"}}
    chain.append("tool_call", "s1", data)

    assert data["args"]["password"] == "hunter2"


def test_top_level_sensitive_keys_are_redacted(chain):
    chain.append("secret", "s1", {"secret": "do-not-log", "public": "ok"})

    with _db(chain) as conn:
        data_blob = conn.execute("SELECT data_blob FROM audit_log").fetchone()[0]

    assert "do-not-log" not in data_blob
    assert "ok" in data_blob


def test_failed_append_rolls_back_and_future_appends_work(chain, monkeypatch):
    import security_hardening.audit.chain as chain_module

    def boom(*args, **kwargs):
        raise RuntimeError("serialization failure")

    monkeypatch.setattr(chain_module.json, "dumps", boom)
    with pytest.raises(RuntimeError):
        chain.append("tool_call", "s1", {"tool": "x"})
    monkeypatch.undo()

    chain.append("tool_call", "s1", {"tool": "y"})

    assert chain.verify_chain() is True


def test_reopened_chain_continues_and_detects_tail_deletion(tmp_path):
    db_path = str(tmp_path / "audit.db")
    first = AuditChain(db_path, hmac_key=b"k" * 32)
    first.append("tool_call", "s1", {"tool": "a"})
    first.append("tool_call", "s1", {"tool": "b"})

    reopened = AuditChain(db_path, hmac_key=b"k" * 32)
    assert reopened.verify_chain() is True

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "DELETE FROM audit_log WHERE id IN "
            "(SELECT id FROM audit_log ORDER BY id DESC LIMIT 1)"
        )
        conn.commit()

    assert reopened.verify_chain() is False


def test_in_memory_chain_is_supported():
    chain = AuditChain(":memory:", hmac_key=b"k" * 32)
    chain.append("tool_call", "s1", {"tool": "a"})

    assert chain.verify_chain() is True


def test_from_config_loads_database_redaction_and_tail_settings(tmp_path):
    db_path = tmp_path / "from-config.db"
    config_path = tmp_path / "audit.yaml"
    config_path.write_text(
        "audit:\n"
        "  chain:\n"
        f"    database_path: {db_path}\n"
        "    redaction:\n"
        "      sensitive_keys:\n"
        "        - custom_secret\n"
        "    tail_detection:\n"
        "      enabled: false\n",
        encoding="utf-8",
    )

    chain = AuditChain.from_config(config_path, hmac_key=b"k" * 32)

    assert chain.db_path == str(db_path)
    assert chain.tail_detection is False
    assert "custom_secret" in chain.sensitive_keys

    chain.append("tool_call", "s1", {"args": {"custom_secret": "hide-me"}})
    with sqlite3.connect(chain.db_path) as conn:
        data_blob = conn.execute("SELECT data_blob FROM audit_log").fetchone()[0]

    assert "hide-me" not in data_blob
    assert "[REDACTED]" in data_blob


def test_verify_on_startup_flags_tampered_chain(tmp_path, caplog):
    db_path = tmp_path / "startup.db"
    config_path = tmp_path / "audit.yaml"
    config_path.write_text(
        "audit:\n"
        "  chain:\n"
        f"    database_path: {db_path}\n"
        "    tail_detection:\n"
        "      enabled: true\n"
        "      verify_on_startup: true\n",
        encoding="utf-8",
    )

    first = AuditChain.from_config(config_path, hmac_key=b"k" * 32)
    assert first.startup_verification_passed is True

    first.append("tool_call", "s1", {"tool": "a"})
    first.append("tool_call", "s1", {"tool": "b"})
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "UPDATE audit_log SET data_blob = ? WHERE id = 1",
            ('{"tool": "tampered"}',),
        )
        conn.commit()

    with caplog.at_level(logging.CRITICAL, logger="security.audit"):
        reopened = AuditChain.from_config(config_path, hmac_key=b"k" * 32)

    assert reopened.startup_verification_passed is False
    assert reopened.last_verification_error is not None
    assert "failed on startup" in caplog.text
