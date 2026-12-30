"""table_land.collect_table_pending：只收表内缺字/unk，不误捞正常字或非表格列。"""
from guji_manager.ops.table_land import collect_table_pending


def test_collect_table_pending_filters_strictly():
    char = {
        "pages": [
            {
                "page": 8,
                "columns": [
                    {
                        "col": 1010101,
                        "kind": "table",
                        "cells": [
                            {"a": "8:1010101:1", "u": 1, "c": "漢"},
                            {"a": "8:1010101:2", "u": 2, "c": "□"},
                            {"a": "8:1010101:3", "u": 3, "c": "▣"},
                            {"a": "8:1010101:4", "u": 4, "c": ""},
                            {"a": "8:1010101:5", "u": 5, "c": "侯", "unk": "字迹模糊"},
                        ],
                    },
                    {
                        "col": 1,
                        "cells": [{"a": "8:1:1", "u": 6, "c": "□"}],
                    },
                ],
            },
            {
                "page": 9,
                "columns": [
                    {
                        "col": 1010101,
                        "kind": "table",
                        "cells": [{"a": "9:1010101:1", "u": 7, "c": "□"}],
                    }
                ],
            },
        ]
    }
    got = collect_table_pending(char, [8])
    assert [x["cell"] for x in got] == [
        "8:1010101:2",
        "8:1010101:3",
        "8:1010101:4",
        "8:1010101:5",
    ]
    assert [x["reason"] for x in got] == [
        "ref_lacuna",
        "ref_lacuna",
        "ref_lacuna",
        "lib_unrecognized",
    ]
