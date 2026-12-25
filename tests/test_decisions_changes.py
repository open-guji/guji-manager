"""decisions_sync 走 Worker 变更流（/v1/decision/changes，12-25 CV0 Worker v0.2.0）：假客户端验首次接入、增量追、改册名、撤销、整拉重来的三个条件。"""
import json

import pytest

pytest.importorskip("open_guji_cv.core.decision_rows")

from guji_manager import decisions_sync as ds  # noqa: E402
from guji_manager.decisions_client import DecisionError  # noqa: E402


def _row(i, book="01", **kw):
    return {"ws": "w1", "id": f"e{i}", "book": book, "unit": "cell", "u": i, "u2": None, "cell_key": f"{book}:1:2:{i}", "sub": None, "kind": "confirm",
            "value": "字", "item": None, "item_ver": None, "level": "human", "submitted_by": "x", "source": "", "batch": "B", "ts": "2026-12-01T00:00:00Z",
            "note": "", "extra": {}, "confirmed": 1, "confirmed_by": "auto", "confirmed_at": None, "consumed": None, "consumed_ver": None, "consumed_at": None, **kw}


class Fake:
    """假 Worker：TABLE 是现行表，LOG 是变更流（seq 从 1 起）。"""

    def __init__(self):
        self.table: dict[str, dict] = {}
        self.log: list[dict] = []
        self.epoch = "ep1"
        self.purged_upto = 0
        self.calls: list[tuple] = []

    def put(self, row):
        op = "u" if row["id"] in self.table else "i"
        self.table[row["id"]] = row
        self.log.append({"seq": len(self.log) + 1, "op": op, "id": row["id"], "row": row})

    def delete(self, i):
        self.table.pop(i, None)
        self.log.append({"seq": len(self.log) + 1, "op": "d", "id": i, "row": None})

    def changes(self, ws, since=0, *, limit=1000, compact=True):
        self.calls.append(("changes", since))
        hits = [c for c in self.log if c["seq"] > since][:limit]
        more = len([c for c in self.log if c["seq"] > since]) > limit
        return {"ws": ws, "epoch": self.epoch, "purged_upto": self.purged_upto, "min_seq": 1, "first_seq": 1, "max_seq": len(self.log),
                "cursor": hits[-1]["seq"] if hits else since, "has_more": more, "changes": hits}

    def rows_page(self, ws, *, since_seq=0, level=None, book=None, limit=1000, cache=False):
        self.calls.append(("rows", since_seq))
        rows = [dict(r, seq=i + 1) for i, r in enumerate(self.table.values()) if i + 1 > since_seq and (not level or r["level"] == level)][:limit]
        return rows, (rows[-1]["seq"] if rows else since_seq), False


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(ds, "_void_max", lambda ws, branch="main": 0)
    monkeypatch.setattr(ds, "_void_since", lambda ws, s, branch="main": ([], s))
    return Fake(), tmp_path


def _ids(root, book):
    p = root / f"{book}.jsonl"
    return [json.loads(x)["id"] for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def _root(home):
    return home / "main" / "w1" / "feedback" / "decisions"


def test_first_pull_records_cursor_then_incremental_only_changes(env):
    f, home = env
    for i in (1, 2, 3):
        f.put(_row(i))
    r = ds.pull(home, "w1", client=f)
    assert r["mode"] == "full+changes" and sorted(_ids(_root(home), "01")) == ["e1", "e2", "e3"]
    st = json.loads((_root(home) / ds.STATE).read_text(encoding="utf-8"))
    assert st["chg_epoch"] == "ep1" and st["chg_cursor"] == 3
    f.put(_row(4)); f.put(_row(2, value="另"))
    f.calls.clear()
    r = ds.pull(home, "w1", client=f)
    assert r["mode"] == "changes" and r["new_rows"] == 2 and all(c[0] == "changes" for c in f.calls)      # 不再 rows_page、不整刷读者票
    rows = [json.loads(x) for x in (_root(home) / "01.jsonl").read_text(encoding="utf-8").splitlines()]
    assert sorted(x["id"] for x in rows) == ["e1", "e2", "e3", "e4"] and [x for x in rows if x["id"] == "e2"][0]["value"] == "另"


def test_delete_and_book_rename(env):
    f, home = env
    for i in (1, 2, 3):
        f.put(_row(i))
    ds.pull(home, "w1", client=f)
    f.delete("e1")
    f.put(_row(2, book="02"))                       # 改册名：同 id 换册
    ds.pull(home, "w1", client=f)
    assert sorted(_ids(_root(home), "01")) == ["e3"] and _ids(_root(home), "02") == ["e2"]
    f.delete("e3")
    ds.pull(home, "w1", client=f)
    assert not (_root(home) / "01.jsonl").exists()   # 整册空了删文件


@pytest.mark.parametrize("how", ["epoch", "purged", "cursor_ahead"])
def test_full_redo_conditions(env, how):
    f, home = env
    for i in (1, 2):
        f.put(_row(i))
    ds.pull(home, "w1", client=f)
    f.table.pop("e1")                                # 变更流里没有这次删除（模拟被清掉的历史）
    if how == "epoch":
        f.epoch = "ep2"
    elif how == "purged":
        f.purged_upto = 5
    else:
        f.log = f.log[:1]                            # max_seq 小于本机游标
    f.calls.clear()
    r = ds.pull(home, "w1", client=f)
    assert r["mode"] == "full+changes" and _ids(_root(home), "01") == ["e2"]      # 整拉并剔本机多出来的旧行
    assert any(c[0] == "rows" for c in f.calls)


def test_changes_during_full_pull_are_chased_from_S(env, monkeypatch):
    f, home = env
    f.put(_row(1))
    orig = f.rows_page

    def rp(*a, **k):
        out = orig(*a, **k)
        if not getattr(f, "_hit", False):
            f._hit = True
            f.put(_row(9))                           # 整拉进行中又有新变更
        return out
    monkeypatch.setattr(f, "rows_page", rp)
    ds.pull(home, "w1", client=f)
    assert sorted(_ids(_root(home), "01")) == ["e1", "e9"]


def test_unsupported_endpoint_falls_back_to_rows(env, monkeypatch):
    f, home = env
    f.put(_row(1))

    def boom(*a, **k):
        raise DecisionError(404, "not_found", "no route")
    monkeypatch.setattr(f, "changes", boom)
    r = ds.pull(home, "w1", client=f)
    assert r["mode"] == "rows" and _ids(_root(home), "01") == ["e1"]


def test_env_off_uses_rows(env, monkeypatch):
    f, home = env
    f.put(_row(1))
    monkeypatch.setenv("GUJI_DECISIONS_CHANGES", "0")
    r = ds.pull(home, "w1", client=f)
    assert r["mode"] == "rows" and not any(c[0] == "changes" for c in f.calls)
