"""放行／不落表的删行闸（GM4 的 scripts/ai_hold_guard.py 并入 manager，GM2 12-25；协调者定：本地落字、换包、自审也走同一道，不只定时任务有）。

「挡」类表（删了行就等于放行）：AI不落格、不落人裁格、暂不落AI批次、撤放行格、不进字形库批名、停落名单-页、停落名单-u、暂缓册、夹注格AI暂停。
看 dev 上该文件最近 5 次提交，每次相对上一版删了哪些行：
- 掉一成以上（含一半以上，原来 >10 行）：被删的行补回照旧挡，只影响涉及的书和册（协调者 12-25 01:29Z：不再因掉一半整轮停）；
- 整轮不落只留给：取不到基线、表读成空；
- 掉一成以上、不到一半 → 被删的行仍当作还在（restore；本机检出副本里补回、照旧挡着，**不停整轮**）并报是哪次提交删的；不设期限，没登记就一直挡；
- 提交号（≥7 位）登在 dev 的 删行已核.txt（每行首个词）＝人核过，这次提交的删行不再算；
- 取不到上一版基线（gh 失败、提交历史读不到、两版文件取不到）＝**停落**，不是放过（与 GM4 脚本不同处）。
纯逻辑在 ``analyze``，取数在 ``fetch_history``（gh api，测试里替换）。本机检出副本不读 git 历史（检出常是浅克隆）。
开关：``GUJI_AI_HOLD_GUARD=on`` 才开；0.8.154 缺省关（等 c39a0fe9、50b1562d 的删行有人登记），0.8.155 起缺省开。"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

REPO = "open-guji/guji-manager"
DIR_REL = "tools/dianjiao/ai_hold"
VERIFIED = "删行已核.txt"
BLOCKS = frozenset({"AI不落格.tsv", "不落人裁格.tsv", "暂不落AI批次.tsv", "撤放行格.tsv", "不进字形库批名.txt",
                    "停落名单-页.tsv", "停落名单-u.tsv", "暂缓册.tsv", "夹注格AI暂停.txt"})
_LOCAL = Path(__file__).resolve().parent.parent / DIR_REL
TTL = 300
_cache: dict = {}


def enabled() -> bool:
    # 0.8.154 起缺省关（用户还没答 c39a0fe9 撤的 170 行、50b1562d 撤的 5 行要不要登记；协调者 12-25 定，进 0.8.155 再缺省开）：GUJI_AI_HOLD_GUARD=on 才开
    return os.environ.get("GUJI_AI_HOLD_GUARD", "").strip().lower() in ("on", "1", "yes", "true")


def _lines(t: str) -> list[str]:
    return t.splitlines()


def verified_set(text: str | None) -> set[str]:
    return {x.split()[0] for x in (text or "").splitlines() if x.strip() and not x.startswith("#")}


def analyze(name: str, cur_text: str, history: list[tuple[str, str]] | None, verified: set[str] | frozenset = frozenset()) -> dict:
    """``history``：该文件在 dev 上最近提交的 [(sha, 文本)]，新→旧（至少两个才有「上一版」）；None＝取不到。
    → {"stop": 原因或 None, "restore": [被删的行], "msgs": [...]}。"""
    out = {"stop": None, "restore": [], "msgs": []}
    if history is None:
        out["stop"] = f"{name}：取不到 dev 上的提交历史（无基线），这一轮不落"
        return out
    cur = set(_lines(cur_text))
    for i in range(min(5, len(history) - 1)):
        sha, new = history[i]
        old = history[i + 1][1]
        if any(sha.startswith(v) for v in verified if len(v) >= 7):
            continue
        n, o = len(_lines(new)), len(_lines(old))
        if o > 10 and n * 10 < o * 9:        # 掉一成以上（含掉一半以上）：这些表都是按行（书、册、格）的，知道删了哪几行——只把被删的行补回照旧挡，只影响涉及的书和册，不停整轮
            newset = set(_lines(new))
            gone = [l for l in _lines(old) if l not in newset and l not in cur and l.strip() and not l.startswith("#")]
            out["msgs"].append(f"{name} 提交 {sha[:8]} 删了 {len(gone)} 行（{o}→{n}）")
            if name in BLOCKS:
                out["restore"] += gone
    if not cur_text.strip() and history and len(_lines(history[-1][1])) > 10:
        out["stop"] = f"{name} 现在是空表（历史上有 {len(_lines(history[-1][1]))} 行），疑被清空／截断，这一轮不落"
    return out


def _gh(*a) -> str | None:
    try:
        r = subprocess.run(["gh", "api", *a], capture_output=True, timeout=60)
    except Exception:  # noqa: BLE001
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def fetch_history(name: str, n: int = 6) -> list[tuple[str, str]] | None:
    """dev 上该表最近 n 次提交的 [(sha, 文本)]，新→旧；任何一步取不到＝None。只有一次提交（新建的表）＝只有一项。"""
    path = f"{DIR_REL}/{name}"
    cm = _gh(f"repos/{REPO}/commits?sha=dev&path={quote(path)}&per_page={n}")
    try:
        shas = [c["sha"] for c in json.loads(cm or "")]
    except (ValueError, TypeError, KeyError):
        return None
    if not shas:
        return None
    hist = []
    for sha in shas[:n]:
        t = _gh(f"repos/{REPO}/contents/{quote(path)}?ref={sha}", "-H", "Accept: application/vnd.github.raw")
        if t is None:
            return None
        hist.append((sha, t))
    return hist


def check(name: str, cur_text: str, history=None, verified_text: str | None = None) -> dict:
    """单张表的闸；``history``／``verified_text`` 不给就去 dev 取。非「挡」类表也看（只报不补）。"""
    if history is None:
        history = fetch_history(name)
    if verified_text is None:
        verified_text = _gh(f"repos/{REPO}/contents/{DIR_REL}/{VERIFIED}?ref=dev", "-H", "Accept: application/vnd.github.raw") or ""
    return analyze(name, cur_text, history, verified_set(verified_text))


def problem(root: Path | None = None) -> str | None:
    """本机检出里的「挡」类表过一遍删行闸；有问题返回原因（调用方：AI 级落字／换包／自审一律不落），没问题 None。5 分钟内复用。
    表的当前文本读本机检出副本；掉一成以上的被删行补回副本（不停整轮），只有掉一半以上或取不到基线才返回原因。"""
    if not enabled():
        return None
    now = time.time()
    if _cache.get("t") and now - _cache["t"] < TTL:
        return _cache["v"]
    if root:
        base = Path(root)
    else:
        from . import ai_hold_dir as _D
        base = _D.table_dir()      # auto：dev 最新名单（取不到用本机检出）；都没有＝名单读不到，不落
        if base is None:
            v = "取不到 tools/dianjiao/ai_hold 名单（安装包／旧 seed 里没有，联网也取不到 dev 的）：这一轮不落"
            _cache["t"], _cache["v"] = now, v
            return v
    verified = _gh(f"repos/{REPO}/contents/{DIR_REL}/{VERIFIED}?ref=dev", "-H", "Accept: application/vnd.github.raw") or ""
    v = None
    for name in sorted(BLOCKS):
        f = base / name
        if not f.exists():
            continue
        r = check(name, f.read_text(encoding="utf-8"), verified_text=verified)
        if r["stop"]:
            v = r["stop"]
            break
        if r["restore"]:                   # 只补回被删的行照旧挡，不停整轮（协调者 12-25）：补到本机检出副本里，未核的删行只影响那几格；不设期限，登了提交号才放
            have = set(_lines(f.read_text(encoding="utf-8")))
            add = [x for x in r["restore"] if x not in have]
            if add:
                with open(f, "a", encoding="utf-8") as fh:
                    fh.write("\n" + "\n".join(add) + "\n")
                import sys
                print(f"⚠ 删行闸：{'；'.join(r['msgs'])}；被删的 {len(add)} 行补回本机检出的 {name}，照旧挡着，核过把提交号登进 {VERIFIED} 才放", file=sys.stderr)
    _cache["t"], _cache["v"] = now, v
    return v
