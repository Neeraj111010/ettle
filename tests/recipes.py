"""The recipes in docs/agent-connectors.md, written out as code.

A coding agent follows these steps itself, reading with its own connectors; ettle
does not ship them. They are here so the tests can check that following a recipe
on typical connector output gives records ettle accepts, and that a careless
mapping (copying a source value that is not an allowed one) is refused.
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone

MOSCOW = {"must": "must", "should": "should", "could": "could", "won't": "wont", "wont": "wont"}
VERIFICATION = {"analysis", "inspection", "demo", "sim", "bench", "field"}
REQ_STATUS = {"draft": "draft", "approved": "approved", "verified": "verified", "dropped": "dropped"}
SEVERITY = {"low", "medium", "high", "critical"}
BOM_STATUS = {"to order": "not_ordered", "quoted": "quoted", "po placed": "ordered", "ordered": "ordered",
              "in transit": "shipped", "shipped": "shipped", "delivered": "received", "received": "received",
              "cancelled": "cancelled"}


def _drop_empty(d: dict) -> dict:
    return {k: v for k, v in d.items() if v not in (None, "", [])}


# 1. Jira or GitHub issues -> issue / requirement / hazard


def jira(search: dict, retrieved_at: str, base: str) -> dict:
    names = {v: k for k, v in (search.get("names") or {}).items()}
    def custom(f, name):
        return f.get(names[name]) if name in names else None
    recs = []
    for i in search["issues"]:
        f, key = i["fields"], i["key"]
        url = f"{base}/browse/{key}"
        typ = f["issuetype"]["name"]
        if typ == "Requirement":
            moscow = (custom(f, "MoSCoW") or {}).get("value", "")
            verif = [v["value"].lower() for v in custom(f, "Verification") or [] if v["value"].lower() in VERIFICATION]
            rec = {"title": f["summary"], "text": f.get("description"), "priority": MOSCOW.get(moscow.lower()),
                   "verification": verif, "status": REQ_STATUS.get(f["status"]["name"].lower())}
            recs.append({"kind": "requirement", "id": key, "fields": _drop_empty(rec), "source_uri": url})
            continue
        if typ == "Hazard":
            sev = ((custom(f, "Severity") or {}).get("value") or "").lower()
            rec = {"title": f["summary"], "severity": sev if sev in SEVERITY else None,
                   "status": "open" if f["status"]["name"] != "Done" else None}
            recs.append({"kind": "hazard", "id": key, "fields": _drop_empty(rec), "source_uri": url})
            continue
        rec = {"title": f["summary"], "repo": f"jira:{key.split('-')[0]}", "number": int(key.split("-")[1]),
               "state": "closed" if f["status"]["name"] == "Done" else "open", "labels": f.get("labels") or [],
               "blocked": "blocked" in (f.get("labels") or []) or f["status"]["name"] == "Blocked",
               "url": url, "updated_at": f.get("updated")}
        recs.append({"kind": "issue", "id": key, "fields": _drop_empty(rec), "source_uri": url})
    return {"source": {"connector": "jira", "uri": f"{base}/issues/?jql={search['jql']}", "retrieved_at": retrieved_at},
            "records": recs}


def github(issues: list, repo: str, retrieved_at: str) -> dict:
    recs = []
    for i in issues:
        labels = [x["name"] for x in i.get("labels") or []]
        url = i["html_url"]
        rec = {"title": i["title"], "repo": repo, "number": i["number"], "state": i["state"], "labels": labels,
               "url": url, "blocked": "blocked" in labels, "pull_request": "pull_request" in i,
               "updated_at": i.get("updated_at")}
        recs.append({"kind": "issue", "id": f"GH-{i['number']}", "fields": rec, "source_uri": url})
        if "hazard" in labels:
            kv = dict(x.split(":", 1) for x in labels if ":" in x)
            hz = {"title": i["title"], "status": "open" if i["state"] == "open" else None,
                  "severity": kv.get("severity") if kv.get("severity") in SEVERITY else None, "refs": [f"issue:GH-{i['number']}"]}
            recs.append({"kind": "hazard", "id": f"GH-{i['number']}", "fields": _drop_empty(hz), "source_uri": url})
    return {"source": {"connector": "github", "uri": f"https://github.com/{repo}/issues", "retrieved_at": retrieved_at},
            "records": recs}


# 2. Drive or Confluence documents -> document / requirement / interface


def _md_table(text: str) -> list[dict]:
    rows = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("|")]
    if len(rows) < 2:
        return []
    cells = [[c.strip() for c in r.strip("|").split("|")] for r in rows]
    head = [h.lower() for h in cells[0]]
    return [dict(zip(head, r, strict=False)) for r in cells[2:]]


def gdrive_requirements(doc: dict) -> dict:
    did = f"gdrive-{doc['id']}"
    recs = [{"kind": "document", "id": did, "source_uri": doc["webViewLink"],
             "fields": {"title": doc["name"], "url": doc["webViewLink"], "modified": doc["modifiedTime"]}}]
    for row in _md_table(doc["content"]):
        verif = row.get("verified by", "").lower()
        rec = {"title": row.get("requirement"), "priority": MOSCOW.get(row.get("priority", "").lower()),
               "verification": [verif] if verif in VERIFICATION else [],
               "status": REQ_STATUS.get(row.get("status", "").lower()), "doc": f"document:{did}"}
        recs.append({"kind": "requirement", "id": row["id"], "fields": _drop_empty(rec), "source_uri": doc["webViewLink"]})
    return {"source": {"connector": "gdrive", "uri": doc["webViewLink"], "retrieved_at": doc["_retrieved_at"]},
            "records": recs}


def _html_table(value: str) -> list[dict]:
    rows = re.findall(r"<tr>(.*?)</tr>", value, re.S)
    cells = [[html.unescape(re.sub(r"<.*?>", "", c)).strip() for c in re.findall(r"<t[hd]>(.*?)</t[hd]>", r, re.S)] for r in rows]
    head = [h.lower() for h in cells[0]]
    return [dict(zip(head, r, strict=False)) for r in cells[1:]]


def confluence_interfaces(page: dict, retrieved_at: str) -> dict:
    url = page["_links"]["base"] + page["_links"]["webui"]
    did = f"confluence-{page['id']}"
    recs = [{"kind": "document", "id": did, "source_uri": url,
             "fields": {"title": page["title"], "url": url, "version": str(page["version"]["number"])}}]
    for row in _html_table(page["body"]["storage"]["value"]):
        a, b = [x.strip() for x in row["between"].split("/")]
        rec = {"a": a, "b": b, "type": row.get("type"), "exchanges": [x.strip() for x in row.get("exchanges", "").split(";") if x.strip()],
               "status": row.get("status"), "owner": row.get("owner"), "spec": url, "doc": f"document:{did}"}
        recs.append({"kind": "interface", "id": row["id"], "fields": _drop_empty(rec), "source_uri": url})
    return {"source": {"connector": "confluence", "uri": url, "retrieved_at": retrieved_at}, "records": recs}


# 3. Spreadsheets -> part


def sheet_bom(sheet: dict, retrieved_at: str) -> dict:
    head, *rows = sheet["values"]
    recs = []
    for row in rows:
        r = dict(zip(head, row, strict=False))
        weeks = r.get("Lead time (weeks)")
        rec = {"description": r.get("Description"), "qty": int(r["Qty"]) if r.get("Qty") else None,
               "supplier": r.get("Vendor"), "lead_time_days": int(weeks) * 7 if weeks else None,
               "status": BOM_STATUS.get((r.get("Status") or "").lower()), "needed_by": r.get("Need by")}
        recs.append({"kind": "part", "id": r["Part No"], "fields": _drop_empty(rec)})
    return {"source": {"connector": "gsheets", "uri": f"{sheet['webViewLink']}#{sheet['range']}", "retrieved_at": retrieved_at},
            "records": recs}


# 4. Chat threads -> decisions as evidence, linked to what they name


def chat_decision(thread: dict, retrieved_at: str, decision_index: int, refs: dict[str, str]) -> dict:
    """``decision_index``: which message states the decision; ``refs``: ids named in the
    thread mapped to the kind they are known to be (the agent checks with ``show``)."""
    msgs = thread["messages"]
    text = " ".join(m["text"] for m in msgs)
    named = [f"{kind}:{i}" for i, kind in refs.items() if re.search(rf"\b{re.escape(i)}\b", text)]
    agreed = [m for m in msgs[decision_index:] if m["text"].lower().startswith("agreed")]
    when = datetime.fromtimestamp(float((agreed or msgs)[-1]["ts"]), timezone.utc).date().isoformat()
    title = re.sub(r"\s*Agreed\?*$", "", msgs[decision_index]["text"].split(":", 1)[-1].strip())
    rec = {"type": "decision", "title": title, "uri": thread["permalink"], "recorded_on": when, "supports": named,
           "notes": "Agreed by " + ", ".join(m["user_name"] for m in [msgs[decision_index], *agreed])}
    return {"source": {"connector": "slack", "uri": thread["permalink"], "retrieved_at": retrieved_at},
            "records": [{"kind": "evidence", "id": f"EV-CHAT-{when}", "fields": rec, "source_uri": thread["permalink"]}]}
