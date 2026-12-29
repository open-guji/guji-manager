"""页图上线闸：书文换进来的新页图，网站必须有对得上的整页图，否则不许上线书文（GM 12-28）。

起因（后汉书 5 册 25 页）：页表新版没有页面范围旁车和国内书影账，网站切片写出桶里没有的图地址；
而且旁车要是按没跟着重裁更新的裁切步骤推，会错开约一栏、``validate_pagemeta`` 照样过。

只看**这次换进来的页图**（cord 里页图 sha 与旧书文不同的页；旧书文没有就是全部页），图没变的落字不受影响。
该页网站会用的那版页表＞r001 时要求：旁车、书影账都在且对得上这版页表，账里有这一页；
相对 r001 重裁过、且书文在这页有字格的页，再取页图（先按大津阈值二值化，彩色扫描的纸色才不算墨）
和账记的整页图比摆位（``cos_tier.ALIGN_MIN``）。封面、空白页没有字框，不比。
放行：``--waive swap_image_waive=<理由> --ticket <号>``。
"""
from __future__ import annotations

import io
from typing import Callable

#: 不要求书影账的书（按书登记，写明原因）。只免「有没有账」：旁车照要，重裁页照比摆位（按旁车算出网页用的整页图和矩阵）。
NO_LEDGER_BOOKS = {
    "96mid1ogzk": "殿本總目网页由 siku_zongmu_iiif.py 按旁车出图、整页图由切片脚本自传，从没有 guji source cos-tier 的账"
                  "（CV0 来信 #179；GM 12-29 核 100 册：manifest 的 bim:cos 地址和矩阵与旁车算出的逐页相同）",
}
#: 同一类问题最多列几页
_SHOW = 8


def changed_pages(old_cord: dict | None, new_cord: dict | None) -> dict[int, str]:
    """新书文里页图换了的页 → 新图 sha。"""
    def shas(c):
        return {int(p["page"]): (p.get("image") or {}).get("sha256") for p in (c or {}).get("pages") or []}
    old = shas(old_cord)
    return {pg: sha for pg, sha in shas(new_cord).items() if sha and old.get(pg) != sha}


def _rows(table: dict) -> dict[int, dict]:
    return {int(p["page"]): p for p in table.get("pages") or [] if str(p.get("page", "")).isdigit()}


def _binarize(png: bytes) -> bytes:
    from PIL import Image
    from ..datastore.cos_tier import _otsu
    gray = Image.open(io.BytesIO(png)).convert("L")
    t = _otsu(gray)
    out = io.BytesIO()
    gray.point(lambda v: 0 if v <= t else 255).save(out, "PNG")
    return out.getvalue()


def check(old_cord: dict | None, new_cord: dict | None, *, src=None, get: Callable[[str], bytes | None] | None = None,
          page_png: Callable[[dict, str], bytes] | None = None) -> list[str]:
    """返回问题列表（空＝可以上线）。``src``／``get``／``page_png`` 缺省连真库，测试里换掉。"""
    changed = changed_pages(old_cord, new_cord)
    if not changed:
        return []
    from .._cv import sources as S
    from ..datastore import cos_tier as C
    from ..datastore import pagemeta as PM
    src = src if src is not None else S._client()
    book_id, vol = new_cord["book_id"], S.norm_vol(str(new_cord["volume"]))
    revs = S.revisions(src, book_id, vol)
    if not revs:
        return []                                   # 没登记页表的书不走页图这套
    tables = {r: S.read_table(src, book_id, vol, r) for r in revs}
    rows = {r: _rows(t) for r, t in tables.items()}
    published = [r for r in revs if tables[r].get("status") != "staged"] or revs
    latest, first = max(published), min(revs)

    nowhere: list[int] = []
    by_rev: dict[int, list[int]] = {}
    for pg, sha in sorted(changed.items()):
        has = lambda r: (rows[r].get(pg) or {}).get("sha256") == sha      # noqa: E731
        holders = [r for r in published if has(r)] or [r for r in revs if has(r)]
        if not holders:
            nowhere.append(pg)
            continue
        # 网站缺省用最新版；最新版已换图、书文还是首版那张的，发版钉首版（rev=1）即可，不要求中间版有账
        use = latest if has(latest) else first if has(first) else max(holders)
        if use != first:
            by_rev.setdefault(use, []).append(pg)

    out: list[str] = []
    tag = f"{book_id}/{vol}"
    if nowhere:
        out.append(f"{tag} {len(nowhere)} 页书文的页图不在任何一版页表里：{nowhere[:_SHOW]}（先 guji start source register）")
    if not by_rev:
        return out
    if get is None:
        get = C.public_get
    with_cells = {int(p["page"]) for p in new_cord.get("pages") or [] if p.get("cells")}
    for rev, pages in sorted(by_rev.items()):
        name = f"{tag} r{rev:03d}"
        meta, led = PM.read_pagemeta(src, book_id, vol, rev), C.read_ledger(src, book_id, vol, rev)
        sha_t = PM.table_sha(tables[rev])
        if led is None and book_id in NO_LEDGER_BOOKS and meta is not None and meta.get("table_sha256") == sha_t:
            _, led = C.plan(tables[rev], meta, C.resolve_width(tables[rev])[0])        # 网页按旁车算的整页图与矩阵
            led = {"table_sha256": sha_t, "pages": led}
        miss = [w for w, d in (("页面范围旁车（guji start source pagemeta）", meta), ("国内书影账（guji start source cos-tier --upload）", led))
                if d is None or d.get("table_sha256") != sha_t]
        if led is None and book_id in NO_LEDGER_BOOKS:
            miss = [w for w in miss if not w.startswith("国内书影账")]
        if miss:
            out.append(f"{name} 没有对得上这版页表的{'、'.join(miss)}；涉及 {len(pages)} 页：{pages[:_SHOW]}")
            continue
        noentry = [p for p in pages if not (led.get("pages") or {}).get(rows[rev][p]["seq"], {}).get("key")]
        if noentry:
            out.append(f"{name} 书影账里没有这 {len(noentry)} 页：{noentry[:_SHOW]}")
        recut = [p for p in pages if p in with_cells and p not in noentry
                 and (rows[first].get(p) or {}).get("sha256") != rows[rev][p]["sha256"]]
        if not recut:
            continue
        png = page_png
        if png is None:
            from ..cli_source import _page_png_fn
            fns: dict[int, Callable] = {}

            def png(table, sha):
                return fns.setdefault(table["rev"], _page_png_fn(src, table))(sha)
        bad: list[str] = []
        for p in recut:
            e = led["pages"][rows[rev][p]["seq"]]
            data = get(e["key"])
            if data is None:
                bad.append(f"{p}（线上取不到整页图）")
                continue
            _, al = C.ink_scores(_binarize(png(tables[rev], rows[rev][p]["sha256"])), data, e["matrix"])
            if al < C.ALIGN_MIN:
                bad.append(f"{p}（摆位 {al:.2f}）")
        if bad:
            out.append(f"{name} {len(bad)} 页整页图与页图对不上（要 ≥ {C.ALIGN_MIN}，多半旁车按旧裁切推的）：{'、'.join(bad[:_SHOW])}")
    return out


def block(old_cord: dict | None, new_cord: dict | None, **kw) -> str | None:
    """换包落盘前调：可以上线返回 None，否则返回停下的原因。读不到库按不过处理。"""
    from .. import waive as _waive
    try:
        probs = check(old_cord, new_cord, **kw)
    except Exception as e:  # noqa: BLE001 —— 核不了就不放
        probs = [f"页图上线闸读不到页表／旁车／书影账（{type(e).__name__}: {str(e)[:120]}）"]
    if not probs:
        return None
    why = "；".join(probs)
    w = _waive.reason("swap_image_waive")
    if w:
        print(f"⚠ 页图上线闸按理由放行（{w}）：{why}")
        return None
    return f"页图上线闸：{why}。补齐后再换；确要先上写 --waive swap_image_waive=<理由> --ticket <号>"
