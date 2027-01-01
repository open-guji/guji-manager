#!/usr/bin/env python3
"""定时批量收单（GM4）：读网站票 → 对每本有新票的书跑 ``guji collect`` → 有新落格的册触发网站发布。

不需要 AI：全是确定性命令。给 GitHub Action（.github/workflows/collect-all.yml）和手工都能用。

做什么（每本书）：
1. 查 web_inbox，找出有 cellreview 票的书（``--exclude`` 里的不管，如殿本、全唐文由原线程管）。
2. 建工作区目录（``<WS_ROOT>/<ws 目录名>/.central.json``），没拉过库就 ``guji db pull``（整拉）；本地有（actions/cache 带回来的）
   就不在这里拉——``guji collect`` 有新票时自己先增量拉（``db pull`` 按基准 rev 只取之后改了的文件），没新票连库都不碰。
3. ``guji collect --books auto --new-votes-only``（GM4 12-02 提速）：只收读票游标（工作区 ``reports/_collect/inbox_cursor/``）
   之后有新票的册和上趟欠收的册，没新票秒结束；游标没有或读坏回全量。``COLLECT_FULL=1`` 回旧做法（全量＋``--fresh``）。
4. 被「现格字块图拿不到」挡住的册：``guji source pull`` + ``guji products pack fetch --label rev-<单版>``，重试一次。
5. 本轮有写人裁／写 book-text 的册：触发 kaiyuanguji-web 的 proofing-sync（只发这些册）。
6. 把每本书的票账、被挡的册、要书线确认的格写进 ``$GITHUB_STEP_SUMMARY``（没有就打印）。

环境变量：GUJI_DATA_TOKEN_PROD／_READ（中心库）、GUJI_BOOK_TEXT（book-text 检出，已在 dev）、
GUJI_ACTOR（缺省 GM4）、GH_TOKEN_WEB（能触发 kaiyuanguji-web workflow 的令牌；缺省用 gh 当前登录）。
用法：python scripts/collect_all.py --ws-root ~/ws [--exclude 96mid1ogzk,995ejelvk0] [--only 988g3f0wsu] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_EXCLUDE = "96mid1ogzk,995ejelvk0"   # 殿本、全唐文：原收单线程在管


def sh(cmd, cwd=None, env=None, check=False, timeout=3300):
    t0 = time.time()
    r = subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True, timeout=timeout)
    out = (r.stdout or "") + (r.stderr or "")
    print(f"[用时 {time.time() - t0:.0f}s rc={r.returncode}] {' '.join(str(c) for c in cmd)[:160]}", flush=True)   # 看哪一步慢（12-01 一轮 50 分钟）
    if check and r.returncode:
        raise SystemExit(f"命令失败：{' '.join(cmd)}\n{out[-2000:]}")
    return r.returncode, out


def books_with_votes(exclude: set[str]) -> dict[str, int]:
    from guji_manager.datastore.d1conn import connect
    c = connect("main")
    rows = c.execute("select book, count(*) from web_inbox where kind='cellreview' group by book").fetchall()
    out = {r[0]: r[1] for r in rows if r[0] and r[0] not in exclude}
    # 12-13 起网站精校票存 text_decision：只在那边有票的书（新书）也要进名单
    from guji_manager.feedback.web_inbox import BALLOT_TOPS_SQL, ballot_tops
    try:
        tops = ballot_tops(c.execute(BALLOT_TOPS_SQL).fetchall())
    except Exception as e:  # noqa: BLE001 —— 读不到只丢这一路，web_inbox 那路照用
        print(f"[collect-all] 读不到网站票所在书（{type(e).__name__}: {str(e)[:200]}），只用 web_inbox", flush=True)
        tops = {}
    for b in tops:
        if b not in exclude:
            out.setdefault(b, 0)
    return out


LEDGER_REPORT = ("收件箱票", "旧单挡下", "有效票", "票早于人裁", "写人裁", "已一致", "写book-text")


def ledger_lines(led, num) -> list[str]:
    """真收摘要里的票账：逐册＋合计，七项口径（12-02 定）。单位见 collect.LEDGER_COLS：票按人×格；让位、写人裁、已一致、写book-text 按格。
    只在有票的册出一行（全 0 的册不列，免得 60 册刷屏）；没有册进 collect 就写一句。"""
    def fmt(rows):
        return "｜".join(f"{k.replace('票早于人裁', '让位')} {sum(num(r, k) for r in rows)}" for k in LEDGER_REPORT)
    if not led:
        return ["  票账：本趟没有册进 collect"]
    out = ["  票账（七项：收件箱票｜旧单挡下｜有效票｜让位｜写人裁｜已一致｜写book-text）："]
    for r in led:
        if any(num(r, k) for k in LEDGER_REPORT):
            out.append(f"  - 册 {r['册']}：{fmt([r])}")
    out.append(f"  - 合计：{fmt(led)}")
    return out


def ws_index() -> dict[str, tuple[str, str]]:
    """书 ID → (中心库工作区 id, 工作区目录名)。工作区 id 多数等于书 ID，但殿本（siku-zongmu）、北行（beixing-guben）是短 id：
    书 ID 取自 ① 工作区 id 本身像书 ID ② 目录名 `<书ID>-<书名>` 的前缀 ③ workspace.yaml 的 text_id。"""
    import re
    from guji_manager.datastore.d1conn import connect
    c = connect("main")
    pat = re.compile(r"[0-9a-z]{10}")
    out: dict[str, tuple[str, str]] = {}
    for ws_id, dir_name, doc in c.execute("select ws, dir, doc from workspaces").fetchall():
        ids = []
        if pat.fullmatch(ws_id or ""):
            ids.append(ws_id)
        head = (dir_name or "").split("-", 1)[0]
        if pat.fullmatch(head):
            ids.append(head)
        if isinstance(doc, dict) and isinstance(doc.get("text_id"), str):
            ids.append(doc["text_id"])
        for b in ids:
            out.setdefault(b, (ws_id, dir_name))
    return out


def sync_failed(ws: Path) -> bool:
    """本趟结果 json（``runs/<时间>.json``，每册一条 ``{status, why}``）里有没有「推库失败」：collect 把 ``guji db sync``
    四次都失败记成 blocked，台账只剩 ``blocked``、整个 job 却报成功（01-01 康熙书仓推送 403）。"""
    runs = Path(ws) / "reports" / "_collect" / "runs"
    fs = sorted(p for p in runs.glob("*.json") if not p.name.endswith(".result.json")) if runs.exists() else []
    if not fs:
        return False
    try:
        doc = json.loads(fs[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return any(isinstance(v, dict) and "db sync 四次都失败" in str(v.get("why") or "") for v in doc.values()) if isinstance(doc, dict) else False


def book_text_path(book_id: str) -> str:
    return f"Book/{book_id[-3]}/{book_id[-2]}/{book_id[-1]}/{book_id}"


def ensure_workspace(ws_root: Path, ws_id: str, dir_name: str, env) -> Path:
    ws = ws_root / dir_name
    from guji_manager.datastore import archived, gitmode
    import shutil
    is_git_book = gitmode.actions_ready() and ws_id in archived.git_books()
    if ws.exists() and not is_git_book and (ws / ".git").exists():
        # 书撤回中心库模式（或没配令牌）：跨轮缓存里带 .git 的旧书仓目录要清，否则照旧走书仓；有没推的改动就报错别删
        bad = gitmode.unsaved(ws)
        if bad:
            raise RuntimeError(f"{ws_id} 缓存里的书仓目录有没推的改动，不清：{bad}")
        shutil.rmtree(ws)
    if is_git_book:
        # 书仓为真源（git 模式）：克隆书仓当工作区；GUJI_WORKSPACE 指它，账读书仓文件，db pull／push 走 git
        if ws.exists() and not (ws / ".git").exists():
            shutil.rmtree(ws)                  # 跨轮缓存里旧的 D1 工作区目录（有 .central.json、没 .git）：清掉再克隆
        gitmode.clone_or_pull(ws, dir_name)
        if not os.environ.get("COLLECT_DRY"):
            gitmode.check_push_access(ws)        # 演练不写；真收先核推送权限，别收完才发现推不上去（01-01 康熙 403）
        env["GUJI_WORKSPACE"] = str(ws)
        return ws
    env.pop("GUJI_WORKSPACE", None)
    reset = {x.strip() for x in os.environ.get("COLLECT_RESET_WS", "").split(",") if x.strip()}
    do_reset = bool(reset & {ws_id, dir_name, dir_name.split('-')[0]})
    ws.mkdir(parents=True, exist_ok=True)
    marker = ws / ".central.json"
    if not marker.exists():
        marker.write_text(json.dumps({"ws": ws_id, "branch": "main"}), encoding="utf-8")
    data_home = Path(env.get("GUJI_DATA_HOME", str(Path.home() / ".guji-data")))
    if do_reset and (data_home / "main" / ws_id / "feedback").exists() and marker.exists():
        # 手动 reset_ws：缓存里的本地副本带未推改动／字形库缩水时，强拉一次（中心库为准、丢本地未推；只增量拉，不重下整库；字形库会重建约 2 分钟）
        rc_, out_ = sh(["guji", "db", "pull", "--force", "-w", str(ws)], env=dict(env, GUJI_DATA_TOKEN=env.get("GUJI_DATA_TOKEN_READ") or env.get("GUJI_DATA_TOKEN", "")), timeout=3000)
        print(f"（COLLECT_RESET_WS：{ws_id} 强拉 rc={rc_}）", flush=True)
    if not (data_home / "main" / ws_id / "feedback").exists():
        e = dict(env, GUJI_DATA_TOKEN=env.get("GUJI_DATA_TOKEN_READ") or env.get("GUJI_DATA_TOKEN", ""))
        for k in range(6):                          # 中心库偶发 5xx／超时（12-01 Worker 访问 D1 随机 500）：拉库幂等，多试几次
            rc, out = sh(["guji", "db", "pull", "-w", str(ws)], env=e, timeout=3000)
            if rc:                                  # 本地有未推文件会挡 pull；中心库为准，强拉
                rc, out = sh(["guji", "db", "pull", "--force", "-w", str(ws)], env=e, timeout=3000)
            if not rc:
                break
            time.sleep(10 * (k + 1))
        if rc:
            raise RuntimeError(f"db pull 失败：{out[-500:]}")
    return ws


BUSY_SKIP_STATES = {"submitted", "ran", "gated", "promoted", "landed"}   # planned 当 idle


def recompute_skips(ws_id: str, ws: Path, env, now=None):
    """W5：按重算账动态排除（设计第五节）。每册调 ``guji recompute status <工作区> <册> --json``：
    busy 且 state 在 submitted/ran/gated/promoted/landed 的册本轮跳过；idle、planned、excluded（只记一行）照收。读不到账（命令不存在、超时、退出码 2／unknown、输出不是 JSON）
    一律按「不排除」退化并在摘要写警告，不让整轮失败。busy 超过 6 小时在摘要报书线（不能饿死收单）。
    返回 (跳过的册列表, 摘要行列表)。"""
    import datetime as _dt
    from concurrent.futures import ThreadPoolExecutor
    now = now or _dt.datetime.now(_dt.timezone.utc)
    try:
        from guji_manager.datastore.workcopy import data_dir
        vols = sorted(q.stem for q in (data_dir(ws) / "books").glob("*.yaml"))
    except (Exception, SystemExit) as e:            # noqa: BLE001 —— data_dir 没迁中心库时 SystemExit
        return [], [f"  ⚠ 重算状态：读不到册表（{type(e).__name__}），不排除"]
    if not vols:
        return [], []

    def one(v):
        try:
            rc, out = sh(["guji", "recompute", "status", ws_id, v, "--json"], env=env, timeout=60)
            if rc:
                return v, None, f"rc={rc}"
            return v, json.loads([l for l in out.splitlines() if l.strip()][-1]), ""
        except Exception as e:                      # noqa: BLE001 —— 超时、命令不存在、输出不是 JSON
            return v, None, type(e).__name__

    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(one, vols))
    skip, notes, unknown, info = [], [], [], []
    for v, st, err in res:
        if not st or st.get("status") not in ("idle", "busy", "excluded"):
            unknown.append(v)
            continue
        if st["status"] == "excluded":              # 排除名单只管自动重算，收单照常收，只记一行（GM2 12-03 定）
            info.append(f"  - 册 {v}：在自动重算排除名单（{st.get('reason') or '无原因'}，{st.get('by') or '?'}，到期 {st.get('expires_at') or '不限'}），收单照收")
        elif st["status"] == "busy" and st.get("state") in BUSY_SKIP_STATES:
            skip.append(v)
            late = ""
            try:
                if now - _dt.datetime.fromisoformat(str(st["since"]).replace("Z", "+00:00")) > _dt.timedelta(hours=6):
                    late = "；已超 6 小时，请报书线"
            except (KeyError, ValueError):
                pass
            notes.append(f"  - 册 {v}：重算中 {st.get('state')}，自 {st.get('since')}{late}")
    out = []
    if info:
        out.append(f"  重算状态：{len(info)} 册在自动重算排除名单（收单照收）")
        out += info[:20] + ([f"  - …另 {len(info) - 20} 册"] if len(info) > 20 else [])
    if skip:
        out.append(f"  重算状态：本轮跳过 {len(skip)} 册")
        out += notes
    if unknown:
        out.append(f"  ⚠ 重算状态：{len(unknown)} 册读不到（命令不存在、超时或账不可读），按不排除处理（静态 COLLECT_EXCLUDE 仍有效）")
    return skip, out


def newest_ledger(ws: Path):
    runs = ws / "reports" / "_collect" / "runs"
    fs = sorted(runs.glob("*.ledger.tsv"), key=lambda p: p.stat().st_mtime) if runs.exists() else []
    if not fs:
        return []
    lines = [l.split("\t") for l in fs[-1].read_text(encoding="utf-8").splitlines()]
    hdr = lines[0]
    return [dict(zip(hdr, r)) for r in lines[1:] if r and r[0] and r[0] != "合计"]


def _extra_for(a, book_id):
    out = a.extra.split()
    for part in a.book_args.split(";"):
        k, _, v = part.partition("=")
        if k.strip() == book_id:
            out += v.split()
    return out


def run_collect(ws: Path, book_id: str, book_text: str, env, extra):
    full = env.get("COLLECT_FULL", "").strip().lower() in ("1", "true", "yes")
    dry = env.get("COLLECT_DRY", "").strip().lower() in ("1", "true", "yes")      # 演练：全量＋--dry-run，不写库、不动游标
    cmd = ["guji", "collect", "--books", "auto", "-w", str(ws), "--book-text", book_text,
           "--text-id", book_id, "-j", "4", "--no-publish", "--auto-h-batches"] + (["--fresh"] if (full or dry) else ["--new-votes-only"]) \
        + (["--dry-run"] if dry else []) + extra
    # 演练是全量（--fresh），史記要超过 55 分钟；job 上限 120 分钟，留出装环境和 db pull 的时间
    return sh(cmd, env=env, timeout=18000 if (dry or full) else 3300)


def main():
    # Actions runner 上 git 没有身份，book-text worktree 里 commit 会 exit 128「Author identity unknown／empty ident name」
    # （殿本册04 演练查出，GM4 12-02）。只补缺省，不覆盖调用方自己设的。
    for k, v in (("GIT_AUTHOR_NAME", "guji-collect-all"), ("GIT_COMMITTER_NAME", "guji-collect-all"),
                 ("GIT_AUTHOR_EMAIL", "collect-all@users.noreply.github.com"),
                 ("GIT_COMMITTER_EMAIL", "collect-all@users.noreply.github.com")):
        os.environ.setdefault(k, v)
    ap = argparse.ArgumentParser()
    ap.add_argument("--ws-root", default=str(Path.home() / "ws"))
    ap.add_argument("--exclude", default=os.environ.get("COLLECT_EXCLUDE", DEFAULT_EXCLUDE), help="不收的书 ID（逗号分隔；也读环境变量 COLLECT_EXCLUDE）")
    ap.add_argument("--only", default="", help="只做这些书 ID（逗号分隔）")
    ap.add_argument("--extra", default=os.environ.get("COLLECT_EXTRA_ARGS", ""), help="原样附给 guji collect（所有书）")
    ap.add_argument("--book-args", default=os.environ.get("COLLECT_BOOK_ARGS", ""),
                    help="按书附加参数：`书id=参数串;书id=参数串`，如 `98y6h42f41=--rev 1-r2 --pack rev-1-r2`")
    ap.add_argument("--dry-run", action="store_true", help="只列出要处理的书，不动任何东西")
    ap.add_argument("--no-publish", action="store_true")
    a = ap.parse_args()

    env = dict(os.environ)
    env.setdefault("GUJI_ACTOR", "GM4")
    env.setdefault("GUJI_DATA_URL", "https://data.open-guji.com")
    if env.get("GUJI_DATA_TOKEN_PROD"):
        env["GUJI_DATA_TOKEN"] = env["GUJI_DATA_TOKEN_PROD"]
    book_text = env.get("GUJI_BOOK_TEXT", "")
    ws_root = Path(a.ws_root).expanduser()

    voted = books_with_votes({x for x in a.exclude.split(",") if x})
    only = {x for x in a.only.split(",") if x}
    if only:
        voted = {k: v for k, v in voted.items() if k in only}
    dirs = ws_index()
    summary = ["# 定时收单", ""]
    from guji_manager.datastore import archived
    arch = archived.load()
    for book_id in sorted(voted):
        rec = arch.get(book_id) or arch.get((dirs.get(book_id) or ("",))[0])
        if rec:                                      # 已整本归档：不收、不算失败（12-30 用户定）
            line = f"- {book_id}：{archived.skip_reason(rec, archived.new_tickets(rec))}"
            print(f"[collect-all] {line[2:]}", flush=True)
            summary.append(line)
            del voted[book_id]
    print("有票的书：", voted)
    if a.dry_run:
        return
    publish: dict[str, set[str]] = {}
    failed: list[str] = []                           # 有书出错或发站触发失败：整个 workflow 标红
    for book_id in sorted(voted):
        if book_id not in dirs:
            summary.append(f"- {book_id}：中心库 workspaces 里没有，跳过（票 {voted[book_id]} 条）")
            continue
        try:
            ws_id, dir_name = dirs[book_id]        # 工作区 id 不一定等于书 ID（殿本、北行是短 id）；collect、book-text 仍用书 ID
            ws = ensure_workspace(ws_root, ws_id, dir_name, env)
            runs = ws / "reports" / "_collect" / "runs"
            before = {p.name for p in runs.glob("*.ledger.tsv")} if runs.exists() else set()
            rskip, rnotes = recompute_skips(ws_id, ws, env)
            summary += rnotes
            benv = env
            if rskip:
                prev = env.get("GUJI_COLLECT_SKIP_VOLS", "")
                benv = dict(env, GUJI_COLLECT_SKIP_VOLS=(prev + ";" if prev else "") + f"{book_id}:{','.join(rskip)}")
            rc, out = run_collect(ws, book_id, book_text, benv, _extra_for(a, book_id))
            after = {p.name for p in runs.glob("*.ledger.tsv")} if runs.exists() else set()
            if rc and not (after - before) and "会让账本缩水" in out:
                # 字形库缩水保护（缓存里 glyph.db 没重建）：强拉一次重建后重跑，免得每轮都红到有成功轮存缓存为止
                rc_, out_ = sh(["guji", "db", "pull", "--force", "-w", str(ws)], env=dict(env, GUJI_DATA_TOKEN=env.get("GUJI_DATA_TOKEN_READ") or env.get("GUJI_DATA_TOKEN", "")), timeout=3000)
                print(f"（{book_id} 字形库缩水保护：强拉 rc={rc_}，重跑 collect）", flush=True)
                if not rc_:
                    rc, out = run_collect(ws, book_id, book_text, benv, _extra_for(a, book_id))
                    after = {p.name for p in runs.glob("*.ledger.tsv")} if runs.exists() else set()
            if rc and not (after - before):         # 没出新台账＝没跑成，别拿旧台账冒充
                _i = out.rfind("Traceback")            # 带上最后一段堆栈（12-25：只留末 300 字看不出哪一步抛的）
                raise RuntimeError(f"collect 失败（rc={rc}）：" + (out[_i:][-1500:] if _i >= 0 else out[-600:]))
            led = newest_ledger(ws) if (after - before) else []   # 本轮没出台账＝没有要收的，别拿旧台账冒充
            blocked = [r for r in led if r.get("状态") == "blocked"]
            for r in blocked:                       # 字块图缺：拉原图和出单版包再试一次
                vol = r["册"]
                sh(["guji", "source", "pull", vol, "-w", str(ws)], env=env)
                sh(["guji", "products", "pack", "fetch", vol, "-w", str(ws), "--label", f"rev-{r['单版']}", "--force"], env=env)
            if blocked:
                rc, out = run_collect(ws, book_id, book_text, benv, _extra_for(a, book_id))
                led = newest_ledger(ws)
            def num(r, k):
                v = (r.get(k) or "").strip()
                return int(v) if v.isdigit() else 0
            wrote = [r for r in led if num(r, "写人裁") or num(r, "写book-text")]
            still = [r["册"] for r in led if r.get("状态") == "blocked"]
            summary.append(f"## {book_id}（{dirs[book_id][1]}）：票 {voted[book_id]}，本轮有落格 {len(wrote)} 册，仍被挡 {still or '无'}")
            summary += ledger_lines(led, num)
            dry_ = bool(os.environ.get("COLLECT_DRY"))
            tail = [l for l in out.splitlines() if l.strip()][-(400 if dry_ else 12):]          # collect 输出末 12 行：看没落格是没新票、还是被挡；演练多留（要看「不采信」「blocked」原因）
            summary.append("  collect 末尾：" + " ｜ ".join(l.strip()[:(500 if dry_ else 120)] for l in tail))
            confirm = re.findall(r"(?m)^\s+(?:落字≠人裁／手改|旧单票挡下)[^\n]*", out)
            summary += [f"- 待书线确认：{c.strip()}" for c in confirm[:30]]
            if not dry_ and (after - before) and sync_failed(ws):
                failed.append(f"{book_id} 推库（db sync／书仓 git push）失败")   # 01-01 康熙：书仓推送 403 被当「仍被挡」，job 报成功
            if not dry_ and "book-text-push-fail" in out:   # 推 book-text 失败：本地 consumed 已改却没落库，标红让 workflow 失败，工作区不进跨轮缓存（12-03 殿本 403 后脏缓存挡住 07/15/20 的 db pull）
                failed.append(f"{book_id} 推 book-text 失败")
            for r in wrote:
                publish.setdefault(book_id, set()).add(r['册'].strip())   # 册号照台账原样（中心库现行写法：脉经/朱楓林集/北行 1，史記 01–42），不硬拼位数
        except Exception as e:                         # 一本书出错不挡别的书
            m = str(e)
            summary.append(f"## {book_id}：出错 {type(e).__name__}: {m if len(m) <= 700 else m[:200] + ' …… ' + m[-480:]}")   # 保留末尾，异常原因在最后一行
            failed.append(book_id)

    # 演练（COLLECT_DRY）台账里的「写人裁/写book-text」是计划数，没真写；绝不能触发发站
    if not a.no_publish and os.environ.get("COLLECT_DRY", "").strip().lower() not in ("1", "true", "yes"):
        genv = dict(env)
        if env.get("GH_TOKEN_WEB"):
            genv["GH_TOKEN"] = env["GH_TOKEN_WEB"]
        for book_id, vols in publish.items():
            only_arg = ",".join(f"{book_id}/{v}" for v in sorted(vols))
            rc, out = sh(["gh", "workflow", "run", "proofing-sync.yml", "-R", "open-guji/kaiyuanguji-web",
                          "--ref", "main", "-f", "target=production", "-f", "parts=publish", "-f", f"only={only_arg}"], env=genv)
            summary.append(f"- 发站 {only_arg}：{'已触发' if rc == 0 else '触发失败 ' + out[-200:]}")
            if rc:
                failed.append(f"发站 {only_arg}")
    text = "\n".join(summary)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        Path(path).write_text(text, encoding="utf-8")
    print(text)
    if failed:
        print(f"失败：{'、'.join(failed)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
