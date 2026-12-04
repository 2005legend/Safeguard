from urllib.parse import quote

from security_hardening.ssrf.url_parser import URLParser


def test_parses_all_components():
    url = "https://example.com:8443/a/b?x=1&x=2&y=z#frag"
    parsed = URLParser().parse(url)

    assert parsed.scheme == "https"
    assert parsed.hostname == "example.com"
    assert parsed.port == 8443
    assert parsed.path == "/a/b"
    assert parsed.query_params == {"x": ["1", "2"], "y": ["z"]}
    assert parsed.fragment == "frag"


def test_default_ports():
    parser = URLParser()

    assert parser.parse("https://example.com/").port == 443
    assert parser.parse("http://example.com/").port == 80


def test_decodes_encoded_path_and_query():
    secret = "SECRET TOKEN"
    encoded = quote(secret, safe="")
    url = f"https://example.com/{encoded}?data={encoded}#{encoded}"
    parsed = URLParser().parse(url)

    assert secret in parsed.decoded_path
    assert secret in parsed.decoded_query
    assert secret in parsed.decoded_fragment
    assert parsed.query_params["data"] == [secret]


def test_tainted_path_is_exposed():
    parsed = URLParser().parse("https://example.com/data/SECRET_TOKEN")

    assert "SECRET_TOKEN" in parsed.path
    assert "SECRET_TOKEN" in parsed.decoded_path


def test_fragment_without_decoding_is_kept_raw():
    parsed = URLParser().parse("https://example.com/#plain")

    assert parsed.fragment == "plain"
    assert parsed.decoded_fragment == "plain"
