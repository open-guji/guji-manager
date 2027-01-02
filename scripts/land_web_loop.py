# -*- coding: utf-8 -*-
"""网站待审票快道定时轮（GM4 12-05；用户定「云端每 10 分钟一轮、包括所有书和将来的书、做成 Action」）。

land-web.yml 每 10 分钟跑一次 ``--once``：逐书 ``guji land-web <书> --apply``。书目不写死：现查中心库
web_inbox 里有精校票（cellreview）的所有书，新书一有票就自动纳入。每书一轮约 10–60 秒（只碰有新票的册）。

闸（同 ``vol_gate.py``）：
- 殿本、全唐文：现读 ai-team ``domain/<书>/写库锁.md``，锁着就这轮跳过；殿本另避 ZM :16–:21、:46–:51。
- 全唐文：QTW 每小时 :45–:05 写库，这段跳过。
- ``LAND_WEB_SKIP_VOLS``：册级暂停（``书ID:册,册;书ID:册``，如全唐文 060）。
- 1.x 册缺省不落（改已发布文本要用户点头）；``LAND_WEB_ALLOW_1X``（格式同上）列的册带 ``--allow-1x <册…> --merge-1x``：
  上一个 ``swap/<册>-1x`` PR 合了才推新的，过 local_check 就转正 squash 合进 dev（殿本 01、02、03、05：用户 12-05
  「落，按小版本升」，Book 12-06 定 land-web 为这四册唯一通道，收单那边一直跳过）。
单书失败（rev 撞车、网络）只记日志，下轮再来；不发站（同收单口径，每日 dev→main 后网站发布兜底）。

省中心库读量（Book 12-06：不要高频整读中心库）：每轮只读一次游标（各书收件箱最大票号 ``cursors``）；
某书最大票号与上次跑通时相同就整本跳过，不读票、不拉骨架。状态存 ``LAND_WEB_STATE``（缺省 ~/.land-web-state.json，
Action 用 actions/cache 接力）。票号没变但条目、身份账可能变了（如补了 u 让旧票能走快道），所以距上次整跑
超过 ``LAND_WEB_FULL_HOURS``（缺省 6）小时照跑一次。闸挡下、跑失败的书不记状态，下轮照跑。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vol_gate  # noqa: E402
import settle_step  # noqa: E402
from guji_manager.datastore import archived  # noqa: E402

def cursors() -> dict[str, int]:
    """一轮唯一的游标读：中心库网站收件箱里有精校票的各书 → 最大票号（新书有票即纳入；不写死书目）。"""
    from guji_manager.feedback.web_inbox import BALLOT_TOPS_SQL, ballot_tops
    from guji_manager.land_web import _d1, q
    db = _d1()
    rows = q(db, "SELECT book, MAX(seq) s FROM web_inbox WHERE kind='cellreview' AND book IS NOT NULL AND book != '' "
                 "GROUP BY book ORDER BY s DESC")
    cur = {r["book"]: int(r["s"] or 0) for r in rows}
    # 12-13 起网站精校票存 text_decision，不再进 web_inbox：新书、新票只在那边，游标要合并两处（同 fetch 的 seq 口径）
    try:
        _, bal = db.read(BALLOT_TOPS_SQL, [])
    except Exception as e:  # noqa: BLE001 —— 读不到只丢这一路游标，web_inbox 那路照用，下轮再试
        print(f"[land-web] 读不到网站票游标（{type(e).__name__}: {str(e)[:200]}），这轮只看 web_inbox", flush=True)
        bal = []
    for b, top in ballot_tops(bal).items():
        cur[b] = max(cur.get(b, 0), top)
    return cur


#: 票表里的测试书 id：明列在这里才跳过（别的不合规 id 照旧报错，盖不住真失败）；环境变量 LAND_WEB_TEST_BOOKS（逗号分隔）可追加。
TEST_BOOK_IDS = frozenset({"zzaudit01"})


def split_test_books(books: list[str]) -> tuple[list[str], list[str]]:
    extra = {x.strip() for x in os.environ.get("LAND_WEB_TEST_BOOKS", "").split(",") if x.strip()}
    skip = TEST_BOOK_IDS | extra
    return [b for b in books if b not in skip], [b for b in books if b in skip]


def all_books() -> list[str]:
    return list(cursors())


def state_path() -> Path:
    return Path(os.environ.get("LAND_WEB_STATE") or Path.home() / ".land-web-state.json")


def load_state(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def stop_rows(book: str) -> list[str] | None:
    """这本书现在停落名单里的行（land_stop.fingerprint）；名单读不出（或名单模块不可用）返回 None，不触发撤停重跑。"""
    try:
        from guji_manager import land_stop
        return land_stop.fingerprint(book)
    except Exception:  # noqa: BLE001 —— 读不出只是不检测撤停，不挡收单
        return None


def unchanged(book: str, seq: int | None, state: dict, now: dt.datetime, full_hours: float, skips: list[str] | None = None,
              stop_now: list[str] | None = None) -> str:
    """非空＝最大票号与上次跑通时相同、且没到整跑间隔：这本书整本跳过（写原因）。
    停落名单撤了行（上次整跑记的行有现在没有的）：旧票早在中心库、票号没变也要整跑（只看「减少」，增加不触发）。"""
    st = state.get(book) or {}
    if seq is None or st.get("seq") != seq:
        return ""
    if stop_now is not None and st.get("stop") is not None and set(st["stop"]) - set(stop_now):
        return ""
    if sorted(st.get("skips") or []) != sorted(skips or []):     # 暂停册名单变了（册被排除期间游标照样前进的毛病，GM4 12-24 康熙 03 漏跑）：整本重跑
        return ""
    try:
        last = dt.datetime.fromisoformat(str(st.get("full")))
    except ValueError:
        return ""
    if (now - last).total_seconds() >= full_hours * 3600:
        return ""
    try:
        hd = st.get("hold_due")                    # 整簇票缓落（land-web 报 pair_hold_due）：到点了就算票号没变也要再跑一轮，缓着的票自己落
        if hd and dt.datetime.fromisoformat(str(hd).replace("Z", "+00:00")) <= now:
            return ""
    except ValueError:
        return ""
    return f"票号没变（{seq}，上次整跑 {last:%H:%MZ}）"


def skip_vols(spec: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for part in (spec or "").split(";"):
        if ":" in part:
            b, vs = part.split(":", 1)
            out[b.strip()] = [v.strip() for v in vs.split(",") if v.strip()]
    return out


#: 本轮读到的整本归档登记（main 每轮现读）：归档书不落、不补落、不扫
_ARCHIVED: dict[str, dict] = {}


def archived_skip(book: str, state: dict) -> list[str]:
    """归档书这轮的日志行（非空＝跳过）：跳过原因＋归档后新票数；票数比见过的少另加一行报警。"""
    rec = _ARCHIVED.get(book)
    if not rec:
        return []
    n = archived.new_tickets(rec)
    lines = [f"{book} {archived.skip_reason(rec, n)}"]
    alert = archived.drop_alert(state.setdefault("_archived", {}), book, n)
    return lines + ([alert] if alert else [])


_GIT: set[str] = set()      # 书仓为真源的工作区（每轮现读）：Actions 里没有它们的书仓，跳过


def git_prepare(book: str) -> str:
    """git 模式的书：配了书仓令牌就把书仓克隆／拉到 ``<land-web 根>/repos/<目录名>``，并把 ``GUJI_WORKSPACE`` 指它
    （land-web 骨架直接指向书仓，事件与书文落账经 ``db push --only`` 走 git）。成功返回空串，失败返回跳过原因。
    没配令牌返回 ``GIT_SKIP_WHY``（同旧行为）。书处理完要调 ``git_release``。"""
    from guji_manager.datastore import gitmode
    if not gitmode.actions_ready():
        return archived.GIT_SKIP_WHY
    try:
        from guji_manager.card_state import _d1, q, ws_of
        db = _d1()
        ws = ws_of(db, book)
        dn = q(db, "SELECT dir FROM workspaces WHERE ws = ?", [ws])[0]["dir"]
        root = Path(os.environ.get("GUJI_LAND_WEB_ROOT") or Path.home() / "land-web") / "repos"
        repo = gitmode.clone_or_pull(root / dn, gitmode.repo_of(ws, dn))
        gitmode.check_push_access(repo)
        from guji_manager import cli_db
        cli_db.git_prepare_workspace(repo)      # 共享层、glyph.db 重建、单字决定缓存（同 db pull 后半；书仓只带账本）
    except (SystemExit, Exception) as e:  # noqa: BLE001 —— 书仓取不到只跳过这本，不拖别的书
        return f"git 模式书仓准备失败：{str(e)[-300:]}"
    os.environ["GUJI_WORKSPACE"] = str(repo)
    return ""


def git_release() -> None:
    os.environ.pop("GUJI_WORKSPACE", None)


def gate(book: str, now: dt.datetime | None = None) -> str:
    """非空＝这轮跳过这本书（写原因）。git 书的书仓准备在 ``git_prepare``（gate 不做，只看别的闸）。"""
    git_release()                      # 上一本 git 书留下的 GUJI_WORKSPACE 不能带给这一本
    if book in _GIT:
        why = git_prepare(book)
        if why:
            return why
    if book in _ARCHIVED:
        return archived.skip_reason(_ARCHIVED[book], None)
    now = now or dt.datetime.now(dt.timezone.utc)
    if book in getattr(vol_gate, "LOCKS", {vol_gate.DIAN: None}):   # 殿本、全唐文写库锁（ai-team domain/<书>/写库锁.md）
        text, err = vol_gate.fetch_lock(book)
        if text is None:
            return f"读不到写库锁（{err}）"
        why = vol_gate.locked(text, now)
        if why:
            return why
    return ""


#: 一轮里出现这些情形＝「没真跑完」：不记整跑状态，下轮（10 分钟后）照跑，不等 6 小时（12-25 殿本 01/02 册分支挡着那轮被记成整跑，修好后 4 格也不重试）
RETRY_SLOW = ("本轮跳过", "上个 1.x PR")
RETRY_TEXT = ("pr-needed", "pr-opened", "push-fail", "blocked", "local-check-fail")


def needs_retry(d: dict) -> list[str]:
    """land-web 结果里哪些事说明这一轮没真跑完（书文没推成、1.x 分支／PR 状态挡着）。空＝可以记整跑。"""
    why = [k for k in (d.get("slow") or {}) if any(x in k for x in RETRY_SLOW)]
    why += [f"册{v}:{(r or {}).get('status')}" for v, r in (d.get("book_text") or {}).items() if (r or {}).get("status") in RETRY_TEXT]
    return why


STUCK_ROUNDS = 6


def stuck_alert(state: dict, book: str, r: dict, n_alert: int = STUCK_ROUNDS) -> list[str]:
    """被「本轮跳过」类原因（1.x 分支有未合提交、上个 PR 未合、查不到状态）挡着的册，连续跳过 ``n_alert`` 轮起每轮报警，写明书、原因、压着几张票。
    计数存 ``state["_stuck"][书][原因]``；这一轮不再被挡就清零（12-26：殿本 01 册被分支挡了约 14 小时、85 轮，没人看见）。返回报警行。"""
    cur = {k: (r.get("retry_votes") or {}).get(k, 0) for k in (r.get("retry") or [])}
    old = (state.get("_stuck") or {}).get(book) or {}
    new = {k: int(old.get(k, 0)) + 1 for k in cur}
    if new:
        state.setdefault("_stuck", {})[book] = new
    elif old:
        state["_stuck"].pop(book, None)
    return [f"⚠ [land-web 报警] 书 {book}：「{k}」连续跳过 {n} 轮，压着 {cur[k]} 张票（该册网站票落不了字）" for k, n in new.items() if n >= n_alert]


def one(book: str, skips: list[str], timeout: int, allow_1x: list[str] | None = None, event_ids: list[str] | None = None) -> dict:
    cmd = ["guji", "land-web", book, "--apply"] + (["--from-batch", *event_ids, "--guard-later-edit"] if event_ids else []) + (["--skip-vols", *skips] if skips else []) \
        + (["--allow-1x", *allow_1x, "--merge-1x"] if allow_1x else [])
    t0 = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"book": book, "rc": "timeout", "s": round(time.time() - t0)}
    out = p.stdout
    res: dict = {"book": book, "rc": p.returncode, "s": round(time.time() - t0)}
    i = out.find("{")
    try:
        d = json.JSONDecoder().raw_decode(out[i:])[0] if i >= 0 else {}
        _rt = needs_retry(d)
        if _rt:
            res["retry"] = _rt[:4]
            res["retry_votes"] = {k: v for k, v in (d.get("slow") or {}).items() if k in _rt and isinstance(v, int)}
        res.update(pair_hold_due=d.get("pair_hold_due"), fast=d.get("fast"), events=d.get("events", d.get("events_new")), confirmed=d.get("confirmed"), consumed=d.get("consumed"),
                   text={k: v.get("status") for k, v in (d.get("book_text") or {}).items()},
                   prs={k: v["pr"] for k, v in (d.get("book_text") or {}).items() if v.get("pr")} or None)
    except ValueError:
        pass
    if p.returncode:
        res["err"] = (p.stderr or out)[-600:]
    return res


def sweep_due(last: str | None, now: dt.datetime, hours: float) -> bool:
    """consumed-sweep 是整册逐册遍历（每册按 ws＋book 读决定表），land-web 自己落的字当场已标，这步只补别的路径的欠账：
    缺省每 6 小时一次（``LAND_WEB_SWEEP_HOURS``，0＝每轮都做，同旧行为）。上次时间读不出也算到期。"""
    if hours <= 0 or not last:
        return True
    try:
        t = dt.datetime.fromisoformat(last)
    except ValueError:
        return True
    return (now - t).total_seconds() >= hours * 3600


def sweep_after(book: str, r: dict, timeout: int = 900) -> dict | None:
    """这轮跑通了就顺手补标 consumed：待落地（consumed=0）的决定逐格同 book-text 比，一致的标上（别的路径落的字、本轮之前的欠账）。
    land-web 自己落的字当场已标；这步是补标，不改文本。``LAND_WEB_SWEEP=0`` 关。失败只记一行，不影响落字。"""
    if r.get("rc") != 0 or os.environ.get("LAND_WEB_SWEEP") == "0":
        return None
    try:
        p = subprocess.run(["guji", "decision", "consumed-sweep", book, "--apply"], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"status": "timeout"}
    if p.returncode:
        return {"status": "fail", "msg": (p.stderr or p.stdout)[-300:]}
    try:
        d = json.loads(p.stdout)
    except ValueError:
        return {"status": "fail", "msg": p.stdout[-200:]}
    return {"status": "ok", "marked": d.get("marked"), "waiting": d.get("waiting")}


#: --from-batch 一次带的决定 id 数（D1 单条语句参数上限 100）
CONSOLE_CHUNK = 60


def console_ids(book: str, days: int, now: dt.datetime) -> list[str]:
    """近 ``days`` 天本人在网站票以外（控制台、点选页）裁定、超过一小时书文还没跟上的决定 id（``ops/ruling_unlanded``）。"""
    from guji_manager.land_web import _d1, ws_of
    from guji_manager.ops import ruling_unlanded as ru
    db = _d1()
    since = (now - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with tempfile.TemporaryDirectory(prefix="console_") as work:
        ws = ws_of(db, book)
        return ru.recent_ids(ru.check_ws(db, ws, Path(work), since=since, book_id=book), now, skip_pages=ru.unsettled_pages(ws))


def console_round(books: list[str], state: dict, skips: dict, allow_1x: dict, timeout: int, now: dt.datetime) -> list[str]:
    """控制台／点选页的人裁确认原先没有任何东西自动落进书文（来信 #198：汉书 24 格点了两天还是□）。
    每本每 ``LAND_WEB_CONSOLE_HOURS``（缺省 1）小时查一次，没落的走 ``land-web --from-batch``（落字的闸一个不少，写库锁照避）。
    只补认得出是本人亲点的；书文现字不是□、裁定后那格动过的停下列清单；书文与现行包哪边对还没定的页跳过（CV0 12-29）。
    只看近 ``LAND_WEB_CONSOLE_DAYS``（缺省 3）天的裁定：更早的书文可能已被不留决定行的批量改字有意改过，不能自动翻回去。
    ``LAND_WEB_CONSOLE=1`` 才开。返回日志行。"""
    if os.environ.get("LAND_WEB_CONSOLE") != "1":
        return []
    hours = float(os.environ.get("LAND_WEB_CONSOLE_HOURS") or 1)
    days = int(os.environ.get("LAND_WEB_CONSOLE_DAYS") or 3)
    extra = [b.strip() for b in os.environ.get("LAND_WEB_CONSOLE_BOOKS", "").split(",") if b.strip()]
    log: list[str] = []
    for book in dict.fromkeys([*books, *extra]):
        st = state.setdefault("_console", {})
        if not sweep_due(st.get(book), now, hours) or "*" in skips.get(book, []) or gate(book):
            continue
        try:
            ids = console_ids(book, days, now)
        except Exception as e:  # noqa: BLE001 —— 一本查不了不挡别的书，下轮再来
            log.append(f"[console-land] {book} 查不了：{type(e).__name__}: {str(e)[:200]}")
            continue
        ok = True
        for i in range(0, len(ids), CONSOLE_CHUNK):
            r = one(book, skips.get(book, []), timeout, allow_1x.get(book), event_ids=ids[i:i + CONSOLE_CHUNK])
            ok = ok and r.get("rc") == 0 and not r.get("retry")
            log.append(f"[console-land] {book} {len(ids[i:i + CONSOLE_CHUNK])} 条：" + json.dumps(r, ensure_ascii=False))
        if ok:
            st[book] = now.isoformat()
    return log


def settle_after(book: str, r: dict) -> dict | None:
    """这本书这轮写了新人裁事件 → 立刻对账（pending-settle：先演练、再 --apply --sync，明细须等于演练、写后剩 0；GM4 12-06）。

    收单（collect-all）的「待审对账」只覆盖收单那五本、且要等下一轮收单；快道落的票当场对账，网站数与库里 open 数就不会差一截。
    窗口闸在命令里（殿本、全唐文窗口内拒绝＝跳过下轮补，gate 已在入口挡过一次）。缺省关，``LAND_WEB_SETTLE=1`` 才开（CV0 12-28：对账硬闸放开后，工作流外手跑本脚本不许自动关卡）。"""
    if os.environ.get("LAND_WEB_SETTLE", "0") != "1" or r.get("rc") != 0 or not r.get("events"):
        return None
    why = gate(book)                           # 落票一趟最长 30 分钟，写库窗口／锁可能已变：对账前再查一次（GM2 12-06）
    if why:
        return {"status": "skip", "msg": f"对账前再查闸：{why}，下轮补"}
    try:
        from guji_manager.land_web import _d1, ws_of
        ws = ws_of(_d1(), book)
        ws_dir = Path(os.environ.get("GUJI_LAND_WEB_ROOT") or Path.home() / "land-web") / "ws" / ws
        if not ws_dir.is_dir():
            return {"status": "skip", "msg": f"没有骨架目录 {ws_dir}"}
        _bt = Path(os.environ.get("GUJI_LAND_WEB_ROOT") or Path.home() / "land-web") / "book-text"
        if _bt.is_dir() and not (os.environ.get("GUJI_BOOK_TEXT_ROOT") or os.environ.get("GUJI_BOOK_TEXT")):
            os.environ["GUJI_BOOK_TEXT_ROOT"] = str(_bt)      # 对账要核书文跟没跟上 main 包（text_pack_gate）：快道自己的 book-text 部分克隆；没有就按「未检」不结案
        st, msg = settle_step.settle_one(ws_dir)
    except (SystemExit, Exception) as e:      # 对账失败不影响落票本身，只记日志，下轮／收单再来
        st, msg = "fail", str(e)[-300:]
    return {"status": st, "msg": msg}


def glyph_env(book: str) -> None:
    """按书开关字形库入口（GM4 12-24）：LAND_WEB_NO_GLYPH_BOOKS＝all 或书ID逗号表；表里的书这一本带 GUJI_DB_NO_GLYPH=1，别的书不带。
    变量没设就不动环境里已有的 GUJI_DB_NO_GLYPH（旧行为）。"""
    spec = os.environ.get("LAND_WEB_NO_GLYPH_BOOKS")
    if spec is None:
        return
    books = {x.strip() for x in spec.split(",") if x.strip()}
    if "all" in books or book in books:
        os.environ["GUJI_DB_NO_GLYPH"] = "1"
    else:
        os.environ.pop("GUJI_DB_NO_GLYPH", None)


def ctx_model_startup_problem() -> str | None:
    """文意模型闸（ctx_model_oppose）开着时，核 cv 的模型模块和索引真在（GM2 12-26，GM4 报「线上以为开着其实没开」）。缺了返回原因。
    **缺省只告警**（升 cv 到带模型的版本之前，线上 cv 还没有这个模块，不能因此停掉落字）；工作流升 cv 的同一批里设 ``GUJI_CTX_MODEL_REQUIRED=1``，
    缺了就报红退出、不自动放行（见 main）。"""
    from guji_manager import cand_gate as _cg
    if not _cg.ctx_model_gate_on():
        return None
    return None if _cg._ctx_model() is not None else "文意模型闸开着，但 cv 没有模型模块或索引没取回（先 guji model fetch；cv 要 ≥v0.12.44）"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=330, help="跑多久就退出（Actions job 上限 360）")
    ap.add_argument("--sleep", type=int, default=120, help="轮间歇秒数")
    ap.add_argument("--books", default="", help="逗号分隔；缺省＝收件箱里有票的所有书")
    ap.add_argument("--timeout", type=int, default=1800, help="单书一次最多几秒")
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args(argv)
    _why = ctx_model_startup_problem()
    if _why and os.environ.get("GUJI_CTX_MODEL_REQUIRED") == "1":
        print(f"[land-web] ✗ {_why}；本轮不自动放行，退出（报红）", flush=True)
        return 3
    if _why:
        print(f"[land-web] ⚠ {_why}（缺省只告警；工作流设 GUJI_CTX_MODEL_REQUIRED=1 才拦）", flush=True)
    else:
        print("[land-web] 文意模型闸：已核，模块和索引在（或闸已关）", flush=True)
    forced = [b.strip() for b in a.books.split(",") if b.strip()]   # 手动点名的书照跑，不看票号
    cur = cursors()
    books = forced or list(cur)
    books, _test_skipped = split_test_books(books)
    if _test_skipped:
        print(f"[land-web] 跳过测试书 id（票表数据保留，不落字）：{','.join(_test_skipped)}", flush=True)
    print(f"[land-web] 书目：{','.join(books)}", flush=True)
    sp = state_path()
    state = load_state(sp)
    full_hours = float(os.environ.get("LAND_WEB_FULL_HOURS") or 6)
    sweep_hours = float(os.environ.get("LAND_WEB_SWEEP_HOURS") or 6)
    skips = skip_vols(os.environ.get("LAND_WEB_SKIP_VOLS", ""))
    allow_1x = skip_vols(os.environ.get("LAND_WEB_ALLOW_1X", ""))
    end = time.time() + a.minutes * 60
    rnd = 0
    while True:
        rnd += 1
        _ARCHIVED.clear()
        _ARCHIVED.update(archived.load())
        _GIT.clear()
        _GIT.update(archived.git_books())
        # 归档书不在书目里（库里一张票都没有了）也要数：新票被整批删光时正是这种情形，不数就报不出来
        gone = [] if forced else sorted({r["book"] for r in _ARCHIVED.values()} - set(books))
        for b in [*gone, *books]:
            if time.time() > end:
                break
            if b in _ARCHIVED:
                _was = json.dumps(state.get("_archived"), sort_keys=True)
                lines = archived_skip(b, state)
                print(f"[land-web 第{rnd}轮] {lines[0]}", flush=True)
                for ln in lines[1:]:
                    print(ln, flush=True)
                if json.dumps(state.get("_archived"), sort_keys=True) != _was:
                    sp.parent.mkdir(parents=True, exist_ok=True)
                    sp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
                continue
            now = dt.datetime.now(dt.timezone.utc)
            stop_now = stop_rows(b)
            why = "" if b in forced else unchanged(b, cur.get(b), state, now, full_hours, skips.get(b, []), stop_now)
            why = why or gate(b)
            if why:
                print(f"[land-web 第{rnd}轮] {b} 跳过：{why}", flush=True)
                continue
            glyph_env(b)
            if "*" in skips.get(b, []):                       # 整本暂停（LAND_WEB_SKIP_VOLS 写「书ID:*」）：不落、不动游标，恢复后名单变了会整本重跑
                print(f"[land-web 第{rnd}轮] {b} 跳过：整本暂停（SKIP_VOLS 书ID:*）", flush=True)
                continue
            r = one(b, skips.get(b, []), a.timeout, allow_1x.get(b))
            print(f"[land-web 第{rnd}轮 {dt.datetime.now(dt.timezone.utc):%H:%MZ}] " + json.dumps(r, ensure_ascii=False), flush=True)
            _was = json.dumps(state.get("_stuck"), sort_keys=True)
            for _al in stuck_alert(state, b, r):
                print(_al, flush=True)
            if json.dumps(state.get("_stuck"), sort_keys=True) != _was:
                sp.parent.mkdir(parents=True, exist_ok=True)
                sp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
            sr = settle_after(b, r)
            if sr:
                print(f"[settle-step] {b}: {sr['status']} {sr['msg']}", flush=True)
            last_sweep = (state.get(b) or {}).get("sweep")
            sw = sweep_after(b, r) if sweep_due(last_sweep, now, sweep_hours) else None     # 补标是整册遍历，每 N 小时一次（12-23 04Z 读量）
            if sw:
                print(f"[consume-sweep] {b}: {json.dumps(sw, ensure_ascii=False)}", flush=True)
                if sw.get("status") == "ok":
                    last_sweep = now.isoformat()
            if r.get("rc") == 0 and b in cur and not r.get("retry"):         # 跑通才记（有「本轮跳过」／书文没推成的不记整跑，下轮照跑）；读票是在读游标之后，记读游标时的票号（之后新到的票下轮照跑）
                state[b] = {"seq": cur[b], "full": now.isoformat(), "skips": sorted(skips.get(b, [])), **({"stop": stop_now} if stop_now is not None else {}), **({"hold_due": r["pair_hold_due"]} if r.get("pair_hold_due") else {}), **({"sweep": last_sweep} if last_sweep else {})}
                sp.parent.mkdir(parents=True, exist_ok=True)
                sp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        lines = console_round(forced or books, state, skips, allow_1x, a.timeout, dt.datetime.now(dt.timezone.utc))
        for ln in lines:
            print(ln, flush=True)
        if state.get("_console"):
            sp.parent.mkdir(parents=True, exist_ok=True)
            sp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        if a.once or time.time() + a.sleep > end:
            return 0
        time.sleep(a.sleep)
        cur = cursors()


if __name__ == "__main__":
    sys.exit(main())
