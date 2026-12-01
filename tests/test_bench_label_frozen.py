"""--label 撞缺省冻结包报错、护栏总表「上游」列（CV0 12-01：vline_track 六书 A/B 首批切字 bench 给了 --label
却被冻结包顶掉上游，两臂一样）。"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("open_guji_cv.eval.bench")

from guji_manager.bench import cli  # noqa: E402


def _spec(steps, mode="run", **kw):
    return SimpleNamespace(id="cut-x", steps=tuple(steps), mode=mode, **kw)


def _a(label=None, arg=None):
    return SimpleNamespace(label=label, arg=arg)


def test_label_clashes_with_default_frozen():
    cut = _spec(["row_segment", "cell_shrink"])                     # 切字类：缺省从 after-layout 起跑
    why = cli.label_frozen_clash(cut, _a("cv0.10.11-x-vton-26"))
    assert why and "after-layout" in why and "--arg frozen=none" in why
    assert cli.label_frozen_clash(cut, _a("L", ["frozen=none"])) is None          # 明说不用冻结包
    assert cli.label_frozen_clash(cut, _a("L", ["frozen=layout"])) is None        # 明说要冻结包：照办
    assert cli.label_frozen_clash(cut, _a(None)) is None                          # 没给 --label
    assert cli.label_frozen_clash(_spec(["border_detect"]), _a("L")) is None      # 第一大步从原图跑
    assert cli.label_frozen_clash(_spec(["glyph_match"], mode="read"), _a("L")) is None  # 只读现成产物


def test_upstream_src():
    assert cli.upstream_src({"env": {"layout_from": "label"}}) == "layout_from=label"
    assert cli.upstream_src({"env": {"layout_from": "frozen", "frozen": {"stage": "layout"}}}) == "layout_from=frozen"
    assert cli.upstream_src({"env": {"frozen": {"stage": "cut"}}}) == "冻结包 cut"
    assert cli.upstream_src({"env": {"products": {"26": "L1", "02": "L0"}}}) == "包 02:L0、26:L1"
    assert cli.upstream_src({"env": {}}) == "—" and cli.upstream_src(None) == "—"


def test_table_has_upstream_column(tmp_path):
    rows = [{"id": "#1", "bench": "cut-2d", "book": "988g89tszv", "pv": "x", "cls": "regressed", "reason": "r",
             "cmp": None, "skip": "", "src": "layout_from=frozen"}]
    f = tmp_path / "t.md"
    cli._write_table(f, rows, "总表")
    t = f.read_text(encoding="utf-8")
    assert "| 单 | bench · 书 | 主指标 | 上游 | 基线 |" in t and "| #1 | cut-2d · 988g89tszv | x | layout_from=frozen |" in t
