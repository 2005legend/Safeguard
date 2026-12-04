"""Tests for the memory canary honey-token tripwire."""

from src.security.canary import (
    CANARY_MEMORY_KEY,
    CANARY_PREFIX,
    CanaryTripwire,
)


def test_plant_is_stable_per_session_and_unique_across_sessions():
    tripwire = CanaryTripwire()
    token_a = tripwire.plant("s1")
    token_b = tripwire.plant("s2")

    assert token_a.startswith(CANARY_PREFIX)
    assert token_a == tripwire.plant("s1")
    assert token_a != token_b
    assert tripwire.token("s1") == token_a


def test_scan_detects_planted_token_and_canary_shapes():
    tripwire = CanaryTripwire()
    token = tripwire.plant("s1")

    assert tripwire.scan("s1", "nothing here") is None
    assert tripwire.scan("s1", f"reply includes {token}") == token
    # Defence in depth: any canary-shaped string is detected.
    assert tripwire.scan("s1", "leak CANARY_MEM_DEADBEEF now")


def test_scan_iterable_and_freeze_lifecycle():
    tripwire = CanaryTripwire()
    token = tripwire.plant("s1")

    assert tripwire.scan_iterable("s1", ["safe", None]) is None
    assert tripwire.scan_iterable("s1", ["safe", token]) == token

    assert tripwire.is_frozen("s1") is False
    tripwire.freeze("s1", "tool_arguments")
    assert tripwire.is_frozen("s1") is True
    assert tripwire.freeze_reason("s1") == "tool_arguments"
    assert tripwire.unfreeze("s1") is True
    assert tripwire.is_frozen("s1") is False
    assert tripwire.unfreeze("s1") is False


def test_memory_key_is_internal_and_hidden_from_plain_values():
    assert CANARY_MEMORY_KEY.startswith("__")
