# -*- coding: utf-8 -*-
"""pages.json（guji-pages/0.1）→ book-text 新形态 char.json ＋ cord.json ＋ norm.json。F4，overview#419。

全部自造数据：
- CV 来路：沿用 `test_guji_format` 那两页（抬头、行首留白、双行夹注、单行小注里的阙文、未收字、规范层、
  列中排除格、印章），走 `to_guji_format` 出 pages.json 再转；
- 手造一份 pages.json，把 CV 页里不常有的几样凑齐：版心列、空列、单边夹注、原刻残带人给的最像字（`□{guess=X}`，
  导出成阙文带推测字 `guess_c`，char v0.2，GUJI-717）、切坏格（`defect`）、一格两字、版框为空、印章压字、`lacuna_extra`。

钉住：两份都过 guji-format schema；cord 不带字、格位都在 char 里、页列号一致；**char 生成的分行稿与同一份导出的
lines.md 逐字相同**（cv、lines 两种格位口径都是）；lines 口径的 key 与 book-text `lines_slots` 同法数出来。
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from test_guji_format import _second_page, page  # noqa: F401 — page 是 fixture
from test_guji_page_format import BOOK, META, PAGE, _book_ws, _write

from guji_manager.formats import guji_char_cord as cc
from guji_manager.formats import guji_format as gf



def _cells(char):
    return [c for p in char["pages"] for col in p["columns"] for c in col["cells"]]


@pytest.fixture
def legacy(page):  # noqa: F811
    q = _second_page(page)
    for m in q["marks"]:                     # _second_page 只换了字框 id，印章压字的引用跟着换
        m["occludes"] = ["g2" + x[2:] for x in m.get("occludes", [])]
    return gf.to_guji_format([page, q], chapter="002")


@pytest.mark.parametrize("keys", cc.KEYS)
def test_cv_pages_json_roundtrip(legacy, keys):
    files, rep = cc.from_pages_json(legacy["002.pages.json"], zi=legacy["002.zi.json"],
                                    norm=legacy["002.norm.json"], keys=keys)
    assert set(files) == {"002.char.json", "002.cord.json", "002.norm.json"}
    char, cord, norm = files["002.char.json"], files["002.cord.json"], files["002.norm.json"]
    assert cc.validate(char, "char") == [] and cc.validate(cord, "cord") == []
    assert cc.check(char, cord, norm) == []
    assert cc.char_to_lines_md(char) == legacy["002.lines.md"]            # 往返不丢字
    assert char["$schema"] == cc.CHAR_SCHEMA_URL                          # 没有 guess_c：照旧 v0.1，逐字节不变
    assert char["book_id"] == "testbook01" and char["volume"] == 2 and char["version"] == "0.1.0"
    assert [p["page"] for p in char["pages"]] == [p["page"] for p in cord["pages"]] == [PAGE, PAGE + 1]
    # cord 不带字；每格一个框
    assert all(set(c) <= {"a", "box", "id"} for p in cord["pages"] for c in p["cells"])
    assert rep["cells"] == rep["boxed"] == len(_cells(char))
    # 第二页：单行小注里的阙文（md 里写「□」）、未收字、规范层
    p2 = [c for c in _cells(char) if c["a"].startswith(f"{PAGE + 1}:")]
    lac = [c for c in p2 if c.get("lacuna")]
    assert len(lac) == 2 and all(c["c"] == "□" for c in lac)
    assert any(c.get("lane") == "solo" for c in lac)
    zi = [c for c in p2 if "zi" in c]
    assert zi == [{**zi[0], "c": "按", "zi": "⿰扌安"}]
    assert norm["schema"] == cc.NORM_SCHEMA and [(n["t"], n["by"], n["why"]) for n in norm["items"]] == [("謹", "manual", "异体")]
    assert "o" not in norm["items"][0]
    marks = [m for p in cord["pages"] for m in p.get("marks", [])]
    assert {m["kind"] for m in marks} >= {"seal", "excluded"}
    assert all(isinstance(m.get("col", 0), int) and "by" not in m and "cv_id" not in m for m in marks)


def test_cv_keys_are_cv_anchors(legacy):
    files, _ = cc.from_pages_json(legacy["002.pages.json"], keys="cv")
    anchors = [c["a"] for p in legacy["002.pages.json"]["pages"] for c in p["cells"]]
    assert [c["a"] for c in _cells(files["002.char.json"])] == anchors


def test_lines_keys_match_lines_slots(legacy):
    files, rep = cc.from_pages_json(legacy["002.pages.json"], zi=legacy["002.zi.json"], keys="lines")
    char = files["002.char.json"]
    assert [c["a"] for c in _cells(char)] == cc.lines_slots(legacy["002.lines.md"])
    # 列 1 行首的留白格在 lines 口径不占号：CV slot 2 起的「臣」在 lines 口径是 .（1 格）之后的第 2 格——两边一样；
    # 列中排除格之后 CV 的 slot 跳号，lines 口径不跳 → 至少有一格的 key 不同
    assert rep["rekeyed"] > 0


# ───────────────────────── 手造 pages.json ─────────────────────────

def _pj(multi=True):
    """两页。p7：列 1 版心（无字）、列 2 抬头一级 + 双行夹注 + 单边夹注（只有左）+ 残字、列 3 空、列 4 一格两字 +
    切坏格 + 单行小注；p8：只有版框为空的 region，没有列。"""
    def cell(cid, a, o, c, **kw):
        return {"id": cid, "a": a, "o": o, "c": c, "box": [10, 10 * (o if isinstance(o, int) else o[0]), 9, 9], **kw}
    cells = [
        cell("g1", "7:2:-1", 0, "皇"),
        cell("g2", "7:2:1", 1, "易"),
        cell("g3", "7:2:2a", 2, "兩", lane="jz_r"), cell("g4", "7:2:3a", 3, "江", lane="jz_r"),
        cell("g5", "7:2:2b", 4, "採", lane="jz_l"),
        cell("g6", "7:2:4", 5, "□", guess="春"),
        cell("g7", "7:2:5b", 6, "注", lane="jz_l"),
        cell("g8", "7:2:7", 7, "□", lacuna="unreadable"),
        cell("g9", "7:4:3", [8, 10], "卅一") if multi else cell("g9", "7:4:3", 8, "卅"),
        cell("g10", "7:4:4", 10, "殘", lacuna="defect"),
        cell("g11", "7:4:5", 11, "小", lane="solo"), cell("g12", "7:4:6", 12, "□", lane="solo"),
    ]
    cells[-1]["box"] = None                                        # 还没切到框
    cols = [
        {"id": "c1", "n": 1, "kind": "banxin", "box": [900, 0, 50, 900], "raised": 0, "lead_blank": 0, "runs": []},
        {"id": "c2", "n": 2, "kind": "body", "box": [800, 0, 90, 900], "raised": 1, "lead_blank": 0,
         "runs": [{"lane": "main", "o": [0, 2]}, {"lane": "jz_r", "o": [2, 4]}, {"lane": "jz_l", "o": [4, 5]},
                  {"lane": "main", "o": [5, 6]}, {"lane": "jz_l", "o": [6, 7]}, {"lane": "main", "o": [7, 8]}]},
        {"id": "c3", "n": 3, "kind": "body", "box": [700, 0, 90, 900], "raised": 0, "lead_blank": 0, "runs": []},
        {"id": "c4", "n": 4, "kind": "body", "box": [600, 0, 90, 900], "raised": 0, "lead_blank": 2,
         "runs": [{"lane": "main", "o": [8, 11]}, {"lane": "solo", "o": [11, 13]}]},
    ]
    if not multi:                                                  # 一格一字：后面的偏移都往前挪一位
        for c in cells[9:]:
            c["o"] -= 1
        cols[3]["runs"] = [{"lane": "main", "o": [8, 10]}, {"lane": "solo", "o": [10, 12]}]
    n = 13 if multi else 12
    page7 = {"page_id": "bk/3/7", "page": {"index": 7, "label": "五"}, "image": {"width": 1000, "height": 1000},
             "canvas": {"id": "https://x/iiif/bk/canvas/03/0007", "seq": "0007", "width": 1000, "height": 1000},
             "producers": {"cv": {"tool": "open-guji-cv", "rev": "abc"}},
             "marks": [{"id": "m1", "kind": "blank", "col": "c4", "slot": 1, "box": [600, 0, 90, 90], "by": "cv"},
                       {"id": "m2", "kind": "seal", "box": [500, 0, 300, 300], "by": "manual",
                        "occludes": ["vol03:7:2:1"]},
                       {"id": "m3", "kind": "weird", "box": [0, 0, 1, 1]}],
             "o": [0, n], "lacuna_extra": [n - 1],
             "regions": [{"id": "r1", "kind": "body", "box": [600, 0, 400, 900], "rules": [], "columns": ["c1", "c2", "c3", "c4"]}],
             "columns": cols, "cells": cells}
    page8 = {"page_id": "bk/3/8", "page": {"index": 8}, "canvas": {"id": "https://x/iiif/bk/canvas/03/0008"},
             "marks": [], "o": [n, n], "regions": [{"id": "r1", "kind": "body", "box": None, "columns": []}],
             "columns": [], "cells": []}
    return {"schema": gf.PAGES_SCHEMA, "book": {"id": "bk"}, "volume": {"index": 3, "cv_book": "vol03"},
            "chapter": "003", "n_chars": n, "pages": [page7, page8]}


LINES_MD = ("<!-- p7 -->\n"
            "^皇易<兩江|採>□{guess=春}<注>[[]]\n"
            "..卅一殘:jz[小□]{type=单行}\n"
            "<!-- p8 -->\n")


@pytest.mark.parametrize("keys", cc.KEYS)
def test_handmade_pages_json(keys):
    multi = keys == "cv"                     # lines 口径数不了一格多字（见 test_lines_keys_refuse_multi_char）
    files, rep = cc.from_pages_json(_pj(multi), version="1.0.0", keys=keys)
    char, cord = files["003.char.json"], files["003.cord.json"]
    assert cc.validate(char, "char") == [] and cc.validate(cord, "cord") == []
    assert cc.check(char, cord) == []
    md = LINES_MD if multi else LINES_MD.replace("卅一", "卅")
    assert cc.char_to_lines_md(char, guess_c_as_qz=True) == md                          # 与 9.1 的 lines.md 逐字相同
    # spec 03：照阙文写；只有左行的夹注写 <|字>（CV0 12-22，往返才认得出是左行；核 9.1 往返模式仍写 <字>，与 cv 逐字相同）
    assert cc.char_to_lines_md(char) == md.replace("□{guess=春}", "[[]]").replace("<注>", "<|注>")
    p7 = char["pages"][0]
    assert p7["label"] == "五" and char["pages"][1] == {"page": 8, "columns": []}
    by = {c["c"]: c for c in _cells(char)}
    assert "lacuna" not in by["殘"]                                       # defect 不是阙文
    # 原刻残＋人给的最像字（confirm v=damaged guess=春）→ 阙文带推测字：c 仍是 □，推测字在 guess_c；不再出残字 guess
    g = [c for c in _cells(char) if "guess_c" in c]
    assert [(c["c"], c.get("lacuna"), c["guess_c"]) for c in g] == [("□", True, "春")]
    assert "春" not in by and not any("guess" in c for c in _cells(char))
    assert char["$schema"] == cc.CHAR_SCHEMA_URL_V02
    assert ("卅一" if multi else "卅") in by
    assert [c.get("lacuna") for c in _cells(char)].count(True) == 3       # unreadable + lacuna_extra + 带推测字
    assert by["小"]["lane"] == "solo"
    assert rep["dropped"] == {"regions": 1, "columns": 0, "cells": 1, "marks": 1}
    assert len(cord["pages"][0]["cells"]) == 11 and "regions" not in cord["pages"][1]
    if keys == "cv":
        assert [c["col"] for c in p7["columns"]] == [1, 2, 3, 4]
        assert [c.get("kind") for c in p7["columns"]] == ["blank", None, "blank", None]  # 版心列没字也记 blank
        assert p7["columns"][1]["raised"] == 1 and p7["columns"][3]["lead_blank"] == 2
        assert by["注"]["a"] == "7:2:5b" and "lane" not in by["注"]
        seal = next(m for m in cord["pages"][0]["marks"] if m["kind"] == "seal")
        assert seal["occludes"] == ["7:2:1"]
        blank = next(m for m in cord["pages"][0]["marks"] if m["kind"] == "blank")
        assert (blank["col"], blank["slot"]) == (4, 1)
    else:
        assert [c["col"] for c in p7["columns"]] == [1, 2]                   # 空列、无字版心不编号
        assert [c["a"] for c in _cells(char)] == ["7:1:-1", "7:1:1", "7:1:2a", "7:1:3a", "7:1:2b", "7:1:4",
                                                  "7:1:5b", "7:1:6", "7:2:3", "7:2:4", "7:2:5", "7:2:6"]
        assert by["注"]["a"] == "7:1:5b" and "lane" not in by["注"]       # 左行单边夹注写 <|注>，后缀就是 b，不用 lane 补（CV0 12-22；以前后缀记 a，左右靠 lane）
        assert [c["col"] for c in cord["pages"][0]["columns"]] == [1, 2]
        blank = next(m for m in cord["pages"][0]["marks"] if m["kind"] == "blank")
        assert blank["col"] == 2 and "slot" not in blank
        seal = next(m for m in cord["pages"][0]["marks"] if m["kind"] == "seal")
        assert seal["occludes"] == ["7:1:1"]


def test_guess_c_needs_char_v02():
    """有 guess_c 的 char 只过 v0.2：按 `$schema` 取 schema，硬写成 v0.1 就被拦（格对象不许多键）。"""
    files, _ = cc.from_pages_json(_pj(), version="1.0.0")
    char = files["003.char.json"]
    assert cc.validate(char, "char") == []
    errs = cc.validate({**char, "$schema": cc.CHAR_SCHEMA_URL}, "char")
    assert errs and all("guess_c" in e for e in errs)
    bad = copy.deepcopy(char)                                             # guess_c 只许在阙文格上
    cell = next(c for c in _cells(bad) if "guess_c" in c)
    del cell["lacuna"]
    assert cc.validate(bad, "char")


def test_report_roundtrip_with_guess_c():
    """导出器的往返核对：9.1 的 lines.md 写 □{guess=X}，char 里是 guess_c——要认作一致。"""
    from guji_manager.output.char_cord_report import report
    files, _ = cc.from_pages_json(_pj(), version="1.0.0")
    assert report(files, LINES_MD) == 0
    assert report(files, LINES_MD.replace("□{guess=春}", "□{guess=夏}")) == 1


def test_half_jz_lacuna_is_refused():
    """单边夹注整段阙文（全唐文 030 p92 列 2：整格空白被切成只有 2a）→ 导出器报出来（只提示）；有字的单边夹注（手造页的「注」
    只有左、book-text 里常见的奇数字小注末行只有右）、成对的夹注里有阙文，都不拦。"""
    from guji_manager.output.char_cord_report import report
    files, _ = cc.from_pages_json(_pj(), version="1.0.0")
    assert cc.half_jz_lacuna(files["003.char.json"]) == []
    assert report(files, LINES_MD) == 0

    def col(*cells):
        return {"pages": [{"page": 92, "columns": [{"col": 2, "cells": list(cells)}]}]}
    lac = {"c": "□", "lacuna": True}
    assert cc.half_jz_lacuna(col({"a": "92:2:1", "c": "甲"}, {"a": "92:2:2a", **lac}, {"a": "92:2:4", "c": "乙"})) == [
        "p92 列 2 92:2:2a：只有右（sub=a）半边、整段阙文"]
    assert cc.half_jz_lacuna(col({"a": "92:2:2b", **lac}))[0].endswith("只有左（sub=b）半边、整段阙文")
    assert cc.half_jz_lacuna(col({"a": "92:2:2a", "c": "二"})) == []                       # 有字的单边：正当版式
    assert cc.half_jz_lacuna(col({"a": "92:2:2a", **lac}, {"a": "92:2:3a", "c": "二"})) == []   # 段里有字
    assert cc.half_jz_lacuna(col({"a": "92:2:2a", **lac}, {"a": "92:2:2b", **lac})) == []       # 成对
    bad = copy.deepcopy(files)
    c = next(c for c in _cells(bad["003.char.json"]) if c["c"] == "注")
    c.update(c="□", lacuna=True)
    assert cc.half_jz_lacuna_runs(bad["003.char.json"])[0][1] == [c["a"]]
    assert report(bad) == 0          # 只提示、不算不过（GM4 12-03：039:66:6:1a 是半格有字没认出）；land 时要求在待审条目里


def test_lines_keys_refuse_multi_char():
    with pytest.raises(ValueError, match="一格多字"):
        cc.from_pages_json(_pj(), keys="lines")


def test_lines_slots_zi_is_one_cell():
    md = "<!-- p3 -->\n^^甲:zi[⿰扌安]<乙[[]]|丙>丁\n.:jz[戊己]{type=单行}\n"
    assert cc.lines_slots(md) == ["3:1:-2", "3:1:-1", "3:1:1a", "3:1:2a", "3:1:1b", "3:1:3", "3:2:2", "3:2:3"]


def test_uncovered_text_is_refused():
    pj = _pj()
    pj["n_chars"] = 14
    with pytest.raises(ValueError, match="有字没框"):
        cc.from_pages_json(pj)


def test_check_catches_mismatch():
    files, _ = cc.from_pages_json(_pj())
    char, cord = files["003.char.json"], files["003.cord.json"]
    bad = copy.deepcopy(cord)
    bad["pages"][0]["cells"][0]["a"] = "7:2:9"
    bad["pages"][0]["columns"].append({"col": 9, "box": [0, 0, 1, 1]})
    errs = cc.check(char, bad)
    assert any("7:2:9" in e for e in errs) and any("列 [9]" in e for e in errs)
    bad = copy.deepcopy(cord)
    bad["pages"].pop()
    assert any("页号两边不同" in e for e in cc.check(char, bad))
    dup = copy.deepcopy(char)
    dup["pages"][0]["columns"][1]["cells"].append(dict(dup["pages"][0]["columns"][1]["cells"][0]))
    assert any("重复" in e for e in cc.check(dup))
    assert any("在 char 里没有" in e for e in cc.check(char, None, {"items": [{"a": "7:9:1", "t": "x"}]}))
    # marks 的 id 重复（册 005 p3 重跑出过）
    dupm = copy.deepcopy(cord)
    dupm["pages"][0]["marks"] = [{"kind": "blank", "id": "mx", "box": [0, 0, 1, 1]},
                                 {"kind": "blank", "id": "mx", "box": [0, 0, 1, 1]}]
    assert any("mark id mx 重复" in e for e in cc.check(char, dupm))
    # cord 里带字被 schema 拒
    withc = copy.deepcopy(cord)
    withc["pages"][0]["cells"][0]["c"] = "皇"
    assert cc.validate(withc, "cord")


def test_dumps_one_cell_per_line(tmp_path):
    files, _ = cc.from_pages_json(_pj())
    paths = cc.write_files(files, tmp_path)
    txt = (tmp_path / "003.char.json").read_text(encoding="utf-8")
    assert any(ln.strip().rstrip(",") == '{"a": "7:2:-1", "c": "皇"}' for ln in txt.splitlines())
    for p in paths:
        assert json.loads(p.read_text(encoding="utf-8")) == files[p.name]


# ───────────────────────── 两个入口 ─────────────────────────

def test_convert_script(tmp_path, legacy):
    from guji_manager.output.char_cord_report import main
    paths = gf.write_files(legacy, tmp_path / "old")
    d = {p.name: p for p in paths}
    args = ["--pages-json", str(d["002.pages.json"]), "--zi", str(d["002.zi.json"]), "--norm", str(d["002.norm.json"]),
            "--lines-md", str(d["002.lines.md"]), "--out", str(tmp_path / "new")]
    assert main(args) == 0
    char = json.loads((tmp_path / "new" / "002.char.json").read_text(encoding="utf-8"))
    assert cc.char_to_lines_md(char) == legacy["002.lines.md"]
    d["002.lines.md"].write_text(legacy["002.lines.md"].replace("臣", "巨", 1), encoding="utf-8")
    assert main(args) == 1                                                 # 往返对不上要报


def test_exporter_char_cord(tmp_path, monkeypatch):
    from guji_manager.output.guji_format_export import main
    gap = {"after_page": PAGE, "what": "卷一叶三", "kind": "原书缺"}
    _book_ws(tmp_path, monkeypatch, gaps=[gap])

    from open_guji_cv.products.store import ProductStore
    st = ProductStore(tmp_path / "products")
    _write(st)
    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"defaults": META}, ensure_ascii=False), encoding="utf-8")
    base = ["--products", str(tmp_path / "products"), "--book", BOOK, "--chapter", "002", "--meta", str(meta),
            "--pages", str(PAGE)]
    assert main(base + ["--out", str(tmp_path / "old")]) == 0
    with pytest.raises(SystemExit):                                          # char-cord 不给版本号就拒（GUJI-679）
        main(base + ["--out", str(tmp_path / "nover"), "--format", "char-cord"])
    assert main(base + ["--out", str(tmp_path / "new"), "--format", "char-cord", "--text-version", "0.1.3"]) == 0
    assert sorted(p.name for p in (tmp_path / "new").iterdir()) == [
        "002.char.json", "002.cord.json", "002.gaps.json", "002.norm.json"]
    gaps = json.loads((tmp_path / "new" / "002.gaps.json").read_text(encoding="utf-8"))  # 册 yaml 的缺页旁挂出来
    assert [(g["after_page"], g["what"]) for g in gaps["gaps"]] == [(PAGE, "卷一叶三")]
    char = json.loads((tmp_path / "new" / "002.char.json").read_text(encoding="utf-8"))
    assert char["version"] == "0.1.3"
    old = sorted(p.name for p in (tmp_path / "old").iterdir())               # 旧形态照出、不受影响
    assert old == [f"002.{k}" for k in ("gaps.json", "lines.md", "norm.json", "pages.json", "proof.json", "zi.json")]
    assert cc.char_to_lines_md(char) == (tmp_path / "old" / "002.lines.md").read_text(encoding="utf-8")


def test_apply_pending_first_choice(legacy):
    """待审格写首选字、去 lacuna，char 里不留 pending_reason，`$schema` 不升 v0.4（sheldon 11-09 定）。"""
    files, _ = cc.from_pages_json(legacy["002.pages.json"], zi=legacy["002.zi.json"], norm=legacy["002.norm.json"])
    char = files["002.char.json"]
    cells = [c for c in _cells(char) if c.get("fig") is None]
    lac, blank, plain, nochoice = cells[0], cells[1], cells[2], cells[3]
    lac.update(c=cc.LACUNA_CHAR, lacuna=True)
    for c in (blank, nochoice):
        c.update(c=cc.LACUNA_CHAR)
        c.pop("lacuna", None)
    blank["pending_reason"] = "old"
    plain.pop("lacuna", None)
    plain["c"] = "甲"
    n = cc.apply_pending(char, {"cells": [
        {"cell": lac["a"], "pending_reason": "group_abstain", "ref": {"c": "曰"}, "lib_top": [{"c": "日", "s": .9}]},
        {"cell": blank["a"], "lib_top": [{"c": "□", "s": .9}, {"c": "乙", "s": .8}]},
        {"cell": plain["a"], "ref": {"c": "丙"}},
        {"cell": nochoice["a"]},
        {"cell": "999:1:1"}]})
    assert (lac["c"], "lacuna" in lac) == ("曰", False)
    assert blank["c"] == "乙" and "pending_reason" not in blank
    assert plain["c"] == "甲"
    assert nochoice["c"] == cc.LACUNA_CHAR
    assert {k: n[k] for k in ("filled", "no_choice", "kept", "lacuna_dropped", "missing", "reason_dropped")} == \
        {"filled": 2, "no_choice": 1, "kept": 1, "lacuna_dropped": 1, "missing": 1, "reason_dropped": 1}
    assert n["by_src"] == {"ref": 1, "lib_top": 1}
    assert char["$schema"] != cc.CHAR_SCHEMA_URL_V04
    assert not any("pending_reason" in c for c in _cells(char))
    assert cc.validate(char, "char") == []


def test_apply_pending_holds_current_text(legacy):
    """待审格现行已有字、导出字不同：文本不动，人裁后再改（sheldon 11-10）；现行是 □ 才写首选字；已人审的格不拦。"""
    files, _ = cc.from_pages_json(legacy["002.pages.json"], zi=legacy["002.zi.json"], norm=legacy["002.norm.json"])
    char = files["002.char.json"]
    cells = [c for c in _cells(char) if c.get("fig") is None]
    a, b, d, e = cells[0], cells[1], cells[2], cells[3]
    for c in (a, b, d, e):
        c.pop("lacuna", None)
        c["c"] = cc.LACUNA_CHAR
    n = cc.apply_pending(char, {"cells": [
        {"cell": a["a"], "ref": {"c": "曰"}},
        {"cell": b["a"], "ref": {"c": "乙"}},
        {"cell": d["a"], "ref": {"c": "丙"}, "review": "human"},
        {"cell": e["a"], "ref": {"c": "丁"}}]},
        current={a["a"]: "日", b["a"]: cc.LACUNA_CHAR, d["a"]: "甲"})
    assert (a["c"], b["c"], d["c"], e["c"]) == ("日", "乙", "丙", "丁")
    assert n["held_current"] == 1 and n["filled"] == 3


def test_first_choice_order():
    assert cc.first_choice({"stale": {"c": "甲"}, "ref": {"c": "乙"}}) == ("甲", "stale")
    assert cc.first_choice({"refc": "日"}) == ("日", "ref")
    assert cc.first_choice({"ref": {"c": "兩字"}, "lib_top": [{"c": "丙"}]}) == ("丙", "lib_top")
    assert cc.first_choice({"alt": [{"c": "丁"}]}) == ("丁", "alt")
    assert cc.first_choice({"ctx": {"c": "戊"}}) == ("戊", "ctx")
    assert cc.first_choice({}) == (None, "none")


# ── 字格永久编号 u（char v0.6、norm v0.3；T2 2026-11-24）──

def test_uids_write_u_and_v06():
    """给了身份账的 u：每格写 u（紧跟 a、c）、顶层 u_max／u_retired、$schema v0.6；过 v0.6 schema；分行稿不变。"""
    pj = _pj(True)
    base, _ = cc.from_pages_json(pj, version="1.0.0")
    cv_as = [c["a"] for p in pj["pages"] for c in p["cells"]]
    umap = {a: 10 + i for i, a in enumerate(cv_as)}
    files, rep = cc.from_pages_json(pj, version="1.0.0", uids={"map": umap, "u_max": 99, "u_retired": [{"u": 5, "gone": True}]})
    char = files["003.char.json"]
    assert char["$schema"] == cc.CHAR_SCHEMA_URL_V06 and char["u_max"] == 99 and char["u_retired"] == [{"u": 5, "gone": True}]
    assert cc.validate(char, "char") == []
    cells = _cells(char)
    assert [c["u"] for c in cells] == [umap[a] for a in cv_as]
    assert all(list(c)[:3] == ["a", "c", "u"] for c in cells)
    assert cc.char_to_lines_md(char) == cc.char_to_lines_md(base["003.char.json"])
    import copy
    want = copy.deepcopy(base["003.cord.json"])
    for p in want["pages"]:
        for c in p.get("cells") or []:
            c.pop("id", None)                    # 有身份账时 cord 不存 u、也不再存 CV 格 id（book-text fa159dfb）
    assert files["003.cord.json"] == want
    assert rep.get("u_dropped") == []


def test_uids_retired_into_missing_target_becomes_gone():
    """作废号 into 的目标 u 不在本次 char 里（身份账有、产物没出这格）→ 降成 {u, gone}，记进报告；目标在的照旧（史記 01，11-25）。"""
    pj = _pj(True)
    cv_as = [c["a"] for p in pj["pages"] for c in p["cells"]]
    umap = {a: 10 + i for i, a in enumerate(cv_as)}
    ret = [{"u": 3, "into": 10}, {"u": 4, "into": 999}, {"u": 5, "gone": True}]
    files, rep = cc.from_pages_json(pj, version="1.0.0", uids={"map": umap, "u_max": 999, "u_retired": ret})
    char = files["003.char.json"]
    assert char["u_retired"] == [{"u": 3, "into": 10}, {"u": 4, "gone": True}, {"u": 5, "gone": True}]
    assert rep["u_retired_dangling"] == [{"u": 4, "into": 999}]
    assert ret[1] == {"u": 4, "into": 999}          # 不改入参
    assert cc.validate(char, "char") == []


def test_uids_prev_char_keeps_u_continuity():
    """旧版 char 有、本次没导出、作废表里也没有的 u → 补 {u, gone}；旧版作废的照抄；没导出的页不算（史記 18，11-26）。"""
    pj = _pj(True)
    cv_as = [c["a"] for p in pj["pages"] for c in p["cells"]]
    umap = {a: 10 + i for i, a in enumerate(cv_as)}
    pg = pj["pages"][0]["page"]
    pg = pg["index"] if isinstance(pg, dict) else pg
    prev = {"u_retired": [{"u": 2, "gone": True}, {"u": 4, "into": 10}, {"u": 5, "gone": True}],
            "pages": [{"page": pg, "columns": [{"col": 1, "cells": [{"a": "x", "c": "唐", "u": 7}, {"a": "y", "c": "國", "u": 10}]}]},
                      {"page": 9999, "columns": [{"col": 1, "cells": [{"a": "z", "c": "史", "u": 8}]}]}]}
    files, rep = cc.from_pages_json(pj, version="1.0.0", prev_char=prev,
                                    uids={"map": umap, "u_max": 99, "u_retired": [{"u": 3, "into": 10}, {"u": 5, "gone": True}]})
    char = files["003.char.json"]
    assert char["u_retired"] == [{"u": 2, "gone": True}, {"u": 3, "into": 10}, {"u": 4, "into": 10},
                                 {"u": 5, "gone": True}, {"u": 7, "gone": True}]
    assert rep["u_unexported"] == [7] and rep["u_revived"] == []          # u8 在没导出的页上，不动
    assert cc.validate(char, "char") == []
    _, rep2 = cc.from_pages_json(pj, version="1.0.0", prev_char={"u_retired": [{"u": 10, "gone": True}], "pages": []},
                                 uids={"map": umap, "u_max": 99, "u_retired": []})
    assert rep2["u_revived"] == [10]
    files3, _ = cc.from_pages_json(pj, version="1.0.0", uids={"map": umap, "u_max": 99, "u_retired": []})
    assert "u_retired" not in files3["003.char.json"]                      # 不给 prev_char、账上无作废：照旧不写


def test_uids_stacked_ledger_but_product_unsplit_gives_clear_error():
    """康熙 03:35:3:14：账里是叠格 .1/.2，产物没拆成叠格——不静默发号、不并号，报错说清（指向圈内读字 ring_read）。"""
    import pytest
    pj = _pj(True)
    cv_as = [c["a"] for p in pj["pages"] for c in p["cells"]]
    umap = {a: 10 + i for i, a in enumerate(cv_as[1:])}
    umap[f"{cv_as[0]}.1"], umap[f"{cv_as[0]}.2"] = 7, 99
    with pytest.raises(ValueError, match="叠格.*没拆.*ring"):
        cc.from_pages_json(pj, version="1.0.0", uids={"map": umap, "u_max": 99, "u_retired": []})


def test_uids_absent_is_byte_identical():
    a, _ = cc.from_pages_json(_pj(True), version="1.0.0")
    b, _ = cc.from_pages_json(_pj(True), version="1.0.0", uids=None)
    assert cc.dumps(a["003.char.json"]) == cc.dumps(b["003.char.json"]) and "u_max" not in a["003.char.json"]
    assert a["003.norm.json"] == b["003.norm.json"]


def test_uids_missing_cell_refuses():
    pj = _pj(True)
    umap = {c["a"]: 1 + i for i, c in enumerate(pj["pages"][0]["cells"][1:])}
    with pytest.raises(ValueError, match="没有 u"):
        cc.from_pages_json(pj, version="1.0.0", uids={"map": umap, "u_max": 50})


def test_uids_norm_v03(legacy):
    pj = legacy["002.pages.json"]
    cv_as = [c["a"] for p in pj["pages"] for c in p["cells"]]
    umap = {a: 1 + i for i, a in enumerate(cv_as)}
    files, _ = cc.from_pages_json(pj, zi=legacy["002.zi.json"], norm=legacy["002.norm.json"], keys="cv",
                                  uids={"map": umap, "u_max": len(cv_as)})
    norm = files["002.norm.json"]
    assert norm["items"], "夹具要有规范层条目"
    assert norm["$schema"] == cc.NORM_SCHEMA_URL_V03 and "schema" not in norm
    by_a = {c["a"]: c["u"] for c in _cells(files["002.char.json"])}
    assert all(n["u"] == by_a[n["a"]] for n in norm["items"])
    assert cc.validate(norm, "norm") == []


def test_first_choice_skips_placeholders():
    assert cc.first_choice({"lib_top": [{"c": "〓"}], "alt": [{"c": "▣"}, {"c": "纏"}]}) == ("纏", "alt")
    assert cc.first_choice({"ref": {"c": "〓"}, "lib_top": [{"c": "▣"}], "ctx": {"c": "却"}}) == ("却", "ctx")
    assert cc.first_choice({"stale": {"c": "〓"}, "refc": "▣", "lib_top": [{"c": "□"}], "alt": [{"c": "〓"}]}) == (None, "none")


def test_nested_note_lines_roundtrip():
    """夹注里再夹双行小注（两字母子列，char v0.7，cv doc/design/夹注嵌套小注坐标.md）：分行稿写嵌套 <…|…<…|…>…>，
    转回格位逐个相同；没有嵌套的列照旧。"""
    from guji_manager.formats import guji_char_cord as gcc
    a = ["17:1:1", "17:1:2a", "17:1:3a", "17:1:4a", "17:1:5a", "17:1:6a", "17:1:2b",
         "17:1:3ba", "17:1:4ba", "17:1:5ba", "17:1:3bb", "17:1:4bb", "17:1:5bb", "17:1:6b", "17:1:7"]
    cs = "正右右右右右沙一作涉又作妙達文"
    char = {"pages": [{"page": 17, "columns": [{"col": 1, "cells": [{"a": k, "c": c} for k, c in zip(a, cs)]},
                                                {"col": 2, "cells": [{"a": "17:2:1", "c": "甲"}, {"a": "17:2:2a", "c": "乙"},
                                                                     {"a": "17:2:2b", "c": "丙"}]}]}]}
    md = gcc.char_to_lines_md(char)
    assert md == "<!-- p17 -->\n正<右右右右右|沙<一作涉|又作妙>達>文\n甲<乙|丙>\n"
    assert gcc.lines_slots(md) == a + ["17:2:1", "17:2:2a", "17:2:2b"]
    assert gcc.char_schema_for(char) == gcc.CHAR_SCHEMA_URL_V07
    assert gcc.parse_key("17:1:6ba") == (17, 1, 6, "ba")


def test_nested_note_two_segments_in_lane():
    """嵌套在外层右行、外层左行之后又一段一层夹注：各段分开写。"""
    from guji_manager.formats import guji_char_cord as gcc
    a = ["3:1:1a", "3:1:2aa", "3:1:3aa", "3:1:2ab", "3:1:4a", "3:1:1b", "3:1:2b", "3:1:5a", "3:1:5b"]
    char = {"pages": [{"page": 3, "columns": [{"col": 1, "cells": [{"a": k, "c": c} for k, c in zip(a, "甲子丑寅乙丙丁戊己")]}]}]}
    md = gcc.char_to_lines_md(char)
    assert md == "<!-- p3 -->\n<甲<子丑|寅>乙|丙丁><戊|己>\n"
    assert gcc.lines_slots(md) == a


def test_nested_note_roundtrip_mode_also_nested():
    """核 9.1 往返（guess_c_as_qz=True）时嵌套小注也写嵌套 <…|…<…|…>…>，与 9.1 lines.md（guji_page.to_guji_markdown
    按 cv_id 子列路径写嵌套，tests/from_cv/test_guji_page_nested_md.py）逐字节相同（脉经 2 册 2:17:1，12-12）。"""
    from guji_manager.formats import guji_char_cord as gcc
    a = ["17:1:1", "17:1:2a", "17:1:3a", "17:1:2b",
         "17:1:3ba", "17:1:4ba", "17:1:3bb", "17:1:4bb", "17:1:5b", "17:1:6"]
    char = {"pages": [{"page": 17, "columns": [{"col": 1, "cells": [{"a": k, "c": c} for k, c in zip(a, "正右右沙一作又作妙文")]}]}]}
    assert gcc.char_to_lines_md(char) == "<!-- p17 -->\n正<右右|沙<一作|又作>妙>文\n"
    assert gcc.char_to_lines_md(char, guess_c_as_qz=True) == "<!-- p17 -->\n正<右右|沙<一作|又作>妙>文\n"


def test_cord_cells_sha_and_alt_u():
    """cells_sha（GM2 12-23）：每页 cord 写 cells_sha；带 @alt 的页，其 cord 格才加 u；不给＝逐字节不变；cord 过 schema。"""
    pj = _pj(True)
    base, _ = cc.from_pages_json(pj, version="1.0.0")
    cv_as = [c["a"] for p in pj["pages"] for c in p["cells"]]
    umap = {a: 10 + i for i, a in enumerate(cv_as)}
    uids = {"map": umap, "u_max": 99, "u_retired": []}
    nosha, _ = cc.from_pages_json(pj, version="1.0.0", uids=uids)
    pages = [p["page"] for p in nosha["003.cord.json"]["pages"]]
    assert all("cells_sha" not in p and all("u" not in c for c in p["cells"]) for p in nosha["003.cord.json"]["pages"])
    shas = {pages[0]: "aa@alt3+bb"}
    if len(pages) > 1:
        shas[pages[1]] = "cc+dd"
    files, _ = cc.from_pages_json(pj, version="1.0.0", uids=uids, cells_sha=shas)
    cord = files["003.cord.json"]
    assert cc.validate(cord, "cord") == []
    p0 = cord["pages"][0]
    assert p0["cells_sha"] == "aa@alt3+bb" and all(isinstance(c.get("u"), int) for c in p0["cells"])
    if len(pages) > 1:
        assert cord["pages"][1]["cells_sha"] == "cc+dd" and all("u" not in c for c in cord["pages"][1]["cells"])
    assert files["003.char.json"] == nosha["003.char.json"]                      # char 不受影响
