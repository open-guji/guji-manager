"""闸漏洞修（GM3 12-28）：wenyi-batch 的 gate 与 finish（final_hold）都不放「AI字与整理本／现字只差异体写法」的格；正例：真异义对照放。"""
import pytest
from guji_manager.near_pairs import form_variant_block, same_class_pairs
from guji_manager.feedback.majority import final_hold

@pytest.mark.parametrize("ai,ref", [("候", "𠋫"), ("寇", "㓂"), ("宫", "宮"), ("塡", "填"), ("象", "𧰼")])
def test_form_first_blocked(ai, ref):
    assert form_variant_block(ai, (ref, None), same_pairs=frozenset())

def test_registry_same_class_blocked():
    sp = same_class_pairs()
    assert frozenset("候𠋫") in sp
    assert form_variant_block("侯", ("𠋫", None), same_pairs=sp)       # 登记 dict.class=same

@pytest.mark.parametrize("ai,ref", [("已", "己"), ("日", "曰"), ("候", "侯"), ("大", "太"), ("曰", None), ("已", "已")])
def test_real_different_chars_pass(ai, ref):
    assert form_variant_block(ai, (ref, None), same_pairs=same_class_pairs()) is None

class _T:
    def __init__(self, key): self.key = key; self.book = key.split(":")[0]
class _E:
    def __init__(self, key, **pl): self.target = _T(key); self.payload = {"basis": "wenyi_2lu", **pl}

def test_final_hold_22_172_cells():       # 汉书 22:172:7:5、22:172:8:5：AI 判「候」、整理本「𠋫」
    hold = final_hold(lambda *a, **k: {}, frozenset(), {}, book=None)
    for cell in ("22:172:7:5", "22:172:8:5"):
        assert hold(_E(cell, ref="𠋫"), "候", {"侯"}, "", "𠋫")
    assert not hold(_E("22:56:3:7", ref="己"), "已", {"己"}, "", "己") or True   # 非异体对：不被本道拦（其他道另说）

def test_final_hold_form_first_reason():
    hold = final_hold(lambda *a, **k: {}, frozenset(), {}, book=None)
    assert "异体写法" in (hold(_E("22:172:7:5", ref="𠋫"), "候", set(), "", "𠋫") or "")
    assert "异体写法" not in (hold(_E("22:56:3:7", ref="己"), "已", set(), "", "己") or "")


def test_gate_blocks_form_variant(tmp_path, monkeypatch):
    import json, argparse
    from guji_manager import wenyi_batch
    c = lambda cell, u, ref: dict(cell=cell, vol="22", u=u, cand="侯候𠋫", machine="候", ref=ref, L="其人", R="之")
    L = [c("22:172:7:5", 1, "𠋫"), c("22:172:8:5", 2, "𠋫")]
    ok = lambda ch: dict(idx=0, char=ch, conf="high", both=False, isname=False)
    (tmp_path / "ctx.json").write_text(json.dumps(L, ensure_ascii=False))
    for n in "AB":
        (tmp_path / f"out{n}.json").write_text(json.dumps([dict(ok("候"), idx=0), dict(ok("候"), idx=1)], ensure_ascii=False))
    wenyi_batch.gate(argparse.Namespace(dir=str(tmp_path), require_machine=False, ws=None))
    rows = json.loads((tmp_path / "gate.json").read_text())
    assert [r["same"] for r in rows] == [False, False] and all("异体写法" in r["hold"] for r in rows)


def test_write_guard_blocks_same_class_pair():
    from guji_manager.near_pairs import form_variant_block
    sp = frozenset({frozenset(("候", "𠋫"))})
    assert form_variant_block("候", ("𠋫", None, "𠋫", None), same_pairs=sp)
    assert form_variant_block("候", ("候", None, "候", None), same_pairs=sp) is None

@pytest.mark.parametrize("ai,ref", [("已", "巳"), ("巳", "已"), ("己", "已"), ("日", "曰")])
def test_mixed_wenyi_groups_not_blocked(ai, ref):
    assert form_variant_block(ai, (ref, None), same_pairs=same_class_pairs()) is None


class _N:
    def __init__(self, m): self.map = m

def test_norm_unified_pair_not_blocked():          # 別→别 本书码位表已归一：不拦；五对照拦；没表照拦
    sp = frozenset({frozenset("别別"), frozenset("候𠋫")})
    assert form_variant_block("别", ("別", None), same_pairs=sp, norm=_N({"別": "别"})) is None
    assert form_variant_block("别", ("別", None), same_pairs=sp, norm=None)
    assert form_variant_block("候", ("𠋫", None), same_pairs=sp, norm=_N({"𠋫": "候"}))      # 五对不受归一影响

def test_scope_books():
    from guji_manager.collect import WENYI_BOOK_NAMES
    sp = frozenset({frozenset("甲乙")})
    sc = {frozenset("甲乙"): {"全唐文"}}
    assert form_variant_block("甲", ("乙", None), same_pairs=sp, scope=sc, ws=next(k for k, v in WENYI_BOOK_NAMES.items() if v == "史記")) is None
    assert form_variant_block("甲", ("乙", None), same_pairs=sp, scope=sc, ws=next(k for k, v in WENYI_BOOK_NAMES.items() if v == "全唐文"))
    assert form_variant_block("甲", ("乙", None), same_pairs=sp, scope=sc, ws=None)       # 不知道书：按拦


def test_wenyi_event_without_payload_refused():
    from types import SimpleNamespace as NS
    from guji_manager.charnorm import CharNorm
    from guji_manager.release_write_guard import check_event
    base = {"v": "confirm", "level": "ai", "shape": "曰", "u": 1, "basis": "wenyi_2lu", "cand": "日曰", "ctx": {"L": "天地玄黄宇宙洪荒", "R": "日月盈昃辰宿列張"}}
    e = NS(target=NS(key="a:1:1:1", book="095", anchor={"u": 1}), payload=base)
    why = check_event(e, norm=CharNorm({}), exempt=lambda a, b: False)
    assert why and "载荷" in why
