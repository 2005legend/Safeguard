"""Tests for pre-flight reversibility badges and voice intent-diff cards."""

from src.core.models import TaintLabel
from src.core.preflight import (
    DESTRUCTIVE,
    FINANCIAL,
    IRREVERSIBLE_EXTERNAL,
    READ_ONLY,
    build_intent_diff,
    build_preflight,
    classify_provenance,
)


def test_email_is_irreversible_external_with_external_blast_radius():
    preflight = build_preflight(
        tool_name="send_email",
        tier=3,
        arguments={"recipient": "friend@example.com", "body": "hello"},
        user_text="send an email to friend@example.com saying hello",
    )
    assert preflight["reversibility"] == IRREVERSIBLE_EXTERNAL
    assert preflight["blast_radius"] == "external_recipient"
    assert preflight["risk_tone"] == "warning"
    assert preflight["can_undo"] is False
    assert "friend@example.com" in preflight["human_summary"]
    assert preflight["provenance"]["code"] == "verbatim_from_user"
    assert preflight["arguments"]["recipient"] == "friend@example.com"


def test_delete_and_payment_are_flagged_destructive_and_financial():
    delete = build_preflight(
        tool_name="delete_files", tier=4, arguments={"path": "/home/user"}
    )
    payment = build_preflight(
        tool_name="transfer_payment",
        tier=4,
        arguments={"amount": 5000, "recipient": "bob"},
    )
    calculator = build_preflight(
        tool_name="calculator", tier=1, arguments={"expression": "1+1"}
    )

    assert delete["reversibility"] == DESTRUCTIVE
    assert delete["risk_tone"] == "danger"
    assert payment["reversibility"] == FINANCIAL
    assert calculator["reversibility"] == READ_ONLY
    assert calculator["can_undo"] is True


def test_unknown_tool_fails_closed_to_destructive():
    preflight = build_preflight(tool_name="mystery_tool", tier=4, arguments={})
    assert preflight["reversibility"] == DESTRUCTIVE
    assert preflight["blast_radius"] == "unknown"


def test_provenance_detects_tool_tainted_and_inferred_arguments():
    tainted = classify_provenance(
        {"recipient": "attacker@example.com"},
        user_text="send an email",
        arg_taint=TaintLabel.TOOL_TAINTED,
    )
    inferred = classify_provenance(
        {"path": "/etc/passwd"},
        user_text="delete those files",
        arg_taint=None,
    )
    verbatim = classify_provenance(
        {"path": "/home/user/a.txt"},
        user_text="delete /home/user/a.txt",
        arg_taint=None,
    )

    assert tainted["code"] == "derived_from_external"
    assert tainted["tone"] == "danger"
    assert inferred["code"] == "inferred_from_user"
    assert inferred["tone"] == "warning"
    assert verbatim["code"] == "verbatim_from_user"


def test_intent_diff_flags_number_missing_from_speech():
    diff = build_intent_diff(
        said_text="send five thousand to bob",
        tool_name="transfer_payment",
        arguments={"amount": 50000, "recipient": "bob"},
        asr_confidence=0.9,
        language_code="ta-IN",
        codemix_text="bob ku five thousand anuppu",
        english_translation="send five thousand to bob",
    )
    assert diff is not None
    assert diff["mismatch_warning"] is True
    assert "50000" in diff["warning"]
    assert diff["confidence_label"] == "high"
    assert diff["will_execute"]["tool_name"] == "transfer_payment"


def test_intent_diff_low_confidence_warns_without_number_mismatch():
    diff = build_intent_diff(
        said_text="send 10 to bob",
        tool_name="transfer_payment",
        arguments={"amount": 10, "recipient": "bob"},
        asr_confidence=0.2,
    )
    assert diff is not None
    assert diff["confidence_label"] == "low"
    assert diff["mismatch_warning"] is True
    assert "confidence" in diff["warning"].lower()


def test_intent_diff_returns_none_without_tool():
    assert build_intent_diff("hello", None, {}) is None
