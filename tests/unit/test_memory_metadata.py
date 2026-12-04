"""Tests for memory metadata, TTL retention, conflicts, and the inspector view."""

import time

from src.core.stores import MemoryStore


def _store() -> MemoryStore:
    return MemoryStore()


def test_entries_expose_source_confidence_and_taint():
    store = _store()
    store.set_memory(
        "s1",
        "city",
        "Chennai",
        source="user_message",
        confidence=0.9,
        sensitive=False,
    )

    entries = store.get_entries("s1")
    assert len(entries) == 1
    entry = entries[0]
    assert entry["key"] == "city"
    assert entry["value"] == "Chennai"
    assert entry["source"] == "user_message"
    assert entry["confidence"] == 0.9
    assert entry["taint"] == "user_text"
    assert entry["conflict"] is False
    assert entry["expired"] is False
    assert entry["updated_at_iso"]


def test_conflict_detection_keeps_previous_value():
    store = _store()
    store.set_memory("s1", "city", "Chennai")
    store.set_memory("s1", "city", "Bengaluru", source="user_correction")

    entry = store.get_entry("s1", "city")
    assert entry is not None
    assert entry["conflict"] is True
    assert entry["previous_value"] == "Chennai"
    assert entry["value"] == "Bengaluru"


def test_ttl_expiry_hides_entries_from_default_view():
    store = _store()
    store.set_memory("s1", "ephemeral", "gone soon", ttl_days=0.000001)
    time.sleep(0.2)

    assert store.get_entries("s1") == []
    visible = store.get_entries("s1", include_expired=True)
    assert len(visible) == 1
    assert visible[0]["expired"] is True
    assert store._get_memory_values("s1") == {}


def test_sensitive_flag_and_delete():
    store = _store()
    store.set_memory("s1", "card", "4111", sensitive=True)
    entry = store.get_entry("s1", "card")
    assert entry is not None and entry["sensitive"] is True

    assert store.delete_memory("s1", "card") is True
    assert store.get_entry("s1", "card") is None
    assert store.delete_memory("s1", "card") is False


def test_internal_canary_key_is_hidden_from_plain_values():
    store = _store()
    store.set_memory("s1", "__canary__:secret", "CANARY_MEM_ABCD1234")
    store.set_memory("s1", "city", "Chennai")

    assert store._get_memory_values("s1") == {"city": "Chennai"}
    keys = [entry["key"] for entry in store.get_entries("s1")]
    assert keys == ["city"]
