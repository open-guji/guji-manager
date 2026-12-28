"""网页「认不出」票不落 □（用户 12-28；全唐文 12-23 五格）：collect 的 crop_exclude 不为它写排除名单；真的非字票、人写的具体部件描述照落。"""
from types import SimpleNamespace as NS

from guji_manager.feedback import consumers as C
from guji_manager.feedback.levels import is_unrec_web_vote


def test_is_unrec_web_vote():
    assert is_unrec_web_vote({"v": "figure", "channel": "web_vote", "unk": "无法识别"})
    assert is_unrec_web_vote({"v": "unrec", "channel": "web_vote"})
    assert not is_unrec_web_vote({"v": "figure", "channel": "web_vote"})                    # 真的非字（符号、篆字）
    assert not is_unrec_web_vote({"v": "figure", "channel": "web_vote", "unk": "左王右旦"})  # 带具体部件描述
    assert not is_unrec_web_vote({"v": "figure", "unk": "无法识别"})                         # 非网页票（人写事件）


def _ev(p, key):
    return NS(kind="confirm", payload=p, target=NS(key=key, unit="cell"), ts="2026-12-23T14:00:00Z", id="e" + key, level="human", actor="user")


def test_crop_exclude_skips_unrec_web_vote_but_not_real_figure(monkeypatch):
    monkeypatch.setattr(C, "is_ai_negative", lambda e: False)
    unrec = _ev({"v": "figure", "channel": "web_vote", "unk": "无法识别"}, "022:146:5:12")
    real = _ev({"v": "figure", "channel": "web_vote"}, "022:146:5:13")
    assert C.crop_exclude([(unrec, None)], dry_run=True).added == 0
    assert C.crop_exclude([(real, None)], dry_run=True).added == 1
