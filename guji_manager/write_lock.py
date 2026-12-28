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

class _Locks:
    """book id → 写库锁文件路径（ai-team 仓内）：来自书性质 ``write.lock_doc``（行为 write.lock_doc），不再写死书 id（GM3 12-28）。
    每次现读性质表（有缓存）；性质表读不到抛 OSError／ValueError，由调用方按各自的失败口径处理（写库前检查读不到＝提醒不拦）。"""

    @staticmethod
    def _map() -> dict:
        from . import book_policy as _bp
        return {b: _bp.behavior(b)["write.lock_doc"] for b in _bp.books_where("write.lock_doc")}

    def __contains__(self, k) -> bool:
        return k in self._map()

    def __getitem__(self, k) -> str:
        return self._map()[k]

    def __iter__(self):
        return iter(self._map())

    def __len__(self) -> int:
        return len(self._map())

    def keys(self):
        return self._map().keys()

    def items(self):
        return self._map().items()

    def get(self, k, default=None):
        return self._map().get(k, default)


LOCKS = _Locks()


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


#: 锁文件没写「至 HH:MM」时的有效期（小时）：从锁文件最后一次提交算起，超时没续就只提醒不拦（12-23 用户线定，免得忘了解锁冻住一本书）
NO_EXPIRY_HOURS = 2


def fetch_commit_time(book: str) -> dt.datetime | None:
    """锁文件最后一次提交的时间（UTC）；读不到返回 None（按没过期算，保守）。"""
    env = dict(os.environ)
    env["GH_TOKEN"] = env.get("GH_TOKEN") or env.get("GH_FULL", "")
    path = LOCKS[book].split("/contents/", 1)[1]
    try:
        r = subprocess.run(["gh", "api", f"repos/open-guji-core/ai-team/commits?path={path}&per_page=1",
                            "--jq", ".[0].commit.committer.date"], capture_output=True, text=True, env=env, timeout=60)
        if r.returncode == 0 and r.stdout.strip():
            return dt.datetime.fromisoformat(r.stdout.strip().replace("Z", "+00:00"))
    except Exception:  # noqa: BLE001
        pass
    return None


def locked(text: str, now: dt.datetime | None = None, committed_at: dt.datetime | None = None) -> str:
    """非空串＝锁还在（串里写原因）。

    「状态：锁定」「状态：已锁定」都算锁；「已解锁」「解锁」不是锁；其余写法认不出时按已锁处理并把原文报出来（不再默认当没锁）。
    写了「至 HH:MM」按时刻判过期；没写时刻的，给了 committed_at 且距今超过 NO_EXPIRY_HOURS 小时算过期（只提醒不拦）。"""
    now = now or dt.datetime.now(dt.timezone.utc)
    for line in text.splitlines():
        m = re.match(r"\s*状态[:：]\s*(.*)", line)
        if not m:
            continue
        rest = m.group(1).strip()
        if rest.startswith(("已解锁", "解锁")):
            return ""
        mm = re.match(r"(已?锁定)(.*)", rest)
        if not mm:
            return f"状态写法认不出（原文「{line.strip()[:40]}」），按已锁处理"
        t = re.search(r"(\d{1,2}):(\d{2})", mm.group(2))
        if not t:
            if committed_at is not None and (now - committed_at).total_seconds() > NO_EXPIRY_HOURS * 3600:
                return ""
            return "锁定（未写至何时）"
        h, mi = int(t.group(1)), int(t.group(2))
        passed = True
        for z in (ZoneInfo("UTC"), ZoneInfo("America/Los_Angeles")):
            n = now.astimezone(z)
            tgt = n.replace(hour=h, minute=mi, second=0, microsecond=0)
            if not (0 < (n - tgt).total_seconds() % 86400 < 43200):
                passed = False
        return "" if passed else f"锁定至 {h:02d}:{mi:02d}（未过）"
    return "锁文件里没有「状态：」行，按已锁处理" if text.strip() else ""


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
