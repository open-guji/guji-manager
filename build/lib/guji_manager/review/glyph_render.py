"""字体现渲单个字的字形小图（给看图对照图用）：I.Ming 优先，没有的字用 Jigmo 兜底；两套都没有返回 None。

原来 land 给每个相似字出一张按内容寻址的字形图传 R2／COS（`alt[].g`）；2026-12-04 起网站不再用这些图（扩展区字靠网页字体），
这里只留「现渲一张」给 `review/vis_review` 拼对照图。
"""
from __future__ import annotations

TILE, INK = 96, 0.80


def glyph_tile(img):
    """256² 灰度数组 → 96×96 的 PIL 灰度图（裁到墨迹框、字面占 80%、居中）。"""
    from PIL import Image
    im = Image.fromarray(img).convert("L")
    bbox = Image.eval(im, lambda v: 255 - v).getbbox()
    if bbox:
        im = im.crop(bbox)
    k = TILE * INK / max(im.width, im.height)
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    t = Image.new("L", (TILE, TILE), 255)
    t.paste(im, ((TILE - im.width) // 2, (TILE - im.height) // 2))
    return t


def renderer():
    """返回 render(ch) → PIL 灰度图或 None；找不到字体档时返回 None（调用方不出字形图）。"""
    from .. import _cv
    GS = _cv.clustering_glyph_selfcheck
    rs = [r for r in (GS.font_renderer(f) for f in ("iming", "jigmo")) if r]
    if not rs:
        return None

    def render(ch: str):
        for r in rs:
            im = r.render(ch)
            if im is not None:
                return glyph_tile(im)
        return None
    return render
