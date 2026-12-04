"""Draft-07 JSON Schemas for Safeguard YAML configurations."""

from pathlib import Path

SCHEMA_DIR = Path(__file__).resolve().parent / "schemas"

SECURITY_POLICY_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Security Policy Configuration",
    "required": ["egress_filter", "confirmation_rules", "rate_limits"],
    "properties": {
        "egress_filter": {
            "type": "object",
            "required": ["enabled", "patterns"],
            "properties": {
                "enabled": {"type": "boolean"},
                "patterns": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["name", "pattern", "replacement"],
                        "properties": {
                            "name": {"type": "string"},
                            "pattern": {"type": "string"},
                            "replacement": {"type": "string"},
                            "description": {"type": "string"},
                        },
                    },
                },
            },
        },
        "confirmation_rules": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["tool_name", "reason"],
                "properties": {
                    "tool_name": {"type": "string"},
                    "reason": {"type": "string"},
                    "timeout_seconds": {
                        "type": "integer",
                        "minimum": 10,
                        "maximum": 300,
                        "default": 60,
                    },
                },
            },
        },
        "rate_limits": {
            "type": "object",
            "required": ["requests_per_minute", "tokens_per_minute"],
            "properties": {
                "requests_per_minute": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 1000,
                },
                "tokens_per_minute": {
                    "type": "integer",
                    "minimum": 100,
                    "maximum": 100000,
                },
            },
        },
    },
}

TOOL_DEFINITIONS_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Tool Definitions",
    "required": ["tools"],
    "properties": {
        "tools": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["name", "description", "parameters"],
                "properties": {
                    "name": {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"},
                    "description": {"type": "string", "minLength": 10},
                    "parameters": {"type": "object"},
                    "dangerous": {"type": "boolean", "default": False},
                },
            },
        }
    },
}

SYSTEM_SETTINGS_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "System Settings",
    "required": ["api", "orchestrator", "logging"],
    "properties": {
        "api": {
            "type": "object",
            "required": ["host", "port"],
            "properties": {
                "host": {"type": "string", "default": "0.0.0.0"},
                "port": {
                    "type": "integer",
                    "minimum": 1024,
                    "maximum": 65535,
                    "default": 8000,
                },
                "cors_origins": {"type": "array", "items": {"type": "string"}},
            },
        },
        "orchestrator": {
            "type": "object",
            "required": ["llm_provider", "model"],
            "properties": {
                "llm_provider": {
                    "type": "string",
                    "enum": ["openai", "anthropic", "local"],
                },
                "model": {"type": "string"},
                "temperature": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 2.0,
                    "default": 0.7,
                },
            },
        },
        "logging": {
            "type": "object",
            "required": ["level", "format"],
            "properties": {
                "level": {
                    "type": "string",
                    "enum": ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
                },
                "format": {"type": "string", "enum": ["json", "text"]},
            },
        },
    },
}

MEMORY_CONFIG_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Memory Configuration",
    "required": ["storage_backend", "retention"],
    "properties": {
        "storage_backend": {
            "type": "string",
            "enum": ["sqlite", "redis", "in_memory"],
        },
        "retention": {
            "type": "object",
            "required": ["default_ttl_days"],
            "properties": {
                "default_ttl_days": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 365,
                    "default": 30,
                },
                "sensitive_ttl_days": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 90,
                    "default": 7,
                },
            },
        },
        "memory": {"type": "object"},
    },
}

AUDIO_SETTINGS_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Audio Settings",
    "required": ["speech_to_text", "supported_formats"],
    "properties": {
        "speech_to_text": {
            "type": "object",
            "required": ["provider", "model"],
            "properties": {
                "provider": {
                    "type": "string",
                    "enum": ["openai_whisper", "google_cloud", "azure", "sarvam", "browser"],
                },
                "model": {"type": "string"},
                "language": {"type": "string", "default": "en"},
            },
        },
        "supported_formats": {
            "type": "array",
            "items": {"type": "string", "enum": ["webm", "wav", "mp3", "ogg"]},
            "minItems": 1,
        },
        "max_duration_seconds": {
            "type": "integer",
            "minimum": 10,
            "maximum": 300,
            "default": 60,
        },
    },
}

INJECTION_DETECTION_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Injection Detection Configuration",
    "required": ["enabled", "patterns", "action"],
    "properties": {
        "enabled": {"type": "boolean"},
        "patterns": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["name", "pattern", "severity"],
                "properties": {
                    "name": {"type": "string"},
                    "pattern": {"type": "string"},
                    "severity": {
                        "type": "string",
                        "enum": ["low", "medium", "high", "critical"],
                    },
                    "description": {"type": "string"},
                },
            },
        },
        "action": {"type": "string", "enum": ["log", "block", "sanitize"]},
    },
}

CONFIRMATION_UI_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "title": "Confirmation UI Configuration",
    "required": ["theme", "timeout"],
    "properties": {
        "theme": {
            "type": "object",
            "required": ["primary_color", "warning_color"],
            "properties": {
                "primary_color": {"type": "string", "pattern": "^#[0-9A-Fa-f]{6}$"},
                "warning_color": {"type": "string", "pattern": "^#[0-9A-Fa-f]{6}$"},
            },
        },
        "timeout": {
            "type": "object",
            "required": ["default_seconds"],
            "properties": {
                "default_seconds": {
                    "type": "integer",
                    "minimum": 10,
                    "maximum": 300,
                },
                "show_countdown": {"type": "boolean", "default": True},
            },
        },
    },
}
