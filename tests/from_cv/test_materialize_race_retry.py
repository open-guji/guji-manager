"""_materialize：读的过程中工作区有新写入导致还原不一致时重读，没有新写入时照抛（10-23 A30 db sync 撞上）。"""

from __future__ import annotations

import pytest

from guji_manager.datastore import materialize as mat_mod
from guji_manager.datastore import workcopy
from guji_manager.datastore.materialize import MaterializeError


class _Src:
    def __init__(self, revs, changed=True):
        self.revs = list(revs)
        self.changed = changed

    def status(self):
        return self.revs.pop(0) if len(self.revs) > 1 else self.revs[0]

    def changes_since(self, ws, rev, limit=1):
        return 1 if self.changed else 0


def test_retries_when_write_happened_during_read(monkeypatch, tmp_path):
    calls = []

    def fake(src, ws, dest, prefixes, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise MaterializeError("admissions.jsonl: 库里有超出 n_lines 的行 [5]")
        return {"files": 1}

    monkeypatch.setattr(mat_mod, "materialize", fake)
    rev, stats = workcopy._materialize(_Src([10, 11, 11, 11]), "ws", tmp_path, None, "main")
    assert len(calls) == 2 and rev == 11 and stats == {"files": 1}


def test_raises_when_no_write_during_read(monkeypatch, tmp_path):
    def fake(src, ws, dest, prefixes, **kw):
        raise MaterializeError("真不一致")

    monkeypatch.setattr(mat_mod, "materialize", fake)
    with pytest.raises(MaterializeError):
        workcopy._materialize(_Src([10], changed=False), "ws", tmp_path, None, "main")


def test_write_during_read_catches_up_instead_of_rereading(monkeypatch, tmp_path):
    """CV0／GM4 12-01：整读期间有写入不整读重来，只增量补读 r0 之后改了的和没对上的文件。"""
    calls, deltas = [], []

    def fake(src, ws, dest, prefixes, defer=None, **kw):
        calls.append(1)
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "feedback").mkdir(exist_ok=True)
        (dest / "feedback" / "a.jsonl").write_text("old\n")
        (dest / "feedback" / "gone.jsonl").write_text("x\n")
        defer.append("feedback/b.jsonl")            # 读的时候正在被写，没对上
        return {"files": 2}

    def fake_delta(src, ws, side, cache, bucket, base, rev, reuse=None, extra=frozenset(), **kw):
        deltas.append((rev, set(extra)))
        (side / "feedback").mkdir(parents=True, exist_ok=True)
        (side / "feedback" / "a.jsonl").write_text("new\n")
        (side / "feedback" / "b.jsonl").write_text("b\n")
        return 12, {}, {"paths": ["feedback/a.jsonl", "feedback/gone.jsonl"]}

    monkeypatch.setattr(mat_mod, "materialize", fake)
    monkeypatch.setattr(workcopy, "_materialize_delta", fake_delta)
    rev, stats = workcopy._materialize(_Src([10, 11]), "ws", tmp_path / "t", None, "main")
    assert len(calls) == 1 and rev == 12 and deltas == [(10, {"feedback/b.jsonl"})]
    assert stats["caught_up"] == 3 and stats["deferred"] == 1
    t = tmp_path / "t" / "feedback"
    assert (t / "a.jsonl").read_text() == "new\n" and (t / "b.jsonl").read_text() == "b\n"
    assert not (t / "gone.jsonl").exists()


def test_catch_up_not_converging_names_busy_files(monkeypatch, tmp_path):
    """补读 8 轮还不一致：明确报错、说清哪些文件一直在变，不装不一致的库（CV0 12-01）。"""
    def fake(src, ws, dest, prefixes, defer=None, **kw):
        dest.mkdir(parents=True, exist_ok=True)
        return {"files": 1}

    monkeypatch.setattr(mat_mod, "materialize", fake)
    monkeypatch.setattr(workcopy, "_materialize_delta", lambda *a, **k: None)
    monkeypatch.setattr(workcopy, "_remote_delta", lambda *a, **k: ({"feedback/events/x.jsonl"}, set(), set(), {}))
    with pytest.raises(SystemExit, match="feedback/events/x.jsonl"):
        workcopy._materialize(_Src([10, 11]), "ws", tmp_path / "t", None, "main")


def test_pin_base_uses_local_sha_for_files_newer_in_manifest(tmp_path):
    (tmp_path / "a.jsonl").write_bytes(b"rN\n")
    loc = lambda rel: (tmp_path / rel) if (tmp_path / rel).is_file() else None  # noqa: E731
    out = workcopy._pin_base({"a.jsonl": "newer", "p.png": "img"}, loc)
    assert out["a.jsonl"] == workcopy.sha256(b"rN\n") and out["p.png"] == "img"
