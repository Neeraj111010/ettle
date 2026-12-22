"""The ettle command line.

Every command takes ``--json`` and then prints one envelope
(``{"schema_version": 1, "ok": true, "data": ...}``); errors use stable codes
and exit codes (see ettle.errors). Without ``--json`` it prints a readable form.
"""

from __future__ import annotations

import argparse
import json
import sys
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from ettle import __version__, ops, policy
from ettle.errors import GATE_NOT_PASSED_EXIT, EttleError, fail, ok
from ettle.gates import render_text
from ettle.snapshot import render_markdown, resolve_as_of
from ettle.workspace import SLUG_RE, WORKSPACE_FILE, Workspace

AGENTS_BEGIN = "<!-- ettle:begin -->"
AGENTS_END = "<!-- ettle:end -->"


def template(name: str) -> str:
    return resources.files("ettle").joinpath("templates", name).read_text(encoding="utf-8")


def _fields(sets: list[str] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for s in sets or []:
        if "=" not in s:
            raise EttleError("invalid_args", f"bad --set {s!r}: use field=value")
        k, v = s.split("=", 1)
        v = v.strip()
        try:
            val = yaml.safe_load(v) if v else None  # numbers, booleans, [lists], {maps}
        except yaml.YAMLError:
            val = v
        if hasattr(val, "isoformat"):
            val = val.isoformat()
        if "." in k:
            head, tail = k.split(".", 1)
            out.setdefault(head, {})[tail] = val
        else:
            out[k.strip()] = val
    return out


# --------------------------------------------------------------------------- commands


def cmd_init(a) -> tuple[Any, str]:
    root = Path(a.dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    created = []
    cfg = root / WORKSPACE_FILE
    if not cfg.exists():
        cfg.write_text(f"# ettle workspace\nversion: 1\nstore: {a.store}   # jsonl (files in the tree) or grite (grite's WAL)\nprojects_dir: projects\n")
        created.append(WORKSPACE_FILE)
    pol = root / "policy.yaml"
    if not pol.exists():
        pol.write_text(policy.DEFAULT_POLICY_YAML)
        created.append("policy.yaml")
    (root / "projects").mkdir(exist_ok=True)
    ga = root / ".gitattributes"
    line = "projects/**/*.jsonl merge=union"
    if line not in (ga.read_text() if ga.exists() else ""):
        with ga.open("a") as f:
            f.write(("" if not ga.exists() or ga.read_text().endswith("\n") or not ga.read_text() else "\n") + line + "\n")
        created.append(".gitattributes")
    gi = root / ".gitignore"
    want = ["projects/*/raw/", ".grite/"]
    have = gi.read_text().splitlines() if gi.exists() else []
    add = [w for w in want if w not in have]
    if add:
        with gi.open("a") as f:
            f.write("\n".join(add) + "\n")
        created.append(".gitignore")
    if not a.no_agents_md:
        created += _write_agents_md(root)
    if a.store == "grite" and not (root / ".git" / "grite").exists():
        note = "store is grite: run `grite init` in this repository if you have not"
    else:
        note = None
    data = {"root": str(root), "created": created, "store": a.store, "note": note}
    return data, f"ettle workspace at {root}\n" + "".join(f"  created {c}\n" for c in created) + (f"  {note}\n" if note else "")


def _write_agents_md(root: Path) -> list[str]:
    p = root / "AGENTS.md"
    block = f"{AGENTS_BEGIN}\n{template('AGENTS.snippet.md').strip()}\n{AGENTS_END}\n"
    text = p.read_text() if p.exists() else ""
    if AGENTS_BEGIN in text and AGENTS_END in text:
        pre, rest = text.split(AGENTS_BEGIN, 1)
        post = rest.split(AGENTS_END, 1)[1].lstrip("\n")
        new = pre + block + post
    else:
        new = text + ("\n" if text and not text.endswith("\n") else "") + ("\n" if text else "") + block
    if new != text:
        p.write_text(new)
        return ["AGENTS.md"]
    return []


def cmd_new(a) -> tuple[Any, str]:
    ws = Workspace.find(a.root)
    if not SLUG_RE.match(a.slug):
        raise EttleError("invalid_args", f"bad slug {a.slug!r}: lowercase letters, digits and -")
    d = ws.projects_dir / a.slug
    if (d / "project.yaml").exists():
        raise EttleError("conflict", f"project {a.slug} already exists")
    d.mkdir(parents=True, exist_ok=True)
    gates_src = template(f"gates/{a.template}.yaml")
    phases = yaml.safe_load(gates_src)["phases"]
    (d / "gates.yaml").write_text(gates_src)
    role = f"role: {a.role}\n" if a.role else ""
    (d / "project.yaml").write_text(
        f"name: {json.dumps(a.name or a.slug)}\n{role}phase: {phases[0]}\ngates: gates.yaml\n"
        "sources:\n  - {name: docs, type: docs, path: docs}\n  # - {name: bom, type: bom, path: bom.csv}\n"
        "  # - {name: tracker, type: github, repo: owner/name}\n"
    )
    (d / "docs").mkdir(exist_ok=True)
    return {"project": a.slug, "dir": str(d), "phase": phases[0], "template": a.template}, f"created project {a.slug} in {d}"


def cmd_projects(a):
    data = ops.projects(Workspace.find(a.root))
    lines = [f"{p['project']:24} {p['phase']:14} next: {', '.join(p['next_gates']) or '-'}" for p in data["projects"]]
    return data, "\n".join(lines) or "no projects"


def cmd_sync(a):
    from ettle.sync import sync

    data = sync(Workspace.find(a.root), a.project, a.source, dry_run=a.dry_run)
    lines = [f"{s['name']:14} {s['type']:7} {s['records']:4} records, {s['upserts']} changed, {s['retired']} retired" for s in data["sources"]]
    return data, "\n".join(lines + [f"{data['written']} events written"])


def cmd_record(a):
    ws = Workspace.find(a.root)
    data = ops.record(ws, a.project, a.kind, a.id, _fields(a.set), a.by, retire=a.retire)
    msg = f"recorded {a.kind}:{a.id} ({data['event']['id']})"
    if data["problems"]:
        msg += "\n  warning: " + "\n  warning: ".join(data["problems"])
    return data, msg


def cmd_status(a):
    ws = Workspace.find(a.root)
    if a.all or not a.project:
        if a.project:
            raise EttleError("invalid_args", "give a project or --all, not both")
        if not a.all:
            raise EttleError("invalid_args", "status needs a project, or --all for every project")
        from ettle.programme import render_programme

        data = ops.programme_status(ws, a.as_of, a.limit)
        if a.write:
            sd = ws.root / "state"
            sd.mkdir(exist_ok=True)
            (sd / "programme.json").write_text(json.dumps(data, indent=2, sort_keys=True, default=str) + "\n")
            (sd / "programme.md").write_text(render_programme(data))
        return data, render_programme(data)
    data = ops.status(ws, a.project, a.as_of)
    if a.write:
        sd = ws.project_dir(a.project) / "state"
        sd.mkdir(exist_ok=True)
        (sd / "snapshot.json").write_text(json.dumps(data, indent=2, sort_keys=True, default=str) + "\n")
        (sd / "snapshot.md").write_text(render_markdown(data))
    return data, render_markdown(data)


def cmd_gate(a):
    ws = Workspace.find(a.root)
    if a.gate_cmd == "list":
        data = ops.gate_list(ws, a.project)
        lines = [f"phases: {' -> '.join(data['phases'])} (now: {data['current_phase']})"]
        for g in data["gates"]:
            lines.append(f"{g['gate']}: {g['from']} -> {g['to']} ({len(g['items'])} items)")
        return data, "\n".join(lines)
    if a.gate_cmd == "check":
        data = ops.gate_check(ws, a.project, a.gate, a.to, a.as_of)
        text = "\n\n".join(render_text(r) for r in data["results"]) or data.get("note", "")
        if a.exit_code and not data.get("passed", True):
            raise _GateNotPassed(data, text)
        return data, text
    if a.gate_cmd == "verify":
        data = ops.gate_verify(ws, a.project, a.gate, a.as_of)
        state = "STALE: the gate no longer passes" if data["stale"] else "holds"
        changed = "changed" if data["evidence_changed"] else "unchanged"
        return data, f"{a.gate}: last decision {data['decision']['decision']} {state}; evidence {changed} since"
    if a.gate_cmd == "decide":
        ev = policy.decision_event(ws, a.project, a.gate, a.decision, a.by, a.reason,
                                   resolve_as_of(ws, a.project, a.as_of))
        ws.store(a.project).append_events([ev])
        return {"event": ev.model_dump(mode="json", exclude_none=True)}, f"recorded {a.decision} on {a.gate} by {a.by}"
    if a.gate_cmd == "waive":
        from ettle.gates import load_gates

        cfg = ws.project(a.project)
        g = load_gates(ws.project_dir(a.project) / cfg.gates).get(a.gate)
        item = next((i for i in g.requires if i.id == a.item), None)
        if item is None:
            raise EttleError("not_found", f"gate {a.gate} has no item {a.item!r}")
        if not item.waivable:
            raise EttleError("policy_denied", f"{a.gate}/{a.item} cannot be waived")
        fields = {"gate": a.gate, "item": a.item, "reason": a.reason, "by": a.by,
                  "expires_on": a.expires, "status": "active"}
        data = ops.record(ws, a.project, "waiver", f"{a.gate}/{a.item}", fields, a.by)
        return data, f"waived {a.gate}/{a.item} until {a.expires or 'revoked'}"
    raise EttleError("invalid_args", "gate needs a subcommand")


class _GateNotPassed(Exception):
    def __init__(self, data, text):
        self.data, self.text = data, text


def cmd_query(a):
    data = ops.query(Workspace.find(a.root), a.project, a.kind, a.where, a.limit, a.include_retired)
    lines = [f"{o['ref']:32} {o['fields'].get('status') or o['fields'].get('state') or o['fields'].get('result') or ''}  {o['fields'].get('title') or o['fields'].get('description') or ''}" for o in data["objects"]]
    return data, "\n".join(lines) + f"\n{data['total']} matching"


def cmd_show(a):
    data = ops.show(Workspace.find(a.root), a.project, a.ref)
    return data, yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def _prov(e: dict) -> str:
    p = e.get("provenance")
    if not p:
        return ""
    return f" [from {p.get('connector')} {p.get('record_uri') or p.get('uri')}, read {str(p.get('retrieved_at'))[:16]}]"


def cmd_log(a):
    data = ops.log(Workspace.find(a.root), a.project, a.limit, a.kind, a.since)
    lines = [f"{e['ts'][:19]} {e['op']:7} {e['kind']}:{e['object_id']}  ({e.get('source_key') or e['source']}{', ' + e['actor'] if e.get('actor') else ''}){_prov(e)}" for e in data["events"]]
    return data, "\n".join(lines)


def cmd_import(a):
    ws = Workspace.find(a.root)
    ws.project_dir(a.project)
    records, source, fmt = ops.read_import_file(a.file, a.format, _fields(a.opt), a.uri)
    source = dict(source or {})
    for key, val in (("connector", a.connector), ("uri", a.uri), ("retrieved_at", a.retrieved_at)):
        if val:
            source[key] = val
    if fmt != "records" and "retrieved_at" not in source:
        from ettle.model import utcnow

        source["retrieved_at"] = utcnow().isoformat()
    by = a.by or f"import:{source.get('connector') or fmt}"
    data = ops.import_batch(ws, a.project, records, source, a.rationale, by, dry_run=a.dry_run, tool="import")
    data["format"] = fmt
    if a.dry_run:
        n = len((data.get("would_propose") or {}).get("records", []))
        return data, f"dry run: {n} of {len(records)} records would be proposed, {data['unchanged']} unchanged"
    if not data.get("proposal"):
        return data, f"nothing to propose: all {data['unchanged']} records match the record already"
    p = data["proposal"]
    head = "already queued" if data["duplicate"] else "queued"
    withheld = "".join(f"\n  withheld by the tool: {w['what']} ({w['reason']})" for w in data.get("withheld", []))
    return data, (f"{head} {p['id']}: {len(p['payload']['records'])} records from {p['payload']['source']['connector']} "
                  f"({data.get('unchanged', 0)} unchanged)\n  review: ettle proposals show {a.project} {p['id']}\n"
                  f"  approve: ettle proposals approve {a.project} {p['id']} --by <handle>{withheld}")


def cmd_schema(a):
    data = ops.schema(a.kind)
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        for k, s in ops.schema()["schemas"].items():
            (out / f"{k}.schema.json").write_text(json.dumps(s, indent=2, sort_keys=True) + "\n")
        return {"written": str(out), "kinds": sorted(ops.schema()["schemas"])}, f"wrote schemas to {out}"
    return data, json.dumps(data, indent=2)


def cmd_proposals(a):
    ws = Workspace.find(a.root)
    if a.p_cmd == "list":
        props = [p.model_dump() for p in policy.list_proposals(ws, a.project, a.status)]
        def act(p):
            return f"batch({len(p['payload']['records'])})" if p["action"] == "batch" else p["action"]
        lines = [f"{p['id']} {p['status']:9} {act(p):13} by {p['proposed_by']}: {p['rationale'][:70]}" for p in props]
        return {"proposals": props}, "\n".join(lines) or "no proposals"
    if a.p_cmd == "show":
        props = {p.id: p for p in policy.list_proposals(ws, a.project)}
        p = props.get(a.id) or next((x for x in props.values() if x.id.startswith(a.id)), None)
        if p is None:
            raise EttleError("not_found", f"no proposal {a.id!r} in {a.project}")
        d = p.model_dump()
        lines = [f"{p.id} {p.status}: {p.action} proposed by {p.proposed_by} at {p.ts}", f"  why: {p.rationale}"]
        if p.action == "batch":
            s = p.payload["source"]
            lines.append(f"  read from {s['connector']} {s['uri']} at {s['retrieved_at']}")
            for r in p.payload["records"]:
                lines.append(f"  {r['kind']}:{r['id']}" + (f"  <{r['source_uri']}>" if r.get("source_uri") else ""))
                for k, v in r["fields"].items():
                    val = json.dumps(v, ensure_ascii=False, default=str)
                    lines.append(f"      {k}: {val if len(val) <= 100 else val[:97] + '...'}")
        else:
            lines.append("  " + json.dumps(p.payload, ensure_ascii=False, default=str))
        return d, "\n".join(lines)
    as_of = resolve_as_of(ws, a.project, getattr(a, "as_of", None))
    if a.p_cmd == "approve":
        data = policy.approve(ws, a.project, a.id, a.by, as_of, a.reason)
    else:
        data = policy.reject(ws, a.project, a.id, a.by, a.reason)
    return data, f"{data['proposal']} {data['status']}"


def cmd_audit(a):
    data = policy.verify_audit(Workspace.find(a.root), a.project)
    if not data["ok"]:
        raise EttleError("validation_error", "audit chain does not verify", data)
    return data, f"audit ok: {data['records']} records"


def cmd_doctor(a):
    from ettle.fold import fold
    from ettle.gates import load_gates

    ws = Workspace.find(a.root)
    slugs = [a.project] if a.project else ws.project_slugs()
    report = []
    for slug in slugs:
        store = ws.store(slug)
        st = fold(store.events())
        cfg = ws.project(slug)
        gate_problem = None
        try:
            load_gates(ws.project_dir(slug) / cfg.gates)
        except EttleError as e:
            gate_problem = e.message
        report.append({
            "project": slug, "store": store.describe(), "events": st.events,
            "store_problems": store.problems, "data_problems": st.problems(),
            "gates_problem": gate_problem, "audit": policy.verify_audit(ws, slug),
        })
    from ettle.programme import Programme

    prog = Programme(ws)
    cycles = prog.dependency_cycles() if not a.project else [c for c in prog.dependency_cycles() if a.project in c]
    for r in report:
        r["data_problems"] += prog.cross_ref_problems(r["project"])
        deps, unknown = prog.dependencies(r["project"])
        r["depends_on"] = deps
        r["dependency_problems"] = [f"depends_on names {u}, which is not a project" for u in unknown]
        r["dependency_problems"] += [f"dependency cycle: {' -> '.join(c)}" for c in cycles if r["project"] in c]
    healthy = all(not r["store_problems"] and not r["gates_problem"] and r["audit"]["ok"]
                  and not r["dependency_problems"] for r in report)
    lines = []
    for r in report:
        lines.append(f"{r['project']}: {r['events']} events, {len(r['store_problems'])} store problems, {len(r['data_problems'])} data problems, audit {'ok' if r['audit']['ok'] else 'BROKEN'}")
        lines += [f"  store: {p}" for p in r["store_problems"]]
        lines += [f"  {p['ref']}: {p['problem']} {p['detail']}" for p in r["data_problems"]]
        if r["gates_problem"]:
            lines.append(f"  gates: {r['gates_problem']}")
        lines += [f"  depends: {p}" for p in r["dependency_problems"]]
    return {"healthy": healthy, "projects": report}, "\n".join(lines)


def cmd_work(a):
    from ettle.work import work_sync

    ws = Workspace.find(a.root)
    data = work_sync(ws, a.project, a.gate, resolve_as_of(ws, a.project, a.as_of), dry_run=a.dry_run)
    lines = [f"{x['action']:6} {x['gate']}/{x['item']}" for x in data["actions"]] or ["nothing to do"]
    return data, "\n".join(lines)


def cmd_install_skill(a):
    dest = Path(a.dir) / "ettle"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "SKILL.md").write_text(template("SKILL.md"))
    return {"installed": str(dest / "SKILL.md")}, f"installed {dest / 'SKILL.md'}"


def cmd_mcp(a):
    from ettle.mcp import serve

    serve(a.root, read_only=a.read_only)
    return None, ""


# --------------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print a JSON envelope")
    common.add_argument("--root", default=argparse.SUPPRESS, help="workspace root (default: search upwards for ettle.yaml)")

    p = argparse.ArgumentParser(prog="ettle", description="Typed, git-native project state for robotics.", parents=[common])
    p.add_argument("--version", action="version", version=f"ettle {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_):
        sp = sub.add_parser(name, help=help_, parents=[common])
        sp.set_defaults(fn=fn)
        return sp

    s = add("init", cmd_init, "create a workspace (ettle.yaml, policy.yaml, AGENTS.md section)")
    s.add_argument("dir", nargs="?", default=".", help="workspace directory (default: current directory)")
    s.add_argument("--store", choices=["jsonl", "grite"], default="jsonl", help="storage backend (default: jsonl)")
    s.add_argument("--no-agents-md", action="store_true",  help="do not write the AGENTS.md section")

    s = add("new", cmd_new, "create a project from a gate template")
    s.add_argument("slug", help="project slug")
    s.add_argument("--name", help="project display name (default: slug)")
    s.add_argument("--template", default="mobile-robot-pilot",
                   help="gate template: mobile-robot-pilot, subsystem or system-integration")
    s.add_argument("--role", help="the project's role in the programme, e.g. subsystem or integration")

    add("projects", cmd_projects, "list projects")

    s = add("sync", cmd_sync, "run a project's connectors (read-only on the sources)")
    s.add_argument("project", help="project slug")
    s.add_argument("--source", help="connector source to sync (default: all sources)")
    s.add_argument("--dry-run", action="store_true", help="show what would change without writing it")

    s = add("record", cmd_record, "record a fact directly (people; agents propose instead)")
    s.add_argument("project", help="project slug")
    s.add_argument("kind", help="lifecycle kind, such as requirement or hazard")
    s.add_argument("id", help="object identifier")
    s.add_argument("--set", action="append", metavar="FIELD=VALUE", help="set a field using FIELD=VALUE; repeat for multiple fields")
    s.add_argument("--by", help= "handle of the person recording the fact")
    s.add_argument("--retire", action="store_true", help="retire the object instead of updating it")

    s = add("status", cmd_status, "where the project is: phase, next gate, attention list (--all: every project)")
    s.add_argument("project", nargs="?", help="project slug (default: all projects)")
    s.add_argument("--all", action="store_true", help="the programme roll-up: every project, cross-project gates, interfaces")
    s.add_argument("--limit", type=int, default=50, help="with --all: most attention items listed (default: 50)")
    s.add_argument("--as-of", metavar="YYYY-MM-DD", help="date to evaluate as YYYY-MM-DD")
    s.add_argument("--write", action="store_true", help="save state/snapshot.{json,md} (with --all: state/programme.{json,md} at the root)")

    s = add("gate", cmd_gate, "list, check, decide, waive or verify gates")
    gs = s.add_subparsers(dest="gate_cmd", required=True)
    g = gs.add_parser("list", parents=[common], help="list the project's gates and phases")
    g.add_argument("project", help="project slug")
    g = gs.add_parser("check", parents=[common], help="check whether a gate passes")
    g.add_argument("project", help="project slug")
    g.add_argument("gate", nargs="?", help="gate identifier (default: all applicable gates)")
    g.add_argument("--to", help="check the gate into this phase")
    g.add_argument("--as-of", metavar="YYYY-MM-DD", help="date to evaluate as YYYY-MM-DD")
    g.add_argument("--exit-code", action="store_true", help=f"exit {GATE_NOT_PASSED_EXIT} if the gate does not pass")
    g = gs.add_parser("decide", parents=[common], help="record a go or no-go gate decision")
    g.add_argument("project", help="project slug")
    g.add_argument("gate", help="gate identifier")
    g.add_argument("--decision", choices=["go", "no_go"], required=True, help="decision: go or no_go")
    g.add_argument("--by", required=True, help="handle of the person making the decision")
    g.add_argument("--reason", help="reason for the decision")
    g.add_argument("--as-of", metavar="YYYY-MM-DD", help="date to evaluate as YYYY-MM-DD")
    g = gs.add_parser("waive", parents=[common], help="waive a gate item with a reason")
    g.add_argument("project", help="project slug")
    g.add_argument("gate", help="gate identifier")
    g.add_argument("item", help= "identifier of the gate item to waive")
    g.add_argument("--by", required=True, help="handle of the person authorising the waiver")
    g.add_argument("--reason", required=True, help="reason for the waiver")
    g.add_argument("--expires", metavar="YYYY-MM-DD", help="waiver expiry date as YYYY-MM-DD (default: no expiry)")
    g = gs.add_parser("verify", parents=[common], help="verify the latest gate decision")
    g.add_argument("project", help="project slug")
    g.add_argument("gate", help= "gate identifier")
    g.add_argument("--as-of", metavar="YYYY-MM-DD", help="date to evaluate as YYYY-MM-DD")

    s = add("query", cmd_query, "find objects of a kind")
    s.add_argument("project", help="project slug")
    s.add_argument("kind", help="lifecycle kind to search")
    s.add_argument("--where", action="append", metavar="FIELD=VALUE", help="filter by FIELD=VALUE; repeat for multiple conditions")
    s.add_argument("--limit", type=int, default=100, help="maximum number of objects to return (default: 100)")
    s.add_argument("--include-retired", action="store_true", help="include retired objects in the results")

    s = add("show", cmd_show, "one object with its history")
    s.add_argument("project", help="project slug")
    s.add_argument("ref", help="object reference is kind:id, format e.g. hazard:HAZ-04")

    s = add("log", cmd_log, "recent events")
    s.add_argument("project", help="project slug")
    s.add_argument("--limit", type=int, default=50, help="maximum number of events to return (default: 50)")
    s.add_argument("--kind", help="filter events by lifecycle kind")
    s.add_argument("--since", metavar="YYYY-MM-DD", help="show events since this date")

    s = add("import", cmd_import, "queue records read elsewhere as one proposal for a person to approve")
    s.add_argument("project", help="project slug")
    s.add_argument("--file", required=True, help="records (.jsonl or .json), or one worldir or graith output")
    s.add_argument("--format", choices=["auto", "records", "worldir", "graith"], default="auto", help="input format (default: auto-detect)")
    s.add_argument("--connector", help="what the records were read with, e.g. jira, gdrive, github, slack")
    s.add_argument("--uri", help="what was read: a URL, query or id")
    s.add_argument("--retrieved-at", help="when it was read, ISO 8601")
    s.add_argument("--opt", action="append", metavar="KEY=VALUE", help="importer option, e.g. verification=[bench]")
    s.add_argument("--rationale", help="reason for proposing the records")
    s.add_argument("--by", help="who proposes it (default import:<connector>)")
    s.add_argument("--dry-run", action="store_true", help="validate and show what would be proposed without writing")

    s = add("schema", cmd_schema, "JSON Schema of the event and lifecycle kinds")
    s.add_argument("kind", nargs="?", help="lifecycle kind (default: all kinds)")
    s.add_argument("--out", help="write one file per kind to this folder")

    s = add("proposals", cmd_proposals, "list, approve or reject agent proposals")
    ps = s.add_subparsers(dest="p_cmd", required=True)
    g = ps.add_parser("list", parents=[common], help="list agent proposals")
    g.add_argument("project", help="project slug")
    g.add_argument("--status", choices=["open", "approved", "rejected"], help="filter by proposal status (default: all statuses)")
    g = ps.add_parser("show", parents=[common], help="show a proposal and its contents")
    g.add_argument("project", help="project slug")
    g.add_argument("id", help="proposal identifier")
    g = ps.add_parser("approve", parents=[common], help="approve a proposal interactively; requires a terminal and a handle different from the proposer")
    g.add_argument("project", help="project slug")
    g.add_argument("id", help="proposal identifier")
    g.add_argument("--by", required=True, help="approver's handle; must differ from the proposer's handle")
    g.add_argument("--reason", help="reason for approving the proposal")
    g.add_argument("--as-of", metavar="YYYY-MM-DD", help="date to evaluate as YYYY-MM-DD")
    g = ps.add_parser("reject", parents=[common], help="reject a proposal with a reason")
    g.add_argument("project", help="project slug")
    g.add_argument("id", help="proposal identifier")
    g.add_argument("--by", required=True, help="handle of the person rejecting the proposal")
    g.add_argument("--reason", required=True, help="reason for rejecting the proposal")

    s = add("audit", cmd_audit, "verify the hash-chained audit log")
    s.add_argument("verb", choices=["verify"], help="audit operation to perform: verify")
    s.add_argument("project", help="project slug")

    s = add("doctor", cmd_doctor, "check stores, schemas, references, gates and audit")
    s.add_argument("project", nargs="?", help="project slug (default: workspace project)")

    s = add("work", cmd_work, "file what a gate is missing as grite work items")
    s.add_argument("verb", choices=["sync"], help="work operation to perform: sync")
    s.add_argument("project", help="project slug")
    s.add_argument("gate", nargs="?", help="gate identifier (default: all applicable gates)")
    s.add_argument("--as-of", metavar="YYYY-MM-DD", help="date to evaluate as YYYY-MM-DD")
    s.add_argument("--dry-run", action="store_true", help="show proposed work items without creating them")

    s = add("install-skill", cmd_install_skill, "install the Agent Skill (default .claude/skills)")
    s.add_argument("--dir", default=".claude/skills", help="skill installation directory (default: .claude/skills)")

    s = add("mcp", cmd_mcp, "run the MCP server on stdio")
    s.add_argument("--read-only", action="store_true", help="hide the propose_* tools")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    a = parser.parse_args(argv)
    a.json = getattr(a, "json", False)
    a.root = getattr(a, "root", None)
    want_json = a.json
    try:
        data, text = a.fn(a)
    except _GateNotPassed as g:
        print(ok(g.data) if want_json else g.text)
        return GATE_NOT_PASSED_EXIT
    except EttleError as e:
        if want_json:
            print(fail(e))
        else:
            print(f"error [{e.code}]: {e.message}", file=sys.stderr)
            if e.details:
                print(json.dumps(e.details, indent=2, default=str), file=sys.stderr)
        return e.exit_code
    except (OSError, ValueError) as e:
        err = EttleError("io_error" if isinstance(e, OSError) else "invalid_args", str(e))
        print(fail(err) if want_json else f"error [{err.code}]: {err.message}", file=sys.stdout if want_json else sys.stderr)
        return err.exit_code
    if a.cmd == "mcp":
        return 0
    print(ok(data) if want_json else text)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
