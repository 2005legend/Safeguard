"""Outbound egress filtering with redaction and full-URL exfil scanning."""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Union
from urllib.parse import unquote, urlparse

from ..config import load_config_if_exists, load_yaml


@dataclass
class RedactionResult:
    filtered_text: str
    redactions: List[str] = field(default_factory=list)
    blocked: bool = False


class EgressFilter:
    """Scans outbound replies; redacts phone/email, blocks URL exfiltration."""

    DEFAULT_REDACTION_MARKER = "[REDACTED]"
    DEFAULT_MIN_PHONE_DIGITS = 7
    DEFAULT_MIN_SENSITIVE_VALUE_LENGTH = 4

    DATE_PATTERNS = (
        re.compile(r"\d{4}-\d{2}-\d{2}"),  # YYYY-MM-DD
        re.compile(r"\d{2}/\d{2}/\d{4}"),  # MM/DD/YYYY
        re.compile(r"\d{2}/\d{2}/\d{2}"),  # MM/DD/YY
    )

    EMAIL_PATTERN = re.compile(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
    )
    MARKDOWN_IMAGE_PATTERN = re.compile(r"!\[.*?\]\((https?://[^\)]+)\)")
    MARKDOWN_LINK_PATTERN = re.compile(r"(?<!!)\[.*?\]\((https?://[^\)]+)\)")
    BARE_URL_PATTERN = re.compile(r"https?://[^\s<>\"']+")

    _PHONE_SEPARATORS = " \t-()."
    _TRAILING_PUNCTUATION = " \t.!?,;:"

    def __init__(
        self,
        redaction_marker: str = DEFAULT_REDACTION_MARKER,
        min_phone_digits: int = DEFAULT_MIN_PHONE_DIGITS,
        min_sensitive_value_length: int = DEFAULT_MIN_SENSITIVE_VALUE_LENGTH,
        enabled: bool = True,
        phone_enabled: bool = True,
        email_enabled: bool = True,
        url_exfiltration_enabled: bool = True,
        exclude_dates: bool = True,
        exclude_currency: bool = True,
        allow_context_window: bool = True,
        scan_entire_url: bool = True,
        decode_percent_encoding: bool = True,
    ) -> None:
        self.redaction_marker = redaction_marker
        self.min_sensitive_value_length = min_sensitive_value_length
        self.enabled = enabled
        self.phone_enabled = phone_enabled
        self.email_enabled = email_enabled
        self.url_exfiltration_enabled = url_exfiltration_enabled
        self.exclude_dates = exclude_dates
        self.exclude_currency = exclude_currency
        self.allow_context_window = allow_context_window
        self.scan_entire_url = scan_entire_url
        self.decode_percent_encoding = decode_percent_encoding
        self._phone_pattern = re.compile(
            r"(?<!\d)(?:\+?\d[\s\-\.\(\)]*){%d,}(?!\d)" % min_phone_digits
        )

    @classmethod
    def from_config(
        cls, path: Optional[Union[str, Path]] = None
    ) -> "EgressFilter":
        try:
            if path is None:
                config = load_config_if_exists("egress_config.yaml")
            else:
                config = load_yaml(path)
        except Exception:  # noqa: BLE001 - config is optional
            return cls()

        try:
            filtering = config["egress"]["filtering"]
            phone = filtering.get("phone") or {}
            email = filtering.get("email") or {}
            url_exfil = filtering.get("url_exfiltration") or {}
            return cls(
                redaction_marker=filtering.get(
                    "redaction_marker", cls.DEFAULT_REDACTION_MARKER
                ),
                min_phone_digits=int(
                    phone.get("min_digits", cls.DEFAULT_MIN_PHONE_DIGITS)
                ),
                min_sensitive_value_length=int(
                    url_exfil.get(
                        "min_sensitive_value_length",
                        cls.DEFAULT_MIN_SENSITIVE_VALUE_LENGTH,
                    )
                ),
                enabled=bool(filtering.get("enabled", True)),
                phone_enabled=bool(phone.get("enabled", True)),
                email_enabled=bool(email.get("enabled", True)),
                url_exfiltration_enabled=bool(url_exfil.get("enabled", True)),
                exclude_dates=bool(phone.get("exclude_dates", True)),
                exclude_currency=bool(phone.get("exclude_currency", True)),
                allow_context_window=bool(
                    phone.get("allow_context_window", True)
                ),
                scan_entire_url=bool(url_exfil.get("scan_entire_url", True)),
                decode_percent_encoding=bool(
                    url_exfil.get("decode_percent_encoding", True)
                ),
            )
        except (KeyError, TypeError, ValueError):
            return cls()

    # ------------------------------------------------------------------ API

    def filter_response(
        self,
        response: str,
        context_window: Optional[str] = None,
        memory_values: Optional[Dict[str, str]] = None,
    ) -> RedactionResult:
        if not self.enabled:
            return RedactionResult(filtered_text=response, redactions=[], blocked=False)

        redactions: List[str] = []

        if self.url_exfiltration_enabled:
            url_result = self._filter_urls(response, memory_values or {})
            if url_result.blocked:
                return RedactionResult(
                    filtered_text="",
                    redactions=redactions + url_result.redactions,
                    blocked=True,
                )
            redactions.extend(url_result.redactions)

        filtered = response
        if self.phone_enabled:
            filtered = self._filter_phones(filtered, context_window, redactions)
        if self.email_enabled:
            filtered = self._filter_emails(filtered, context_window, redactions)

        return RedactionResult(
            filtered_text=filtered, redactions=redactions, blocked=False
        )

    # ----------------------------------------------------------- internals

    def _filter_phones(
        self,
        text: str,
        context_window: Optional[str],
        redactions: List[str],
    ) -> str:
        context = (
            self._normalize(context_window or "")
            if self.allow_context_window
            else ""
        )

        def replace(match: "re.Match[str]") -> str:
            raw = match.group(0)
            phone = raw.strip(self._TRAILING_PUNCTUATION)
            if not phone:
                return raw

            # Dates and currency amounts are not phone numbers.
            if self.exclude_dates and any(
                pattern.fullmatch(phone) for pattern in self.DATE_PATTERNS
            ):
                return raw
            if (
                self.exclude_currency
                and match.start() > 0
                and text[match.start() - 1] == "$"
            ):
                return raw

            # Plain digit runs are account/order identifiers, not phone
            # numbers, so they are allowed through.
            if phone.isdigit():
                return raw

            if context and self._normalize(phone) in context:
                return raw

            redactions.append(f"phone:{phone}")
            trailing = raw[len(phone):]
            return self.redaction_marker + trailing

        return self._phone_pattern.sub(replace, text)

    def _filter_emails(
        self,
        text: str,
        context_window: Optional[str],
        redactions: List[str],
    ) -> str:
        context = (
            self._normalize(context_window or "")
            if self.allow_context_window
            else ""
        )

        def replace(match: "re.Match[str]") -> str:
            email = match.group(0)
            if context and self._normalize(email) in context:
                return email
            redactions.append(f"email:{email}")
            return self.redaction_marker

        return self.EMAIL_PATTERN.sub(replace, text)

    def _filter_urls(
        self, text: str, memory_values: Dict[str, str]
    ) -> RedactionResult:
        redactions: List[str] = []

        for pattern in (self.MARKDOWN_IMAGE_PATTERN, self.MARKDOWN_LINK_PATTERN):
            for match in pattern.finditer(text):
                url = match.group(1)
                if self._url_contains_sensitive_data(url, memory_values):
                    redactions.append(f"url_exfiltration:{url}")
                    return RedactionResult("", redactions, blocked=True)

        for match in self.BARE_URL_PATTERN.finditer(text):
            url = match.group(0).rstrip(".,;:!?)]}>\"'")
            if self._url_contains_sensitive_data(url, memory_values):
                redactions.append(f"url_exfiltration:{url}")
                return RedactionResult("", redactions, blocked=True)

        return RedactionResult(text, redactions, blocked=False)

    def _url_contains_sensitive_data(
        self, url: str, memory_values: Dict[str, str]
    ) -> bool:
        scan_target = url
        if not self.scan_entire_url:
            # Legacy behaviour: only query parameters were inspected.
            scan_target = urlparse(url).query

        # Decode percent-encoding so tainted data cannot hide in any component.
        if self.decode_percent_encoding:
            scan_target = unquote(scan_target)
        decoded_url = scan_target.lower()

        for value in memory_values.values():
            if not value:
                continue
            if len(value) < self.min_sensitive_value_length:
                continue
            if value.lower() in decoded_url:
                return True

        return False

    @staticmethod
    def _normalize(text: str) -> str:
        return " ".join(text.lower().split())
