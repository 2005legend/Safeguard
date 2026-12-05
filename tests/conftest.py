"""Shared test configuration.

Safety invariants that the suite depends on (deterministic tool calls,
requires_confirmation decisions) are only guaranteed by the planner's
deterministic mode, so the optional live LLM provider is force-disabled for
the whole suite even when a local .env configures one.
"""

import os

os.environ["SAFEGUARD_LLM_DISABLED"] = "1"
