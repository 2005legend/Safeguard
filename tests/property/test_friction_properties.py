from hypothesis import given, strategies as st

from security_hardening.friction.system import FrictionConfig, FrictionSystem


# Feature: security-hardening-fixes, Property 12: Friction Arithmetic Exactness
@given(
    tier=st.integers(min_value=1, max_value=4),
    base=st.floats(
        min_value=0.0, max_value=1000.0, allow_nan=False, allow_infinity=False
    ),
    multiplier=st.floats(
        min_value=0.0, max_value=10.0, allow_nan=False, allow_infinity=False
    ),
)
def test_property_12_friction_arithmetic(tier, base, multiplier):
    """delay == base * tier * multiplier exactly, as a float, for all tiers.

    Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.8
    """
    friction = FrictionSystem(
        FrictionConfig(
            base_delay_seconds=base, tier_multiplier=multiplier
        )
    )

    delay = friction.calculate_delay(tier)

    assert delay == base * tier * multiplier
    assert isinstance(delay, float)


@given(tier=st.integers(min_value=1, max_value=4))
def test_property_12_default_multiplier_is_one_point_five(tier):
    """With the default config, tier 1 is 3.0s and no truncation occurs.

    Validates: Requirements 6.1, 6.2, 6.8
    """
    friction = FrictionSystem(FrictionConfig(base_delay_seconds=2.0))

    assert friction.calculate_delay(tier) == 2.0 * tier * 1.5
    assert isinstance(friction.calculate_delay(tier), float)
