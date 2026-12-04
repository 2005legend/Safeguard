"""Complete URL component parsing for security scanning."""

from dataclasses import dataclass
from typing import Dict, List
from urllib.parse import parse_qs, unquote, urlparse


@dataclass(frozen=True)
class ParsedURL:
    scheme: str
    hostname: str
    port: int
    path: str
    query_params: Dict[str, List[str]]
    fragment: str
    decoded_path: str
    decoded_query: str
    decoded_fragment: str = ""


class URLParser:
    """Extracts every URL component (raw and decoded) for taint scanning."""

    def parse(self, url: str) -> ParsedURL:
        parsed = urlparse(url)

        try:
            port = parsed.port
        except ValueError:
            port = None
        if port is None:
            port = 443 if parsed.scheme.lower() == "https" else 80

        return ParsedURL(
            scheme=parsed.scheme,
            hostname=parsed.hostname or "",
            port=port,
            path=parsed.path,
            query_params=parse_qs(parsed.query, keep_blank_values=True),
            fragment=parsed.fragment,
            decoded_path=unquote(parsed.path),
            decoded_query=unquote(parsed.query),
            decoded_fragment=unquote(parsed.fragment),
        )
