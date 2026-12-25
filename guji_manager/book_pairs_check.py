"""book_pairs.check：核对书配置字对在放行闸里都看得见。

从 book_pairs 拆出（import 环守卫）：check 要读 collect.context_pairs／carve_pairs_env，而 collect 本身读 book_pairs；
把 check 放在这个叶子模块里，book_pairs 就不再反指 collect，不把 book_pairs 拉进落定主环。"""
from __future__ import annotations

import os
from pathlib import Path

from .book_pairs import load


def check(data_dir: str | os.PathLike | None = None, book: str | None = None) -> tuple[list[str], list[str]]:
    """核对书配置里每个字对放行闸都看得见。返回 (错, 提示)；有错＝闸会漏拦／漏放。

    看得见＝``collect.context_pairs`` 的纯文意表、``collect.carve_pairs_env`` 的刻形表里都有这一对。
    tools 下按书名的 tsv 若有而书配置没有，提示（以书配置为准，tsv 只作读不到配置时的缺省）。"""
    from . import collect as C
    bp = load(data_dir)
    errs = list(bp.errors)
    notes: list[str] = []
    if not bp.found:
        notes.append("没读到书配置（config/book_defaults.yaml、books/*.yaml）：放行闸只剩 tools 下的缺省表。在书的工作区里跑，或设 GUJI_BOOK_CONFIG_DIR")
        return errs, notes
    old = os.environ.get("GUJI_BOOK_CONFIG_DIR")
    if data_dir:
        os.environ["GUJI_BOOK_CONFIG_DIR"] = str(data_dir)
    try:
        cp, cv = C.context_pairs(book), C.carve_pairs_env(book)
    finally:
        if data_dir:
            if old is None:
                os.environ.pop("GUJI_BOOK_CONFIG_DIR", None)
            else:
                os.environ["GUJI_BOOK_CONFIG_DIR"] = old
    for a, b in bp.pure_list:
        if b not in cp.get(a, ()):
            errs.append(f"pure_meaning_pairs「{a}{b}」放行闸（context_pairs）看不见")
    for pair, _ in bp.carved_list:
        cs = list(pair)
        for i, a in enumerate(cs):
            for b in cs[i + 1:]:
                if b not in cv.get(a, ()):
                    errs.append(f"ref_carved_pairs「{a}{b}」放行闸（carve_pairs_env）看不见")
    if book:
        for kind, mod, have in (("context_pairs", "context_pairs", bp.pure), ("carve_pairs", "carve_pairs", bp.carve)):
            from . import ai_hold_dir as _ahd
            try:
                f = _ahd.resolve(Path(__file__).resolve().parents[1] / "tools" / "dianjiao" / kind / f"{book}.tsv")
            except _ahd.TablesUnavailable:
                notes.append(f"tools/dianjiao/{kind}/{book}.tsv 读不到（安装包里没有），这项对照没做")
                continue
            if not f.exists():
                continue
            import csv
            with open(f, encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh, delimiter="\t"):
                    a, b = (r.get("a") or "").strip(), (r.get("b") or "").strip()
                    if a and b and b not in have.get(a, ()):
                        notes.append(f"tools/dianjiao/{kind}/{book}.tsv 有「{a}{b}」，书配置没有（以书配置为准；要么补进书配置，要么删 tsv 行）")
    return errs, notes
