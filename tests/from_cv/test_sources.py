"""原图页图（datastore/sources.py）：生成、发布、换页、取回，全部用假 Worker 与本地缓存，不上网。"""
import io
import json
import zipfile

import pytest
from PIL import Image

from guji_manager.datastore import sources as S
from open_guji_cv.datastore.client import BlobCache, CentralError


class FakeSrc:
    """只认 /v1/packs（正式桶），按名字只增不改，同名再存回 409。"""
    branch = "main"

    def __init__(self):
        self.objs = {}

    def _call(self, method, path, query=None, data=None, raw=False, **kw):
        import urllib.parse
        assert query["bucket"] == "main"
        if path == "/v1/packs":
            pre = query["prefix"]
            return {"packs": [{"key": k, "bytes": len(v)} for k, v in sorted(self.objs.items()) if k.startswith(pre)]}
        key = urllib.parse.unquote(path[len("/v1/packs/"):])
        if method == "PUT":
            if key in self.objs:
                raise CentralError(409, "exists", key)
            self.objs[key] = data
            return {"key": key}
        if key not in self.objs:
            raise CentralError(404, "not_found", key)
        return self.objs[key]


def _tif(w, h, mode="1", ink=(5, 5)):
    im = Image.new(mode, (w, h), 1 if mode == "1" else 255)
    im.putpixel(ink, 0)
    b = io.BytesIO()
    im.save(b, "TIFF")
    return b.getvalue()


def _zip(tmp_path, leaves):
    p = tmp_path / "x_tif.zip"
    with zipfile.ZipFile(p, "w") as z:
        for i, data in enumerate(leaves, 1):
            z.writestr(f"x_tif/x_{i:04d}.tif", data)
    return p


def _publish(src, pages, blobs, uploaded, **kw):
    t = S.new_table("96mid1ogzk", "11", ws="ws-x", book="vol11", sources=[], pages=pages, **kw)
    return S.publish(src, t, blobs, by="test", why="t", upload=lambda b: uploaded.update(b))


def test_spreads_finds_fold_in_margins(tmp_path):
    """对开图：书脊折痕在天头地脚里是唯一的暗线；版框里另画一条更黑的竖线，不能被它带偏。"""
    from PIL import ImageDraw

    from guji_manager.datastore import spreads as SP
    W, H, fold = 1000, 700, 520
    im = Image.new("L", (W, H), 225)
    d = ImageDraw.Draw(im)
    d.rectangle([60, 100, fold - 8, 620], outline=20, width=6)           # 右半叶版框
    d.rectangle([fold + 8, 100, W - 60, 620], outline=20, width=6)       # 左半叶版框
    d.line([(fold - 30, 100), (fold - 30, 620)], fill=0, width=8)        # 版框里的栏线（更黑）
    d.line([(fold, 0), (fold, H)], fill=150, width=3)                    # 折痕（浅）
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "PNG")
    cover = io.BytesIO()
    Image.new("RGB", (400, 700), "white").save(cover, "PNG")
    z = tmp_path / "leaves.zip"
    with zipfile.ZipFile(z, "w") as zz:
        zz.writestr("s_0001.png", cover.getvalue())                     # 书衣单页：不拆
        zz.writestr("s_0002.png", buf.getvalue())
    rows, diag = SP.detect(z, "01")
    assert [r["canvas_seq"] for r in rows] == ["0002a", "0002b"]
    x = rows[1]["xywh"][2]
    assert abs(x - fold) <= 4 and rows[0]["xywh"] == [x, 0, W - x, H]
    assert not diag[0]["weak"]
    SP.sheet(z, diag, tmp_path / "sheet.png")
    assert (tmp_path / "sheet.png").exists()


def test_build_from_zip_parallel_same_bytes(tmp_path):
    """进程池并行编码：页序、sha、字节与串行逐位相同（拆页 + 整叶混合，够开池的页数）。"""
    leaves = [_tif(60 + i, 80, "L", ink=(i % 50, 5)) for i in range(10)]
    z = _zip(tmp_path, leaves)
    splits = {3: [{"part": "a", "crop": [30, 0, 33, 80]}, {"part": "b", "crop": [0, 0, 30, 80]}]}
    p1, b1 = S.build_from_zip(z, splits=splits, workers=1)
    p4, b4 = S.build_from_zip(z, splits=splits, workers=4)
    assert p1 == p4 and b1 == b4
    assert len(p1) == 11 and [p["page"] for p in p1] == list(range(1, 12))


def test_spreads_blank_leaf_midline_not_weak(tmp_path):
    """空白护叶没有折痕可找：按中线拆、记 blank，不再留人看；有字的叶折痕弱仍报 weak。"""
    from guji_manager.datastore import spreads as SP
    W, H = 1000, 700
    blank = io.BytesIO()
    Image.new("RGB", (W, H), (225, 225, 225)).save(blank, "PNG")
    z = tmp_path / "leaves.zip"
    with zipfile.ZipFile(z, "w") as zz:
        zz.writestr("s_0001.png", blank.getvalue())
    rows, diag = SP.detect(z, "01")
    assert diag[0]["blank"] and not diag[0]["weak"] and diag[0]["x"] == W // 2
    assert rows[0]["xywh"] == [W // 2, 0, W - W // 2, H]


def test_encode_level_same_pixels_new_sha(tmp_path):
    im = Image.new("RGB", (200, 100), (200, 190, 180))
    a, b = S.encode_page(im), S.encode_page(im, S.FAST_LEVEL)
    assert a != b and list(Image.open(io.BytesIO(a)).getdata()) == list(Image.open(io.BytesIO(b)).getdata())
    z = _zip(tmp_path, [_tif(40, 50, "L")])
    p0, _ = S.build_from_zip(z)
    p1, _ = S.build_from_zip(z, level=S.FAST_LEVEL)
    assert p0[0]["sha256"] != p1[0]["sha256"]


def test_png_level_rule(monkeypatch):
    """统一规矩：显式 > 已有页表沿用 > --expect 用 /1 > 新册 /2。"""
    from types import SimpleNamespace as NS

    from guji_manager import cli_source as C
    def prev(enc):
        monkeypatch.setattr(S, "read_table", lambda *a, **k: {"encoding": enc} if enc else (_ for _ in ()).throw(KeyError("无")))
    a = lambda **k: NS(book_id="b", png_level=None, expect=None, **k)   # noqa: E731
    prev(None)
    assert C._png_level(a(), None, S, "01") == (1, S.ENCODING_FAST)
    assert C._png_level(NS(book_id="b", png_level=None, expect="x.json"), None, S, "01") == (None, S.ENCODING)
    assert C._png_level(NS(book_id="b", png_level=0, expect=None), None, S, "01") == (None, S.ENCODING)
    prev(S.ENCODING)
    assert C._png_level(a(), None, S, "01") == (None, S.ENCODING)
    prev(S.ENCODING_FAST)
    assert C._png_level(a(), None, S, "01") == (1, S.ENCODING_FAST)
