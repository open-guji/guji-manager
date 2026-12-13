"""只读扫描：按书统计 AI 裁定里 admit_ok=true 但过不了放行闸（release_gate）的条数。人裁（level=human）不碰。

用法：python3 tools/dianjiao/admit_scan.py <feedback 根目录或 rulings 目录> [--list]
读目录下所有 *.jsonl（每行一个事件，payload 里有 cell／char／machine／ref／conf／admit_ok）；每格取最新一条。
不写任何东西。输出：书 → 条数、不过闸的条数、按原因分类。
人裁两个流都认（CV0 12-05，Book B1）：rulings 流里 level=human 的、events 流里 actor=user／level=human 的（按 target.key 认格，
殿本 bc22 批即在 events 流）——格上有人裁就以人裁为准，这格的 AI 裁定不计。给 feedback 根目录才能扫到 events 流。"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from guji_manager.collect import admit_gate, overturn_kind  # noqa: E402


def main(argv):
    root = Path(argv[1])
    show = "--list" in argv
    last, human = {}, set()
    for f in sorted(root.rglob("*.jsonl")):
        for ln in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                e = json.loads(ln)
            except ValueError:
                continue
            p = e.get("payload") or {}
            t = e.get("target") or {}
            if p.get("level") == "human" or e.get("actor") == "user":
                k = p.get("cell") or t.get("key")
                if k:
                    human.add((e.get("book") or t.get("book") or k.split(":")[0], k))
            if p.get("group") != "O" and "admit_ok" not in p:
                continue
            if p.get("level") == "human" or e.get("actor") == "user" or not p.get("cell"):
                continue
            last[(e.get("book") or p["cell"].split(":")[0], p["cell"])] = (e.get("ts") or "", p)
    tot, bad, ovr = Counter(), defaultdict(Counter), defaultdict(Counter)
    for (book, cell), (_, p) in sorted(last.items()):
        if (book, cell) in human or not p.get("admit_ok") or not p.get("char"):
            continue
        tot[book] += 1
        top = p.get("lib_top") or []
        mg = p.get("lib_margin")
        if mg is None and len(top) >= 2 and all(isinstance(x, dict) and x.get("s") is not None for x in top[:2]):
            mg = top[0]["s"] - top[1]["s"]
        k = overturn_kind(p["char"], p.get("machine") or "", p.get("ref") or "", mg)
        if k:
            ovr[book][k] += 1
        why = admit_gate(p["char"], p.get("machine") or "", p.get("ref") or "", p)
        if why:
            bad[book][why.split("，")[0][:30]] += 1
            if show:
                print(book, cell, p["char"], p.get("machine"), p.get("ref"), why)
    for b in sorted(tot):
        print(f"{b}: admit_ok={tot[b]} 不过闸={sum(bad[b].values())} {dict(bad[b])}")
        if ovr[b]:     # 「推翻机器首选」只数机器首选有证据的（库分差≥0.01）；<0.01 记「机器无证据」不计入推翻（GM3 12-13，只改报数）
            print(f"   推翻机器首选={ovr[b]['overturn']} 机器无证据(库分差<0.01，不计入推翻)={ovr[b]['no_evidence']} 分差不明={ovr[b]['overturn_unknown_margin']}")


if __name__ == "__main__":
    main(sys.argv)
