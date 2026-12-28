# -*- coding: utf-8 -*-
"""`guji cache warm`：多进程预渲字块缓存（`char_patch`），给串行步省时间（overview#429）。

## 为什么

快照（`guji snap import`）只带 products，不带 `cache/`。导入后第一次读字块的步（典型是
Step5-b `rare_candidates`，它不是 `parallel_safe`）要逐格现切字块：四庫 vol04 云端实测
每页约 13 秒切图 + 1.5 秒算候选，整册约 55 分钟，几乎全花在切图上。而切图是逐页独立的，
可以放到别的进程里先做掉。

## 并发安全怎么保证

`ImageCache` 的图本身按 key 各写各的文件，不冲突；冲突在每种类一份的页戳
`_stamps.json`（读-改-写，固定 `.tmp` 名）。所以：

1. 主进程**先串行**把要预渲的页里戳对不上的缓存清掉（同 `ImageCache.get` 的判法），
   这之后 worker 里 `get` 不会再触发 `_drop_stale_page`；
2. worker 里把 `set_page_stamp` 换成空操作——只写图、不写戳；
3. 全部渲完，主进程**串行**给这些页、各种类补戳，戳值与 worker 自己写会写的一样
   （`RunContext.cache_stamp` = 产出它那一步这一页产物的 sha，预渲期间产物不变）。
   预渲前就有图、却没戳的页（记戳机制之前的老缓存）**不补**：戳是「这页缓存可信」的凭据，
   `guji cache verify`／`close-check` 1b 对有戳的页免查（`products/cache.py` 模块头末段）。

不改任何 Step：切图走的是 `RunContext.materialize` → 产出步的 `render`，与跑批同一条路。
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

KIND = "char_patch"

_ctx = None


def _page_keys(ctx, page: int) -> list[str]:
    """这一页要切的字块 key（与 `rare_candidates.run_page` 收集的口径一致：char 格、有 patch_key）。"""
    try:
        chars = ctx.product("char_index", page)
    except FileNotFoundError:
        return []
    return [r.patch_key for cc in chars.columns if cc.ok for r in cc.chars
            if r.cell_type == "char" and r.patch_key]


def _init(book_id: str, pipeline_id: str) -> None:
    global _ctx
    from .._cv import load_book
    from .._cv import pipeline_for
    from .._cv import RunContext
    from .._cv import ImageCache
    from .._cv import ProductStore
    cache = ImageCache()
    cache.set_page_stamp = lambda *a, **k: None          # 戳由主进程串行补（见模块头 2.）
    book = load_book(book_id)
    _ctx = RunContext(book, ProductStore(), cache, log=lambda s: None,
                      pipeline=pipeline_for(book, pipeline_id))


def _warm_page(page: int) -> tuple[int, int, str | None]:
    n = 0
    try:
        for k in _page_keys(_ctx, page):
            _ctx.materialize(KIND, k)
            n += 1
        return page, n, None
    except Exception as e:  # noqa: BLE001 —— 一页失败不拖垮整批；该页留给跑批时现切
        return page, n, f"{type(e).__name__}: {e}"


def _kinds_dirs(ctx):
    base = ctx.cache.root / ctx.book.id
    return [d.name for d in base.iterdir() if d.is_dir()] if base.exists() else []


def _stamp_pass(ctx, pages: list[int], drop: bool,
                skip: set[tuple[str, str]] | None = None) -> set[tuple[str, str]]:
    """`drop=True`：清掉戳对不上的页（预渲前），返回没戳却已有图的 `(种类, 页)`；
    `False`：给有图的页补戳（预渲后），`skip` 里的不补。"""
    from .._cv import page_key
    legacy: set[tuple[str, str]] = set()
    for kind in _kinds_dirs(ctx):
        try:
            ctx.producer(kind)
        except Exception:  # noqa: BLE001 —— 不是哪一步产出的缓存目录（没有戳可言）
            continue
        d = ctx.cache.root / ctx.book.id / kind
        for pg in pages:
            pk = page_key(pg)
            cur = ctx.cache_stamp(kind, pk)
            if not cur:
                continue
            if drop:
                rec = ctx.cache.page_stamp(ctx.book.id, kind, pk)
                if rec is not None and rec != cur:
                    ctx.cache._drop_stale_page(ctx.book.id, kind, pk)
                elif rec is None and any(d.glob(f"{pk}*")):
                    legacy.add((kind, pk))
            elif (kind, pk) not in (skip or ()) and any(d.glob(f"{pk}*")):
                ctx.cache.set_page_stamp(ctx.book.id, kind, pk, cur)
    return legacy


PROGRESS = "_warm_progress.json"


def progress_path(ctx):
    return ctx.cache.root / ctx.book.id / PROGRESS


def read_progress(path) -> dict:
    """{"total": 本次要预热的页数, "done": {页: 当时的缓存戳}}；没有或坏了当没有（从头来，不影响结果）。"""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and isinstance(d.get("done"), dict) else {"total": 0, "done": {}}
    except (OSError, ValueError):
        return {"total": 0, "done": {}}


def is_incomplete(path) -> bool:
    """上次预热没跑完（被杀、超时）：已完成页数少于总数。land 看这个决定要不要接着热。"""
    d = read_progress(path)
    return bool(d.get("total")) and len(d["done"]) < d["total"]


def _save_progress(path, prog: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(prog, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


SKIP_FILE = "_warm_skip.txt"


def skip_pages(ctx) -> set[int]:
    """人工要跳过的页（某页一直失败、人看过决定先放着）：``cache/<书>/_warm_skip.txt``（页号，逗号或换行分隔）＋环境变量 GUJI_WARM_SKIP_PAGES。
    跳过的页记成「已处理」，land 不再因它退 3；这些页的字块之后现切（会慢）。"""
    import os
    import re
    out: set[int] = set()
    txt = os.environ.get("GUJI_WARM_SKIP_PAGES", "")
    try:
        txt += "," + (ctx.cache.root / ctx.book.id / SKIP_FILE).read_text(encoding="utf-8")
    except OSError:
        pass
    for t in re.split(r"[,\s;，]+", txt):
        if t.strip().isdigit():
            out.add(int(t))
    return out


def warm(ctx, pipeline_id: str, pages: list[int], jobs: int, log=print) -> dict:
    """→ `{pages, patches, failed: {页: 错误}, skipped, seconds}`。`ctx` 是主进程的 `RunContext`。
    可续跑：每页渲完就把「页→当时缓存戳」记进 ``cache/<书>/_warm_progress.json``；被杀后重来，戳还对得上的页直接跳过。"""
    from .._cv import page_key
    t0 = time.time()
    legacy = _stamp_pass(ctx, pages, drop=True)
    path = progress_path(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    prog = read_progress(path)
    done = {int(k): v for k, v in prog["done"].items()}
    try:                                   # 总数按整册记：只热一部分页（--pages 子集）时，进度不会被当成「整册已热完」
        total = len(ctx.book.all_pages())
    except Exception:  # noqa: BLE001
        total = len(pages)
    total = max(total, len(pages))
    skip = skip_pages(ctx) & set(pages)
    todo = [pg for pg in pages if pg not in skip and (done.get(pg) is None or done[pg] != ctx.cache_stamp(KIND, page_key(pg)))]
    skipped = len(pages) - len(todo) - len(skip)
    keep = {str(pg): v for pg, v in done.items() if pg not in pages or (pg not in todo and pg not in skip)}   # 子集以外的页原样保留
    for pg in skip:
        keep[str(pg)] = "skipped"
    prog = {"total": total, "done": keep, "failed": {k: v for k, v in (prog.get("failed") or {}).items() if int(k) not in pages}}
    _save_progress(path, prog)
    if skip:
        log(f"guji cache warm：按人工跳过名单不热 {len(skip)} 页：{sorted(skip)[:10]}")
    if skipped:
        log(f"guji cache warm：上次已热 {skipped} 页，接着热剩下的 {len(todo)} 页")
    failed: dict[int, str] = {}
    n_total = 0
    last = t0
    with ProcessPoolExecutor(max_workers=max(1, jobs), initializer=_init,
                             initargs=(ctx.book.id, pipeline_id)) as ex:
        futs = [ex.submit(_warm_page, pg) for pg in todo]
        for i, f in enumerate(as_completed(futs), 1):
            pg, n, err = f.result()
            n_total += n
            if err:
                failed[pg] = err
                prog["failed"][str(pg)] = err[:300]
                _save_progress(path, prog)
            else:
                prog["done"][str(pg)] = ctx.cache_stamp(KIND, page_key(pg)) or ""
                prog["failed"].pop(str(pg), None)
                _save_progress(path, prog)
            now = time.time()
            if i == len(todo) or now - last >= 30:
                last = now
                eta = (now - t0) / i * (len(todo) - i)
                log(f"guji cache warm：{skipped + i}/{len(pages)} 页，{n_total} 个字块，已 {now - t0:.0f}s，约还要 {eta:.0f}s")
    _stamp_pass(ctx, pages, drop=False, skip=legacy)
    return {"pages": len(pages), "patches": n_total, "failed": failed, "skipped": skipped, "manual_skip": sorted(skip),
            "seconds": round(time.time() - t0, 1)}
