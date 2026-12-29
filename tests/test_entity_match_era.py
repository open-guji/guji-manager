"""专名匹配的时代窗、邦名与汉郡国挂法（来信 #111：通用匹配器与汉书旧册挂法不一致）。"""
import sys
from pathlib import Path

import pytest

pytest.importorskip("opencc")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "dianjiao" / "entity_match"))
import match as M  # noqa: E402


def _idx(*recs):
    idx = M.Idx(list)
    for rid, sub, dyn, primary, level, *alts in recs:
        for n in (primary, *alts):
            idx[M.K(n)].append((rid, sub, dyn, primary, level))
    idx.ctxnames = {}
    return idx


def _m(idx, name, tag, era="han", annot=None):
    return M.match({"text": name, "tag": tag}, idx, {}, annot or {}, M.era_of(era))


def _hit(r):
    return r["cands"][0] if r["status"] == "matched" else None


def test_person_outside_the_book_era_is_not_mounted():
    idx = _idx(("x", "people", "南朝齊", "蕭道成", "", "高帝"))
    assert _m(idx, "高帝", "人") == {"status": "ambiguous", "by": "out_of_era", "cands": ["x"], "n": 1}
    assert _hit(_m(idx, "高帝", "人", era=None)) == "x"          # 不给时代窗＝原行为


def test_era_picks_the_inside_one_and_keeps_listed_annotators():
    idx = _idx(("a", "people", "清", "徐述夔", "", "孝文"), ("b", "people", "西漢", "劉恆", "", "孝文"),
               ("s", "people", "唐", "顏師古", "", "師古"), ("junk", "people", "", "師古", ""))
    assert _hit(_m(idx, "孝文", "人")) == "b"
    assert _hit(_m(idx, "師古", "人", annot={"師古": ["唐"]})) == "s"


def test_single_char_name_stays_weak_after_era_pick():
    idx = _idx(("a", "people", "西漢", "信", ""), ("b", "people", "唐", "武士彟", "", "信"))
    assert _m(idx, "信", "人").get("weak")


def test_state_name_prefers_dynasty_over_same_named_place():
    idx = _idx(("d", "dynasty", "", "秦", ""), ("p", "place", "", "秦", "concept"))
    assert _hit(_m(idx, "秦", "邦", era=None)) == "d"


def test_han_commandery_beats_county_but_only_for_listed_names():
    idx = _idx(("county", "place", "", "河東", "concept"), ("jun", "place", "", "河東郡", "concept"),
               ("jun2", "place", "", "河東郡", "concrete"), ("xy", "place", "", "滎陽縣", "", "滎陽"),
               ("later", "place", "", "滎陽郡", "concept"))
    assert _hit(_m(idx, "河東", "地")) == "jun"
    assert _hit(_m(idx, "滎陽", "地")) == "xy"


def test_place_plus_hou_is_tagged_office_but_posthumous_names_stay_people():
    idx = _idx(("p", "place", "西漢", "平阿縣", ""), ("w", "dynasty", "战国", "魏", ""),
               ("who", "people", "战国", "魏斯", "", "魏文侯"))
    e = {"text": "平阿侯", "tag": "人"}
    r = M.match(e, idx, {}, {}, M.era_of("han"))
    assert e["tag"] == "官" and r["retag"] == "人→官"
    e = {"text": "魏文侯", "tag": "人"}
    r = M.match(e, idx, {}, {}, None)
    assert e["tag"] == "人" and r["cands"] == ["who"]
    assert not M.is_place_hou("文侯", _idx(("c", "place", "", "文縣", "")))     # 单个諡字＋侯是谥称
    assert M.is_place_hou("武安侯", _idx(("c", "place", "", "武安縣", "")))
