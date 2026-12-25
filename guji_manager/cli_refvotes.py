"""`guji refvotes`：参校本复核页点选 → 人裁事件 jsonl（史記 12-03 流程，GM4 命令化）。

    guji refvotes <读回目录> --items <page_items.json> --batch H-<人>-<MMDD>-ref2 [--books-dir <册yaml目录>]
                  [--by sheldon] [--out <事件.jsonl>] [--dry-run]

读回目录是审阅页（artifact db 集合 review_ref2）读回的 `*.json`，每份 `{id, at, u, v, book, wiki}`；
`--items` 是出页时的 `page_items.json`（`id → {cell: "<册> <页>:<列>:<位>"}`）。

- `v=wiki`／`v=book`：confirm，shape＝选中的字（level=human、by、channel=console 三字段齐）。
- 其余（unclear／other＝看不清、别的字）：confirm `v=skip`＋`retract`，放回待审让网站重判。
- 同一格多次点选只取最晚一次。
- 换过图源的册（册 yaml 有 source_rev）锚里带 `source_rev`，否则中心库页表 rev 闸拒收；
  册 yaml 取不到时，给 `--books-dir` 读 `<册>.yaml`，仍取不到就停（不静默漏带）。
- payload 不写 source（事件来源由批名与 label_origin 表达）。
- 只写文件，不推库；`--dry-run` 只报数与逐类计数、不写。推库另跑
  `guji db push --dry-run --only <文件>` 看 voids，再推，`db status` 看 unpushed 为空。
"""
from __future__ import annotations

import glob
import json
import sys
import re
from pathlib import Path

VOTE_FIX = ("wiki", "book")             # 选定一个字
VOTE_BACK = ("unclear", "other")        # 放回待审


def _src_rev(vol: str, books_dir: str | None, cache: dict):
    if vol in cache:
        return cache[vol]
    rev = None
    if books_dir:
        p = Path(books_dir) / f"{vol}.yaml"
        if not p.exists():
            raise SystemExit(f"--books-dir 下没有 {p.name}，无法确认 {vol} 是否换过图源")
        m = re.search(r"^source_rev:\s*(\d+)", p.read_text(encoding="utf-8"), re.M)
        rev = int(m.group(1)) if m else None
    else:
        from ._cv import load_book
        try:
            rev = getattr(load_book(vol), "source_rev", None)
        except Exception as e:  # noqa: BLE001
            raise SystemExit(f"读不到册 {vol} 的 yaml（{e}）：给 --books-dir 指到册 yaml 目录") from e
    cache[vol] = int(rev) if rev else None
    return cache[vol]


def build_events(votes: list[dict], items: dict, batch: str, by: str, books_dir: str | None = None) -> list[dict]:
    latest: dict[str, dict] = {}
    for d in sorted(votes, key=lambda d: d["at"]):
        latest[d["id"]] = d
    cache: dict = {}
    ev = []
    for n, d in enumerate(sorted(latest.values(), key=lambda d: d["at"]), 1):
        if d["id"] not in items:
            raise SystemExit(f"点选 {d['id']} 不在 --items 里（页和读回不是同一版？）")
        if d["v"] not in VOTE_FIX + VOTE_BACK:
            raise SystemExit(f"点选 {d['id']} 的 v={d['v']!r} 不认识（只认 {VOTE_FIX + VOTE_BACK}）")
        if not d.get("u"):
            raise SystemExit(f"点选 {d['id']} 没有 u（字格永久号），不写（无 u 的人裁绑不上）")
        vol = d["id"].split("_")[0]
        page, col, slot_s = items[d["id"]]["cell"].split(" ")[1].split(":")
        slot = int(re.match(r"\d+", slot_s).group())
        ts = d["at"][:19] + "Z"
        anchor = {"u": d["u"]}
        rev = _src_rev(vol, books_dir, cache)
        if rev:
            anchor["source_rev"] = rev
        tgt = {"step": "char_decide", "unit": "cell", "key": f"{vol}:{page}:{col}:{slot_s}", "book": vol,
               "page": int(page), "col": int(col), "slot": slot, "anchor": anchor}
        base = {"level": "human", "by": by, "channel": "console",
                "label_origin": f"用户 {ts} 在参校本复核页点选（书文 {d['book']}／参校 {d['wiki']}）"}
        if d["v"] in VOTE_FIX:
            pl = {**base, "v": "confirm", "shape": d["wiki"] if d["v"] == "wiki" else d["book"],
                  "note": "参校本二遍对比看图定字"}
        else:
            pl = {**base, "v": "skip", "retract": True, "pending_reason": "unknown", "note": "看不清／别字：放回待审"}
        ev.append({"id": f"evt_{batch}_{n:06d}", "ts": ts, "batch": batch, "seq": n, "actor": "user",
                   "kind": "confirm", "target": tgt, "payload": pl, "source_format": None, "reviewer": by})
    return ev


def _none_gate(ev, ws) -> None:
    """收完票查「都不是／看不清」有没有放回待审（GM4 12-25）：漏挂或读不到书文就非零退出（写库已完成）。"""
    from .ops.none_vote_gate import gate_events
    rc = gate_events(ev, ws=ws, label="refvotes")
    if rc:
        raise SystemExit(rc)


def cmd_refvotes(args) -> None:
    files = sorted(glob.glob(str(Path(args.votes_dir) / "*.json")))
    if not files:
        raise SystemExit(f"{args.votes_dir} 下没有 *.json 点选")
    votes = [json.loads(Path(f).read_text(encoding="utf-8")) for f in files]
    items = {i["id"]: i for i in json.loads(Path(args.items).read_text(encoding="utf-8"))}
    ev = build_events(votes, items, args.batch, args.by, args.books_dir)
    if getattr(args, "products", None):
        from .ruling_anchor import stamp_page_sha
        got, miss = stamp_page_sha(ev, args.products)
        print(f"页状态戳 anchor.page_sha：补 {got} 条，没补上 {miss} 条（老 cv 或产物缺失，照旧不带）")
    elif ev:
        print("（没给 --products：事件里没有页状态戳 anchor.page_sha，盖 u 时按现行账取；换包后易盖错格，请带 --products <产物根>）", file=sys.stderr)
    n_fix = sum(1 for e in ev if e["payload"]["v"] == "confirm")
    n_rev = sum(1 for e in ev if "source_rev" in e["target"]["anchor"])
    print(f"读到 {len(votes)} 份点选，去重后 {len(ev)} 格：定字 confirm {n_fix}、放回待审 skip+retract {len(ev) - n_fix}；"
          f"带 source_rev {n_rev}")
    if args.dry_run:
        print("--dry-run：不写文件")
        return
    if getattr(args, "ws", None):
        from .decisions_sync import submit_events
        print("已交 text_decision：", submit_events(args.ws, ev, by=args.by))
        _none_gate(ev, args.ws)
        return
    if not args.out:
        raise SystemExit("要 --out <事件.jsonl>（或先 --dry-run 看数）")
    from .decisions_sync import refuse_events_path
    refuse_events_path(args.out)
    Path(args.out).write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in ev) + "\n", encoding="utf-8")
    print(f"已写 {args.out}；推库前：guji db push --dry-run --only <文件> 看 voids")
    _none_gate(ev, getattr(args, "ws", None))


def add_parser(sub) -> None:
    p = sub.add_parser("refvotes", help="参校本复核页点选 → 人裁事件 jsonl（只写文件；--dry-run 只报数）")
    p.add_argument("votes_dir", help="审阅页读回的点选目录（*.json）")
    p.add_argument("--items", required=True, help="出页时的 page_items.json")
    p.add_argument("--batch", required=True, help="批名，如 H-sheldon-1203-ref2")
    p.add_argument("--by", default="sheldon", help="裁决人（缺省 sheldon）")
    p.add_argument("--books-dir", default=None, help="册 yaml 目录（缺省经 cv load_book 取）")
    p.add_argument("--out", default=None, help="事件 jsonl 输出路径（不能放 feedback/events/ 下）")
    p.add_argument("--ws", default=None, help="工作区 id：直接交 text_decision（单字人裁不再写 events，不用 --out）")
    p.add_argument("--products", default=None, help="本批用的产物根：给了就在每条事件 anchor 写 page_sha（页状态戳）")
    p.add_argument("--dry-run", action="store_true", help="只报数，不写文件")


COMMANDS = {"refvotes": (add_parser, cmd_refvotes)}
