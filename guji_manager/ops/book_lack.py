"""书文缺字页（GM 12-29）：切分里认出了字、书文那个位置却没有任何格。

身份账跟现行 main 包走；标了 main 之后书文没换包（或后来只按页单换了别的页），新切出来的字就一直进不了书文
（12-28 查：后汉书 8 册 119 页每列末尾两三行字整个缺着，换过两次包都没带上这页）。只比格号分不出来：格号不一样也可能是
包切错（三国志 13 册 205 页整页多出一个抬头位，书文才对）。这里只认「有字、书里没格」这一种，用账（框＋字）和书文
cord（框）就能算，不取页图。抽看 219 页：书文漏字的 18 页认出 14 页，只差格号的 94 页报 2 页，包切错的 17 页报 1 页。

- ``lack``：缺字格。账里这格认出了字，书文本页所有格框盖住它不到三成，这个 u 书文本页也没有。
- ``frame``：页框整体对不上（书文框有一半以上在账里找不到同一个位置）：两边不是同一张页图，不能按框比。
- ``nobox``：账现行行没存框（改号、认领书文写的行），判不了。

只读、只报；报出来的页先看图再换包。
"""
from __future__ import annotations

import json
import sys

#: 多半是版框线、空位认出来的，不当缺字
NOT_TEXT = frozenset("□〓▣一二丨")
COVER_MIN = 0.3
FRAME_IOU = 0.4


def _inter(a, b) -> float:
    return max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))


def _iou(a, b) -> float:
    i = _inter(a, b)
    u = a[2] * a[3] + b[2] * b[3] - i
    return i / u if u else 0.0


def _covered(box, boxes) -> float:
    area = box[2] * box[3]
    return sum(_inter(box, c) for c in boxes) / area if area else 1.0


def check_page(line: dict, cord_page: dict | None, book_us: set[int]) -> tuple[str, list[tuple[str, str]]] | None:
    """一页的判定：``None``＝没问题；``(kind, [(格号, 字)])``。``line``＝账该页现行行。"""
    chars = line.get("chars") or {}
    want = {a: c for a, c in chars.items() if c and c not in NOT_TEXT and (line.get("map") or {}).get(a) not in book_us}
    if not want:
        return None
    boxes = line.get("boxes") or {}
    if not boxes:
        return "nobox", []
    bt = [c["box"] for c in (cord_page or {}).get("cells") or [] if c.get("box")]
    if len(bt) >= 10:
        mine = list(boxes.values())
        hit = sum(1 for b in bt if any(_iou(b, m) >= FRAME_IOU for m in mine))
        if hit < len(bt) * 0.5:
            return "frame", []
    miss = [(a, c) for a, c in want.items() if a in boxes and _covered(boxes[a], bt) < COVER_MIN]
    return ("lack", miss) if miss else None


def current_lines(led) -> dict[int, dict]:
    """账各页现行行（别名行不算）。"""
    from ..uid.ledger import is_view
    out: dict[int, dict] = {}
    for d in led.lines:
        if d.get("page") is not None and d.get("map") and not is_view(d):
            out[int(d["page"])] = d
    return out


def check_vol(led, char: dict, cord: dict, skip: set[int] | frozenset[int] = frozenset()) -> list[dict]:
    """一册：[{page, kind, n, eg}]，按页号排。``skip``＝册配置 text_skip_pages（本就不出正文）。"""
    cords = {int(p["page"]): p for p in cord.get("pages") or []}
    us: dict[int, set[int]] = {}
    for p in char.get("pages") or []:
        us[int(p["page"])] = {x["u"] for col in p.get("columns") or [] for x in col.get("cells") or [] if isinstance(x.get("u"), int)}
    out = []
    for pg, line in sorted(current_lines(led).items()):
        if pg in skip:
            continue
        r = check_page(line, cords.get(pg), us.get(pg, set()))
        if r:
            kind, miss = r
            out.append({"page": pg, "kind": kind, "n": len(miss), "eg": [f"{a.split(':', 1)[-1]}{c}" for a, c in miss[:6]]})
    return out


def fetch_book(bid: str, vol: str, kind: str, branch: str) -> dict | None:
    """book-text 一册的 ``<册>.<kind>.json``（raw）；两种章号写法都试；404 返回 None，网络失败抛 BookTextUnreadable。"""
    from ..online_lists import book_text_dir
    from ..uid import booktext as BT
    d = f"{book_text_dir('', bid).lstrip('/')}/default"
    base = f"https://raw.githubusercontent.com/open-guji/book-text/{branch}"
    for c in BT.chapter_names(vol):
        raw = BT._fetch(f"{d}/{c}.{kind}.json", base=base, strict=True)
        if raw is not None:
            return json.loads(raw)
    return None


def after_promote(book: str, ws: str | None) -> list[dict]:
    """标 main 入账之后当场看一眼：这册书文缺不缺新切分认出的字。取 book-text dev 分支（换包提交在 dev），
    缺字／对不上就打出页号和下一步命令；不写任何东西，读不到只提示一行、不挡标 main。待办以每日看板的页清单为准（每天重算）。"""
    from ..online_lists import ident
    from ..uid.ledger import Ledger
    try:
        bid, ch = ident(book, ws)
        if not (bid and ch):
            return []
        led = Ledger.load(book)
        char = fetch_book(bid, ch, "char", "dev")
        cord = fetch_book(bid, ch, "cord", "dev")
        if not (led.exists and char and cord):
            return []
        rows = check_vol(led, char, cord, _skip(book))
    except (Exception, SystemExit) as e:  # noqa: BLE001 —— 只报，不挡
        print(f"⚠ 书文缺字检查没跑成（{book}）：{type(e).__name__}: {e}", file=sys.stderr)
        return []
    lack = [r for r in rows if r["kind"] == "lack"]
    frame = [r["page"] for r in rows if r["kind"] == "frame"]
    if lack:
        print(f"⚠ 书文缺字（{book}）：新 main 包认出了字、书文没有格：{len(lack)} 页 {sum(r['n'] for r in lack)} 字，页 "
              f"{','.join(str(r['page']) for r in lack[:30])}{'…' if len(lack) > 30 else ''}。先看图：书文漏字就带上这些页换包，"
              "包切错就改切分重标 main。", file=sys.stderr)
    if frame:
        print(f"⚠ 书文页框对不上（{book}，多半页图版本不同）：页 {','.join(map(str, frame[:30]))}", file=sys.stderr)
    return rows


def _skip(book: str) -> set[int]:
    try:
        from ..text_skip import skip_pages
        return set(skip_pages(book))
    except (Exception, SystemExit):  # noqa: BLE001
        return set()
