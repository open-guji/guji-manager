"""配置组共享层 group-<组>（cv 组层，CV0 2026-11-28）：登记、出版布局、禁写、pull 时拉组（不连库）。"""
import pytest
import yaml

from guji_manager.datastore import workcopy
from guji_manager.ops import group_config as gc


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("GUJI_DATA_BRANCH", raising=False)


def _y(p, doc):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    return p


def test_group_ws_is_shared_and_versioned():
    assert workcopy.is_shared_ws("group-wyg")
    assert workcopy.versioned_prefix("group-wyg") == "config/group/"
    assert workcopy.versioned_prefix("pua-wyg") == "config/pua-wyg/"
    assert workcopy.versioned_prefix("988g3f0wsu") is None


def test_parse_and_refs(tmp_path):
    assert gc.parse_ref("wyg@1") == ("wyg", 1) and gc.parse_ref("wyd@v2") == ("wyd", 2)
    for bad in ("wyg", "wyg@0", "W@1"):
        with pytest.raises(SystemExit):
            gc.parse_ref(bad)
    assert gc.config_refs(tmp_path) == []
    _y(tmp_path / "config" / "book_defaults.yaml", {"groups": {"config": "wyg@1", "glyph": ["wyg"]}})
    assert gc.config_refs(tmp_path) == [("wyg", 1)]


def test_build_versions_and_forbidden(tmp_path):
    from guji_manager._cv import central_data_dir
    pytest.importorskip("open_guji_cv.core.book_config").check_group_layer
    ws = gc.workdir("wenyuange")
    src = _y(tmp_path / "wenyuange.yaml", {"expected_cols": 8, "params": {"align_ref": {"coord_dp": True}}})
    f1 = gc.build("wenyuange", src, ws, note="首版")
    f2 = gc.build("wenyuange", src, ws)
    assert (f1.name, f2.name) == ("v1.yaml", "v2.yaml")
    d = yaml.safe_load(f1.read_text(encoding="utf-8"))
    assert d["meta"]["version"] == 1 and d["expected_cols"] == 8
    assert gc.versions(central_data_dir("group-wenyuange")) == [1, 2]
    with pytest.raises(SystemExit):
        gc.build("wenyuange", _y(tmp_path / "bad.yaml", {"corpus": 3}), ws)
    with pytest.raises(SystemExit):
        gc.build("wenyuange", _y(tmp_path / "bad2.yaml", {"params": {"char_decide": {"follow_ref": "a=b"}}}), ws)
    with pytest.raises(SystemExit, match="meta"):
        gc.build("wenyuange", _y(tmp_path / "m.yaml", {"meta": {}, "expected_cols": 8}), ws)


def test_pull_requires_group_copy(tmp_path, monkeypatch):
    """书钉了组：库里没有组 → 报错；有组但没有那一版 → 报错；有 → 记 rev。没钉 → 不拉。"""
    from guji_manager.datastore.materialize import MaterializeError
    wsd = tmp_path / "ws"
    wsd.mkdir()
    (wsd / ".central.json").write_text('{"ws": "988g3f0wsu", "branch": "main"}', encoding="utf-8")
    data = workcopy.data_dir(wsd)
    assert workcopy.refresh_group_configs(None, wsd) == {}
    _y(data / "config" / "book_defaults.yaml", {"groups": {"config": "wyg@1"}})

    def missing(*a, **k):
        raise MaterializeError("没有")
    monkeypatch.setattr(workcopy, "readonly_copy", missing)
    with pytest.raises(SystemExit, match="group publish"):
        workcopy.refresh_group_configs(None, wsd)

    monkeypatch.setattr(workcopy, "readonly_copy", lambda *a, **k: (7, True))
    with pytest.raises(SystemExit, match="没有 v1"):
        workcopy.refresh_group_configs(None, wsd)
    _y(gc.version_file(workcopy.borrowed_root("group-wyg", "main"), 1), {"expected_cols": 8})
    assert workcopy.refresh_group_configs(None, wsd) == {"group-wyg": 7}


def test_pull_named_group_models(tmp_path, monkeypatch):
    """``groups.model`` 点了名的组共用模型：可与配置组不同名，库里没那一套就报错；不带版本的只是登记，不拉。"""
    wsd = tmp_path / "ws"
    wsd.mkdir()
    (wsd / ".central.json").write_text('{"ws": "988g3f0wsu", "branch": "main"}', encoding="utf-8")
    data = workcopy.data_dir(wsd)
    pulled = []
    monkeypatch.setattr(workcopy, "readonly_copy", lambda _s, ws, *a, **k: (pulled.append(ws) or 7, True))
    _y(data / "config" / "book_defaults.yaml", {"groups": {"model": ["ink"]}})
    assert workcopy.refresh_group_configs(None, wsd) == {} and not pulled
    _y(data / "config" / "book_defaults.yaml", {"groups": {"model": ["demo@2"]}})
    with pytest.raises(SystemExit, match="没有这一套"):
        workcopy.refresh_group_configs(None, wsd)
    gc.models_dir(workcopy.borrowed_root("group-demo", "main"), 2).mkdir(parents=True)
    assert workcopy.refresh_group_configs(None, wsd) == {"group-demo": 7}


def test_pull_checks_models_named_by_group_config(tmp_path, monkeypatch):
    """组配置写了 ``shared_models``：书只钉组号，拉取时就核那一套在不在；书点名了同一组就听书的。"""
    wsd = tmp_path / "ws"
    wsd.mkdir()
    (wsd / ".central.json").write_text('{"ws": "988g3f0wsu", "branch": "main"}', encoding="utf-8")
    data = workcopy.data_dir(wsd)
    root = workcopy.borrowed_root("group-demo", "main")
    monkeypatch.setattr(workcopy, "readonly_copy", lambda *a, **k: (7, True))
    _y(gc.version_file(root, 1), {"shared_models": 2})
    _y(data / "config" / "book_defaults.yaml", {"groups": {"config": "demo@1"}})
    with pytest.raises(SystemExit, match="没有这一套"):
        workcopy.refresh_group_configs(None, wsd)
    gc.models_dir(root, 2).mkdir(parents=True)
    assert workcopy.refresh_group_configs(None, wsd) == {"group-demo": 7}
    _y(data / "config" / "book_defaults.yaml", {"groups": {"config": "demo@1", "model": ["demo@3"]}})
    with pytest.raises(SystemExit, match="demo@3"):
        workcopy.refresh_group_configs(None, wsd)


def test_build_models_versions_and_refuses_book_files(tmp_path):
    ws, src = gc.workdir("wenyuange"), tmp_path / "book"
    rel = "config/groups/l2model/jys.json"
    for r in (rel, "config/groups/book_prompt.json"):
        (src / r).parent.mkdir(parents=True, exist_ok=True)
        (src / r).write_bytes(b'{"x":1}')
    d = gc.build_models("wenyuange", src, ws, [rel])
    assert d.name == "v1" and (d / rel).read_bytes() == b'{"x":1}'
    assert gc.build_models("wenyuange", src, ws, [rel]).name == "v2"
    for bad in ("config/groups/book_prompt.json", "config/groups/l2model/../x.json", "config/groups/l2model/none.json"):
        with pytest.raises(SystemExit):
            gc.build_models("wenyuange", src, ws, [bad])


def test_renamed_group_warns_on_pull_and_refuses_publish(tmp_path, monkeypatch, capsys):
    """组改名（2026-11-29）：书引旧名 wyg@1 照样拉，只警告改名；publish 旧名直接拒；新名不警告。"""
    assert gc.rename_warning("wyg", 1) and "wenyuange@1" in gc.rename_warning("wyg", 1)
    assert "wuyingdian" in gc.rename_warning("wyd", 2) and gc.rename_warning("wenyuange", 1) is None
    wsd = tmp_path / "ws"
    wsd.mkdir()
    (wsd / ".central.json").write_text('{"ws": "988g3f0wsu", "branch": "main"}', encoding="utf-8")
    data = workcopy.data_dir(wsd)
    _y(data / "config" / "book_defaults.yaml", {"groups": {"config": "wyg@1", "glyph": ["wyg"]}})
    monkeypatch.setattr(workcopy, "readonly_copy", lambda *a, **k: (7, True))
    _y(gc.version_file(workcopy.borrowed_root("group-wyg", "main"), 1), {"expected_cols": 8})
    assert workcopy.refresh_group_configs(None, wsd) == {"group-wyg": 7}
    err = capsys.readouterr().err
    assert "已改名 wenyuange" in err and "glyphlib" not in err
    _y(data / "config" / "book_defaults.yaml", {"groups": {"config": "wenyuange@1", "glyph": ["wyg"]}})
    _y(gc.version_file(workcopy.borrowed_root("group-wenyuange", "main"), 1), {"expected_cols": 8})
    assert workcopy.refresh_group_configs(None, wsd) == {"group-wenyuange": 7}
    assert "改名" not in capsys.readouterr().err       # 字形组仍写 wyg：不报警
    src = _y(tmp_path / "g.yaml", {"expected_cols": 8})
    with pytest.raises(SystemExit, match="已改名 wuyingdian"):
        gc.build("wyd", src, tmp_path)
    with pytest.raises(SystemExit, match="已改名 wenyuange"):
        gc.publish(None, None, "wyg", src)


def test_pull_refuses_dirty_but_refreshes_readonly_copies(tmp_path, monkeypatch):
    """本书有未推改动时拒绝拉数据目录，但只读副本（配置组等）照样刷新（GM4 12-23，史記 02 借不到 wenyuange@9）。"""
    calls = []
    monkeypatch.setattr(workcopy, "central_marker", lambda ws: {"ws": "w", "branch": "main"})
    monkeypatch.setattr(workcopy, "data_dir", lambda ws: tmp_path / "d")
    monkeypatch.setattr(workcopy, "read_state", lambda d: {"base": {}})
    monkeypatch.setattr(workcopy, "local_changes", lambda ws, g=None: ["02.items.jsonl"])
    monkeypatch.setattr(workcopy, "refresh_corpus_base", lambda *a, **k: None)
    monkeypatch.setattr(workcopy, "refresh_pua_table", lambda *a, **k: None)
    monkeypatch.setattr(workcopy, "refresh_group_configs", lambda *a, **k: calls.append(1) or {"group-wenyuange": 9})
    with pytest.raises(SystemExit) as e:
        workcopy._pull(None, tmp_path)
    assert calls and "只读副本已刷新" in str(e.value) and "group-wenyuange" in str(e.value)
