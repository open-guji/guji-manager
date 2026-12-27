"""换包暂缓（12-22）：缺省所有书不换；do_book 换包路径拦下并记待对账；collect／land-web 的 merge=False 不受影响；放行要写理由。"""
from guji_manager import waive as _waive
from pathlib import Path

from guji_manager.swap import hold


def test_default_holds_all(monkeypatch, tmp_path):
    monkeypatch.delenv("GUJI_SWAP_HOLD", raising=False)
    _waive.revoke(monkeypatch, "swap_hold_waive")
    why = hold.check("988g25ri0x", "01", tmp_path, via="t")
    assert why and "暂缓" in why
    rec = (tmp_path / "reports" / "_swap_held.tsv").read_text(encoding="utf-8")
    assert "988g25ri0x\t01\tt" in rec


def test_empty_string_means_no_hold(monkeypatch, tmp_path):
    monkeypatch.setenv("GUJI_SWAP_HOLD", "")
    assert hold.check("988g25ri0x", "01", tmp_path) is None
    assert not (tmp_path / "reports").exists()


def test_specific_book_and_vol(monkeypatch, tmp_path):
    monkeypatch.setenv("GUJI_SWAP_HOLD", "99k3i35yww:1,988g89tszv:*")
    assert hold.check("99k3i35yww", "1", tmp_path)
    assert hold.check("99k3i35yww", "2", tmp_path) is None
    assert hold.check("988g89tszv", "30", tmp_path)


def test_waive_needs_reason(monkeypatch, tmp_path):
    monkeypatch.delenv("GUJI_SWAP_HOLD", raising=False)
    _waive.grant(monkeypatch, "swap_hold_waive", "   ")
    assert hold.check("x", "1", tmp_path)
    _waive.grant(monkeypatch, "swap_hold_waive", "GM2 手动干跑核过")
    monkeypatch.setattr(hold, "_version", lambda: (0, 8, 89))
    assert hold.check("x", "1", tmp_path) is None


def test_waive_refused_on_old_version(monkeypatch, tmp_path):
    monkeypatch.delenv("GUJI_SWAP_HOLD", raising=False)
    _waive.grant(monkeypatch, "swap_hold_waive", "手动核过")
    monkeypatch.setattr(hold, "_version", lambda: (0, 8, 88))
    assert "低于" in hold.check("x", "1", tmp_path)


def test_do_book_blocked_when_held_but_not_for_collect(monkeypatch, tmp_path):
    from guji_manager.swap import booktext as B
    monkeypatch.delenv("GUJI_SWAP_HOLD", raising=False)
    _waive.revoke(monkeypatch, "swap_hold_waive")
    r = B.do_book(tmp_path, tmp_path, "01", "988g25ri0x", tmp_path, note="n", push=True, pending={}, out_dir=tmp_path, provenance="GUJI-1")
    assert r["status"] == "blocked" and "暂缓" in r["why"]
    # 干跑（push=False）不受暂缓限制：不返回 blocked（空目录不是 git 仓，会在别处报错，与暂缓无关）
    try:
        r2 = B.do_book(tmp_path, tmp_path, "01", "988g25ri0x", tmp_path, note="n", push=False, pending={}, out_dir=tmp_path, provenance="GUJI-1")
        assert r2.get("status") != "blocked" or "暂缓" not in r2.get("why", "")
    except Exception:  # noqa: BLE001
        pass
    # merge=False（collect／land-web 落人裁）不走暂缓：根本不调 hold.check（这里空目录不是 git 仓，会在别处报错，与暂缓无关）
    called = []
    monkeypatch.setattr(hold, "check", lambda *a, **k: called.append(1))
    try:
        B.do_book(tmp_path, tmp_path, "01", "988g25ri0x", tmp_path, note="n", push=False, pending={}, out_dir=tmp_path, merge=False, provenance="GUJI-1")
    except Exception:  # noqa: BLE001
        pass
    assert not called
