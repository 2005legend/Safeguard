from hypothesis import given, strategies as st

from security_hardening.origin.tracker import AuthorizationChecker, OriginTracker
from security_hardening.shared import Origin

args_strategy = st.dictionaries(
    keys=st.text(alphabet="abcXYZ0123-_", max_size=6),
    values=st.text(alphabet="abcXYZ0123-_ ", max_size=10),
    max_size=3,
)


# Feature: security-hardening-fixes, Property 13: Autonomous Chain Blocking
@given(
    tool_name=st.text(alphabet="abcXYZ0123-_", min_size=1, max_size=20),
    args=args_strategy,
)
def test_property_13_autonomous_chain_blocking(tool_name, args):
    """TOOL_DERIVED without a user request is blocked; with one it is allowed.

    Validates: Requirements 7.2, 7.7
    """
    tracker = OriginTracker()
    invocation_id = tracker.record_invocation(
        tool_name, args, Origin.TOOL_DERIVED
    )
    assert invocation_id

    blocking_checker = AuthorizationChecker()
    allowed = blocking_checker.authorize_invocation(
        tool_name, Origin.TOOL_DERIVED, user_request_present=False
    )
    assert allowed is False
    assert blocking_checker.blocked_invocations == [tool_name]

    allowing_checker = AuthorizationChecker()
    assert (
        allowing_checker.authorize_invocation(
            tool_name, Origin.TOOL_DERIVED, user_request_present=True
        )
        is True
    )
    assert allowing_checker.blocked_invocations == []
