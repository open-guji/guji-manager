"""读者票确认口径（CV0 2026-12-23，cv dev 0f4054b3）：匿名号自己确认自己的票不算编辑确认。号码用假的，不写真号。"""
from guji_manager import reader_vote as RV

A = "anon:aaaaaaaaaaaaaaaa"


def _r(**k):
    return {"level": "reader", "confirmed": 1, "submitted_by": A, "confirmed_by": A, "batch": "", **k}


def test_anon_self_confirmed_not_human():
    assert RV.anon_self_confirmed(_r()) and not RV.reader_confirmed(_r()) and not RV.human_like(_r())


def test_prefix_either_way():
    assert RV.anon_self_confirmed(_r(confirmed_by="aaaaaaaaaaaa"))                 # 确认人只存了前缀、不带 anon:
    assert RV.anon_self_confirmed(_r(submitted_by=A[:14]))                         # 提交人是前缀


def test_other_confirmer_member_and_human_unchanged():
    assert RV.reader_confirmed(_r(confirmed_by="member:ABCDEFGH"))                 # 别的号确认
    assert RV.reader_confirmed(_r(submitted_by="member:ABCDEFGH", confirmed_by="member:ABCDEFGH"))   # 会员票
    assert RV.reader_confirmed(_r(confirmed_by="anon:bbbbbbbbbbbbbbbb"))
    assert RV.human_like({"level": "human"}) and not RV.reader_confirmed(_r(confirmed=0))
    assert not RV.anon_self_confirmed({"level": "reader", "confirmed": 1})         # 缺列＝旧口径（当确认）


def test_whitelist_still_counts(monkeypatch):
    # 白名单（U_BIND_ANON_ALLOW 前缀）的匿名自确认仍认；用假前缀，不碰真号
    monkeypatch.setattr(RV, "_allowed", lambda by, batch: by.startswith("anon:wl"))
    assert RV.reader_confirmed(_r(submitted_by="anon:wl0000000000", confirmed_by="anon:wl0000000000"))
    assert not RV.reader_confirmed(_r())


def test_owner_anon_still_counts(monkeypatch):
    import guji_manager.owner_ids as O
    monkeypatch.setattr(O, "owner_anon_map", lambda: {"bbbbbbbbbbbbbbbb": "sheldon"})
    assert RV.reader_confirmed(_r(submitted_by="anon:bbbbbbbbbbbbbbbb", confirmed_by="anon:bbbbbbbbbbbbbbbb"))
    assert not RV.reader_confirmed(_r())
