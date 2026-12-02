"""u 回填排除名单（CV0 12-02，殿本 01 册 roster-renum-rehuman 批与 87–129 页 ~q~r~r 迁移件）。"""
from types import SimpleNamespace as NS

from guji_manager import u_exclude as X


def _ev(eid, batch, key, u=None):
    anchor = {} if u is None else {"u": u}
    return NS(id=eid, batch=batch, kind="confirm", payload={"v": "confirm", "shape": "大"},
              target=NS(unit="cell", key=key, anchor=anchor))


def test_match_rules():
    w = X.why_excluded
    assert w({"id": "evt_ZM-vol01-roster-renum-rehuman-20261120_000001", "batch": "ZM-vol01-roster-renum-rehuman-20261120",
              "target": {"key": "vol01:87:3:4"}})
    assert w({"id": "evt_ZM-vol01-roster-renum-rehuman-20261120_000001~u~q"})                # 只有 id、派生件
    assert w({"batch": "H-rerun-diff-vol01-1019~q~r~r", "target": {"key": "vol01:88:2:11a"}})
    assert w({"batch": "H-rerun-diff-vol01-1019~q~r~r~u", "target": {"key": "01:129:2:1"}})
    assert w({"id": "evt_vol01-1-195,197-204,206-decide_000038~q~r~r", "cell": "vol01:89:3:17"})
    assert not w({"batch": "H-rerun-diff-vol01-1019~q~r~r", "target": {"key": "vol01:86:2:1"}})   # 页段外
    assert w({"batch": "H-rerun-diff-vol01-1019~q~r", "target": {"key": "vol01:88:2:1"}})         # 中间件（rev 4）也排除
    assert w({"batch": "H-rerun-diff-vol01-1019~q", "target": {"key": "vol01:88:2:1"}})
    assert not w({"batch": "H-rerun-diff-vol01-1019", "target": {"key": "vol01:88:2:1"}})          # 原件（rev 1）不管
    assert w({"batch": "H-web-vol01-001-r9-2026-11-09", "target": {"key": "vol01:88:2:1"}})        # rev 4 原件
    assert w({"batch": "H-web-vol01-001-r9-2026-11-09~r", "target": {"key": "01:90:2:1"}})
    assert not w({"batch": "H-web-vol01-001-r9-2026-11-09", "target": {"key": "vol01:80:2:1"}})    # 页段外
    assert not w({"batch": "hanshu-wyg-auto-backfill-1128", "target": {"key": "vol01:88:2:1"}})    # 漢書同名册
    assert not w({"batch": "ZM-remig-330-01~q", "target": {"key": "01:88:3:4"}})                   # ZM 12-02 重迁件不在根批次里
    assert not w({"batch": "H-rerun-diff-vol01-1019~q~r~r", "target": {"key": "vol02:88:2:1"}})   # 别的册
    assert not w({"batch": "ZM-remig-330-01~q", "target": {"key": "01:88:3:4"}})
    assert X.split_batch(None, "evt_a-b_c_000012~q~r~r~u") == ("a-b_c", "~q~r~r~u")


def test_stamp_human_skips_and_require_u_names_list(monkeypatch):
    import pytest
    from guji_manager import u_stamp as S
    ok = _ev("evt_new_000001", "new", "01:88:3:4")
    bad = _ev("evt_H-rerun-diff-vol01-1019_000001~q~r~r", "H-rerun-diff-vol01-1019~q~r~r", "01:88:3:5")
    assert S.stamp_human([ok, bad], ref=lambda c: 7) == 1
    assert ok.target.anchor == {"u": 7} and bad.target.anchor == {}
    monkeypatch.setattr(S, "_has_ledger", lambda book, cache: True)
    with pytest.raises(S.UidRequired, match="排除名单"):
        S.require_u([ok, bad])


def test_stamp_lines_skips(monkeypatch):
    import json
    from guji_manager.uid.cli import stamp_lines
    line = json.dumps({"id": "evt_vol01-81-90-decide_000001~q~r~r", "batch": "vol01-81-90-decide~q~r~r", "kind": "confirm",
                       "target": {"unit": "cell", "key": "01:90:1:1", "anchor": {"cells_sha": {"row_segment": "aa"}}},
                       "payload": {"v": "confirm", "shape": "大"}})
    led = NS(exists=True)
    new, done, left = stamp_lines([line], lambda b: led)
    assert new == [line] and not done and "排除名单" in left[0]["why"]


def test_plan_human_and_close_out():
    from guji_manager import u_migrate as M
    led = NS(page=lambda pg: {"map": {"01:88:3:4": 5}, "chars": {"01:88:3:4": "大"}}, lines=[], cell_of=lambda u: 1)
    hs = [{"id": "evt_ZM-vol01-roster-renum-rehuman-20261120_000003", "cell": "01:88:3:4", "shape": "大"},
          {"id": "evt_ok_000001", "cell": "01:88:3:4", "shape": "大"}]
    out, left = M.plan_human(led, hs)
    assert [o["id"] for o in out] == ["evt_ok_000001"]
    assert left[0]["_why"] == "u_exclude" and "_h" not in left[0]
    r, rest = M.rescue_human(led, left)
    assert not r and rest == left
    co = M.close_out(led, left)
    assert co == {"void": [], "review": [], "withdraw": []}
