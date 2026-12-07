# -*- coding: utf-8 -*-
"""收单逐册闸（殿本，ZM 12-05）：每册开收前现读 ai-team `domain/殿本/写库锁.md`。

退出码 0＝可以收；1＝这册跳过（锁定未过期／读不到锁／写库窗口等不到）。
锁文件格式：`状态：锁定，至 HH:MM` 或 `状态：已解锁`；`锁定` 且没写至何时＝一直有效。
HH:MM 时区没写死：按 UTC 与洛杉矶两种读法，都没过才算锁还在（宁多跳过）；目标时刻在 12 小时内已过才算过期。
殿本还要避开 ZM 每小时 :16–:21、:46–:51 的写库窗口；全唐文避 QTW 每小时 :45–:05 窗口，并读 domain/全唐文/写库锁.md（QTW 临时长窗口用同样格式写）；最多等约 25 分钟。
用法：vol_gate.py <书ID> <册>；令牌取环境变量 GH_TOKEN（或 GH_FULL）。
锁与窗口的判法在包内 `guji_manager/write_lock.py`、`write_window.py`（与 `guji db push/sync`、`pending-settle` 共用），本脚本只管逐册等候与复查。"""
from __future__ import annotations

import datetime as dt
import sys
import time

from guji_manager import write_lock as _wl
from guji_manager import write_window as _ww

# 判定本体在包内 write_lock.py（锁文件）与 write_window.py（写库窗口），这里只留薄包装，
# 保住本脚本的命令行与 land_web_loop.py、测试对 vol_gate.<名> 的引用（monkeypatch 打这里照旧生效）。
LOCKS = _wl.LOCKS
DIAN, QTW = _ww.DIAN, _ww.QTW


def fetch_lock(book: str = DIAN) -> tuple[str | None, str]:
    """(锁文件全文, 错误)。404＝没锁文件→("", "")；读不到→(None, 原因)。"""
    return _wl.fetch_lock(book)


def locked(text: str, now: dt.datetime | None = None) -> str:
    """返回非空串＝锁还在（串里写原因）。"""
    return _wl.locked(text, now)


def in_window(minute: int, book: str = DIAN) -> bool:
    """殿本 :16–:21、:46–:51，全唐文 :45–:05；别的书没有写库窗口（12-07 起与 write_window 同口径，原先按殿本算）。"""
    return _ww.in_window(minute, book)


def main(argv) -> int:
    book = argv[1] if len(argv) > 1 else DIAN
    vol = argv[2] if len(argv) > 2 else "?"
    name = {QTW: "全唐文", DIAN: "殿本"}.get(book, book)
    if book in LOCKS:                               # 殿本、全唐文都有写库锁文件（ai-team domain/<书>/写库锁.md），404＝没锁
        text, err = fetch_lock(book)
        if text is None:
            print(f"[vol_gate] {name} {vol}：读不到写库锁（{err}），保守跳过", flush=True)
            return 1
        why = locked(text)
        if why:
            print(f"[vol_gate] {name} {vol}：{why}，跳过", flush=True)
            return 1
    for _ in range(25):                    # 全唐文窗口最长约 21 分钟
        if not in_window(dt.datetime.now(dt.timezone.utc).minute, book):
            break
        time.sleep(60)
    else:
        print(f"[vol_gate] {name} {vol}：等不到写库窗口外，跳过", flush=True)
        return 1
    if book in LOCKS:                      # 没有锁文件的书不复查（原先写死 if True，非殿本／全唐文会 KeyError 崩）
        text, err = fetch_lock(book)       # 等窗口期间锁可能变了：再读一次
        if text is None or locked(text):
            print(f"[vol_gate] {name} {vol}：复查锁未通过，跳过", flush=True)
            return 1
    print(f"[vol_gate] {name} {vol}：不在写库窗口、锁已解，可收", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
