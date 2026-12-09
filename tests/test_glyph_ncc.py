"""glyph-db ncc-check：库例图与现格字块 NCC（只读）。"""
import numpy as np

from guji_manager.ops import glyph_ncc as G


def _glyph(seed):
    r = np.random.default_rng(seed)
    a = np.zeros((60, 50), np.uint8)
    for _ in range(6):
        y, x = int(r.integers(5, 50)), int(r.integers(5, 40))
        a[y:y + 3, x:x + int(r.integers(8, 25))] = 255
        a[int(r.integers(5, 40)):int(r.integers(41, 55)), x:x + 3] = 255
    return a


def test_ncc_same_shifted_and_different():
    g = _glyph(1)
    assert G.ncc(g, g) == 1.0
    assert G.ncc(g, np.pad(g, ((5, 5), (8, 3)))) > 0.99      # 平移/留白不影响（裁墨框）
    assert G.ncc(g, _glyph(2)) < 0.9                          # 换了一个字


def test_ncc_blank_is_none():
    assert G.ncc(np.zeros((10, 10), np.uint8), _glyph(1)) is None


def test_write_tsv(tmp_path):
    G.write_tsv([{"key": "1:1:1:1", "char": "又", "ncc": 0.5, "reason": "low"}], tmp_path / "o.tsv")
    assert (tmp_path / "o.tsv").read_text(encoding="utf-8").startswith("key\tchar")
