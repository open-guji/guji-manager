"""审页图：按 cell_shrink 的字框裁（不按 row_segment 的 quad 裁）。

quad 是行切分给的列内格，左右常带进栏线、上下带进邻字，人看了会当成切分有问题；
cell_shrink 收紧后的 `char_index.columns[].chars[].bbox_page` 才是字本身。
bbox_page 是右上角原点（x 从右往左数）：x_img = W − 1 − x，取整走 cv `cell_image.to_tl_box`（`tl_box`）。

格号 `<册>:<页>:<列>:<序>`；页图、cell_shrink 文件按册号与页号找，路径模板可用 {vol} {page} {page4}。
需要 Pillow（只在裁图时导入）。
"""
from __future__ import annotations
from ..products_io import decide_page_dir
from ..products_io import layer_strict
from ..alt_cut import page_alt_cols, pick_columns as _pick_columns

import json
from collections import defaultdict
from pathlib import Path


def tl_box(bbox_tr, width: int) -> tuple[int, int, int, int]:
    """右上原点框 → 左上原点整数框 `[x0,y0,x1,y1)`。统一走 cv 取图入口 `feedback.cell_image.to_tl_box`
    （CV0 12-02 群发，口径见 cv `doc/参考/取图口径.md`）；W 是所裁那张图自己的宽。
    cv 还没有 `cell_image`（< #2514 那版）时按同口径本地算，cv 发版普及后可删这段兜底。"""
    try:
        from .._cv import to_tl_box
    except (ImportError, AttributeError):
        import math
        x0, y0, x1, y1 = (float(v) for v in bbox_tr)
        return (math.floor(width - 1 - x1), math.floor(y0), math.ceil(width - 1 - x0) + 1, math.ceil(y1) + 1)
    return tuple(to_tl_box(bbox_tr, width))


def to_image_box(bbox_page, width: int, pad: int = 0) -> tuple[int, int, int, int]:
    """右上角原点的 [x0, y0, x1, y1] → PIL crop 用的 (left, top, right, bottom)，四周外扩 `pad`、左右夹在图内。"""
    left, top, right, bottom = tl_box(bbox_page, width)
    return max(0, left - pad), max(0, top - pad), min(width, right + pad), bottom + pad


def _fmt(tpl: str, vol: str, page: int) -> str:
    return tpl.format(vol=vol, page=page, page4=f"{page:04d}")


def _char_index(shrink_json) -> dict:
    d = json.loads(Path(shrink_json).read_text(encoding="utf-8"))
    return d.get("char_index") or d.get("cell_shrink", {}).get("char_index") or {}


def alt_cols_from_pack(pack_dir: str | None, vol: str, page: int) -> frozenset:
    """收尾产物（char_decide／旧名 seed_admit）的 `alt_cols`，没有再读 align_ref 的；`pack_dir` 可带 {vol}。"""
    return page_alt_cols(Path(_fmt(pack_dir, vol, page)), page) if pack_dir else frozenset()


def load_boxes(shrink_json, alt_cols=(), want=()) -> dict[str, list]:
    """格号 → bbox_page。改用备选切法的列读 `alt_columns`（见 `_pick_columns`）。"""
    cols = _pick_columns(_char_index(shrink_json), alt_cols, want)
    return {c["id"]: c.get("bbox_page") for col in cols for c in col.get("chars", [])}


def _otsu(h: list[int]) -> int:
    n = sum(h)
    tot = sum(i * v for i, v in enumerate(h))
    wb = sb = 0
    best, thresh = -1.0, 127
    for t in range(256):
        wb += h[t]
        if wb == 0:
            continue
        wf = n - wb
        if wf == 0:
            break
        sb += t * h[t]
        mb, mf = sb / wb, (tot - sb) / wf
        v = wb * wf * (mb - mf) ** 2
        if v > best:
            best, thresh = v, t
    return thresh


def white_bg(im, thresh: int | None = None, min_area: int = 12):
    """灰度图 → 白底（灰度×墨掩膜）：3×3 高斯模糊后 Otsu 定墨掩膜，去掉面积 < `min_area` 像素的连通块（纸纹斑点），
    掩膜内留原灰度、掩膜外置 255。口径同 MJ 脉经审页（11-29）；MJ 另把墨灰度拉伸（减 5% 分位×0.8、封顶 200），这里不拉。"""
    from PIL import ImageFilter
    blur = im.filter(ImageFilter.GaussianBlur(1))
    if thresh is None:
        thresh = _otsu(blur.histogram()[:256])
    W, H = im.size
    bp = blur.load()
    ink = [[bp[x, y] <= thresh for x in range(W)] for y in range(H)]
    if min_area > 1:
        seen = [[False] * W for _ in range(H)]
        for y0 in range(H):
            for x0 in range(W):
                if not ink[y0][x0] or seen[y0][x0]:
                    continue
                comp, st = [], [(x0, y0)]
                seen[y0][x0] = True
                while st:
                    x, y = st.pop(); comp.append((x, y))
                    for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                        if 0 <= nx < W and 0 <= ny < H and ink[ny][nx] and not seen[ny][nx]:
                            seen[ny][nx] = True; st.append((nx, ny))
                if len(comp) < min_area:
                    for x, y in comp:
                        ink[y][x] = False
    out = im.copy()
    op, ip = out.load(), im.load()
    for y in range(H):
        for x in range(W):
            op[x, y] = ip[x, y] if ink[y][x] else 255
    return out


def crop_cells(ids, shrink_dir: str, pages_dir: str, out_dir, page_name: str = "{page}.png",
               pad: int = 0, pack_dir: str | None = None, white: bool = False) -> dict:
    """按字框裁图。`pack_dir`（可带 {vol}）给了就按收尾产物的 `alt_cols` 换列；`white` 出白底图。"""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    by_page: dict[tuple[str, int], list[str]] = defaultdict(list)
    for i in ids:
        v, p = i.split(":")[:2]
        by_page[(v, int(p))].append(i)
    ok, missing = [], []
    for (v, p), cs in sorted(by_page.items()):
        sj = Path(_fmt(shrink_dir, v, p)) / f"p{p:04d}.json"
        pg = Path(_fmt(pages_dir, v, p)) / _fmt(page_name, v, p)
        if not sj.exists() or not pg.exists():
            missing += cs
            continue
        boxes = load_boxes(sj, alt_cols_from_pack(pack_dir, v, p), cs)
        im = Image.open(pg).convert("L")
        for i in cs:
            b = boxes.get(i)
            if not b:
                missing.append(i)
                continue
            f = out / (i.replace(":", "_") + ".png")
            cr = im.crop(to_image_box(b, im.width, pad))
            (white_bg(cr) if white else cr).save(f)
            ok.append(str(f))
    return {"ok": ok, "missing": missing}


# ---- 难认字页：整列图（本格红框）＋左右邻列图＋同列上下文（1.6 起 char_card 支持；只用于难认字页，低把握页不带） ----

def _col_boxes(shrink_json, alt_cols=(), want=()) -> dict[int, list[tuple[str, list]]]:
    """页内 {列号: [(格号, bbox_page), …]}（按格序）；改用备选切法的列取 `alt_columns` 那份。"""
    cols = _pick_columns(_char_index(shrink_json), alt_cols, want)
    return {c["col"]: [(x["id"], x.get("bbox_page")) for x in c.get("chars", []) if x.get("bbox_page")] for c in cols}


def _col_union(boxes: list[tuple[str, list]], pad: int):
    x0 = min(b[0] for _, b in boxes); y0 = min(b[1] for _, b in boxes)
    x1 = max(b[2] for _, b in boxes); y1 = max(b[3] for _, b in boxes)
    return [x0, y0, x1, y1], pad


def ref_chars(align_ref: dict) -> dict[str, str]:
    """格号 → 参校本字。以页钉坐标字（coord.ref_char）为准，缺了才用见证对位字（chars.align_char）。"""
    out = {c["id"]: c.get("align_char") or "" for c in align_ref.get("chars", []) if c.get("id")}
    for c in align_ref.get("coord", []) or []:
        if c.get("id") and c.get("ref_char"):
            out[c["id"]] = c["ref_char"]
    return out


def reading_order(seq: list[str]) -> list[str]:
    """一列格号按阅读顺序：双行小注一段内先读完右行 a，再读左行 b；大字照格序。"""
    out, run = [], []

    def flush():
        out.extend([k for k in run if k.endswith("a")] + [k for k in run if not k.endswith("a")])
        run.clear()

    for k in seq:
        if k[-1] in "ab":
            run.append(k)
        else:
            flush()
            out.append(k)
    flush()
    return out


def column_images(ids, shrink_dir: str, pages_dir: str, out_dir, page_name: str = "{page}.png",
                  pad: int = 12, ctx_n: int = 10, pack_dir: str | None = None, max_h: int = 700, span: int | None = 1) -> dict:
    """对每格出：<格号>_col.png（本格红框，只取本格及上下各 span 格；span=None 取整列）、_nbr.png／_nbl.png（右列、左列同一高度段）、同列 ±ctx_n 格的上下文字串。

    ctx 取包里 seed_admit 的机器字（pack_dir 用 {vol} 占位，缺则只出图）；本格用【】括起、机器没定的字写「？」。
    返回 {格号: {"col_img", "nb_imgs":[{"img","label"}], "ctx"}}，可直接并进 char_card 的 items。
    """
    from PIL import Image, ImageDraw
    Image.MAX_IMAGE_PIXELS = None
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    res: dict[str, dict] = {}
    by_page: dict[tuple[str, int], list[str]] = defaultdict(list)
    for i in ids:
        v, p = i.split(":")[:2]
        by_page[(v, int(p))].append(i)

    def shrink(im, maxh):
        if im.height <= maxh:
            return im
        return im.resize((max(1, int(im.width * maxh / im.height)), maxh))

    for (v, p), cs in sorted(by_page.items()):
        sj = Path(_fmt(shrink_dir, v, p)) / f"p{p:04d}.json"
        pg = Path(_fmt(pages_dir, v, p)) / _fmt(page_name, v, p)
        if not sj.exists() or not pg.exists():
            continue
        cols = _col_boxes(sj, alt_cols_from_pack(pack_dir, v, p), cs)
        im = Image.open(pg).convert("RGB")
        chars: dict[str, str] = {}
        if pack_dir:
            sa = decide_page_dir(Path(_fmt(pack_dir, v, p)), None, f"p{p:04d}") / f"p{p:04d}.json"
            if sa.exists():
                for col in layer_strict(json.loads(sa.read_text(encoding="utf-8")))["columns"]:
                    for c in col["chars"]:
                        chars[c["id"]] = c.get("char") or ""

        refc: dict[str, str] = {}
        if pack_dir:
            ar = Path(_fmt(pack_dir, v, p)) / "align_ref" / f"p{p:04d}.json"
            if ar.exists():
                from ..alt_cut import align_ref_alt
                refc = ref_chars(align_ref_alt(Path(_fmt(pack_dir, v, p)), ar.name))

        def col_img(cn, mark=None, yr=None):
            bx = cols.get(cn)
            if not bx:
                return None
            ub, _ = _col_union(bx, pad)
            if yr:
                ub = [ub[0], yr[0], ub[2], yr[1]]
            box = to_image_box(ub, im.width, pad)
            cr = im.crop(box)
            if mark:
                b = dict(bx).get(mark)
                if b:
                    l, t, r, btm = to_image_box(b, im.width, 0)
                    d = ImageDraw.Draw(cr)
                    d.rectangle([l - box[0] - 2, t - box[1] - 2, r - box[0] + 2, btm - box[1] + 2], outline=(220, 30, 30), width=3)
            return shrink(cr, max_h)

        for i in cs:
            col = int(i.split(":")[2])
            r: dict = {}
            seq = [k for k, _ in cols.get(col, [])]
            rseq = reading_order(seq)
            yr = None
            if span is not None and i in seq:
                j0 = seq.index(i)
                bd = dict(cols[col])
                ks = seq[max(0, j0 - span):j0 + span + 1]
                yr = (min(bd[k][1] for k in ks), max(bd[k][3] for k in ks))
            c_img = col_img(col, i, yr)
            if c_img:
                f = out / (i.replace(":", "_") + "_col.png"); c_img.save(f); r["col_img"] = str(f)
            nb = []
            for dc, lab, tag in ((-1, "右邻列（先读）", "nbr"), (1, "左邻列（后读）", "nbl")):
                ni = col_img(col + dc, None, yr)
                if ni:
                    f = out / (i.replace(":", "_") + f"_{tag}.png"); ni.save(f); nb.append({"img": str(f), "label": lab})
            if nb:
                r["nb_imgs"] = nb
            if chars and i in rseq:
                j = rseq.index(i)
                a, b = rseq[max(0, j - ctx_n):j], rseq[j + 1:j + 1 + ctx_n]
                tx = lambda ks: "".join((chars.get(k) or "？") for k in ks)
                r["ctx"] = f"机器：{tx(a)}【】{tx(b)}"
                if refc:
                    rx = lambda ks: "".join((refc.get(k) or "？") for k in ks)
                    r["ctx"] += f" ｜ 整理本：{rx(a)}【{refc.get(i) or '？'}】{rx(b)}"
            res[i] = r
    return res
