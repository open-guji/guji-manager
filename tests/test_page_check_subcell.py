"""按页核：带「.」的圈内数字子格（5.1／5.2）按父格核；子格合框对不上父格仍算没过（KX 康熙第 3 册 26 格回放）。"""
import importlib.util, json
from pathlib import Path

_P = Path(__file__).resolve().parent.parent / "tools/dianjiao/ai_hold/按页核.py"
_s = importlib.util.spec_from_file_location("page_check", _P)
PC = importlib.util.module_from_spec(_s); _s.loader.exec_module(PC)


def _pack(tmp_path, ids):
    d = tmp_path / "cell_shrink"; d.mkdir()
    chars = [{"id": f"03:{i}", "bbox_page": b, "cell_type": "char"} for i, b in ids]
    (d / "p0027.json").write_text(json.dumps({"char_index": {"columns": [{"col": 1, "chars": chars}]}}), encoding="utf-8")
    return tmp_path


def _cells(sub_x=40):
    # 书文 cord 从左量，包 bbox_page 从右量；普通格 1:1 的包框 [40,0,60,20] 定出 width=100
    cells = [{"a": "27:1:1", "u": 3}, {"a": "27:7:5.1", "u": 1}, {"a": "27:7:5.2", "u": 2}]
    box = {"27:1:1": [40, 0, 20, 20], "27:7:5.1": [sub_x, 20, 20, 10], "27:7:5.2": [sub_x, 30, 20, 10]}
    led = {"map": {"03:27:1:1": 3, "03:27:7:5.1": 1, "03:27:7:5.2": 2}}
    return cells, box, led


PACK = [("27:1:1", [40, 0, 60, 20]), ("27:7:5", [40, 20, 60, 40])]


def test_subcells_checked_against_parent(tmp_path):
    cells, box, led = _cells()
    bl, bp = PC.check_page(cells, box, led, _pack(tmp_path, PACK), 27)
    assert bl == [] and bp == []


def test_subcells_box_off_parent_still_fails(tmp_path):
    cells, box, led = _cells(sub_x=0)
    bl, bp = PC.check_page(cells, box, led, _pack(tmp_path, PACK), 27)
    assert bp and "对不上父格" in bp[0][1]


def test_no_parent_in_pack_still_fails(tmp_path):
    cells, box, led = _cells()
    bl, bp = PC.check_page(cells, box, led, _pack(tmp_path, PACK[:1]), 27)
    assert bp and "无父格" in bp[0][1]
