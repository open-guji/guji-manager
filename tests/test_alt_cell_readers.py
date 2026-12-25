"""备选切法列（脉经 3／5 册，MJ 12-24）：按格号取格／字块键的读者要认收尾 alt_cols。
两本书：一本有备选列（读出备选那份的 patch_key），一本没有（结果与直接读主切法逐字相同）。"""
import json

from guji_manager.alt_cut import alt_cols_of_raw, cell_patch_key, cell_shrink_columns
from guji_manager.ops.lib_backfill import _seed_cells


def _col(col, book, keys):
    return {"col": col, "chars": [{"id": f"{book}:7:{col}:{i + 1}", "patch_key": k} for i, k in enumerate(keys)]}


def _write(root, book, alt):
    (root / book / "cell_shrink").mkdir(parents=True)
    (root / book / "char_decide").mkdir(parents=True)
    ci = {"columns": [_col(1, book, ["p0007c01s1", "p0007c01s2"]), _col(2, book, ["p0007c02s1", "p0007c02s2"])]}
    if alt:
        ci["alt_columns"] = [{**_col(2, book, ["p0007c02s1alt", "p0007c02s2alt"]), "alt_id": "a1"}]
    (root / book / "cell_shrink" / "p0007.json").write_text(json.dumps({"cell_shrink": {"char_index": ci}}), encoding="utf-8")
    dec = {"char_decide": {"columns": [_col(1, book, [None, None]), _col(2, book, [None, None])]}}
    if alt:
        dec["char_decide"]["alt_cols"] = {"2": "a1"}
    (root / book / "char_decide" / "p0007.json").write_text(json.dumps(dec), encoding="utf-8")


def test_seed_cells_reads_alt_column_when_listed(tmp_path):
    _write(tmp_path, "mj", alt=True)
    got = _seed_cells(tmp_path, "mj", "cell_shrink")
    assert got["mj:7:2:1"]["patch_key"] == "p0007c02s1alt"          # 备选列取备选那份
    assert got["mj:7:1:1"]["patch_key"] == "p0007c01s1"             # 其余列主切法


def test_seed_cells_unchanged_without_alt(tmp_path):
    _write(tmp_path, "dd", alt=False)
    got = _seed_cells(tmp_path, "dd", "cell_shrink")
    main = json.loads((tmp_path / "dd" / "cell_shrink" / "p0007.json").read_text())["cell_shrink"]["char_index"]["columns"]
    assert got == {r["id"]: r for c in main for r in c["chars"]}    # 没有备选列：与直接读主切法逐字相同


def test_cell_shrink_columns(tmp_path):
    _write(tmp_path, "mj", alt=True)
    ci = json.loads((tmp_path / "mj" / "cell_shrink" / "p0007.json").read_text())["cell_shrink"]
    cols = {c["col"]: c for c in cell_shrink_columns(ci, tmp_path / "mj", 7)}
    assert cols[2]["chars"][0]["patch_key"] == "p0007c02s1alt" and cols[1]["chars"][0]["patch_key"] == "p0007c01s1"


def test_cell_patch_key():
    assert cell_patch_key(7, 2, 1, "") == "p0007c02s1"                              # 没有备选：主切法键
    assert cell_patch_key(7, 2, 1, "a", alt_cols_of_raw({"2": "a1"})) == "p0007c02s1alta"
    assert cell_patch_key(7, 3, 1, "", alt_cols_of_raw({"2": "a1"})) == "p0007c03s1"   # 别的列不变
