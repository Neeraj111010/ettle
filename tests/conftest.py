import shutil
from pathlib import Path

import pytest

from ettle.workspace import Workspace

REPO = Path(__file__).resolve().parents[1]
EXAMPLE = REPO / "examples" / "delivery-pilot"
SLUG = "kerbside-pilot"


@pytest.fixture
def example(tmp_path, monkeypatch) -> Workspace:
    """A private copy of the example workspace."""
    dst = tmp_path / "ws"
    shutil.copytree(EXAMPLE, dst, ignore=shutil.ignore_patterns("state", "__pycache__"))
    monkeypatch.setenv("ETTLE_NOW", "2027-03-01T12:00:00Z")  # after the example history
    monkeypatch.delenv("ETTLE_ROOT", raising=False)
    return Workspace(dst)


@pytest.fixture
def human(monkeypatch):
    """Let approvals run without a terminal, as a person's own script would."""
    monkeypatch.setenv("ETTLE_APPROVE_NONINTERACTIVE", "1")
