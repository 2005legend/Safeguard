import json

import pytest

from security_hardening.memory.serializer import (
    EncryptedMemoryEntry,
    MemoryParser,
    MemorySerializer,
)


@pytest.fixture
def entry():
    return EncryptedMemoryEntry(
        key="contact",
        ciphertext="Y2lwaGVydGV4dA==",
        nonce="bm9uY2U=",
        tag="dGFn",
        session_id="sess-1",
        encryption_key_id=1,
    )


def test_serialize_contains_all_fields(entry):
    payload = json.loads(MemorySerializer().serialize(entry))

    assert payload == {
        "key": "contact",
        "ciphertext": "Y2lwaGVydGV4dA==",
        "nonce": "bm9uY2U=",
        "tag": "dGFn",
        "session_id": "sess-1",
        "encryption_key_id": 1,
    }


def test_parse_round_trips(entry):
    serializer = MemorySerializer()
    parser = MemoryParser()

    assert parser.parse(serializer.serialize(entry)) == entry


def test_invalid_json_raises_descriptive_error():
    with pytest.raises(ValueError, match="Invalid memory entry JSON"):
        MemoryParser().parse("{not json")


def test_missing_field_raises_descriptive_error():
    with pytest.raises(ValueError, match="Invalid memory entry JSON"):
        MemoryParser().parse('{"key": "k"}')


def test_non_object_json_raises_descriptive_error():
    with pytest.raises(ValueError, match="Invalid memory entry JSON"):
        MemoryParser().parse("[]")
