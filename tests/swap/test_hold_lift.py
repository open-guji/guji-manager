"""换包暂缓解除前提自查（hold_lift）：缺→拦并说明缺哪条；齐→过；读不到证据当缺。"""
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest

from guji_manager.swap import hold, hold_lift as HL

_REAL = HL.lift_preconditions          # conftest 的 autouse 会把它换成恒空；这里保存真函数
NOW = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def real(monkeypatch):
    monkeypatch.setattr(HL, "lift_preconditions", _REAL)


def _setup(tmp_path, monkeypatch, *, cells=1, figure_rows=1, age_h=1, sha_ok=True, events_root="/x", pairs_row=None, cfg=None):
    ex = tmp_path / "crop_exclusions.jsonl"
    ex.write_text("{}", encoding="utf-8")
    monkeypatch.setattr("guji_manager._cv.default_path", lambda: ex, raising=False)
    made = (NOW - timedelta(hours=age_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc = {"schema": 1, "made_at": made, "events_root": events_root, "figure_rows": figure_rows,
           "exclusions_sha256": hashlib.sha256(ex.read_bytes()).hexdigest() if sha_ok else "bad",
           "cells": [{"id": f"vol01:1:1:{i}", "u": i, "why": "text_char"} for i in range(cells)]}
    (tmp_path / "exclusion_lift.json").write_text(json.dumps(doc), encoding="utf-8")
    pf = tmp_path / "pairs.tsv"
    rows = ["书\t册\t误放\tcv版本\tmanager版本\t日期\t负责人"]
    if pairs_row:
        rows.append(pairs_row)
    pf.write_text("\n".join(rows) + "\n", encoding="utf-8")
    monkeypatch.setattr(HL, "_cv_ver", lambda: "0.12.50")
    monkeypatch.setattr(HL, "_manager_ver", lambda: "0.8.208")
    return pf, cfg or {"min_manager": "0.8.208"}


def _run(tmp_path, pf, cfg):
    return HL.lift_preconditions("bk", "1", tmp_path, now=NOW, pairs=pf, cfg=cfg)


def test_all_present_passes(tmp_path, monkeypatch, real):
    pf, cfg = _setup(tmp_path, monkeypatch, pairs_row="bk\t*\t0\t0.12.50\t0.8.208\t2026-12-29\tX")
    miss = _run(tmp_path, pf, cfg)
    assert not [m for m in miss if m[0] in "①③④⑤"], miss


def test_missing_each(tmp_path, monkeypatch, real):
    pf, cfg = _setup(tmp_path, monkeypatch, age_h=30, sha_ok=False, events_root="", cells=0, figure_rows=3,
                     cfg={"min_manager": "0.9.0"})
    m = "\n".join(_run(tmp_path, pf, cfg))
    for k in ("①排除失效名单生成于", "①排除名单在生成", "①失效名单没记事件日志位置", "①失效名单为空", "③没有本书的对拍记录", "⑤manager"):
        assert k in m, (k, m)


def test_pairs_version_bound_and_nonzero(tmp_path, monkeypatch, real):
    pf, cfg = _setup(tmp_path, monkeypatch, pairs_row="bk\t*\t0\t0.12.40\t0.8.208\t2026-12-29\tX")
    assert any("版本换了要重跑对拍" in x for x in _run(tmp_path, pf, cfg))
    pf, cfg = _setup(tmp_path, monkeypatch, pairs_row="bk\t*\t2\t0.12.50\t0.8.208\t2026-12-29\tX")
    assert any("误放" in x and "不是 0" in x for x in _run(tmp_path, pf, cfg))


def test_no_u_needs_registry(tmp_path, monkeypatch, real):
    pf, cfg = _setup(tmp_path, monkeypatch, pairs_row="bk\t*\t0\t0.12.50\t0.8.208\t2026-12-29\tX")
    p = tmp_path / "exclusion_lift.json"
    d = json.loads(p.read_text())
    d["cells"].append({"id": "vol01:9:9:9", "u": None, "why": "text_char"})
    p.write_text(json.dumps(d))
    monkeypatch.setattr("guji_manager.account_registry.mechanisms", lambda *a, **k: [])
    assert any(x.startswith("④") for x in _run(tmp_path, pf, cfg))
    monkeypatch.setattr("guji_manager.account_registry.mechanisms",
                        lambda *a, **k: [{"机制": "exclusion_nou_checked", "ws": "bk", "覆盖对象": "1", "原因": "逐格核过"}])
    assert not any(x.startswith("④") for x in _run(tmp_path, pf, cfg))


def test_check_blocks_when_not_held_and_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("GUJI_SWAP_HOLD", "")
    monkeypatch.setattr(HL, "lift_preconditions", lambda *a, **k: ["①x"])
    why = hold.check("bk", "1", tmp_path)
    assert why and "缺 1 条" in why


def test_waive_path_enforced_by_default(monkeypatch, tmp_path):
    from guji_manager import waive as _waive
    monkeypatch.setenv("GUJI_SWAP_HOLD", "*")
    _waive.grant(monkeypatch, "swap_hold_waive", "测试放行理由足够长")
    monkeypatch.setattr(HL, "lift_preconditions", lambda *a, **k: ["①x"])
    assert hold.WAIVE_ENFORCE is True
    assert hold.check("bk", "1", tmp_path)


def test_min_cv_empty_is_missing_not_unlimited(tmp_path, monkeypatch, real):
    pf, cfg = _setup(tmp_path, monkeypatch, pairs_row="bk\t*\t0\t0.12.50\t0.8.208\t2026-12-29\tX", cfg={"min_cv": None, "min_manager": "0.8.208"})
    monkeypatch.setitem(__import__("sys").modules, "open_guji_cv.clustering.exclusion_lift", type("M", (), {"register_provider": staticmethod(lambda f: None)}))
    monkeypatch.setattr("open_guji_cv.clustering.exclusion_lift", sys_mod := __import__("sys").modules["open_guji_cv.clustering.exclusion_lift"], raising=False)
    m = _run(tmp_path, pf, cfg)
    assert any(x.startswith("②min_cv") or x.startswith("②换包用的 cv") for x in m), m


def _bt(tmp_path, cells):
    """造 book-text：Book/b/a/b/<id>/default/01.char.json（id=988gtestab 倒数三位 t,a,b）。"""
    d = tmp_path / "bt" / "Book" / "t" / "a" / "b" / "988gtestab" / "default"
    d.mkdir(parents=True)
    (d / "01.char.json").write_text(json.dumps({"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": a, "c": c} for a, c in cells.items()]}]}]}), encoding="utf-8")
    return str(tmp_path / "bt")


def test_not_applicable_only_if_no_exclusion_row_on_real_text(tmp_path, monkeypatch, real, capsys):
    pf, cfg = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv("GUJI_BOOK_TEXT", _bt(tmp_path, {"1:1:1": "□", "1:1:2": "天"}))
    run = lambda: HL.lift_preconditions("988gtestab", "1", tmp_path, now=NOW, pairs=pf, cfg=cfg)
    # 排除行落在 □ 格上（reason 任意）：不适用
    monkeypatch.setattr("guji_manager._cv.load_exclusions", lambda p: {"v2:vol01:1:1:1": {"reason": "figure"}}, raising=False)
    assert not [x for x in run() if x[0] in "①②③"]
    assert "不适用" in capsys.readouterr().err
    # 后汉书版心列式：原因 not_text、书文现字是真字 → 不适用不成立，照查 1–3 条（对拍表里没有本书记录→缺③）
    monkeypatch.setattr("guji_manager._cv.load_exclusions", lambda p: {"v2:vol01:1:1:2": {"reason": "not_text"}}, raising=False)
    assert any(x.startswith("③") for x in run())
    # 读不到书文／读不到排除表：不算没有
    monkeypatch.delenv("GUJI_BOOK_TEXT")
    assert any(x.startswith("③") for x in run())
    monkeypatch.setenv("GUJI_BOOK_TEXT", _bt(tmp_path / "x", {"1:1:1": "□"}))
    monkeypatch.setattr("guji_manager._cv.load_exclusions", lambda p: (_ for _ in ()).throw(OSError("x")), raising=False)
    assert any(x.startswith("③") for x in run())


def test_same_code_declaration(tmp_path, monkeypatch, real):
    pf, cfg = _setup(tmp_path, monkeypatch, pairs_row="bk\t*\t0\tabc123\t0.8.208\t2026-12-29\tX")
    assert any("版本换了要重跑对拍" in x for x in _run(tmp_path, pf, cfg))
    cfg = {**cfg, "same_code": {"abc123": "0.12.50"}}
    assert not any("版本换了要重跑对拍" in x for x in _run(tmp_path, pf, cfg))


def test_only_pages_path_goes_through_self_check(monkeypatch, tmp_path):
    """--only-pages（swap book-text／land --text-apply 共用 do_book，fill_pages 非空）也要过换包暂缓自查（史記按页换问）。"""
    from guji_manager.swap import booktext as B
    monkeypatch.setenv("GUJI_SWAP_HOLD", "")
    monkeypatch.setattr(HL, "lift_preconditions", lambda *a, **k: ["①缺"])
    r = B.do_book(tmp_path, tmp_path, "01", "bk", tmp_path, note="n", push=True, pending=set(), out_dir=tmp_path, fill_pages={5: None})
    assert r["status"] == "blocked" and "缺 1 条" in r["why"]


def test_real_text_cells_counts_unk_marked_real_char(tmp_path, monkeypatch):
    """书文里「真字带 unk 标记」（史記 02 u49392 𨸔）也是真字：换包自查不能因为带 unk 就当它不在真字上而判「不适用」。"""
    import json
    from guji_manager.swap import hold_lift as HL
    tid = "988g3f0wsu"
    d = tmp_path / "Book" / tid[-3] / tid[-2] / tid[-1] / tid / "default"
    d.mkdir(parents=True)
    (d / "02.char.json").write_text(json.dumps({"pages": [{"columns": [{"cells": [
        {"a": "197:6:5b", "c": "𨸔", "u": 49392, "unk": "无法识别"}, {"a": "1:1:1", "c": "□"}, {"a": "1:1:2", "c": "甲", "fig": "f1"}]}]}]}), encoding="utf-8")
    monkeypatch.setenv("GUJI_BOOK_TEXT", str(tmp_path))
    assert HL._real_text_cells(tid, "02") == {"197:6:5b"}


def test_pairs_come_from_dev_and_fail_closed(real, monkeypatch, tmp_path):
    """对拍表运行时从 dev 读：取到按内容用；取不到、表头不对都按缺，不回落包内旧文件。"""
    import subprocess
    from types import SimpleNamespace
    real = HL._latest_pairs.__wrapped__
    monkeypatch.setattr(HL, "PAIRS_CACHE", tmp_path / "c")
    out = {"rc": 0, "text": HL.PAIRS_HEADER + "\t日期\t负责人\n"}
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=out["rc"], stdout=out["text"].encode(), stderr=b"boom"))
    f, err = real()
    assert err is None and f.read_text(encoding="utf-8").startswith(HL.PAIRS_HEADER)
    f.unlink()
    for bad in ({"rc": 1, "text": ""}, {"rc": 0, "text": "<html>"}):
        out.update(bad)
        f, err = real()
        assert f is None and err
    monkeypatch.setattr(HL, "_latest_pairs", lambda: (None, "boom"))
    monkeypatch.setattr(HL, "_na_123", lambda *a: None)
    miss = HL.lift_preconditions("988gtestab", "1", tmp_path, cfg={})
    assert any(m.startswith("③取不到") for m in miss)

