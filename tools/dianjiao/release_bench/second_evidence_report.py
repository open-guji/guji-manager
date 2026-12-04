"""v1205 旁证报表（CV4，2026-12-04，GM3 同意收进；**独立的可选工具**：不改 release_bench.py 的放行判定与退出码，默认不跑、不进 CI 必过项）。

问题：G 档里「AI 字≠机器首选」的格，要有独立于 AI 的第二证据才可能放行。这里评估两路图像侧信号——组内判别器概率 p_pair、
笔画拆件 stroke_margin——能不能当第二证据：在有金标的 G 档案例上，按阈值 θ（p_pair）／τ（笔画）回放 v1205，
并与旧版（v1203a／v1203b／v1204，一字不改，直接调 release_bench.decide）并列。

v1205（试案，不进 cv／manager 放行闸）＝ v1204 ∧ 〔G 档且 AI 字≠机器首选时：p_pair ≥ θ 或 stroke_margin ≥ τ〕。
B／A 档照 v1204，不看信号。没有信号的 G 档格不放。

输入（TSV，首行表头）：
  --cases    案例表：列 cell, book, tier, ai, machine, ref, truth, truth_level, [src]；只取 tier=G 的行；truth 空＝看不清不计分
  --signals  信号表：列 cell, p_pair, stroke_margin（其余列忽略）；p_pair／stroke_margin 空或 nan＝无该信号
  --theta 0.95 --tau 0.176   阈值（缺省同研究报告 ai-team domain/CV/A24/ai-release-second-evidence-1204/）
  --sweep    再按 θ∈{0.5…0.99} 扫一遍（仅判别器、判别器∨笔画）
输出：每条规则的 案例数／放行／放错／覆盖率／错格；放错一律如实列出。**只报告，退出码恒 0。**

用法：
    python tools/dianjiao/release_bench/second_evidence_report.py --cases labeled_cells.tsv --signals signals_e1.tsv [--theta 0.9 --tau 0.176 --sweep]
补够 ≥15 个错例后用它重算 θ；放宽任何规则须 GM3 定（AI放行规则第 11、12 节）。
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[2]))

import release_bench as RB  # noqa: E402
from guji_manager import collect as C  # noqa: E402


def _f(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if v != v else v


def load(cases_path, signals_path):
    sig = {r["cell"]: r for r in csv.DictReader(open(signals_path, encoding="utf-8", newline=""), delimiter="\t")}
    cases = []
    for r in csv.DictReader(open(cases_path, encoding="utf-8", newline=""), delimiter="\t"):
        if r.get("tier") != "G":
            continue
        cases.append(dict(id=r["cell"], book=r.get("book", ""), cell=r["cell"], ai=r["ai"], machine=r["machine"], ref=r.get("ref", ""),
                          conf="high", ev="vision", truth=r.get("truth", ""), truth_src=r.get("truth_level", ""), note=r.get("src", "")))
    return cases, sig


def make_v1205(sig, theta, tau, same, groups, use_stroke=True):
    def fn(c):
        if not RB.decide("v1204", c, same, groups):
            return False
        if RB.tier(c, same, groups, "v1204") != "G":
            return True
        s = sig.get(c["cell"])
        if not s:
            return False
        p, st = _f(s.get("p_pair")), _f(s.get("stroke_margin"))
        return (p is not None and p >= theta) or (use_stroke and st is not None and st >= tau)
    return fn


def report(name, fn, cases, same):
    rel = [c for c in cases if fn(c)]
    wrong = [c["cell"] for c in rel if c["truth"] and not same(c["ai"], c["truth"])]
    n = len(cases)
    print(f"{name}: 案例{n} 放行{len(rel)} 放错{len(wrong)} 覆盖{(len(rel) / n if n else 0):.0%} 错格{wrong}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cases", required=True)
    ap.add_argument("--signals", required=True)
    ap.add_argument("--theta", type=float, default=0.95)
    ap.add_argument("--tau", type=float, default=0.176)
    ap.add_argument("--sweep", action="store_true")
    a = ap.parse_args(argv)
    cases, sig = load(a.cases, a.signals)
    groups = C.near_group_mates()
    same = RB.mk_same(RB.load_equiv())
    print(f"G 档案例 {len(cases)}（有金标 {sum(1 for c in cases if c['truth'])}），near 组 {len(groups)} 字")
    for rule in ("v1203a", "v1203b", "v1204"):
        report(rule, lambda c, r=rule: RB.decide(r, c, same, groups), cases, same)
    report(f"v1205(θ={a.theta},τ={a.tau})", make_v1205(sig, a.theta, a.tau, same, groups), cases, same)
    if a.sweep:
        print("θ | 仅判别器 | 判别器∨笔画")
        for th in (0.5, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99):
            for tag, us in (("仅判别器", False), ("判别器∨笔画", True)):
                report(f"  θ={th} {tag}", make_v1205(sig, th, a.tau, same, groups, use_stroke=us), cases, same)
    return 0


if __name__ == "__main__":
    sys.exit(main())
