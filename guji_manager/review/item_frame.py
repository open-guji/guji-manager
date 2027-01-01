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


from ..web_sha import valid_page_sha, web_sha  # noqa: E402,F401  （原定义下沉到 guji_manager/web_sha.py）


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


def _cord_sha_of() -> Callable | None:
    """书文 cord 各页的页图 sha（`GUJI_BOOK_TEXT`＋工作区 id）。缺一样＝None（比不了）。"""
    import os
    from pathlib import Path
    bt = os.environ.get("GUJI_BOOK_TEXT")
    if not bt:
        return None
    try:
        from .._cv import workspace_root
        from ..exclusion_page import sha_of_cord
        root = os.environ.get("GUJI_WORKSPACE") or workspace_root()
        m = re.search(r"^id:\s*['\"]?([0-9a-z]+)", (Path(root) / "workspace.yaml").read_text(encoding="utf-8"), re.M)
        return sha_of_cord(bt, m.group(1)) if m else None
    except Exception:                                         # noqa: BLE001
        return None


def _raw_sha_now(vol: str, page: int) -> str | None:
    """本机现行页图的 sha256；没有原图＝None（比不了）。"""
    try:
        import hashlib
        from .._cv import load_book
        f = load_book(vol).raw_path(page)
        return hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else None
    except Exception:                                         # noqa: BLE001
        return None


def image_mismatch(vol: str, page: int, box_sha: str | None, *, cord_sha: Callable | None = None,
                   now_sha: Callable | None = None) -> str | None:
    """框所用页图要和书文 cord、本机现行页图是同一版（来信 #103：换图页的框叠到书影上指错）。
    不一致 → 说明；哪一边读不到就不比那一边（同 `land_stop.card_frame_check`「缺一边当同版」）。"""
    if not box_sha:
        return None
    cs = cord_sha or _cord_sha_of()
    try:
        bt = cs(vol, page) if cs else None
    except (ValueError, TypeError, OSError):
        bt = None
    if bt and bt != box_sha:
        return f"{vol}:{page} 页图换过版：框取自 {box_sha[:12]}，书文坐标还是 {bt[:12]}，不写框（换页后用 item_reframe 补）"
    cur = (now_sha or _raw_sha_now)(vol, page)
    if cur and cur != box_sha:
        return f"{vol}:{page} 产物过时：框取自 {box_sha[:12]}，本机现行页图是 {cur[:12]}，不写框"
    return None


def frame_of_u(book: str, u: int, memo: dict | None = None, *, cell_of: Callable | None = None,
               index_of: Callable | None = None, miss: list | None = None, meta_of: Callable | None = None,
               cord_sha: Callable | None = None, now_sha: Callable | None = None) -> dict | None:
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
    cs = valid_page_sha(sha)
    if sha and not cs and miss is not None:
        miss.append(f"u{u}（{cell}）页状态戳不合规（{str(sha)[:24]}…），未写入 cells_sha")
    out = {"space": SPACE, "bbox": bb,
           **({"wh": wh} if wh else {}), **({"cells_sha": cs} if cs else {}), "by": "u"}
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
    ik = ("img", key, out.get("page_img_sha"))
    if ik not in memo:
        memo[ik] = image_mismatch(m["book"], int(m["page"]), out.get("page_img_sha"), cord_sha=cord_sha, now_sha=now_sha)
    if memo[ik]:
        if miss is not None:
            miss.append(f"u{u}（{cell}）{memo[ik]}")
        return None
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
