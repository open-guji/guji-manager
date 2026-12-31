"""2e 迁入 3d（3a 判字 → 重放 char_decide → 3b/3c 标点专名 → 3d 出 v0.1 + 4a 首发剩余待审）回归测试。"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import pytest

from guji_manager import near_wenyi as NW
from guji_manager import online_lists as OL
from guji_manager import steps
from guji_manager import text_sample as TS
from guji_manager import wenyi_batch as WB
from guji_manager.launch import staging as ST
from guji_manager.launch import v01 as V


def _sample_char_doc(chapter: str = "01") -> dict:
    return {
        "schema": "guji-char/0.2",
        "version": "0.1.0",
        "chapter": chapter,
        "pages": [
            {
                "page": 1,
                "columns": [
                    {
                        "col": 1,
                        "cells": [
                            {"a": "1:1:1", "u": 101, "c": "子"},
                            {"a": "1:1:2", "u": 102, "c": "曰"},
                            {"a": "1:1:3", "u": 103, "c": "學"},
                            {"a": "1:1:4", "u": 104, "c": "而"},
                        ],
                    }
                ],
            }
        ],
    }


def _sample_punct_doc() -> dict:
    return {
        "schema": "guji-punct/0.4",
        "version": "0.1.0",
        "punctuations": [
            {"u": 102, "mark": "：", "pos": "after", "kind": "point"},
            {"u": 104, "mark": "。", "pos": "after", "kind": "point"},
        ],
    }


def _sample_entity_doc() -> dict:
    return {
        "schema": "guji-entity/0.4",
        "version": "0.1.0",
        "entities": [
            {
                "u_start": 101,
                "u_end": 101,
                "text": "子",
                "type": "person",
                "status": "new_candidate",
            }
        ],
    }


# ---------------------------------------------------------------------------
# 1. staging.py: umap_from_char & write_staging_meta + text_sample 兼容
# ---------------------------------------------------------------------------

def test_staging_meta_and_text_sample_compat(tmp_path: Path):
    char_doc = _sample_char_doc("01")
    st_dir = tmp_path / "reports" / "01" / "_staging"
    st_dir.mkdir(parents=True)
    (st_dir / "01.char.json").write_text(json.dumps(char_doc, ensure_ascii=False), encoding="utf-8")
    (st_dir / "01.punct.json").write_text(json.dumps(_sample_punct_doc(), ensure_ascii=False), encoding="utf-8")
    (st_dir / "01.entity.json").write_text(json.dumps(_sample_entity_doc(), ensure_ascii=False), encoding="utf-8")

    meta = ST.write_staging_meta(st_dir, "01", char_doc, book="01", label="p2d", text_id="1234567890", title="卷一")
    assert meta["cells_with_u"] == 4
    assert meta["pages"] == 1
    assert json.loads((st_dir / "umap.json").read_text(encoding="utf-8")) == {
        "1:1:1": 101, "1:1:2": 102, "1:1:3": 103, "1:1:4": 104,
    }
    idx = json.loads((st_dir / "index.json").read_text(encoding="utf-8"))
    assert idx["staging"] is True
    assert idx["chapters"][0]["punct_file"] == "01.punct.json"

    # text_sample._load 可直接读 staging 目录（不需要落 book-text）
    paths = TS._load(st_dir, "01")
    assert paths["char"] == st_dir / "01.char.json"
    assert paths["punct"] == st_dir / "01.punct.json"
    assert paths["entity"] == st_dir / "01.entity.json"
    loaded_char = TS._read(paths["char"])
    loaded_punct = TS._read(paths["punct"])
    loaded_entity = TS._read(paths["entity"])
    assert TS.check_punct(loaded_char, loaded_punct, loaded_entity) == []
    assert TS.check_entity(loaded_char, loaded_entity) == []


# ---------------------------------------------------------------------------
# 2. online_lists: chapter_in_book_text 与 on_promote 未过 3d 守门
# ---------------------------------------------------------------------------

def test_chapter_in_book_text(tmp_path: Path):
    bid = "98y4ks162q"
    # 没有 Book/ 目录 → None（不据此拦）
    assert OL.chapter_in_book_text(str(tmp_path), bid, "01") is None

    bt_book = Path(OL.book_text_dir(str(tmp_path), bid)) / "default"
    (tmp_path / "Book").mkdir()
    # Book/ 在但书目录或章不在 → False
    assert OL.chapter_in_book_text(str(tmp_path), bid, "01") is False

    bt_book.mkdir(parents=True)
    assert OL.chapter_in_book_text(str(tmp_path), bid, "01") is False

    # 写了 01.char.json → 1 / 01 / 001 都认已入库
    (bt_book / "01.char.json").write_text("{}", encoding="utf-8")
    assert OL.chapter_in_book_text(str(tmp_path), bid, "01") is True
    assert OL.chapter_in_book_text(str(tmp_path), bid, "1") is True
    assert OL.chapter_in_book_text(str(tmp_path), bid, "001") is True
    assert OL.chapter_in_book_text(str(tmp_path), bid, "02") is False


def test_on_promote_skips_unpublished_chapter_until_3d(tmp_path: Path, monkeypatch, capsys):
    bid = "98y4ks162q"
    bt = tmp_path / "bt"
    bt_def = Path(OL.book_text_dir(str(bt), bid)) / "default"
    bt_def.mkdir(parents=True)
    ws = tmp_path / "ws"
    ws.mkdir()

    monkeypatch.setenv("GUJI_BOOK_TEXT", str(bt))
    monkeypatch.setenv("GUJI_AUTO_ONLINE_LISTS", "1")
    monkeypatch.setenv("GUJI_DATA_TOKEN_PROD", "tok_prod")
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "tok_read")
    monkeypatch.delenv("GUJI_AUTO_LAND_FIRST", raising=False)
    monkeypatch.setattr(OL, "record_main", lambda *a, **k: None)
    monkeypatch.setattr(OL, "push_pack_rate", lambda *a, **k: None)
    monkeypatch.setattr(OL, "promote_hints", lambda *a, **k: [])
    monkeypatch.setattr(OL, "ident", lambda book, ws=None: (bid, "01"))
    monkeypatch.setattr(OL, "auto_land_held", lambda ws: None)
    monkeypatch.setattr(OL, "landed_pack", lambda book, ws: "p_prev")
    monkeypatch.setattr(OL, "items_on_site", lambda bid, ch, ws: True)
    import guji_manager.ai_hold_dir as ahd
    monkeypatch.setattr(ahd, "require", lambda: None)

    spawned = []
    monkeypatch.setattr(OL.subprocess, "Popen", lambda cmd, **kw: spawned.append(cmd))

    # 2d/3a 阶段：book-text 里还没有 01.char.json → 标 main 不自动触发 land
    OL.on_promote("01", "p2d", str(ws))
    assert spawned == []
    assert "还没进 book-text" in capsys.readouterr().out

    # 3d 落了 01.char.json 后：标 main 恢复自动触发 land
    (bt_def / "01.char.json").write_text("{}", encoding="utf-8")
    OL.on_promote("01", "p3d", str(ws))
    assert len(spawned) == 1
    assert "--vol" in spawned[0] and "01" in spawned[0]


# ---------------------------------------------------------------------------
# 3. near_wenyi: pack_pending_doc & cmd_scan --from-pack（零 D1 查询）
# ---------------------------------------------------------------------------

def _make_fake_pack(products: Path, vol: str) -> None:
    cd = products / vol / "char_decide"
    gm = products / vol / "glyph_match"
    ar = products / vol / "align_ref"
    for d in (cd, gm, ar):
        d.mkdir(parents=True)

    cd_doc = {
        "char_decide": {
            "columns": [
                {
                    "col": 1,
                    "chars": [
                        # 1) 应挑出：日/曰 形近待审
                        {
                            "id": f"{vol}:1:1:1",
                            "char": "日",
                            "admit": False,
                            "pending_reason": "near_form_guard",
                            "evidence": {"group": "ri_yue"},
                        },
                        # 2) 硬拦：带 iron_near_pair 标记
                        {
                            "id": f"{vol}:1:1:2",
                            "char": "日",
                            "admit": False,
                            "pending_reason": "near_form_guard",
                            "evidence": {"iron_near_pair": True},
                        },
                        # 3) 已放行：不应出现在待审单
                        {
                            "id": f"{vol}:1:1:3",
                            "char": "學",
                            "admit": True,
                        },
                    ],
                }
            ]
        }
    }
    gm_doc = {
        "glyph_match": {
            "columns": [
                {
                    "col": 1,
                    "chars": [
                        {"id": f"{vol}:1:1:1", "candidates": [{"char": "日", "score": 0.91}, {"char": "曰", "score": 0.88}]},
                        {"id": f"{vol}:1:1:2", "candidates": [{"char": "日", "score": 0.90}, {"char": "曰", "score": 0.87}]},
                    ],
                }
            ]
        }
    }
    ar_doc = {
        "align_ref": {
            "anchored": True,
            "chars": [
                {"id": f"{vol}:1:1:1", "align_char": "曰"},
                {"id": f"{vol}:1:1:2", "align_char": "曰"},
            ],
        }
    }
    (cd / "p0001.json").write_text(json.dumps(cd_doc, ensure_ascii=False), encoding="utf-8")
    (gm / "p0001.json").write_text(json.dumps(gm_doc, ensure_ascii=False), encoding="utf-8")
    (ar / "p0001.json").write_text(json.dumps(ar_doc, ensure_ascii=False), encoding="utf-8")


def test_near_wenyi_pack_pending_doc_and_scan_from_pack(tmp_path: Path, monkeypatch, capsys):
    products = tmp_path / "products"
    _make_fake_pack(products, "01")
    umap = {"1:1:1": 501, "1:1:2": 502, "1:1:3": 503}

    doc = NW.pack_pending_doc(products, "01", umap=umap)
    assert len(doc["cells"]) == 2
    by_cell = {c["cell"]: c for c in doc["cells"]}
    assert by_cell["1:1:1"]["u"] == 501
    assert by_cell["1:1:1"]["refc"] == "曰"
    assert [x["c"] for x in by_cell["1:1:1"]["lib_top"]] == ["日", "曰"]
    assert by_cell["1:1:2"]["evidence"]["iron_near_pair"] is True

    # cmd_scan --from-pack 不得调用线上 _fetch
    monkeypatch.setattr(NW, "_fetch", lambda *a, **k: pytest.fail("offline --from-pack must not call _fetch"))
    monkeypatch.setattr(NW, "pack_pending_doc", lambda p, v, ws=None: doc)
    cv_root = tmp_path / "cv"
    (cv_root / "config" / "near_groups").mkdir(parents=True)
    v2 = {"ri_yue": {"type": "near", "chars": ["日", "曰"]}}
    (cv_root / "config" / "near_groups" / "v2.json").write_text(
        json.dumps({"groups": v2}, ensure_ascii=False), encoding="utf-8"
    )

    out_dir = tmp_path / "scan_out"
    args = argparse.Namespace(
        bookid="1234567890",
        vols="01",
        vol_width=2,
        cv=str(cv_root),
        out=str(out_dir),
        from_pack=str(products),
        workspace=None,
    )
    rc = NW.cmd_scan(args)
    assert rc == 0
    cells = json.loads((out_dir / "cells.json").read_text(encoding="utf-8"))
    assert len(cells) == 1
    assert cells[0]["cell"] == "01:1:1:1"
    assert cells[0]["u"] == 501
    assert "带iron_near_pair标记（硬拦，不送判）：1" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# 4. wenyi_batch: _PreLaunchNbrMask & prep --staging --pre-launch
# ---------------------------------------------------------------------------

def test_wenyi_batch_pre_launch_mask_and_prep(tmp_path: Path, monkeypatch):
    # staging 目录与产物包（带足够上下文让 ctx_window 通过）
    st_dir = tmp_path / "_staging"
    st_dir.mkdir()
    sample_chars = ["學", "而", "時", "習", "之", "不", "亦", "說", "乎", "子", "□", "有", "朋", "自", "遠", "方", "來", "不", "亦", "樂", "乎"]
    cells_list = [{"a": f"1:1:{i + 1}", "u": 100 + i, "c": ch} for i, ch in enumerate(sample_chars)]
    char_doc = {
        "schema": "guji-char/0.2",
        "version": "0.1.0",
        "chapter": "01",
        "pages": [{"page": 1, "columns": [{"col": 1, "cells": cells_list}]}],
    }
    (st_dir / "01.char.json").write_text(json.dumps(char_doc, ensure_ascii=False), encoding="utf-8")
    ST.write_staging_meta(st_dir, "01", char_doc, book="01", label="p2d", text_id="1234567890")

    products = tmp_path / "products"
    cd = products / "01" / "char_decide"
    cd.mkdir(parents=True)
    cd_chars = [
        {"id": f"01:1:1:{i + 1}", "char": ("日" if ch == "□" else ch), "admit": (i not in (10, 11))}
        for i, ch in enumerate(sample_chars)
    ]
    (cd / "p0001.json").write_text(
        json.dumps({"char_decide": {"columns": [{"col": 1, "chars": cd_chars}]}}, ensure_ascii=False),
        encoding="utf-8",
    )

    # _PreLaunchNbrMask 行为：不查 D1，mask_for 永远空集；untrusted 标出 □ (idx=10) 与 pack-pending 格 (idx=11)
    mask = WB._PreLaunchNbrMask(ws=None, products=products)
    seq = char_doc["pages"][0]["columns"][0]["cells"]
    assert mask.mask_for("01", seq, 110, 5) == set()
    # 以 index=9 (1:1:10 子) 为中心看邻格：j=+1 是 □，j=+2 是 pack-pending (1:1:12)，j=+3 是已放行实字
    un = mask.untrusted("01", seq, 9, 5)
    assert 1 in un and 2 in un and 3 not in un

    # prep --staging --pre-launch 不应初始化联库 _NbrMask
    monkeypatch.setattr(WB, "_NbrMask", lambda *a, **k: pytest.fail("pre-launch must not construct D1 _NbrMask"))
    wj = tmp_path / "wenyi.json"
    wj.write_text(json.dumps({"groups": {"ri_yue": {"chars": ["日", "曰"]}}}, ensure_ascii=False), encoding="utf-8")

    cells_path = tmp_path / "cells.json"
    cells_path.write_text(
        json.dumps([{"vol": "01", "cell": "01:1:1:11", "u": 110, "machine": "日", "ref": "曰", "cand": "日曰"}], ensure_ascii=False),
        encoding="utf-8",
    )
    work = tmp_path / "work"
    args = argparse.Namespace(
        dir=str(work),
        cells=str(cells_path),
        book_text=None,
        staging=str(st_dir),
        pre_launch=True,
        cand=None,
        width=20,
        seed=42,
        ws="",
        wenyi_json=str(wj),
        products=None,
        no_nbr_mask=False,
    )
    rc = WB.prep(args)
    assert rc == 0
    assert (work / "blindA.txt").exists()
    assert (work / "blindB.txt").exists()
    meta = json.loads((work / "meta.json").read_text(encoding="utf-8"))
    assert meta["pre_launch"] is True
    assert len(json.loads((work / "ctx.json").read_text(encoding="utf-8"))) == 1
    txt_a = (work / "blindA.txt").read_text(encoding="utf-8")
    assert "子" in txt_a and "有朋自遠方來" in txt_a


# ---------------------------------------------------------------------------
# 5. v01.blank_unbacked_ai: ai_hold 暂不落 AI 批次闸
# ---------------------------------------------------------------------------

def test_blank_unbacked_ai_enforces_ai_batch_hold(tmp_path: Path, monkeypatch):
    d = tmp_path / "001" / "char_decide"
    d.mkdir(parents=True)
    cols = [
        {
            "col": 1,
            "chars": [
                {"id": "001:5:1:1", "char": "甲", "admit": True},  # 有依据但命中暂不落批次 → □ (ai_batch_held)
                {"id": "001:5:1:2", "char": "乙", "admit": True},  # 同批次但人裁过 → 不动
                {"id": "001:5:1:3", "char": "丙", "admit": True},  # 有依据且未暂缓 → 保留
            ],
        }
    ]
    fp = d / "p0005.json"
    fp.write_text(json.dumps({"char_decide": {"columns": cols}}, ensure_ascii=False), encoding="utf-8")
    umap = {"5:1:1": 11, "5:1:2": 22, "5:1:3": 33}

    def ev(u, v, batch):
        return {
            "u": u, "kind": "confirm", "unit": "cell", "value": v, "level": "ai",
            "batch": batch, "id": f"e{u}", "ts": "2026-12-30", "seq": u,
            "extra": {"_ev": {"p": {"basis_class": "整理本同字"}}},
        }

    ai = [ev(11, "甲", "HELD-1"), ev(22, "乙", "HELD-1"), ev(33, "丙", "OK-1")]
    hum = [{"u": 22, "level": "human", "kind": "confirm", "value": "乙"}]

    import guji_manager.ai_hold as AH
    monkeypatch.setattr(
        AH,
        "held",
        lambda ws, batch, level="ai", vol="", u=None, char="": "待抽检复核" if batch == "HELD-1" else None,
    )

    out = tmp_path / "out"
    r = V.blank_unbacked_ai(tmp_path, "001", "ws", out, rows_ai=ai, rows_human=hum, umap=umap)
    assert r == {"ai_cells": 3, "blanked": 0, "ai_no_land": 0, "ai_batch_held": 1, "backed_kept": 1}
    ch = {x["id"]: x for c in json.loads(fp.read_text(encoding="utf-8"))["char_decide"]["columns"] for x in c["chars"]}
    assert ch["001:5:1:1"]["admit"] is False and ch["001:5:1:1"]["pending_reason"] == "ai_batch_held"
    assert ch["001:5:1:2"]["admit"] is True
    assert ch["001:5:1:3"]["admit"] is True
    tsv = (out / "blank_ai_batch_held.tsv").read_text(encoding="utf-8")
    assert "5:1:1\t11\t甲\tHELD-1" in tsv and "待抽检复核" in tsv


# ---------------------------------------------------------------------------
# 6. v01: resolve_layers, require_punct_entity, validate_layers, bt_add_chapter
# ---------------------------------------------------------------------------

def test_v01_layers_require_validate_and_bt_add_chapter(tmp_path: Path, capsys):
    ws = tmp_path / "ws"
    st = ws / "reports" / "01" / "_staging"
    st.mkdir(parents=True)
    p_file = st / "01.punct.json"
    e_file = st / "01.entity.json"
    p_file.write_text(json.dumps(_sample_punct_doc(), ensure_ascii=False), encoding="utf-8")
    e_file.write_text(json.dumps(_sample_entity_doc(), ensure_ascii=False), encoding="utf-8")

    # resolve_layers 自动从默认 staging 定位
    rp, re_ = V.resolve_layers(None, None, None, ws, "01", "01")
    assert rp == p_file.resolve()
    assert re_ == e_file.resolve()

    # require_punct_entity：默认缺任一层报错；--skip-punct-entity 允许跳过
    assert V.require_punct_entity(rp, re_, skip=False) is None
    assert "3b 标点" in (V.require_punct_entity(None, re_, skip=False) or "")
    assert "3c 专名" in (V.require_punct_entity(rp, None, skip=False) or "")
    assert V.require_punct_entity(None, None, skip=True) is None

    # validate_layers：合法通过，锚点错位报错
    char_doc = _sample_char_doc("01")
    assert V.validate_layers(char_doc, rp, re_) == []
    bad_p = tmp_path / "bad.punct.json"
    bad_p.write_text(
        json.dumps({"schema": "guji-punct/0.4", "version": "0.1.0", "punctuations": [{"u": 9999, "mark": "。", "pos": "after", "kind": "point"}]}),
        encoding="utf-8",
    )
    probs = V.validate_layers(char_doc, bad_p, re_)
    assert any("[punct]" in x for x in probs)

    # bt_add_chapter 一次写 char + punct + entity 进 book-text
    bid = "98y4ks162q"
    bt = tmp_path / "bt"
    d = V.bt_dir(bt, bid)
    dd = d / "default"
    dd.mkdir(parents=True)
    (dd / "index.json").write_text(json.dumps({"book_id": bid, "total_chapters": 0, "chapters": []}), encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps({"versions": [{"key": "default", "chapters_total": 0}]}), encoding="utf-8")

    exp = tmp_path / "export"
    exp.mkdir()
    (exp / "01.char.json").write_text(json.dumps(char_doc, ensure_ascii=False), encoding="utf-8")
    (exp / "01.cord.json").write_text(json.dumps({"pages": [{"page": 1}]}), encoding="utf-8")
    (exp / "01.norm.json").write_text(json.dumps({"pages": [{"page": 1}]}), encoding="utf-8")

    V.bt_add_chapter(bt, bid, "01", exp, "卷一", "3d 首落", punct=rp, entity=re_)
    out = capsys.readouterr().out
    assert "标点 | →0.1.0" in out and "专名 | →0.1.0" in out
    assert (dd / "01.punct.json").is_file()
    assert (dd / "01.entity.json").is_file()
    idx = json.loads((dd / "index.json").read_text(encoding="utf-8"))
    ch0 = idx["chapters"][0]
    assert ch0["punct_file"] == "01.punct.json" and ch0["punct_version"] == "0.1.0"
    assert ch0["entity_file"] == "01.entity.json" and ch0["entity_version"] == "0.1.0"

    # 仅重出文本且不传 punct/entity 时，保留既有 punct_file / entity_file
    V.bt_add_chapter(bt, bid, "01", exp, "卷一", "文本重出")
    idx2 = json.loads((dd / "index.json").read_text(encoding="utf-8"))
    assert idx2["chapters"][0]["punct_file"] == "01.punct.json"
    assert idx2["chapters"][0]["entity_file"] == "01.entity.json"


# ---------------------------------------------------------------------------
# 7. steps.py 路由与 doc/3-文意与知识/README.md 同步检查
# ---------------------------------------------------------------------------

def test_step_routing_stage_export_and_launch(capsys):
    assert steps.STEP_OF["stage-export"] == "text"
    assert steps.STEP_OF["launch"] == "text"
    assert steps.route(["text", "stage-export", "01", "--label", "x"]) == ["stage-export", "01", "--label", "x"]
    assert steps.route(["text", "launch", "prepare", "01", "--gate-only"]) == ["launch", "prepare", "01", "--gate-only"]
    # 兼容老前缀报错但明确指出迁到了 text
    with pytest.raises(SystemExit) as e:
        steps.route(["feedback", "launch", "prepare", "01"])
    assert e.value.code == 2
    assert "guji text launch" in capsys.readouterr().err


def test_step3_readme_covers_3a_to_3d():
    readme = Path(__file__).resolve().parents[1] / "doc" / "3-文意与知识" / "README.md"
    txt = readme.read_text(encoding="utf-8")
    for sub in ("3a", "3b", "3c", "3d"):
        assert f"| {sub} " in txt, f"doc/3-文意与知识/README.md 缺小步 {sub}"
    assert "guji text stage-export" in txt
    assert "guji text launch prepare" in txt


# ---------------------------------------------------------------------------
# 8. 全流程实测回归：gate-only 离线只读、cli_launch 退出码、3d 预检顺序、readback gate.json
# ---------------------------------------------------------------------------

def test_v01_gate_only_no_book_text_and_cli_launch_exit_code(tmp_path: Path, monkeypatch):
    """2d 出口 --gate-only 不需 --book-text、不调用 blank_unbacked_ai；拦截时 cmd_launch 必须透传退出码 2。"""
    from guji_manager import cli_launch

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "workspace.yaml").write_text("id: 98e2etest1\n", encoding="utf-8")
    prods = tmp_path / "prods"
    prods.mkdir()
    monkeypatch.setenv("GUJI_PRODUCTS_DIR", str(prods))

    called = {"bua": 0}
    monkeypatch.setattr(V, "blank_unbacked_ai", lambda *a, **k: called.__setitem__("bua", 1))
    monkeypatch.setattr(V, "gate", lambda *a, **k: {
        "rows": [{"cell": "01:1:1:1", "reason": "lib_missing", "detail": "all_zero:好", "fate": "留人审", "char": "好", "ref": "好"}],
        "summary": {"n": 1, "by_reason": {"lib_missing": 1}, "algo": 0, "algo_pages": {},
                    "unaligned": 0, "unaligned_pages": [], "first_entry": 1, "first_entry_chars": ["好"]},
    })
    # 1) V.main --gate-only 不带 --book-text，不触碰 blank_unbacked_ai，拦截返回 2
    rc = V.main(["-w", str(ws), "--book", "01", "--label", "p2d", "--gate-only", "--no-fetch"])
    assert rc == 2
    assert called["bua"] == 0

    # 2) cli_launch.cmd_launch 必须通过 SystemExit(2) 透传退出码，不能被 cli_v2 吞成 0
    ns = argparse.Namespace(vol="01", workspace=None, rest=["-w", str(ws), "--label", "p2d", "--gate-only", "--no-fetch"])
    with pytest.raises(SystemExit) as e:
        cli_launch.cmd_launch(ns)
    assert e.value.code == 2


def test_v01_preflight_checks_layers_before_mutating_pack(tmp_path: Path, monkeypatch):
    """3d 出 v0.1 缺标点／专名时应在 blank_unbacked_ai 改写沙箱产物之前就拒绝。"""
    tid = "98e2etest2"
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "workspace.yaml").write_text(f"id: {tid}\n", encoding="utf-8")
    bt = tmp_path / "bt"
    (V.bt_dir(bt, tid) / "default").mkdir(parents=True)
    empty_st = tmp_path / "empty_staging"
    empty_st.mkdir()
    monkeypatch.setenv("GUJI_PRODUCTS_DIR", str(tmp_path / "prods"))

    mutated = {"called": False}
    monkeypatch.setattr(V, "blank_unbacked_ai", lambda *a, **k: mutated.__setitem__("called", True))

    with pytest.raises(SystemExit) as e:
        V.main(["-w", str(ws), "--book", "01", "--label", "p3a", "--book-text", str(bt),
                "--title", "卷一", "--staging", str(empty_st), "--no-fetch"])
    assert "3b 标点" in str(e.value) and "--skip-punct-entity" in str(e.value)
    assert mutated["called"] is False


def test_near_wenyi_readback_finds_direct_gate_json(tmp_path: Path, capsys):
    """wenyi-batch 目录把 gate.json 直接放在 --dir 下（而非 run/gate.json），near-wenyi readback --staging 必须能读。"""
    st = tmp_path / "staging"
    st.mkdir()
    char_doc = _sample_char_doc("01")
    char_doc["pages"][0]["columns"][0]["cells"][1]["c"] = "曰"
    char_doc["pages"][0]["columns"][0]["cells"][1]["lacuna"] = False
    (st / "01.char.json").write_text(json.dumps(char_doc, ensure_ascii=False), encoding="utf-8")
    (st / "_staging_meta.json").write_text(json.dumps({"book": "01", "text_id": "98test"}), encoding="utf-8")

    wb = tmp_path / "wb"
    wb.mkdir()
    (wb / "gate.json").write_text(json.dumps([
        {"vol": "01", "cell": "01:1:1:2", "u": 2, "same": True, "ai": "曰"},
        {"vol": "01", "cell": "01:1:1:4", "u": 4, "same": False, "ai": "日"},
    ], ensure_ascii=False), encoding="utf-8")

    ns = argparse.Namespace(dir=str(wb), book_text=None, staging=str(st), out=None, workspace=None)
    rc = NW.cmd_readback(ns)
    assert rc == 0
    assert "全部已落" in capsys.readouterr().out


def test_wenyi_batch_prep_infers_ws_from_staging_meta(tmp_path: Path):
    """wenyi-batch prep --staging 不显式传 --ws 时，自动从 _staging_meta.json 继承 text_id 到 meta.json。"""
    st = tmp_path / "staging"
    st.mkdir()
    char_doc = _sample_char_doc("01")
    (st / "01.char.json").write_text(json.dumps(char_doc, ensure_ascii=False), encoding="utf-8")
    (st / "_staging_meta.json").write_text(json.dumps({"book": "01", "text_id": "98frommeta"}), encoding="utf-8")

    cells_file = tmp_path / "cells.json"
    cells_file.write_text(json.dumps([
        {"vol": "01", "cell": "01:1:1:2", "u": 2, "machine": "日", "ref": "曰", "cand": "日曰", "pending_reason": "hard_pair"},
    ], ensure_ascii=False), encoding="utf-8")

    out_dir = tmp_path / "wb"
    ns = argparse.Namespace(
        dir=str(out_dir), cells=str(cells_file), book_text=None, staging=str(st), pre_launch=False,
        products=None, ws=None, book_id=None, cand="", wenyi_json=None, width=10,
        fill_list=None, fill_book=None, no_nbr_mask=False,
    )
    assert WB.prep(ns) == 0
    meta = json.loads((out_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["pre_launch"] is True
    assert meta["ws"] == "98frommeta"
    assert meta["book_id"] == "98frommeta"


# ---------------------------------------------------------------------------
# 9. 多场景与半程兼容矩阵（已出版重出、多册共享 staging、三路 near-wenyi、
#    无参校／套书／缺页标注、本地人裁保护、坏层拦截、旧 seed_admit 包、同书新旧册混跑）
# ---------------------------------------------------------------------------

def test_compat_published_chapter_republish_keep_text_without_staging_layers(tmp_path: Path, monkeypatch):
    """半程兼容（状态 B）：已走老 2e 上站的册（book-text 已有 char + punct，无 3c entity、无 _staging），
    重跑 --republish-keep-text 不应被 3d 缺层门误拦，且保留既有 punct_file。"""
    tid = "98compat01"
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "workspace.yaml").write_text(f"id: {tid}\n", encoding="utf-8")
    bt = tmp_path / "bt"
    d = V.bt_dir(bt, tid)
    dd = d / "default"
    dd.mkdir(parents=True)
    char_doc = _sample_char_doc("001")
    (dd / "001.char.json").write_text(json.dumps(char_doc, ensure_ascii=False), encoding="utf-8")
    (dd / "001.punct.json").write_text(json.dumps({"schema": "guji-punct/0.4", "version": "0.1.0", "punctuations": []}), encoding="utf-8")
    (dd / "index.json").write_text(json.dumps({
        "book_id": tid, "total_chapters": 1,
        "chapters": [{"n": 1, "file": "001", "title": "卷一", "char_file": "001.char.json",
                      "cord_file": "001.cord.json", "norm_file": "001.norm.json",
                      "punct_file": "001.punct.json", "punct_version": "0.1.0", "text_version": "0.1.0"}],
    }, ensure_ascii=False), encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps({"versions": [{"key": "default", "chapters_total": 1}]}), encoding="utf-8")
    (bt / "scripts").mkdir(parents=True)
    (bt / "scripts" / "local_check.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")

    prods = tmp_path / "prods"
    prods.mkdir()
    monkeypatch.setenv("GUJI_PRODUCTS_DIR", str(prods))
    monkeypatch.setattr(V, "blank_unbacked_ai", lambda *a, **k: {"ai_cells": 0, "blanked": 0, "backed_kept": 0, "ai_batch_held": 0, "ai_no_land": 0, "kept_text": 0})
    monkeypatch.setattr(V, "blank_unaccepted_pair_clf", lambda *a, **k: {"blanked": 0})
    monkeypatch.setattr(V, "gate", lambda *a, **k: {
        "rows": [],
        "summary": {"n": 0, "by_reason": {}, "algo": 0, "algo_pages": {}, "unaligned": 0, "unaligned_pages": [], "first_entry": 0, "first_entry_chars": []},
    })
    monkeypatch.setattr(V, "step9", lambda *a, **k: None)

    from guji_manager import land_text as LT
    monkeypatch.setattr(LT, "export_meta", lambda book, out: tmp_path / "meta.json")
    monkeypatch.setattr(LT, "export_cmd", lambda *a, **k: [sys.executable, "-c", "pass"])
    exp = LT.export_dir(ws, "001")

    orig_run = __import__("subprocess").run

    def fake_run(cmd, *a, **k):
        if isinstance(cmd, list) and cmd[:2] == [sys.executable, "-c"]:
            exp.mkdir(parents=True, exist_ok=True)
            (exp / "001.char.json").write_text(json.dumps(char_doc, ensure_ascii=False), encoding="utf-8")
            (exp / "001.cord.json").write_text(json.dumps({"pages": [{"page": 1}]}), encoding="utf-8")
            (exp / "001.norm.json").write_text(json.dumps({"pages": [{"page": 1}]}), encoding="utf-8")
        return orig_run(cmd, *a, **k)

    monkeypatch.setattr(V.subprocess, "run", fake_run)

    rc = V.main(["-w", str(ws), "--book", "001", "--label", "p_repub", "--book-text", str(bt),
                 "--title", "卷一", "--chapter", "001", "--republish-keep-text", "--no-fetch"])
    assert rc == 0
    idx = json.loads((dd / "index.json").read_text(encoding="utf-8"))
    assert idx["chapters"][0]["punct_file"] == "001.punct.json"
    assert idx["chapters"][0]["punct_version"] == "0.1.0"


def test_multivol_shared_staging_merges_without_clobbering(tmp_path: Path):
    """多册共用同一个 --out staging 目录：导出 02 不得删 01，index.json 与 _staging_meta.json 按章合并。"""
    st = tmp_path / "shared_staging"
    c1 = _sample_char_doc("01")
    c2 = _sample_char_doc("02")
    st.mkdir()
    (st / "01.char.json").write_text(json.dumps(c1, ensure_ascii=False), encoding="utf-8")
    ST.write_staging_meta(st, "01", c1, book="01", label="p2d-1", text_id="98multi001", title="卷一")
    (st / "02.char.json").write_text(json.dumps(c2, ensure_ascii=False), encoding="utf-8")
    ST.write_staging_meta(st, "02", c2, book="02", label="p2d-2", text_id="98multi001", title="卷二")

    assert (st / "01.char.json").is_file() and (st / "02.char.json").is_file()
    assert (st / "01.umap.json").is_file() and (st / "02.umap.json").is_file()
    idx = json.loads((st / "index.json").read_text(encoding="utf-8"))
    assert idx["total_chapters"] == 2
    assert [c["file"] for c in idx["chapters"]] == ["01", "02"]
    meta = json.loads((st / "_staging_meta.json").read_text(encoding="utf-8"))
    assert set(meta["chapters"].keys()) == {"01", "02"}


def test_multivol_near_wenyi_3route_prep_and_readback_staging(tmp_path: Path, capsys):
    """大批量三路 near-wenyi 在多册共享 staging 上：prep --staging --pre-launch → chunks → readback --staging。"""
    st = tmp_path / "shared_staging"
    st.mkdir()
    base_chars = list("學以時習之□有朋自遠方來")

    def _mk_doc(vol: str, target_c: str) -> dict:
        cells = []
        for idx, ch in enumerate(base_chars, 1):
            c = target_c if idx == 6 else ch
            rec = {"a": f"1:1:{idx}", "u": 100 + idx, "c": c}
            if c == "□":
                rec["lacuna"] = True
            cells.append(rec)
        return {"schema": "guji-char/0.2", "version": "0.1.0", "chapter": vol,
                "pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}

    for vol in ("01", "02"):
        doc = _mk_doc(vol, "□")
        (st / f"{vol}.char.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        ST.write_staging_meta(st, vol, doc, book=vol, label=f"p2d-{vol}", text_id="98multi002", title=f"卷{vol}")

    work = tmp_path / "nw"
    work.mkdir()
    (work / "cells.json").write_text(json.dumps([
        {"vol": "01", "cell": "01:1:1:6", "u": 106, "machine": "日", "ref": "曰", "pair": "日曰", "group": "ry"},
        {"vol": "02", "cell": "02:1:1:6", "u": 106, "machine": "日", "ref": "曰", "pair": "日曰", "group": "ry"},
    ], ensure_ascii=False), encoding="utf-8")

    ns_prep = argparse.Namespace(
        dir=str(work), bookid="98multi002", book_text=None, staging=str(st), pre_launch=False,
        products=None, ws=None, fill_list=None, fill_book=None, no_nbr_mask=False,
        chunk=50, width=10, spent_so_far=0.0, over_budget=False,
    )
    assert NW.cmd_prep(ns_prep) == 0
    assert (work / "chunks" / "A00.txt").is_file()
    assert (work / "chunks" / "B00.txt").is_file()
    assert (work / "chunks" / "C00.txt").is_file()
    run_meta = json.loads((work / "run" / "meta.json").read_text(encoding="utf-8"))
    assert run_meta["pre_launch"] is True and run_meta["ws"] == "98multi002"

    # 模拟重放并刷新两册 staging 后，readback --staging 一次核两册全落
    for vol in ("01", "02"):
        doc = _mk_doc(vol, "曰")
        (st / f"{vol}.char.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    (work / "run" / "gate.json").write_text(json.dumps([
        {"vol": "01", "cell": "01:1:1:6", "u": 106, "same": True, "ai": "曰"},
        {"vol": "02", "cell": "02:1:1:6", "u": 106, "same": True, "ai": "曰"},
    ], ensure_ascii=False), encoding="utf-8")
    rc = NW.cmd_readback(argparse.Namespace(dir=str(work), book_text=None, staging=str(st), out=None, workspace=None))
    assert rc == 0
    assert "已落：2" in capsys.readouterr().out


def test_noref_prelaunch_mask_offline_no_d1_crash(tmp_path: Path, monkeypatch):
    """无参校本（如康熙字典／字貫）离线 3a：即使传了 ws 且没有 GUJI_DATA_TOKEN，untrusted() 也不应崩在 D1。"""
    monkeypatch.delenv("GUJI_DATA_TOKEN", raising=False)
    monkeypatch.delenv("GUJI_DATA_TOKEN_READ", raising=False)
    m = WB._PreLaunchNbrMask(ws="993dm79nup", products=None)
    seq = [{"a": "1:1:1", "u": 1, "c": "子"}, {"a": "1:1:2", "u": 2, "c": "□"}, {"a": "1:1:3", "u": 3, "c": "曰"}]
    assert m.untrusted("01", seq, 0, 2) == {1}


def test_collection_book_preflight_juan_before_mutating_pack(tmp_path: Path, monkeypatch):
    """套书（text_layout.mode=vol-collection-juan）缺 --juan 时应在改写沙箱产物前报错退出。"""
    tid = "98coll0001"
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "workspace.yaml").write_text(f"id: {tid}\ntext_layout:\n  mode: vol-collection-juan\n", encoding="utf-8")
    bt = tmp_path / "bt"
    (V.bt_dir(bt, tid) / "default").mkdir(parents=True)
    monkeypatch.setenv("GUJI_PRODUCTS_DIR", str(tmp_path / "prods"))
    mutated = {"called": False}
    monkeypatch.setattr(V, "blank_unbacked_ai", lambda *a, **k: mutated.__setitem__("called", True))

    with pytest.raises(SystemExit) as e:
        V.main(["-w", str(ws), "--book", "01", "--label", "p3a", "--book-text", str(bt),
                "--title", "卷一", "--skip-punct-entity", "--no-fetch"])
    assert "--juan" in str(e.value)
    assert mutated["called"] is False


def test_bt_add_chapter_single_shot_with_gaps_annotation_punct_entity(tmp_path: Path):
    """3d 一次落 book-text：同时带 char/cord/norm + gaps + annotation + punct + entity 全部入库且写进 index.json。"""
    tid = "98full0001"
    bt = tmp_path / "bt"
    d = V.bt_dir(bt, tid)
    dd = d / "default"
    dd.mkdir(parents=True)
    (dd / "index.json").write_text(json.dumps({"book_id": tid, "total_chapters": 0, "chapters": []}), encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps({"versions": [{"key": "default", "chapters_total": 0}]}), encoding="utf-8")

    exp = tmp_path / "exp"
    exp.mkdir()
    (exp / "1.char.json").write_text(json.dumps(_sample_char_doc("1"), ensure_ascii=False), encoding="utf-8")
    (exp / "1.cord.json").write_text(json.dumps({"pages": [{"page": 1}]}), encoding="utf-8")
    (exp / "1.norm.json").write_text("{}", encoding="utf-8")
    (exp / "1.gaps.json").write_text(json.dumps({"schema": "guji-gaps/0.1", "gaps": []}), encoding="utf-8")
    (exp / "1.annotation.json").write_text(json.dumps({"schema": "guji-annotation/0.1", "annotations": []}), encoding="utf-8")
    p_file = tmp_path / "1.punct.json"
    e_file = tmp_path / "1.entity.json"
    p_file.write_text(json.dumps({"schema": "guji-punct/0.4", "version": "0.1.0", "punctuations": []}), encoding="utf-8")
    e_file.write_text(json.dumps({"schema": "guji-entity/0.1", "version": "0.1.0", "entities": []}), encoding="utf-8")

    V.bt_add_chapter(bt, tid, "1", exp, "卷一", "3d 首发", punct=p_file, entity=e_file)
    ent = json.loads((dd / "index.json").read_text(encoding="utf-8"))["chapters"][0]
    for k, fn in (("char_file", "1.char.json"), ("cord_file", "1.cord.json"), ("norm_file", "1.norm.json"),
                  ("gaps_file", "1.gaps.json"), ("annotation_file", "1.annotation.json"),
                  ("punct_file", "1.punct.json"), ("entity_file", "1.entity.json")):
        assert ent[k] == fn and (dd / fn).is_file()


def test_3d_bad_punct_blocks_before_writing_book_text(tmp_path: Path, monkeypatch):
    """3d 若 3b 标点／3c 专名机检未过（如悬空 u），必须返回退出码 2 且不得写入 book-text。"""
    tid = "98badlay01"
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "workspace.yaml").write_text(f"id: {tid}\n", encoding="utf-8")
    bt = tmp_path / "bt"
    d = V.bt_dir(bt, tid)
    dd = d / "default"
    dd.mkdir(parents=True)
    (dd / "index.json").write_text(json.dumps({"book_id": tid, "total_chapters": 0, "chapters": []}), encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps({"versions": [{"key": "default", "chapters_total": 0}]}), encoding="utf-8")

    st = tmp_path / "st"
    st.mkdir()
    (st / "01.punct.json").write_text(json.dumps({
        "schema": "guji-punct/0.4", "version": "0.1.0",
        "punctuations": [{"u": 99999, "mark": "。", "pos": "after", "kind": "point"}],
    }), encoding="utf-8")
    (st / "01.entity.json").write_text(json.dumps({
        "schema": "guji-entity/0.1", "version": "0.1.0", "entities": [],
    }), encoding="utf-8")

    monkeypatch.setenv("GUJI_PRODUCTS_DIR", str(tmp_path / "prods"))
    monkeypatch.setattr(V, "blank_unbacked_ai", lambda *a, **k: {"ai_cells": 0, "blanked": 0, "backed_kept": 0, "ai_batch_held": 0, "ai_no_land": 0, "kept_text": 0})
    monkeypatch.setattr(V, "blank_unaccepted_pair_clf", lambda *a, **k: {"blanked": 0})
    monkeypatch.setattr(V, "human_not_in_pack", lambda *a, **k: [])
    monkeypatch.setattr(V, "gate", lambda *a, **k: {
        "rows": [],
        "summary": {"n": 0, "by_reason": {}, "algo": 0, "algo_pages": {}, "unaligned": 0, "unaligned_pages": [], "first_entry": 0, "first_entry_chars": []},
    })
    monkeypatch.setattr(V, "step9", lambda *a, **k: None)

    from guji_manager import land_text as LT
    char_doc = _sample_char_doc("01")
    char_doc["pages"][0]["columns"][0]["cells"][1]["c"] = "曰"
    char_doc["pages"][0]["columns"][0]["cells"][1]["lacuna"] = False
    monkeypatch.setattr(LT, "export_meta", lambda book, out: tmp_path / "meta.json")
    monkeypatch.setattr(LT, "export_cmd", lambda *a, **k: [sys.executable, "-c", "pass"])
    exp = LT.export_dir(ws, "01")
    orig_run = __import__("subprocess").run

    def fake_run(cmd, *a, **k):
        if isinstance(cmd, list) and cmd[:2] == [sys.executable, "-c"]:
            exp.mkdir(parents=True, exist_ok=True)
            (exp / "01.char.json").write_text(json.dumps(char_doc, ensure_ascii=False), encoding="utf-8")
            (exp / "01.cord.json").write_text(json.dumps({"pages": [{"page": 1}]}), encoding="utf-8")
            (exp / "01.norm.json").write_text("{}", encoding="utf-8")
        return orig_run(cmd, *a, **k)

    monkeypatch.setattr(V.subprocess, "run", fake_run)

    rc = V.main(["-w", str(ws), "--book", "01", "--label", "p3a", "--book-text", str(bt),
                 "--title", "卷一", "--chapter", "01", "--staging", str(st), "--no-fetch"])
    assert rc == 2
    assert not (dd / "01.char.json").exists()
    assert (ws / "reports" / "01" / "_v01" / "layer_check.txt").is_file()


def test_pack_pending_doc_supports_legacy_seed_admit_dir(tmp_path: Path):
    """半程老册产物仍在旧目录 seed_admit/（未迁 char_decide/），scan --from-pack 仍能正常挑格。"""
    prods = tmp_path / "prods"
    (prods / "01" / "seed_admit").mkdir(parents=True)
    (prods / "01" / "glyph_match").mkdir(parents=True)
    (prods / "01" / "align_ref").mkdir(parents=True)
    (prods / "01" / "seed_admit" / "p0001.json").write_text(json.dumps({
        "seed_admit": {"columns": [{"col": 1, "chars": [
            {"id": "01:1:1:1", "char": "日", "admit": False, "pending_reason": "near_form_guard",
             "evidence": {"group": {"id": "ry"}}},
        ]}]}
    }, ensure_ascii=False), encoding="utf-8")
    (prods / "01" / "glyph_match" / "p0001.json").write_text(json.dumps({
        "glyph_match": {"columns": [{"col": 1, "chars": [
            {"id": "01:1:1:1", "candidates": [["日", 0.90], ["曰", 0.89]]},
        ]}]}
    }, ensure_ascii=False), encoding="utf-8")
    (prods / "01" / "align_ref" / "p0001.json").write_text(json.dumps({
        "align_ref": {"chars": [{"id": "01:1:1:1", "align_char": "曰"}]}
    }, ensure_ascii=False), encoding="utf-8")

    doc = NW.pack_pending_doc(prods, "01", umap={"1:1:1": 101})
    assert len(doc["cells"]) == 1
    assert doc["cells"][0]["u"] == 101 and doc["cells"][0]["refc"] == "曰"


def test_mixed_book_published_vol_and_new_vol_on_promote(tmp_path: Path):
    """同书半程混跑（如全唐文 001 已进 book-text，121 尚在 2d/3a 未进 book-text）：
    chapter_in_book_text 精准区分已入库册（True）与未入库新册（False），含不同补零位数。"""
    tid = "995ejelvk0"
    bt = tmp_path / "bt"
    dd = bt / "Book" / tid[-3] / tid[-2] / tid[-1] / tid / "default"
    dd.mkdir(parents=True)
    (dd / "001.char.json").write_text("{}", encoding="utf-8")
    assert OL.chapter_in_book_text(str(bt), tid, "1") is True
    assert OL.chapter_in_book_text(str(bt), tid, "001") is True
    assert OL.chapter_in_book_text(str(bt), tid, "121") is False


def test_prelaunch_offline_finish_respects_local_human_ruling(tmp_path: Path, monkeypatch, capsys):
    """未上站新册在 2c 已有本地 level=human 人裁时，3a 离线 finish --apply 绝不能覆盖人裁格。"""
    monkeypatch.delenv("GUJI_DATA_TOKEN", raising=False)
    monkeypatch.delenv("GUJI_DATA_TOKEN_READ", raising=False)
    ws = tmp_path / "ws"
    (ws / "feedback" / "events").mkdir(parents=True)
    (ws / "workspace.yaml").write_text("id: 98hum00001\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_WORKSPACE", str(ws))
    monkeypatch.setenv("GUJI_FEEDBACK_DIR", str(ws / "feedback"))

    from guji_manager._cv import EventLog, EventTarget, make_event
    log = EventLog(ws / "feedback")
    log.append([make_event(
        "2c-human", 1, "confirm",
        EventTarget(step="char_decide", unit="cell", key="01:1:1:2", book="01"),
        {"v": "confirm", "shape": "日", "level": "human", "by": "sheldon", "channel": "web_vote", "u": 2},
        actor="user", ts="2026-12-30T00:00:00Z",
    )])

    wb = tmp_path / "wb"
    wb.mkdir()
    (wb / "meta.json").write_text(json.dumps({"ws": "98hum00001", "pre_launch": True}), encoding="utf-8")
    (wb / "gate.json").write_text(json.dumps([
        {"k": 0, "vol": "01", "cell": "01:1:1:2", "u": 2, "machine": "日", "ref": "曰", "ai": "曰", "cand": "日曰",
         "same": True, "a": {"char": "曰", "conf": "high", "both": False, "isname": False, "why": "测试"},
         "b": {"char": "曰", "conf": "high", "both": False, "isname": False, "why": "测试"}},
    ], ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr("guji_manager.wenyi_reason_check.review_problem", lambda d: None)

    ns = argparse.Namespace(
        dir=str(wb), batch="b-hum", subclass="A", model="claude-sonnet-4-6",
        route_models="claude-sonnet-4-6,claude-opus-4-6", model_alias=False, by="AI文意",
        products=str(tmp_path / "prods"), fetch=False, workspace=str(ws), ws=None, apply=True, sync=False,
    )
    rc = WB.finish(ns)
    assert rc == 0
    out = capsys.readouterr().out
    assert "SKIP 本地事件日志已有这格人裁／读者票" in out
    # 确认没有写入任何 AI confirm 事件
    ai_evs = [e for e in EventLog(ws / "feedback").iter_all() if (e.payload or {}).get("level") == "ai"]
    assert ai_evs == []




def test_cli_launch_takes_workspace_after_the_book(tmp_path: Path, monkeypatch):
    """文档写法 `text launch prepare <册> -w <工作区> …` 要能过总解析器（12-31：cv 的 -w 包装让它一律报缺 -w）。"""
    from guji_manager import cli_launch
    from open_guji_cv import cli_v2

    ws = tmp_path / "ws"
    ws.mkdir()
    seen: list[list[str]] = []
    monkeypatch.setattr(V, "main", lambda argv: seen.append(argv) or 0)
    monkeypatch.delenv("GUJI_WORKSPACE", raising=False)
    monkeypatch.setenv("GUJI_PRODUCTS_DIR", str(tmp_path / "prods"))
    root = argparse.ArgumentParser(prog="guji")
    sub = root.add_subparsers(dest="command")
    cli_v2.register_subcommands(sub)
    if "launch" not in sub.choices:
        cli_launch.add_parser(sub)
    for argv in (["launch", "prepare", "01", "-w", str(ws), "--label", "p", "--gate-only"],
                 ["launch", "-w", str(ws), "prepare", "01", "--label", "p", "--gate-only"]):
        seen.clear()
        monkeypatch.delenv("GUJI_WORKSPACE", raising=False)
        cli_launch.cmd_launch(root.parse_args(argv))
        assert seen and seen[0][:2] == ["--book", "01"] and str(ws) in seen[0]
        assert os.environ["GUJI_WORKSPACE"] == str(ws.resolve())
