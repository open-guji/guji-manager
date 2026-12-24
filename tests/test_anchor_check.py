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


def _cells_many(n=6):
    return {f"12:{c}:1": [100 * c, 2000, 100 * c + 79, 2080] for c in range(1, n + 1)}


def _mirror(b, W=3000):
    return [W - b[2], b[1], W - b[0], b[3]]


def test_batch_mirror_rejected_by_default(monkeypatch):
    monkeypatch.delenv("GUJI_ANCHOR_CHECK", raising=False)
    monkeypatch.delenv("GUJI_ANCHOR_CHECK_ALLOW", raising=False)
    cells = _cells_many()
    evs = [ev(_mirror(cells[f"12:{c}:1"]), f"03:12:{c}:1") for c in range(1, 7)]
    with pytest.raises(ValueError) as ei:
        A.check_events(evs, lambda b, p: cells)
    assert "镜像" in str(ei.value) and "GUJI_ANCHOR_CHECK_ALLOW" in str(ei.value)


def test_batch_majority_wrong_rejected_and_allow(monkeypatch, capsys):
    monkeypatch.delenv("GUJI_ANCHOR_CHECK", raising=False)
    cells = _cells_many()
    evs = [ev([5000 + c, 100, 5079 + c, 180], f"03:12:{c}:1") for c in range(1, 5)] + [ev(cells["12:5:1"], "03:12:5:1")]
    monkeypatch.delenv("GUJI_ANCHOR_CHECK_ALLOW", raising=False)
    with pytest.raises(ValueError):
        A.check_events(evs, lambda b, p: cells)
    monkeypatch.setenv("GUJI_ANCHOR_CHECK_ALLOW", "旧人裁补写带旧框")
    r = A.check_events(evs, lambda b, p: cells)
    assert len(r["对不上"]) == 4 and "已按 GUJI_ANCHOR_CHECK_ALLOW 放行" in capsys.readouterr().err
    monkeypatch.setenv("GUJI_ANCHOR_CHECK_ALLOW", "短")           # 理由太短不算
    with pytest.raises(ValueError):
        A.check_events(evs, lambda b, p: cells)


def test_single_wrong_in_good_batch_only_warns(monkeypatch):
    monkeypatch.delenv("GUJI_ANCHOR_CHECK", raising=False)
    monkeypatch.delenv("GUJI_ANCHOR_CHECK_ALLOW", raising=False)
    cells = _cells_many()
    evs = [ev(cells[f"12:{c}:1"], f"03:12:{c}:1") for c in range(1, 6)] + [ev([9000, 1, 9079, 80], "03:12:6:1")]
    assert len(A.check_events(evs, lambda b, p: cells)["对不上"]) == 1
