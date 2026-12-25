"""待审条目格号校验闸（ZM 12-03 要、GM2 做）：开着的待审条目带的 u 必须在**中心库**字格身份账里，且账里该格号现指这个 u。

起因：12-02 02:43 一次 ``guji land`` 带着一份没入账的切分（38 册 p66 单页试跑）往殿本 38 册开了 4 条待审，
u40963／u40966 超出中心账 u_max（40919），u10037／u10041 在账里指的是邻格——网站上框、图、字三者错位（ZM 已撤）。
promote 有 ``uid_gap_pages`` 闸，land 和推库原先没有。ZM 自检脚本：ai-team ``domain/文本/降待审/殿本/pending_u_audit.py``。

两处用（同一套判法）：

- ``db push``／``db sync``（含 ``--only``、git 导入）：``importer.import_scans`` 里，**这次新推的**条目行（插入／改动）
  里、每条最后一版是 ``open`` 且带 u 的，逐条核；库里已有的旧行不翻旧账。
- ``guji land --apply``：存条目之前先核这次要追加的行，不过就整册不写不推（免得本机留下推不上去的条目）。

判法（同 ``pending_u_audit.py``）：

- ``u_not_in_ledger``：账里没发过这个 u（多半是没入账的切分落了地）；
- ``key_u_mismatch``：账里有这个 u，但条目格号现在指的不是它（错格）。

**不拦**：没带 u 的条目（殿本「无 u 四格」38:66:5:-1、38:66:5:6b、05:115:2:6a、01:46:2:-1 挂 bbox 的待审条目就是这样，
CV0 12-02 定不给 u，等下次重切再绑）；非 open 的条目（撤下、已裁、关掉）；册没有身份账的书。

账以哪份为准：这次推库里同时带着的账文件（推完就是库里的样子）> 中心库里的账 > （仅 land 连不上库时）本机账。

应急放行：``GUJI_ALLOW_PENDING_U_GAP=1``（只给知道自己在干什么的人；放行后要补 advance 或撤条目）。
"""
from __future__ import annotations

import json
import os
from collections.abc import Iterable
from pathlib import PurePosixPath

ALLOW_ENV = "GUJI_ALLOW_PENDING_U_GAP"
PENDING_DIR = ("feedback", "lists", "pending")
PENDING_SUFFIX = ".items.jsonl"
UID_DIR = "feedback/uid/"
FIX = ("先 promote 该页切分、guji uid advance <册> 入账并推库，再 land；或把这几条 withdraw。"
       "单页试跑不要 land（ZM 12-03）")


class PendingUidRefused(RuntimeError):
    """待审条目带的 u 不在中心账里，或格号与 u 对不上。"""


def chapter_of(rel: str) -> str:
    return PurePosixPath(rel).name[: -len(PENDING_SUFFIX)]


def _bare(cell: str) -> str:
    """``vol38:66:4:5``／``38:66:4:5`` → ``66:4:5``；已是三段的照旧。"""
    s = str(cell).strip()
    return s.split(":", 1)[1] if s.count(":") == 3 else s


def ledger_rel_for(chapter: str, ledger_rels: Iterable[str]) -> str | None:
    """条目文件的章（册）→ 同工作区的身份账文件 ``feedback/uid/<册>.jsonl``。
    先认同名，再认 ``vol<册>``，再按数值认（册号位数统一，``1`` ↔ ``01``）。找不到 → None（这册没账，不核）。"""
    stems = {PurePosixPath(r).name[: -len(".jsonl")]: r for r in ledger_rels
             if r.startswith(UID_DIR) and r.endswith(".jsonl")}
    for name in (chapter, f"vol{chapter}"):
        if name in stems:
            return stems[name]
    if chapter.isdigit():
        n = int(chapter)
        for s, r in sorted(stems.items()):
            d = s[3:] if s.startswith("vol") else s
            if d.isdigit() and int(d) == n:
                return r
    return None


def parse_ledger(raws: Iterable[str]) -> list[dict]:
    out = []
    for raw in raws:
        raw = raw.strip()
        if not raw:
            continue
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("kind") == "uid_ledger":
            out.append(d)
    return out


def ledger_view(lines: list[dict]) -> tuple[set[int], dict[str, int]]:
    """(发过的全部 u, 现行 裸格号→u)。现行＝各页最后一行（不算 view 别名行），同 ``uid.ledger.Ledger``。"""
    from pathlib import Path

    from ..uid.ledger import Ledger
    allu: set[int] = set()
    for d in lines:
        allu |= {int(v) for v in (d.get("map") or {}).values()}
        allu |= {int(x["u"]) for x in d.get("lineage") or [] if "u" in x}
    led = Ledger(book="", path=Path("-"), lines=[d for d in lines if "page" in d and "map" in d])
    cur = {_bare(k): int(v) for k, v in led.current().items()}
    return allu, cur


def latest_rows(rows: Iterable[dict]) -> dict[str, dict]:
    """条目行（按文件顺序）→ 每个 id 的最后一版。"""
    out: dict[str, dict] = {}
    for r in rows:
        if isinstance(r, dict) and r.get("id"):
            out[r["id"]] = r
    return out


def audit(items: Iterable[dict], ledger_lines: list[dict], *, where: str = "") -> list[dict]:
    """核这些条目（每条传最后一版）。→ 问题清单 ``[{kind, where, cell, u, ledger_u, id, src, at}]``。"""
    allu, cur = ledger_view(ledger_lines)
    bad = []
    for r in items:
        if r.get("state") != "open":
            continue
        u = r.get("u")
        if not (isinstance(u, int) and not isinstance(u, bool)):
            continue                                  # 没 u 的不拦（无 u 四格等挂 bbox 的条目）
        cell = _bare(r.get("cell") or "")
        base = {"where": where, "cell": cell, "u": u, "id": r.get("id"), "src": r.get("src"), "at": r.get("at")}
        if u not in allu:
            bad.append({"kind": "u_not_in_ledger", **base, "ledger_u": cur.get(cell)})
        elif cur.get(cell) != u:
            bad.append({"kind": "key_u_mismatch", **base, "ledger_u": cur.get(cell)})
    return bad


def show(bad: list[dict], n: int = 12) -> str:
    def one(b):
        tail = "账里没有这个 u" if b["kind"] == "u_not_in_ledger" else f"账里该格现为 u{b['ledger_u']}"
        return f"{b['where']}{':' if b['where'] else ''}{b['cell']} u{b['u']}（{tail}）"
    return "；".join(one(b) for b in bad[:n]) + (" …" if len(bad) > n else "")


def message(bad: list[dict]) -> str:
    n1 = sum(b["kind"] == "u_not_in_ledger" for b in bad)
    return (f"{len(bad)} 条开着的待审条目格号与中心库字格身份账对不上（u 不在账 {n1}、格号与 u 错位 {len(bad) - n1}），"
            f"拒落：{show(bad)}。{FIX}。确要照推设 {ALLOW_ENV}=1")


def allowed() -> bool:
    return os.environ.get(ALLOW_ENV) == "1"


# ── 推库（importer.import_scans）用 ──

def central_ledger(cur, ws: str, rel: str) -> list[dict]:
    # 只取判法要的键（不拉 boxes／chars，殿本一册账几 MB 大半是框）
    head = ("SELECT json_object('kind', json_extract(raw, '$.kind'), 'page', json_extract(raw, '$.page'), "
            "'view', json_extract(raw, '$.view'), 'map', json(coalesce(json_extract(raw, '$.map'), '{}')), "
            "'lineage', json(coalesce(json_extract(raw, '$.lineage'), '[]'))) ")
    cur.execute(head + "FROM uid_ledger WHERE ws = %s AND src_path = %s ORDER BY src_line", (ws, rel))
    rows = cur.fetchall()
    return parse_ledger(str(r[0]) for r in rows)


def central_ledger_rels(cur, ws: str) -> set[str]:
    cur.execute("SELECT DISTINCT src_path FROM uid_ledger WHERE ws = %s", (ws,))
    return {str(r[0]) for r in cur.fetchall()}


def _drop_unchanged(cur, ws: str, check: list[dict]) -> list[dict]:
    """去掉与中心库现行条目 (u, cell, state) 完全相同的：存量错的只留给 ``pending stats`` 告警，不拦这次推库（12-24 WYG 汉书 13/26/27/30）。
    读不到中心库就原样返回（宁可多核）。"""
    ids = [str(d["id"]) for d in check if d.get("id")]
    if not ids:
        return check
    cur_state: dict[str, tuple] = {}
    try:
        for i in range(0, len(ids), 200):
            part = ids[i:i + 200]
            cur.execute(f"SELECT item_id, u, cell, state FROM pending_live WHERE ws = %s AND item_id IN ({', '.join(['%s'] * len(part))})",
                        (ws, *part))
            for r in cur.fetchall():
                cur_state[str(r[0])] = (r[1], str(r[2]), str(r[3]))
    except Exception:                                  # noqa: BLE001
        return check
    return [d for d in check if cur_state.get(str(d.get("id"))) != (d.get("u"), str(d.get("cell")), str(d.get("state")))]


def check_push(cur, ws: str, pending_rows: list, pending_new_keys: set, event_rows: list) -> list[dict]:
    """一个工作区这次推库要核的条目。``pending_rows``／``event_rows`` 是本次扫描里（范围内）的 Row，
    ``pending_new_keys`` 是这次要插入／改动的条目行主键 (src_path, src_line)。"""
    touched = {k[0] for k in pending_new_keys}
    if not touched:
        return []
    local_led: dict[str, list[str]] = {}
    for r in sorted((r for r in event_rows if r.src_path.startswith(UID_DIR)), key=lambda r: r.src_line):
        local_led.setdefault(r.src_path, []).append(r.raw)
    central_rels: set[str] | None = None
    bad: list[dict] = []
    for rel in sorted(touched):
        rows = sorted((r for r in pending_rows if r.src_path == rel), key=lambda r: r.src_line)
        latest: dict[str, tuple[int, dict]] = {}
        for r in rows:
            try:
                d = json.loads(r.raw)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("id"):
                latest[d["id"]] = (r.src_line, d)
        check = [d for line, d in latest.values() if (rel, line) in pending_new_keys]
        check = _drop_unchanged(cur, ws, check)        # 整理（compact）把行号重排后全册都成「新行」：u／格号／状态同中心现行的不算本次改动
        if not any(isinstance(d.get("u"), int) and d.get("state") == "open" for d in check):
            continue
        ch = chapter_of(rel)
        lrel = ledger_rel_for(ch, local_led)
        if lrel is not None:
            lines = parse_ledger(local_led[lrel])     # 账文件跟着这次一起推：推完库里就是本机这份（只追加）
        else:
            if central_rels is None:
                central_rels = central_ledger_rels(cur, ws)
            lrel = ledger_rel_for(ch, central_rels)
            if lrel is None:
                continue                               # 这册没有身份账：不核
            lines = central_ledger(cur, ws, lrel)
        if lines:
            bad += audit(check, lines, where=f"{ws}/{PurePosixPath(rel).parts[3]}/{ch}")
    return bad
