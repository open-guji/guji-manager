# -*- coding: utf-8 -*-
"""收单逐册闸（殿本，ZM 12-05）：每册开收前现读 ai-team `domain/殿本/写库锁.md`。

退出码 0＝可以收；1＝这册跳过（锁定未过期／读不到锁／写库窗口等不到）。
锁文件格式：`状态：锁定，至 HH:MM` 或 `状态：已解锁`；`锁定` 且没写至何时＝一直有效。
HH:MM 时区没写死：按 UTC 与洛杉矶两种读法，都没过才算锁还在（宁多跳过）；目标时刻在 12 小时内已过才算过期。
殿本还要避开 ZM 每小时 :16–:21、:46–:51 的写库窗口；全唐文避 QTW 每小时 :45–:05 窗口，并读 domain/全唐文/写库锁.md（QTW 临时长窗口用同样格式写）；最多等约 25 分钟。
用法：vol_gate.py <书ID> <册>；令牌取环境变量 GH_TOKEN（或 GH_FULL）。"""
from __future__ import annotations

import base64
import datetime as dt
import os
import re
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

LOCKS = {"96mid1ogzk": "repos/open-guji-core/ai-team/contents/domain/殿本/写库锁.md",
         "995ejelvk0": "repos/open-guji-core/ai-team/contents/domain/全唐文/写库锁.md"}


def fetch_lock(book: str = "96mid1ogzk") -> tuple[str | None, str]:
    env = dict(os.environ)
    env["GH_TOKEN"] = env.get("GH_TOKEN") or env.get("GH_FULL", "")
    r = subprocess.run(["gh", "api", LOCKS[book], "--jq", ".content"], capture_output=True, text=True, env=env, timeout=60)
    if r.returncode == 0:
        return base64.b64decode(r.stdout.strip()).decode("utf-8", "replace"), ""
    err = (r.stderr + r.stdout)
    if "Not Found" in err or "404" in err:
        return "", ""                      # 没有锁文件＝没锁
    return None, err.strip()[:200]


def locked(text: str, now: dt.datetime | None = None) -> str:
    """返回非空串＝锁还在（串里写原因）。"""
    now = now or dt.datetime.now(dt.timezone.utc)
    for line in text.splitlines():
        m = re.match(r"\s*状态[:：]\s*(锁定|已解锁)(.*)", line)
        if not m:
            continue
        if m.group(1) != "锁定":
            return ""
        t = re.search(r"(\d{1,2}):(\d{2})", m.group(2))
        if not t:
            return "锁定（未写至何时）"
        h, mi = int(t.group(1)), int(t.group(2))
        passed_everywhere = True
        for z in (ZoneInfo("UTC"), ZoneInfo("America/Los_Angeles")):
            n = now.astimezone(z)
            tgt = n.replace(hour=h, minute=mi, second=0, microsecond=0)
            diff = (n - tgt).total_seconds() % 86400
            if not (0 < diff < 43200):
                passed_everywhere = False
        return "" if passed_everywhere else f"锁定至 {h:02d}:{mi:02d}（未过）"
    return ""                              # 没有「状态：」行：不当作锁


DIAN, QTW = "96mid1ogzk", "995ejelvk0"


def in_window(minute: int, book: str = DIAN) -> bool:
    if book == QTW:                        # QTW 全唐文写库窗口每小时 :45–:05（跨整点）
        return minute >= 45 or minute <= 5
    return 16 <= minute <= 21 or 46 <= minute <= 51


def main(argv) -> int:
    book = argv[1] if len(argv) > 1 else DIAN
    vol = argv[2] if len(argv) > 2 else "?"
    name = "全唐文" if book == QTW else "殿本"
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
    if True:
        text, err = fetch_lock(book)       # 等窗口期间锁可能变了：再读一次
        if text is None or locked(text):
            print(f"[vol_gate] {name} {vol}：复查锁未通过，跳过", flush=True)
            return 1
    print(f"[vol_gate] {name} {vol}：不在写库窗口、锁已解，可收", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
