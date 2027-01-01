"""字格永久编号 u 的身份账（CV0「字格永久编号 u」T1，2026-11-24）。

- ``ledger``：账文件 ``<feedback>/uid/<册>.jsonl`` 的读写与自洽核对；
- ``match``：一页两份切分之间的 u 继承（IoU → 中心距 → 拆 → 并 → 字序列 → 新号／消失）；
- ``source``：一页的切分从 cv 产物或 book-text char＋cord 取；
- 本模块：``advance``（切字后入账）、``init_from_book_text``（用现行文本重建账）；
- 命令 ``guji uid advance|init|show|verify``（``cli``）。

格式与口径：``doc/参考/字格身份账.md``；对外格式（char 的 ``u``、``u_max``、``u_retired``）：guji-format spec 02 §4.10。
"""
from __future__ import annotations

import os
import re
from collections import Counter
from collections.abc import Iterable

from .ledger import _CELL, Ledger, UidMissing, ledger_path, make_line, parse_cell, verify  # noqa: F401
from .names import canon_book  # noqa: F401
from .match import Cell, PageMatch, fresh, match_page, xywh_to_box  # noqa: F401
from .source import PageCut


class _Counter:
    def __init__(self, start: int):
        self.n = start

    def __call__(self) -> int:
        self.n += 1
        return self.n


class StrictShiftPinsFail(SystemExit):
    """严格模式：跳过的平移页上有带 u 不带框的钉。退出码 4（执行机 runner 认它：char_decide 前停下、存上游包、单标失败）。"""

    def __init__(self, msg: str, pages: list[int], pins: list[dict]):
        import sys as _sys
        print(msg, file=_sys.stderr)
        print(f"✗ 退出码 4：严格模式停，平移页 {sorted(int(p) for p in pages)}，带 u 不带框的钉 {sorted({x['key'] for x in pins})}", file=_sys.stderr)
        super().__init__(4)
        self.msg, self.pages, self.pins = msg, list(pages), list(pins)


class ShiftSuspect(SystemExit):
    """整页旧框与新切分系统性平移（拆页重拆换了图）却没给平移表：停，不入账。"""

    def __init__(self, book: str, pages: dict):
        lst = "；".join(f"第 {p} 页 dx≈{dx} dy≈{dy}" for p, (dx, dy) in sorted(pages.items())[:12])
        super().__init__(f"✗ {book}：{len(pages)} 页的旧账框与新切分整体平移了（大批格对不上、平移后对得上）：{lst}。"
                         "这是拆页重拆换了页图的迹象，直接入账会让格丢号、裁定掉绑；请补 --shift <平移表.tsv>（册 页 dx dy，"
                         "或 CV0 的已换页表）再跑。整页真重切了就用 --force")


def _prev_cells(line: dict) -> tuple[list[Cell], dict[str, int]]:
    boxes = line.get("boxes") or {}
    chars = line.get("chars") or {}
    cells = [Cell(k, xywh_to_box(boxes.get(k)), chars.get(k)) for k in line["map"]]
    return cells, {k: int(v) for k, v in line["map"].items()}


def _cut_part(sha: str | None) -> str | None:
    """cells_sha 的切分部分（「+」前，含 ``@alt``）：同一份 Step3 切分、只是字块重跑时这部分不变。"""
    return sha.split("+", 1)[0] if sha else None


def _base_line(led: Ledger, page: int, cut_sha: str | None) -> tuple[dict | None, list[dict]]:
    """对照底：该页最后一个切分部分与本次不同的行，以及它之后、切分部分与本次相同的那几行（同一份切分先前入过的）。

    同一份 Step3 切分可能连着入账几次（12-02 脉经第 2 册 p17：pipeline 末尾钩子、9 秒后推包又一次，只是字块戳不同）。
    后一次要和上一份**不同的**切分对照，不拿前一次自己写的行当底：前一次若入错（字块没重跑、框张冠李戴），以它为底会把错固化，
    还会给没动的格再发新号。"""
    from .ledger import is_view
    rows = [d for d in led.lines if int(d["page"]) == int(page) and not is_view(d)]
    part = _cut_part(cut_sha)
    same: list[dict] = []
    while rows and part and _cut_part(rows[-1].get("cells_sha")) == part:
        same.insert(0, rows.pop())
    return (rows[-1] if rows else None), same


_SAME_CACHE: dict = {}


def _book_same(book: str):
    """本书码位归一表的「同字」比较（拆半裁定比字用）；读不到就按字面（charnorm 永不抛错）。"""
    if book not in _SAME_CACHE:
        from ..charnorm import load_norm
        _SAME_CACHE[book] = load_norm(book).same
    return _SAME_CACHE[book]


def _with_text(prev: list[Cell], pu: dict[str, int], text_by_u: dict | None, ruling_by_u: dict | None) -> list[Cell]:
    """旧格补字：账行没记字的，取 book-text 那个 u 的字（c）和该 u 现行裁定字（r）。以前 c／r 一直是空的，并号闸（merge_conflict）读不到字、从来没触发过（12-24）。"""
    if not text_by_u and not ruling_by_u:
        return prev
    out = []
    for c in prev:
        u = pu.get(c.id)
        t = (text_by_u or {}).get(u)
        r = (ruling_by_u or {}).get(u)
        out.append(Cell(c.id, c.box, c.c if c.c else (t or c.c), r[0] if r else c.r))
    return out


_LEVEL_RANK = {"human": 3, "reader": 2, "ai": 1}


_RULINGS_STATUS: dict[str, str] = {}


def _rulings_by_u(book: str) -> dict[int, tuple[str, str]]:
    """{u: (裁定字, level)}：中心库该册现行点字决定（人裁 > 读者票 > AI，同级取最新）。取不到（没令牌、没工作区、网络）返回空，只在 stderr 提一句。
    GUJI_UID_RULINGS=0 关。并号闸（match.merge_conflict／merge_notes）靠它认出「旧格已有裁定」。"""
    if os.environ.get("GUJI_UID_RULINGS", "") == "0":
        _RULINGS_STATUS[book] = "没比：GUJI_UID_RULINGS=0"
        return {}
    if not os.environ.get("GUJI_DATA_TOKEN"):
        _RULINGS_STATUS[book] = "没比：没有 GUJI_DATA_TOKEN，没读中心库裁定"
        return {}
    import sys as _sys
    try:
        from ..decisions_client import DecisionsClient
        from .archive import ws_id
        ws = ws_id()
        best: dict[int, tuple[int, str, str, str]] = {}
        n_rows = 0
        for d in DecisionsClient().iter_book(ws, str(book)):          # 1／01／001 各写法都认（001 曾被 lstrip 成 1，读到 0 条，GM2 12-27）
            n_rows += 1
            v, u = d.get("value"), d.get("u")
            if u is None or not v or len(v) != 1 or d.get("kind") not in ("confirm", "set", "char", "pick"):
                continue
            lv = d.get("level") or ""
            key = (_LEVEL_RANK.get(lv, 0), d.get("ts") or "")
            if int(u) not in best or key > best[int(u)][:2]:
                best[int(u)] = (key[0], key[1], v, lv)
        _RULINGS_STATUS[book] = f"已比：读到 {len(best)} 个 u 的现行裁定（{n_rows} 行决定）"
        if n_rows == 0:
            print(f"⚠ {book}：中心库按各种册名写法都读到 0 行决定，并号闸看不到裁定；该册确有裁定的话是册名对不上，先查", file=_sys.stderr)
        return {u: (b[2], b[3]) for u, b in best.items() if b[0] > 0}
    except Exception as e:  # noqa: BLE001
        _RULINGS_STATUS[book] = f"没比：读中心库裁定失败（{type(e).__name__}）"
        print(f"⚠ {book}：读不到中心库裁定（{type(e).__name__}），并号闸只看书文字", file=_sys.stderr)
        return {}


def _carry_table_cells(last: dict | None, cut: PageCut, m: PageMatch) -> list[str]:
    """12-28 史記 08–14 表格格补账后：表格格（col≥100000）由 ops.table_land 落书文，不在 cv 切分产物里。账里（上一行）有这些格而
    这份切分没有时，原样带进新行、不记 gone（否则下一次 advance／uidsync 把表格号全退掉，换包再删格）。返回带过去的格号。"""
    if not last:
        return []
    from ..table_cols import cell_col, is_table_col
    have = {c.id for c in cut.cells}
    kept: list[str] = []
    for k, v in (last.get("map") or {}).items():
        col = cell_col(k)
        if col is None or not is_table_col(col) or k in have or k in m.map:
            continue
        u = int(v)
        m.map[k] = u
        m.lineage[:] = [x for x in m.lineage if not (int(x["u"]) == u and (x.get("gone") or "into" in x))]
        if m.via.get("gone"):
            m.via["gone"] -= 1
        m.via["table_kept"] += 1
        kept.append(k)
    return kept


def have_ids(cut: PageCut) -> set[str]:
    return {c.id for c in cut.cells}


def _reconcile_halves(last: dict | None, cut: PageCut, m: PageMatch) -> list[str]:
    """夹注整格／半格（a、b）对不上的收尾（12-28 殿本 21:225、30:140：书文把并成一格的夹注拆成 2a／2b，账里键还是 :2 加 :2b，包还是整格 :2）。
    ①账里有的键这次在切分里还有，配出来的却是新号（账里的号要退）→ 把账里这个键的号还给它；
    ②账里的半格键（…a／…b）这次切分里没有，但同一格位的整格（去掉 a／b）或另一半在切分里 → 原样带进新行，号不退。都不退役。返回动过的键。"""
    if not last:
        return []
    import re as _re
    lm = {k: int(v) for k, v in (last.get("map") or {}).items()}
    have = {c.id for c in cut.cells}
    gone = {int(x["u"]) for x in m.lineage if x.get("gone") and not x.get("why")}     # 带 why 的是有意退的（假 a 旗标段等），不拦
    fresh = {int(x["u"]) for x in m.lineage if x.get("new") or "split_from" in x}
    done: list[str] = []
    for k in list(m.map):                                    # ①
        u0 = lm.get(k)
        if u0 is not None and u0 in gone and m.map[k] in fresh and _re.search(r"[ab]$", k):
            m.lineage[:] = [x for x in m.lineage if not (int(x["u"]) == m.map[k] and (x.get("new") or "split_from" in x))
                            and not (int(x["u"]) == u0 and x.get("gone"))]
            m.map[k] = u0
            gone.discard(u0)
            m.via["new"] = max(m.via.get("new", 0) - 1, 0)
            m.via["gone"] = max(m.via.get("gone", 0) - 1, 0)
            m.via["half_kept"] += 1
            done.append(k)
    for k, u0 in lm.items():                                 # ②
        mm = _re.match(r"^(.*:\d+)([ab])$", k)
        if not mm or k in have or k in m.map or u0 not in gone:
            continue
        base, other = mm.group(1), ("a" if mm.group(2) == "b" else "b")
        if base in have or base + other in have:
            m.map[k] = u0
            m.lineage[:] = [x for x in m.lineage if not (int(x["u"]) == u0 and x.get("gone"))]
            gone.discard(u0)
            m.via["gone"] = max(m.via.get("gone", 0) - 1, 0)
            m.via["half_kept"] += 1
            done.append(k)
    return done


def enter_page(led: Ledger, cut: PageCut, nxt, *, src: str = "advance", force: bool = False,
               shift: tuple[float, float] | None = None, text_by_u: dict | None = None,
               ruling_by_u: dict | None = None, restore: dict | None = None) -> dict | None:
    """把一页的一份切分入账（不写盘，返回要追加的行）；同一 cells_sha 已是该页现行行 → None。

    同一份切分（cells_sha 的切分部分相同）已入过账、只是字块戳变了：对照底取上一份不同的切分（``_base_line``），
    前几次入账发出、这次仍要发新号的格优先沿用前次给同一格号的号；前次记了 gone、这次又配回来的 u 记 ``revived``，
    前次在用、这次没了的记 gone——相对现行最后一行，谱系仍然自洽（``verify``）。

    ``shift=(dx, dy)``：拆页重拆后新图坐标＝旧坐标＋(dx, dy)，旧账框先平移再配（账行记 ``shift``）。

    ``restore={"bt": 书文状态或 None, "absent": 书文确认没有这册}``（advance 传）：本次切分是该页以前入过的一份（退回旧切分），
    照当初那一行的 格号→u 还原，不发新号（``_restore_plan``）；有挡的情形返回 ``{"_restore_blocked": [原因…]}``，整页不入账。缺省不开。"""
    last = led.page(cut.page)
    if last is not None and not force and cut.cells_sha and last.get("cells_sha") == cut.cells_sha:
        return None
    if restore is not None and last is not None and cut.cells_sha:       # force 也先走还原：不能靠它绕开去发新号
        _rp = _restore_plan(led, cut, last, nxt, restore.get("bt"), bool(restore.get("absent")), ruling_by_u, restore.get("open_cards"), touched=restore.get("touched"))
        if _rp is not None:
            if isinstance(_rp, list):
                return {"_restore_blocked": _rp}
            return make_line(led.book, cut.page, cut.cells_sha, _rp.map, boxes=cut.boxes, chars={c.id: c.c for c in cut.cells if c.c} or None,
                             lineage=_rp.lineage, via=_rp.via, src=src)
    if last is None:
        m = fresh(cut.cells, nxt)
    else:
        base, same = _base_line(led, cut.page, cut.cells_sha)
        if same and base is not None:
            m = _rematch(led, base, last, cut, nxt, shift, ruling_by_u)
        else:
            _row = _nonempty_row(led, cut.page, last)
            prev, pu = _prev_cells(_row)
            if shift:
                from .shift import shifted
                prev = shifted(prev, *shift)
            prev, pu, dropped = _drop_fake_a(prev, pu, cut)
            prev = _with_text(prev, pu, text_by_u, ruling_by_u)
            m = match_page(prev, pu, cut.cells, nxt, same_char=_book_same(led.book))
            m.lineage += dropped
            if _row is not last:
                _revive_zero_cell(led, m)
        if (last.get("cells_sha") is None and cut.cells_sha is None and not force
                and m.map == {k: int(v) for k, v in last["map"].items()}):
            return None
    pinned: list[dict] = []
    if last is not None:                 # 人定接号（GUJI_UID_PIN_LIST，见 uid/pin.py）：配完对再改，照常过后面的闸
        from . import pin as _pin
        _pins = _pin.from_env(led.book).get(int(cut.page))
        if _pins:
            pinned = _pin.apply(m, int(cut.page), {int(v) for v in last["map"].values()}, _pins)
    # 书文已作废的号不复活、也不续用：该格发新号（01-01 汉书 07／31／32／35）。书文里仍在用的号不在 retired 里，照旧。
    _bt = (restore or {}).get("bt")
    if _bt is not None and last is not None and os.environ.get("GUJI_UID_RENUMBER_RETIRED") == "1":
        _was = {int(v) for v in last["map"].values()}
        for k, u in list(m.map.items()):
            if int(u) not in _bt.retired:
                continue
            nu = nxt()
            m.map[k] = nu
            m.lineage[:] = [x for x in m.lineage if not (x.get("revived") and int(x["u"]) == int(u))]
            if int(u) in _was:
                m.lineage.append({"u": int(u), "into": nu})
    chars = {c.id: c.c for c in cut.cells if c.c}
    boxes = cut.boxes
    kept_h = _reconcile_halves(last, cut, m)
    kept_t = _carry_table_cells(last, cut, m)       # 表格格（col≥100000）不在切分产物里：账里有就原样带过去，不记 gone
    kept_t = kept_t + [k for k in kept_h if k not in cut.boxes and k not in have_ids(cut)]
    if kept_t:
        boxes = {**cut.boxes, **{k: (last.get("boxes") or {})[k] for k in kept_t if k in (last.get("boxes") or {})}}
        chars = {**chars, **{k: (last.get("chars") or {})[k] for k in kept_t if k in (last.get("chars") or {})}}
    d = make_line(led.book, cut.page, cut.cells_sha, m.map, boxes=boxes, chars=chars or None,
                  lineage=m.lineage, via=m.via, src=src)
    if pinned:
        d["pins"] = pinned
    if getattr(m, "split_unmatched", None):
        d["_split_unmatched"] = list(m.split_unmatched)       # advance 取走并删掉，不入账
    if getattr(m, "merge_conflicts", None) or getattr(m, "merge_notes", None):
        d["_merge_report"] = {"page": cut.page, "conflicts": m.merge_conflicts, "notes": m.merge_notes}   # advance 取走并删掉，不入账
    if shift:
        d["shift"] = {"dx": shift[0], "dy": shift[1], "why": "拆页重拆：旧账框按平移表挪到新图坐标后再配"}
    return d



def _gone_pages(lines: list[dict]) -> dict[int, list[int]]:
    """这次要追加的账行里各页记 gone 的 u（别名行不算）。"""
    from .ledger import is_view
    out: dict[int, list[int]] = {}
    for d in lines:
        g = sorted(int(x["u"]) for x in d.get("lineage") or [] if "gone" in x)
        if g and not is_view(d):
            out[int(d["page"])] = g
    return out


def _open_card_us(book: str, us) -> set[int]:
    """这些 u 里在中心库 pending_live 有开着的卡的（按册；u 为空、按格址挂的卡不在内）。读不到就抛，由调用方当挡。"""
    from ..card_state import _d1, _vnorm, open_cards
    from .archive import ws_id
    got = open_cards(_d1(), ws_id(), us)
    v = _vnorm(book)
    return {u for (vol, u) in got if vol == v}


#: 流水线自己记的账行（退回时它们做的并号可以撤）
_PIPELINE_SRC = {"advance", "promote", "sync"}
#: 人改过号的账行：之后 rollback-restore 不照更早的行补
_HAND_SRC = {"remap-page", "rebind", "align-page", "revive", "rewrite-book-text", "adopt-book-text", "retire-into", "retire-blank", "rollback-restore"}


def _touched_since(book: str, u: int, ts: str) -> str:
    """号 u 在 ``ts`` 之后有没有新裁定（非 ai）或新开的卡 → 一句话；没有返回空串。读不到就抛，由调用方当挡。"""
    from ..datastore.connect import connect
    from ..decisions_client import book_spellings
    from .archive import ws_id
    vols = sorted(book_spellings(book))
    q = ",".join(["%s"] * len(vols))
    c, ws = connect(), ws_id()
    out = []
    if c.execute(f"SELECT u FROM text_decision WHERE ws = %s AND book IN ({q}) AND u = %s AND level <> %s AND ts > %s LIMIT 1", [ws, *vols, u, "ai", ts]).fetchall():
        out.append("有新裁定")
    if c.execute(f"SELECT u FROM pending_live WHERE ws = %s AND vol IN ({q}) AND u = %s AND state = %s AND at > %s LIMIT 1", [ws, *vols, u, "open", ts]).fetchall():
        out.append("有新开的卡")
    return "、".join(out)


def _unmerge_block(led: Ledger, page: int, orig: dict, u: int, into: int, bt, touched) -> str:
    """旧号 u 并进了 ``into``，退回时能不能撤并（CV0 12-28：并入只出自换图那次、其后目标号没有新裁定／新卡／书文新用）→ 不能的原因；能撤返回空串。"""
    from .ledger import is_view
    rows = [d for d in led.lines if int(d["page"]) == int(page) and not is_view(d)]
    after = rows[next(i for i, d in enumerate(rows) if d is orig) + 1:]
    did = [d for d in after if any(int(x["u"]) == u and x.get("into") is not None for x in d.get("lineage") or [])]
    if not did or any(str(d.get("src") or "").split("+")[0] not in _PIPELINE_SRC or d.get("pins") for d in did):
        return "并号不是换图那次流水线做的"
    if bt is None:
        return "读不到 book-text，没法确认目标号有没有新用"
    cell = next((k.split(":", 1)[1] for k, v in orig["map"].items() if int(v) == into), None)
    if into in bt.u2a and bt.u2a[into] != cell:
        return f"书文里 u{into} 已用在别的格（{bt.u2a[into]}）"
    if touched is None:
        return "没法查目标号上的裁定和卡"
    try:
        why = touched(led.book, into, did[-1].get("ts") or "")
    except Exception as e:  # noqa: BLE001 —— 读不到不当作没有
        return f"读不到裁定／卡（{type(e).__name__}）"
    return f"目标号 u{into} {why}" if why else ""


def _compacted_parts(led: Ledger, page: int) -> set[str]:
    """compact 删掉的行里这页有过哪些切分（册级汇总行的 ``seen``）。"""
    return {x for d in led.lines if d.get("src") == "compact" for x in (d.get("seen") or {}).get(str(int(page)), [])}


def _restore_plan(led: Ledger, cut: PageCut, last: dict, nxt, bt, bt_absent: bool, ruling_by_u: dict | None, open_cards=None, *,
                  history: list | None = None, pick=None, touched=None):
    """退回旧切分（12-28 CV0：三国志 02 p77 等）：本次切分与现行行不同，却与该页**更早某一行**完全相同（同 cells_sha）→ 照那一行的
    格号→u 还原，不发新号（以前只对照账末行，当初那一行从没读过，换图时退役的号只能重发）。返回：
    ``None``＝不是退回（走原来的配法）；``PageMatch``＝可还原（via ``restored``）；``list[str]``＝有挡，整页不入账、原因列出（书线定）。
    挡：①旧号现挂在别页（同页别格不算，整页一起还原）②旧号被人换过（remap／rebind／align-page），或并进了别的号且撤不了（``_unmerge_block``） ③旧号在 book-text 的 u_retired 里、读不到书文，
    或书文这页已用换图包的新号 ④换图包的新号上有裁定 ⑤格集合与当初那一行对不上。
    ⑥换图包的新号上有开着的待审卡（``open_cards(book, us)`` 读 pending_live；读不到也算挡，不当作没有卡）。
    compact 记过 ``seen`` 的删行按挡处理；更早压掉的认不出（走原来的配法，发新号的页列 ``compacted_unknown_pages``），advance 对「整页大批发新号」另报 ``mass_new_pages``。"""
    from .ledger import is_view
    part = _cut_part(cut.cells_sha)
    if history is None:
        if _cut_part(last.get("cells_sha")) == part:
            return None
        history = [d for d in led.lines if int(d["page"]) == int(cut.page) and not is_view(d)][:-1]
    cands = [d for d in history if d.get("cells_sha") == cut.cells_sha and d.get("map")]
    if not cands:      # 同一份切分、只是字块戳不同（CV0 12-28）：按切分部分认；格号对不上的照下面整页挡
        cands = [d for d in history if _cut_part(d.get("cells_sha")) == part and d.get("map")]
    orig = (pick(cands) if pick else cands[-1]) if cands else None
    if orig is None:
        if part in _compacted_parts(led, cut.page):
            return ["这页以前入过这份切分，那一行已被 compact 删掉，认不出当初的号（先 guji uid restore 取归档再办）"]
        return None
    om = {k: int(v) for k, v in orig["map"].items()}
    ids = {c.id for c in cut.cells}
    if ids != set(om):
        return [f"当初那一行的格号与现在的切分对不上（只在当初：{sorted(set(om) - ids)[:6]}；只在现在：{sorted(ids - set(om))[:6]}）"]
    lm = {k: int(v) for k, v in (last.get("map") or {}).items()}
    if lm == om:
        return None
    why: list[str] = []
    cur_rev = {}
    for k, v in led.current().items():
        cur_rev[int(v)] = k
    retired = led.retired()
    human = _human_renumbered(led)
    lm_u = set(lm.values())
    for k, u in om.items():
        place = cur_rev.get(u)
        if place is not None and place != k:
            try:
                pg2 = parse_cell(place)[1]
            except ValueError:
                pg2 = None
            if pg2 != int(cut.page):          # 同页别格不算挡：整页一起还原，换图包让号换了格而已
                why.append(f"u{u}（{k}）现挂在别页 {place}")
        if u in human:
            why.append(f"u{u}（{k}）被人换过号（remap／rebind／align-page 记录）")
        elif "into" in (retired.get(u) or {}):
            t = int(retired[u]["into"])
            no = _unmerge_block(led, cut.page, orig, u, t, bt, touched)
            if no:
                why.append(f"u{u}（{k}）已并进 u{t}，不能撤：{no}")
    revived = sorted(u for u in om.values() if u in retired)
    if revived:
        if bt is None and not bt_absent:
            why.append(f"要复活 {len(revived)} 个号，但读不到 book-text，没法确认它们不在 u_retired 里")
        elif bt is not None and (bad := sorted(set(revived) & bt.retired)):
            why.append(f"{len(bad)} 个旧号在 book-text 的 u_retired 里：{bad[:8]}")
    dropped = sorted(lm_u - set(om.values()))            # 换图包发的、这次要退掉的号
    if bt is not None:
        in_bt = {int(u) for u, _b, _c in bt.cells.get(int(cut.page), [])}
        used = sorted(set(dropped) & in_bt)
        if used:
            why.append(f"书文这页已用换图包的新号 {used[:8]}（{len(used)} 个），不能退回")
    ruled = sorted(u for u in dropped if (ruling_by_u or {}).get(u))
    if ruled:
        why.append(f"换图包的新号上已有裁定：{ruled[:8]}（{len(ruled)} 个），改挂前要书线定")
    if dropped and open_cards is not None:
        try:
            carded = sorted(open_cards(led.book, dropped))
        except Exception as e:  # noqa: BLE001 —— 读不到待审卡不当作没有卡
            why.append(f"读不到 pending_live（{type(e).__name__}），没法确认换图包的新号上有没有开着的待审卡")
        else:
            if carded:
                why.append(f"换图包的新号上有开着的待审卡：{carded[:8]}（{len(carded)} 个），还原后卡会挂空，改挂前要书线定")
    if why:
        return list(dict.fromkeys(why))
    lineage = [{"u": u, "revived": True, "restored": True, "same_cell_ok": True} for u in revived]
    lineage += [{"u": u, "gone": True} for u in dropped]
    via = Counter({"restored": len(om)})
    return PageMatch(map=dict(om), lineage=lineage, via=via)


def repair_rollback(led: Ledger, page: int, bt, ruling_by_u: dict | None = None, open_cards=None, touched=None) -> tuple[list[dict], list[str]]:
    """补已经错号的页（旧程序退回时发了新号）→ ``(要追加的账行, 挡住的原因)``；没什么可补两个都空。条件同 ``_restore_plan``，
    当初那一行在书文在用号对得最多的里选（书文本来就用现行号的页不动）。``guji uid rollback-restore`` 用。"""
    from types import SimpleNamespace
    from .ledger import is_view, make_line
    rows = [d for d in led.lines if int(d["page"]) == int(page) and not is_view(d)]
    if not rows or rows[-1].get("src") == "rollback-restore":
        return [], []
    cur = rows[-1]
    part = _cut_part(cur.get("cells_sha"))
    i = len(rows)
    while i and _cut_part(rows[i - 1].get("cells_sha")) == part:
        i -= 1
    if not part or not i or not cur.get("map"):
        return [], []
    used = {int(u) for u, _b, _c in bt.cells.get(int(page), [])} if bt else set()
    chosen: list[dict] = []

    def pick(cands):
        d = max(enumerate(cands), key=lambda t: (len(used & {int(v) for v in t[1]["map"].values()}), t[0]))[1]
        chosen.append(d)
        return d
    cut = SimpleNamespace(page=int(page), cells_sha=cur.get("cells_sha"), cells=[SimpleNamespace(id=k) for k in cur["map"]])
    got = _restore_plan(led, cut, cur, None, bt, False, ruling_by_u, open_cards, history=rows[:i], pick=pick, touched=touched)
    if got is None:
        return [], []
    if chosen:
        after = rows[next(n for n, d in enumerate(rows) if d is chosen[-1]) + 1:]
        if any(str(d.get("src") or "").split("+")[0] in _HAND_SRC or d.get("pins") for d in after):
            return [], ["当初那一行之后这页有人改过号（remap／rebind／align／revive 等）"]
    if isinstance(got, list):
        return [], got
    subst = {int(u): got.map[k] for k, u in cur["map"].items() if int(u) != got.map[k]}
    out = [make_line(led.book, page, cur.get("cells_sha"), got.map, boxes=cur.get("boxes"), chars=cur.get("chars"),
                     lineage=got.lineage, via=dict(got.via), src="rollback-restore")]
    views: dict[str, dict] = {}
    for d in led.lines:
        if is_view(d) and int(d["page"]) == int(page) and d.get("for_sha") == cur.get("cells_sha"):
            views[d.get("view")] = d
    for view, d in views.items():
        umap = {k: subst.get(int(u), int(u)) for k, u in d["map"].items()}
        if umap != d["map"]:
            a = make_line(led.book, page, d.get("cells_sha"), umap, boxes=d.get("boxes"), via=d.get("via"), src="alt-view")
            a.update(view=view, for_sha=d.get("for_sha"), id=f"{a['id']}-{view}-r")
            out.append(a)
    return out, []


def _nonempty_row(led: Ledger, page: int, last: dict) -> dict:
    """现行行是「0 格」行（promote 按 0 格进账，旧 u 全记 gone）时，对照底取该页上一份有格的行，免得旧号被退、重发新号
    （12-24 三国志 14 p2／p54 题名页，退了 u317–321、u13024–13029 要人工复活）。找不到有格的行就照旧用 ``last``。"""
    if last.get("map"):
        return last
    if last.get("src") == "retire-blank":       # 我们自己退的空白页（uid retire-pages）：空行是有意的，不当 promote 的 0 格行回退（史記 12 页，12-25 SJ 核出）
        return last
    from .ledger import is_view
    for d in reversed([d for d in led.lines if int(d["page"]) == int(page) and not is_view(d)]):
        if d.get("map"):
            return d
    return last


def _revive_zero_cell(led: Ledger, m) -> None:
    """配回了 0 格行里记 gone 的旧号：记 ``revived``；这次谱系里对已退役号的重复 gone 去掉。"""
    ret = led.retired()
    back = {int(u) for u in m.map.values() if int(u) in ret}
    m.lineage[:] = [x for x in m.lineage if not (x.get("gone") and int(x["u"]) in ret and int(x["u"]) not in back)]
    m.lineage += [{"u": u, "revived": True} for u in sorted(back)]


def _drop_fake_a(prev: list[Cell], pu: dict[str, int], cut: PageCut) -> tuple[list[Cell], dict[str, int], list[dict]]:
    """左行单行小注（cv 列旗 ``jiazhu_left_solo:<首>-<末>``）：旗标格段里、新页这个 slot 确实没有 a 格的旧 a 格是假 a，
    匹配前先拿掉——不让 match 第 5 档字序列兜底把它的 u 按同字配给别的未配格（错继承）。拿掉的记 ``{u, gone, why}``
    （``why`` 可选字段，旧读口忽略；GM4 换包拦截读它）。段外丢的 a、新页仍有 a 的 slot 不动，照旧匹配、照旧拦。"""
    if not cut.left_solo:
        return prev, pu, []
    new_a = {(m["col"], int(m["slot"])) for c in cut.cells if (m := _CELL.match(c.id)) and m["sub"] == "a"}
    drop: list[str] = []
    for c in prev:
        m = _CELL.match(c.id)
        if not (m and m["sub"] == "a"):
            continue
        col, slot = m["col"], int(m["slot"])
        if (col, slot) in new_a:
            continue
        if any(lo <= slot <= hi for lo, hi in cut.left_solo.get(int(col), [])):
            drop.append(c.id)
    if not drop:
        return prev, pu, []
    ds = set(drop)
    return ([c for c in prev if c.id not in ds], {k: v for k, v in pu.items() if k not in ds},
            [{"u": int(pu[k]), "gone": True, "why": "jiazhu_left_solo"} for k in drop])


class ReviveBlocked(SystemExit):
    """账里作废的号被配回了别的格、且旧号带用户裁定：advance 不替书线定，停下列清单。"""


def _human_renumbered(led: Ledger) -> set[int]:
    """人为换过号的旧号：remap-page／rebind／align-page 行里记 gone／into 的号——它们是人换掉的，advance 永不自动复活。"""
    out: set[int] = set()
    for d in led.lines:
        if str(d.get("src") or "").split("-alias")[0] in ("remap-page", "rebind", "align-page"):
            for x in d.get("lineage") or []:
                if x.get("gone") or "into" in x:
                    out.add(int(x["u"]))
    return out


def _same_cell(led: Ledger, u: int, page: int, k: str, boxes: dict) -> bool:
    """u 在账里这一页最后出现的那一格：格号同 k，或框与新切分 k 格的框重合（IoU≥0.5，MJ p17 那种格号变了框没变）。"""
    from .match import iou
    for d in reversed(led.lines):
        if int(d.get("page") or 0) != page or d.get("view") or not d.get("map"):
            continue
        for kk, v in d["map"].items():
            if int(v) == int(u):
                if kk == k:
                    return True
                ob, nb = (d.get("boxes") or {}).get(kk), boxes.get(k)
                return bool(ob and nb and iou(xywh_to_box(ob), xywh_to_box(nb)) >= 0.5)
    return False


def _rematch(led: Ledger, base: dict, last: dict, cut: PageCut, nxt, shift=None, ruling_by_u=None) -> PageMatch:
    """对照底换成 ``base``（上一份不同的切分），再把结果接回现行最后一行 ``last``（见 ``enter_page``）。"""
    tmp = iter(range(-1, -10**9, -1))                 # 先发占位号，能沿用前次号的格不再耗新号
    prev, pu = _prev_cells(base)
    if shift:
        from .shift import shifted
        prev = shifted(prev, *shift)
    prev, pu, dropped = _drop_fake_a(prev, pu, cut)
    m = match_page(prev, pu, cut.cells, lambda: next(tmp))
    m.lineage += dropped
    base_u = set(pu.values())
    last_map = {k: int(v) for k, v in last["map"].items()}
    used = {u for u in m.map.values() if u > 0}
    swap: dict[int, int] = {}
    for k, u in m.map.items():                        # 占位号：前次给同一格号发的号（底里没有、这次没在用）就沿用
        if u < 0:
            v = last_map.get(k)
            if v is not None and v not in base_u and v not in used:
                swap[u] = v
                used.add(v)
    for k, u in m.map.items():
        if u < 0 and u not in swap:
            swap[u] = nxt()
    umap = {k: swap.get(u, u) for k, u in m.map.items()}
    retired = led.retired()
    lineage: list[dict] = []
    via = Counter({k: v for k, v in m.via.items() if k not in ("new", "gone")})
    reused = {swap[u] for u in swap if swap[u] in last_map.values()}
    for x in m.lineage:                               # 新号、拆出：占位号换成真号；沿用前次号的不再记 new
        if "new" in x or "split_from" in x:
            u = swap.get(x["u"], x["u"])
            if u in reused:
                via["kept"] += 1
                continue
            lineage.append({**x, "u": u})
            via["new"] += 1
        elif "into" in x and x["u"] in last_map.values():
            lineage.append(dict(x))                   # 并：相对 last 仍在用的才记（已作废的不重记）
    now = set(umap.values())
    # 账里作废过的号被配回现行格（12-28 汉书 41:109：同一格旧号作废时已换成 42803／42804，advance 却把旧号拉回、作废了现用的新号）。次序：
    # ① 这一格现行行已有现行号 → 保留现行号，作废号不许顶替；② 人为换过号的旧号（remap／rebind／align 记录）永不自动复活，发新号；
    # ③ 同页同格（格号相同或框重合）→ 复活并记 same_cell（再过书文作废号检查）；④ 其余发新号，输出「旧号→新号」；
    # ⑤ ④ 里旧号带用户裁定 → 停（ReviveBlocked，由书线定改挂还是复活）。
    human_gone = _human_renumbered(led)
    stops: list[int] = []
    for u in sorted(u for u in now if u in retired):
        k = next((k for k, v in umap.items() if v == u), None)
        if k is None:
            continue
        cur = last_map.get(k)
        if cur is not None and cur != u and cur not in retired and cur not in umap.values():
            umap[k] = cur
            via["kept_current"] += 1
            continue
        if u not in human_gone and _same_cell(led, u, int(cut.page), k, cut.boxes):
            lineage.append({"u": u, "revived": True, "same_cell": True})
            via["revived"] += 1
            continue
        if u not in human_gone and (ruling_by_u or {}).get(u, ("", ""))[1] == "human":
            stops.append(u)
            continue
        nu = nxt()
        umap[k] = nu
        lineage.append({"u": nu, "new": True, "renumbered_from": u})
        via["new"] += 1
        via["renumbered"] += 1
    if stops:
        raise ReviveBlocked(f"{led.book} 第 {cut.page} 页：账里作废的号 {stops[:12]}（{len(stops)} 个）被配回了别的格，旧号带用户裁定，advance 既不复活也不发新号；"
                            "请书线定：换格是对的就改挂人裁（uid rebind／remap-page），是漏切再切回就 uid revive")
    noted = {x["u"] for x in lineage}
    now = set(umap.values())          # 上面可能把作废号换回现行号／换成新号了：按最终的 map 记 gone（否则在用的号同时被记作废）
    for u in sorted(set(last_map.values()) - now - noted):
        lineage.append({"u": u, "gone": True})
        via["gone"] += 1
    return PageMatch(map=umap, lineage=lineage, via=via)


def _alt_states(store, book: str, page: int, main_sha: str) -> list[tuple[str, frozenset]]:
    """有备选切法列的页（``main_sha`` 带 ``@alt``），cv 定字步内会以哪些状态查账：主切法（空列）、候选列全换（align_ref ``alt_cand``）。
    与主行同一状态的不算。"""
    if "@alt" not in (main_sha or "").split("+", 1)[0]:
        return []
    out: list[tuple[str, frozenset]] = [("alt_base", frozenset())]
    try:
        from .._cv import page_key, read_view
        ref = read_view(store, book, "align_ref", page_key(page), "align_ref")
        cand = frozenset(int(c) for c in (getattr(ref, "alt_cand", None) or ()))
    except Exception:  # noqa: BLE001 —— 读不到 align_ref：只登记主切法状态
        cand = frozenset()
    if cand:
        out.append(("alt_cand", cand))
    return out


def alt_view_lines(led: Ledger, store, book: str, page: int, main: dict) -> list[dict]:
    """主行 ``main``（定字后 @altN 那份）的别名行：每个查账状态读一遍那个状态下的切分与 cells_sha，格按框配回主行的 u
    （``match_page``，配不上的格不给 u、**不发新号**）。账里已有同 (页, cells_sha) 的行就不再登记。"""
    from .ledger import make_line
    from . import source
    try:
        from .._cv import alt_override
    except (ImportError, AttributeError):
        return []
    prev, pu = _prev_cells(main)
    out: list[dict] = []
    seen = {main.get("cells_sha")}
    main_u = {int(u) for u in (main.get("map") or {}).values()}
    for view, cols in _alt_states(store, book, page, main.get("cells_sha")):
        with alt_override(book, page, cols):
            cut = source.from_products(store, book, page, with_chars=False)
        if cut is None or cut.stale or not cut.cells_sha or cut.cells_sha in seen:
            continue
        seen.add(cut.cells_sha)
        hit = led.by_sha(page, cut.cells_sha)     # 已有同 sha 的别名行且指向同一主行就不再登记；旧的非别名行（早先按主切法入的账）
        if (hit is not None and hit.get("view") and hit.get("for_sha") == main.get("cells_sha")   # u 可能已作废，照样登记新别名行盖过它
                and {int(u) for u in (hit.get("map") or {}).values()} <= main_u):
            continue                              # 主行重入账换了号（脉经 1:12 切回原切分，1125/1126 记 gone，12-04）：旧别名行的 u 主行已没有，重登盖过它
        tmp = iter(range(-1, -10**9, -1))
        m = match_page(prev, pu, cut.cells, lambda: next(tmp))
        umap = {k: u for k, u in m.map.items() if u > 0}
        d = make_line(book, page, cut.cells_sha, umap, boxes={k: cut.boxes[k] for k in umap if k in cut.boxes},
                      via={"view": len(umap), "no_u": len(m.map) - len(umap)}, src="alt-view")
        d["view"] = view
        d["for_sha"] = main.get("cells_sha")
        d["id"] = d["id"] + "-" + view
        out.append(d)
    return out


def _known_u(led: Ledger) -> set[int]:
    out: set[int] = set()
    for d in led.lines:
        out.update(int(u) for u in (d.get("map") or {}).values())
        out.update(int(x["u"]) for x in d.get("lineage") or [])
    return out


_STACK_KEY = re.compile(r"\.[1-9]$")


def _stack_cells_gone(last: dict, cut) -> bool:
    """账里这页现行行有叠格（格号带 .n），而这份切分里已经没有这些格号（叠格被并回整格）。"""
    have = {c.id for c in (cut.cells or [])}
    return any(_STACK_KEY.search(k) and k not in have for k in (last.get("map") or {}))


def advance(book: str, store, pages: Iterable[int] | None = None, *, root=None, dry_run: bool = False,
            force: bool = False, booktext="auto", src: str = "advance", label: str | None = None,
            shift: dict | None = None, skip_shift_suspect: bool = False, strict_shift_pins=None,
            skip_char_suspect: bool = False) -> dict:
    """切字后入账：现行产物里每页的切分，cells_sha 与该页现行账行不同就入一行。返回统计。

    ``booktext``：book-text 这册的现状（``uid.booktext.BookTextState``）；缺省 ``"auto"`` 按册配置去找，``None`` 不参考。
    参考时新号从 book-text 已发的最大号之上发，且要发新号的格若对得上 book-text 已发、账上没有的 u，就认领它（见 ``booktext``）。

    ``strict_shift_pins``：严格模式的回调 ``f(页号列表) -> 带 u 不带框的钉列表``；跳过了平移页、且回调返回非空 → 整次失败（不写账）。
    ``skip_shift_suspect``：疑似整页平移（换了页图）的页不入账、记进返回的 ``shift_suspect``，其余页照常入账；缺省 False＝有一页可疑整册都不入（正式入账路径：标 main、uidsync、hooks 都靠这个停下，要给平移表）；True＝只跳过可疑页、其余照入、结果 ``shift_suspect`` 列出（执行机收尾前本机入账用）
    （抛 ``ShiftSuspect``）。
    ``skip_char_suspect``：「号上的旧字」与「格上新认的字」整页对不上（``char_gate``）的页不入账、记进返回的 ``char_suspect``，其余页照常入账；
    缺省 False＝有一页对不上整册都不入（抛 ``CharMismatch``）。停下的页账里还是旧切分，换书文要用 ``--only-pages`` 避开它。只给执行机收尾前的本机临时入账用（CV0 12-23：汉书12 p36 换图一页可疑，整册没入账，
    p20 重切后带 u 的裁定只能按旧格号找，格号差 1 就绑丢了）。正式入账仍按缺省，要平移表。"""
    from ..retired_env import reject as _reject_env
    _reject_env("GUJI_UID_BLANK_GATE", "没有（整页空白不发号是固定规矩；确要发用 force）")
    _reject_env("GUJI_UID_SKIP_SHIFT_CHECK", "不用设：先 --shift／--shift-revs 把平移页入账；整页真重切了用 --force")
    from . import booktext as BT
    from . import source
    from .ledger import line_id
    book = canon_book(book, root)      # 旧册名（01）按册 yaml 规整成现名（1），不然账里键与 id 两种写法并存
    led = Ledger.load(book, root)
    try:
        bt = BT.load(book) if booktext == "auto" else booktext
        if booktext is not None:
            bt = BT.with_remote(book, bt)
    except BT.BookTextUnreadable as e:                 # 读不到（网络、5xx、文件坏）≠ 没有这章：停，不发号（12-22 总管令）
        raise SystemExit(f"✗ {book}：{e}")
    if booktext == "auto" and bt is None:
        if BT.required(led):
            raise SystemExit(f"✗ {book} 的账是从 book-text 建的，但找不到这册的 char.json（GUJI_BOOK_TEXT、书 id／章号按册配置，"
                             "章号两位三位都试过）；不参考 book-text 入账可能发出它已用过的号。设好 GUJI_BOOK_TEXT 或 --book-text <仓> 再跑，"
                             "确认不要参考就加 --no-book-text")
        import sys as _sys
        print(f"ⓘ {book}：book-text 的 main、dev 都确认没有这册（没出过书文的新书），只看账发号", file=_sys.stderr)
    elif booktext is None:
        import sys as _sys
        print(f"⚠ {book}：--no-book-text／booktext=None，只看账发号（人为跳过 book-text 下限）", file=_sys.stderr)
    if bt is not None:      # 作废号上又给了字：书文里某格用着账里作废（且没复活）的号、还带实字 → 停并列出（12-28 汉书 31 p2 u30606–30615 一类）
        _lr = led.retired()
        _bad = sorted({int(u) for cs in bt.cells.values() for u, _b, ch in cs
                       if int(u) in bt.retired and int(u) in _lr and ch and ch not in ("□", "〓")})
        if _bad:
            raise SystemExit(f"✗ {book}：book-text 里有 {len(_bad)} 个作废号上又给了字：{_bad[:12]}{'…' if len(_bad) > 12 else ''}；"
                             "作废号不许再用（账与书文都记着作废）。先让书线给这些格发新号再入账")
    text_by_u = {int(u): ch for cs in (bt.cells.values() if bt else []) for u, _b, ch in cs if ch and ch not in ("□", "〓")}
    ruling_by_u = _rulings_by_u(book)
    merge_report: list[dict] = []
    merge_check = {"书文字": (f"已比：{len(text_by_u)} 个 u 的书文字" if text_by_u else ("没比：book-text 里还没有这册（没出过书文的新书，正常；旧格字只靠账行 chars）" if booktext == "auto" and bt is None else "没比：没读到 book-text 的字（旧格字只靠账行 chars）")),
                   "裁定": _RULINGS_STATUS.get(book, "没比")}
    nxt = _Counter(BT.issue_floor(led, bt))
    u_gap = (bt.floor() - led.u_max()) if bt else 0
    if u_gap > 0:
        import sys as _sys
        _msg = (f"{book}：book-text 里的号（最大 {bt.floor()}）超过账 u_max {led.u_max()}（差 {u_gap}）。发号已按 book-text 下限取大，不会重号；"
                f"但换了不看 book-text 的机器会重发这些号，先 guji uid set-umax {book} {bt.floor()} --write 把账 u_max 抬上去")
        if os.environ.get("GUJI_UID_STRICT_UMAX") == "1":
            raise SystemExit("✗ " + _msg)
        print("⚠ " + _msg, file=_sys.stderr)
    known = _known_u(led) if bt else set()
    adopted = 0
    todo = sorted(set(pages)) if pages is not None else source.product_pages(store, book)
    new: list[dict] = []
    via: Counter = Counter()
    skipped = missing = 0
    stale: list[int] = []
    no_manifest: list[int] = []
    blank_pages: list[int] = []
    reverted: list[int] = []
    restored: list[int] = []
    restore_blocked: list[dict] = []
    _restore_ctx = {"bt": bt, "absent": booktext == "auto" and bt is None, "open_cards": lambda b, us: _open_card_us(b, us),
                    "touched": lambda b, u, ts: _touched_since(b, u, ts)}
    blind = any(d.get("src") == "compact" and ("seen" not in d or d.get("seen_partial")) for d in led.lines)    # 旧式压缩过：删掉的切分认不出
    compacted_unknown: list[int] = []
    mass_new: list[dict] = []
    stack_kept: list[int] = []
    seen_sha = {(int(d["page"]), d.get("cells_sha")) for d in led.lines if d.get("cells_sha")}     # 账里每页入过的切分
    views = 0
    no_u: dict[int, list[str]] = {}
    split_unmatched: list[dict] = []
    shift_suspect: dict[int, tuple[float, float]] = {}
    shift_bad: dict[int, tuple] = {}
    char_bad: dict[int, tuple] = {}
    first_cuts: dict[int, object] = {}
    for pg in todo:
        if not force:                # 先只算 sha：没变的页不读产物（pipeline 跑完每次都会过一遍全册）
            sha = source.cells_sha(store, book, pg)
            last = led.page(pg)
            if sha and last is not None and last.get("cells_sha") == sha:
                skipped += 1
                _c = source.from_products(store, book, pg)      # 切分没变也核一遍：包里的格都得有 u（12-28 后汉书 05 p1 17b：adopt 改了账里的半格键后 advance 报 unchanged，导出才在「没有 u」处失败）
                if _c is not None and not getattr(_c, "stale", None):
                    _miss = sorted(c.id for c in _c.cells if c.id not in (last.get("map") or {}))
                    if _miss:
                        no_u[int(pg)] = _miss
                vs = alt_view_lines(led, store, book, pg, last) if "@alt" in sha.split("+", 1)[0] else []
                for v in vs:                 # 已入账的有备选列页：补登别名行（12-02 修法 A 之前入的账没有）
                    new.append(v)
                    led.lines.append(v)
                views += len(vs)
                continue
        cut = source.from_products(store, book, pg)
        if cut is None or not cut.cells_sha:
            missing += 1
            continue
        if cut.stale:
            stale.append(pg)
            continue
        if getattr(cut, "no_manifest", False):
            no_manifest.append(pg)
        _last = led.page(pg)
        # 整页没有一个字（切出了格、每格都标空）且账里还没这页：不发号（12-23 殿本／全唐文／史記等 191 页空白栏框页被发了近整页的号）。
        # c=None＝不知道（没识字）不算空；账里已有这页的行照旧走（不动已发的号）。不再有关闭口（12-27 清开关；强制走 force=True）。
        if not force and _last is None and cut.cells and all(c.c == "" for c in cut.cells):
            blank_pages.append(pg)
            continue
        if not force and _last and _stack_cells_gone(_last, cut):
            stack_kept.append(pg)        # 账里现行是叠格（.1/.2），包里是整格：不并回，只提示（12-22 康熙 03）
        if not force and (pg, cut.cells_sha) in seen_sha:
            reverted.append(pg)          # 这份切分账里这页早入过、后来又换了新的：现在是在把账退回旧切分（12-22 康熙 03）
        sh = (shift or {}).get(int(pg))
        if sh and (sh[0] or sh[1]) and _last and not force:
            from .shift import _matched_frac, shifted as _sft
            _pv, _ = _prev_cells(_last)
            f0, f1 = _matched_frac(_pv, cut.cells), _matched_frac(_sft(_pv, *sh), cut.cells)
            if f1 < 0.5 and f1 <= f0:
                shift_bad[int(pg)] = (sh, f0, f1)
                continue
        if sh is None and not force and _last :
            from .shift import suspect_shift
            _prev, _ = _prev_cells(_last)
            est = suspect_shift(_prev, cut.cells)
            if est:
                shift_suspect[int(pg)] = est
                continue
        if _last is None:
            first_cuts[int(pg)] = cut
        _n0 = nxt.n
        d = enter_page(led, cut, nxt, force=force, src=src, shift=sh, text_by_u=text_by_u, ruling_by_u=ruling_by_u, restore=_restore_ctx)
        if d is None:
            skipped += 1
            continue
        if "_restore_blocked" in d:      # 退回旧切分但还原有挡：整页不入账，原因报出（reverted_pages 里留着，标 main／sync 照旧停）
            restore_blocked.append({"page": int(pg), "why": d["_restore_blocked"]})
            continue
        _cg = __import__("guji_manager.uid.char_gate", fromlist=["bad_page"]).bad_page(d, cut, text_by_u)
        if _cg:                          # 整页字对不上：这页不入账，它刚发的新号退回（没写进账，不占号）
            char_bad[int(pg)] = _cg
            nxt.n = _n0
            continue
        _nn = sum(1 for x in d.get("lineage") or [] if x.get("new"))
        if _last is not None and not (d.get("via") or {}).get("restored") and _nn >= max(4, len(d["map"]) // 2):
            mass_new.append({"page": int(pg), "new": _nn, "cells": len(d["map"])})     # 整页大批发新号：可能是退回到已被 compact 掉的旧切分（认不出），书文已有号的话要核
        if blind and _nn and _last is not None and not (d.get("via") or {}).get("restored"):
            compacted_unknown.append(int(pg))       # 账压缩过、这页要发新号：认不出是不是退回
        if (d.get("via") or {}).get("restored"):
            restored.append(int(pg))
            if int(pg) in reverted:
                reverted.remove(int(pg))
        _su = d.pop("_split_unmatched", None)
        if _su:
            split_unmatched.extend({"page": int(pg), **x} for x in _su)
        rep = d.pop("_merge_report", None)
        if rep:
            for x in rep["conflicts"] + rep["notes"]:
                x["page"] = rep["page"]
                if "ruling" in x or "u" in x:
                    lv = (ruling_by_u.get(x.get("u")) or ("", ""))[1]
                    if lv:
                        x["level"] = lv
            merge_report.append(rep)
        if bt:
            k = BT.adopt(d, cut, bt, known)
            if k:
                adopted += k
                d["id"] = line_id(book, cut.page, d.get("cells_sha"), d["map"])
            known.update(int(u) for u in d["map"].values())
        if label:
            d["label"] = label       # 哪个产物包的切分（标 main 钩子／sync 记；自检按它判断 main 包入过没有）
        new.append(d)
        led.lines.append(d)          # 同一页多次出现时后面的按新行对照（内存里）
        if d.get("cells_sha"):
            seen_sha.add((int(d["page"]), d["cells_sha"]))
        via.update({k: x for k, x in (d.get("via") or {}).items() if isinstance(x, int)})      # 清单类（half_key_renames）不进计数
        for v in alt_view_lines(led, store, book, pg, d):
            new.append(v)
            led.lines.append(v)
            views += 1
    if first_cuts:
        from .first_bind_gate import FirstBindSuspect, check as _first_bind_check
        _fb = _first_bind_check(book, first_cuts)
        if _fb:
            raise FirstBindSuspect(book, _fb)
    if shift_bad:
        lst = "；".join(f"第 {p} 页 dx={sh[0]:g} dy={sh[1]:g}（平移前配上 {f0:.0%}，平移后 {f1:.0%}）" for p, (sh, f0, f1) in sorted(shift_bad.items())[:12])
        raise SystemExit(f"✗ {book}：平移表给的平移量没让旧框对上新切分：{lst}。平移的起点要对应账里现行那一版切分（旧 crop＝账里该页切分所用的框），"
                         "核对是不是同页多次换框没合成、或账里已经是换框后的版本")
    if char_bad and not skip_char_suspect:
        from .char_gate import CharMismatch
        raise CharMismatch(book, char_bad)
    if shift_suspect and not skip_shift_suspect:
        raise ShiftSuspect(book, shift_suspect)
    if shift_suspect and strict_shift_pins:
        bad = strict_shift_pins(sorted(shift_suspect))
        if bad:
            lst = "；".join(f"{x['key']}（u{x['u']}，{x['event']}）" for x in bad[:12])
            raise StrictShiftPinsFail(f"✗ {book}：平移页 {sorted(shift_suspect)} 没补上账，而这些页上有 {len(bad)} 个带 u 不带框的钉（新切分没有 u，cv 找不到格，绑定会丢）：{lst}。"
                                      "先 --shift／--shift-revs 把这些页入账，或给钉补锚档（uid anchor-fill）再跑", sorted(shift_suspect), bad)
    BT.check_revive(book, {int(x["u"]) for d in new for x in (d.get("lineage") or []) if x.get("revived")}, bt, absent=(booktext == "auto" and bt is None))   # 作废号不许复活：先查书文，拒写
    from ..retired_env import reject as _rej
    _rej("GUJI_UID_NO_MANIFEST_WHY", "不用设：补齐整页产物（连 manifest）再推")
    if no_manifest and not dry_run:
        raise SystemExit(f"✗ {book}：第 {sorted(no_manifest)[:12]} 页的 cell_shrink 没有 manifest 上游记录，核不了字块是不是在现行切分上跑的"
                         "（混拼的半套包会这样）：补齐整页产物（连 manifest）再推；")
    from .retired_hang import gone_us as _gone_us, into_us as _into_us
    if no_u:     # 账没变、包里却有格没有 u：不报 unchanged；点名进结果（missing_u）和提示，别的页照常入账（拦法 12-28 总管定：存量处理完再改硬停；导出本来就拦缺 u 的页）
        import sys as _sys
        _n = sum(len(v) for v in no_u.values())
        print(f"⚠ {book}：包里有 {_n} 个格在账里没有 u（{len(no_u)} 页）：" + "；".join(f"第 {p} 页 {v[:6]}" for p, v in sorted(no_u.items())[:8]) +
              f"。修法：guji uid advance {book} --pages <页> --force（缺的格发新号）", file=_sys.stderr)
    _gwt = BT.check_gone_with_text(book, sorted(set(_gone_us(new)) | set(_into_us(new))), bt, dry_run=dry_run) if bt else []   # 退役 u 书文里挂着字：拒推
    if not dry_run and new:
        led.lines = led.lines[:len(led.lines) - len(new)]
        led.append(new)
    from .retired_hang import gone_us, into_us
    return {"book": book, "pages": len(todo), "entered": len(new) - views, "gone_u": gone_us(new), "into_u": into_us(new), "reverted_pages": reverted, "gone_pages": _gone_pages(new), "restored_pages": restored, "mass_new_pages": mass_new, "compacted_unknown_pages": compacted_unknown, "restore_blocked": restore_blocked, "stack_pages": stack_kept, "merge_report": merge_report, "merge_check": merge_check, "unchanged": skipped,
            "no_product": missing, "stale_shrink": stale, "blank_pages": blank_pages, "alt_views": views, "u_max": nxt.n, "u_max_gap": max(u_gap, 0), "via": dict(via),
            "missing_u": {int(p): v for p, v in sorted(no_u.items())}, "missing_u_pages": len(no_u),
            "split_ruling_unmatched": split_unmatched, "split_ruling_unmatched_n": len(split_unmatched),
            "renumbered": [f"{x['renumbered_from']}→{x['u']}@第{d['page']}页" for d in new for x in (d.get("lineage") or []) if x.get("renumbered_from")], "path": str(led.path),
            "book_text": bt.path if bt else None, "book_text_adopted": adopted, "dry_run": dry_run, "gone_with_text": [list(x) for x in _gwt], "no_manifest_pages": sorted(no_manifest),
            "shift_suspect": {int(p): list(v) for p, v in sorted(shift_suspect.items())},
            "char_suspect": {int(p): list(v) for p, v in sorted(char_bad.items())}}


def init_from_book_text(book: str, char: dict, cord: dict | None, *, root=None, dry_run: bool = False,
                        store=None) -> dict:
    """用 book-text 现行 char＋cord 建该册的第一份账：char 已带 u（v0.6）就照抄、u_max 取 char 顶层；
    没带就按读序 1..N 发号。``store`` 给了且该页现行产物切分与 char 同（格号集合一致）时记上 cells_sha，
    否则 cells_sha 为 null（之后 ``advance`` 按框对照接上）。账里已有行 → 拒绝（不覆盖）。"""
    from . import source
    book = canon_book(book, root)
    led = Ledger.load(book, root)
    if led.exists:
        raise SystemExit(f"{led.path} 已有 {len(led.lines)} 行，init 只给没账的册用（要接着入账用 advance）")
    cuts, have_u = source.from_book_text(book, char, cord)
    n_cells = sum(len(c.cells) for c in cuts)
    if have_u and len(have_u) != n_cells:
        raise SystemExit(f"char 里 {len(have_u)}/{n_cells} 格有 u：要么都有要么都没有")
    from .first_bind_gate import FirstBindSuspect, check as _first_bind_check
    _fb = _first_bind_check(book, {int(c.page): c for c in cuts})      # 首次建账闸：从书文建账也不许把错位的按格号裁定绑上
    if _fb:
        raise FirstBindSuspect(book, _fb)
    nxt = _Counter(0)
    lines = []
    for cut in cuts:
        sha = None
        if store is not None:
            try:
                cur = source.from_products(store, book, cut.page, with_chars=False)
            except Exception:  # noqa: BLE001
                cur = None
            if cur is not None and [c.id for c in cur.cells] == [c.id for c in cut.cells]:
                sha = cur.cells_sha
        if have_u:
            umap = {c.id: have_u[c.id] for c in cut.cells}
            lineage = []
        else:
            umap = {c.id: nxt() for c in cut.cells}
            lineage = [{"u": u, "new": True} for u in umap.values()]
        chars = {c.id: c.c for c in cut.cells if c.c}
        lines.append(make_line(book, cut.page, sha, umap, boxes=cut.boxes, chars=chars or None,
                               lineage=lineage, via={"init": len(umap)}, src="init"))
    retired = []
    if have_u:
        top = int(char.get("u_max") or 0)
        retired = char.get("u_retired") or []
        if retired or top > max(have_u.values()):
            # 册级记录（page=0，没有格）：char 的作废号进谱系，顶层 u_max 照抄（改字工具删过尾号时 u_max 比现存最大号大）
            meta = make_line(book, 0, None, {}, lineage=[dict(x) for x in retired], src="init")
            meta["u_max"] = top
            lines.append(meta)
    if not dry_run:
        led.append(lines)
    return {"book": book, "pages": len(cuts), "cells": n_cells, "copied_u": bool(have_u),
            "u_max": led.u_max() if not dry_run else max([nxt.n, *have_u.values()], default=0),
            "retired": len(retired), "with_cells_sha": sum(1 for d in lines if d.get("cells_sha")),
            "path": str(led.path), "dry_run": dry_run}


def enabled(book: str, root=None) -> bool:
    """这册启用了 u（有身份账）。"""
    return ledger_path(book, root).exists()


def mark_synced(book: str, label: str, *, root=None, src: str = "sync", reconfirm: bool = False) -> bool:
    """记一笔「main 包 ``label`` 已对过账、没有要入的页」（page 0、空 map 的册级行），自检就不再重取这个包。
    已有同一笔 → 不写，返回 False。``reconfirm``：已有也再记一笔带时间的（同一个包撤回又重标 main 时，
    main 指针比账里最晚一行新，自检按时间比会一直报缺、一直交 uidsync 单；11-25 殿本 9 册撤回 r15frame）。"""
    import datetime as dt
    import hashlib
    led = Ledger.load(book, root)
    lid = f"uid-{book}-sync-{hashlib.sha256(label.encode()).hexdigest()[:12]}"
    if any(d.get("id") == lid for d in led.lines) or any(d.get("label") == label for d in led.lines):
        if not reconfirm:
            return False
    # 12-13 後汉书 27／30：两台机器各自没见到对方的标记就都写同一个 id（label 的哈希）、内容（ts／by）不同，推库撞「同主键内容不同」。
    # 所以新写的标记 id 一律带时间＋写者尾巴，不同机器不会撞键；「已有同一笔」仍按老 id（无尾巴）或同 label 判。
    from .ledger import default_by, make_line
    lid += "-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + hashlib.sha256(default_by().encode()).hexdigest()[:4]
    taken = {d.get("id") for d in led.lines}
    n, base = 2, lid
    while lid in taken:                  # 同一秒同一写者再记一笔（reconfirm）：加序号
        lid, n = f"{base}-{n}", n + 1
    d = make_line(book, 0, None, {}, src=src)
    d["id"] = lid
    d["label"] = label
    led.append([d])
    return True


def book_enabled(root=None) -> bool:
    """这部书启用了 u：书的账目录（``<feedback>/uid``，一个工作区一部书）里已有任一册账。
    没 book-text 的册（如全唐文 031 起）没法从 book-text init，靠它判断标 main 时要不要按 main 包首次入账。"""
    from pathlib import Path
    from .ledger import default_root
    r = Path(root) if root else default_root()
    return r.is_dir() and any(r.glob("*.jsonl"))
