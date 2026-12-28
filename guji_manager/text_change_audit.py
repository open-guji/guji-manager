"""手改书文留痕检查（GM2 12-28，协调者令；land_gate 转强制前的过渡期）。

book-text 里**改了字**的提交（同一 u 前后两个字不同、不算新增删格），每个改了的格都要在中心库找得到一条裁定：同册同 u、字与新字按本书归一表判同。
找不到的列出来（提交、作者、路径类别、格），按「走哪条路」分类计数：land-web／收单／换包／码位归一／撤回／补格／其它手工。
只读：不写库、不写书文。接口是纯函数 ``scan``（可测），命令行见 ``guji decision text-audit``。"""
from __future__ import annotations

from .review.latest_human import effective_value
import collections
import datetime as dt
import json
import re
import subprocess
from pathlib import Path

_FILE = re.compile(r"/([0-9a-z]{10})/default/([^/]+)\.char\.json$")


def classify(author: str, subject: str) -> str:
    """提交走的是哪条路（看作者与标题的固定写法；认不出的归「其它手工」）。"""
    if author == "GM land-web" or "land-web" in subject or "网站票定字" in subject or "网站人裁" in subject:
        return "land-web"
    if "collect" in author or "收单" in subject:
        return "收单"
    if "归一" in subject or "別→别" in subject or "码位" in subject:
        return "码位归一"
    if "换包" in subject:
        return "换包"
    if "撤" in subject or "改回" in subject:
        return "撤回／改回"
    if "补格" in subject:
        return "补格"
    return "其它手工"


def _git(repo: Path, *a: str, check: bool = False) -> bytes:
    """check=True：git 失败就抛 RuntimeError 并带 stderr（log／diff-tree 一旦静默返回空，整个审计会变成「没有提交」；
    CI 上 test_scan_reports_hand_edit_without_ruling 偶发 KeyError '其它手工' 就是这类，看不到原因）。show 旧版本
    （根提交没有上一版）本来就会失败，不检查。"""
    r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(a[:3])} 失败（{r.returncode}）：{r.stderr.decode('utf-8', 'replace')[-300:]}")
    return r.stdout


def _cells(blob: bytes) -> dict[int, str]:
    d = json.loads(blob)
    return {x["u"]: x.get("c") for p in d.get("pages", []) for c in p.get("columns", []) for x in c.get("cells", []) if "u" in x}


def changed_cells(repo: Path, commit: str, path: str) -> list[tuple[int, str, str]]:
    """一个提交里这个文件改了字的格：[(u, 旧字, 新字)]（旧字是 □ 类占位、增删格不算）。"""
    try:
        new, old = _cells(_git(repo, "show", f"{commit}:{path}")), _cells(_git(repo, "show", f"{commit}^:{path}"))
    except (ValueError, KeyError):
        return []
    return [(u, old[u], c) for u, c in new.items() if u in old and old[u] != c and old[u] not in ("□", "〓", "▣", None, "")]


def scan(repo, since: str, rows_for, same_for, ref: str = "origin/dev") -> dict:
    """``rows_for(ws, vol)`` → 该册 confirm 决定行（要有 u、value）；``same_for(ws, vol)`` → 判同字函数。返回
    {"paths": {类别: {commits, changed, checked, no_ruling}}, "bad": [明细]}；``rows_for`` 返回 None＝这本书没法核（只计数）。"""
    repo = Path(repo)
    out = _git(repo, "log", ref, "--no-merges", f"--since={since}", "--format=%H|%an|%aI|%s", "--", "*.char.json", check=True).decode("utf-8", "replace")
    stat: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    bad: list[dict] = []
    cache: dict[tuple, dict] = {}
    for line in out.strip().splitlines():
        h, an, at, subj = line.split("|", 3)
        kind = classify(an, subj)
        stat[kind]["commits"] += 1
        ts = dt.datetime.fromisoformat(at).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for f in _git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", h, check=True).decode().splitlines():
            m = _FILE.search(f)
            if not m or not f.endswith(".char.json"):
                continue
            ws, vol = m.groups()
            for u, o, c in changed_cells(repo, h, f):
                stat[kind]["changed"] += 1
                if (ws, vol) not in cache:
                    rows = rows_for(ws, vol)
                    cache[(ws, vol)] = None if rows is None else {int(r["u"]): [x for x in rows if x.get("u") == r["u"]] for r in rows if r.get("u") not in (None, "")}
                by_u = cache[(ws, vol)]
                if by_u is None:
                    continue
                stat[kind]["checked"] += 1
                same = same_for(ws, vol)
                if not any(same(effective_value(r.get("value") or "", r.get("extra")), c) for r in by_u.get(u, [])):
                    stat[kind]["no_ruling"] += 1
                    bad.append({"kind": kind, "ws": ws, "vol": vol, "u": u, "old": o, "new": c, "commit": h[:10], "author": an, "at": ts, "subject": subj[:60]})
    return {"paths": {k: dict(v) for k, v in stat.items()}, "bad": bad}
