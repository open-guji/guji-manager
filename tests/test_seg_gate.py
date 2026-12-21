"""guji seg gate：新旧两份 seg check 列清单比回退、页级错、台账挂靠。只用自造的列清单。"""
from __future__ import annotations

import csv
import json

from guji_manager import seg_gate as sg

FIELDS = ["列", "类", "处置", "结构分", "装饰分", "各项", "例格"]


def _write(d, rows):
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "列清单.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, delimiter="\t")
        w.writeheader()
        for col, act in rows:
            w.writerow({"列": col, "类": "结构" if act in sg.STRUCT_ACTS else "装饰", "处置": act,
                        "结构分": 1, "装饰分": 0, "各项": "{}", "例格": ""})
    return d


def test_regression_blocks_known_does_not(tmp_path):
    base = _write(tmp_path / "base", [("vol01:5:1", "需钉子"), ("vol01:5:2", "公用清格"), ("vol01:6:1", "需钉子")])
    new = _write(tmp_path / "new", [("vol01:5:1", "需钉子"), ("vol01:5:2", "需钉子")])
    ledger = tmp_path / "ledger.tsv"
    ledger.write_text("\t".join(sg.LEDGER_COLS) + "\n" + "R001\t殿本\t1\t列端框线\t01:5\t在办\tA22\tr9\t2026-11-13\n",
                      encoding="utf-8")
    text, code = sg.run(new, base, tmp_path / "out", ledger_path=ledger, book="殿本")
    assert code == 3 and "01:5:2" in text
    meta = json.loads((tmp_path / "out" / "gate.json").read_text(encoding="utf-8"))
    assert meta["n_regress"] == 1 and meta["n_known"] == 1 and meta["n_fixed"] == 1 and meta["n_unregistered"] == 0
    rows = list(csv.DictReader(open(tmp_path / "out" / "切分未定.tsv", encoding="utf-8"), delimiter="\t"))
    assert {(r["页"], r["列"], r["回退"], r["根因号"]) for r in rows} == {("5", "1", "", "R001"), ("5", "2", "是", "R001")}


def test_known_only_passes_and_lists_unregistered(tmp_path):
    base = _write(tmp_path / "base", [("01:5:1", "版式不符")])
    new = _write(tmp_path / "new", [("vol01:5:1", "版式不符")])
    text, code = sg.run(new, base, tmp_path / "out")
    assert code == 0 and "可以标 main" in text and "01:5:1" in text.split("未挂台账")[-1]


def test_page_level_error(tmp_path):
    cols = [(f"01:7:{c}", "需钉子") for c in range(1, 6)] + [("01:7:6", "公用清格")]
    base = _write(tmp_path / "base", [(f"01:7:{c}", "需钉子") for c in range(1, 3)])
    g = sg.gate(sg.read_check(_write(tmp_path / "new", cols)), sg.read_check(base), [])
    assert g["bad_pages"] == [("01", 7)] and g["blocked"]


def test_ledger_patterns_and_closed(tmp_path):
    led = [{"根因号": "R1", "涉及": "vol28:*:*", "状态": "在办"}, {"根因号": "R2", "涉及": "42:114:2", "状态": "已结"}]
    assert sg.ledger_hit(led, ("28", 3, 4)) == "R1"
    assert sg.ledger_hit(led, ("42", 114, 2)) == ""


def test_ledger_filtered_by_book(tmp_path):
    led = tmp_path / "l.tsv"
    led.write_text("\t".join(sg.LEDGER_COLS) + "\n" + "R1\t史記\t2\tx\t01:5\t在办\tSJ\t\t\n", encoding="utf-8")
    assert sg.read_ledger(led, "殿本") == [] and len(sg.read_ledger(led, "史記")) == 1


def _write_geo(d, geo):
    with open(d / "格几何.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["列", "格几何"])
        for k, g in geo.items():
            w.writerow([k, g])


def test_geometry_same_not_regress(tmp_path):
    """新冒出的结构列，格子与旧包一样（线挪 ≤0.05 格高）→ 不挡、切分未定里记「几何没变」；挪多了照挡；缺几何表照旧挡。"""
    base = _write(tmp_path / "base", [])
    new = _write(tmp_path / "new", [("031:5:1", "需钉子"), ("031:5:2", "需钉子"), ("031:5:3", "需钉子")])
    g0 = "1:0,100,10,300;2:0,300,10,500;3:0,500,10,700#1:1,110,9,290"
    _write_geo(base, {"031:5:1": g0, "031:5:2": g0, "031:5:3": g0})
    _write_geo(new, {"031:5:1": "1:0,103,10,302;2:0,302,10,498;3:0,498,10,700#1:1,112,9,290",
                     "031:5:2": "1:0,100,10,260;2:0,260,10,500;3:0,500,10,700#1:1,110,9,290",
                     "031:5:3": "1:0,100,10,300;2:0,300,10,500;3a:5,500,10,700;3b:0,500,5,700#1:1,110,9,290"})
    _, code = sg.run(new, base, tmp_path / "out")
    meta = json.loads((tmp_path / "out" / "gate.json").read_text(encoding="utf-8"))
    assert code == 3 and meta["n_regress"] == 2 and meta["n_geo_same"] == 1 and meta["geometry"]
    with open(tmp_path / "out" / "切分未定.tsv", encoding="utf-8") as f:
        rows = {r["列"]: r["回退"] for r in csv.DictReader(f, delimiter="\t")}
    assert rows == {"1": "几何没变", "2": "是", "3": "是"}
    (base / "格几何.tsv").unlink()
    _, code = sg.run(new, base, tmp_path / "out2")
    assert code == 3 and json.loads((tmp_path / "out2" / "gate.json").read_text(encoding="utf-8"))["n_regress"] == 3


def test_r020_qtw_s1_regression_sample():
    """全唐文 R020（2026-11-14）：s1 对 g1 闸挡 143 列，QTW 逐列看图。按 0.05 格高收掉「切分没变」53 列，32 列真回退一列不放。"""
    from pathlib import Path
    with open(Path(__file__).parent / "data" / "seg_gate_R020_qtw_s1.tsv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    assert len(rows) == 143
    same = {r["列"] for r in rows if sg.geometry_same(r["s1格几何"], r["g1格几何"])}
    real = {r["列"] for r in rows if r["结论"] == "s1 真回退"}
    assert len(real) == 32 and not (same & real)
    assert {r["结论"] for r in rows if r["列"] in same} == {"切分没变(闸误报)"} and len(same) == 53


def test_no_ledger_said_plainly_and_pin_hint(tmp_path):
    """没带台账要明说（汉书 01 12-06：49 列「未挂台账」其实是没接台账）；回退是「钉子未生效」要提示先按钉重跑。"""
    base = _write(tmp_path / "base", [("01:5:1", "版式不符")])
    new = _write(tmp_path / "new", [("01:5:1", "版式不符"), ("01:64:4", "钉子未生效")])
    text, code = sg.run(new, base, tmp_path / "out")
    assert code == 3 and "没带台账" in text and "其中未挂台账" not in text
    assert "钉子比候选包新" in text
    assert json.loads((tmp_path / "out" / "gate.json").read_text(encoding="utf-8"))["ledger_used"] is False


def test_nonbody_pages_do_not_block(tmp_path):
    """册配置 page_kinds 声明的非正文页（三国志 10:91 卷首题名页声明 roster，12-14）：上面的结构列不算回退、不算页级错，
    单列「非正文」；正文页照挡。"""
    cols = [(f"10:91:{c}", "版式不符") for c in range(1, 7)] + [("10:5:2", "需钉子")]
    base = _write(tmp_path / "base", [("10:91:1", "公用清格")])
    new = _write(tmp_path / "new", cols)
    y = tmp_path / "10.yaml"
    y.write_text("id: '10'\npage_kinds:\n  roster: [91]\n", encoding="utf-8")
    nb = sg.read_nonbody([y])
    assert nb == {("10", 91)}
    g = sg.gate(sg.read_check(new), sg.read_check(base), [], nonbody=nb)
    assert g["bad_pages"] == [] and g["regress"] == [("10", 5, 2)] and len(g["nonbody"]) == 6 and g["blocked"]
    new2 = _write(tmp_path / "new2", cols[:-1])
    text, code = sg.run(new2, base, tmp_path / "out", nonbody=nb)
    assert code == 0 and "非正文页" in text
    rows = list(csv.DictReader(open(tmp_path / "out" / "切分未定.tsv", encoding="utf-8"), delimiter="\t"))
    assert len(rows) == 6 and {r["回退"] for r in rows} == {"非正文"}
    meta = json.loads((tmp_path / "out" / "gate.json").read_text(encoding="utf-8"))
    assert meta["n_nonbody"] == 6 and meta["nonbody_pages"] == ["10:91"]
    assert sg.gate(sg.read_check(new2), sg.read_check(base), [])["blocked"]      # 不给非正文页照旧挡


def test_resourced_pages_not_regress_but_bad_page_blocks(tmp_path):
    """换图页（后汉书 21:56 重拆，12-14）：对照包这页没查（旧几何对新图再生不出列图），结构列不算回退、单列「换图」；
    页级错照挡（重拆就是为修整页错列）。"""
    base = _write(tmp_path / "base", [("21:55:1", "公用清格")])
    new = _write(tmp_path / "new", [("21:56:2", "版式不符"), ("21:56:3", "版式不符"), ("21:56:9", "公用清格")])
    rs = sg.parse_resourced(["21:56", "21:60-61"])
    assert rs == {("21", 56), ("21", 60), ("21", 61)}
    g = sg.gate(sg.read_check(new), sg.read_check(base), [], resourced=rs)
    assert g["regress"] == [] and len(g["resourced"]) == 2 and not g["blocked"]
    text, code = sg.run(new, base, tmp_path / "out", resourced=rs)
    assert code == 0 and "换图页" in text
    rows = list(csv.DictReader(open(tmp_path / "out" / "切分未定.tsv", encoding="utf-8"), delimiter="\t"))
    assert {r["回退"] for r in rows} == {"换图"}
    meta = json.loads((tmp_path / "out" / "gate.json").read_text(encoding="utf-8"))
    assert meta["n_resourced"] == 2 and meta["resourced_pages"] == ["21:56", "21:60", "21:61"]
    bad = _write(tmp_path / "bad", [(f"21:56:{c}", "版式不符") for c in range(1, 7)])
    assert sg.gate(sg.read_check(bad), sg.read_check(base), [], resourced=rs)["bad_pages"] == [("21", 56)]
    assert sg.gate(sg.read_check(new), sg.read_check(base), [])["blocked"]        # 不给换图页照旧算回退


def _write2(d, rows):
    """rows: (列, 处置, 各项, 结构分, 例格)"""
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "列清单.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, delimiter="\t")
        w.writeheader()
        for col, act, items, sc, ex in rows:
            w.writerow({"列": col, "类": "结构" if act in sg.STRUCT_ACTS else "提示", "处置": act,
                        "结构分": sc, "装饰分": 0, "各项": json.dumps(items), "例格": ex})
    return d


def test_pair_only_regress_known_when_old_downgraded(tmp_path):
    pair = ("需钉子", {"ALIGN": 1}, 3, "对位串错(pair) 3:4")
    # 7:1 旧包本列是 ALIGN_PAGE；8:1 旧包同页 3 列被降级（本列旧包无旗）；9:1 旧包无 pair；10:1 新包除 pair 还有别的结构旗
    base = _write2(tmp_path / "base", [
        ("01:7:1", "对位串错·整页", {"ALIGN_PAGE": 1}, 0, ""),
        ("01:8:2", "对位串错·整页", {"ALIGN_PAGE": 1}, 0, ""), ("01:8:3", "对位串错·整页", {"ALIGN_PAGE": 1}, 0, ""),
        ("01:8:4", "对位串错·整页", {"ALIGN_PAGE": 1}, 0, ""), ("01:8:1", "公用清格", {}, 0, ""),
        ("01:9:1", "公用清格", {}, 0, ""), ("01:10:1", "公用清格", {}, 0, "")])
    new = _write2(tmp_path / "new", [("01:7:1", *pair), ("01:8:1", *pair), ("01:9:1", *pair),
                                     ("01:10:1", "需钉子", {"ALIGN": 1, "TALL": 1}, 6, "对位串错(pair) TALL")])
    text, code = sg.run(new, base, tmp_path / "out")
    meta = json.loads((tmp_path / "out" / "gate.json").read_text(encoding="utf-8"))
    assert meta["n_pair_known"] == 2 and meta["pair_known"] == {"01:7:1": "旧包本列已是 pair", "01:8:1": "旧包同页降级"}
    assert meta["n_regress"] == 2 and code == 3          # 9:1、10:1 照挡
    assert "已知（旧包同页降级）" in text and "01:7:1 旧包本列已是 pair" in text
    rows = {(r["页"], r["列"]): r["回退"] for r in csv.DictReader(open(tmp_path / "out" / "切分未定.tsv", encoding="utf-8"), delimiter="\t")}
    assert rows[("7", "1")] == "旧包已降级" and rows[("9", "1")] == "是"


def test_pair_only_all_known_passes(tmp_path):
    base = _write2(tmp_path / "base", [("01:7:1", "对位串错·整页", {"ALIGN_PAGE": 1}, 0, "")])
    new = _write2(tmp_path / "new", [("01:7:1", "需钉子", {"ALIGN": 2}, 6, "对位串错(pair) 1:2")])
    _, code = sg.run(new, base, tmp_path / "out")
    assert code == 0


def test_allow_list_clears_regress_but_only_exact_cols(tmp_path):
    """看图放行（全上古文 011:110:1，12-21）：旧包整列无格、新包切出后被标 cv丢笔，1× 看图无真错——`--allow`（同 premain 放行清单）
    写死册页列的行把这一列从回退里拿掉，单列「看图放行」、仍进切分未定；通配行不认；没写的回退照挡；页级错不动。"""
    base = _write(tmp_path / "base", [("011:5:1", "公用清格")])
    new = _write(tmp_path / "new", [("011:110:1", "cv丢笔"), ("011:111:2", "需钉子")])
    allow = tmp_path / "allow.tsv"
    allow.write_text("# 放行\n册\t页\t列\t原因\n011\t110\t1\t1×看图：夹注双行小注，字框完整\n011\t*\t2\t通配不认\n", encoding="utf-8")
    d, skipped = sg.read_allow(allow)
    assert d == {("011", 110, 1): "1×看图：夹注双行小注，字框完整"} and skipped == 1
    g = sg.gate(sg.read_check(new), sg.read_check(base), [], allow=d)
    assert g["regress"] == [("011", 111, 2)] and list(g["allowed"]) == [("011", 110, 1)] and g["blocked"]
    text, code = sg.run(new, base, tmp_path / "out", allow_path=allow)
    assert code == 3 and "看图放行" in text and "夹注双行小注" in text and "通配不认" not in text
    meta = json.loads((tmp_path / "out" / "gate.json").read_text(encoding="utf-8"))
    assert meta["n_regress"] == 1 and meta["n_allowed"] == 1 and meta["allowed"] == {"011:110:1": "1×看图：夹注双行小注，字框完整"}
    assert meta["allow_wildcard_ignored"] == 1
    rows = {(r["页"], r["列"]): r["回退"] for r in csv.DictReader(open(tmp_path / "out" / "切分未定.tsv", encoding="utf-8"), delimiter="\t")}
    assert rows[("110", "1")] == "看图放行" and rows[("111", "2")] == "是"
    # 只剩放行列时过
    ok = _write(tmp_path / "ok", [("011:110:1", "cv丢笔")])
    assert sg.run(ok, base, tmp_path / "out2", allow_path=allow)[1] == 0
    assert sg.run(ok, base, tmp_path / "out3")[1] == 3          # 不给清单照旧挡


def test_allow_does_not_touch_page_level_error(tmp_path):
    base = _write(tmp_path / "base", [("01:7:1", "公用清格")])
    new = _write(tmp_path / "new", [(f"01:7:{c}", "需钉子") for c in range(1, 6)])
    allow = tmp_path / "allow.tsv"
    allow.write_text("".join(f"01\t7\t{c}\t看过\n" for c in range(1, 6)), encoding="utf-8")
    g = sg.gate(sg.read_check(new), sg.read_check(base), [], allow=sg.read_allow(allow)[0])
    assert g["regress"] == [] and g["bad_pages"] == [("01", 7)] and g["blocked"]


def _geo(d, cols):
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "格几何.tsv", "w", encoding="utf-8") as f:
        f.write("列\t格几何\n" + "".join(f"{c}\t1:0,0,10,10;2:0,10,10,20#1:0,0,10,10\n" for c in cols))


def test_base_empty_column_is_not_regress(tmp_path):
    """旧包无格（全上古文 011:110:1，12-21）：旧包同页查过、这一列一格也没有，新包切出被标结构旗——无可回退，不挡、单列；
    旧包有格的列、旧包这页没记录的列、缺 格几何.tsv 时照旧算回退。"""
    base = _write(tmp_path / "base", [("011:5:1", "公用清格")])
    new = _write(tmp_path / "new", [("011:110:1", "cv丢笔"), ("011:110:2", "需钉子"), ("011:111:3", "需钉子")])
    _geo(tmp_path / "base", ["011:110:2", "011:110:5"])      # 110 页旧包查过，2 列有格、1 列没有；111 页旧包没记录
    _geo(tmp_path / "new", ["011:110:1", "011:111:3"])
    (tmp_path / "new" / "格几何.tsv").open("a", encoding="utf-8").write("011:110:2\t1:0,0,10,10;2:0,50,10,60#1:0,0,10,10\n")   # 110:2 格线挪了，真回退
    g = sg.gate(sg.read_check(new), sg.read_check(base), [], new_geo=sg.read_geometry(new), base_geo=sg.read_geometry(tmp_path / "base"))
    assert g["base_empty"] == [("011", 110, 1)]
    assert g["regress"] == [("011", 110, 2), ("011", 111, 3)] and g["blocked"]
    text, code = sg.run(new, base, tmp_path / "out")
    assert code == 3 and "旧包无格" in text
    meta = json.loads((tmp_path / "out" / "gate.json").read_text(encoding="utf-8"))
    assert meta["n_base_empty"] == 1 and meta["base_empty"] == ["011:110:1"] and meta["n_regress"] == 2
    rows = {(r["页"], r["列"]): r["回退"] for r in csv.DictReader(open(tmp_path / "out" / "切分未定.tsv", encoding="utf-8"), delimiter="\t")}
    assert rows[("110", "1")] == "旧包无格" and rows[("110", "2")] == "是"
    only = _write(tmp_path / "only", [("011:110:1", "cv丢笔")])
    _geo(tmp_path / "only", ["011:110:1"])
    assert sg.run(only, tmp_path / "base", tmp_path / "out2")[1] == 0
    (tmp_path / "base" / "格几何.tsv").unlink()           # 没几何就没法说「旧包无格」，照旧挡
    assert sg.run(only, tmp_path / "base", tmp_path / "out3")[1] == 3
