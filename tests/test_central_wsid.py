import json

import pytest

from guji_manager.review.answers import central_wsid as _cw
from guji_manager._cv import central_marker, workspace_root


def central_wsid(d, w):
    return _cw(d, w, marker=central_marker, root_fn=workspace_root)


def _mk(d, ws):
    d.mkdir(parents=True, exist_ok=True)
    (d / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")


def test_workspace_marker_first(tmp_path):
    w, dd = tmp_path / "w", tmp_path / "dd"
    _mk(w, "wsA")
    dd.mkdir()
    assert central_wsid(dd, w) == "wsA"            # 数据目录没有、-w 里有：用 -w 的


def test_data_dir_when_workspace_has_none(tmp_path):
    w, dd = tmp_path / "w", tmp_path / "dd"
    w.mkdir()
    _mk(dd, "wsB")
    assert central_wsid(dd, w) == "wsB"


def test_conflict_raises_and_none_is_empty(tmp_path):
    w, dd = tmp_path / "w", tmp_path / "dd"
    _mk(w, "wsA")
    _mk(dd, "wsB")
    with pytest.raises(RuntimeError, match="不一致"):
        central_wsid(dd, w)
    e1, e2 = tmp_path / "e1", tmp_path / "e2"
    e1.mkdir(); e2.mkdir()
    assert central_wsid(e1, e2) == ""
    assert central_wsid(None, e2) == ""
