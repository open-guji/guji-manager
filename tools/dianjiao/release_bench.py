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
- v1213：12-13 新口径（高置信即放，不要第二证据；中置信要 ≥1 个其他证据）。殿本-seed 136 格有金标：放 74、错 5（7%，G 档放 12 错 3、C 档放 4 错 1），v1203b 放 58 错 1。v1203b／v1204 现用 strict=True 保持旧口径。
- v1213h：v1213 放行后再叠 `layered_hold`（今天已进代码的全部拦，不带金标字；案例若有 `cand` 列则一并当对照字）。12-22 现跑：放 59 错 3（太大、問間 用户选直接放后；已登记混用字组免机器首选＝整理本拦，bench 与真实路径对齐）。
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
    for c in out:        # 史記 SJ-settle 补全表的 conf 是多路融合分（数值），这些格已经多路一致后落定，按 high 算
        try:
            float(c.get("conf") or "x")
            c["conf"] = "high"
        except ValueError:
            pass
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


def tier(c, same, groups, rule="v1203b"):
    from guji_manager import collect as C
    return C.release_tier(c["ai"], c["machine"], c["ref"], CONTEXT_1204 if rule == "v1204" else CONTEXT, same, groups)


def layered_hold(c):
    """v1213 放行之后，今天已进 manager dev 代码的全部拦（异体形、须看图字对 IMAGE_ONLY、机器首选＝整理本≠文意字、写入一致闸 final_hold）会不会把这格转看图。
    返回拦的原因（空串＝不拦）。对照字只给机器首选、整理本，以及案例自带的 cand 列（12-22 起新加的案例带当时候选集；旧案例没有，不补）。
    **不带金标字**（金标是答案，不能当候选泄露）。"""
    from types import SimpleNamespace as NS
    from guji_manager.feedback import majority as M
    ai, m, r = c["ai"], c.get("machine") or None, c.get("ref") or None
    cand = set(c.get("cand") or "")
    others = ({x for x in (m, r) if x} | cand) - {ai}
    cell = c["cell"]
    e = NS(target=NS(key=cell, book=cell.split(":")[0], anchor={"u": 1}),
           payload={"v": "confirm", "level": "ai", "shape": ai, "machine": m or "", "ref": r or "", "cand": ai + "".join(sorted(others))})
    rvp = M.registry_variant_pairs()
    from guji_manager import collect as C
    try:
        pure = C.context_pairs(c.get("book"))     # 已登记的混用字组（己已巳、戌戍 等）只按文意，免「机器首选＝整理本≠文意字」拦；和真实写入路径（final_hold）同口径
    except Exception:  # noqa: BLE001
        pure = {}
    return (M.final_hold(lambda v: {}, rvp)(e, ai, others, m, r)
            or M.hold_reason(cell, cell.split(":")[0], ai, others, {}, lambda v: {}, rvp, machine=m, ref=r, pure=pure)) or ""


def decide(rule, c, same, groups):
    """返回 True＝放行。"""
    from guji_manager import collect as C
    if c.get("conf") != "high":
        return False
    t = tier(c, same, groups, rule)
    if rule == "v1201":
        return t in ("A", "B")
    if rule == "v1202":
        return True
    if rule == "v1203a":
        return t in ("A", "B", "G")
    if rule == "v1203b":
        why = C.release_gate(c["ai"], c["machine"], c["ref"],
                             {"conf": c["conf"], "ev": [c["ev"]] if c.get("ev") else []}, CONTEXT, same, carve={}, groups=groups, strict=True)
        return why is None
    if rule == "v1213":      # 12-13 新口径：高置信即放（不要第二证据）；对照 殿本-seed 看放错数
        why = C.release_gate(c["ai"], c["machine"], c["ref"],
                             {"conf": c["conf"], "ev": [c["ev"]] if c.get("ev") else []}, CONTEXT, same, carve={}, groups=groups)
        return why is None
    if rule == "v1213h":     # v1213 ＋ 今天已进 dev 代码的全部拦（CI 量真实路径；12-22 GM3，协调者令）
        return decide("v1213", c, same, groups) and not layered_hold(c)
    if rule == "v1204":
        why = C.release_gate(c["ai"], c["machine"], c["ref"],
                             {"conf": c["conf"], "ev": [c["ev"]] if c.get("ev") else []}, CONTEXT_1204, same, carve={}, groups=groups, strict=True)
        return why is None
    raise SystemExit(f"没有这个规则版本：{rule}")


def run(cases, rules, groups, detail=False):
    same = mk_same(load_equiv())
    scored = [c for c in cases if c.get("truth")]
    print(f"案例 {len(cases)}，有金标 {len(scored)}（金标空＝看不清，不计分）")
    print(f"{'规则':8} {'放行':>4} {'放对':>4} {'放错':>4} {'错率':>6} {'拦对':>4} {'拦错':>4} {'覆盖率':>6} {'待审降幅':>8}")
    tiers_out = []
    for r in rules:
        rel = ok = bad = held_right = held_wrong = 0
        by = {t: [0, 0, 0, 0] for t in "ABGC"}      # 档 -> [案例, 放行, 放对, 放错]
        rows = []
        for c in scored:
            go = decide(r, c, same, groups)
            right = same(c["ai"], c["truth"])
            t = tier(c, same, groups, r)
            by[t][0] += 1
            rel += go
            if go:
                ok += right
                bad += (not right)
                by[t][1] += 1
                by[t][2] += right
                by[t][3] += (not right)
            else:
                held_right += right
                held_wrong += (not right)
            rows.append((c, go, right))
        n = len(scored) or 1
        all_rel = sum(1 for c in cases if decide(r, c, same, groups))          # 含无金标的案例：这些待审格里放行了多少
        drop = all_rel / (len(cases) or 1)
        print(f"{r:8} {rel:>4} {ok:>4} {bad:>4} {(bad / rel if rel else 0):>6.0%} {held_wrong:>4} {held_right:>4} {rel / n:>6.0%} {drop:>8.0%}")
        tiers_out.append((r, by))
        if detail:
            for c, go, right in rows:
                if go and not right:
                    print(f"   放错 {c['cell']} AI {c['ai']} 机器 {c['machine']} 整理本 {c['ref']} 金标 {c['truth']}")
    print("\n按档（有金标的案例；案例/放行/放对/放错/覆盖率）：")
    for r, by in tiers_out:
        print(f"  {r}: " + "  ".join(f"{t}[{v[0]}/{v[1]}/{v[2]}/{v[3]}/{(v[1] / v[0] if v[0] else 0):.0%}]" for t, v in by.items()))
    print("（待审降幅＝这批案例里放行的比例；案例是待审格时即待审条数降幅）")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cases", nargs="*")
    ap.add_argument("--rules", default="v1201,v1202,v1203a,v1203b,v1204")
    ap.add_argument("--groups", default="cv", choices=["cv", "none"])
    ap.add_argument("--detail", action="store_true")
    ap.add_argument("--allow-no-groups", action="store_true", help="读不到 cv 形近字组表也照跑（G 档不生效，只用于本机没装 cv 的试跑）")
    a = ap.parse_args(argv)
    paths = a.cases or sorted(str(p) for p in (HERE / "release_bench").glob("*-seed.tsv"))
    from guji_manager import collect as C
    groups = C.near_group_mates() if a.groups == "cv" else {}
    if a.groups == "cv" and not groups:
        print("❌ 读不到 cv 形近字组登记表（near_registry），G 档不生效，bench 结果不可信", file=sys.stderr)
        if not a.allow_no_groups:
            raise SystemExit(2)
    run(load_cases(paths), a.rules.split(","), groups, a.detail)


if __name__ == "__main__":
    main()
