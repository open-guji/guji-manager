#!/usr/bin/env python3
"""每日对一次「异体字形／磨损污渍」标记在票、决定事件、book-text 标注三处的数（GM4 12-25）。只读（fmt_land 干跑）。

- 票 → book-text：对每本书跑 fmt_land.run(apply=False)：glyph_added／glyph_removed 大于 0＝有票上的勾选没落进 book-text（或该撤没撤）→ 报警。
- 票 → 决定事件：中心库 text_decision 里 payload.approx／no_glyph_lib 的条数（人裁级）只列数，供对账看趋势（no_glyph_lib 按 channel 分「网站勾选(web_vote)」与「来源不明」（后者含机器默认，训练标签不排除），不当对不上）。
- 字形库：approx 例要读各书 glyph.db，本脚本不拉库；建库侧 glyphlib build 已排除 approx 例，此处不查。
退出码：0 一致；1 有对不上（正文打出各册）。用法：python3 scripts/glyph_mark_daily.py [书ID ...]（缺省九本）。
"""
from __future__ import annotations

import sys
from pathlib import Path

#: 已知待核（不报警、也不算一致）：书 → 说明。殿本 approx 1,414 条（事件库有、book-text 标注层没有）由拆字线核含义后再定补不补（12-25）。
KNOWN_PENDING = {"96mid1ogzk": "approx 约 1,414 条事件未进标注层，拆字线核含义中"}
DEFAULT_BOOKS = ["988g3f0wsu", "995ejelvk0", "96mid1ogzk", "988mhdsvsz", "98y6h42f41", "988g89tszv", "988g25ri0x", "988g44mdch", "99k3i35yww"]


def drift_lines(res: dict) -> list[str]:
    """fmt_land.run 的结果 → 对不上的行（票上有勾选没落、或该撤没撤）。"""
    out = []
    for vol, v in sorted((res.get("vols") or {}).items()):
        add, rem = int(v.get("glyph_added") or 0), int(v.get("glyph_removed") or 0)
        if add or rem:
            out.append(f"{res.get('book')} 册 {vol}：票上勾选未落 book-text {add} 条、该撤未撤 {rem} 条")
        if v.get("glyph_skipped"):
            out.append(f"{res.get('book')} 册 {vol}：{len(v['glyph_skipped'])} 条因故没落（样例 {v['glyph_skipped'][:2]}）")
    return out


def decision_counts(db, ws: str) -> dict:
    from guji_manager import land_web as LW
    rows = LW.q(db, "SELECT COALESCE(json_extract(extra,'$._ev.p.approx'),json_extract(extra,'$.approx')) a, "
                    "COALESCE(json_extract(extra,'$._ev.p.no_glyph_lib'),json_extract(extra,'$.no_glyph_lib')) n, "
                    "COALESCE(json_extract(extra,'$._ev.p.channel'),json_extract(extra,'$.channel')) ch, COUNT(*) c "
                    "FROM text_decision WHERE ws=? AND level='human' AND (json_extract(extra,'$._ev.p.approx') IS NOT NULL "
                    "OR json_extract(extra,'$._ev.p.no_glyph_lib') IS NOT NULL OR json_extract(extra,'$.approx') IS NOT NULL "
                    "OR json_extract(extra,'$.no_glyph_lib') IS NOT NULL) GROUP BY a,n,ch", [ws])
    return {"approx": sum(r["c"] for r in rows if r["a"] == 1), "no_glyph_lib_web": sum(r["c"] for r in rows if r["n"] == 1 and r["ch"] == "web_vote"),
            "no_glyph_lib_来源不明": sum(r["c"] for r in rows if r["n"] == 1 and r["ch"] != "web_vote")}


def main(argv=None) -> int:
    from guji_manager import fmt_land, land_web as LW
    books = list(argv if argv is not None else sys.argv[1:]) or DEFAULT_BOOKS
    bad: list[str] = []
    db = LW._d1()
    for b in books:
        try:
            res = fmt_land.run(b, apply=False, root=Path.home() / "glyph-daily")
        except Exception as e:  # noqa: BLE001
            bad.append(f"{b}：读票／对 book-text 失败 {type(e).__name__}: {str(e)[:120]}")
            continue
        lines = drift_lines(res)
        try:
            dc = decision_counts(db, b)
        except Exception as e:  # noqa: BLE001
            dc = {"err": str(e)[:80]}
        known = f"；已知待核：{KNOWN_PENDING[b]}" if b in KNOWN_PENDING else ""
        print(f"{b}：勾选票的条目 {res.get('glyph_votes', 0)}；决定事件 {dc}；对不上 {len(lines)}{known}")
        bad += lines
    for ln in bad:
        print("⚠", ln)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
