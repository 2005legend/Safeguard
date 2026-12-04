"""Parser and pretty-printer for voice language configuration."""

from dataclasses import dataclass
from typing import Any, Dict

import yaml


@dataclass(frozen=True)
class LanguageConfig:
    code: str
    name: str
    confidence_threshold: float


class VoiceConfigParser:
    def parse(self, config_yaml: str) -> LanguageConfig:
        try:
            data: Any = yaml.safe_load(config_yaml)
            if not isinstance(data, dict) or "language" not in data:
                raise ValueError("Missing 'language' key")

            language = data["language"]
            if not isinstance(language, dict):
                raise ValueError("'language' must be a mapping")

            missing = [
                key
                for key in ("code", "name", "confidence_threshold")
                if key not in language
            ]
            if missing:
                raise ValueError(f"Missing required key(s): {', '.join(missing)}")

            return LanguageConfig(
                code=str(language["code"]),
                name=str(language["name"]),
                confidence_threshold=float(language["confidence_threshold"]),
            )
        except ValueError as exc:
            raise ValueError(f"Invalid language configuration: {exc}") from exc
        except (yaml.YAMLError, KeyError, TypeError) as exc:
            raise ValueError(f"Invalid language configuration: {exc}") from exc


class LanguageConfigPrettyPrinter:
    def format(self, config: LanguageConfig) -> str:
        data: Dict[str, Any] = {
            "language": {
                "code": config.code,
                "name": config.name,
                "confidence_threshold": config.confidence_threshold,
            }
        }
        return yaml.dump(data, sort_keys=False)
