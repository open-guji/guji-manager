"""出待审页／字审页之前的切分硬闸（GM2 12-06，Book 派单 GM2 第 7 条；真源口径：guji-agent 经验收件箱
《出待审页前的切分硬闸》，指标口径 CV0 12-05）。

脉经册2 教训：线上报「切分收尾」，只凭缩略图判无真错就出了字审页，人点 28 格 19 格是切分坏的。以后出字审页要有按**最终产物**的证据：

1. 未钉列 ``col_exact`` ≥ 0.95（cut-2d 评测，钉列不进分母）；
2. 钉列 ``pinned_exact`` = 100%（钉错重钉重切再量、金标错改金标，不许稀释）；
3. ``guji pipeline seg check`` 全量跑完，需看图的列（``seg_check.LOOK``）全有处置——不在放行清单（``--allow``，同 seg premain）里的算未处置；
4. 放大复核用 ≥1 倍原图逐格并写明倍率（缩略图、0.42 倍整列图只能定位，不算复核）。

做法：证据由 ``guji pipeline seg hardgate <册> --record …`` 记进工作区 ``seg-hardgate/<册>.json``（数字由评测方给、不自己估），
``guji pipeline seg hardgate <册>`` 复核；``guji-manager review-pages build char_card|char_grid`` 出页前自动查，不过拒出并说明哪项；
确要越过用 ``--skip-seg-gate "理由"``（记进 ``seg-hardgate/skipped.log``）。没有工作区（不设 GUJI_WORKSPACE）时不查、只提示。
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import time
from pathlib import Path

COL_EXACT_MIN = 0.95
PINNED_EXACT_MIN = 1.0
ZOOM_MIN = 1.0
#: 出这些页型前要过硬闸（字审页／待审页：人点的是书里的格）；切分抽查页（col_check／cut_check／seg_cut）本身就是查切分的，不挡
GATED_TYPES = frozenset({"char_card", "char_grid"})


def gate_dir(ws) -> Path:
    return Path(ws) / "seg-hardgate"


def evidence_path(ws, book: str) -> Path:
    return gate_dir(ws) / f"{book}.json"


def open_cols(seg_check_dir, allow=None) -> list[str]:
    """seg check 输出目录（或 列清单.tsv）里需看图（``LOOK``）而不在放行清单里的列，``册:页:列 处置``。"""
    from . import seg_check
    from .seg_gate import read_check
    allow = allow or set()
    out = []
    for (b, p, c), r in sorted(read_check(Path(seg_check_dir)).items()):
        if r.get("处置") in seg_check.LOOK and not any(a[0] in (b, f"vol{b}") and a[1] in ("*", str(p)) and a[2] in ("*", str(c)) for a in allow):
            out.append(f"{b}:{p}:{c} {r['处置']}")
    return out


def judge_detectors(ev: dict, ws=None, book: str | None = None) -> list[str]:
    """检测函数口径的证据（method="detectors"，用户 12-18「切分验收不要随机抽，用检测函数筛可疑列」，WYG P0-E 12-21 起）。

    不要求 cut-2d 金标 col_exact（三书没有逐册金标）；要求：
    1. 写了最终产物包 pack；
    2. cut-gate 全册扫描（cv `cellq_scan.py`，`--min` ≤0.5）已跑：`cq.scanned_cells>0`，扫描结果文件 `seg-hardgate/cq/<册>.tsv` 真在工作区里
       （出页时按它排除 cut-gate≥0.5 的 P-SEG／P-MISS 格，见 review_pages/cq_exclude）；
    3. 其余检测函数（列首尾截字、T3 夹注交界、wide_col、seam、all_cut 并格、premain…）每个写明 scanned／hits／handled，`open_hits`（命中而未处置的列）=0；
    4. look_note：对命中的看图结论一句话（不是随机抽样）。"""
    bad = []
    if not ev.get("pack"):
        bad.append("没写最终产物包（pack 标签）")
    cq = ev.get("cq") or {}
    if not cq.get("scanned_cells"):
        bad.append("缺 cut-gate 全册扫描（cq.scanned_cells；cv scripts/cellq_scan.py --min 0.3，结果放 seg-hardgate/cq/<册>.tsv）")
    elif cq.get("min", 1.0) > 0.5:
        bad.append(f"cut-gate 扫描下限 {cq.get('min')} > 0.5，漏掉 0.5–{cq.get('min')} 段")
    if ws and book is not None:
        from .review_pages import cq_exclude
        if not cq_exclude._vol_files(ws, book):
            bad.append(f"工作区里没有 cut-gate 扫描文件 seg-hardgate/cq/{book}.tsv（出页排除靠它）")
    dets = ev.get("detectors") or []
    if not dets:
        bad.append("没写检测函数清单（detectors：name／scanned／hits／handled）")
    for d in dets:
        if not d.get("scanned"):
            bad.append(f"检测函数 {d.get('name')} 没扫（scanned 为空）——分清「零命中」和「没扫」")
    if ev.get("open_hits") is None:
        bad.append("缺 open_hits（命中而未处置的列数）")
    elif ev["open_hits"]:
        bad.append(f"检测函数还有 {ev['open_hits']} 处命中未处置")
    if not str(ev.get("look_note", "")).strip():
        bad.append("缺看图结论 look_note（命中列看过什么、怎么处置）")
    return bad


def judge(ev: dict | None, ws=None, book: str | None = None) -> list[str]:
    """证据 → 未过的项（空＝过）。缺哪项就报缺哪项（缺＝未证明，不放行）。"""
    if not ev:
        return ["没有切分硬闸证据（要按最终产物量 col_exact／pinned_exact、跑 seg check 后用 guji pipeline seg hardgate <册> --record … 记下；"
                "或检测函数口径 --record-detectors）"]
    if ev.get("method") == "detectors":
        return judge_detectors(ev, ws, book)
    bad = []
    ce, pe = ev.get("col_exact"), ev.get("pinned_exact")
    if ce is None:
        bad.append("缺未钉列 col_exact（cut-2d 评测）")
    elif ce < COL_EXACT_MIN:
        bad.append(f"未钉列 col_exact {ce:.4f} < {COL_EXACT_MIN}")
    if pe is None:
        bad.append("缺钉列 pinned_exact")
    elif pe < PINNED_EXACT_MIN:
        bad.append(f"钉列 pinned_exact {pe:.4f} < 100%（钉错重钉重切再量、金标错改金标，不许稀释）")
    if ev.get("seg_open") is None:
        bad.append("没跑 seg check（缺 seg_open）")
    elif ev["seg_open"]:
        bad.append(f"seg check 有 {ev['seg_open']} 列需看图而没处置" + (f"（如 {'、'.join(ev.get('seg_open_cols', [])[:3])}）" if ev.get("seg_open_cols") else ""))
    z = ev.get("zoom")
    if z is None or not str(ev.get("zoom_note", "")).strip():
        bad.append("缺放大复核记录（倍率 zoom 与逐格证据 zoom_note；缩略图、0.42 倍整列图不算复核）")
    elif z < ZOOM_MIN:
        bad.append(f"放大复核只用了 {z} 倍（要 ≥{ZOOM_MIN} 倍原图逐格，低倍只能定位）")
    if not ev.get("pack"):
        bad.append("没写最终产物包（pack 标签）")
    return bad


def record(ws, book: str, *, pack: str, col_exact, pinned_exact, seg_check_dir=None, allow=None,
           seg_open=None, zoom=None, zoom_note: str = "", by: str = "") -> dict:
    ev = {"book": book, "pack": pack, "col_exact": col_exact, "pinned_exact": pinned_exact,
          "zoom": zoom, "zoom_note": zoom_note, "by": by, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    if seg_check_dir:
        cols = open_cols(seg_check_dir, allow)
        ev.update(seg_open=len(cols), seg_open_cols=cols[:50], seg_check=str(seg_check_dir))
    elif seg_open is not None:
        ev["seg_open"] = int(seg_open)
    p = evidence_path(ws, book)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(ev, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return ev


def record_detectors(ws, book: str, *, pack: str, cq_scanned_cells: int, cq_min: float = 0.3, cq_hits: int | None = None,
                     detectors: list[dict] | None = None, open_hits: int = 0, look_note: str = "", by: str = "") -> dict:
    """记检测函数口径证据（见 judge_detectors）。`detectors` 每项 {name, scanned, hits, handled}。"""
    ev = {"book": book, "method": "detectors", "pack": pack,
          "cq": {"scanned_cells": int(cq_scanned_cells), "min": cq_min, **({"hits_ge_0_5": cq_hits} if cq_hits is not None else {})},
          "detectors": detectors or [], "open_hits": int(open_hits), "look_note": look_note, "by": by,
          "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    p = evidence_path(ws, book)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(ev, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return ev


#: --from-audit 必须整册扫过的扫描器（框外墨／截字／整页错半列／cut-gate 字框质量分）
AUDIT_REQUIRED = ("tail_overrun", "unboxed", "straddle", "cellq")


def record_from_audit(ws, book: str, audit_dir, *, pack: str, allow=None, look_note: str = "", by: str = "") -> dict:
    """从 ``guji pipeline seg audit`` 的输出目录记检测函数口径证据，数字不用手抄。

    只认整册扫描（带 ``--pages`` 的不认）；``AUDIT_REQUIRED`` 里缺一个、或有页缺原图／缺 cell_shrink，记成「没扫」（不过）。
    P0 命中要么看图后列进放行清单（``allow``，同 seg premain），要么修掉重扫；放行过命中时必须写 ``look_note``。"""
    d = Path(audit_dir)
    sp, hp, cqf = d / "summary.json", d / "hits.tsv", d / f"cellq-{book}.tsv"
    if not sp.is_file() or not hp.is_file():
        raise SystemExit(f"❌ --from-audit {d}：缺 summary.json／hits.tsv（要 guji pipeline seg audit 的输出目录）")
    sm = json.loads(sp.read_text(encoding="utf-8"))
    cov = (sm.get("coverage") or {}).get(book)
    if cov is None:
        raise SystemExit(f"❌ --from-audit {d}：里面没有册 {book}（有：{'、'.join(sm.get('vols') or [])}）")
    if "pages_filter" not in sm:
        raise SystemExit(f"❌ --from-audit {d}：旧版 seg audit 的输出看不出扫了几页，请重跑")
    if sm["pages_filter"]:
        raise SystemExit(f"❌ --from-audit {d}：这次只扫了第 {sm['pages_filter']} 页，证据要整册")
    allow = allow or set()
    with hp.open(encoding="utf-8", newline="") as f:
        p0 = [r for r in csv.DictReader(f, delimiter="\t") if r["册"] == book and r["分档"] == "P0"]

    def allowed(r) -> bool:
        return any(a[0] in (book, f"vol{book}") and a[1] in ("*", r["页"]) and a[2] in ("*", r["列"]) for a in allow)

    dets = []
    for name in sorted(set(AUDIT_REQUIRED) | set(cov)):
        c = cov.get(name) or {}
        why = c.get("why", "")
        full = c.get("status") == "ran" and c.get("pages", 0) > 0 and "缺原图" not in why and "缺 cell_shrink" not in why
        if name not in AUDIT_REQUIRED and not full:
            continue                                     # 选扫的扫描器没扫成不算缺
        mine = [r for r in p0 if r["扫描器"] == name]
        dets.append({"name": name, "scanned": c.get("pages", 0) if full else 0, "hits": len(mine), "handled": sum(map(allowed, mine))})
    left = sorted({(int(r["页"]), int(r["列"])) for r in p0 if not allowed(r)})
    note = look_note.strip()
    if not note and not p0:
        note = "扫描器 P0 零命中"
    cq_ran = (cov.get("cellq") or {}).get("status") == "ran" and cqf.is_file()
    if cq_ran:
        dst = gate_dir(ws) / "cq" / f"{book}.tsv"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cqf, dst)
    ev = record_detectors(ws, book, pack=pack, cq_scanned_cells=(sm.get("totals") or {}).get(book, 0) if cq_ran else 0, cq_min=0.5,
                          cq_hits=((sm.get("cq") or {}).get(book) or {}).get("ge05"), detectors=dets, open_hits=len(left),
                          look_note=note, by=by)
    ev["open_cols"] = [f"{book}:{p}:{c}" for p, c in left]
    evidence_path(ws, book).write_text(json.dumps(ev, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return ev


def check(ws, book: str) -> tuple[bool, list[str]]:
    """→ (过没过, 说明行)；第一行写「读了什么」。"""
    p = evidence_path(ws, book)
    ev = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    head = f"读了：{p}" + (f"（包 {ev.get('pack')}，记于 {ev.get('at')}）" if ev else "（不存在）")
    bad = judge(ev, ws, book)
    return (not bad), [head] + [f"  ✗ {x}" for x in bad]


def enforce(page_type: str, book: str, ws, skip_reason: str = "", say=print) -> None:
    """出页命令用：不过就 SystemExit。不挡的页型、没有工作区都直接返回（后者提示一句）。"""
    if page_type not in GATED_TYPES:
        return
    if not ws:
        say("ⓘ 没设工作区（-w／GUJI_WORKSPACE），未查切分硬闸；真出字审页前请在工作区里跑")
        return
    if skip_reason.strip():
        d = gate_dir(ws)
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "skipped.log", "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')}\t{book}\t{page_type}\t{skip_reason.strip()}\n")
        say(f"⚠ 越过切分硬闸（{skip_reason.strip()}），已记 seg-hardgate/skipped.log")
        return
    ok, lines = check(ws, book)
    if not ok:
        raise SystemExit("❌ 切分硬闸没过，不出" + f"{page_type} 页（册 {book}）：\n" + "\n".join(lines)
                         + "\n补证据：guji pipeline seg hardgate <册> --record …；确要越过：--skip-seg-gate \"理由\"")


def ws_from_env() -> str | None:
    return os.environ.get("GUJI_WORKSPACE") or None
