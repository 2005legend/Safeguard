import sqlite3
import uuid

from hypothesis import given, strategies as st

from security_hardening.audit.chain import AuditChain
from security_hardening.audit.event_codec import (
    AuditEvent,
    AuditEventParser,
    AuditEventSerializer,
)

HMAC_KEY = b"k" * 32
MUTABLE_FIELDS = ["timestamp", "event_type", "session_id", "data_blob"]


def _build_chain(db_path, length):
    chain = AuditChain(db_path, hmac_key=HMAC_KEY)
    for index in range(length):
        chain.append("tool_call", "s1", {"index": index})
    return chain


# Feature: security-hardening-fixes, Property 10: Audit Chain Tamper Detection
@given(
    length=st.integers(min_value=1, max_value=4),
    offset=st.integers(min_value=0, max_value=3),
    field=st.sampled_from(MUTABLE_FIELDS),
    replacement=st.text(
        alphabet="abcXYZ0123-_", min_size=1, max_size=10
    ),
)
def test_property_10_tamper_detection(
    tmp_path, length, offset, field, replacement
):
    """Mutating any field of any entry breaks chain verification.

    Validates: Requirements 5.1, 5.2, 5.8
    """
    db_path = str(tmp_path / f"audit-{uuid.uuid4().hex}.db")
    chain = _build_chain(db_path, length)

    entry_index = offset % length
    conn = sqlite3.connect(db_path)
    try:
        entry_id = conn.execute(
            "SELECT id FROM audit_log ORDER BY id LIMIT 1 OFFSET ?",
            (entry_index,),
        ).fetchone()[0]
        conn.execute(
            f"UPDATE audit_log SET {field} = ? WHERE id = ?",
            (f"TAMPERED-{replacement}", entry_id),
        )
        conn.commit()
    finally:
        conn.close()

    assert chain.verify_chain() is False


# Feature: security-hardening-fixes, Property 11: Audit Tail Deletion Detection
@given(
    length=st.integers(min_value=1, max_value=6),
    requested=st.integers(min_value=1, max_value=6),
)
def test_property_11_tail_deletion_detection(tmp_path, length, requested):
    """Deleting any positive number of trailing entries breaks verification.

    Validates: Requirements 5.3
    """
    delete_count = min(requested, length)
    db_path = str(tmp_path / f"audit-{uuid.uuid4().hex}.db")
    chain = _build_chain(db_path, length)

    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "DELETE FROM audit_log WHERE id IN "
            "(SELECT id FROM audit_log ORDER BY id DESC LIMIT ?)",
            (delete_count,),
        )
        conn.commit()
    finally:
        conn.close()

    assert chain.verify_chain() is False


simple_values = st.recursive(
    st.one_of(
        st.none(),
        st.booleans(),
        st.integers(min_value=-1000, max_value=1000),
        st.text(alphabet="abcXYZ0123-_ ", max_size=10),
    ),
    lambda children: st.lists(children, max_size=3)
    | st.dictionaries(
        keys=st.text(alphabet="abcXYZ0123-_", max_size=6),
        values=children,
        max_size=3,
    ),
    max_leaves=6,
)


# Feature: security-hardening-fixes, Property 16: Audit Event Round-Trip
@given(
    timestamp=st.text(alphabet="abcXYZ0123-:+.T", max_size=30),
    event_type=st.text(alphabet="abcXYZ0123-_", max_size=15),
    session_id=st.text(alphabet="abcXYZ0123-_", max_size=15),
    data=st.dictionaries(
        keys=st.text(alphabet="abcXYZ0123-_", max_size=6),
        values=simple_values,
        max_size=3,
    ),
)
def test_property_16_audit_event_round_trip(
    timestamp, event_type, session_id, data
):
    """Serialize -> parse -> serialize is byte-identical for audit events.

    Validates: Requirements 11.4
    """
    event = AuditEvent(
        timestamp=timestamp,
        event_type=event_type,
        session_id=session_id,
        data=data,
    )
    serializer = AuditEventSerializer()
    parser = AuditEventParser()

    serialized = serializer.serialize(event)
    reparsed = parser.parse(serialized)

    assert reparsed == event
    assert serializer.serialize(reparsed) == serialized
