"""GitHub issues connector (read-only).

Reads issues and pull requests through the ``gh`` CLI (``gh api``, GET only), so
it uses whatever login ``gh`` already has. Options::

    - name: tracker
      type: github
      repo: example/robot-firmware
      blocked_labels: [blocked]          # default
      kind_labels: {hazard: hazard}      # issues labelled "hazard" also become hazard objects
      id_prefix: GH-                     # id of those objects: GH-<number>
      fixture: tests/issues.json         # read a saved API response instead (offline, tests)

Every issue becomes an ``issue`` object with id ``<repo>#<number>``. Labels of
the form ``key:value`` (for example ``severity:high``) set fields on the mapped
lifecycle object. ``kind:id`` references written in the title or body (for
example ``hazard:HAZ-04``) become links.

Fetches are incremental: the newest ``updated_at`` seen is kept as a watermark
and passed as ``since`` next time, so nothing is retired from this source.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime
from typing import Any

from ettle.connectors.base import Connector, FetchResult, Record, refs_in_text
from ettle.errors import EttleError
from ettle.model import KIND_NAME_RE, coerce_fields


def _decode_stream(text: str) -> list[Any]:
    """`gh api --paginate` prints one JSON array per page, back to back."""
    dec = json.JSONDecoder()
    i, out = 0, []
    while i < len(text):
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            break
        val, i = dec.raw_decode(text, i)
        out.extend(val if isinstance(val, list) else [val])
    return out


class GitHubConnector(Connector):
    type = "github"

    def runner(self, args: list[str]) -> str:
        gh = shutil.which("gh")
        if not gh:
            raise EttleError("environment", "the GitHub CLI (gh) is not installed", {"hint": "https://cli.github.com"})
        p = subprocess.run([gh, *args], capture_output=True, text=True, timeout=300)
        if p.returncode != 0:
            raise EttleError("source_error", f"gh failed: {p.stderr.strip()[-400:]}")
        return p.stdout

    def fetch(self, watermark: Any = None) -> FetchResult:
        repo = self.options.get("repo")
        if not repo:
            raise EttleError("validation_error", f"source {self.name!r} needs repo: owner/name")
        if self.options.get("fixture"):
            items = json.loads(self.path("fixture").read_text())
        else:
            q = f"repos/{repo}/issues?state=all&per_page=100&sort=updated&direction=asc"
            if watermark:
                q += f"&since={watermark}"
            items = _decode_stream(self.runner(["api", "--method", "GET", "--paginate", q]))
        marks = [i.get("updated_at") for i in items if i.get("updated_at")]
        return FetchResult(raw=items, complete=False, watermark=max(marks) if marks else watermark)

    def normalize(self, raw: list[dict]) -> list[Record]:
        repo = self.options["repo"]
        blocked = {b.lower() for b in self.options.get("blocked_labels", ["blocked"])}
        kind_labels = {k.lower(): v for k, v in (self.options.get("kind_labels") or {}).items()}
        prefix = self.options.get("id_prefix", "GH-")
        status_map = self.options.get("status_map") or {"open": "open", "closed": "closed"}
        recs: list[Record] = []
        for it in raw:
            n = it.get("number")
            if n is None:
                continue
            labels = [lb["name"] if isinstance(lb, dict) else str(lb) for lb in it.get("labels") or []]
            low = [lb.lower() for lb in labels]
            text = f"{it.get('title') or ''}\n{it.get('body') or ''}"
            ts = None
            if it.get("updated_at"):
                ts = datetime.fromisoformat(it["updated_at"].replace("Z", "+00:00"))
            iref = f"{repo}#{n}"
            data = {
                "title": it.get("title"),
                "repo": repo,
                "number": n,
                "state": it.get("state"),
                "labels": labels,
                "url": it.get("html_url"),
                "blocked": any(lb in blocked for lb in low),
                "pull_request": "pull_request" in it,
                "updated_at": it.get("updated_at"),
                "refs": refs_in_text(text),
            }
            recs.append(Record("issue", iref, coerce_fields("issue", data), locator=it.get("html_url"), ts=ts))
            for lb in low:
                kind = kind_labels.get(lb)
                if not kind or not KIND_NAME_RE.match(kind):
                    continue
                fields: dict[str, Any] = {"title": it.get("title"), "refs": [f"issue:{iref}"]}
                for other in labels:
                    if ":" in other and not other.lower().startswith(lb + ":"):
                        k, v = other.split(":", 1)
                        fields[k.strip().lower().replace(" ", "_")] = v.strip()
                st = status_map.get(it.get("state"))
                if st and "status" not in fields:
                    fields["status"] = st
                recs.append(Record(kind, f"{prefix}{n}", coerce_fields(kind, fields), locator=it.get("html_url"), ts=ts))
        return recs
