"""Shared test configuration.

Safety invariants that the suite depends on (deterministic tool calls,
requires_confirmation decisions) are only guaranteed by the planner's
deterministic mode, so the optional live LLM provider is force-disabled for
the whole suite even when a local .env configures one.
"""

import os

os.environ["SAFEGUARD_LLM_DISABLED"] = "1"

# The demo bearer-token gate is configured in .env via ADAPTIX_API_TOKEN.
# Individual tests must opt in by setting it themselves; ambient .env values
# must not flip every API test to 401.
os.environ["ADAPTIX_API_TOKEN"] = ""
