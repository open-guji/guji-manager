from types import SimpleNamespace as NS

from guji_manager.uid import cli, source
from guji_manager.uid.match import Cell


class _Led:
    def __init__(self, lines):
        self.lines = lines

    def latest(self):
        return {int(d["page"]): d for d in self.lines}


def test_overlay_pack_chars(monkeypatch):
    line = {"page": 3, "map": {"b:3:1:1": 1, "b:3:1:2": 2}, "chars": {"b:3:1:1": "□", "b:3:1:2": "乙"}}
    led = _Led([line])
    cut = NS(stale=None, cells=[Cell("b:3:1:1", None, "甲"), Cell("b:3:1:2", None, "乙")])
    monkeypatch.setattr(source, "from_products", lambda store, book, page: cut)
    monkeypatch.setattr("guji_manager._cv.ProductStore", lambda *a, **k: object(), raising=False)
    assert cli._overlay_pack_chars(led, "b", None) == 1
    assert line["chars"]["b:3:1:1"] == "甲"
    # 格号集合不同（切分变了）→ 不覆盖
    line["chars"]["b:3:1:1"] = "□"
    cut.cells = [Cell("b:3:1:1", None, "甲")]
    assert cli._overlay_pack_chars(led, "b", None) == 0
    assert line["chars"]["b:3:1:1"] == "□"
