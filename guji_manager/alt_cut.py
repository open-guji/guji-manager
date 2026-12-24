"""离线按格号取框时认 row_segment `alt_cut` 的备选切法列（cv `products.alt_view` 的轻量 dict 版）。

收尾（char_decide／旧名 seed_admit）定下改用备选切法的列记在产物 `alt_cols`（`alt_select=admit`），
旧包记在 align_ref 的 `alt_cols`。这些列的格框要读 cell_shrink `char_index.alt_columns` 那份；
两份格号 slot/sub 同号，不能混在一张表里查。能用 cv `read_view`（产物仓）的地方用它，这里给只拿到
产物目录／单个 json 的读者用（审页裁图、排除名单改绑等）。
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from .products_io import decide_page_dir, layer_strict

DEFAULT_ALT_ID = "a1"


class AltCols(frozenset):
    """改用备选的列号集，带每列用哪一份备选 `ids`（{列: alt_id}，缺省 a1）。同 cv `products.alt_id.AltCols`：
    是 frozenset 的子类，按列号集用的读者（`c in cols`、`sorted`）不受影响。"""
    ids: dict

    def __new__(cls, cols=(), ids=None):
        self = super().__new__(cls, cols)
        self.ids = {int(c): ((ids or {}).get(c) or DEFAULT_ALT_ID) for c in self}
        return self


def alt_cols_map(raw) -> dict[int, str]:
    """收尾产物 `alt_cols` 的两种形状 → {列: alt_id}：旧形状 `[列]`（都读作 a1）、新形状 `{列: alt_id}`
    （cv #2402 第四步多备选挑路，落盘键是串）。也认 `AltCols`／cv 的 AltCols（带 `ids`）。空／None → {}。"""
    if not raw:
        return {}
    ids = getattr(raw, "ids", None)
    if isinstance(ids, dict):
        return {int(k): (v or DEFAULT_ALT_ID) for k, v in ids.items()}
    if isinstance(raw, dict):
        return {int(k): (v or DEFAULT_ALT_ID) for k, v in raw.items()}
    return {int(c): DEFAULT_ALT_ID for c in raw}


def alt_cols_of_raw(raw) -> AltCols:
    m = alt_cols_map(raw)
    return AltCols(m.keys(), m)


def pick_columns(ci: dict, alt_cols=(), want=()) -> list[dict]:
    """页内各列取哪一份切法：`alt_cols` 里的列（收尾定下改用备选切法）取 `alt_columns` 那份；
    其余列取主切法，但主切法里找不到 `want` 里本列的格号、备选那份有时也取备选（不知道 alt_cols 时兜底，
    如 char_decide 选了备选切法的 `2:19:11:12a`）。格号 slot/sub 两份同号，所以不能两份混在一个表里查。"""
    main = ci.get("columns") or []
    # 一列多份备选（cv row_segment `alt_k`）：按收尾 `alt_cols` 记的 alt_id 取那一份（旧形状 `[列]` 与没记的列取 a1；
    # 产物里没有 alt_id 的那份读作 a1）。不能按列号建表互相覆盖（cv #2376／#2402）
    want_id = alt_cols_map(alt_cols)
    alt: dict = {}
    for c in ci.get("alt_columns") or []:
        if (c.get("alt_id") or DEFAULT_ALT_ID) == want_id.get(c.get("col"), DEFAULT_ALT_ID):
            alt.setdefault(c.get("col"), c)
    if not alt:
        return main
    alt_cols = set(want_id)
    want_by_col: dict[int, set[str]] = defaultdict(set)
    for i in want or ():
        try:
            want_by_col[int(i.split(":")[2])].add(i)
        except (IndexError, ValueError):
            pass
    out = []
    for c in main:
        a = alt.get(c.get("col"))
        if a is not None:
            ids = {x.get("id") for x in c.get("chars", [])}
            aids = {x.get("id") for x in a.get("chars", [])}
            w = want_by_col.get(c.get("col"), set())
            if c.get("col") in alt_cols or (w - ids and (w - ids) <= aids):
                c = a
        out.append(c)
    seen = {c.get("col") for c in main}
    out += [a for k, a in alt.items() if k not in seen]   # 主切法没有的列
    return out


def page_alt_cols(root: Path | str, page: int) -> AltCols:
    """`root`（一册的产物目录，含 char_decide/ 或 seed_admit/、align_ref/）里这一页改用备选切法的列（带 `ids`＝各列用哪一份）；读不到为空。"""
    root = Path(root)
    for f, admit in ((decide_page_dir(root, None, f"p{page:04d}") / f"p{page:04d}.json", True), (root / "align_ref" / f"p{page:04d}.json", False)):
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict):
            continue
        try:
            d = layer_strict(raw) if admit else raw.get("align_ref", raw)
        except KeyError:
            d = raw
        got = alt_cols_of_raw(d.get("alt_cols"))
        if got:
            return got
    return AltCols()


def align_ref_alt(root: Path | str, name: str, ar: dict | None = None) -> dict:
    """`root`（一册产物目录）里页文件 `name`（p0012.json）的 align_ref 字典，改用备选切法的列换成 `alt_draft` 那份
    （`review.reasons.align_for_seed`）。读 `chars`／`coord` 按格号取参校字的读者一律过这里：备选列与主切同号不同格，
    直接读主切会取到邻格的字（脉经 3–6 册 12-10）。`ar` 给了就用它（已读好的 `align_ref` 内层字典）；读不到返回 {}。"""
    root = Path(root)
    if ar is None:
        try:
            raw = json.loads((root / "align_ref" / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        ar = raw.get("align_ref", raw) if isinstance(raw, dict) else {}
    cols = page_alt_cols(root, int(name[1:5]))
    if not cols:
        return ar
    return align_for_seed({"alt_cols": dict(cols.ids)}, ar) or ar


def store_align_ref(store, book: str, page: int):
    """ProductStore 版：读 `align_ref` 产物对象，改用备选切法的列换成备选那份（cv `with_alt_ref`）。读不到 → None。"""
    from ._cv import alt_cols_of, alt_ids_of, page_key, with_alt_ref
    ar = store.read(book, "align_ref", page_key(page), "align_ref")
    if ar is None:
        return None
    cols = alt_cols_of(book, page, store)
    return with_alt_ref(ar, cols, alt_ids_of(cols)) if cols else ar


def align_for_seed(seed: dict, align: dict | None) -> dict | None:
    """史記 `alt_cut`：准入改用备选切法的列（seed_admit `alt_cols`，退回 align_ref 的），格号与 align_ref 现役
    `chars`／`coord`（主切法）不对应，这些列改读 align_ref `alt_draft` 的坐标对位与对位字（有就读）、丢掉现役对位字。
    没有备选列就原样返回（殿本等不受影响）。"""
    if not align:
        return align
    # alt_cols 两种形状：[列]（都用 a1）、{列: alt_id}（cv #2402 第四步挑了 a2／a3，落盘键是串）
    ids = alt_cols_map(seed.get("alt_cols") or align.get("alt_cols"))
    if not ids:
        return align
    more = align.get("alt_more") or {}
    drafts = {aid: ((align.get("alt_draft") or {}) if aid == DEFAULT_ALT_ID else ((more.get(aid) or {}).get("draft") or {}))
              for aid in set(ids.values())}
    if not any(drafts.values()):
        return align
    cols = set(ids)
    col_of = lambda cid: int(cid.split(":")[2])
    out = dict(align)
    # 不分行参照（text）的草稿带备选那份的 8-gram 对位字（`alt_draft.chars`），一并换进来（同 cv `merge_alt`）；
    # 只删不补时这些列在不分行参照的书（脉经）上整理本字全空（MJ 12-10）
    out["chars"] = [c for c in align.get("chars", []) if col_of(c["id"]) not in cols] + \
                   [c for aid, d in sorted(drafts.items()) for c in d.get("chars") or []
                    if ids.get(col_of(c["id"])) == aid]
    out["coord"] = [c for c in align.get("coord") or [] if col_of(c["id"]) not in cols] + \
                   [c for aid, d in sorted(drafts.items()) for c in d.get("coord") or []
                    if ids.get(col_of(c["id"])) == aid]
    if align.get("cell_ref_kind"):       # 格级参校成因按主切法的格号写，备选列的格不适用（`gap_fill` 不认备选列；同 cv `_align_for_seed`）
        out["cell_ref_kind"] = {k: v for k, v in align["cell_ref_kind"].items() if col_of(k) not in cols}
    return out


def glyph_match_columns(gm_obj: dict, root: Path | str, page: int) -> list[dict]:
    """glyph_match 产物（``{"glyph_match": {...}}`` 或其内层）这一页要读的列：备选切法列取 ``alt_columns``（按 alt_id，缺省 a1），其余取 ``columns``。
    库首位／候选一律走这里；直接读 ``["glyph_match"]["columns"]`` 会在备选列上取到别格的（CV3 12-22，已在 pack／pending／text_crops／char_review 各犯一次，
    ``tests/test_no_direct_glyph_match_columns`` 守着）。``root``＝一册的产物目录。"""
    ci = (gm_obj or {}).get("glyph_match", gm_obj) or {}
    return pick_columns(ci, page_alt_cols(root, page))


def alt_product(book: str, ctx, kind_id: str, page: int):
    """本页产物，改用备选切法（alt_cut）的列换成备选那份：``ctx.product`` 给的是主切法，备选列里同号的 alt 格和主切法格不是同一格
    （脉经 4 有 35 列序列不同，三国志 01 有 5 列），按格 id 取邻字会取到别格的（CV4 12-22）。列号读收尾产物（char_decide／seed_admit 的
    ``alt_cols``，退回 align_ref），不是 ``AltView`` 那样只看 align_ref（``alt_select=admit`` 的册 align_ref 里没有）。"""
    from ._cv import alt_cols_of, alt_ids_of, alt_view_view
    obj = ctx.product(kind_id, page)
    try:
        cols = alt_cols_of(book, page, getattr(ctx, "store", None))
    except Exception:  # noqa: BLE001 —— 读不到收尾产物＝没有备选列（同没换列的页）
        cols = ()
    return alt_view_view(obj, kind_id, cols, alt_ids_of(cols)) if cols and obj is not None else obj


def alt_patch_key_of(book: str, ctx, page: int, col: int, slot: int, sub: str = "") -> str | None:
    """这格在备选列上时，字块图的备选键（``p0012c03s5alt``）；不在备选列／读不到收尾产物 → None（走主切法的键）。
    备选格网的 slot 与主切法同号不同格，用主切法键取图会取到别格（脉经 4 备选列待审卡重算追加 0，GM4 12-22）。"""
    from ._cv import alt_cols_of, alt_patch_key
    try:
        cols = alt_cols_of(book, page, getattr(ctx, "store", None))
    except Exception:  # noqa: BLE001 —— 读不到收尾产物＝没有备选列
        return None
    if not cols or int(col) not in cols:
        return None
    base = f"p{int(page):04d}c{int(col):02d}s{int(slot)}{sub or ''}"
    k = alt_patch_key(base, cols)
    return k if k != base else None


def page_alt_view(book: str, store, page: int):
    """这一页收尾改用备选切法的列（cv `alt_cols_of`，带 alt_id）；读不到当没有。给 `cell_patch_key` 一页算一次、整页格共用。"""
    from ._cv import alt_cols_of
    try:
        return alt_cols_of(book, int(page), store)
    except Exception:  # noqa: BLE001 —— 读不到收尾产物＝没有备选列
        return ()


def cell_patch_key(page: int, col: int, slot: int, sub: str = "", alt=()) -> str:
    """这格字块图的缓存键：格在备选切法列上（`alt`＝`page_alt_view` 的结果）用备选那份的键（``p0012c03s5alt``），否则主切法键。
    只拿格号拼 ``p{页}c{列}s{slot}{sub}`` 去取图，备选列上取到的是主切法同号的邻格（脉经 3／5 册，MJ 12-24）；
    凡是由格号**自己拼**字块键的地方都过这里。"""
    from ._cv import alt_patch_key
    base = f"p{int(page):04d}c{int(col):02d}s{int(slot)}{sub or ''}"
    return alt_patch_key(base, alt) if alt and int(col) in alt else base


def cell_shrink_columns(ci_obj: dict, root: Path | str, page: int) -> list[dict]:
    """cell_shrink 产物（``{"char_index": {...}}`` 或其内层）这一页要读的列：备选切法列取 ``alt_columns`` 那份（按 alt_id），
    其余取 ``columns``。按格号取字块键／框的读者一律过这里（同 `glyph_match_columns`）。``root``＝一册的产物目录。"""
    ci = (ci_obj or {}).get("char_index", ci_obj) or {}
    return pick_columns(ci, page_alt_cols(root, page))


class AltUnknown(Exception):
    """要按格号拼字块图名，却读不到这册的收尾产物（不知道哪些列是备选切法）：不出图，免得备选列上出错一格的图。"""


class PatchNamer:
    """格号 → 字块图文件名（备选切法列带 alt 后缀）。审页、快审页等**人看的图**用：图错一格，点选就判到隔壁的字上。

    ``products``＝产物根（含 ``<册>/char_decide|seed_admit|align_ref``）。没给、或这册没有产物目录 → ``AltUnknown``，
    调用方不出图并报出原因。页里没有收尾产物（没有 alt_cols）按没有备选列处理。每册每页只读一次。"""

    def __init__(self, products: Path | str | None):
        self.products = Path(products) if products else None
        self._pages: dict[tuple[str, int], object] = {}

    @classmethod
    def beside_cache(cls, cache: Path | str) -> "PatchNamer":
        """工作区 ``cache/`` 的同级 ``products/``（`<ws>/cache`、`<ws>/products`）；没有就是读不到。"""
        p = Path(cache).parent / "products"
        return cls(p if p.is_dir() else None)

    def key(self, cell_id: str) -> str:
        import re
        m = re.fullmatch(r"(.+?):(\d+):(\d+):(\d+)([ab]*)", str(cell_id))
        if not m:
            raise ValueError(f"格号不认识：{cell_id}")
        book, page, col, slot, sub = m[1], int(m[2]), int(m[3]), int(m[4]), m[5]
        if self.products is None:
            raise AltUnknown(f"没给产物目录（products），读不到 {book} 的收尾 alt_cols，不知道 {cell_id} 在不在备选切法列上")
        root = self.products / book
        if not root.is_dir():
            raise AltUnknown(f"产物目录 {root} 不存在，读不到 {book} 的收尾 alt_cols，不知道 {cell_id} 在不在备选切法列上")
        if (book, page) not in self._pages:
            self._pages[(book, page)] = page_alt_cols(root, page)
        alt = self._pages[(book, page)]
        return cell_patch_key(page, col, slot, sub, alt)

    def name(self, cell_id: str) -> str:
        return self.key(cell_id) + ".png"
