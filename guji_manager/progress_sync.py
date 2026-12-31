"""后台「文本整理」看板自动对账（A31，2026-11-08，sheldon：看板的意义是监控最新数据，所有数据都要自动更新到最新，不能每次手动改）。

看板（open-guji.com/admin/text）读 progress.volume／progress.metric。这些数靠流程各步顺手写：
标 main 钩子写 `a31.main`、包口径 `cv.pack`、迭代轮次；待审数 `pending_review`／`pending_at` 由本命令直接从条目现算。任何一步在某台机器上失败
（缺 ai-team 检出、换单后那次刷新读到旧单……），看板就停在旧数，而且没人知道。11-08 就是这样：21 册 pending_review 没刷、
第 6／7 轮人审率一直是「待统计」、顶栏停在第 5 轮。

本命令不信任何一步：每次对一遍中心库里的事实，落后的就补：

  1. 待审数：中心库 `pending_live`＋`pending_vol_at`（旧库退回视图 `pending_current`）里该册 open 条目数 ≠ progress.volume.pending_review，
     或最后一次条目变更时间 ≠ pending_at → 直接写这两个数（11-27 起，待审清理计划 2.7：没有 rev／批次，
     看板不再比线上单 rev，也不再调 cv `progress_report.py`）。
  2. `a31.main` 的标签 ≠ `cv.pack` 的标签（标 main 后包口径没跟上）
     → 取 ★main 包重算并写看板（ai-team `按包统计人审率/run.py --pick main --push-progress`；没有 ai-team 检出就浅克隆一份）。
  3. 某一轮的所有标 main 的册包口径都到了，但「迭代轮次」里这一轮还是占位（没有人审率）
     → `auto_round` 汇总写回。

  4. 看板顶层列补写（12-21 SCADA 巡检，算人审率要分母）：★main 包有统计、但 `cells_total`（全册格数）／`human_judged`（现文里人裁过的格数）
     没写或与包不符 → 补；`stage` 只在空着时补（有 frozen_version 记 released，其余有 main 包记 pipeline，rough／fine 人定不覆盖）。
  5. 局部页包（12-21）：★main 包里 `seed_admit/`、`char_decide/` 并存（老册局部重跑几页），旧版统计只数其中一个目录，cv.pack.cells 偏小
     （史記 03／04／15／22／32／33／38）→ 下包（只解这两步）按「新旧并页」整册口径重数，写回 cv.packs／cv.pack／顶层列。
     检查过没问题的记 `cv.pack_checked`，不重复读包清单。`--recount` 不管有没有疑点，按给的 --book／--vol 全部重数（补 human_judged 用）。

幂等：没有落后的册什么都不做。可以每小时跑，也可以标 main 之后跑。

  guji-manager progress-sync                    # 只报告哪里落后（退出码 1＝有落后）
  guji-manager progress-sync --fix              # 报告并补
  guji-manager progress-sync --fix --book 96mid1ogzk --no-packs
  guji-manager progress-sync --fix --pending-only   # 只刷待审数（执行方在待审条目对账后定时跑）
  guji-manager progress-sync --fix --book 96mid1ogzk --vol 86 --vol 96   # 只补这几册（不收迭代轮次，那是整书的）
  guji-manager progress-sync --fix --recount --book 988g3f0wsu          # 整书下包重数全册格数／待审／人裁格（慢，一本一次）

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
from .pack_stats import board_fields, count, human_ruled_keys, mixed_decide, merged, pack_of, partial, raw_pages
from .volkey import number_key

AITEAM_URL = "https://github.com/open-guji-core/ai-team"
RUN_PY = ("domain", "CV", "质检", "按包统计人审率", "run.py")


# ---------------------------------------------------------------- 找落后的（纯函数，可测）

#: 册号比较口径：纯数字去前导零（看板 `01`、条目 `001` 是同一册；11-27 册号位数还在统一中）。见 `volkey.number_key`。
vol_key = number_key


def find_stale(vols: list[dict], lists: dict, rounds: dict) -> dict:
    """vols：progress.volume 行 {book, vol, ws, pending_review, pending_at, extra}；
    lists：{(book, vol_key): {"open": open 条目数, "at": 最后变更时间}}（`vol_pending` 现算）；
    rounds：{(book, key): {"rate": 人审率或 None, "verdict": 结论或 None}}。
    返回 {"lists": [...], "packs": [...], "rounds": [...]}，每项是能直接交给补的函数的一条记录。"""
    out: dict = {"lists": [], "packs": [], "rounds": [], "fill": []}
    books_with_lists = {b for b, _ in lists}      # 条目表里至少有这部书的别的册＝这部书的条目表读到了；整部书都没行不补 0（可能是还没同步）
    by_round: dict = {}
    for v in vols:
        book, vol, ex = v["book"], v["vol"], v.get("extra") or {}
        live = lists.get((book, vol_key(vol)))
        if live is None and v.get("pending_review") and book in books_with_lists:
            # 条目表里没这册任何行（从没开过待审单），看板却写着待审数＝旧口径残留（康熙第 20 册 5,920，12-22 查出）；现算口径就是 0
            live = {"open": 0, "at": None}
        if live and (live["open"] != v.get("pending_review") or live["at"] != v.get("pending_at")):
            out["lists"].append({"book": book, "vol": vol, "open": live["open"], "at": live["at"],
                                 "board": v.get("pending_review"), "board_at": v.get("pending_at")})
        main = (ex.get("a31.main") or {}).get("label")
        if not main:
            continue
        fields = board_fields(ex, main, v)
        if fields:
            out["fill"].append({"book": book, "vol": vol, "fields": fields})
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


ALERT_REL, ALERT_ABS = 0.10, 50


def pending_alerts(stale_lists: list[dict], rel: float = ALERT_REL, absn: int = ALERT_ABS) -> list[dict]:
    """看板待审数与条目表现算 open 数对不上的册：差 > absn 格且差 > rel×较大者才算（只告警，不写）。"""
    out = []
    for s in stale_lists:
        a, b = int(s.get("board") or 0), int(s.get("open") or 0)
        d = abs(a - b)
        if d > absn and d > rel * max(a, b):
            out.append({"book": s["book"], "vol": s["vol"], "board": a, "live": b, "diff": d, "board_at": s.get("board_at")})
    return sorted(out, key=lambda x: -x["diff"])


def board_refreshed_at(conn) -> str | None:
    """看板待审数最后一次被写的时间（field_meta.pending_review.at 的最大值）；读不到 None。"""
    try:
        r = conn.execute("SELECT max(json_extract(field_meta, '$.pending_review.at')) FROM progress.volume").fetchone()
        return str(r[0]) if r and r[0] else None
    except Exception:  # noqa: BLE001
        return None


def vol_match(vol: str, want: list[str] | None) -> bool:
    """--vol 过滤：按数值认（`--vol 86` 对看板 `86`／`086`），非数字册号原样比。"""
    return not want or vol_key(vol) in {vol_key(w) for w in want}


def vol_pending(conn) -> list[tuple]:
    """每册 (book, vol, open 条目数, 最后变更时间)。最后变更时间＝该册全部条目当前版本的 max(at)（含已关的）。
    中心库 12-21 起有 `pending_vol_at`（每册一行，触发器维护）＋`pending_live`：读两张小表；没有时（旧库）扫视图
    `pending_current`（每次读全部历史，12-20 一次约 45 万行）。两种口径 12-21 线上 377 册逐册核过相等。"""
    from .review.pending_items import has_table
    if has_table(conn, "pending_vol_at") and has_table(conn, "pending_live"):
        # 12-22 起中心库读口拒整表 GROUP BY（plan_rejected，看板刷新因此停摆）：按册（book＋state 走索引）逐册读，一次一册
        books = sorted({r[0] for r in conn.execute("SELECT DISTINCT book FROM pending_vol_at").fetchall() if r[0]})
        n_open: dict = {}
        at: dict = {}
        for b in books:
            for book, vol, n in conn.execute(
                    "SELECT book, vol, count(*) FROM pending_live WHERE book = ? AND state = 'open' GROUP BY vol", [b]).fetchall():
                n_open[(book, vol)] = int(n or 0)
            for book, vol, a in conn.execute(
                    "SELECT book, vol, max(at) FROM pending_vol_at WHERE book = ? GROUP BY vol", [b]).fetchall():
                at[(book, vol)] = a
        return [(b, v, n_open.get((b, v), 0), at.get((b, v))) for b, v in sorted(set(at) | set(n_open))]
    return conn.execute("SELECT book, vol, sum(CASE WHEN state = 'open' THEN 1 ELSE 0 END), max(at) FROM pending_current "
                        "GROUP BY book, vol").fetchall()


def load(conn, books: list[str] | None = None, vols_want: list[str] | None = None) -> tuple[list[dict], dict, dict]:
    """从中心库取三份事实。vols_want 只留这几册的看板行（其余行不报不补）。"""
    vols = [dict(zip(("book", "vol", "ws", "pending_review", "pending_at", "extra", "cells_total", "human_judged", "stage",
                      "frozen_version"), r)) for r in conn.execute(
        "SELECT book_id, vol, ws, pending_review, pending_at, extra, cells_total, human_judged, stage, frozen_version "
        "FROM progress.volume").fetchall()]
    lists: dict = {}
    for book, vol, n_open, at in vol_pending(conn):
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
    from .datastore import archived
    arch = archived.load(conn)                        # 整本归档的书不对账、不补、不告警（12-30 用户定）
    if arch:
        vols = [v for v in vols if v["book"] not in arch]
        lists = {k: v for k, v in lists.items() if k[0] not in arch}
        rounds = {k: v for k, v in rounds.items() if k[0] not in arch}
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
            row = conn.execute("SELECT extra, cells_total, human_judged, stage, frozen_version FROM progress.volume "
                               "WHERE book_id = %s AND vol = %s", (s["book"], s["vol"])).fetchone()
            st = pack_of(row[0] if row else None, s["main"])
            if not st:
                res[k] = "fail: cv.packs 里没有这个标签"
                continue
            pack = {"label": s["main"], "cells": st["cells"], "review": st["review"], "rate": round(st["review"] / st["cells"], 5),
                    "pick": "main", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            cur = dict(zip(("cells_total", "human_judged", "stage", "frozen_version"), row[1:]))
            conn.execute("SELECT progress.put_volume(%s, %s, %s::jsonb, %s)",
                         (s["book"], s["vol"], json.dumps({"extra": {"cv.pack": pack}, **board_fields(row[0], s["main"], cur)}, ensure_ascii=False), "A31"))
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
    # 不再把 GUJI_DATA_TOKEN 换成只读令牌：下面 run.py 带 --push-progress 要写看板，换成 READ 会 403「令牌 read 不能写分支 main」（12-20 全唐文 032/078）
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


def fix_fill(stale: list[dict]) -> dict[str, str]:
    """顶层列（cells_total／human_judged／stage）按 ★main 包的统计补写。"""
    from ._cv import connect
    res: dict[str, str] = {}
    with connect() as conn:
        for s in stale:
            k = f"{s['book']}/{s['vol']}"
            try:
                conn.execute("SELECT progress.put_volume(%s, %s, %s::jsonb, %s)",
                             (s["book"], s["vol"], json.dumps(s["fields"], ensure_ascii=False), "progress-sync"))
                res[k] = "ok " + ",".join(f"{a}={b}" for a, b in s["fields"].items())
            except Exception as e:  # noqa: BLE001
                res[k] = f"fail: {e}"
    return res


def find_recount(vols: list[dict], force: bool = False) -> tuple[list[dict], list[dict]]:
    """要下包重数的册。→ (recount, checked)。
    force（--recount）：给定范围内有 ★main 包的册全重数。否则只查「包统计没有页数标记、也没检查过」的册：读它 main 包的清单
    （只几 KB），seed_admit／char_decide 并存的是局部页包留下的旧数（口径见 `pack_stats.mixed_decide`）→ recount；
    并存不了的（单目录，旧版也数对了）→ checked，记 `cv.pack_checked` 免得下次再读清单。"""
    from .datastore import packs as P
    rec, chk = [], []
    for v in vols:
        ex = v.get("extra") or {}
        main = (ex.get("a31.main") or {}).get("label")
        st = pack_of(ex, main)
        if not (main and st):
            continue
        item = {"book": v["book"], "vol": v["vol"], "ws": v.get("ws") or v["book"], "main": main}
        if force:
            rec.append({**item, "why": "--recount"})
            continue
        if st.get("pages") is not None or ex.get("cv.pack_checked") == main:
            continue
        try:
            man = P.pack_manifest(_cv_name(v["vol"], _ws_books(item["ws"])), main, ws=item["ws"])
        except Exception as e:  # noqa: BLE001 —— 读不到清单不挡别的册
            print(f"提示：{v['book']}/{v['vol']} 没读到 main 包清单（{str(e)[:80]}），这次不查", file=sys.stderr)
            continue
        (rec if mixed_decide(man) else chk).append({**item, "why": "seed_admit／char_decide 并存"})
    return rec, chk


def fix_checked(items: list[dict]) -> dict[str, str]:
    from ._cv import connect
    res: dict[str, str] = {}
    with connect() as conn:
        for s in items:
            conn.execute("SELECT progress.put_volume(%s, %s, %s::jsonb, %s)",
                         (s["book"], s["vol"], json.dumps({"extra": {"cv.pack_checked": s["main"]}}, ensure_ascii=False), "progress-sync"))
            res[f"{s['book']}/{s['vol']}"] = "ok（单目录，旧数没错）"
    return res


def fix_recount(items: list[dict]) -> dict[str, str]:
    """下 ★main 包（只解 seed_admit／char_decide），按「新旧并页」整册重数，写回 cv.packs／cv.pack／顶层列。"""
    import shutil
    import time
    from ._cv import connect
    from .datastore import packs as P
    res: dict[str, str] = {}
    names = {(s["book"], s["vol"]): _cv_name(s["vol"], _ws_books(s["ws"])) for s in items}
    ruled_by: dict[str, tuple] = {}
    for ws_id in sorted({s["ws"] for s in items}):           # 每个工作区一趟查完；查不到就不写 human_judged、待审也不扣
        nm = sorted({names[(s["book"], s["vol"])] for s in items if s["ws"] == ws_id})
        ruled_by[ws_id] = (human_ruled_keys(nm, ws=ws_id), human_ruled_keys(nm, human_only=True, ws=ws_id))
    old_ws = os.environ.get("GUJI_WORKSPACE")
    with tempfile.TemporaryDirectory(prefix="progress_recount_") as tmp:
        try:
            for s in items:
                k, name = f"{s['book']}/{s['vol']}", names[(s["book"], s["vol"])]
                ruled, human = ruled_by[s["ws"]]
                os.environ["GUJI_WORKSPACE"] = str(_skeleton(s["ws"], Path(tmp) / "ws"))
                dest = Path(tmp) / "p" / f"{s['book']}-{s['vol']}"
                try:
                    P.fetch_products(name, dest, label=s["main"], steps=["seed_admit", "char_decide"])
                    stat = count(dest, name, ruled, human)
                    if not stat or not stat["cells"]:
                        res[k] = "fail: 包里没有 seed_admit／char_decide 的页"
                        continue
                    if human is None:
                        stat.pop("judged", None)
                    total = raw_pages(dest, name)
                    if partial(stat, total):
                        res[k] = f"fail: 仍是局部页包（定字 {stat['pages']}／原图 {total} 页），不写"
                        continue
                    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    with connect() as conn:
                        row = conn.execute("SELECT extra, cells_total, human_judged, stage, frozen_version FROM progress.volume "
                                           "WHERE book_id = %s AND vol = %s", (s["book"], s["vol"])).fetchone()
                        ex = (row[0] if row else None) or {}
                        packs = merged(ex.get("cv.packs"), s["main"], stat, at)
                        pack = {"label": s["main"], "cells": stat["cells"], "review": stat["review"],
                                "rate": round(stat["review"] / stat["cells"], 5), "pick": "main", "at": at}
                        cur = dict(zip(("cells_total", "human_judged", "stage", "frozen_version"), row[1:])) if row else {}
                        payload = {"extra": {"cv.packs": packs, "cv.pack": pack, "cv.pack_checked": s["main"]},
                                   **board_fields({"cv.packs": packs}, s["main"], cur)}
                        conn.execute("SELECT progress.put_volume(%s, %s, %s::jsonb, %s)",
                                     (s["book"], s["vol"], json.dumps(payload, ensure_ascii=False), "progress-sync"))
                    was = (ex.get("cv.pack") or {}).get("cells")
                    res[k] = f"ok 全册 {stat['cells']} 格（旧 {was}）待审 {stat['review']} 人裁 {stat.get('judged')} 页 {stat['pages']}"
                except Exception as e:  # noqa: BLE001
                    res[k] = f"fail: {str(e)[:200]}"
                finally:
                    shutil.rmtree(dest, ignore_errors=True)
        finally:
            if old_ws is None:
                os.environ.pop("GUJI_WORKSPACE", None)
            else:
                os.environ["GUJI_WORKSPACE"] = old_ws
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
        vols: list[str] | None = None, recount: bool = False) -> int:
    from ._cv import connect
    with connect() as conn:
        loaded = load(conn, books, vols)
        stale = find_stale(*loaded)
    recs: list[dict] = []
    checked: list[dict] = []
    if not pending_only and packs:
        if recount and not books:
            print("--recount 要和 --book 一起给（整库下包太慢）", file=sys.stderr)
            return 2
        recs, checked = find_recount(loaded[0], force=recount)
    if pending_only:
        stale = {"lists": stale["lists"], "packs": [], "rounds": [], "fill": []}
    if vols and stale["rounds"]:
        # 迭代轮次是整书汇总，只看几册会误判「本轮到齐」；按册补时不收，等不带 --vol 的定时对账
        print(f"（给了 --vol：迭代轮次 {len(stale['rounds'])} 轮是整书汇总，这次不收）")
        stale = {**stale, "rounds": []}
    n = sum(len(v) for v in stale.values()) + len(recs) + len(checked)
    print(f"落后：线上单 {len(stale['lists'])} 册、包口径 {len(stale['packs'])} 册、迭代轮次 {len(stale['rounds'])} 轮、"
          f"顶层列 {len(stale['fill'])} 册、局部页包重数 {len(recs)} 册（查过无事 {len(checked)} 册）")
    full_lists = stale["lists"]
    alerts = pending_alerts(full_lists)
    if alerts:
        with connect() as _c:
            ref = board_refreshed_at(_c)
        print(f"WARN 看板待审数与现算对不上的 {len(alerts)} 册（差 >{ALERT_ABS} 格且 >{int(ALERT_REL * 100)}%），"
              f"看板待审数最后刷新 {ref or '（读不到）'}；只告警，不改数据（刷新：progress-sync --fix --pending-only）")
        for a in alerts[:15]:
            print(f"  WARN {a['book']}/{a['vol']} 看板 {a['board']} 现算 {a['live']} 差 {a['diff']}（看板条目时间 {a['board_at']}）")
    for kind in ("lists", "packs", "rounds", "fill"):
        for s in stale[kind][:30]:
            print(f"  [{kind}] {json.dumps(s, ensure_ascii=False)}")
    for s in recs[:30]:
        print(f"  [recount] {json.dumps(s, ensure_ascii=False)}")
    if not fix or not n:
        return 1 if n - len(checked) else 0
    results: dict[str, dict] = {}
    if stale["lists"]:
        results["lists"] = fix_lists(stale["lists"])
    if stale["packs"] and packs:
        results["packs"] = fix_packs(stale["packs"])
    if recs:
        results["recount"] = fix_recount(recs)       # 先重数：它会把顶层列一并写对，下面的 fill 再对一遍
    if checked:
        results["checked"] = fix_checked(checked)
    if stale["fill"] or recs or stale["packs"]:
        with connect() as conn:
            again = find_stale(*load(conn, books, vols))
        if again["fill"]:
            results["fill"] = fix_fill(again["fill"])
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
    ap.add_argument("--recount", action="store_true", help="给定 --book（可加 --vol）范围内有 main 包的册全部下包重数（全册格数／待审／人裁格）")
    a = ap.parse_args(argv)
    if a.vol and not a.book:
        ap.error("--vol 要和 --book 一起给（不同书的册号会撞）")
    return run(a.book, a.fix, not a.no_packs, a.pending_only, a.vol, a.recount)


if __name__ == "__main__":
    sys.exit(main())
