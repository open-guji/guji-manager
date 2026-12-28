"""整列漏切自检（「整列漏切与文本丢失守恒监控方案」P0，ai-team domain/CV/A22/整列漏切与文本丢失守恒监控方案-2026-12-22/）。

背景：汉书 14:141 满页 0 格、13:24/26/32 整列没切，字没进文本，原有检查全绿——它们都只看「已切出来的格」，
没有「原图有墨 ↔ 入库有字」的对账。本模块补两件，**纯函数、不依赖 cv**（只读产物包 JSON＋原图）：

- **有墨 0 格列 `uncovered_cols`（图像侧）**：定字层某列 0 个字，而原图里这一列的窗口内有正文量级的墨（扣掉印、框线）。
  不管这列为什么 0 格（弹性 DP 无解／未过交接闸／被 col_kind_route 判成 split 或版心／误判空栏），只看有墨没字。
  列窗口取 `column_warp` 的左右界线和上下端，墨量取窗口内暗像素占比（占比，不是像素数，换分辨率不变）。
- **中间空洞列 `interior_zero_cols`（拓扑侧，不看图）**：古籍右→左排，真空白列只在最左（列号大）一侧；某列 0 字且带拒因，
  而列号更大的一侧还有正常正文列 → 几乎一定是异常。

不判的（豁免）：声明的非正文页（page_kinds 的 cover／roster／table）、包里页型不是 body 的页、第一步（layout）／册配置判的
版心／页边／表格列、窗口大半被印压住的列。**第一步没判出类型、切字兜底判成版心／split 的列不豁免**（`banxin_by_cut` 单列，
兜底会把粗笔画正文列判成版心）。

所有阈值在 `config/cut_conservation.json`（阈值表），代码里不写死数。缺省只报警；`uncovered.mode` 改成 `block` 才挡。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable

from .products_io import decide_pages, layer_strict

THRESHOLD_FILE = Path(__file__).parent / "config" / "cut_conservation.json"
#: 版面第一步（layout）／册配置判的非正文列：版式如此，不是漏切
EXEMPT_SRC = ("layout", "config")
EXEMPT_KIND = ("banxin", "edge", "table")
WIN_DIRS = ("column_warp", "column_crop")      # 产 column_windows 的两种链
DARK = 110                                      # 暗像素灰度线（同 page_leak）


def load_thresholds(path: Path | str | None = None) -> dict:
    """阈值表；``path`` 缺省读包内 `config/cut_conservation.json`。"""
    thr = json.loads(Path(path or THRESHOLD_FILE).read_text(encoding="utf-8"))
    import os
    if os.environ.get("GUJI_COL_LEAK_MODE") in ("warn", "block"):          # 紧急退回只告警，不改阈值表
        thr["uncovered"]["mode"] = os.environ["GUJI_COL_LEAK_MODE"]
    return thr


WAIVER_FILE = Path(__file__).parent / "config" / "col_leak_waivers.json"


def load_waivers(path: Path | str | None = None) -> dict:
    try:
        return (json.loads(Path(path or WAIVER_FILE).read_text(encoding="utf-8")).get("waivers")) or {}
    except (OSError, ValueError):
        return {}


def ws_id() -> str:
    """当前工作区的书 id（同产物包键里的工作区名）；认不出返回空串（豁免键对不上，不豁免＝照拦）。"""
    try:
        from .datastore.packs import _ws_name
        return _ws_name()
    except BaseException:  # noqa: BLE001 —— 没设工作区（SystemExit）
        return ""


def blocking_cols(book: str, res: dict | None, waivers: dict | None = None, ws: str | None = None) -> tuple[list[dict], list[dict]]:
    """能挡标 main 的有墨 0 格列＝主指标口径（不含 banxin_by_cut／neighbor_leaf）里没被按页豁免的。
    返回 (挡的, 已豁免的)；豁免的仍要在判词里列出，不静默放过。banxin_merged 不自动排除（可能真丢整列），要看图后写豁免。"""
    waivers = load_waivers() if waivers is None else waivers
    ws = ws_id() if ws is None else ws
    block, waived = [], []
    for x in (res or {}).get("uncovered_cols", []):
        if x["原因"] in ("banxin_by_cut", "neighbor_leaf"):
            continue
        w = waivers.get(f"{ws}:{book}:{x['页']}") if ws else None
        (waived if w else block).append({**x, "豁免": w} if w else x)
    return block, waived


# ── 几何 ─────────────────────────────────────────────────────────────────────

def _xat(line: dict, y):
    """界线 x(y)，同 cv `VLine.x_at`（直线或三段折线；y 可为 ndarray）。规范空间（原图左右镜像后）。"""
    import numpy as np
    x0, k1 = line["x_at_top"], line["slope"]
    if line.get("k2") is None or line.get("y1") is None or line.get("k3") is None or line.get("y2") is None:
        return x0 + k1 * y
    y1, y2 = line["y1"], line["y2"]
    xa = x0 + k1 * y1
    xb = xa + line["k2"] * (y2 - y1)
    return np.where(y <= y1, x0 + k1 * y, np.where(y <= y2, xa + line["k2"] * (y - y1), xb + line["k3"] * (y - y2)))


def window_ink(gray, win: dict, seals=(), *, inset: float, vtrim: float, seal_min_keep: float, line_frac: float = 0.0, local_len: float = 0.0, seal_pad: float = 0.0) -> tuple[float | None, float | None, float]:
    """列窗口内的暗像素占比。``gray``：规范空间灰度（原图左右镜像，见 `canonical_gray`）；``win``：column_windows 的一列；
    ``seals``：[(x0,y0,x1,y1)]（规范空间，seal_detect）。窗口左右各让 ``inset`` 倍列宽（去界行）、上下各让 ``vtrim`` 倍列高；
    印压掉的部分不计，剩下不到 ``seal_min_keep`` 就不判（返回 None）；``line_frac``>0 时再去掉窗口内暗像素占比≥此值的整条竖线／横线。``seal_pad``：印框按列宽的这个倍数外扩；``local_len``>0 时再算「最浓的一段」：长 ``local_len``×列宽的滑窗里暗像素占比的最大值（只有两三个字的短列，全列占比被稀释到 0.02，看最浓一段才分得出）。
    返回 (全列占比 or None, 最浓段占比 or None, 列宽均值 px)。"""
    import numpy as np
    h, w = gray.shape[:2]
    t, b = max(0, int(win["top_y"])), min(h, int(win["bottom_y"]))
    if b - t < 50 or "left_line" not in win or "right_line" not in win:
        return None, None, 0.0
    ys = np.arange(t, b).astype(float)
    xa, xb = _xat(win["right_line"], ys), _xat(win["left_line"], ys)
    lo, hi = np.minimum(xa, xb), np.maximum(xa, xb)
    wid = hi - lo
    xmin, xmax = max(int(lo.min()), 0), min(int(hi.max()) + 2, w)           # 只在窗口外接框里算（整页宽的掩膜慢 10 倍）
    if xmax - xmin < 5:
        return None, None, float(wid.mean())
    xs = np.arange(xmin, xmax)[None, :]
    m = (xs >= (lo + wid * inset)[:, None]) & (xs <= (hi - wid * inset)[:, None])
    k = int((b - t) * vtrim)
    if k:
        m[:k] = False
        m[len(ys) - k:] = False
    n0 = int(m.sum())
    pad = int(seal_pad * float(wid.mean()))          # 印的框比印迹略小，边缘残墨会被当成字：外扩一点
    for x0, y0, x1, y1 in seals:
        a0, a1 = max(int(y0) - pad - t, 0), min(int(y1) + pad - t, len(ys))
        c0, c1 = max(int(x0) - pad - xmin, 0), max(int(x1) + pad - xmin, -1) + 1
        if a1 > a0 and c1 > c0:
            m[a0:a1, c0:c1] = False
    n = int(m.sum())
    if not n0 or n / n0 < seal_min_keep:
        return None, None, float(wid.mean())
    dark = (gray[t:b, xmin:xmax] < DARK) & m
    if line_frac:          # 去贯穿窗口的长竖线（版框粗边）、长横线（卷题叶表线）：它们不是字
        ms, ds = m.sum(axis=0), dark.sum(axis=0)
        vx = (ms >= 0.3 * len(ys)) & (ds >= line_frac * np.maximum(ms, 1))
        if vx.any():
            vx = np.convolve(vx.astype(np.uint8), np.ones(5, np.uint8), "same") > 0
            m &= ~vx[None, :]
        mr, dr = m.sum(axis=1), (dark & m).sum(axis=1)
        hy = (mr >= 0.5 * max(int(wid.mean() * (1 - 2 * inset)), 1)) & (dr >= line_frac * np.maximum(mr, 1))
        if hy.any():
            hy = np.convolve(hy.astype(np.uint8), np.ones(3, np.uint8), "same") > 0
            m &= ~hy[:, None]
        n = int(m.sum())
        if n / n0 < seal_min_keep:
            return None, None, float(wid.mean())
    dm = dark & m
    local = None
    if local_len:
        rm, rd = m.sum(axis=1), dm.sum(axis=1)
        L = max(int(local_len * float(wid.mean())), 20)
        if len(rm) > L:
            cm, cd = np.concatenate([[0], np.cumsum(rm)]), np.concatenate([[0], np.cumsum(rd)])
            cc, dd = cm[L:] - cm[:-L], cd[L:] - cd[:-L]
            ok = cc >= 0.5 * L * max(int(rm.max()), 1)
            local = float((dd[ok] / cc[ok]).max()) if ok.any() else None
    return float(dm.sum() / n), local, float(wid.mean())


def canonical_gray(img):
    """原图（PIL 或数组）→ 规范空间灰度（左右镜像，同 cv `raw_page(page)[:, ::-1]`）。"""
    import numpy as np
    a = np.asarray(img.convert("L") if hasattr(img, "convert") else img)
    return a[:, ::-1]


# ── 分类 ─────────────────────────────────────────────────────────────────────

def reason_of(error: str | None, kind: str | None, src: str | None) -> str:
    """0 字列的原因标签（给人看的分流，不改判）。"""
    e = error or ""
    if kind == "split":
        return "split"
    if kind == "banxin" and src == "cut":
        # 切字兜底判版心：「版心并进了这一列」＝窗口把版心和旁边的正文列并成一列（三国志 13:105，列宽 1.63 倍），正文被丢，算真漏；
        # 其余是纯版心列（窗口只有版心），外面没有本页的字
        return "banxin_merged" if "并进" in e else "banxin_by_cut"
    if "弹性 DP 无解" in e:
        return "dp_fail"
    if "未过交接闸" in e:
        return "gate_reject"
    if kind in ("banxin", "edge", "table"):
        return f"{kind}_{src or '?'}"
    if e:
        return "error_other"
    return "blank_but_ink"


def is_exempt(kind: str | None, src: str | None) -> bool:
    return kind in EXEMPT_KIND and src in EXEMPT_SRC


# ── 单页 ─────────────────────────────────────────────────────────────────────

def check_page(cols: list[dict], geom: dict[int, dict], wins: dict[int, dict], gray, seals, thr: dict) -> dict:
    """``cols``：定字层 columns（col／chars／error）；``geom``：{col: column_geometry 的列}（要 col_kind／col_kind_src，缺了当 body）；
    ``wins``：{col: column_windows 的列}；``gray`` 缺（None）就只做拓扑侧。→ {"interior": [...], "uncovered": [...], "text_ink": 页正文列墨中位}。"""
    import statistics
    ut, it = thr["uncovered"], thr["interior"]
    nch = {c["col"]: len(c.get("chars") or []) for c in cols}
    err = {c["col"]: c.get("error") for c in cols}
    text_cols = [k for k, n in nch.items() if n >= it["min_text_chars"]]
    if gray is not None:      # seal_detect 偶尔给出盖住大半页的「印」（后汉书 11:165 的框 1625×1624），照掩会把整列掩没；真印宽高不会同时超过页宽／页高的 35%
        gh, gw = gray.shape[:2]
        seals = [b for b in seals if not ((b[2] - b[0]) > 0.35 * gw and (b[3] - b[1]) > 0.35 * gh)]
    ink: dict[int, float | None] = {}
    loc: dict[int, float | None] = {}
    if gray is not None:
        ref = text_cols[::max(1, len(text_cols) // 3)][:3]      # 页正文墨基准只量 3 列（够稳，省 2/3 时间）
        for k, n in nch.items():
            if k in wins and (n == 0 or k in ref):
                ink[k], loc[k], _w = window_ink(gray, wins[k], seals, inset=ut["inset"], vtrim=ut["vtrim"], seal_min_keep=ut["seal_min_keep"],
                                                line_frac=ut.get("line_frac", 0.0), local_len=ut.get("local_len", 0.0), seal_pad=ut.get("seal_pad", 0.0))
    txt = [ink[k] for k in ink if nch[k] and ink.get(k) is not None]
    med = statistics.median(txt) if txt else None
    # 整页没有正文列可比时（整页 0 格／空白页）用更高的绝对线：空白页的粗版框、窗口擦到框线也有 0.05 的墨
    floor = max(ut["ink_abs"], ut["ink_rel"] * med) if med else ut.get("ink_abs_nopage", ut["ink_abs"])
    lref = [loc[k] for k in loc if nch[k] and loc.get(k) is not None]
    lmed = statistics.median(lref) if lref else None
    lfloor = max(ut.get("local_abs", 1.0), ut.get("local_rel", 0.0) * lmed) if lmed else ut.get("local_abs_nopage", ut.get("local_abs", 1.0))
    interior, uncovered, edge_wide, banxin_text = [], [], [], []
    for k in sorted(nch):
        if nch[k]:
            continue
        g = geom.get(k) or {}
        kind, src = g.get("col_kind"), g.get("col_kind_src")
        if is_exempt(kind, src):
            if not text_cols and kind == "banxin" and k in wins and (ink.get(k) is not None or loc.get(k) is not None):
                # 整页没有一个正文列（题名叶只有一列题名，其余是空栏）而「版心」列窗里有正文量级的墨：版心是声明／版面判的，
                # 其实是题名列（汉书 27:43、32:228、35:177、后汉书 06:82/172、09:154 的第 8 列被 col_kind_pages 钉成版心 → 整页 0 字，原先被版心豁免盖住没人报）
                v, lv = ink.get(k), loc.get(k)
                if (v is not None and v >= floor) or (lv is not None and lv >= lfloor):
                    banxin_text.append({"列": k, "原因": "banxin_text_page", "类型": f"{kind}/{src}", "墨": round(v or 0.0, 3), "最浓段": round(lv or 0.0, 3)})
            ew = thr.get("edge_wide")
            if ew and kind == "edge" and med and ink.get(k) is not None and ink[k] >= ew["ink_rel"] * med and k in wins:
                wid = lambda w: abs(float(_xat(w["right_line"], (w["top_y"] + w["bottom_y"]) / 2) - _xat(w["left_line"], (w["top_y"] + w["bottom_y"]) / 2)))
                tw = [wid(wins[j]) for j in text_cols if j in wins and "left_line" in wins[j] and "right_line" in wins[j]]
                if tw and "left_line" in wins[k] and wid(wins[k]) >= ew["min_ratio"] * statistics.median(tw):
                    edge_wide.append({"列": k, "墨": round(ink[k], 3), "宽比": round(wid(wins[k]) / statistics.median(tw), 2), "类型": f"{kind}/{src}"})
            continue
        row = {"列": k, "原因": reason_of(err[k], kind, src), "类型": f"{kind or '-'}/{src or '-'}"}
        inner = k + 1 if k == min(nch) else (k - 1 if k == max(nch) else None)       # 最外列的内侧邻列
        if row["原因"] != "banxin_merged" and inner in geom and (geom[inner].get("col_kind") == "banxin"):
            row["原因"] = "neighbor_leaf"          # 版心外侧的列是相邻半叶漏进页图的字，不是本页的列（汉书 13:17、三国志 10:6）
        left_text = sum(1 for j in text_cols if j > k)
        if err[k] and left_text:
            interior.append({**row, "左侧正文列": left_text})
        v, lv = ink.get(k), loc.get(k)
        if v is not None and v >= floor:
            uncovered.append({**row, "墨": round(v, 3)})
        elif lv is not None and lv >= lfloor:                 # 全列占比不够，但有一段墨像正文（两三个字的短列，18:86 第 4 列「飛也」）
            uncovered.append({**row, "墨": round(v or 0.0, 3), "最浓段": round(lv, 3)})
    strip = edge_strip(nch, wins, geom, gray, seals, med, thr) if med and len(text_cols) >= 5 else []
    return {"interior": interior, "uncovered": uncovered, "text_ink": None if med is None else round(med, 3),
            "n_text_cols": len(text_cols), "edge_strip": strip, "edge_wide_text": edge_wide, "banxin_decl": banxin_decl_text(cols, geom, thr),
            "banxin_text": banxin_text}


def banxin_decl_text(cols: list[dict], geom: dict[int, dict], thr: dict) -> list[dict]:
    """点名／判成版心的列里还有已放行的字（CV0 12-22 令「col_kind_pages 保险」第 2 条，只告警）。
    版心列本该 0 格；列被判 banxin（src＝layout，`col_kind_pages` 点名也落这里）而定字层仍有 ≥``admit_min`` 个放行字，
    多半是点错了列（三国志左缘 15 页无版心页，误点第 1 列会清掉整列真字）或包是点名前的旧页。只数 ``admit``，人裁级别在推库前检查
    （cv scripts/check_col_kind_pages.py）里按事件 level 查，这里的产物看不到事件，AI 级放行也会计入。"""
    bd = thr.get("banxin_decl")
    if not bd:
        return []
    out = []
    for c in cols:
        g = geom.get(c["col"]) or {}
        if g.get("col_kind") != "banxin" or g.get("col_kind_src") not in ("layout", "config"):
            continue
        adm = [x for x in c.get("chars") or [] if x.get("admit")]
        if len(adm) >= bd["admit_min"]:
            out.append({"列": c["col"], "已放行字数": len(adm), "字": "".join(str(x.get("char") or "?") for x in adm[:12]),
                        "类型": f"banxin/{g.get('col_kind_src')}"})
    return out


def _mid_x(w: dict):
    t = (w["top_y"] + w["bottom_y"]) / 2
    return float((_xat(w["left_line"], t) + _xat(w["right_line"], t)) / 2)


def edge_strip(nch: dict[int, int], wins: dict[int, dict], geom: dict[int, dict], gray, seals, text_ink, thr: dict) -> list[dict]:
    """页缘外侧漏切半列：一侧最外「列」没有字（外框边距被当成整列），另一侧最外一条竖线之外、页图边之内的条带里墨量
    ≥ ``ink_rel``×页正文墨中位、条带宽 ≥ ``min_width``×列宽。（三国志 07:105、02:78 型；真字被页图裁成半列，没列没格，0 格列检查看不到。）
    ``requires_blank_opposite``＝只在「对侧最外列为空」时报（相邻半叶漏进来的字、版心外的邻叶字没有这个特征，不报）。
    返回 [{"缘": "右"/"左"（原图方向；规范空间左右镜像，规范左＝原图右）, "墨比", "宽"（列宽倍数）, "对侧空列"}]。"""
    et = thr.get("edge_strip")
    if not et or gray is None or not text_ink or len(wins) < 3:
        return []
    ok = {k: w for k, w in wins.items() if "left_line" in w and "right_line" in w}
    if len(ok) < 3:
        return []
    order = sorted(ok, key=lambda k: _mid_x(ok[k]))
    h, wpx = gray.shape[:2]
    wid = sorted(abs(float(_xat(w["left_line"], w["top_y"]) - _xat(w["right_line"], w["top_y"]))) for w in ok.values())[len(ok) // 2]
    ut = thr["uncovered"]
    out = []
    for side, k, opp_k in (("L", order[0], order[-1]), ("R", order[-1], order[0])):
        if et.get("requires_blank_opposite", True) and nch.get(opp_k, 0) > 0:
            continue
        if (geom.get(k) or {}).get("col_kind") in ("banxin", "edge", "table"):          # 最外列是版心：外面是邻叶的字，不是本页的半列
            continue
        w = ok[k]
        t = w["top_y"] + (w["bottom_y"] - w["top_y"]) // 2
        a, b = w["left_line"], w["right_line"]
        xa, xb = float(_xat(a, t)), float(_xat(b, t))
        outer = (a if xa < xb else b) if side == "L" else (a if xa > xb else b)
        xo = float(_xat(outer, t))
        sgn = -1 if side == "L" else 1
        avail = xo if side == "L" else wpx - 1 - xo
        sw = min(wid, avail - 0.005 * wpx)
        if sw < et["min_width"] * wid:
            continue
        far = dict(outer)
        far["x_at_top"] = outer["x_at_top"] + sgn * sw
        fake = {"top_y": w["top_y"], "bottom_y": w["bottom_y"], "left_line": outer, "right_line": far}
        g, _l, _w = window_ink(gray, fake, seals, inset=et.get("inset", 0.05), vtrim=ut["vtrim"], seal_min_keep=ut["seal_min_keep"],
                               line_frac=ut.get("line_frac", 0.0), local_len=0.0, seal_pad=ut.get("seal_pad", 0.0))
        if g is not None and g >= et["ink_rel"] * text_ink:
            out.append({"缘": "右" if side == "L" else "左", "墨比": round(g / text_ink, 2), "宽": round(sw / wid, 2), "对侧空列": opp_k})
    return out


# ── 整册 ─────────────────────────────────────────────────────────────────────

def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def wide_unsplit_flags(bd: dict | None) -> list[dict]:
    """border_detect 产物里 cv 的页旗 `col_wide_unsplit：…`（body 列窗宽>1.8 倍本页中位，疑漏界行并窗；cv dev 29e47169，CV1 12-22）。
    →[{"列", "倍数"}]。旧包没有这个旗，返回空。"""
    out: list[dict] = []

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("lines"), list):
                for ln in o["lines"]:
                    for fl in (ln.get("flags") or []) if isinstance(ln, dict) else []:
                        if isinstance(fl, str) and fl.startswith("col_wide_unsplit"):
                            m = re.search(r"的 ([\d.]+) 倍", fl)
                            out.append({"列": ln.get("col"), "倍数": float(m.group(1)) if m else None})
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(bd or {})
    return out


_REV_OK: dict[str, bool] = {}


def rev_has_wide_flag(rev: str | None, thr: dict) -> bool:
    """产物页的 ``code_rev``（cv 提交）是否带有 col_wide_unsplit 旗：在阈值表 ``col_wide_unsplit.capable_revs`` 里，或（本机有 cv 仓且能判）含 ``flag_commit`` 这个提交。
    判不出就当没有——没有旗的包不能报 0，指标发 MISSING（CV0 12-22）。"""
    cfg = thr.get("col_wide_unsplit") or {}
    if not rev:
        return False
    if any(rev.startswith(r) or r.startswith(rev) for r in cfg.get("capable_revs", [])):
        return True
    fc = cfg.get("flag_commit")
    if not fc:
        return False
    if rev not in _REV_OK:
        ok = False
        try:
            import subprocess
            from ._cv import cv_repo          # 只走 cv 对外接口（_cv 门面），不直接 import open_guji_cv
            root = cv_repo()
            ok = subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", fc, rev], capture_output=True, timeout=20).returncode == 0
        except Exception:      # noqa: BLE001 —— 没有 cv 仓／浅克隆：判不出
            ok = False
        _REV_OK[rev] = ok
    return _REV_OK[rev]


def np_asarray_orig(img):
    import numpy as np
    return np.asarray(img.convert("L") if hasattr(img, "convert") else img)


def outer_strip(bd: dict | None, gray_orig, geom: dict[int, dict], thr: dict) -> list[dict] | None:
    """最外检测竖线到页图边之间的「字形块」条带（整条字列没进任何列窗：版心占一窗、列数看着正常、首末列不空的页，edge_strip 抓不到）。
    ``bd``：border_detect 产物（borders.verticals／width／height）；``gray_orig``：原图灰度（**原图方向**，不镜像）。
    命中＝条带宽≥min_w、字形块（宽高 28–230／28–260、面积≥250）数≥min_chars、下半页（>45% 页高）大块≥min_low、竖向跨度≥min_span 页高、
    横向范围≥min_xext 个列距。判侧：版心在哪一侧（col_kind＝banxin，或端窗窄 ≥12px）；条带在版心对侧→「对侧」，同侧→「同侧」（版心外邻叶残字，不用切），判不出→「待看」。
    返回 [{"缘":"L"/"R"（原图方向），"侧","块","下半","跨度","横向"}]；没有 cv2／没有线→None（算不出）。判据与 12-22 边外字扫描一致（ai-team A22/整列漏切…/边外字扫描-1222.md）。"""
    ot = thr.get("outer_strip")
    if not ot or gray_orig is None:
        return None
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    b = (bd or {}).get("borders") or {}
    vs = b.get("verticals") or []
    W, H = b.get("width"), b.get("height")
    if len(vs) < 3 or not W or not H:
        return None
    xs = sorted(W - 1 - v["x_at_top"] for v in vs)
    pitch = float(np.median(np.diff(xs)))
    y0, y1 = int(0.10 * H), int(0.92 * H)
    m = ot.get("line_margin", 14)
    cols = sorted(geom)
    bside = None            # 版心在哪一侧（原图方向）：最小列号＝页右
    if cols:
        k0, k1 = geom[cols[0]], geom[cols[-1]]
        if k0.get("col_kind") == "banxin" and k1.get("col_kind") != "banxin":
            bside = "R"
        elif k1.get("col_kind") == "banxin" and k0.get("col_kind") != "banxin":
            bside = "L"
        elif k0.get("band_width") and k1.get("band_width"):
            d = k0["band_width"] - k1["band_width"]
            bside = "R" if d <= -ot.get("band_diff_px", 12) else ("L" if d >= ot.get("band_diff_px", 12) else None)
    out = []
    for side, (a, c) in (("L", (0, xs[0] - m)), ("R", (xs[-1] + m, W))):
        a, c = max(0, int(a)), min(W, int(c))
        if c - a < ot["min_w"]:
            continue
        ink = (gray_orig[y0:y1, a:c] < 128).astype(np.uint8)
        n, _lab, st, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
        chars = low = 0
        ys, xl, xr = [], [], []
        for i in range(1, n):
            w, h, ar = int(st[i, 2]), int(st[i, 3]), int(st[i, 4])
            if 28 <= w <= 230 and 28 <= h <= 260 and ar >= 250:
                chars += 1
                xl.append(int(st[i, 0]))
                xr.append(int(st[i, 0]) + w)
                cy = y0 + int(st[i, 1]) + h // 2
                ys.append(cy)
                if cy > 0.45 * H and w >= 40 and h >= 40:
                    low += 1
        span = (max(ys) - min(ys)) / H if ys else 0.0
        xext = (max(xr) - min(xl)) / pitch if xl and pitch else 0.0
        if chars >= ot["min_chars"] and low >= ot["min_low"] and span >= ot["min_span"] and xext >= ot["min_xext"]:
            out.append({"缘": side, "侧": "待看" if bside is None else ("同侧" if side == bside else "对侧"),
                        "块": chars, "下半": low, "跨度": round(span, 2), "横向": round(xext, 2)})
    return out


def outer_ink_tier(r: dict) -> str | None:
    """→ None／'A'（主单：网格外整列墨）／'B'（版心疑似：外侧条里有鱼尾黑块）／'C'（稀字，低置信，只留痕）。判据与 CV0 12-23 rule.tier 一致（判据只留 manager 这一份，改判据先跟 CV0 说）。"""
    hits = []
    for s in "LR":
        x = r.get(s) or {}
        f = x.get("frame")
        rows = x.get("rows", 0)
        strong = (f is not None and f >= .95 and rows >= 1) or (f is not None and f >= .72 and rows >= 20) or (f is None and rows >= 18)
        if strong:
            hits.append("B" if x.get("tail", 0) > 0 else "A")
        elif f is None and rows >= 3 and not x.get("tail"):
            hits.append("C")
    return min(hits) if hits else None


def outer_ink(bd: dict | None, wins: dict[int, dict], gray_orig, thr: dict) -> dict | None:
    """网格外整列墨（全上古文「版心占一窗，最外一列正文落网格外」型，CV0 12-23 判据，CV2 12-23 在 243 个看过图的真漏页上量过）：
    最外竖线外、版框线内的条带里，按 0.75 列距分行数有字墨的行数（rows），找版框线（frame，列距倍数；找不到＝None），数鱼尾黑块（tail）。
    ``bd``＝border_detect 产物；``wins``＝column_warp／column_crop 的列窗（取 border_top_y/border_bottom_y 中位）；``gray_orig``＝原图灰度（原图方向）。
    返回 {"n","pit","L":{tail,rows,w,frame},"R":{…},"档":A/B/C/None}；算不出（缺图／线／cv2／窗）→None。"""
    ot = thr.get("outer_ink")
    if not ot or gray_orig is None or not wins:
        return None
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    b = (bd or {}).get("borders") or {}
    vs = b.get("verticals") or []
    W = b.get("width")
    if len(vs) < 4 or not W or len(wins) < 3:
        return None
    sc = ot.get("scale", 0.25)
    g = np.asarray(gray_orig)
    if g.ndim != 2:
        return None
    g = cv2.resize(g, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
    im = (g < 128).astype(np.uint8)
    hh, ww = im.shape
    try:
        tp, bp = (float(np.median([c[k] for c in wins.values()])) * sc for k in ("border_top_y", "border_bottom_y"))
    except (KeyError, TypeError):
        return None
    ymid = (tp + bp) / 2 / sc
    pit = float(np.median(np.abs(np.diff([float(_xat(v, ymid)) for v in vs])))) * sc
    if pit < ot.get("min_pit", 10):
        return None
    ys = np.arange(int(tp + 0.3 * pit), int(bp - 0.3 * pit), 3)
    if len(ys) < 5:
        return None
    res: dict = {"n": len(wins), "pit": round(pit / sc)}
    for side, v, sg in (("R", vs[0], 1), ("L", vs[-1], -1)):      # 右起坐标转左起：最右线向右外、最左线向左外
        x0 = W * sc - np.array([float(_xat(v, y / sc)) for y in ys]) * sc
        frame = None
        for d in range(int(0.15 * pit), int(2.0 * pit), 2):
            xs = (x0 + sg * d).astype(int)
            ok = (xs >= 0) & (xs < ww)
            if ok.mean() < .9:
                break
            if im[ys[ok], xs[ok]].mean() >= .7:
                frame = d
                break
        lim = min(frame if frame is not None else int(1.2 * pit), int(1.3 * pit))
        ylo, yhi = int(tp + 0.2 * pit), int(bp - 0.2 * pit)
        xc = x0[len(x0) // 2]
        a, z = sorted((xc + sg * 0.08 * pit, xc + sg * (lim - 4)))
        a, z = max(0, int(a)), min(ww, int(z))
        rows = tail = 0
        if z - a >= 0.3 * pit and yhi > ylo:
            n, _l, st, ce = cv2.connectedComponentsWithStats(im[ylo:yhi, a:z], 8)
            keep = (st[:, 3] >= 0.06 * pit) & (st[:, 3] <= 1.3 * pit) & (st[:, 2] >= 0.06 * pit) & (st[:, 2] <= 1.3 * pit) & (st[:, 4] >= 0.004 * pit * pit)
            keep[0] = False
            tailv = 0.0
            for i in range(1, n):             # 鱼尾黑块（版心标志）
                if st[i, 4] >= 0.10 * pit * pit and st[i, 2] >= 0.3 * pit and st[i, 4] / (st[i, 2] * st[i, 3]) >= 0.5:
                    tailv = max(tailv, round(st[i, 4] / (pit * pit), 2))
            tail = tailv
            cell = 0.75 * pit
            area = np.zeros(int((yhi - ylo) / cell) + 2)
            for i in np.where(keep)[0]:
                area[int(ce[i, 1] / cell)] += st[i, 4]
            rows = int(((area / (pit * cell)) >= 0.03).sum())
        res[side] = {"tail": tail, "rows": rows, "w": round((z - a) / pit, 2), "frame": None if frame is None else round(frame / pit, 2)}
    res["档"] = outer_ink_tier(res)
    return res


def blank_page_check(cols: list[dict], geom: dict[int, dict], wins: dict[int, dict], gray, seals, thr: dict) -> list[dict]:
    """闸判 blank 的页：逐列看有没有一小段字墨（单字／两三字列，整列占比被稀释，所以只看长 ``local_len``×列宽的最浓一段）。
    blank 页本应整页无字，真有字就是闸或页型判错（三国志 10:11「辨耶」、后汉书 16:55「上」、21:88「誤」）。
    阈值 blank.local_abs 在 6 个 blank 页上有字列 0.085–0.14、空列 ≤0.004，中间隔了一个数量级。"""
    if gray is None:
        return []
    ut, bt = thr["uncovered"], thr.get("blank") or {}
    gh, gw = gray.shape[:2]
    seals = [b for b in seals if not ((b[2] - b[0]) > 0.35 * gw and (b[3] - b[1]) > 0.35 * gh)]
    out = []
    for c in cols:
        k = c["col"]
        g = geom.get(k) or {}
        if c.get("chars") or k not in wins or is_exempt(g.get("col_kind"), g.get("col_kind_src")):
            continue
        glo, loc, _w = window_ink(gray, wins[k], seals, inset=ut["inset"], vtrim=ut["vtrim"], seal_min_keep=ut["seal_min_keep"],
                                  line_frac=ut.get("line_frac", 0.0), local_len=bt.get("local_len", 0.8), seal_pad=ut.get("seal_pad", 0.0))
        if loc is not None and loc >= bt.get("local_abs", 0.05):
            out.append({"列": k, "墨": round(glo or 0.0, 4), "最浓段": round(loc, 4)})
    return out


def seg_defect_runs(cols: list[dict], thr: dict) -> list[dict]:
    """多切／错位簇：列内多数格已放行，却有一串连续未放行的格、其中有 `seg_defect` 疑点（后汉书 08:105 第 8 列「六萬」三格切成两字）。
    只看定字层，不看图；阈值 seg_defect.{min_cells,admit_frac,min_run}。12-22 后汉书 32 册扫 79 列（去列头串后约 65）；看图 30 列里 13 真多切、17 误报（读不出但格对、空头格），精度约五成，不够登记，只记录。"""
    t = thr.get("seg_defect") or {}
    out = []
    for c in cols:
        ch = c.get("chars") or []
        slots = sorted({x.get("slot") for x in ch if x.get("slot") is not None})
        if len(slots) < t.get("min_cells", 8):
            continue
        bad = {x["slot"] for x in ch if x.get("slot") is not None and not x.get("admit")}
        if (len(slots) - len(bad)) / len(slots) < t.get("admit_frac", 0.6):
            continue
        sd = sorted({x["slot"] for x in ch if any("seg_defect" in str(q) for q in x.get("doubts") or [])})
        if not sd:
            continue
        first_ok = min((sl for sl in slots if sl not in bad), default=None)
        run = best = 0
        prev = None
        for sl in slots:
            if first_ok is not None and sl < first_ok:     # 列头的未放行串（空头格、抬头）不算多切
                prev = sl
                continue
            run = run + 1 if (sl in bad and prev in bad) else (1 if sl in bad else 0)
            best = max(best, run)
            prev = sl
        if best >= t.get("min_run", 2):
            out.append({"列": c["col"], "串长": best, "缺陷槽": sd})
    return out


def check_pack(vol_dir: Path, get_image: Callable[[int], object | None], nonbody: dict[str, str] | None = None,
               thr: dict | None = None, pages: set[int] | None = None, book_id: str | None = None) -> dict:
    """整册扫：返回
    {"uncovered_cols": [{页,列,原因,类型,墨}], "interior_zero_cols": [{页,列,原因,类型,左侧正文列}], "banxin_by_cut": [...],
     "checked_pages": n, "ink_pages": n, "mode": "warn"|"block"}。
    ``vol_dir``＝包里本册目录；``get_image(页)``：原图（缺了返回 None，该页只做拓扑侧）；``nonbody``：册配置非正文页 {页号字符串: 页型}。"""
    thr = thr or load_thresholds()
    nonbody = nonbody or {}
    vol_dir = Path(vol_dir)
    win_dir = next((vol_dir / d for d in WIN_DIRS if (vol_dir / d).is_dir()), None)
    out = {"uncovered_cols": [], "interior_zero_cols": [], "banxin_by_cut": [], "zero_cell_ink_pages": [], "edge_strip_pages": [], "edge_wide_text": [], "col_wide_unsplit": [], "wide_window_pages": [], "wide_window_checked": 0, "jiazhu_lump_cells": [], "jiazhu_lump_checked": 0, "ink_band_pages": [], "ink_band_checked": 0, "line_overlap_pages": [], "line_overlap_checked": 0, "outer_strip_pages": [], "outer_strip_checked": 0, "outer_ink_pages": [], "outer_ink_checked": 0, "banxin_text_pages": [], "seg_defect_cols": [], "banxin_decl_text": [], "wide_flag_pages": 0, "wide_flag_body_pages": 0, "blank_page_ink": [], "blank_pages": 0, "blank_ink_pages": 0, "checked_pages": 0,
           "ink_pages": 0, "col_miss_pages": [], "col_miss_checked": 0, "col_short_pages": [], "col_short_checked": 0, "mode": thr["uncovered"]["mode"]}
    bd_rev: dict[str, str] = {}
    for ln in (vol_dir / "border_detect" / "_manifest.jsonl").read_text(encoding="utf-8").splitlines() if (vol_dir / "border_detect" / "_manifest.jsonl").exists() else []:
        try:
            r0 = json.loads(ln)
            bd_rev[r0["key"]] = r0.get("code_rev")
        except (ValueError, KeyError):
            continue
    for f in decide_pages(vol_dir):
        m = re.match(r"p(\d+)", f.stem)
        if not m:
            continue
        pg = int(m.group(1))
        if (pages is not None and pg not in pages) or str(pg) in nonbody:
            continue
        gate = (_read(vol_dir / "border_detect_gate" / f.name) or {}).get("border_detect_gate_manifest") or {}
        ptype = gate.get("page_type", "body")
        if ptype not in ("body", "blank"):
            continue
        is_blank = ptype == "blank"          # 闸判「空白页」：有字也要报（三国志 10:11「辨耶」），单独计，不混进正文列指标
        try:
            cols = layer_strict(json.loads(f.read_text(encoding="utf-8"))).get("columns") or []
        except (OSError, ValueError, KeyError):
            continue
        geom = {c["col"]: c for c in ((_read(vol_dir / "column_geometry" / f.name) or {}).get("column_geometry") or {}).get("columns") or []}
        wins = {}
        if win_dir is not None:
            wins = {c["col"]: c for c in ((_read(win_dir / f.name) or {}).get("column_windows") or {}).get("columns") or []}
        seals = [tuple(s["bbox"]) for s in ((_read(vol_dir / "seal_detect" / f.name) or {}).get("seals") or {}).get("seals") or []]
        img = get_image(pg) if wins else None
        gray = canonical_gray(img) if img is not None else None
        if is_blank:
            out["blank_pages"] += 1
            out["blank_ink_pages"] += gray is not None
            hit = blank_page_check(cols, geom, wins, gray, seals, thr)
            if hit:
                out["blank_page_ink"].append({"页": pg, "列": [x["列"] for x in hit], "墨": max(x["墨"] for x in hit), "最浓段": max(x["最浓段"] for x in hit)})
            continue
        r = check_page(cols, geom, wins, gray, seals, thr)
        out["wide_flag_body_pages"] += 1
        for x in seg_defect_runs(cols, thr):         # 多切／错位簇（只记，指标名待 CV0 登记）
            out["seg_defect_cols"].append({"页": pg, **x})
        if rev_has_wide_flag(bd_rev.get(f.stem), thr):          # 页的 border_detect 是带旗的代码出的才算；旧包没有旗，不能当「没命中」
            out["wide_flag_pages"] += 1
            for x in wide_unsplit_flags(_read(vol_dir / "border_detect" / f.name)):      # 页旗，不看图；只在 gate 判 body 的页（题叶／封面按页型排除）
                out["col_wide_unsplit"].append({"页": pg, **x})
        bd_doc = _read(vol_dir / "border_detect" / f.name)
        ww = wide_window_cols(bd_doc, geom, thr)
        if ww is not None:               # 超宽窗只读提示：只要有 border_detect 就能算，不要原图
            out["wide_window_checked"] += 1
            for x in ww:
                out["wide_window_pages"].append({"页": pg, **x})
        lo = line_overlap_pairs(bd_doc, thr)      # 两线重合（只读 border_detect，不要原图）
        if lo is not None:
            out["line_overlap_checked"] += 1
            for x in lo:
                out["line_overlap_pages"].append({"页": pg, **x})
        if img is not None:                       # 未盖墨带（只告警；精度约 45%，用来列待查页，不改产物）
            ib = uncovered_ink_bands(_read(vol_dir / "row_segment" / f.name), bd_doc, np_asarray_orig(img), thr)
            if ib is not None:
                out["ink_band_checked"] += 1
                for x in ib:
                    out["ink_band_pages"].append({"页": pg, **x})
        if img is not None:                       # 版心占列窗、对侧缺整列（晋书 12-28；先只警告；列数取闸 expected_cols，见 col_miss.py）
            from . import col_miss as CM
            _bd, _rs = _read(vol_dir / "border_detect" / f.name), _read(vol_dir / "row_segment" / f.name)
            if gate.get("expected_cols") and _bd and _rs:
                out["col_miss_checked"] += 1
                cm = CM.check_page(gate, _bd, _rs, np_asarray_orig(img), thr.get("col_miss"),
                                   bt_cols=CM.book_text_cols(book_id, vol_dir.name, pg) if book_id else None)
                if cm:
                    out["col_miss_pages"].append({"页": pg, "指纹": CM.page_fp(vol_dir, f.name), **cm})
        if img is not None:                       # 列内大量缺格（列窗有格但格数远少于该有的；先只警告，见 col_short.py）
            from . import col_short as CS
            _bd2, _rs2 = _read(vol_dir / "border_detect" / f.name), _read(vol_dir / "row_segment" / f.name)
            if _bd2 and _rs2:
                out["col_short_checked"] += 1
                cs = CS.check_page(_rs2, _bd2, np_asarray_orig(img), thr.get("col_short"),
                                   CS.book_text_col_cells(book_id, vol_dir.name, pg) if book_id else None)
                if cs:
                    out["col_short_pages"].append({"页": pg, "列": cs})
        if img is not None:                       # 夹注列一格盖多行（只告警）
            jl = jiazhu_lump_cells(_read(vol_dir / "row_segment" / f.name), np_asarray_orig(img), thr)
            if jl is not None:
                out["jiazhu_lump_checked"] += 1
                for x in jl:
                    out["jiazhu_lump_cells"].append({"页": pg, **x})
        if img is not None:                       # 边外字：最外线外条带有整条字（只记，不拦；「同侧」是版心外邻叶不算）
            os_ = outer_strip(_read(vol_dir / "border_detect" / f.name), np_asarray_orig(img), geom, thr)
            if os_ is not None:
                out["outer_strip_checked"] += 1
                for x in os_:
                    out["outer_strip_pages"].append({"页": pg, **x})
            oi = outer_ink(_read(vol_dir / "border_detect" / f.name), wins, np_asarray_orig(img), thr)       # 网格外整列墨（A 报警／B 疑似版心／C 稀字留痕；只告警）
            if oi is not None:
                out["outer_ink_checked"] += 1
                if oi["档"]:
                    side = [k for k in "RL" if (oi[k]["rows"] >= 1 and oi[k]["frame"] is not None) or oi[k]["rows"] >= 3]
                    out["outer_ink_pages"].append({"页": pg, "档": oi["档"], "缘": "".join(side), **{k: oi[k] for k in "RL"}})
        out["checked_pages"] += 1
        out["ink_pages"] += gray is not None
        out.setdefault("text_col_counts", {})[pg] = r["n_text_cols"]       # 逐页正文列数（三项合看的「列数异常」提示用）
        for k in ("interior", "uncovered"):
            for x in r[k]:
                tgt = "interior_zero_cols" if k == "interior" else "uncovered_cols"
                out[tgt].append({"页": pg, **x})
        for x in r.get("edge_wide_text") or []:       # 试验：不进指标、不进 close_check，只量误报
            out["edge_wide_text"].append({"页": pg, **x})
        for x in r.get("edge_strip") or []:
            out["edge_strip_pages"].append({"页": pg, **x})
        for x in r.get("banxin_decl") or []:
            out["banxin_decl_text"].append({"页": pg, **x})
        if r["uncovered"] and r["n_text_cols"] == 0:
            out["zero_cell_ink_pages"].append(pg)           # 整页没有一个正文列，而原图有正文量级的墨（14:141 型）
        elif r.get("banxin_text") and r["n_text_cols"] == 0:
            out["zero_cell_ink_pages"].append(pg)           # 同上，墨在被判成版心的列窗里（题名叶第 8 列被钉成版心）
        for x in r.get("banxin_text") or []:
            out["banxin_text_pages"].append({"页": pg, **x})
        for x in r["uncovered"]:
            if x["原因"] in ("banxin_by_cut", "neighbor_leaf"):
                out["banxin_by_cut"].append({"页": pg, **x})
    return out


def uncovered_ink_bands(rs_doc: dict | None, bd_doc: dict | None, gray_orig, thr: dict) -> list[dict] | None:
    """未盖墨带扫描（CV1 bandscan 12-24 的移植，CV2 接入页级检查）：在版框内、第一步网格外 2.2 列距的横向范围里，把「有墨、没被任何非空格框盖住、
    也不是粗横条（上下框线）」的墨按 x 列累加，连续的 x 带宽 ≥0.35 列距、竖向铺满 ≥5/10 段、未盖墨占该带全部墨 ≥0.5 的记一条带。
    返回 ``[{x0, x1, 宽比, 铺满, 未盖墨占比, 距外框}]``（x＝原图 x，右上原点翻成图坐标）；空表＝扫过没带；没有产物／原图／cv2＝None（不报 0）。
    精度低（未分档时全上古文 023 约 42%、003 约 5%、004/005 约 45%、006 80%：版心旁白边、印、邻叶字会带出假带），**只告警、不改产物、不拦**；
    分档（CV1 12-24 压误报，CV2 并入）：``档``＝A（未盖墨占比 ≥``alarm_uncfrac`` 0.88，报警）／B（0.5–0.88，只记不报）；023 的 85 页：A 报 39 真 31（查准 79%、查全 31/36），B 46 条真 5；
    留出 004/005/006 看图 50 页：A 报 26 真 23（88%）、B 真 3。``strong``＝铺满≥9 且未盖墨≥0.9。"""
    c = thr.get("ink_band") or {}
    cols = ((rs_doc or {}).get("cells") or {}).get("columns")
    lines = ((bd_doc or {}).get("line_index") or {}).get("lines")
    if not cols or not lines or gray_orig is None:
        return None
    try:
        import cv2
        import numpy as np
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    sc = float(c.get("scale", 0.25))
    H, W = gray_orig.shape[:2]
    g = cv2.resize(gray_orig, (int(W * sc), int(H * sc)), interpolation=cv2.INTER_AREA)
    ink = (g < int(c.get("ink", 120))).astype(np.uint8)
    m = Image.new("L", (g.shape[1], g.shape[0]), 0)
    d = ImageDraw.Draw(m)
    pad = float(c.get("mask_pad", 3))
    for col in cols:
        for ch in col.get("cells") or []:
            q = ch.get("quad_page")
            if ch.get("kind") == "blank" or not q:
                continue
            xs = [(W - 1 - p[0]) * sc for p in q]
            ys = [p[1] * sc for p in q]
            d.rectangle([min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad], fill=255)
    m = np.array(m) > 0
    k_open = int(c.get("thick_open", 9))
    thick = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((k_open, k_open), np.uint8))
    thick = cv2.dilate(thick, np.ones((5, 5), np.uint8))
    unc = ((ink > 0) & (~m) & (thick == 0)).astype(np.uint8)
    xl = W - 1 - max(l["x1"] for l in lines)
    xr = W - 1 - min(l["x0"] for l in lines)
    top = int(min(l["y0"] for l in lines) * sc)
    bot = int(max(l["y1"] for l in lines) * sc)
    pitch = float(np.median([l["x1"] - l["x0"] for l in lines])) * sc
    if pitch <= 0:
        return None
    ext = float(c.get("ext_pitch", 2.2)) * pitch
    x0 = max(int(xl * sc - ext), 0)
    x1 = min(int(xr * sc + ext), g.shape[1])
    best = None
    for r in range(thick.shape[0]):
        row = thick[r]
        if row.sum() < 0.45 * thick.shape[1]:
            continue
        dd = np.diff(np.concatenate([[0], row, [0]]))
        st, en = np.where(dd == 1)[0], np.where(dd == -1)[0]
        kk = int(np.argmax(en - st))
        ln = en[kk] - st[kk]
        if ln >= 0.45 * thick.shape[1] and (best is None or ln > best[0]):
            best = (ln, st[kk], en[kk])
    bar_l = bar_r = None
    if best:
        x0, x1 = max(x0, best[1] + 2), min(x1, best[2] - 2)
        bar_l, bar_r = best[1], best[2]
    y0, y1 = max(top, 0), min(bot, g.shape[0])
    ht = max(y1 - y0, 1)
    roi = unc[y0:y1, x0:x1]
    if roi.size == 0:
        return []
    prof = roi.sum(0).astype(float)
    kw = max(int(pitch * 0.12), 3)
    sm = np.convolve(prof, np.ones(kw) / kw, "same")
    on = sm > float(c.get("thr_frac", 0.04)) * ht
    out, i = [], 0
    while i < len(on):
        if not on[i]:
            i += 1
            continue
        j = i
        while j < len(on) and on[j]:
            j += 1
        w = j - i
        if w >= float(c.get("min_w_pitch", 0.35)) * pitch:
            sub = roi[:, i:j]
            spread = sum(1 for r in np.array_split(sub.sum(1) > 0, 10) if r.any())
            tot = int(ink[y0:y1, x0 + i:x0 + j].sum())
            frac = int(sub.sum()) / max(tot, 1)
            if spread >= int(c.get("min_spread", 5)) and frac >= float(c.get("min_uncfrac", 0.5)):
                dist = round(min((x0 + i) - bar_l, bar_r - (x0 + j)) / pitch, 2) if bar_l is not None else None
                out.append({"x0": int((x0 + i) / sc), "x1": int((x0 + j) / sc), "宽比": round(w / pitch, 2), "铺满": spread, "未盖墨占比": round(frac, 2), "距外框": dist,
                            "strong": spread >= int(c.get("strong_spread", 9)) and frac >= float(c.get("strong_uncfrac", 0.9)),
                            "档": "A" if frac >= float(c.get("alarm_uncfrac", 0.88)) else "B"})
        i = j
    return out


def line_overlap_pairs(bd_doc: dict | None, thr: dict) -> list[dict] | None:
    """相邻两条竖线几乎重合（中心距 < ``max_gap`` 倍本页中位窗宽）：追踪线把同一条线锁了两次，邻列窗被挤空（CV1 12-24 初查线索）。
    只读 border_detect 的 line_index，不要原图；没有 line_index 返回 None。辅助信号，漏列里只占一小部分。"""
    c = thr.get("line_overlap") or {}
    lines = ((bd_doc or {}).get("line_index") or {}).get("lines")
    if not lines or len(lines) < int(c.get("min_lines", 6)):
        return None
    ws = sorted(l["x1"] - l["x0"] for l in lines)
    med = ws[len(ws) // 2]
    if med <= 0:
        return None
    cs = sorted(((l["x0"] + l["x1"]) / 2, l.get("col")) for l in lines)
    out = []
    for (xa, ca), (xb, cb) in zip(cs, cs[1:]):
        if (xb - xa) < float(c.get("max_gap", 0.35)) * med:
            out.append({"列": [ca, cb], "间距比": round((xb - xa) / med, 2)})
    return out


def wide_window_cols(bd_doc: dict | None, geom: dict[int, dict], thr: dict) -> list[dict]:
    """超宽窗只读提示（CV1 12-24 判据，CV2 接入）：border_detect line_index 的列窗里，某窗宽 > ``k`` 倍本页中位窗宽，疑「一窗并了两栏」
    （内部漏一条线，或最外一列落到网格外、两栏并进一窗；003:25、005:122、007:52 型）。窗数 < ``min_windows`` 的页不看；版心／边窗／表
    （column_geometry 的 col_kind 在 EXEMPT_KIND 且 src 为 layout／config）不算。不读原图、不看字。缺 border_detect 返回 None（算不出，不是 0）。
    汉书、史記宽窄列本来不齐（命中约 10%），按 ``skip_books`` 在指标处整册不报。"""
    w = thr.get("wide_window") or {"k": 1.3, "min_windows": 6}
    lines = ((bd_doc or {}).get("line_index") or {}).get("lines")
    if not lines:
        return None
    ws = sorted(((ln.get("col") or i + 1), float(ln["x1"]) - float(ln["x0"])) for i, ln in enumerate(lines) if "x0" in ln and "x1" in ln)
    if len(ws) < int(w.get("min_windows", 6)):
        return []
    med = sorted(x for _, x in ws)[len(ws) // 2]
    if med <= 0:
        return []
    out = []
    for col, wd in ws:
        if wd <= float(w.get("k", 1.3)) * med:
            continue
        g = geom.get(col) or {}
        if is_exempt(g.get("col_kind"), g.get("col_kind_src")):
            continue
        out.append({"列": col, "宽": int(round(wd)), "中位": int(round(med)), "倍数": round(wd / med, 2)})
    return out


def jiazhu_lump_cells(rs_doc: dict | None, gray_orig, thr: dict) -> list[dict] | None:
    """夹注列里「一格盖了多行字」（023:150:2 型：列尾 slot25 是一个整宽单格，实际盖住 24–26 三对夹注，6 个字只出 1 格）。
    两步：①几何（row_segment 产物，不看图）：列里有夹注格（jiazhu_a／b ≥ ``min_jz``），某非空格高 ≥ ``h_min`` 倍页周期，且是整宽单格（kind 非夹注、宽 ≥0.8 列宽）
    或夹注半格；②墨（要原图）：格框内去掉黑条（行墨占比 > ``bar_frac``）后，文字行数 ≥ ``min_rows``——压在下框黑条上的单字高格、空格不算。
    返回命中清单 ``{列, 格, 子, 类, 高比, 墨行}``；没有 row_segment 返回 None；有原图才做第②步，没原图返回 None（几何候选不报，避免误报）。
    不改切分、不加规则，只告警；全上古文★包 24 册命中 10 格、看图真 8（另 2 个是压黑条的字，已被去黑条挡掉前的候选）。"""
    c = thr.get("jiazhu_lump") or {"h_min": 1.5, "min_rows": 2, "min_jz": 1, "bar_frac": 0.55}
    cells_doc = (rs_doc or {}).get("cells") or {}
    cols = cells_doc.get("columns")
    if not cols or gray_orig is None:
        return None
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    H, W = gray_orig.shape[:2]
    P0 = float(cells_doc.get("period") or 0)
    out = []
    for col in cols:
        cells = col.get("cells") or []
        P = P0 or float(col.get("period") or 0)
        if not cells or not P:
            continue
        if sum(1 for x in cells if x.get("kind") in ("jiazhu_a", "jiazhu_b")) < int(c.get("min_jz", 1)):
            continue
        cx = col.get("content_x") or [0, 0]
        cw = (cx[1] - cx[0]) or 1.0
        for x in cells:
            k = x.get("kind")
            if k in ("blank", "jiazhu_solo") or (x["y1"] - x["y0"]) < float(c.get("h_min", 1.5)) * P:
                continue
            half = k in ("jiazhu_a", "jiazhu_b")
            if not half and ((x.get("x1") or 0) - (x.get("x0") or 0)) / cw < 0.8:
                continue
            q = x.get("quad_page") or []
            if not q:
                continue
            xs = [pt[0] for pt in q]
            ys = [pt[1] for pt in q]
            xa, xb, ya, yb = int(min(xs)), int(max(xs)), max(0, int(min(ys))), min(H, int(max(ys)))
            cr = gray_orig[ya:yb, max(0, W - 1 - xb):max(0, W - 1 - xa)]       # quad_page 的 x 是离页右缘的距离
            if cr.size == 0 or cr.shape[0] < 5 or cr.shape[1] < 5:
                continue
            _, b = cv2.threshold(np.ascontiguousarray(cr), 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            b = cv2.morphologyEx(b, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            rf = b.mean(axis=1)
            ink = (rf > 0.03) & (rf <= float(c.get("bar_frac", 0.55)))
            runs, i, n = [], 0, len(ink)
            while i < n:
                if ink[i]:
                    j = i
                    while j < n and ink[j]:
                        j += 1
                    runs.append([i, j])
                    i = j
                else:
                    i += 1
            m = []
            for r in runs:
                if m and r[0] - m[-1][1] < 0.10 * P:
                    m[-1][1] = r[1]
                else:
                    m.append(r)
            rows = sum(1 for r in m if r[1] - r[0] >= 0.25 * P)
            if rows >= int(c.get("min_rows", 2)):
                out.append({"列": col.get("col"), "格": x.get("slot"), "子": x.get("sub"), "类": "半格" if half else "整宽",
                            "高比": round((x["y1"] - x["y0"]) / P, 2), "墨行": rows})
    return out


def three_way(res: dict | None) -> dict:
    """漏列三项合看（只告警，不拦）：有墨 0 格列（不含版心／邻叶）、页缘外半列字、边外字（对侧＋待看）。
    state：``none``＝没算（没定字层／没读到原图）；``partial``＝算了但边外字没算（没原图／border_detect／opencv）；``ok``＝三项都算了。
    没算不是 0 命中：调用方必须把 ``none``／``partial`` 报出来，不能当通过。"""
    if not res or not res.get("checked_pages"):
        return {"state": "none", "text": "⚠漏列自检没算（没取到定字层）——不代表没漏列"}
    if not res.get("ink_pages"):
        return {"state": "none", "text": "⚠漏列自检没算（没读到原图／列窗口，只剩拓扑侧）——不代表没漏列"}
    unc = sorted({x["页"] for x in res.get("uncovered_cols", []) if x["原因"] not in ("banxin_by_cut", "neighbor_leaf")})
    edge = sorted({x["页"] for x in res.get("edge_strip_pages", [])})
    outer_ok = res.get("outer_strip_checked", 0) > 0
    outer = sorted({x["页"] for x in res.get("outer_strip_pages", []) if x.get("侧") in ("对侧", "待看")}) if outer_ok else []
    hit = sorted(set(unc) | set(edge) | set(outer))
    tc = res.get("text_col_counts") or {}
    odd: list[int] = []
    if len(tc) >= 20:                     # 逐页列数与同册中位比：少 2 列以上（先只提示，页型不同的页会有误报）
        med = sorted(tc.values())[len(tc) // 2]
        odd = sorted(pg for pg, n in tc.items() if n <= med - 2)
    parts = [f"有墨0格列 {len(unc)} 页", f"页缘半列 {len(edge)} 页", f"边外字 {len(outer)} 页" if outer_ok else "边外字没算"]
    text = "漏列三项：" + "、".join(parts)
    if hit:
        text += "；命中页 " + "、".join(str(x) for x in hit[:12]) + ("…" if len(hit) > 12 else "") + "——看图核"
    if odd:
        text += f"；列数比同册中位少 2 列以上 {len(odd)} 页（" + "、".join(str(x) for x in odd[:10]) + ("…" if len(odd) > 10 else "") + "，看图核）"
    if not outer_ok:
        text = "⚠" + text + "（边外字没算，不代表没漏）"
    text += "；三项都没命中也不代表没漏列（召回约七成）"
    return {"odd_cols": odd, "state": "ok" if outer_ok else "partial", "text": text, "unc": unc, "edge": edge, "outer": outer, "hit": hit}


def counts(res: dict | None) -> dict | None:
    """summary.json 用的计数：与 metric_lines 的 CUT.* 指标同口径（UNCOVERED_INK_COLS 不含 banxin_by_cut／neighbor_leaf）。没读到定字层返回 None。"""
    if not res or not res.get("checked_pages"):
        return None
    unc = res["uncovered_cols"]
    have_img = res.get("ink_pages", 0) > 0
    return {"mode": res.get("mode"), "checked_pages": res["checked_pages"], "ink_pages": res.get("ink_pages", 0),
            "UNCOVERED_INK_COLS": sum(1 for x in unc if x["原因"] not in ("banxin_by_cut", "neighbor_leaf")) if have_img else None,
            "UNCOVERED_INK_COLS_MARGIN": len(res.get("banxin_by_cut", [])) if have_img else None,
            "UNCOVERED_EDGE_COLS": len(res.get("edge_wide_text", [])) if have_img else None,
            "UNCOVERED_INK_PAGES6": len({pg for pg in {x["页"] for x in unc} if sum(1 for x in unc if x["页"] == pg and x["原因"] not in ("banxin_by_cut", "neighbor_leaf")) >= 6}) if have_img else None,
            "ZERO_CELL_INK_PAGES": len(res.get("zero_cell_ink_pages", [])) if have_img else None,
            "EDGE_STRIP_PAGES": len(res.get("edge_strip_pages", [])) if have_img else None,
            "OUTER_INK_PAGES": sum(1 for x in res.get("outer_ink_pages", []) if x["档"] == "A") if res.get("outer_ink_checked", 0) else None,
            "BANXIN_DECL_TEXT_COLS": len(res.get("banxin_decl_text", [])),
            "COL_SHORT_PAGES": len(res.get("col_short_pages", [])) if res.get("col_short_checked", 0) else None,
            "COL_MISS_PAGES": sum(1 for x in res.get("col_miss_pages", []) if not x.get("低墨")) if res.get("col_miss_checked", 0) else None,
            "COL_MISS_LOW_PAGES": sum(1 for x in res.get("col_miss_pages", []) if x.get("低墨")) if res.get("col_miss_checked", 0) else None,
            "BLANK_PAGE_INK_PAGES": len(res.get("blank_page_ink", [])) if (res.get("blank_ink_pages", 0) > 0 or not res.get("blank_pages")) else None,
            "blank_pages": res.get("blank_pages", 0)}


# ── 指标推送（GM3 §5.2 TVQ jsonl；缺输入发 null＋MISSING，不写 0）────────────────────────────────

def metric_lines(book_id: str, vol: str, res: dict, ts: str, src: str = "col_leak@v1", pack_label: str | None = None) -> list[dict]:
    """册级指标行（名字见 CV0 接入契约 §3，12-22 登记，全部只告警）：tag＝BOOK.<book_id>.<册>.CUT.<指标>，window＝``pack:<包标签>``（没给标签写 ``vol``）。
    UNCOVERED_INK_COLS（正文列，不含纯版心／邻叶）、UNCOVERED_INK_COLS_MARGIN（切字兜底判版心＋邻叶漏入）、UNCOVERED_INK_PAGES6（同页 ≥6 个被报正文列的页数）、
    EDGE_STRIP_PAGES、ZERO_CELL_INK_PAGES、BLANK_PAGE_INK_PAGES。读不到＝value null＋MISSING（没取到定字层／没读到原图），不写 0；n＝扫的页数，<20 → UNCERTAIN。
    不查 cover／roster 等非 blank 的非正文页（已知盲区，不报）。"""
    n = res.get("checked_pages", 0)
    q = "UNCERTAIN" if n < 20 else "GOOD"
    have_img = res.get("ink_pages", 0) > 0
    window = f"pack:{pack_label}" if pack_label else "vol"

    def line(name, value, detail, unit, needs_img=True):
        base = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.{name}", "n": n, "window": window, "unit": unit, "src": src}
        if n == 0 or (needs_img and not have_img):
            return {**base, "value": None, "quality": "MISSING", "detail": {"missing": "没取到定字层" if n == 0 else "没读到原图"}}
        return {**base, "value": value, "quality": q, "detail": detail}

    margin = ("banxin_by_cut", "neighbor_leaf")
    body_unc = [x for x in res["uncovered_cols"] if x["原因"] not in margin]
    marg = [x for x in res["uncovered_cols"] if x["原因"] in margin]
    per_page: dict[int, int] = {}
    for x in body_unc:
        per_page[x["页"]] = per_page.get(x["页"], 0) + 1
    p6 = sorted(pg for pg, c in per_page.items() if c >= 6)

    def keys(rows, cap=20):
        return {"cols": [f"{x['页']}:{x['列']}" for x in rows[:cap]], "reasons": sorted({x["原因"] for x in rows})}

    blank = res.get("blank_page_ink", [])
    wf, wb = res.get("wide_flag_pages", 0), res.get("wide_flag_body_pages", 0)
    wpages = sorted({x["页"] for x in res.get("col_wide_unsplit", [])})
    wdetail = {"pages": [f"{x['页']}:{x['列']}×{x['倍数']}" for x in res.get("col_wide_unsplit", [])[:20]], "flag_pages": wf, "body_pages": wb}
    if n == 0 or wf == 0:
        wl = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.COL_WIDE_UNSPLIT_PAGES", "value": None, "n": n, "window": window, "unit": "pages", "src": src,
              "quality": "MISSING", "detail": {"missing": "没取到定字层" if n == 0 else "包里 border_detect 早于带 col_wide_unsplit 旗的 cv（旧包没旗，不报 0）", "flag_pages": wf, "body_pages": wb}}
    else:
        wl = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.COL_WIDE_UNSPLIT_PAGES", "value": len(wpages), "n": wf, "window": window, "unit": "pages", "src": src,
              "quality": "UNCERTAIN" if (wf < 20 or wf < wb) else "GOOD", "detail": {**wdetail, **({"partial": True} if wf < wb else {})}}
    out = [
        line("UNCOVERED_INK_COLS", len(body_unc), keys(body_unc), "cols"),
        line("UNCOVERED_INK_COLS_MARGIN", len(marg), keys(marg), "cols"),
        line("UNCOVERED_INK_PAGES6", len(p6), {"pages": p6[:20]}, "pages"),
        # layout 判 edge 的整列正文（窗宽≥1.5 倍正文列、墨不少于页正文 0.7 倍）；另登一名、不并进主指标（CV0 12-22 定，样本少，扫过脉经／殿本／史記误报仍 0 再议）
        line("UNCOVERED_EDGE_COLS", len(res.get("edge_wide_text", [])), {"cols": [f"{x['页']}:{x['列']}" for x in res.get("edge_wide_text", [])[:20]]}, "cols"),
        line("ZERO_CELL_INK_PAGES", len(res["zero_cell_ink_pages"]), {"pages": res["zero_cell_ink_pages"][:20]}, "pages"),
        line("EDGE_STRIP_PAGES", len(res.get("edge_strip_pages", [])), {"pages": [f"{x['页']}{x['缘']}" for x in res.get("edge_strip_pages", [])[:20]]}, "pages"),
        # 判成版心的列（含 col_kind_pages 点名）里还有已放行字：不看图，只读定字层＋列型；只告警（CV0 12-22 保险第 2 条）
        line("BANXIN_DECL_TEXT_COLS", len(res.get("banxin_decl_text", [])), {"cols": [f"{x['页']}:{x['列']}({x['已放行字数']})" for x in res.get("banxin_decl_text", [])[:20]]}, "cols", needs_img=False),
    ]
    bl = line("BLANK_PAGE_INK_PAGES", len(blank), {"pages": [f"{x['页']}:{','.join(map(str, x['列']))}" for x in blank[:20]], "blank_pages": res.get("blank_pages", 0)}, "pages")
    if res.get("blank_pages", 0) > 0 and res.get("blank_ink_pages", 0) == 0 and bl["quality"] != "MISSING":     # 本册没有 blank 页＝0；有 blank 页但没读到原图＝算不出
        bl = {**bl, "value": None, "quality": "MISSING", "detail": {"missing": "没读到原图"}}
    # 边外字：值＝「对侧」＋「待看」的页数，不含「同侧」（版心外邻叶）；对侧／待看分开计数；没 opencv 或没原图＝MISSING
    osp = res.get("outer_strip_pages", [])
    ock = res.get("outer_strip_checked", 0)
    by_side = {k: sorted({f"{x['页']}{x['缘']}" for x in osp if x["侧"] == k}, key=lambda t: (int(t[:-1]), t[-1])) for k in ("对侧", "待看", "同侧")}
    if n == 0 or ock == 0:
        ol = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.OUTER_STRIP_PAGES", "value": None, "n": n, "window": window, "unit": "pages", "src": src,
              "quality": "MISSING", "detail": {"missing": "没取到定字层" if n == 0 else "没读到原图／border_detect／opencv"}}
    else:
        pages = {int(t[:-1]) for k in ("对侧", "待看") for t in by_side[k]}
        ol = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.OUTER_STRIP_PAGES", "value": len(pages), "n": ock, "window": window, "unit": "pages", "src": src,
              "quality": "UNCERTAIN" if ock < 20 else "GOOD",
              "detail": {"对侧": by_side["对侧"][:20], "对侧_n": len(by_side["对侧"]), "待看": by_side["待看"][:30], "待看_n": len(by_side["待看"]), "同侧_n": len(by_side["同侧"])}}
    # 网格外整列墨（CV0 12-23 判据；值＝A 档页数，B 版心疑似、C 稀字留痕分开计；没读到原图／cv2＝MISSING）
    oip = res.get("outer_ink_pages", [])
    oc = res.get("outer_ink_checked", 0)
    if n == 0 or oc == 0:
        il = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.OUTER_INK_PAGES", "value": None, "n": n, "window": window, "unit": "pages", "src": src,
              "quality": "MISSING", "detail": {"missing": "没取到定字层" if n == 0 else "没读到原图／border_detect／列窗／opencv"}}
    else:
        tiers = {k: sorted(x["页"] for x in oip if x["档"] == k) for k in "ABC"}
        il = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.OUTER_INK_PAGES", "value": len(tiers["A"]), "n": oc, "window": window, "unit": "pages", "src": src,
              "quality": "UNCERTAIN" if oc < 20 else "GOOD",
              "detail": {"A": [f"{x['页']}{x['缘']}" for x in oip if x["档"] == "A"][:30], "B": tiers["B"][:30], "B_n": len(tiers["B"]), "C_n": len(tiers["C"])}}
    # 超宽窗（只读提示，不要原图）：汉书、史記宽窄列本来不齐，按书性质 layout.col_width_uneven 整册不发；没有 border_detect＝MISSING，不写 0
    wcfg = load_thresholds().get("wide_window") or {}
    ww_lines: list[dict] = []
    try:
        from . import book_policy
        _skip_ww = bool(book_policy.behavior(book_id)["col_leak.wide_window_skip"])
    except (OSError, ValueError):
        _skip_ww = False
    if not _skip_ww:
        wwp = res.get("wide_window_pages", [])
        wwn = res.get("wide_window_checked", 0)
        if n == 0 or wwn == 0:
            ww_lines.append({"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.WIDE_WINDOW_PAGES", "value": None, "n": n, "window": window, "unit": "pages", "src": src,
                             "quality": "MISSING", "detail": {"missing": "没取到定字层" if n == 0 else "没读到 border_detect"}})
        else:
            ww_lines.append({"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.WIDE_WINDOW_PAGES", "value": len({x["页"] for x in wwp}), "n": wwn, "window": window, "unit": "pages", "src": src,
                             "quality": "UNCERTAIN" if wwn < 20 else "GOOD",
                             "detail": {"pages": [f"{x['页']}:{x['列']}×{x['倍数']}" for x in wwp[:20]]}})
    # 夹注一格盖多行（只告警，要原图）：value＝命中格数；没读到原图／row_segment＝MISSING
    jl_n = res.get("jiazhu_lump_checked", 0)
    jlc = res.get("jiazhu_lump_cells", [])
    jl_line = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.JIAZHU_LUMP_CELLS", "value": None if (n == 0 or jl_n == 0) else len(jlc), "n": jl_n, "window": window, "unit": "cells", "src": src,
               "quality": "MISSING" if (n == 0 or jl_n == 0) else ("UNCERTAIN" if jl_n < 20 else "GOOD"),
               "detail": ({"missing": "没读到原图或 row_segment"} if (n == 0 or jl_n == 0)
                          else {"cells": [f"{x['页']}:{x['列']}:{x['格']}{x['子'] or ''}×{x['高比']}/{x['墨行']}行" for x in jlc[:20]]})}
    # 未盖墨带（CV1 bandscan 移植；值＝A 档（未盖墨≥0.88）页数，B 档（0.5–0.88）只在 detail 记数；同页多带只算一页；只告警列待查页；指标名待 CV0 登记）
    ibp = res.get("ink_band_pages", [])
    ibn = res.get("ink_band_checked", 0)
    ib_line = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.UNCOVERED_BAND_PAGES", "value": None if (n == 0 or ibn == 0) else len({x["页"] for x in ibp if x["档"] == "A"}), "n": ibn, "window": window, "unit": "pages", "src": src,
               "quality": "MISSING" if (n == 0 or ibn == 0) else ("UNCERTAIN" if ibn < 20 else "GOOD"),
               "detail": ({"missing": "没读到原图／row_segment／border_detect／opencv"} if (n == 0 or ibn == 0)
                          else {"A": sorted({x["页"] for x in ibp if x["档"] == "A"})[:40], "strong_n": len({x["页"] for x in ibp if x["strong"]}),
                                "B_n": len({x["页"] for x in ibp if x["档"] == "B"} - {x["页"] for x in ibp if x["档"] == "A"}), "B": sorted({x["页"] for x in ibp if x["档"] == "B"} - {x["页"] for x in ibp if x["档"] == "A"})[:40]})}
    # 两线重合（不要原图；辅助信号）
    lop = res.get("line_overlap_pages", [])
    lon = res.get("line_overlap_checked", 0)
    lo_line = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.LINE_OVERLAP_PAGES", "value": None if (n == 0 or lon == 0) else len({x["页"] for x in lop}), "n": lon, "window": window, "unit": "pages", "src": src,
               "quality": "MISSING" if (n == 0 or lon == 0) else ("UNCERTAIN" if lon < 20 else "GOOD"),
               "detail": ({"missing": "没读到 border_detect"} if (n == 0 or lon == 0)
                          else {"pages": [f"{x['页']}:{x['列'][0]}|{x['列'][1]}×{x['间距比']}" for x in lop[:20]]})}
    # 版心占列窗、对侧缺整列（col_miss.py；值＝命中页数，只告警；detail 分「待看」与「已登记」，登记键＝册:页:包指纹，见 config/col_miss_waivers.json）
    from . import col_miss as CM
    cmp_, cmn = res.get("col_miss_pages", []), res.get("col_miss_checked", 0)
    if n == 0 or cmn == 0:
        cm_line = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.COL_MISS_PAGES", "value": None, "n": cmn, "window": window, "unit": "pages", "src": src, "quality": "MISSING",
                   "detail": {"missing": "没读到原图／border_detect／row_segment／闸的 expected_cols"}}
        cml_line = {**cm_line, "tag": f"BOOK.{book_id}.{vol}.CUT.COL_MISS_LOW_PAGES"}
    else:
        wv = CM.load_col_miss_waivers()
        low = sorted(x["页"] for x in cmp_ if x.get("低墨"))       # 墨 0.06–0.10：真假难分（晋书 20:210 真、三国志 06:132 假），单列指标 COL_MISS_LOW_PAGES、不计入 COL_MISS_PAGES（counts() 同口径）
        cmp_ = [x for x in cmp_ if not x.get("低墨")]
        vd = {x["页"]: CM.verdict_of(wv, book_id, vol, x["页"], x["指纹"]) for x in cmp_}
        cm_line = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.COL_MISS_PAGES", "value": len(cmp_), "n": cmn, "window": window, "unit": "pages", "src": src,
                   "quality": "UNCERTAIN" if cmn < 20 else "GOOD",
                   "detail": {"待看": sorted(p for p, v in vd.items() if v is None)[:40], "真缺列": sorted(p for p, v in vd.items() if v == "真"),
                              "假报": sorted(p for p, v in vd.items() if v == "假")[:40], "低墨待看": low[:40],
                              "类": {str(x["页"]): f"{x['类']}:{x['缺列x'][0]}-{x['缺列x'][1]}" for x in cmp_[:20]}}}
        cml_line = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.COL_MISS_LOW_PAGES", "value": len(low), "n": cmn, "window": window, "unit": "pages", "src": src,
                    "quality": "UNCERTAIN",       # 低墨：真假难分，永远只算待看
                    "detail": {"低墨待看": low[:40]}}
    csp, csn = res.get("col_short_pages", []), res.get("col_short_checked", 0)
    if csn == 0:
        cs_line = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.COL_SHORT_PAGES", "value": None, "n": 0, "window": window, "unit": "pages", "src": src, "quality": "MISSING",
                   "detail": {"missing": "没读到原图／border_detect／row_segment"}}
    else:
        cs_line = {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.COL_SHORT_PAGES", "value": len(csp), "n": csn, "window": window, "unit": "pages", "src": src,
                   "quality": "UNCERTAIN" if csn < 20 else "GOOD",
                   "detail": {"页列": {str(x["页"]): [f"{c['列']}列{c['格']}格/应{c['应有']}缺墨{c['缺墨段']}" for c in x["列"]] for x in csp[:20]}}}
    return out + [bl, wl, ol, il] + ww_lines + [jl_line, ib_line, lo_line, cm_line, cml_line, cs_line]
