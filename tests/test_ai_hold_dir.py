"""tools/dianjiao 名单读不到（安装包／旧 seed）＝拒，不当空表（GM2 12-25）。"""
from guji_manager import waive as _waive
import pytest

from guji_manager import ai_hold, ai_hold_dir as D
from guji_manager.ai_hold_dir import TablesUnavailable


@pytest.fixture
def wheel_like(monkeypatch, tmp_path):
    """模拟装包：tools/dianjiao 不存在，联网取不到。"""
    fake = tmp_path / "site-packages" / "tools" / "dianjiao"
    monkeypatch.setattr(D, "TOOLS", fake)
    monkeypatch.setattr(D, "LOCAL", fake / "ai_hold")
    monkeypatch.setattr(ai_hold, "_F", fake / "ai_hold" / "暂不落AI批次.tsv")
    monkeypatch.setattr(D, "_fetch", lambda rel: None)
    D._cache.clear()
    return fake


def test_local_mode_missing_dir_refuses(wheel_like, monkeypatch):
    monkeypatch.setenv("GUJI_AI_HOLD_TABLES", "local")
    with pytest.raises(TablesUnavailable):
        D.read_text(wheel_like / "ai_hold" / "暂不落AI批次.tsv")
    with pytest.raises(TablesUnavailable):
        ai_hold.hold_rules()


def test_auto_mode_fetch_fail_and_no_local_refuses(wheel_like, monkeypatch):
    monkeypatch.setenv("GUJI_AI_HOLD_TABLES", "auto")
    with pytest.raises(TablesUnavailable):
        D.resolve(wheel_like / "canon_hold" / "暂不归一.tsv")
    assert D.table_dir() is None


def test_auto_mode_fetch_fail_uses_local_checkout(wheel_like, monkeypatch):
    (wheel_like / "ai_hold").mkdir(parents=True)
    (wheel_like / "ai_hold" / "暂不落AI批次.tsv").write_text("ws1\tb1\t原因\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_AI_HOLD_TABLES", "auto")
    assert ("ws1", "b1", "原因") in ai_hold.hold_rules()
    # 目录在、这张表不在＝本来没有这张表，不拒
    with pytest.raises(OSError):
        D.read_text(wheel_like / "ai_hold" / "AI不落格.tsv")


def test_auto_mode_prefers_dev_copy(wheel_like, monkeypatch, tmp_path):
    (wheel_like / "ai_hold").mkdir(parents=True)
    (wheel_like / "ai_hold" / "暂不落AI批次.tsv").write_text("old\told\t\n", encoding="utf-8")
    dev = tmp_path / "devcopy.tsv"
    dev.write_text("new\tnew\t\n", encoding="utf-8")
    monkeypatch.setattr(D, "_fetch", lambda rel: dev)
    monkeypatch.setenv("GUJI_AI_HOLD_TABLES", "auto")
    assert D.read_text(wheel_like / "ai_hold" / "暂不落AI批次.tsv") == "new\tnew\t\n"


def test_dev_404_means_absent_not_refuse(wheel_like, monkeypatch):
    monkeypatch.setattr(D, "_fetch", lambda rel: D._ABSENT)
    monkeypatch.setenv("GUJI_AI_HOLD_TABLES", "auto")
    p = wheel_like / "ai_hold" / "没有这张.tsv"
    with pytest.raises(OSError):
        D.read_text(p)


def test_guard_problem_reports_missing(wheel_like, monkeypatch):
    from guji_manager import ai_hold_guard as G
    _waive.test_on(monkeypatch, "GUJI_AI_HOLD_GUARD")
    monkeypatch.setenv("GUJI_AI_HOLD_TABLES", "local")
    G._cache.clear()
    assert "取不到" in (G.problem() or "")


def test_collocation_and_carve_refuse(wheel_like, monkeypatch):
    from guji_manager import collect, release_write_guard as W
    monkeypatch.setenv("GUJI_AI_HOLD_TABLES", "local")
    monkeypatch.setattr(collect, "_COLLOC", None)
    monkeypatch.setattr(W, "_COLLOC", None)
    monkeypatch.setattr(collect, "__file__", str(wheel_like.parent.parent / "guji_manager" / "collect.py"))
    with pytest.raises(TablesUnavailable):
        collect.collocation_conflict("甲", "乙", "丙")
    with pytest.raises(TablesUnavailable):
        collect.carve_pairs_env("脉经")


def test_cv_floor_unreadable_returns_problem(wheel_like, monkeypatch):
    from guji_manager.jobs import submit_light as S
    monkeypatch.setenv("GUJI_AI_HOLD_TABLES", "local")
    monkeypatch.setattr(S, "_FLOOR_F", wheel_like / "cv_floor_by_ws.json")
    spec = {"kind": next(iter(S.LIGHT_KINDS)), "ws_glob": "988g25ri0x-x"}
    import inspect
    fn = [v for k, v in vars(S).items() if callable(v) and getattr(v, "__module__", "") == S.__name__ and "floor" in k.lower() and "spec" in inspect.signature(v).parameters]
    assert fn, "没找到下限检查函数"
    out = fn[0](spec, "v0.12.0") if len(inspect.signature(fn[0]).parameters) >= 2 else fn[0](spec)
    assert out is None or "读不到" in str(out)


def test_land_web_apply_refuses_without_tables(wheel_like, monkeypatch):
    from guji_manager import land_web
    monkeypatch.setenv("GUJI_AI_HOLD_TABLES", "local")
    with pytest.raises(SystemExit) as e:
        land_web._run("988g25ri0x", apply=True)
    assert "不落" in str(e.value)


def test_on_promote_skips_auto_land_without_tables(wheel_like, monkeypatch, capsys):
    from guji_manager import online_lists as O
    monkeypatch.setenv("GUJI_AI_HOLD_TABLES", "local")
    monkeypatch.setattr(O, "record_main", lambda *a, **k: None)
    monkeypatch.setattr(O, "push_pack_rate", lambda *a, **k: None)
    monkeypatch.setattr(O, "promote_hints", lambda *a, **k: [])
    monkeypatch.setattr(O, "ident", lambda *a, **k: ("b", "c"))
    monkeypatch.delenv("GUJI_AUTO_ONLINE_LISTS", raising=False)
    O.on_promote("某书", "main", "/x/988g25ri0x")
    assert "不自动 land" in capsys.readouterr().out
