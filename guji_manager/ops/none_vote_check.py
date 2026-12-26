"""点选页「都不是／看不清」漏挂检查（只读；12-25 CV0 代 A20 要求，GM4 在收票后调，漏挂>0 报警）。

漏洞：pick2（二选一卡）、refvotes（参校复核页）、decision from-artifact（整簇页）收票时，用户点「都不是／看不清／切分有问题」
只写 skip＋retract（或根本没写），注释说「放回待审」，但不开卡——书文还是被否的字、又没有开着的待审卡，这格就没人再看了。

输入（二选一，可同给）：
- ``--events <事件.jsonl>``：pick2／refvotes 的 build_events 输出（payload v=skip 且 retract 的才算；被否字取自 label_origin 里的「参校 X／机器 Y」「书文 X／参校 Y」）。
- ``--tsv <点选表.tsv>``：列（表头按名认，多余列忽略）：册 或 「册:页:列:格」、页:列:格、u、点选（都不是…／看不清…／切分…）、
  被否字（一串字；整簇页填页上展示的全部候选字）或 现字在本族（是＝书文现字就是被否的）、ws（可无，用 ``--ws``）、点选时间 ts（可无）。
逐格查：书文该 (册,u) 现字（book-text 检出）、pending_live 有没有开着的卡（按 u、无 u 的卡按格址）、有没有点选之后的人裁／读者票字。
类别：``漏挂``（都不是，书文仍是被否字，无卡无后续人裁）、``漏挂-看不清``（看不清／切分，书文有字非 □，无卡无后续人裁）；
其余不报警：``已挂待审``、``后来有人裁``（点选时间比人裁早）、``时间不明（有人裁，点选时间缺）``（单列要人查时间）、``书文空／□``、``书文已换字，没挂``（都不是，书文现字已不是被否字：单列、不算漏）、``读不到书文／没有该 u``。
``--open --apply`` 对漏挂格调 ``land_web.reopen_cards`` 开卡并读回（带 u、候选；默认只列不开）。退出码：0 没有漏挂，3 有漏挂（供报警）。"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import re
import sys
from pathlib import Path

COLS = ("ws", "册", "格", "u", "点选", "被否字", "书文现字", "类别", "现址格")
_NONE = ("都不是", "other", "none")
_BAD = ("看不清", "unclear", "split", "切分")
_BLANK = {"", "□", "〼", None}


def _vn(v) -> str:
    return str(v or "").strip().lstrip("0") or "0"


def _rejected_from_label(label: str) -> str:
    m = re.search(r"参校\s*(\S+?)／机器\s*(\S+?)[）)]", label or "") or re.search(r"书文\s*(\S+?)／参校\s*(\S+?)[）)]", label or "")
    return "".join(m.groups()) if m else ""


def votes_from_events(path: str) -> list[dict]:
    out = []
    for ln in open(path, encoding="utf-8"):
        if not ln.strip():
            continue
        e = json.loads(ln)
        pl = e.get("payload") or {}
        if pl.get("v") != "skip" or not pl.get("retract"):
            continue
        t = e.get("target") or {}
        key = str(t.get("key") or "")
        parts = key.split(":")
        if len(parts) != 4 or not isinstance((t.get("anchor") or {}).get("u"), int):
            continue
        note = str(pl.get("note") or "")
        kind = "都不是" if "都不是" in note or "别字" in note else "看不清"
        out.append({"ws": e.get("ws") or "", "vol": parts[0], "cell": ":".join(parts[1:]), "u": t["anchor"]["u"], "choice": kind,
                    "rejected": _rejected_from_label(str(pl.get("label_origin") or "")), "ts": str(e.get("ts") or "")})
    return out


def votes_from_tsv(path: str) -> list[dict]:
    rd = csv.DictReader(open(path, encoding="utf-8"), delimiter="\t")
    out = []
    for r in rd:
        full = (r.get("册:页:列:格") or "").strip()
        if full and full.count(":") == 3:
            vol, cell = full.split(":", 1)
        else:
            vol, cell = (r.get("册") or "").strip(), (r.get("页:列:格") or r.get("格") or "").strip()
        try:
            u = int(r.get("u") or r.get("U") or "")
        except ValueError:
            continue
        choice = (r.get("点选") or r.get("点了") or "").strip()
        rej = (r.get("被否字") or "").strip()
        if not rej and (r.get("现字在本族") or "").strip() == "是":
            rej = "*现字"                     # 整簇页：书文现字就在被否的本族里
        elif not rej and (r.get("现字在本族") or "").strip() == "否":
            rej = "*已换"                     # 书文现字已不在本族里
        out.append({"ws": (r.get("ws") or "").strip(), "vol": vol, "cell": cell, "u": u, "choice": choice, "rejected": rej,
                    "ts": (r.get("ts") or r.get("点选时间") or "").strip()})
    return out


def classify(v: dict, book_char, has_card: bool, later_human: bool, found: bool) -> str:
    if not found:
        return "读不到书文／没有该 u"
    if later_human == "?":
        return "时间不明（有人裁，点选时间缺）"
    if later_human:
        return "后来有人裁"
    if has_card:
        return "已挂待审"
    if book_char in _BLANK:
        return "书文空／□"
    none_vote = any(k in v["choice"] for k in _NONE)
    if none_vote:
        rej = v.get("rejected") or ""
        if rej == "*已换":
            return "书文已换字，没挂"
        if rej == "*现字" or not rej or book_char in rej:
            return "漏挂"
        return "书文已换字，没挂"
    return "漏挂-看不清"


def _book_chars(root: str, ws: str, vol: str) -> dict[int, tuple[str, str]] | None:
    from ..uid.adopt import bt_cells
    for f in glob.glob(f"{root}/Book/*/*/*/{ws}/default/*.char.json"):
        stem = Path(f).name[:-len(".char.json")]
        if _vn(stem) == _vn(vol):
            cells, _, _ = bt_cells(json.load(open(f, encoding="utf-8")))
            return {u: (a, c) for d in cells.values() for a, (u, c) in d.items()}
    return None


def _later_human(db, ws: str, votes: list[dict]) -> dict[tuple[str, int], str]:
    """点选之后有人裁／读者票的字（value 非空、level human／reader）：{(册, u): ts}。没有点选时间时返回人裁时间，由调用方标「时间不明」。"""
    from ..land_web import chunks, q
    out: dict = {}
    us = sorted({v["u"] for v in votes})
    for ch in chunks(us, 200):
        for r in q(db, "SELECT u, cell_key, level, value, ts FROM text_decision WHERE ws = ? AND level IN ('human','reader') AND value != '' "
                       "AND u IN (SELECT value FROM json_each(?))", [ws, json.dumps(ch)]):
            vol = _vn(str(r["cell_key"] or "").split(":")[0])
            out[(vol, int(r["u"]))] = max(out.get((vol, int(r["u"])), ""), str(r["ts"] or ""))
    return out


def check(ws: str, votes: list[dict], root: str, db=None, no_cards: bool = False) -> list[tuple]:
    from ..land_web import _d1, _cell_norm, open_cards
    db = db or _d1()
    votes = [v for v in votes if not v.get("ws") or v["ws"] == ws]
    cards = {} if no_cards else open_cards(db, ws, [v["u"] for v in votes], [(v["vol"], v["cell"]) for v in votes])
    later = _later_human(db, ws, votes)
    chars: dict = {}
    rows = []
    for v in votes:
        vk = _vn(v["vol"])
        if vk not in chars:
            chars[vk] = _book_chars(root, ws, v["vol"])
        got = (chars[vk] or {}).get(v["u"])
        has = (vk, v["u"]) in cards or (vk, _cell_norm(v["cell"])) in cards
        lt = later.get((vk, v["u"]))
        # 点选时间有：真实时间比（点选更晚＝否定算数，照常查卡）；点选时间缺但有人裁＝时间不明，单列，不默认算「后来有人裁」
        lh = ("?" if not v.get("ts") else lt > v["ts"]) if lt else False
        cat = classify(v, got[1] if got else None, has, lh, got is not None)
        rows.append((ws, v["vol"], v["cell"], v["u"], v["choice"], v.get("rejected") or "", got[1] if got else "", cat, got[0] if got else ""))
    return rows


def verify_opened(ws: str, targets: list[tuple], db=None) -> list[tuple]:
    """开卡读回：不止看 open，还要核「该册该格上开着的卡，u＝目标 u」。targets＝[(册, 现址格, u)]；返回对不上的。"""
    from ..land_web import _d1, _cell_norm, chunks, q
    db = db or _d1()
    have: set = set()
    for ch in chunks(sorted({t[2] for t in targets}), 400):
        for r in q(db, "SELECT vol, cell, u FROM pending_live WHERE ws = ? AND state = 'open' AND u IN (SELECT value FROM json_each(?))", [ws, json.dumps(ch)]):
            have.add((_vn(r["vol"]), _cell_norm(r["cell"]), int(r["u"])))
    return [t for t in targets if (_vn(t[0]), _cell_norm(t[1]), int(t[2])) not in have]


def tsv(rows: list[tuple]) -> str:
    return "\t".join(COLS) + "\n" + "".join("\t".join(str(c) for c in r) + "\n" for r in rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ws", default=None, help="工作区（点选表有 ws 列可不给）")
    ap.add_argument("--events", default=None)
    ap.add_argument("--tsv", default=None)
    ap.add_argument("--book-text", default="/home/user/open-guji/book-text", help="book-text 检出根（先 git pull origin dev）")
    ap.add_argument("--out", default=None)
    ap.add_argument("--assume-no-cards", action="store_true", help="回放核对用：当作一张开着的卡都没有（看阳性样本能不能报出）")
    ap.add_argument("--open", action="store_true", help="对漏挂格开卡（要 --apply；默认只列）")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--root", default="/tmp/none-vote-open", help="开卡用的临时目录")
    a = ap.parse_args(argv)
    votes = (votes_from_events(a.events) if a.events else []) + (votes_from_tsv(a.tsv) if a.tsv else [])
    if not votes:
        sys.exit("✗ 没读到点选（--events／--tsv）")
    by_ws: dict[str, list] = {}
    for v in votes:
        w = v.get("ws") or a.ws
        if not w:
            sys.exit("✗ 点选没有 ws：给 --ws 或表里带 ws 列")
        by_ws.setdefault(w, []).append(v)
    rows = []
    for w, vs in by_ws.items():
        rows += check(w, vs, a.book_text, no_cards=a.assume_no_cards)
    cnt: dict = {}
    for r in rows:
        cnt[(r[0], r[7])] = cnt.get((r[0], r[7]), 0) + 1
    leaks = [r for r in rows if r[7].startswith("漏挂")]
    if a.out:
        Path(a.out).write_text(tsv(rows), encoding="utf-8")
    for k, n in sorted(cnt.items()):
        print(f"{k[0]}\t{k[1]}\t{n}", file=sys.stderr)
    if leaks and a.open and a.apply:
        from ..land_web import reopen_cards
        for w in sorted({r[0] for r in leaks}):
            ls = [r for r in leaks if r[0] == w]
            for r in ls:
                if r[8] and r[8] != r[2]:
                    print(f"  注意 册{r[1]} 票上格址 {r[2]} 已不是 u{r[3]} 的现址，按现址 {r[8]} 开卡", file=sys.stderr)
            ls = [r for r in ls if r[8]]        # 现址找不到（u 不在书文）的拒开
            res = reopen_cards(w, w, [(r[1], r[8]) for r in ls], Path(a.root),
                               expect_u={(r[1], r[8]): r[3] for r in ls},
                               note="点选页点了『都不是／看不清』，书文还是被否的字，补挂待审", src="script:none-vote-check",
                               cands={(r[1], r[8]): r[6] for r in ls if r[6]})   # 候选＝书文现字（cv 没算 3c 候选时空候选卡推不上去，GM4 12-26）
            bad = verify_opened(w, [(r[1], r[8], r[3]) for r in ls])
            print(f"{w} 读回核「现址 u＝目标 u」：{len(ls) - len(bad)}/{len(ls)} 对" + (f"；对不上 {bad[:10]}" if bad else ""), file=sys.stderr)
            print(f"{w} 开卡：{sum(1 for x in res if x['ok'])}/{len(res)} 成功", file=sys.stderr)
            for x in res:
                if not x["ok"]:
                    print(f"  ✗ {x['vol']} {x['cell']}：{x['why']}", file=sys.stderr)
    print(f"漏挂 {len(leaks)} 格（共查 {len(rows)} 格）", file=sys.stderr)
    return 3 if leaks else 0


if __name__ == "__main__":
    sys.exit(main())
