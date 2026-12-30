"""直连中心库读（经 ``d1conn`` 连接；测试里是本机 SQLite）。代替 cv 的 ``PgSource``（那个要 psycopg）。

接口同 ``WorkerSource`` 的读那一半：``status`` / ``rows`` / ``changes_since`` / ``fetch_blobs``。
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator


class SqlSource:
    def __init__(self, conn, branch: str = "main"):
        self.conn = conn
        self.branch = branch

    def describe(self) -> str:
        return f"中心库直连（{self.branch}）"

    def status(self) -> int:
        cur = self.conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'changes'")
        if not cur.fetchone():
            return 0
        from .changes_tables import REV_HEAD_EXPR
        cur.execute(f"SELECT {REV_HEAD_EXPR}")
        return int(cur.fetchone()[0])

    def rows(self, table: str, ws: str | None = None, cols: Iterable[str] | None = None,
             **filters) -> Iterator[dict]:
        if not table.replace("_", "").isalnum():
            raise ValueError(f"表名不对：{table}")
        if table == "changes" and ws is not None:
            yield from self._changes_rows(ws, cols, filters)
            return
        conds, args = [], []
        if ws is not None:
            filters = {"ws": ws, **filters}
        prefix = filters.pop("prefix", None)
        if prefix is not None:                         # 同 Worker 的 prefix：src_path 区间（走主键）
            conds.append('"src_path" >= %s AND "src_path" < %s')
            args += [str(prefix), str(prefix) + "\uffff"]
        for k, v in filters.items():
            if not k.replace("_", "").isalnum():
                raise ValueError(f"列名不对：{k}")
            # 不要给列包 CAST(... AS TEXT)：包了就用不上 (ws, src_path, id) 主键，每页全表扫（12-09 D1 过载主因）。
            # SQLite 比较时按列的亲和性转换参数，整数列传字符串照样对得上。
            if isinstance(v, (list, tuple, set, frozenset)):
                conds.append(f'"{k}" = ANY(%s)')
                args.append([str(x) for x in v])
            else:
                conds.append(f'"{k}" = %s')
                args.append(str(v))
        what = "*" if cols is None else ", ".join(f'"{c}"' for c in cols)
        page = 20 if table in ("files", "imports") else 2000
        pk, pk_index = self._pk(table)
        if pk:
            # 按主键键集分页：别用 `rowid > ? ORDER BY rowid`——D1 规划器会走 ws 前缀索引再整体排序，
            # 每页把该 ws 的全部行读一遍（12-10 events 仍每天 6.7 亿行读 = 页数 × 全 ws 行数）。
            pinned = 0                                    # 主键开头有几列是等值过滤（通常是 ws）
            for c in pk:
                if c in filters and not isinstance(filters[c], (list, tuple, set, frozenset)):
                    pinned += 1
                else:
                    break
            gen = _paged_pk(self.conn.cursor(), table, what, pk, pk_index if pinned else None,
                            pinned, conds, args, page)
        else:
            q = f'SELECT rowid AS _rid, {what} FROM "{table}" WHERE rowid > %s'
            if conds:
                q += " AND " + " AND ".join(conds)
            q += " ORDER BY rowid LIMIT %s"
            gen = _paged(self.conn.cursor(), q, args, page)
        for r in gen:
            d = dict(r)
            d.pop("_rid", None)
            d.pop("row_sha", None)
            if d.pop("body_r2", None) and "raw" in d:      # 大文件原文在 R2
                d["raw"] = self.conn.backend.get_body(d["sha256"])
            yield d

    def _changes_rows(self, ws: str, cols, filters) -> Iterator[dict]:
        """变更账按工作区读（旧单表／分表两种模式）。``since_rev``：rev 之后；``tbl``：只要这些表的行。
        分表模式下基线早于切换点（旧账已冻结）抛 ValueError，调用方（_remote_delta）退回整拉。"""
        since = int(filters.get("since_rev", 0) or 0)
        if self.conn.changes_per_ws() and since < self.conn.changes_cutover():
            raise ValueError("changes 已分表，基线早于切换点，需整拉")
        t = self.conn.changes_source(ws)
        if t is None:
            return
        what = "*" if cols is None else ", ".join(f'"{c}"' for c in cols)
        if cols is not None and "rev" not in cols:
            what += ', "rev"'
        conds, args = ["ws = %s", "rev > %s"], [ws]
        tbls = filters.get("tbl")
        if tbls is not None:
            tbls = [tbls] if isinstance(tbls, str) else list(tbls)
            conds.append("tbl IN (" + ", ".join(["%s"] * len(tbls)) + ")")
        last = since
        cur = self.conn.cursor()
        while True:
            cur.execute(f"SELECT {what} FROM {t} WHERE " + " AND ".join(conds) + " ORDER BY rev LIMIT 2000",
                        [ws, last, *(tbls or [])])
            names = [d[0] for d in cur.description or []]
            rows = cur.fetchall()
            for r in rows:
                d = dict(zip(names, r))
                last = d["rev"]
                if cols is not None and "rev" not in cols:
                    d.pop("rev")
                yield d
            if len(rows) < 2000:
                return

    def _pk(self, table: str) -> tuple[list[str], str | None]:
        """表的主键列（按键序）和主键索引名；查不到（没有主键、PRAGMA 不可用）回空，调用方退回 rowid 分页。"""
        cache = self.__dict__.setdefault("_pk_cache", {})
        if table not in cache:
            try:
                cur = self.conn.cursor()
                cur.execute(f'PRAGMA table_info("{table}")')
                info = [(r[5], r[1]) for r in cur.fetchall() if r[5]]   # (pk 序号, 列名)
                cols = [c for _, c in sorted(info)]
                idx = None
                if len(cols) > 1:
                    cur = self.conn.cursor()
                    cur.execute(f'PRAGMA index_list("{table}")')
                    idx = next((r[1] for r in cur.fetchall() if r[3] == "pk"), None)
                cache[table] = (cols, idx)
            except Exception:
                cache[table] = ([], None)
        return cache[table]

    def changes_since(self, ws: str, rev: int, limit: int = 1) -> int:
        if self.conn.changes_per_ws() and int(rev) < self.conn.changes_cutover():
            return limit                               # 基线早于切换点：当作有改动
        rows = self.conn.changes_query(ws, "1", "rev > %s", [int(rev)], f"LIMIT {int(limit)}")
        return len(rows)

    def fetch_blobs(self, shas, bucket: str = "main", workers: int = 8, ext: str = "png",
                    skip_missing: bool = False):
        from .._cv import CentralError
        raise CentralError(0, "no_blobs", "直连库拿不到图：图在 R2，请经 Worker（GUJI_DATA_TOKEN）或预先填好本地缓存")


def _paged(cur, q: str, args: list, page: int):
    """按 rowid 分页读（q 末尾是 rowid > %s … LIMIT %s）；Worker 回包太大回 500 时页减半。"""
    from .d1conn import OperationalError
    last = -1
    while True:
        try:
            cur.execute(q, [last, *args, page])
        except OperationalError:
            if page == 1:
                raise
            page = max(1, page // 2)
            continue
        names = [d[0] for d in cur.description or []]
        rows = cur.fetchall()
        for r in rows:
            yield list(zip(names, r))
        if len(rows) < page:
            return
        last = rows[-1][0]


def _paged_pk(cur, table: str, what: str, pk: list[str], pk_index: str | None, pinned: int,
              conds: list[str], args: list, page: int):
    """按主键键集分页，每页只读本页行。

    SQLite（含 D1）对行值比较 ``(pk…) > (…)`` 不做索引定位，只当过滤器，每页仍从 ws 起点扫；
    所以在主键开头 ``pinned`` 列等值过滤（ws）之后，再补一条 ``下一列 >= 上页最后值`` 让它定位。
    ``pk_index`` 非空时用 INDEXED BY 钉住主键索引：不钉的话 D1 会挑 ws 前缀的别的索引再临时排序（整 ws 读一遍）。
    Worker 回包太大回 500 时页减半。"""
    from .d1conn import OperationalError
    keys = ", ".join(f'"{c}" AS _k{i}' for i, c in enumerate(pk))
    order = ", ".join(f'"{c}"' for c in pk)
    tup = "(" + ", ".join(f'"{c}"' for c in pk) + ")"
    ph = "(" + ", ".join(["%s"] * len(pk)) + ")"
    hint = f' INDEXED BY "{pk_index}"' if pk_index else ""
    last = None
    while True:
        cs = list(conds)
        a = list(args)
        if last is not None:
            if pinned < len(pk):
                cs.append(f'"{pk[pinned]}" >= %s')
                a.append(last[pinned])
            cs.append(f"{tup} > {ph}")
            a += last
        q = f'SELECT {keys}, {what} FROM "{table}"{hint}' + (" WHERE " + " AND ".join(cs) if cs else "") \
            + f" ORDER BY {order} LIMIT %s"
        try:
            cur.execute(q, [*a, page])
        except OperationalError:
            if page == 1:
                raise
            page = max(1, page // 2)
            continue
        names = [d[0] for d in cur.description or []]
        rows = cur.fetchall()
        for r in rows:
            yield [(n, v) for n, v in zip(names, r) if not (n.startswith("_k") and n[2:].isdigit())]
        if len(rows) < page:
            return
        last = [rows[-1][i] for i in range(len(pk))]
