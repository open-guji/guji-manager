"""从原 AI 事件生成「重判」用的 cells.json（GM3 12-27，GM4 复核：老事件缺文意依据，只能重判，不改标签、不反推）。

用法::

    guji text wenyi-from-events --ws <库名> --cells 册u.tsv(两列：册 u，或带表头) --out cells.json

每格取该 u 最新的 level=ai confirm 事件：``cell``＝格键、``cand``＝原事件候选、``from_ev``＝原事件号，写成 ``wenyi-batch prep`` 吃的 cells.json。
之后照常 ``wenyi-batch prep → 两路盲判 → gate → finish``：finish 写出的新事件带 routes、model 和 ``from_ev``，过 ``release_write_guard.wenyi_evidence_problem``。
本命令**不写中心库**，也不碰原事件；只认中心库里真有的原事件，手写的格键、标签一律不收。
"""
from __future__ import annotations

import csv
import json
from pathlib import Path


def cells_from_events(ws: str, wanted: set[tuple[str, int]], rows_page=None, voided=None) -> tuple[list[dict], list[str]]:
    """wanted：{(册, u)}（册号带不带前导 0 都行）。→ (cells, 找不到原事件的格说明)。
    已作废的原事件（u_void 表里有效的事件号，``glyph_audit.voided_event_ids``；``voided`` 可注入）不当「原事件」：撤掉的字不会经重判写回去（GM4 12-27 复核）。
    中心库里真删的行 rows_page 本来就取不到。"""
    if voided is None:
        try:
            from .feedback.glyph_audit import voided_event_ids
            voided = voided_event_ids()
        except Exception:  # noqa: BLE001   读不到作废表按「没有」，同 voided_event_ids 自己的口径
            voided = frozenset()
    if rows_page is None:
        from .decisions_client import DecisionsClient
        rows_page = DecisionsClient().rows_page
    want = {((v.lstrip("0") or "0"), int(u)) for v, u in wanted}
    last: dict[tuple[str, int], dict] = {}
    seq = 0
    while True:
        rs, n, more = rows_page(ws, since_seq=seq, level="ai", limit=5000)
        for r in rs:
            if r.get("kind") != "confirm" or r.get("u") is None or len(str(r.get("value") or "")) != 1 or str(r.get("id")) in voided:
                continue
            k = ((str(r["cell_key"]).split(":")[0].lstrip("0") or "0"), int(r["u"]))
            if k in want and (k not in last or (str(r.get("ts")), int(r.get("seq") or 0)) > (str(last[k].get("ts")), int(last[k].get("seq") or 0))):
                last[k] = r
        if not more or not rs:
            break
        seq = n
    cells, miss = [], []
    for (v, u) in sorted(want):
        r = last.get((v, u))
        if not r:
            miss.append(f"册{v} u{u}：中心库没有 AI 级 confirm 事件，不生成")
            continue
        ex = r.get("extra") or {}
        if isinstance(ex, str):
            try:
                ex = json.loads(ex)
            except ValueError:
                ex = {}
        pj = {**{k: x for k, x in ex.items() if k != "_ev"}, **(((ex.get("_ev") or {}).get("p")) or {})}
        key = str(r["cell_key"])
        cells.append({"cell": key, "vol": key.split(":")[0], "u": int(u), "cand": pj.get("cand") or "", "machine": pj.get("machine") or "",
                      "ref": pj.get("ref") or "", "from_ev": str(r.get("id") or r.get("event_id") or r.get("evt") or f"{ws}:{r.get('seq')}")})
    return cells, miss


def main(a) -> int:
    p = Path(a.cells)
    with p.open(encoding="utf-8") as fh:
        rd = [row for row in csv.reader(fh, delimiter="\t") if row]
    if rd and not rd[0][1].strip().lstrip("-").isdigit():
        rd = rd[1:]
    wanted = {(row[0].strip(), int(row[1])) for row in rd}
    try:                                   # 作废表是本机文件，可能没刷新：打出它的最新修改时间，让人判断要不要先 decision pull（中心库的行是现读的，真删的取不到）
        import datetime as _dt
        from ._cv import feedback_root
        _fs = list((Path(feedback_root()) / "lists" / "u_void").glob("*.jsonl"))
        _m = max((f.stat().st_mtime for f in _fs), default=None)
        print("作废表（本机 u_void）最新修改：" + (_dt.datetime.fromtimestamp(_m).strftime("%m-%d %H:%M") if _m else "无文件")
              + "；撤销是真删时中心库已取不到那行，u_void 只管只追加作废行的老写法。")
    except Exception:  # noqa: BLE001
        pass
    cells, miss = cells_from_events(a.ws, wanted)
    Path(a.out).write_text(json.dumps(cells, ensure_ascii=False), encoding="utf-8")
    print(f"原事件 {len(cells)} 格 → {a.out}；找不到 {len(miss)} 格")
    for m in miss[:20]:
        print("  ·", m)
    return 0


def add_parser(sub) -> None:
    pp = sub.add_parser("wenyi-from-events", help="从原 AI 事件生成重判用 cells.json（带 from_ev；不写库；之后走 wenyi-batch prep/gate/finish）")
    pp.add_argument("--ws", required=True, help="中心库名（如 988g89tszv）")
    pp.add_argument("--cells", required=True, help="册、u 两列的 tsv")
    pp.add_argument("--out", required=True)


def _cmd(a) -> None:
    import sys
    sys.exit(main(a))


COMMANDS = {"wenyi-from-events": (add_parser, _cmd)}
