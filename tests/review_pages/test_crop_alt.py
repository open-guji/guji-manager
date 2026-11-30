"""crop 认备选切法（alt_columns）：char_decide 选了备选切法的格（如 2:19:11:12a）也裁得出图。"""
import json

import pytest

PIL = pytest.importorskip("PIL.Image")
from guji_manager.review_pages import crop  # noqa: E402


def _page(tmp_path, alt_ids=("12a", "12b"), main_ids=("12",)):
    (tmp_path / "sh").mkdir(); (tmp_path / "pg").mkdir()
    PIL.new("L", (200, 100), 255).save(tmp_path / "pg" / "19.png")
    main = [{"col": 11, "chars": [{"id": f"2:19:11:{k}", "bbox_page": [10, 5, 29, 45]} for k in main_ids]},
            {"col": 10, "chars": [{"id": "2:19:10:1", "bbox_page": [40, 5, 59, 25]}]}]
    alt = [{"col": 11, "chars": [{"id": f"2:19:11:{k}", "bbox_page": [10 + 10 * j, 5, 18 + 10 * j, 15]}
                                 for j, k in enumerate(alt_ids)]}]
    (tmp_path / "sh" / "p0019.json").write_text(json.dumps({"char_index": {"columns": main, "alt_columns": alt}}))


def test_crop_alt_only_id(tmp_path):
    _page(tmp_path)
    r = crop.crop_cells(["2:19:11:12a", "2:19:10:1"], str(tmp_path / "sh"), str(tmp_path / "pg"), tmp_path / "o")
    assert r["missing"] == [] and len(r["ok"]) == 2
    assert PIL.open(tmp_path / "o" / "2_19_11_12a.png").size == (9, 11)


def test_crop_same_id_follows_alt_cols(tmp_path):
    """两份同号时：不给包读主切法框；包里收尾 alt_cols 含本列就读备选那份。"""
    _page(tmp_path, alt_ids=("12",), main_ids=("12",))
    r = crop.crop_cells(["2:19:11:12"], str(tmp_path / "sh"), str(tmp_path / "pg"), tmp_path / "o1")
    assert PIL.open(r["ok"][0]).size == (20, 41)
    cd = tmp_path / "pack" / "char_decide"; cd.mkdir(parents=True)
    (cd / "p0019.json").write_text(json.dumps({"char_decide": {"columns": [], "alt_cols": [11]}}))
    r = crop.crop_cells(["2:19:11:12"], str(tmp_path / "sh"), str(tmp_path / "pg"), tmp_path / "o2",
                        pack_dir=str(tmp_path / "pack"))
    assert PIL.open(r["ok"][0]).size == (9, 11)


def test_alt_cols_from_align_ref(tmp_path):
    ar = tmp_path / "pack" / "align_ref"; ar.mkdir(parents=True)
    (ar / "p0019.json").write_text(json.dumps({"align_ref": {"page": 19, "alt_cols": [3, 11]}}))
    assert crop.alt_cols_from_pack(str(tmp_path / "pack"), "2", 19) == {3, 11}
    assert crop.alt_cols_from_pack(None, "2", 19) == frozenset()


def test_column_images_alt(tmp_path):
    _page(tmp_path)
    r = crop.column_images(["2:19:11:12a"], str(tmp_path / "sh"), str(tmp_path / "pg"), tmp_path / "o", pad=0)
    assert "col_img" in r["2:19:11:12a"]


def test_white_bg(tmp_path):
    im = PIL.new("L", (20, 20), 180)
    for x in range(5, 10):
        for y in range(5, 10):
            im.putpixel((x, y), 40)
    im.putpixel((15, 15), 40)                       # 孤立斑点：去掉
    w = crop.white_bg(im)
    assert w.getpixel((0, 0)) == 255 and w.getpixel((7, 7)) == 40 and w.getpixel((15, 15)) == 255
    _page(tmp_path)
    r = crop.crop_cells(["2:19:10:1"], str(tmp_path / "sh"), str(tmp_path / "pg"), tmp_path / "o", white=True)
    assert len(r["ok"]) == 1


def test_exclusion_rebind_page_boxes_alt(tmp_path):
    from guji_manager.ops.exclusion_rebind import page_boxes
    sh = tmp_path / "b" / "cell_shrink"; sh.mkdir(parents=True)
    main = [{"col": 11, "chars": [{"id": "b:19:11:12", "bbox_page": [10, 5, 29, 45]}]}]
    alt = [{"col": 11, "chars": [{"id": "b:19:11:12", "bbox_page": [10, 5, 18, 15]}]}]
    (sh / "p0019.json").write_text(json.dumps({"char_index": {"columns": main, "alt_columns": alt}}))
    assert page_boxes(tmp_path, "b", 19)["b:19:11:12"] == [10, 5, 29, 45]
    cd = tmp_path / "b" / "char_decide"; cd.mkdir()
    (cd / "p0019.json").write_text(json.dumps({"char_decide": {"columns": [], "alt_cols": [11]}}))
    assert page_boxes(tmp_path, "b", 19)["b:19:11:12"] == [10, 5, 18, 15]
