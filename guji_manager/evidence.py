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
_CELL = re.compile(r"^(-?\d+):(-?\d+):(\d+)([ab]?)(?:\.\d+)?$")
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


def verify(ev: Evidence, *, roots: list[str | Path] | None = None, event_exists=None, new_char: dict | None = None,
           old_chars: dict[str, str] | None = None) -> Evidence:
    """核依据是否成立（就地填 ok／checked／why）。``roots``：图路径的查找根（缺省取环境变量 GUJI_EVIDENCE_ROOTS，冒号分隔）；
    ``event_exists(id)->bool``：事件查得到；``new_char``＋``old_chars``（{格号: 旧字}）给「同位」用。"""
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
        if not _EVT.match(loc.split()[0] if loc.split() else ""):
            ev.why = "事件依据要写 text_decision 事件 id（evt_…）"
        elif event_exists is None:
            ev.ok, ev.checked = True, "format"
        else:
            eid = loc.split()[0]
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
