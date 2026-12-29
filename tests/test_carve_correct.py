"""异义形近字按文意改正、原刻字记校记（用户 12-29 01:58 PST）。"""
from types import SimpleNamespace as NS

from guji_manager import book_policy as BP
from guji_manager.feedback import majority as M
from guji_manager.render.jiaoji import jiaoji_marks, jiaoji_tsv

CARVE = {"官": {"宫"}, "宫": {"官"}, "户": {"戸"}, "戸": {"户"}}
carve_of = lambda v: CARVE
VAR = frozenset({frozenset("户戸")})


def test_carved_from_vision_read():
    assert M.carved_char("1:1:1:1", "1", "官", {"宫"}, {"1:1:1:1": {"宫"}}, carve_of, VAR) == ("宫", "看图读法")


def test_carved_from_machine_partner():
    assert M.carved_char("1:1:1:1", "1", "官", {"宫"}, {}, carve_of, VAR, machine="宫") == ("宫", "机器首选")
    assert M.carved_char("1:1:1:1", "1", "官", {"宫"}, {}, carve_of, VAR, machine="官") is None      # 机器首选就是文意字：没改正


def test_variant_pair_never_corrected():
    assert M.carved_char("1:1:1:1", "1", "户", {"戸"}, {"1:1:1:1": {"戸"}}, carve_of, VAR) is None
    assert M.carved_char("1:1:1:1", "1", "户", {"戸"}, {}, carve_of, VAR, machine="戸") is None


def test_hold_reason_lets_recorded_carved_through_only():
    reads = {"1:1:1:1": {"宫"}}
    assert M.hold_reason("1:1:1:1", "1", "官", {"宫"}, reads, carve_of)               # 没记原刻字：照拦
    assert M.hold_reason("1:1:1:1", "1", "官", {"宫"}, reads, carve_of, carved="宫") is None
    assert M.hold_reason("1:1:1:1", "1", "官", {"宫"}, {"1:1:1:1": {"宫", "宮"}}, carve_of, carved="宫")   # 两种读法：照拦


def test_machine_equals_ref_still_holds():
    why = M.hold_reason("1:1:1:1", "1", "官", {"宫"}, {}, carve_of, machine="宫", ref="宫", carved="宫")
    assert why and "整理本一致" in why


def test_policy_default_on_and_switch(monkeypatch):
    assert BP.DEFAULTS["wenyi.correct_carve"] is True
    e = NS(payload={"shape": "官", "carved": "宫", "book_id": "x"})
    assert M._carved_of(e) == "宫"
    monkeypatch.setitem(BP.DEFAULTS, "wenyi.correct_carve", False)
    assert M._carved_of(e) is None
    assert M._carved_of(NS(payload={"shape": "官", "carved": "官"})) is None


def _ev(key, shape, ts, carved=None, batch="b"):
    p = {"v": "confirm", "shape": shape, "basis": "wenyi_2lu"}
    if carved:
        p.update(carved=carved, carved_src="看图读法")
    return NS(kind="confirm", target=NS(unit="cell", key=key), payload=p, ts=ts, batch=batch, seq=0)


def test_jiaoji_marks_latest_wins():
    log = NS(iter_all=lambda: [_ev("3:1:2:3", "官", 1, "宫"), _ev("3:1:2:4", "日", 1, "曰"), _ev("3:1:2:4", "曰", 2), _ev("4:1:1:1", "官", 1, "宫")])
    m = jiaoji_marks("3", log)
    assert list(m) == ["3:1:2:3"] and m["3:1:2:3"]["carved"] == "宫"
    t = jiaoji_tsv(m)
    assert t.splitlines()[0].startswith("cell\tshape\tcarved") and "3:1:2:3\t官\t宫\t看图读法" in t


def test_write_guard_final_hold_accepts_recorded_carved():
    hold = M.final_hold(carve_of, VAR)
    mk = lambda **kw: NS(target=NS(key="1:1:1:1", book="1"), payload={"shape": "官", "v": "confirm", **kw})
    assert hold(mk(), "官", {"宫"}, "宫", None)                                   # 没记原刻字：刻形字对照拦
    assert hold(mk(carved="宫", carved_src="机器首选"), "官", {"宫"}, "宫", None) is None
    assert hold(mk(carved="宫"), "官", {"宫"}, "宫", "宫")                          # 整理本也是宫：照拦
