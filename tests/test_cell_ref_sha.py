"""cell_ref 的 cells_sha 核对（CV4 建议 12-22）：没入账的重放包不借同号主格的 u。真例：后汉书 05:222:7:18b。"""
import pytest

from guji_manager import cell_ref as C
from guji_manager import u_stamp as U
from guji_manager.uid.ledger import Ledger, UidMissing, make_line

MAIN = "aaaa1111+m1"
ALT = "bbbb2222+a1"       # 重放包备选切法，没入账


@pytest.fixture
def led(tmp_path, monkeypatch):
    p = tmp_path / "uid" / "hh.jsonl"
    p.parent.mkdir()
    l = Ledger("hh", p, [make_line("hh", 222, MAIN, {"hh:222:7:18b": 34302, "hh:222:7:1": 5}, src="t")])
    monkeypatch.setattr(C, "_ledger", lambda book, root=None: l)
    monkeypatch.setattr(U, "_ledger", lambda book: l)
    C._WARNED.clear()
    return l


def test_without_sha_borrows_and_warns_once(led, capsys):
    assert C.cell_ref("hh:222:7:18b") == 34302
    C.cell_ref("hh:222:7:18b")
    assert capsys.readouterr().err.count("没传 cells_sha") == 1


def test_sha_match(led):
    assert C.cell_ref("hh:222:7:18b", cells_sha=MAIN) == 34302


def test_sha_mismatch_refuses_same_number(led):
    with pytest.raises(UidMissing):
        C.cell_ref("hh:222:7:18b", cells_sha=ALT)


def test_cell_not_in_matching_row(led):
    with pytest.raises(UidMissing):
        C.cell_ref("hh:222:7:99", cells_sha=MAIN)


def test_historic_row_ok(led):
    led.lines.append(make_line("hh", 222, "cccc3333", {"hh:222:7:18b": 34302}, src="t"))
    assert C.cell_ref("hh:222:7:18b", cells_sha=MAIN) == 34302


def test_stamp_path_passes_sha(led):
    ref = U._cell_ref()
    assert U.u_of("hh:222:7:18b", ref, MAIN) == 34302
    with pytest.raises(UidMissing):
        U.u_of("hh:222:7:18b", ref, ALT)
    assert U.u_of("hh:222:7:18b", ref) == 34302          # 旧数据没 sha：照旧


def test_skip_env(led, monkeypatch):
    monkeypatch.setenv(C.SKIP_SHA_ENV, "1")          # 逃生口 12-28 已删：设了报错
    with pytest.raises(SystemExit, match="GUJI_UID_SKIP_SHA_CHECK"):
        U.u_of("hh:222:7:18b", U._cell_ref(), ALT)


def test_stamp_rulings_with_sha(led):
    from guji_manager._cv import RULING_KIND, EventTarget, make_event
    def ev(sha):
        p = {"group": "O", "prompt_ver": "x", "cell": "hh:222:7:18b", "char": "一", **({"cells_sha": sha} if sha else {})}
        return make_event("b", 1, RULING_KIND, EventTarget(step="s", unit="cell", key="hh:222:7:18b", book="hh"), p, actor="model")
    good, none_ = ev(MAIN), ev(None)
    assert U.stamp_rulings([good, none_]) == 2 and good.payload["u"] == 34302
    with pytest.raises(UidMissing):
        U.stamp_rulings([ev(ALT)])


def test_anchor_prefers_page_sha_and_collects_all(led):
    from guji_manager._cv import EventTarget, make_event
    def hev(cell, anchor):
        return make_event("h", 1, "confirm", EventTarget(step="s", unit="cell", key=cell, anchor=anchor),
                          {"v": "confirm", "shape": "一", "level": "human", "by": "t@e.com", "channel": "console"})
    ok = hev("hh:222:7:18b", {"page_sha": MAIN, "cells_sha": {"row_segment": "x"}})
    assert U.anchor_sha({"page_sha": MAIN, "cells_sha": ALT}) == MAIN
    assert U.anchor_sha({"cells_sha": {"row_segment": "x"}}) is None
    assert U.stamp_human([ok]) == 1 and ok.target.anchor["u"] == 34302
    bad1, bad2 = hev("hh:222:7:18b", {"page_sha": ALT}), hev("hh:222:7:1", {"page_sha": ALT})
    with pytest.raises(UidMissing) as ei:
        U._stamp_all([bad1, bad2])
    m = str(ei.value)
    assert "2 格" in m and "hh:222:7:18b" in m and "hh:222:7:1" in m and "guji uid advance" in m
    assert "u" not in (hev("hh:222:7:18b", {"cells_sha": ALT}).target.anchor)   # 旧锚没 u


def test_page_sha_of_tolerates_old_cv(monkeypatch):
    from guji_manager import ruling_anchor as R
    def boom(*a):
        raise SystemExit("cv 太旧")
    monkeypatch.setattr(R, "page_sha", boom)
    assert R.page_sha_of("/x", "hh:222:7:18b") is None
    assert R.page_sha_of(None, "hh:222:7:18b") is None
    def missing(*a):
        raise FileNotFoundError("x")
    monkeypatch.setattr(R, "page_sha", missing)
    assert R.page_sha_of("/x", "hh:222:7:18b") is None
    def weird(*a):
        raise ValueError("别的异常照抛")
    monkeypatch.setattr(R, "page_sha", weird)
    with pytest.raises(ValueError):
        R.page_sha_of("/x", "hh:222:7:18b")
    monkeypatch.setattr(R, "page_sha", lambda p, b, pg: f"{b}{pg}")
    c = {}
    assert R.page_sha_of("/x", "hh:222:7:18b", c) == "hh222" and c


def test_preset_u_checked_against_sha(led):
    from guji_manager._cv import EventTarget, make_event
    def hev(u, sha):
        return make_event("h", 1, "confirm", EventTarget(step="s", unit="cell", key="hh:222:7:18b", anchor={"u": u, "page_sha": sha}),
                          {"v": "confirm", "shape": "一", "level": "ai", "by": "m", "channel": "llm"})
    U._stamp_all([hev(34302, MAIN)])                       # 对得上
    U._stamp_all([make_event("h", 1, "confirm", EventTarget(step="s", unit="cell", key="hh:222:7:18b", anchor={"u": 1}),
                             {"v": "confirm", "level": "ai"})])   # 无戳：不核
    with pytest.raises(UidMissing) as ei:
        U._stamp_all([hev(99999, MAIN), hev(34302, ALT)])
    assert "u99999" in str(ei.value) and "2 格" in str(ei.value)


def test_missing_without_sha_collected_too(led):
    from guji_manager._cv import EventTarget, make_event
    evs = [make_event("h", 1, "confirm", EventTarget(step="s", unit="cell", key=k), {"v": "confirm", "level": "human", "by": "t@e.com", "channel": "console"})
           for k in ("hh:222:7:98", "hh:222:7:99")]
    with pytest.raises(UidMissing) as ei:
        U._stamp_all(evs)
    assert "2 格" in str(ei.value) and "7:98" in str(ei.value) and "7:99" in str(ei.value)


def test_majority_event_carries_page_sha():
    from guji_manager.feedback.majority import build_event
    row = {"book": "hh", "u": 5, "cell": "hh:222:7:1", "group": "g"}
    e = build_event(row, "一", {"一": 3}, batch="b", seq=1, source_rev=None, page_sha=lambda c: "S+P")
    assert e.target.anchor["page_sha"] == "S+P"
    assert "page_sha" not in build_event(row, "一", {"一": 3}, batch="b", seq=1, source_rev=None).target.anchor


def test_same_segment_different_patch_part_accepted(led):
    assert C.cell_ref("hh:222:7:18b", cells_sha="aaaa1111+别的字块戳") == 34302     # 切分段同、字块段不同：认
    with pytest.raises(UidMissing):
        C.cell_ref("hh:222:7:18b", cells_sha="bbbb2222+m1")                         # 切分段不同：仍拒


def test_stamp_rulings_prefers_payload_page_sha(led):
    from guji_manager._cv import RULING_KIND, EventTarget, make_event
    def ev(**sha):
        p = {"group": "O", "prompt_ver": "x", "cell": "hh:222:7:18b", "char": "一", **sha}
        return make_event("b", 1, RULING_KIND, EventTarget(step="s", unit="cell", key="hh:222:7:18b", book="hh"), p, actor="model")
    good = ev(page_sha=MAIN, cells_sha=ALT)      # page_sha 优先于 cells_sha
    assert U.stamp_rulings([good]) == 1 and good.payload["u"] == 34302
    with pytest.raises(UidMissing):
        U.stamp_rulings([ev(page_sha=ALT)])


def test_stamp_rulings_anchor_page_sha_end_to_end(led):
    """GM3 写在 target.anchor.page_sha 的裁定能被读到；anchor 与 payload 都有却不同按不一致报。"""
    from guji_manager._cv import RULING_KIND, EventTarget, make_event
    def ev(anchor=None, **payload):
        p = {"group": "O", "prompt_ver": "x", "cell": "hh:222:7:18b", "char": "一", **payload}
        return make_event("b", 1, RULING_KIND, EventTarget(step="s", unit="cell", key="hh:222:7:18b", book="hh", anchor=anchor), p, actor="model")
    good = ev(anchor={"page_sha": MAIN})
    assert U.stamp_rulings([good]) == 1 and good.payload["u"] == 34302
    with pytest.raises(UidMissing):
        U.stamp_rulings([ev(anchor={"page_sha": ALT})])
    with pytest.raises(UidMissing):
        U.stamp_rulings([ev(anchor={"page_sha": MAIN}, page_sha=ALT)])
