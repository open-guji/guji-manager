import os

import pytest

from guji_manager import online_lists as OL

_REAL_IDENT = OL.ident


@pytest.fixture(autouse=True)
def _no_db(monkeypatch):
    monkeypatch.setattr(OL, "record_main", lambda *a: None)   # 标 main 记看板要连中心库，测试不连
    monkeypatch.setattr(OL, "push_pack_rate", lambda *a: None)   # 包口径人审率要连库、写 ai-team，测试不碰
    # 60e8fa2 起 ident 不再把 volNN 缺省当殿本：测试里按册给书 id，不靠缺省
    monkeypatch.setattr(OL, "ident", lambda book, ws=None: ("96mid1ogzk", "013") if book == "vol13" else (None, None))


def test_on_promote_skips_non_volume(capsys, monkeypatch):
    called = []
    monkeypatch.setattr(OL.subprocess, "Popen", lambda *a, **k: called.append(a))
    OL.on_promote("not-a-vol", "x", ws="/tmp")
    assert not called and capsys.readouterr().out == ""


def test_on_promote_reports_missing_env(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(OL, "auto_land_held", lambda ws: None)      # 本测试不看暂缓表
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
    assert _REAL_IDENT("bxgb") == ("988g7gsqhd", "001")
    assert _REAL_IDENT("05", "/x/988g3f0wsu-史記") == ("988g3f0wsu", "05")
    assert _REAL_IDENT("vol13") == (None, "013")        # 册 yaml 没写 book_id、工作区也认不出：报缺，不当殿本
    assert _REAL_IDENT("junk") == (None, None)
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
    monkeypatch.setenv("GUJI_BOOK_TEXT", str(tmp_path / "none"))     # 这组测只看条目对账；book-text 跟包另有专测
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


def test_landed_pack_same_path_as_land(tmp_path):
    """landed_pack 不 import land（拆 import 环），路径要与 land.landed_path 一致。"""
    from guji_manager import land
    assert OL.landed_pack("vol13", str(tmp_path)) is None
    f = land.landed_path(tmp_path, "vol13")
    f.parent.mkdir(parents=True)
    f.write_text('{"pack": "p1"}', encoding="utf-8")
    assert OL.landed_pack("vol13", str(tmp_path)) == "p1"
    f.write_text("", encoding="utf-8")                  # 0 字节当没落过
    assert OL.landed_pack("vol13", str(tmp_path)) is None


def test_follow_main_swaps_text_and_reports_gap(capsys, monkeypatch, tmp_path):
    """标 main 后 book-text 没跟上：自动换包；换不了就打 ⚠、写 text_gap.json、退出码 5（12-20 史記 30 册）。"""
    import json as _json
    from guji_manager.swap import main_audit as MA
    ws = tmp_path / "ws"
    ws.mkdir()
    calls = _follow_env(monkeypatch, tmp_path, [{"star": True, "label": "L2", "size": 2}], landed="L2")
    monkeypatch.setenv("GUJI_BOOK_TEXT", str(tmp_path))
    seen = {}
    def _fake(*a, **k):
        seen.update(k)
        return {"status": "synced", "why": "pushed；1 页 100 格"}
    monkeypatch.setattr(MA, "sync_text", _fake)
    assert OL.follow_main("005", str(ws)) == 0 and "对账 synced" in capsys.readouterr().out
    assert seen.get("apply") is False        # 钩子只干跑，不真换
    monkeypatch.setattr(MA, "sync_text", lambda *a, **k: {"status": "blocked", "why": "guard-stop"})
    assert OL.follow_main("005", str(ws)) == 5
    out = capsys.readouterr().out
    assert "⚠ 005: book-text 没跟上 main 包 L2" in out
    assert _json.loads((ws / "reports" / "005" / "_land" / "text_gap.json").read_text())["status"] == "blocked"
    monkeypatch.setattr(MA, "sync_text", lambda *a, **k: {"status": "ok", "why": ""})
    assert OL.follow_main("005", str(ws)) == 0 and not (ws / "reports" / "005" / "_land" / "text_gap.json").exists()


def test_auto_land_hold_table(tmp_path, monkeypatch, capsys):
    """全上古文（GUJI-862）和换包暂停的三史：标 main 不自动 land，即使数据目录里有待审条目文件。"""
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "workspace.yaml").write_text("id: 98y4ks162q\n", encoding="utf-8")
    monkeypatch.delenv("GUJI_AUTO_LAND_HOLD", raising=False)
    monkeypatch.setenv("GUJI_BOOK_TEXT", str(tmp_path / "none"))     # 本机没书文仓：只看暂缓表
    monkeypatch.setenv("GUJI_DATA_TOKEN_PROD", "p")
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "r")
    monkeypatch.setattr(OL, "items_on_site", lambda bid, ch, w: True)
    monkeypatch.setattr(OL, "ident", lambda book, w=None: ("bid0000000", "01"))
    called = []
    monkeypatch.setattr(OL.subprocess, "Popen", lambda *a, **k: called.append(a))
    OL.on_promote("001", "lbl", ws=str(ws))
    assert not called and "暂缓表" in capsys.readouterr().out
    assert OL.auto_land_held(str(ws))
    monkeypatch.setenv("GUJI_AUTO_LAND_HOLD", "-98y4ks162q")
    with pytest.raises(SystemExit):
        OL.auto_land_held(str(ws))
    (ws / "workspace.yaml").write_text("id: 988g25ri0x\n", encoding="utf-8")
    monkeypatch.delenv("GUJI_AUTO_LAND_HOLD")
    assert OL.auto_land_held(str(ws))
    (ws / "workspace.yaml").write_text("id: 96mid1ogzk\n", encoding="utf-8")
    assert OL.auto_land_held(str(ws)) is None


def test_auto_land_held_when_book_not_in_book_text(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "workspace.yaml").write_text("id: 96mid1ogzk\n", encoding="utf-8")
    bt = tmp_path / "bt"
    (bt / "Book").mkdir(parents=True)
    monkeypatch.setenv("GUJI_BOOK_TEXT", str(bt))
    monkeypatch.delenv("GUJI_AUTO_LAND_HOLD", raising=False)
    assert "没发布" in OL.auto_land_held(str(ws))           # 书文仓没这本书：缺省不自动 land
    (bt / "Book" / "g" / "z" / "k" / "96mid1ogzk").mkdir(parents=True)
    assert OL.auto_land_held(str(ws)) is None               # 已在书文仓：照旧
    monkeypatch.setenv("GUJI_BOOK_TEXT", str(tmp_path / "none"))
    assert OL.auto_land_held(str(ws)) is None               # 本机没书文仓：判不了，不拦
