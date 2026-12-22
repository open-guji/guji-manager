"""待审条目对账：格已落定，就把还开着的条目标成 resolved，并记下是哪条裁定事件（清理计划 v2 步骤 2.2，11-27）。

背景：条目（`pending_items`）只有 `guji feedback cellvotes write`、`collect` 和手动 `pending resolve` 会标 resolved；
控制台、各书线脚本写裁定时都不碰条目，条目就一直 open，库里 open 数比网站显示数多。网站（Worker `pendinglive.ts`）读时现算
把「已落定」的格藏掉，这里把同一口径真写进库，让两边数一致。

## 口径（只在这里＋`levels.py` 定义，Worker 是镜像）

- 配格：`(书, 册, u)` 三元组。条目的册＝所在文件名（章号 `046`、`01`）；事件的册在 `target.key` 的前缀（`01:11:6:10`、`vol46:…`、
  `004:…`），去 `vol` 前缀、前导 0 后比。**只按 u 配会跨册误配**（u 是册内唯一的，史記 26 册与 38 册都有 u=26933）。
- 事件够不够格：`levels.settles_cell`（kind=confirm、单位 cell、`payload.v` ∈ SETTLED_VS、level 为 human 或 ai；
  「AI 判字、真人点按钮确认」算 human（用户 11-30 定），`by` 记点按钮的人；AI 自己写入的算 ai，落定时两者一视同仁）。
- **复审格**（条目 `doc.recheck`）：机器或脚本对旧人裁有异议、按设计要人再看。只有**裁定晚于这条复审开出**才关；
  复审开出的时刻＝条目最近一段连续「open 且 recheck」的第一版的 `at`。其他条目有落定裁定就关，不论早晚
  （已裁格不因重出单重开，协调者 11-24 定，和网站现算一致）。
- 同一格有多条够格的事件：记**最晚**的一条（`ts`，同 ts 取 id 大者）。

只动 `state == "open"` 的条目；撤下（withdrawn）、已关（closed）、已裁（resolved）的不碰。

## 入口

- 纯函数 `plan(items, events)`：不读库不写盘，测试用它。
- `load_events(conn, ws, us)`：从中心库取这批 u 的够格事件（读接口就够）。
- `sync_workspace(conn, ws, data, apply)`：扫数据目录 `feedback/lists/pending/*/*.items.jsonl`，对账，`apply` 才追加 resolved 版本。
- `guji pending-settle`（`cli_settle.py`）：命令行；执行方定时用 `GUJI_PENDING_SETTLE_S`（jobs runner）。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from ..feedback import levels as L
from . import pending_items as P

BY = "settle-sync"


def norm_vol(v: str) -> str:
    """册标签归一：去 `vol` 前缀和前导 0（同 Worker `normVol`）。"""
    # 与 `volkey.label_key` 意图相同，但边界不同（`01a`→`1a`、空串、`vol` 后无数字），没迁；见 `guji_manager/volkey.py`。
    v = str(v).lower()
    if v.startswith("vol"):
        v = v[3:]
    return v.lstrip("0") or ("0" if v else "")


def key_is_cell(key, vol: str, cell: str | None, aliases: dict[str, str] | None = None) -> bool:
    """事件格键（`<册>:<页>:<列>:<序>`）是不是这一册的这一格（同 Worker `keyIsCell`）。
    `aliases`：旧册名 → 现册名（册 yaml `aliases`，`alias_map_for`）。改过册号的书（北行 bxgb→1、殿本 vol01→01）
    旧人裁格键带旧册段，不换名就对不上、条目一直开着（GM4 12-07：北行 24 格已人裁没关）。"""
    if not isinstance(key, str) or not cell:
        return False
    if not key.endswith(":" + cell):
        return False
    pre = key[: len(key) - len(cell) - 1]
    if aliases and pre in aliases:
        pre = aliases[pre]
    return norm_vol(pre) == norm_vol(vol)


def alias_map_for(data: Path) -> dict[str, str]:
    """工作区数据目录 → {旧册名: 现册名}（`books/*.yaml` 的 `aliases`，同 `u_migrate.books_table`）；没有 books 表给空。"""
    try:
        from ..u_migrate import books_table
        table = books_table(Path(data) / "feedback")
    except Exception:
        return {}
    return {a: n for n, al in table for a in (al or [])}


def recheck_since(history: list[dict]) -> str | None:
    """一条目的全部版本（按文件顺序）→ 这条复审**开出**的时刻；当前不是 open+recheck 返回 None。"""
    since = None
    for r in history:
        on = r.get("state") == "open" and bool((r.get("doc") or {}).get("recheck"))
        if on:
            since = since or r.get("at") or ""
        else:
            since = None
    return since


def _ev_rank(e: dict):
    return (str(e.get("ts") or ""), str(e.get("id") or ""))


def plan(items: Iterable[dict], events: Iterable[dict], histories: dict[str, list[dict]] | None = None,
         aliases: dict[str, str] | None = None, stats: dict | None = None) -> list[dict]:
    """要标 resolved 的条目。

    items：条目当前版本（`ItemStore.items.values()`，要有 id、u、cell、state、doc；`vol` 取 `item["vol"]`，缺则看调用方塞的 `_vol`）；
    events：已过 `levels.settles_cell` 的事件摘要 `{id, u, key, ts}`；
    histories：条目 id → 全部版本（复审开出时刻用）；缺省时用当前版本的 `at`；
    aliases：旧册名 → 现册名（事件格键册段先换名再比）。
    返回 `[{item, event, why, recheck}]`，每条目至多一项。"""
    by_u: dict[int, list[dict]] = {}
    for e in events:
        if e.get("u") is not None:
            by_u.setdefault(int(e["u"]), []).append(e)
    out = []
    for it in items:
        if it.get("state") != "open" or it.get("u") is None or not it.get("cell"):
            continue
        vol = it.get("_vol") or it.get("vol") or ""
        hits = [e for e in by_u.get(int(it["u"]), []) if key_is_cell(e.get("key"), vol, it["cell"], aliases)]
        if not hits:
            continue
        ev = max(hits, key=_ev_rank)
        rc = bool((it.get("doc") or {}).get("recheck"))
        if rc:
            since = recheck_since((histories or {}).get(it["id"]) or [it]) or it.get("at") or ""
            if ev.get("voter") and not ev.get("voted_ts"):
                # 网站票（有投票人）却找不到原始读者票：不能证明是重挂后的新票，复审单保持开着并计数（Web 12-22，不静默退回写入时间）
                if stats is not None:
                    stats["no_ballot_kept"] = stats.get("no_ballot_kept", 0) + 1
                continue
            if str(ev.get("voted_ts") or ev.get("ts") or "") <= since:       # 裁定没有晚于复审开出：这条复审还要人看（旧票补落按原始点票时间）
                continue
        out.append({"item": it, "event": ev, "recheck": rc,
                    "why": f"对账：同册该格已有落定裁定（{ev['id']}，{ev.get('ts') or '?'}）"})
    return out


# ---- 读库／读盘 ----

# 12-12 起读 text_decision（老 events 的 confirm 已回填）。level 列是现行算出的级别；actor／原 payload.level 在 extra._ev；source 等没搬进专列的键在 extra 顶层
_EV_SQL = """SELECT e.id, e.u, e.ts, 'confirm' AS kind, COALESCE(json_extract(e.extra, '$._ev.actor'), 'user') AS actor, e.batch, e.level,
       COALESCE(json_extract(e.extra, '$._ev.target.key'), e.cell_key) AS k, e.unit AS unit,
       e.kind AS v, json_extract(e.extra, '$.source') AS source,
       CASE WHEN e.level = 'reader' THEN 'human' ELSE e.level END AS plevel,   -- 读者票被 editor 确认过（confirmed=1）按人裁算
       e.value AS shape,
       json_extract(e.extra, '$._ev.p.by') AS vby
  FROM text_decision e
 WHERE e.ws = ? AND e.confirmed = 1 AND e.u IN (SELECT value FROM json_each(?))
   AND e.unit = 'cell'
   AND e.kind IN (SELECT value FROM json_each(?))"""


def load_events(conn, ws: str, us: list[int], chunk: int = 1500) -> list[dict]:
    """这批 u 的够格裁定事件（按 `levels.settles_cell` 再过一遍：库里 `level` 列与 manager 口径的已知分歧不在此放行）。"""
    out: list[dict] = []
    from ..ai_hold import is_jiazhu_key, jiazhu_ai_paused
    paused = jiazhu_ai_paused()
    us = sorted(set(int(u) for u in us))
    for i in range(0, len(us), chunk):
        rows = conn.execute(_EV_SQL, (ws, json.dumps(us[i:i + chunk]), json.dumps(list(L.SETTLED_VS)))).fetchall()
        for r in rows:
            eid, u, ts, kind, actor, batch, level, key, unit, v, source, plevel, *rest = r
            vby = rest[1] if len(rest) > 1 else None
            ev = {"kind": kind, "actor": actor, "batch": batch, "target": {"unit": unit, "key": key},
                  "payload": {k: x for k, x in (("v", v), ("source", source), ("level", plevel)) if x is not None}}
            if L.settles_cell(ev):
                if level == "ai" and is_jiazhu_key(key) and paused:
                    # 夹注格（a/b）AI 放行暂停期间不算落定、不关卡（GM2 12-22，WYG：后汉书 123 张被 AI 文意放行误关）；
                    # 开关与 land-web 落字共用 ai_hold.jiazhu_ai_paused()；人裁／读者票（plevel=human）照常
                    continue
                out.append({"id": eid, "u": u, "key": key, "ts": ts, "v": v, **({"shape": rest[0]} if rest and rest[0] else {}),
                            **({"voter": str(vby).split(":", 1)[-1]} if vby else {})})
    _stamp_voted(conn, ws, out)
    return out


def _ms_iso(ms) -> str:
    import datetime as _dt
    return _dt.datetime.fromtimestamp(int(ms) / 1000, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp_voted(conn, ws: str, events: list[dict]) -> None:
    """给事件补 ``voted_ts``＝用户点票的原始时间（GM4 12-22）。事件的 ``ts`` 是写入决定表的时刻：旧票（认不出等）事后补落，
    ts 会晚于复审重挂，冒充「重挂后的新票」把复审单关掉（史記 38 u26833）。原始点票在读者票行（level=reader，extra._vote.ts 毫秒）：
    取**同册（册号归一，038＝38）**同 u、同一投票人、不晚于事件写入时刻的最晚一张；找不到就不补（plan 对复审单保持开着并计数）。
    u 是每册各自编号，跨册会撞（汉书 01 册与 25 册都有 u11927）：不比册号会配到别册的票。"""
    us = sorted({e["u"] for e in events if e.get("u") is not None and e.get("voter")})
    if not us:
        return
    ball: dict[tuple, list[str]] = {}
    for i in range(0, len(us), 1500):
        try:
            rows = conn.execute("""SELECT e.u, json_extract(e.extra, '$._vote.voter'), json_extract(e.extra, '$._vote.ts'), json_extract(e.extra, '$._vote.vol')
  FROM text_decision e WHERE e.ws = ? AND e.level = 'reader' AND e.u IN (SELECT value FROM json_each(?))""",
                                (ws, json.dumps(us[i:i + 1500]))).fetchall()
        except Exception:  # noqa: BLE001  （读不到读者票就退回写入时刻）
            return
        for u, voter, ms, bvol in rows:
            if voter and ms and bvol is not None:
                ball.setdefault((norm_vol(str(bvol)), int(u), str(voter)), []).append(_ms_iso(ms))
    for e in events:
        parts = str(e.get("key") or "").split(":")
        evol = norm_vol(parts[0]) if len(parts) >= 4 else None            # 事件格键的册段（缺册段的格键配不了票：保持开着）
        ts = ([t for t in ball.get((evol, int(e["u"]), str(e.get("voter"))), []) if t <= str(e.get("ts") or "")]
              if e.get("u") is not None and evol is not None else [])
        if ts:
            e["voted_ts"] = max(ts)


def read_histories(path: Path) -> dict[str, list[dict]]:
    h: dict[str, list[dict]] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                h.setdefault(r["id"], []).append(r)
    return h


def pending_files(data: Path, skipped: list | None = None) -> list[Path]:
    """条目文件。目录名不是书 id 的（旧 bug 留下的 `pending/siku-zongmu/` 之类）跳过，不让整个工作区对账停摆；
    传 `skipped` 就把被跳过的目录名收进去（12-15 殿本 collect-all 对账连续失败：`ItemStore.open` 对工作区 id 目录抛 ValueError）。"""
    from ..textid import is_text_id
    root = Path(data) / "feedback" / "lists" / "pending"
    out = []
    for f in sorted(root.glob("*/*.items.jsonl")) if root.is_dir() else []:
        if is_text_id(f.parent.name):
            out.append(f)
        elif skipped is not None and f.parent.name not in skipped:
            skipped.append(f.parent.name)
    return out


def sync_workspace(conn, ws: str, data: Path, apply: bool = False, by: str = BY) -> dict:
    """扫一个工作区数据目录的全部条目文件，对账。返回 `{files, open, resolved, recheck_kept, rows: [...]}`；
    `apply` 才追加版本（`ItemStore.resolve`），不重导整张单（网站按现算藏掉已落定的格，整张单不必动）。"""
    stores = []
    skipped: list[str] = []
    for f in pending_files(data, skipped):
        text_id, chapter = f.parent.name, f.name.split(".", 1)[0]
        s = P.ItemStore.open(data, text_id, chapter)
        stores.append((s, read_histories(f), chapter))
    us = sorted({int(r["u"]) for s, _, _ in stores for r in s.items.values()
                 if r.get("state") == "open" and r.get("u") is not None})
    events = load_events(conn, ws, us) if us else []
    aliases = alias_map_for(data)
    res = {"files": len(stores), "skipped_dirs": skipped, "open": 0, "resolved": 0, "recheck_resolved": 0, "recheck_kept": 0, "no_ballot_kept": 0, "rows": []}
    for s, hist, chapter in stores:
        opens = [dict(r, _vol=chapter) for r in s.items.values() if r.get("state") == "open"]
        res["open"] += len(opens)
        st: dict = {}
        todo = plan(opens, events, hist, aliases, stats=st)
        res["no_ballot_kept"] += st.get("no_ballot_kept", 0)
        res["recheck_kept"] += sum(1 for r in opens if (r.get("doc") or {}).get("recheck")
                                   and r["id"] not in {t["item"]["id"] for t in todo}
                                   and r.get("u") is not None
                                   and any(key_is_cell(e.get("key"), chapter, r["cell"], aliases)
                                           for e in events if e["u"] == r["u"]))
        for t in todo:
            it = t["item"]
            res["resolved"] += 1
            res["recheck_resolved"] += t["recheck"]
            res["rows"].append({"book": s.text_id, "vol": chapter, "cell": it["cell"], "u": it["u"], "item": it["id"],
                                "event": t["event"]["id"], "recheck": t["recheck"],
                                "v": t["event"].get("v"), "shape": t["event"].get("shape")})
            if apply:
                s.resolve(it["id"], by=by, event=t["event"]["id"], why=t["why"])
        if apply:
            s.save()
            res["reader_writeback"] = res.get("reader_writeback", 0) + _reader_writeback(data, s.text_id, chapter, res["rows"], by)
    return res


def _reader_writeback(data: Path, text_id: str, chapter: str, rows: list[dict], by: str) -> int:
    """条目落定后把结果记回意见池里同格的读者改字意见（review/reader_items.py writeback）；没有意见池的书不管。"""
    root = Path(data) / "feedback" / "lists" / "opinions"
    if not (root / text_id).is_dir():
        return 0
    from ..opinions.ingest import vol3
    from ..opinions.store import open_store
    from . import reader_items as R
    pool = open_store(text_id, root=root, by=by)
    n = R.writeback(pool, [r for r in rows if r["book"] == text_id and vol3(r["vol"]) == vol3(chapter)], by=by)
    if n:
        pool.save()
    return n
