"""放行／不落表的删行闸（GM4 的 scripts/ai_hold_guard.py 并入 manager，GM2 12-25；协调者定：本地落字、换包、自审也走同一道，不只定时任务有）。

「挡」类表（删了行就等于放行）：AI不落格、不落人裁格、暂不落AI批次、撤放行格、不进字形库批名、停落名单-页、停落名单-u、账校准登记表（性质驱动并表，切换期与旧名单并存）、暂缓册、夹注格AI暂停。
看 dev 上该文件最近 5 次提交，每次相对上一版删了哪些行：
- 掉一成以上（含一半以上，原来 >10 行）：被删的行补回照旧挡，只影响涉及的书和册（协调者 12-25 01:29Z：不再因掉一半整轮停）；
- 整轮不落只留给：取不到基线、表读成空；
- 分几次小删（每次不到一成）：另按「最近一次已核登记的版本」累计比，累计掉一成以上同样补回照旧挡（GM4 12-26 建议）；窗口（30 次提交）里没有登记点的表不做累计、只告警，登记＝整表核过；
- 掉一成以上、不到一半 → 被删的行仍当作还在（restore；本机检出副本里补回、照旧挡着，**不停整轮**）并报是哪次提交删的；不设期限，没登记就一直挡；
- 提交号（≥7 位）登在 dev 的 删行已核.txt（每行首个词）＝人核过，这次提交的删行不再算；
- 取不到上一版基线（gh 失败、提交历史读不到、两版文件取不到）＝**停落**，不是放过（与 GM4 脚本不同处）。
纯逻辑在 ``analyze``，取数在 ``fetch_history``（gh api，测试里替换）。本机检出副本不读 git 历史（检出常是浅克隆）。
开关：``GUJI_AI_HOLD_GUARD=off`` 关（仅测试／明确关）；缺省开。"""
from __future__ import annotations
from . import waive as _waive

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
                    "停落名单-页.tsv", "停落名单-u.tsv", "账校准登记表.tsv", "夹注格AI暂停.txt"})
_LOCAL = Path(__file__).resolve().parent.parent / DIR_REL
TTL = 300
_cache: dict = {}


def enabled() -> bool:
    return _waive.refuse_off("GUJI_AI_HOLD_GUARD")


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
    seen: set[str] = set()                   # 逐次检查已经报过的被删行（累计检查不重复报）
    cp = next((i for i, (sha, _t) in enumerate(history) if any(sha.startswith(v) for v in verified if len(v) >= 7)), None)
    for i in range(min(5, len(history) - 1)):
        sha, new = history[i]
        old = history[i + 1][1]
        if any(sha.startswith(v) for v in verified if len(v) >= 7):
            continue
        n, o = len(_lines(new)), len(_lines(old))
        # 零容忍（协调者 12-28 令）：有登记点（整表核过的提交）时，登记点之后的提交删了行，不论多少、没登记就补回；
        # 没登记点的表仍按旧阈值（掉一成才补），免得历史上没核过的改写一上线就把一批正常落字的格停掉——先扫历史、各书登记点登好再整表零容忍
        strict = cp is not None and i < cp
        if (o > 10 and n * 10 < o * 9) or (strict and n < o) or strict:        # 掉一成以上（含掉一半以上）：这些表都是按行（书、册、格）的，知道删了哪几行——只把被删的行补回照旧挡，只影响涉及的书和册，不停整轮
            newset = set(_lines(new))
            gone = [l for l in _lines(old) if l not in newset and l not in cur and l.strip() and not l.startswith("#")]
            seen.update(gone)
            if not gone:         # 删了又补回（现在的名单里都在）：比的是「现在」与「上一版」之差，不算删，不用登记
                continue
            out["msgs"].append(f"{name} 提交 {sha[:8]} 删了 {len(gone)} 行（{o}→{n}）")
            if name in BLOCKS:
                out["restore"] += gone
    # 累计（GM4 12-26 建议）：分几次小删、每次不到一成，逐次检查挡不住。基线＝最近一次已核登记的提交之后的名单（登记过的删行已在基线里，不再算）。
    # 窗口里**没有**登记过的提交就不做累计（GM4 06:03Z：拿没核过的老版当基线，会把后来合法改写法的行当成删行每轮补回），只做逐次检查，
    # 并在结果里记 no_checkpoint，由 problem() 汇总告警（不静默跳过）；登记点＝「这时整张表核过」，登记前核整张表，说明写「整表核过」。
    base_i = None
    for i, (sha, _txt) in enumerate(history):
        if any(sha.startswith(v) for v in verified if len(v) >= 7):
            base_i = i
            break
    if base_i is None:
        out["no_checkpoint"] = True
    elif base_i > 0:
        base_lines = _lines(history[base_i][1])
        o = len(base_lines)
        if o > 10:
            gone_all = [l for l in base_lines if l not in cur and l.strip() and not l.startswith("#")]
            extra = [l for l in gone_all if l not in seen]
            if extra and (len(gone_all) * 10 > o or base_i > 0):          # 登记点之后删的行，不论多少、没登记就补回（零容忍，协调者 12-28）
                out["msgs"].append(f"{name} 相对最近核过的一版（{history[base_i][0][:8]}）累计少了 {len(gone_all)} 行（{o} 行里），分几次小删也算")
                if name in BLOCKS:
                    out["restore"] += extra
    if not cur_text.strip() and history and len(_lines(history[-1][1])) > 10:
        out["stop"] = f"{name} 现在是空表（历史上有 {len(_lines(history[-1][1]))} 行），疑被清空／截断，这一轮不落"
    return out


def _gh(*a) -> str | None:
    try:
        r = subprocess.run(["gh", "api", *a], capture_output=True, timeout=60)
    except Exception:  # noqa: BLE001
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def fetch_history(name: str, n: int = 6, verified: set | frozenset | None = None, deep: int = 30) -> list[tuple[str, str]] | None:
    """dev 上该表最近 n 次提交的 [(sha, 文本)]，新→旧；任何一步取不到＝None。只有一次提交（新建的表）＝只有一项。
    ``verified`` 给了：最近 ``deep`` 次提交里，第 n 次之后最近的一个已登记提交也取回、接在末尾（累计检查的基线），避免登记点比窗口老就找不到。"""
    path = f"{DIR_REL}/{name}"
    cm = _gh(f"repos/{REPO}/commits?sha=dev&path={quote(path)}&per_page={max(n, deep if verified else n)}")
    try:
        shas = [c["sha"] for c in json.loads(cm or "")]
    except (ValueError, TypeError, KeyError):
        return None
    if not shas:
        return None
    pick = list(shas[:n])
    if verified and not any(s.startswith(v) for s in pick for v in verified if len(v) >= 7):
        for s in shas[n:]:
            if any(s.startswith(v) for v in verified if len(v) >= 7):
                pick.append(s)
                break
    hist = []
    for sha in pick:
        t = _gh(f"repos/{REPO}/contents/{quote(path)}?ref={sha}", "-H", "Accept: application/vnd.github.raw")
        if t is None:
            return None
        hist.append((sha, t))
    return hist


def check(name: str, cur_text: str, history=None, verified_text: str | None = None) -> dict:
    """单张表的闸；``history``／``verified_text`` 不给就去 dev 取。非「挡」类表也看（只报不补）。"""
    if verified_text is None:
        verified_text = _gh(f"repos/{REPO}/contents/{DIR_REL}/{VERIFIED}?ref=dev", "-H", "Accept: application/vnd.github.raw") or ""
    vs = verified_set(verified_text)
    if history is None:
        history = fetch_history(name, verified=vs)
    return analyze(name, cur_text, history, vs)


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
    no_cp: list[str] = []
    for name in sorted(BLOCKS):
        f = base / name
        if not f.exists():
            continue
        r = check(name, f.read_text(encoding="utf-8"), verified_text=verified)
        if r["stop"]:
            v = r["stop"]
            break
        if r.get("no_checkpoint"):
            no_cp.append(name)
        if r["restore"]:                   # 只补回被删的行照旧挡，不停整轮（协调者 12-25）：补到本机检出副本里，未核的删行只影响那几格；不设期限，登了提交号才放
            have = set(_lines(f.read_text(encoding="utf-8")))
            add = [x for x in r["restore"] if x not in have]
            if add:
                with open(f, "a", encoding="utf-8") as fh:
                    fh.write("\n" + "\n".join(add) + "\n")
                import sys
                print(f"⚠ 删行闸：{'；'.join(r['msgs'])}；被删的 {len(add)} 行补回本机检出的 {name}，照旧挡着，核过把提交号登进 {VERIFIED} 才放", file=sys.stderr)
    if no_cp:
        import sys
        print(f"⚠ 删行闸：{'、'.join(no_cp)} 在 dev 最近 30 次提交里没有登记点，累计检查（分几次小删）没做，只做逐次检查；"
              f"请核过整张表后把当时的提交号登进 {VERIFIED}（说明写「整表核过」）", file=sys.stderr)
    _cache["t"], _cache["v"] = now, v
    return v
