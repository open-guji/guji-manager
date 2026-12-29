"""防重录：人裁按旧格号再写一遍（A20 CV0 12-25，殿本 06 册 11-13 批 10 条、01 册 u3722）。

事故：重切后页号变了，同一张原票（早先已录、后来经 rekey 改到现格）又被按**旧格号**重录一遍；事件里的 u 是旧号解析到的
「现占这个号的另一个字」的 u，框闸和「事件 u＝格号现 u」都拦不住。判据（CV3／CV0 同一条）：
同一册、同一个 cellKey、同一个字、批不同、**u 不同**的人裁已经在库里 → 这条新写的疑似按旧号重录，拒写、列单。
也认 rekey 链：已有行的 ``target.anchor.migrated_from.key`` 等于新事件的 cellKey（该票曾在这个旧号上）也算同票。
只管 level=human／reader 的 confirm；AI 级、非单字（unit≠cell）、没有字的不管。

没有 u 的人裁：缺省只报数不拒（纳兰词等书的人裁一向不带 u）；``require_u=True``（keep-human、cellvotes draft 这类按格号找格的口子）拒写。
开关 ``GUJI_OLDKEY_GUARD=off|warn|reject``（缺省 reject）。库里行用 ``DecisionsClient.iter(ws, book=册, level=…, cache=True)`` 一册读一次。
"""
from __future__ import annotations
from . import waive as _waive

import os
from collections import defaultdict

LEVELS = ("human", "reader")


def mode() -> str:
    v = os.environ.get("GUJI_OLDKEY_GUARD", "").strip().lower()
    if not _waive.refuse_off("GUJI_OLDKEY_GUARD"):
        return "off"
    return v if v == "warn" else "reject"


def _base(b) -> str:
    return str(b or "").split("~", 1)[0]


#: 单字人裁：有字的 confirm，和「确认空」类（以图代字、残损；12-28 GUJI-905 起加切坏、认不出、非字、判无字：没有字的裁定同样绑在格上，
#: 按旧格号重录会套到现占这个号的另一格）。有 u 的空值裁定同 u 照用（只拦「同号同结论、不同 u、不同批」）。
EMPTY_KINDS = ("figure", "damaged", "seg_defect", "unrec", "not_a_char", "nochar_ack")
KINDS = ("confirm", *EMPTY_KINDS)


def _val(r: dict) -> str:
    """这条人裁的「字」：有字就是字；确认空的（figure／damaged 等无字）用 <kind> 当签名，同类才算同一个结论。"""
    v = str(r.get("value") or "").strip()
    if v:
        return v
    k = r.get("kind")
    return f"<{k}>" if k in KINDS and k != "confirm" else ""


def _from_key(r: dict) -> str | None:
    ev = ((r.get("extra") or {}).get("_ev") or {}) if isinstance(r.get("extra"), dict) else {}
    a = (ev.get("target") or {}).get("anchor") if isinstance(ev.get("target"), dict) else None
    mf = (a or {}).get("migrated_from") if isinstance(a, dict) else None
    k = mf.get("key") if isinstance(mf, dict) else None
    return str(k) if k else None


def _same(a: str, b: str) -> bool:
    """同字：一样，或在异体表里登记为同义异体（别／別：keep-human 改标会把老字换成规范字）。"""
    if a == b:
        return True
    if a.startswith("<") or b.startswith("<"):      # 一边是「确认空」一边是字：不是同一个结论
        return False
    try:
        from ._cv import are_variants          # 叶子依赖（不导入 ai_hold，免得成 import 环）
        from .near_pairs import non_variant_pairs, registry_variant_pairs
        pr = frozenset((a, b))
        if pr in non_variant_pairs():          # 通假／异义对不是同字
            return False
        return pr in registry_variant_pairs() or bool(are_variants(a, b))
    except Exception:  # noqa: BLE001
        return False


def index_rows(rows) -> dict:
    """已有人裁行 → {cellKey: [(u, 批基名, id, 字)]}；rekey 链上的旧号也进（migrated_from.key）。"""
    idx: dict = defaultdict(list)
    for r in rows:
        if r.get("kind") not in (None, *KINDS) or r.get("unit", "cell") != "cell" or r.get("level") not in LEVELS:
            continue
        v = _val(r)
        if not v or r.get("u") is None:
            continue
        ent = (r.get("u"), _base(r.get("batch")), r.get("id"), v)
        idx[str(r.get("cellKey") or "")].append(ent)
        fk = _from_key(r)
        if fk:
            idx[fk].append(ent)
    return idx


def conflicts(inputs: list[dict], idx_by_book: dict, require_u: bool = False) -> list[dict]:
    """新写的事件 inputs 对已有行索引（按册）逐条核。→ [{id, book, cellKey, u, value, why, with}]。"""
    out = []
    for i in inputs:
        if i.get("unit", "cell") != "cell" or i.get("kind") not in (None, *KINDS) or i.get("level") not in LEVELS:
            continue
        v, key, u = _val(i), str(i.get("cellKey") or ""), i.get("u")
        if not v or not key:
            continue
        if u is None:
            if require_u or str(i.get("batch") or "").startswith(("H-keep-human", "keep-human")):
                out.append({"id": i.get("id"), "book": i.get("book"), "cellKey": key, "u": None, "value": v, "why": "没有 u（按格号找格的口子不写）", "with": []})
            continue
        hits = [e for e in (idx_by_book.get(str(i.get("book") or "")) or {}).get(key, [])
                if e[0] != u and e[1] != _base(i.get("batch")) and _same(e[3], v)]
        if hits:
            out.append({"id": i.get("id"), "book": i.get("book"), "cellKey": key, "u": u, "value": v,
                        "why": "同册同号同字，库里同一票早已在另一个 u 上裁过（疑按旧格号重录）", "with": [f"u{h[0]} {h[2]}" for h in hits[:3]]})
    return _siblings(inputs, out)


SIBLING_MIN = 2          # 同一张单（request_id）里已判重录的条数 ≥ 这个数，同单其余的也算疑重录


def _siblings(inputs: list[dict], hit: list[dict]) -> list[dict]:
    """整张单被按旧号再录一遍时，个别格在库里找不到更早同票（rekey 记录断了、或原先没有 u）：同一张单（extra.request_id）里已判重录的
    有 SIBLING_MIN 条以上，同单其余带 u／确认空的事件也一并拒（殿本 06 册 11-13 批 06:41:3:12，ZM 12-25）。"""
    from collections import Counter
    rid = lambda i: str(((i.get("extra") or {}) if isinstance(i.get("extra"), dict) else {}).get("request_id") or "")   # noqa: E731
    byid = {str(i.get("id")): i for i in inputs}
    cnt = Counter(rid(byid[str(h["id"])]) for h in hit if str(h["id"]) in byid and rid(byid[str(h["id"])]))
    bad = {r for r, n in cnt.items() if n >= SIBLING_MIN}
    done = {str(h["id"]) for h in hit}
    out = list(hit)
    for i in inputs:
        if str(i.get("id")) in done or rid(i) not in bad or i.get("unit", "cell") != "cell" or i.get("level") not in LEVELS or i.get("kind") not in (None, *KINDS):
            continue
        out.append({"id": i.get("id"), "book": i.get("book"), "cellKey": str(i.get("cellKey") or ""), "u": i.get("u"), "value": _val(i),
                    "why": f"同一张单（{rid(i)}）里已有 {cnt[rid(i)]} 条判为旧号重录，整张单疑重录", "with": []})
    return out


def check(ws: str, inputs: list[dict], client=None, *, require_u: bool = False, branch: str = "main", raise_: bool = True) -> list[dict]:
    """推库前核。mode=reject 且有冲突抛 ValueError（列单在消息里）；warn 只打印；off 不查。→ 冲突列表。"""
    m = mode()
    if m == "off":
        return []
    cand = [i for i in inputs if i.get("unit", "cell") == "cell" and i.get("kind") in (None, *KINDS) and i.get("level") in LEVELS and _val(i)]
    if not cand:
        return []
    books = sorted({str(i.get("book") or "") for i in cand})
    if client is None:
        from .decisions_client import DecisionsClient
        client = DecisionsClient(branch=branch)
    idx_by_book = {}
    for b in books:
        rows = []
        try:
            for lv in LEVELS:
                rows.extend(client.iter(ws, book=b, level=lv, cache=True, ttl=600))      # 一次核完所有册，中途不因 45 秒过期重拉
        except Exception as e:  # noqa: BLE001 —— 读不到已有人裁就没法核，不放行
            raise ValueError(f"读不到 {ws} {b} 册已有人裁（{type(e).__name__}: {str(e)[:80]}），旧格号重录核不了，这一批不写") from e
        idx_by_book[b] = index_rows(rows)
    bad = conflicts(inputs, idx_by_book, require_u=require_u)
    if bad:
        msg = f"{len(bad)} 条人裁疑似按旧格号重录或没有 u，不写、列单：" + "；".join(
            f"{b['id']}（{b['book']}册 {b['cellKey']} u={b['u']} 字{b['value']}：{b['why']}{' ' + ','.join(b['with']) if b['with'] else ''}）" for b in bad[:8])
        if m == "reject" and raise_:
            raise OldKeyConflict(msg, bad)
        if m == "reject":
            return bad
        import sys
        print("⚠ " + msg, file=sys.stderr)
    return bad


class OldKeyConflict(ValueError):
    def __init__(self, msg, rows):
        super().__init__(msg)
        self.rows = rows
