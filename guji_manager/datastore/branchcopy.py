"""开实验分支后按工作区从 main 复制数据（2026-11-18 中心库迁 D1：D1 没有分支克隆，实验分支是空的独立库）。

复制：``workspaces`` 与各张带 ``ws`` 列的表里这些工作区的行、它们的 ``changes`` 记录、被引用到的 ``imports``、``db_meta``。
rev、import_id 原样保留，所以 main 上拉的本机副本（基准 rev）在实验分支上照样能推。
大文件原文（files.body_r2）在正式桶里内容寻址，两边共用，不用复制。
"""
from __future__ import annotations

from .d1conn import insert_rows

PAGE = 1000


def _tables(cur) -> list[tuple[str, list[str]]]:
    cur.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%%' "
                "AND name NOT LIKE '_cf_%%' AND name <> '_guard' ORDER BY name")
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


def copy_workspaces(src, dst, wss: list[str]) -> dict:
    """把 ``wss`` 这些工作区从 ``src``（main）复制到 ``dst``（空的实验分支库）。返回各表行数。"""
    stats: dict[str, int] = {}
    cur = src.cursor()
    cur.execute("SELECT COALESCE(max(rev), 0) FROM changes")
    cap = int(cur.fetchone()[0])
    # 只复制两边都有的列：线上 main 有改名留下的旧列（events.payload_old／target_old，全 NULL），
    # 新分支按 schema_d1.sql 建、没有这些列，照搬 main 的列名会整批 INSERT 失败（11-30 GUJI-779）。
    have = dict(_tables(dst.cursor()))
    tables = {t: [c for c in cols if c in have[t]] for t, cols in _tables(src.cursor()) if t in have}
    stats["db_meta"] = _copy(src, dst, "db_meta", tables["db_meta"], "1 = 1", [])
    stats["workspaces"] = _copy(src, dst, "workspaces", tables["workspaces"], "ws = ANY(%s)", [wss])
    for t, cols in tables.items():
        if t in ("db_meta", "workspaces", "imports", "changes") or "ws" not in cols:
            continue
        n = _copy(src, dst, t, cols, "ws = ANY(%s)", [wss])
        if n:
            stats[t] = n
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

    stats["changes"] = _copy(src, dst, "changes", tables["changes"], "ws = ANY(%s) AND rev <= %s", [wss, cap],
                             before=_imports_for)
    stats.setdefault("imports", 0)
    return stats
