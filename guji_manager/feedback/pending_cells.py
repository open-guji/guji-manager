"""产物 → 待审格（纯函数入口，给 guji-manager 的 pipeline 收尾调；GM4 换包按条目对账细则 2026-11-24）。

边界（sheldon 11-23 定）：cv 只出产物；对账、推库、传图、发站、book-text 都归 guji-manager。本模块只**读**本机产物
（`<产物根>/<册>/<收尾步 char_decide 或 seed_admit>/p*.json`）和字块图缓存，**不碰**中心库、R2、网站、book-text、事件，也不需要单子的 rev。

给出的东西就是 `review/pending_items.reconcile` 要的输入：

- `cells`：产物里没放行的格（口径同 `scripts/zhengli/pending_list.py`：排除名单上人已定过的不算），每格
  `{"cell": "页:列:格[ab]", "review": "pending"}`；`extra=` 给的复审格等也并进来（现行切分里没有的列进 `missing`）。
- `fps`：格号 → 图块指纹（字块图 `char_patch` 缓存文件的 sha1，同人裁锚 `content_sha`、同 republish `cell_fingerprints`）。
- 不再出单格字块图（2026-12-04 起网站用整页图＋坐标截取，不用单格图）；`images`／`out_dir`／`max_side` 形参只为兼容旧调用，忽略。
- `digest`：全册（格号, 指纹）的 sha256。manager 可记下上次落定时的 digest，相同就整册跳过对账。

相似字 `alt`、待审原因、卡片字段（`guji audit alt`、`review/reasons`、`review/proof_fields`）不在这里。

从 open-guji-cv `feedback/pending_cells.py` 搬来（2026-12-07，拆分收尾第一批；cv 那份下个 MINOR 删）。收尾两名（char_decide／seed_admit）
改用本包 `products_io`（不再问 cv `core.decide_names`，cv v0.9.14 前没有）；其余 cv 内部经 `_cv` 取。
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable
from pathlib import Path

from ..products_io import DECIDE_STEPS, active_step, layer_strict

SCHEMA = "guji-pending-cells/0.1"
PATCH_KIND = "char_patch"
_CELL = re.compile(r"(\d+):(\d+):(-?\d+)([ab]{0,2})(?:\.[1-9])?")


def _human_settled_excluded(ch: dict) -> bool:
    """排除名单上的格：人已定过（给字／判残／非字／图）的不上单；管线 gate:crop_defect 等没人看过的照样待审。
    口径同 guji-manager `pack_stats.is_pending`（2026-11-09 A31）。"""
    if "excluded" not in (ch.get("doubts") or []):
        return False
    ev = ch.get("evidence") or {}
    why = str(ev.get("excluded") or "")
    return bool(ev.get("human_char") or ev.get("damaged") or why.startswith("human:"))


def _pending_row(cell: str, ch: dict | None = None) -> dict:
    """待审格一行。`pending_reason`／`pending_reason_detail`／`form_src`：收尾步（seed_admit，改名后 char_decide）直接写在产物格上的
    送审原因与选形来源（P3a-2，2026-11-28），有就带上，旧产物没有就是 None——manager 读到 None（或 unknown）就走 `reasons_for_pending` 反推。
    cv 只写第四步名下的原因，见 `doc/4-定字/pending_reason.md`。"""
    ch = ch or {}
    return {"cell": cell, "review": "pending", "pending_reason": ch.get("pending_reason"),
            "pending_reason_detail": ch.get("pending_reason_detail"), "pending_reason_kind": ch.get("pending_reason_kind"), "form_src": ch.get("form_src")}


def _final_dir(products: Path, book: str) -> Path | None:
    """收尾产物目录：`char_decide/` 在就用它，否则 `seed_admit/`；都没有 → None（同 cv `decide_names.final_dir`）。"""
    base = Path(products) / book
    return next((base / s for s in DECIDE_STEPS if (base / s).is_dir()), None)


def cell_sort_key(cell: str) -> list:
    return [int(x) if x.lstrip("-").isdigit() else x for x in re.split(r"(-?\d+)", cell) if x != ""]


def _iter_chars(seed_dir: Path):
    for f in sorted(Path(seed_dir).glob("p*.json")):
        s = layer_strict(json.loads(f.read_text(encoding="utf-8")))     # 页顶层键 char_decide／seed_admit 都认
        yield s, [ch for col in s["columns"] for ch in col["chars"]]


def _scan(products: Path, book: str) -> tuple[list[dict], int, set[str], list[dict]]:
    """`machine_pending` 的底层：多返回一项 `drift`＝页头 `n_review` 与本页实际待审格数对不上的页（含总数是否自洽）。"""
    seed_dir = _final_dir(products, book)                     # char_decide/ 优先，其次 seed_admit/
    if seed_dir is None:
        raise FileNotFoundError(f"没有 {Path(products) / book / active_step()}（也没有 {'／'.join(DECIDE_STEPS)} 任一目录）")
    prefix = f"{book}:"
    cells: list[dict] = []
    n_review = 0
    every: set[str] = set()
    drift: list[dict] = []
    for s, chars in _iter_chars(seed_dir):
        head = s.get("n_review", 0)
        page_cells = page_ex = 0
        for ch in chars:
            cid = ch["id"]
            if not cid.startswith(prefix):
                raise ValueError(f"格号 {cid} 不以 {prefix} 开头")
            every.add(cid[len(prefix):])
            if ch["admit"] or _human_settled_excluded(ch):
                continue
            if "excluded" in (ch.get("doubts") or []):
                page_ex += 1
            page_cells += 1
            cells.append(_pending_row(cid[len(prefix):], ch))
        n_review += head + page_ex
        if page_cells != head + page_ex:
            total = s.get("n_auto", 0) + head + s.get("n_excluded", 0)
            drift.append({"page": s.get("page"), "cells": page_cells, "head": head + page_ex, "total_ok": total == len(chars)})
    return cells, n_review, every, drift


def machine_pending(products: Path, book: str) -> tuple[list[dict], int, set[str]]:
    """产物里机器没放行的格。返回 (待审格, 应有格数, 全册格号)。应有格数＝页头 `n_review` 之和＋排除名单上
    没人定过而照样上单的格；与待审格数不等说明产物不一致，调用方应停。格号不以 `<册>:` 开头 → ValueError。"""
    cells, n_review, every, _ = _scan(products, book)
    return cells, n_review, every


def patch_reader(book: str, products: Path | None = None, *, render: bool = True) -> Callable[[str], Path | None]:
    """格号 → 现行字块图文件（缓存）。`render=True` 时缓存里没有或戳过期就现切（经 `RunContext.materialize`，
    与跑批同一条路、同一个戳；要原图）；`render=False` 只读缓存。取不到返回 None。"""
    from .._cv import ImageCache, ProductStore, patch_key
    from .._cv import anchor_resolved as _resolved
    cache = ImageCache()
    state: dict = {}

    def ctx():
        if "ctx" not in state:
            try:
                from .._cv import (
                    RunContext,
                    default_pipeline_id,
                    load_book,
                    load_pipeline,
                )
                from .._cv import steps as _s  # noqa: F401  注册各步（producer 要用）
                b = load_book(book)
                state["ctx"] = RunContext(b, ProductStore(products) if products else ProductStore(), cache,
                                          log=lambda _: None, pipeline=load_pipeline(default_pipeline_id(b)))
            except Exception:  # noqa: BLE001 — 册配置／管线读不出：退回只读缓存
                state["ctx"] = None
        return state["ctx"]

    def read(cell: str) -> Path | None:
        m = _CELL.fullmatch(cell)           # 叠格 `…:5.1` 与整格共用一张字块图（后缀不进图键）
        if not m:
            return None
        key = _resolved(book, patch_key(int(m[1]), int(m[2]), int(m[3]), m[4]))
        c = ctx() if render else None
        if c is not None:
            try:
                return Path(c.materialize(PATCH_KIND, key))
            except Exception:  # noqa: BLE001
                return None
        return cache.get(book, PATCH_KIND, key)
    return read


def page_stamps(products: Path, book: str, pages, store=None) -> dict[int, str]:
    """{页号: 出卡这一刻的页状态戳}（`uid.source.page_cells_sha`：切分 sha［＋`@alt…`备选列状态］＋`+`字块 sha）。

    戳要对得上**这份定字产物算的时候**的页状态，不能拿当下最新状态去补：产物不新鲜（定字步不是在现行字块上跑的，
    `uid.source.chars_fresh`）、或产物里记的备选列（`alt_cols`）与现行页状态里的备选列不同 → 这页不给戳（取不到不报错，
    网站投票就不带戳，u 那头走无戳的老路）。有备选切法列的页，戳里带 `@alt<列>`（同 `bindings.page_state`）。
    2026-12-22，Web／GM2／GM4 要求（land-web 把票带回的戳转抄进事件锚，u 那头只认账里同戳的行）。"""
    from .._cv import ProductStore, page_key
    from ..uid import source as U
    store = store or ProductStore(Path(products))
    seed_dir = _final_dir(Path(products), book)
    out: dict[int, str] = {}
    for pg in sorted({int(x) for x in pages}):
        try:
            key = page_key(pg)
            f = (seed_dir / f"{key}.json") if seed_dir is not None else None
            if f is None or not f.exists() or not U.chars_fresh(store, book, key):
                continue
            made = {int(c) for c in (layer_strict(json.loads(f.read_text(encoding="utf-8"))).get("alt_cols") or [])}
            sha = U.page_cells_sha(book, pg, store)
            if not sha:
                continue
            head = sha.split("+", 1)[0]
            now = {int(c) for c in head.split("@alt", 1)[1].split(",")} if "@alt" in head else set()
            if made != now:
                continue
            out[pg] = sha
        except Exception:  # noqa: BLE001 —— 戳是附加信息：取不到就不给，不挡出单
            continue
    return out


def expand_stacks(cells: list[dict], store, book: str, rulings: dict | None = None) -> list[dict]:
    """叠写格（cv 一个大格、圈内读出两字，`stacked.page_stacks`）：一条待审行拆成 `.1/.2` 各一行（同送审原因），
    与导出、身份账的叠格一致——站上待审单按叠格号对 u。没开圈内读字（产物无 `in_frame.ring`）→ 原样返回。
    `rulings`（`stacked.stack_rulings`）：某层 `.n` 已有人裁／看图确认的不再上单（各层都确认＝整格不上单）。"""
    rulings = rulings or {}
    from ..stacked import page_stacks
    by_page: dict[int, dict] = {}
    out: list[dict] = []
    for c in cells:
        m = _CELL.fullmatch(c["cell"])
        if not m:
            out.append(c)
            continue
        page = int(m[1])
        if page not in by_page:
            try:
                by_page[page] = page_stacks(store, book, page)
            except Exception:  # noqa: BLE001 — 页上读不出字块：当没有叠写
                by_page[page] = {}
        st = by_page[page].get(f"{book}:{c['cell']}")
        if st is None:
            out.append(c)
            continue
        for k, g in enumerate(st.glyphs, 1):
            if f"{book}:{c['cell']}.{k}" in rulings:
                continue
            row = dict(c)
            row["cell"] = f"{c['cell']}.{k}"
            row["stack"] = {"of": c["cell"], "n": len(st.glyphs), "k": k, "ring_char": g,
                            "ring_unsure": st.unsure}
            out.append(row)
    return out


def digest_of(cells: Iterable[dict], fps: dict[str, str]) -> str:
    rows = sorted((c["cell"], fps.get(c["cell"], "")) for c in cells)
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()


def pending_cells(products: Path, book: str, *, extra: Iterable[str] = (), images: bool = False,
                  out_dir: Path | None = None, render: bool = True, max_side: int = 96,
                  read_patch: Callable[[str], Path | None] | None = None, strict: bool = True) -> dict:
    """本机产物 → 新待审格（见模块头）。只读产物与字块图缓存。

    - `extra`：额外要上单的格号（复审、撤库重审、同字对照自检等，由 manager 给），带不带 `<册>:` 前缀都行；
      现行切分里没有的进 `missing`，不上单。
    - `strict`：待审格数与页头 `n_review` 不等就抛 ValueError（同 pending_list 退出）。
    - `read_patch`：格号 → 字块图文件，缺省 `patch_reader(book, products, render=render)`（测试可换）。
    返回 `{schema, book, source_rev, n_review, head_drift, cells, fps, missing, no_image, digest}`。"""
    from .._cv import ProductStore
    products = Path(products)
    cells, n_review, every, drift = _scan(products, book)
    head_drift: list[dict] = []
    if len(cells) != n_review:
        # 页头 n_review 只是计数；格上的 admit 才是真源。逐页看：不符的页若 n_auto+n_review+n_excluded 仍＝本页格数（只是放行／待审两栏
        # 分错了，混版本包里 cv0.10.70 重跑页就这样：页头 n_review 少算 1），按格走并记 head_drift；总数也对不上才是产物真不一致，停。
        # （汉书 28/29 12-13）
        if strict and (not drift or not all(d["total_ok"] for d in drift)):
            raise ValueError(f"{book} 待审格数不符：产物未放行 {len(cells)}，seed_admit 页头 n_review 合计 {n_review}"
                             + (f"；页头总数也对不上的页：{[d['page'] for d in drift if not d['total_ok']]}" if drift else ""))
        if drift and all(d["total_ok"] for d in drift):
            head_drift = drift
            n_review = len(cells)
            import sys
            print(f"⚠ {book} 页头 n_review 与格上放行标记不符（总数自洽，按格走）：" + "、".join(f"p{d['page']}（页头{d['head']}／实{d['cells']}）" for d in drift), file=sys.stderr)
    have = {c["cell"] for c in cells}
    missing: list[str] = []
    read = read_patch or patch_reader(book, products, render=render)
    for x in extra:
        cell = x.split(":", 1)[1] if x.startswith(f"{book}:") else x
        if cell in have:
            continue
        if cell not in every:
            # seed_admit 里没有这一格（如夹注异体格），但字块图在、复审清单点名要它：照样上单，不能悄悄漏掉
            # （GM4 11-24：008:59:6:19）。图也取不到才进 missing。
            p = read(cell)
            if p is None or not Path(p).exists():
                missing.append(cell)
                continue
        have.add(cell)
        cells.append(_pending_row(cell))
    from ..stacked import stack_rulings
    cells = expand_stacks(cells, ProductStore(products), book, stack_rulings(book))
    cells.sort(key=lambda c: cell_sort_key(c["cell"]))
    fps: dict[str, str] = {}
    no_image: list[str] = []
    for c in cells:
        p = read(c["cell"])
        if p is None or not Path(p).exists():
            no_image.append(c["cell"])
            continue
        raw = Path(p).read_bytes()
        fps[c["cell"]] = hashlib.sha1(raw).hexdigest()
    stamps: dict[str, str] = {}                    # {格号: 页状态戳}：不进格行（格行整个进条目 doc，进了会让已有卡 doc 变、全被重写）
    by_pg = page_stamps(products, book, {int(m[1]) for c in cells if (m := _CELL.match(c["cell"]))})
    for c in cells:
        m = _CELL.match(c["cell"])
        if m and int(m[1]) in by_pg:
            stamps[c["cell"]] = by_pg[int(m[1])]
    return {"schema": SCHEMA, "book": book, "source_rev": ProductStore(products).source_rev(book),
            "n_review": n_review, "head_drift": head_drift, "cells": cells, "fps": fps, "stamps": stamps,
            "missing": sorted(missing, key=cell_sort_key), "no_image": no_image,
            "digest": digest_of(cells, fps)}


def main(argv: list[str] | None = None) -> int:
    """`python -m guji_manager.feedback.pending_cells <册> --products <产物根> [--out <目录>]`：
    结果 JSON 打到 stdout（或 `--out/pending_cells.json`）。调试与计时用。"""
    import argparse
    import sys
    import time

    from .._cv import products_root
    ap = argparse.ArgumentParser(description="产物 → 待审格（只读，不碰中心库／网站）")
    ap.add_argument("book")
    ap.add_argument("--products", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--extra", default=None, help="额外上单的格号文件（一行一个，可带 <册>: 前缀）")
    ap.add_argument("--no-render", action="store_true", help="只读字块图缓存，不现切")
    a = ap.parse_args(argv)
    extra = [ln.split("\t")[0].strip() for ln in a.extra.read_text(encoding="utf-8").splitlines()] if a.extra else []
    t = time.time()
    r = pending_cells(a.products or products_root(), a.book, extra=[x for x in extra if x], render=not a.no_render)
    body = json.dumps(r, ensure_ascii=False, indent=1)
    if a.out:
        (a.out / "pending_cells.json").write_text(body + "\n", encoding="utf-8")
    else:
        print(body)
    print(f"{a.book}：待审 {len(r['cells'])} 格，指纹 {len(r['fps'])}，"
          f"取不到图 {len(r['no_image'])}，复审格不在切分里 {len(r['missing'])}；{time.time() - t:.1f}s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
