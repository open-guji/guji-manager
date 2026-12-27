import json

import pytest

from guji_manager.formats import guji_char_cord as cc
from guji_manager.ops import revert_blank_cells as R


def mk(tmp_path, ws, punct=None, entity=None):
    d = tmp_path / "Book" / "a" / "b" / "c" / ws / "default"
    d.mkdir(parents=True)
    cells = [{"a": "5:1:1", "c": "字", "u": 1}, {"a": "5:1:2", "c": "□", "u": 2, "lacuna": True}]
    (d / "3.char.json").write_text(cc.dumps({"pages": [{"page": 5, "columns": [{"col": 1, "cells": cells}]}]}), encoding="utf-8")
    (d / "3.cord.json").write_text(cc.dumps({"pages": [{"page": 5, "cells": [{"a": "5:1:1", "box": [1, 2, 3, 4]}, {"a": "5:1:2", "box": [1, 2, 3, 4]}]}]}), encoding="utf-8")
    (d / "3.punct.json").write_text(json.dumps(punct or []), encoding="utf-8")
    (d / "3.entity.json").write_text(json.dumps(entity or []), encoding="utf-8")
    return d


@pytest.mark.parametrize("ws", ["988g44mdch", "988g25ri0x"])      # 两本书：目录名不同，按工作区 id 找
def test_plain_blank_removed(tmp_path, ws):
    d = mk(tmp_path, ws)
    r = R.revert(tmp_path, ws, "03", 5, ["5:1:2"], validate=False)
    assert r["removed"] == ["5:1:2"] and r["cord_removed"] == 1
    assert "5:1:2" not in (d / "3.char.json").read_text(encoding="utf-8")


def test_hanging_punct_blocks_whole_page(tmp_path):
    d = mk(tmp_path, "988g44mdch", punct=[{"mark": "。", "anchor": "5:1:2", "u": 2}])
    before = (d / "3.char.json").read_text(encoding="utf-8")
    with pytest.raises(R.Blocked, match="挂着"):
        R.revert(tmp_path, "988g44mdch", "03", 5, ["5:1:2"], validate=False)
    assert (d / "3.char.json").read_text(encoding="utf-8") == before


def test_entity_hanging_by_u_and_nonblank_refused(tmp_path):
    mk(tmp_path, "988g25ri0x", entity=[{"text": "x", "anchor": {"start": "5:1:1", "end": "5:1:1"}, "u_start": 2, "u_end": 2}])
    with pytest.raises(R.Blocked, match="挂着"):
        R.revert(tmp_path, "988g25ri0x", "03", 5, ["5:1:2"], validate=False)
    with pytest.raises(R.Blocked, match="不是 □"):
        R.revert(tmp_path, "988g25ri0x", "03", 5, ["5:1:1"], validate=False)


def test_validate_required_by_default(tmp_path):
    mk(tmp_path, "988g44mdch")
    with pytest.raises(R.Blocked, match="没法全量校验"):
        R.revert(tmp_path, "988g44mdch", "03", 5, ["5:1:2"])


def test_char_ok_allows_named_frame_stroke_only(tmp_path):
    d = mk(tmp_path, "988mhdsvsz")
    with pytest.raises(R.Blocked, match="不是 □"):
        R.revert(tmp_path, "988mhdsvsz", "03", 5, ["5:1:1"], validate=False, char_ok="丨")   # 「字」不在放行字里
    t = (d / "3.char.json").read_text(encoding="utf-8").replace('"字"', '"丨"')
    (d / "3.char.json").write_text(t, encoding="utf-8")
    r = R.revert(tmp_path, "988mhdsvsz", "03", 5, ["5:1:1"], validate=False, char_ok="丨")
    assert r["removed"] == ["5:1:1"]
