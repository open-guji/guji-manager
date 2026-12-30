"""`guji db history`：查中心库里某个文件「谁、哪一次」改过（只读）。

    guji db history --ws siku-zongmu config/codepoints.yaml
    guji db history -w <工作区> feedback/rulings/x.jsonl --tables files,source_files,events

查法：``changes`` 按 ``tbl = ? AND ws = ?`` 走 ``changes_tbl_ws (tbl, ws, rev)`` 索引，只在这本书这几张表的改动里
按 ``pk`` 的第一列（src_path）筛；再按 import_id 回 ``imports`` 取 actor、来源。

为什么要它（12-03 CV3 查殿本 codepoints.yaml 报 500）：手写 ``WHERE ws = ? AND pk LIKE '%…%'`` 要读整个工作区的
改动（殿本约 26 万行），只按 ``pk``／``import_id`` 过滤要读整张 changes（约 200 万行），高峰时撞 D1 的 10 秒资源窗口，
Worker 回 500（12-02 起回 503 d1_overloaded）。这里每张表读的行数＝这本书这张表的改动数（殿本 files 约 5500 行）。
"""
from __future__ import annotations

import json

#: 缺省查的表：整文件（files）和源文件登记（source_files），pk 第一列都是 src_path
DEFAULT_TABLES = ("files", "source_files")
#: 允许查的表：pk 第一列是 src_path 的（events、consumed 等逐行表的 pk 是 [src_path, id]，可按文件查）
PATH_TABLES = {"files", "source_files", "events", "consumed", "anchors", "anchor_patches_meta", "verdicts",
               "list_rows", "pending_items", "ai_notes", "corpus_files", "file_chunks", "uid_ledger", "ctx_ruling"}


def _rows(cur, sql: str, params) -> list[tuple]:
    cur.execute(sql, params)
    return cur.fetchall()


def file_history(conn, ws: str, paths: list[str], tables=DEFAULT_TABLES, limit: int = 200) -> dict:
    """``paths`` 在 ``ws`` 里的改动记录，按 rev 从新到旧，每个路径最多 ``limit`` 条（逐行表一行一条，limit 防刷屏）。"""
    bad = [t for t in tables if t not in PATH_TABLES]
    if bad:
        raise SystemExit(f"db history 不认这些表：{bad}（可查：{', '.join(sorted(PATH_TABLES))}）")
    if not paths:
        raise SystemExit("db history 要给文件路径（工作区内相对路径，如 config/codepoints.yaml）")
    cur = conn.cursor()
    out: dict = {"ws": ws, "tables": list(tables), "files": {}}
    import_ids: set[int] = set()
    for path in paths:
        hits: list[dict] = []
        for tbl in tables:
            # 只用 tbl、ws 两个等号条件定范围（走 changes_tbl_ws），pk 第一列在这个范围里现算比；ORDER BY rev 由索引给序
            rows = _rows(cur, "SELECT rev, import_id, at, op, pk, old_sha, new_sha FROM changes "
                              "WHERE tbl = %s AND ws = %s AND json_extract(pk, '$[0]') = %s "
                              "ORDER BY rev DESC LIMIT %s", (tbl, ws, path, int(limit)))
            rows = list(rows) + _per_ws_rows(conn, ws, tbl, path, limit)
            rows.sort(key=lambda r: r[0], reverse=True)
            rows = rows[:int(limit)]
            for rev, iid, at, op, pk, old, new in rows:
                if isinstance(pk, str):
                    try:
                        pk = json.loads(pk)
                    except ValueError:
                        pass
                hits.append({"rev": rev, "at": at, "tbl": tbl, "op": op, "import_id": iid,
                             "pk": pk, "old_sha": old, "new_sha": new})
                if iid is not None:
                    import_ids.add(int(iid))
        hits.sort(key=lambda h: h["rev"], reverse=True)
        out["files"][path] = hits[:limit]
    imports: dict[int, dict] = {}
    if import_ids:
        rows = _rows(cur, "SELECT import_id, source, git_commit, actor, started_at FROM imports "
                          "WHERE import_id IN (SELECT value FROM json_each(%s))", (json.dumps(sorted(import_ids)),))
        imports = {int(r[0]): {"source": r[1], "git_commit": r[2], "actor": r[3], "started_at": r[4]} for r in rows}
    for hits in out["files"].values():
        for h in hits:
            info = imports.get(h["import_id"]) if h["import_id"] is not None else None
            h["actor"] = info["actor"] if info else None
            h["source"] = info["git_commit"] or info["source"] if info else None
    return out


def _per_ws_rows(conn, ws: str, tbl: str, path: str, limit: int) -> list:
    """分表模式：这本书的 ch_ 表只有 rev 主键，按 rev 倒序分页读、在本机筛 tbl 和路径（冷门路径要读完整本书的账）。
    旧单表模式没有这个表，返回 []。"""
    if not conn.changes_per_ws():
        return []
    t = conn.changes_source(ws)
    if t is None:
        return []
    out: list = []
    last = None
    cur = conn.cursor()
    while len(out) < limit:
        if last is None:
            cur.execute(f"SELECT rev, tbl, op, pk FROM {t} ORDER BY rev DESC LIMIT 5000")
        else:
            cur.execute(f"SELECT rev, tbl, op, pk FROM {t} WHERE rev < %s ORDER BY rev DESC LIMIT 5000", [last])
        rows = cur.fetchall()
        for rev, ctbl, op, pk in rows:
            if ctbl != tbl:
                continue
            try:
                first = (json.loads(pk) if isinstance(pk, str) else pk)[0]
            except (ValueError, TypeError, IndexError):
                continue
            if first == path:
                iid, at = _import_of(cur, rev)             # 分表不存 import_id／at：按 imports 的 rev 区间查
                out.append((rev, iid, at, op, pk, None, None))
                if len(out) >= limit:
                    break
        if len(rows) < 5000:
            break
        last = rows[-1][0]
    return out


def _import_of(cur, rev: int):
    """rev 属于哪次导入：imports 里 rev_from < rev <= rev_to；查不到（空导入、没记区间）回 (None, None)。"""
    cur.execute("SELECT import_id, COALESCE(finished_at, started_at) FROM imports WHERE rev_from < %s AND rev_to >= %s "
                "ORDER BY import_id LIMIT 1", [rev, rev])
    r = cur.fetchone()
    return (r[0], r[1]) if r else (None, None)
