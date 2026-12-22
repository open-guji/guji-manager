# -*- coding: utf-8 -*-
"""cut-health / cut-flip：只读切字产物包（row_segment、border_detect_gate），不看图、不要 torch。

来源：CV2 数据驱动报告（ai-team domain/CV/A22/数据驱动报告-2026-12-22.md）§4.3；扫描脚本 colscan.py 的正式化。
纯函数：输入包里一册的目录（`<vol_dir>/row_segment/pNNNN.json`，可选 `<vol_dir>/border_detect_gate/pNNNN.json`），
输出每列一行、册级指标与旗；`flip_vol` 对新旧两份包逐页逐列逐格比对（纵向 IoU）。

阈值全按册比率，不写像素；依据与样本数见报告 4.3（103 册：汉书 53／后汉书 32／三国志 18），样本少的标「暂定」。
"""
from __future__ import annotations

import json
import re
import statistics
from pathlib import Path

P_FLOOR = 70.0          # row_segment 页周期搜索下界；P 恰好贴它＝周期塌陷（汉书 8 页、后汉书 19 页、三国志 14 页）
TALL = 1.35             # 格高 >1.35P 为高格
SHORT = 0.70            # 格高 <0.70P 为矮格
TAIL_TALL = 1.5         # 列尾格 >1.5P
END_IN = 0.15   # 暂定：后汉书01 2 例真事故＋脉经 1716 列里 17 列（1%）
LOW_RATIO = 0.92        # P < 册中位×0.92 为低周期页
BODY_MIN = 5            # ZERO_CELL_COLS：同页别处至少 5 个字才算「有正文」
MIN_N = 20              # 样本数小于它的册置 UNCERTAIN
# 并格（两字切进一格）：字格高 ÷ 同列字格高中位。只看 kind=char；列内字格 <13 的列不看（短列／大字列误报：≤12 格查准 0.15）。
MERGE_R_WEAK = 1.38     # 暂定：脉经 6 册金标孤立并格 51 个，r≥1.38 召回 0.55–0.69／查准 0.46–0.59
MERGE_R_STRONG = 1.8    # 暂定：SGW／三国志／后汉书／汉书 349 个高格逐格标签，r≥1.8 查准 0.83–0.90
MERGE_MIN_CELLS = 13

# (WARN, BLOCK)；None＝不设。依据：报告 §4.3／§5g（103 册的册间 p90／p95）；「暂定」＝没有用事故回放过
THRESHOLDS = {
    # 看图核（12-22，汉书 8 页）：P=70 页多是空白页／只有一列题名的稀疏页（周期无从估）；真问题只有表页 11:175。
    # 所以 P_FLOOR、DP 无解整页≥3 列只给 WARN，不单独 BLOCK；要 BLOCK 须与图像侧 col_uncovered_ink（有墨 0 格列）联用
    "PAGE_P_FLOOR":      (1, None),         # 页数
    "PAGE_P_LOW_RATE":   (0.03, 0.08),      # 暂定：依据册间 p90=2.84%、p95=4.55%、max=17.2%
    # 整页 0 格（所有列 n_cells＝0）且闸页型 body、没声明为 roster／cover／blank：汉书 14:141、三国志 11:87／13:58／18:30 型。
    # 三国志 32 页看图：校官职名页 17、书衣封面 3、空白栏 5 都是对的；真丢整页正文 3、卷题叶 4 → 查准 7/32，所以只 WARN，需 page_kinds 声明去掉职名页
    "ZERO_CELL_PAGES":   (1, None),
    "DP_NOSOL_COLS":      (1, None),         # 列数；BLOCK 看整页≥3 列（DP_NOSOL_PAGES3）
    "DP_NOSOL_PAGES3":    (1, None),         # 汉书 33:128 的 3–6 列是印章区、18:86 的 1／4 列是空列：DP 无解对「无墨列」是对的
    "NOCOLS_UNDECLARED": (1, 3),
    "ZERO_CELL_COLS": (1, None),        # 暂定：只数 n_cells＝0 的列；整页≥3 列另计
    "TALL_COL_RATE":     (0.04, 0.07),
    "SHORT_COL_RATE":    (0.022, 0.026),    # 暂定（册间 p90=2.33%、p95=3.28%，现线偏紧，要回放）
    "TAIL_TALL_RATE":    (0.0125, 0.023),
    # 并格：STRONG 每个都值得看图（查准 0.8+），WARN＝有一个就提醒；CELLS 只报数不设线（查准随书页型差异大：脉经 0.5、后汉书律曆志大字页 0.2）
    "MERGE_SUSPECT_STRONG": (1, None),
    "MERGE_SUSPECT_CELLS": (None, None),
    # 格线表（layout cuts，目前只全唐文用）配了却没套上：列旗 layout_cuts_stale。没套上就退回 DP，格数可能少一格（全唐文 001 p51:5 丢列首「聖」）。
    # 只 WARN；APPLIED 是分母（0＝这册不用格线表，不是故障）。「格数是否变少」要对比新旧包：见 flip 的 LAYOUT_STALE
    "LAYOUT_CUTS_STALE_COLS": (1, None),
    "LAYOUT_CUTS_STALE_PAGES": (1, None),
    "LAYOUT_CUTS_APPLIED_COLS": (None, None),
}
LAYOUT_STALE_FLAG = "layout_cuts_stale"
LAYOUT_APPLIED_FLAG = "layout_cuts："


def _pno(f: Path) -> int | None:
    m = re.match(r"p(\d+)", f.stem)
    return int(m.group(1)) if m else None


def load_pages(vol_dir: Path, step: str = "row_segment") -> dict[int, dict]:
    out: dict[int, dict] = {}
    d = Path(vol_dir) / step
    if not d.is_dir():
        return out
    for f in sorted(d.glob("p*.json")):
        n = _pno(f)
        if n is None:
            continue
        try:
            out[n] = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return out


def _cols(j: dict) -> list[dict]:
    c = j.get("cells") or {}
    return (c.get("columns") if isinstance(c, dict) else None) or j.get("columns") or []


def _page_period(j: dict):
    c = j.get("cells")
    return c.get("period") if isinstance(c, dict) else None


def page_type(j: dict | None):
    if not j:
        return None
    m = j.get("border_detect_gate_manifest") or j
    return m.get("page_type") if isinstance(m, dict) else None


def _cells_of(j: dict, col) -> list:
    for c in _cols(j):
        if c.get("col") == col:
            return c.get("cells") or []
    return []


def _has_flag(c: dict, key: str) -> bool:
    return any(isinstance(f, str) and f.startswith(key) for f in (c.get("flags") or []))


def layout_cuts_cols(pages: dict[int, dict]) -> dict:
    """格线表套用情况：applied＝套上的列，stale＝配了表却没套上的列（旗 layout_cuts_stale），逐列记 (页, 列, 字格数)。"""
    out = {"applied": [], "stale": []}
    for p, j in sorted(pages.items()):
        for c in _cols(j):
            n = sum(1 for x in (c.get("cells") or []) if x.get("kind") != "blank")
            if _has_flag(c, LAYOUT_STALE_FLAG):
                out["stale"].append((p, c.get("col"), n))
            elif _has_flag(c, LAYOUT_APPLIED_FLAG):
                out["applied"].append((p, c.get("col"), n))
    return out


def merge_suspects(pages: dict[int, dict], t_weak: float = MERGE_R_WEAK, t_strong: float = MERGE_R_STRONG,
                   min_cells: int = MERGE_MIN_CELLS) -> list[dict]:
    """并格嫌疑格：字格高 ÷ 同列字格高中位 ≥ t_weak，列内字格 ≥ min_cells。只用包里的 y0/y1，不看图。
    整列都偏高（列周期错）的列会中位数同步抬高，不在这里抓（归周期／TALL_COL_RATE）。"""
    out = []
    for p, j in sorted(pages.items()):
        for c in _cols(j):
            ch = [x for x in (c.get("cells") or []) if x.get("kind") == "char" and x.get("sub") is None]
            if len(ch) < min_cells:
                continue
            hs = [x["y1"] - x["y0"] for x in ch]
            med = statistics.median(hs)
            if med <= 0:
                continue
            for x, h in zip(ch, hs):
                r = h / med
                if r >= t_weak:
                    out.append({"page": p, "col": c.get("col"), "slot": x.get("slot"), "r": round(r, 2),
                                "tier": "STRONG" if r >= t_strong else "WEAK", "n_cells": len(ch)})
    return out


def scan_vol(vol_dir: Path, declared_pages: set[int] | None = None) -> dict:
    """一册 → {"cols": [每列一行], "pages": {...}, "metrics": {...}, "flags": [...]}。
    declared_pages：册配置 page_kinds 声明过的 table／roster／cover／blank 页，不进 P 低与无列页统计。"""
    declared = set(declared_pages or ())
    pages = load_pages(vol_dir)
    gates = load_pages(vol_dir, "border_detect_gate")
    if not pages:      # 没取到 row_segment：「没数据」不是 0（12-22 CV1 的采集脚本把缺失写成 0 的教训）
        miss = {k: None for k in THRESHOLDS}
        miss.update({"N_PAGES": 0, "N_COLS": 0, "UGRID_REPAIR_RATE": None})
        return {"cols": [], "metrics": miss, "detail": {}, "median_period": None, "missing": ["row_segment"]}
    periods = {p: _page_period(j) for p, j in pages.items() if _page_period(j)}
    med = statistics.median(periods.values()) if periods else None
    rows, page_sum = [], {}
    for p, j in sorted(pages.items()):
        cols = _cols(j)
        P = _page_period(j)
        ptype = page_type(gates.get(p))
        n_by_col = {}
        for c in cols:
            cells = c.get("cells") or []
            nch = sum(1 for x in cells if x.get("kind") != "blank")
            n_by_col[c.get("col")] = nch
            P_ = P or c.get("period") or 0
            hs = [(x["y1"] - x["y0"]) / P_ for x in cells if x.get("kind") != "blank"] if P_ else []
            rows.append({
                "page": p, "col": c.get("col"), "page_period": P, "n_cells": len(cells), "n_char": nch,
                "err": c.get("error") or "",
                "n_tall": sum(1 for h in hs if h > TALL), "n_short": sum(1 for h in hs if h < SHORT),
                "tail_tall": bool(hs and hs[-1] > TAIL_TALL), "head_tall": bool(hs and hs[0] > TAIL_TALL),
                "uniform_grid": "uniform_grid" in json.dumps(c.get("flags") or [], ensure_ascii=False),
            })
        page_sum[p] = {"ncols": len(cols), "period": P, "ptype": ptype, "n_by_col": n_by_col}
    # 页级
    body_pages = [p for p in pages if p not in declared]
    floor_pages = [p for p in body_pages if periods.get(p) is not None and periods[p] <= P_FLOOR + 0.01]
    low_pages = [p for p in body_pages if med and periods.get(p) and periods[p] < LOW_RATIO * med]
    nocols = [p for p in pages if p not in declared and p != min(pages, default=0) and not _cols(pages[p])]
    # 列级
    dpf = [r for r in rows if r["n_cells"] == 0 and "弹性" in r["err"]]
    dpf_pages: dict[int, int] = {}
    for r in dpf:
        dpf_pages[r["page"]] = dpf_pages.get(r["page"], 0) + 1
    dpf3 = [p for p, n in dpf_pages.items() if n >= 3]
    zero_cols = []        # n_cells＝0 的列（任何原因），而同页别处有字（两侧都算，含页边列）；整页 0 格归 ZERO_CELL_PAGES
    for p, ps in page_sum.items():
        if p in declared:
            continue
        ncol = ps["n_by_col"]
        for k in ncol:
            if not isinstance(k, int) or ncol[k] != 0:
                continue
            c0 = next((r for r in rows if r["page"] == p and r["col"] == k), None)
            if c0 and c0["n_cells"] == 0 and any(v >= BODY_MIN for kk, v in ncol.items() if kk != k):
                zero_cols.append((p, k, "dp" if "弹性" in c0["err"] else ("gate" if "交接闸" in c0["err"] else "other")))
    zero_pages = [p for p, ps in page_sum.items()
                  if p not in declared and ps["ncols"] and all(v == 0 for v in
                  [len(_cells_of(pages[p], k)) for k in ps["n_by_col"]]) and ps["ptype"] in (None, "body", "standard")]
    missing = [] if gates else ["border_detect_gate"]     # 没有闸文件就不知道页型：ZERO_CELL_PAGES 记缺失
    ncols = len(rows)
    msus = merge_suspects(pages)
    lay = layout_cuts_cols(pages)
    m = {
        "N_PAGES": len(pages), "N_COLS": ncols,
        "PAGE_P_FLOOR": len(floor_pages),
        "PAGE_P_LOW_RATE": (len(low_pages) / len(periods)) if periods else None,
        "ZERO_CELL_PAGES": len(zero_pages) if gates else None,
        "DP_NOSOL_COLS": len(dpf), "DP_NOSOL_PAGES3": len(dpf3),
        "NOCOLS_UNDECLARED": len(nocols),
        "ZERO_CELL_COLS": len(zero_cols),
        "TALL_COL_RATE": (sum(1 for r in rows if r["n_tall"]) / ncols) if ncols else None,
        "SHORT_COL_RATE": (sum(1 for r in rows if r["n_short"]) / ncols) if ncols else None,
        "TAIL_TALL_RATE": (sum(1 for r in rows if r["tail_tall"]) / ncols) if ncols else None,
        "UGRID_REPAIR_RATE": (sum(1 for r in rows if r["uniform_grid"]) / ncols) if ncols else None,
        "MERGE_SUSPECT_STRONG": sum(1 for x in msus if x["tier"] == "STRONG"),
        "MERGE_SUSPECT_CELLS": len(msus),
        "LAYOUT_CUTS_STALE_COLS": len(lay["stale"]),
        "LAYOUT_CUTS_STALE_PAGES": len({p for p, _, _ in lay["stale"]}),
        "LAYOUT_CUTS_APPLIED_COLS": len(lay["applied"]),
    }
    detail = {"zero_cell_pages": zero_pages, "floor_pages": floor_pages, "low_pages": low_pages, "nocols_pages": nocols,
              "dpfail": [(r["page"], r["col"]) for r in dpf], "dpfail_pages3": dpf3,
              "zero_cell_cols": zero_cols, "merge_suspects": msus, "layout_stale": lay["stale"]}
    return {"cols": rows, "metrics": m, "detail": detail, "median_period": med, "missing": missing}


def evaluate(metrics: dict) -> dict[str, str]:
    """每个有阈值的指标 → OK／WARN／BLOCK／UNCERTAIN（列数不足 MIN_N）。计数类 ≥ 阈值，比率类 > 阈值。"""
    out = {}
    unc = (metrics.get("N_COLS") or 0) < MIN_N
    for k, (w, b) in THRESHOLDS.items():
        v = metrics.get(k)
        if v is None:
            out[k] = "MISSING"          # 缺产物／缺数据，不是 0，也不是 OK
            continue
        hit = (lambda t: v > t) if k.endswith("RATE") else (lambda t: v >= t)
        if unc:
            out[k] = "UNCERTAIN"
        elif b is not None and hit(b):
            out[k] = "BLOCK"
        elif w is not None and hit(w):
            out[k] = "WARN"
        else:
            out[k] = "OK"
    return out


def metric_lines(book_id: str, vol: str, scan: dict, ts: str, src: str = "cut-health", window: str = "vol") -> list[dict]:
    """GM3 §5.2 推送格式：tag＝BOOK.<book_id>.<册>.CUT.<指标>；n<20 → UNCERTAIN；
    算不出的指标（缺 row_segment／缺 border_detect_gate）value＝null、quality＝MISSING，**不写 0**。"""
    ev = evaluate(scan["metrics"])
    n = scan["metrics"]["N_COLS"]
    out = []
    for k, v in scan["metrics"].items():
        if k.startswith("N_"):
            continue
        unit = "ratio" if k.endswith("RATE") else "count"
        if v is None:
            out.append({"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.{k}", "value": None, "n": n, "window": window, "unit": unit,
                        "quality": "MISSING", "src": src, "detail": {"missing": scan.get("missing") or ["数据不足"]}})
            continue
        out.append({"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.{k}", "value": round(v, 5) if isinstance(v, float) else v,
                    "n": n, "window": window, "unit": unit, "quality": "UNCERTAIN" if n < MIN_N else "GOOD",
                    "src": src, "detail": _detail(k, ev, scan)})
    return out


def _detail(k: str, ev: dict, scan: dict) -> dict:
    d = {"status": ev.get(k)}
    if k.startswith("MERGE_SUSPECT"):    # 给 SCADA 工单直接带位置：<页>:<列>:<格>（最多 20 个，按 r 大到小）
        ms = (scan.get("detail") or {}).get("merge_suspects") or []
        if k.endswith("STRONG"):
            ms = [x for x in ms if x["tier"] == "STRONG"]
        d["cells"] = [f"{x['page']}:{x['col']}:{x['slot']}@{x['r']}" for x in sorted(ms, key=lambda x: -x["r"])[:20]]
    if k == "LAYOUT_CUTS_STALE_COLS":
        d["cols"] = [f"{p}:{c}@{n}" for p, c, n in ((scan.get("detail") or {}).get("layout_stale") or [])[:20]]
    return d


def missing_line(book_id: str, vol: str, ts: str, why: str, src: str = "cut-health", window: str = "vol") -> dict:
    """取包失败时发这一条（册级），让 SCADA 看见「这册没算」而不是没有数据点。"""
    return {"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.PACK_MISSING", "value": 1, "n": 0, "window": window, "unit": "count",
            "quality": "MISSING", "src": src, "detail": {"why": why[:120]}}


# ---------------------------------------------------------------- cut-flip
def _py(x: dict) -> tuple[float, float]:
    """格的纵向范围：优先页坐标（quad_page 的 y），没有才用列图 y。
    列图原点会因上游改动（如 column_warp.head_extend 顶端上提 18px）整列平移，按列图 y 比会把整列误报成翻转（全唐文001 p117 c1/c2）。"""
    q = x.get("quad_page")
    if q:
        ys = [pt[1] for pt in q]
        return min(ys), max(ys)
    return x["y0"], x["y1"]


def _yiou(a: dict, b: dict) -> float:
    (a0, a1), (b0, b1) = _py(a), _py(b)
    i = min(a1, b1) - max(a0, b0)
    u = max(a1, b1) - min(a0, b0)
    return max(i, 0) / u if u > 0 else 1.0


def flip_vol(old_dir: Path, new_dir: Path, iou: float = 0.85, pages: set[int] | None = None) -> dict:
    """新旧两份包逐页逐列逐格比对。格按 (slot, sub) 对齐，x 同列窗，只算 y 方向 IoU。
    翻转旗：IOU（格 IoU<iou）、NCELL（字格数变）、NEW_NOCOLS（页由有列变无列）、NEW_ERR（列新报错/变 0 格）、NEW_TALL。
    iou 缺省 0.85（暂定）：只管排序／B、C 档分界；抓 1:53:10 的是 A 档逐格 NEW_TALL／NEW_SHORT（IoU 线两种取值都抓得到）。"""
    O, N = load_pages(old_dir), load_pages(new_dir)
    rows, S = [], dict(pages=0, cols=0, cells=0, flip_cells=0, flip_cols=0, new_nocols_pages=0,
                       new_err_cols=0, new_tall_cols=0, new_short_cols=0, count_changed_cols=0, char_lost=0, char_gain=0,
                       tier_a_cols=0, tier_b_cols=0, tier_c_cols=0, end_in_cols=0,
                       layout_stale_cols=0, layout_stale_short_cols=0)
    for p in sorted(set(O) & set(N)):
        if pages and p not in pages:
            continue
        S["pages"] += 1
        oc = {c.get("col"): c for c in _cols(O[p])}
        nc = {c.get("col"): c for c in _cols(N[p])}
        if oc and not nc:
            S["new_nocols_pages"] += 1
            rows.append({"page": p, "col": 0, "tags": ["NEW_NOCOLS"], "n_old": len(oc), "n_new": 0, "worst_iou": 0.0})
        for k in sorted(set(oc) & set(nc), key=lambda x: (x is None, x)):
            S["cols"] += 1
            a, b = oc[k], nc[k]
            P = b.get("period") or a.get("period") or 1
            ma = {(x["slot"], x.get("sub")): x for x in a.get("cells", [])}
            mb = {(x["slot"], x.get("sub")): x for x in b.get("cells", [])}
            ca = sum(1 for x in a.get("cells", []) if x.get("kind") != "blank")
            cb = sum(1 for x in b.get("cells", []) if x.get("kind") != "blank")
            fl, worst = [], 1.0
            for key in set(ma) & set(mb):
                S["cells"] += 1
                if ma[key].get("kind") == "blank" and mb[key].get("kind") == "blank":
                    continue
                v = _yiou(ma[key], mb[key])
                worst = min(worst, v)
                if v < iou:
                    fl.append((key, round(v, 2)))
            S["flip_cells"] += len(fl)
            tags = []
            if fl:
                tags.append(f"IOU<{iou}x{len(fl)}")
            if ca != cb:
                tags.append(f"NCELL {ca}->{cb}")
                S["count_changed_cols"] += 1
                S["char_lost"] += max(ca - cb, 0)
                S["char_gain"] += max(cb - ca, 0)
            if (a.get("cells") and not b.get("cells")) or (not a.get("error") and b.get("error")):
                tags.append("NEW_ERR")
                S["new_err_cols"] += 1
            # 逐格：某格由「不高」变成 >1.35P、或由「不矮」变成 <0.70P（脉经 1:53:10：格 2 变 1.64P、格 3 变 0.43P）
            nt = ns = 0
            for key in set(ma) & set(mb):
                if ma[key].get("kind") == "blank" or mb[key].get("kind") == "blank":
                    continue
                ha, hb = (ma[key]["y1"] - ma[key]["y0"]) / P, (mb[key]["y1"] - mb[key]["y0"]) / P
                nt += 1 if (hb > TALL and ha <= TALL) else 0
                ns += 1 if (hb < SHORT and ha >= SHORT) else 0
            # 列首／列尾格的端点内缩 >0.15P：列首「一」被削（后汉书 01 p168 c7：首格 y0 0→40＝0.33P，p182 c6：0→20＝0.17P）
            ba = [x for x in a.get("cells", []) if x.get("kind") != "blank"]
            bb = [x for x in b.get("cells", []) if x.get("kind") != "blank"]
            if ba and bb:
                if _py(bb[0])[0] - _py(ba[0])[0] > END_IN * P:
                    tags.append("HEAD_IN")
                    S["end_in_cols"] += 1
                if _py(ba[-1])[1] - _py(bb[-1])[1] > END_IN * P:
                    tags.append("TAIL_IN")
                    S["end_in_cols"] += 1
            # 格线表：旧包套上、新包没套上（旗 layout_cuts_stale）；格数少了另记 SHORT（全唐文 001 p51:5：23→22，丢「聖」）
            if _has_flag(b, LAYOUT_STALE_FLAG) and not _has_flag(a, LAYOUT_STALE_FLAG):
                tags.append(f"LAYOUT_STALE {ca}->{cb}")
                S["layout_stale_cols"] += 1
                if cb < ca:
                    S["layout_stale_short_cols"] += 1
            if nt:
                tags.append(f"NEW_TALL×{nt}")
                S["new_tall_cols"] += 1
            if ns:
                tags.append(f"NEW_SHORT×{ns}")
                S["new_short_cols"] += 1
            if tags:
                S["flip_cols"] += 1
                # A 档＝字格数变／新高格／新矮格／新报错：必须逐列看图；B＝最差 IoU<0.75；C＝其余（只抽查）。
                # 脉经 bc75523→6d788f3 看图：A 档 33 列 变好 21／变坏 6／两可 6，A 档是「必看」不是「坏」。
                tier = "A" if (ca != cb or nt or ns or "NEW_ERR" in tags or any(t.startswith("LAYOUT_STALE") for t in tags) or "HEAD_IN" in tags or "TAIL_IN" in tags) else ("B" if worst < 0.75 else "C")
                S["tier_" + tier.lower() + "_cols"] += 1
                rows.append({"page": p, "col": k, "tags": tags, "n_old": ca, "n_new": cb,
                             "worst_iou": round(worst, 2), "flips": fl[:3], "tier": tier})
    return {"rows": rows, "summary": S}


def flip_metric_lines(book_id: str, vol: str, summary: dict, ts: str, old_tag: str, new_tag: str, src: str = "cut-health") -> list[dict]:
    """cut.flip 的 TVQ 行：window＝flip:<旧>..<新>；n＝比对的列数。FLIP_A_COLS 是「必须逐列看图」的数，不是「坏」的数。"""
    n = summary["cols"]
    q = "UNCERTAIN" if n < MIN_N else "GOOD"
    win = f"flip:{old_tag}..{new_tag}"
    m = {"FLIP_A_COLS": ("tier_a_cols", "cols"), "FLIP_B_COLS": ("tier_b_cols", "cols"), "FLIP_C_COLS": ("tier_c_cols", "cols"),
         "FLIP_NEW_NOCOLS_PAGES": ("new_nocols_pages", "pages"), "FLIP_NEW_ERR_COLS": ("new_err_cols", "cols"),
         "FLIP_CHAR_LOST": ("char_lost", "cells"),
         "FLIP_LAYOUT_STALE_COLS": ("layout_stale_cols", "cols"), "FLIP_LAYOUT_STALE_SHORT_COLS": ("layout_stale_short_cols", "cols")}
    return [{"ts": ts, "tag": f"BOOK.{book_id}.{vol}.CUT.{k}", "value": summary[f], "n": n, "window": win, "unit": u,
             "quality": q, "src": src, "detail": {"pages": summary["pages"]}} for k, (f, u) in m.items()]
