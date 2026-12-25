import json
from pathlib import Path
from guji_manager.ops import splice_gate as SG, pack_splice as SP


def _pk(root, vol, files):
    for rel, t in files.items():
        f = Path(root) / vol / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(t)
    return Path(root) / vol


GOOD = {"kind": "splice", "base_label": "cv0.7.112-c11-g30-a2", "cand_label": "cv0.12.33-c16-g28-pin", "pages": [1]}


def test_dev_cv_rejected():
    r = dict(GOOD, cand_label="cv0.12.33.dev21pg04e8-c15-g28-spliced")
    assert any("正式" in x for x in SG.check_record(r, "cv0.7.112-c11-g30-a2"))
    assert SG.check_record(GOOD, "cv0.7.112-c11-g30-a2") == []


def test_main_already_swapped_rejected():
    assert any("★main 已换过" in x for x in SG.check_record(GOOD, "cv0.9.9-other"))


def test_no_record_rejected():
    assert SG.check_record(None, "x") and SG.check_record({"kind": "other"}, "x")


def test_outside_page_diff_rejected(tmp_path):
    m = _pk(tmp_path / "m", "5", {"cell_shrink/p0001.json": "a", "cell_shrink/p0002.json": "b", "char_decide/p0002.json": "c"})
    p = _pk(tmp_path / "p", "5", {"cell_shrink/p0001.json": "NEW", "cell_shrink/p0002.json": "b", "char_decide/p0002.json": "c"})
    assert SG.outside_identical(p, m, [1]) == []           # 页单页可以不同
    p2 = _pk(tmp_path / "p2", "5", {"cell_shrink/p0001.json": "NEW", "cell_shrink/p0002.json": "b2", "char_decide/p0002.json": "c"})
    assert SG.outside_identical(p2, m, [1]) == ["cell_shrink/p0002.json"]
    p3 = _pk(tmp_path / "p3", "5", {"cell_shrink/p0001.json": "NEW", "cell_shrink/p0002.json": "b"})      # 少了页文件
    assert SG.outside_identical(p3, m, [1]) == ["char_decide/p0002.json"]


def test_human_missing_rejected():
    assert SG.human_carried({1, 2, 3}, {1, 3}) == [2]
    out = SG.check(GOOD, "cv0.7.112-c11-g30-a2", None, None, None, None)
    assert any("没核人裁" in x for x in out) and any("取不到包" in x for x in out)
    out2 = SG.check(GOOD, "cv0.7.112-c11-g30-a2", None, None, {5}, {6})
    assert any("人裁" in x and "不在账里现行" in x for x in out2)


def test_splice_writes_record(tmp_path):
    b = _pk(tmp_path / "b", "5", {"cell_shrink/p0001.json": "a", "cell_shrink/p0002.json": "b"})
    c = _pk(tmp_path / "c", "5", {"cell_shrink/p0001.json": "NEW"})
    st = SP.splice(b, c, [1], tmp_path / "o" / "5", meta={"base_label": "cv0.1.2-x", "cand_label": "cv0.1.3-y"})
    rec = json.loads((tmp_path / "o" / "5" / "_splice.json").read_text())
    assert rec["kind"] == "splice" and rec["pages"] == [1] and st["record"] == rec


def test_splice_updates_raw_index_for_new_image_pages(tmp_path):
    b = _pk(tmp_path / "b", "5", {"cell_shrink/p0001.json": "a", "cell_shrink/p0002.json": "b",
                                   "_raw_index.json": json.dumps({"1.png": {"sha256": "old1"}, "2.png": {"sha256": "old2"}})})
    c = _pk(tmp_path / "c", "5", {"cell_shrink/p0001.json": "NEW", "_raw_index.json": json.dumps({"1.png": {"sha256": "new1"}})})
    st = SP.splice(b, c, [1], tmp_path / "o" / "5")
    ri = json.loads((tmp_path / "o" / "5" / "_raw_index.json").read_text())
    assert ri["1.png"]["sha256"] == "new1" and ri["2.png"]["sha256"] == "old2" and st["raw_index_updated"] == ["1.png"]
