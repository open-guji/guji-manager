# -*- coding: utf-8 -*-
"""写库锁（ai-team `domain/<书>/写库锁.md`）的读取与判定，供 `guji db push/sync` 写前检查用（GM4 12-06）。

放在包内（pip 装 tag 时 scripts/ 不在包里，上一版从 scripts/vol_gate.py 加载会静默失效，GM2 事后审指出）。
判法与 `scripts/vol_gate.py`（收单逐册闸）一致：`状态：锁定，至 HH:MM`／`状态：已解锁`；HH:MM 按 UTC 与洛杉矶两种读法，
都没过才算锁还在；`锁定` 没写至何时＝一直有效。令牌取环境变量 GH_TOKEN（或 GH_FULL）。"""
from __future__ import annotations

import base64
import datetime as dt
import os
import re
import subprocess
from zoneinfo import ZoneInfo

LOCKS = {"96mid1ogzk": "repos/open-guji-core/ai-team/contents/domain/殿本/写库锁.md",
         "995ejelvk0": "repos/open-guji-core/ai-team/contents/domain/全唐文/写库锁.md"}


def fetch_lock(book: str) -> tuple[str | None, str]:
    """(锁文件全文, 错误)。404＝没锁文件→("", "")；读不到→(None, 原因)。"""
    env = dict(os.environ)
    env["GH_TOKEN"] = env.get("GH_TOKEN") or env.get("GH_FULL", "")
    r = subprocess.run(["gh", "api", LOCKS[book], "--jq", ".content"], capture_output=True, text=True, env=env, timeout=60)
    if r.returncode == 0:
        return base64.b64decode(r.stdout.strip()).decode("utf-8", "replace"), ""
    err = r.stderr + r.stdout
    if "Not Found" in err or "404" in err:
        return "", ""
    return None, err.strip()[:200]


def locked(text: str, now: dt.datetime | None = None) -> str:
    """非空串＝锁还在（串里写原因）。"""
    now = now or dt.datetime.now(dt.timezone.utc)
    for line in text.splitlines():
        m = re.match(r"\s*状态[:：]\s*(已?锁定|已解锁)(.*)", line)
        if not m:
            continue
        if m.group(1) not in ("锁定", "已锁定"):
            return ""
        t = re.search(r"(\d{1,2}):(\d{2})", m.group(2))
        if not t:
            return "锁定（未写至何时）"
        h, mi = int(t.group(1)), int(t.group(2))
        passed = True
        for z in (ZoneInfo("UTC"), ZoneInfo("America/Los_Angeles")):
            n = now.astimezone(z)
            tgt = n.replace(hour=h, minute=mi, second=0, microsecond=0)
            if not (0 < (n - tgt).total_seconds() % 86400 < 43200):
                passed = False
        return "" if passed else f"锁定至 {h:02d}:{mi:02d}（未过）"
    return ""


def holder_of(text: str) -> str:
    m = re.search(r"谁[:：]\s*([^\s　]+)", text or "")
    return m.group(1) if m else ""


def is_holder(holder: str, actor: str) -> bool:
    """持锁人放行：GUJI_ACTOR 与锁里「谁：」相等（忽略大小写），或等于「谁：」按 - 切出的首段（QTW-总览 ↔ QTW）。
    不做前缀匹配（GUJI_ACTOR=GM 不能放行 GM4 的锁）。"""
    if not holder or not actor:
        return False
    h, a = holder.upper(), actor.upper()
    return h == a or h.split("-")[0] == a
