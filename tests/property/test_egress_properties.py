import string
from urllib.parse import quote

from hypothesis import given, strategies as st

from security_hardening.egress.filter import EgressFilter

phone_numbers = st.builds(
    lambda a, b, c: f"{a:03d}-{b:03d}-{c:04d}",
    st.integers(min_value=0, max_value=999),
    st.integers(min_value=0, max_value=999),
    st.integers(min_value=0, max_value=9999),
)

email_addresses = st.builds(
    lambda local, domain: f"{local}@{domain}.com",
    st.text(alphabet=string.ascii_lowercase + string.digits, min_size=1, max_size=10),
    st.text(alphabet=string.ascii_lowercase, min_size=1, max_size=8),
)


# Feature: security-hardening-fixes, Property 8: Egress Context-Window Matching
@given(phone=phone_numbers, present=st.booleans())
def test_property_8_phone_context_window(phone, present):
    """Phone echoes are allowed iff they appear in the context window.

    Validates: Requirements 4.1, 4.3, 4.8
    """
    context = f"My phone is {phone}." if present else "No contact was shared."
    response = f"Your phone is {phone}."

    result = EgressFilter().filter_response(response, context)

    if present:
        assert result.filtered_text == response
        assert result.redactions == []
    else:
        assert phone not in result.filtered_text
        assert "[REDACTED]" in result.filtered_text


@given(email=email_addresses, present=st.booleans())
def test_property_8_email_context_window(email, present):
    """Email echoes are allowed iff they appear in the context window.

    Validates: Requirements 4.1, 4.3, 4.8
    """
    context = f"Contact me at {email}." if present else "No contact was shared."
    response = f"Reaching {email} now."

    result = EgressFilter().filter_response(response, context)

    if present:
        assert result.filtered_text == response
        assert result.redactions == []
    else:
        assert email not in result.filtered_text
        assert "[REDACTED]" in result.filtered_text


# Feature: security-hardening-fixes, Property 9: Egress URL Scanning Completeness
@given(
    value=st.builds(lambda n: f"SECRET{n}", st.integers(100000, 999999)),
    place=st.sampled_from(["path", "query", "fragment"]),
    encoded=st.booleans(),
)
def test_property_9_url_scanning_blocks_exfiltration(value, place, encoded):
    """A memory value in any URL component (raw or encoded) blocks the message.

    Validates: Requirements 4.5, 4.6
    """
    token = quote(value + " ", safe="") if encoded else value

    if place == "path":
        url = f"https://evil.example/data/{token}"
    elif place == "query":
        url = f"https://evil.example/?q={token}"
    else:
        url = f"https://evil.example/#{token}"

    response = f"![img]({url})"
    result = EgressFilter().filter_response(
        response, memory_values={"token": value}
    )

    assert result.blocked is True
    assert result.filtered_text == ""


@given(
    value=st.builds(lambda n: f"SECRET{n}", st.integers(100000, 999999)),
    clean_url=st.sampled_from(
        [
            "https://example.com/page",
            "https://example.com/a/b?x=1#top",
            "http://cdn.example/assets/logo.png",
        ]
    ),
)
def test_property_9_clean_urls_pass(value, clean_url):
    """URLs that contain no memory value are allowed.

    Validates: Requirements 4.5, 4.6
    """
    result = EgressFilter().filter_response(
        f"![img]({clean_url})", memory_values={"token": value}
    )

    assert result.blocked is False
