"""v01 出册条目按目录模式（guji-format spec/07 §3.3a）。"""
import json
from pathlib import Path

import pytest

from guji_manager.launch import v01


def test_vol_juan_unchanged():
    assert v01.parse_juan("3-6", "") == [3, 6]
    assert v01.parse_juan(None, "卷三至卷六") == [3, 6]
    assert v01.parse_juan(None, "卷三至卷六", "vol-juan") == [3, 6]


def test_collection_juan():
    assert v01.parse_juan("shang:12-16,qin:1", "全上古三代文卷十二至卷十六", "vol-collection-juan") == [
        {"collection": "shang", "juan": [12, 16]}, {"collection": "qin", "juan": [1, 1]}]


@pytest.mark.parametrize("spec", [None, "12-16", "Qin:1", "qin:3-2"])
def test_collection_juan_bad(spec):
    with pytest.raises(SystemExit):
        v01.parse_juan(spec, "卷十二至卷十六", "vol-collection-juan")


def test_text_layout_of(tmp_path: Path):
    (tmp_path / "workspace.yaml").write_text("id: x\n", encoding="utf-8")
    assert v01.text_layout_of(tmp_path) is None
    (tmp_path / "workspace.yaml").write_text("id: x\ntext_layout: {mode: vol-collection-juan, levels: {collection: 種}}\n", encoding="utf-8")
    assert v01.text_layout_of(tmp_path)["mode"] == "vol-collection-juan"
    (tmp_path / "workspace.yaml").write_text("id: x\ntext_layout: {mode: vol-part-juan}\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        v01.text_layout_of(tmp_path)
