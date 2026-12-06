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

import json
import os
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


def judge(ev: dict | None) -> list[str]:
    """证据 → 未过的项（空＝过）。缺哪项就报缺哪项（缺＝未证明，不放行）。"""
    if not ev:
        return ["没有切分硬闸证据（要按最终产物量 col_exact／pinned_exact、跑 seg check 后用 guji pipeline seg hardgate <册> --record … 记下）"]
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


def check(ws, book: str) -> tuple[bool, list[str]]:
    """→ (过没过, 说明行)；第一行写「读了什么」。"""
    p = evidence_path(ws, book)
    ev = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    head = f"读了：{p}" + (f"（包 {ev.get('pack')}，记于 {ev.get('at')}）" if ev else "（不存在）")
    bad = judge(ev)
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
