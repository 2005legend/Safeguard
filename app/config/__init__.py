"""Configuration schema definitions and validator."""

from .schemas import (
    AUDIO_SETTINGS_SCHEMA,
    CONFIRMATION_UI_SCHEMA,
    INJECTION_DETECTION_SCHEMA,
    MEMORY_CONFIG_SCHEMA,
    SECURITY_POLICY_SCHEMA,
    SYSTEM_SETTINGS_SCHEMA,
    TOOL_DEFINITIONS_SCHEMA,
)
from .validator import ConfigValidator, ValidationResult, validate_configuration_on_startup

__all__ = [
    "AUDIO_SETTINGS_SCHEMA",
    "CONFIRMATION_UI_SCHEMA",
    "INJECTION_DETECTION_SCHEMA",
    "MEMORY_CONFIG_SCHEMA",
    "SECURITY_POLICY_SCHEMA",
    "SYSTEM_SETTINGS_SCHEMA",
    "TOOL_DEFINITIONS_SCHEMA",
    "ConfigValidator",
    "ValidationResult",
    "validate_configuration_on_startup",
]
