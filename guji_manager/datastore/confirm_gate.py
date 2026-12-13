"""单字人裁（``kind=confirm``）不许再推进 events 表（2026-12-13，Sheldon 令「把旧的流程停掉」）。

12-12 起单字决定在 text_decision（见 doc/数据库/文本裁定-text_decision.md）。往 ``feedback/events/*.jsonl`` 里写 confirm 行再
``guji db push/sync`` 是旧路径：会在 events 表里冒新的 confirm，读口（落定、待审页、cv）看不见，只能靠补填 sweep 搬。
所以 push 时库里**还没有**的 confirm 行一律拒收（库里已有的老行照留，同 ``u_stamp``／换图源两道闸的口径），
并告诉写的人怎么改：``guji decision from-events <工作区> <文件>`` 把这些行转交 text_decision 并从文件里拿掉。
应急放行：环境变量 ``GUJI_ALLOW_EVENTS_CONFIRM=1``（只该给 Web 线补填用）。
"""
from __future__ import annotations

import os

ENV = "GUJI_ALLOW_EVENTS_CONFIRM"


def confirm_rows(rows) -> dict[str, str]:
    """扫出的行里 events 表的 kind=confirm 行 → ``{事件 id: 文件路径}``（环境变量放行时返回空）。"""
    if os.environ.get(ENV) == "1":
        return {}
    return {r.key[1]: r.src_path for r in rows if r.tbl == "events" and (r.cols or {}).get("kind") == "confirm"}


def message(new: list[str], found: dict[str, str], ws: str) -> str:
    files = sorted({found[i] for i in new})
    return (f"{len(new)} 条新事件是单字人裁（kind=confirm），不能再推进 events 表：单字决定 12-12 起存 text_decision，写进 events 读口看不见。"
            f"如 {new[:3]}（{files[0]}）。改法：`guji decision from-events {ws} {' '.join(files[:3])}`"
            f"（把文件里这些行交给 text_decision，并从文件里拿掉），再 push；以后用 `--ws` 直接提交或写 decisions/pending/，别写 feedback/events/。"
            f"确要照推设 {ENV}=1")


def check(cur, ws: str, found: dict[str, str]) -> None:
    """``guard(cur)`` 里调：库里没有的 confirm 行→拒收。"""
    if not found:
        return
    cur.execute("SELECT id FROM events WHERE ws = %s AND id = ANY(%s)", (ws, list(found)))
    new = sorted(set(found) - {r[0] for r in cur.fetchall()})
    if new:
        raise SystemExit(message(new, found, ws))
