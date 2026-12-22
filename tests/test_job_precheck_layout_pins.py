"""交单预检：页钉位改了而格位表没重生成（`jobs/layout_pins_check.py`）。数据全在 tmp 里现造。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import guji_manager._cv as CV
from guji_manager.jobs import layout_pins_check as L
from guji_manager.jobs import precheck as P


def _col(no, s):
    return {"no": no, "runs": [{"t": "text", "start": 0, "s": s}]}


@pytest.fixture
def env(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    (ws / "books").mkdir(parents=True)
    (ws / "config").mkdir()
    (ws / "config" / "book_defaults.yaml").write_text('cv_version: "0.12.3"\n', encoding="utf-8")
    (ws / "books" / "23.yaml").write_text(
        "id: '23'\nraw_dir: raw/23\nparams:\n  row_segment:\n    layout_prior: corpus/daizhige/layout_slots.jsonl\n", encoding="utf-8")
    (ws / "books" / "24.yaml").write_text("id: '24'\nraw_dir: raw/24\n", encoding="utf-8")      # 没开 layout_prior
    cd = tmp_path / "corpus"
    (cd / "daizhige").mkdir(parents=True)
    rec = {"id": "0250-0008", "cols": [_col(i, "天地人"[: i % 3 + 1]) for i in range(16)]}
    (cd / "daizhige" / "0250.jsonl").write_text(json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")
    pins = [{"book": "23", "page": 5, "head": "0250-0008 250-2a h0"}, {"book": "24", "page": 5, "head": "0250-0008 250-2a h0"}]
    (cd / "page_pins.jsonl").write_text("\n".join(json.dumps(p) for p in pins) + "\n", encoding="utf-8")
    (cd / "daizhige" / "layout_slots.jsonl").write_text("", encoding="utf-8")
    monkeypatch.setattr(CV, "book_yaml_path", lambda b, *_: ws / "books" / f"{b}.yaml", raising=False)
    monkeypatch.setattr(CV, "corpus_dir", lambda w=None: cd, raising=False)
    return ws, cd


def _write_meta(cd, vol="23"):
    meta = {"pins_sha": {vol: L.pins_sha(vol, cd / "page_pins.jsonl")}}
    (cd / "daizhige" / L.META_NAME).write_text(json.dumps(meta), encoding="utf-8")


def test_no_check_when_layout_prior_off_or_no_pins(env):
    ws, cd = env
    assert L.check_book("24", ws) == ([], [])             # 没开 layout_prior
    assert L.check_book("99", ws)[0] == []                # 钉位表里没有这册


def test_consistent_meta_passes(env):
    ws, cd = env
    _write_meta(cd)
    assert L.check_book("23", ws) == ([], [])


def test_pins_changed_after_generation_is_a_problem(env):
    ws, cd = env
    _write_meta(cd)
    p = cd / "page_pins.jsonl"
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
    rows[0]["row_offset"] = 1
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    problems, warnings = L.check_book("23", ws)
    assert len(problems) == 1 and "page_pins 与生成格位表时不一致" in problems[0] and not warnings
    # 别的册（24）的钉位改动不影响 23
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
    rows[0].pop("row_offset")
    rows[1]["row_offset"] = 1
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    assert L.check_book("23", ws) == ([], [])


def test_old_table_without_meta_only_warns_and_names_stale_offset_pages(env):
    ws, cd = env
    p = cd / "page_pins.jsonl"
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
    rows[0]["row_offset"] = 1                             # 表是空的（没按偏移生成）→ p5 过期
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    problems, warnings = L.check_book("23", ws)
    assert problems == [] and len(warnings) == 1 and "没有生成记录" in warnings[0] and "p5" in warnings[0]


def test_precheck_check_wires_it_in(env, monkeypatch):
    ws, cd = env
    monkeypatch.setattr(P, "code_problems", lambda n, w: [])
    _write_meta(cd)
    p = cd / "page_pins.jsonl"
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
    rows[0]["row_offset"] = 1
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    res = P.check(["23"], {"cv_version": None, "code": None, "glyph_pin": None, "corpus": None}, ws)
    assert any("page_pins 与生成格位表时不一致" in x for x in res["problems"])


def test_pins_parsed_once_per_batch_and_no_source_read_without_row_offset(env, monkeypatch):
    ws, cd = env
    (ws / "books" / "25.yaml").write_text(
        "id: '25'\nraw_dir: raw/25\nparams:\n  row_segment:\n    layout_prior: corpus/daizhige/layout_slots.jsonl\n", encoding="utf-8")
    p = cd / "page_pins.jsonl"
    p.write_text(p.read_text(encoding="utf-8") + json.dumps({"book": "25", "page": 5, "head": "0250-0008 250-2a h0"}) + "\n",
                 encoding="utf-8")

    def boom(*a, **k):
        raise AssertionError("没有 row_offset≠0 的册不该读 daizhige 源")
    monkeypatch.setattr(L, "_records", boom)
    L._pins_by_vol.cache_clear()
    for b in ("23", "24", "25", "23", "25"):
        problems, warnings = L.check_book(b, ws)
        assert problems == [] and warnings == []
    assert L._pins_by_vol.cache_info().misses == 1          # 整批只解析一遍钉位表


def test_source_files_read_only_for_offset_pages(env, monkeypatch):
    ws, cd = env
    p = cd / "page_pins.jsonl"
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
    rows[0]["row_offset"] = 1
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    for n in ("0100", "0300"):                                                       # 次序上紧邻的前后文件：会读
        (cd / "daizhige" / f"{n}.jsonl").write_text(json.dumps({"id": f"{n}-0001", "cols": []}) + "\n", encoding="utf-8")
    for n in ("0001", "0999"):                                                       # 不相邻的无关文件：读了会炸
        (cd / "daizhige" / f"{n}.jsonl").write_text("this is not json\n", encoding="utf-8")
    seen = []
    orig = L._records
    monkeypatch.setattr(L, "_records", lambda path, mt: (seen.append(Path(path).name), orig(path, mt))[1])
    problems, warnings = L.check_book("23", ws)
    assert problems == [] and warnings and "p5" in warnings[0]
    assert sorted(seen) == ["0100.jsonl", "0250.jsonl", "0300.jsonl"]


def test_page_map_not_off_means_table_unread_so_no_check(env, monkeypatch):
    """page_map≠off（文渊阁组 wenyuange@25 是 pins）时 cv 把 layout_prior 置空、表没人读：预检不警告不拦。"""
    ws, cd = env
    meta = {"pins_sha": {"23": "0000000000000000"}}                   # 故意对不上
    (cd / "daizhige" / L.META_NAME).write_text(json.dumps(meta), encoding="utf-8")
    assert L.check_book("23", ws)[0] != []                            # page_map=off：会拦
    monkeypatch.setattr(CV, "book_config_layers", lambda p: [
        ("组 wenyuange@25", {"params": {"row_segment": {"page_map": "pins", "page_map_pins": "page_pins.jsonl"}}}),
        ("册 yaml", {"params": {"row_segment": {"layout_prior": "corpus/daizhige/layout_slots.jsonl"}}})], raising=False)
    assert L.check_book("23", ws) == ([], [])                         # page_map=pins：表不读，不查


def test_old_cv_without_new_names_skips_stale_listing(env, monkeypatch):
    """装的 cv 没有 shifted_pin_rows／daizhige_load_records 登记（旧 cv）：老表补查跳过，只给警告，不报错挡交单。"""
    ws, cd = env
    p = cd / "page_pins.jsonl"
    p.write_text(json.dumps({"book": "23", "page": 5, "head": "0250-0008 250-2a h0", "row_offset": 1}) + "\n", encoding="utf-8")
    monkeypatch.setitem(CV._FALLBACK, "row_segment_pagemap_mod", ("steps.no_such_module_in_old_cv", None))
    problems, warns = L.check_book("23", ws)
    assert problems == []
    assert not any("读不了" in w or "没做成" in w for w in warns), warns
