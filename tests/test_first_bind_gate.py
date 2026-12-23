from types import SimpleNamespace as NS

from guji_manager.uid import first_bind_gate as G


def _cut(chars):
    return NS(cells=[NS(id=k, c=v) for k, v in chars.items()])


def test_suspect_when_rulings_disagree_on_first_page():
    cuts = {5: {"003:5:1:1": "甲", "003:5:1:2": "乙", "003:5:1:3": "丙"}}
    rs = [("003:5:1:1", "乙"), ("003:5:1:2", "丙"), ("003:5:1:3", "丁"), ("003:5:1:9", "戊")]
    assert G.suspect_pages(cuts, rs) == {5: (4, 4)}


def test_not_suspect_when_mostly_same_or_few():
    cuts = {5: {"003:5:1:1": "甲", "003:5:1:2": "乙", "003:5:1:3": "丙", "003:5:1:4": "丁"}}
    assert G.suspect_pages(cuts, [("003:5:1:1", "甲"), ("003:5:1:2", "乙"), ("003:5:1:3", "丁")]) == {}
    assert G.suspect_pages(cuts, [("003:5:1:1", "乙"), ("003:5:1:2", "丙")]) == {}      # 不足 3 条


def test_check_skips_when_off_or_unreadable(monkeypatch):
    fp = {5: _cut({"003:5:1:1": "甲"})}
    monkeypatch.setenv("GUJI_UID_FIRST_BIND_OK", "1")
    assert G.check("003", fp, [("003:5:1:1", "乙")] * 3) == {}
    monkeypatch.delenv("GUJI_UID_FIRST_BIND_OK")
    assert G.check("003", fp, None if False else [("003:5:1:1", "乙"), ("003:5:1:2", "x"), ("003:5:1:3", "y")]) == {5: (3, 3)}
