"""提交信息里的「依据」行（GM4 12-22 定，总管同意）：``依据: 类型｜格号,格号｜图或记录位置``。

类型固定五种：图（原图；位置＝页图路径或图 sha）、参校（参校本名＋页）、同位（新包同页邻格号）、事件（text_decision 事件 id）、点选（审阅页文档 id＋点选时刻）。
  * 落用户指定字（put_char）的依据只认「事件」「点选」；
  * 少字放行（真字变占位符、删真字格）的依据只认「图」「参校」「同位」；
  * 没有依据（或依据不成立）＝保旧字、转待审。
解析时**核依据真的存在**（写了不算）：图＝路径在给定根目录下存在、或是 ≥8 位十六进制 sha；事件＝id 形状对且 ``event_exists`` 回调认得（没给回调只核形状，``checked`` 标 ``format``）；
同位＝点名的邻格在新包同页、列差≤1、行差≤3、且字与被放行的旧字相同；参校／点选只核形状（有页号／有文档 id 与时刻）。
book-text 是公开仓：位置里不许带会员号、邮箱、令牌（同 ai-team ``process/pre_push_check.py`` 的规则，改一边要同改另一边），带了这条依据作废。
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

KINDS = ("图", "参校", "同位", "事件", "点选")
FOR_PUT_CHAR = frozenset({"事件", "点选"})
FOR_RELEASE_LOSS = frozenset({"图", "参校", "同位"})
_LINE = re.compile(r"^\s*依据\s*[:：]\s*(.+?)\s*$", re.M)
_CELL = re.compile(r"^(-?\d+):(-?\d+):(\d+)([ab]{0,2})(?:\.\d+)?$")
_SHA = re.compile(r"^[0-9a-f]{8,64}$")
_EVT = re.compile(r"^evt_[\w-]{6,}$")
#: 同 ai-team process/pre_push_check.py 的 PATS（公开仓不放这些）
LEAK_PATS = [r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}", r"\b(ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{16,}",
             r"\beyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}", r"[Bb]earer\s+[A-Za-z0-9._-]{20,}",
             r"\b(session|user|member|cse|cmsg)_[0-9A-Za-z]{16,}", r"(会员号|member_?id|account_?id)\s*[:=：]\s*\S{6,}",
             r"\bmember:[A-Z0-9]{8}\b", r"\banon:[0-9a-f]{12,}"]


@dataclass
class Evidence:
    kind: str
    cells: list[str]
    loc: str
    raw: str
    ok: bool = False
    checked: str = ""            # format／exists／neighbor：核到哪一层
    why: str = ""                # 不成立的原因
    errors: list[str] = field(default_factory=list)


def leaks(text: str) -> bool:
    return any(re.search(p, text) for p in LEAK_PATS)


def parse(message: str) -> list[Evidence]:
    """从提交信息取全部依据行（形状错的也返回，ok=False 带原因）。"""
    out: list[Evidence] = []
    for raw in _LINE.findall(message or ""):
        parts = [p.strip() for p in raw.split("｜")]
        if len(parts) != 3 or not all(parts):
            out.append(Evidence("", [], "", raw, False, "", "要写成 类型｜格号,格号｜位置 三段，缺一段不算"))
            continue
        kind, cells, loc = parts
        cl = [c.strip() for c in re.split(r"[,，、]", cells) if c.strip()]
        ev = Evidence(kind, cl, loc, raw)
        if kind not in KINDS:
            ev.why = f"类型「{kind}」不认，只认 {'、'.join(KINDS)}"
        elif not cl or not all(_CELL.match(c) for c in cl):
            ev.why = "格号写法不对（页:列:格，半格带 a／b）"
        elif leaks(raw):
            ev.why = "位置里带了会员号／邮箱／令牌（公开仓不许），依据作废"
        out.append(ev)
    return out


def verify(ev: Evidence, *, roots: list[str | Path] | None = None, event_exists=None, event_check=None, new_char: dict | None = None,
           old_chars: dict[str, str] | None = None) -> Evidence:
    """核依据是否成立（就地填 ok／checked／why）。``roots``：图路径的查找根（缺省取环境变量 GUJI_EVIDENCE_ROOTS，冒号分隔）；
    ``event_check(事件id, u, 字)->(ok, 原因)``：查中心库（见 ``make_event_check``），核事件指的是这格 u、值就是要写的字、没被后来的裁定盖掉，
    要 ``new_char`` 给出每格的 u 与现字；``event_exists(id)->bool`` 是只问存在的旧回调；两个都没给只核形状（``checked=format``，shadow 期单独计数）；
    ``new_char``＋``old_chars``（{格号: 旧字}）给「同位」用。"""
    if ev.why:
        return ev
    k, loc = ev.kind, ev.loc
    if k == "图":
        if _SHA.match(loc):
            ev.ok, ev.checked = True, "format"
            return ev
        rs = [Path(r) for r in (roots if roots is not None else [x for x in os.environ.get("GUJI_EVIDENCE_ROOTS", "").split(":") if x])]
        p = Path(loc)
        if p.is_absolute():
            hit = p.exists()
        else:
            hit = any((r / p).exists() for r in rs)
        ev.ok, ev.checked = hit, "exists"
        if not hit:
            ev.why = f"图位置找不到：{loc}"
    elif k == "事件":
        eid = loc.split()[0] if loc.split() else ""
        if not _EVT.match(eid):
            ev.why = "事件依据要写 text_decision 事件 id（evt_…）"
        elif event_check is not None:
            cells = {x["a"]: x for pg in (new_char or {}).get("pages", []) for col in pg.get("columns", []) for x in col.get("cells", [])}
            ev.checked = "exists"
            for c in ev.cells:
                x = cells.get(c)
                if x is None or x.get("u") is None:
                    ev.why = f"格 {c} 在新文本里没有，或没有 u，核不了事件"
                    break
                try:
                    good, why = event_check(eid, int(x["u"]), x.get("c") or "")
                except Exception as e:  # noqa: BLE001 —— 查不到库按没依据
                    good, why = False, f"查中心库失败：{type(e).__name__}: {e}"
                if not good:
                    ev.why = why
                    break
            ev.ok = not ev.why
        elif event_exists is None:
            ev.ok, ev.checked = True, "format"
        else:
            ev.ok, ev.checked = bool(event_exists(eid)), "exists"
            if not ev.ok:
                ev.why = f"中心库里查不到事件 {eid}"
    elif k == "点选":
        if re.search(r"\S+", loc) and re.search(r"\d{4}-\d{2}-\d{2}|\d{1,2}:\d{2}|T\d{2}", loc):
            ev.ok, ev.checked = True, "format"
        else:
            ev.why = "点选依据要写审阅页文档 id＋点选时刻"
    elif k == "参校":
        if re.search(r"\d", loc):
            ev.ok, ev.checked = True, "format"
        else:
            ev.why = "参校依据要写参校本名＋页"
    elif k == "同位":
        nb = [x.strip() for x in re.split(r"[,，、]", loc) if _CELL.match(x.strip())]
        if not nb or new_char is None or old_chars is None:
            ev.why = "同位依据要写新包同页邻格号，且需新包与旧字才能核"
            return ev
        newc = {a: x.get("c") for pg in new_char.get("pages", []) for col in pg.get("columns", []) for x in col.get("cells", []) for a in [x["a"]]}
        good = True
        for cell in ev.cells:
            m = _CELL.match(cell)
            want = (old_chars or {}).get(cell)
            if not m or not want:
                good = False
                break
            ok1 = False
            for n in nb:
                mn = _CELL.match(n)
                if mn and mn[1] == m[1] and abs(int(mn[2]) - int(m[2])) <= 1 and abs(int(mn[3]) - int(m[3])) <= 3 and newc.get(n) == want:
                    ok1 = True
            good = good and ok1
        ev.ok, ev.checked = good, "neighbor"
        if not good:
            ev.why = "同位邻格不在新包同页（列差≤1、行差≤3）或字与旧字不同"
    return ev


def covers(evs: list[Evidence], cell: str, allowed: frozenset[str]) -> Evidence | None:
    """有没有一条成立的、类型在 allowed 里的依据点名了这一格。"""
    for e in evs:
        if e.ok and e.kind in allowed and cell in e.cells:
            return e
    return None


BULK_AFTER = 20      # 逐格查到第 21 个不同的 u 起，改整册拉到本机


def make_event_check(ws: str, book: str, dc=None):
    """查中心库 text_decision 的事件核对回调：只按 (ws, book, u) 走已有索引 text_decision_cell，不 LIKE、不整表扫；
    查到这格 u 的全部决定，核：①有这个 id 且就是这格 u；②它是用户级（level=human，或 level=reader 且已确认）；③值＝要写的字；
    ④之后没有别的值的已确定／人裁决定把它盖掉。读不到库抛异常（verify 按没依据处理）。"""
    if dc is None:
        from .decisions_client import DecisionsClient
        dc = DecisionsClient()
    cache: dict[int, list[dict]] = {}

    bulk: dict[int, list[dict]] = {}        # 查的格多了，整册人裁／读者票拉一次、按 u 在本机找（逐格 decision/list 一天 1,990 次共 1.11 亿行，12-23）
    state = {"bulk": False}

    def load_bulk() -> None:
        for level in ("human", "reader"):
            cur = 0
            while True:
                page, cur, more = dc.rows_page(ws, since_seq=cur, level=level, book=book, cache=True)
                for r in page:
                    if r.get("u") is not None:
                        bulk.setdefault(int(r["u"]), []).append(r)
                if not more:
                    break
        state["bulk"] = True

    def rows(u: int) -> list[dict]:
        if len(cache) >= BULK_AFTER and not state["bulk"]:
            load_bulk()
        if state["bulk"]:
            return bulk.get(u, [])
        if u not in cache:
            out, after = [], None
            while True:
                page, after = dc.list_page(ws, book=book, u=u, after=after)
                out += page
                if not after:
                    break
            cache[u] = out
        return cache[u]

    def check(eid: str, u: int, char: str) -> tuple[bool, str]:
        rs = rows(u)
        me = next((r for r in rs if r.get("id") == eid), None)
        if me is None:
            return False, f"中心库里这格（u{u}）查不到事件 {eid}"
        lv = me.get("level")
        from .reader_vote import human_like, anon_self_confirmed
        if not human_like(me):
            return False, f"事件 {eid} 不是用户级（level={lv}，confirmed={me.get('confirmed')}）"
        if (me.get("value") or "") != char:
            return False, f"事件 {eid} 的值「{me.get('value')}」不是要写的字「{char}」"
        later = [r for r in rs if (r.get("ts") or "") > (me.get("ts") or "") and (r.get("value") or "") != (me.get("value") or "")
                 and (r.get("level") == "human" or (r.get("confirmed") and not anon_self_confirmed(r)))]
        if later:
            return False, f"事件 {eid} 之后 u{u} 又有裁定「{later[-1].get('value')}」（{later[-1].get('id')}）盖掉了它"
        return True, ""

    return check


def lazy_event_check(ws_dir, book: str):
    """给 do_book／CI 用：第一次真有「事件」依据要核时才连中心库（没有事件依据就不碰库）。工作区 id 取 workspace.yaml 的 id。
    读不到工作区／库时返回的回调抛异常，verify 按没依据处理。"""
    box: dict = {}

    def check(eid: str, u: int, char: str):
        if "f" not in box:
            from .datastore.pull import workspace_id
            try:
                box["f"] = make_event_check(workspace_id(ws_dir), str(book))
            except SystemExit as e:           # workspace_id 读不到工作区会 SystemExit：不许带着整个进程退出
                raise RuntimeError(f"读不到工作区：{e}") from None
        return box["f"](eid, u, char)

    return check
