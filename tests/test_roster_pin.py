import numpy as np
import pytest
from guji_manager.ops import roster_pin as RP


def test_parse_runs():
    assert RP.parse_runs("7b,4s") == [(7, "big"), (4, "small")]
    with pytest.raises(ValueError):
        RP.parse_runs("7x")


def test_fit_cuts_snaps_to_valleys():
    # 3 大字（字距 100，墨 70）＋2 小字（字距 82，墨 55）连排，字间留空
    prof = np.zeros(600, np.float32)
    start, ink = 20, []
    for pitch, w in [(100, 70)] * 3 + [(82, 55)] * 2:
        ink.append((start + 15, start + 15 + w))
        start += pitch
    for a, b in ink:
        prof[a:b] = 50
    cuts = RP.fit_cuts(prof, [(3, "big"), (2, "small")])
    assert len(cuts) == 6 and all(x < y for x, y in zip(cuts, cuts[1:]))
    assert abs(cuts[0] - ink[0][0]) <= 1 and abs(cuts[-1] - ink[-1][1]) <= 1
    for (a, b), lo, hi in zip(ink, cuts, cuts[1:]):
        assert lo <= (a + b) / 2 <= hi        # 每格框住自己那个字的中心
