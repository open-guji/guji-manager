"""``guji decision from-events`` 出口：把旧事件文件里的 confirm 行转交 text_decision（push 闸 confirm_gate 12-15 已删，Worker 硬拦）。"""
import json

import pytest

from guji_manager import decisions_sync as ds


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
