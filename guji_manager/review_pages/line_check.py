"""按行判页（line_check）：一行（通常是一整列）文字一条，整列原图上画好各格的框，旁边写这一行该是什么字；人判「整行对」或逐格改。

用途（CV4 12-22，CV0 验收意见）：给一整句固定文字（如全上古文每卷首署名行「烏程嚴可均校輯」）当对位参照前，
让人一眼核「这一行七个格读出来是不是这句话」，翻转的格（机器原读字 → 参照字）逐格留人裁；也适用于任何「一行几个格、整行核对」的验收。
输入（一行一条）：{id(行号，如 98y4ks162q:001:44:1), ws, vol, page, col, img(整列原图 PNG，调用者裁好)、phrase(这一行该读的整句)、
  page_rev(页表 rev)、src_sha256(原图 sha256)、note?, scale?(图显示倍数，缺省 1，≥1)、
  cells:[{key(格号), box:[x0,y0,x1,y1](img 像素), ref(参照字＝phrase 该位的字), old?(机器原读字；read 是别名), new?(现读字；old≠new＝改字格，页面标「原字→新字」；不给 new 就拿 ref 当新字),
          u?(字格身份)、u_why?(没有 u 时必填：为什么没有)、bbox_page:[x0,y0,x1,y1](页图坐标)}]}
改字格多的行排最前（行内格序不动）；old≠ref 但字没变的格（仍待审）标「读作 X，仍待审」。每格必须带 bbox_page、u 或 u_why；行必须带 ws、vol、page、page_rev、src_sha256，缺了拒出页（人裁要能回溯到原图）。
结果文档（每格一份，逐格记人裁）：{page_type:"line_check", cell(格号), line(行号), label: ok|wrong|unclear, ch(label=wrong 时人填的字), ref, old, new,
  via: line_ok(点「整行对」)|cell(逐格点), ws, vol, book_page(书页号；文档里的 page 是存档层占用的翻页序号), col, u, u_why, bbox_page, page_rev, src_sha256, phrase, level:"human", how:"click", t}。
人没点的格没有文档＝未确认（本页不提供「其余都对」，每行都要人明确点过）。
"""
from __future__ import annotations

import struct
from pathlib import Path

LABELS = ("ok", "wrong", "unclear")
LABEL_NAMES = {"ok": "对", "wrong": "不对", "unclear": "看不清"}
ROW_REQUIRED = ("ws", "vol", "page", "page_rev", "src_sha256", "phrase")


def png_size(path) -> tuple[int, int]:
    b = Path(path).read_bytes()[:24]
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", b[16:24])
    raise SystemExit(f"{path} 不是 PNG（line_check 的整列图请出 PNG）")


def normalize(items: list[dict], root=None) -> list[dict]:
    """补图尺寸；查必填字段（缺了一次列全再拒）；改字格所在的行排最前，其余保持输入顺序。"""
    out, bad = [], []
    for r in items:
        rid = r.get("id")
        miss = [k for k in ROW_REQUIRED if r.get(k) in (None, "")]
        if miss:
            bad.append(f"{rid}：行缺 {'、'.join(miss)}")
        p = Path(r["img"])
        if root and not p.exists():
            p = Path(root) / p.name
        if not p.exists():
            raise SystemExit(f"{rid}：整列图找不到 {r['img']}")
        w, h = png_size(p)
        cells = []
        for c in r.get("cells", []):
            old = c.get("old", c.get("read"))
            if not c.get("bbox_page"):
                bad.append(f"{c.get('key')}：格缺 bbox_page")
            if not c.get("u") and not c.get("u_why"):
                bad.append(f"{c.get('key')}：格没有 u 也没写 u_why（没有 u 要写原因）")
            if not c.get("ref"):
                bad.append(f"{c.get('key')}：格缺 ref（参照字）")
            new = c.get("new")
            changed = (old or "") != new if new is not None else bool(old) and old != c.get("ref")     # 改字格：页面上显示的字变了（原字→新字）
            cells.append({"key": c["key"], "box": [float(v) for v in c["box"]], "ref": c.get("ref"), "old": old, "new": new,
                          "changed": changed, "differs": bool(old) and old != c.get("ref") and not changed,   # 读字≠参照字但字没变（仍待审）
                          "u": c.get("u") or None, "u_why": c.get("u_why") or None,
                          "bbox_page": [float(v) for v in (c.get("bbox_page") or [])]})
        out.append({"id": rid, "ws": r.get("ws"), "vol": r.get("vol"), "page": r.get("page"), "col": r.get("col"),
                    "img": str(p), "iw": w, "ih": h, "phrase": r.get("phrase"), "page_rev": r.get("page_rev"),
                    "src_sha256": r.get("src_sha256"), "note": r.get("note"), "scale": max(1.0, float(r.get("scale") or 1)),
                    "cells": cells, "n_changed": sum(c["changed"] for c in cells)})
    if bad:
        raise SystemExit("line_check 输入不全，拒出页：\n  " + "\n  ".join(bad[:30]) + (f"\n  …共 {len(bad)} 条" if len(bad) > 30 else ""))
    out.sort(key=lambda r: -r["n_changed"])       # 稳定排序：改字格多的行在前，同数保持输入顺序
    return out


def labels_from_docs(docs: list[dict]) -> dict[str, dict]:
    """→ {格号: 最新的已确认文档}。label=wrong 必须带填字 ch，没填字的不算确认。"""
    out: dict[str, dict] = {}
    from .results import expand
    for d in expand(docs):
        if d.get("page_type") != "line_check" or d.get("how") != "click" or d.get("label") not in LABELS:
            continue
        if d["label"] == "wrong" and not d.get("ch"):
            continue
        cell = d.get("cell") or d.get("id")
        if cell not in out or (d.get("t") or 0) >= (out[cell].get("t") or 0):
            out[cell] = d
    return out


def label_rows(labels: dict) -> list[dict]:
    keep = ("line", "ref", "old", "new", "ch", "via", "ws", "vol", "book_page", "col", "u", "u_why", "bbox_page", "page_rev", "src_sha256", "phrase", "level", "t")
    return [{"cell": i, "label": d["label"], **{k: d.get(k) for k in keep}} for i, d in sorted(labels.items())]
