"""□ 占位补字干跑清单（GM2，12-24）：书文是 □ 而包 char_decide 同地址已有字的格，按来路分档，只出清单不写。

分档（plan 列）：
  AI_DECISION   D1 最新决定行 level=ai、动作 confirm，字与包字一致 → 点名落字（级别 ai，来源 lacuna-fill/ai-decision）；字不一致记 CONFLICT；
  HUMAN         D1 最新决定行 level 不是 ai（人裁／读者票）→ 不动，另列（要写 human 须按 u 对到那条人裁）；
  FIGURE        决定行是「认不出」(figure 等) → 绝不盖；
  PACK_ADMIT    无决定行、包 admit=True、字不在形近字组 → 点名落字（级别 ai，来源 lacuna-fill/pack-admit）；
  NEAR_GROUP    无决定行、包字属形近字组 → 交文意判（GM3），不直接落（有 AI 决定行的已经过文意判，走 AI_DECISION）；
  PENDING       包未放行 → 挂待审，不落；
  JIAZHU_REGION 书文是单格 □，包里是 a/b 夹注半格 → 需整区重排（fix_jiazhu_region），不走点名落字。
用法：python -m guji_manager.ops.lacuna_fill_plan --ws <ws> --vol <册> --book-root <.../default> --products <产物根>/<ws> --out plan.tsv
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import time
from pathlib import Path

from .jiazhu_placeholder import scan_vol


def _near_chars():
    from .._cv import near_registry_mod as m
    s = set()
    for g in m.load().groups.values():
        s |= set(g.chars)
    return s


def _decisions(ws, vol, us):
    from .. import char_track as ct
    dec = collections.defaultdict(list)
    us = sorted(us)
    for i in range(0, len(us), 40):
        ch = us[i:i + 40]
        from ..volkey import spellings              # 册名写法不一（01／001）的旧行也算这册（12-28）
        _bk = spellings(vol)
        rows = ct._http_query(f"SELECT * FROM text_decision WHERE ws=? AND book IN ({','.join('?' * len(_bk))}) AND u IN ({','.join('?'*len(ch))})",
                              [ws, *_bk] + ch)
        for x in rows:
            dec[x[4]].append(x)
        time.sleep(0.2)
    return dec


def _pack_cell_records(pack_vol_dir, pages):
    """取命中页的 char_decide 原始格记录：{(页, '列:行'): rec}，给 `pair_clf_gate.unaccepted` 用。"""
    out = {}
    from ..products_io import decide_page_dir, layer as _layer
    for pg in pages:
        f = decide_page_dir(pack_vol_dir, None, f"p{pg:04d}") / f"p{pg:04d}.json"
        if not f.exists():
            continue
        for c in (_layer(json.load(open(f, encoding="utf-8"))) or {}).get("columns") or []:
            for x in c.get("chars") or []:
                parts = str(x.get("id") or "").split(":", 2)
                if len(parts) == 3:
                    out[(pg, parts[2])] = x
    return out


def build(ws, vol, char_json, pack_vol_dir):
    from ..pair_clf_gate import unaccepted as unaccepted_pair_clf
    total, hits, _ = scan_vol(char_json, pack_vol_dir)
    near = _near_chars()
    by_cell = collections.defaultdict(list)
    for pg, col, row, k, ch, adm, u in hits:
        by_cell[(pg, col, row, u)].append((k, ch, adm))
    recs = _pack_cell_records(pack_vol_dir, {c[0] for c in by_cell})
    dec = _decisions(ws, vol, {c[3] for c in by_cell})
    out = []
    for (pg, col, row, u), cands in sorted(by_cell.items()):
        a_or_b = [c for c in cands if re.search(r"[ab]$", c[0])]
        L = sorted(dec.get(u, []), key=lambda t: t[16])
        last = L[-1] if L else None
        base = dict(vol=vol, page=pg, col=col, row=row, u=u, pack="".join(c[1] for c in cands), admit=int(all(c[2] for c in cands)))
        if a_or_b and not re.search(r"[ab]$", row):
            out.append({**base, "plan": "JIAZHU_REGION", "char": "", "level": "", "note": "单格 □ 对包 a/b 半格"})
            continue
        ch = cands[0][1]
        if last:
            lev, verb, sh = last[12], last[8], last[9]
            if lev != "ai":
                out.append({**base, "plan": "HUMAN", "char": sh or "", "level": lev, "note": f"{verb}"})
            elif verb != "confirm" or not sh:
                out.append({**base, "plan": "FIGURE", "char": sh or "", "level": lev, "note": f"{verb}"})
            elif sh == ch:
                out.append({**base, "plan": "AI_DECISION", "char": ch, "level": "ai", "note": last[15] or ""})
            else:
                out.append({**base, "plan": "CONFLICT", "char": sh, "level": "ai", "note": f"决定行{sh}≠包{ch}"})
            continue
        rec = recs.get((pg, f"{col}:{cands[0][0]}"))
        if not base["admit"]:
            out.append({**base, "plan": "PENDING", "char": ch, "level": "", "note": "包未放行"})
        elif rec is not None and unaccepted_pair_clf(rec, ws):
            out.append({**base, "plan": "PENDING", "char": ch, "level": "", "note": "pair_clf 未验收"})
        elif ch in near:
            out.append({**base, "plan": "NEAR_GROUP", "char": ch, "level": "ai", "note": "包放行，形近字组"})
        else:
            out.append({**base, "plan": "PACK_ADMIT", "char": ch, "level": "ai", "note": "包放行，无决定行"})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ws", required=True)
    ap.add_argument("--vol", required=True)
    ap.add_argument("--book-root", required=True)
    ap.add_argument("--products", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = build(a.ws, a.vol, Path(a.book_root) / f"{a.vol}.char.json", Path(a.products) / a.vol)
    cols = ["vol", "page", "col", "row", "u", "char", "level", "plan", "pack", "admit", "note"]
    with open(a.out, "w", encoding="utf-8") as f:
        f.write("\t".join(cols) + "\n")
        for r in rows:
            f.write("\t".join(str(r[c]) for c in cols) + "\n")
    print(a.vol, dict(collections.Counter(r["plan"] for r in rows)))


if __name__ == "__main__":
    main()
