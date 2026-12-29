"""未／末、刺／剌 不凭文意放：多数票、写入闸（两路、单格、文意＋字形）同一条规则；字组模型弃权的未／末照常走文意（形近字线 12-28）。"""
from types import SimpleNamespace as NS

import pytest

from guji_manager import near_pairs as NP
from guji_manager.charnorm import CharNorm
from guji_manager.release_write_guard import check_event

BLOCK = "不判的字对"


def _ev(ai, machine, ref, cand, **kw):
    from guji_manager.wenyi_batch import confirm_payload
    q = {"char": ai, "conf": "high"}
    p = confirm_payload({"L": "前文前文", "R": "后文后文", "a": q, "b": q, "u": 1, "ai": ai, "machine": machine, "ref": ref, "cand": cand, **kw},
                        CharNorm({}), "x", model="claude-sonnet-5-5", route_models=["claude-sonnet-5-5", "claude-opus-5-6"])
    p.update({"ref": ref, **{k: v for k, v in kw.items() if k in ("basis", "level", "wenyi")}})
    return NS(target=NS(key="01:1:1:1", book="01", anchor={"u": 1}), payload=p)


def _check(e):
    return check_event(e, norm=CharNorm({}), exempt=lambda a, b: False) or ""


@pytest.mark.parametrize("ai,machine,ref", [("未", "未", "未"), ("未", "末", "未"), ("末", "末", "未"), ("未", "未", ""), ("刺", "剌", "刺"), ("剌", "剌", "剌")])
def test_two_route_blocked_like_majority(ai, machine, ref):
    cand = "未末" if ai in "未末" else "刺剌"
    assert BLOCK in _check(_ev(ai, machine, ref, cand))
    from guji_manager.feedback import majority as M
    row = {"book": "01", "group": "wm" if ai in "未末" else "ci", "cell": "01:1:1:1", "u": 1, "trials": [{"char": ai, "conf": "high"}] * 3, "cand": cand, "machine": machine, "ref": ref}
    ok, sk = M.plan([row], {}, vision_reads={}, carve_of=lambda v: {})
    assert not ok and BLOCK in sk[0][1]


def test_model_abstained_goes_to_wenyi_only_for_weimo():
    assert BLOCK not in _check(_ev("未", "末", "未", "未末", pending_reason="group_abstain"))
    assert BLOCK in _check(_ev("未", "末", "未", "未末", pending_reason="near_form_guard"))
    assert BLOCK in _check(_ev("刺", "剌", "刺", "刺剌", pending_reason="group_abstain"))        # 刺剌 只按刻形，没有这个例外


def test_glyph_wenyi_channel_blocked_too():
    assert BLOCK in _check(_ev("未", "未", "未", "未末", basis="glyph_wenyi", wenyi={"char": "未", "conf": "high"}))


def test_human_and_other_basis_untouched():
    assert _check(_ev("未", "末", "未", "未末", level="human")) == ""
    assert BLOCK not in _check(_ev("未", "末", "未", "未末", basis="ref_same"))


def test_reason_ignores_long_candidate_list():
    """候选是整组并集或长串时，只看机器首选与整理本是不是那一对。"""
    assert NP.not_judged_reason("未", "未", "未", "未末木本朱") is None
    assert NP.not_judged_reason("未", "末", "未", "未末木本朱")
    assert NP.not_judged_reason("未", None, None, "未末木本朱")
    assert NP.not_judged_reason("日", "曰", "日", "日曰") is None


def test_one_definition():
    from guji_manager import near_wenyi as W
    from guji_manager.feedback import majority as M
    assert W.NOT_JUDGED_PAIRS is M.NOT_JUDGED_PAIRS is NP.NOT_JUDGED_PAIRS
