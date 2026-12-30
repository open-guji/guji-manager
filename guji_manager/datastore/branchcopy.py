"""开实验分支后按工作区从 main 复制数据（2026-11-18 中心库迁 D1：D1 没有分支克隆，实验分支是空的独立库）。

缺省（2026-12-06 起）不复制 ``changes`` 历史与 imports（D1 写入计费：殿本一份 changes 约 26 万行）；只补每个工作区一条
占位 changes 行（pk 为 ``{"bulk_rows": 0}``，让本机副本遇到它就整拉）并把库版本 max(rev) 对齐到 main 开工时的版本，所以推库守卫照样能用。
``with_changes=True`` 才照旧复制历史。``reuse=True`` 在已有分支上只补 main 上 rev 大于上次复制点的行。
复制：``workspaces`` 与各张带 ``ws`` 列的表里这些工作区的行、它们的 ``changes`` 记录、被引用到的 ``imports``、``db_meta``。
rev、import_id 原样保留，所以 main 上拉的本机副本（基准 rev）在实验分支上照样能推。
大文件原文（files.body_r2）在正式桶里内容寻址，两边共用，不用复制。
"""
from __future__ import annotations

import re

from .changes_tables import COLUMNS as CH_COLS, REV_HEAD_EXPR, REV_HEAD_KEY, changes_table, create_stmt, is_changes_table
from .d1conn import change_stmts, insert_rows

PAGE = 1000


def _tables(cur) -> list[tuple[str, list[str]]]:
    """要复制的表。`pending_live`（12-20）、`pending_vol_at`（12-21）由 pending_items 上的触发器维护、没有 rowid，不复制：目标库写 pending_items 时自己长出来。"""
    cur.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%%' "
                "AND name NOT LIKE '_cf_%%' AND name <> '_guard' AND name NOT IN ('pending_live', 'pending_vol_at') ORDER BY name")
    out = []
    for (t,) in cur.fetchall():
        cur.execute("SELECT name FROM pragma_table_info(%s) ORDER BY cid", (t,))
        out.append((t, [r[0] for r in cur.fetchall()]))
    return out


def _copy(src, dst, t: str, cols: list[str], where: str, args: list, before=None) -> int:
    from .d1sql import bindable
    sel = ", ".join(f'"{c}"' for c in cols)
    from .d1conn import OperationalError
    cur = src.cursor()
    last, n, page = -1, 0, (20 if t in ("files", "imports") else PAGE)    # 这两张表单行可上 MB
    while True:
        try:
            cur.execute(f'SELECT rowid, {sel} FROM "{t}" WHERE {where} AND rowid > %s ORDER BY rowid LIMIT %s',
                        (*args, last, page))
        except OperationalError:            # 回包太大 Worker 回 500：页减半再来
            if page == 1:
                raise
            page = max(1, page // 2)
            continue
        rows = cur.fetchall()
        if not rows:
            return n
        if before is not None:
            before(rows)
        with dst.transaction():
            insert_rows(dst, f'"{t}"', [f'"{c}"' for c in cols], [[bindable(v) for v in r[1:]] for r in rows],
                        conflict="ON CONFLICT DO NOTHING")
        n += len(rows)
        last = rows[-1][0]


MARK = "branch_copy_rev"


def _stub(src, dst, wss: list[str], cap: int) -> None:
    """不带 changes 历史时：补一条 imports 与每个 ws 一条占位 changes，使 dst.heads() == main 开工时的版本。"""
    cur = src.cursor()
    cur.execute("SELECT COALESCE(max(import_id), 0) FROM imports")
    iid = int(cur.fetchone()[0])
    with dst.transaction():
        if iid:
            insert_rows(dst, '"imports"', ['"import_id"', '"source"', '"rev_from"', '"rev_to"'],
                        [[iid, "branch-copy-stub", cap, cap]], conflict="ON CONFLICT DO NOTHING")
        rows = [[max(1, cap - i), iid or None, "_branch_copy", "update", w, '{"bulk_rows": 0}']
                for i, w in enumerate(wss)]
        if src.changes_per_ws():            # 主库已分表：占位行进各工作区自己的 ch_ 表，计数行对齐到 cap
            for r in rows:
                for sql, p in change_stmts([(r[0], r[1], r[2], r[3], r[4], r[5], None, None)]):
                    dst.cursor().execute(sql, p)
            dst.cursor().execute("UPDATE db_meta SET value = %s WHERE key = %s", (str(cap), REV_HEAD_KEY))
            return
        insert_rows(dst, '"changes"', ['"rev"', '"import_id"', '"tbl"', '"op"', '"ws"', '"pk"'], rows,
                    conflict="ON CONFLICT DO NOTHING")


def _set_mark(dst, cap: int) -> None:
    cur = dst.cursor()
    with dst.transaction():
        cur.execute('DELETE FROM db_meta WHERE "key" = %s', (MARK,))
        cur.execute('INSERT INTO db_meta ("key", "value") VALUES (%s, %s)', (MARK, str(cap)))


def _pkcols(dst, t: str) -> list[str]:
    c = dst.cursor()
    c.execute("SELECT name FROM pragma_table_info(%s) WHERE pk > 0 ORDER BY pk", (t,))
    return [x[0] for x in c.fetchall()]


def _reuse(src, dst, wss: list[str], tables, cap: int) -> dict:
    import json
    cur = dst.cursor()
    cur.execute('SELECT "value" FROM db_meta WHERE "key" = %s', (MARK,))
    r = cur.fetchone()
    if not r:
        raise SystemExit("--reuse：这个分支不是 branch create 复制出来的（db_meta 没有 branch_copy_rev），不能补差异")
    mark = int(r[0])
    if dst.heads()[0] != mark:
        raise SystemExit(f"--reuse：分支上推过库（库版本 {dst.heads()[0]} ≠ 复制点 {mark}），补差异会盖掉分支上的改动；"
                         "请 branch delete 后重开，或换一个分支")
    stats: dict = {"reused": True, "from_rev": mark, "to_rev": cap}
    if cap <= mark:
        return stats
    # main 上这段时间删掉的行：按 changes 里 op=delete 的主键删
    pkc: dict[str, list[str]] = {}
    dels = [r for w in wss for r in src.changes_query(w, "tbl, pk", "rev > %s AND rev <= %s AND op = 'delete'", [mark, cap])]
    for t, pk in dels:
        if t not in tables:
            continue
        pkc.setdefault(t, _pkcols(dst, t))
        vals = json.loads(pk) if isinstance(pk, str) else pk
        if isinstance(vals, list) and pkc[t] and len(vals) == len(pkc[t]):
            with dst.transaction():
                dst.cursor().execute(f'DELETE FROM "{t}" WHERE ' + " AND ".join(f'"{c}" = %s' for c in pkc[t]), vals)
            stats["deleted"] = stats.get("deleted", 0) + 1

    def _replacer(t, cols):
        pk = _pkcols(dst, t)
        idx = [cols.index(k) for k in pk]

        def before(rows):                       # 先删同主键的旧行再插，更新过的行也能补上
            with dst.transaction():
                for row in rows:
                    dst.cursor().execute(f'DELETE FROM "{t}" WHERE ' + " AND ".join(f'"{k}" = %s' for k in pk),
                                         [row[1 + i] for i in idx])
        return before if pk else None

    for t, cols in tables.items():
        if t in ("db_meta", "imports", "changes") or "ws" not in cols or "rev" not in cols:
            continue
        n = _copy(src, dst, t, cols, "ws = ANY(%s) AND rev > %s AND rev <= %s", [wss, mark, cap],
                  before=_replacer(t, cols))
        if n:
            stats[t] = n
    with dst.transaction():
        dst.cursor().execute("DELETE FROM changes WHERE tbl = '_branch_copy'")
        if src.changes_per_ws():
            for w in wss:
                if dst.changes_source(w):
                    dst.cursor().execute(f"DELETE FROM {changes_table(w)} WHERE tbl = '_branch_copy'")
    _stub(src, dst, wss, cap)
    _set_mark(dst, cap)
    return stats


BRANCH_NAME_RE = re.compile(r"^exp/GUJI-[0-9]+(-[a-z0-9]+)*$")


def check_branch_name(name: str) -> None:
    """实验分支名本地校验（Worker 同口径，CV0 12-07）：``exp/GUJI-<数字>(-<小写字母或数字>)*``，≤63 字符，无中文／大写。"""
    if len(name) > 63 or not BRANCH_NAME_RE.match(name):
        raise SystemExit(f"实验分支名不合规：{name!r}。要 exp/GUJI-<卡号数字>(-<小写字母或数字>)*，最多 63 字符，不能有中文／大写／下划线，"
                         "例 exp/GUJI-1206-d1w-maijing")


def copy_workspaces(src, dst, wss: list[str], *, with_changes: bool = False, reuse: bool = False) -> dict:
    """把 ``wss`` 这些工作区从 ``src``（main）复制到 ``dst``（空的实验分支库；``reuse`` 时是已复制过的库，只补差异）。返回各表行数。"""
    stats: dict[str, int] = {}
    cur = src.cursor()
    cur.execute(f"SELECT {REV_HEAD_EXPR}")
    cap = int(cur.fetchone()[0])
    # 只复制两边都有的列：线上 main 有改名留下的旧列（events.payload_old／target_old，全 NULL），
    # 新分支按 schema_d1.sql 建、没有这些列，照搬 main 的列名会整批 INSERT 失败（11-30 GUJI-779）。
    have = dict(_tables(dst.cursor()))
    tables = {t: [c for c in cols if c in have[t]] for t, cols in _tables(src.cursor()) if t in have}
    if reuse:
        return _reuse(src, dst, wss, tables, cap)
    stats["db_meta"] = _copy(src, dst, "db_meta", tables["db_meta"], "1 = 1", [])
    stats["workspaces"] = _copy(src, dst, "workspaces", tables["workspaces"], "ws = ANY(%s)", [wss])
    for t, cols in tables.items():
        if t in ("db_meta", "workspaces", "imports", "changes") or "ws" not in cols:
            continue
        n = _copy(src, dst, t, cols, "ws = ANY(%s)", [wss])
        if n:
            stats[t] = n
    if not with_changes:
        _stub(src, dst, wss, cap)
        _set_mark(dst, cap)
        stats["changes"] = 0
        stats["imports"] = 0
        return stats
    _set_mark(dst, cap)
    # changes 引用 imports（外键）：不再先单独 SELECT DISTINCT import_id 扫一遍这些工作区的全部 changes
    # （changes 的 import_id 没索引，殿本一次读约 26 万行；12-02 起 24 次读了 1300 万行，CV0 12-03 要省），
    # 改成复制 changes 时逐页带出本页用到、还没复制的 imports，changes 只读一遍。
    # changes 只复制到开工时 main 的库版本为止：main 上一直有人推库，追着尾巴复制会读到别人正在分段提交的推库
    # （12-04 CV3 复制三个工作区近一小时，末尾一页撞 FOREIGN KEY constraint failed）。
    ic = tables["changes"].index("import_id")
    done: set[int] = set()

    def _imports_for(rows) -> None:
        need = sorted({r[1 + ic] for r in rows if r[1 + ic] is not None} - done)
        for i in range(0, len(need), 500):
            chunk = need[i:i + 500]
            stats["imports"] = stats.get("imports", 0) + _copy(src, dst, "imports", tables["imports"],
                                                               "import_id = ANY(%s)", [chunk])
            cur = dst.cursor()
            cur.execute("SELECT import_id FROM imports WHERE import_id = ANY(%s)", (chunk,))
            miss = sorted(set(chunk) - {r[0] for r in cur.fetchall()})
            if miss:
                raise SystemExit(f"复制 changes 时 main 的 imports 里没有 {miss[:5]}（共 {len(miss)} 个）：已复制的部分留在分支里，"
                                 "先 guji db branch delete 再重开；反复出现报 GM2")
        done.update(need)

    if src.changes_per_ws():
        stats["changes"] = 0
        for w in wss:
            ct = changes_table(w)
            if not src.changes_source(w):
                continue
            dst.cursor().execute(create_stmt(ct))
            ic = CH_COLS.index("import_id")
            tables[ct] = list(CH_COLS)
            stats["changes"] += _copy(src, dst, ct, tables[ct], "rev <= %s", [cap], before=_imports_for)
        dst.cursor().execute("UPDATE db_meta SET value = %s WHERE key = %s", (str(cap), REV_HEAD_KEY))
    else:
        stats["changes"] = _copy(src, dst, "changes", tables["changes"], "ws = ANY(%s) AND rev <= %s", [wss, cap],
                                 before=_imports_for)
    stats.setdefault("imports", 0)
    return stats


#: 远程实验分支复制超过这个行数（估算，不含 changes 历史）要显式 --yes-cost：D1 每写 1 行计费，二级索引更贵
REMOTE_COPY_MAX_ROWS = 2_000_000


def estimate_copy_rows(src, wss: list[str], *, with_changes: bool = False) -> dict[str, int]:
    """复制这些工作区会写多少行（按 main 上各表该工作区的行数数，每张表一次 count，读量约等于行数）。"""
    cur = src.cursor()
    out: dict[str, int] = {}
    for t, cols in _tables(cur):
        if "ws" not in cols or t in ("imports",) or (t == "changes" and not with_changes) or is_changes_table(t):
            continue
        cur.execute(f'SELECT count(*) FROM "{t}" WHERE ws = ANY(%s)', (wss,))
        n = int(cur.fetchone()[0])
        if n:
            out[t] = n
    if with_changes and src.changes_per_ws():
        for w in wss:
            if src.changes_source(w):
                cur.execute(f"SELECT count(*) FROM {changes_table(w)}")
                out["changes"] = out.get("changes", 0) + int(cur.fetchone()[0])
    return out
