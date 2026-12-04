import uuid

import pytest
from hypothesis import given, strategies as st

from security_hardening.memory.gate import ProvenanceGate
from security_hardening.memory.serializer import (
    EncryptedMemoryEntry,
    MemoryParser,
    MemorySerializer,
)
from security_hardening.memory.system import MemorySystem, SecurityError
from security_hardening.shared import TaintLabel

KEY = b"m" * 32
TAINTS = list(TaintLabel)


# Feature: security-hardening-fixes, Property 4: AAD Binding Completeness
@given(
    session_id=st.text(alphabet="abcXYZ0123-", min_size=1, max_size=12),
    taint=st.sampled_from(TAINTS),
    encryption_key_id=st.integers(min_value=1, max_value=5),
)
def test_property_4_aad_binding(tmp_path, session_id, taint, encryption_key_id):
    """A write/read preserves the value only with the matching taint; any
    mismatched taint fails AAD verification.

    Validates: Requirements 2.4, 2.6, 2.7
    """
    memory = MemorySystem(
        str(tmp_path / "memory.db"),
        encryption_key=KEY,
        encryption_key_id=encryption_key_id,
    )
    key = f"k-{uuid.uuid4().hex}"
    value = f"value-{uuid.uuid4().hex}"

    memory.write("system", key, value, taint, session_id)

    assert memory.read(key, session_id, taint).value == value

    mismatched = next(label for label in TAINTS if label is not taint)
    with pytest.raises(SecurityError, match="AAD verification failed"):
        memory.read(key, session_id, mismatched)


# Feature: security-hardening-fixes, Property 5: Provenance Enforcement
@given(
    caller=st.sampled_from(
        ["user_input_handler", "tool_executor", "system", "unknown"]
    ),
    taint=st.sampled_from(TAINTS),
)
def test_property_5_provenance_enforcement(tmp_path, caller, taint):
    """A write is allowed exactly when the authority map lists the taint.

    Validates: Requirements 2.1, 2.2, 2.9
    """
    gate = ProvenanceGate.from_config()
    expected_authorized = taint in gate.write_authority.get(caller, [])
    assert gate.authorize_write(caller, taint) is expected_authorized

    memory = MemorySystem(
        str(tmp_path / "memory.db"),
        provenance_gate=gate,
        encryption_key=KEY,
    )
    key = f"k-{uuid.uuid4().hex}"

    if expected_authorized:
        memory.write(caller, key, "value", taint, "s1")
        assert memory.read(key, "s1", taint).value == "value"
    else:
        with pytest.raises(PermissionError):
            memory.write(caller, key, "value", taint, "s1")


@st.composite
def memory_entries(draw):
    return EncryptedMemoryEntry(
        key=draw(st.text(alphabet="abcXYZ0123-_", max_size=12)),
        ciphertext=draw(st.text(alphabet="abcXYZ0123+/=", max_size=32)),
        nonce=draw(st.text(alphabet="abcXYZ0123+/=", max_size=16)),
        tag=draw(st.text(alphabet="abcXYZ0123+/=", max_size=24)),
        session_id=draw(st.text(alphabet="abcXYZ0123-_", max_size=12)),
        encryption_key_id=draw(st.integers(min_value=0, max_value=1000)),
    )


# Feature: security-hardening-fixes, Property 14: Memory Entry Round-Trip
@given(entry=memory_entries())
def test_property_14_memory_entry_round_trip(entry):
    """Serialize -> parse -> serialize is byte-identical.

    Validates: Requirements 9.4
    """
    serializer = MemorySerializer()
    parser = MemoryParser()

    serialized = serializer.serialize(entry)
    reparsed = parser.parse(serialized)

    assert reparsed == entry
    assert serializer.serialize(reparsed) == serialized
