from guji_manager.decision_ai_gap import census_winner


def _r(by, ts, v, batch="b", level="human"):
    return {"submitted_by": by, "ts": ts, "value": v, "batch": batch, "level": level, "extra": {}}


def test_unknown_tier_vote_does_not_override_owner_vote():
    owner = _r("anon:sheldon", "2026-10-18T00:00:00Z", "𫎇")
    unk = _r("user", "2026-12-25T20:39:57Z", "蒙")           # 来源不明（旧通道 user），时间更晚
    assert census_winner([owner, unk])["value"] == "𫎇"
    assert census_winner([unk, _r("user", "2026-12-26T00:00:00Z", "X")])["value"] == "X"      # 同档取最新


def test_superseded_owner_vote_is_ignored():
    old = {**_r("sheldon", "2026-11-23T18:33:42Z", "閣"), "consumed_ver": "superseded"}
    fix = _r("ZM-vol01", "2026-11-23T19:00:00Z", "淵")
    assert census_winner([old, fix])["value"] == "淵"
    assert census_winner([old])["value"] == "閣"
