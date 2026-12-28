# -*- coding: utf-8 -*-
"""版心占了列窗、对侧整列正文没窗（晋书线 12-28 查出，GM2 并进整列漏切自检 col_leak；先只警告）。

两类同一毛病：版心（魚尾黑块那一列）落在列窗里，于是「正文列数」比这页该有的少一列，对侧有一整列字没有窗、没有格，
三项闸／seg_defect 因为「没有格就没有缺陷格」看不出：
  A 类：版心被当成**有格**的最外侧列（窗内有连续黑块＝魚尾）；
  B 类：版心认对了（0 格窗），但正文只剩 expected-1 列，对侧有整列字没有窗。
判法（列数取配置，不写死 7、8）：本页该有的列数＝border_detect_gate 里的 ``expected_cols``（册配置 expected_cols／expected_cols_pages
由 cv 解析进页的 manifest，按书、按页型各自不同）；列窗里挑出版心列（A：最外侧有格列且有魚尾；B：最外侧 0 格窗）；去掉它之后正文窗数 ＝ expected−1，
且版心对侧存在一段没被任何窗盖住、够宽、有墨、本身不含魚尾的竖带 → 命中。尺寸全是相对量：宽度按正文窗宽中位、黑块长度按墨区高度。

不适用（写明原因，不判）：
- 册配置声明的非正文页（cover／table／roster／guanxian／juanti 等，由调用方 ``nonbody`` 先排掉）和闸判不是 body 的页（题叶、残页、空白页）；
- 本页没有 ``expected_cols``（闸没记）或正文窗数不等于 expected−1（列数对得上或差得更多，别的检查管）；
- 窗数太少（<3 个有格窗，残页、稀疏页）；
- 版心位置在页的中间（不是最外侧）。
先只警告：命中数按书、册、页写进指标（CUT.COL_MISS_PAGES），推 SCADA；命中页必须有人看过叠框图登记「真缺列／假报」（``config/col_miss_waivers.json``，
键＝册:页:包指纹，包换了指纹就变，要重看）才算清掉。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

DEFAULTS = {
    "fish_run_frac": 0.006,      # 魚尾黑块：连续行（该行墨占比>0.5）≥ 墨区高度 × 此值（晋书 12px／约 1900px）
    "band_min_width_frac": 0.45,  # 缺列带宽 ≥ 正文窗宽中位 × 此值（晋书 95px／约 205px）
    "band_min_ink": 0.06,         # 缺列带平均墨占比下限；低于 band_ink_ok 的标「低墨」（晋书 20:210 真漏 0.065，三国志 06:132、14:126 版心旁空白 0.067／0.075，分不开）
    "band_ink_ok": 0.10,          # ≥此值才计入命中数；0.06–0.10 的单列「低墨待看」
    "band_fish_frac": 0.016,      # 缺列带自己含连续黑块 ≥ 墨区高度 × 此值＝是版心／页边黑条，不是字
    "margin_frac": 0.012,         # 页缘留白（不算缺列带）
    "min_body_cols": 3,
}


def _runs(mask) -> int:
    best = s = 0
    for t in mask:
        s = s + 1 if t else 0
        best = max(best, s)
    return best


def page_fp(vol_dir: Path, name: str) -> str:
    """包指纹：这页 border_detect＋row_segment 产物字节的 sha256 前 12 位（包换了、页重跑了就变）。"""
    h = hashlib.sha256()
    for d in ("border_detect", "row_segment"):
        f = Path(vol_dir) / d / name
        h.update(f.read_bytes() if f.is_file() else b"-")
    return h.hexdigest()[:12]


def check_page(gate: dict, bd_doc: dict | None, rs_doc: dict | None, gray, thr: dict | None = None, bt_cols: int | None = None) -> dict | None:
    """→ None（不适用／没命中）或 {"类": "A"|"B", "版心列": n, "缺列x": [x0, x1], "墨": 带平均墨, "正文窗": n, "应有": n}。
    gray：原图灰度 ndarray（H×W）。列窗坐标 x0／x1 是离页右缘的距离（图上 x ＝ W−x）。"""
    import numpy as np
    t = {**DEFAULTS, **(thr or {})}
    exp = gate.get("expected_cols")
    # 书文已齐（CV0 12-28 口径 2）：该页书文的非空列数给得出时，书文列 > 包里有格列（书文已补过该列），
    # 或去掉版心后的书文正文列 ≥ 应有列数（本页正文齐全，图边墨迹是邻叶残列）→ 不算缺列。
    # 书文列数由调用方按书文真源读（book_text_cols；读不到＝None，不排除）。
    if not exp or not bd_doc or not rs_doc or gray is None:
        return None
    lines = {l["col"]: l for l in (bd_doc.get("line_index") or bd_doc).get("lines") or [] if "col" in l}
    cols = {c["col"]: c for c in (rs_doc.get("cells") or rs_doc).get("columns") or [] if "col" in c}
    if not lines:
        return None
    ids = sorted(lines)
    H, W = gray.shape
    ncell = {k: len(cols[k]["cells"]) for k in ids if k in cols}
    full = [k for k in ids if ncell.get(k, 0) > 0]
    if len(full) < t["min_body_cols"]:
        return None
    ys = [y for k in full for c in cols[k]["cells"] for _, y in c["quad_page"]]
    ya, yb = int(min(ys)), int(max(ys))
    if yb - ya < 50:
        return None
    ink_h = yb - ya

    def xr(k):
        l = lines[k]
        return max(0, int(W - l["x1"])), min(W, int(W - l["x0"]) + 1)

    def fish(k) -> int:
        a, b = xr(k)
        return _runs(((gray[ya:yb, a:b] < 128).mean(axis=1)) > 0.5) if b > a else 0

    edge = [ids[0], ids[-1]]
    ban, kind = None, None
    for k in edge:
        if ncell.get(k, 0) > 0 and fish(k) >= t["fish_run_frac"] * ink_h:
            ban, kind = k, "A"
            break
    if ban is None:
        for k in edge:
            if ncell.get(k, 0) == 0:
                ban, kind = k, "B"
                break
    if ban is None:
        return None
    body = [k for k in ids if k != ban and ncell.get(k, 0) > 0]
    if bt_cols is not None and (bt_cols > len(full) or bt_cols - (1 if kind == "A" else 0) >= int(exp)):
        return None
    if len(body) != int(exp) - 1 or len(body) < t["min_body_cols"]:
        return None
    ws = sorted(xr(k)[1] - xr(k)[0] for k in body)
    mw = ws[len(ws) // 2]
    cov = np.zeros(W, bool)
    for k in ids:
        if ncell.get(k, 0) > 0:       # 有格的列按格的实际横向范围算（quad_page 是 x 距右缘；窗线与格框偶有错位，以格为准）
            xs = [W - x for c in cols[k]["cells"] for x, _ in c["quad_page"]]
            cov[max(0, int(min(xs)) - 3):min(W, int(max(xs)) + 4)] = True
        else:                          # 0 格窗（多半是版心）按窗线算
            a, b = xr(k)
            cov[a:b] = True
    m = int(t["margin_frac"] * W)
    prof = (gray[ya:yb, :] < 128).mean(axis=0)
    free = (~cov) & (prof < 0.7)
    free[:m] = False
    free[W - m:] = False
    ba, bb = xr(ban)
    if ncell.get(ban, 0) > 0:
        xs = [W - x for c in cols[ban]["cells"] for x, _ in c["quad_page"]]
        ba, bb = int(min(xs)), int(max(xs))
    ban_right = (ba + bb) / 2 > W / 2
    best, st = None, None
    for x in range(W + 1):
        u = x < W and free[x]
        if u and st is None:
            st = x
        if (not u) and st is not None:
            if (x - st) >= t["band_min_width_frac"] * mw and prof[st:x].mean() >= t["band_min_ink"] and (best is None or x - st > best[1] - best[0]):
                best = (st, x)
            st = None
    if not best:
        return None
    if (((best[0] + best[1]) / 2 > W / 2) == ban_right):      # 缺列带和版心同侧：是版心旁的邻叶／黑边，不是对侧缺列
        return None
    if _runs(((gray[ya:yb, best[0]:best[1]] < 128).mean(axis=1)) > 0.5) >= t["band_fish_frac"] * ink_h:
        return None                                           # 带里自己有大块黑：页边黑条／版心，不是字
    return {"类": kind, "版心列": ban, "缺列x": [best[0], best[1]], "墨": round(float(prof[best[0]:best[1]].mean()), 3),
            "正文窗": len(body), "应有": int(exp), **({"低墨": True} if float(prof[best[0]:best[1]].mean()) < t["band_ink_ok"] else {})}


def load_col_miss_waivers(path: Path | str | None = None) -> dict:
    p = Path(path) if path else Path(__file__).parent / "config" / "col_miss_waivers.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("waivers") or {}
    except (OSError, ValueError):
        return {}


def verdict_of(waivers: dict, book_id: str, vol: str, page: int, fp: str) -> str | None:
    """人看过叠框图登记的结论：'真'（真缺列，要修）／'假'（假报，放行）；没登记或指纹对不上（包换了）＝None（待看）。"""
    return ((waivers.get(book_id) or {}).get(f"{vol}:{page}:{fp}") or {}).get("verdict")


def book_text_cols(book_id: str, vol: str, page: int, root: Path | str | None = None) -> int | None:
    """书文里该页有字的列数（读 book-text 仓 Book/<id 末三位倒序>/<id>/default/<册>.char.json）。
    根目录取参数或环境变量 GUJI_BOOK_TEXT（指到 book-text 仓里的 Book 目录）；没有、读不到都返回 None（不排除）。"""
    import os
    r = Path(root or os.environ.get("GUJI_BOOK_TEXT", ""))
    if not str(r) or str(r) == ".":
        return None
    f = r / book_id[-3] / book_id[-2] / book_id[-1] / book_id / "default" / f"{vol}.char.json"
    try:
        pages = json.loads(f.read_text(encoding="utf-8"))["pages"]
    except (OSError, ValueError, KeyError):
        return None
    for p in pages:
        if int(p.get("page", -1)) == int(page):
            return sum(1 for c in p.get("columns", []) if c.get("cells"))
    return None
