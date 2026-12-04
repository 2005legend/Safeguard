import socket

import pytest

from security_hardening.ssrf.validator import SSRFValidator


def make_validator(answers):
    def resolver(hostname):
        answer = answers[hostname]
        if isinstance(answer, Exception):
            raise answer
        return list(answer)

    return SSRFValidator(resolver=resolver)


@pytest.mark.parametrize(
    "url",
    [
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:169.254.169.254]/latest/meta-data",
        "http://0.0.0.0/",
        "http://[::]/",
        "http://100.64.0.1/",
        "http://10.0.0.1/",
        "http://172.16.0.1/",
        "http://192.168.1.1/",
        "http://127.0.0.1/",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/",
        "http://[fe80::1]/",
        "http://[fc00::1]/",
    ],
)
def test_blocked_literal_addresses(url):
    with pytest.raises(ValueError, match="Blocked IP range"):
        SSRFValidator().validate_url(url)


def test_blocked_cgnat_range():
    with pytest.raises(ValueError, match="Blocked IP range"):
        SSRFValidator().validate_url("http://100.64.0.1/")


def test_blocked_hostname_resolution():
    validator = make_validator({"internal.example": ["10.1.2.3"]})

    with pytest.raises(ValueError, match="Blocked IP range"):
        validator.validate_url("http://internal.example/")


def test_blocked_ipv6_mapped_hostname_resolution():
    validator = make_validator({"metadata.example": ["::ffff:169.254.169.254"]})

    with pytest.raises(ValueError, match="Blocked IP range"):
        validator.validate_url("http://metadata.example/")


def test_blocked_port_rejected():
    validator = make_validator({"public.example": ["203.0.113.5"]})

    with pytest.raises(ValueError, match="Blocked port"):
        validator.validate_url("http://public.example:8080/")


def test_allowed_ports_pass():
    validator = make_validator({"public.example": ["203.0.113.5"]})

    validator.validate_url("http://public.example/")
    validator.validate_url("https://public.example/")


def test_blocked_scheme_rejected():
    with pytest.raises(ValueError, match="Blocked scheme"):
        SSRFValidator().validate_url("file:///etc/passwd")


def test_public_ip_on_443_passes():
    validator = make_validator({"public.example": ["203.0.113.5"]})

    validator.validate_url("https://public.example/path")


def test_resolution_failure_is_reported():
    validator = make_validator(
        {"broken.example": socket.gaierror("no such host")}
    )

    with pytest.raises(ValueError, match="DNS resolution failed"):
        validator.validate_url("http://broken.example/")


def test_dns_rebinding_detected_on_redirect():
    answers = {"evil.example": ["203.0.113.5"]}
    validator = make_validator(answers)

    validator.validate_url("http://evil.example/")
    answers["evil.example"] = ["169.254.169.254"]

    with pytest.raises(ValueError, match="DNS rebinding"):
        validator.validate_redirect("http://evil.example/internal", "evil.example")


def test_dns_rebinding_detected_at_connection():
    answers = {"evil.example": ["203.0.113.5"]}
    validator = make_validator(answers)

    validator.validate_url("http://evil.example/")
    answers["evil.example"] = ["10.0.0.5"]

    with pytest.raises(ValueError, match="DNS rebinding"):
        validator.validate_at_connection("evil.example")


def test_stable_dns_passes_at_connection():
    validator = make_validator({"public.example": ["203.0.113.5"]})

    validator.validate_url("https://public.example/")
    validator.validate_at_connection("public.example")
    validator.validate_redirect("https://public.example/next", "public.example")


def test_redirect_to_new_public_host_passes():
    validator = make_validator(
        {
            "public.example": ["203.0.113.5"],
            "other.example": ["203.0.113.6"],
        }
    )

    validator.validate_url("https://public.example/")
    validator.validate_redirect("https://other.example/next", "public.example")


def test_hostname_allowlist_blocks_unlisted_host():
    validator = SSRFValidator(
        resolver=lambda hostname: ["203.0.113.5"],
        allowed_hostnames=["allowed.example"],
    )

    validator.validate_url("https://allowed.example/path")

    with pytest.raises(ValueError, match="Blocked host"):
        validator.validate_url("https://other.example/path")


def test_hostname_allowlist_is_case_insensitive():
    validator = SSRFValidator(
        resolver=lambda hostname: ["203.0.113.5"],
        allowed_hostnames=["Allowed.Example"],
    )

    validator.validate_url("https://allowed.example/path")


def test_redirect_to_unlisted_host_is_blocked():
    validator = SSRFValidator(
        resolver=lambda hostname: ["203.0.113.5"],
        allowed_hostnames=["allowed.example"],
    )
    validator.validate_url("https://allowed.example/")

    with pytest.raises(ValueError, match="Blocked host"):
        validator.validate_redirect(
            "https://other.example/next", "allowed.example"
        )


def test_connection_rechecks_hostname_allowlist():
    validator = SSRFValidator(
        resolver=lambda hostname: ["203.0.113.5"],
        allowed_hostnames=["allowed.example"],
    )

    with pytest.raises(ValueError, match="Blocked host"):
        validator.validate_at_connection("other.example")


def test_no_allowlist_allows_any_public_host():
    validator = make_validator({"anything.example": ["203.0.113.5"]})

    validator.validate_url("https://anything.example/")


def test_allowlist_is_loaded_from_config(tmp_path):
    config_path = tmp_path / "ssrf.yaml"
    config_path.write_text(
        """
ssrf:
  validation:
    allowed_schemes: [http, https]
    allowed_ports: [80, 443]
    blocked_ip_ranges: [10.0.0.0/8]
    allowed_hosts: [allowed.example]
""",
        encoding="utf-8",
    )

    validator = SSRFValidator.from_config(config_path)

    assert validator.allowed_hostnames == {"allowed.example"}
