"""换包干跑：旧书文有字、新包切分层有格、却被排除名单排掉没有字的，单列拦下待核（GM2 12-24，CV2 三史归因）。

起因：三国志 15 册等 62 列（372 条）每卷首叶右起第 1 列的大字题「欽定四庫全書」，被 12-14 的 banxin2 规则（列开头匹配版心题）
当版心写进 crop_exclusions，新包 char_decide 里 ``admit=False doubts=[excluded] evidence.excluded=pipeline:not_text``、不出字；
切分层（row_segment／cell_shrink）这些格都在，col_leak 监控与「正文字被删」都只看到「格没了」，看不出是排除名单排的。

做法：读新包的 char_decide（``excluded`` 且 evidence.excluded 以 ``pipeline`` 开头，人排的 ``human:`` 不算），
对旧书文每个有真字的格，若新包里同格号的格被排掉，且这个旧格在对照表里是「删」或新字是空／□，就是命中，按（页，列）汇总（按格号对，不比坐标）。
放行：``--waive swap_excluded_ok="页:列=理由;…"``（理由必填，点名页列），记日志；没取到包的产物目录不查，notes 里说明。
"""
from __future__ import annotations
from .. import waive as _waive

import json
import os
import sys
from pathlib import Path

_NOT_TEXT = set("□〓▣ 　")


def load_excluded(products: Path) -> dict[str, str]:
    """{格号 页:列:序（不带册前缀）: 规则}：新包里被 pipeline 排除名单排掉（admit=False、doubts 含 excluded、evidence.excluded 以 pipeline 开头）的格。
    按格号对旧书文，不比坐标：包里的页坐标和书文 cord 不是同一坐标系（包是切分原图坐标，cord 是导出后的），但格号编法一致。"""
    cd = Path(products) / "char_decide"
    if not cd.is_dir():
        return {}
    out: dict[str, str] = {}
    for f in sorted(cd.glob("p*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        d = next((v for v in [d, *d.values()] if isinstance(v, dict) and "columns" in v), {})
        for col in d.get("columns") or []:
            for ch in col.get("chars") or []:
                why = str((ch.get("evidence") or {}).get("excluded") or "")
                if "excluded" in (ch.get("doubts") or []) and not ch.get("admit") and why.startswith(("pipeline", "human")):
                    out[":".join(str(ch.get("id", "")).split(":")[-3:])] = why
    return out


def excluded_lost(rows: list[dict], excluded: dict[str, str]) -> dict[tuple[int, int], dict]:
    """{(页, 列): {"cells": [旧格号…], "chars": 字串, "why": {规则…}}}。rows＝对照表（old, oc, nc, kind）：旧格有真字、
    新包里同格号被排除名单排了，且旧格在对照表里是「删」或新字是空／□。"""
    out: dict[tuple[int, int], dict] = {}
    for r in rows:
        a, oc = r.get("old"), r.get("oc") or ""
        if not a or not oc or all(ch in _NOT_TEXT for ch in oc):
            continue
        nc = r.get("nc") or ""
        if not (r.get("kind") == "删" or all(ch in _NOT_TEXT for ch in nc)):
            continue
        base = a.rstrip("ab")
        why = excluded.get(a) or excluded.get(base) or excluded.get(r.get("new") or "-")
        if not why:
            continue
        try:
            pg, col = (int(x) for x in a.split(":")[:2])
        except ValueError:
            continue
        g = out.setdefault((pg, col), {"cells": [], "chars": "", "why": set()})
        g["cells"].append(a)
        g["chars"] += oc
        g["why"].add(why)
    return out


def waivers() -> dict[str, str]:
    out = {}
    for part in _waive.reason("swap_excluded_ok").split(";"):
        k, _, why = part.partition("=")
        if k.strip() and why.strip():
            out[k.strip()] = why.strip()
    return out


def summarize(groups: dict) -> tuple[list[str], list[str], list[str]]:
    """→（要拦的清单项, 放行的说明, 人点排除的提示）。pipeline 排除的拦（可点名「页:列」放行）；人点的排除（evidence.excluded 以 human 开头，
    如史記／全唐文「无法识别／破损」）旧书文有字的单列提示、不拦：它们是人定的，但重跑后这些格不出字（SJ 12-24 问），换包会丢字，请书线核。"""
    wv = waivers()
    bad, ok, human = [], [], []
    for (pg, col), g in sorted(groups.items()):
        item = f"{pg}:{col} 列 {len(g['cells'])} 格「{g['chars'][:12]}」（{'、'.join(sorted(g['why']))}）"
        if all(w.startswith("human") for w in g["why"]):
            human.append(item)
            continue
        k = f"{pg}:{col}"
        if k in wv:
            ok.append(f"{item}＝{wv[k]}")
            print(f"ⓘ 排除名单检查放行 {k}（理由：{wv[k]}）", file=sys.stderr)
        else:
            bad.append(item)
    return bad, ok, human
