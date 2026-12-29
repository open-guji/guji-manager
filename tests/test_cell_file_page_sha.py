"""点名表可选列 page_sha（页状态戳）读进点名格（GM3 12-28）：有就带进票，没有不带。"""
from guji_manager import land_web as LW


def test_cell_file_page_sha_optional(tmp_path):
    f = tmp_path / "c.tsv"
    f.write_text("册\tu\t字\t格号\t级别\t来源\t出处\t批\tpage_sha\n"
                 "04\t10\t己\t04:1:1:1\tai\tWYG\tGUJI-x-1\tb1\tabc123\n"
                 "04\t11\t己\t04:1:1:2\tai\tWYG\tGUJI-x-1\tb1\t\n", encoding="utf-8")
    rows = LW._read_cells(str(f))
    assert rows[0]["page_sha"] == "abc123" and "page_sha" not in rows[1]
