"""入账字对照闸（GM2 12-25，后汉书换图页 u 绑错 18 页的根因补闸）。

12-14／15 换图重裁的包首次入账（或接号）时，book-text 的框是旧图坐标、新切分是新图坐标，按框 IoU 就近认号会把 u 绑到邻格
（11:201 全页 183／197 错、30:123 102／139 错）；当时没有任何「号上的字 == 格上的字」核对。这里补：一页入账行里，
每个**接了旧号**的格，旧字（book-text 的字）与新切分认出的字都是真字时对一下，不一致的占比 ≥ ``FRAC``（5%）且条数 ≥ ``MIN_BAD`` 就判整页错绑，
整次不入账（``CharMismatch``，列页号和样例），不许就近绑。正常页重认字差异 ≤2%（后汉书 11、30 共 406 页回放 0 误拦）；错绑页 7%–97%。
放行：``GUJI_UID_CHAR_GATE=0`` 全关；``GUJI_UID_CHAR_OK=<页,页>`` ＋ ``GUJI_UID_CHAR_WHY=<理由>`` 点名页放行（核过图的）。
"""
from __future__ import annotations

import os

FRAC = 0.05
MIN_BAD = 6
MIN_CMP = 10
_BLANK = ("", "□", "〓")


class CharMismatch(SystemExit):
    def __init__(self, book: str, pages: dict):
        self.pages = dict(pages)
        lst = "；".join(f"第 {p} 页 {n} 格里 {b} 格字对不上（{', '.join(s[:3])}）" for p, (b, n, s) in sorted(pages.items())[:12])
        super().__init__(f"✗ {book}：{len(pages)} 页入账后「号上的旧字」与「格上新认的字」对不上（疑似换图后按框就近绑到邻格）：{lst}。"
                         "这些页没入账。先核两张页图的平移（--shift／--shift-revs），按平移后再配；核过图确实无误才设 "
                         "GUJI_UID_CHAR_OK=<页,页> 并同时设 GUJI_UID_CHAR_WHY=<理由>（只放点名页）")


def page_mismatch(line: dict, cut, text_by_u: dict, fresh_u: set[int] | None = None) -> tuple[int, int, list[str]]:
    """返回 (不一致数, 可比数, 样例)。只比接了旧号（不在 fresh_u）、旧字与新字都是真字的格。"""
    fresh_u = fresh_u or set()
    newc = {c.id: c.c for c in cut.cells}
    bad, n, ex = 0, 0, []
    for k, u in (line.get("map") or {}).items():
        u = int(u)
        if u in fresh_u:
            continue
        old, new = text_by_u.get(u), newc.get(k)
        if not old or not new or old in _BLANK or new in _BLANK:
            continue
        n += 1
        if old != new:
            bad += 1
            if len(ex) < 3:
                ex.append(f"{k} u{u} 旧{old}新{new}")
    return bad, n, ex


def bad_page(line: dict, cut, text_by_u: dict) -> tuple[int, int, list[str]] | None:
    if os.environ.get("GUJI_UID_CHAR_GATE") == "0" or not text_by_u:
        return None
    fresh = {int(x["u"]) for x in (line.get("lineage") or []) if x.get("new") and "u" in x}
    bad, n, ex = page_mismatch(line, cut, text_by_u, fresh)
    if n >= MIN_CMP and bad >= MIN_BAD and bad / n >= FRAC:
        ok = {p.strip() for p in os.environ.get("GUJI_UID_CHAR_OK", "").split(",") if p.strip()}
        if str(line.get("page")) in ok and os.environ.get("GUJI_UID_CHAR_WHY"):
            return None
        return bad, n, ex
    return None
