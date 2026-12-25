"""人审页模板库：预选、一字一卡、出页、台账。"""
import json

import pytest

from guji_manager.review_pages import PAGE_TYPES, build as B, cards, ledger, preselect


def cell(i, ref, lib, score=0.99, text=None, ocr=None, llm=None, llm_conf=None):
    return dict(id=i, ref=ref, lib=lib, lib_score=score, text=text, ocr=ocr, llm=llm, llm_conf=llm_conf)


def test_agree3_goes_auto():
    r = preselect.classify(cell("a", "王", "王", text="王"))
    assert r["route"] == "auto" and r["kind"] == "agree3"
    assert preselect.classify(cell("a", "王", "王", ocr="王"))["route"] == "auto"


def test_weak_glyph_not_auto():
    r = preselect.classify(cell("a", "王", "王", score=0.9, text="王"))
    assert r["route"] == "page" and r["kind"] == "weak_glyph"


@pytest.mark.parametrize("c,kind", [
    (cell("a", "王", "玉", text="王"), "ref_vs_lib"),
    (cell("a", None, "玉"), "ref_missing"),
    (cell("a", "王", None), "lib_missing"),
    (cell("a", "王", "王", text="玉"), "indep_dissent"),
    (cell("a", "王", "王"), "no_indep"),
])
def test_kinds(c, kind):
    assert preselect.classify(c)["kind"] == kind


def test_pre_majority_and_tie():
    r = preselect.classify(cell("a", "王", "玉", text="王"))
    assert r["pre"] == "王" and r["pre_conf"] in ("mid", "low")
    r = preselect.classify(cell("a", "王", "玉"))            # 平票：参校本优先
    assert r["pre"] == "王" and r["pre_conf"] == "low"


def test_preselect_groups_and_stats():
    res = preselect.preselect([cell("1", "王", "王", text="王"), cell("2", "王", "玉", text="王"),
                               cell("3", "天", "大", text="天"), cell("4", None, "玉")])
    assert res["stats"]["auto"] == 1 and res["stats"]["page"] == 3
    kinds = [r["kind"] for r in res["page"]]
    assert kinds == sorted(kinds, key=preselect.KINDS.index)


def rows(n, ch="以", conf="high"):
    return [dict(id=f"01:{i}:1:1", pre=ch, pre_conf=conf, kind="ref_vs_lib", img="") for i in range(n)]


def test_cards_samples_and_followers():
    rs = rows(20)
    rs[7]["pre_conf"] = "low"
    cs = cards.build_cards(rs, k=5)
    assert len(cs) == 1 and cs[0]["n"] == 20
    assert len(cs[0]["samples"]) == 5 and len(cs[0]["followers"]) == 15
    assert rs[7]["id"] in {s["id"] for s in cs[0]["samples"]}          # 置信最低的必看
    assert {s["id"] for s in cs[0]["samples"]} | set(cs[0]["followers"]) == {r["id"] for r in rs}


def test_cards_small_group_all_shown():
    c = cards.build_cards(rows(3))[0]
    assert len(c["samples"]) == 3 and c["followers"] == []


def test_expand_card_result():
    c = cards.build_cards(rows(10), k=3)[0]
    ok = cards.expand_card_result(c, {"char": "以", "pick": "以", "bad": []})
    assert {r["status"] for r in ok} == {"ok", "follow"}
    bad_id = c["samples"][0]["id"]
    sp = cards.expand_card_result(c, {"char": "以", "pick": "以", "bad": [bad_id]})
    assert {r["id"]: r["status"] for r in sp}[bad_id] == "bad"
    assert {r["status"] for r in sp if r["id"] in c["followers"]} == {"audit"}
    ch = cards.expand_card_result(c, {"char": "以", "pick": "已", "bad": []})
    assert {r["char"] for r in ch} == {"已"}


PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082")


@pytest.mark.parametrize("t", [k for k, v in PAGE_TYPES.items() if v.template])
def test_every_template_builds(t, tmp_path):
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    items = {
        "char_card": [dict(id=f"1:{i}:1:1", pre="以", pre_conf="low", img=str(img)) for i in range(6)],
        "char_grid": [dict(id="1:1:1:1", pre="以", cov=0.9, img=str(img))],
        "frame_shape": [dict(id="1:1:1:1", img=str(img), after=str(img))],
        "pair_whitelist": [dict(key="王/玉", pre="不同字", tiles=[["1:1:1:1", str(img), "王"]])],
        "variant_compare": [dict(key="冊_册", tiles=[["1:1:1:1", str(img), "终稿「冊」/ 另本「册」", dict(left="封", right="平", ref_char="冊")]])],
        "class_pick": [dict(key="器噐", label="器 / 噐", pre="器", options=["器", "噐", "混着", "看不清"], tiles=[["ref:器噐:器", str(img), "对照：器"], ["1:1:1:1", str(img), ""]])],
        "codepoint": [dict(key="g1", chars=["為", "爲"], pre="unify:爲",
                           rows={"為": {"adm": 3, "kr": 9, "tiles": [["1:1:1:1", str(img)]]}, "爲": {"adm": 1}})],
        "seg_cause": [dict(key="v:1", vol="v", page="1", cause="col_gate", cause_name="列", pre="切分错", cells=[{"id":"v:1:1:1","reason":"S02","img":str(img)}])],
        "closeout": [dict(id="S02", label="切分", n=12, pre="算法再处理", examples=["vol1:1:1:1"])],
        "punct_judge": [dict(id="013:2:8:8:书名号", vol="013", cell="2:8:8", dim="书名号", sub="边界不同", ours="a", wiki="b",
                             ctx_ours="甲《乙》丙", ctx_wiki="甲《乙丙》")],
        "near_pair": [dict(key="畫書", a="畫", b="書", ex_a=[["i1", str(img)]], ex_b=[["i2", str(img)]],
                           cells=[dict(id="1:1:1:1", img=str(img), inst=True, cur="畫")])],
        "lib_audit": [dict(char="官", tiles=[dict(id="1:1:1:1", img=str(img))])],
        "gold_sample": [dict(id="1:1:1:1", pre="百", left="白石", right="山房", cands={"百": ["整理本"], "白": ["机器"]}, img=str(img))],
        "ref_check": [dict(id="1:1:1:1", pre="百", left="白石", right="山房", cands={"百": ["整理本"], "白": ["库首位"]}, lib="白", img=str(img))],
        "glyph_quality": [dict(id="vol05:1:1:21", char="一", crops=[dict(key="off", sha="aa", img=str(img)),
                                                                   dict(key="on", sha="bb", img=str(img))])],
        "col_check": [dict(id="053:76:3", vol="053", page=76, col=3, img=str(img),
                           cells=[dict(key="053:76:3:1", kind="char", box=[0, 0, 1, 1])])],
        "line_check": [dict(id="w:1:2:1", ws="w", vol="1", page=2, col=1, img=str(img), phrase="烏", page_rev=3, src_sha256="ab" * 32,
                            cells=[dict(key="w:1:2:1:1", box=[0, 0, 1, 1], ref="烏", old="鳥", u_why="未建账", bbox_page=[0, 0, 1, 1])])],
        "entity_dynasty": [dict(id="e1", n="1", src="全唐文", name="某甲", guess="唐", basis="见某集", conf="中", note="", work="某集·作者位", flag="")],
        "cut_check": [dict(id="053:76:3:2", vol="053", page=76, col=3, img=str(img), top=0.2, bottom=0.8)],
        "seg_cut": [dict(id="06:26:2:-1", column_image=str(img), expect_chars=["東", "雍"],
                         grids={"main": [dict(id="06:26:2:-1", slot=-1, sub=None, bbox_col=[0, 0, 1, 1], bbox_page=[10, 20, 11, 21])]})],
    }[t]
    out = tmp_path / "p.html"
    st = B.build(t, items, "b1", out)
    html = out.read_text(encoding="utf-8")
    assert st["page_type"] == t and "/*DATA*/" not in html and "/*COMMON" not in html and "/*SHELL*/" not in html
    assert PAGE_TYPES[t].version in html
    assert t in ("closeout", "punct_judge", "entity_dynasty") or "data:image/png;base64," in html


def test_ledger_and_hints(tmp_path):
    p = tmp_path / "l.jsonl"
    docs = [{"page": i, "secs": 100, "tpl_version": "1.0.0", "book": "b",
             "items": [{"id": str(j), "pre": "王", "pick": "王" if j % 2 else "玉", "kind": "ref_vs_lib"} for j in range(20)]}
            for i in range(2)]
    for r in ledger.from_result_docs(docs, "char_card", "1.0.0"):
        ledger.record(p, **r)
    s = ledger.summarize(ledger.read(p))
    assert len(s) == 1 and s[0]["cells"] == 40 and s[0]["overturn_rate"] == 0.5
    assert s[0]["sec_per_cell"] == 5.0
    assert any("ref_vs_lib" in h for h in s[0]["hints"])
    with pytest.raises(ValueError):
        ledger.record(p, page_type="x")


def test_ledger_char_grid_format():
    r = ledger.from_result_docs([{"ok": [["a", "王"]] * 9, "bad": ["z"], "secs": 30}], "char_grid", "1.1.0")[0]
    assert r["cells"] == 10 and r["overturn"] == 1


def test_cli(tmp_path, capsys):
    from guji_manager.review_pages.__main__ import main
    main(["list"])
    assert "char_card" in capsys.readouterr().out
    cells = tmp_path / "c.jsonl"
    cells.write_text("\n".join(json.dumps(cell(str(i), "王", "玉", text="王")) for i in range(3)), encoding="utf-8")
    main(["preselect", "--cells", str(cells), "--out", str(tmp_path / "o")])
    assert (tmp_path / "o/page.jsonl").exists()


def test_char_review_pull_and_patch_name(tmp_path):
    from guji_manager.review_pages import char_review as cr
    assert cr.patch_name("01:12:3:7a") == "p0012c03s7a.png"
    rows = [{"book": "b", "page": 1, "ok": [["1:1:1:1", "王"]], "bad": ["1:1:1:2"]},
            {"data": {"book": "b", "page": 0, "ok": [["1:0:1:1", "天"]], "bad": []}}]
    src, out = tmp_path / "r.json", tmp_path / "o.json"
    src.write_text(json.dumps(rows), encoding="utf-8")
    cr.main(["pull", str(src), str(out)])
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["pages_seen"] == 2 and d["ok"][0][1] == "天" and d["bad"] == ["1:1:1:2"]


def test_codepoint_apply():
    from guji_manager.review_pages import codepoint as cp
    res = cp.apply([
        {"id": "a", "chars": ["為", "爲"], "pick": "unify:爲"},
        {"id": "b", "chars": ["變", "𠮓"], "pick": "other:𬽠"},
        {"id": "c", "chars": ["獵", "𤢪"], "pick": "split_follow"},
        {"id": "d", "chars": ["嚴", "巖"], "pick": "split_distinct"},
        {"id": "e", "chars": ["祕", "秘"], "pick": None},
    ])
    assert res["codepoints"] == {"為": "爲", "變": "𬽠", "𠮓": "𬽠"}
    assert res["follow_ref"] == ["獵=𤢪", "𤢪=獵"]
    assert res["distinct"] == [["嚴", "巖"]] and res["undecided"] == [["祕", "秘"]]
    y = cp.to_yaml(res, "S", "2026-11-05")
    assert "  為: 爲" in y and "follow_ref" in y and "嚴/巖" in y and "未定：祕/秘" in y
    with pytest.raises(ValueError):
        cp.apply([{"chars": ["甲", "乙"], "pick": "unify:甲"}, {"chars": ["乙", "丙"], "pick": "unify:丙"}])
    with pytest.raises(ValueError):
        cp.parse_pick("unify")
    with pytest.raises(ValueError):
        cp.parse_pick("归一到前者")


def test_codepoint_items_from_groups_and_cli(tmp_path, capsys):
    from guji_manager.review_pages import codepoint as cp
    from guji_manager.review_pages.__main__ import main
    pp = cp.patch_path(tmp_path / "cache", "005:12:3:4")
    pp.parent.mkdir(parents=True); pp.write_bytes(PNG)
    groups = [{"id": "g1", "chars": ["為", "爲"], "adm": {"為": 5}, "kr": {"爲": 7}, "suggest": "爲",
               "sample": {"為": ["005:12:3:4", "005:1:1:1"], "爲": []}}]
    its = cp.items_from_groups(groups, tmp_path / "cache", products=False)
    assert its[0]["pre"] == "unify:爲" and len(its[0]["rows"]["為"]["tiles"]) == 1   # 缺图的格跳过
    assert its[0]["rows"]["爲"]["kr"] == 7
    st = B.build("codepoint", its, "b1", tmp_path / "p.html")
    assert st["tiles"] == 1 and "data:image/png;base64," in (tmp_path / "p.html").read_text(encoding="utf-8")
    res = tmp_path / "res"; res.mkdir()
    (res / "p0.json").write_text(json.dumps({"items": [{"id": "g1", "chars": ["為", "爲"], "pre": "unify:爲",
                                                        "pick": "split_follow"}]}), encoding="utf-8")
    main(["cp-apply", "--results", str(res), "--who", "S"])
    out = capsys.readouterr().out
    assert "為=爲,爲=為" in out


def test_seg_cause_cards(tmp_path):
    from guji_manager.review_pages import seg_causes as sc
    pp, pc = tmp_path / "页.tsv", tmp_path / "格.tsv"
    pp.write_text("册\t页\t格数\tpending_reason\t主成因\t全部旗\t细节\nvol44\t236\t2\tS02=2\tcol_gate=2\tcol_gate\t列异常\n", encoding="utf-8")
    pc.write_text("册\t格号\t页\t列\tpending_reason\nvol44\tvol44:236:1:3\t236\t1\tS02\nvol44\tvol44:236:1:4a\t236\t1\tS02\n", encoding="utf-8")
    c = sc.build_cards(pp, pc, crop=lambda i: "")[0]
    assert c["key"] == "vol44:236" and c["pre"] == "切分错" and len(c["cells"]) == 2


def test_seg_cause_uses_real_causes(tmp_path):
    from guji_manager.review.seg_causes import CAUSES
    from guji_manager.review_pages import seg_causes as sc
    assert set(CAUSES) <= set(sc._PRE), "新增成因码要补预选"
    pp, pc = tmp_path / "页.tsv", tmp_path / "格.tsv"
    pp.write_text("册\t页\t格数\tpending_reason\t主成因\t全部旗\t细节\nvol44\t236\t2\tS02=2\tcol_gate=2\tcol_gate\t列异常\n", encoding="utf-8")
    pc.write_text("册\t格号\t页\t列\tpending_reason\nvol44\tvol44:236:1:3\t236\t1\tS02\n", encoding="utf-8")
    c = sc.build_cards(pp, pc)[0]
    assert c["cause_name"] == CAUSES["col_gate"][0] and c["advice"] == CAUSES["col_gate"][1]


def test_expand_cells_v11():
    c = cards.build_cards(rows(10), k=3)[0]
    s0, s1, s2 = (s["id"] for s in c["samples"])
    # 只点了格、没点「本页其余都对」：只出点过的格，跟随格不出
    r = cards.expand_card_result(c, None, {s0: "seg", s1: "pick:已"})
    assert {x["id"]: (x["status"], x["char"]) for x in r} == {s0: ("seg", "以"), s1: ("pick", "已")}
    # 页文档＋逐格：没点的样例记对，有不对 → 跟随格 audit
    r = cards.expand_card_result(c, {"char": "以", "pick": "以", "bad": []}, {s2: "unclear"})
    d = {x["id"]: x["status"] for x in r}
    assert d[s0] == "ok" and d[s2] == "unclear" and {d[i] for i in c["followers"]} == {"audit"}
    r = cards.expand_card_result(c, {"char": "以", "pick": "以", "bad": []}, {s0: "pick:以"})
    assert {x["status"] for x in r} == {"ok", "follow"}


def test_build_exclude(tmp_path):
    items = [dict(id=f"1:{i}:1:1", pre="以", pre_conf="low") for i in range(6)]
    ex = tmp_path / "landed.json"; ex.write_text('["1:0:1:1", "1:1:1:1"]', encoding="utf-8")
    st = B.build("char_card", items, "b1", tmp_path / "p.html", exclude=B.read_ids([ex]))
    assert st["excluded"] == 2 and st["cells"] == 4
    assert "1:0:1:1" not in (tmp_path / "p.html").read_text(encoding="utf-8")


def test_crop_box_top_right_origin():
    from guji_manager.review_pages.crop import to_image_box
    assert to_image_box([10, 5, 19, 25], 100) == (80, 5, 90, 26)


def test_crop_cells(tmp_path):
    PIL = pytest.importorskip("PIL.Image")
    import json as _j
    (tmp_path / "sh").mkdir(); (tmp_path / "pg").mkdir()
    PIL.new("L", (100, 50), 255).save(tmp_path / "pg" / "3.png")
    (tmp_path / "sh" / "p0003.json").write_text(_j.dumps({"char_index": {"columns": [{"chars": [
        {"id": "001:3:1:1", "bbox_page": [10, 5, 19, 25]}]}]}}), encoding="utf-8")
    from guji_manager.review_pages.crop import crop_cells
    r = crop_cells(["001:3:1:1", "001:3:1:2"], str(tmp_path / "sh"), str(tmp_path / "pg"), tmp_path / "o")
    assert len(r["ok"]) == 1 and r["missing"] == ["001:3:1:2"]
    assert PIL.open(r["ok"][0]).size == (10, 21)


def test_cli_build_exclude(tmp_path, capsys):
    from guji_manager.review_pages.__main__ import main
    items = tmp_path / "i.jsonl"
    items.write_text("".join(json.dumps(dict(id=f"1:{i}:1:1", pre="以")) + "\n" for i in range(3)), encoding="utf-8")
    ex = tmp_path / "x.txt"; ex.write_text("1:0:1:1\n", encoding="utf-8")
    main(["build", "char_card", "--items", str(items), "--book", "b", "--out", str(tmp_path / "p.html"), "--exclude", str(ex)])
    assert '"excluded": 1' in capsys.readouterr().out


def test_common_js_safe_id():
    """后台 db 的 id 只认 ASCII：saveDoc 先过 safeId（中文书名 → -xx 字节）"""
    import shutil, subprocess
    from pathlib import Path
    js = (Path(__file__).parents[2] / "guji_manager/review_pages/templates/_common.js").read_text(encoding="utf-8")
    assert "id=safeId(id)" in js
    if not shutil.which("node"):
        return
    fn = next(l for l in js.splitlines() if l.startswith("function safeId"))
    out = subprocess.run(["node", "-e", fn + ';for(const s of ["c_b史記_p0","c_b988g3f0wsu_p1","a-b"])console.log(safeId(s))'],
                         capture_output=True, text=True, check=True).stdout.split()
    assert out[1] == "c_b988g3f0wsu_p1" and out[2] == "a-2db"
    assert out[0].isascii() and out[0].startswith("c_b-e5-8f-b2") and out[0].endswith("_p0")


def test_cli_expand_card_pick_doc(tmp_path, capsys):
    from guji_manager.review_pages.__main__ import main
    items = tmp_path / "i.jsonl"
    items.write_text("".join(json.dumps(dict(id=f"1:{i}:1:1", pre="以", ctx="上下【以】文", note="判语")) + "\n" for i in range(2)), encoding="utf-8")
    out = tmp_path / "p.html"
    main(["build", "char_card", "--items", str(items), "--book", "b", "--out", str(out)])
    assert "上下【以】文" in out.read_text(encoding="utf-8")
    res = tmp_path / "res"; res.mkdir()
    (res / "k.json").write_text(json.dumps({"card": "以", "pick": "已", "t": 1}), encoding="utf-8")
    (res / "c.json").write_text(json.dumps({"id": "1:0:1:1", "card": "以", "v": "seg", "t": 2}), encoding="utf-8")
    dec = tmp_path / "d.jsonl"
    main(["expand", "--cards", str(out.with_suffix(".cards.json")), "--results", str(res), "--out", str(dec)])
    rows = {r["id"]: r for r in map(json.loads, dec.read_text(encoding="utf-8").splitlines())}
    assert rows["1:0:1:1"]["status"] == "seg"
    assert rows["1:1:1:1"]["status"] == "pick" and rows["1:1:1:1"]["char"] == "已"


def test_char_card_cands(tmp_path):
    from guji_manager.review_pages.build import build
    items = [dict(id="005:142:7:3", pre="邯", ctx="西歸【□】鄘風", cands=[["邯", "字体"], ["邸", "Paddle"], ["⿰甘阝", "IDS"]])]
    st = build("char_card", items, "995ejelvk0", tmp_path / "p.html")
    html = (tmp_path / "p.html").read_text(encoding="utf-8")
    assert st["tpl_version"] == "1.7.0" and "Paddle" in html and "西歸【□】鄘風" in html and 's.cands||[]' in html


def test_char_card_ref_img(tmp_path):
    """1.5：ref_img（维基 SKQS 标准图）与本书切图并排；没给 ref_img 的格不受影响。"""
    from guji_manager.review_pages.build import build
    img = tmp_path / "a.png"; img.write_bytes(b"\x89PNG\r\n\x1a\n")
    ref = tmp_path / "ref.svg"; ref.write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    items = [dict(id="vol01:1:1:1", pre="卿", img=str(img), ref_img=str(ref), ref_label="维基 SKQS_2711"),
             dict(id="vol01:1:1:2", pre="卿", img=str(img))]
    build("char_card", items, "96mid1ogzk", tmp_path / "p.html")
    html = (tmp_path / "p.html").read_text(encoding="utf-8")
    assert "维基 SKQS_2711" in html and "data:image/svg+xml;base64," in html and "s.ref_img" in html


def test_char_card_font_subset(tmp_path):
    """1.5.1：给了字体就内嵌子集；没有任何字体有的字进 nofont；没给字体不变。"""
    from guji_manager.review_pages.build import build, font_subset_css
    import pytest
    pytest.importorskip("fontTools")
    items = [dict(id="a#1", pre="卿", cands=[["卿", "v2"]], ctx="左【〓】右")]
    st = build("char_card", items, "b", tmp_path / "p.html", rest_ok=False, fonts=[])
    html = (tmp_path / "p.html").read_text(encoding="utf-8")
    assert "GujiSub" not in html and st["tpl_version"] == "1.7.0"
    css, left = font_subset_css({"c": "卿"}, [])
    assert css == "" and left == []          # 常用字内嵌没有也不标码位（交给看页机器的系统字体）
    css, left = font_subset_css({"c": "卿\U00020001\u3401"}, [])
    assert left == ["\u3401", "\U00020001"]   # 只标真生僻字（扩展 A、第二三平面）


def test_nofont_no_cjk_fonts_only_rare(tmp_path, monkeypatch):
    """ZM 12-01：出页机没 cv 字体目录、只有自带 Jigmo3（扩展 G–J）时，常用字不能进 nofont、页上显码位。"""
    import pytest
    pytest.importorskip("fontTools")
    from guji_manager.review_pages import build as b
    fs = b._bundled_fonts()
    if not fs:
        pytest.skip("no bundled font")
    monkeypatch.setattr(b, "auto_fonts", lambda: fs)
    items = [{"id": f"001:1:1:{i}", "pre": ch, "cov": .9, "img": None, "n": 1} for i, ch in enumerate("宮商角徵羽之乎者也\U00020001")]
    out = tmp_path / "g.html"
    b.build("char_grid", items, "b", out)
    html = out.read_text(encoding="utf-8")
    data = json.loads(html.split("const D=", 1)[1].split(";const NOF", 1)[0])
    assert data["nofont"] == ["\U00020001"] and data["font_warn"] is None


def test_font_warn_banner(tmp_path, monkeypatch):
    """页上显码位的字占比高（≥20% 且 ≥5 个）时页顶挂红条。"""
    from guji_manager.review_pages import build as b
    assert b.font_warn(100, ["x"] * 4, []) is None
    assert b.font_warn(100, ["x"] * 19, []) is None
    assert "20/100" in b.font_warn(100, ["x"] * 20, ["/a/Jigmo3-20250912.ttf"])
    rare = [chr(0x20000 + i) for i in range(6)]
    monkeypatch.setattr(b, "font_subset_css", lambda data, fonts: ("", rare))
    monkeypatch.setattr(b, "nofont_pngs", lambda nofont, fonts, size=56: {})   # 本机有 Jigmo 时会渲成 PNG 而不报红条，测试与机器字体无关
    items = [{"id": f"001:1:1:{i}", "pre": ch, "cov": .9, "img": None, "n": 1} for i, ch in enumerate(rare + ["之"])]
    out = tmp_path / "g.html"
    b.build("char_grid", items, "b", out, fonts=["/x/Jigmo3-20250912.ttf"])
    html = out.read_text(encoding="utf-8")
    assert '"font_warn": "本页 6/7' in html and "fontWarnBanner" in html


def test_cli_build_no_rest_ok(tmp_path, capsys):
    from guji_manager.review_pages.__main__ import main
    items = tmp_path / "i.jsonl"
    items.write_text(json.dumps(dict(id="1:0:1:1", pre="以")) + "\n", encoding="utf-8")
    out = tmp_path / "p.html"
    main(["build", "char_card", "--items", str(items), "--book", "b", "--out", str(out), "--no-rest-ok"])
    assert '"rest_ok": false' in out.read_text(encoding="utf-8")


def test_results_flatten_and_unconfirmed():
    from guji_manager.review_pages import results
    docs = [{"id": "a", "how": "click", "t": 5, "pick": "X"}, {"id": "a", "how": "page_ok", "t": 3, "pick": "Y"},
            {"id": "b", "how": "page_ok", "t": 1}, {"kind": "secs", "page": 0, "secs": 9, "ids": ["a"]},
            {"items": [{"id": "c", "pick": "Z"}]}]
    f = results.flatten(docs)
    assert f["a"]["pick"] == "X" and f["b"]["how"] == "page_ok" and f["c"]["how"] == "page_ok"
    assert results.unconfirmed(["a", "b", "c", "d"], docs) == ["d"]
    assert results.secs_by_page(docs) == {0: 9}


def test_ledger_from_item_docs():
    docs = [{"id": str(i), "how": "click" if i < 2 else "page_ok", "page": 0, "pre": "王", "pick": "玉" if i == 0 else "王",
             "kind": "K", "t": i, "tpl_version": "1.1.0"} for i in range(4)]
    docs.append({"kind": "secs", "page": 0, "secs": 40, "ids": ["0", "1", "2", "3"]})
    r = ledger.from_result_docs(docs, "gold_sample", "1.1.0")
    assert len(r) == 1 and r[0]["cells"] == 4 and r[0]["overturn"] == 1 and r[0]["secs"] == 40


def test_cp_decisions_only_confirmed(tmp_path):
    from guji_manager.review_pages import codepoint as cp
    docs = [{"id": "g1", "how": "click", "chars": ["為", "爲"], "pre": "unify:爲", "pick": "split_follow", "t": 1},
            {"kind": "secs", "page": 0, "secs": 3, "ids": ["g1"]}]
    d = cp.decisions_from_docs(docs)
    assert [x["id"] for x in d] == ["g1"]


def test_cli_unconfirmed_and_closeout_sum(tmp_path, capsys):
    from guji_manager.review_pages.__main__ import main
    items = tmp_path / "i.jsonl"
    items.write_text(json.dumps({"key": "g1"}) + "\n" + json.dumps({"key": "g2"}) + "\n", encoding="utf-8")
    res = tmp_path / "res"; res.mkdir()
    (res / "a.json").write_text(json.dumps({"id": "g1", "how": "click", "pick": "留人审", "n": 5}), encoding="utf-8")
    (res / "b.json").write_text(json.dumps({"id": "g3", "how": "page_ok", "pick": "放行", "n": 2}), encoding="utf-8")
    main(["unconfirmed", "--items", str(items), "--results", str(res)])
    assert "1/2 项未确认" in capsys.readouterr().out
    main(["closeout-sum", "--results", str(res)])
    assert json.loads(capsys.readouterr().out) == {"留人审": 5, "放行": 2}


def test_char_review_pull_item_docs(tmp_path):
    from guji_manager.review_pages import char_review as cr
    rows = [{"book": "b", "page": 0, "ok": [["1:1:1:1", "王"]], "bad": []},
            {"book": "b", "id": "1:1:1:2", "how": "click", "bad": True, "pre": "天", "page": 0, "t": 1},
            {"book": "b", "id": "1:1:1:3", "how": "page_ok", "bad": False, "pre": "地", "page": 0, "t": 1}]
    src, out = tmp_path / "r.json", tmp_path / "o.json"
    src.write_text(json.dumps(rows), encoding="utf-8")
    cr.main(["pull", str(src), str(out)])
    d = json.loads(out.read_text(encoding="utf-8"))
    assert sorted(x[0] for x in d["ok"]) == ["1:1:1:1", "1:1:1:3"] and d["bad"] == ["1:1:1:2"]


def test_expand_kind(tmp_path):
    rs = [dict(id=f"1:{i}:1:1", pre="以", pre_conf="high", kind="Z01") for i in range(10)]
    c = cards.build_cards(rs, k=3)[0]
    out = cards.expand_card_result(c, {"char": "以", "pick": "以", "bad": []})
    assert all(r["kind"] == "Z01" for r in out)


def test_gold_strip_and_check_mode(tmp_path):
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    it = dict(id="1:1:1:1", pre="百", left="白石" * 10, right="山房" * 10, cands={"百": ["整理本"]}, ref_char="百",
              strip=[str(img)] * 3, strip_at=1, kind="Z01")
    B.build("gold_sample", [it], "b", tmp_path / "g.html", mode="check")
    h = (tmp_path / "g.html").read_text(encoding="utf-8")
    assert '"mode": "check"' in h and h.count("data:image/png;base64,") >= 3


# ── near_pair / lib_audit（A23 11-05）────────────────────────────────────────
def _np_items():
    return [dict(key="畫書", a="畫", b="書", ex_a=[["i1", PNG_PATH_PLACEHOLDER]], ex_b=[["i2", PNG_PATH_PLACEHOLDER]],
                 cells=[dict(id="v2:vol01:1:1:1", img=PNG_PATH_PLACEHOLDER, inst=True, cur="畫"),
                        dict(id="v2:vol01:1:1:2", img=PNG_PATH_PLACEHOLDER, inst=False),
                        dict(id="v2:vol01:1:1:3", img=PNG_PATH_PLACEHOLDER, inst=False),
                        dict(id="v2:vol01:1:1:4", img=PNG_PATH_PLACEHOLDER, inst=False)])]


PNG_PATH_PLACEHOLDER = ""


def test_near_pair_build_and_events(tmp_path):
    from guji_manager.review_pages import pair_audit as PA
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    items = _np_items()
    for g in items:
        g["ex_a"] = [[t[0], str(img)] for t in g["ex_a"]]; g["ex_b"] = [[t[0], str(img)] for t in g["ex_b"]]
        for c in g["cells"]:
            c["img"] = str(img)
    out = tmp_path / "np.html"
    st = B.build("near_pair", items, "b1", out)
    assert st["pairs"] == 1 and st["cells"] == 4 and st["page_type"] == "near_pair"
    side = json.loads(out.with_suffix(".items.json").read_text(encoding="utf-8"))
    assert "img" not in side[0]["cells"][0] and "ex_a" not in side[0]
    docs = [dict(id="v2:vol01:1:1:1", pair="畫書", how="click", v="b", t=1),        # 库里标畫，人定書 → relabel
            dict(id="v2:vol01:1:1:1", pair="畫書", how="click", v="a", t=2),        # 后写覆盖：改回畫＝认同，不出事件
            dict(id="v2:vol01:1:1:2", pair="畫書", how="click", v="b", t=1),        # 待审格 → confirm
            dict(id="v2:vol01:1:1:3", pair="畫書", how="click", v="neither", pick="盡", t=1),
            dict(id="v2:vol01:1:1:4", pair="畫書", how="click", v="unclear", t=1)]
    decs = PA.near_pair_decisions(side, docs)
    assert {d["id"]: d["status"] for d in decs} == {"v2:vol01:1:1:1": "pick", "v2:vol01:1:1:2": "pick",
                                                    "v2:vol01:1:1:3": "pick", "v2:vol01:1:1:4": "unclear"}
    sp = PA.to_specs(decs, "vol01", "t")
    got = {s["key"]: (s["kind"], s["payload"].get("v"), s["payload"].get("char") or s["payload"].get("shape")) for s in sp}
    assert got == {"v2:vol01:1:1:2": ("confirm", "confirm", "書"), "v2:vol01:1:1:3": ("confirm", "confirm", "盡")}


def test_near_pair_exclude(tmp_path):
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    items = _np_items()
    for g in items:
        g["ex_a"] = []; g["ex_b"] = []
        for c in g["cells"]:
            c["img"] = str(img)
    st = B.build("near_pair", items, "b1", tmp_path / "x.html", exclude={"v2:vol01:1:1:1", "v2:vol01:1:1:2"})
    assert st["cells"] == 2 and st["excluded"] == 2
    st = B.build("near_pair", items, "b1", tmp_path / "y.html", exclude={c["id"] for c in items[0]["cells"]})
    assert st["pairs"] == 0


def test_lib_audit_build_and_events(tmp_path):
    from guji_manager.review_pages import pair_audit as PA
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    items = [dict(char="官", tiles=[dict(id="v2:vol01:1:1:1", img=str(img)), dict(id="v2:vol01:1:1:2", img=str(img)),
                                    dict(id="v2:vol01:1:1:3", img=str(img)), dict(id="v2:vol01:1:1:4", img=str(img))])]
    out = tmp_path / "la.html"
    st = B.build("lib_audit", items, "b1", out)
    assert st["groups"] == 1 and st["tiles"] == 4
    side = json.loads(out.with_suffix(".items.json").read_text(encoding="utf-8"))
    docs = [dict(id="v2:vol01:1:1:1", char="官", how="click", v="relabel", to="宫", t=1),
            dict(id="v2:vol01:1:1:2", char="官", how="click", v="relabel", to="官", t=1),      # 改成自己＝无效
            dict(id="v2:vol01:1:1:3", char="官", how="click", v="evict", t=1),
            dict(id="v2:vol01:1:1:4", char="官", how="click", v="near_form", to="宮", t=1),
            dict(id="nope", char="官", how="click", v="evict", t=1)]
    decs = PA.lib_audit_decisions(side, docs)
    assert [d["status"] for d in decs] == ["relabel", "relabel_bad", "evict", "near_form"]
    sp = PA.to_specs(decs, "vol01", "t")
    assert [s["payload"]["v"] for s in sp] == ["relabel", "evict", "near_form"]
    ev = sp[1]["payload"]
    assert ev["review"] is True and ev["char_self"] == "官"     # 审阅页撤库 → cv evict_review 闸：文本撤下、重新人审
    assert sp[0]["payload"]["char"] == "宫" and sp[2]["payload"]["peer_char"] == "宮"
    assert all(s["kind"] == "glyph_audit" and s["payload"]["instance_id"] == s["key"] for s in sp)
    # 撤库保留字（11-28）：不出普通事件（会作废人裁），单列 keep-human 清单（keep_text，2026-12-02）
    d2 = PA.lib_audit_decisions(side, [dict(id="v2:vol01:1:1:3", char="官", how="click", v="evict_keep", t=2)])
    assert PA.to_specs(d2, "vol01", "t") == []
    keep = PA.keep_specs(d2, "t")
    assert keep == [{"v": "evict", "instance_id": "v2:vol01:1:1:3", "keep_text": True, "old_char": "官",
                     "note": keep[0]["note"]}]
    from guji_manager.ops.keep_human import load_specs
    kp = tmp_path / "k.jsonl"; kp.write_text(json.dumps(keep[0], ensure_ascii=False) + "\n", encoding="utf-8")
    assert load_specs(kp)[0][0]["keep_text"] is True


def test_lib_audit_trad_side_by_side(tmp_path):
    """lib_audit 1.4.0 并列繁体：build 时算好 tile.trad（一简多繁给列表），合法两刻形不出；事件格式不变。"""
    pytest.importorskip("opencc")
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    items = [dict(char="干", tiles=[
        dict(id="v2:vol01:1:1:1", img=str(img), sug="发"),
        dict(id="v2:vol01:1:1:2", img=str(img), sug="宫"),
        dict(id="v2:vol01:1:1:3", img=str(img), sug="官", trad=["X"])])]
    out = tmp_path / "la.html"
    B.build("lib_audit", items, "b1", out)
    html = out.read_text(encoding="utf-8")
    assert '"trad": ["發", "髮"]' in html or '"trad":["發","髮"]' in html
    assert '"trad": ["X"]' in html or '"trad":["X"]' in html
    assert "宮" not in B.trad_table().get("宫", []) and "宫" not in B.trad_table()
    assert "吕" not in B.trad_table() and "幷" not in sum(B.trad_table().values(), [])


def test_lib_audit_ok_only_on_turned_pages():
    """翻过的页上没点的刻例＝ok；没翻到的页不出决定（没看过不等于认可）。"""
    from guji_manager.review_pages import pair_audit as PA
    side = [dict(char="官", tiles=[dict(id="a1"), dict(id="a2")]), dict(char="宮", tiles=[dict(id="b1")])]
    docs = [dict(id="a1", char="官", how="click", v="evict", t=1),
            dict(kind="secs", page=0, secs=12, ids=["a1", "a2"])]
    decs = PA.lib_audit_decisions(side, docs, with_ok=True)
    assert {d["id"]: d["status"] for d in decs} == {"a1": "evict", "a2": "ok"}
    assert PA.lib_audit_decisions(side, docs) == [d for d in decs if d["status"] != "ok"]
    sp = PA.to_specs(decs, "bk", "t")
    ok = [s for s in sp if s["payload"]["v"] == "ok"][0]
    assert ok["kind"] == "glyph_audit" and ok["payload"] == {"v": "ok", "instance_id": "a2", "char_self": "官", "source": "t"}


def test_cli_pair_events(tmp_path, capsys):
    from guji_manager.review_pages.__main__ import main
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    items = [dict(char="官", tiles=[dict(id="v2:vol01:1:1:1", img=str(img))])]
    out = tmp_path / "la.html"
    B.build("lib_audit", items, "b1", out)
    res = tmp_path / "res"; res.mkdir()
    (res / "x.json").write_text(json.dumps(dict(id="v2:vol01:1:1:1", char="官", how="click", v="evict", t=1)), encoding="utf-8")
    ev = tmp_path / "ev.jsonl"
    main(["pair-events", "lib_audit", "--items", str(out.with_suffix(".items.json")), "--results", str(res),
          "--book", "vol01", "--out", str(ev)])
    rows = [json.loads(l) for l in ev.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["kind"] == "glyph_audit" and rows[0]["payload"]["v"] == "evict"
    assert "dry-run" in capsys.readouterr().out


def test_pair_audit_ignores_unconfirmed_docs():
    from guji_manager.review_pages import pair_audit as PA
    items = [dict(key="畫書", a="畫", b="書", cells=[dict(id="c1", inst=False)])]
    assert PA.near_pair_decisions(items, [dict(id="c1", pair="畫書", v="a", t=1)]) == []      # 没有 how＝没确认
    assert PA.near_pair_decisions(items, [dict(id="c1", pair="另一对", how="click", v="a", t=1)]) == []


# ---- 字块质量 glyph_quality ----

def envelope(i, crops, book="vol05"):
    return {"id": i, "status": "active", "label_origin": "human", "history": [], "source_events": [],
            "anchor": {"book": book, "page": 1, "col": 1, "slot": 21, "sub": None, "end": "bot", "patch_key": "k"},
            "expected": {"char": "索", "crops": crops}, "input": {}}


def test_glyph_quality_envelope_input(tmp_path):
    from guji_manager.review_pages import glyph_quality as gq
    (tmp_path / "crops").mkdir(); (tmp_path / "crops/a.png").write_bytes(PNG)
    rows = [envelope("vol05:1:1:21", {"off": {"file": "crops/a.png", "sha": "s1", "label": None},
                                      "on": {"file": "crops/a.png", "sha": "s2", "label": None}}),
            envelope("vol05:2:1:21", {"off": {"file": "crops/a.png", "sha": "s3", "label": "clean"},   # 已标：不上页
                                      "on": {"file": "crops/a.png", "sha": "s3", "label": "clean"}}),
            envelope("vol18:3:1:21", {"off": {"file": "crops/a.png", "sha": "s4", "label": None},
                                      "on": {"file": "crops/a.png", "sha": "s4", "label": None}}, "vol18")]
    its = gq.normalize(rows, tmp_path)
    assert [r["id"] for r in its] == ["vol05:1:1:21", "vol18:3:1:21"]
    assert [c["name"] for c in its[0]["crops"]] == ["旧", "新"]
    assert len(its[1]["crops"]) == 1 and its[1]["crops"][0]["also"] == ["on"] and its[1]["crops"][0]["name"] == "旧＝新"            # 同 sha 只上一块
    assert its[1]["book"] == "vol18" and its[0]["crops"][0]["img"] == str(tmp_path / "crops/a.png")
    assert len(gq.normalize(rows, tmp_path, include_labeled=True)) == 3
    out = tmp_path / "p.html"
    st = B.build("glyph_quality", rows, "frame-end", out, root=tmp_path, exclude={"s2", "vol18:3:1:21"})
    assert st["items"] == 1 and st["crops"] == 1 and st["excluded"] == 1
    html = out.read_text(encoding="utf-8")
    assert '"sha": "s1"' in html and '"s2"' not in html and "glyphPair" in html


def test_glyph_quality_apply_newest_wins():
    from guji_manager.review_pages import glyph_quality as gq
    D = dict(page_type="glyph_quality", tpl_version="1.0.0", book="frame-end", vol="vol05")
    docs = [dict(D, id="vol05:1:1:21|s1", cell="vol05:1:1:21", sha="s1", key="off", label="frame", how="click", t=1),
            dict(D, id="vol05:1:1:21|s1", cell="vol05:1:1:21", sha="s1", key="off", label="cut", how="click", t=5),   # 新的赢
            dict(D, id="vol05:1:1:21|s2", cell="vol05:1:1:21", sha="s2", key="on", label="clean", how="page_ok", t=2),
            dict(D, id="vol05:1:1:21|s9", cell="vol05:1:1:21", sha="s9", key="on", label="frame", how="click", t=3),  # sha 对不上：不写
            dict(D, id="vol05:2:1:21|s3", cell="vol05:2:1:21", sha="s3", label="frame", t=4),                      # 没 how：未确认
            {"kind": "secs", "page": 0, "secs": 3, "ids": []},
            dict(page_type="char_card", id="x", sha="s1", label="frame", how="click", t=9)]
    lab = gq.labels_from_docs(docs)
    assert lab[("vol05:1:1:21", "s1")]["label"] == "cut" and ("vol05:2:1:21", "s3") not in lab
    assert {r["sha"] for r in gq.label_rows(lab)} == {"s1", "s2", "s9"}
    exp = {"page_type": "glyph_quality", "labels": [dict(cell="vol05:3:1:21", sha="s5", label="unsure", how="click")]}
    assert gq.labels_from_docs([exp])[("vol05:3:1:21", "s5")]["label"] == "unsure"          # 导出 JSON 也认
    rows = [envelope("vol05:1:1:21", {"off": {"sha": "s1", "label": None}, "on": {"sha": "s2", "label": "frame"}}),
            envelope("vol05:2:1:21", {"off": {"sha": "s3", "label": "clean"}})]
    rows, stat = gq.apply_to_shard(rows, lab, "2026-11-05T00:00:00Z", "测试")
    assert rows[0]["expected"]["crops"]["off"]["label"] == "cut" and rows[0]["expected"]["crops"]["on"]["label"] == "clean"
    assert stat["labeled"] == 1 and stat["relabeled"] == 1
    assert rows[0]["history"][-1]["change"] == "labeled" and "off:None→cut" in rows[0]["history"][-1]["why"]
    assert rows[1]["expected"]["crops"]["off"]["label"] == "clean" and rows[1]["history"] == []


def test_glyph_quality_cli_roundtrip(tmp_path, capsys):
    from guji_manager.review_pages.__main__ import main
    shard = tmp_path / "items.jsonl"
    shard.write_text(json.dumps(envelope("vol05:1:1:21", {"off": {"sha": "s1", "label": None}})) + "\n", encoding="utf-8")
    res = tmp_path / "res"; res.mkdir()
    (res / "a.json").write_text(json.dumps(dict(page_type="glyph_quality", tpl_version="1.0.0", book="b", vol="vol05",
                                                id="vol05:1:1:21|s1", cell="vol05:1:1:21", sha="s1", key="off",
                                                label="frame", how="click", t=1)), encoding="utf-8")
    main(["gq-apply", "--results", str(res), "--out", str(tmp_path / "lab.jsonl")])
    lab = [json.loads(l) for l in (tmp_path / "lab.jsonl").read_text(encoding="utf-8").splitlines()]
    assert lab == [dict(id="vol05:1:1:21", sha="s1", book="vol05", key="off", keys=None, label="frame", how="click", t=1)]
    assert B.read_ids([tmp_path / "lab.jsonl"]) == {"s1"}                      # 结果文件直接当 --exclude：按字块撤
    main(["gq-apply", "--results", str(res), "--out", str(tmp_path / "new.jsonl"), "--shard", str(shard)])
    new = json.loads((tmp_path / "new.jsonl").read_text(encoding="utf-8"))
    assert new["expected"]["crops"]["off"]["label"] == "frame"


def test_glyph_quality_template_contract():
    """必备功能：点即存（每点一条文档，id 过 safeId、带页型/版本/册/格号/sha）、读回、导出、共用放大组件。"""
    from pathlib import Path
    tpl = (Path(__file__).parents[2] / "guji_manager/review_pages/templates/glyph_quality.tpl.html").read_text(encoding="utf-8")
    assert "makeStore(" in tpl and "/*STORE_JS*/" in tpl and "S.restore()" in tpl and "exportAll" in tpl
    assert "glyphPair(" in tpl
    js = (Path(__file__).parents[2] / "guji_manager/review_pages/templates/_common.js").read_text(encoding="utf-8")
    assert "function glyphBox(" in js and "function glyphPair(" in js
def test_pair_sample_groups_stable_and_ctx():
    from guji_manager.review_pages import pair
    cells = [{"id": f"1:{i}:1:1", "group": "王/玉" if i % 2 else "己/已", "left": "甲", "right": "乙", "ref_char": "王"}
             for i in range(100)]
    a = pair.sample_groups(cells, 30)
    b = pair.sample_groups(list(reversed(cells)), 30)
    assert a == b and [g["key"] for g in a] == ["己/已", "王/玉"]          # 稳定，和输入顺序无关
    assert all(len(g["tiles"]) == 30 and g["n"] == 50 for g in a)
    assert a[0]["tiles"][0][3] == {"left": "甲", "right": "乙", "ref_char": "王"}
    assert len(pair.sample_groups(cells[:5], 30)[0]["tiles"]) == 3
    assert pair.sample_groups(cells[:5], 30, min_cells=10) == []


def test_pair_rates_and_whitelist(tmp_path, capsys):
    from guji_manager.review_pages import pair
    from guji_manager.review_pages.__main__ import main
    mk = lambda n_same, n_diff: {f"c{i}": "same" if i < n_same else "diff" for i in range(n_same + n_diff)}
    docs = [{"key": "A", "pick": "同字", "marks": mk(30, 0), "how": "click", "t": 1, "n_tiles": 30},
            {"key": "B", "pick": "同字", "marks": mk(28, 2), "how": "click", "t": 1, "n_tiles": 30},
            {"key": "C", "pick": "同字", "marks": mk(10, 0), "how": "click", "t": 1, "n_tiles": 30},
            {"key": "D", "pick": "不同字", "marks": mk(0, 30), "how": "click", "t": 1, "n_tiles": 30}]
    rows = pair.rates(docs)
    assert rows[1]["same"] == 28 and abs(rows[1]["rate"] - 28 / 30) < 1e-9
    wl = pair.whitelist(rows)
    assert wl["ok"] == ["A"] and {k for k, _ in wl["hold"]} == {"B", "C", "D"}
    assert pair.whitelist(rows, min_rate=0.9)["ok"] == ["A", "B"]
    res = tmp_path / "res"; res.mkdir()
    (res / "x.json").write_text(json.dumps({"items": docs}), encoding="utf-8")
    main(["pair-apply", "--results", str(res)])
    assert "# 可入白名单：A" in capsys.readouterr().out


def test_pair_page_with_ctx_and_cli(tmp_path, capsys):
    from guji_manager.review_pages import registry
    from guji_manager.review_pages.__main__ import main
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    cells = tmp_path / "c.jsonl"
    cells.write_text("".join(json.dumps({"id": f"1:{i}:1:1", "group": "王/玉", "img": str(img), "left": "左", "right": "右"}) + "\n"
                             for i in range(40)), encoding="utf-8")
    main(["pair-items", "--cells", str(cells), "--out", str(tmp_path / "i.jsonl"), "-n", "30"])
    main(["build", "pair_whitelist", "--items", str(tmp_path / "i.jsonl"), "--book", "b1", "--out", str(tmp_path / "p.html")])
    html = (tmp_path / "p.html").read_text(encoding="utf-8")
    assert '"left": "左"' in html and registry.get("pair_whitelist").version in html and "data:image/png;base64," in html


def test_codepoint_glyph_images_embedded(tmp_path):
    img = tmp_path / "g.png"; img.write_bytes(PNG)
    its = [dict(key="g1", chars=["", "突"], glyphs={"": str(img)},
                rows={"": {"adm": 1}, "突": {"img": str(img)}})]
    B.build("codepoint", its, "b1", tmp_path / "p.html")
    html = (tmp_path / "p.html").read_text(encoding="utf-8")
    assert html.count("data:image/png;base64,") >= 2 and "2.3.1" in html and str(img) not in html


def test_char_card_hard_solo_and_unknown(tmp_path):
    from guji_manager.review_pages import cards as cm
    rows = [dict(id="1:0:1:1", pre="以"), dict(id="1:0:1:2", pre="以"), dict(id="1:0:1:3", pre="之")]
    cs = cm.build_cards(rows, 3, solo=True)
    assert [c["samples"][0]["id"] for c in cs] == ["1:0:1:1", "1:0:1:2", "1:0:1:3"] and all(not c["followers"] for c in cs)
    r = cm.expand_card_result(cs[0], None, {"1:0:1:1": "unknown:亻火又"})
    assert r == [{"id": "1:0:1:1", "char": "以", "status": "unknown", "kind": None, "parts": "亻火又"}]
    assert cm.expand_card_result(cs[1], None, {"1:0:1:2": "notchar"})[0]["status"] == "notchar"


def test_cli_build_hard_page_is_solo(tmp_path):
    from guji_manager.review_pages.__main__ import main
    items = tmp_path / "i.jsonl"
    items.write_text("".join(json.dumps(dict(id=f"1:0:1:{i}", pre="以", seg_hint="S 切分")) + "\n" for i in range(3)), encoding="utf-8")
    out = tmp_path / "p.html"
    main(["build", "char_card", "--items", str(items), "--book", "b", "--out", str(out), "--no-rest-ok", "--per-card", "3"])
    cs = json.loads(out.with_suffix(".cards.json").read_text(encoding="utf-8"))
    assert len(cs) == 3 and "認不出" not in out.read_text(encoding="utf-8") and "认不出" in out.read_text(encoding="utf-8")


# ── ref_check 整理本真错复核（A32 11-06）─────────────────────────────────────
def _rc_fixture(tmp_path):
    from PIL import Image
    shrink = tmp_path / "shrink" / "vol08"; shrink.mkdir(parents=True)
    pages = tmp_path / "pages" / "vol08"; pages.mkdir(parents=True)
    Image.new("L", (100, 100), 255).save(pages / "3.png")
    chars = [{"id": f"vol08:3:1:{i}", "bbox_page": [10 + 15 * i, 10, 22 + 15 * i, 30]} for i in range(1, 6)]
    (shrink / "p0003.json").write_text(json.dumps({"char_index": {"columns": [{"chars": chars}]}}), encoding="utf-8")
    return str(tmp_path / "shrink" / "{vol}"), str(tmp_path / "pages" / "{vol}")


def test_ref_check_items_order_and_apply(tmp_path):
    from guji_manager.review_pages import ref_check as RC
    sd, pd = _rc_fixture(tmp_path)
    cells = [dict(id="vol08:3:1:2", ref="話", lib="詁"), dict(id="8:3:1:3", ref="新", lib="浙", ref_suspect="ref"),
             dict(id="vol08:3:1:4", ref="王", lib="玉", ref_suspect="lib"), dict(id="vol08:3:1:9", ref="x")]
    items, miss = RC.build_items(cells, sd, pd, tmp_path / "img")
    assert miss == ["vol08:3:1:9"]
    assert [i["id"] for i in items] == ["vol08:3:1:3", "vol08:3:1:2", "vol08:3:1:4"]     # ref 最前、lib 最后
    assert items[0]["cands"] == {"新": ["整理本"], "浙": ["库首位"]} and items[0]["strip_at"] == 2 and len(items[0]["strip"]) == 5
    B.build("ref_check", items, "96mid1ogzk", tmp_path / "rc.html")
    h = (tmp_path / "rc.html").read_text(encoding="utf-8")
    assert '"mode": "check"' in h and "ref_check" in h and "改作" in h
    docs = [dict(id="vol08:3:1:3", how="click", pre="新", pick="浙", verdict="char", t=1),
            dict(id="vol08:3:1:2", how="click", pre="話", pick="話", verdict="char", t=1),
            dict(id="vol08:3:1:4", how="click", pre="王", pick="", verdict="unclear", t=1)]
    assert RC.apply_results(docs) == [{"cell": "vol08:3:1:3", "old": "新", "new": "浙", "note": ""}]


def test_char_card_doc_id_is_safe_for_db(tmp_path):
    """逐格文档 id 必须过 safeId：格号里的 # : + 后台库不收（11-06 Sheldon 报后台存档失败）。"""
    from guji_manager.review_pages import registry
    tpl = (registry.TEMPLATE_DIR / "char_card.tpl.html").read_text(encoding="utf-8") if hasattr(registry, "TEMPLATE_DIR") else None
    if tpl is None:
        import pathlib
        tpl = (pathlib.Path(registry.__file__).parent / "templates" / "char_card.tpl.html").read_text(encoding="utf-8")
    assert 'D.coll+"/c_"+safeId(id)' in tpl and 'D.coll+"/c_"+id' not in tpl


def test_seg_cut_labels_and_page_coords():
    from guji_manager.review_pages import seg_cut as sc
    row = dict(id="a", grids={"main": [dict(id="a", bbox_col=[0, 100, 50, 200], bbox_page=[10, 1100, 60, 1300])]})
    assert sc.page_map(row) == (2.0, 900.0)
    docs = [dict(page_type="seg_cut", cell="a", label="cut", cuts=[150.0], cuts_page=[1200.0], how="click", t=1),
            dict(page_type="seg_cut", cell="a", label="keep", cuts=[], how="click", t=2),
            dict(page_type="seg_cut", cell="b", label="cut", cuts=[1], how="page_ok", t=1),
            dict(page_type="seg_cut", cell="c", label="x", how="click", t=1)]
    rows = sc.label_rows(sc.labels_from_docs(docs))
    assert [(r["id"], r["label"]) for r in rows] == [("a", "keep"), ("b", "cut")]


def test_col_check_screens_and_labels(tmp_path):
    from guji_manager.review_pages import col_check as cc
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    rows = cc.normalize([dict(id=f"v:{p}:{c}", vol="v", page=p, col=c, img=str(img), cells=[])
                         for p in (12, 3) for c in (1, 2)])
    assert [(r["id"], r["screen"]) for r in rows] == [("v:3:1", 0), ("v:3:2", 0), ("v:12:1", 1), ("v:12:2", 1)]
    assert not any(r["focus"] for r in rows)
    assert cc.normalize([dict(id="v:1:1", vol="v", page=1, col=1, img=str(img), cells=[], focus=True)])[0]["focus"]
    docs = [dict(page_type="col_check", cell="a", label="bad", bad=["a:1"], how="click", t=1),
            dict(page_type="col_check", cell="a", label="ok", how="page_ok", t=2),
            dict(page_type="col_check", cell="b", label="bad", bad=["b:3"], how="click", t=1),
            dict(page_type="col_check", cell="c", label="x", how="click", t=1)]
    out = cc.label_rows(cc.labels_from_docs(docs))
    assert [(r["id"], r["label"], r["bad"]) for r in out] == [("a", "ok", []), ("b", "bad", ["b:3"])]


def test_cut_check_screens_and_labels(tmp_path):
    from guji_manager.review_pages import cut_check as ct
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    rows = ct.normalize([dict(id="v:3:1:1", vol="v", page=3, col=1, img=str(img), top=None, bottom=0.5),
                         dict(id="v:3:1:2", vol="v", page=3, col=1, img=str(img), top=0.2, bottom=None),
                         dict(id="v:3:2:1", vol="v", page=3, col=2, img=str(img), top=None, bottom=None),   # 单格列：无切线，跳过
                         dict(id="v:3:3:1", vol="v", page=3, col=3, img=str(img), top=None, bottom=0.4)])
    assert [(r["id"], r["screen"], r["top"], r["bottom"]) for r in rows] == [
        ("v:3:1:1", 0, None, 0.5), ("v:3:1:2", 0, 0.2, None), ("v:3:3:1", 1, None, 0.4)]
    docs = [dict(page_type="cut_check", cell="a", label="bad", bad=["top"], how="click", t=1),
            dict(page_type="cut_check", cell="a", label="ok", how="page_ok", t=2),
            dict(page_type="cut_check", cell="b", label="bad", bad=["bottom", "top"], how="click", t=1),
            dict(page_type="col_check", cell="c", label="ok", how="click", t=1)]
    out = ct.label_rows(ct.labels_from_docs(docs))
    assert [(r["id"], r["label"], r["bad"]) for r in out] == [("a", "ok", []), ("b", "bad", ["bottom", "top"])]


def test_cut_check_poly_items_and_fix_label(tmp_path):
    """1.3.0：项带 poly＝可改折线；没有 top/bottom 也不跳过；改过的结果 label=fix 带 poly。"""
    from guji_manager.review_pages import cut_check as ct
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    rows = ct.normalize([dict(id="p1", vol="v", page=3, col=1, img=str(img), top=None, bottom=None, poly=[[1, 0.5], [0, 0.4]])])
    assert rows[0]["poly"] == [[1.0, 0.5], [0.0, 0.4]]
    docs = [dict(page_type="cut_check", cell="p1", label="fix", poly=[[1, 0.6], [0, 0.4]], how="click", t=3)]
    out = ct.label_rows(ct.labels_from_docs(docs))
    assert out[0]["label"] == "fix" and out[0]["poly"] == [[1, 0.6], [0, 0.4]]


def test_col_check_custom_screen(tmp_path):
    from guji_manager.review_pages import col_check as cc
    img = tmp_path / "c.png"; img.write_bytes(PNG)
    items = [dict(id=i, vol="053", page=p, col=c, img=str(img), cells=[], screen=s)
             for i, p, c, s in [("x", 9, 2, "s0"), ("y", 3, 1, "s0"), ("z", 3, 5, "s1")]]
    out = cc.normalize(items)
    assert [r["id"] for r in out] == ["x", "y", "z"]          # 给了 screen 保持输入顺序
    assert [r["screen"] for r in out] == [0, 0, 1] and all(r["mixed"] for r in out)
    plain = cc.normalize([{k: v for k, v in r.items() if k != "screen"} for r in items])
    assert [r["id"] for r in plain] == ["y", "z", "x"] and [r["screen"] for r in plain] == [0, 0, 1]


def test_expand_fills_lost_tail_and_tail_gaps():
    """s_ 文档 page_items 补齐没写成的逐项文档；逐项文档更新的不被旧快照盖；旧 s_ 文档（只有 ids）列为疑似丢尾。"""
    from guji_manager.review_pages import col_check, results
    base = dict(page_type="col_check", tpl_version="1.3.0", book="b")
    s_new = dict(base, kind="secs", page=0, secs=5, ids=["a", "b", "c"], page_ok=["b", "c"],
                 page_items=[dict(base, id="a", how="click", t=5, label="bad", bad=["k1"]),
                             dict(base, id="b", how="page_ok", t=6, label="ok"),
                             dict(base, id="c", how="page_ok", t=6, label="ok")])
    a_later = dict(base, id="a", how="click", t=9, label="unsure")
    labs = col_check.labels_from_docs([s_new, a_later])
    assert set(labs) == {"a", "b", "c"} and labs["a"]["label"] == "unsure" and labs["b"]["how"] == "page_ok"
    s_old = dict(base, kind="secs", page=1, secs=5, ids=["d", "e"])
    gaps = results.tail_gaps([s_new, s_old, dict(base, id="d", how="click", t=1, label="ok")])
    assert gaps == [dict(book="b", page_type="col_check", page=1, n_ids=2, missing=["e"])]
    assert results.unconfirmed(["a", "b", "c", "e"], [s_new]) == ["e"]


def test_char_card_writes_u(tmp_path, monkeypatch):
    """char_card 1.6.8（CV3 12-04）：格带 u 时卡记 u_of，点选文档／页文档随格写 u，收单结果带 u；
    没带 u 的按身份账补，册有账查不到 u 缺省拒出页，--allow-missing-u 照出。"""
    import json
    import pytest
    from guji_manager import u_stamp
    from guji_manager.uid.ledger import UidMissing
    from guji_manager.review_pages import build as B, cards as C

    led = {"vol01:1:1:1": 11, "vol01:1:1:2": 12, "vol01:1:1:3": 13}

    def fake_ref():
        def ref(cid):
            if cid.startswith("vol09:"):
                return cid                      # 册没账：恒等
            if cid not in led:
                raise UidMissing(cid)
            return led[cid]
        return ref
    monkeypatch.setattr(u_stamp, "_cell_ref", fake_ref)
    rows = [dict(id=f"vol01:1:1:{i}", pre="之", pre_conf="high") for i in (1, 2, 3)] + \
        [dict(id="vol09:1:1:1", pre="之", pre_conf="high"), dict(id="x7", pre="之", u=99)]
    items, n, miss = B.stamp_u(rows)
    assert n == 4 and miss == [] and [r.get("u") for r in items] == [11, 12, 13, None, 99]
    with pytest.raises(ValueError, match="allow-missing-u"):
        B.stamp_u(rows + [dict(id="vol01:5:1:1", pre="之")])
    _, n2, miss2 = B.stamp_u(rows + [dict(id="vol01:5:1:1", pre="之")], allow_missing=True)
    assert n2 == 4 and miss2 == ["vol01:5:1:1"]

    card, = C.build_cards(items, k=2)
    assert card["u_of"] == {"vol01:1:1:1": 11, "vol01:1:1:2": 12, "vol01:1:1:3": 13, "x7": 99}
    res = C.expand_card_result(card, {"pick": "之", "bad": []})
    assert {r["id"]: r.get("u") for r in res} == {"vol01:1:1:1": 11, "vol01:1:1:2": 12, "vol01:1:1:3": 13,
                                                   "vol09:1:1:1": None, "x7": 99}

    out = tmp_path / "cc.html"
    st = B.build("char_card", rows, "vol01", str(out), fonts=[])
    assert st["with_u"] == 4 and "missing_u" not in st
    h = out.read_text(encoding="utf-8")
    assert '"u_of"' in h and "uOf(c,s)!=null?{u:uOf(c,s)}:{}" in h and "{u_of:c.u_of}" in h
    cs = json.loads(out.with_suffix(".cards.json").read_text(encoding="utf-8"))
    assert cs[0]["u_of"]["vol01:1:1:1"] == 11


def test_nofont_png_fallback(tmp_path, monkeypatch):
    """用户 12-17：NOF 字有 Jigmo 就渲成小 PNG 内嵌（页上显图＋U+ 小字），没有字体的字仍显码位。"""
    import pytest
    pytest.importorskip("PIL")
    from guji_manager.review_pages import build as b
    fs = b._bundled_fonts()
    if not fs:
        pytest.skip("no bundled font")
    j3 = "\U00031350"          # 扩展 G，自带 Jigmo3 有
    r = b.nofont_pngs([j3, "\U0010FFFD"], fs)
    if j3 not in r:      # 本机取到的 cv 字体里没有 Jigmo3（扩展 G）：环境缺字体，不是代码问题（GM3 12-22 报红）
        pytest.skip("本机自带字体没有 Jigmo3（扩展 G），没法渲 NOF 小 PNG")
    assert list(r) == [j3] and r[j3].startswith("data:image/png;base64,")
    monkeypatch.setattr(b, "font_subset_css", lambda data, fonts: ("", [j3]))
    out = tmp_path / "g.html"
    b.build("char_grid", [{"id": "001:1:1:1", "pre": j3, "cov": .9, "img": None, "n": 1}], "b", out, fonts=fs)
    html = out.read_text(encoding="utf-8")
    assert '"nofont_png"' in html and "nofimg" in html and "SimSun-ExtB" in html


def test_char_card_next_ok_flag(tmp_path):
    """1.6.10：--next-ok 只在难认字页（rest_ok=False）生效；点下一页时没点过的格记对。"""
    from guji_manager.review_pages.build import build
    items = [dict(id="a#1", pre="卿", cands=[["卿", "v2"]], ctx="左【〓】右")]
    st = build("char_card", items, "b", tmp_path / "p.html", rest_ok=False, next_ok=True, fonts=[])
    html = (tmp_path / "p.html").read_text(encoding="utf-8")
    assert '"next_ok": true' in html or '"next_ok":true' in html
    assert "markRestOk" in html
    st2 = build("char_card", items, "b", tmp_path / "q.html", rest_ok=True, next_ok=True, fonts=[])
    h2 = (tmp_path / "q.html").read_text(encoding="utf-8")
    assert '"next_ok": false' in h2 or '"next_ok":false' in h2


def _line_item(img, **kw):
    cells = [dict(key=f"w:1:2:{i}", box=[0, 10 * i, 10, 10 * i + 10], ref=ch, old=old, u=None, u_why="未建账",
                  bbox_page=[1, 2, 3, 4]) for i, (ch, old) in enumerate(zip("烏程嚴", "鳥程嚴"), 1)]
    return dict(id="w:1:2:1", ws="w", vol="1", page=2, col=1, img=str(img), phrase="烏程嚴", page_rev=7, src_sha256="ab" * 32, cells=cells, **kw)


def test_line_check_normalize_changed_first_and_required(tmp_path):
    from guji_manager.review_pages import line_check as lc
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    plain = _line_item(img); plain["id"] = "w:1:3:1"
    for c in plain["cells"]:
        c["old"] = c["ref"]
    rows = lc.normalize([plain, _line_item(img)])
    assert [r["id"] for r in rows] == ["w:1:2:1", "w:1:3:1"] and [r["n_changed"] for r in rows] == [1, 0]
    assert [c["changed"] for c in rows[0]["cells"]] == [True, False, False]
    assert rows[0]["cells"][0]["u_why"] == "未建账" and rows[0]["cells"][0]["u"] is None and rows[0]["cells"][0]["bbox_page"] == [1.0, 2.0, 3.0, 4.0]
    bad = _line_item(img); bad["cells"][0].pop("bbox_page"); bad["cells"][1].pop("u_why"); bad.pop("page_rev")
    with pytest.raises(SystemExit) as e:
        lc.normalize([bad])
    msg = str(e.value)
    assert "page_rev" in msg and "bbox_page" in msg and "u_why" in msg


def test_line_check_labels(tmp_path):
    from guji_manager.review_pages import line_check as lc
    docs = [dict(page_type="line_check", cell="a", label="wrong", ch="", how="click", t=1),        # 不对没填字：不算确认
            dict(page_type="line_check", cell="b", label="wrong", ch="均", how="click", t=1, ref="昀"),
            dict(page_type="line_check", cell="c", label="ok", how="click", t=1, via="line_ok"),
            dict(page_type="line_check", cell="c", label="unclear", how="click", t=2),
            dict(page_type="line_check", cell="d", label="ok", how="page_ok", t=1)]            # 本页型不认 page_ok
    out = lc.label_rows(lc.labels_from_docs(docs))
    assert [(r["cell"], r["label"], r["ch"]) for r in out] == [("b", "wrong", "均"), ("c", "unclear", None)]
