"""底包预检接进执行机：过期停单并写明页号与起跑步；cv 没有函数／预检出错只告警（CV2 12-23 stale_upstream）。"""
import json
import subprocess
import threading

import pytest

from guji_manager.jobs import base_probe as BP
from guji_manager.jobs import runner as R


def _job(tmp_path, steps_from="char_decide"):
    j = object.__new__(R.Job)
    j.dry = False
    j.spec = {"book": "28", "steps": {"from": steps_from}, "pages": "all", "pipeline": "guji_default"}
    j.dir = tmp_path
    j.evs = []
    j.ev = lambda msg, **kw: j.evs.append((msg, kw))
    j._cv_roots = lambda: (str(tmp_path / "products"), str(tmp_path / "fb"))
    j.env = lambda write=False: {}
    return j


def _fake_run(monkeypatch, rc, out="", err=""):
    monkeypatch.setattr(R.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, rc, out, err))


def test_pages_arg():
    assert BP.pages_arg("all") is None and BP.pages_arg("") is None and BP.pages_arg("auto:x") is None
    assert BP.pages_arg("1,3-5") == [1, 3, 4, 5]


def test_stale_stops_job_with_pages_and_first_step(tmp_path, monkeypatch):
    j = _job(tmp_path)
    d = {"ok": False, "stale_pages": [4, 9], "first_stale_step": "column_warp", "steps": {"column_warp": {"stale": [4, 9]}}, "size_mismatch": {}}
    _fake_run(monkeypatch, 1, json.dumps(d))
    with pytest.raises(R.StageError) as e:
        j.base_check()
    m = str(e.value)
    assert "column_warp" in m and "[4, 9]" in m and "不自动改步骤" in m and e.value.outcome == "blocked"   # 单子的问题，不记机器失败（派单器不冷却机器）


def test_fresh_and_skip_and_error_do_not_stop(tmp_path, monkeypatch):
    j = _job(tmp_path)
    _fake_run(monkeypatch, 0, json.dumps({"ok": True}))
    j.base_check()
    assert any("全部新鲜" in m for m, _ in j.evs)
    _fake_run(monkeypatch, 3, json.dumps({"skipped": "这个 cv 没有 base_check"}))
    j.base_check()
    assert any("底包预检跳过" in m for m, _ in j.evs)
    _fake_run(monkeypatch, 2, json.dumps({"error": "KeyError: x"}))
    j.base_check()
    assert any("出错" in m and kw.get("level") == "warn" for m, kw in j.evs)
    monkeypatch.setattr(R.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(subprocess.TimeoutExpired("x", 1)))
    j.base_check()
    assert any("没跑成" in m for m, _ in j.evs)


def test_dry_skips(tmp_path):
    j = _job(tmp_path)
    j.dry = True
    j.base_check()
    assert j.evs == []


def test_base_probe_gets_book_overrides_merged_with_prep_override(tmp_path, monkeypatch):
    """预检要带单子的 book_overrides（glyph_pin 等），不然 borrow_fingerprint 现算不同、底包被误拦（#33254 全上古文 001）。"""
    j = _job(tmp_path)
    j.spec["book_overrides"] = {"glyph_pin": 20}
    j.prep_override = {"cv_version": "0.12.61"}
    seen = {}

    def run(*a, **k):
        seen["env"] = k["env"]
        return subprocess.CompletedProcess(a, 0, json.dumps({"ok": True}), "")
    monkeypatch.setattr(R.subprocess, "run", run)
    j.base_check()
    assert json.loads(seen["env"]["GUJI_BOOK_OVERRIDE"]) == {"cv_version": "0.12.61", "glyph_pin": 20}


def _base(tmp_path, cols_by_page, policy="skip"):
    for pg, cols in cols_by_page.items():
        f = tmp_path / "28" / "column_warp" / f"p{pg:04d}.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"column_windows": {"columns": cols}}))
        if policy:
            g = tmp_path / "28" / "border_detect_gate" / f"p{pg:04d}.json"
            g.parent.mkdir(parents=True, exist_ok=True)
            g.write_text(json.dumps({"border_detect_gate": {"page_type": "body", "page_type_policy": policy}}))
    return tmp_path


def test_extra_cols_on_empty_base_page_are_ignored_but_real_mismatch_kept(tmp_path):
    """底包 column_windows 为空（正文外的页，闸 1 skip）只多出现算的列：忽略；有真列对不上的页（p48）仍拦。"""
    base = _base(tmp_path, {1: [], 48: [{"col": 1}]})
    r = {"ok": False, "stale_pages": [1, 48], "first_stale_step": "column_warp", "steps": {},
         "size_mismatch": {1: [{"col": 1, "product": None, "now": [200, 900]}],
                           48: [{"col": 1, "product": [242, 900], "now": [200, 900]}]}}
    out = BP.ignore_extra_cols_on_empty_base(r, base, "28")
    assert out["stale_pages"] == [48] and list(out["size_mismatch"]) == [48] and out["size_ignored_empty_base"] == [1]
    assert out["ok"] is False and out["first_stale_step"] == "column_warp"


def test_all_extra_on_empty_base_becomes_ok(tmp_path):
    base = _base(tmp_path, {1: [], 2: []})
    r = {"ok": False, "stale_pages": [1, 2], "first_stale_step": "column_warp", "steps": {},
         "size_mismatch": {1: [{"col": 1, "product": None, "now": [1, 1]}], 2: [{"col": 3, "product": None, "now": [1, 1]}]}}
    out = BP.ignore_extra_cols_on_empty_base(r, base, "28")
    assert out["ok"] is True and out["stale_pages"] == [] and out["first_stale_step"] is None


def test_page_with_stale_step_is_not_dropped(tmp_path):
    base = _base(tmp_path, {1: []})
    r = {"ok": False, "stale_pages": [1], "first_stale_step": "column_warp", "steps": {"column_warp": {"stale": [1]}},
         "size_mismatch": {1: [{"col": 1, "product": None, "now": [1, 1]}]}}
    assert BP.ignore_extra_cols_on_empty_base(r, base, "28")["ok"] is False


def test_body_page_with_empty_windows_is_still_blocked(tmp_path):
    """有正文的页（闸 1 不是 skip）column_windows 却为空＝整页漏切，不能当误报放过；闸 1 产物读不到也不放。"""
    r = {"ok": False, "stale_pages": [1], "first_stale_step": "column_warp", "steps": {},
         "size_mismatch": {1: [{"col": 1, "product": None, "now": [200, 900]}]}}
    for policy in ("standard", None):
        out = BP.ignore_extra_cols_on_empty_base(r, _base(tmp_path / str(policy), {1: []}, policy=policy), "28")
        assert out["ok"] is False and out["stale_pages"] == [1] and "size_ignored_empty_base" not in out
