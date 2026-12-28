"""整书批量单字替换（GM2，12-24：全唐文 別→别，用户 12-23 定全书归一）。

只改字：book-text 各册 ``NNN.char.json`` 里字（c）等于 ``--from`` 的格改成 ``--to``，不换包、不改号、不动格数。
有人裁（level=human，或被会员确认的读者票）最新值是 ``--from`` 的格单列、不改；人裁最新值既不是 from 也不是 to 的也不改（单列）。
改完按「落字四步」：char_edits.py record → sync（标点校验字、专名 text 跟着改）→ bump_original（text 线，以及文件真变了的 punct／entity 线，patch）。
默认只干跑（不写盘）；``--apply`` 才写，且每册逐个：改前后逐格比对，除 from→to 外有任何差异整册不落。
退回：每册一个提交，``git revert <提交>``（提交信息里列了册和格数）。

用法：
  python -m guji_manager.ops.char_replace --repo <book-text 工作树> --ws 995ejelvk0 --data <pull 下来的工作区根> \\
      --from 別 --to 别 --ref GUJI-862 [--vols 036 037 …] [--apply]
需要：book-text 工作树里有 scripts/book-text/ 和该书目录；``--data`` 下有 feedback/decisions/（``guji db pull --only feedback/decisions/``）。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from ..formats.guji_char_cord import dumps
from ..human_follow import iter_valid_human


def latest_human(data: Path, vol: str) -> dict[int, str]:
    best: dict[int, tuple] = {}
    for r in iter_valid_human(data, vol):
        u = r.get("u")
        if not isinstance(u, int):
            continue
        key = (str(r.get("ts") or ""), str(r.get("batch") or ""), int(r.get("seq") or 0))
        if u not in best or key > best[u][0]:
            best[u] = (key, r["value"])
    return {u: v for u, (_k, v) in best.items()}


def cells_of(doc: dict):
    for pg in doc.get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                yield c


def plan_vol(doc: dict, hum: dict[int, str], frm: str, to: str):
    """→ (要改的格 [(a,u)], 人裁值是 from 的 [(a,u)], 人裁值是别字的 [(a,u,值)])。"""
    do, hold, other = [], [], []
    for c in cells_of(doc):
        if c.get("c") != frm or c.get("fig") is not None:
            continue
        u = c.get("u")
        h = hum.get(u) if isinstance(u, int) else None
        if h is None or h == to:
            do.append((c["a"], u))
        elif h == frm:
            hold.append((c["a"], u))
        else:
            other.append((c["a"], u, h))
    return do, hold, other


def run(cmd, cwd, check=True):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd))[:120]} → {r.returncode}\n{(r.stdout + r.stderr)[-600:]}")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--ws", required=True)
    ap.add_argument("--data", required=True, help="pull 下来的工作区根（含 feedback/decisions/）")
    ap.add_argument("--from", dest="frm", required=True)
    ap.add_argument("--to", required=True)
    ap.add_argument("--ref", required=True, help="出处（卡号／事件），写进改字清单和提交信息")
    ap.add_argument("--vols", nargs="*", help="只处理这些册（缺省全书）")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--commit", action="store_true", help="--apply 后每册一个提交（不推）")
    ap.add_argument("--by", default="GM2")
    a = ap.parse_args(argv)
    repo = Path(a.repo)
    vdir = next(repo.glob(f"Book/*/*/*/{a.ws}/default"), None)
    if vdir is None:
        raise SystemExit(f"{repo} 里找不到书 {a.ws}")
    sc = repo / "scripts" / "book-text"
    files = sorted(vdir.glob("*.char.json"))
    tot = {"do": 0, "hold": 0, "other": 0, "vols": 0}
    held_rows: list[str] = []
    for f in files:
        ch = f.name.split(".")[0]
        if a.vols and ch not in a.vols:
            continue
        txt = f.read_text(encoding="utf-8")
        if a.frm not in txt:
            continue
        doc = json.loads(txt)
        try:
            vol = str(int(ch))
        except ValueError:
            vol = ch
        hum = latest_human(Path(a.data), ch) or latest_human(Path(a.data), vol)
        do, hold, other = plan_vol(doc, hum, a.frm, a.to)
        for x in hold:
            held_rows.append(f"{ch}\t{x[0]}\tu{x[1]}\t人裁「{a.frm}」不改")
        for x in other:
            held_rows.append(f"{ch}\t{x[0]}\tu{x[1]}\t人裁「{x[2]}」既非「{a.frm}」也非「{a.to}」不改")
        tot["do"] += len(do)
        tot["hold"] += len(hold)
        tot["other"] += len(other)
        if not do:
            continue
        tot["vols"] += 1
        print(f"{ch}: 改 {len(do)} 格，人裁保留 {len(hold)}，人裁别字 {len(other)}")
        if not a.apply:
            continue
        old = txt
        want = {u for _a, u in do}
        for c in cells_of(doc):
            if c.get("c") == a.frm and c.get("fig") is None and c.get("u") in want:
                c["c"] = a.to
        new = dumps(doc) if not txt.endswith("\n") else dumps(doc) + "\n"
        # 逐格比对：除 from→to 外 0 改动
        o2, n2 = json.loads(old), json.loads(new)
        co, cn = list(cells_of(o2)), list(cells_of(n2))
        bad = [1 for x, y in zip(co, cn) if x != y and not ({k: v for k, v in x.items() if k != "c"} == {k: v for k, v in y.items() if k != "c"}
                                                          and x.get("c") == a.frm and y.get("c") == a.to)]
        o3 = {k: v for k, v in o2.items() if k not in ("pages", "version")}
        n3 = {k: v for k, v in n2.items() if k not in ("pages", "version")}
        if len(co) != len(cn) or bad or o3 != n3 or sum(1 for x, y in zip(co, cn) if x != y) != len(do):
            print(f"  ✗ {ch} 比对不过（格数 {len(co)}/{len(cn)}，异常 {len(bad)}），不落")
            continue
        base = run(["git", "rev-parse", "HEAD"], repo).stdout.strip()
        from ..land_gate import shadow_file_write
        shadow_file_write(f, new, "char_replace")
        f.write_text(new, encoding="utf-8")
        rel = vdir.relative_to(repo).as_posix()
        run([sys.executable, str(sc / "char_edits.py"), "record", rel, "--chapter", ch, "--old-char", f"git:{base}",
             "--ref", a.ref, "--by", a.by], repo)
        run([sys.executable, str(sc / "char_edits.py"), "sync", rel, "--chapter", ch], repo)
        note = f"{ch} 全书归一：{a.frm}→{a.to} {len(do)} 格（{a.ref}；单格改字，u 与标点不动）"
        lines = []
        changed = run(["git", "status", "--porcelain", "--", rel], repo).stdout
        for line, suffix in (("text", ".char.json"), ("punct", ".punct.json"), ("entity", ".entity.json")):
            if line != "text" and f"{ch}{suffix}" not in changed:
                continue
            r = run([sys.executable, str(sc / "bump_original.py"), rel, "--line", line, "--level", "patch", "--chapter", ch,
                     "--note", note], repo)
            lines += [x for x in r.stdout.splitlines() if x.startswith("版本记录")]
        if a.commit:
            run(["git", "add", rel], repo)
            msg = f"全唐文 {ch} 全书归一：{a.frm}→{a.to} {len(do)} 格\n\n" + "\n".join(lines)
            run(["git", "commit", "-q", "-m", msg + "\n\nCo-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>\n"
                 "Claude-Session: https://claude.ai/code/session_01RLbHov7q2LnvwVbpHm36TR\n"], repo)
            from . import blank_regress as _BR
            _why = _BR.guard_commit(repo, "HEAD^")
            if _why:
                print(f"  ✗ {ch} 没提交：{_why}", file=sys.stderr)
                continue
        print(f"  ✓ {ch} 已改")
    print(f"合计：册 {tot['vols']}、改 {tot['do']} 格、人裁保留 {tot['hold']}、人裁别字 {tot['other']}")
    if held_rows:
        print("未改清单：\n册\t格\tu\t原因\n" + "\n".join(held_rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
