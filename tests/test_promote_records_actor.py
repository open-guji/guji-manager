"""标 main：非正式版 cv 靠 --why 放行时，指针里要有理由和操作人（GM2 12-28：宋书 25 开发版 cv 标 main 查不出谁标的）。"""
import json

import pytest

from guji_manager.datastore import packs as P


def _fake(monkeypatch, ver):
    put = {}

    def call(src, method, path, data=None, raw=False, **k):
        if method == "GET":
            return json.dumps({"cv_version": ver}).encode()
        put["path"], put["rec"] = path, json.loads(data.decode())
        return b""
    monkeypatch.setattr(P, "_call", call)
    monkeypatch.setattr(P, "_client", lambda: object())
    monkeypatch.setattr(P, "_ws_name", lambda: "wsx")
    monkeypatch.setattr(P, "_bucket", lambda s: "main")
    monkeypatch.setattr(P, "_same_as_main", lambda *a, **k: None)
    monkeypatch.setattr(P, "_side_purpose", lambda *a, **k: None)
    return put


def test_nonformal_cv_needs_why_and_records_actor(monkeypatch, capsys):
    put = _fake(monkeypatch, "0.12.51.dev4+gabc")
    monkeypatch.setenv("GUJI_ACTOR", "宋书线")
    with pytest.raises(ValueError):
        P.promote("25", "lab", why=None)
    P.promote("25", "lab", why="首发前按页重跑")
    assert put["rec"]["cv_override"] == "首发前按页重跑" and put["rec"]["by"] == "宋书线" and put["rec"]["cv_version"].startswith("0.12.51.dev")
    assert "非正式版 cv" in capsys.readouterr().err
