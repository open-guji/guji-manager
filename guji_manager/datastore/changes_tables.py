"""changes 按工作区分表：表名、建表语句、全局 rev 计数行（设计见 ai-team／项目报告 changes-per-ws-1230.md）。

**这是 changes 分表的统一入口**：表名函数、建表语句、计数行语句都只在这里定义，Worker 的
``worker/src/changestable.ts`` 用同一组规则和同一组测试向量（tests/test_changes_tables.py 与
worker/test/changestable.test.ts 里的 VECTORS 必须一致）。

规则：
- 一个工作区（ws）一张表 ``ch_<ws 小写、非 [a-z0-9] 换成 _>_<sha1(ws) 前 6 位>``，只含 [a-z0-9_]，可直接拼进 SQL。
- 只留 ``rev`` 主键一个索引（每行写入 1 次，原 changes 带两个索引每行 3 次）。
- 全局 rev 用 ``db_meta`` 里的计数行 ``rev_head``：写入批第一句守卫「值不等于期望就让整批失败」，批末一句更新。
- 归档一本书：数据行删完后直接 ``DROP TABLE``（几乎不写）。

本模块只放纯函数，不碰网络和库。上线前（``changes_mode`` 仍是 single）没有任何调用方。
"""
from __future__ import annotations

import hashlib
import re

#: 同 Worker 的工作区名校验（files.ts WS_RE 最宽的一个）
WS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
TABLE_RE = re.compile(r"^ch_[a-z0-9_]+_[0-9a-f]{6}$")

#: db_meta 里的键
REV_HEAD_KEY = "rev_head"
MODE_KEY = "changes_mode"                 # 'single'（缺省，旧单表）| 'per_ws'
CUTOVER_KEY = "changes_cutover_rev"       # 切换时的 rev：基线小于它的工作区必须整拉

#: manager 请求头，让 Worker 能区分新旧版本（旧版没有这个头）
CLIENT_HEADER = "x-guji-client"

COLUMNS = ("rev", "import_id", "at", "tbl", "op", "ws", "pk", "old_sha", "new_sha")


def changes_table(ws: str) -> str:
    """工作区 ``ws`` 的 changes 表名。ws 不合法（含空、None、特殊字符）抛 ValueError。"""
    if not isinstance(ws, str) or not WS_RE.match(ws):
        raise ValueError(f"工作区名不合法，不能做 changes 表名：{ws!r}")
    safe = re.sub(r"[^a-z0-9]", "_", ws.lower())
    return f"ch_{safe}_{hashlib.sha1(ws.encode('utf-8')).hexdigest()[:6]}"


def is_changes_table(name: str) -> bool:
    return bool(TABLE_RE.match(name or ""))


def create_stmt(table: str) -> str:
    """建表语句（IF NOT EXISTS：每批第一句，已存在时不写）。table 必须来自 changes_table。"""
    if not is_changes_table(table):
        raise ValueError(f"不是 changes 分表名：{table!r}")
    return (f"CREATE TABLE IF NOT EXISTS {table} ("
            "rev INTEGER PRIMARY KEY, import_id INTEGER, "
            "at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), "
            "tbl TEXT NOT NULL, op TEXT NOT NULL, ws TEXT, pk TEXT NOT NULL, old_sha TEXT, new_sha TEXT, "
            "CHECK (op IN ('insert', 'update', 'delete')))")


def rev_guard_sql() -> str:
    """守卫：库版本不等于 ?1 就违反 _guard.ok NOT NULL，整批回滚；相等时不写任何行。"""
    return ("INSERT INTO _guard (ok) SELECT NULL WHERE COALESCE((SELECT CAST(value AS INTEGER) FROM db_meta "
            f"WHERE key = '{REV_HEAD_KEY}'), -1) <> ?1")


def rev_bump_sql() -> str:
    """批末更新计数行：?1 新版本。"""
    return ("INSERT INTO db_meta (key, value) VALUES ('" + REV_HEAD_KEY + "', ?1) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value")


def insert_sql(table: str) -> str:
    if not is_changes_table(table):
        raise ValueError(f"不是 changes 分表名：{table!r}")
    return (f"INSERT INTO {table} (rev, import_id, tbl, op, ws, pk, old_sha, new_sha) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)")
