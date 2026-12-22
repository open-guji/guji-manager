# -*- coding: utf-8 -*-
"""交单预检：格位表 `layout_slots.jsonl` 与页钉位 `page_pins.jsonl` 是否还对得上（2026-12-22，CV2）。

起因：汉书 23 p5–7 的页钉位写了 `row_offset: 1`，中心库里的格位表却是 12-17 之前生成的、没带偏移，夹注行被表说成
大字，自动切把 a/b 并成宽格；三国志 66 页同样。钉位改了而表没重生成，此前没有任何地方会发现。

判法（不比时间戳，只比内容）：
* 表生成时（cv `scripts/shiji_dzg_layout.py`）在表旁写 `layout_slots.meta.json`：`pins_sha[册]`＝该册页钉位内容指纹。
  交单前按同一算法重算该册指纹，**不一致 → 报错（拦交单）**：钉位改了，表要重生成再推。
* 表旁没有这份记录（老表）→ **只警告**：并按 `row_offset≠0` 的页列出「表与按钉位重生成的行不一致」的页（要读 daizhige
  源；读不到就只提示没记录）。重生成并推新表后才会有记录、之后才硬拦。
只管册配置里写了 `row_segment.layout_prior` 且语料里有 `page_pins.jsonl` 的册；其余册不查。
指纹算法与 cv `scripts/shiji_dzg_layout.pins_sha` 一致（改一处要同改另一处）。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

META_NAME = "layout_slots.meta.json"


def pins_sha(vol: str, pins: Path) -> str:
    lines = sorted(json.dumps(json.loads(ln), ensure_ascii=False, sort_keys=True)
                   for ln in Path(pins).read_text(encoding="utf-8").splitlines()
                   if ln.strip() and json.loads(ln).get("book") == vol)
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16]


def _layout_prior(book: str) -> str:
    """册生效配置里的 `params.row_segment.layout_prior`（空＝没开）。"""
    from .._cv import book_config_layers as layers
    from .._cv import book_yaml_path
    val = ""
    for _name, ly in layers(book_yaml_path(book)):
        rs = ((ly or {}).get("params") or {}).get("row_segment") if isinstance(ly, dict) else None
        if isinstance(rs, dict) and "layout_prior" in rs:
            val = rs["layout_prior"] or ""
    return val if isinstance(val, str) else ""


def _stale_offset_pages(vol: str, table: Path, pins: Path) -> list[int] | None:
    """没有生成记录时的补查：`row_offset≠0` 的页，表里的行与按钉位重生成的不一样的页号；算不出给 None。"""
    try:
        from open_guji_cv.steps.row_segment_pagemap import shifted_pin_rows
        from open_guji_cv.utils.daizhige import load_records
    except Exception:                                    # noqa: BLE001 —— 老 cv／缺依赖
        return None
    dz = table.parent
    recs: dict = {}
    for f in sorted(dz.glob("[0-9][0-9][0-9][0-9].jsonl")):
        for r in load_records(f):
            recs[r["id"]] = r
    if not recs:
        return None
    want: dict = {}
    for ln in pins.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        p = json.loads(ln)
        k = p.get("row_offset", 0)
        if p.get("book") != vol or not isinstance(k, int) or isinstance(k, bool) or not k:
            continue
        rid, _leaf, side = p["head"].split()
        want[p["page"]] = {r["col"]: r for r in shifted_pin_rows(recs, rid, int(side[1:]), k, vol, p["page"], 8)}
    if not want:
        return []
    have: dict = {}
    for ln in table.read_text(encoding="utf-8").splitlines():
        if ln.strip():
            r = json.loads(ln)
            if r.get("vol") == vol and r.get("page") in want:
                have.setdefault(r["page"], {})[r["col"]] = r
    return sorted(pg for pg, w in want.items() if have.get(pg, {}) != w)


def check_book(book: str, ws: Path | None = None) -> tuple[list[str], list[str]]:
    """一册的 (问题, 警告)。不适用（没开 layout_prior、没钉位表、没格位表）→ 都空。"""
    try:
        lp = _layout_prior(book)
        if not lp:
            return [], []
        from .._cv import corpus_dir
        cdir = corpus_dir(ws)
        if cdir is None:
            return [], []
        cdir = Path(cdir)
        table = cdir / lp[len("corpus/"):] if lp.startswith("corpus/") else cdir / lp
        pins = cdir / "page_pins.jsonl"
        if not table.exists() or not pins.exists():
            return [], []
        have_vols = {json.loads(ln).get("book") for ln in pins.read_text(encoding="utf-8").splitlines() if ln.strip()}
        vol = next((c for c in (book, re.sub(r"^vol", "", book)) if c in have_vols), None)
        if vol is None:                                  # 钉位表里没有本册：不查
            return [], []
        meta_p = table.parent / META_NAME
        now = pins_sha(vol, pins)
        if meta_p.exists():
            then = (json.loads(meta_p.read_text(encoding="utf-8")).get("pins_sha") or {}).get(vol)
            if then is None:
                return [], [f"{book}：{META_NAME} 里没有本册（{vol}）的钉位指纹，格位表是否跟上钉位判不出，重生成表时一并写入"]
            if then != now:
                return [f"{book}：page_pins 与生成格位表时不一致（指纹 {then} → {now}）：钉位改了，先重跑 cv scripts/shiji_dzg_layout.py "
                        f"重生成 layout_slots.jsonl 并推表，再交单"], []
            return [], []
        stale = _stale_offset_pages(vol, table, pins)
        if stale:
            ps = "、".join(f"p{p}" for p in stale[:8]) + (f" 等共 {len(stale)} 页" if len(stale) > 8 else "")
            return [], [f"{book}：格位表没有生成记录（{META_NAME}），且 row_offset≠0 的页里表与按钉位重生成的行不一致：{ps}；"
                        f"重生成并推新表后才会有记录、之后才硬拦"]
        if stale is None:
            return [], [f"{book}：格位表没有生成记录（{META_NAME}），钉位是否跟上判不出（读不到 daizhige 源或旧 cv）"]
        return [], []
    except Exception as e:                               # noqa: BLE001 —— 预检自己出错不挡交单
        return [], [f"{book}：格位表与钉位的核对没做成（{type(e).__name__}: {e}）"]
