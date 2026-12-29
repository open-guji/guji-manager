"""用户裁定了、书文却不是那个字的格（GM 12-29，来信 #198）。

起因：控制台／点选页确认只写中心库事件，没有任何东西自动把它落进书文；自动落字（land-web 定时轮）只读网站票箱。
汉书 24 格少见字点了两天书文还是□。「已消费」标记不可靠（补落不改它、多数点选页落完也不改），所以直接拿书文比。

口径：每格（册, u）取最新一条人裁（level=human，或被确认的读者票）；最新一条是定字、书文 dev 里这个 u 的字不是它、
按本书码位归一也对不上，就算一格。分三类：
- ``blank``：书文还是□／〓（点了完全没生效）
- ``differs``：书文是别的字
- ``gone``：书文里没有这个 u（格退号了，裁定没了着落）
人核过、确认不用落的（用户后来的批量改字盖掉了、形近组暂缓等）登进 ``tools/dianjiao/ai_hold/裁定未落已核.tsv``
（ws<TAB>册<TAB>u<TAB>原因；u 按册编号），不再计数。
字按 ``review.latest_human.effective_value`` 取（混用字组看文意栏）。每行另核能不能认定是本人亲裁（``origin`` 列），认不定的只列出、不补落。
有已知原因、现在落不了、以后还要落的（整本停收、等形近字组定稿）登进 ``裁定未落暂缓.tsv``（同样四列，册、u 可写 ``*``）：
另出 ``RULING.DEFERRED_CELLS`` 单列，不进报警数，也不自动补落；原因消了就删那一行。没有 u 的裁定（只有格号）不查。

python -m guji_manager.ops.ruling_unlanded --ws 988g89tszv 988g25ri0x [--out 目录] [--jsonl 指标文件]
python -m guji_manager.ops.ruling_unlanded --ws 988g89tszv --recent-ids --days 3   # 只打印近几天人裁、还没落的决定 id（给补落用）
只读。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from ..card_state import _d1, q
from ..review.latest_human import effective_value
from .book_lack import fetch_book

SRC = "ruling_unlanded@v1"
KNOWN = Path(__file__).resolve().parents[2] / "tools" / "dianjiao" / "ai_hold" / "裁定未落已核.tsv"
DEFERRED = KNOWN.with_name("裁定未落暂缓.tsv")
UNSETTLED_PAGES = KNOWN.with_name("页方向未定.tsv")
#: 用户本人亲手点的通道（CV0 12-29 复核）。别的（脚本代写、书线代记、老格式没记通道）只进清单不补落
CLICK_CHANNELS = frozenset({"console", "artifact", "cluster_judge"})


def decisions(db, ws: str, since: str = "") -> list[dict]:
    """这部书的人裁／读者确认行。全量按 id 分页；给了 ``since`` 走 (ws, ts, id) 索引只读新近的（定时补落用，少读库）。"""
    out: list[dict] = []
    ts, last = since, ""
    cols = ("SELECT id, book, u, kind, value, level, source, batch, ts, confirmed, "
            "COALESCE(json_extract(extra, '$.reading'), json_extract(extra, '$._ev.p.reading')) AS reading "
            "FROM text_decision WHERE ws = ? AND level IN ('human', 'reader') ")
    while True:
        if since:
            rows = q(db, cols + "AND ts >= ? AND (ts > ? OR id > ?) ORDER BY ts, id LIMIT 1000", [ws, ts, ts, last])
        else:
            rows = q(db, cols + "AND id > ? ORDER BY id LIMIT 1000", [ws, last])
        out += rows
        if len(rows) < 1000:
            return out
        ts, last = str(rows[-1]["ts"]), rows[-1]["id"]


def latest(rows: list[dict]) -> dict[tuple[str, int], dict]:
    """每格最新一条生效（confirmed=1）的人裁。"""
    out: dict[tuple[str, int], dict] = {}
    for r in rows:
        if r.get("confirmed") != 1 or r.get("u") is None:
            continue
        k = (str(r["book"]), int(r["u"]))
        if k not in out or str(r["ts"]) > str(out[k]["ts"]):
            out[k] = r
    return out


def canon(mapping: dict, ch: str) -> str:
    seen: set[str] = set()
    while ch in mapping and ch not in seen:
        seen.add(ch)
        ch = mapping[ch]
    return ch


def compare(picks: dict[tuple[str, int], dict], chars: dict[str, dict | None], codepoints: dict, known: set[tuple[str, int]],
            deferred: dict[tuple[str, str], str] | None = None) -> list[dict]:
    """``chars``＝{册: char.json 或 None（没出过书文，不查）}。返回未落清单；``deferred`` 非空的行是已知原因暂缓的。"""
    out: list[dict] = []
    for vol in sorted({v for v, _ in picks}):
        ch = chars.get(vol)
        if not ch:
            continue
        cells = {c["u"]: c for p in ch.get("pages") or [] for col in p.get("columns") or [] for c in col.get("cells") or []
                 if isinstance(c.get("u"), int)}
        page_of = {c["u"]: p.get("page") for p in ch.get("pages") or [] for col in p.get("columns") or [] for c in col.get("cells") or []
                   if isinstance(c.get("u"), int)}
        into = {r["u"]: r["into"] for r in ch.get("u_retired") or [] if isinstance(r, dict) and r.get("into") is not None}
        for (v, u), r in picks.items():
            if v != vol or r.get("kind") != "confirm" or (v, u) in known:
                continue
            want = effective_value(str(r.get("value") or ""), {"reading": r.get("reading")})   # 混用字组（己已巳…）书文落文意栏，不落刻形
            if len(want) != 1 or want in "□〓▣":
                continue
            t, seen = u, set()
            while t not in cells and t in into and t not in seen:
                seen.add(t)
                t = into[t]
            cell = cells.get(t)
            if cell is None:
                kind, got = "gone", ""
            else:
                got = cell.get("c") or ""
                if got == want or cell.get("zi") == want or (got and canon(codepoints, got) == canon(codepoints, want)):
                    continue
                kind = "blank" if got in ("", "□", "〓") else "differs"
            why = next((deferred[k] for k in ((v, str(u)), (v, "*"), ("*", "*")) if k in deferred), "") if deferred else ""
            out.append({"vol": vol, "u": u, "page": page_of.get(t), "kind": kind, "want": want, "got": got, "id": str(r["id"]), "ts": str(r["ts"]), "deferred": why,
                        "source": r.get("source") or "", "batch": r.get("batch") or "", "level": r.get("level")})
    return out


def origin_problem(ws: str, row: dict) -> str:
    """这条裁定能不能认定是用户本人亲手点的；"" ＝能，否则是原因。``row`` 是整行（含 extra、submitted_by）。
    出处核用 ``decisions_client.human_origin_problem``（0.8.214 那套，不另写），外加 CV0 的通道条件。"""
    from .. import decisions_client as dc
    ex = row.get("extra")
    if isinstance(ex, str):
        try:
            ex = json.loads(ex or "{}")
        except ValueError:
            return "extra 读不懂"
    ex = ex or {}
    ev = ex.get("_ev") or {}
    channel = (ev.get("p") or {}).get("channel") or ex.get("channel") or ""
    by = str(row.get("submitted_by") or "")
    if ev.get("actor") != "user":
        return "事件没记 actor=user"
    if channel == "web_vote":
        if dc._owner_kind(by) != "list":
            return "网站票但提交账号不在本人名单"
    elif channel not in CLICK_CHANNELS:
        return f"通道「{channel or '没记'}」不是亲手点选"
    hp = dc.human_origin_problem({"id": row.get("id"), "level": row.get("level"), "ws": ws, "u": row.get("u"), "book": row.get("book"), "value": row.get("value"),
                                  "by": by, "source": row.get("source"), "note": row.get("note"), "confirmed_by": row.get("confirmed_by"),
                                  "cellKey": row.get("cell_key"), "extra": ex})
    return "出处核不过（自称授权或没凭据的非本人写入）" if hp and hp[0] == "block" else ""


def mark_origin(db, ws: str, rows: list[dict]) -> list[dict]:
    """给未落清单逐行填 ``origin``（"" ＝认定是本人亲裁；查不到整行也算认不定）。"""
    full: dict[str, dict] = {}
    ids = [r["id"] for r in rows]
    for i in range(0, len(ids), 80):
        part = ids[i:i + 80]
        for x in q(db, "SELECT id, book, u, value, level, source, note, submitted_by, confirmed_by, cell_key, extra FROM text_decision "
                       f"WHERE ws = ? AND id IN ({','.join('?' * len(part))})", [ws, *part]):
            full[str(x["id"])] = x
    for r in rows:
        x = full.get(r["id"])
        r["origin"] = origin_problem(ws, x) if x else "读不到原行"
        ex = (x or {}).get("extra") or {}
        ex = json.loads(ex) if isinstance(ex, str) else ex
        r["channel"] = ((ex.get("_ev") or {}).get("p") or {}).get("channel") or ex.get("channel") or ""
    return rows


def known_us(ws: str, path: Path = KNOWN) -> set[tuple[str, int]]:
    if not path.is_file():
        return set()
    out = set()
    for ln in path.read_text(encoding="utf-8").splitlines():
        c = ln.split("\t")
        if len(c) >= 3 and c[0] == ws and c[2].isdigit():
            out.add((c[1], int(c[2])))
    return out


def deferred_of(ws: str, path: Path = DEFERRED) -> dict[tuple[str, str], str]:
    if not path.is_file():
        return {}
    out = {}
    for ln in path.read_text(encoding="utf-8").splitlines():
        c = ln.split("\t")
        if len(c) >= 4 and c[0] == ws:
            out[(c[1], c[2])] = c[3]
    return out


def unsettled_pages(ws: str, path: Path = UNSETTLED_PAGES) -> set[tuple[int, int]]:
    """书文与现行包哪边对还没定的页 → {(册, 页)}（控制台自动补落跳过，CV0 12-29）。"""
    if not path.is_file():
        return set()
    out = set()
    for ln in path.read_text(encoding="utf-8").splitlines():
        c = ln.split("\t")
        if len(c) >= 3 and c[0] == ws and c[1].isdigit() and c[2].isdigit():
            out.add((int(c[1]), int(c[2])))
    return out


def codepoints_of(ws: str, work: Path) -> dict:
    """本书 ``config/codepoints.yaml`` 的归一表（只读拉单文件）；这部书没有这份配置＝空表。"""
    import yaml
    wsdir = work / f"ws_{ws}"
    wsdir.mkdir(parents=True, exist_ok=True)
    (wsdir / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
    (wsdir / "workspace.yaml").write_text(f"id: {ws}\n", encoding="utf-8")
    env = dict(os.environ, GUJI_DATA_HOME=str(work / "data"))
    subprocess.run(["guji", "db", "pull", "-w", str(wsdir), "--only", "config/codepoints.yaml", "--no-rebuild"],
                   capture_output=True, text=True, env=env, timeout=600, check=True)
    p = work / "data" / "main" / ws / "config" / "codepoints.yaml"
    return ((yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("codepoints") or {}) if p.is_file() else {}


def check_ws(db, ws: str, work: Path, branch: str = "dev", since: str = "", book_id: str = "") -> list[dict]:
    picks = latest(decisions(db, ws, since))
    chars = {vol: fetch_book(book_id or ws, vol, "char", branch) for vol in {v for v, _ in picks}}
    return mark_origin(db, ws, compare(picks, chars, codepoints_of(ws, work), known_us(ws), deferred_of(ws)))


def records(ws: str, rows: list[dict], ts: str, branch: str) -> list[dict]:
    """看板指标：``BOOK.<ws>.ALL.RULING.UNLANDED_CELLS``（>0 就要处理）及分类；暂缓的另出 ``DEFERRED_CELLS``，不算在前面。"""
    held = [r for r in rows if r.get("deferred")]
    rows = [r for r in rows if not r.get("deferred")]
    c = Counter(r["kind"] for r in rows)

    def one(name: str, value: int) -> dict:
        return {"ts": ts, "tag": f"BOOK.{ws}.ALL.RULING.{name}", "value": value, "n": value, "unit": "cells", "window": "all",
                "quality": "GOOD", "src": SRC,
                "detail": {"branch": branch, "by_source": dict(Counter(r["source"] or "(没记)" for r in rows)),
                           "vols": sorted({r["vol"] for r in rows})[:80]}}
    return [one("UNLANDED_CELLS", len(rows)), one("UNLANDED_BLANK_CELLS", c.get("blank", 0)),
            one("UNLANDED_DIFFERS_CELLS", c.get("differs", 0)), one("UNLANDED_GONE_CELLS", c.get("gone", 0)),
            {**one("DEFERRED_CELLS", len(held)), "detail": {"branch": branch, "by_reason": dict(Counter(r["deferred"] for r in held))}}]


def recent_ids(rows: list[dict], now: dt.datetime, *, min_age_minutes: int = 60, skip_pages: set[tuple[int, int]] = frozenset()) -> list[str]:
    """可以自动补落的决定 id：认定是本人亲裁（``origin`` 为空，没核过的不算）、在网站票以外的通道点的、超过一小时（留给书线自己落和撤改）。
    ``gone``（没处落）、暂缓的、``skip_pages``（方向未定的页）里的不算。"""
    edge = (now - dt.timedelta(minutes=min_age_minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [r["id"] for r in rows
            if not (str(r.get("vol")).isdigit() and (int(r["vol"]), r.get("page")) in skip_pages)
            and r["kind"] != "gone" and not r.get("deferred") and r.get("origin") == "" and r["level"] == "human"
            and r.get("channel") != "web_vote" and r["source"] != "web_vote" and r["ts"] <= edge and r["id"].startswith(("w_", "evt_"))]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ws", nargs="+", required=True)
    ap.add_argument("--branch", default="dev")
    ap.add_argument("--out", default=None, help="明细 tsv 输出目录")
    ap.add_argument("--jsonl", default=None, help="TVQ jsonl 追加到这个文件")
    ap.add_argument("--recent-ids", action="store_true", help="只打印可补落的决定 id（配 --days）")
    ap.add_argument("--days", type=int, default=3)
    a = ap.parse_args(argv)
    now = dt.datetime.now(dt.timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    since = (now - dt.timedelta(days=a.days)).strftime("%Y-%m-%dT%H:%M:%SZ") if a.recent_ids else ""
    db = _d1()
    work = Path(tempfile.mkdtemp(prefix="ruling_unlanded_"))
    failed = 0
    for ws in a.ws:
        try:
            rows = check_ws(db, ws, work, a.branch, since)
        except Exception as e:  # noqa: BLE001 —— 一部书读不到不挡别的书，指标记 MISSING
            failed += 1
            print(f"{ws}：查不了（{type(e).__name__}：{e}）", file=sys.stderr)
            if a.jsonl:
                with open(a.jsonl, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"ts": ts, "tag": f"BOOK.{ws}.ALL.RULING.UNLANDED_CELLS", "value": None, "n": None, "unit": "cells",
                                        "window": "all", "quality": "MISSING", "src": SRC}, ensure_ascii=False) + "\n")
            continue
        if a.recent_ids:
            print("\n".join(recent_ids(rows, now, skip_pages=unsettled_pages(ws))))
            continue
        live = [r for r in rows if not r["deferred"]]
        print(f"{ws}：裁定未落 {len(live)} 格 {dict(Counter(r['kind'] for r in live))}，另暂缓 {len(rows) - len(live)} 格")
        if a.out:
            out = Path(a.out)
            out.mkdir(parents=True, exist_ok=True)
            cols = ("vol", "u", "kind", "want", "got", "source", "batch", "ts", "id", "deferred", "origin")
            with open(out / f"{ws}-unlanded.tsv", "w", encoding="utf-8") as f:
                f.write("\t".join(cols) + "\n")
                for r in sorted(rows, key=lambda r: (r["vol"], r["u"])):
                    f.write("\t".join(str(r[k]) for k in cols) + "\n")
        if a.jsonl:
            with open(a.jsonl, "a", encoding="utf-8") as f:
                for rec in records(ws, rows, ts, a.branch):
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
