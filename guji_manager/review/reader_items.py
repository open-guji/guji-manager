"""读者改字意见 → 待审条目（反馈与校对合并 P2，2026-12-10）。

读者在阅读页「改字」「报错」提的单格意见，原来走意见池（``guji opinions``）另一条线；现在把它变成待审条目的一种来源，
和机器、AI 开的条目走同一套：精校页投票 → 裁定事件（web_vote）→ ``pending-settle`` → 落 book-text。

做法（只动条目，不碰意见池里的记录）：
- 取池里**还没定**的改字意见（渠道 ``charfix``、类别 ``wrong``、建议是单个字、带 ``u``；状态 new／to_user／discussing）；
- 同 ``u`` 已有开着的条目 → 把读者字并进候选（``cands.list`` 末尾加 ``{c, src:{reader:n}}``，已有的字只在 ``src`` 里加 ``reader``），
  并在卡片字段 ``reader`` 里记 ``[{c, n, note?}]``；
- 这格没有条目 → 开一条（``src=human:reader``，``pending_reason=reader_report``），候选只有读者字；
- 已落定（resolved）、人工撤下（withdrawn）的条目不碰；
- 幂等：``reader`` 字段没变就不写新版本。

来源 ``human:reader`` 在 ``land`` 的 ``keep_src`` 里（HAND_SRC），机器 reconcile 不会关它；机器已有的条目被 reconcile 重写
``doc`` 后读者候选会丢，所以 land 之后再跑一次本步（``guji pending readers``）。
"""
from __future__ import annotations

SRC = "human:reader"
REASON = "reader_report"
#: 还在等人定的意见状态（池里已 accepted／rejected／applied 的不再进条目）
OPEN_STATUSES = ("new", "to_user", "discussing")
NOTE_MAX = 60


def reader_proposals(ops, statuses: dict[str, str]) -> dict[int, dict]:
    """池里待定的改字意见 → ``{u: {"cell", "old", "chars": {字: {"voters": set, "note": str}}}}``。"""
    out: dict[int, dict] = {}
    for op in ops:
        if op.channel != "charfix" or op.category != "wrong" or statuses.get(op.id, "new") not in OPEN_STATUSES:
            continue
        c = (op.proposal or {}).get("text")
        u = (op.extra or {}).get("u")
        if not isinstance(c, str) or len(c) != 1 or isinstance(u, bool) or not isinstance(u, int):
            continue
        g = out.setdefault(u, {"cell": (op.target or {}).get("start"), "old": (op.target or {}).get("check"), "chars": {}})
        e = g["chars"].setdefault(c, {"voters": set(), "note": ""})
        e["voters"].add(op.voter or op.id)
        if not e["note"] and op.note:
            e["note"] = str(op.note)[:NOTE_MAX]
    return out


def _reader_field(chars: dict) -> list[dict]:
    rows = [{"c": c, "n": len(e["voters"]), **({"note": e["note"]} if e["note"] else {})} for c, e in chars.items()]
    return sorted(rows, key=lambda r: (-r["n"], r["c"]))


def _merge_cands(cands: dict | None, reader: list[dict]) -> dict:
    """读者字并进 cands/1：已有的字在 src 里加 reader，没有的追加在末尾（不改机器的名次）。"""
    base = dict(cands) if isinstance(cands, dict) else {"v": "cands/1", "by": "reader", "top": 3, "list": []}
    lst = []
    seen = set()
    n_of = {r["c"]: r["n"] for r in reader}
    for x in base.get("list") or []:
        x = dict(x)
        src = dict(x.get("src") or {})
        src.pop("reader", None)
        if x.get("c") in n_of:
            src["reader"] = n_of[x["c"]]
        x["src"] = src
        seen.add(x.get("c"))
        lst.append(x)
    for r in reader:
        if r["c"] not in seen:
            lst.append({"c": r["c"], "p": None, "src": {"reader": r["n"]}})
    base["list"] = lst
    return base


def _note_of(old, reader: list[dict]) -> str:
    who = "、".join(f"{r['c']}（{r['n']} 人）" if r["n"] > 1 else r["c"] for r in reader)
    return f"读者建议改{('「' + old + '」为') if old else '为'}：{who}"


def sync(store, ops, statuses: dict[str, str], *, by: str = "", dry_run: bool = False) -> dict:
    """把读者改字意见并进 ``store``（P.ItemStore）。返回 ``{开, 并, 不变, 跳过}`` 明细；``dry_run`` 只算不写。"""
    res = {"开": [], "并": [], "不变": 0, "跳过": []}
    for u, g in sorted(reader_proposals(ops, statuses).items()):
        reader = _reader_field(g["chars"])
        hit = [r for r in store.items.values() if r.get("u") == u and r["state"] in ("open", "withdrawn", "resolved")]
        live = next((r for r in hit if r["state"] == "open"), None)
        if live is None:
            if hit:                                  # 已落定或人撤下：不重开，留给人
                res["跳过"].append(f"u{u}（{hit[0]['state']}）")
                continue
            if not g["cell"]:
                res["跳过"].append(f"u{u}（没有格号）")
                continue
            res["开"].append(f"u{u} {g['cell']}")
            if not dry_run:
                store.add(g["cell"], {"pending_reason": REASON, "note": _note_of(g["old"], reader),
                                      "reader": reader, "cands": _merge_cands(None, reader)},
                          by=by or "reader-sync", src=SRC, why="读者改字意见", u=u)
            continue
        doc = dict(live.get("doc") or {})
        if doc.get("reader") == reader:
            res["不变"] += 1
            continue
        res["并"].append(f"u{u} {live['cell']}")
        if not dry_run:
            doc["reader"] = reader
            doc["cands"] = _merge_cands(doc.get("cands"), reader)
            store.put(live, op="reader", by=by or "reader-sync", why="并入读者改字意见", doc=doc)
    return res


def writeback(pool, rows: list[dict], *, by: str = "", vol: str | None = None) -> int:
    """条目落定后，把结果记回池里同格还没定的读者改字意见（log ``decided``）。

    ``rows``＝``settle_sync`` 的结果行 ``{u, event, v, shape}``：
    - 落定字（``shape``）＝读者建议的字 → ``accept``；
    - 落定成别的字 → ``reject``；
    - 落定的不是字（切坏、图形、认不出等，没有 ``shape``）→ ``discuss``，留给人看。
    之后 ``opinions webstatus`` 把它推成网站上的「已采纳／未采纳／讨论中」。返回记了几条。"""
    if vol is None:
        raise ValueError("writeback 要带 vol：u 跨册会撞号，池里是整本书各册的意见")
    from ..opinions.ingest import vol3
    by_u = {int(r["u"]): r for r in rows if r.get("u") is not None}
    statuses = pool.statuses()
    n = 0
    for op in list(pool.opinions.values()):
        if vol3(op.vol) != vol3(vol):               # 只记回本册的意见（别册同 u 的不碰，GM3 12-25）
            continue
        r = by_u.get((op.extra or {}).get("u")) if isinstance((op.extra or {}).get("u"), int) else None
        c = (op.proposal or {}).get("text")
        if r is None or op.channel != "charfix" or op.category != "wrong" or statuses.get(op.id, "new") not in OPEN_STATUSES:
            continue
        shape = r.get("shape")
        dec = "discuss" if not shape else ("accept" if shape == c else "reject")
        if dec == "discuss" and statuses[op.id] == "discussing" and (pool.last(op.id, "decided") or None) is not None:
            continue                                  # 已经记过「还要再看」，重跑不重复写
        pool.log(op.id, "decided", {"decision": dec, "by": by or "pending-settle", "auto": True, "event": r.get("event"),
                                    "note": f"条目已落定为「{shape}」" if shape else "条目已落定，不是改字"}, by=by or None)
        n += 1
    return n
