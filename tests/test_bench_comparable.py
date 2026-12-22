"""12-22 CV0 定：不可比／无基线由 manager 判，cv 的 status 不动；结果里写 comparable，下游只认 status∈{ok,regressed} 且 comparable.ok≠False。"""
import json
import sqlite3

import pytest

from guji_manager.bench import baseline as BL
from guji_manager.bench import publish as P


def _d(n=1131, vols=("1", "2"), **kw):
    d = {"bench": "layout", "book": "99k3i35yww", "status": "ok", "n": n, "vols": list(vols),
         "primary": {"name": "p", "value": 0.9}, "env": {"cv": "0.12.5", "cv_git": "a" * 40}, "metrics": {}, "guards": []}
    d.update(kw)
    return d


def test_comparability_rules():
    base = {"n": 1131, "vols": "1,2"}
    assert BL.comparability(_d(), base)["ok"] is True
    c = BL.comparability(_d(n=680, vols=("1",)), base)             # #30540：只跑册 1，n 680 对 1131
    assert c["ok"] is False and c["state"] == "不可比" and c["n"] == 680 and c["n_base"] == 1131
    assert "册集合不同" in c["reason"] and "n 相差" in c["reason"]
    assert BL.comparability(_d(n=1200), base)["ok"] is True        # 6% 以内
    assert BL.comparability(_d(n=1300), base)["state"] == "不可比"  # 15%
    nb = BL.comparability(_d(), None)
    assert nb["ok"] is False and nb["state"] == "无基线"
    assert BL.incomparable({"comparable": nb}) and not BL.incomparable(_d())      # 旧结果没有字段＝可比


def test_classify_incomparable_not_ok_not_regressed():
    base = {"n": 1131, "vols": "1,2", "run_id": "r", "cv": "0.12.12", "kind": "formal", "primary_value": 0.9}
    d = _d(n=680, vols=("1",), status="regressed")
    cls, why = BL.classify(d, {"comparable": BL.comparability(d, base)})
    assert cls == BL.INCOMPARABLE and "册集合" in why
    d2 = _d()
    assert BL.classify(d2, {"comparable": BL.comparability(d2, base)})[0] == BL.OK


class _Conn:
    """内存 sqlite 当中心库；%s 换成 ?。"""
    def __init__(self):
        self.c = sqlite3.connect(":memory:")
    def execute(self, sql, ps=()):
        return self.c.execute(sql.replace("%s", "?"), ps)
    def cursor(self):
        return self
    def fetchall(self):
        return self._cur.fetchall()
    def commit(self):
        self.c.commit()


class _C2(_Conn):
    def execute(self, sql, ps=()):
        self._cur = super().execute(sql, ps)
        return self._cur


def test_insert_attaches_comparable():
    conn = _C2()
    cur = None
    # 无基线：首条发布记「无基线」
    r1 = P.row_of_dict(_d(), "j1", b"1", "2026-12-22T00:00:00Z")
    P.insert(r1, conn)
    row = conn.execute(f"SELECT result, status FROM {P.TABLE}").fetchone()
    assert json.loads(row[0])["comparable"]["state"] == "无基线" and row[1] == "ok"       # status 不动
    # 标基线：记「基线」
    r2 = P.row_of_dict(_d(), "j2", b"2", "2026-12-22T01:00:00Z", baseline=True)
    P.insert(r2, conn)
    # 之后只跑册 1：不可比
    r3 = P.row_of_dict(_d(n=680, vols=("1",)), "j3", b"3", "2026-12-22T02:00:00Z")
    P.insert(r3, conn)
    got = {rid: json.loads(res)["comparable"] for rid, res in conn.execute(f"SELECT run_id, result FROM {P.TABLE}")}
    assert got[r2["run_id"]]["state"] == "基线"
    assert got[r3["run_id"]]["state"] == "不可比" and got[r3["run_id"]]["n_base"] == 1131
    assert [x["comparable"] for x in P.history("layout", "99k3i35yww", conn=conn)].count("不可比") == 1


def test_promote_refuses_incomparable():
    d = _d(comparable={"ok": False, "state": "不可比", "reason": "册集合不同"})
    with pytest.raises(ValueError, match="不可比"):
        P._promote_stmts(d, "0.12.13", 1, None)
