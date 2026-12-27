"""一批单跑完，主动告诉提交人（2026-11-04）。

走 claude-relay 的 send-to-roster（和 ai-team 的 process/send.py 同一条路，只在内部）：按 `submitted_by`
（提交时的 GUJI_JOBS_WHO 名字）找花名册里的人叫醒。需要环境变量 CLAUDE_RELAY_TOKEN，或本机 ~/.config/claude-relay/token；
没有令牌的执行方不认领通知（留给有令牌的机器发；单子已落库，提交人仍可 `guji_jobs ls／wait`）。
发送失败不影响任何单的结果：认领退回，下次有单收尾再试；名字不在花名册（HTTP 404）就不再试。
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .._cv import jobs_store as S

DEFAULT_URL = "https://relay.open-guji.com/send/send-to-roster"
_disabled = False      # 库里还没有 notified_at 列（没跑 guji_jobs init）：本进程不再试，领单照常
_ICON = {"succeeded": "✓", "failed": "✗", "blocked": "拦", "cancelled": "停"}


def _token() -> str | None:
    t = os.environ.get("CLAUDE_RELAY_TOKEN")
    if t:
        return t
    f = os.path.expanduser("~/.config/claude-relay/token")
    try:
        return open(f, encoding="utf-8").read().strip() or None
    except OSError:
        return None


def message(jobs: list[dict], group: dict | None = None) -> str | None:
    """通知正文；全是被取消的单就不打扰（返回 None）。``group`` 是 notify_due 的分组（带 batch／done／counts）。"""
    if all(j["status"] == "cancelled" for j in jobs):
        return None
    g = group or {}
    n_ok = sum(j["status"] == "succeeded" for j in jobs)
    bad = [j for j in jobs if j["status"] in ("failed", "blocked")]
    batch = g.get("batch")
    if batch and g.get("done"):
        c = g.get("counts") or {}
        nb = c.get("failed", 0) + c.get("blocked", 0)
        head = (f"【任务库】批次「{batch}」全部结束：共 {g.get('total')} 条，{c.get('succeeded', 0)} 成功"
                + (f"，{nb} 未成" if nb else "") + (f"，{c['cancelled']} 已停" if c.get("cancelled") else "") + "。"
                + ("（未成的单收尾时已另行通知过的不再列出）" if nb > len(bad) else ""))
    elif bad and n_ok == 0 and len(bad) == len([j for j in jobs if j["status"] != "cancelled"]):
        # 失败即时通知（名下／本批可能还有单在排队／在跑，见 store_d1.FAIL_NOTIFY_MIN）
        where = f"批次「{batch}」" if batch else "你提交的单"
        head = f"【任务库】{where}有 {len(bad)} 条未成（失败／拦下），其余单若还在跑，全部结束后另行汇总。"
    elif batch or g.get("by"):
        # 单个／分批收尾（名下或本批还有单在排队／在跑也不等，store_d1.DONE_NOTIFY_MIN）
        where = f"批次「{batch}」" if batch else "你提交的单"
        head = f"【任务库】{where}有 {len(jobs)} 条已结束：{n_ok} 成功" + (f"，{len(bad)} 未成" if bad else "") + "（其余单若还在跑，各自收尾后另行通知）。"
    else:
        head = f"【任务库】你提交的 {len(jobs)} 条单已全部结束：{n_ok} 成功" + (f"，{len(bad)} 未成" if bad else "") + "。"
    lines = []
    for j in jobs:
        tail = f"：{(j['error'] or '').splitlines()[0][:120]}" if j["status"] != "succeeded" and j["error"] else ""
        lines.append(f"#{j['id']} {j['book'] or j['kind']} {_ICON.get(j['status'], j['status'])}{tail}")
        lines += _warn_lines(j)
    more = f"（另有 {len(lines) - 30} 条略）" if len(lines) > 30 else ""
    tip = "详情 `guji_jobs show <单号>`；失败的可 `guji_jobs retry <单号>`。" if bad else "详情 `guji_jobs show <单号>`。"
    if any(j.get("warns") for j in jobs if j["status"] != "cancelled"):
        tip += "⚠ 是单上的提醒（成功的单也看一眼：重试前的失败、不挡单的补入账失败等）。"
    return head + "\n" + "\n".join(lines[:30]) + more + "\n" + tip


#: 每条单最多带几条提醒（warn 事件），每条截多长
WARN_MAX, WARN_LEN = 3, 160


def _warn_lines(j: dict) -> list[str]:
    """单上的提醒（库层带回的 ``warns``：重试成功前那次的失败原因、uid 补入账失败等不挡单的事）。
    失败单的最后一条（``finish`` 写的就是 error）已在上一行，不重复；取消单不报。"""
    if j["status"] == "cancelled":
        return []
    first = ((j.get("error") or "").splitlines() or [""])[0][:60]
    seen: list[str] = []
    for w in j.get("warns") or ():
        t = " ".join(str(w).split())
        if not t or t in seen or (first and first in t and j["status"] != "succeeded"):
            continue
        seen.append(t)
    out = [f"   ⚠ {t[:WARN_LEN - 1] + '…' if len(t) > WARN_LEN else t}" for t in seen[-WARN_MAX:]]
    if len(seen) > WARN_MAX:
        out.insert(0, f"   ⚠ 共 {len(seen)} 条提醒，只列最后 {WARN_MAX} 条")
    return out


#: 提交时用的旧 Project 名 → 现名（花名册里只有现名；旧名发过去是 404、通知就丢了）。11-23 起 A21 改名 CV1，
#: 其余 A 系列改名见 ai-team 通用/通讯录.md。新改名在这里加一行。
RENAMED = {"A21": "CV1"}


def _send(to: str, text: str) -> str:
    """返回 'ok' | 'gone'（名字不在花名册，别再试）| 'retry'。"""
    to = RENAMED.get(to, to)
    tok = _token()
    if not tok:
        return "gone"
    req = urllib.request.Request(
        os.environ.get("CLAUDE_RELAY_URL", DEFAULT_URL), method="POST",
        data=json.dumps({"to": to, "message": text}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {tok}",
                 "User-Agent": "guji-jobs-notify/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60):
            return "ok"
    except urllib.error.HTTPError as e:
        return "gone" if e.code in (400, 404) else "retry"
    except Exception:       # noqa: BLE001 —— 网络问题不能影响执行方
        return "retry"


def notify_submitters(db, say=print) -> int:
    """执行方每收尾一条单后调用。返回发出的通知数。任何错都吞掉，只打日志。"""
    global _disabled
    if _disabled:
        return 0
    if not _token():
        # 没有中转站令牌的执行方不认领：认领会把单标成已通知，而它发不出去，别的有令牌的机器就再也不会发
        # （12-09 EXE2 通知测试：失败批次的失败通知没到，嫌疑就是这条；每台空闲执行方每 5 轮都会来抢认领）
        return 0
    sent = 0
    try:
        due = db(S.notify_due) or []          # 库层返回 None（空、测试替身）当没有到期的
    except Exception as e:  # noqa: BLE001
        if "notified_at" in str(e) or type(e).__name__ == "UndefinedColumn":
            _disabled = True
            say("通知：任务库还没有 notified_at 列（需跑一次 guji_jobs init），本进程暂不发通知，领单不受影响")
        else:
            say(f"通知：认领失败 {type(e).__name__}: {str(e)[:120]}")
        return 0
    for g in due:
        ids = [j["id"] for j in g["jobs"]]
        text = message(g["jobs"], g)
        if text is None:
            continue
        r = _send(g["by"], text)
        if r == "ok":
            sent += 1
            say(f"已通知 {g['by']}：{len(ids)} 条单跑完")
        elif r == "retry":
            say(f"通知 {g['by']} 失败，稍后再试")
            try:
                db(S.notify_undo, ids)
            except Exception:       # noqa: BLE001
                pass
        else:
            # 提交名不在花名册（MJ-rerun、uid-audit 这类脚本名，#32024–#32026／#32033／#32034 失败没人知道）：不许静默跳过，
            # 转给兜底收件人（缺省 GM2，GUJI_NOTIFY_FALLBACK 可改），正文写明原提交名。单已标过通知，不会重发
            fb = os.environ.get("GUJI_NOTIFY_FALLBACK", "GM2").strip()
            if fb and fb != g["by"]:
                fr = _send(fb, f"【任务库·提交名「{g['by']}」不在中转站花名册，转给你】\n" + text)
                if fr == "ok":
                    sent += 1
                    say(f"通知 {g['by']} 不在花名册，已转给 {fb}（单 {ids}）")
                    continue
                if fr == "retry":
                    say(f"通知 {g['by']} 不在花名册，转 {fb} 失败，稍后再试")
                    try:
                        db(S.notify_undo, ids)
                    except Exception:       # noqa: BLE001
                        pass
                    continue
            say(f"通知 {g['by']} 跳过（花名册里没有这个名字，兜底也没发出，单 {ids}）")
    return sent
