#!/usr/bin/env python3
"""取 dev 放行／不落／停落表时的删行闸（GM4 12-25，协调者定，GM2 审后加严）：看该文件最近 5 次提交，每次提交相对它的上一版删了哪些行：
- 取不到提交历史／取不到某次提交或其上一版（gh 失败）→ exit 1（整轮不落；不放过去）；
- 「挡」类表一次提交让行数掉一半以上（原来 >10 行）→ 疑误删／截断，exit 1（「放」类表掉行只会收紧，不拦）；
- 掉一成以上（小表：删掉任何一行）→ 被删的行本轮照旧挡着（「挡」类表补回；已复核批、框几何不同页这类「放」的表不补），打印是哪次提交、哪几行；
- 提交号（至少 7 位）登在 dev 的 删行已核.txt 里＝人核过，这次提交的删行不再挡、也不再拦整轮；
- 掉得不到一成的正常删行不管；
- 不设期限：没登记就一直挡（协调者 12-25）。
「挡」类表：AI不落格、不落人裁格、暂不落AI批次、撤放行格、不进字形库批名、停落名单-页、停落名单-u、账校准登记表（12-27 性质驱动并表，删行即放行）、暂缓册、夹注格AI暂停。
用法：ai_hold_guard.py <repo> <file> <新表路径> [已核提交号文件]；退出 0＝可继续（新表可能被补回行），1＝整轮不落。"""
import datetime as dt
import subprocess, sys, json
from urllib.parse import quote

# 挡类表清单以 guji_manager.ai_hold_guard.BLOCKS 为准（GM2 12-27：两份曾漏同一张登记表）；脚本从检出直接跑、guji_manager 可能没装时退回内置副本。
# 暂缓册.tsv 在 0.8.197 并进账校准登记表前仍由 fetch_ai_hold.sh 取，所以这里额外保留它（并表后删这一项和 fetch_ai_hold.sh 里的取用）。
_LEGACY_EXTRA = frozenset({"暂缓册.tsv"})
try:
    from guji_manager.ai_hold_guard import BLOCKS as _MANAGER_BLOCKS
except Exception:  # noqa: BLE001 —— 没装包时用内置副本，test_gm4_ai_hold_guard 核两份一致
    _MANAGER_BLOCKS = frozenset({"AI不落格.tsv", "不落人裁格.tsv", "暂不落AI批次.tsv", "撤放行格.tsv", "不进字形库批名.txt",
                                 "停落名单-页.tsv", "停落名单-u.tsv", "账校准登记表.tsv", "夹注格AI暂停.txt"})
BLOCKS = set(_MANAGER_BLOCKS) | _LEGACY_EXTRA


WINDOW_H = 10**9  # 不设期限（协调者 12-25）：没登记就一直挡


def _gh(*a):
    r = subprocess.run(["gh", "api", *a], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def guard(repo, name, newp, verified_p=None, gh=_gh, out=print, now=None):
    """返回 (退出码, 补回的行)。会把补回的行追加进 newp。"""
    now = now or dt.datetime.now(dt.timezone.utc)
    path = f"tools/dianjiao/ai_hold/{name}"
    ver = set()
    if verified_p:
        try:
            ver = {x.split()[0] for x in open(verified_p, encoding="utf-8").read().splitlines() if x.strip() and not x.startswith("#")}
        except OSError:
            pass
    cm = gh(f"repos/{repo}/commits?sha=dev&path={quote(path)}&per_page=6")
    if cm is None:
        out(f"[ai_hold_guard] {name}：取不到提交历史，这一轮不落（不放过去）")
        return 1, []
    cm = json.loads(cm)
    cur = open(newp, encoding="utf-8").read().splitlines()
    curs = set(cur)
    add_back, msgs = [], []
    for i in range(min(5, len(cm) - 1)):
        sha, parent = cm[i]["sha"], cm[i + 1]["sha"]
        try:
            age = (now - dt.datetime.fromisoformat(cm[i]["commit"]["committer"]["date"].replace("Z", "+00:00"))).total_seconds() / 3600
        except (KeyError, ValueError, TypeError):
            age = 0                                   # 读不出时间：当作新提交，照核
        if age > WINDOW_H:
            continue
        if any(sha.startswith(v) for v in ver if len(v) >= 7):
            continue
        new = gh(f"repos/{repo}/contents/{quote(path)}?ref={sha}", "-H", "Accept: application/vnd.github.raw")
        old = gh(f"repos/{repo}/contents/{quote(path)}?ref={parent}", "-H", "Accept: application/vnd.github.raw")
        if new is None or old is None:
            out(f"[ai_hold_guard] {name}：取不到提交 {sha[:8]} 或其上一版，这一轮不落（不放过去）")
            return 1, []
        nl, ol = new.splitlines(), old.splitlines()
        n, o = len(nl), len(ol)
        if name in BLOCKS and o > 10 and n * 2 < o:
            out(f"[ai_hold_guard] {name} 提交 {sha[:8]} 让行数掉了一半以上（{o}→{n}），疑误删／截断，这一轮不落，等人核（核过把提交号登进 删行已核.txt）")
            return 1, []
        if n * 10 < o * 9:
            ns = set(nl)
            gone = [l for l in ol if l not in ns and l not in curs and l.strip() and not l.startswith("#")]
            if gone:
                msgs.append(f"{sha[:8]} 删了 {len(gone)} 行（{o}→{n}）")
                if name in BLOCKS:
                    add_back += gone
    if msgs:
        out(f"[ai_hold_guard] {name}：{'；'.join(msgs)}；" + (f"被删的 {len(add_back)} 行本轮照旧挡着（不落），核过把提交号登进 删行已核.txt 才放" if name in BLOCKS else "放行类表，删行即收紧，无需补回"))
        for l in add_back:
            out("    挡：" + l[:100])
    if add_back:
        with open(newp, "a", encoding="utf-8") as f:
            f.write("\n" + "\n".join(add_back) + "\n")
    return 0, add_back


if __name__ == "__main__":
    repo, name, newp = sys.argv[1:4]
    rc, _ = guard(repo, name, newp, sys.argv[4] if len(sys.argv) > 4 else None)
    sys.exit(rc)
