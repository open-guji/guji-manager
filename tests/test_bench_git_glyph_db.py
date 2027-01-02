"""git 模式书仓：bench 要字形库时补建 output/glyph.db（2027-01-01 全唐文、史記 读到空库）。"""
import json
import sqlite3
import subprocess

import pytest

from guji_manager.bench import resources as R


@pytest.fixture
def ws(tmp_path, monkeypatch):
    d = tmp_path / "ws"
    (d / "output" / "glyph_store").mkdir(parents=True)
    (d / "output" / "glyph_store" / "exemplars.jsonl").write_text("{}\n", encoding="utf-8")
    (d / "workspace.yaml").write_text("id: x\nstorage: git\n", encoding="utf-8")
    monkeypatch.setattr("guji_manager._cv.central_marker", lambda _ws: None)
    return d


def _db(ws, n):
    f = ws / "output" / "glyph.db"
    f.unlink(missing_ok=True)
    c = sqlite3.connect(f)
    c.execute("create table instances(id)")
    c.executemany("insert into instances values (?)", [(i,) for i in range(n)])
    c.commit()
    c.close()


def _calls(monkeypatch, ws, rc=0):
    seen = []

    def fake(cmd, **kw):
        seen.append(cmd[1:3])
        assert kw["env"]["GUJI_GLYPH_DB"] == str(ws / "output" / "glyph.db")
        if not rc:
            _db(ws, 3)
        return subprocess.CompletedProcess(cmd, rc, "", "boom")
    monkeypatch.setattr(R.subprocess, "run", fake)
    return seen


def test_missing_or_empty_db_rebuilt_once(ws, tmp_path, monkeypatch):
    seen = _calls(monkeypatch, ws)
    _db(ws, 0)                                                   # 只有表结构的空库
    info = {}
    assert R.central(ws, tmp_path / "dh", glyph=True, info=info) == ws
    assert seen == [["glyph-db", "rebuild"]] and info["git_glyph_db"] == "rebuilt"
    R.central(ws, tmp_path / "dh", glyph=True)
    assert len(seen) == 1                                        # 真源没变：不重建
    (ws / "output" / "glyph_store" / "exemplars.jsonl").write_text("{}\n{}\n", encoding="utf-8")
    R.central(ws, tmp_path / "dh", glyph=True)
    assert len(seen) == 2                                        # 真源变了：重建


def test_users_own_db_untouched(ws, tmp_path, monkeypatch):
    """不是 bench 建的、已有内容的库不动（可能有没导出的改动）；不要字形库的 bench 也不建。"""
    seen = _calls(monkeypatch, ws)
    R.central(ws, tmp_path / "dh", glyph=False)
    _db(ws, 5)
    R.central(ws, tmp_path / "dh", glyph=True)
    assert seen == []


def test_killed_rebuild_is_redone(ws, tmp_path, monkeypatch):
    seen = _calls(monkeypatch, ws)
    _db(ws, 1)
    (ws / "output" / R.GIT_GLYPH_MARK).write_text(json.dumps({"sig": "building"}), encoding="utf-8")
    R.central(ws, tmp_path / "dh", glyph=True)
    assert len(seen) == 1


def test_rebuild_failure_is_missing_resource(ws, tmp_path, monkeypatch):
    _calls(monkeypatch, ws, rc=1)
    with pytest.raises(R.Missing, match="重建 glyph.db 失败"):
        R.central(ws, tmp_path / "dh", glyph=True)
