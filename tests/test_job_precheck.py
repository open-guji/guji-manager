"""`guji job precheck`：交单前逐册核生效钉子（册 yaml 压基础配置、与本轮要钉的不一致、全批不一致）。"""
from __future__ import annotations

from pathlib import Path

import pytest

import guji_manager._cv as CV
from guji_manager.jobs import precheck as P


def _ws(tmp_path: Path, defaults: str, vols: dict[str, str]) -> Path:
    (tmp_path / "config").mkdir()
    (tmp_path / "books").mkdir()
    (tmp_path / "config" / "book_defaults.yaml").write_text(defaults, encoding="utf-8")
    for v, body in vols.items():
        (tmp_path / "books" / f"{v}.yaml").write_text(f"id: {v}\nraw_dir: raw/{v}\n" + body, encoding="utf-8")
    return tmp_path


@pytest.fixture
def ws(tmp_path, monkeypatch):
    w = _ws(tmp_path, 'cv_version: "0.7.58"\ncode: 3\nglyph_pin: 24\n',
            {"vol01": "", "vol02": "", "vol03": "glyph_pin: 22\n"})
    monkeypatch.setattr(CV, "book_yaml_path", lambda b, *_: w / "books" / f"{b}.yaml", raising=False)
    monkeypatch.setattr(P, "code_problems", lambda n, ws: [])
    return w


def test_parse_books():
    assert P.parse_books("vol01-vol03,vol07", []) == ["vol01", "vol02", "vol03", "vol07"]
    assert P.parse_books("001-003", []) == ["001", "002", "003"]
    assert P.parse_books("all", ["a", "b"]) == ["a", "b"]


def test_pins_come_with_their_layer(ws):
    p = P.pins_of("vol03")
    assert p["glyph_pin"] == (22, "册 yaml")
    assert p["code"] == (3, "基础配置")
    assert p["cv_version"] == ("0.7.58", "基础配置")


def test_flags_volume_pin_overriding_defaults(ws):
    res = P.check(["vol01", "vol02", "vol03"], {"cv_version": "0.7.58", "code": "k3", "glyph_pin": "g24", "corpus": None})
    msgs = "\n".join(res["problems"])
    assert "vol03：glyph_pin 生效 22（册 yaml），本轮要 24" in msgs
    assert "glyph_pin 全批不一致" in msgs
    assert "cv_version" not in msgs and "code" not in msgs
    assert "22*" in P.render(res)


def test_clean_batch_passes(ws):
    res = P.check(["vol01", "vol02"], {"cv_version": "v0.7.58", "code": 3, "glyph_pin": None, "corpus": None})
    assert res["problems"] == []


def test_missing_yaml_is_a_problem(ws):
    res = P.check(["vol09"], {})
    assert res["problems"] and "vol09：读不了册配置" in res["problems"][0]


def test_code_release_checked_once_per_pinned_k(ws, monkeypatch):
    seen = []
    monkeypatch.setattr(P, "code_problems", lambda n, w: seen.append(n) or [f"没有 k{n}"])
    res = P.check(["vol01", "vol02"], {})
    assert seen == [3] and "没有 k3" in res["problems"]


def test_shows_config_group(ws, monkeypatch):
    """书引了配置组（cv #2064）：表里多一列「配置组」；组层不出钉子，钉子来源照旧。"""
    real = CV.book_config_layers

    def with_group(path, **kw):
        return [("组 wyg@1", {"params": {"row_segment": {"x": 1}}})] + list(real(path, **kw))

    monkeypatch.setattr(CV, "book_config_layers", with_group, raising=False)
    p = P.pins_of("vol01")
    assert p["_group"] == ("wyg@1", "组 wyg@1") and p["code"] == (3, "基础配置")
    res = P.check(["vol01", "vol02"], {"cv_version": "0.7.58", "code": 3, "glyph_pin": None, "corpus": None})
    assert res["problems"] == []
    out = P.render(res)
    assert "配置组" in out.splitlines()[0] and out.splitlines()[1].endswith("\twyg@1")
    monkeypatch.setattr(CV, "book_config_layers", real, raising=False)
    assert P.render(P.check(["vol01"], {})).splitlines()[1].endswith("\t—")


def test_renamed_config_group_warns_not_blocks(ws, monkeypatch):
    """书还引已改名的旧组 wyg@1：precheck 警告改名，不算问题（不拦交单）。"""
    real = CV.book_config_layers

    def with_group(path, **kw):
        return [("组 wyg@1", {})] + list(real(path, **kw))

    monkeypatch.setattr(CV, "book_config_layers", with_group, raising=False)
    res = P.check(["vol01", "vol02"], {"cv_version": "0.7.58", "code": 3, "glyph_pin": None, "corpus": None})
    assert res["problems"] == [] and len(res["warnings"]) == 1 and "wenyuange@1" in res["warnings"][0]
    assert "⚠ 配置组 wyg 已改名 wenyuange" in P.render(res)
    monkeypatch.setattr(CV, "book_config_layers", real, raising=False)
    assert P.check(["vol01"], {})["warnings"] == []


def test_vol_coexist_blocks_precheck(tmp_path, monkeypatch):
    """02.yaml 与 2.yaml 并存且互无 aliases：交单前就报（册名唯一真源整改）。"""
    w = _ws(tmp_path, 'cv_version: "0.7.58"\n', {"02": "", "2": ""})
    monkeypatch.setattr(CV, "books_dir", lambda ws=None: w / "books", raising=False)
    got = P.vol_coexist_problems(w)
    assert len(got) == 1 and "02" in got[0] and "2" in got[0]


def test_vol_coexist_ok_with_alias(tmp_path, monkeypatch):
    w = _ws(tmp_path, 'cv_version: "0.7.58"\n', {"02": "", "2": "aliases: [\"02\"]\n"})
    monkeypatch.setattr(CV, "books_dir", lambda ws=None: w / "books", raising=False)
    assert P.vol_coexist_problems(w) == []
