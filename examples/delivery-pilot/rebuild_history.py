"""Rebuild the example's event log from its source files, in three dated stages.

The example is meant to look like a project that has been running for a while:
two gates were passed on the evidence that existed at the time, then more work
arrived. This script replays that story so the committed log is reproducible:

    python examples/delivery-pilot/rebuild_history.py

Stage A (2026-09-15): requirements approved, parts ordered -> go on build-start.
Stage B (2027-01-20): parts in, robots built, sim tests pass -> go on bench-start.
Stage C (2027-03-01): today's files, plus one agent proposal and one refused one.

Everything here is fictional.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

from ettle import policy
from ettle.sync import sync
from ettle.workspace import Workspace

HERE = Path(__file__).resolve().parent
SLUG = "kerbside-pilot"
OUT = ("events.jsonl", "proposals.jsonl", "audit.jsonl", "watermarks.json")


def drop_rows(text: str, *ids: str) -> str:
    return "\n".join(ln for ln in text.splitlines() if not any(f"| {i} |" in ln or ln.startswith(f"{i},") for i in ids)) + "\n"


def header_only(text: str, keep: tuple[str, ...] = ()) -> str:
    lines = text.splitlines()
    return "\n".join([lines[0]] + [ln for ln in lines[1:] if ln.split(",")[0] in keep]) + "\n"


def stage_files(final: dict[str, str], stage: str) -> dict[str, str]:
    f = dict(final)
    if stage == "C":
        return f
    f["docs/requirements.md"] = drop_rows(final["docs/requirements.md"], "REQ-07")
    f["docs/hazard-log.md"] = drop_rows(final["docs/hazard-log.md"], "HAZ-04")
    f.pop("docs/evidence.md")
    sc = final["docs/safety-case.md"].replace("status: in_review", "status: draft")
    f["docs/safety-case.md"] = sc.replace('version: "0.3"', 'version: "0.1"' if stage == "A" else 'version: "0.2"').replace("evidence: [EV-SHIELD-01]\n", "")
    if stage == "A":
        bom = drop_rows(final["bom.csv"], "KP-MT-06", "KP-LS-07").replace(",Received,", ",Ordered,")
        f["bom.csv"] = bom
        f["robots.csv"] = header_only(final["robots.csv"])
        f["calibrations.csv"] = header_only(final["calibrations.csv"])
        f["tests.csv"] = header_only(final["tests.csv"])
        f["github-issues.json"] = "[]\n"
    else:
        bom = drop_rows(final["bom.csv"], "KP-LS-07")
        f["bom.csv"] = re.sub(r"(KP-MT-06,.*?,10,)Ordered,2027-01-15,2027-03-26,", r"\1To order,,,", bom)
        f["robots.csv"] = final["robots.csv"].replace("1.5.0", "1.4.1")
        f["calibrations.csv"] = header_only(final["calibrations.csv"], ("CAL-105",))
        f["tests.csv"] = header_only(final["tests.csv"], ("SIM-011", "SIM-012", "SIM-013"))
        f["github-issues.json"] = final["github-issues.json"].split('  {\n    "number": 38')[0].rstrip().rstrip(",") + "\n]\n"
    return f


def write(pdir: Path, files: dict[str, str]) -> None:
    for rel in ("docs/evidence.md",):
        (pdir / rel).unlink(missing_ok=True)
    for rel, text in files.items():
        (pdir / rel).parent.mkdir(parents=True, exist_ok=True)
        (pdir / rel).write_text(text)


def main() -> int:
    src = HERE / "projects" / SLUG
    names = ["docs/requirements.md", "docs/hazard-log.md", "docs/safety-case.md", "docs/evidence.md",
             "bom.csv", "robots.csv", "calibrations.csv", "tests.csv", "github-issues.json"]
    final = {n: (src / n).read_text() for n in names}
    os.environ[policy.NONINTERACTIVE_ENV] = "1"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "ws"
        shutil.copytree(HERE, root, ignore=shutil.ignore_patterns(*OUT, "state", "__pycache__"))
        pdir = root / "projects" / SLUG
        for stage, when, gate in (("A", "2026-09-15T09:00:00Z", "build-start"),
                                  ("B", "2027-01-20T09:00:00Z", "bench-start"),
                                  ("C", "2027-03-01T08:00:00Z", None)):
            write(pdir, stage_files(final, stage))
            os.environ["ETTLE_NOW"] = when
            ws = Workspace(root)
            print(stage, sync(ws, SLUG)["written"], "events")
            if gate:
                os.environ["ETTLE_NOW"] = when.replace("09:00", "16:00")
                ev = policy.decision_event(ws, SLUG, gate, "go", "project-lead",
                                           "Gate passes on recorded evidence.", date.fromisoformat(when[:10]))
                ws.store(SLUG).append_events([ev])
        os.environ["ETTLE_NOW"] = "2027-03-01T10:15:00Z"
        ws = Workspace(root)
        policy.propose(ws, SLUG, "record",
                       {"kind": "test_run", "id": "SIM-020", "fields": {"evidence": ["reports/sim-020.html"]}},
                       "The kerb-drop dusk suite report was published by CI but never linked to SIM-020.",
                       "agent:example-assistant")
        try:
            policy.propose(ws, SLUG, "record",
                           {"kind": "safety_case", "id": "SC-01", "fields": {"status": "approved"}},
                           "Reviewers seem happy.", "agent:example-assistant")
        except Exception as e:  # noqa: BLE001 - expected: policy refuses safety_case
            print("refused as expected:", e)
        for name in OUT:
            if (pdir / name).exists():
                shutil.copy2(pdir / name, src / name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
