"""P0-E（WYG 12-21）：少见字页的默认排除 cut-gate 高分格、全套合并、读回未完成页提示、模板 fin 文档。"""
import json

from guji_manager.review_pages import char_review, cq_exclude, rare_merge
from guji_manager.review_pages.registry import get


def _cq(ws, vol, rows):
    d = ws / "seg-hardgate" / "cq"
    d.mkdir(parents=True)
    (d / f"{vol}.tsv").write_text("page\tcol\tslot\tsub\tforeign\ttrunc\tmerge\tsplit\tmax\tmanual\n" + "".join(
        "\t".join(map(str, r)) + "\n" for r in rows), encoding="utf-8")


def test_cq_exclude_drops_high_scores_but_keeps_manual(tmp_path):
    _cq(tmp_path, "26", [(139, 5, 5, "", 0, 0.9, 0, 0, 0.9, ""), (139, 5, 6, "a", 0.5, 0, 0, 0, 0.5, ""),
                         (139, 5, 7, "", 0.9, 0, 0, 0, 0.9, "pin"), (139, 5, 8, "", 0.3, 0, 0, 0, 0.3, "")])
    items = [{"id": f"26:139:5:{s}"} for s in ("5", "6a", "7", "8", "9")]
    msgs = []
    keep, st = cq_exclude.exclude_items(items, tmp_path, say=msgs.append)
    assert [r["id"] for r in keep] == ["26:139:5:7", "26:139:5:8", "26:139:5:9"]
    assert st["excluded"] == 2 and st["vols_scanned"] == ["26"]
    assert any("排除 2 格" in m for m in msgs)


def test_cq_exclude_warns_when_vol_not_scanned(tmp_path):
    msgs = []
    keep, st = cq_exclude.exclude_items([{"id": "33:1:1:1"}], tmp_path, say=msgs.append)
    assert len(keep) == 1 and st["vols_missing"] == ["33"] and any("没有 cut-gate 扫描" in m for m in msgs)


def test_cq_exclude_finds_padded_file_for_unpadded_vol(tmp_path):
    _cq(tmp_path, "08", [(1, 1, 1, "", 0.8, 0, 0, 0, 0.8, "")])
    keep, st = cq_exclude.exclude_items([{"id": "8:1:1:1"}], tmp_path, say=lambda m: None)
    assert keep == [] and st["excluded"] == 1


def _tsv(p, rows):
    p.write_text("vol\tcell\tu\tpending_reason\tkind\tref\ttop\n" + "".join("\t".join(map(str, r)) + "\n" for r in rows), encoding="utf-8")


def test_rare_merge_dedups_across_books_and_flags_library_problems(tmp_path):
    a, b = tmp_path / "a.tsv", tmp_path / "b.tsv"
    _tsv(a, [("003", "1:1:1", 1, "lib_missing", "body", "攴", "支"), ("003", "1:1:2", 2, "ref_gap", "body", "攴", "支"),
             ("003", "2:1:1", 3, "lib_missing", "title", "攴", "支")] + [("004", f"1:1:{i}", i, "lib_missing", "body", "考", "考") for i in range(1, 7)])
    _tsv(b, [("08", "9:9:9", 9, "lib_unrecognized", "body", "攴", "收")])
    pool, nonbody = rare_merge.read_pool({"汉书": str(a), "后汉书": str(b)})
    assert nonbody == {"汉书": 1}
    rows = {r["ref"]: r for r in rare_merge.merge(pool, ["汉书", "后汉书"], max_per_char=4)}
    assert rows["攴"]["total"] == 2 and rows["攴"]["nbooks"] == 2 and rows["攴"]["cls"] == "少见字"
    assert rows["考"]["cls"] == "库问题"
    assert {r["cell"] for r in pool if r["ref"] == "攴"} == {"03:1:1:1", "08:9:9:9"}


def _cards():
    return [{"char": "甲", "samples": [{"id": "1:1:1:1"}, {"id": "1:1:1:2"}], "followers": []},
            {"char": "乙", "samples": [{"id": "1:1:1:3"}], "followers": []},
            {"char": "丙", "samples": [{"id": "1:1:1:4"}], "followers": []}]


def test_pull_card_unfinished_pages_not_taken_as_all_ok():
    """最后一页没点任何格、也没按「完成」：后台是空的——要单列未完成页，不能当全对（12-20 汉书少见字第 4 页）。"""
    docs = [{"_doc": "c_x", "id": "1:1:1:1", "v": "pick:甲", "t": 1, "tpl_version": "1.6.11"}]
    r = char_review.pull_card(docs, _cards(), per_page=2)
    assert r["unfinished_pages"] == [0, 1] and r["ok"] == [["1:1:1:1", "甲"]]   # 新模板：点过没按完成也不算翻过


def test_pull_card_legacy_template_touched_page_counts_as_done():
    docs = [{"_doc": "c_x", "id": "1:1:1:1", "v": "pick:甲", "t": 1, "tpl_version": "1.6.10"}]
    r = char_review.pull_card(docs, _cards(), per_page=2)
    assert r["unfinished_pages"] == [1] and dict(r["ok"]) == {"1:1:1:1": "甲", "1:1:1:2": "甲", "1:1:1:3": "乙"}


def test_pull_card_fin_doc_makes_unclicked_cells_ok_with_card_pick():
    docs = [{"_doc": "c_x", "id": "1:1:1:1", "v": "unknown", "t": 1}, {"_doc": "fin_b1_p0", "kind": "fin", "page": 0, "last": False},
            {"_doc": "fin_b1_p1", "kind": "fin", "page": 1, "last": True}, {"_doc": "k_x", "card": "丙", "pick": "丁"}]
    r = char_review.pull_card(docs, _cards(), per_page=2)
    assert r["unfinished_pages"] == []
    assert dict(r["ok"]) == {"1:1:1:2": "甲", "1:1:1:3": "乙", "1:1:1:4": "丁"} and r["other"] == {"1:1:1:1": "unknown"}


def test_template_writes_fin_doc_and_warns():
    t = get("char_card")
    html = (t.template_path if hasattr(t, "template_path") else None)
    from guji_manager.review_pages import build as B
    src = B._read("char_card.tpl.html")
    assert 'kind:"fin"' in src and "finDoc(st.page)" in src and "还有" in src
    assert t.version >= "1.6.11"
