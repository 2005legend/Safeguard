import pytest

from security_hardening.voice.config_parser import (
    LanguageConfig,
    LanguageConfigPrettyPrinter,
    VoiceConfigParser,
)

VALID_TAMIL = """
language:
  code: ta-IN
  name: Tamil
  confidence_threshold: 0.55
"""


def test_parses_valid_tamil_configuration():
    config = VoiceConfigParser().parse(VALID_TAMIL)

    assert config == LanguageConfig(
        code="ta-IN", name="Tamil", confidence_threshold=0.55
    )


def test_pretty_prints_language_configuration():
    printer = LanguageConfigPrettyPrinter()
    output = printer.format(
        LanguageConfig(code="ta-IN", name="Tamil", confidence_threshold=0.55)
    )

    assert "language:" in output
    assert "ta-IN" in output
    assert "Tamil" in output
    assert "0.55" in output


def test_round_trip_through_printer_and_parser():
    original = LanguageConfig(
        code="hi-IN", name="Hindi", confidence_threshold=0.6
    )
    printer = LanguageConfigPrettyPrinter()
    parser = VoiceConfigParser()

    assert parser.parse(printer.format(original)) == original


def test_missing_language_key_raises_descriptive_error():
    with pytest.raises(ValueError, match="Invalid language configuration"):
        VoiceConfigParser().parse("other: value\n")


def test_missing_required_field_raises_descriptive_error():
    with pytest.raises(ValueError, match="Invalid language configuration"):
        VoiceConfigParser().parse(
            "language:\n  code: ta-IN\n  name: Tamil\n"
        )


def test_malformed_yaml_raises_descriptive_error():
    with pytest.raises(ValueError, match="Invalid language configuration"):
        VoiceConfigParser().parse("language: [unclosed\n")


def test_non_numeric_threshold_raises_descriptive_error():
    with pytest.raises(ValueError, match="Invalid language configuration"):
        VoiceConfigParser().parse(
            "language:\n  code: ta-IN\n  name: Tamil\n"
            "  confidence_threshold: high\n"
        )
