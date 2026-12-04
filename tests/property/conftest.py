"""Shared Hypothesis configuration for property tests."""

from hypothesis import HealthCheck, settings

FILESYSTEM_PROPERTY_SETTINGS = settings(
    suppress_health_check=[HealthCheck.function_scoped_fixture],
    max_examples=100,
    deadline=None,
)
