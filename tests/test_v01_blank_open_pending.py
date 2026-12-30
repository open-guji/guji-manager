"""v0.1 首次导出：开着待审卡又没有本人裁定的格出 □（launch.v01.blank_open_pending）。"""
import json
from pathlib import Path

from guji_manager.launch import v01 as V


def _pack(root: Path):
    d = root / "001" / "char_decide"
    d.mkdir(parents=True)
    cols = [{"col": 1, "chars": [{"id": "001:5:1:1", "char": "甲", "admit": True}, {"id": "001:5:1:2", "char": "乙", "admit": True},
                                  {"id": "001:5:1:3", "char": "丙", "admit": True}, {"id": "001:5:1:4", "char": "丁", "admit": True}]}]
    (d / "p0005.json").write_text(json.dumps({"char_decide": {"columns": cols}}, ensure_ascii=False), encoding="utf-8")
    return d / "p0005.json"


def test_blank_open_pending(tmp_path, monkeypatch):
    fp = _pack(tmp_path)
    cards = [{"cell": "5:1:1", "u": 11, "id": "c1"},            # 对上 → □
             {"cell": "5:1:2", "u": 22, "id": "c2"},            # 本人裁定过 → 不动
             {"cell": "5:1:3", "u": 999, "id": "c3"},           # 卡 u 与账不一致 → 对不上，不猜
             {"cell": "5:9:9", "u": None, "id": "c4"}]          # 包里没这格 → 对不上
    import guji_manager.pending_stats as PS
    import guji_manager.u_stamp as US
    import guji_manager.decisions_client as DC
    monkeypatch.setattr(PS, "load_items", lambda *a, **k: {"001": {"cells": cards}})
    monkeypatch.setattr(US, "u_map", lambda book, cs: {"5:1:1": 11, "5:1:2": 22, "5:1:3": 33, "5:1:4": 44})

    class FakeDC:
        def rows_page(self, ws, since_seq=0, level=None, book=None):
            return ([{"u": 22, "level": "human"}] if level == "human" else []), 1, False

    monkeypatch.setattr(DC, "DecisionsClient", FakeDC)
    r = V.blank_open_pending(tmp_path, "001", "98y4ks162q", tmp_path / "out")
    assert r == {"cards": 4, "blanked": 1, "unmatched": 2, "skipped_human": 1}
    ch = {x["id"]: x for c in json.loads(fp.read_text(encoding="utf-8"))["char_decide"]["columns"] for x in c["chars"]}
    assert ch["001:5:1:1"]["admit"] is False and ch["001:5:1:2"]["admit"] is True
    assert ch["001:5:1:3"]["admit"] is True and ch["001:5:1:4"]["admit"] is True
    tsv = (tmp_path / "out" / "blank_by_pending.tsv").read_text(encoding="utf-8")
    assert "变□\t5:1:1" in tsv and "对不上\t5:1:3" in tsv and "没动\t5:1:2" in tsv


def test_step9_passes_w_before_subcommand(monkeypatch, tmp_path):
    calls = []

    class R:
        returncode = 0

    monkeypatch.setattr(V.subprocess, "run", lambda cmd, env=None: calls.append(cmd) or R())
    V.step9("py", "001", tmp_path, {})
    exp = calls[0]
    assert exp[exp.index("export") + 1] == "-w" and exp[exp.index("-w") + 2:exp.index("-w") + 4] == ["md", "001"]   # -w 在 md 之前（rest 是 REMAINDER）
    assert "-w" in calls[1]


def test_blank_unbacked_ai(tmp_path):
    """册2 实测的形态：包里 channel=human 放行的 AI 字，没有 basis_class 一律 □；补了依据／本人裁过／包字不是 AI 字的不动。"""
    fp = _pack(tmp_path)
    umap = {"5:1:1": 11, "5:1:2": 22, "5:1:3": 33, "5:1:4": 44}

    def ev(u, v, cls=None, ts="2026-12-09", seq=1):
        p = {"p": {"basis_class": cls}} if cls else {"p": {}}
        return {"u": u, "kind": "confirm", "unit": "cell", "value": v, "level": "ai", "batch": "B", "id": f"e{u}{seq}", "ts": ts, "seq": seq, "extra": {"_ev": p}}
    ai = [ev(11, "甲"),                       # 无依据 → □
          ev(22, "乙"), ev(22, "乙", "整理本同字", ts="2026-12-25", seq=2),     # 补了依据（更新的 AI 事件）→ 放
          ev(33, "丙"),                       # 但本人裁定过 → 不动
          ev(44, "X")]                        # 包字是丁，不是这条 AI 事件的字 → 不动
    r = V.blank_unbacked_ai(tmp_path, "001", "ws", tmp_path / "out", rows_ai=ai, rows_human=[{"u": 33, "level": "human", "kind": "confirm", "value": "丙"}, {"u": 11, "level": "human", "kind": "seg_defect", "value": None}], umap=umap)
    assert r == {"ai_cells": 4, "blanked": 1, "ai_no_land": 0, "ai_batch_held": 0, "backed_kept": 1}
    ch = {x["id"]: x for c in json.loads(fp.read_text(encoding="utf-8"))["char_decide"]["columns"] for x in c["chars"]}
    assert ch["001:5:1:1"]["admit"] is False and ch["001:5:1:1"]["pending_reason"] == "ai_unbacked"
    assert all(ch[k]["admit"] is True for k in ("001:5:1:2", "001:5:1:3", "001:5:1:4"))
