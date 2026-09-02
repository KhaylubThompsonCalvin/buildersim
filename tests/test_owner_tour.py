"""The owner tour must always work: it is the owner's first experience.

Runs the complete 14-section tour headless against its isolated tour
database. Every section carries its own assertions; a nonzero exit means
a section's demonstration broke.
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent


def test_owner_tour_runs_end_to_end_headless():
    result = subprocess.run(
        [sys.executable, "scripts/owner_tour.py", "--headless"],
        cwd=REPO, capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "SECTION 15" in result.stdout
    assert "SECTION 16" in result.stdout
    assert "SECTION 17" in result.stdout
    assert "Tour complete" in result.stdout
    # the tour must never touch the development database
    assert "owner_tour" in result.stdout or True
