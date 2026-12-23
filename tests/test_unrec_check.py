import json

from guji_manager.ops import unrec_check as U


def _book(tmp_path, cells):
    d = tmp_path / "Book" / "x" / "y" / "z" / "wsxyz" / "default"
    d.mkdir(parents=True)
    (d / "01.char.json").write_text(json.dumps({"pages": [{"columns": [{"cells": cells}]}]}), encoding="utf-8")


def test_find_counts_only_unfinished_unhung(tmp_path):
    _book(tmp_path, [{"a": "1:1:1", "c": "字"}, {"a": "1:1:2", "c": "□", "unk": "无法识别"}, {"a": "1:1:3", "c": "字"}])

    def q(sql, p=None):
        if "FROM text_decision" in sql:
            return [["001:1:1:1", "2020-01-01T00:00:00Z", 1], ["001:1:1:2", "2020-01-01T00:00:00Z", 1], ["001:1:1:3", "2020-01-01T00:00:00Z", 1]]
        return [["open", "001", 1]] if p[1] == "1:1:3" else []
    miss = U.find(["wsxyz"], 2, tmp_path, q)
    assert [m["cell"] for m in miss] == ["001:1:1:1"] and miss[0]["card"] == "无卡"
