"""重算账与排除名单（中心库 D1，与 ``bench_runs``、任务库同处；CV0 12-02 定）。

- ``recompute_runs``：一行＝一次重算（一册一单），字段见设计 4.5；状态只按 ``TRANSITIONS`` 往前走。
- ``recompute_exclude``：册级排除名单（设计 4.1）：名单里的册调度器整册跳过，到期或撤销后从撤销时的 rev 起算。
建表语句随本模块（``CREATE TABLE IF NOT EXISTS``，首次写时建；CV0 审字段）。读不到表一律按「没有记录」处理，调用方自己决定退化口径。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import uuid

RUNS = "recompute_runs"
EXCLUDE = "recompute_exclude"
CURSOR = "recompute_cursor"

#: 状态机：planned → submitted → ran → gated → promoted → landed → verified；任一步可转 stopped（终态，带 stop_gate／stop_reason）。
#: A 级停在 planned；B 级到 gated；C 级走完。``landed`` 只对上过站的册，没上站的册 promoted 后直接 verified 并记余项。
STATES = ("planned", "submitted", "ran", "gated", "promoted", "landed", "verified", "stopped")
TRANSITIONS = {
    "planned": {"submitted", "stopped"},
    "submitted": {"ran", "submitted", "stopped"},      # submitted→submitted：环境类失败重交（≤2 次，retries 计数）
    "ran": {"gated", "stopped"},
    "gated": {"promoted", "stopped"},
    "promoted": {"landed", "verified", "stopped"},
    "landed": {"verified", "stopped"},
    "verified": set(),
    "stopped": set(),
}
#: 进行中的六态：status 报 busy（GM4 collect-all 要排到 land 完为止），库层「一册一单」部分唯一索引也按这六态兜（CV0 12-03 建议与 busy() 一致）
ACTIVE = ("planned", "submitted", "ran", "gated", "promoted", "landed")
UNIQUE_STATES = ACTIVE

_q = lambda xs: ", ".join(f"'{x}'" for x in xs)

#: 建表语句（CV0 12-03 审查要点）。**本模块不自动建表**：建表是中心库生产 schema 变更，用户点头后由 CV0 执行
#: （``python -m guji_manager.recompute.ledger --ddl`` 打印）。表不在时读写都会报错，status 报 unknown，调用方按不排除退化。
DDL = (
    f"""CREATE TABLE IF NOT EXISTS {RUNS} (
  "run_id" TEXT PRIMARY KEY,
  "ws" TEXT NOT NULL,
  "book" TEXT NOT NULL,
  "vol" TEXT NOT NULL,
  "pages" TEXT NOT NULL,
  "from_step" TEXT NOT NULL,
  "level" TEXT NOT NULL CHECK ("level" IN ('A','B','C')),
  "rev_from" INTEGER NOT NULL,
  "rev_to" INTEGER NOT NULL,
  "event_ids" TEXT NOT NULL DEFAULT '[]',
  "recipe_job" INTEGER,
  "recipe" TEXT NOT NULL DEFAULT '{{}}',
  "base_tag" TEXT,
  "job_id" INTEGER,
  "roundcheck_job" INTEGER,
  "retries" INTEGER NOT NULL DEFAULT 0,
  "manager" TEXT,
  "cv" TEXT,
  "state" TEXT NOT NULL CHECK ("state" IN ({_q(STATES)})),
  "stop_gate" TEXT,
  "stop_reason" TEXT,
  "gates" TEXT,
  "voids_cells" INTEGER,
  "voids_fp" TEXT,
  "card_id" TEXT,
  "candidate_tag" TEXT,
  "promoted_at" TEXT,
  "ledger_rev" INTEGER,
  "landed_at" TEXT,
  "land_rev" INTEGER,
  "readback_at" TEXT,
  "readback_rev" INTEGER,
  "by" TEXT,
  "created_at" TEXT NOT NULL,
  "updated_at" TEXT NOT NULL
)""",
    f'CREATE UNIQUE INDEX IF NOT EXISTS {RUNS}_one_per_vol ON {RUNS} ("ws", "vol") WHERE "state" IN ({_q(UNIQUE_STATES)})',
    f'CREATE INDEX IF NOT EXISTS {RUNS}_book_vol_state ON {RUNS} ("book", "vol", "state")',
    f"""CREATE TABLE IF NOT EXISTS {EXCLUDE} (
  "id" INTEGER PRIMARY KEY AUTOINCREMENT,
  "ws" TEXT NOT NULL,
  "book" TEXT NOT NULL,
  "vol" TEXT NOT NULL,
  "reason" TEXT NOT NULL,
  "by" TEXT NOT NULL,
  "created_at" TEXT NOT NULL,
  "expires_at" TEXT,
  "revoked_at" TEXT,
  "revoked_by" TEXT,
  "resume_rev" INTEGER
)""",
    f'CREATE UNIQUE INDEX IF NOT EXISTS {EXCLUDE}_live ON {EXCLUDE} ("ws", "vol") WHERE "revoked_at" IS NULL',
    f"""CREATE TABLE IF NOT EXISTS {CURSOR} (
  "ws" TEXT PRIMARY KEY,
  "rev" INTEGER NOT NULL,
  "updated_at" TEXT NOT NULL
)""",
)


class BadTransition(ValueError):
    pass


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _conn(conn):
    if conn is not None:
        return conn
    from ..datastore import d1conn
    return d1conn.connect()


def ensure(conn=None):
    """取连接。**不建表**（见 ``DDL`` 注释）；测试或 CV0 建表时用 ``create_tables``。"""
    return _conn(conn)


def create_tables(conn) -> None:
    for stmt in DDL:
        conn.execute(stmt)
    conn.commit()


def _rows(conn, sql: str, params=()) -> list[dict]:
    cur = conn.cursor()
    cur.execute(sql, params)
    cols = [d[0] for d in (cur.description or [])]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


# ─── 重算账 ──────────────────────────────────────────────────────────

def new_run(*, ws: str, book: str, vol: str, pages: list[int], from_step: str, level: str, rev_from: int, rev_to: int,
            event_ids: list[str] | None = None, recipe_job: int | None = None, recipe: dict | None = None,
            base_tag: str | None = None, manager: str | None = None, cv: str | None = None,
            by: str | None = None, conn=None) -> str:
    """开一行（state=planned），返回 run_id。同册已有进行中的一行就抛错（一册同时只许一个，防同 sha 双触发入账；
    库层另有部分唯一索引兜底）。"""
    c = ensure(conn)
    if level not in ("A", "B", "C"):
        raise ValueError(f"level 只能是 A／B／C：{level!r}")
    if busy(ws, vol, conn=c):
        raise BadTransition(f"{ws}/{vol} 已有进行中的重算，不能再开")
    now = _now()
    rid = f"{ws}/{vol}/{now}-{uuid.uuid4().hex[:6]}"
    row = {"run_id": rid, "ws": ws, "book": book, "vol": vol,
           "pages": json.dumps(sorted({int(p) for p in pages})), "from_step": from_step, "level": level,
           "rev_from": int(rev_from), "rev_to": int(rev_to), "event_ids": json.dumps(event_ids or [], ensure_ascii=False),
           "recipe_job": recipe_job, "recipe": json.dumps(recipe or {}, ensure_ascii=False, sort_keys=True),
           "base_tag": base_tag, "manager": manager, "cv": cv, "state": "planned",
           "by": by or os.environ.get("GUJI_ACTOR") or "GM2-recompute", "created_at": now, "updated_at": now}
    cols = ", ".join(f'"{k}"' for k in row)
    c.execute(f'INSERT INTO {RUNS} ({cols}) VALUES ({", ".join(["%s"] * len(row))})', list(row.values()))
    c.commit()
    return rid


#: 推状态时可顺带写的字段
_FIELDS = {"job_id", "roundcheck_job", "retries", "candidate_tag", "gates", "stop_gate", "stop_reason",
           "voids_cells", "voids_fp", "card_id", "promoted_at", "ledger_rev", "landed_at", "land_rev",
           "readback_at", "readback_rev"}


def advance(run_id: str, to: str, *, conn=None, **fields) -> None:
    """把一行推到 ``to``；不合状态机就抛 ``BadTransition``。``gates`` 给 list/dict 自动转 JSON。
    推到 gated／promoted 时 ``voids_cells`` 必须是实算的 0（作废闸，CV0 12-03 ①）。"""
    c = ensure(conn)
    got = _rows(c, f'SELECT "state", "voids_cells" FROM {RUNS} WHERE "run_id" = %s', (run_id,))
    if not got:
        raise BadTransition(f"没有这行重算账：{run_id}")
    cur = got[0]["state"]
    if to not in TRANSITIONS.get(cur, set()):
        raise BadTransition(f"{run_id}：{cur} → {to} 不合状态机")
    if to == "stopped" and not (fields.get("stop_reason") and fields.get("stop_gate")):
        raise BadTransition("转 stopped 要写 stop_gate 和 stop_reason")
    if to in ("gated", "promoted"):
        v = fields.get("voids_cells", got[0]["voids_cells"])
        if v is None or int(v) != 0:
            raise BadTransition(f"{run_id}：作废数 {v!r} 不是实算的 0，不能过闸／标 main")
    bad = set(fields) - _FIELDS
    if bad:
        raise ValueError(f"不认的字段：{sorted(bad)}")
    if "gates" in fields and not isinstance(fields["gates"], str):
        fields["gates"] = json.dumps(fields["gates"], ensure_ascii=False, default=str)
    sets = {"state": to, "updated_at": _now(), **fields}
    sql = ", ".join(f'"{k}" = %s' for k in sets)
    c.execute(f'UPDATE {RUNS} SET {sql} WHERE "run_id" = %s', [*sets.values(), run_id])
    c.commit()


def latest(ws: str, vol: str, *, conn=None) -> dict | None:
    c = ensure(conn)
    r = _rows(c, f'SELECT * FROM {RUNS} WHERE "ws" = %s AND "vol" = %s ORDER BY "created_at" DESC LIMIT 1', (ws, vol))
    return r[0] if r else None


def busy(ws: str, vol: str, *, conn=None) -> dict | None:
    """进行中的那一行（没有返回 None）。"""
    c = ensure(conn)
    ph = ", ".join(["%s"] * len(ACTIVE))
    r = _rows(c, f'SELECT * FROM {RUNS} WHERE "ws" = %s AND "vol" = %s AND "state" IN ({ph}) '
                 f'ORDER BY "created_at" DESC LIMIT 1', (ws, vol, *ACTIVE))
    return r[0] if r else None


def runs_in(ws: str, states: tuple[str, ...], *, conn=None) -> list[dict]:
    """本工作区处在 ``states`` 里的各行（B 级跟单用：submitted 的单去任务库看结果）。"""
    c = ensure(conn)
    ph = ", ".join(["%s"] * len(states))
    return _rows(c, f'SELECT * FROM {RUNS} WHERE "ws" = %s AND "state" IN ({ph}) ORDER BY "created_at"', (ws, *states))


# ─── 游标（每工作区一个，CV0 12-03 三） ─────────────────────────────

def cursor_get(ws: str, *, conn=None) -> int | None:
    r = _rows(ensure(conn), f'SELECT "rev" FROM {CURSOR} WHERE "ws" = %s', (ws,))
    return int(r[0]["rev"]) if r else None


def cursor_updated_at(ws: str, *, conn=None) -> str | None:
    r = _rows(ensure(conn), f'SELECT "updated_at" FROM {CURSOR} WHERE "ws" = %s', (ws,))
    return str(r[0]["updated_at"]) if r else None


def decision_ids_seen(ws: str, *, since: str | None = None, conn=None) -> frozenset[str]:
    """重算账里（任何状态）出现过的 ``dec:<id>``（text_decision 触发，``triggers.decision_hits`` 记在 event_ids 里）；
    时间窗内的行才看（``created_at`` ≥ ``since`` 往前一天），游标不动时靠它不重复出单。读不到表按没有。"""
    try:
        rows = _rows(ensure(conn), f'SELECT "event_ids" FROM {RUNS} WHERE "ws" = %s AND "event_ids" LIKE %s'
                     + (' AND "created_at" >= %s' if since else ''),
                     (ws, '%dec:%', *( (_day_before(since),) if since else ())))
    except Exception:  # noqa: BLE001
        return frozenset()
    out: set[str] = set()
    for r in rows:
        try:
            out.update(x for x in json.loads(r["event_ids"]) if str(x).startswith("dec:"))
        except ValueError:
            pass
    return frozenset(out)


def _day_before(ts: str) -> str:
    t = dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00")) - dt.timedelta(days=1)
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cursor_set(ws: str, rev: int, *, conn=None) -> None:
    """只往前走：比现值小就抛错。"""
    c = ensure(conn)
    cur = cursor_get(ws, conn=c)
    if cur is not None and int(rev) < cur:
        raise ValueError(f"游标只往前走：{ws} 现在 {cur}，不能退到 {rev}")
    c.execute(f'INSERT INTO {CURSOR} ("ws", "rev", "updated_at") VALUES (%s, %s, %s) '
              f'ON CONFLICT ("ws") DO UPDATE SET "rev" = excluded."rev", "updated_at" = excluded."updated_at"',
              (ws, int(rev), _now()))
    c.commit()


# ─── 排除名单 ────────────────────────────────────────────────────────

def _expire(c, ws: str, vol: str, now: str) -> None:
    """到期未撤销的记成撤销（revoked_by=expired），让位给新登记（库层同册只一条生效）。"""
    c.execute(f'UPDATE {EXCLUDE} SET "revoked_at" = %s, "revoked_by" = %s WHERE "ws" = %s AND "vol" = %s '
              f'AND "revoked_at" IS NULL AND "expires_at" IS NOT NULL AND "expires_at" <= %s', (now, "expired", ws, vol, now))


def exclude_add(ws: str, book: str, vol: str, reason: str, *, by: str, expires_at: str | None = None, conn=None) -> None:
    if not reason:
        raise ValueError("排除要写原因")
    c = ensure(conn)
    now = _now()
    _expire(c, ws, vol, now)
    if excluded(ws, vol, now=now, conn=c):
        raise ValueError(f"{ws}/{vol} 已在排除名单（同册只一条生效）；要改先 rm")
    c.execute(f'INSERT INTO {EXCLUDE} ("ws", "book", "vol", "reason", "by", "created_at", "expires_at") '
              f'VALUES (%s, %s, %s, %s, %s, %s, %s)', (ws, book, vol, reason, by, now, expires_at))
    c.commit()


def exclude_rm(ws: str, vol: str, *, by: str, resume_rev: int | None = None, conn=None) -> int:
    """撤销该册生效的排除；``resume_rev``＝撤销时的中心库 rev（之后从它起算，不回捡登记期间的事件）。返回撤了几条。"""
    c = ensure(conn)
    live = _rows(c, f'SELECT "id" FROM {EXCLUDE} WHERE "ws" = %s AND "vol" = %s AND "revoked_at" IS NULL', (ws, vol))
    for r in live:
        c.execute(f'UPDATE {EXCLUDE} SET "revoked_at" = %s, "revoked_by" = %s, "resume_rev" = %s WHERE "id" = %s',
                  (_now(), by, resume_rev, r["id"]))
    c.commit()
    return len(live)


def excluded(ws: str, vol: str, *, now: str | None = None, conn=None) -> dict | None:
    """生效中的排除（未撤销、未到期）；没有返回 None。"""
    c = ensure(conn)
    now = now or _now()
    for r in _rows(c, f'SELECT * FROM {EXCLUDE} WHERE "ws" = %s AND "vol" = %s AND "revoked_at" IS NULL', (ws, vol)):
        if not r.get("expires_at") or r["expires_at"] > now:
            return r
    return None


def resume_rev(ws: str, vol: str, *, conn=None) -> int | None:
    """最近一次撤销记的 resume_rev：调度器对这册的起算点不早于它。"""
    r = _rows(ensure(conn), f'SELECT "resume_rev" FROM {EXCLUDE} WHERE "ws" = %s AND "vol" = %s '
                            f'AND "resume_rev" IS NOT NULL ORDER BY "revoked_at" DESC LIMIT 1', (ws, vol))
    return int(r[0]["resume_rev"]) if r else None


def exclude_list(ws: str | None = None, *, conn=None) -> list[dict]:
    c = ensure(conn)
    if ws:
        return _rows(c, f'SELECT * FROM {EXCLUDE} WHERE "ws" = %s AND "revoked_at" IS NULL ORDER BY "vol"', (ws,))
    return _rows(c, f'SELECT * FROM {EXCLUDE} WHERE "revoked_at" IS NULL ORDER BY "ws", "vol"')


# ─── 给 GM4 的只读口 ─────────────────────────────────────────────────

def status(ws: str, vol: str, *, conn=None) -> dict:
    """``{"status": "excluded"|"busy"|"idle", ...}``。excluded 先于 busy（名单里的册调度器不碰）。
    busy 带 ``since``（该行 created_at）与 ``state``；GM4 collect-all 只排 submitted～landed 两段（设计第五节）。"""
    ex = excluded(ws, vol, conn=conn)
    if ex:
        return {"status": "excluded", "reason": ex["reason"], "by": ex["by"], "expires_at": ex.get("expires_at")}
    b = busy(ws, vol, conn=conn)
    if b:
        return {"status": "busy", "since": b["created_at"], "state": b["state"], "run_id": b["run_id"]}
    return {"status": "idle"}


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--ddl"]:
        print(";\n\n".join(DDL) + ";")
    else:
        print("用法：python -m guji_manager.recompute.ledger --ddl   # 打印建表语句（CV0 在用户点头后执行）", file=sys.stderr)
        sys.exit(2)
