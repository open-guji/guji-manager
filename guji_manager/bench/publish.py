"""`guji bench run|ab|guard --publish`：一次结果写进中心库 `bench_runs` 表（Sheldon 11-28 定：建表、只有 --publish 才写）。

`--baseline` 标基线：只收正式版 cv（三段数字），不清同 bench＋书的旧基线——基线按 cv 版本留，护栏取「比 rc 低的最新正式版」
（CV0《bench与护栏可信度-2026-11-30》第三节，见 `baseline.py`）。一次 run 一行，主键 `run_id`（`<bench>/<书>/<时间目录名>-<result.json 短 sha>`），`ran_at` 是 UTC，重复发布同一次不重写。存 `result.json` 原样（`result` 列）
与常用列，不存逐样本（items 留在本机结果目录，翻转清单要它就带上结果目录）。不挂 workspaces 外键、不进 files 同步、
不按分支（只写 main）；建表语句随本模块，首次发布时 `CREATE TABLE IF NOT EXISTS`。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

TABLE = "bench_runs"
DDL = (
    f"""CREATE TABLE IF NOT EXISTS {TABLE} (
  "run_id" TEXT PRIMARY KEY,
  "bench" TEXT NOT NULL,
  "book" TEXT NOT NULL,
  "vols" TEXT,
  "status" TEXT NOT NULL,
  "primary_name" TEXT,
  "primary_value" REAL,
  "n" INTEGER,
  "cv" TEXT,
  "cv_git" TEXT,
  "manager" TEXT,
  "dataset" TEXT,
  "central" TEXT,
  "params" TEXT,
  "seconds" REAL,
  "baseline" INTEGER NOT NULL DEFAULT 0,
  "note" TEXT,
  "by" TEXT,
  "ran_at" TEXT NOT NULL,
  "published_at" TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  "result" TEXT NOT NULL
)""",
    f'CREATE INDEX IF NOT EXISTS {TABLE}_bench_book ON {TABLE} ("bench", "book", "ran_at")',
)
COLS = ("run_id", "bench", "book", "vols", "status", "primary_name", "primary_value", "n", "cv", "cv_git", "manager",
        "dataset", "central", "params", "seconds", "baseline", "note", "by", "ran_at", "result")


def _ran_at_utc(out: Path) -> str:
    """跑的时间（UTC ISO）：结果目录名是本机时区、还可能带 -A/-B，跨机器排序不准；取 result.json 落盘时刻换成 UTC。"""
    import datetime as dt
    t = (out / "result.json").stat().st_mtime
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def row_of(out: Path, *, baseline: bool = False, note: str = "", by: str | None = None) -> dict:
    out = Path(out)
    raw = (out / "result.json").read_bytes()
    return row_of_dict(json.loads(raw.decode("utf-8")), out.name, raw, _ran_at_utc(out),
                       baseline=baseline, note=note, by=by)


def row_of_dict(d: dict, name: str, raw: bytes, ran_at: str, *, baseline: bool = False, note: str = "",
                by: str | None = None) -> dict:
    """一份 result.json（已解析）→ 一行；`name` 是结果目录名（任务库单用 `job<号>`），`raw` 算 run_id 的短 sha。"""
    import hashlib
    e = d.get("env") or {}
    pv = d["primary"]["value"]
    # run_id 带结果内容的短 sha：两台机器同一秒跑同一 bench 不撞号；同一次重发 sha 不变，仍是幂等（GM2 审 #1269）
    rid = f"{d['bench']}/{d['book']}/{name}-{hashlib.sha256(raw).hexdigest()[:8]}"
    return {"run_id": rid, "bench": d["bench"], "book": d["book"],
            "vols": ",".join(d.get("vols") or []), "status": d["status"], "primary_name": d["primary"]["name"],
            "primary_value": float(pv) if isinstance(pv, (int, float)) else None, "n": d.get("n"),
            "cv": e.get("cv"), "cv_git": e.get("cv_git"), "manager": e.get("manager"), "dataset": e.get("dataset"),
            "central": e.get("central"), "params": e.get("params"), "seconds": d.get("seconds"),
            "baseline": 1 if baseline else 0, "note": note or None,
            "by": by or os.environ.get("GUJI_ACTOR") or None, "ran_at": ran_at,
            "result": json.dumps(d, ensure_ascii=False, sort_keys=True, default=str)}


#: 只有这两种有结论、进 bench_runs
PUBLISHABLE = ("ok", "regressed")


def publish(out: Path, conn=None, **kw) -> str:
    """写一行；返回 run_id。同一 run_id 已有就不动（`ON CONFLICT DO NOTHING`）。"""
    r = row_of(out, **kw)
    if r["status"] not in PUBLISHABLE:              # skipped／no_gold／failed 没有结论，进表只会混进历次和基线（CV0 11-29）
        raise ValueError(f"{r['status']} 的结果不发布（只发 {'／'.join(PUBLISHABLE)}）")
    check_baseline(r)
    return insert(r, conn)


def check_baseline(r: dict) -> None:
    """标基线只收正式版 cv（CV0 11-30：重标只用已发的 main 版 cv，rc／dev 不标）。"""
    from .baseline import is_formal
    if r["baseline"] and not is_formal(r.get("cv")):
        raise ValueError(f"--baseline 只收正式版 cv（三段数字，如 0.10.9），这次是 {r.get('cv')!r}："
                         "重标用已发的 tag（--cv vX.Y.Z），或发版后 guji bench baseline --promote 升 rc 护栏结果")


def insert(r: dict, conn=None) -> str:
    if conn is None:
        from ..datastore import d1conn
        conn = d1conn.connect()
    for s in DDL:
        conn.execute(s)
    cols = ", ".join(f'"{c}"' for c in COLS)
    ph = ", ".join(["%s"] * len(COLS))
    conn.execute(f'INSERT INTO {TABLE} ({cols}) VALUES ({ph}) ON CONFLICT ("run_id") DO NOTHING',
                 [r[c] for c in COLS])
    if r["baseline"]:                                      # 基线按 cv 版本留，不清旧的（CV0 11-30）
        conn.execute(f'UPDATE {TABLE} SET baseline = 1 WHERE run_id = %s', [r["run_id"]])
    conn.commit()
    return r["run_id"]


def void(run_ids: list[str], reason: str, conn=None) -> int:
    """作废（CV0 11-28 定）：不删行，`status` 改 `void`、去掉基线标记、note 末尾记原因与谁作废；
    `history`／`show --central` 缺省不列（`--all-status` 才列）。返回改了几行。"""
    if not reason:
        raise ValueError("作废要写原因（--note）")
    if conn is None:
        from ..datastore import d1conn
        conn = d1conn.connect()
    who = os.environ.get("GUJI_ACTOR") or "?"
    n = 0
    for rid in run_ids:
        cur = conn.cursor()
        cur.execute(f"SELECT 1 FROM {TABLE} WHERE run_id = %s", (rid,))
        if not cur.fetchall():
            continue
        conn.execute(f'UPDATE {TABLE} SET status = %s, baseline = 0, note = COALESCE(note, %s) || %s WHERE run_id = %s',
                     ["void", "", f" [作废（{who}）：{reason}]", rid])
        n += 1
    conn.commit()
    return n


def history(bench: str, book: str, conn=None, limit: int = 20, all_status: bool = False) -> list[dict]:
    """历次结果，新的在前。缺省只看有结论的（ok／regressed）；`all_status` 连 skipped／no_gold 一起。"""
    if conn is None:
        from ..datastore import d1conn
        conn = d1conn.connect()
    cur = conn.cursor()
    only = "" if all_status else " AND status IN ('ok', 'regressed')"
    cur.execute(f'SELECT run_id, status, primary_name, primary_value, n, cv, baseline, "by", ran_at FROM {TABLE} '
                f'WHERE bench = %s AND book = %s{only} ORDER BY ran_at DESC LIMIT %s', (bench, book, limit))
    keys = ("run_id", "status", "primary_name", "primary_value", "n", "cv", "baseline", "by", "ran_at")
    return [dict(zip(keys, row)) for row in cur.fetchall()]


def promote(d: dict, version: str, *, job: int, conn=None, ran_at: str | None = None) -> tuple[str, str]:
    """把一张 rc 护栏单的 ok 结果升为正式版 `version` 的基线（CV0 11-30 第三节③；调用方先核 cv_git 树＝tag 树）。
    中心库已有同 bench＋书＋cv_git 的 ok 行（guard 带了 --publish）就改那行，否则按结果新写一行。返回（run_id, 改／新写）。
    `cv` 列写成正式版号，原 rc 版本串记进 note。"""
    from .baseline import is_formal
    if not is_formal(version):
        raise ValueError(f"--promote 要正式版号（vX.Y.Z），不是 {version!r}")
    if d.get("status") != "ok":
        raise ValueError(f"只升 ok 的结果，这张是 {d.get('status')}")
    if conn is None:
        from ..datastore import d1conn
        conn = d1conn.connect()
    for s in DDL:
        conn.execute(s)
    e = d.get("env") or {}
    who = os.environ.get("GUJI_ACTOR") or "?"
    note = f" [由护栏单 #{job} 升为 v{version} 基线（{who}），原 cv {e.get('cv')}]"
    cur = conn.cursor()
    cur.execute(f"SELECT run_id FROM {TABLE} WHERE bench = %s AND book = %s AND cv_git = %s AND status = 'ok' "
                f"ORDER BY ran_at DESC LIMIT 1", (d["bench"], d["book"], e.get("cv_git")))
    got = cur.fetchall()
    if got:
        rid = got[0][0]
        conn.execute(f'UPDATE {TABLE} SET baseline = 1, cv = %s, note = COALESCE(note, %s) || %s WHERE run_id = %s',
                     [version, "", note, rid])
        conn.commit()
        return rid, "改"
    import datetime as dt
    raw = json.dumps(d, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    r = row_of_dict(d, f"job{job}", raw, ran_at or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    baseline=True, note=note.strip())
    r["cv"] = version
    return insert(r, conn), "新写"
