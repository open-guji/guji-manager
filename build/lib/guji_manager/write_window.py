"""写库窗口闸（Book 派单 3，12-06）：殿本每小时 :16–:21、:46–:51 是 ZM 写库窗口，全唐文每小时 :45–:05 是 QTW 窗口。

窗口内跑会往中心库写的命令（如 ``pending-settle --apply``）会和那条线的推库撞（StaleBase、重复写），所以窗口内拒绝；
``--force-window`` 越过，并把越过记进 stderr 与 ``GUJI_WRITE_WINDOW_LOG`` 指的文件（缺省 ``~/.guji/force_window.log``）。
**缺省关闭**（设 ``GUJI_WRITE_WINDOW=1`` 恢复）；写库互斥以写库锁 ``write_lock`` 为准。
只看分钟（UTC 与洛杉矶整点差，分钟相同）；锁文件另由收单的 ``scripts/vol_gate.py`` 管，这里不读网络。
"""
from __future__ import annotations

import datetime as dt
import os
import sys
from pathlib import Path

DIAN, QTW = "96mid1ogzk", "995ejelvk0"
WS_BOOK = {"siku-zongmu": DIAN, DIAN: DIAN, QTW: QTW}  # siku-zongmu 是 12-18 前的旧工作区名


def enabled() -> bool:
    """固定分钟窗口缺省关（12-12：窗口约定已由写库锁 write_lock 取代，待办 #20）；设 GUJI_WRITE_WINDOW=1 才开。"""
    return os.environ.get("GUJI_WRITE_WINDOW", "").strip().lower() in ("1", "true", "yes", "on")


def in_window(minute: int, book: str) -> bool:
    if not enabled():
        return False
    if book == QTW:
        return minute >= 45 or minute <= 5
    if book == DIAN:
        return 16 <= minute <= 21 or 46 <= minute <= 51
    return False


def check(ws: str, *, what: str, force: bool = False, now: dt.datetime | None = None) -> None:
    """``ws`` 是中心库工作区 id。在该书写库窗口内且没 force：SystemExit；force：记日志放行。"""
    book = WS_BOOK.get(ws)
    if not book:
        return
    now = now or dt.datetime.now(dt.timezone.utc)
    if not in_window(now.minute, book):
        return
    name = "全唐文" if book == QTW else "殿本"
    if not force:
        raise SystemExit(f"✗ 现在是 {name} 写库窗口（{now:%H:%M} UTC，殿本 :16–:21／:46–:51，全唐文 :45–:05）：{what} 会和那条线的推库撞。"
                         "等窗口过去再跑；确要现在写加 --force-window（会记日志）")
    line = f"{now.isoformat(timespec='seconds')} 越过{name}写库窗口：{what}（ws={ws}）"
    print(f"⚠ {line}", file=sys.stderr)
    p = Path(os.environ.get("GUJI_WRITE_WINDOW_LOG") or Path.home() / ".guji" / "force_window.log")
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
