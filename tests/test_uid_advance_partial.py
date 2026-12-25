"""执行机收尾前补账遇退出码 3（有平移页被跳过）：记 partial、列完整页号、不当失败（CV0 12-23）。"""
import pytest
from guji_manager.jobs import runner as R


def _job(tmp_path=None):
    j = object.__new__(R.Job)
    j._cv_roots = lambda: (str(tmp_path or "/nonexistent-x"), "/fb")
    j.spec = {"book": "12", "pages": "all"}
    j.ws, j.id, j.aid = "/ws", "j1", "a1"
    j.evs, j.res = [], []
    j.ev = lambda msg, **kw: j.evs.append((msg, kw))
    j.db = lambda fn, *a, **k: j.res.append((a, k))
    return j


def test_exit3_is_partial_not_failure():
    j = _job()
    pages = list(range(30, 70, 2))                   # 20 页，不被截断
    def g(*a, **k):
        raise R.StageError("failed", f"guji uid advance 退出码 3：✗ 退出码 3：已入账，跳过平移页 {pages}", 3)
    j.guji = g
    j._uid_advance_local()
    data = j.res[0][1]["data"]
    assert data == {"ok": "partial", "shift_skipped": pages}
    assert "跳过平移页" in j.evs[0][0] and j.evs[0][1]["level"] == "warn" and "失败" not in j.evs[0][0]


def test_other_failure_still_fails():
    j = _job()
    def g(*a, **k):
        raise R.StageError("failed", "boom", 1)
    j.guji = g
    j._uid_advance_local()
    assert j.res[0][1]["data"]["ok"] is False


def test_exit4_strict_stop_raises_strictpinstop(tmp_path):
    j = _job(tmp_path)
    def g(*a, **k):
        raise R.StageError("failed", "guji uid advance 退出码 4：✗ 退出码 4：严格模式停，平移页 [36]，带 u 不带框的钉 ['12:36:1:1b']", 4)
    j.guji = g
    try:
        j._uid_advance_local()
        assert False, "应抛 StrictPinStop"
    except R.StrictPinStop as e:
        assert e.code == 4 and "不继续 char_decide" in str(e)
    assert j.res[0][1]["data"]["strict_stop"] is True and j.evs[0][1]["level"] == "error"
    from guji_manager.ops import pack_pages as PG
    assert PG.read_strict_stop(tmp_path, "12")["pages"] == [36] and PG.read_strict_stop(tmp_path, "12")["pins"] == ["12:36:1:1b"]


def test_runner_always_passes_strict_flag():
    j = _job()
    seen = []
    j.guji = lambda *a, **k: seen.append(a) or ""
    j._uid_advance_local()
    assert "--strict-shift-pins" in seen[0] and "--skip-shift-suspect" in seen[0]


def test_strict_stop_marker_blocks_promote_not_push(tmp_path):
    from guji_manager.ops import pack_pages as PG
    PG.write_strict_stop(tmp_path, "12", [36], ["12:36:1:1b"], "x")
    pc = PG.check(tmp_path, "12", {}, None, ws="")
    assert pc["strict_stop"]["pages"] == [36]
    assert PG.blocks(pc, for_push=True) == []                               # 上游包可以存
    bad = PG.blocks(pc, {36}, "放行")                                         # 标 main／换包：拦，--allow-pages 放不了
    assert bad and "严格停" in bad[0]
    assert PG.blocks(PG.check(tmp_path, "13", {}, None, ws="")) == []        # 别的册不受影响


def test_marker_cleared_only_after_full_successful_run(tmp_path):
    """底包铺回的严格停标记：跑完收尾才删；没到收尾（to 给了）不删。"""
    from guji_manager.ops import pack_pages as PG
    j = _job(tmp_path)
    j.dry = False
    j.spec = {"book": "12"}
    PG.write_strict_stop(tmp_path, "12", [36], ["12:36:1:1b"])
    j._clear_strict_stop_if_done("column_cut")             # 只跑到中间步：保留
    assert PG.read_strict_stop(tmp_path, "12")
    j._clear_strict_stop_if_done(None)                      # 跑完收尾：清
    assert PG.read_strict_stop(tmp_path, "12") is None


def test_after_push_skips_stats_for_strict_stop_pack(tmp_path, monkeypatch):
    from guji_manager.datastore import packs as P
    from guji_manager.ops import pack_pages as PG
    calls = []
    monkeypatch.setattr(P, "AFTER_PUSH", [lambda *a: calls.append(a)])
    P._after_push("12", "l", tmp_path, None)
    assert len(calls) == 1
    PG.write_strict_stop(tmp_path, "12", [36], [])
    P._after_push("12", "l", tmp_path, None)
    assert len(calls) == 1


def test_full_flow_strict_stop_then_fix_then_main_ok(tmp_path):
    """严格停→存包（不拦、带 incomplete、不自动标 main、promote 拒）→补锚后以它为 base 重交→成功→标记清、能标 main。"""
    from types import SimpleNamespace as NS
    from guji_manager import cli_products as C
    from guji_manager.ops import pack_pages as PG
    # 1 严格停
    j = _job(tmp_path)
    j.spec = {"book": "12", "pages": "all"}
    def stop(*a, **k):
        raise R.StageError("failed", "guji uid advance 退出码 4：✗ 退出码 4：严格模式停，平移页 [36]，带 u 不带框的钉 ['12:36:1:1b']", 4)
    j.guji = stop
    with pytest.raises(R.StrictPinStop):
        j._uid_advance_local()
    # 2 存包：自动带 incomplete；存包本身放行；标 main 拒（--allow-pages／why 放不过）
    args = NS(book="12", incomplete=None)
    inc = C._incomplete_reason(args, tmp_path)
    assert inc and "严格停" in inc
    pc = PG.check(tmp_path, "12", {}, None, ws="")
    assert PG.blocks(pc, for_push=True) == [] and PG.blocks(pc, {36}, "why")
    # 3 补锚后以该包为 base 重交：标记随底包铺回，本次跑完收尾、补账不再严格停
    j2 = _job(tmp_path)
    j2.dry, j2.spec = False, {"book": "12"}
    assert PG.read_strict_stop(tmp_path, "12")
    j2._clear_strict_stop_if_done(None)
    # 4 新包：没标记、没 incomplete、page_check 不拦 → 能标 main
    assert PG.read_strict_stop(tmp_path, "12") is None
    assert C._incomplete_reason(args, tmp_path) is None
    assert PG.blocks(PG.check(tmp_path, "12", {}, None, ws="")) == []


def test_shift_revs_spec_and_runner_arg():
    from guji_manager.jobs import spec as SP
    j = _job()
    j.spec = {"book": "12", "pages": "all", "shift_revs": {"12": "5:6"}}
    seen = []
    j.guji = lambda *a, **k: seen.append(a) or ""
    j._uid_advance_local()
    assert "--shift-revs" in seen[0] and seen[0][seen[0].index("--shift-revs") + 1] == "5:6"
    j.spec = {"book": "13", "pages": "all", "shift_revs": {"12": "5:6"}}     # 别的册不带
    seen.clear(); j._uid_advance_local()
    assert "--shift-revs" not in seen[0]
    assert "shift_revs" in SP._KEYS


def test_shift_revs_normalize():
    import argparse
    from guji_manager.jobs import cli, spec as SP
    p = argparse.ArgumentParser()
    cli.fill(p)
    a = p.parse_args(["submit", "--book", "12", "--cv", "v0.12.17", "--pages", "36", "--fresh"])
    raw = cli._spec_from_args(a)
    s = SP.normalize({**raw, "shift_revs": {"12": "r5:6"}}, resolve=lambda r: "0" * 40)
    assert s["shift_revs"] == {"12": "5:6"}
    for bad in ({"12": "x"}, [], {}):
        with pytest.raises(SP.SpecError):
            SP.normalize({**raw, "shift_revs": bad}, resolve=lambda r: "0" * 40)
