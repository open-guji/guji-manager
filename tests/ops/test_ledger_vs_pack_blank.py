import json
from guji_manager.ops import ledger_vs_pack as LP


def test_blank_cells_in_row_segment_are_covered(tmp_path):
    vol = tmp_path / "29"
    (vol / "cell_shrink").mkdir(parents=True)
    (vol / "row_segment").mkdir()
    (vol / "cell_shrink" / "p0060.json").write_text(json.dumps({"char_index": {"columns": [{"chars": [{"id": "29:60:8:1"}]}]}}))
    (vol / "row_segment" / "p0060.json").write_text(json.dumps({"cells": {"columns": [
        {"col": 1, "cells": [{"slot": 1, "kind": "blank"}, {"slot": 2, "kind": "blank"}]}, {"col": 8, "cells": [{"slot": 1}]}]}}))
    assert LP.pack_cell_keys(tmp_path, "29") == {"60:8:1"}
    assert LP.row_segment_keys(tmp_path, "29") == {"60:1:1", "60:1:2", "60:8:1"}

    class Led:
        def current(self):
            return {"29:60:1:1": 1, "29:60:1:2": 2, "29:60:8:1": 3, "29:60:9:1": 4}
    r = LP.uncovered(Led(), tmp_path, "29", None)
    assert set(r["cells"]) == {"60:9:1"}
