"""The grite backend and grite work items. Skipped when grite is not installed."""

import os
import shutil
import subprocess

import pytest

from ettle import ops
from ettle.store.grite import GriteStore
from ettle.sync import sync
from ettle.work import work_sync
from ettle.workspace import Workspace

from .conftest import SLUG

GRITE = os.environ.get("ETTLE_GRITE") or shutil.which("grite")
pytestmark = pytest.mark.skipif(
    not GRITE and os.environ.get("ETTLE_REQUIRE_GRITE") != "1", reason="grite is not installed"
)


def git_grite_repo(path):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "commit", "-q", "--allow-empty", "-m", "init"], check=True, env=env)
    subprocess.run([GRITE, "init", "--no-agents-md", "--json", "--no-daemon"], cwd=path, check=True, capture_output=True)


@pytest.fixture
def grite_ws(example):
    git_grite_repo(example.root)
    cfg = example.root / "ettle.yaml"
    cfg.write_text(cfg.read_text().replace("store: jsonl", "store: grite"))
    for name in ("events.jsonl", "proposals.jsonl", "audit.jsonl", "watermarks.json"):
        (example.project_dir(SLUG) / name).unlink(missing_ok=True)
    return Workspace(example.root)


def test_grite_store_holds_the_same_state(grite_ws):
    r = sync(grite_ws, SLUG)
    assert r["written"] > 50
    assert not (grite_ws.project_dir(SLUG) / "events.jsonl").exists()  # working tree stays clean
    again = Workspace(grite_ws.root)
    assert isinstance(again.store(SLUG), GriteStore)
    assert sync(again, SLUG)["written"] == 0
    assert ops.query(again, SLUG, "hazard", {"status": "open"})["total"] == 2
    gc = ops.gate_check(again, SLUG, "build-start")["results"][0]
    assert gc["passed"]


def test_retire_closes_the_grite_issue(grite_ws):
    sync(grite_ws, SLUG)
    p = grite_ws.project_dir(SLUG) / "robots.csv"
    p.write_text("\n".join(ln for ln in p.read_text().splitlines() if not ln.startswith("kp-03")) + "\n")
    sync(Workspace(grite_ws.root), SLUG)
    out = subprocess.run([GRITE, "issue", "list", "--label", "ettle:stream:events", "--state", "closed", "--json", "--no-daemon"],
                         cwd=grite_ws.root, capture_output=True, text=True, check=True)
    assert "robot:kp-03" in out.stdout


def test_work_items_for_gate_gaps(example):
    git_grite_repo(example.root)
    first = work_sync(example, SLUG, "field-test", ops.parse_as_of("2027-03-01"))
    created = {a["item"] for a in first["actions"] if a["action"] == "create"}
    assert created == {"safety-case-approved", "no-open-high-hazards", "imu-calibrated", "bench-evidence", "sim-evidence"}
    assert work_sync(example, SLUG, "field-test", ops.parse_as_of("2027-03-01"))["actions"] == []
    ops.record(example, SLUG, "calibration", "CAL-107", {"robot": "kp-03", "type": "imu", "result": "pass", "valid_until": "2027-06-01"}, "lead")
    third = work_sync(example, SLUG, "field-test", ops.parse_as_of("2027-03-01"))
    assert [(a["action"], a["item"]) for a in third["actions"]] == [("close", "imu-calibrated")]
