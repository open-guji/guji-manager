"""自动重算 W3 七道闸（GM2 12-04）：各闸喂假产物目录，不连网。"""
from __future__ import annotations

import json
from pathlib import Path

from guji_manager.recompute import gates as G
from guji_manager.recompute.model import GateResult, PlannedJob, Recipe

VOL = "029"


def _cell(slot, h=100.0, ctype="char", ink=0.2):
    return {"slot": slot, "sub": None, "height": h, "cell_type": ctype, "ink_ratio": ink, "step3_kind": "char",
            "id": f"{VOL}:1:1:{slot}"}


def _shrink(cols: dict[int, int]) -> dict:
    return {"char_index": {"columns": [{"col": c, "chars": [_cell(i + 1) for i in range(n)]} for c, n in cols.items()]}}


def _decide(page: int, cols: dict[int, list[tuple[str, bool]]]) -> dict:
    return {"columns": [{"col": c, "chars": [{"id": f"{VOL}:{page}:{c}:{i + 1}", "char": ch, "admit": ok,
                                               "channel": "lib"} for i, (ch, ok) in enumerate(v)]}
                        for c, v in cols.items()]}


def _write_step(root: Path, step: str, pages: dict[int, dict], keys: list[str]):
    d = root / VOL / step
    d.mkdir(parents=True, exist_ok=True)
    for pg, doc in pages.items():
        (d / f"p{pg:04d}.json").write_text(json.dumps(doc, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    (d / "_manifest.jsonl").write_text("".join(json.dumps({"key": k}) + "\n" for k in keys), encoding="utf-8")


def _packs(tmp: Path, *, cand_shrink=None, cand_decide=None, cand_align=None, extra_keys=("p0002",)):
    """main：2 页；候选：只重跑第 2 页（manifest 在 main 之后追加 p0002）。"""
    m, c = tmp / "m", tmp / "c"
    shrink = {1: _shrink({1: 10, 2: 10}), 2: _shrink({1: 10, 2: 10})}
    decide = {1: _decide(1, {1: [("甲", True)] * 3}), 2: _decide(2, {1: [("乙", True)] * 3, 2: [("丙", True)] * 3})}
    align = {1: {"align_ref": {}}, 2: {"align_ref": {}}}
    base_keys = ["p0001", "p0002"]
    _write_step(m, "cell_shrink", shrink, base_keys)
    _write_step(m, "char_decide", decide, base_keys)
    _write_step(m, "align_ref", align, base_keys)
    _write_step(c, "cell_shrink", {**shrink, **(cand_shrink or {})}, base_keys + list(extra_keys))
    _write_step(c, "char_decide", {**decide, **(cand_decide or {})}, base_keys + list(extra_keys))
    _write_step(c, "align_ref", {**align, **(cand_align or {})}, base_keys + list(extra_keys))
    return m, c


def test_passed_and_first_stop():
    rs = [GateResult(g, True) for g in G.GATES]
    assert G.passed(rs) and G.first_stop(rs) is None and G.summary(rs) == "ok"
    rs[2] = GateResult("seg", False, "premain 新增命中")
    assert not G.passed(rs) and G.summary(rs).startswith("stop:seg")
    assert G.first_stop(rs[:3]).name == "seg"
    assert G.first_stop([GateResult("purity", True)]).reason == "没跑"


def test_purity_ok_and_versions(tmp_path):
    m, c = _packs(tmp_path, cand_shrink={2: _shrink({1: 9, 2: 10})})
    v = {"cv_commit": "a", "corpus": 82, "glyph_pin": None, "code_digest": "x"}
    r = G.gate_purity(VOL, [2], m, c, main_versions=v, cand_versions=dict(v))
    assert r.ok, r.reason
    r = G.gate_purity(VOL, [2], m, c, main_versions=v, cand_versions={**v, "corpus": 83})
    assert not r.ok and "corpus 82→83" in r.reason
    # 配方明说要 83（钉子账总号换了）就按配方比
    assert G.gate_purity(VOL, [2], m, c, main_versions=v, cand_versions={**v, "corpus": 83},
                         expect_versions={**v, "corpus": 83}).ok


def test_purity_extra_and_missing_pages(tmp_path):
    m, c = _packs(tmp_path, cand_shrink={1: _shrink({1: 9, 2: 10})}, extra_keys=("p0001",))
    r = G.gate_purity(VOL, [2], m, c)
    assert not r.ok and "多跑了页 [1]" in r.reason and "没重跑 [2]" in r.reason and "要求以外的页产物变了 [1]" in r.reason


def test_purity_base_not_main(tmp_path):
    m, c = _packs(tmp_path)
    (c / VOL / "cell_shrink" / "_manifest.jsonl").write_text('{"key": "p0002"}\n', encoding="utf-8")
    assert "前缀" in G.gate_purity(VOL, [2], m, c).reason


def test_seg_new_premain_hit_stops(tmp_path):
    """029:133:1 FEWER（12-02 批 9）：底包没有、候选新冒出来的 premain 命中必须挡，seg gate 过了也挡。"""
    fewer = {"align_ref": {"coord_fallback": {"1": "格数少于整理本字数（9 < 10）"}}}
    m, c = _packs(tmp_path, cand_align={2: fewer})
    rc = {"gate": {"blocked": False, "n_regress": 0, "n_bad_pages": 0}}
    r = G.gate_seg(VOL, [2], m, c, rc)
    assert not r.ok and "premain 新增命中 029:2:1 FEWER" in r.reason
    assert r.data["premain_new"] == [[2, 1, "FEWER"]]


def test_seg_old_premain_hit_passes(tmp_path):
    """底包原有的老命中照报不挡。"""
    fewer = {"align_ref": {"coord_fallback": {"1": "格数少于整理本字数（9 < 10）"}}}
    m, c = _packs(tmp_path, cand_align={2: fewer})
    (m / VOL / "align_ref" / "p0002.json").write_text(json.dumps(fewer, ensure_ascii=False), encoding="utf-8")
    r = G.gate_seg(VOL, [2], m, c, {"gate": {"blocked": False}})
    assert r.ok and r.data["premain_old"] == [[2, 1, "FEWER"]]


def test_seg_needs_roundcheck_and_gate(tmp_path):
    m, c = _packs(tmp_path)
    assert "缺 roundcheck" in G.gate_seg(VOL, [2], m, c, None).reason
    assert "seg gate 挡" in G.gate_seg(VOL, [2], m, c, {"gate": {"blocked": True, "n_regress": 2}}).reason
    assert "空跑" in G.gate_seg(VOL, [2], m, c, {"gate": {}, "unchanged": "一字不差"}).reason


def test_scope(tmp_path):
    m, c = _packs(tmp_path, cand_shrink={2: _shrink({1: 9, 2: 10})},
                  cand_decide={2: _decide(2, {1: [("乙", True)] * 2, 2: [("丙", True)] * 3})})
    assert G.gate_scope(VOL, [2], m, c, {(2, 1)}).ok
    r = G.gate_scope(VOL, [2], m, c, {(2, 2)})
    assert not r.ok and "029:2:1" in r.reason
    # 字变了也算
    m2, c2 = _packs(tmp_path / "b", cand_decide={2: _decide(2, {1: [("乙", True)] * 3, 2: [("丁", True)] * 3})})
    assert G.gate_scope(VOL, [2], m2, c2, set()).data["extra"] == [(2, 2)]


def test_pin_cols():
    items = [{"status": "active", "anchor": {"book": VOL, "page": 2, "col": 1}},
             {"status": "deleted", "anchor": {"book": VOL, "page": 2, "col": 3}},
             {"status": "active", "anchor": {"book": "030", "page": 2, "col": 4}},
             {"status": "active", "anchor": {"book": VOL, "page": 9, "col": 5}}]
    assert G.pin_cols(items, VOL, [2]) == {(2, 1)}


def test_uid_gate():
    ok = {"stale_shrink": [], "gone": {2: [11]}}
    assert G.gate_uid(ok, {"human_lost": 0}).ok
    assert "stale_shrink" in G.gate_uid({**ok, "stale_shrink": [2]}, {"human_lost": 0}).reason
    assert "人裁掉格 3" in G.gate_uid(ok, {"human_lost": 3}).reason
    assert "变 gone [11]" in G.gate_uid(ok, {"human_lost": 0}, ruled_u={11, 12}).reason
    assert not G.gate_uid(None, {"human_lost": 0}).ok
    assert not G.gate_uid(ok, None).ok


def test_voids_gate_never_passes_with_voids():
    assert G.gate_voids({"voids": {}}).ok and G.gate_voids({}).ok
    r = G.gate_voids({"voids": {"n": 2, "fingerprint": "fp", "cells": [{"cell": "a"}, {"cell": "b"}]}})
    assert not r.ok and r.data["fingerprint"] == "fp" and r.data["n"] == 2
    assert not G.gate_voids(None).ok


def test_voids_gate_ignores_approved_flag():
    """演练报「已放行」也不算过：只看清单条数。"""
    assert not G.gate_voids({"voids": {"n": 1, "approved": True, "cells": [{"cell": "a"}]}}).ok


def test_pending(tmp_path):
    many = [("乙", False)] * 7 + [("乙", True)] * 3
    m, c = _packs(tmp_path, cand_decide={2: _decide(2, {1: many, 2: [("丙", True)] * 3})})
    r = G.gate_pending(VOL, [2], m, c)
    assert not r.ok and "p2 +7（限 5）" in r.reason
    assert G.gate_pending(VOL, [2], m, c, per_page_min=7).ok
    assert "全册新开 7（限 6）" in G.gate_pending(VOL, [2], m, c, per_page_min=7, per_vol=6).reason


def test_roundcheck_argv():
    job = PlannedJob(book="995ejelvk0", vol=VOL, pages=[133, 119], step_from="row_segment", force=False,
                     recipe=Recipe(vol=VOL, main_label="cv0.7.104-x-qtw029-vj1-a2", source_job=1, cv="abc",
                                   manager_min="0.7.92"),
                     triggers=[], rev_from=1, rev_to=2)
    a = G.roundcheck_argv(job, "cand", ledger_book="全唐文")
    s = " ".join(a)
    assert "--kind roundcheck" in s and "--pages 119,133" in s and "--rc-main cv0.7.104-x-qtw029-vj1-a2" in s
    assert "--rc-pack cand" in s and "--rc-ledger-book 全唐文" in s and "--cv abc" in s
    assert "--rc-main main" not in s


def test_purity_whole_index_normalized(tmp_path):
    """原图索引只有 mtime 变、页表只有 key 变：不算整册文件变了；sha 变了照算。"""
    m, c = _packs(tmp_path)
    (m / VOL / "_raw_index.json").write_text(json.dumps({"1.png": {"mtime": 1, "sha256": "a"}}), encoding="utf-8")
    (c / VOL / "_raw_index.json").write_text(json.dumps({"1.png": {"mtime": 2, "sha256": "a"}}), encoding="utf-8")
    for root, key in ((m, "k1"), (c, "k2")):
        d = root / VOL / "row_segment"
        d.mkdir()
        (d / "_page_map.json").write_text(json.dumps({"key": key, "rows": [1]}), encoding="utf-8")
        (d / "_manifest.jsonl").write_text("", encoding="utf-8")
    assert G.gate_purity(VOL, [2], m, c).ok
    (c / VOL / "_raw_index.json").write_text(json.dumps({"1.png": {"mtime": 2, "sha256": "b"}}), encoding="utf-8")
    assert "_raw_index.json" in G.gate_purity(VOL, [2], m, c).reason


def test_pending_reads_wrapped_layer_and_missing_page(tmp_path):
    """页 json 顶层是 {"seed_admit": …}（全唐文现行包）也要读到；要求的页没有定字产物算不过（不能空过）。"""
    many = [("乙", False)] * 7 + [("乙", True)] * 3
    m, c = _packs(tmp_path, cand_decide={2: {"seed_admit": _decide(2, {1: many, 2: [("丙", True)] * 3})}})
    r = G.gate_pending(VOL, [2], m, c)
    assert not r.ok and "p2 +7" in r.reason and r.data["pages"][0]["cells"] == 13
    assert "没有定字产物 [3]" in G.gate_pending(VOL, [2, 3], m, c, per_page_min=9).reason
    m2, c2 = _packs(tmp_path / "s", cand_decide={2: {"seed_admit": _decide(2, {1: [("乙", True)] * 3, 2: [("丁", True)] * 3})}})
    assert G.gate_scope(VOL, [2], m2, c2, set()).data["extra"] == [(2, 2)]


def test_gate_uid_reports_restore_blocked():
    r = G.gate_uid({"entered": 1, "gone": {}, "restore_blocked": [{"page": 7, "why": ["x"]}]}, {"human_lost": 0})
    assert not r.ok and "还原被挡的页 [7]" in r.reason
