"""字史表生成：`python -m guji_manager.char_track build --ws <书 id> [-o <数据目录>/config/char_track/<书>.json]`。

字史＝「机器首选字 X 在这本书历史上被人裁推翻过没有」。cv 的 `match_char_track` 通道（open-guji-cv `seed_admit_lanes._char_track_pass`，
规格 QTW 项目盘 ref-lacuna-1215b/字史放行通道-规格.md、cv doc/4-定字/字史放行.md）读它：参校本此位无可用字的待审格，库首位字 X 在表里
agree≥N、disagree=0 才放。

取数（中心库）：
- 人裁＝`text_decision` 里 `kind=confirm`、`level=human`（或 `level=reader AND confirmed=1`）、`unit=cell` 的最新一条（按 册＋u，取 ts 最大；「人裁冲突取最新」）；
- 机器首选＝同格 `pending_items` 里待审原因属 `--reasons`（缺省 ref_gap、ref_lacuna）的**最后一个带 lib_top 的版本**的 `lib_top[0].c`；
- agree＝人裁字＝首选字；disagree＝首选字≠人裁字（含异体，按字符串全等，不折叠码位：宁严）。
门槛：本书这样的金标格 ≥ `--min-gold`（缺省 30）才出表；不足 30 退出码 3、不写文件（其他书不受影响，cv 无表则不运行该通道）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Callable, Iterable

REASONS = ("ref_gap", "ref_lacuna")
MIN_GOLD = 30


def _src() -> str:
    """中心库 /v1/sql 护栏要求的来源头（20:40Z 起，共享只读令牌必带）：复用 d1conn.query_src。"""
    from .datastore.d1conn import query_src
    return query_src()


def _http_query(sql: str, params: list | None = None) -> list[list]:
    """经 ``/v1/sql`` 读一条；结果超过 D1 单次 50 MB（413 result_too_large）时自动分批重读。"""
    from .datastore.d1conn import ResultTooLarge, read_chunked
    url = os.environ.get("GUJI_DATA_URL", "https://data.open-guji.com").rstrip("/") + "/v1/sql"
    tok = os.environ.get("GUJI_DATA_TOKEN_READ") or os.environ.get("GUJI_DATA_TOKEN") or ""

    def fetch(q: str) -> tuple[list, list]:
        req = urllib.request.Request(url, data=json.dumps({"query": {"sql": q, "params": params or []}}).encode(),
                                     headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json",
                                              "User-Agent": "guji-manager-char-track",
                                              "x-guji-src": _src()})
        try:
            j = json.load(urllib.request.urlopen(req, timeout=120))
        except urllib.error.HTTPError as e:
            if e.code != 413:
                raise
            body = e.read()
            if b"result_too_large" not in body:
                raise
            raise ResultTooLarge("中心库 413 result_too_large：" + body.decode("utf-8", "replace")[:200]) from None
        return j.get("columns") or [], j["rows"]

    try:
        return fetch(sql)[1]
    except ResultTooLarge as e:
        return read_chunked(fetch, sql, e)[1]


def _norm_vol(v) -> str:
    s = str(v).lstrip("vol")
    return s.lstrip("0") or "0"


def _paged(query: Callable, sql: str, page: int = 2000) -> Iterable[list]:
    off = 0
    while True:
        rows = query(f"{sql} LIMIT {page} OFFSET {off}", [])
        yield from rows
        if len(rows) < page:
            return
        off += page


def collect(ws: str, book: str, *, reasons=REASONS, query: Callable = _http_query) -> dict[str, dict]:
    """→ {字: {"agree": n, "disagree": m}}、另返回金标格数见 `gold_cells`。ws＝中心库工作区名，book＝书 id（pending_items.book）。"""
    human: dict[tuple, tuple] = {}
    from .reader_vote import anon_self_confirmed          # 匿名号自己确认自己的读者票不算人裁（CV0 12-23）
    for vol, u, value, ts, lvl, sb, cb, bt in _paged(query, (
            "SELECT book, u, value, ts, level, submitted_by, confirmed_by, batch FROM text_decision WHERE ws='%s' AND kind='confirm' AND unit='cell' AND u IS NOT NULL "
            "AND (level='human' OR (level='reader' AND confirmed=1)) ORDER BY rowid" % ws.replace("'", ""))):
        if lvl == "reader" and anon_self_confirmed({"submitted_by": sb, "confirmed_by": cb, "batch": bt}):
            continue
        k = (_norm_vol(vol), int(u))
        if k not in human or ts >= human[k][1]:
            human[k] = (value, ts)
    top: dict[tuple, str] = {}
    rs = ",".join("'%s'" % r for r in reasons)
    for vol, u, raw in _paged(query, (
            "SELECT vol, u, raw FROM pending_items WHERE book='%s' AND reason IN (%s) AND u IS NOT NULL "
            "ORDER BY src_line" % (book.replace("'", ""), rs))):
        try:
            lt = (json.loads(raw).get("doc") or {}).get("lib_top") or []
        except ValueError:
            continue
        if lt and lt[0].get("c"):
            top[(_norm_vol(vol), int(u))] = lt[0]["c"]
    tab: dict[str, dict] = defaultdict(lambda: {"agree": 0, "disagree": 0})
    for k, c in top.items():
        h = human.get(k)
        if h is None:
            continue
        tab[c]["agree" if h[0] == c else "disagree"] += 1
    return dict(tab)


def gold_cells(tab: dict) -> int:
    return sum(v["agree"] + v["disagree"] for v in tab.values())


def build_doc(tab: dict, *, ws: str, reasons=REASONS) -> dict:
    return {"v": "char_track/1", "ws": ws, "reasons": list(reasons), "gold_cells": gold_cells(tab),
            "chars": {c: v for c, v in sorted(tab.items())}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="char_track")
    ap.add_argument("action", choices=["build"])
    ap.add_argument("--ws", required=True, help="书 id（中心库工作区名，如 995ejelvk0）")
    ap.add_argument("--book", default=None, help="pending_items.book（缺省同 --ws）")
    ap.add_argument("-o", "--out", default=None, help="输出 json（缺省 <GUJI_DATA_HOME 或 ~/.guji-data>/config/char_track/<ws>.json）")
    ap.add_argument("--reasons", default=",".join(REASONS))
    ap.add_argument("--min-gold", type=int, default=MIN_GOLD)
    a = ap.parse_args(argv)
    reasons = tuple(x for x in a.reasons.split(",") if x)
    tab = collect(a.ws, a.book or a.ws, reasons=reasons)
    n = gold_cells(tab)
    ok = sum(1 for v in tab.values() if v["agree"] >= 5 and v["disagree"] == 0)
    print(f"金标格 {n}，字 {len(tab)}，满足 agree≥5 且 0 次被推翻的字 {ok}")
    if n < a.min_gold:
        print(f"✗ 金标格不足 {a.min_gold}，不出表（cv 无表则不运行字史通道）", file=sys.stderr)
        return 3
    out = Path(a.out) if a.out else Path(os.environ.get("GUJI_DATA_HOME", str(Path.home() / ".guji-data"))) / "config" / "char_track" / f"{a.ws}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(build_doc(tab, ws=a.ws, reasons=reasons), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("写出", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
