"""Tier-based friction delays using floating-point arithmetic."""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

from ..config import load_config_if_exists, load_yaml


@dataclass
class FrictionConfig:
    base_delay_seconds: float = 2.0
    tier_multiplier: float = 1.5
    enabled: bool = True


class FrictionSystem:
    """Computes security delays: delay = base_delay * tier * multiplier."""

    def __init__(self, config: Optional[FrictionConfig] = None) -> None:
        self.config = config or FrictionConfig()

    @classmethod
    def from_config(
        cls, path: Optional[Union[str, Path]] = None
    ) -> "FrictionSystem":
        try:
            if path is None:
                config = load_config_if_exists("friction_config.yaml")
            else:
                config = load_yaml(path)
            friction = config["friction"]
            return cls(
                FrictionConfig(
                    base_delay_seconds=float(friction["base_delay_seconds"]),
                    tier_multiplier=float(friction.get("tier_multiplier", 1.5)),
                    enabled=bool(friction.get("enabled", True)),
                )
            )
        except Exception:  # noqa: BLE001 - config is optional
            return cls()

    def calculate_delay(
        self, tier: int, friction_multiplier: Optional[float] = None
    ) -> float:
        if not self.config.enabled:
            return 0.0
        multiplier = (
            friction_multiplier
            if friction_multiplier is not None
            else self.config.tier_multiplier
        )
        # Float casts throughout: integer math would truncate 1.5 -> 1.
        return (
            float(self.config.base_delay_seconds)
            * float(tier)
            * float(multiplier)
        )

    def validate_friction_multiplier(self, multiplier: float) -> None:
        if multiplier < 0:
            raise ValueError("Friction multiplier must be \u2265 0")
