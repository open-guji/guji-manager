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

import functools
import hashlib
import json
import re
from pathlib import Path

META_NAME = "layout_slots.meta.json"


def _mt(path: Path) -> int:
    return Path(path).stat().st_mtime_ns


@functools.lru_cache(maxsize=8)
def _pins_by_vol(path: str, mtime: int) -> dict[str, list[dict]]:
    """page_pins.jsonl 只读一遍：{册: [钉位行…]}（按 (路径, mtime) 缓存，整批交单每册不再各读各的）。"""
    out: dict[str, list[dict]] = {}
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        if ln.strip():
            p = json.loads(ln)
            out.setdefault(p.get("book"), []).append(p)
    return out


def pins_sha(vol: str, pins: Path) -> str:
    rows = _pins_by_vol(str(pins), _mt(pins)).get(vol, [])
    lines = sorted(json.dumps(p, ensure_ascii=False, sort_keys=True) for p in rows)
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16]


def _layout_prior(book: str) -> str:
    """册生效配置里 row_segment 真会读的格位表路径（空＝不读）。

    `page_map` 不是 off（loose／strict／pins，文渊阁组 wenyuange@25 是 pins）时，cv 的
    `RowSegmentParams._fill_layout_fingerprint` 把 layout_prior 置空、不算指纹：表没人读，
    钉位的 row_offset 由 row_segment 运行时现算（steps/row_segment_pagemap），表过期无关紧要。
    只有 page_map=off 且写了 layout_prior 的册（如殿本）才真读这张表。"""
    from .._cv import book_config_layers as layers
    from .._cv import book_yaml_path
    val = ""
    page_map = "off"
    for _name, ly in layers(book_yaml_path(book)):
        rs = ((ly or {}).get("params") or {}).get("row_segment") if isinstance(ly, dict) else None
        if isinstance(rs, dict):
            if "layout_prior" in rs:
                val = rs["layout_prior"] or ""
            if "page_map" in rs:
                page_map = str(rs["page_map"] or "off")
    if page_map != "off":
        return ""
    return val if isinstance(val, str) else ""


@functools.lru_cache(maxsize=16)
def _records(path: str, mtime: int) -> list[dict]:
    from .._cv import daizhige_mod
    return list(daizhige_mod.load_records(Path(path)))


@functools.lru_cache(maxsize=4)
def _table_by_page(path: str, mtime: int) -> dict[tuple, dict[int, dict]]:
    """格位表按 (册, 页) 归好：{(vol, page): {col: 行}}（按 (路径, mtime) 缓存，大表只解析一遍）。"""
    out: dict[tuple, dict[int, dict]] = {}
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        if ln.strip():
            r = json.loads(ln)
            out.setdefault((r.get("vol"), r.get("page")), {})[r["col"]] = r
    return out


def _stale_offset_pages(vol: str, table: Path, pins: Path) -> list[int] | None:
    """没有生成记录时的补查：`row_offset≠0` 的页，表里的行与按钉位重生成的不一样的页号；算不出给 None。
    只读 row_offset≠0 钉位 head 涉及的 daizhige 文件（rid 前缀即文件名）＋文件次序上紧邻的前后各一个
    （`shifted_pin_rows` 要跨记录取邻页的列）；没有 row_offset≠0 的册什么源文件都不读。"""
    offs = [p for p in _pins_by_vol(str(pins), _mt(pins)).get(vol, [])
            if isinstance(p.get("row_offset"), int) and not isinstance(p.get("row_offset"), bool) and p["row_offset"]]
    if not offs:
        return []
    try:
        from .._cv import row_segment_pagemap_mod
        shifted_pin_rows = row_segment_pagemap_mod.shifted_pin_rows
    except Exception:                                    # noqa: BLE001 —— 老 cv／缺依赖
        return None
    dz = table.parent
    files = sorted(dz.glob("[0-9][0-9][0-9][0-9].jsonl"))
    names = [f.stem for f in files]
    need: set[int] = set()
    for p in offs:
        stem = p["head"].split()[0].split("-")[0]
        if stem not in names:
            return None
        k = names.index(stem)
        need |= {k - 1, k, k + 1}
    recs: dict = {}
    for k in sorted(n for n in need if 0 <= n < len(files)):
        for r in _records(str(files[k]), _mt(files[k])):
            recs[r["id"]] = r
    tab = _table_by_page(str(table), _mt(table))
    stale = []
    for p in offs:
        rid, _leaf, side = p["head"].split()
        want = {r["col"]: r for r in shifted_pin_rows(recs, rid, int(side[1:]), p["row_offset"], vol, p["page"], 8)}
        if tab.get((vol, p["page"]), {}) != want:
            stale.append(p["page"])
    return sorted(stale)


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
        have_vols = set(_pins_by_vol(str(pins), _mt(pins)))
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
