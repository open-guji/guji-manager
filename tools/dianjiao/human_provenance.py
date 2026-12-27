"""level=human 但「模型／脚本名」写入的行：只读按出处分类（GM3 12-27，协调者令）。不改库。

输入：每书一份全量 level=human 行 json（``gm3_metrics_nightly.pull_human_all``）＋可选 AI 行 jsonl（``state/<ws>.jsonl``）。
分类（按文字证据，先中先得；证据取自 note、extra.source／reason／via／request_id／voters、batch、提交人）：
  A1 有消息号     文字里有 cmsg_ 消息号（用户批准有具体出处，可核）
  B  网站票写成人裁  extra.voters 或 request_id=cellvotes-*、source=web_vote（再分：用户本人号／会员票／别的匿名号）
  C  整簇点选     文字写整簇／cluster，或带 not_gold（用户 12-23 22:03 PST 认人裁，不当评测金标）
  M  机械迁移回填  乱码还原、按 u 回填、重绑、存量手改登记、迁移（原裁定的复写，不是新判断）
  P  页面点选      via=newchar_review 等「页上人点、脚本落库」，点选人字段缺
  A2 文字声称用户批准  文字里有 sheldon／用户＋确认／定／裁／看图／推，但没有消息号（待核）
  U  查不到出处   以上都不是
同时报：涉及多少格（册|u）、其中 extra 带 no_glyph_lib=true 的格（不进字形库）、带 not_gold／follow 的格（不当金标）、
同格有 AI 放行且值不同的格（人裁压着 AI）。
"""
from __future__ import annotations

import collections
import json
import re
import sys
from pathlib import Path

from guji_manager.human_prov import CMSG, CLUSTER, MECH, USER_OK, _extra, blob, classify, b_sub  # noqa: E402,F401


def owner_cells(human_rows, reader_rows=(), page_single=frozenset()):
    """用户本人点过的格（册|u）：level=human 里本人档／白名单 anon 的行＋level=reader 里本人两个号的已确认票（名单读 owner_ids，不进仓）。别的读者票不算。"""
    from guji_manager.human_prov import ANON_ALLOW, model_tier
    from guji_manager.decision_ai_gap import human_tier, is_real_human
    k = lambda r: f"{str(r.get('book') or '').lstrip('0')}|{r.get('u')}"
    out = set()
    for r in human_rows:
        rr = {**r, "extra": _extra(r)}
        if r.get("kind") == "confirm" and (human_tier(rr) == "本人" or r.get("submitted_by") in ANON_ALLOW):
            from guji_manager.human_prov import whole_batch
            if whole_batch(r):
                continue
            if "confirmpage-1225" in str(r.get("batch") or "") and k(r) not in page_single:   # 12-25 确认页整页收下，只有 ZM 查出能证明单点的格算（殿本 171 格里 27 格）
                continue
            out.add(k(r))
    for r in reader_rows:
        if r.get("kind") == "confirm" and r.get("u") is not None and is_real_human({**r, "extra": _extra(r)}):
            out.add(k(r))
    return out


def run(human_rows, ai_rows=()):
    from guji_manager.human_prov import model_tier
    ai_by = collections.defaultdict(list)
    for a in ai_rows:
        if a.get("kind") == "confirm" and a.get("level") == "ai" and a.get("u") is not None:
            ai_by[f"{str(a.get('book') or '').lstrip('0')}|{a['u']}"].append(a)
    out = collections.defaultdict(lambda: {"rows": 0, "cells": set(), "no_glyph_lib": set(), "not_gold": set(), "ai_diff": set()})
    for r in human_rows:
        if r.get("kind") != "confirm" or r.get("level") != "human":
            continue
        rr = {**r, "extra": _extra(r)}
        if not model_tier(rr):
            continue
        c = classify(rr)
        if c.startswith("B"):
            c += "·" + b_sub(rr)
        k = f"{str(r.get('book') or '').lstrip('0')}|{r.get('u')}"
        o = out[c]
        o["rows"] += 1
        o["cells"].add(k)
        ex = rr["extra"]
        if ex.get("no_glyph_lib") is True:
            o["no_glyph_lib"].add(k)
        if ex.get("not_gold") or ex.get("follow") or c.startswith("C"):
            o["not_gold"].add(k)
        if any(a.get("value") != r.get("value") for a in ai_by.get(k, ())):
            o["ai_diff"].add(k)
    return out


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--human", required=True, help="level=human 行 json（list）")
    ap.add_argument("--ai", help="AI 行 jsonl")
    ap.add_argument("--ws", default="")
    a = ap.parse_args(argv)
    hr = json.loads(Path(a.human).read_text(encoding="utf-8"))
    ai = [json.loads(x) for x in Path(a.ai).read_text(encoding="utf-8").splitlines() if x.strip()] if a.ai else []
    res = run(hr, ai)
    print("ws\t类\t行\t格\t不进字形库格\t不当金标格\t同格有不同 AI 值的格")
    for c, o in sorted(res.items()):
        print("\t".join(map(str, [a.ws, c, o["rows"], len(o["cells"]), len(o["no_glyph_lib"]), len(o["not_gold"]), len(o["ai_diff"])])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
