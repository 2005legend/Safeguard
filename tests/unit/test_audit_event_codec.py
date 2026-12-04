import pytest

from security_hardening.audit.event_codec import (
    AuditEvent,
    AuditEventParser,
    AuditEventSerializer,
)


@pytest.fixture
def event():
    return AuditEvent(
        timestamp="2024-01-01T00:00:00+00:00",
        event_type="tool_call",
        session_id="sess-1",
        data={"tool": "get_weather", "args": {"city": "Chennai"}},
    )


def test_serialize_includes_all_fields(event):
    payload = AuditEventSerializer().serialize(event)

    assert "2024-01-01T00:00:00+00:00" in payload
    assert "tool_call" in payload
    assert "sess-1" in payload
    assert "Chennai" in payload


def test_parse_round_trips(event):
    serializer = AuditEventSerializer()
    parser = AuditEventParser()

    assert parser.parse(serializer.serialize(event)) == event


def test_serialize_is_stable_for_nested_dicts():
    event = AuditEvent(
        timestamp="t",
        event_type="e",
        session_id="s",
        data={"b": 2, "a": {"y": 1, "x": [3, 2, 1]}},
    )
    serializer = AuditEventSerializer()

    assert serializer.serialize(event) == serializer.serialize(
        AuditEventParser().parse(serializer.serialize(event))
    )


def test_invalid_json_raises_descriptive_error():
    with pytest.raises(ValueError, match="Invalid audit event JSON"):
        AuditEventParser().parse("{nope")


def test_missing_field_raises_descriptive_error():
    with pytest.raises(ValueError, match="Invalid audit event JSON"):
        AuditEventParser().parse('{"timestamp": "t"}')


def test_non_object_data_raises_descriptive_error():
    with pytest.raises(ValueError, match="Invalid audit event JSON"):
        AuditEventParser().parse(
            '{"timestamp": "t", "event_type": "e", "session_id": "s", "data": []}'
        )
