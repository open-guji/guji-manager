import json
from pathlib import Path

from guji_manager.swap.booktext import _merge_fig_scope


def _w(p, figs):
    Path(p).write_text(json.dumps({"figures": figs}), encoding="utf-8")


def test_out_of_scope_figures_keep_old(tmp_path):
    fp = tmp_path / "38.fig.json"
    _w(fp, [{"id": "f51-3-21a", "page": 51}, {"id": "f65-1-1", "page": 65}])     # 导出：51 页图是新的，不该进
    _merge_fig_scope(fp, {"figures": [{"id": "f9-1-1", "page": 9}]}, {65})
    ids = [f["id"] for f in json.loads(fp.read_text(encoding="utf-8"))["figures"]]
    assert ids == ["f9-1-1", "f65-1-1"]


def test_no_figures_left_removes_file(tmp_path):
    fp = tmp_path / "38.fig.json"
    _w(fp, [{"id": "f51-3-21a", "page": 51}])
    _merge_fig_scope(fp, None, {65})
    assert not fp.exists()
