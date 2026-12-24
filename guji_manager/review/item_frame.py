"""待审条目的框（CV0 12-23）：按 u 在**现行切分**的身份账里找格，再取那一格在现行产物里的框。不按格号、不猜。

只做「取框」；字段名、条目里放哪由 Web 约定后另接（本模块不写库）。

返回 `{"space": "raw_page_px@top-right", "bbox": [x0, y0, x1, y1], "wh": [W, H], "cells_sha": <页状态戳或缺>, "by": "u"}`；
`wh`＝CV 跑批那张页图的宽高（border_detect 的 borders；cord 的 canvas 同值时 x_左＝W−x1，网页发现 wh 与 cord canvas 不等就退回 cord）。
`cells_sha` 已带 cv 的「@alt<列>」后缀（该页换过备选切法＝有两套切分）；
取不到（账没这个 u／已作废、本机没这页现行产物、产物里没这一格）→ `None`，原因记进 `miss`（调用方列清单，不带框）。
坐标原点在页图右上角（同 `raw_page_px@top-right`、人裁锚 `anchor.bbox`）。叠格 `…:14.1` 取整格的框（两半共用）。"""
from __future__ import annotations

import re
from collections.abc import Callable

SPACE = "raw_page_px@top-right"
_CELL = re.compile(r"^(?P<book>[^:]+):(?P<page>-?\d+):(?P<col>-?\d+):(?P<slot>-?\d+)(?P<sub>[ab]{0,2})(?:\.[1-9])?$")


def web_sha(sha: str | None, limit: int = 137) -> str | None:
    """页状态戳给网页用的写法（cord 页的 `cells_sha` 与条目 `box.cells_sha` 必须同一个函数出，网页按字符串相等判过期）。
    cv 的戳形如 `<sha>@alt6,12+<sha>`，备选列很多时会超过网页的长度限制（137）：这时把「@alt」后的列表换成它的短哈希 `@alt~xxxxxxxx`，
    仍保留「@alt」＝有两套切分的标记。"""
    if not sha or len(sha) <= limit:
        return sha
    import hashlib
    head, _, rest = str(sha).partition("@alt")
    cols, plus, tail = rest.partition("+")
    if not rest:
        return sha[:limit]
    mid = f"@alt~{hashlib.sha1(cols.encode()).hexdigest()[:8]}{plus}{tail}"
    return head[:max(32, limit - len(mid))] + mid          # 超出的部分从第一段 sha 的尾巴上让（只求同输入同输出、仍带 @alt）


def has_alt(sha: str | None) -> bool:
    return "@alt" in str(sha or "")


def _tight_index(book: str, page: int) -> dict:
    """同一版现行切分（含备选切法）里每个字的收紧框：{(列,格,子格): bbox_page}（cell_shrink 的字框，比切分格小、贴墨）。读不到 → {}。"""
    try:
        from .._cv import ProductStore, alt_cols_of, alt_ids_of, alt_view_view, page_key
        from ..formats.guji_page_cv import _read_view
        store = ProductStore()
        ci = _read_view(store, book, "cell_shrink", page_key(page), "char_index")
        if ci is None:
            return {}
        try:
            cols = alt_cols_of(book, page, store)
        except Exception:                                     # noqa: BLE001
            cols = ()
        if cols:
            ci = alt_view_view(ci, "char_index", cols, alt_ids_of(cols))
        out = {}
        for c in ci.columns:
            for ch in c.chars:
                if ch.bbox_page and ch.slot is not None:
                    out[(int(c.col), int(ch.slot), ch.sub or "")] = [float(x) for x in ch.bbox_page]
        return out
    except Exception:                                         # noqa: BLE001
        return {}


def _page_index(book: str, page: int):
    """(现行产物的 {(列,格,子格): (框, kind)}, 页状态戳, [W,H])；本机没这页现行产物 → ({}, None, None)。"""
    from .._cv import ProductStore, _cell_index, _cells_versions
    from ..uid.source import page_cells_sha
    try:
        store = ProductStore()
        vs = _cells_versions(book, page, store)
        cur = vs[-1] if vs and vs[-1][0] == "current" else None
        if not cur:
            return {}, None, None, {}
        wh = None
        try:
            from .._cv import Borders
            from ..formats.guji_page_cv import page_key
            bd = store.read_raw(book, "border_detect", page_key(page))
            b = Borders.model_validate(bd["borders"]) if bd else None
            wh = [int(b.width), int(b.height)] if b else None
        except Exception:                                     # noqa: BLE001 —— 没有页图尺寸产物：不带 wh（网页退回 cord）
            wh = None
        return _cell_index(cur[3]), page_cells_sha(book, page, store), wh, _tight_index(book, page)
    except Exception:                                         # noqa: BLE001 —— 本机没这页产物
        return {}, None, None, {}


def frame_of_u(book: str, u: int, memo: dict | None = None, *, cell_of: Callable | None = None,
               index_of: Callable | None = None, miss: list | None = None, meta_of: Callable | None = None) -> dict | None:
    """book＝册号（身份账名），u＝字格永久编号。`cell_of`／`index_of` 供测试替换。"""
    why = None
    try:
        if cell_of is None:
            from ..cell_ref import cell_of as _co
            cell_of = _co
        cell = cell_of(u, book)
    except Exception as ex:                                   # noqa: BLE001 —— UidMissing／账不存在
        cell, why = None, f"u{u} 现行账里没有（{type(ex).__name__}）"
    m = _CELL.match(str(cell)) if cell else None
    if cell and not m:
        why = f"u{u} 账里的格号不是完整格号：{cell}"
    if not m:
        if miss is not None:
            miss.append(why or f"u{u} 取不到现行格")
        return None
    memo = {} if memo is None else memo
    key = (m["book"], int(m["page"]))
    if key not in memo:
        memo[key] = (index_of or _page_index)(m["book"], int(m["page"]))
    idx, sha, *_rest = memo[key]
    wh = _rest[0] if _rest else None
    tight = _rest[1] if len(_rest) > 1 else {}
    hit = idx.get((int(m["col"]), int(m["slot"]), m["sub"]))
    if not hit:
        if miss is not None:
            miss.append(f"u{u}（{cell}）本机没有这页现行产物或产物里没有这一格")
        return None
    bbox = hit[0]
    if m["sub"]:                                              # 夹注小字格（a/b）：用同一版切分收紧后的字框，不吃进邻字（Web 12-23）
        tb = tight.get((int(m["col"]), int(m["slot"]), m["sub"]))
        if not tb:
            if miss is not None:
                miss.append(f"u{u}（{cell}）夹注格没有收紧框，不写（并列数）")
            return None
        bbox = tb
    bb = [round(float(x), 2) for x in bbox]
    out = {"space": SPACE, "bbox": bb,
           **({"wh": wh} if wh else {}), **({"cells_sha": web_sha(sha)} if sha else {}), "by": "u"}
    if wh:                                                    # cord 同一套坐标（左上原点）：x＝W−x1（GM2 12-24，GM4 落字前比对用）
        out["xywh"] = [round(wh[0] - bb[2], 2), bb[1], round(bb[2] - bb[0], 2), round(bb[3] - bb[1], 2)]
        out["xywh_space"] = "cord_page_px@top-left"
    try:
        mk = ("meta", key)
        if mk not in memo:
            memo[mk] = (meta_of or _page_meta)(m["book"], int(m["page"]))
        meta = memo[mk]
    except Exception:                                         # noqa: BLE001 —— 附带信息：取不到不挡框
        meta = {}
    out.update({k: v for k, v in (meta or {}).items() if v})
    return out


def _page_meta(book: str, page: int) -> dict:
    """页图 sha（border_detect 产物清单里记的上游 raw_page，页图一重裁就变）与册的换图源版本 source_rev（产物包 _source.json 的 rev）。
    取不到的项不给；页图 sha 和页状态戳 cells_sha 是两回事。"""
    from .._cv import ProductStore
    from ..formats.guji_page_cv import page_key
    store = ProductStore()
    key = page_key(page)
    out: dict = {}
    try:
        e = store.manifest(book, "border_detect").get(key)
        if e and (e.upstream or {}).get("raw_page"):
            out["page_img_sha"] = e.upstream["raw_page"]
    except Exception:                                         # noqa: BLE001
        pass
    try:
        import json
        sj = store.step_dir(book, "border_detect").parent / "_source.json"
        if sj.exists():
            rev = json.loads(sj.read_text(encoding="utf-8")).get("rev")
            if rev is not None:
                out["source_rev"] = rev
    except Exception:                                         # noqa: BLE001
        pass
    return out
