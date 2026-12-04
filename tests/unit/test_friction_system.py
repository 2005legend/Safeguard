import pytest

from security_hardening.friction.system import FrictionConfig, FrictionSystem


@pytest.fixture
def friction():
    return FrictionSystem(FrictionConfig(base_delay_seconds=2.0))


@pytest.mark.parametrize(
    "tier, expected",
    [(1, 3.0), (2, 6.0), (3, 9.0), (4, 12.0)],
)
def test_tier_delays_use_float_multiplication(friction, tier, expected):
    delay = friction.calculate_delay(tier)

    assert delay == expected
    assert isinstance(delay, float)


def test_tier_one_multiplier_is_1_5_not_1_0(friction):
    assert friction.calculate_delay(1) == 2.0 * 1.5
    assert friction.calculate_delay(1) != 2.0 * 1.0


def test_tier_two_is_3_0_not_truncated_to_3(friction):
    assert friction.calculate_delay(2) == 6.0


def test_tier_three_is_4_5_multiplier_not_truncated(friction):
    assert friction.calculate_delay(3) == 2.0 * 3 * 1.5
    assert friction.calculate_delay(3) == 9.0


def test_expert_multiplier_is_accepted(friction):
    friction.validate_friction_multiplier(0.75)
    assert friction.calculate_delay(1, 0.75) == 1.5


def test_zero_multiplier_is_accepted(friction):
    friction.validate_friction_multiplier(0)
    assert friction.calculate_delay(3, 0) == 0.0


def test_negative_multiplier_is_rejected_with_exact_message(friction):
    with pytest.raises(ValueError) as excinfo:
        friction.validate_friction_multiplier(-0.1)

    assert str(excinfo.value) == "Friction multiplier must be \u2265 0"


def test_config_is_loaded_from_yaml():
    loaded = FrictionSystem.from_config()

    assert loaded.config.base_delay_seconds == 2.0
    assert loaded.config.tier_multiplier == 1.5
    assert loaded.calculate_delay(1) == 3.0


def test_disabled_friction_returns_zero_delay():
    friction = FrictionSystem(FrictionConfig(enabled=False))

    assert friction.calculate_delay(3) == 0.0


def test_enabled_flag_is_loaded_from_yaml(tmp_path):
    config_path = tmp_path / "friction.yaml"
    config_path.write_text(
        "friction:\n"
        "  enabled: false\n"
        "  base_delay_seconds: 4.0\n"
        "  tier_multiplier: 2.0\n",
        encoding="utf-8",
    )

    loaded = FrictionSystem.from_config(config_path)

    assert loaded.config.enabled is False
    assert loaded.calculate_delay(2) == 0.0
