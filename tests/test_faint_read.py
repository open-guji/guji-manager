"""淡印灰度页读图统一（GM2 12-24，CV2 请求）：点名页转黑白，没点名页逐字节不变，缺 cv 函数响亮报错。"""
import sys
import types

import numpy as np
import pytest
from PIL import Image

from guji_manager import faint_read as FR
from guji_manager import page_leak as PL


def _fake_cv(monkeypatch):
    mod = types.ModuleType("open_guji_cv.utils.faint_ink")
    mod.binarize_faint = lambda g, thr=185: np.where(g < thr, 0, 255).astype(np.uint8)
    monkeypatch.setitem(sys.modules, "open_guji_cv.utils.faint_ink", mod)


def _book(tmp_path, named=True):
    raw = tmp_path / "raw"
    raw.mkdir()
    faint = np.full((40, 40), 255, np.uint8)
    faint[10:30, 10:30] = 150          # 淡墨：128–185 之间，<128 数不到
    for p in (1, 2):
        Image.fromarray(faint).save(raw / f"{p}.png")
    y = tmp_path / "b.yaml"
    y.write_text("raw_dir: raw\nraw_pattern: '{page}.png'\n" + ("faint_binarize: [2]\n" if named else ""), encoding="utf-8")
    return y


def test_named_page_binarized_others_unchanged(tmp_path, monkeypatch):
    _fake_cv(monkeypatch)
    y = _book(tmp_path)
    get = PL.raw_image_fn(tmp_path, y)
    a1, a2 = np.asarray(get(1)), np.asarray(get(2))
    assert (a1 < 128).sum() == 0                    # 没点名的页：原样，淡墨数不到
    assert (a2 < 128).sum() == 20 * 20              # 点名页：转黑白后全部算墨
    assert a1.tobytes() == np.asarray(Image.open(tmp_path / "raw" / "1.png").convert("L")).tobytes()


def test_no_config_is_identity(tmp_path, monkeypatch):
    y = _book(tmp_path, named=False)
    assert FR.faint_cfg(y) == (frozenset(), 185)
    img = np.zeros((4, 4), np.uint8)
    assert FR.apply(img, 2, FR.faint_cfg(y)) is img


def test_missing_cv_function_is_loud(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "open_guji_cv.utils.faint_ink", None)   # import 失败
    y = _book(tmp_path)
    get = PL.raw_image_fn(tmp_path, y)
    assert get(1) is not None                      # 没点名的页照常
    with pytest.raises(FR.FaintInkUnavailable):
        get(2)


def test_thr_from_yaml(tmp_path, monkeypatch):
    _fake_cv(monkeypatch)
    y = tmp_path / "t.yaml"
    y.write_text("faint_binarize: [3]\nfaint_binarize_thr: 140\n", encoding="utf-8")
    assert FR.faint_cfg(y) == (frozenset({3}), 140)
    g = np.full((4, 4), 150, np.uint8)
    assert (FR.apply(g, 3, FR.faint_cfg(y)) == 255).all()      # 150 ≥ 140 → 底


def test_strict_parse(tmp_path):
    for body in ("faint_binarize: 5\n", "faint_binarize: [0]\n", "faint_binarize: ['a']\n", "faint_binarize: [2]\nink: x\n",
                 "faint_binarize: [2]\nfaint_binarize_thr: 300\n"):
        y = tmp_path / "s.yaml"
        y.write_text(body, encoding="utf-8")
        with pytest.raises(ValueError):
            FR.faint_cfg(y)


def test_blank_to_cell_ink_outside(tmp_path, monkeypatch):
    from guji_manager.ops import blank_to_cell as B
    _fake_cv(monkeypatch)
    g = np.full((200, 200), 255, np.uint8)
    g[100:140, 100:140] = 150          # 框右侧、淡墨
    img = Image.fromarray(g)
    box = [40, 100, 60, 40]            # 右边紧邻处 x=100..140 有淡墨
    assert B.ink_outside(img, box) == {}                                         # 照旧：淡墨 <128 数不到
    cfg = (frozenset({7}), 185)
    assert "右" in B.ink_outside(img, box, page=7, faint=cfg)                    # 点名页：转黑白后查到
    assert B.ink_outside(img, box, page=8, faint=cfg) == {}                      # 没点名页：不变
