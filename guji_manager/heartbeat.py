"""定时任务「跑过了」心跳（GM2 全面审查 P1，12-27）。

每个定时任务每轮结束调一次 ``heartbeat(task, summary)``，往任务库 ``job_heartbeat`` 写一行（关 0 张也写）；
Scada 每小时对比 ``job_heartbeat_expect``，超过约定间隔没有新行就告警。表由 GM2 建，这里只写。

规矩：写失败只告警（stderr 一行），**永远不抛、不挡任务本身**；没有令牌（本机试跑）静默跳过；
干跑（dry_run）也写，summary 前缀「干跑：」，好和真跑分开。
"""
from __future__ import annotations

import datetime as _dt
import os
import socket
import sys

TABLE = "job_heartbeat"


def heartbeat(task: str, summary: str, *, dry_run: bool = False, conn=None) -> bool:
    """写一行心跳，成功返回 True。任何错误都吞掉并在 stderr 报一行。"""
    if os.environ.get("GUJI_HEARTBEAT") == "0":
        return False
    try:
        from . import __version__
        own = conn is None
        if own:
            from .jobs.d1 import connect
            conn = connect()
        try:
            now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            text = ("干跑：" if dry_run else "") + str(summary)
            conn.execute(
                f"INSERT INTO {TABLE} (task, ran_at, host, version, summary) VALUES (%s, %s, %s, %s, %s)",
                (task, now, socket.gethostname()[:60], __version__, text[:300]))
            return True
        finally:
            if own:
                try:
                    conn.close()
                except Exception:
                    pass
    except (Exception, SystemExit) as e:        # 缺令牌 connect() 会 SystemExit：也不能挡任务
        print(f"[heartbeat] {task} 心跳没写成（不影响任务）：{str(e)[:120]}", file=sys.stderr)
        return False
