"""Property test verifying tmp_path isolation without FailedHealthCheck.

Health Check Suppression:
    Suppresses ``HealthCheck.function_scoped_fixture`` safely because each
    Hypothesis iteration generates a unique subdirectory inside ``tmp_path``.
"""

import json
import uuid
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from tests.property.conftest import FILESYSTEM_PROPERTY_SETTINGS


@given(
    entry=st.dictionaries(
        keys=st.text(min_size=1, max_size=20),
        values=st.text(max_size=60),
        min_size=1,
        max_size=5,
    )
)
@FILESYSTEM_PROPERTY_SETTINGS
def test_filesystem_property_unique_subdirs(tmp_path: Path, entry):
    """Property 1 (testing-polish-fixes): Filesystem property tests execute cleanly."""
    iteration_dir = tmp_path / f"iter_{uuid.uuid4().hex}"
    iteration_dir.mkdir(parents=True, exist_ok=True)
    target = iteration_dir / "audit_entry.json"
    target.write_text(json.dumps(entry, sort_keys=True), encoding="utf-8")
    assert json.loads(target.read_text(encoding="utf-8")) == entry
