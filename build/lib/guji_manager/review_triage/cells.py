"""格号解析与「哪些格不进快审」。

格号 `<册>:<页>:<列>:<格>`，格可带 a/b（双行小注右/左半），如 `02:122:4:11b`。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

COL_LEN = 21          # 史記文淵閣本每列 21 字；别的书按版式改（或传每列实际格数）


@dataclass(frozen=True)
class CellId:
    book: str
    page: int
    col: int
    slot: int
    half: str          # "" | "a" | "b"

    @classmethod
    def parse(cls, cid: str) -> "CellId":
        b, p, c, s = cid.split(":")
        m = re.fullmatch(r"(\d+)([ab]{0,2})", s)
        if not m:
            raise ValueError(f"格号不认识：{cid}")
        return cls(b, int(p), int(c), int(m.group(1)), m.group(2))

    @property
    def patch_name(self) -> str:
        """同 cv `scripts/char_review_sheet.py::patch_name`。"""
        return f"p{self.page:04d}c{self.col:02d}s{self.slot}{self.half}.png"

    @property
    def page_key(self) -> str:
        return f"{self.book}:{self.page}"


def skip_reason(cid: str, col_len: int | None = COL_LEN) -> str | None:
    """不进快审的原因；None＝要进。col_len=None 时不判列尾（列长不定的书，传每列实际格数更准）。"""
    c = CellId.parse(cid)
    if c.half:
        return "jiazhu"
    if c.slot == 1:
        return "col_head"
    if col_len is not None and c.slot >= col_len:
        return "col_tail"
    return None


def patch_path(root: Path, cid: str, layout: str = "cache", namer=None) -> Path:
    """裁图路径。layout="cache"：工作区 `cache/<册>/char_patch/<名>`；"flat"：`<root>/<册>/<名>`（导出的 patches.tar）。
    ``namer``（alt_cut.PatchNamer）给了就认备选切法列（带 alt 后缀的图名，读不到产物抛 AltUnknown）；人看的图一律要给。"""
    c = CellId.parse(cid)
    name = namer.name(cid) if namer is not None else c.patch_name
    if layout == "cache":
        return root / c.book / "char_patch" / name
    return root / c.book / name


def namer_for(root: Path, layout: str, products=None, check: bool = True):
    """人看的图用的取名器：``products`` 给了用它；layout="cache" 取 root 同级的 products/；layout="flat"（导出的图块包）没法推，
    必须给 ``--products``，不然 AltUnknown（不出图）。``check=False`` 明确不查备选列（只给测试用）。"""
    if not check:
        return None
    from ..alt_cut import AltUnknown, PatchNamer
    if products:
        return PatchNamer(products)
    if layout == "cache":
        return PatchNamer.beside_cache(root)
    raise AltUnknown("导出的图块包（flat）读不到收尾 alt_cols：请给 --products（产物根），不然备选切法列会出错一格的图")
