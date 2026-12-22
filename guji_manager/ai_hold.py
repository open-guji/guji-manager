"""暂不落的 AI 级裁定批次（tools/dianjiao/ai_hold/暂不落AI批次.tsv：ws、批次 fnmatch、原因、谁放开）。GM2 12-22，QTW 要。
管 manager 自己落 AI 字的路：land-web --include-ai（event_votes）、decision ai-gap／consumed-sweep --ai 的「可补」名单。
人裁（level=human／reader）永远不受影响。cv 重放／collect 读裁定库那条路不过这里（要在那边另跳）。"""
from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import Path

_F = Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "ai_hold" / "暂不落AI批次.tsv"


def hold_rules() -> list[tuple[str, str, str]]:
    out = []
    try:
        for ln in _F.read_text(encoding="utf-8").splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 2:
                out.append((c[0], c[1], c[2] if len(c) > 2 else ""))
    except OSError:
        pass
    return out


def held(ws: str, batch: str | None, level: str | None = "ai") -> str | None:
    """这条 AI 级裁定该不该暂不落：命中返回原因，否则 None。人裁不拦。"""
    if level in ("human", "reader") or not batch:
        return None
    for w, pat, why in hold_rules():
        if w == ws and fnmatchcase(str(batch), pat):
            return why or "暂不落"
    return None


_R = _F.with_name("撤放行格.tsv")


def retracted(ws: str, book: str) -> dict[int, frozenset]:
    """已撤放行的 AI 字 {u: {旧字}}（``撤放行格.tsv``：ws、册、u、旧字逗号分隔）。册号 '60'／'060' 按数字对。"""
    out: dict[int, set] = {}
    try:
        for ln in _R.read_text(encoding="utf-8").splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 4 and c[0] == ws and _same_vol(c[1], book):
                out.setdefault(int(c[2]), set()).update(x for x in c[3].split(",") if x)
    except OSError:
        pass
    return {u: frozenset(v) for u, v in out.items()}


def _same_vol(a: str, b: str) -> bool:
    return a == b or (a.isdigit() and b.isdigit() and int(a) == int(b))


def block_new(ws: str, book: str, client=None) -> dict[int, frozenset]:
    """换包／land 落文本前的拦字表 {u: {不许从新包写进来的字}}：①已撤放行的旧字（``retracted``）；
    ②该 ws 在暂不落名单里有规则时，本册命中名单批次的 AI 级 confirm 值（同 u 无人裁才拦）。名单为空、读不到库就只剩①。"""
    out = {u: set(v) for u, v in retracted(ws, book).items()}
    if any(w == ws for w, _p, _r in hold_rules()):
        try:
            from .decisions_client import DecisionsClient
            dc = client or DecisionsClient()
            names = {book, book.zfill(3)} if book.isdigit() else {book}

            def pull(level):
                rows = []
                for b in names:
                    cur = 0
                    while True:
                        page, cur, more = dc.rows_page(ws, since_seq=cur, level=level, book=b)
                        rows += [r for r in page if r.get("kind") == "confirm" and r.get("u") is not None]
                        if not more:
                            break
                return rows
            hum = {int(r["u"]) for lv in ("human", "reader") for r in pull(lv) if lv == "human" or r.get("confirmed")}
            for r in pull("ai"):
                if r.get("value") and int(r["u"]) not in hum and held(ws, r.get("batch"), "ai"):
                    out.setdefault(int(r["u"]), set()).add(r["value"])
        except Exception:  # noqa: BLE001 —— 读不到库：只用已撤清单
            pass
    return {u: frozenset(v) for u, v in out.items()}


_REV = _F.with_name("已复核批.tsv")
_HOLDV = _F.with_name("暂缓册.tsv")


def reviewed_batches(ws: str) -> dict[str, str]:
    """已复核的 AI 放行批 {批名: 复核人}（``已复核批.tsv``，精确批名）。定时收单只对这些批带 --include-ai。"""
    out = {}
    try:
        for ln in _REV.read_text(encoding="utf-8").splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 3 and c[0] == ws:
                out[c[1]] = c[2]
    except OSError:
        pass
    return out


def is_reviewed(ws: str, batch: str | None) -> bool:
    return bool(batch) and batch in reviewed_batches(ws)


def held_vols(ws: str) -> dict[str, str]:
    """暂缓册 {册: 原因}（``暂缓册.tsv``）。"""
    out = {}
    try:
        for ln in _HOLDV.read_text(encoding="utf-8").splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 2 and c[0] == ws:
                out[c[1]] = c[2] if len(c) > 2 else "暂缓"
    except OSError:
        pass
    return out


_BH = _F.with_name("不落人裁格.tsv")


def blocked_human(ws: str, book: str, u: int) -> str | None:
    """这格的人裁不许 land-web 落（``不落人裁格.tsv``：ws、册、u、原因）：人裁记录本身不改，只拦落字。解除＝删那一行。命中返回原因。"""
    try:
        for ln in _BH.read_text(encoding="utf-8").splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 3 and c[0] == ws and _same_vol(c[1], book) and c[2].strip() == str(u):
                return c[3] if len(c) > 3 else "不落"
    except OSError:
        pass
    return None
