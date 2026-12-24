"""淡印灰度页读图：册配置 `faint_binarize: [页号…]` 点名的页，读原图数墨时先转黑白（与 cv 读图一致）。

cv 在读图处对点名页按灰度 < `faint_binarize_thr`（缺省 185）转黑白（open_guji_cv.utils.faint_ink.binarize_faint，PR #2909）。
manager 里自己读原图、按 <128 数墨的检查（整列漏切、丢字、整页漏切）必须同口径，否则点名页会少报漏列和丢字。
没点名的页原样返回同一个对象（逐字节不变）。点名的页而装的 cv 没有这个函数：响亮报错 FaintInkUnavailable，不悄悄按旧法数。
不自动判灰度（脉经、康熙 03 整部本来就是灰度）。（GM2 12-24，CV2 请求）
"""
from __future__ import annotations

from pathlib import Path

DEFAULT_THR = 185


class FaintInkUnavailable(RuntimeError):
    """册配置点名了淡印页，但装的 cv 没有 utils.faint_ink.binarize_faint。"""


def faint_cfg(book_yaml) -> tuple[frozenset, int]:
    """读册 yaml 的 faint_binarize／faint_binarize_thr → (页号集合, 阈值)。没有 yaml／没点名 → (空集合, 185)。"""
    if book_yaml is None or not Path(book_yaml).exists():
        return frozenset(), DEFAULT_THR
    import yaml
    try:
        d = yaml.safe_load(Path(book_yaml).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return frozenset(), DEFAULT_THR
    fb = d.get("faint_binarize")
    pages: frozenset = frozenset()
    if fb is not None:
        # 写法与 cv core/book.py 的 _parse_faint_binarize 一致：写错一律报错，不静默变空
        if isinstance(fb, bool) or not isinstance(fb, (list, tuple)):
            raise ValueError(f"册配置 faint_binarize 要写页号整数列表（如 [4, 5, 9]），收到 {fb!r}")
        for x in fb:
            if isinstance(x, bool) or not isinstance(x, int) or x < 1:
                raise ValueError(f"册配置 faint_binarize 的元素要是 ≥1 的整数页号，收到 {x!r}（整个值 {fb!r}）")
        pages = frozenset(fb)
        if pages and d.get("ink") is not None:
            raise ValueError("册配置 faint_binarize 与 ink 不能同时写（cv 同样报错）")
    thr = d.get("faint_binarize_thr", DEFAULT_THR)
    if isinstance(thr, bool) or not isinstance(thr, int) or not 1 <= thr <= 254:
        raise ValueError(f"册配置 faint_binarize_thr 要是 1–254 的整数，收到 {thr!r}")
    return pages, int(thr)


def _binarize():
    try:
        from ._cv import faint_ink_mod
        binarize_faint = faint_ink_mod.binarize_faint
    except (ImportError, AttributeError) as e:
        raise FaintInkUnavailable("册配置点名了 faint_binarize 页，但装的 cv 没有 utils.faint_ink.binarize_faint（要带 PR #2909 的 cv 版本）；"
                                  "不按旧法数墨，以免少报漏列和丢字") from e
    return binarize_faint


def apply(img, page: int, cfg: tuple[frozenset, int]):
    """`img` 是 PIL.Image 或二维 numpy 灰度；点名页转黑白（同类型返回），其余原样（同一个对象）。"""
    pages, thr = cfg
    if img is None or int(page) not in pages:
        return img
    import numpy as np
    fn = _binarize()
    if hasattr(img, "convert"):
        from PIL import Image
        return Image.fromarray(fn(np.asarray(img.convert("L")), thr))
    return fn(img, thr)


def wrap_get(get, cfg: tuple[frozenset, int]):
    """给「页号→图」函数套上淡印转换；没点名页时返回原函数。"""
    if not cfg[0]:
        return get

    def _get(page):
        return apply(get(page), page, cfg)
    return _get
