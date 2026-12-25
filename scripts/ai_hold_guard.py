#!/usr/bin/env python3
"""取 dev 放行／不落表时的删行闸（GM4 12-25，协调者定）：看该文件最近 5 次提交，每次提交相对它的上一版删了哪些行：
- 一次提交让行数掉一半以上（原来 >10 行）→ 疑误删／截断，exit 1（这一轮整轮不落）；
- 掉一成以上、不到一半 → 被删的那些行本轮仍当作还在（挡着、不落；只对「挡」类表补回，已复核批这类「放」的表不补），打印是哪次提交删的、哪几行；
- 提交号（至少 7 位）登在 dev 的 删行已核.txt 里＝人核过，这次提交的删行不再挡、也不再拦整轮；
- 掉得不到一成的正常删行不管。
用法：ai_hold_guard.py <repo> <file> <新表路径> [已核提交号文件]；退出 0＝可继续（新表可能被补回行），1＝整轮不落。"""
import subprocess, sys, json
from urllib.parse import quote

repo, name, newp = sys.argv[1:4]
verified_p = sys.argv[4] if len(sys.argv) > 4 else None
BLOCKS = {"AI不落格.tsv", "不落人裁格.tsv", "暂不落AI批次.tsv", "撤放行格.tsv", "不进字形库批名.txt"}


def gh(*a):
    r = subprocess.run(["gh", "api", *a], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


path = f"tools/dianjiao/ai_hold/{name}"
ver = set()
if verified_p:
    try:
        ver = {x.split()[0] for x in open(verified_p, encoding="utf-8").read().splitlines() if x.strip() and not x.startswith("#")}
    except OSError:
        pass
cm = gh(f"repos/{repo}/commits?sha=dev&path={quote(path)}&per_page=6")
if not cm:
    sys.exit(0)            # 取不到历史：不拦（新表本身已取到）
cm = json.loads(cm)
cur = open(newp, encoding="utf-8").read().splitlines()
curs = set(cur)
add_back, msgs = [], []
for i in range(min(5, len(cm) - 1)):
    sha, parent = cm[i]["sha"], cm[i + 1]["sha"]
    if any(sha.startswith(v) for v in ver if len(v) >= 7):
        continue
    new = gh(f"repos/{repo}/contents/{quote(path)}?ref={sha}", "-H", "Accept: application/vnd.github.raw")
    old = gh(f"repos/{repo}/contents/{quote(path)}?ref={parent}", "-H", "Accept: application/vnd.github.raw")
    if new is None or old is None:
        continue
    n, o = len(new.splitlines()), len(old.splitlines())
    if o > 10 and n * 2 < o:
        print(f"[ai_hold_guard] {name} 提交 {sha[:8]} 让行数掉了一半以上（{o}→{n}），疑误删／截断，这一轮不落，等人核（核过把提交号登进 删行已核.txt）")
        sys.exit(1)
    if o > 10 and n * 10 < o * 9:
        gone = [l for l in old.splitlines() if l not in set(new.splitlines()) and l not in curs and l.strip() and not l.startswith("#")]
        msgs.append(f"{sha[:8]} 删了 {len(gone)} 行（{o}→{n}）")
        if name in BLOCKS:
            add_back += gone
if msgs:
    print(f"[ai_hold_guard] {name}：{'；'.join(msgs)}；" + (f"被删的 {len(add_back)} 行本轮照旧挡着（不落），核过把提交号登进 删行已核.txt 才放" if name in BLOCKS else "放行类表，删行即收紧，无需补回"))
    for l in add_back:
        print("    挡：" + l[:100])
if add_back:
    with open(newp, "a", encoding="utf-8") as f:
        f.write("\n" + "\n".join(add_back) + "\n")
sys.exit(0)
