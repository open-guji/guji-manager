import pytest

from guji_manager import anchor_check as A

CELLS = {"12:5:17": [844, 2206, 923, 2288], "12:5:18": [844, 2120, 923, 2200], "12:6:1": [700, 2206, 779, 2288]}


def ev(bbox, key="03:12:5:17"):
    return {"id": "e1", "target": {"key": key, "anchor": {"u": 1, "bbox": bbox}}}


def test_judge():
    assert A.judge([844, 2206, 923, 2288], "12:5:17", CELLS) == "ok"
    assert A.judge([850, 2210, 925, 2290], "12:5:17", CELLS) == "ok"
    assert A.judge([844, 2120, 923, 2200], "12:5:17", CELLS) == "别格"            # 框落在 18 格上
    mirrored = [3000 - 923, 2206, 3000 - 844, 2288]                                # 页宽 3000 的镜像框
    assert A.judge(mirrored, "12:5:17", CELLS) == "对不上"


def test_check_events_modes(capsys, monkeypatch):
    mirrored = [3000 - 923, 2206, 3000 - 844, 2288]
    cells_of = lambda b, p: CELLS if (b, p) == ("03", 12) else None
    r = A.check_events([ev([844, 2206, 923, 2288]), ev(mirrored, "03:12:5:17"), {"id": "n", "target": {"key": "03:12:5:17", "anchor": {"u": 2}}}], cells_of, mode="warn")
    assert r["ok"] == 1 and r["对不上"] == ["e1"] and r["无框"] == 1
    assert "对不上 1" in capsys.readouterr().err
    with pytest.raises(ValueError):
        A.check_events([ev(mirrored)], cells_of, mode="reject")
    assert A.check_events([ev(mirrored)], cells_of, mode="off")["对不上"] == []
    r = A.check_events([ev(mirrored, "09:3:1:1")], cells_of, mode="reject")          # 没产物：不核不拒
    assert r["无产物"] == 1
