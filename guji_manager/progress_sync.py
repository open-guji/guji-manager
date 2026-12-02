"""后台「文本整理」看板自动对账（A31，2026-11-08，sheldon：看板的意义是监控最新数据，所有数据都要自动更新到最新，不能每次手动改）。

看板（open-guji.com/admin/text）读 progress.volume／progress.metric。这些数靠流程各步顺手写：
标 main 钩子写 `a31.main`、包口径 `cv.pack`、迭代轮次；待审数 `pending_review`／`pending_at` 由本命令直接从条目现算。任何一步在某台机器上失败
（缺 ai-team 检出、换单后那次刷新读到旧单……），看板就停在旧数，而且没人知道。11-08 就是这样：21 册 pending_review 没刷、
第 6／7 轮人审率一直是「待统计」、顶栏停在第 5 轮。

本命令不信任何一步：每次对一遍中心库里的事实，落后的就补：

  1. 待审数：中心库 `pending_current`（每条目最新版本）里该册 open 条目数 ≠ progress.volume.pending_review，
     或最后一次条目变更时间 ≠ pending_at → 直接写这两个数（11-27 起，待审清理计划 2.7：没有 rev／批次，
     看板不再比线上单 rev，也不再调 cv `progress_report.py`）。
  2. `a31.main` 的标签 ≠ `cv.pack` 的标签（标 main 后包口径没跟上）
     → 取 ★main 包重算并写看板（ai-team `按包统计人审率/run.py --pick main --push-progress`；没有 ai-team 检出就浅克隆一份）。
  3. 某一轮的所有标 main 的册包口径都到了，但「迭代轮次」里这一轮还是占位（没有人审率）
     → `auto_round` 汇总写回。

幂等：没有落后的册什么都不做。可以每小时跑，也可以标 main 之后跑。

  guji-manager progress-sync                    # 只报告哪里落后（退出码 1＝有落后）
  guji-manager progress-sync --fix              # 报告并补
  guji-manager progress-sync --fix --book 96mid1ogzk --no-packs
  guji-manager progress-sync --fix --pending-only   # 只刷待审数（执行方在待审条目对账后定时跑）
  guji-manager progress-sync --fix --book 96mid1ogzk --vol 86 --vol 96   # 只补这几册（不收迭代轮次，那是整书的）

看板册号 → cv 册名：查中心库 `books` 表（这册的现名与 yaml `aliases`，按数值认），不再写死殿本 `volNN`
（11-30 殿本 99 册改名 01–99，旧名留在 aliases）。

连库：中心库（D1）经 Worker，要 GUJI_DATA_TOKEN（2026-11-18 起）。--fix 的写库需要有写看板的权限。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from .iterate.progress_rounds import SECTION, round_key, round_of
from .pack_stats import pack_of

AITEAM_URL = "https://github.com/open-guji-core/ai-team"
RUN_PY = ("domain", "CV", "质检", "按包统计人审率", "run.py")


# ---------------------------------------------------------------- 找落后的（纯函数，可测）

def vol_key(vol: str) -> str:
    """册号比较口径：纯数字去前导零（看板 `01`、条目 `001` 是同一册；11-27 册号位数还在统一中）。"""
    v = str(vol or "")
    return str(int(v)) if v.isdigit() else v


def find_stale(vols: list[dict], lists: dict, rounds: dict) -> dict:
    """vols：progress.volume 行 {book, vol, ws, pending_review, pending_at, extra}；
    lists：{(book, vol_key): {"open": open 条目数, "at": 最后变更时间}}（`pending_current` 现算）；
    rounds：{(book, key): {"rate": 人审率或 None, "verdict": 结论或 None}}。
    返回 {"lists": [...], "packs": [...], "rounds": [...]}，每项是能直接交给补的函数的一条记录。"""
    out: dict = {"lists": [], "packs": [], "rounds": []}
    by_round: dict = {}
    for v in vols:
        book, vol, ex = v["book"], v["vol"], v.get("extra") or {}
        live = lists.get((book, vol_key(vol)))
        if live and (live["open"] != v.get("pending_review") or live["at"] != v.get("pending_at")):
            out["lists"].append({"book": book, "vol": vol, "open": live["open"], "at": live["at"],
                                 "board": v.get("pending_review"), "board_at": v.get("pending_at")})
        main = (ex.get("a31.main") or {}).get("label")
        if not main:
            continue
        pack = ((ex.get("cv.pack") or {}).get("label"))
        pack_ok = pack == main or not pack      # 没有包口径的册（文本层、1.x 修订册）走线上单口径，不替它们开包口径
        if not pack_ok:
            out["packs"].append({"book": book, "vol": vol, "ws": v.get("ws") or book, "main": main, "pack": pack,
                                 "from_packs": bool(pack_of(ex, main))})     # 存包时已随包算好的，直接转，不用下包
        rk = round_key(main) if round_of(main) else None
        if rk:
            d = by_round.setdefault((book, rk), {"n": 0, "ok": 0})
            d["n"] += 1
            d["ok"] += 1 if pack_ok else 0
    for (book, rk), d in sorted(by_round.items()):
        have = rounds.get((book, rk)) or {}
        done = isinstance(have.get("rate"), (int, float)) and have.get("verdict") != "pending"
        if not done:
            out["rounds"].append({"book": book, "key": rk, "vols": d["n"], "packs_ready": d["ok"] == d["n"]})
    return out


def vol_match(vol: str, want: list[str] | None) -> bool:
    """--vol 过滤：按数值认（`--vol 86` 对看板 `86`／`086`），非数字册号原样比。"""
    return not want or vol_key(vol) in {vol_key(w) for w in want}


def load(conn, books: list[str] | None = None, vols_want: list[str] | None = None) -> tuple[list[dict], dict, dict]:
    """从中心库取三份事实。vols_want 只留这几册的看板行（其余行不报不补）。"""
    vols = [dict(zip(("book", "vol", "ws", "pending_review", "pending_at", "extra"), r)) for r in conn.execute(
        "SELECT book_id, vol, ws, pending_review, pending_at, extra FROM progress.volume").fetchall()]
    lists: dict = {}
    for book, vol, n_open, at in conn.execute(
            "SELECT book, vol, sum(CASE WHEN state = 'open' THEN 1 ELSE 0 END), max(at) FROM pending_current "
            "GROUP BY book, vol").fetchall():
        k = (book, vol_key(vol))
        cur = lists.get(k)
        if cur:   # 同一册两种写法的条目文件（001／01）并存时合并
            n_open, at = int(n_open or 0) + cur["open"], max(filter(None, (at, cur["at"])), default=None)
        lists[k] = {"open": int(n_open or 0), "at": at}
    rounds = {}
    for book, key, rate, verdict in conn.execute(
            "SELECT book_id, key, value, detail->>'verdict' FROM progress.metric "
            "WHERE vol = '' AND section = %s AND key <> 'target'", (SECTION,)).fetchall():
        rounds[(book, key)] = {"rate": rate, "verdict": verdict}
    if books:
        vols = [v for v in vols if v["book"] in books]
    if vols_want:
        vols = [v for v in vols if vol_match(v["vol"], vols_want)]
    return vols, lists, rounds


# ---------------------------------------------------------------- 补

def ensure_ai_team() -> Path | None:
    """ai-team 检出：GUJI_AITEAM_REPO → ~/ai-team → 缓存目录；都没有就浅克隆一份到缓存目录。
    以前标 main 机器缺这个检出时静默跳过，看板包口径就此停住（11-08）；现在自己取。"""
    cands = [os.environ.get("GUJI_AITEAM_REPO"), os.path.expanduser("~/ai-team"), "/home/user/ai-team"]
    cache = Path(os.environ.get("GUJI_CACHE", os.path.expanduser("~/.cache/guji"))) / "ai-team"
    for c in [*cands, str(cache)]:
        if c and Path(c, *RUN_PY).is_file():
            if c == str(cache):
                subprocess.run(["git", "-C", c, "pull", "-q", "--ff-only"], capture_output=True)
            return Path(c)
    cache.parent.mkdir(parents=True, exist_ok=True)
    for cmd in (["git", "clone", "-q", "--depth", "1", AITEAM_URL, str(cache)],
                ["gh", "repo", "clone", "open-guji-core/ai-team", str(cache), "--", "--depth", "1", "-q"]):
        if subprocess.run(cmd, capture_output=True).returncode == 0 and Path(cache, *RUN_PY).is_file():
            return cache
    return None


def fix_lists(stale: list[dict]) -> dict[str, str]:
    """待审数落后的册：直接写 open 条目数与最后变更时间。返回 {book/vol: 结果}。"""
    from ._cv import connect
    res: dict[str, str] = {}
    with connect() as conn:
        for s in stale:
            k = f"{s['book']}/{s['vol']}"
            try:
                payload = json.dumps({"pending_review": s["open"], "pending_at": s["at"]}, ensure_ascii=False)
                conn.execute("SELECT progress.put_volume(%s, %s, %s::jsonb, %s)", (s["book"], s["vol"], payload, "progress-sync"))
                res[k] = "ok"
            except Exception as e:  # noqa: BLE001
                res[k] = f"fail: {e}"
    return res


def _cv_name(vol: str, books: list[tuple[str, list[str]]] | None) -> str:
    """看板册号 → cv 册名。books 是这部书工作区 `books` 表的 [(现名, aliases)]：现名、旧名（aliases）、按数值相等
    （看板 `086`／`86` 对册名 `86`）都认（与交单核册名 `jobs/book_check.resolve_name` 同一口径）。
    查不到（连不上库、册表里没有）就用册号本身——各书册名都已是纯数字（殿本 11-30 起 01–99）。"""
    if books:
        from .jobs.book_check import resolve_name
        name, _ = resolve_name(str(vol), books)
        if name:
            return name
    return vol


def _ws_books(ws_id: str) -> list[tuple[str, list[str]]] | None:
    """中心库 `books` 表里这个工作区的 [(册名, aliases)]；连不上库返回 None。"""
    try:
        from .datastore.connect import connect
        from .jobs.book_check import aliases_of
        with connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT book, doc FROM books WHERE ws = ?", [ws_id])
            return [(str(n), aliases_of(d)) for n, d in cur.fetchall()]
    except BaseException as e:  # noqa: BLE001 —— 没配连库（SystemExit）也接住，按册号本身走
        print(f"提示：没读到工作区 {ws_id} 的册表（{type(e).__name__}），按看板册号当册名", file=sys.stderr)
        return None


def _skeleton(ws_id: str, root: Path) -> Path:
    """没有本地工作区时的骨架目录，足够 `guji products pack list/fetch`。"""
    d = root / ws_id
    d.mkdir(parents=True, exist_ok=True)
    (d / "workspace.yaml").write_text(f"id: {ws_id}\n", encoding="utf-8")
    (d / ".central.json").write_text(json.dumps({"ws": ws_id, "branch": "main"}), encoding="utf-8")
    return d


def fix_packs_from_stats(stale: list[dict]) -> dict[str, str]:
    """存包时已随包写了人审率（cv.packs）的册：直接转成包口径，不下包。"""
    import time
    from ._cv import connect
    res: dict[str, str] = {}
    with connect() as conn:
        for s in stale:
            k = f"{s['book']}/{s['vol']}"
            row = conn.execute("SELECT extra FROM progress.volume WHERE book_id = %s AND vol = %s", (s["book"], s["vol"])).fetchone()
            st = pack_of(row[0] if row else None, s["main"])
            if not st:
                res[k] = "fail: cv.packs 里没有这个标签"
                continue
            pack = {"label": s["main"], "cells": st["cells"], "review": st["review"], "rate": round(st["review"] / st["cells"], 5),
                    "pick": "main", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            conn.execute("SELECT progress.put_volume(%s, %s, %s::jsonb, %s)", (s["book"], s["vol"], json.dumps({"extra": {"cv.pack": pack}}, ensure_ascii=False), "A31"))
            res[k] = "ok"
    return res


def fix_packs(stale: list[dict]) -> dict[str, str]:
    """标 main 后包口径没跟上的册：存包时已算好的直接转，其余取 ★main 包重算并写看板。"""
    res: dict[str, str] = {}
    quick = [s for s in stale if s.get("from_packs")]
    if quick:
        res.update(fix_packs_from_stats(quick))
    stale = [s for s in stale if not s.get("from_packs")]
    if not stale:
        return res
    team = ensure_ai_team()
    if not team:
        res.update({f"{s['book']}/{s['vol']}": "fail: 没有 ai-team 检出且克隆失败（设 GUJI_AITEAM_REPO，或让环境能访问 open-guji-core/ai-team）" for s in stale})
        return res
    groups: dict[tuple[str, str], list[str]] = {}
    for s in stale:
        groups.setdefault((s["book"], s["ws"]), []).append(s["vol"])
    from .online_lists import _guji_cmd
    env = {**os.environ, "PATH": os.path.dirname(_guji_cmd()[0]) + os.pathsep + os.environ.get("PATH", "")}
    if os.environ.get("GUJI_DATA_TOKEN_READ"):
        env["GUJI_DATA_TOKEN"] = os.environ["GUJI_DATA_TOKEN_READ"]
    with tempfile.TemporaryDirectory(prefix="progress_sync_") as tmp:
        for (book, ws_id), vols in groups.items():
            books_tab = _ws_books(ws_id)
            names = [_cv_name(v, books_tab) for v in vols]
            ws = _skeleton(ws_id, Path(tmp))
            out = Path(tmp) / f"out_{book}"
            r = subprocess.run([sys.executable, "-u", str(team.joinpath(*RUN_PY)), "--ws", str(ws), "--vol-names", ",".join(names),
                                "--pick", "main", "--out", str(out), "--push-progress", book],
                               capture_output=True, text=True, env=env)
            ok = r.returncode == 0 and "已写" in r.stdout
            for v in vols:
                res[f"{book}/{v}"] = "ok" if ok else f"fail: {(r.stdout + r.stderr).strip()[-200:]}"
    return res


def fix_rounds(stale: list[dict]) -> dict[str, str]:
    """包口径都到齐的轮次，汇总写「迭代轮次」。包口径没到齐的等下一轮对账（先补包口径）。"""
    from .iterate.progress_rounds import auto_round
    res: dict[str, str] = {}
    for s in stale:
        k = f"{s['book']}/{s['key']}"
        if not s["packs_ready"]:
            res[k] = "wait: 本轮还有册包口径没跟上"
            continue
        rec = auto_round(s["book"], s["key"])
        res[k] = "ok" if rec else "fail: 没有可汇总的册"
    return res


def run(books: list[str] | None, fix: bool, packs: bool = True, pending_only: bool = False,
        vols: list[str] | None = None) -> int:
    from ._cv import connect
    with connect() as conn:
        stale = find_stale(*load(conn, books, vols))
    if pending_only:
        stale = {"lists": stale["lists"], "packs": [], "rounds": []}
    if vols and stale["rounds"]:
        # 迭代轮次是整书汇总，只看几册会误判「本轮到齐」；按册补时不收，等不带 --vol 的定时对账
        print(f"（给了 --vol：迭代轮次 {len(stale['rounds'])} 轮是整书汇总，这次不收）")
        stale = {**stale, "rounds": []}
    n = sum(len(v) for v in stale.values())
    print(f"落后：线上单 {len(stale['lists'])} 册、包口径 {len(stale['packs'])} 册、迭代轮次 {len(stale['rounds'])} 轮")
    for kind in ("lists", "packs", "rounds"):
        for s in stale[kind][:30]:
            print(f"  [{kind}] {json.dumps(s, ensure_ascii=False)}")
    if not fix or not n:
        return 1 if n else 0
    results: dict[str, dict] = {}
    if stale["lists"]:
        results["lists"] = fix_lists(stale["lists"])
    if stale["packs"] and packs:
        results["packs"] = fix_packs(stale["packs"])
    if stale["rounds"]:
        # 包口径刚补完就重新对一次，这样同一次运行里轮次也能收
        with connect() as conn:
            again = find_stale(*load(conn, books, vols))
        results["rounds"] = fix_rounds(again["rounds"])
    bad = 0
    for kind, rs in results.items():
        for k, v in rs.items():
            print(f"  {kind} {k}: {v}")
            bad += 0 if v.startswith(("ok", "skip", "wait")) else 1
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--book", action="append", help="只对这本书（书 id，可重复）；缺省全部")
    ap.add_argument("--vol", action="append", help="只对这一册（看板册号，按数值认，可重复；要配 --book，否则各书同号册都算）；"
                                                   "给了就不收迭代轮次")
    ap.add_argument("--fix", action="store_true", help="补落后的；不给只报告")
    ap.add_argument("--no-packs", action="store_true", help="不重算包口径（慢，要下包）")
    ap.add_argument("--pending-only", action="store_true", help="只对待审数（open 条目数＋最后变更时间），执行方定时对账后顺手跑")
    a = ap.parse_args(argv)
    if a.vol and not a.book:
        ap.error("--vol 要和 --book 一起给（不同书的册号会撞）")
    return run(a.book, a.fix, not a.no_packs, a.pending_only, a.vol)


if __name__ == "__main__":
    sys.exit(main())
