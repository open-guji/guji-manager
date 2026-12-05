# -*- coding: utf-8 -*-
"""网站待审票快道定时轮（GM4 12-05，用户问「分钟内落定有没有定时自动跑」）。

一个 Actions job 里循环：每轮逐书跑 ``guji land-web <书> --apply``，轮间歇 ``--sleep`` 秒，跑到 ``--minutes`` 就退出
（由 workflow 末步再派一趟自己，接力不断）。每书每轮约 10–60 秒（只碰有新票的册），新票一般几分钟内落定。

闸（同 ``vol_gate.py``）：
- 殿本：现读 ai-team ``domain/殿本/写库锁.md``，锁着就这轮跳过；ZM 每小时 :16–:21、:46–:51 写库，这两段跳过。
- 全唐文：QTW 每小时 :45–:05 写库，这段跳过。
- ``LAND_WEB_SKIP_VOLS``：册级暂停（``书ID:册,册;书ID:册``，如全唐文 060）。
- 1.x 册不落（改已发布文本要用户点头，仍手动 ``--allow-1x``）。
单书失败（rev 撞车、网络）只记日志，下轮再来；不发站（同收单口径，每日 dev→main 后网站发布兜底）。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vol_gate  # noqa: E402

BOOKS = ["988g3f0wsu", "98y6h42f41", "99k3i35yww", "995ejelvk0", "96mid1ogzk"]   # 史記、朱楓林集、脉经、全唐文、殿本


def skip_vols(spec: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for part in (spec or "").split(";"):
        if ":" in part:
            b, vs = part.split(":", 1)
            out[b.strip()] = [v.strip() for v in vs.split(",") if v.strip()]
    return out


def gate(book: str, now: dt.datetime | None = None) -> str:
    """非空＝这轮跳过这本书（写原因）。"""
    now = now or dt.datetime.now(dt.timezone.utc)
    if book in (vol_gate.DIAN, vol_gate.QTW) and vol_gate.in_window(now.minute, book):
        return f"写库窗口 :{now.minute:02d}"
    if book == vol_gate.DIAN:
        text, err = vol_gate.fetch_lock()
        if text is None:
            return f"读不到写库锁（{err}）"
        why = vol_gate.locked(text, now)
        if why:
            return why
    return ""


def one(book: str, skips: list[str], timeout: int) -> dict:
    cmd = ["guji", "land-web", book, "--apply"] + (["--skip-vols", *skips] if skips else [])
    t0 = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"book": book, "rc": "timeout", "s": round(time.time() - t0)}
    out = p.stdout
    res: dict = {"book": book, "rc": p.returncode, "s": round(time.time() - t0)}
    i = out.find("{")
    try:
        d = json.JSONDecoder().raw_decode(out[i:])[0] if i >= 0 else {}
        res.update(fast=d.get("fast"), events=d.get("events", d.get("events_new")),
                   text={k: v.get("status") for k, v in (d.get("book_text") or {}).items()})
    except ValueError:
        pass
    if p.returncode:
        res["err"] = (p.stderr or out)[-600:]
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=330, help="跑多久就退出（Actions job 上限 360）")
    ap.add_argument("--sleep", type=int, default=120, help="轮间歇秒数")
    ap.add_argument("--books", default=",".join(BOOKS))
    ap.add_argument("--timeout", type=int, default=1800, help="单书一次最多几秒")
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args(argv)
    books = [b.strip() for b in a.books.split(",") if b.strip()]
    skips = skip_vols(os.environ.get("LAND_WEB_SKIP_VOLS", ""))
    end = time.time() + a.minutes * 60
    rnd = 0
    while True:
        rnd += 1
        for b in books:
            if time.time() > end:
                break
            why = gate(b)
            if why:
                print(f"[land-web 第{rnd}轮] {b} 跳过：{why}", flush=True)
                continue
            r = one(b, skips.get(b, []), a.timeout)
            print(f"[land-web 第{rnd}轮 {dt.datetime.now(dt.timezone.utc):%H:%MZ}] " + json.dumps(r, ensure_ascii=False), flush=True)
        if a.once or time.time() + a.sleep > end:
            return 0
        time.sleep(a.sleep)


if __name__ == "__main__":
    sys.exit(main())
