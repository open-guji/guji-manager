# -*- coding: utf-8 -*-
"""收单后的待审对账步骤（Book 派单 3，GM2 12-06）：``guji pending-settle`` 定时跑一遍并做 parity。

对 ``--ws-root`` 下该书的每个中心库工作区：
1. 演练：``pending-settle --pull --rows A.tsv``（只算不写）→ 计划 N 条；
2. N>0 且非 --dry-run：``--apply --sync --rows B.tsv``（窗口闸在命令里：殿本／全唐文窗口内拒绝，这里当「跳过，下轮补」不算失败）；
3. parity：B 的明细须等于 A（和手动先演练再 --apply 一致）；写后再 ``--pull`` 演练一遍，应剩 0。
   任一不符：报出来、退出码 1，不重试不补写。
用法：python scripts/settle_step.py --ws-root ~/ws [--only <书ID>] [--dry-run]
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def read_rows(p: Path) -> set[tuple]:
    if not p.exists():
        return set()
    lines = p.read_text(encoding="utf-8").splitlines()[1:]
    return {tuple(l.split("\t")) for l in lines if l.strip()}


def run_settle(ws: Path, rows: Path, *flags: str) -> subprocess.CompletedProcess:
    cmd = ["guji", "pending-settle", "-w", str(ws), "--rows", str(rows), *flags]
    return subprocess.run(cmd, text=True, capture_output=True)


def settle_one(ws: Path, dry_run: bool = False, runner=run_settle) -> tuple[str, str]:
    """返回 (状态, 说明)：ok／skip／fail。"""
    with tempfile.TemporaryDirectory() as td:
        a, b, c = (Path(td) / n for n in ("a.tsv", "b.tsv", "c.tsv"))
        r = runner(ws, a, "--pull")
        if r.returncode:
            return "fail", f"演练失败：{(r.stdout + r.stderr)[-300:]}"
        plan = read_rows(a)
        if not plan:
            return "ok", "没有要标的条目"
        print(f"[settle-step] {ws.name} 待标明细（{len(plan)} 条，含表头，卡号/册/u/理由/事件号见各列）：\n" + a.read_text(encoding="utf-8"), flush=True)   # GM4 12-27 总管令：标哪张必须看得见
        if dry_run:
            return "ok", f"演练：待标 {len(plan)} 条（--dry-run 不写）"
        r = runner(ws, b, "--apply", "--sync")
        if r.returncode:
            msg = (r.stdout + r.stderr)
            if "写库窗口" in msg:
                return "skip", "在写库窗口内，本轮跳过，下轮补"
            return "fail", f"--apply 失败：{msg[-300:]}"
        applied = read_rows(b)
        print(f"[settle-step] {ws.name} 实标明细（{len(applied)} 条）：\n" + b.read_text(encoding="utf-8"), flush=True)
        if applied != plan:
            return "fail", f"parity 不符：演练 {len(plan)} 条、实标 {len(applied)} 条（差集 {len(plan ^ applied)}）"
        r = runner(ws, c, "--pull")
        left = read_rows(c)
        if r.returncode or left:
            return "fail", f"parity 不符：写后重算仍剩 {len(left)} 条待标"
        return "ok", f"标 resolved {len(applied)} 条，写后重算为 0"


def ensure_token(env=os.environ) -> None:
    """collect-all 的「待审对账」步只给了 ``GUJI_DATA_TOKEN_PROD``，``guji pending-settle --pull`` 认 ``GUJI_DATA_TOKEN``；
    没有就用 PROD 补上（同 collect_all.py）。12-07 GM4：此前每轮演练都报「缺环境变量 GUJI_DATA_TOKEN」，对账一直没做，
    殿本等 300 多格已落定没标（网站现算藏了，pending-stats／parity 对不上）。"""
    if not env.get("GUJI_DATA_TOKEN") and env.get("GUJI_DATA_TOKEN_PROD"):
        env["GUJI_DATA_TOKEN"] = env["GUJI_DATA_TOKEN_PROD"]


def report(results: list[tuple[str, str, str]]) -> None:
    """失败要看得见：GitHub 注解（::error::，整轮页面顶部）＋步骤摘要表；跳过也列出（窗口内跳过连着多轮要有人看）。"""
    for ws, st, msg in results:
        if st == "skip":
            print(f"::warning title=待审对账本轮被跳过 {ws}::{msg[:300]}", flush=True)
        if st == "fail":
            print(f"::error title=待审对账失败 {ws}::{msg[:300]}", flush=True)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p and results:
        with open(p, "a", encoding="utf-8") as f:
            f.write("### 待审对账\n\n|工作区|结果|说明|\n|---|---|---|\n")
            for ws, st, msg in results:
                f.write(f"|{ws}|{'❌ ' if st == 'fail' else ''}{st}|{msg[:200].replace('|', '/')}|\n")


def wait_out_window(ws: str, max_wait: float = 25 * 60, now=None, sleep=time.sleep) -> float:
    """收单总在整点前后结束，正撞全唐文 :45–:05 窗口（12-07 对账每轮被跳过）：先等窗口过去再对账，最多等 ``max_wait`` 秒。返回等了几秒。"""
    from guji_manager.write_window import WS_BOOK, in_window
    book = WS_BOOK.get(ws)
    if not book:
        return 0.0
    now = now or (lambda: dt.datetime.now(dt.timezone.utc))
    t0 = time.time()
    while in_window(now().minute, book) and time.time() - t0 < max_wait:
        sleep(20)
    return time.time() - t0


def book_ids(ws: str, d: Path) -> set[str]:
    """工作区能被 ``--only`` 认出的名字：中心库工作区 id，和目录名 ``<书ID>-<书名>`` 的书 ID。
    collect-all 按书 ID 传 ``--only``，殿本（siku-zongmu）、北行（beixing-guben）工作区 id 不是书 ID，
    原来只比 ws，这两本的对账一直被跳过（12-07 GM4：殿本 287 条已落定没标）。"""
    return {x for x in (ws, Path(d).name.split("-", 1)[0]) if x}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ws-root", required=True)
    ap.add_argument("--only", default="", help="只做这个中心库工作区 id（书 ID）")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--refresh-only", action="store_true",
                    help="只刷看板待审数（progress-sync --fix --pending-only）并写心跳，跳过对账，一张卡都不关（含每日全书兜底）")
    a = ap.parse_args(argv)
    ensure_token()
    if not os.environ.get("GUJI_DATA_TOKEN"):
        report([("-", "fail", "没有 GUJI_DATA_TOKEN／GUJI_DATA_TOKEN_PROD（只查有没有，不打印值）")])
        return 1
    from guji_manager._cv import central_marker
    from guji_manager.uid.checku_report import find_workspaces
    results = []
    for _, d in sorted(find_workspaces([a.ws_root]).items()):
        ws = str((central_marker(d) or {}).get("ws") or "")
        if a.only and a.only not in book_ids(ws, d):
            continue
        if a.refresh_only:
            results.append((ws or str(d), "ok", "只刷看板（--refresh-only），没做对账"))
            continue
        if not a.dry_run:
            waited = wait_out_window(ws)
            if waited >= 1:
                print(f"[settle-step] {ws}: 在写库窗口内，等了 {waited:.0f} 秒", flush=True)
        st, msg = settle_one(d, a.dry_run)
        print(f"[settle-step] {ws or d}: {st} {msg}", flush=True)
        results.append((ws or str(d), st, msg))
    if a.only and not results:
        print(f"::warning title=待审对账没找到工作区::--only {a.only} 在 {a.ws_root} 下没匹配到任何中心库工作区（本轮没对账）", flush=True)
    report(results)
    after_settle(results, a.dry_run, refresh_only=a.refresh_only)
    return 1 if any(r[1] == "fail" for r in results) else 0


FULL_EVERY_H = 20      # 每本书至少每这么多小时整册刷一遍看板待审数（书线新开卡／重开卡／落字关卡不经对账标条目，待审数也会变）


def _last_full_hours(ws: str) -> float | None:
    """这本书上次整册刷待审数离现在几小时（心跳 task=progress-sync-full:<ws>）；没有或读不了返回 None（当作该刷）。"""
    try:
        from guji_manager.jobs.d1 import connect
        conn = connect()
        try:
            row = conn.execute("SELECT max(ran_at) FROM job_heartbeat WHERE task = %s", (f"progress-sync-full:{ws}",)).fetchone()
        finally:
            conn.close()
        t = row[0] if row else None
        if not t:
            return None
        return (dt.datetime.now(dt.timezone.utc) - dt.datetime.strptime(str(t)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc)).total_seconds() / 3600
    except (Exception, SystemExit):
        return None


def after_settle(results, dry_run: bool, *, run=subprocess.run, beat=None, last_full=_last_full_hours, refresh_only: bool = False) -> None:
    """对账后：①标了条目的书跑 ``guji-manager progress-sync --fix --pending-only --book <ws>`` 刷看板待审数（原先跟在执行方 runner 的
    对账后面，0.8.194 撤了那段，由这里接）；②没标条目但这本书 ``FULL_EVERY_H`` 小时内没整册刷过的，也刷一遍（书线新开卡、重开卡、
    落字关卡时待审数会变，对账不标条目就不会触发；``--fix`` 只补落后的册，没变化的册不写）；③每轮写 job_heartbeat：task=pending-settle
    （工作区数、标条目数、失败、跳过）、task=progress-sync、task=progress-sync-full:<ws>，不登录机器也看得见。干跑不刷看板、
    不写 progress-sync 心跳，对账心跳照写（标注干跑）。GM2 12-27"""
    if beat is None:
        from guji_manager.heartbeat import heartbeat as beat
    marked = [(ws, msg) for ws, st, msg in results if st == "ok" and msg.startswith("标 resolved")]
    n = sum(int(msg.split()[2]) for _, msg in marked)
    fails = sum(1 for _, st, _ in results if st == "fail")
    skips = sum(1 for _, st, _ in results if st == "skip")
    if not refresh_only:
        beat("pending-settle", f"{len(results)} 个工作区，标 resolved {n} 条，失败 {fails}，跳过 {skips}", dry_run=dry_run)
    if dry_run:
        return
    marked_ws = {ws for ws, _ in marked}
    todo = []
    for ws, st, _ in results:
        if st == "fail" or not ws or ws == "-":
            continue
        if ws in marked_ws:
            todo.append((ws, False))
            continue
        age = last_full(ws)
        if age is None or age >= FULL_EVERY_H:
            todo.append((ws, True))
    bad = []
    for ws, full in todo:
        r = run(["guji-manager", "progress-sync", "--fix", "--pending-only", "--book", ws], text=True, capture_output=True)
        if r.returncode:
            bad.append(ws)
            print(f"::warning title=看板待审数刷新失败 {ws}::{(r.stdout + r.stderr)[-200:]}", flush=True)
        else:
            beat(f"progress-sync-full:{ws}", "整册刷待审数（" + ("每日兜底" if full else "对账后") + "）")
    if todo:
        beat("progress-sync", f"待审数刷新 {len(todo) - len(bad)}/{len(todo)} 个工作区（其中每日兜底 {sum(1 for _, f in todo if f)}）"
             + (f"；失败 {','.join(bad)}" if bad else ""))


if __name__ == "__main__":
    raise SystemExit(main())
