"""ai_notes 重挂到开着的待审条目（GM4 12-03：notes 后写、没再 land 的册一条也挂不上）。"""
import json

from guji_manager.review import pending_items as P
from guji_manager.review.dian_trace import load_book_notes
from guji_manager.review.notes_merge import merge_notes


def _row(u, cell, ch, st, batch, book="12"):
    return {"book": book, "u": u, "cell": cell, "batch": batch, "cands": ["千", "干", "乙", "甲", "丙"],
            "trace": [{"level": "L2", "char": ch, "conf": "high" if ch else "low", "status": st,
                       "why": f"文意判{ch or '不了'}", "s": f"判{ch or '不了'}"}]}


def _setup(tmp_path, rows, fname="012.jsonl"):
    d = tmp_path / "feedback" / "notes"
    d.mkdir(parents=True)
    (d / fname).write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    s = P.ItemStore.open(tmp_path, "995ejelvk0", "012")
    s.add("26:1:18", {"why": ["x"]}, by="t", src="pipeline", u=3192)
    s.add("26:1:19", {"why": ["x"], "ctx": {"c": "甲", "margin": 0.3, "src": "lm"}}, by="t", src="human:w", u=3193)
    s.add("26:1:20", {"why": ["x"]}, by="t", src="pipeline", u=3194)
    s.add("26:1:21", {"why": ["x"]}, by="t", src="pipeline", u=3195)
    s.withdraw("26:1:21", by="t")
    s.save()
    return P.ItemStore.open(tmp_path, "995ejelvk0", "012")


def test_merge_by_u_latest_row_wins(tmp_path):
    rows = [_row(3192, "26:1:18", "千", "pending", "supp"),
            _row(3192, "99:9:9", "千", "released", "gm3"),       # 格号变了照样按 u 认，后写的覆盖先写的
            _row(3193, "26:1:19", "乙", "pending", "gm3"),
            _row(3195, "26:1:21", "丙", "pending", "gm3")]       # 撤下的不动
    s = _setup(tmp_path, rows)
    idx = load_book_notes(tmp_path / "feedback" / "notes", "012")
    r = merge_notes(s, idx, "012", by="t")
    assert r == {"open": 3, "追加": 2, "已有": 0, "无 notes": 1}
    s.save()
    s = P.ItemStore.open(tmp_path, "995ejelvk0", "012")
    a = s.find("26:1:18")[0]
    assert a["op"] == "ai_notes" and a["doc"]["ai"]["c"] == "千" and a["doc"]["ai"]["st"] == "released"
    assert a["doc"]["ctx"]["src"] == "punct_llm" and a["doc"]["why"] == ["x"]
    b = s.find("26:1:19")[0]
    assert b["doc"]["ai"]["c"] == "乙" and b["doc"]["ctx"]["src"] == "lm"     # 机器 ctx 不碰
    assert "ai" not in s.find("26:1:21")[0]["doc"]
    assert merge_notes(s, idx, "012", by="t")["已有"] == 2                   # 幂等


def test_abstain_row_gives_dnote_and_drops_stale_ai(tmp_path):
    rows = [_row(3192, "26:1:18", "千", "pending", "supp"), _row(3192, "26:1:18", "", "unsure", "gm3")]
    s = _setup(tmp_path, rows[:1])
    merge_notes(s, load_book_notes(tmp_path / "feedback" / "notes", "012"), "012", by="t")
    assert s.find("26:1:18")[0]["doc"]["ai"]["c"] == "千"
    (tmp_path / "feedback" / "notes" / "012.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    merge_notes(s, load_book_notes(tmp_path / "feedback" / "notes", "012"), "012", by="t")
    d = s.find("26:1:18")[0]["doc"]
    assert "ai" not in d and "ctx" not in d and d["dnote"]


def test_load_book_notes_any_vol_spelling(tmp_path):
    s = _setup(tmp_path, [_row(3192, "26:1:18", "千", "released", "gm3")], fname="12.jsonl")
    for book in ("012", "vol12", "12"):
        assert ("u", "12", 3192) in load_book_notes(tmp_path / "feedback" / "notes", book)
    assert load_book_notes(tmp_path / "nope", "012") == {}
    assert s


def test_backfill_refreshes_ai_on_human_items():
    old = {"why": ["x"], "ai": {"c": "千", "st": "pending"}, "alt": [{"c": "甲"}]}
    new = {"ai": {"c": "千", "st": "released"}, "alt": [{"c": "乙"}]}
    out = P._backfill(old, {}, new)
    assert out["ai"]["st"] == "released" and out["alt"] == [{"c": "甲"}]     # ai 换新；alt 仍只补缺
    assert P._backfill(old, {}, {}) is old
