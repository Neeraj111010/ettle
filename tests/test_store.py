from datetime import datetime, timezone

from ettle.model import Event
from ettle.store.jsonl import JsonlStore


def ev(obj, ts, **data):
    return Event(
        ts=datetime(2027, 1, 1, ts, tzinfo=timezone.utc),
        project="p",
        op="upsert",
        kind="hazard",
        object_id=obj,
        data=data,
    ).with_id()


def test_append_is_idempotent_and_sorted(tmp_path):
    s = JsonlStore(tmp_path)
    a, b = ev("H1", 2, status="open"), ev("H1", 1, severity="high")
    assert len(s.append_events([a, b])) == 2
    assert len(s.append_events([a])) == 0
    assert [e.id for e in s.events()] == [b.id, a.id]


def test_torn_line_is_skipped_and_reported(tmp_path):
    s = JsonlStore(tmp_path)
    s.append_events([ev("H1", 1, status="open")])
    with open(s.path("events"), "a") as f:
        f.write('{"id": "ev-torn", "ts": ')
    assert len(s.events()) == 1
    assert any("malformed" in p for p in s.problems)
