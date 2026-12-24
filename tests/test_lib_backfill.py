"""放行格回库的选格与配置（`ops/lib_backfill.py`）。取图、核验、入库要整套 cv 环境，不在这里测。"""
import collections
import sqlite3

import pytest

from guji_manager.ops import lib_backfill as LB


def _state(counts=None, in_lib=(), evicted=()):
    return {"counts": collections.Counter(counts or {}), "in_lib": set(in_lib), "evicted": set(evicted)}


def _cell(ch, channel="rare_ref", cov=0.9, admit=True):
    return {"admit": admit, "char": ch, "channel": channel, "evidence": {"cov": cov}}


def test_select_tiers_and_caps():
    cells = {
        "001:1:1:1": _cell("樹", cov=0.80),
        "001:2:1:1": _cell("樹", cov=0.95),
        "001:3:1:1": _cell("之", channel="match_ref"),      # 乙档：库里不足 cap（20）就是候选
        "001:3:2:1": _cell("之", channel="witness3"),       # 丙档：库里已够 thin（3）例，不选
        "001:4:1:1": _cell("以", channel="match_ref"),      # 库里已满 cap
        "001:5:1:1": _cell("蟲", admit=False),              # 没放行
        "001:6:1:1": _cell("⿰木寸"),                       # 不是单个汉字
        "001:7:1:1": _cell("瘞", channel="witness3"),       # 丙档：库里 0 例，选
        "001:7:2:1": _cell("瘞", channel="rare_ref", cov=0.5),   # 乙档排在丙档前
        "001:8:1:1": _cell("鄲", channel="context"),        # 文意通道不在名单
        "001:9:1:1": _cell("已", channel="match_ref"),      # 按文意定的字组不进
    }
    cand, stat = LB.select(cells, _state({"之": 3, "以": 20}), set(), ref_pool=False)
    assert cand == {"樹": ["001:2:1:1", "001:1:1:1"], "之": ["001:3:1:1"], "瘞": ["001:7:2:1", "001:7:1:1"]}
    assert stat["放行格"] == 10 and stat["不是单个汉字"] == 1 and stat["文意字组"] == 1


def test_select_match_ref_gap():
    cells = {k: _cell("郎", channel="match_ref") for k in ("001:1:1:1", "001:2:1:1", "001:3:1:1", "001:4:1:1")}
    gm = {"001:1:1:1": {"candidates": [["郎", 0.99], ["郞", 0.989]]},       # 两形贴得近：不进
          "001:2:1:1": {"candidates": [["郎", 0.99], ["朗", 0.95]]},
          "001:3:1:1": {"candidates": [["朗", 0.99]]}}                      # 放行字不在候选里：不进；第 4 格没有记录：不进
    cand, stat = LB.select(cells, _state(), set(), gm=gm, ref_pool=False)
    assert cand == {"郎": ["001:2:1:1"]} and stat["match_ref 分差不足"] == 3
    assert LB.match_gap({"candidates": [["郎", 0.99]]}, "郎") == pytest.approx(0.99)


def test_spread():
    ks = [str(i) for i in range(10)]
    assert LB.spread(ks, 4) == ["0", "3", "6", "9"] and LB.spread(ks[:3], 6) == ks[:3]
    assert LB.spread(ks, 1) == ["0"] and LB.spread(ks, 0) == []


def _v(*xs):
    import numpy as np
    a = np.array(xs, dtype=np.float32)
    return a / np.linalg.norm(a)


def test_pick_diverse_farthest_first_and_dedup():
    exist = [_v(1, 0, 0)]
    cands = [(_v(1, 0.01, 0), False),      # 与已有例几乎一样：重复
             (_v(1, 0.5, 0), False),
             (_v(1, 1, 0), False),         # 离已有例最远：先挑
             (_v(1, 0.6, 0), True)]        # 丙档：已有例不足 thin 才用
    chosen, dropped = LB.pick_diverse(exist, cands, 2, n_exist=1, dup_sim=0.97, far_sim=0.1)
    assert [i for i, _ in chosen] == [2, 1] and dropped[0][0] == "dup"
    chosen, _ = LB.pick_diverse(exist, cands[:1] + cands[3:], 2, n_exist=1, dup_sim=0.97, far_sim=0.1)
    assert [i for i, _ in chosen] == [1]                       # 乙档没有了才用丙档
    chosen, _ = LB.pick_diverse(exist, cands[3:], 2, n_exist=3, dup_sim=0.97, far_sim=0.1)
    assert chosen == []                                        # 已够 thin 例，丙档不进


def test_pick_diverse_outlier_and_empty_lib():
    far = (_v(0, 0, 1), False)
    chosen, dropped = LB.pick_diverse([_v(1, 0, 0)] * 3, [far], 2, n_exist=3, dup_sim=0.97, far_sim=0.5)
    assert chosen == [] and dropped[0][0] == "far"             # 已有 3 例而全都不像：离群，不自动进
    chosen, dropped = LB.pick_diverse([_v(1, 0, 0)], [far], 2, n_exist=1, dup_sim=0.97, far_sim=0.5)
    assert [i for i, _ in chosen] == [0]                       # 例数还少时不判离群
    chosen, _ = LB.pick_diverse([], [(_v(1, 0, 0), False), (_v(1, 0.01, 0), False), (_v(0, 1, 0), False)], 2, n_exist=0)
    assert [i for i, _ in chosen] == [0, 2]                    # 库里没有例：先取第一个，再取离它最远的；重复的不取


def test_select_skips_in_lib_human_and_evicted_cells():
    cells = {k: _cell("樹") for k in ("001:1:1:1", "001:2:1:1", "001:3:1:1", "001:4:1:1")}
    cand, stat = LB.select(cells, _state(in_lib={"v2:001:1:1:1"}, evicted={"v2:001:3:1:1"}), {"001:2:1:1"}, ref_pool=False)
    assert cand == {"樹": ["001:4:1:1"]}
    assert (stat["已在库"], stat["已有人裁"], stat["曾撤过库"]) == (1, 1, 1)


def test_select_skips_half_cell_vis_ruling():
    """夹注半格看图放行（evidence.half）默认不回库，即使通道被配置进名单。"""
    half = {"admit": True, "char": "必", "channel": "rare_ref", "evidence": {"cov": 0.9, "half": True}}
    cells = {"001:1:1:1a": half, "001:1:2:1": _cell("必")}
    cand, stat = LB.select(cells, _state(), set(), ref_pool=False)
    assert cand == {"必": ["001:1:2:1"]} and stat["半格看图放行"] == 1


def test_select_skips_verdict_diff():
    """定字时字形对照判「异」的格多是切坏的，不回库。"""
    bad = {"admit": True, "char": "八", "channel": "match_ref", "evidence": {"cov": 0.83, "verdict": "diff"}}
    cells = {"001:1:1:1": bad, "001:1:2:1": _cell("八", channel="match_ref")}
    cand, stat = LB.select(cells, _state(), set(), ref_pool=False)
    assert cand == {"八": ["001:1:2:1"]} and stat["对照判异"] == 1


def test_lib_state_counts_only_live_instances(tmp_path):
    """撤库不删 exemplars 的行：刻例数要连 instances 数，不然撤掉的字会被当成「已有例」而不补。"""
    p = tmp_path / "g.db"
    c = sqlite3.connect(p)
    c.executescript("""
        CREATE TABLE glyphs(glyph_id INTEGER PRIMARY KEY, char TEXT);
        CREATE TABLE instances(instance_id TEXT PRIMARY KEY);
        CREATE TABLE exemplars(glyph_id INTEGER, instance_id TEXT);
        CREATE TABLE admissions(instance_id TEXT);
        CREATE TABLE evictions(instance_id TEXT);
        INSERT INTO glyphs VALUES (1,'樹'),(2,'榭');
        INSERT INTO instances VALUES ('v2:a'),('v2:b');
        INSERT INTO admissions VALUES ('v2:a'),('v2:b');
        INSERT INTO exemplars VALUES (2,'v2:a'),(2,'v2:b'),(1,'v2:gone');
        INSERT INTO evictions VALUES ('v2:gone');
    """)
    c.commit()
    c.close()
    st = LB.lib_state(p)
    assert st["counts"] == {"榭": 2} and st["evicted"] == {"v2:gone"} and st["in_lib"] == {"v2:a", "v2:b"}


def test_lib_state_skips_borrowed(tmp_path):
    """借来的刻例不算本书已有例：借库的新书，本书没有的字要能补。"""
    p = tmp_path / "g.db"
    c = sqlite3.connect(p)
    c.executescript("""
        CREATE TABLE glyphs(glyph_id INTEGER PRIMARY KEY, char TEXT);
        CREATE TABLE instances(instance_id TEXT PRIMARY KEY);
        CREATE TABLE exemplars(glyph_id INTEGER, instance_id TEXT);
        CREATE TABLE admissions(instance_id TEXT);
        CREATE TABLE evictions(instance_id TEXT);
        CREATE TABLE borrowed(instance_id TEXT PRIMARY KEY, store TEXT);
        INSERT INTO glyphs VALUES (1,'樹'),(2,'榭');
        INSERT INTO instances VALUES ('v2:own'),('v2:b1'),('v2:b2'),('v2:b3');
        INSERT INTO admissions VALUES ('v2:own');
        INSERT INTO exemplars VALUES (2,'v2:own'),(1,'v2:b1'),(1,'v2:b2'),(1,'v2:b3');
        INSERT INTO borrowed VALUES ('v2:b1','x'),('v2:b2','x'),('v2:b3','x');
    """)
    c.commit()
    c.close()
    assert LB.lib_state(p)["counts"] == {"榭": 1}


def test_config(tmp_path):
    assert LB.config(tmp_path) == {"channels": LB.CHANNELS, "cap": LB.CAP}      # 缺省开
    y = tmp_path / "workspace.yaml"
    y.write_text("glyph_lib:\n  auto_backfill: false\n", encoding="utf-8")
    assert LB.config(tmp_path) is None
    y.write_text("glyph_lib:\n  auto_backfill: true\n", encoding="utf-8")
    assert LB.config(tmp_path) == {"channels": LB.CHANNELS, "cap": LB.CAP}
    y.write_text("glyph_lib:\n  auto_backfill: {cap: 5, channels: [rare_ref]}\n", encoding="utf-8")
    assert LB.config(tmp_path) == {"channels": ("rare_ref",), "cap": 5}
    y.write_text("glyph_lib:\n  auto_backfill: {per_book: 3, dup_sim: 0.95, tier_c: [witness3]}\n", encoding="utf-8")
    assert LB.config(tmp_path) == {"channels": LB.CHANNELS, "cap": LB.CAP, "per_book": 3, "dup_sim": 0.95,
                                   "tier_c": ("witness3",)}
    y.write_text("glyph_lib:\n  auto_backfill: {caps: 5}\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        LB.config(tmp_path)


def test_apply_problem_guards(tmp_path, monkeypatch):
    """入库前核：部分副本、glyph.db 比账本旧都拒（2026-11-18）。不是中心库工作区的不查。"""
    import json
    from guji_manager.datastore import workcopy as W
    from guji_manager.ops import central_glyph as CG
    monkeypatch.delenv("GUJI_GLYPH_DB", raising=False)
    monkeypatch.setattr(CG, "_db_path", lambda ws: tmp_path / "glyph.db")
    ws = tmp_path / "ws"
    ws.mkdir()
    assert LB.apply_problem(ws) is None                               # 没有 .central.json
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home"))
    (ws / ".central.json").write_text(json.dumps({"ws": "t", "branch": "main"}), encoding="utf-8")
    data = W.data_dir(ws)
    data.mkdir(parents=True)
    W.write_state(data, ws="t", rev=1, base={})
    assert LB.apply_problem(ws) is None
    W.write_state(data, ws="t", rev=1, base={}, exclude=["feedback/lists/proofing/"])
    assert "部分副本" in LB.apply_problem(ws)
    W.write_state(data, ws="t", rev=1, base={}, **{W.GLYPH_DB_STALE: True})
    assert "比字形账本旧" in LB.apply_problem(ws)


def test_auto_backfill_partial_copy_is_note_not_failure(tmp_path, monkeypatch, capsys):
    """任务库执行方是部分副本：整册跑完不去回库、只给一行说明，不报「回库失败」（GM2 11-23，ZM #16511/#16520）。"""
    import json
    import types
    from guji_manager import _cv
    from guji_manager.datastore import workcopy as W
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home"))
    (ws / ".central.json").write_text(json.dumps({"ws": "t", "branch": "main"}), encoding="utf-8")
    data = W.data_dir(ws)
    data.mkdir(parents=True)
    W.write_state(data, ws="t", rev=1, base={}, exclude=["feedback/lists/proofing/"])
    monkeypatch.setattr(_cv, "workspace_root", lambda: ws)
    monkeypatch.setattr(LB, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("部分副本不该回库")))
    eng = types.SimpleNamespace(book=types.SimpleNamespace(id="vol20"))
    LB.auto_backfill(types.SimpleNamespace(pages="all"), eng, ["seed_admit"])
    out = capsys.readouterr().out
    assert "ⓘ 放行格回库" in out and "部分副本" in out and "失败" not in out and "vol20" in out
    W.write_state(data, ws="t", rev=1, base={})                       # 整拉的照旧回库
    called = []
    monkeypatch.setattr(LB, "run", lambda books, **k: called.append(books) or {})
    LB.auto_backfill(types.SimpleNamespace(pages="all"), eng, ["seed_admit"])
    assert called == [["vol20"]]


# ---- 抢首位核验（cv #1679 BackfillProbe.steal_check，2026-11-18 史記 r80） ----

def test_steal_drop_only_harm_without_help():
    sim = {"harm": {"蒍": ["01:1:1:1", "01:2:1:1"], "揄": ["01:3:1:1"], "<爲>": ["01:4:1:1"], "庾": []},
           "help": {"揄": ["01:5:1:1"]}}
    # 揄 有害也有帮→留；<爲> 不是这批新字→不管；庾 没害→留
    assert LB.steal_drop(sim, {"蒍", "揄", "庾"}) == {"蒍": ["01:1:1:1", "01:2:1:1"]}
    assert LB.steal_drop({}, {"蒍"}) == {}


def test_config_steal_keys(tmp_path):
    y = tmp_path / "workspace.yaml"
    y.write_text("glyph_lib:\n  auto_backfill: {steal_check: false, steal_cells_max: 0}\n", encoding="utf-8")
    assert LB.config(tmp_path) == {"channels": LB.CHANNELS, "cap": LB.CAP, "steal_check": False, "steal_cells_max": 0}


class _Ctx:
    """假 RunContext：字块图一律给一张小黑块；kNN 参数取不到走缺省。"""
    def __init__(self, missing=()):
        self.missing = set(missing)

    def image(self, kind, key):
        import numpy as np
        if key in self.missing:
            return None
        a = np.full((40, 40), 255, np.uint8)
        a[10:30, 10:30] = 0
        return a


def _picks(*pairs):
    import cv2
    import numpy as np
    png = cv2.imencode(".png", np.zeros((40, 40), np.uint8))[1].tobytes()
    return [(ch, k, png, {"channel": "rare_ref"}, {"tpl_top1": ch}) for ch, k in pairs]


def test_steal_gate_samples_cells_and_skips_new(monkeypatch):
    pytest.importorskip("cv2")
    monkeypatch.setattr(LB, "_norm", lambda img: img)
    monkeypatch.setattr(LB, "_knn_params", lambda ctx: {"knn_k": 15, "per_char": 3, "per_char_top": 10})
    from guji_manager import _cv
    monkeypatch.setattr(_cv, "binarize_page", lambda img, edge_margin=0: img, raising=False)
    seen = {}

    class Probe:
        def __init__(self, db, **kw):
            seen["kw"] = kw

        def steal_check(self, new_items, cells):
            seen["new"] = [k for k, _c, _n in new_items]
            seen["cells"] = [k for k, _c, _n in cells]
            return {"harm": {"蒍": [cells[0][0]]}, "help": {}, "checked": len(cells), "cells": len(cells)}

    sa = {f"01:{i}:1:1": {"admit": True, "char": "為"} for i in range(10)}
    sa["01:99:1:1"] = {"admit": True, "char": "蒍"}          # 本批新例自己：不当回放格
    sa["01:98:1:1"] = {"admit": False, "char": "之"}         # 没放行
    cs = {k: {"patch_key": k} for k in sa}
    drop, info = LB.steal_gate("01", _picks(("蒍", "01:99:1:1")), sa, cs, _Ctx(), "g.db", cells_max=4, probe_cls=Probe)
    assert seen["new"] == ["01:99:1:1"] and len(seen["cells"]) == 4 and "01:99:1:1" not in seen["cells"]
    assert seen["kw"] == {"knn_k": 15, "per_char": 3, "per_char_top": 10}
    assert drop == {"蒍": [seen["cells"][0]]} and info["sampled"] and info["dropped"] == ["蒍"]
    assert "img_s" in info and "sim_s" in info


def test_steal_gate_probe_missing_is_loud(monkeypatch):
    import sys

    from guji_manager import _cv

    real = _cv.__getattr__
    monkeypatch.setitem(sys.modules, "guji_manager.ops.backfill_probe", None)   # 探针载入不了 → import 报 ImportError

    def boom(name):
        if name == "binarize_page":
            return lambda img, edge_margin=0: img
        return real(name)
    monkeypatch.setattr(_cv, "__getattr__", boom)
    said = []
    drop, info = LB.steal_gate("01", _picks(("蒍", "01:9:1:1")), {}, {}, _Ctx(), "g.db", say=said.append)
    assert drop == {} and "没做抢首位核验" in info["skipped"] and said
    rep = {"stat": {}, "picks": 1, "chars": 1, "steal_check": [info]}
    assert "⚠ 01 没做抢首位核验" in LB.summary(rep)
    assert "抢首位核验未开" in LB.summary({"stat": {}, "picks": 1, "chars": 1, "steal_check": None})


def test_backfill_probe_is_local():
    """探针 12-07 从 cv 搬进本包（`ops/backfill_probe`）：闸直接用它，老写法 `_cv.BackfillProbe` 也指向这份。"""
    from guji_manager import _cv
    from guji_manager.ops.backfill_probe import BackfillProbe
    assert _cv._LOCAL["BackfillProbe"] == ("ops.backfill_probe", "BackfillProbe")
    assert _cv.BackfillProbe is BackfillProbe


def test_steal_check_default_off():
    """真格实测分不开好坏（史記第 02 册），缺省关；要用的书在 workspace.yaml 开。"""
    import inspect
    assert LB.STEAL_CHECK is False and inspect.signature(LB.run).parameters["steal_check"].default is False


def test_backfill_payload_ocr_channel_and_provenance():
    from guji_manager.feedback.consumers import _backfill_meta
    from guji_manager.feedback.levels import event_level
    meta = {"channel": "rare_ref", "tier": "b", "verdict": "same", "cov": 0.9, "patch_key": "pk"}
    p = LB.backfill_payload("曰", meta, {"ok": True})
    assert p["ocr_channel"] == "rare_ref"
    assert (p["level"], p["by"], p["channel"]) == ("machine", "lib_backfill", "script")
    assert event_level({"kind": "confirm", "actor": "model", "payload": p}) is None   # 仍不算钉
    # 重放：新事件读 ocr_channel，老事件（无 ocr_channel）读 channel
    assert _backfill_meta(p)["channel"] == "rare_ref"
    assert _backfill_meta({"channel": "rare_ref", "tier": "b"})["channel"] == "rare_ref"


def _glyph_db(tmp_path, borrowed=(), edition=None):
    from guji_manager._cv import GlyphDB
    db = GlyphDB(tmp_path / "g.db")
    db.conn.execute("CREATE TABLE IF NOT EXISTS borrowed (instance_id TEXT PRIMARY KEY, store TEXT)")
    for i in borrowed:
        db.conn.execute("INSERT INTO borrowed VALUES (?, 'x')", (i,))
    if edition:
        db.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('book_edition', ?)", (edition,))
    db.conn.commit()
    return db


def test_borrowed_clash_and_ids(tmp_path, monkeypatch):
    """汉书 01 借史記（史記也有 01 册）：v2:01:… 同号的实例是别书那格；旧 cv 上回库／人裁都不能进（GM2 11-28）。"""
    from guji_manager.feedback import consumers as C
    monkeypatch.setattr(C, "cv_handles_borrow_clash", lambda: False)
    db = _glyph_db(tmp_path, borrowed=["v2:01:105:4:5"])
    assert C.borrowed_clash(db, "v2:01:105:4:5") and not C.borrowed_clash(db, "v2:01:105:4:6")
    assert C.clash_blocks(db, "v2:01:105:4:5")
    db.close()
    assert LB._borrowed_ids(tmp_path / "g.db") == {"v2:01:105:4:5"}
    assert LB._borrowed_ids(tmp_path / "none.db") == frozenset()


def test_borrowed_clash_lifted_when_cv_drops_borrowed(tmp_path, monkeypatch):
    """cv #1989 起 admit_instance 遇同号先摘借来那份、本书例照本格图进：同号格照常选、照常进（不再一律跳过）。"""
    from guji_manager.feedback import consumers as C
    assert C.cv_handles_borrow_clash()           # 测试装的 cv dev 已含 #1989
    monkeypatch.setattr(C, "cv_handles_borrow_clash", lambda: True)
    db = _glyph_db(tmp_path, borrowed=["v2:01:105:4:5"])
    assert C.borrowed_clash(db, "v2:01:105:4:5") and not C.clash_blocks(db, "v2:01:105:4:5")
    db.close()
    assert LB._borrowed_ids(tmp_path / "g.db") == frozenset()


def test_borrowed_clash_no_table(tmp_path):
    from guji_manager._cv import GlyphDB
    from guji_manager.feedback.consumers import borrowed_clash
    db = GlyphDB(tmp_path / "g.db")
    assert not borrowed_clash(db, "v2:01:1:1:1")
    db.close()


def test_ensure_book_edition_writes_meta_only(tmp_path, monkeypatch):
    """新书第一次回库：只补 meta.book_edition，不动借来的字形行（set-edition 会把它们改归本书）。"""
    (tmp_path / "workspace.yaml").write_text("id: 988g89tszv\n", encoding="utf-8")
    monkeypatch.setattr("guji_manager._cv.workspace_root", lambda: tmp_path, raising=False)
    db = _glyph_db(tmp_path)
    db.conn.execute("INSERT INTO glyphs (edition_tag, char, status, n_confirmed, updated_at) VALUES ('988g3f0wsu','王','sparse',1,'t')")
    db.conn.commit()
    db.close()
    LB._ensure_book_edition(tmp_path / "g.db")
    db = _glyph_db(tmp_path)
    assert db.book_edition() == "988g89tszv"
    assert db.conn.execute("SELECT edition_tag FROM glyphs").fetchall() == [("988g3f0wsu",)]
    db.close()


def test_ensure_book_edition_keeps_existing(tmp_path, monkeypatch):
    monkeypatch.setattr("guji_manager._cv.workspace_root", lambda: tmp_path / "nope", raising=False)
    _glyph_db(tmp_path, edition="abc").close()
    LB._ensure_book_edition(tmp_path / "g.db")
    db = _glyph_db(tmp_path)
    assert db.book_edition() == "abc"
    db.close()


# ── 切分旗只记不跳（CV3 12-24，CV0 定：误跳率超 1% 先只记旗）────────────────

def _page(tmp_path, book, pg, hs, scratch_idx=None, ref_ids=()):
    """造一页产物：一列、框高 hs；cell_shrink 一份，align_ref 一份（ref_ids 里的格有整理本字）。"""
    import json
    chars, y = [], 0.0
    for i, h in enumerate(hs, 1):
        c = {"id": f"{book}:{pg}:1:{i}", "cell_type": "char", "bbox_page": [0.0, y, 100.0, y + h], "flags": []}
        if i == scratch_idx:
            c["flags"] = ["scratch_suspect"]
        chars.append(c)
        y += h + 10
    (tmp_path / book / "cell_shrink").mkdir(parents=True, exist_ok=True)
    (tmp_path / book / "align_ref").mkdir(parents=True, exist_ok=True)
    (tmp_path / book / "cell_shrink" / f"p{pg:04d}.json").write_text(
        json.dumps({"v": {"columns": [{"col": 1, "chars": chars}]}}), encoding="utf-8")
    (tmp_path / book / "align_ref" / f"p{pg:04d}.json").write_text(
        json.dumps({"v": {"chars": [{"id": i, "align_char": "字"} for i in ref_ids], "coord": []}}), encoding="utf-8")


def test_seg_flags_records_tall_box_and_scratch_without_skipping(tmp_path):
    pytest.importorskip("open_guji_cv.steps.seed_admit_cell_state")
    _page(tmp_path, "bk", 1, [100, 100, 160, 100, 100, 100], scratch_idx=5)
    got = LB.seg_flags(tmp_path, "bk", ["bk:1:1:3", "bk:1:1:5", "bk:1:1:2"])
    assert got["bk:1:1:3"]["tall_box"]["ratio"] == 1.6 and "bk:1:1:2" not in got
    assert got["bk:1:1:5"] == {"scratch_suspect": True}


def test_seg_flags_tall_box_needs_empty_ref_and_readable_pages(tmp_path):
    pytest.importorskip("open_guji_cv.steps.seed_admit_cell_state")
    _page(tmp_path, "bk", 2, [100, 100, 160, 100, 100, 100], ref_ids=["bk:2:1:3"])
    assert LB.seg_flags(tmp_path, "bk", ["bk:2:1:3"]) == {}            # 整理本有字：不判
    assert LB.seg_flags(tmp_path, "bk", ["bk:9:1:1"]) == {}            # 读不到页：不报
    (tmp_path / "bk" / "align_ref" / "p0002.json").unlink()
    assert LB.seg_flags(tmp_path, "bk", ["bk:2:1:3"]) == {}            # 缺 align_ref：不判（同 cv）


def test_backfill_meta_carries_seg_flags():
    from guji_manager.feedback import consumers as C
    p = {"channel": "script", "ocr_channel": "match_ref", "tier": "b", "verdict": "same", "cov": 0.9, "verify": {},
         "seg_flags": {"tall_box": {"ratio": 1.6}}}
    assert C._backfill_meta(p)["seg_flags"] == {"tall_box": {"ratio": 1.6}}
    assert "seg_flags" not in C._backfill_meta({"channel": "x"})


def test_seg_flags_missing_cv_function_is_silent(tmp_path, monkeypatch):
    """装的 cv 没有 tall_box_defects：照旧入库、不带键、不报错。"""
    from guji_manager import _cv
    _page(tmp_path, "bk", 3, [100, 100, 160, 100, 100, 100])
    monkeypatch.setattr(_cv, "_FALLBACK", {k: v for k, v in _cv._FALLBACK.items() if k not in ("tall_box_defects", "SCRATCH_FLAG")})
    assert LB.seg_flags(tmp_path, "bk", ["bk:3:1:3"]) == {}


def test_glyphdb_admit_seg_flag_helper_records_and_is_silent(monkeypatch, tmp_path):
    """人裁入库路径用的 _seg_flag_of：命中记旗、读不到页产物返回 {}、同格只算一次。"""
    from guji_manager.feedback import consumers as C
    from guji_manager import seg_flags as L
    calls = []
    monkeypatch.setattr(L, "seg_flags", lambda root, b, ks: calls.append(ks) or {"b:1:2:3": {"scratch_suspect": True}})
    memo = {}
    assert C._seg_flag_of("b", "b:1:2:3", memo) == {"scratch_suspect": True}
    assert C._seg_flag_of("b", "b:1:2:3", memo) == {"scratch_suspect": True}
    assert len(calls) == 1
    assert C._seg_flag_of("b", "b:9:9:9", memo) == {}
    monkeypatch.setattr(L, "seg_flags", lambda *a: (_ for _ in ()).throw(OSError("x")))
    assert C._seg_flag_of("b", "b:5:5:5", memo) == {}


def test_select_variant_ref_only_goes_to_pool():
    """同义异体字、放行字＝整理本字（或参校通道兜底）的格不入刻例、进待核池；归一字对、无伴字、关开关不受影响。"""
    cells = {
        "001:1:1:1": _cell("為", channel="match_ref"),       # 有登记异体（爲）且站在参校上：进池
        "001:1:2:1": _cell("為", channel="coord_fallback"),  # 通道名不在兜底名单，但整理本字＝放行字：按证据进池
        "001:1:3:1": _cell("爲", channel="witness3"),        # 整理本写「為」、放行「爲」＝图自证：照旧入
        "001:2:1:1": _cell("為", channel="match_ref"),       # 书层归一字对（测试里传入）：不适用
        "001:3:1:1": _cell("蟲", channel="match_ref"),       # 无登记异体：照旧
    }
    ref = {"001:1:2:1": "為", "001:1:3:1": "為", "001:3:1:1": "蟲"}
    pool: list = []
    cand, stat = LB.select({k: v for k, v in cells.items() if k != "001:2:1:1"}, _state(), set(), pool=pool,
                           ref_of=lambda k: ref.get(k))
    assert sorted(pool) == ["001:1:1:1", "001:1:2:1"]
    assert stat["同义异体只凭参校→待核池"] == 2
    assert cand == {"爲": ["001:1:3:1"], "蟲": ["001:3:1:1"]}
    pool2: list = []
    cand2, _ = LB.select({"001:2:1:1": cells["001:2:1:1"]}, _state(), set(), pool=pool2, fold_chars=frozenset("為爲"))
    assert not pool2 and cand2 == {"為": ["001:2:1:1"]}
    cand3, stat3 = LB.select(cells, _state(), set(), ref_pool=False)     # 开关关：旧行为
    assert "同义异体只凭参校→待核池" not in stat3 and "為" in cand3


def test_select_variant_pool_does_not_touch_human_cells():
    cells = {"001:1:1:1": _cell("為", channel="match_ref")}
    pool: list = []
    cand, stat = LB.select(cells, _state(), {"001:1:1:1"}, pool=pool)    # 已有人裁：走人裁入库，不进池
    assert not pool and not cand and stat["已有人裁"] == 1


class _Lib:
    def __init__(self, human=None, src=None):
        self._h, self._s = human or {}, src or {}

    def human(self, ch):
        return self._h.get(ch, 0)

    def matched_src(self, iid):
        return self._s.get(iid)


def test_select_variant_pool_narrowing_rules():
    """CV0 19:00Z 收窄：伴字库里没有、整理本也没出现→照常入库（记旗）；库首位来自人裁／底库且领先伴字过门槛→照常入库；否则进池。"""
    gm = {
        "001:1:1:1": {"candidates": [["為", 0.95], ["爲", 0.90]], "matched_id": "h1"},     # ②：首位人裁例、领先 0.05
        "001:1:2:1": {"candidates": [["為", 0.95], ["爲", 0.90]], "matched_id": "a1"},     # 首位是本书自动例：不算
        "001:1:3:1": {"candidates": [["為", 0.901], ["爲", 0.90]], "matched_id": "h1"},    # 分差不足
    }
    cells = {k: _cell("為", channel="match_ref") for k in gm}
    lib = _Lib(src={"h1": "human", "a1": "auto"})
    pool: list = []
    notes: dict = {}
    # 伴字「爲」在库里有刻例
    cand, stat = LB.select(cells, _state({"爲": 5}), set(), pool=pool, gm=gm, match_ref_gap=0, lib_info=lib, notes=notes)
    assert cand == {"為": ["001:1:1:1"]} and sorted(pool) == ["001:1:2:1", "001:1:3:1"] and notes["indep"] == ["001:1:1:1"]
    assert stat["（单列）伴字只有1～2枚无人裁刻例，按真对手算"] == 0          # 5 枚，不是 1～2 枚
    # 伴字在库里一枚都没有：全部照常入库
    pool2: list = []
    cand2, stat2 = LB.select(cells, _state(), set(), pool=pool2, gm=gm, match_ref_gap=0, lib_info=lib)
    assert not pool2 and len(cand2["為"]) == 3 and stat2["伴字库里没有、整理本也没出现→照常入库（记旗）"] == 3
    # 伴字只有 1 枚无人裁刻例：按真对手算并单列
    pool3: list = []
    _c, stat3 = LB.select(cells, _state({"爲": 1}), set(), pool=pool3, gm=gm, match_ref_gap=0, lib_info=lib)
    assert stat3["（单列）伴字只有1～2枚无人裁刻例，按真对手算"] == 3 and len(pool3) == 2


def test_select_variant_partner_in_ref_text_is_real_opponent():
    """CV4 19:25Z：伴字库里没有、但本书整理本里出现过，也算真对手（朱楓林集 為×4 那类：库里只有一形）。"""
    cells = {"001:1:1:1": _cell("為", channel="match_ref")}
    pool: list = []
    LB.select(cells, _state(), set(), pool=pool, match_ref_gap=0, lib_info=_Lib())
    assert not pool                                   # 库里没有伴字、整理本也没有：照常入库
    pool2: list = []
    LB.select(cells, _state(), set(), pool=pool2, match_ref_gap=0, lib_info=_Lib(), ref_chars=frozenset("爲"))
    assert pool2 == ["001:1:1:1"]                     # 整理本里出现过「爲」：按真对手算，进池


def test_select_variant_pair_review_table():
    """书线看图结果表：「进池」的字整对不入库；记旗的字对（不论满几枚）照常入库、记旗（CV0 20:24Z）。"""
    cells = {"001:1:1:1": _cell("黑", channel="match_ref"), "001:1:2:1": _cell("為", channel="match_ref"),
             "001:1:3:1": _cell("於", channel="match_ref")}
    review = {("黑", "黒"): "进池", ("為", "爲"): "通过"}
    pool: list = []
    cand, _ = LB.select(cells, _state(), set(), pool=pool, match_ref_gap=0, lib_info=_Lib(), review=review)
    assert pool == ["001:1:1:1"] and cand == {"為": ["001:1:2:1"], "於": ["001:1:3:1"]}   # 黑 进池；其余记旗照常入库
    pool2: list = []
    cand2, _ = LB.select({"001:1:3:1": cells["001:1:3:1"]}, _state(), set(), pool=pool2, match_ref_gap=0, lib_info=_Lib(),
                         review={})
    assert not pool2 and cand2 == {"於": ["001:1:3:1"]}                                       # 只有 4 枚：照常入库记旗


def test_load_pair_review_reads_only_this_book(tmp_path):
    f = tmp_path / "r.tsv"
    f.write_text("书\t字\t伴字\t结论\t看图人\t日期\nB1\t於\t扵\t通过\tMBJ\t2026-12-24\nB2\t於\t扵\t进池\tMJ\t2026-12-24\n", encoding="utf-8")
    assert LB.load_pair_review("B1", f) == {("於", "扵"): "通过"} and LB.load_pair_review("B3", f) == {}
    assert LB.load_pair_review("B1", tmp_path / "none.tsv") == {}


def test_book_text_chars_reads_whole_text(tmp_path):
    """整理本全文里的字：book-text 仓 Book/<id 倒数三位>/<id>/default/*.char.json 的 cells.c；缺仓返回空集。"""
    d = tmp_path / "Book" / "y" / "w" / "w" / "99k3i35yww" / "default"
    d.mkdir(parents=True)
    (d / "1.char.json").write_text('{"pages":[{"page":1,"columns":[{"col":1,"cells":[{"a":"5:1:1","c":"陰","u":1},{"a":"5:1:2","c":"隂","u":2}]}]}]}', encoding="utf-8")
    assert LB.book_text_chars("99k3i35yww", tmp_path) == frozenset("陰隂")
    assert LB.book_text_chars("99k3i35yww", tmp_path / "none") == frozenset()


def test_select_pair_form_changed_char_never_exemplar():
    """cv pair_form（异体分类器）改了放行字的格不进刻例：伴字出没出现、通道是什么都一样；别的格不受影响。"""
    cells = {"001:1:1:1": {**_cell("為", channel="match_ref"), "evidence": {"cov": 0.9, "pair_form": {"from": "爲", "to": "為", "pair": "爲為"}}},
             "001:1:2:1": _cell("樹", channel="match_ref"),
             "001:1:3:1": {**_cell("樹", channel="rare_ref"), "evidence": {"cov": 0.9, "pair_form_review": {"from": "樹", "to": "尌"}}}}
    pool: list = []
    cand, stat = LB.select(cells, _state(), set(), pool=pool, match_ref_gap=0, lib_info=_Lib())
    assert pool == ["001:1:1:1"] and cand == {"樹": ["001:1:2:1", "001:1:3:1"]} and stat["pair_form分类器改字→不入刻例"] == 1


def test_select_released_by_pair_form_blocked_even_if_char_unchanged():
    """CV0 12-24 22:15Z：放行靠 pair_clf（字没被改，是它放行的待审格）与字被 pair_form 改过，两种都挡；字段按 CV4 给的真实写法；冲突没放的不算。"""
    pf = {"from": "尌", "to": "樹", "pair": "尌樹", "tier": 2, "p": 0.9, "rank": 1, "via": "pair_clf_admit"}
    cells = {"001:1:1:1": {**_cell("樹", channel="pair_clf"), "evidence": {"cov": 0.9, "pair_clf_admit": {"pair": "尌樹", "char": "樹"}, "pair_form": pf}},   # pair_clf_admit 放行（同形写 pair_form）
             "001:1:2:1": {**_cell("樹", channel="match_ref"), "evidence": {"cov": 0.9, "pair_clf_admit": {"pair": "尌樹", "char": "樹"}}},          # 只有 pair_clf_admit
             "001:1:3:1": {**_cell("樹", channel="rare_ref"), "evidence": {"cov": 0.9, "pair_form": {"from": "尌", "to": "樹"}}},                  # 字被 pair_form 改过
             "001:1:4:1": {**_cell("樹", channel="rare_ref"), "evidence": {"cov": 0.9, "pair_clf_admit_conflict": {"pair": "尌樹"}}},                # 冲突没放：不算
             "001:1:5:1": _cell("樹", channel="rare_ref")}
    pool: list = []
    cand, stat = LB.select(cells, _state(), set(), pool=pool, match_ref_gap=0, lib_info=_Lib())
    assert sorted(pool) == ["001:1:1:1", "001:1:2:1", "001:1:3:1"] and cand == {"樹": ["001:1:4:1", "001:1:5:1"]}
    assert stat["pair_form分类器改字→不入刻例"] == 3
