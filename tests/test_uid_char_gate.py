from types import SimpleNamespace as N
from guji_manager.uid import char_gate as G


def _cut(chars):
    return N(cells=[N(id=f"1:1:{i}", c=c) for i, c in enumerate(chars)])


def _line(n, new=()):
    return {"page": 1, "map": {f"1:1:{i}": 100 + i for i in range(n)}, "lineage": [{"u": 100 + i, "new": True} for i in new]}


def test_shifted_page_rejected():
    txt = "天地玄黄宇宙洪荒日月盈昃"
    old = {100 + i: c for i, c in enumerate(txt)}
    shifted = txt[1:] + "辰"           # 整页错一格
    assert G.bad_page(_line(12), _cut(shifted), old)


def test_normal_reread_passes(monkeypatch):
    txt = "天地玄黄宇宙洪荒日月盈昃" * 3
    old = {100 + i: c for i, c in enumerate(txt)}
    new = list(txt); new[3] = "苗"
    assert G.bad_page(_line(len(txt)), _cut(new), old) is None


def test_fresh_and_blank_not_counted():
    old = {100 + i: "天" for i in range(12)}
    assert G.bad_page(_line(12, new=range(12)), _cut("地" * 12), old) is None
    assert G.bad_page(_line(12), _cut([""] * 12), old) is None


def test_env_waiver(monkeypatch):
    old = {100 + i: "天" for i in range(12)}
    monkeypatch.setenv("GUJI_UID_CHAR_OK", "1"); monkeypatch.setenv("GUJI_UID_CHAR_WHY", "核过图")
    assert G.bad_page(_line(12), _cut("地" * 12), old) is None
    monkeypatch.setenv("GUJI_UID_CHAR_GATE", "0"); monkeypatch.delenv("GUJI_UID_CHAR_OK")
    assert G.bad_page(_line(12), _cut("地" * 12), old) is None
