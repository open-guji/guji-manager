"""`guji pick2`：ref_ocr_diff 二选一卡（GUJI-786，Sheldon 12-10）的数据文件与收票。

    guji pick2 build <清单.tsv> --book <书> --out <桶.json> [--boxes <key→框.json>]
    guji pick2 votes <票目录或票.json> --batch H-<人>-<MMDD>-pick2 [--by <人>] --out <事件.jsonl> [--dry-run]

build：清单列 key(册:页:列:格)、u、册、类别、参校字、机器字、机器分、卡片组；输出网站读的
``proof/<书>/pick2/<桶>.json``（每条 {book, vol, a, u, ref_c, ch_c, cat, pair, crop?}）。**不输出机器分**。
``--boxes`` 给 key→{"box":[x0,y0,x1,y1],"canvasWidth":W,"a":页键}（从产物 cord 取），缺的格 crop 为空并报数。
排序：类别 → 字对。

votes：票 {book, vol, a, u, choice(ref|char|other|split|unclear), char?, ref_c, ch_c, order?, at, by?}，同一格取最晚一票。
- ref／char：confirm，shape＝参校字／机器字（level=human、by、channel=web_vote）。
- other（都不是）：带 char 的 confirm shape＝输入字；没输入字按看不清处理。
- split／unclear：skip＋retract，放回待审（切分有问题只记一票，不在这里改框）。
事件 payload 记 ``pick2: true``、order，使放行闸不把它当 B 档独立证据（规则文档第 19 节）。只写文件，不推库。
"""
from __future__ import annotations

import csv
import glob
import json
import sys
import re
from pathlib import Path

from .voter import is_member, is_reader_anon, vote_reviewer, voter_by

CHOICES = ("ref", "char", "other", "split", "unclear")
CAT_ORDER = {"dis": 0, "sim": 1, "rare": 2, "var": 3}


def build_cards(rows: list[dict], book: str, boxes: dict | None = None) -> tuple[list[dict], int]:
    boxes = boxes or {}
    out, nobox = [], 0
    for r in rows:
        key = r["key"]
        vol, page, col, slot = key.split(":")
        c = {"book": book, "vol": vol, "key": key, "a": f"{page}:{col}:{slot}", "u": int(r["u"]),
             "ref_c": r["参校字"], "ch_c": r["机器字"], "cat": r["cat"], "pair": r["pair"]}
        b = boxes.get(key)
        if b:
            c["crop"] = {"box": b["box"], "canvasWidth": b["canvasWidth"]}
            if b.get("a"):
                c["a"] = b["a"]
        else:
            nobox += 1
        out.append(c)
    out.sort(key=lambda c: (CAT_ORDER.get(c["cat"], 9), c["pair"], c["vol"], c["a"]))
    return out, nobox


def read_list(path: str) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        rows = []
        for r in rd:
            cat = next((v for k, v in r.items() if k.startswith("类别")), "")
            pair = next((v for k, v in r.items() if k.startswith("卡片组")), "")
            rows.append({"key": r["key"], "u": r["u"], "参校字": r["参校字"], "机器字": r["机器字"], "cat": cat, "pair": pair})
    return rows


def _src_rev(vol, books_dir, cache):
    from .cli_refvotes import _src_rev as f
    return f(vol, books_dir, cache)


def build_events(votes: list[dict], batch: str, by: str, books_dir: str | None = None) -> list[dict]:
    latest: dict[tuple, dict] = {}
    for d in sorted(votes, key=lambda d: d["at"]):
        if d.get("choice") not in CHOICES:
            raise SystemExit(f"票 {d.get('vol')}:{d.get('a')} 的 choice={d.get('choice')!r} 不认识（只认 {CHOICES}）")
        if not d.get("u"):
            raise SystemExit(f"票 {d.get('vol')}:{d.get('a')} 没有 u，不写（无 u 的人裁绑不上）")
        latest[(d["vol"], d["a"], d["u"])] = d
    cache: dict = {}
    ev = []
    for n, d in enumerate(sorted(latest.values(), key=lambda d: d["at"]), 1):
        vol, a = d["vol"], d["a"]
        page, col, slot_s = a.split(":")
        slot = int(re.match(r"\d+", slot_s).group())
        ts = d["at"][:19] + "Z"
        anchor = {"u": d["u"]}
        rev = _src_rev(vol, books_dir, cache)
        if rev:
            anchor["source_rev"] = rev
        tgt = {"step": "char_decide", "unit": "cell", "key": f"{vol}:{page}:{col}:{slot_s}", "book": vol,
               "page": int(page), "col": int(col), "slot": slot, "anchor": anchor}
        raw = str(d.get("by") or "")
        voter = {"voter": raw}
        who = voter_by(voter) if raw and (is_member(raw) or is_reader_anon(voter)) else (raw or by)
        base = {"level": "reader" if is_reader_anon(voter) else "human", "by": who, "channel": "web_vote", "pick2": True, "order": d.get("order"),
                "label_origin": f"{who} {ts} 在二选一卡点选（参校 {d.get('ref_c')}／机器 {d.get('ch_c')}）"}
        ch = d["choice"]
        shape = {"ref": d.get("ref_c"), "char": d.get("ch_c"), "other": d.get("char")}.get(ch)
        if shape:
            pl = {**base, "v": "confirm", "shape": shape, "note": "二选一卡看图定字"}
        else:
            pl = {**base, "v": "skip", "retract": True, "pending_reason": "unknown",
                  "note": "二选一卡：切分有问题／看不清，放回待审" if ch in ("split", "unclear") else "二选一卡：都不是但没填字，放回待审"}
        ev.append({"id": f"evt_{batch}_{n:06d}", "ts": ts, "batch": batch, "seq": n, "actor": "user",
                   "kind": "confirm", "target": tgt, "payload": pl, "source_format": None, "reviewer": vote_reviewer(who, by)})
    return ev


def inbox_votes(book: str, fetch=None) -> list[dict]:
    """读中心库网站收件箱里 ref_ocr_diff 二选一票（value.kind=pick2；Worker 存 kind=cellreview 或 kind=pick2 都认；某 kind 没有时当 0 票）。
    返回票 {vol,a,u,choice,char,ref_c,ch_c,order,at,by}。"""
    from .feedback import web_inbox as WI
    fetch = fetch or WI.fetch
    rows = []
    for kind in ("pick2", "cellreview"):
        try:
            r, _ = fetch(kind, book)
        except SystemExit as e:
            if "HTTP 400" in str(e):
                continue
            raise
        rows += r
    out = []
    for r in WI.live_rows(rows):
        v = r.get("value") or {}
        if v.get("kind") != "pick2" and not str(r["key"]).startswith("pick2:"):
            continue
        if str(v.get("book") or book) != str(book):
            continue
        out.append({"vol": str(v.get("vol") or "").zfill(3), "a": v.get("a"), "u": v.get("u"), "choice": v.get("choice"),
                    "char": v.get("char"), "ref_c": v.get("ref_c"), "ch_c": v.get("ch_c"), "order": v.get("order"),
                    "at": str(v.get("ts") or v.get("at") or ""), "by": v.get("voter")})
    return out


def _none_gate(ev, ws) -> None:
    """收完票查「都不是／看不清」有没有放回待审（GM4 12-25）：漏挂或读不到书文就非零退出（写库已完成）。"""
    from .ops.none_vote_gate import gate_events
    rc = gate_events(ev, ws=ws, label="pick2")
    if rc:
        raise SystemExit(rc)


def cmd_pick2(args) -> None:
    if args.sub == "build":
        rows = read_list(args.list)
        boxes = json.loads(Path(args.boxes).read_text(encoding="utf-8")) if args.boxes else None
        cards, nobox = build_cards(rows, args.book, boxes)
        Path(args.out).write_text(json.dumps(cards, ensure_ascii=False), encoding="utf-8")
        print(f"写 {args.out}：{len(cards)} 张卡，缺框 {nobox}（缺框的卡网站无法截图，须补 --boxes）")
        return
    votes = []
    if args.from_inbox:
        if not args.book:
            raise SystemExit("--from-inbox 要 --book <网站书 id>")
        votes = inbox_votes(args.book)
    else:
        if not args.votes:
            raise SystemExit("给票目录／票文件，或 --from-inbox --book <书>")
        p = Path(args.votes)
        for f in (sorted(glob.glob(str(p / "*.json"))) if p.is_dir() else [str(p)]):
            d = json.loads(Path(f).read_text(encoding="utf-8"))
            votes.extend(d if isinstance(d, list) else [d])
    if not votes:
        print("没有 pick2 票")
        return
    ev = build_events(votes, args.batch, args.by, args.books_dir)
    if getattr(args, "products", None):
        from .ruling_anchor import stamp_page_sha
        got, miss = stamp_page_sha(ev, args.products)
        print(f"页状态戳 anchor.page_sha：补 {got} 条，没补上 {miss} 条（老 cv 或产物缺失，照旧不带）")
    elif ev:
        print("（没给 --products：事件里没有页状态戳 anchor.page_sha，盖 u 时按现行账取；换包后易盖错格，请带 --products <产物根>）", file=sys.stderr)
    n_fix = sum(1 for e in ev if e["payload"]["v"] == "confirm")
    print(f"读到 {len(votes)} 票，去重后 {len(ev)} 格：定字 confirm {n_fix}、放回待审 {len(ev) - n_fix}")
    if args.dry_run:
        print("--dry-run：不写文件")
        return
    if getattr(args, "ws", None):
        from .decisions_sync import submit_events
        print("已交 text_decision：", submit_events(args.ws, ev, by=args.by))
        _none_gate(ev, args.ws)
        return
    if not args.out:
        raise SystemExit("要 --out <事件.jsonl>（或先 --dry-run）")
    from .decisions_sync import refuse_events_path
    refuse_events_path(args.out)
    Path(args.out).write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in ev) + "\n", encoding="utf-8")
    print(f"已写 {args.out}；推库前：guji db push --dry-run --only <文件> 看 voids")
    _none_gate(ev, getattr(args, "ws", None))


def add_parser(sub) -> None:
    p = sub.add_parser("pick2", help="ref_ocr_diff 二选一卡：build 出数据文件／votes 票转人裁事件")
    s = p.add_subparsers(dest="sub", required=True)
    b = s.add_parser("build")
    b.add_argument("list", help="二选一卡清单 tsv")
    b.add_argument("--book", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--boxes", default=None, help="key→{box,canvasWidth,a} 的 json")
    v = s.add_parser("votes")
    v.add_argument("votes", nargs="?", default=None, help="票目录或单个票 json（list 或单票）；或用 --from-inbox")
    v.add_argument("--from-inbox", action="store_true", help="读中心库网站收件箱（令牌 GUJI_DATA_TOKEN 等）")
    v.add_argument("--book", default=None, help="--from-inbox 的网站书 id，如 995ejelvk0")
    v.add_argument("--batch", required=True)
    v.add_argument("--by", default="web")
    v.add_argument("--books-dir", default=None)
    v.add_argument("--out", default=None)
    v.add_argument("--ws", default=None, help="工作区 id：直接交 text_decision（单字人裁不再写 events，不用 --out）")
    v.add_argument("--products", default=None, help="本批用的产物根：给了就在每条事件 anchor 写 page_sha（页状态戳）")
    v.add_argument("--dry-run", action="store_true")


COMMANDS = {"pick2": (add_parser, cmd_pick2)}
