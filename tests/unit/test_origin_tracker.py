import logging

import pytest

from security_hardening.origin.tracker import (
    AuthorizationChecker,
    MemorySystemWithOrigin,
    OriginTracker,
)
from security_hardening.shared import Origin, TaintLabel


@pytest.fixture
def memory_and_checker(tmp_path):
    checker = AuthorizationChecker()
    memory = MemorySystemWithOrigin(
        str(tmp_path / "memory.db"), auth_checker=checker
    )
    return memory, checker


def test_tool_derived_write_without_user_request_is_blocked(
    memory_and_checker,
):
    memory, checker = memory_and_checker

    with pytest.raises(PermissionError):
        memory.write_with_origin_check(
            caller="tool_executor",
            key="k",
            value="v",
            taint=TaintLabel.TOOL_DERIVED,
            session_id="s1",
            origin=Origin.TOOL_DERIVED,
            user_request_present=False,
        )

    assert checker.blocked_invocations == ["memory_write"]


def test_blocked_tool_derived_action_is_logged(memory_and_checker, caplog):
    memory, _ = memory_and_checker

    with caplog.at_level(logging.WARNING, logger="security.origin"):
        with pytest.raises(PermissionError):
            memory.write_with_origin_check(
                caller="tool_executor",
                key="k",
                value="v",
                taint=TaintLabel.TOOL_DERIVED,
                session_id="s1",
                origin=Origin.TOOL_DERIVED,
                user_request_present=False,
            )

    assert "Blocked autonomous tool invocation" in caplog.text


def test_tool_derived_write_with_user_request_proceeds(memory_and_checker):
    memory, checker = memory_and_checker

    memory.write_with_origin_check(
        caller="tool_executor",
        key="k",
        value="v",
        taint=TaintLabel.TOOL_DERIVED,
        session_id="s1",
        origin=Origin.TOOL_DERIVED,
        user_request_present=True,
    )

    entry = memory.read("k", "s1", TaintLabel.TOOL_DERIVED)
    assert entry is not None
    assert entry.value == "v"
    assert checker.blocked_invocations == []


def test_user_originated_write_proceeds(memory_and_checker):
    memory, _ = memory_and_checker

    memory.write_with_origin_check(
        caller="user_input_handler",
        key="k",
        value="v",
        taint=TaintLabel.USER_TEXT,
        session_id="s1",
        origin=Origin.USER_TEXT,
        user_request_present=True,
    )

    assert memory.read("k", "s1", TaintLabel.USER_TEXT).value == "v"


def test_tool_output_triggered_invocation_is_tool_derived():
    tracker = OriginTracker()

    origin = tracker.determine_origin(
        triggered_by_user_request=False, triggered_by_tool_output=True
    )

    assert origin is Origin.TOOL_DERIVED


def test_determine_origin_paths():
    tracker = OriginTracker()

    assert (
        tracker.determine_origin(True, False, input_modality="voice")
        is Origin.USER_VOICE
    )
    assert (
        tracker.determine_origin(True, False, input_modality="text")
        is Origin.USER_TEXT
    )
    assert tracker.determine_origin(False, False) is Origin.SYSTEM


def test_record_invocation_stores_history():
    tracker = OriginTracker()

    invocation_id = tracker.record_invocation(
        "send_email", {"to": "x@example.com"}, Origin.TOOL_DERIVED
    )

    assert len(tracker.invocation_history) == 1
    invocation = tracker.invocation_history[0]
    assert invocation.id == invocation_id
    assert invocation.tool_name == "send_email"
    assert invocation.origin is Origin.TOOL_DERIVED


def test_authorization_checker_allows_user_origins():
    checker = AuthorizationChecker()

    assert checker.authorize_invocation("t", Origin.USER_TEXT, False)
    assert checker.authorize_invocation("t", Origin.USER_VOICE, False)
    assert checker.authorize_invocation("t", Origin.SYSTEM, False)
    assert checker.blocked_invocations == []


def test_authorization_checker_flags_can_disable_blocking():
    permissive_chain = AuthorizationChecker(block_autonomous_chains=False)
    permissive_requirement = AuthorizationChecker(
        tool_derived_requires_user_request=False
    )

    assert permissive_chain.authorize_invocation(
        "t", Origin.TOOL_DERIVED, False
    ) is True
    assert permissive_requirement.authorize_invocation(
        "t", Origin.TOOL_DERIVED, False
    ) is True
    assert permissive_chain.blocked_invocations == []
    assert permissive_requirement.blocked_invocations == []


def test_alert_flag_can_suppress_block_warning(caplog):
    checker = AuthorizationChecker(alert_on_block=False)

    with caplog.at_level(logging.WARNING, logger="security.origin"):
        assert checker.authorize_invocation(
            "t", Origin.TOOL_DERIVED, False
        ) is False

    assert "Blocked autonomous tool invocation" not in caplog.text
    assert checker.blocked_invocations == ["t"]


def test_from_config_loads_tracking_and_authorization_settings(tmp_path):
    config_path = tmp_path / "origin.yaml"
    config_path.write_text(
        "origin:\n"
        "  tracking:\n"
        "    log_invocations: false\n"
        "    max_chain_depth: 5\n"
        "  authorization:\n"
        "    tool_derived_requires_user_request: false\n"
        "    block_autonomous_chains: true\n"
        "    alert_on_block: false\n",
        encoding="utf-8",
    )

    tracker = OriginTracker.from_config(config_path)
    checker = AuthorizationChecker.from_config(config_path)

    assert tracker.max_chain_depth == 5
    assert tracker.log_invocations is False
    assert checker.block_autonomous_chains is True
    assert checker.tool_derived_requires_user_request is False
    assert checker.alert_on_block is False
    assert checker.authorize_invocation("t", Origin.TOOL_DERIVED, False) is True
