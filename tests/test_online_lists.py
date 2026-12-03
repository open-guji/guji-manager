import os

import pytest

from guji_manager import online_lists as OL


@pytest.fixture(autouse=True)
def _no_db(monkeypatch):
    monkeypatch.setattr(OL, "record_main", lambda *a: None)   # 标 main 记看板要连中心库，测试不连
    monkeypatch.setattr(OL, "push_pack_rate", lambda *a: None)   # 包口径人审率要连库、写 ai-team，测试不碰


def test_on_promote_skips_non_volume(capsys, monkeypatch):
    called = []
    monkeypatch.setattr(OL.subprocess, "Popen", lambda *a, **k: called.append(a))
    OL.on_promote("not-a-vol", "x", ws="/tmp")
    assert not called and capsys.readouterr().out == ""


def test_on_promote_reports_missing_env(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("GUJI_DATA_TOKEN_PROD", raising=False)
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "r")
    _landed(tmp_path)
    called = []
    monkeypatch.setattr(OL.subprocess, "Popen", lambda *a, **k: called.append(a))
    OL.on_promote("vol13", "lbl", ws=str(tmp_path))
    out = capsys.readouterr().out
    assert "GUJI_DATA_TOKEN_PROD" in out and not called


def test_on_promote_can_be_disabled(capsys, monkeypatch):
    monkeypatch.setenv("GUJI_AUTO_ONLINE_LISTS", "0")
    OL.on_promote("vol13", "lbl", ws="/tmp")
    assert capsys.readouterr().out == ""


def _landed(tmp_path, book="vol13"):
    d = tmp_path / "reports" / book / "_land"
    d.mkdir(parents=True)
    (d / "landed.json").write_text('{"pack": "old"}', encoding="utf-8")


def test_on_promote_skips_never_landed_book(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GUJI_DATA_TOKEN_PROD", "p")
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "r")
    monkeypatch.delenv("GUJI_AUTO_LAND_FIRST", raising=False)
    called = []
    monkeypatch.setattr(OL.subprocess, "Popen", lambda *a, **k: called.append(a))
    OL.on_promote("vol13", "lbl", ws=str(tmp_path))
    assert not called and "不自动 land" in capsys.readouterr().out
    monkeypatch.setenv("GUJI_AUTO_LAND_FIRST", "1")
    monkeypatch.setenv("GUJI_BOOK_TEXT", str(tmp_path))
    monkeypatch.setenv("GUJI_CV_REPO", str(tmp_path))
    OL.on_promote("vol13", "lbl", ws=str(tmp_path))
    assert called


def test_on_promote_lands_when_items_on_site_without_local_landed(tmp_path, monkeypatch, capsys):
    """本机没 landed.json（上次 land 在别的机器），但数据目录里已有这册待审条目：算上过站，照常自动 land（ZM 12-03 殿本 43 册）。"""
    monkeypatch.setenv("GUJI_DATA_TOKEN_PROD", "p")
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "r")
    monkeypatch.setenv("GUJI_BOOK_TEXT", str(tmp_path))
    monkeypatch.setenv("GUJI_CV_REPO", str(tmp_path))
    monkeypatch.delenv("GUJI_AUTO_LAND_FIRST", raising=False)
    monkeypatch.setattr(OL, "items_on_site", lambda bid, ch, ws: True)
    called = []
    monkeypatch.setattr(OL.subprocess, "Popen", lambda *a, **k: called.append(a))
    OL.on_promote("vol13", "lbl", ws=str(tmp_path))
    assert called and "不自动 land" not in capsys.readouterr().out


def test_items_on_site_reads_data_dir(tmp_path, monkeypatch):
    import sys
    import types
    fake = types.ModuleType("guji_manager.datastore.workcopy")
    fake.data_dir = lambda ws: tmp_path / "data"
    monkeypatch.setitem(sys.modules, "guji_manager.datastore.workcopy", fake)
    assert OL.items_on_site("bid0000000", "13", str(tmp_path)) is False
    p = tmp_path / "data" / "feedback" / "lists" / "pending" / "bid0000000" / "13.items.jsonl"
    p.parent.mkdir(parents=True)
    p.write_text("", encoding="utf-8")
    assert OL.items_on_site("bid0000000", "13", str(tmp_path)) is False          # 空文件不算
    p.write_text('{"id": "pi_1"}\n', encoding="utf-8")
    assert OL.items_on_site("bid0000000", "13", str(tmp_path)) is True
    fake.data_dir = lambda ws: (_ for _ in ()).throw(SystemExit("没有 .central.json"))
    assert OL.items_on_site("bid0000000", "13", str(tmp_path)) is False           # 认不出工作区：当没上过站，不抛


def test_relanding_hint_order():
    h = OL.relanding_hint("43", "96mid1ogzk", "/ws")
    assert h.index("guji uid sync 43") < h.index("guji land 43") and "--apply" in h and "--audit 43" in h


def test_on_promote_starts_detached_job(tmp_path, monkeypatch, capsys):
    _landed(tmp_path)
    monkeypatch.setenv("GUJI_DATA_TOKEN_PROD", "p")
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "r")
    monkeypatch.setenv("GUJI_BOOK_TEXT", str(tmp_path))
    monkeypatch.setenv("GUJI_CV_REPO", str(tmp_path))
    seen = {}
    monkeypatch.setattr(OL.subprocess, "Popen", lambda cmd, **k: seen.update(cmd=cmd, kw=k))
    OL.on_promote("vol13", "lbl", ws=str(tmp_path))
    assert "--vol" in seen["cmd"] and "vol13" in seen["cmd"] and seen["kw"]["start_new_session"] is True
    assert os.path.exists(tmp_path / "reports" / "vol13" / "_publish" / "auto_issue.log")
    assert "后台" in capsys.readouterr().out


def test_on_promote_never_raises(monkeypatch):
    monkeypatch.setenv("GUJI_DATA_TOKEN_PROD", "p")
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "r")
    monkeypatch.setattr(OL.os, "makedirs", lambda *a, **k: (_ for _ in ()).throw(OSError("boom")))
    OL.on_promote("vol13", "lbl", ws="/tmp")


def test_ident_uses_book_config(monkeypatch):
    """11-02 统一册号：书 id、章号按册配置给，不再只认殿本 volNN。"""
    from types import SimpleNamespace

    from guji_manager import _cv
    cfg = {"bxgb": SimpleNamespace(book_id="988g7gsqhd", chapter="001"),
           "05": SimpleNamespace(book_id=None, chapter="05"),
           "vol13": SimpleNamespace(book_id=None, chapter="013"),
           "junk": SimpleNamespace(book_id=None, chapter=None)}
    monkeypatch.setattr(_cv, "volume_of", lambda b: cfg[b], raising=False)
    monkeypatch.setenv("GUJI_WORKSPACE", "/x")       # ident 会 setdefault 工作区；先占住，测完还原
    assert OL.ident("bxgb") == ("988g7gsqhd", "001")
    assert OL.ident("05", "/x/988g3f0wsu-史記") == ("988g3f0wsu", "05")
    assert OL.ident("vol13") == ("96mid1ogzk", "013")
    assert OL.ident("junk") == (None, None)
    assert OL.book_text_dir("/bt", "988g7gsqhd") == "/bt/Book/q/h/d/988g7gsqhd"


def test_guji_cmd_falls_back_without_path(monkeypatch, tmp_path):
    """钩子环境 PATH 上没有 guji 时，不再起一个找不到的命令（QTW 11-07）。"""
    from guji_manager import online_lists as ol
    monkeypatch.delenv("GUJI_BIN", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(ol.sys, "executable", str(tmp_path / "python"))
    cmd = ol._guji_cmd()
    assert cmd[0] == str(tmp_path / "python") and "open_guji_cv.cli_v2" in cmd[-1]
    monkeypatch.setenv("GUJI_BIN", "/x/guji")
    assert ol._guji_cmd() == ["/x/guji"]


def test_cv_repo_env_wins(monkeypatch):
    monkeypatch.setenv("GUJI_CV_REPO", "/x/cv")
    assert OL._cfg()["cv"] == "/x/cv"


def test_cv_repo_derived_from_installed_cv(monkeypatch, tmp_path):
    """没设 GUJI_CV_REPO：取本解释器装的 open_guji_cv 所在仓，不用写死的老路径。"""
    monkeypatch.delenv("GUJI_CV_REPO", raising=False)
    (tmp_path / "open_guji_cv").mkdir()
    (tmp_path / "open_guji_cv" / "__init__.py").write_text("")
    import importlib.util as iu
    class Spec:
        origin = str(tmp_path / "open_guji_cv" / "__init__.py")
    monkeypatch.setattr(iu, "find_spec", lambda name: Spec())
    assert OL._cv_repo() == str(tmp_path)


def _follow_env(monkeypatch, tmp_path, rows, landed=None):
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "r"); monkeypatch.setenv("GUJI_DATA_TOKEN_PROD", "p")
    monkeypatch.setenv("GUJI_BOOK_TEXT", str(tmp_path)); monkeypatch.setenv("GUJI_CV_REPO", str(tmp_path))
    monkeypatch.delenv("GUJI_AUTO_LAND_TEXT", raising=False)
    monkeypatch.setattr(OL, "ident", lambda v, w=None: ("bid0000000", "005"))
    monkeypatch.setattr(OL, "_packs", lambda *a: rows)
    monkeypatch.setattr(OL, "landed_pack", lambda v, w: landed)
    calls = []
    import guji_manager.uid.promote as UP
    monkeypatch.setattr(UP, "sync", lambda v, label, ws, **k: (calls.append(["uid-sync", v, label]), {"status": "synced"})[1])
    class R:
        returncode = 0
    monkeypatch.setattr(OL.subprocess, "run", lambda cmd, **k: (calls.append(cmd), R())[1])
    return calls


def test_follow_main_lands_instead_of_republish(capsys, monkeypatch, tmp_path):
    """新 main 包没对过：取包再 guji land --apply；不再调 republish／proof_cycle。"""
    calls = _follow_env(monkeypatch, tmp_path, [{"star": True, "label": "L2", "size": 2}], landed="L1")
    assert OL.follow_main("005", "/tmp/ws") == 0
    flat = [" ".join(map(str, c)) for c in calls]
    assert any("pack fetch 005 --label L2" in f for f in flat)
    land = [c for c in calls if "land" in c]
    assert land and "--apply" in land[0] and "--text-id" in land[0] and "bid0000000" in land[0] and "--text-apply" not in land[0]
    assert calls.index(["uid-sync", "005", "L2"]) < calls.index(land[0])        # 先按新 main 入账再 land（ZM 12-03）
    assert not any("republish" in f or "proof_cycle" in f or "proofing-sync" in f for f in flat)


def test_follow_main_skips_when_already_landed(capsys, monkeypatch, tmp_path):
    calls = _follow_env(monkeypatch, tmp_path, [{"star": True, "label": "L2", "size": 2}], landed="L2")
    assert OL.follow_main("005", "/tmp/ws") == 0
    assert not calls and "已对到 main" in capsys.readouterr().out


def test_follow_main_text_apply_opt_in(monkeypatch, tmp_path):
    calls = _follow_env(monkeypatch, tmp_path, [{"star": True, "label": "L2", "size": 2}])
    monkeypatch.setenv("GUJI_AUTO_LAND_TEXT", "1")
    assert OL.follow_main("005", "/tmp/ws") == 0
    land = [c for c in calls if "land" in c][0]
    assert "--text-apply" in land and "--book-text" in land


def test_follow_main_blocked_not_retried(capsys, monkeypatch, tmp_path):
    calls = _follow_env(monkeypatch, tmp_path, [{"star": True, "label": "L2", "size": 2}])
    class R4:
        returncode = 4
    monkeypatch.setattr(OL.subprocess, "run", lambda cmd, **k: (calls.append(cmd), R4() if "land" in cmd else type("R", (), {"returncode": 0})())[1])
    assert OL.follow_main("005", "/tmp/ws") == 4
    assert sum("land" in c for c in calls) == 1 and "guji collect" in capsys.readouterr().out


def test_follow_main_no_star_pack(capsys, monkeypatch, tmp_path):
    _follow_env(monkeypatch, tmp_path, [{"star": False, "label": "x", "size": 1}])
    assert OL.follow_main("005", "/tmp/ws") == 1
