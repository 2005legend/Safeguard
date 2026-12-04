"""SSRF validator: blocks private/internal ranges and DNS rebinding."""

import ipaddress
import socket
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Iterable, List, Optional, Sequence, Set, Union
from urllib.parse import urlparse

from ..config import load_config_if_exists, load_yaml

Resolver = Callable[[str], Iterable[str]]


class SSRFViolation(Enum):
    BLOCKED_IP_RANGE = "blocked_ip_range"
    BLOCKED_PORT = "blocked_port"
    BLOCKED_SCHEME = "blocked_scheme"
    BLOCKED_HOST = "blocked_host"
    DNS_REBINDING = "dns_rebinding"
    RESOLUTION_FAILURE = "resolution_failure"


def _default_resolver(hostname: str) -> List[str]:
    infos = socket.getaddrinfo(
        hostname, None, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM
    )
    return sorted({str(info[4][0]) for info in infos})


class SSRFValidator:
    """Validates URLs against private networks, unsafe ports, and rebinding."""

    DEFAULT_BLOCKED_RANGES = (
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "100.64.0.0/10",
        "0.0.0.0/32",
        "::1/128",
        "::/128",
        "fc00::/7",
        "fe80::/10",
    )
    DEFAULT_ALLOWED_PORTS: Set[int] = {80, 443}
    DEFAULT_ALLOWED_SCHEMES: Set[str] = {"http", "https"}

    # Names used by the design document / external consumers.
    BLOCKED_IP_RANGES = DEFAULT_BLOCKED_RANGES
    ALLOWED_PORTS = DEFAULT_ALLOWED_PORTS
    ALLOWED_SCHEMES = DEFAULT_ALLOWED_SCHEMES

    def __init__(
        self,
        resolver: Optional[Resolver] = None,
        blocked_networks: Optional[Sequence[Any]] = None,
        allowed_ports: Optional[Iterable[int]] = None,
        allowed_schemes: Optional[Iterable[str]] = None,
        allowed_hostnames: Optional[Iterable[str]] = None,
    ) -> None:
        self._resolver: Resolver = resolver or _default_resolver
        self.blocked_networks = [
            network
            if isinstance(network, (ipaddress.IPv4Network, ipaddress.IPv6Network))
            else ipaddress.ip_network(network)
            for network in (blocked_networks or self.DEFAULT_BLOCKED_RANGES)
        ]
        self.allowed_ports = set(
            self.DEFAULT_ALLOWED_PORTS if allowed_ports is None else allowed_ports
        )
        self.allowed_schemes = {
            scheme.lower()
            for scheme in (
                self.DEFAULT_ALLOWED_SCHEMES
                if allowed_schemes is None
                else allowed_schemes
            )
        }
        self.allowed_hostnames: Optional[Set[str]] = (
            {hostname.lower() for hostname in allowed_hostnames}
            if allowed_hostnames is not None
            else None
        )
        self.dns_cache: dict = {}

    @classmethod
    def from_config(
        cls, path: Optional[Union[str, Path]] = None
    ) -> "SSRFValidator":
        try:
            if path is None:
                config = load_config_if_exists("ssrf_config.yaml")
            else:
                config = load_yaml(path)
        except Exception:  # noqa: BLE001 - config is optional
            return cls()

        try:
            validation = config["ssrf"]["validation"]
            return cls(
                blocked_networks=validation["blocked_ip_ranges"],
                allowed_ports=validation["allowed_ports"],
                allowed_schemes=validation["allowed_schemes"],
                allowed_hostnames=validation.get("allowed_hosts"),
            )
        except (KeyError, TypeError, ValueError):
            return cls()

    # ------------------------------------------------------------------ API

    def validate_url(self, url: str) -> None:
        """Validate a URL before it is fetched."""
        parsed = urlparse(url)
        hostname = self._validate_scheme_and_port(parsed)
        self._check_hostname(hostname)
        resolved_ips = self._resolve_hostname(hostname)
        self._check_ips(resolved_ips, hostname)
        self.dns_cache[hostname.lower()] = set(resolved_ips)

    def validate_redirect(self, location: str, original_hostname: str) -> None:
        """Validate a redirect target and detect DNS rebinding of its origin."""
        parsed = urlparse(location)
        hostname = self._validate_scheme_and_port(parsed)
        self._check_hostname(hostname)
        new_ips = self._resolve_hostname(hostname)

        original_key = (original_hostname or "").lower()
        if hostname.lower() == original_key:
            cached_ips = self.dns_cache.get(original_key)
            if cached_ips is not None and set(cached_ips) != set(new_ips):
                raise ValueError(
                    f"DNS rebinding detected: {hostname} resolved to "
                    f"{sorted(cached_ips)} initially, but now resolves to "
                    f"{sorted(new_ips)} "
                    f"(violation: {SSRFViolation.DNS_REBINDING.value})"
                )

        self._check_ips(new_ips, hostname)
        self.dns_cache[hostname.lower()] = set(new_ips)

    def validate_at_connection(self, hostname: str) -> None:
        """Re-resolve and re-check IPs immediately before connecting."""
        if not hostname:
            raise ValueError("Invalid URL: missing hostname")

        key = hostname.lower()
        self._check_hostname(hostname)
        current_ips = self._resolve_hostname(hostname)
        expected_ips = self.dns_cache.get(key)
        if expected_ips is not None and set(expected_ips) != set(current_ips):
            raise ValueError(
                f"DNS rebinding detected at connection time: {hostname} changed "
                f"from {sorted(expected_ips)} to {sorted(current_ips)} "
                f"(violation: {SSRFViolation.DNS_REBINDING.value})"
            )

        self._check_ips(current_ips, hostname)
        self.dns_cache[key] = set(current_ips)

    # ----------------------------------------------------------- internals

    def _validate_scheme_and_port(self, parsed) -> str:
        scheme = (parsed.scheme or "").lower()
        if scheme not in self.allowed_schemes:
            raise ValueError(
                f"Blocked scheme: {parsed.scheme!r} "
                f"(violation: {SSRFViolation.BLOCKED_SCHEME.value})"
            )

        try:
            port = parsed.port
        except ValueError as exc:
            raise ValueError(
                f"Blocked port: invalid port "
                f"(violation: {SSRFViolation.BLOCKED_PORT.value})"
            ) from exc
        if port is None:
            port = 443 if scheme == "https" else 80
        if port not in self.allowed_ports:
            raise ValueError(
                f"Blocked port: {port} "
                f"(violation: {SSRFViolation.BLOCKED_PORT.value})"
            )

        hostname = parsed.hostname
        if not hostname:
            raise ValueError("Invalid URL: missing hostname")
        return hostname

    def _resolve_hostname(self, hostname: str) -> List[str]:
        # IP literals (including bracketed IPv6 handed over by urlparse) never
        # hit DNS, so blocked literals are rejected deterministically.
        host = hostname.strip()
        if host.startswith("[") and host.endswith("]"):
            host = host[1:-1]
        try:
            return [str(ipaddress.ip_address(host))]
        except ValueError:
            pass

        try:
            ips = {str(ipaddress.ip_address(str(ip))) for ip in self._resolver(host)}
        except Exception as exc:  # noqa: BLE001 - normalize any resolver failure
            raise ValueError(
                f"DNS resolution failed for {hostname}: {exc} "
                f"(violation: {SSRFViolation.RESOLUTION_FAILURE.value})"
            ) from exc

        if not ips:
            raise ValueError(
                f"DNS resolution failed for {hostname}: no addresses returned "
                f"(violation: {SSRFViolation.RESOLUTION_FAILURE.value})"
            )
        return sorted(ips)

    def _check_ips(self, ips: Iterable[str], hostname: str) -> None:
        for ip_str in ips:
            ip = ipaddress.ip_address(ip_str)

            mapped = getattr(ip, "ipv4_mapped", None)
            if mapped is not None:
                self._check_single_ip(mapped, hostname)

            self._check_single_ip(ip, hostname)

    def _check_hostname(self, hostname: str) -> None:
        """Enforce the URL allowlist when one is configured."""
        if self.allowed_hostnames is None:
            return
        if hostname.lower() not in self.allowed_hostnames:
            raise ValueError(
                f"Blocked host: {hostname} is not in the allowed host list "
                f"(violation: {SSRFViolation.BLOCKED_HOST.value})"
            )

    def _check_single_ip(self, ip, hostname: str) -> None:
        for blocked_range in self.blocked_networks:
            if ip in blocked_range:
                raise ValueError(
                    f"Blocked IP range: {hostname} resolved to {ip} which is in "
                    f"{blocked_range} "
                    f"(violation: {SSRFViolation.BLOCKED_IP_RANGE.value})"
                )
