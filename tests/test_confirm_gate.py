"""单字人裁不再推进 events 表（12-13）：push 闸＋``guji decision from-events`` 出口。"""
import json
from types import SimpleNamespace

import pytest

from guji_manager import decisions_sync as ds
from guji_manager.datastore import confirm_gate as G


def _row(i, kind="confirm", tbl="events", path="feedback/events/a.jsonl"):
    return SimpleNamespace(tbl=tbl, key=("w", f"e{i}"), cols={"kind": kind}, src_path=path)


class Cur:
    def __init__(self, have):
        self.have, self.q = have, None

    def execute(self, sql, params):
        self.q = params

    def fetchall(self):
        return [(i,) for i in self.q[1] if i in self.have]


def test_confirm_rows_only_events_confirm(monkeypatch):
    monkeypatch.delenv(G.ENV, raising=False)
    rows = [_row(1), _row(2, kind="needs_review"), _row(3, tbl="anchors"), _row(4, path="feedback/events/b.jsonl")]
    assert G.confirm_rows(rows) == {"e1": "feedback/events/a.jsonl", "e4": "feedback/events/b.jsonl"}


def test_env_allows(monkeypatch):
    monkeypatch.setenv(G.ENV, "1")
    assert G.confirm_rows([_row(1)]) == {}


def test_check_rejects_only_new_rows_and_names_the_fix():
    found = {"e1": "feedback/events/a.jsonl", "e2": "feedback/events/a.jsonl"}
    G.check(Cur({"e1", "e2"}), "w", found)                       # 库里都已有：放行
    G.check(Cur(set()), "w", {})                                  # 没有 confirm 行：放行
    with pytest.raises(SystemExit) as ei:
        G.check(Cur({"e1"}), "w", found)
    msg = str(ei.value)
    assert "1 条新事件" in msg and "guji decision from-events w feedback/events/a.jsonl" in msg and G.ENV in msg


def test_divert_event_files_moves_confirm_lines_only(tmp_path, monkeypatch):
    f = tmp_path / "x.jsonl"
    keep1 = json.dumps({"id": "n1", "kind": "needs_review"}, ensure_ascii=False) + "\n"
    c1 = json.dumps({"id": "c1", "kind": "confirm"}) + "\n"
    c2 = json.dumps({"id": "c2", "kind": "confirm"}) + "\n"
    f.write_text(keep1 + c1 + "坏行不是json\n" + c2, encoding="utf-8")
    sent = []
    monkeypatch.setattr(ds, "submit_events", lambda ws, evs, **kw: sent.append((ws, [e["id"] for e in evs])) or {"inserted": len(evs)})
    out = ds.divert_event_files("w", [f])
    assert sent == [("w", ["c1", "c2"])]
    assert out["inserted"] == 2 and out["files"][str(f)] == {"moved": 2, "kept": 2}
    assert f.read_text(encoding="utf-8") == keep1 + "坏行不是json\n"         # 别的行逐字节不动


def test_divert_dry_run_and_failure_leave_file_alone(tmp_path, monkeypatch):
    f = tmp_path / "x.jsonl"
    body = json.dumps({"id": "c1", "kind": "confirm"}) + "\n"
    f.write_text(body, encoding="utf-8")
    monkeypatch.setattr(ds, "submit_events", lambda *a, **k: pytest.fail("dry-run 不该提交"))
    assert ds.divert_event_files("w", [f], dry_run=True)["files"][str(f)]["moved"] == 1
    assert f.read_text(encoding="utf-8") == body

    def boom(*a, **k):
        raise RuntimeError("网络")
    monkeypatch.setattr(ds, "submit_events", boom)
    with pytest.raises(RuntimeError):
        ds.divert_event_files("w", [f])
    assert f.read_text(encoding="utf-8") == body                                  # 提交没成功就不动文件
