# -*- coding: utf-8 -*-
"""叠格（char v0.8）：一个 CV 格里上下叠写的两个字（殿本《康熙字典》字头圈里的「十五」等），导出成 `.1/.2` 两格。

CV 的圈内读字（`cell_shrink.frame_detect.ring_read`，缺省关）把读数记在字块的 `in_frame["ring"]`：
`{text, value, score, margin, alts, split}`；`text` 是圈内全文，两字叠写时 `split` 是上下两字分界占字块高的比例。
本模块只读这条记录，把它变成「哪个格要拆成几个叠格、各自的框与字」，供三处共用，免得各算各的：

- `uid/source.from_products`：入账时用拆开的格（各得 u，旧的整圈 u 由 match 的「拆」继承）；
- `formats/guji_page_cv.from_cv_products`：导出 guji-page 时写成两个字（格号 `…:5.1`、`…:5.2`）；
- `annotation_export`：圈的标注锚点。

没开圈内读字的册产物里没有 `ring` → 本模块恒返回空，三处行为不变。只拆**叠写**（读出两字），单字圈（二…十、增）不动格。
"""
from __future__ import annotations

from dataclasses import dataclass

#: 叠格最多几层（spec 02：后缀 `.1`–`.9`）
MAX_STACK = 9
#: 读数把握不够：margin 低于它的叠写仍拆，但导出标待审
LOW_MARGIN = 0.1


@dataclass(frozen=True)
class Stack:
    cell: str                      # CV 格 id（册:页:列:格[ab]），被拆的那一格
    glyphs: tuple[str, ...]        # 自上而下各字
    split: float                   # 分界占字块高的比例
    box: tuple[int, int, int, int] | None      # 字块整框 [x, y, w, h]（cord 空间）
    score: float
    margin: float
    alts: tuple[tuple[str, float], ...]

    @property
    def unsure(self) -> bool:
        return self.margin < LOW_MARGIN

    def ids(self) -> list[str]:
        """叠格的 CV 格 id：`册:页:列:格.1`…"""
        return [f"{self.cell}.{k}" for k in range(1, len(self.glyphs) + 1)]

    def boxes(self) -> list[list[int] | None]:
        """整框按 split 切成上下两框（两字；超过两层按等分）。"""
        if self.box is None:
            return [None] * len(self.glyphs)
        x, y, w, h = self.box
        n = len(self.glyphs)
        cuts = [0.0, self.split, 1.0] if n == 2 else [i / n for i in range(n + 1)]
        out = []
        for a, b in zip(cuts, cuts[1:]):
            y0, y1 = y + round(h * a), y + round(h * b)
            out.append([x, y0, w, max(1, y1 - y0)])
        return out


def stacks_of(chars, W: int | None) -> dict[str, Stack]:
    """cell_shrink 的 char_index 视图（`.columns[].chars[]`）→ {格 id: Stack}；只收叠写。"""
    from .formats.guji_page import tr_bbox_to_xywh
    out: dict[str, Stack] = {}
    if chars is None:
        return out
    for col in chars.columns:
        for ch in col.chars:
            fr = getattr(ch, "in_frame", None)
            ring = (fr or {}).get("ring") if isinstance(fr, dict) else None
            if not ring:
                continue
            text = ring.get("text") or ""
            if not (2 <= len(text) <= MAX_STACK) or ring.get("split") is None:
                continue
            box = tuple(tr_bbox_to_xywh(ch.bbox_page, W)) if (W and ch.bbox_page is not None) else None
            out[ch.id] = Stack(ch.id, tuple(text), float(ring["split"]), box, float(ring.get("score") or 0.0),
                               float(ring.get("margin") or 0.0),
                               tuple((str(a[0]), float(a[1])) for a in ring.get("alts") or []))
    return out


def page_stacks(store, book: str, page: int, W: int | None = None) -> dict[str, Stack]:
    """一页的叠写表；没有字块产物、或没开圈内读字 → 空。"""
    from ._cv import steps as _steps  # noqa: F401 —— 注册各步的产物种类（读 char_index 视图要用）
    from ._cv import Borders, page_key, read_view
    key = page_key(page)
    chars = read_view(store, book, "cell_shrink", key, "char_index")
    if chars is None:
        return {}
    if W is None:
        bd = store.read_raw(book, "border_detect", key)
        W = Borders.model_validate(bd["borders"]).width if bd else None
    return stacks_of(chars, W)


_KID = __import__("re").compile(r"^\d+:\d+:\d+:\d+(?:[ab]{1,2})?\.[1-9]$")


@dataclass(frozen=True)
class StackRuling:
    char: str          # 这一层确认的字（单字）
    level: str         # human／ai／reader …（决定表 level 列）
    source: str        # vision／console／web_vote …
    ts: str
    batch: str


def _rank(r: "StackRuling") -> int:
    return 1 if r.level in ("human", "reader") else 0


def stack_rulings(book: str, feedback_root=None, files=None) -> dict[str, StackRuling]:
    """决定表里落在叠格号（`册:页:列:格.n`）上的最终 confirm：`{叠格 cv_id: StackRuling}`，后到覆盖（按 ts）。

    cv 的包里只有整格，没有 `.n` 格，所以 `.n` 的人裁／看图确认 cv 不认；导出叠格时由这里补读，
    有就用它的字、不再用圈读数（圈读数可能错，如十九读成十八）。没有 `.n` 行 → 空表，导出行为不变。
    只认单字 confirm（`value` 一个字）；`not_a_char` 等否决不算。"""
    from ._cv import decision_rows as D
    from ._cv import feedback_root as _fr
    root = feedback_root or _fr()
    out: dict[str, StackRuling] = {}
    for f in (D.decision_files(root) if files is None else files):
        for r in D._read_rows(f):
            k = r.get("cell_key") or ""
            if r.get("book") != book or r.get("kind") != "confirm" or not _KID.match(k):
                continue
            v = str(r.get("value") or "")
            if len(v) != 1:      # 单字（含增补平面一个码位）
                continue
            old = out.get(k)
            cur = StackRuling(v, str(r.get("level") or ""), str(r.get("source") or ""), str(r.get("ts") or ""), str(r.get("batch") or ""))
            if old is None or (_rank(cur), cur.ts) >= (_rank(old), old.ts):     # 人（含网站读者票＝用户本人）高于 AI 看图；同级后到覆盖
                out[k] = cur
    return out
