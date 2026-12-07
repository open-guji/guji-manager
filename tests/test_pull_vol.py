"""``guji db pull --vol <册>``：册号展开成 --only 路径（不连库，数据源是假的）。"""
import pytest

from guji_manager.datastore import workcopy_only as wo

PATHS = [
    "books/vol03.yaml", "books/vol04.yaml", "feedback/uid/vol03.jsonl", "feedback/uid/vol04.jsonl",
    "feedback/notes/vol03.jsonl", "feedback/anchors/vol04.jsonl", "feedback/events/vol03.jsonl",
    "feedback/lists/pending/qtw/vol03.items.jsonl", "feedback/lists/pending/qtw/vol04.items.jsonl",
    "feedback/lists/pending/qtw/xvol03.items.jsonl", "feedback/lists/proofing/qtw/vol03.pending.json",
]


class Src:
    def rows(self, table, ws=None, cols=None, **f):
        assert table == "source_files"
        pre = f.get("prefix")
        return [{"src_path": p} for p in PATHS if p.startswith(pre)]


def test_vol_paths_single():
    got = wo.vol_paths(Src(), "w", ["vol03"])
    assert got == ("books/vol03.yaml", "feedback/anchor_patches/vol03/", "feedback/lists/pending/qtw/vol03.items.jsonl",
                   "feedback/lists/proofing/qtw/vol03.pending.json", "feedback/notes/vol03.jsonl", "feedback/uid/vol03.jsonl")
    assert wo.norm_only(got)           # 都过 --only 的路径检查，事件（按批名）不在内


def test_vol_paths_missing_and_bad():
    assert "feedback/anchor_patches/vol04/" in wo.vol_paths(Src(), "w", ["vol04", "vol99"])
    with pytest.raises(SystemExit):
        wo.vol_paths(Src(), "w", ["vol99"])
    with pytest.raises(SystemExit):
        wo.vol_paths(Src(), "w", ["../x"])
