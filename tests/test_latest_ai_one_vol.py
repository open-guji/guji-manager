"""latest_ai_confirms／human_ruled_u 只收单册的行（GM2 12-27）：u 每册各自编号，多册混进来会跨册撞号。"""
import pytest

from guji_manager.launch.v01 import human_ruled_u, latest_ai_confirms


def _r(book, key, u, v="還", ts="2026-12-01T00:00:00Z"):
    return {"book": book, "cell_key": key, "u": u, "value": v, "kind": "confirm", "unit": "cell", "ts": ts, "seq": 1}


def test_single_vol_mixed_spellings_ok():
    rows = [_r("07", "07:1:1:1", 5), _r("7", "007:1:1:2", 6), _r("988g44mdch", "07:1:1:3", 7)]
    assert set(latest_ai_confirms(rows)) == {5, 6, 7}
    assert human_ruled_u(rows) == {5, 6, 7}


def test_multi_vol_raises():
    rows = [_r("07", "07:1:1:1", 5), _r("13", "13:1:1:1", 5, "遺")]
    with pytest.raises(ValueError, match="多个册"):
        latest_ai_confirms(rows)
    with pytest.raises(ValueError, match="多个册"):
        human_ruled_u(rows)
