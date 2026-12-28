"""land_gate 每日对数（从 land_gate 拆出，免得把 land_web 拉进 land_gate 的 import 环）。"""
from __future__ import annotations

from .land_gate import SECTION


def daily(day: str, repo=None, ref: str = "origin/dev") -> dict:
    """每日报一项（GM2 12-28，协调者定口径）：只比**有改动的趟**（detail.changed_cells>0）：记录的（册 ID、册、改格数）逐条对书文仓当天改字的提交文件。
    - 流水线路径（land-web／收单／换包）的提交对不上记录＝**漏记**，只要有一条当天就判无效；
    - 其余路径（码位归一、补格、撤回、其它手工，含直接 git 提交）不经 land_gate 或不保证经过：单列格数，**不判无效**，由 ``decision text-audit`` 管；
    ``day``＝UTC 日期。只读。返回 {valid, missed, listed_only, runs_changed}。"""
    import collections
    import json
    import subprocess
    from pathlib import Path
    from . import land_web as LW      # 晚绑定
    from .text_change_audit import _FILE, changed_cells, classify
    db = LW._d1()
    rows = LW.q(db, "SELECT book_id, vol, detail FROM progress_metric WHERE section = ? AND at >= ? AND at < ?",
                [SECTION, f"{day}T00:00:00", f"{day}T23:59:59.999Z"])
    runs: collections.Counter = collections.Counter()
    for r in rows:
        d = json.loads(r["detail"]) if isinstance(r["detail"], str) else (r["detail"] or {})
        if (d.get("changed_cells") or 0) > 0:
            runs[(str(r["book_id"]), str(r["vol"]).lstrip("0") or "0", int(d["changed_cells"]))] += 1
    out = {"day": day, "runs_changed": sum(runs.values()), "missed": [], "listed_only": {}}
    if not repo:
        return out
    repo = Path(repo)
    log = subprocess.run(["git", "-C", str(repo), "log", ref, "--no-merges", f"--since={day}T00:00:00Z", f"--until={day}T23:59:59Z",
                          "--format=%H|%an|%s", "--", "*.char.json"], capture_output=True, text=True).stdout
    pipeline = {"land-web", "收单", "换包"}
    for line in log.strip().splitlines():
        h, an, subj = line.split("|", 2)
        kind = classify(an, subj)
        files = subprocess.run(["git", "-C", str(repo), "diff-tree", "--no-commit-id", "--name-only", "-r", h], capture_output=True, text=True).stdout.splitlines()
        for f in files:
            m = _FILE.search(f)
            if not m or not f.endswith(".char.json"):
                continue
            ws, vol = m.groups()
            n = len(changed_cells(repo, h, f))
            if n == 0:
                continue
            key = (ws, vol.lstrip("0") or "0", n)
            if kind in pipeline:
                if runs[key] > 0:
                    runs[key] -= 1
                else:
                    out["missed"].append({"commit": h[:10], "kind": kind, "ws": ws, "vol": vol, "changed": n})
            else:
                out["listed_only"][kind] = out["listed_only"].get(kind, 0) + n
    out["valid"] = not out["missed"]
    return out
