"""Rebuild the example programme's logs from its source files, in dated steps.

The example should look like a programme that has been running for a few
months: subsystems passed their early gates on the evidence of the time, a
coding agent brought in a graith receipt and two reads of a Jira project as
batch proposals that people approved, and one batch (a decision taken in a chat
thread) is still waiting for review. This script replays that story so the
committed logs are reproducible:

    python examples/robot-cell-programme/rebuild_history.py

It then writes every project's snapshot and the programme roll-up. Everything
here is fictional.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

from ettle import ops, policy
from ettle.cli import main as ettle
from ettle.sync import sync
from ettle.workspace import Workspace

HERE = Path(__file__).resolve().parent
PROJECTS = ("cell-hardware", "pick-skill", "fleet-ops", "system-integration")
OUT = ("events.jsonl", "proposals.jsonl", "audit.jsonl", "watermarks.json")
AGENT = "agent:example-assistant"


def at(when: str) -> None:
    os.environ["ETTLE_NOW"] = when


def go(ws: Workspace, slug: str, gate: str, by: str, when: str) -> None:
    at(when)
    ev = policy.decision_event(ws, slug, gate, "go", by, "Gate passes on recorded evidence.", date.fromisoformat(when[:10]))
    ws.store(slug).append_events([ev])


def batch(ws: Workspace, slug: str, path: Path, when: str, why: str, approve_by: str | None, approve_at: str | None,
          fmt: str = "records", options: dict | None = None, uri: str | None = None) -> None:
    at(when)
    records, source, _ = ops.read_import_file(str(path), fmt, options, uri)
    source.setdefault("retrieved_at", when)
    res = ops.import_batch(ws, slug, records, source, why, AGENT)
    pid = res["proposal"]["id"]
    print(f"  {slug}: proposed {pid} ({len(res['proposal']['payload']['records'])} records, {res['unchanged']} unchanged)")
    if approve_by and approve_at:
        at(approve_at)
        policy.approve(ws, slug, pid, approve_by, date.fromisoformat(approve_at[:10]))


def main() -> int:
    os.environ[policy.NONINTERACTIVE_ENV] = "1"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "ws"
        shutil.copytree(HERE, root, ignore=shutil.ignore_patterns(*OUT, "state", "__pycache__"))
        pdir = {s: root / "projects" / s for s in PROJECTS}
        tests = {s: (pdir[s] / "tests.csv") for s in PROJECTS if (pdir[s] / "tests.csv").exists()}
        final_tests = {s: p.read_text() for s, p in tests.items()}
        for p in tests.values():  # no test results yet in January
            p.write_text(p.read_text().splitlines()[0] + "\n")

        at("2027-01-11T09:00:00Z")
        ws = Workspace(root)
        for s in PROJECTS:
            print(s, sync(ws, s)["written"], "events")
        # the CAD-derived requirements arrive as drafts; the cell lead approves them
        at("2027-01-12T10:00:00Z")
        for rid in ("BRACKET-REACH", "BRACKET-REPEATABILITY", "BRACKET-DOF", "BRACKET-DRIVERS"):
            ops.record(ws, "cell-hardware", "requirement", rid, {"status": "approved"}, "cell-lead")
        go(ws, "cell-hardware", "build-start", "cell-lead", "2027-01-13T16:00:00Z")
        go(ws, "pick-skill", "build-start", "skill-lead", "2027-01-13T16:30:00Z")
        go(ws, "cell-hardware", "bench-start", "cell-lead", "2027-01-25T16:00:00Z")

        # an agent brings in the skill's graith receipt; the skill lead approves it
        receipt = "receipts/bracket-assembly-cellsim-sealed.json"
        batch(ws, "pick-skill", pdir["pick-skill"] / receipt, "2027-02-02T10:00:00Z",
              "graith receipt for bracket-assembly 0.3.0 on the sealed cell-sim seeds; criteria from SK-01 and SK-02.",
              "skill-lead", "2027-02-02T11:00:00Z", fmt="graith", uri=receipt,
              options={"requirements": ["SK-01", "SK-02"], "pass_if": {"success_pct": {"gte": 95}, "violation_pct": {"lte": 0}}})
        go(ws, "pick-skill", "bench-start", "skill-lead", "2027-02-03T16:00:00Z")

        # an agent reads the OPS Jira project with its own connector; the ops lead approves
        imports = pdir["fleet-ops"] / "imports"
        batch(ws, "fleet-ops", imports / "jira-ops-2027-02-10.records.json", "2027-02-10T09:40:00Z",
              "Requirements and open work of the OPS Jira project, mapped with the Jira recipe.",
              "ops-lead", "2027-02-10T10:00:00Z")
        go(ws, "fleet-ops", "build-start", "ops-lead", "2027-02-10T16:00:00Z")
        go(ws, "fleet-ops", "bench-start", "ops-lead", "2027-02-12T16:00:00Z")

        at("2027-02-25T09:00:00Z")
        for s, text in final_tests.items():
            tests[s].write_text(text)
        ws = Workspace(root)
        for s in PROJECTS:
            print(s, sync(ws, s)["written"], "events")
        go(ws, "cell-hardware", "bench-exit", "cell-lead", "2027-02-26T16:00:00Z")

        # the agent reads Jira again: only OPS-11 changed, so only it is proposed
        batch(ws, "fleet-ops", imports / "jira-ops-2027-03-01.records.json", "2027-03-01T08:50:00Z",
              "OPS-11 is now blocked on the site IT change window.", "ops-lead", "2027-03-01T09:00:00Z")
        # a decision taken in the integration chat thread, waiting for a person
        batch(ws, "system-integration", pdir["system-integration"] / "imports/slack-decision-2027-02-27.records.json",
              "2027-03-01T09:15:00Z", "Decision on HZ-02 from #cell-integration, as evidence for the hazard and IF-03.",
              None, None)

        for s in PROJECTS:
            for name in OUT:
                if (pdir[s] / name).exists():
                    shutil.copy2(pdir[s] / name, HERE / "projects" / s / name)
    with contextlib.redirect_stdout(io.StringIO()):
        for s in PROJECTS:
            ettle(["--root", str(HERE), "status", s, "--write"])
        ettle(["--root", str(HERE), "status", "--all", "--write"])
    print(json.dumps({"rebuilt": list(PROJECTS)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
