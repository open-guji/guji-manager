"""GUJI-788 C01 补全：字组缺提示词／模型、整理本配了读不到、备选列键对不上，以及 R01／R02 细分、报告头缺件行。"""
import json

from guji_manager.review.pending_reason import PendingReason as R
from guji_manager.review.reasons import (Cell, Context, build_context, classify, detail_of, kind_of, stage_gap_chars,
                                         ref_gap_kind, ref_lacuna_kind, book_cells)


def _c(**kw):
    base = dict(id="书:17:3:5", char="曰", ref="日", cands=[["曰", 0.9], ["日", 0.8]])
    base.update(kw)
    return Cell(**base)


def test_group_prompt_gap_blocks_group_cells():
    ctx = build_context([], gap_chars={"日": "group_prompt:ry", "曰": "group_prompt:ry"})
    c = _c()
    assert classify(c, ctx) is R.STAGE_MISSING and detail_of(R.STAGE_MISSING, c, ctx) == "group_prompt:ry"


def test_group_gap_ignored_when_group_ran_or_chars_unrelated_or_agree():
    ctx = build_context([], gap_chars={"日": "group_model:ry", "曰": "group_model:ry"})
    assert classify(_c(evidence={"group": {"id": "ry"}}), ctx) is not R.STAGE_MISSING     # 字组跑了
    assert classify(_c(char="人", cands=[["人", 0.9]]), ctx) is not R.STAGE_MISSING        # 机器字不在组里
    assert classify(_c(char="日", cands=[["日", 0.9]]), ctx) is not R.STAGE_MISSING        # 机器＝参校


def test_gap_does_not_override_seg_defect():
    ctx = build_context([], gap_chars={"日": "group_model:ry", "曰": "group_model:ry"})
    assert classify(_c(wide=True), ctx) is R.SEG_DEFECT          # S 类优先于缺件（priority 10 < 15）


def test_stage_gap_cell_flags():
    assert classify(_c(stage_gap="ref_corpus", ref=None), Context()) is R.STAGE_MISSING
    c = _c(stage_gap="alt_cols")
    assert classify(c, Context()) is R.STAGE_MISSING and detail_of(R.STAGE_MISSING, c, Context()) == "alt_cols"


def test_stage_gap_chars_reads_config(tmp_path):
    assert stage_gap_chars([tmp_path]) == {}                      # 没拉配置：不知道，不猜
    g = tmp_path / "config" / "groups"
    g.mkdir(parents=True)
    wg = {"ry": frozenset("日曰"), "xyz": frozenset("末未")}
    out = stage_gap_chars([tmp_path], wg)
    assert out["末"] == "group_prompt:xyz" and out["日"] == "group_prompt:ry" and out["己"] == "group_model:jys"
    (g / "book_prompt.json").write_text("{}")
    (g / "l2model").mkdir()
    (g / "l2model" / "jys.json").write_text("{}")
    out = stage_gap_chars([tmp_path], wg)
    assert "末" not in out and "己" not in out and out["日"] == "group_model:ry"
    (g / "book_prompt.json").unlink()                             # 没有文件：新 cv 由书名自动填，旧 cv 仍算缺
    (tmp_path / "config" / "book_defaults.yaml").write_text("book_title: 隋書（文淵閣本）\n", encoding="utf-8")
    (tmp_path / "books").mkdir()
    for v, gap in (("0.12.53", False), ("0.12.52", True), ("0.12.54", True), ("0.12.55", False)):
        (tmp_path / "books" / "01.yaml").write_text(f"cv_version: '{v}'\n", encoding="utf-8")
        assert ("末" in stage_gap_chars([tmp_path], wg, "01")) is gap
    assert "末" in stage_gap_chars([tmp_path], wg)


def test_ref_gap_and_lacuna_kind():
    unal = Cell(id="书:1:1:1", char="人", ref=None, ref_left="□□□人", ref_right="□□")
    absent = Cell(id="书:1:1:1", char="人", ref=None, ref_left="天地玄", ref_right="黃宇宙")
    assert ref_gap_kind(unal) == "ref_unaligned" and ref_gap_kind(absent) == "ref_absent"
    assert kind_of(R.REF_GAP, absent) == "ref_absent"
    assert ref_lacuna_kind(Cell(id="x", ref="□")) == "box"
    assert ref_lacuna_kind(Cell(id="x", ref="〓")) == "dropped"
    assert ref_lacuna_kind(Cell(id="x", ref="")) == "pua"


def _page(root, layer, name, key, doc):
    d = root / layer
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(json.dumps({key: doc}, ensure_ascii=False), encoding="utf-8")


def test_book_cells_ref_unreadable_only_with_flag(tmp_path):
    root = tmp_path / "书"
    seed = {"columns": [{"col": 1, "chars": [{"id": "书:1:1:1", "char": "人", "doubts": []}]}]}
    for flag in (True, False):
        r = root / ("f" if flag else "n")
        _page(r, "seed_admit", "p0001.json", "seed_admit", seed)
        _page(r, "align_ref", "p0001.json", "align_ref",
              {"note": "整理本读不到", **({"ref_unreadable": True} if flag else {})})
        cells = book_cells(tmp_path / "书", f"{'f' if flag else 'n'}")
        (c,) = cells.values()
        assert (c.stage_gap == "ref_corpus") is flag
        assert c.ref_by_design is True                             # 老口径：备注照旧按设计无参校，不因此翻转


def test_report_header_lists_gaps():
    from guji_manager import pending_stats as ps
    h = "\n".join(ps.render_gaps({"stage_missing_by": {"glyph_db": 3, "ref_corpus": 5}, "by_reason": {}}))
    assert "缺件 8 格" in h and "ref_corpus 5" in h and "glyph_db 3" in h
    assert "缺件：0 格" in "\n".join(ps.render_gaps({"by_reason": {"unknown": 2}}))


def test_alt_gap_cols():
    from guji_manager.review.reasons import _alt_gap_cols
    seed = {"alt_cols": [2, 3]}
    raw = {"chars": [{"id": "书:1:2:1", "align_char": "天"}, {"id": "书:1:3:1", "align_char": "地"}]}
    now = {"chars": [{"id": "书:1:3:1", "align_char": "地"}]}          # 第 2 列换成备选对位后一个字都没了
    assert _alt_gap_cols(seed, raw, now) == {2}
    assert _alt_gap_cols({}, raw, now) == set()


def test_ref_gap_kind_by_cause():
    from guji_manager.review.reasons import ref_gap_kind_by_cause as f
    assert f("ref_absent", "A3") == "ref_unaligned" and f("", "A4") == "ref_unaligned" and f("", "A1") == "ref_unaligned"
    assert f("ref_unaligned", "A9") == "ref_absent" and f("", "A9") == "ref_absent"
    assert f("ref_absent", "A6") == "ref_absent" and f("", "C") == ""
