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
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from ..card_state import _d1, q
from ..review.latest_human import effective_value, same_mixed_group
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
            "COALESCE(json_extract(extra, '$.reading'), json_extract(extra, '$._ev.p.reading')) AS reading, "
            "COALESCE(json_extract(extra, '$._ev.target.key'), cell_key) AS k "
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


def addr_of(key: str) -> str:
    """``013:2:5:5`` / ``2:5:5a`` → 页:列:格（去册段、去补零）；读不成＝""。"""
    parts = str(key or "").split(":")
    if len(parts) == 4:
        parts = parts[1:]
    if len(parts) != 3:
        return ""
    out = []
    for p in parts:
        m = re.match(r"^0*(\d+)([ab]?(?:\.\d+)?)$", p)
        if not m:
            return ""
        out.append(m.group(1) + m.group(2))
    return ":".join(out)


def _index(ch: dict) -> dict:
    cells, page_of, at = {}, {}, {}
    for p in ch.get("pages") or []:
        for col in p.get("columns") or []:
            for c in col.get("cells") or []:
                if isinstance(c.get("u"), int):
                    cells[c["u"]] = c
                    page_of[c["u"]] = p.get("page")
                    if c.get("a"):
                        at[addr_of(c["a"])] = c["u"]
    into = {r["u"]: r["into"] for r in ch.get("u_retired") or [] if isinstance(r, dict) and r.get("into") is not None}
    return {"cells": cells, "page_of": page_of, "at": at, "into": into}


def locate(vol: str, u: int, key: str, idx: dict, skips: dict) -> tuple[str, int | None, str]:
    """裁定的那一格现在在书文哪里 → (册, u, 情形)。情形："" ＝找到了；"gone"＝退号后找不到；"dup"＝在装订重复半叶上
    （``text_skip_pages``，不出正文）而原位页没写或对不上，不算书文里的格。
    顺序：本 u → 退号记录的并入去向 → 裁定时的格号（重复半叶按 ``dup_of`` 换到原位页同列同格）。"""
    ix = idx.get(vol)
    t, seen = u, set()
    while t not in ix["cells"] and t in ix["into"] and t not in seen:
        seen.add(t)
        t = ix["into"][t]
    if t in ix["cells"]:
        return vol, t, ""
    a = addr_of(key)
    if not a:
        return vol, None, "gone"
    page, rest = a.split(":", 1)
    sk = skips.get(vol) or {}
    if int(page) in sk:
        dup = sk[int(page)]
        if dup and dup[0] in idx and idx[dup[0]] is not None:
            t = idx[dup[0]]["at"].get(f"{dup[1]}:{rest}")
            if t is not None:
                return dup[0], t, ""
        return vol, None, "dup"
    t = ix["at"].get(a)
    return (vol, t, "") if t is not None else (vol, None, "gone")


def compare(picks: dict[tuple[str, int], dict], chars: dict[str, dict | None], codepoints: dict, known: set[tuple[str, int]],
            deferred: dict[tuple[str, str], str] | None = None, skips: dict | None = None, stopped=None) -> list[dict]:
    """``chars``＝{册: char.json 或 None（没出过书文，不查）}。返回未落清单；``deferred`` 非空的行是已知原因暂缓的。
    ``skips``＝{册: {页: (原位册, 原位页) 或 None}}（重复半叶）；``stopped(册, 页, u)``＝停落名单的原因或空。

    先把每条裁定找到它现在在书文里的那一格（:func:`locate`），同一格只看最新一条（并格、重裁后旧裁定作废），再比字。
    字按 ``effective_value`` 取；裁定没带文意栏、而两个字同属一个混用字组（己已巳…）的不算（书文跟文意，从刻形判不出没落）。"""
    skips = skips or {}
    idx = {v: _index(ch) for v, ch in chars.items() if ch}

    def has(cell: dict, want: str) -> bool:
        got = cell.get("c") or ""
        return got == want or cell.get("zi") == want or bool(got) and canon(codepoints, got) == canon(codepoints, want)
    now: dict[tuple, tuple] = {}
    for (v, u), r in picks.items():
        if v not in idx or r.get("kind") != "confirm":
            continue
        vol, t, why = locate(v, u, r.get("k") or "", idx, skips)
        if why == "dup":
            continue
        k = (vol, t) if t is not None else (v, f"gone:{u}")
        # 退了号的：并入去向之外，裁定时格号那一格也算（并给邻格、整列重排时字在原格号上，史記 30 册 u70）
        alt = idx[v]["at"].get(addr_of(r.get("k") or "")) if u not in idx[v]["cells"] else None
        if k not in now or str(r["ts"]) > str(now[k][2]["ts"]):
            now[k] = (v, u, r, vol, t, alt)
    out: list[dict] = []
    for v, u, r, vol, t, alt in sorted(now.values(), key=lambda x: (x[0], x[1])):
        if (v, u) in known:
            continue
        want = effective_value(str(r.get("value") or ""), {"reading": r.get("reading")})   # 混用字组（己已巳…）书文落文意栏，不落刻形
        if len(want) != 1 or want in "□〓▣":
            continue
        page = None
        if t is None:
            kind, got = "gone", ""
        else:
            cell = idx[vol]["cells"][t]
            page = idx[vol]["page_of"].get(t)
            got = cell.get("c") or ""
            if has(cell, want) or (alt is not None and has(idx[v]["cells"][alt], want)):
                continue
            if got and not r.get("reading") and same_mixed_group(want, got):
                continue
            kind = "blank" if got in ("", "□", "〓") else "differs"
        why = next((deferred[k] for k in ((v, str(u)), (v, "*"), ("*", "*")) if k in deferred), "") if deferred else ""
        if not why and stopped and page is not None:
            why = stopped(vol, page, t) or ""
            why = f"停落名单：{why}" if why else ""
        out.append({"vol": v, "u": u, "page": page, "at_vol": vol, "t": t, "kind": kind, "want": want, "got": got, "id": str(r["id"]), "ts": str(r["ts"]), "deferred": why,
                    "now": f"{vol}:{idx[vol]['cells'][t].get('a')}" if t is not None and idx[vol]["cells"][t].get("a") else "",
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


def skip_table(wsdir: Path, vols) -> dict:
    """册 yaml／书层 yaml 的 ``text_skip_pages`` → {册: {页: (原位册, 原位页) 或 None}}。``dup_of`` 形如 ``059:181-184``，页数一一对应才换算。"""
    import yaml

    from ..text_skip import KEY, _pages_of

    def entries(p: Path) -> list:
        if not p.is_file():
            return []
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        return d.get(KEY) or []
    base = entries(wsdir / "config" / "book_defaults.yaml")
    out: dict = {}
    for v in vols:
        for e in (entries(wsdir / "books" / f"{v}.yaml") or base):
            try:
                pages = _pages_of(e.get("pages"), str(v))
                dvol, _, dpages = str(e.get("dup_of") or "").partition(":")
                orig = _pages_of(dpages, str(v)) if dpages else []
            except (SystemExit, AttributeError):
                continue
            for n, pg in enumerate(pages):
                out.setdefault(v, {})[pg] = (dvol, orig[n]) if len(orig) == len(pages) else None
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


def _repo_codepoints(ws: str, work: Path | None = None) -> str | None:
    """git 模式的书：读书仓 config/codepoints.yaml 单文件（raw，有 GUJI_WORKSPACE_TOKEN 就带上）。
    404＝书仓里没有这份文件＝这部书没有码位表，返回 None（空表是对的）；其他失败抛 GitModeError，**不当空表**
    （01-02：空表把归一差异全算成未落，史記多报 17 格）。"""
    import urllib.error
    import urllib.request
    from ..datastore import gitmode
    repo = gitmode.repo_of(ws)
    req = urllib.request.Request(f"https://raw.githubusercontent.com/guji-workspace/{repo}/HEAD/config/codepoints.yaml")
    tok = os.environ.get("GUJI_WORKSPACE_TOKEN") or os.environ.get("GUJI_WORKSPACE_READ_TOKEN")
    if tok:
        req.add_header("Authorization", f"token {tok}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise gitmode.GitModeError(f"读书仓 {repo} 的码位表失败：HTTP {e.code}") from e
    except (urllib.error.URLError, OSError) as e:
        raise gitmode.GitModeError(f"读书仓 {repo} 的码位表失败：{type(e).__name__}") from e


def codepoints_of(ws: str, work: Path) -> dict:
    """本书 ``config/codepoints.yaml`` 的归一表（只读拉单文件）；这部书没有这份配置＝空表。"""
    import yaml
    wsdir = work / f"ws_{ws}"
    wsdir.mkdir(parents=True, exist_ok=True)
    (wsdir / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
    (wsdir / "workspace.yaml").write_text(f"id: {ws}\n", encoding="utf-8")
    env = dict(os.environ, GUJI_DATA_HOME=str(work / "data"))
    p = work / "data" / "main" / ws / "config" / "codepoints.yaml"
    try:
        subprocess.run(["guji", "db", "pull", "-w", str(wsdir), "--only", "books/", "config/codepoints.yaml", "config/book_defaults.yaml", "--no-rebuild"],
                       capture_output=True, text=True, env=env, timeout=600, check=True)
    except subprocess.CalledProcessError:
        # 书仓为真源的书（git 模式）：中心库里这些文件已清，拉不到；改从书仓远端取码位表，取不到就空表（偏严：只会多拦，不会漏拦）
        from ..datastore import archived
        if ws not in archived.git_books():
            raise
        body = _repo_codepoints(ws, work)
        if body is not None:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")
        else:
            print(f"[ruling] {ws} 是 git 模式，书仓里没有 config/codepoints.yaml：这部书无码位表，按空表", file=sys.stderr, flush=True)
    return ((yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("codepoints") or {}) if p.is_file() else {}


def check_ws(db, ws: str, work: Path, branch: str = "dev", since: str = "", book_id: str = "") -> list[dict]:
    from .. import land_stop
    picks = latest(decisions(db, ws, since))
    codepoints = codepoints_of(ws, work)
    vols = {v for v, _ in picks}
    skips = skip_table(work / "data" / "main" / ws, vols)
    vols |= {d[0] for t in skips.values() for d in t.values() if d}
    chars = {vol: fetch_book(book_id or ws, vol, "char", branch) for vol in vols}
    stopped = lambda vol, page, u: land_stop.check(ws, vol, page, u)      # noqa: E731
    return mark_origin(db, ws, compare(picks, chars, codepoints, known_us(ws), deferred_of(ws), skips, stopped))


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
    from ..datastore import archived
    for ws in archived.keep_live(a.ws):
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
            cols = ("vol", "u", "kind", "want", "got", "now", "source", "batch", "ts", "id", "deferred", "origin")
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
