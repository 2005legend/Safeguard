"""Configuration file loading."""

from pathlib import Path
from typing import Any, Optional, Union

import yaml

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


def load_yaml(path: Union[str, Path]) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def load_config(name: str) -> Any:
    """Load a YAML config file bundled with this package."""
    return load_yaml(CONFIG_DIR / name)


def load_config_if_exists(name: str) -> Optional[Any]:
    path = CONFIG_DIR / name
    if not path.is_file():
        return None
    return load_yaml(path)
