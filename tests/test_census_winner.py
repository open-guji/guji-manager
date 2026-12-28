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


def test_proxy_copy_of_owner_vote_wins():
    old = _r("sheldon", "2026-10-23T05:51:29Z", "封")
    own_sup = {**_r("anon:sheldon", "2026-12-25T03:17:50Z", "卦"), "consumed_ver": "superseded"}
    proxy = _r("ZM/user-confirmpage", "2026-12-25T04:19:59Z", "卦")
    assert census_winner([old, own_sup, proxy])["value"] == "卦"


def test_web_vote_uses_vote_ts():
    a = {**_r("sheldon", "2026-12-05T06:54:07Z", "一"), "extra": {"vote_ts": "2026-11-10T06:17:32Z"}}
    b = _r("sheldon", "2026-12-01T00:00:00Z", "舉")
    assert census_winner([a, b])["value"] == "舉"


def test_superseded_latest_without_later_live_row_still_counts():
    old = _r("sheldon", "2026-10-01T00:00:00Z", "甲")
    new_sup = {**_r("sheldon", "2026-11-01T00:00:00Z", "乙"), "consumed_ver": "superseded"}
    assert census_winner([old, new_sup])["value"] == "乙"      # 整批误标：后面没有更晚的票，不能退回老票
    later = _r("sheldon", "2026-12-01T00:00:00Z", "丙")
    assert census_winner([old, new_sup, later])["value"] == "丙"
