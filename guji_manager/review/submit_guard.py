"""「这张卡在网站上交得上吗」：和网站同一规则核卡的（格号, u）与发布的书文 ``char.json``（GM 12-28）。

网站（kaiyuanguji-web ``lib/proofing.ts`` 的 ``cutConflict``，PR #1461 之后）在用户提交时拿卡的格号去书文里找：
同格号的 u 不同、或格号不在而 u 在别的格号上，就报「字格编号与框不是同一次切分的」，用户交不上。
夹注整格后来拆成半格（卡 ``225:1:2``、书文 ``225:1:2a``/``2b`` 上是同一个 u）放行。
12-28 全库 44,772 张开着的卡里 435 张交不上（三国志 210、后汉书 149、汉书 76），多数是账已进新切分、这页书文没换包。

这里的判法必须和网站一致：网站改了 ``cutConflict``／``readingOrder``，这里跟着改（``tests/test_pending_submit_guard.py``）。
``pending add`` 拒挂、``pending reconcile`` 报数、``pending submit-check`` 全库清点三处共用。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

WAIVE = "unsubmittable_ok"
SAME_CELL = "同格号u不同"
OTHER_CELL = "u在别的格号"

_CELL = re.compile(r"^\d+:\d+:-?\d+[a-z]?(?:\.[1-9])?$")


def _is_u(u) -> bool:
    return isinstance(u, int) and not isinstance(u, bool) and u > 0


def bare(cell: str) -> str:
    """``vol38:66:4:5``／``38:66:4:5``／``册|66:4:5`` → ``66:4:5``。"""
    s = str(cell).split("|", 1)[-1].strip()
    return s.split(":", 1)[1] if s.count(":") == 3 else s


def reading_order(doc: dict) -> list[tuple[str, int | None]]:
    """char.json → [(格号, u)]，顺序同网站 ``readingOrder``。"""
    out: list[tuple[str, int | None]] = []
    pages = doc.get("pages") if isinstance(doc, dict) else None
    for p in sorted([p for p in pages or [] if isinstance(p, dict)], key=lambda p: p.get("page") or 0):
        cols = [c for c in p.get("columns") or [] if isinstance(c, dict)]
        if not any(c.get("kind") == "table" for c in cols):
            cols = sorted(cols, key=lambda c: c.get("col") or 0)
        for col in cols:
            for x in col.get("cells") or []:
                if isinstance(x, dict) and isinstance(x.get("a"), str) and _CELL.match(x["a"]):
                    out.append((x["a"], x["u"] if _is_u(x.get("u")) else None))
    return out


class Book:
    """一册书文的查询表。"""

    def __init__(self, order: list[tuple[str, int | None]]):
        self.pos: dict[str, int | None] = dict(order)
        self.at: dict[int, list[str]] = {}
        for a, u in order:
            if u is not None:
                self.at.setdefault(u, []).append(a)

    def refusal(self, cell: str, u) -> str | None:
        """网站会不会拒：None＝交得上。"""
        if not _is_u(u) or not self.pos:
            return None
        cell = bare(cell)
        if cell in self.pos:
            have = self.pos[cell]
            return SAME_CELL if have is not None and have != u else None
        at = self.at.get(u) or []
        if f"{cell}a" in at or f"{cell}b" in at:
            return None
        return OTHER_CELL if at else None

    def describe(self, cell: str, u) -> str:
        """给人看的一句：书文里这格是谁、这个 u 在哪。"""
        cell = bare(cell)
        here = self.pos.get(cell, "没有这格") if cell in self.pos else "没有这格"
        where = "、".join(self.at.get(u) or []) or "不在书文里"
        return f"{cell} 卡上 u{u}；书文 {cell} 的 u={here}，u{u} {where}"


def char_doc(repo, text_id: str, chapter: str, *, local_fallback: bool = True) -> dict | None:
    """发布口径的 char.json：先读 ``origin/dev``，读不到再读检出里的文件；册号 1／01／001 三种写法都试。读不到 None。"""
    repo = repo or os.environ.get("GUJI_BOOK_TEXT")
    if not repo:
        return None
    ch = str(chapter)
    names = [ch]
    if ch.isdigit():
        names += [ch.lstrip("0") or "0", f"{int(ch):02d}", f"{int(ch):03d}"]
    rel_dir = f"Book/{text_id[-3]}/{text_id[-2]}/{text_id[-1]}/{text_id}/default"
    names = list(dict.fromkeys(names))
    for nm in names:
        r = subprocess.run(["git", "-C", str(repo), "show", f"refs/remotes/origin/dev:{rel_dir}/{nm}.char.json"],
                           capture_output=True)
        if r.returncode == 0:
            try:
                return json.loads(r.stdout)
            except ValueError:
                return None
    for nm in names if local_fallback else []:
        f = Path(repo) / rel_dir / f"{nm}.char.json"
        if f.is_file():
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
    return None


def load(repo, text_id: str, chapter: str) -> Book | None:
    """读不到书文返回 None（调用方要把「没核」说出来，不能当成都交得上）。"""
    doc = char_doc(repo, text_id, chapter)
    return None if doc is None else Book(reading_order(doc))


def check(book: Book, cards) -> list[dict]:
    """``cards``：[{id, cell, u, …}] → 交不上的那些，带 ``kind``／``detail``。"""
    out = []
    for c in cards:
        k = book.refusal(c.get("cell") or "", c.get("u"))
        if k:
            out.append({**c, "kind": k, "detail": book.describe(c["cell"], c["u"])})
    return out


def why_blocked(repo, text_id: str, chapter: str, refs, us: dict, norm) -> list[str]:
    """``pending add`` 用：这几格里挂上去也交不上的，每格一句。读不到书文只提示、返回空。"""
    b = load(repo, text_id, chapter)
    if b is None:
        print(f"⚠ 读不到书文 {text_id}/{chapter}（配 --book-text／GUJI_BOOK_TEXT）：这次没核网站交不交得上", file=sys.stderr)
        return []
    out = []
    for r in refs:
        cell = norm(r)
        u = us.get(cell)
        if b.refusal(cell, u):
            out.append(b.describe(cell, u))
    return out
