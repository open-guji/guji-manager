"""scada 自己停更的外部看门狗（GM3 12-27，审查报告第 2.0 节）。

背景：scada 云端快照工作流 12-25 13:00Z 起连续失败 45 次（GitHub 账单），看板停更 43 小时，**没有任何告警**——因为看板不会报告
自己停了。看门狗必须在 scada 之外：本脚本只读 GitHub Actions 的运行记录（``cloud-snapshot.yml``），算「距上次成功多久」「已连续失败几次」，
超线就退出码 1（Ops 的 systemd 失败会发告警给 GM3），并写 TVQ 行供 scada 恢复后补看。

用法（每小时一次，Ops 服务器 cron／systemd timer；令牌用 ``GH_TOKEN``，只要读 Actions 的权限）::

    python3 scada_watch.py --out /path/to/ai-team/domain/GM/GM3/metrics/scada-watch.jsonl [--max-age-h 3] [--feed-dir ai-team/domain/GM/GM3/metrics]

线：快照每小时跑，所以 3 小时没成功＝漏了至少两次。``--feed-dir`` 还查各线 jsonl 的新鲜度（最新文件日期；超 36 小时没新文件报）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = "open-guji-core/guji-scada"
WORKFLOW = "cloud-snapshot.yml"
SRC = "scada_watch@v1"


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def evaluate(runs: list[dict], now: datetime, max_age_h: float = 3.0) -> dict:
    """runs＝Actions ``workflow_runs``（新→旧）。只看已完成的；返回 age_h（距上次成功）、streak（最近连续失败数）、stale。
    从没成功过（列表里没有成功）：age_h=None，stale=True。"""
    done = [r for r in runs if r.get("status") == "completed"]
    streak = 0
    for r in done:
        if r.get("conclusion") == "success":
            break
        streak += 1
    ok = next((r for r in done if r.get("conclusion") == "success"), None)
    age = round((now - _t(ok["updated_at"] if ok.get("updated_at") else ok["created_at"])).total_seconds() / 3600, 1) if ok else None
    return {"age_h": age, "streak": streak, "stale": age is None or age > max_age_h,
            "last_success": (ok or {}).get("created_at"), "last_run": (done[0] if done else {}).get("created_at")}


def feed_age(dirpath: Path, now: datetime) -> float | None:
    """目录里最新的 YYYY-MM-DD*.jsonl 的日期（按洛杉矶日期末尾算，保守取当天 23:59Z+8h）距现在多少小时；没有文件＝None。"""
    ds = sorted(m.group(1) for f in dirpath.glob("*.jsonl") if (m := re.match(r"(\d{4}-\d{2}-\d{2})", f.name)) and ".dryrun" not in f.name)
    if not ds:
        return None
    end = datetime.fromisoformat(ds[-1] + "T00:00:00+00:00").replace(hour=23, minute=59) + __import__("datetime").timedelta(hours=8)
    return round(max(0.0, (now - end).total_seconds() / 3600), 1)


def fetch_runs(token: str, per_page: int = 30) -> list[dict]:
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/actions/workflows/{WORKFLOW}/runs?per_page={per_page}",
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "gm3-scada-watch"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r).get("workflow_runs", [])


def manifest_age(now: datetime, key: str, base: str = "https://scada.open-guji.com", fetch=None) -> float | None:
    """快照自己的时间戳：``/snapshots/latest/manifest.json`` 的 generated_at 距现在多少小时（Actions 显示成功、但没把新快照写进 R2 的情形，
    只看运行记录发现不了）。要 ``SCADA_ACCESS_KEY`` 或 ``SCADA_TOKEN``（Bearer）；读不到＝None（不当成「新鲜」）。"""
    def _get():
        req = urllib.request.Request(base + "/snapshots/latest/manifest.json", headers={"Authorization": f"Bearer {key}", "User-Agent": "gm3-scada-watch"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    try:
        g = (fetch or _get)().get("generated_at")
        return round((now - _t(g)).total_seconds() / 3600, 1) if g else None
    except Exception:  # noqa: BLE001
        return None


def rows(ev: dict, ts: str, feeds: dict[str, float | None], mani: float | None = None) -> list[dict]:
    def row(tag, v, unit, detail=None, q="GOOD"):
        return {"ts": ts, "tag": tag, "value": v, "n": 1, "window": "latest", "unit": unit,
                "quality": q if v is not None else "MISSING", "src": SRC, "detail": detail or {}}
    out = [row("SYS.SCADA.ALL.GM3W.SNAPSHOT_AGE_H", ev["age_h"], "hours", {"last_success": ev["last_success"], "stale": ev["stale"]}),
           row("SYS.SCADA.ALL.GM3W.SNAPSHOT_FAIL_STREAK", ev["streak"], "count", {"last_run": ev["last_run"]})]
    out.append(row("SYS.SCADA.ALL.GM3W.MANIFEST_AGE_H", mani, "hours", {"nodata": "没给 SCADA_ACCESS_KEY 或读不到"} if mani is None else {}))
    out.append(row("SYS.SCADA.ALL.GM3W.WATCH_HEARTBEAT", 1, "count", {"note": "看门狗每次跑都写；读它的一方超过 3 小时没见新的＝看门狗自己停了"}))
    out += [row(f"SYS.SCADA.ALL.GM3W.FEED_AGE_H_{k}", v, "hours") for k, v in sorted(feeds.items())]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="scada 停更看门狗（只读）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-age-h", type=float, default=3.0)
    ap.add_argument("--feed-dir", action="append", default=[], help="LINE=目录，可多次；查各线 jsonl 是否断了（36 小时）")
    ap.add_argument("--runs-json", help="测试用：本机 Actions 运行记录 json（不连 GitHub）")
    ap.add_argument("--now")
    a = ap.parse_args(argv)
    now = _t(a.now) if a.now else datetime.now(timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    if a.runs_json:
        runs = json.loads(Path(a.runs_json).read_text(encoding="utf-8")).get("workflow_runs", [])
    else:
        tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not tok:
            print("✗ 没有 GH_TOKEN", file=sys.stderr)
            return 2
        runs = fetch_runs(tok)
    ev = evaluate(runs, now, a.max_age_h)
    key = os.environ.get("SCADA_ACCESS_KEY") or os.environ.get("SCADA_TOKEN")     # Worker 认 Bearer＝它的 SCADA_ACCESS_KEY；夜间取 gates.json 用的 SCADA_TOKEN 走同一个 /snapshots/ 口
    mani = manifest_age(now, key) if key else None
    if mani is not None and mani > a.max_age_h:
        ev["stale"] = True      # Actions 说成功但快照时间戳旧
    feeds = {}
    for sp in a.feed_dir:
        k, _, d = sp.partition("=")
        feeds[k] = feed_age(Path(d), now)
    Path(a.out).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows(ev, ts, feeds, mani)), encoding="utf-8")
    stale_feeds = {k: v for k, v in feeds.items() if v is None or v > 36}
    msg = f"scada 快照距上次成功 {ev['age_h']} 小时，连续失败 {ev['streak']} 次，快照时间戳 {mani} 小时前" + (f"；断更的线 {stale_feeds}" if stale_feeds else "")
    print(("✗ " if ev["stale"] or stale_feeds else "✓ ") + msg, file=sys.stderr)
    return 1 if ev["stale"] or stale_feeds else 0


if __name__ == "__main__":
    raise SystemExit(main())
