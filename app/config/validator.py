"""YAML configuration validator against JSON Schemas (Draft-07)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

import yaml
from jsonschema import Draft7Validator

from .schemas import (
    AUDIO_SETTINGS_SCHEMA,
    CONFIRMATION_UI_SCHEMA,
    INJECTION_DETECTION_SCHEMA,
    MEMORY_CONFIG_SCHEMA,
    SECURITY_POLICY_SCHEMA,
    SYSTEM_SETTINGS_SCHEMA,
    TOOL_DEFINITIONS_SCHEMA,
)

logger = logging.getLogger("safeguard.config_validator")


@dataclass
class ValidationResult:
    is_valid: bool
    errors: List[str]
    warnings: List[str]


class ConfigValidator:
    """Validates YAML configuration files against Draft-07 JSON Schemas."""

    def __init__(self, config_dir: Path) -> None:
        self.config_dir = Path(config_dir)
        self.schema_map: Dict[str, Dict[str, Any]] = {
            "security_policy.yaml": SECURITY_POLICY_SCHEMA,
            "tool_definitions.yaml": TOOL_DEFINITIONS_SCHEMA,
            "system_settings.yaml": SYSTEM_SETTINGS_SCHEMA,
            "memory_config.yaml": MEMORY_CONFIG_SCHEMA,
            "audio_settings.yaml": AUDIO_SETTINGS_SCHEMA,
            "injection_detection.yaml": INJECTION_DETECTION_SCHEMA,
            "confirmation_ui.yaml": CONFIRMATION_UI_SCHEMA,
        }

    def validate_file(self, filename: str) -> ValidationResult:
        filepath = self.config_dir / filename
        schema = self.schema_map.get(filename)
        if schema is None:
            return ValidationResult(
                is_valid=False,
                errors=[f"No schema defined for {filename}"],
                warnings=[],
            )

        try:
            with open(filepath, "r", encoding="utf-8") as handle:
                config_data = yaml.safe_load(handle)
        except FileNotFoundError:
            return ValidationResult(
                is_valid=False,
                errors=[f"Config file not found: {filepath}"],
                warnings=[],
            )
        except yaml.YAMLError as exc:
            return ValidationResult(
                is_valid=False,
                errors=[f"YAML parsing error in {filename}: {exc}"],
                warnings=[],
            )

        errors: List[str] = []
        warnings: List[str] = []
        try:
            validator = Draft7Validator(schema)
            validation_errors = sorted(validator.iter_errors(config_data), key=str)
            for error in validation_errors:
                path = (
                    ".".join(str(p) for p in error.absolute_path)
                    if error.absolute_path
                    else "root"
                )
                errors.append(
                    f"[{filename}] Validation error at '{path}': {error.message}"
                )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"[{filename}] Validation exception: {exc}")

        return ValidationResult(
            is_valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
        )

    def validate_all_configs(self) -> ValidationResult:
        all_errors: List[str] = []
        all_warnings: List[str] = []
        for filename in self.schema_map:
            res = self.validate_file(filename)
            all_errors.extend(res.errors)
            all_warnings.extend(res.warnings)
        return ValidationResult(
            is_valid=len(all_errors) == 0,
            errors=all_errors,
            warnings=all_warnings,
        )

    def validate_and_load(self, filename: str) -> Dict[str, Any]:
        result = self.validate_file(filename)
        if not result.is_valid:
            raise ValueError(
                "Configuration validation failed:\n" + "\n".join(result.errors)
            )
        with open(self.config_dir / filename, "r", encoding="utf-8") as handle:
            return yaml.safe_load(handle)


def validate_configuration_on_startup(config_dir: Path) -> None:
    """Validate all YAML configs at startup; exit with code 1 on failure."""
    logger.info("Validating configuration files in %s...", config_dir)
    validator = ConfigValidator(config_dir)
    result = validator.validate_all_configs()
    for warning in result.warnings:
        logger.warning(warning)
    if not result.is_valid:
        logger.critical("Configuration validation failed:")
        for error in result.errors:
            logger.critical("  %s", error)
        raise SystemExit(1)
    logger.info("Configuration validation passed.")
