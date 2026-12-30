"""改书文的闸：这批改动里，哪些格被改成了和用户最新裁定不同的字（GM 12-29，协调者 14:48Z）。

起因：AI 扫错的批量修字提交盖掉过本人裁定（全唐文、总目共 8 格）。改书文的脚本各书线各写各的，工具里拦不全；
GitHub 上没有推送前钩子，所以硬拦放在进 main 这一关：合并班出放行号前跑本闸，结果写进 book-text
``scripts/ruling_check.json``，``daily_merge.py`` 只认“本放行号、零违例”的那份。书线推 dev 前也可以自己跑。

    python -m guji_manager.ops.ruling_guard --repo <book-text 克隆> --head <提交> [--base origin/main] [--out scripts/ruling_check.json]

口径同 ``ruling_unlanded``（每格最新一条人裁；混用字组看文意栏；本书码位归一；退号按并入去向／裁定格号找），
只看 base→head 之间字变了的格。要改得和裁定不一样，得带更晚的用户原话出处：book-text
``scripts/ruling_override_sources.tsv``（ws、册、u、改成的字、cmsg_… 或 GUJI-n、用户说话时间 ISO；制表符分隔）。
口径（协调者 12-29）：批量改字提交挂在用户账号下，不等于用户的裁定；只有用户原话（消息号／票号，晚于那格裁定）才算出处。
用户裁过的格在这批里被删掉的只提示、不挡。下面三类只列出、不挡（CV0 12-29 条件）：认不定是本人的裁定
（``human_origin_problem`` 返回 warn／block，如脚本代写的 level=human）；``裁定未落已核.tsv`` 登记过的格；
改后是 □／空、又在 ``裁定未落暂缓.tsv`` 的格。退出码 0＝没有违例；1＝有；2＝没核成。只读中心库。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from ..card_state import _d1, chunks, q
from ..uid.booktext import chapter_names
from . import ruling_unlanded as U

OVERRIDES = "scripts/ruling_override_sources.tsv"
_SRC_OK = re.compile(r"^(cmsg_[A-Za-z0-9]+|GUJI-\d+)$")
_PATH = re.compile(r"^Book/./././([^/]+)/default/([^/]+)\.char\.json$")
_EMPTY = ("", "□", "〓", "▣")


def _git(repo, *args, check: bool = True) -> str | None:
    p = subprocess.run(["git", "-C", str(repo), "-c", "core.quotepath=off", *args], capture_output=True)
    if p.returncode:
        if check:
            raise RuntimeError(f"git {' '.join(args[:3])} 失败：{p.stderr.decode('utf-8', 'replace')[-300:]}")
        return None
    return p.stdout.decode("utf-8")


def _doc(repo, rev: str, path: str) -> dict | None:
    raw = _git(repo, "show", f"{rev}:{path}", check=False)
    return None if raw is None else json.loads(raw)


def _prefetch(repo, base: str, head: str, paths: list[str]) -> None:
    """部分克隆（blob:none）逐个按需取文件太慢：要读的两版 blob 一次取齐。整仓克隆什么都不做。"""
    if not paths or not (_git(repo, "config", "--get", "remote.origin.promisor", check=False) or "").strip():
        return
    oids: set[str] = set()
    for part in chunks(paths, 200):
        for ln in _git(repo, "diff", "--raw", "--no-renames", "--no-abbrev", base, head, "--", *part).splitlines():
            oids |= {o for o in ln.split("\t")[0].split()[2:4] if set(o) != {"0"}}
    for part in chunks(sorted(oids), 200):                 # 已经在本地的再取一次也无妨
        subprocess.run(["git", "-C", str(repo), "-c", "fetch.negotiationAlgorithm=noop", "fetch", "-q", "origin", "--no-tags",
                        "--no-write-fetch-head", "--recurse-submodules=no", "--filter=blob:none", "--stdin"],
                       input=("\n".join(part) + "\n").encode(), capture_output=True, check=False)


def changed_cells(base: dict | None, head: dict | None) -> tuple[set[int], set[int], set[int]]:
    """(字变了的 u, 删掉的 u, 要查裁定的 u)。最后一组另含“并入了变动格的退号 u”（裁定记在旧号上）。"""
    b = U._index(base)["cells"] if base else {}
    ix = U._index(head) if head else {"cells": {}, "into": {}}
    h = ix["cells"]
    changed = {u for u, c in h.items() if u not in b or (c.get("c") or "") != (b[u].get("c") or "")}
    if base is None:                       # 整册新进 main：每格都算
        changed = set(h)
    deleted = set(b) - set(h)
    look = changed | deleted
    for old, into in ix["into"].items():
        t, seen = into, {old}
        while t not in h and t in ix["into"] and t not in seen:
            seen.add(t)
            t = ix["into"][t]
        if t in changed:
            look.add(old)
    return changed, deleted, look


def rulings_for(db, ws: str, vol: str, us: set[int]) -> list[dict]:
    """这几格的人裁行（按册的几种写法查）。按 u 区间一次翻页取完再挑：新整册动辄两万格，按 u 分批查太慢。"""
    names = chapter_names(vol)
    if not us:
        return []
    cols = ("SELECT id, book, u, kind, value, level, source, batch, ts, confirmed, "
            "COALESCE(json_extract(extra, '$.reading'), json_extract(extra, '$._ev.p.reading')) AS reading, "
            "COALESCE(json_extract(extra, '$._ev.target.key'), cell_key) AS k, "
            "submitted_by, confirmed_by, note, cell_key, extra "
            f"FROM text_decision WHERE ws = ? AND book IN ({','.join('?' * len(names))}) AND u BETWEEN ? AND ? "
            "AND level = 'human' AND confirmed = 1 AND (u > ? OR (u = ? AND id > ?)) ORDER BY u, id LIMIT 1000")
    out: list[dict] = []
    lo, hi = min(us), max(us)
    u, last = lo - 1, ""
    while True:
        rows = q(db, cols, [ws, *names, lo, hi, u, u, last])
        out += [r for r in rows if int(r["u"]) in us]
        if len(rows) < 1000:
            return out
        u, last = int(rows[-1]["u"]), rows[-1]["id"]


def overrides(text: str | None) -> list[dict]:
    out = []
    for ln in (text or "").splitlines():
        c = ln.split("\t")
        if len(c) >= 6 and not ln.startswith("#") and c[2].isdigit() and _SRC_OK.match(c[4].strip()):
            out.append({"ws": c[0], "vol": c[1], "u": int(c[2]), "char": c[3], "src": c[4].strip(), "time": c[5].strip()})
    return out


def overridden(rows: list[dict], ws: str, vol: str, u: int, char: str, ruled_at: str) -> str:
    """有比裁定更晚的用户原话出处 → 返回出处号，否则 ""。"""
    for o in rows:
        if o["ws"] == ws and o["vol"] in chapter_names(vol) and o["u"] == u and o["char"] == char:
            try:
                said = dt.datetime.fromisoformat(o["time"].replace("Z", "+00:00"))
                ruled = dt.datetime.fromisoformat(ruled_at.replace("Z", "+00:00"))
                if said.tzinfo and said > ruled:
                    return o["src"]
            except ValueError:
                continue
    return ""


NOT_SUPERSEDING = frozenset({"skip", "seg_defect"})


def check_vol(rows: list[dict], vol: str, base: dict | None, head: dict | None, codepoints: dict) -> tuple[list[dict], list[dict]]:
    """一册：(违例, 删掉的裁定格)。``rows``＝这册相关格的人裁行。"""
    changed, deleted, _ = changed_cells(base, head)
    # 参与「最新裁定是哪个字」的行：「跳过」不是裁定、「切错」不否定已定的字，都不能把更早定的字盖掉；
    # kind=char（12-29 史記点选直接插库写的行）带字的按定字算（CV0 12-29 来信 #263）。非字／图／破损等后来的裁定照旧盖过定字。
    live = [dict(r, kind="confirm") if r.get("kind") == "char" and r.get("value") else r for r in rows if r.get("kind") not in NOT_SUPERSEDING]
    picks = {(vol, u): r for (_, u), r in U.latest(live).items()}
    if not picks or head is None:
        gone = [{"vol": vol, "u": u, "want": r.get("value"), "ts": str(r["ts"])} for (_, u), r in picks.items() if u in deleted]
        return [], gone
    bad, gone = [], []
    cells = U._index(head)["cells"]
    for r in U.compare(picks, {vol: head}, codepoints, set()):
        if r["kind"] == "gone":
            if r["u"] in deleted:
                gone.append({"vol": vol, "u": r["u"], "want": r["want"], "ts": r["ts"]})
        elif r["t"] in changed:
            bad.append({"vol": vol, "u": r["t"], "ruled_u": r["u"], "want": r["want"], "got": r["got"], "ts": r["ts"], "id": r["id"], "at": r["now"]})
    # “这格无字”的裁定：compare 不看，单查被填上字的
    for (_, u), r in picks.items():
        got = (cells.get(u) or {}).get("c") or ""
        if r.get("kind") == "confirm" and r.get("value") in ("□", "〓") and u in changed and got not in _EMPTY:
            bad.append({"vol": vol, "u": u, "want": r["value"], "got": got, "ts": str(r["ts"]), "id": str(r["id"]), "at": f"{vol}:{cells[u].get('a')}"})
    return bad, gone


def unverified(ws: str, row: dict) -> str:
    """这条 level=human 认不认得定是本人的："" ＝认（含本人显示名没带凭据的），否则是原因。"""
    from .. import decisions_client as dc
    ex = row.get("extra")
    if isinstance(ex, str):
        try:
            ex = json.loads(ex or "{}")
        except ValueError:
            return "extra 读不懂"
    hp = dc.human_origin_problem({"id": row.get("id"), "level": row.get("level"), "ws": ws, "u": row.get("u"), "book": row.get("book"),
                                  "value": row.get("value"), "by": str(row.get("submitted_by") or ""), "source": row.get("source"),
                                  "note": row.get("note"), "confirmed_by": row.get("confirmed_by"), "cellKey": row.get("cell_key"), "extra": ex or {}})
    return "认不定是本人裁的（提交人无凭据）" if hp and hp[0] in ("warn", "block") else ""


def registered(x: dict, known: set, deferred: dict) -> str:
    """这一格已在登记里 → 原因。已核认任何改法；暂缓只认改后是 □／空（书文没落裁定字，不是被改成别的字）。"""
    names = chapter_names(x["vol"])
    us = {x["u"], x.get("ruled_u", x["u"])}
    if any((v, u) in known for v in names for u in us):
        return "裁定未落已核.tsv"
    if x["got"] in _EMPTY:
        for key in [(v, str(u)) for v in names for u in us] + [(v, "*") for v in names] + [("*", "*")]:
            if key in deferred:
                return f"暂缓：{deferred[key]}"
    return ""


def ws_map(db) -> dict[str, str]:
    """book-text 条目 id → 工作区 id。"""
    out = {}
    for r in q(db, "SELECT ws, dir FROM workspaces LIMIT 200"):
        ws = str(r["ws"])
        if ws.startswith(("glyphlib", "group", "pua", "corpus")):
            continue
        out[ws if len(ws) == 10 and ws.startswith("9") else str(r["dir"]).split("-")[0]] = ws
    return out


def run(db, repo, base: str, head: str, *, codepoints=U.codepoints_of) -> dict:
    base_sha = _git(repo, "rev-parse", f"{base}^{{commit}}").strip()
    head_sha = _git(repo, "rev-parse", f"{head}^{{commit}}").strip()
    paths = [p for p in _git(repo, "diff", "--name-only", "--no-renames", base_sha, head_sha, "--", "Book").splitlines() if _PATH.match(p)]
    _prefetch(repo, base_sha, head_sha, paths)
    text = _git(repo, "show", f"{head_sha}:{OVERRIDES}", check=False)
    allow = overrides(text)
    wsm = ws_map(db)
    work = Path(tempfile.mkdtemp(prefix="ruling_guard_"))
    bad: list[dict] = []
    gone: list[dict] = []
    passed: list[dict] = []
    listed: list[dict] = []
    unsure: list[dict] = []
    cps: dict[str, dict] = {}
    for path in paths:
        bid, vol = _PATH.match(path).groups()
        ws = wsm.get(bid)
        if not ws:
            continue
        b, h = _doc(repo, base_sha, path), _doc(repo, head_sha, path)
        look = changed_cells(b, h)[2]
        if not look:
            continue
        rows = rulings_for(db, ws, vol, look)
        if not rows:
            continue
        if ws not in cps:
            cps[ws] = codepoints(ws, work)
        v_bad, v_gone = check_vol(rows, vol, b, h, cps[ws])
        known, deferred = U.known_us(ws), U.deferred_of(ws)
        by_id = {str(r["id"]): r for r in rows}
        for x in v_bad:
            x["ws"], x["book"] = ws, bid          # book＝条目 id（扣册按它找目录，短名工作区和 ws 不同）
            src = overridden(allow, ws, vol, x["u"], x["got"], x["ts"])
            why = registered(x, known, deferred)
            doubt = unverified(ws, by_id[x["id"]])
            if src:
                passed.append({**x, "source": src})
            elif why:
                listed.append({**x, "why": why})
            elif doubt:
                unsure.append({**x, "why": doubt})
            else:
                bad.append(x)
        gone += [{**x, "ws": ws} for x in v_gone]
    return {"head": head_sha, "base": base_sha, "files": len(paths), "violations": bad, "overridden": passed, "listed": listed,
            "unverified": unsure, "deleted_ruled_cells": gone,
            "checked_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True, help="book-text 克隆")
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--head", default="origin/dev")
    ap.add_argument("--out", default=None, help="结果 JSON（相对路径按 --repo 算）")
    a = ap.parse_args(argv)
    try:
        res = run(_d1(), Path(a.repo), a.base, a.head)
    except Exception as e:  # noqa: BLE001 —— 没核成和“没问题”必须分得开
        print(f"✗ 人裁核对没跑成：{type(e).__name__}：{e}", file=sys.stderr)
        return 2
    for x in res["violations"]:
        print(f"✗ {x['ws']} 册{x['vol']} u{x['u']}（{x['at']}）裁定「{x['want']}」（{x['ts']}）改成了「{x['got']}」")
    for x in res["listed"] + res["unverified"]:
        print(f"ⓘ 只列不挡 {x['ws']} 册{x['vol']} u{x['u']} 裁定「{x['want']}」改成「{x['got']}」：{x['why']}")
    for x in res["deleted_ruled_cells"]:
        print(f"⚠ {x['ws']} 册{x['vol']} u{x['u']} 用户裁过「{x['want']}」，这批里删掉了")
    print(f"{res['head'][:9]} 对 {res['base'][:9]}：{res['files']} 个 char.json 有改动；违例 {len(res['violations'])} 格，"
          f"带出处放过 {len(res['overridden'])} 格，登记过只列 {len(res['listed'])} 格，认不定只列 {len(res['unverified'])} 格，"
          f"删掉的裁定格 {len(res['deleted_ruled_cells'])} 格")
    if a.out:
        out = Path(a.out)
        out = out if out.is_absolute() else Path(a.repo) / out
        out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 1 if res["violations"] else 0


if __name__ == "__main__":
    sys.exit(main())
