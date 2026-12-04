"""AI 放行规则 benchmark（GM3 12-03，用户要求：放行规则要有明确的 benchmark，规则改动前后可比）。

用法：
    python tools/dianjiao/release_bench.py [cases.tsv …] [--rules v1201,v1202,v1203a,v1203b,v1204] [--groups cv|none] [--detail]

cases.tsv 列：id, book, cell, ai(AI 判出字), machine(机器首选), ref(整理本字), conf, ev(第二证据：vision／search／空),
truth(金标字，看图或人裁定的；空＝看不清，不计分), truth_src, note。缺省读 release_bench/*-seed.tsv。
等价字表 release_bench/equiv.tsv（a、b 两列，码位表归一的字对，算同字）。

对每条规则、每个案例得到「放／不放」，再对有金标的案例算：
- 放对／放错（放行里 AI 字＝金标／≠金标）；错率 = 放错 / 放行数
- 拦对（不放、AI 字≠金标：挡住了错的）／拦错（不放、AI 字＝金标：多留了一格人审）
- 覆盖率 = 放行数 / 案例数
评价口径：错率尽量 0（放错一格就是真错），其次看覆盖率（待审能降多少）。

规则版本（写死在这里，改规则要加新版本，不改旧版本，这样新旧可比）：
- v1201：12-01 5a：AI 字须等于机器首选或整理本字；纯文意组（己已巳、日曰）例外。
- v1202：12-02 早先版：最高置信一律放（不看 AI 字）。
- v1203a：12-03 上午：A、B 放，AI 字与二者之一同属形近字组也放（G 同组即放）。
- v1203b：12-03 现行（collect.release_gate）：A、B 放；G 须有第二个独立证据；C 不放。
- v1204：v1203b 加千干进 A 档（用户 12-03 特批；样本只有 5 格全唐文＋脉经 1 格，AI 看图真值不是人标金标，到 50 格复查）。
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

CONTEXT_1204 = {"己": {"已", "巳"}, "已": {"己", "巳"}, "巳": {"己", "已"}, "日": {"曰"}, "曰": {"日"}, "千": {"干"}, "干": {"千"}}
CONTEXT = {"己": {"已", "巳"}, "已": {"己", "巳"}, "巳": {"己", "已"}, "日": {"曰"}, "曰": {"日"}}


def load_cases(paths):
    out = []
    for p in paths:
        with open(p, encoding="utf-8", newline="") as f:
            out += list(csv.DictReader(f, delimiter="\t"))
    return out


def load_equiv():
    f = HERE / "release_bench" / "equiv.tsv"
    m: dict[str, set[str]] = {}
    if f.exists():
        for r in csv.DictReader(open(f, encoding="utf-8"), delimiter="\t"):
            m.setdefault(r["a"], set()).add(r["b"])
            m.setdefault(r["b"], set()).add(r["a"])
    return m


def mk_same(eq):
    return lambda a, b: a == b or b in eq.get(a, set())


def tier(c, same, groups):
    from guji_manager import collect as C
    return C.release_tier(c["ai"], c["machine"], c["ref"], CONTEXT, same, groups)


def decide(rule, c, same, groups):
    """返回 True＝放行。"""
    from guji_manager import collect as C
    if c.get("conf") != "high":
        return False
    t = tier(c, same, groups)
    if rule == "v1201":
        return t in ("A", "B")
    if rule == "v1202":
        return True
    if rule == "v1203a":
        return t in ("A", "B", "G")
    if rule == "v1203b":
        why = C.release_gate(c["ai"], c["machine"], c["ref"],
                             {"conf": c["conf"], "ev": [c["ev"]] if c.get("ev") else []}, CONTEXT, same, carve={}, groups=groups)
        return why is None
    if rule == "v1204":
        why = C.release_gate(c["ai"], c["machine"], c["ref"],
                             {"conf": c["conf"], "ev": [c["ev"]] if c.get("ev") else []}, CONTEXT_1204, same, carve={}, groups=groups)
        return why is None
    raise SystemExit(f"没有这个规则版本：{rule}")


def run(cases, rules, groups, detail=False):
    same = mk_same(load_equiv())
    scored = [c for c in cases if c.get("truth")]
    print(f"案例 {len(cases)}，有金标 {len(scored)}（金标空＝看不清，不计分）")
    print(f"{'规则':8} {'放行':>4} {'放对':>4} {'放错':>4} {'错率':>6} {'拦对':>4} {'拦错':>4} {'覆盖率':>6}")
    for r in rules:
        rel = ok = bad = held_right = held_wrong = 0
        rows = []
        for c in scored:
            go = decide(r, c, same, groups)
            right = same(c["ai"], c["truth"])
            rel += go
            if go:
                ok += right
                bad += (not right)
            else:
                held_right += right
                held_wrong += (not right)
            rows.append((c, go, right))
        n = len(scored) or 1
        print(f"{r:8} {rel:>4} {ok:>4} {bad:>4} {(bad / rel if rel else 0):>6.0%} {held_wrong:>4} {held_right:>4} {rel / n:>6.0%}")
        if detail:
            for c, go, right in rows:
                if go and not right:
                    print(f"   放错 {c['cell']} AI {c['ai']} 机器 {c['machine']} 整理本 {c['ref']} 金标 {c['truth']}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cases", nargs="*")
    ap.add_argument("--rules", default="v1201,v1202,v1203a,v1203b,v1204")
    ap.add_argument("--groups", default="cv", choices=["cv", "none"])
    ap.add_argument("--detail", action="store_true")
    a = ap.parse_args(argv)
    paths = a.cases or sorted(str(p) for p in (HERE / "release_bench").glob("*-seed.tsv"))
    from guji_manager import collect as C
    groups = C.near_group_mates() if a.groups == "cv" else {}
    if a.groups == "cv" and not groups:
        print("⚠️ 读不到 cv 形近字组登记表（FLOW_GROUPS），G 档不生效，结果只对 A/B 有意义", file=sys.stderr)
    run(load_cases(paths), a.rules.split(","), groups, a.detail)


if __name__ == "__main__":
    main()
