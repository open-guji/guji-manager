"""书 id 硬校验（GM 痛点 #2：书 id／工作区 id／册名不能混用）。"""
import pytest

from guji_manager import textid as T
from guji_manager.review import pending_items as P


def test_is_text_id():
    assert T.is_text_id("995ejelvk0") and T.is_text_id("96mid1ogzk")
    for bad in ("siku-zongmu", "mai-jing", "mai", "vol04", "02", "995EJELVK0", "995ejelvk0x", "", None, 123):
        assert not T.is_text_id(bad), bad


def test_require_text_id_messages():
    assert T.require_text_id("995ejelvk0") == "995ejelvk0"
    with pytest.raises(SystemExit) as e:
        T.require_text_id("siku-zongmu", what="--text-id")
    assert "96mid1ogzk" in str(e.value) and "工作区 id" in str(e.value)
    with pytest.raises(SystemExit) as e:
        T.require_text_id("vol04")
    assert "册名" in str(e.value)
    with pytest.raises(ValueError):
        T.check_text_id("x")


def test_item_store_open_refuses_ws_id(tmp_path):
    with pytest.raises(ValueError):
        P.ItemStore.open(tmp_path, "siku-zongmu", "01")
    P.ItemStore.open(tmp_path, "96mid1ogzk", "01")


def test_land_web_run_refuses_ws_id(tmp_path):
    from guji_manager import land_web as L
    with pytest.raises(SystemExit):
        L.run("siku-zongmu", root=tmp_path)


def test_collect_default_text_id_validates(tmp_path):
    from guji_manager.collect import default_text_id
    (tmp_path / "workspace.yaml").write_text("text_id: siku-zongmu\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        default_text_id(tmp_path)
