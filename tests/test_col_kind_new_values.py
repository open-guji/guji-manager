"""cv 产物 column 的 col_kind 加新值（title_sparse／roster_dense，CV2 12-22）时 manager 读口不报错、不当非正文筛掉。
manager 不按名字读 col_kind／col_kind_src；读 gate 列只看 reject／flags／admitted（GateManifest 的 col_kind 是自由字符串）。"""
from open_guji_cv.products.kinds.gate import GateManifest

from guji_manager.ops.page_kinds_report import table_cols_got
from guji_manager.render.overlay import gate_column_tier


def _col(n, kind):
    return {"col": n, "admitted": True, "content_x": [0, 10], "border_top": 0, "border_bottom": 100, "warped_size": [10, 100],
            "band_width": 10.0, **({"col_kind": kind, "col_kind_src": "cut"} if kind else {})}


def test_new_col_kinds_read_ok():
    d = {"admitted": True, "page": 1, "median_width": 10, "ref_w": 10, "column_widths": [10] * 4, "period": 10,
         "columns": [_col(1, "body"), _col(2, "title_sparse"), _col(3, "roster_dense"), _col(4, None)]}
    out = GateManifest.model_validate(d).model_dump()
    assert [c.get("col_kind") for c in out["columns"]] == ["body", "title_sparse", "roster_dense", None]
    assert all(c["admitted"] and gate_column_tier(c["reject"]) == "ok" for c in out["columns"])
    assert table_cols_got(out) == []
