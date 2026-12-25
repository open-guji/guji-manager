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
    _check_baseline_trust(r)
    return insert(r, conn)


def check_baseline(r: dict) -> None:
    """标基线只收正式版 cv（CV0 11-30：重标只用已发的 main 版 cv，rc／dev 不标）。"""
    from .baseline import is_formal
    if r["baseline"] and not is_formal(r.get("cv")):
        raise ValueError(f"--baseline 只收正式版 cv（三段数字，如 0.10.9），这次是 {r.get('cv')!r}："
                         "重标用已发的 tag（--cv vX.Y.Z），或发版后 guji bench baseline --promote 升 rc 护栏结果")


def _check_baseline_trust(r: dict) -> None:
    if not r.get("baseline"):
        return
    from .baseline import untrusted_reason
    res = r.get("result")
    try:
        res = json.loads(res) if isinstance(res, str) else res
    except ValueError:
        res = None
    why = "；".join(w for w in (untrusted_reason(res),) if w and "缺模型" in w)
    if why:
        raise ValueError(f"--baseline 不收：{why}")


def _attach_comparable(r: dict, conn) -> None:
    """写库前给结果加 `comparable`（对现行基线）：不可比／无基线的行 status 仍是 cv 的 ok／regressed，
    但下游读它要同时看 comparable.ok（12-22 CV0）。基线行本身记 {"ok": true, "state": "基线"}；已有字段不覆盖；查不到基线按「无基线」。"""
    try:
        d = json.loads(r["result"])
    except ValueError:
        return
    if "comparable" in d:
        return
    from .baseline import comparability, find
    if r.get("baseline"):
        d["comparable"] = {"ok": True, "state": "基线"}
    else:
        try:
            base = find(r["bench"], r["book"], None, conn=conn)   # 现行最新正式基线（pick 的 for_cv 只取更老的版本，这里要同版也算）
            d["comparable"] = comparability({**d, "n": r.get("n"), "vols": r.get("vols") or d.get("vols")}, base)
        except Exception as e:  # noqa: BLE001 —— 查基线失败：不写 comparable，不拦发布（下游旧行也没有这个字段，按可比）
            print(f"⚠ 没判可比性（{type(e).__name__}）：{e}", file=__import__("sys").stderr)
            return
    r["result"] = json.dumps(d, ensure_ascii=False, sort_keys=True, default=str)


def insert(r: dict, conn=None) -> str:
    if conn is None:
        from ..datastore import d1conn
        conn = d1conn.connect()
    for s in DDL:
        conn.execute(s)
    _attach_comparable(r, conn)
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
    cur.execute(f'SELECT run_id, status, primary_name, primary_value, n, cv, baseline, "by", ran_at, '
                f"json_extract(result, '$.comparable.state') FROM {TABLE} "
                f'WHERE bench = %s AND book = %s{only} ORDER BY ran_at DESC LIMIT %s', (bench, book, limit))
    keys = ("run_id", "status", "primary_name", "primary_value", "n", "cv", "baseline", "by", "ran_at", "comparable")
    return [dict(zip(keys, row)) for row in cur.fetchall()]


def _gold_change_ok(d: dict, c: dict, e: dict, version: str, conn, gold_change: dict | None) -> str:
    """「不可比」只因 n 不同、且是金标变更的重基线时放行（CV2 12-25，选 A）。返回写进 note 的说明；不满足就抛 ValueError。
    条件（都要）：①调用方带了 `--gold-change-old`（gold_change 给出旧 cv 臂同金标的样本数）；②不可比只有 n 相差一项（册集合不同照拒）；
    ③本次金标与基线金标确实不同；④旧、新两臂在同一金标下样本数一致。"""
    why = str(c.get("reason") or "")
    if not gold_change:
        raise ValueError(f"不可比的结果不升基线（{why}）")
    if "册集合不同" in why:
        raise ValueError(f"不可比的结果不升基线（{why}；册集合不同不属金标变更放行）")
    try:
        from .baseline import find, gold_changed
        base = find(d["bench"], d["book"], version, conn=conn)
        gch = gold_changed(e, base or {}, None) if base else None
        if gch is None and base:
            gch = bool(str(e.get("dataset") or "") and str(e.get("dataset")) != str(base.get("dataset") or ""))
    except (Exception, SystemExit):  # noqa: BLE001
        gch = None
    if not gch:
        raise ValueError(f"不可比的结果不升基线（{why}；金标没变或核不了，不按金标变更放行）")
    n, n_old = d.get("n"), gold_change.get("n_old_arm")
    if n is None or n_old is None or n != n_old:
        raise ValueError(f"不可比的结果不升基线（{why}；新旧两臂同金标样本数不一致：新 {n}，旧臂 {n_old}）")
    return f"；金标变更重基线（样本数 {c.get('n_base')}→{n}，新旧 cv 两臂同金标样本数一致）"


def _promote_stmts(d: dict, version: str, job: int, conn, ran_at: str | None = None,
                   accept_regressed: bool = False, gold_change: dict | None = None) -> tuple[str, str, list]:
    """一张 ok 结果升为 `version` 基线要写的语句（只读库、不写）：→ (run_id, 改／新写, [(sql, params)…])。
    语句可重放：UPDATE 的 note 已含本条说明就不再追加，INSERT 撞 run_id 不动——单批失败整批重试不会写重。"""
    from .baseline import is_formal
    if not is_formal(version):
        raise ValueError(f"--promote 要正式版号（vX.Y.Z），不是 {version!r}")
    from .baseline import effective_status
    st = effective_status(d)                # 有按册护栏时按册定（CV0 12-03）
    if st != "ok" and not (accept_regressed and st == "regressed"):
        raise ValueError(f"只升 ok 的结果，这张是 {st}")
    from .baseline import untrusted_reason
    bad = untrusted_reason(d)
    if bad:
        raise ValueError(f"不可信的结果不升基线（{bad}）")
    _c = d.get("comparable")
    if not isinstance(_c, dict):                                    # 护栏单结果还没写过库，对现行正式基线现算
        from .baseline import comparability, find
        try:
            _c = comparability(d, find(d["bench"], d["book"], version, conn=conn))
        except (Exception, SystemExit):  # noqa: BLE001 —— 查不到基线不拦（旧行没有这个判断）
            _c = None
    e = d.get("env") or {}
    gc_note = ""
    if isinstance(_c, dict) and _c.get("state") == "不可比":       # 无基线的可以升（首个基线）；册集合／n 对不上的不升
        gc_note = _gold_change_ok(d, _c, e, version, conn, gold_change)     # 金标变更重基线的明确放行（CV2 12-25）；不满足就抛
    who = os.environ.get("GUJI_ACTOR") or "?"
    note = (f" [由护栏单 #{job} 升为 v{version} 基线（{who}），原 cv {e.get('cv')}"
            + ("；变差经用户点卡认可" if st == "regressed" else "") + gc_note + "]")
    cur = conn.cursor()
    cur.execute(f"SELECT run_id FROM {TABLE} WHERE bench = %s AND book = %s AND cv_git = %s AND status = %s "
                f"ORDER BY ran_at DESC LIMIT 1", (d["bench"], d["book"], e.get("cv_git"), d.get("status")))
    got = cur.fetchall()
    if got:
        rid = got[0][0]
        return rid, "改", [(f'UPDATE {TABLE} SET baseline = 1, cv = %s, note = CASE WHEN instr(COALESCE(note, %s), %s) > 0 '
                            f'THEN note ELSE COALESCE(note, %s) || %s END WHERE run_id = %s',
                            [version, "", note, "", note, rid])]
    import datetime as dt
    raw = json.dumps(d, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    r = row_of_dict(d, f"job{job}", raw, ran_at or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    baseline=True, note=note.strip())
    r["cv"] = version
    cols = ", ".join(f'"{c}"' for c in COLS)
    ph = ", ".join(["%s"] * len(COLS))
    return r["run_id"], "新写", [
        (f'INSERT INTO {TABLE} ({cols}) VALUES ({ph}) ON CONFLICT ("run_id") DO NOTHING', [r[c] for c in COLS]),
        (f'UPDATE {TABLE} SET baseline = 1 WHERE run_id = %s', [r["run_id"]])]


def promote(d: dict, version: str, *, job: int, conn=None, ran_at: str | None = None,
            accept_regressed: bool = False) -> tuple[str, str]:
    """把一张 rc 护栏单的 ok 结果升为正式版 `version` 的基线（CV0 11-30 第三节③；调用方先核 cv_git 树＝tag 树）。
    中心库已有同 bench＋书＋cv_git 的 ok 行（guard 带了 --publish）就改那行，否则按结果新写一行。返回（run_id, 改／新写）。
    `cv` 列写成正式版号，原 rc 版本串记进 note。整批升用 `promote_many`（分批写、带完成标记）。"""
    if conn is None:
        from ..datastore import d1conn
        conn = d1conn.connect()
    for s in DDL:
        conn.execute(s)
    rid, how, stmts = _promote_stmts(d, version, job, conn, ran_at, accept_regressed)
    for sql, ps in stmts:
        conn.execute(sql, ps)
    conn.commit()
    return rid, how


# ------------------------------------------------------------------ 整批升基线：分批写＋完成标记（CV0 12-01）
#: 每版一行：status＝writing（写到一半）／done（全部写完）。护栏取基线时跳过 writing 的版本，半批不当完整基线。
#: 没有标记行的版本（这张表建之前升的）按完整算。
SETS = "bench_baseline_sets"
SETS_DDL = (f"""CREATE TABLE IF NOT EXISTS {SETS} (
  "version" TEXT PRIMARY KEY,
  "status" TEXT NOT NULL,
  "tag_tree" TEXT,
  "n" INTEGER,
  "by" TEXT,
  "started_at" TEXT,
  "done_at" TEXT
)""",)
BATCH = int(os.environ.get("GUJI_PROMOTE_BATCH", "40"))
TRIES = 5


def _now() -> str:
    import datetime as dt
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _retry(fn, what: str, tries: int = TRIES, sleep=None):
    """中心库一时 overloaded（Worker 5xx／429）：只重试这一步，退避 5、10、20…秒。"""
    import time
    from ..datastore import d1conn
    sleep = sleep or time.sleep
    for i in range(tries):
        try:
            return fn()
        except d1conn.OperationalError as e:
            if i + 1 >= tries:
                raise
            w = min(120, 5 * 2 ** i)
            print(f"  ⚠ {what}失败（{str(e)[:120]}），{w}s 后只重试这一批", flush=True)
            sleep(w)


def mark_set(conn, version: str, status: str, *, tag_tree: str | None = None, n: int | None = None, sleep=None) -> None:
    who = os.environ.get("GUJI_ACTOR") or None

    def go():
        with conn.transaction():
            for s in SETS_DDL:
                conn.execute(s)
            if status == "writing":
                conn.execute(f'INSERT INTO {SETS} ("version", "status", "tag_tree", "by", "started_at") VALUES (%s, %s, %s, %s, %s) '
                             f'ON CONFLICT ("version") DO UPDATE SET "status" = excluded."status", "tag_tree" = excluded."tag_tree", '
                             f'"by" = excluded."by", "started_at" = excluded."started_at", "done_at" = NULL',
                             [version, status, tag_tree, who, _now()])
            else:
                conn.execute(f'UPDATE {SETS} SET "status" = %s, "n" = %s, "done_at" = %s WHERE "version" = %s',
                             [status, n, _now(), version])
    _retry(go, f"写 v{version} 完成标记", sleep=sleep)


def promote_many(items: list[tuple[dict, int]], version: str, *, tag_tree: str | None = None, conn=None,
                 batch: int | None = None, sleep=None, accept_regressed: bool = False,
                 gold_change: dict | None = None) -> list[tuple[int, str, str]]:
    """整批升基线（CV0 12-01：D1 overloaded 两次让整批回滚）：先记 v<version> 标记 writing，每 `batch` 张一批写、
    单批失败只重试该批（语句可重放），全部写完才把标记改 done（护栏只认 done 的版本）。→ [(单号, run_id, 改／新写)]。"""
    if conn is None:
        from ..datastore import d1conn
        conn = d1conn.connect()
    batch = batch or BATCH
    _retry(lambda: [conn.execute(s) for s in DDL], "建表", sleep=sleep)
    mark_set(conn, version, "writing", tag_tree=tag_tree, sleep=sleep)
    out = []
    for k in range(0, len(items), batch):
        part = items[k:k + batch]
        plan = [(job, *_promote_stmts(d, version, job, conn, accept_regressed=accept_regressed,
                                      gold_change=(gold_change or {}).get(job))) for d, job in part]

        def go():
            with conn.transaction():
                for _, _, _, stmts in plan:
                    for sql, ps in stmts:
                        conn.execute(sql, ps)
        _retry(go, f"第 {k // batch + 1} 批（{len(part)} 张）", sleep=sleep)
        print(f"  ✓ 第 {k // batch + 1} 批 {len(part)} 张已写", flush=True)
        out += [(job, rid, how) for job, rid, how, _ in plan]
    mark_set(conn, version, "done", n=len(out), sleep=sleep)
    return out


def incomplete_versions(conn) -> set[str]:
    """还在写（标记 writing）的版本；表还没建或读不了按没有算。"""
    try:
        cur = conn.cursor()
        cur.execute(f'SELECT "version" FROM {SETS} WHERE "status" <> %s', ("done",))
        return {r[0] for r in cur.fetchall()}
    except Exception:                                      # noqa: BLE001
        return set()
