import ipaddress
import string
from urllib.parse import quote

import pytest
from hypothesis import given, strategies as st

from security_hardening.ssrf.url_parser import URLParser
from security_hardening.ssrf.validator import SSRFValidator

BLOCKED_V4 = [
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "127.0.0.0/8",
    "169.254.0.0/16",
    "100.64.0.0/10",
    "0.0.0.0/32",
]
BLOCKED_V6 = ["::1/128", "::/128", "fc00::/7", "fe80::/10"]
PRIVATE_ADDRESSES = [
    "10.0.0.5",
    "172.16.3.4",
    "192.168.1.9",
    "127.0.0.1",
    "100.64.0.9",
    "169.254.169.254",
]


def _address_from(spec, offset):
    network = ipaddress.ip_network(spec)
    return network.network_address + min(offset, network.num_addresses - 1)


# Feature: security-hardening-fixes, Property 6: SSRF IP Blocking
@given(
    spec=st.sampled_from(BLOCKED_V4),
    offset=st.integers(min_value=0, max_value=65535),
)
def test_property_6_blocks_ipv4_ranges(spec, offset):
    """Any IPv4 drawn from a blocked range is rejected.

    Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.9
    """
    address = _address_from(spec, offset)

    with pytest.raises(ValueError, match="Blocked IP range"):
        SSRFValidator().validate_url(f"http://{address}/")


@given(
    spec=st.sampled_from(BLOCKED_V6),
    offset=st.integers(min_value=0, max_value=65535),
)
def test_property_6_blocks_ipv6_ranges(spec, offset):
    """Any IPv6 drawn from a blocked range is rejected.

    Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.9
    """
    address = _address_from(spec, offset)

    with pytest.raises(ValueError, match="Blocked IP range"):
        SSRFValidator().validate_url(f"http://[{address}]/")


@given(
    spec=st.sampled_from(BLOCKED_V4),
    offset=st.integers(min_value=0, max_value=65535),
)
def test_property_6_blocks_ipv6_mapped_ipv4(spec, offset):
    """IPv6-mapped forms of blocked IPv4 addresses are rejected.

    Validates: Requirements 3.1, 3.2, 3.9
    """
    ipv4 = _address_from(spec, offset)
    mapped = ipaddress.IPv6Address(f"::ffff:{ipv4}")

    with pytest.raises(ValueError, match="Blocked IP range"):
        SSRFValidator().validate_url(f"http://[{mapped}]/")


# Feature: security-hardening-fixes, Property 7: DNS Rebinding Detection
@given(
    last_octet=st.integers(min_value=1, max_value=254),
    rebound=st.sampled_from(PRIVATE_ADDRESSES),
    changed=st.booleans(),
)
def test_property_7_dns_rebinding_at_connection(
    last_octet, rebound, changed
):
    """Changed DNS resolution is rejected; stable resolution passes.

    Validates: Requirements 3.5, 3.8
    """
    public_ip = f"203.0.113.{last_octet}"
    answers = {"rebind.example": [public_ip]}

    def resolver(hostname):
        return list(answers[hostname])

    validator = SSRFValidator(resolver=resolver)
    validator.validate_url("https://rebind.example/")

    if not changed:
        validator.validate_at_connection("rebind.example")
    else:
        answers["rebind.example"] = [rebound]
        with pytest.raises(ValueError, match="DNS rebinding"):
            validator.validate_at_connection("rebind.example")


@given(
    last_octet=st.integers(min_value=1, max_value=254),
    rebound=st.sampled_from(PRIVATE_ADDRESSES),
)
def test_property_7_dns_rebinding_on_redirect(last_octet, rebound):
    """A same-host redirect that rebinds DNS is rejected.

    Validates: Requirements 3.5, 3.8
    """
    answers = {"rebind.example": [f"203.0.113.{last_octet}"]}

    def resolver(hostname):
        return list(answers[hostname])

    validator = SSRFValidator(resolver=resolver)
    validator.validate_url("https://rebind.example/")
    answers["rebind.example"] = [rebound]

    with pytest.raises(ValueError, match="DNS rebinding"):
        validator.validate_redirect(
            "https://rebind.example/internal", "rebind.example"
        )


# Feature: security-hardening-fixes, Property 15: URL Component Extraction
@given(
    marker=st.text(
        alphabet=string.ascii_letters + string.digits,
        min_size=6,
        max_size=12,
    ),
    place=st.sampled_from(["path", "query", "fragment"]),
    encoded=st.booleans(),
)
def test_property_15_url_component_extraction(marker, place, encoded):
    """Markers in path/query/fragment are exposed in decoded components.

    Validates: Requirements 10.3, 10.4
    """
    token = quote(marker + "!", safe="") if encoded else marker + "!"

    if place == "path":
        url = f"https://example.com/{token}"
    elif place == "query":
        url = f"https://example.com/?q={token}"
    else:
        url = f"https://example.com/#{token}"

    parsed = URLParser().parse(url)

    if place == "path":
        assert marker in parsed.decoded_path
    elif place == "query":
        assert marker in parsed.decoded_query
        assert marker in parsed.query_params["q"][0]
    else:
        assert marker in parsed.decoded_fragment
