"""pending-stats 的 cq 列与切分类占比（P0-G）：没扫的册不当 0。"""
from pathlib import Path

from guji_manager import pending_stats as PS


def _row(vol, cell, reason, kind="body"):
    return {"vol": vol, "cell": cell, "pending_reason": reason, "kind": kind}


def _tsv(d: Path, name: str, rows):
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text("page\tcol\tslot\tsub\tid\tmanual\tmax\n" + "".join("\t".join(map(str, r)) + "\n" for r in rows), encoding="utf-8")


def test_attach_cq_and_split(tmp_path):
    _tsv(tmp_path, "cellq-09.tsv", [(3, 2, 5, "a", "09:3:2:5a", 0, 0.7), (4, 1, 1, "", "09:4:1:1", 1, 0.99)])
    cq = PS.load_cq(tmp_path, ["09", "10"])
    assert list(cq) == ["9"] and cq["9"]["3:2:5a"] == 0.7 and cq["9"]["4:1:1"] == 0.0     # 人钉格记 0；10 册没 tsv
    rows = [_row("09", "3:2:5a", "near_form_guard"),      # P-MISS（0.7≥0.5、原因非 seg_*）
            _row("09", "5:1:1", "ref_ocr_diff"),           # 扫了、不在 tsv＝低分 0
            _row("09", "4:1:1", "seg_defect"),             # P-SEG
            _row("10", "2:2:2", "near_form_guard"),        # 10 册没扫
            _row("09", "6:1:1", "seg_defect", kind="roster")]   # 非正文不算
    PS.attach_cq(rows, cq)
    assert [r["cq"] for r in rows[:4]] == [0.7, 0.0, 0.0, ""]
    sp = PS.seg_split(rows)
    assert (sp["n"], sp["p_seg"], sp["p_miss"]) == (4, 1, 1)
    assert sp["cq_missing_vols"] == ["10"] and abs(sp["share"] - 0.5) < 1e-9


def test_render_seg_split_without_cq_and_with_missing():
    assert "没算" in "\n".join(PS.render_seg_split({"vols": {}}))
    s = {"vols": {"09": {}, "10": {}}, "seg_split": {"n": 4, "p_seg": 1, "p_miss": 1, "share": 0.5, "cq_missing_vols": ["10"]}}
    t = "\n".join(PS.render_seg_split(s))
    assert "50.0%" in t and "1/2 册" in t and "没扫：10" in t
    s["seg_split"]["cq_missing_vols"] = []
    assert "全册已跑" in "\n".join(PS.render_seg_split(s))
