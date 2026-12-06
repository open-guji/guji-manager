"""形近字对回放（eval/group_replay）：自造产物 × 自造人裁表，不读真书数据。"""
import json

from guji_manager.eval import group_replay as R


def _page(root, vol, step, page, cells):
    d = root / vol / step
    d.mkdir(parents=True, exist_ok=True)
    (d / f"p{page:04d}.json").write_text(json.dumps({step: {"columns": [{"chars": cells}]}}, ensure_ascii=False), encoding="utf-8")


def _tsv(path, rows):
    path.write_text("册\t格(页:列:格)\t类别\t人裁字\n" + "".join("\t".join(r) + "\n" for r in rows), encoding="utf-8")


def test_replay_and_scan(tmp_path):
    prod = tmp_path / "prod"
    gm = [
        {"id": "040:1:2:3", "char": "望", "stage": {"pair": [{"pair": "望朢", "lean": "望", "p": 0.1}]}},   # 对
        {"id": "040:1:2:4", "char": None, "stage": {"pair": [{"pair": "望朢", "lean": "朢", "p": 0.9}]}},   # 反例
        {"id": "040:1:2a:5", "char": "望"},                                                                  # 无记录
        {"id": "040:1:3:1", "char": "朢", "stage": {"pair": [{"pair": "望朢", "lean": "望", "p": 0.2}]}},   # 盲区：终字朢、倾向望
    ]
    _page(prod, "040", "glyph_match", 1, gm)
    _page(prod, "040", "char_decide", 1, [{"id": "040:1:3:1", "char": "朢", "channel": "match", "provenance": "match"}])
    tsv = tmp_path / "r.tsv"
    _tsv(tsv, [["040", "1:2:3", "R1", "望"], ["040", "1:2:4", "R1", "望"], ["040", "1:2a:5", "R1", "望"], ["040", "9:9:9", "R1", "望"], ["040", "1:2:3", "R1", "日"]])
    pj, pm = R.run([prod], tsv, ["朢望"], tmp_path / "out", "t")
    r = json.loads(pj.read_text(encoding="utf-8"))["pairs"]["望朢"]
    assert (r["n"], r["lean_ok"], r["lean_none"], r["missing"], r["gm_ok"]) == (4, 1, 1, 1, 2)
    assert [x["id"] for x in r["lean_bad"]] == ["040:1:2:4"]
    assert [x["id"] for x in r["scan_conflicts"]] == ["040:1:3:1"]
    assert "反例" in pm.read_text(encoding="utf-8")
