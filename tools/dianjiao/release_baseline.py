"""干净环境基线：读 dataset 分片，按规则版本算放行数、放错数、覆盖率（主指标＝放错为 0 前提下的覆盖率；GM3 12-06，Book 派单 #4）。

分片（open-guji-dataset，克隆到任意目录，用 --dataset 指到根）：
- `char-groups/gold/qiangan/items.jsonl`（#383，千干 Sheldon 盲标 29 格，只有人裁字）＋ `--ai-table`：AI 字、机器首选不在 dataset 里，
  从「千干395格-词例核对与需复看.tsv」（ai-team domain/GM/GM3/千干与ref_gap分析-1206/，列 册 格 AI字 机器首选 列文）按（册，格）补；不给就跳过这一节。
  规则用 `release_bench.decide`（v1203b／v1204），整理本字缺（ref_gap，空）；另列「搭配硬检查」会再拦几格（列文里【?】前后字）。
- `decide-bench/ref-gap/items.jsonl`（#384，全唐文 ref_gap 人裁 241 格，偏难）：整理本无字，现行 C 档一律不放；对照「字形库首位＋阈值」试案
  （不是现行规则，只为看阈值能否到 0 错：θ≥0.97 且分差≥0.02 等），放错就是库首位≠人裁字。

用法：
    python tools/dianjiao/release_baseline.py --dataset ~/open-guji-dataset [--ai-table 千干395格-词例核对与需复看.tsv] [--rules v1203b,v1204] [--md 输出.md]
规则要改就在 release_bench 加新版本，不改旧版本；每次规则变动重跑，把输出追加进 ai-team 基线记录。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))

import collocation_guard as CG  # noqa: E402
import release_bench as RB  # noqa: E402

REF_GAP_RULES = {"库首位θ0.97δ0.02": (0.97, 0.02), "库首位θ0.97": (0.97, 0.0), "库首位θ0.99δ0.05": (0.99, 0.05)}


def load_jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def qiangan_cases(ds: Path, ai_table: Path) -> tuple[list[dict], int]:
    gold = [r for r in load_jsonl(ds / "char-groups" / "gold" / "qiangan" / "items.jsonl") if r.get("char") and r.get("status") != "uncertain"]
    ai = {}
    for r in csv.DictReader(open(ai_table, encoding="utf-8", newline=""), delimiter="\t"):
        ai[(r["册"].zfill(3), r["格"])] = r
    out, miss = [], 0
    for g in gold:
        vol, rest = g["cell"].split(":", 1)
        a = ai.get((vol.zfill(3), rest))
        if a is None:
            miss += 1
            continue
        out.append({"cell": g["cell"], "ai": a["AI字"], "machine": a["机器首选"], "ref": "", "conf": "high", "ev": "", "truth": g["char"],
                    "ctx": a.get("列文") or ""})
    return out, miss


def score_qiangan(cases: list[dict], rules: list[str]) -> list[dict]:
    same = RB.mk_same(RB.load_equiv())
    from guji_manager import collect as C
    groups = C.near_group_mates()
    rows = []
    for r in rules:
        rel = ok = bad = guard = 0
        bad_cells = []
        for c in cases:
            if not RB.decide(r, c, same, groups):
                continue
            t = c["ctx"]
            i = t.find("【?】")
            if i >= 0 and CG.conflict(c["ai"], t[:i], t[i + 3:]):
                guard += 1
                continue                  # 搭配硬检查拦下，不计放行
            rel += 1
            if same(c["ai"], c["truth"]):
                ok += 1
            else:
                bad += 1
                bad_cells.append(c["cell"])
        rows.append({"规则": r, "案例": len(cases), "放行": rel, "放对": ok, "放错": bad, "覆盖率": rel / len(cases) if cases else 0,
                     "搭配拦下": guard, "错格": "、".join(bad_cells)})
    return rows


def score_ref_gap(items: list[dict]) -> list[dict]:
    rows = [{"规则": "现行 C 档（ref_gap 不放）", "案例": len(items), "放行": 0, "放对": 0, "放错": 0, "覆盖率": 0.0, "错格": ""}]
    for name, (th, dl) in REF_GAP_RULES.items():
        sel = [i for i in items if (i.get("lib_cov") or 0) >= th and (i.get("lib_margin") or 0) >= dl]
        bad = [i["cell"] for i in sel if not i.get("top1_correct")]
        rows.append({"规则": name + "（试案）", "案例": len(items), "放行": len(sel), "放对": len(sel) - len(bad), "放错": len(bad),
                     "覆盖率": len(sel) / len(items), "错格": "、".join(bad)})
    return rows


def md_table(rows: list[dict]) -> str:
    cols = list(rows[0])
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join(f"{r[c]:.0%}" if c == "覆盖率" else str(r[c]) for c in cols) + " |")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dataset", required=True, help="open-guji-dataset 根目录")
    ap.add_argument("--ai-table", help="千干395格-词例核对与需复看.tsv（补 AI 字、机器首选）；不给就跳过千干一节")
    ap.add_argument("--rules", default="v1203b,v1204")
    ap.add_argument("--md", help="另存 markdown")
    a = ap.parse_args(argv)
    ds = Path(a.dataset)
    parts = ["# 放行规则基线（release_baseline）", f"数据：{ds}（千干金标 #383、ref_gap #384）；规则版本：{a.rules}", ""]
    rg = ds / "decide-bench" / "ref-gap" / "items.jsonl"
    if rg.exists():
        parts += ["## 全唐文 ref_gap（人裁 241 格，偏难，不能当总体错率）", md_table(score_ref_gap(load_jsonl(rg))), ""]
    else:
        parts += [f"## ref_gap：没有 {rg}，跳过", ""]
    if a.ai_table:
        cases, miss = qiangan_cases(ds, Path(a.ai_table))
        parts += [f"## 千干盲标金标（Sheldon 人标，有字 {len(cases)} 格；补不到 AI 字 {miss} 格）", md_table(score_qiangan(cases, a.rules.split(","))), ""]
    else:
        parts += ["## 千干：没给 --ai-table，跳过", ""]
    text = "\n".join(parts)
    print(text)
    if a.md:
        Path(a.md).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
