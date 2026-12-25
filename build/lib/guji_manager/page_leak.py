"""整页／半页漏切自检（汉书 14:141，12-22：满页正文 8 列线上 0 格，换包前后都是 0，轮检过了没人发现）。

  - **整页漏切（挡）**：候选包某页 0 格，而原图正文区有墨、且不是表页、不在册配置的非正文页（cover／roster／table）里
    → 这页的正文整页丢了（界行探不出、版面闸未过、页型判错…）。round-check 判不通过，不许标 main。
  - **半页漏切（告警）**：候选包某页格数不到本册正文页中位数的 30%，而该页墨量又不低于中位墨量的一半 → 列出，落册前看图。

墨量只取正文区（四边各让 10%，去掉版框），暗像素占比。表页：优先用包里 `border_detect_gate` 的页型（只判 body；
汉书 11 册 169 页 table、11 页 body），再叠一层「内部横线条数」（≥2 条行内暗像素过 45% 页宽→表页）：汉书 05/07/09 的表页版面闸判成 body、格数本来就是 0，
只靠页型会误挡。纯函数、不依赖 cv；原图缺了就不判（返回空）。
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Callable

INK_MIN = 0.06           # 正文区暗像素占比≥此值才算「有正文」（空白页只剩界行线，约 0.02；满页正文约 0.15）
HALF_RATIO = 0.30        # 格数 < 同册中位 × 此值 → 半页漏切候选
HALF_INK_RATIO = 0.5     # 同时墨量 ≥ 同册中位墨量 × 此值
TABLE_HLINES = 2         # 内部横线（行内暗像素>45% 页宽）≥ 此条数 → 表页（汉书表页 2–19 条，正文页 0 条，12-22 实测）
DARK = 110


def page_cell_counts(vol_dir: Path) -> dict[int, int]:
    """候选包每页的格数（decide 层，非 excluded）；``vol_dir``＝包里本册目录（含 char_decide／seed_admit）。
    有页文件但 0 格的页也在表里（值 0）。"""
    from .products_io import decide_pages, layer_strict  # 同 round_check._layer 的口径
    import re
    out: dict[int, int] = {}
    for f in decide_pages(vol_dir):
        m = re.match(r"p(\d+)", f.stem)
        if not m:
            continue
        try:
            lay = layer_strict(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError):
            continue
        n = 0
        for col in lay.get("columns") or []:
            n += sum(1 for c in col.get("chars") or [] if c.get("channel") != "excluded")
        out[int(m.group(1))] = n
    return out


def page_ink(img) -> tuple[float, int]:
    """(正文区暗像素占比, 内部长横线条数)。`img` 是 PIL.Image 或 numpy 灰度数组。"""
    import numpy as np
    a = np.asarray(img.convert("L") if hasattr(img, "convert") else img)
    h, w = a.shape[:2]
    y0, y1, x0, x1 = int(h * 0.10), int(h * 0.90), int(w * 0.10), int(w * 0.90)
    dark = a[y0:y1, x0:x1] < DARK
    ink = float(dark.mean()) if dark.size else 0.0
    # 内部横线：行内暗像素超过正文区宽 45% 的行，相邻行并成一条
    rows = dark.mean(axis=1) > 0.45
    n, prev = 0, False
    for r in rows:
        if r and not prev:
            n += 1
        prev = bool(r)
    return ink, n


def rejected_columns(vol_dir: Path, min_page_cells: int = 0, nonbody: dict[str, str] | None = None) -> list[dict]:
    """整列被闸拒：decide 层某列 0 格且带 error（如 `non_body_column`「假竖线劈开的半列」），而该页别的列有格（≥ min_page_cells，缺省 0＝只要有字）。
    汉书 13 册 24/26/32 页（律历志夹注页）就是这样整列丢字（12-22）；页级 0 格自检看不到，这里按列报。返回 [{页, 列, error}]。
    这是只看拒因的**拓扑侧**自检（不看图，会含真空列）；看原图墨量的见 `col_leak.check_pack`。
    豁免：册配置声明的非正文页；第一步（layout）判的版心列。**切字兜底判的版心不豁免**（拒因「第一步没判出类型，切字兜底判定本列位是版心」——
    兜底会把粗笔画正文列判成版心，朱楓林集 12-09），原来按「版心」二字一刀切全豁免，正文边列被误判版心就静默丢字。"""
    from .products_io import decide_pages, layer_strict
    import re
    out: list[dict] = []
    for f in decide_pages(vol_dir):
        m = re.match(r"p(\d+)", f.stem)
        if not m:
            continue
        try:
            lay = layer_strict(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError):
            continue
        cols = lay.get("columns") or []
        total = sum(len(c.get("chars") or []) for c in cols)
        if total < max(min_page_cells, 1) or str(int(m.group(1))) in (nonbody or {}):
            continue
        for c in cols:
            e = str(c.get("error") or "")
            if (c.get("chars") or []) or not e:
                continue
            if "版心" in e and "没判出类型" not in e:        # 第一步判的版心（书口）列本来就不切
                continue
            out.append({"页": int(m.group(1)), "列": c.get("col"), "error": e[:60]})
    return out


def page_types(vol_dir: Path) -> dict[int, str]:
    """包里 border_detect_gate 的页型 {页: body／table／cover／roster…}；没有这层返回空表。"""
    import re
    out: dict[int, str] = {}
    for f in sorted((Path(vol_dir) / "border_detect_gate").glob("p*.json")):
        m = re.match(r"p(\d+)", f.stem)
        if not m:
            continue
        try:
            pt = json.loads(f.read_text(encoding="utf-8")).get("border_detect_gate_manifest", {}).get("page_type")
        except (OSError, ValueError):
            continue
        if pt:
            out[int(m.group(1))] = str(pt)
    return out


def raw_image_fn(ws: str | Path, book_yaml: Path | None) -> Callable[[int], object | None]:
    """按册 yaml 的 raw_dir／raw_pattern 取原图；读不到返回 None。"""
    import yaml
    from PIL import Image
    cfg = yaml.safe_load(Path(book_yaml).read_text(encoding="utf-8")) if book_yaml and Path(book_yaml).exists() else {}
    rd, pat = cfg.get("raw_dir"), cfg.get("raw_pattern") or "{page}.png"
    from . import faint_read as FR
    fcfg = FR.faint_cfg(book_yaml)         # 册配置点名的淡印灰度页：读图时转黑白，与 cv 同口径（缺 cv 函数就报错）

    def get(page: int):
        if not rd:
            return None
        f = Path(ws) / rd / pat.format(page=page)
        if not f.exists():
            return None
        try:
            return FR.apply(Image.open(f), page, fcfg)
        except OSError:
            return None
    return get


def find_page_leaks(counts: dict[int, int], get_image: Callable[[int], object | None], nonbody: dict[str, str] | None = None,
                    ink_fn: Callable[[object], tuple[float, int]] = page_ink, ptypes: dict[int, str] | None = None) -> dict:
    """返回 {"block": [{页, 格, 墨}], "warn": [{页, 格, 中位格, 墨, 中位墨}], "median_cells": .., "checked": n}。

    ``counts``：{页: 候选包格数}；``get_image(页)``：原图（PIL／数组），缺了返回 None（该页不判）；
    ``nonbody``：册配置非正文页 {页号字符串: 页型}；``ptypes``：包里版面闸的页型 {页: 型}，给了就只判 body 页。
    """
    nonbody = nonbody or {}
    inks: dict[int, tuple[float, int]] = {}
    for p in counts:
        if str(p) in nonbody or (ptypes and ptypes.get(p, "body") != "body"):
            continue
        im = get_image(p)
        if im is None:
            continue
        inks[p] = ink_fn(im)
    body = {p: counts[p] for p in inks if inks[p][1] < TABLE_HLINES}          # 表页（页型表判的已先筛掉；版面闸把汉书表页误判 body 的靠横线再筛）
    full = [(counts[p], inks[p][0]) for p in body if counts[p] > 0 and inks[p][0] >= INK_MIN]
    med_cells = statistics.median(n for n, _ in full) if full else 0
    med_ink = statistics.median(i for _, i in full) if full else 0.0
    block, warn = [], []
    for p in sorted(body):
        n, (ink, _h) = counts[p], inks[p]
        if n == 0 and ink >= INK_MIN:
            block.append({"页": p, "格": 0, "墨": round(ink, 3)})
        elif n > 0 and med_cells and n < med_cells * HALF_RATIO and ink >= med_ink * HALF_INK_RATIO:
            warn.append({"页": p, "格": n, "中位格": med_cells, "墨": round(ink, 3), "中位墨": round(med_ink, 3)})
    return {"block": block, "warn": warn, "median_cells": med_cells, "checked": len(body)}


def check_pack(vol_dir: Path, ws: str | Path, book_yaml: Path | None, nonbody: dict[str, str] | None) -> dict:
    get = raw_image_fn(ws, book_yaml)
    r = find_page_leaks(page_cell_counts(vol_dir), get, nonbody, ptypes=page_types(vol_dir))
    r["rejected_cols"] = rejected_columns(vol_dir, nonbody=nonbody)
    try:      # 有墨 0 格列（看原图墨量）＋中间空洞列（四层守恒监控 P0）；读不到列窗口／原图就只剩拓扑侧
        from . import col_leak as CL
        r["col_leak"] = CL.check_pack(vol_dir, get, nonbody)
    except Exception as e:  # noqa: BLE001 —— 附带检查，不拖垮整页漏切自检
        r["col_leak"] = None
        r["col_leak_error"] = f"{type(e).__name__}: {e}"[:200]
    return r
