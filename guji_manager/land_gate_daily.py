"""land_gate 每日对数（从 land_gate 拆出，免得把 land_web 拉进 land_gate 的 import 环）。"""
from __future__ import annotations

from .land_gate import SECTION


def daily(day: str, repo=None, ref: str = "origin/dev") -> dict:
    """每日报一项：各入口（来源）当天记录到几趟，对比书文仓当天改 char.json 的提交数（按 text_change_audit.classify 归路径）。
    两数对得上才算这天有效（shadow 7 天从对得上的第一天起算）。``day``＝UTC 日期 YYYY-MM-DD。只读。
    趟数（记录）按 progress_metric(section=land_gate) 的 key 前缀 lg-<来源>- 数；提交数按路径类别数，二者来源名对照见 ``MAP``。"""
    from . import land_web as LW      # 晚绑定
    db = LW._d1()
    rows = LW.q(db, "SELECT key, value FROM progress_metric WHERE section = ? AND at >= ? AND at < ?",
                [SECTION, f"{day}T00:00:00", f"{day}T23:59:59.999Z"])
    runs: dict[str, int] = {}
    for r in rows:
        src = str(r["key"]).split("-")[1] if str(r["key"]).count("-") >= 2 else "?"
        runs[src] = runs.get(src, 0) + 1
    commits: dict[str, int] = {}
    if repo:
        import subprocess
        from .text_change_audit import classify
        out = subprocess.run(["git", "-C", str(repo), "log", ref, "--no-merges", f"--since={day}T00:00:00Z", f"--until={day}T23:59:59Z",
                              "--format=%an|%s", "--", "*.char.json"], capture_output=True, text=True).stdout
        for l in out.strip().splitlines():
            an, s = l.split("|", 1)
            k = classify(an, s)
            commits[k] = commits.get(k, 0) + 1
    return {"day": day, "runs_by_source": runs, "commits_by_path": commits}
