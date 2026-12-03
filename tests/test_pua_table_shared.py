"""PUA 码表共享层 pua-wyg：出版布局、旧版本不可改、按钉读、没钉读本书（不连库）。"""
import json

import pytest

from guji_manager.datastore import workcopy
from guji_manager.ops import pua_table as pt


def _jsonl(path, rows):
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return path


ROWS = [{"code": "daizhige:U+EAA0", "verdict": "char", "char": "乖"},
        {"code": "daizhige:U+EAA1", "verdict": "pending"}]


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("GUJI_DATA_BRANCH", raising=False)


def test_parse_pin():
    assert pt.parse_pin(None) is None and pt.parse_pin("v3") == 3 and pt.parse_pin(2) == 2
    with pytest.raises(ValueError):
        pt.parse_pin("x")


def test_shared_name_registered():
    assert workcopy.is_shared_ws("pua-wyg") and "pua-wyg" in workcopy.VERSIONED_SHARED


def test_build_versions_and_read(tmp_path):
    """v1 出在旧名 pua-wyg；v2 起出在 pua-wenyuange，号接着排；旧名只收 v1（GM2 规则 11-29）。"""
    from guji_manager._cv import central_data_dir
    ws = pt.workdir()
    src = _jsonl(tmp_path / "t.jsonl", ROWS)
    d1 = pt.build(src, ws, note="v1")
    with pytest.raises(SystemExit, match="pua-wenyuange"):
        pt.build(src, ws, note="v2 推进旧名")                     # 旧工作区冻结：v2 不许进
    ws2 = pt.workdir(ws=pt.PUA_WS_V2)
    d2 = pt.build(src, ws2, note="v2")
    d3 = pt.build(src, ws2, note="v3")
    assert (d1.name, d2.name, d3.name) == ("v1", "v2", "v3")
    assert d2.parent.as_posix().endswith("config/pua-wenyuange")
    data = central_data_dir(pt.PUA_WS)
    data2 = central_data_dir(pt.PUA_WS_V2)
    assert pt.versions(data) == [1] and pt.versions(data2, pt.PUA_WS_V2) == [2, 3]
    assert set(pt.read_rows(1, data)) == {r["code"] for r in ROWS}
    assert set(pt.read_rows(3, data2)) == {r["code"] for r in ROWS}
    (d1 / pt.TABLE_FILE).write_text("{}\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="sha256"):
        pt.read_rows(1, data)
    with pytest.raises(SystemExit, match="没有 v9"):
        pt.read_rows(9, data2)


def test_pua_ws_rule_matches_cv():
    assert [pt.pua_ws(n) for n in (1, 2, 5)] == ["pua-wyg", "pua-wenyuange", "pua-wenyuange"]
    assert pt.pua_dir(2) == "config/pua-wenyuange"
    cv = pytest.importorskip("open_guji_cv.core.pua_table_pin")
    if hasattr(cv, "pua_ws"):                                       # cv #2150 起：两边同一规则
        assert all(cv.pua_ws(n) == pt.pua_ws(n) for n in range(1, 6))
        assert all(cv.pua_dir(n) == pt.pua_dir(n) for n in range(1, 6))
    with pytest.raises(ValueError):
        pt.pua_ws(0)


def test_shared_v2_registered():
    assert workcopy.is_shared_ws("pua-wenyuange")
    assert workcopy.versioned_prefix("pua-wenyuange") == "config/pua-wenyuange/"


def test_refresh_pulls_workspace_by_pin(tmp_path, monkeypatch):
    wsd = tmp_path / "ws"
    wsd.mkdir()
    (wsd / ".central.json").write_text('{"ws": "988g3f0wsu", "branch": "main"}', encoding="utf-8")
    data = workcopy.data_dir(wsd)
    (data / "config").mkdir(parents=True)
    (data / "books").mkdir()
    seen = []
    monkeypatch.setattr(workcopy, "readonly_copy",
                        lambda src, ws, br, pre, **k: seen.append((ws, pre)) or (len(seen), True))
    assert workcopy.refresh_pua_table(None, wsd) is None and seen == []
    (data / "config" / "book_defaults.yaml").write_text("pua_table_pin: 1\n", encoding="utf-8")
    workcopy.refresh_pua_table(None, wsd)
    assert seen == [("pua-wyg", ("config/pua-wyg/",))]
    seen.clear()
    (data / "books" / "vol02.yaml").write_text("pua_table_pin: v2\n", encoding="utf-8")
    workcopy.refresh_pua_table(None, wsd)
    assert seen == [("pua-wyg", ("config/pua-wyg/",)), ("pua-wenyuange", ("config/pua-wenyuange/",))]


def test_build_rejects_bad_tables(tmp_path):
    ws = pt.workdir()
    _jsonl(tmp_path / "dup.jsonl", ROWS + ROWS[:1])
    with pytest.raises(SystemExit, match="重复"):
        pt.build(tmp_path / "dup.jsonl", ws)
    (tmp_path / "e.jsonl").write_text("\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="空表"):
        pt.build(tmp_path / "e.jsonl", ws)


def test_pins_in(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "books").mkdir()
    (tmp_path / "config" / "book_defaults.yaml").write_text("pua_table_pin: v2\n", encoding="utf-8")
    (tmp_path / "books" / "a.yaml").write_text("id: a\n", encoding="utf-8")
    assert pt.pins_in(tmp_path) == {2}


def test_reasons_load_pua_table_pinned_and_unpinned(tmp_path):
    from guji_manager._cv import borrowed_root
    from guji_manager.review.reasons import load_pua_table
    root = tmp_path / "book"
    (root / "config" / "pua").mkdir(parents=True)
    _jsonl(root / "config" / "pua" / "pua_table.jsonl", [{"code": "daizhige:U+0001", "verdict": "char"}])
    assert set(load_pua_table(root)) == {"daizhige:U+0001"}           # 没钉：读本书
    br = borrowed_root(pt.PUA_WS)
    d = pt.version_dir(br, 1)
    d.mkdir(parents=True)
    raw = "\n".join(json.dumps(r, ensure_ascii=False) for r in ROWS).encode()
    (d / pt.TABLE_FILE).write_bytes(raw)
    (d / pt.MANIFEST_FILE).write_text(json.dumps({"sha256": pt._sha(raw)}), encoding="utf-8")
    assert set(load_pua_table(root, pin=1)) == {r["code"] for r in ROWS}
    (root / "config" / "book_defaults.yaml").write_text("pua_table_pin: 1\n", encoding="utf-8")
    assert set(load_pua_table(root)) == {r["code"] for r in ROWS}      # book_defaults 钉了：读共享层
    (root / "config" / "book_defaults.yaml").write_text("pua_table_pin: 7\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        load_pua_table(root)                                           # 钉了没有的版本：报错不读空表
