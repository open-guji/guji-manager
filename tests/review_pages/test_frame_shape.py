"""字框形态标注页（frame_shape）：出页、浏览器里点一遍、门槛与读回。"""
import io

import pytest
from PIL import Image

from guji_manager.review_pages import build as B


def _png(tmp_path, name, c):
    p = tmp_path / name
    Image.new("L", (60, 60), c).save(p)
    return str(p)


def _items(tmp_path):
    return [
        dict(id="3:1:1:1", img=_png(tmp_path, "a.png", 200), after=_png(tmp_path, "a2.png", 250)),
        dict(id="3:1:1:2", img=_png(tmp_path, "b.png", 180)),
        dict(id="3:1:1:3", img=_png(tmp_path, "c.png", 190), note="多字框"),
    ]


def test_build(tmp_path):
    out = tmp_path / "p.html"
    st = B.build("frame_shape", _items(tmp_path), "殿本", out, per_page=2)
    assert st["items"] == 3 and st["pages"] == 2 and st["with_after"] == 1


pw = pytest.importorskip("playwright.sync_api")
from tests.review_pages.test_pages_browser import _open, browser  # noqa: E402,F401


def test_browser_gate_click_readback(browser, tmp_path):
    out = tmp_path / "p.html"
    B.build("frame_shape", _items(tmp_path), "殿本", out, per_page=2)
    page, errs = _open(browser, str(out))
    assert page.locator("#next").is_disabled()
    c1, c2 = ".card:nth-child(1)", ".card:nth-child(2)"
    page.click(f"{c2} button:has-text('无框')")
    page.click(f"{c1} button:has-text('八角')")
    assert page.locator("#next").is_disabled()                      # 有框要标完边、位置、连字、去框结果
    for t in ("左", "右", "单字整框", "分开", "干净"):
        page.click(f"{c1} button:text-is('{t}')")
    assert page.locator("#next").is_enabled()
    page.wait_for_timeout(1500)
    db = page.evaluate("window.__db")
    docs = {v["key"]: v for k, v in db.items() if "/i_" in k}
    d = docs["3:1:1:1"]
    assert (d["shape"], d["sides"], d["role"], d["touch"], d["after"]) == ("octagon", "LR", "whole", 0, "clean")
    assert docs["3:1:1:2"]["shape"] == "none"
    page2, errs2 = _open(browser, str(out), db=db)
    assert page2.locator("button.sel:has-text('八角')").count() == 1
    assert not errs and not errs2
