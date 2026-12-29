"""换书文后把开着的待审卡按 u 重挂到新格号，并读中心库核对（CV0 来信 #187，12-29）。

卡停在旧格号上时，网页显示旧格的图，点的票却落到现在占着那个号的字上，所以换书文命令接着做，不靠人记：
只挪身份账和**刚写好的书文 char.json** 一致、卡停在旧格的（``pending_items.remap_direction``；页单换包时范围外的页账走在前面，
那些卡不动）；有判不出的一张都不写 → 撤老开新 →
占位冲突的卡先撤下 → ``guji db sync`` → 读中心库 ``pending_live`` 逐张核卡格号。任何一步没做成都算「未收尾」。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from ..review import pending_items as P

_BY = "script:swap-card-remap"


def book_cells(char_path: str | Path) -> dict[int, str]:
    """书文 char.json → {u: 格号}。"""
    return doc_cells(json.loads(Path(char_path).read_text(encoding="utf-8")))


def doc_cells(doc: dict) -> dict[int, str]:
    return {int(x["u"]): P.norm_cell(x["a"]) for pg in doc.get("pages") or [] for col in pg.get("columns") or []
            for x in col.get("cells") or [] if isinstance(x.get("u"), int) and x.get("a")}


def _query(sql: str, params: list) -> list[dict]:
    from ..card_state import _d1, q
    return q(_d1(), sql, params)


def _db_sync(ws: Path) -> bool:
    return subprocess.run([sys.executable, "-m", "open_guji_cv.cli_v2", "db", "sync", "-w", str(ws)],
                          env={**os.environ, "GUJI_WORKSPACE": str(ws)}, stdout=sys.stderr).returncode == 0


def open_central(ws_id: str, vol: str, query=_query) -> list[dict]:
    """中心库里本册开着的卡。"""
    from ..card_state import _vnorm
    v = _vnorm(vol)
    names = sorted({v, v.zfill(2), v.zfill(3), str(vol)})
    return [r for r in query(f"SELECT item_id, vol, u, cell FROM pending_live WHERE ws = ? AND state = 'open' AND vol IN ({','.join('?' * len(names))})",
                             [ws_id, *names]) if _vnorm(r["vol"]) == v]


def card_only_votes(ws_id: str, ids: list[str], query=_query) -> list[str]:
    """这些卡号上有只记卡号、不带 u 的人票／读者票的卡：换了新卡号后票还留在老卡、带旧格号。"""
    from ..card_state import chunks
    out: set[str] = set()
    for ch in chunks(sorted(ids), 500):
        out |= {r["item"] for r in query("SELECT DISTINCT item FROM text_decision WHERE ws = ? AND u IS NULL AND level <> 'ai' "
                                         "AND item IN (SELECT value FROM json_each(?))", [ws_id, json.dumps(ch)])}
    return sorted(out)


def ledger_cells(chapter: str) -> dict[int, str] | None:
    """本机身份账的 {u: 格号}；没有账返回 None。"""
    from ..page_gate import load_local_ledger
    led = load_local_ledger(chapter)
    if led is None:
        return None
    return {int(u): P.norm_cell(k.split(":", 1)[1] if k.count(":") == 3 else k) for k, u in led.current().items()}


def _in_scope(cell: str, pages: dict | None) -> bool:
    """这一格在不在本次换过的范围里（pages＝``--only-pages`` 的解析结果，None＝整册）。"""
    if pages is None:
        return True
    pg, col = (int("".join(c for c in x if c.isdigit())) for x in cell.split(":")[:2])
    return pg in pages and (pages[pg] is None or col in pages[pg])


def after_swap(ws: Path, text_id: str, book: str, chapter: str, char_path: str | Path, *,
               pages: dict | None = None, led: dict[int, str] | None = None,
               query=_query, sync=_db_sync, data: Path | None = None, ws_id: str | None = None) -> dict:
    """返回 {"moved", "closed", "withdrawn": [卡 id], "stale": [...], "done", "summary", "cmds"}。不抛异常：出错记在 summary、done=False。"""
    res: dict = {"moved": 0, "closed": 0, "withdrawn": [], "stale": [], "orphan": [], "card_votes": [], "behind": [], "unknown": [],
                 "lag_elsewhere": 0, "done": False, "summary": "", "cmds": []}
    fix = [f"guji pending remap {book} --apply -w {ws}", f"guji db sync -w {ws}"]
    try:
        if data is None:
            from ..datastore.workcopy import data_dir
            data = data_dir(Path(ws))
        if ws_id is None:
            from ..datastore.pull import workspace_id
            ws_id = workspace_id(Path(ws))
        cells = book_cells(char_path)
        if not cells:
            res.update(summary="刚写的书文 char.json 里一个 u 都没读到，判不了方向，卡一张没动", cmds=[f"guji pending ls {book} -w {ws}"])
            return res
        if led is None:
            led = ledger_cells(chapter)
        if not led:
            res.update(summary="没读到本机身份账，判不了方向，卡一张没动", cmds=[f"guji db pull -w {ws}"] + fix)
            return res
        store = P.ItemStore.open(data, text_id, chapter)
        plan = P.plan_remap(store, led.get, cells.get)
        if plan["unknown"]:
            res["unknown"] = sorted((r["id"], r["u"], r["cell"], l, b) for r, l, b in plan["unknown"])
            res.update(summary=f"{len(res['unknown'])} 张卡判不出该不该挪（卡、账、书文三处对不拢），一张都没动：如 "
                       + "、".join(f"{i} u{u} 卡{c} 账{l} 书文{b}" for i, u, c, l, b in res["unknown"][:5]),
                       cmds=[f"guji pending remap {book} -w {ws}"])
            return res
        clash = [r for r, _new, _h in plan["conflict"] if r["state"] == "open"]
        if not P.REMAP_WRITE:      # 开关关着：只报干跑数，不写卡、不推库
            n = len(plan["move"]) + len(plan["done"]) + len(clash)
            res.update(done=not n, summary=f"{P.REMAP_OFF_MSG}。干跑：要挪 {len(plan['move'])} 张、重复 {len(plan['done'])} 张、"
                       f"占位冲突 {len(clash)} 张、书文落后不动 {len(plan['lag'])} 张",
                       cmds=[f"guji pending remap {book} -w {ws}"] if n else [])
            return res
        if plan["move"] or plan["done"]:
            P.apply_remap(store, plan, by=_BY, why="换书文后格号变了，按 u 撤老开新")
        for r in clash:        # 新格被别的号的卡占着：这张停在旧格会让票落错字，先撤下（`pending restore` 放得回来）
            store.withdraw(r["id"], by=_BY, why="换书文后新格号被别的卡占着，停在旧格会让点的票落错字，先撤下")
        res.update(moved=len(plan["move"]), closed=len(plan["done"]), withdrawn=[r["id"] for r in clash])
        if plan["move"] or plan["done"] or clash:
            store.save()
            if not sync(Path(ws)):
                res.update(summary="卡已在本机重挂，guji db sync 失败，网站上还是旧格号", cmds=[f"guji db sync -w {ws}"])
                return res
        cards = [r for r in open_central(ws_id, chapter, query) if r.get("u") is not None]
        for r in cards:
            u, cell = int(r["u"]), P.norm_cell(r["cell"])
            d = P.remap_direction(cell, led.get(u), cells.get(u))
            if d in ("move", "unknown"):
                res["stale"].append((r["item_id"], u, cell, cells.get(u)))
            elif d == "lag" and _in_scope(cell, pages):      # 这页刚换过书文，账和书文还对不上
                res["behind"].append((r["item_id"], u, cell, cells.get(u)))
            elif d == "lag":
                res["lag_elsewhere"] += 1
            elif d == "gone" and _in_scope(cell, pages):
                res["orphan"].append((r["item_id"], u, cell))
        res["stale"].sort(), res["behind"].sort(), res["orphan"].sort()
        res["card_votes"] = card_only_votes(ws_id, [r["id"] for r, _new in plan["move"] + plan["done"]], query)
    except (Exception, SystemExit) as e:  # noqa: BLE001 —— 核不成不能当作做完了
        res.update(summary=f"卡重挂没做成或没核成：{type(e).__name__}: {e}", cmds=fix)
        return res
    head = f"挪 {res['moved']} 张、关掉重复 {res['closed']} 张、占位撤下 {len(res['withdrawn'])} 张"
    if res["lag_elsewhere"]:
        head += f"（没换到的页另有 {res['lag_elsewhere']} 张书文还落后账，没动）"
    if res["stale"]:
        res.update(summary=head + f"；中心库还有 {len(res['stale'])} 张开着的卡格号和书文对不上（如 "
                   + "、".join(f"{i} u{u} {a}→{b}" for i, u, a, b in res["stale"][:5]) + "）",
                   cmds=[f"guji db pull -w {ws}"] + fix)
        return res
    left, cmds = [], []
    if res["behind"]:
        left.append(f"{len(res['behind'])} 张卡在刚换的页上、跟账走但书文对不上（账可能没进到这版包，没动），如 "
                    + "、".join(f"{i} u{u} 卡{a} 书文{b}" for i, u, a, b in res["behind"][:5]))
        cmds.append(f"guji pending remap {book} -w {ws}")
    if res["withdrawn"]:
        left.append(f"撤下的要人看：{' '.join(res['withdrawn'][:10])}（`guji pending restore` 放回后卡还是旧格号，接着跑 pending remap）")
        cmds += [f"guji pending show {book} <卡id> -w {ws}"] + fix
    if res["card_votes"]:
        left.append(f"老卡上有只记卡号、不带 u 的读者票，票没跟到新卡：{' '.join(res['card_votes'][:10])}")
        cmds.append(f"guji pending show {book} <卡id> -w {ws}")
    if res["orphan"]:
        left.append(f"{len(res['orphan'])} 张开着的卡的 u 书文里已经没有（如 " + "、".join(f"{i} u{u} {a}" for i, u, a in res["orphan"][:5]) + "）")
        cmds.append(f"guji pending show {book} <卡id> -w {ws}")
    if left:
        res.update(summary="；".join([head, *left]), cmds=list(dict.fromkeys(cmds)))
        return res
    res.update(done=True, summary=head + "；中心库核过，开着的卡格号和书文一致")
    return res
