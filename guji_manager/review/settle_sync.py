"""待审条目对账：格已落定，就把还开着的条目标成 resolved，并记下是哪条裁定事件（清理计划 v2 步骤 2.2，11-27）。

背景：条目（`pending_items`）只有 `guji feedback cellvotes write`、`collect` 和手动 `pending resolve` 会标 resolved；
控制台、各书线脚本写裁定时都不碰条目，条目就一直 open，库里 open 数比网站显示数多。网站（Worker `pendinglive.ts`）读时现算
把「已落定」的格藏掉，这里把同一口径真写进库，让两边数一致。

## 口径（只在这里＋`levels.py` 定义，Worker 是镜像）

- 配格：`(书, 册, u)` 三元组。条目的册＝所在文件名（章号 `046`、`01`）；事件的册在 `target.key` 的前缀（`01:11:6:10`、`vol46:…`、
  `004:…`），去 `vol` 前缀、前导 0 后比。**只按 u 配会跨册误配**（u 是册内唯一的，史記 26 册与 38 册都有 u=26933）。
- 事件够不够格：`levels.settles_cell`（kind=confirm、单位 cell、`payload.v` ∈ SETTLED_VS、level 为 human 或 ai；
  「AI 判字、真人点按钮确认」算 human（用户 11-30 定），`by` 记点按钮的人；AI 自己写入的算 ai）。
  **human/reader 与 AI 不再一视同仁**：
  - 夹注半格（`a/b`）：`ai_hold.jiazhu_ai_paused()` 开启期间，`level='ai'` 须独立过 `jiazhu_batch_open(batch)` + `jiazhu_batch_cell_ok(...)`（以及 `jiazhu_ai_gate_block` B 档/混用字组闸）；`human`/`reader` 不受此限。
  - **复审格**（条目 `doc.recheck`）：机器或脚本对旧人裁有异议、按设计要人再看。复审开出的时刻＝条目最近一段连续「open 且 recheck」的第一版的 `at`（同 `recheck_since`）。
    - `level='human'`／`reader`：裁定严格晚于 `recheck_since` 才关；
    - `level='ai'`（U2 方案 B，与 Worker 同口径）：须同时满足 `settled_ts > recheck_since` **且**（`ai_hold.recheck_batch_listed(batch)` **或** `ai_hold.recheck_origin_allowed(doc.recheck_origin)`）；对 `a/b` 半格，夹注闸门仍独立生效，不因复审放行名单而绕过。
  - 其他条目有落定裁定就关（受 `ask_card` / `ai_check` 等守卫约束；已裁格不因重出单重开，协调者 11-24 定，和网站现算一致）。
- **无存活格检查（U3 `NO_LIVE_CELL`）**：对比 live `book-text` 格索引，检测 `open` 条目中格号已消失且非 `pending_split` 占位的条目；缺失/空册读盘时跳过（绝不无条件删除）。支持 `--report-no-live-cell`（默认只报干跑）与 `--withdraw-no-live-cell`（写 `state='withdrawn'` + `withdraw_reason='no_live_cell'` + `pack_sha` 审计字段）。
- 同一格有多条够格的事件：记**最晚**的一条（`ts`，同 ts 取 id 大者）。

只动 `state == "open"` 的条目；撤下（withdrawn）、已关（closed）、已裁（resolved）的不碰。

## 入口

- 纯函数 `plan(items, events)`：不读库不写盘，测试用它。
- `load_events(conn, ws, us)`：从中心库取这批 u 的够格事件（读接口就够）。
- `sync_workspace(conn, ws, data, apply)`：扫数据目录 `feedback/lists/pending/*/*.items.jsonl`，对账，`apply` 才追加 resolved 版本。
- `guji pending-settle`（`cli_settle.py`）：命令行；定时跑只在 GM4 收单侧 collect-all.yml 的『待审对账』步（执行方 GUJI_PENDING_SETTLE_S 12-27 已撤）。
"""
from __future__ import annotations
from .. import waive as _waive

import json
import os
import sys
import re
from pathlib import Path
from typing import Iterable

from ..feedback import levels as L
from . import pending_items as P

BY = "settle-sync"


def norm_vol(v: str) -> str:
    """册标签归一：去 `vol` 前缀和前导 0（同 Worker `normVol`）。"""
    # 与 `volkey.label_key` 意图相同，但边界不同（`01a`→`1a`、空串、`vol` 后无数字），没迁；见 `guji_manager/volkey.py`。
    v = str(v).lower()
    if v.startswith("vol"):
        v = v[3:]
    return v.lstrip("0") or ("0" if v else "")


def key_is_cell(key, vol: str, cell: str | None, aliases: dict[str, str] | None = None) -> bool:
    """事件格键（`<册>:<页>:<列>:<序>`）是不是这一册的这一格（同 Worker `keyIsCell`）。
    `aliases`：旧册名 → 现册名（册 yaml `aliases`，`alias_map_for`）。改过册号的书（北行 bxgb→1、殿本 vol01→01）
    旧人裁格键带旧册段，不换名就对不上、条目一直开着（GM4 12-07：北行 24 格已人裁没关）。"""
    if not isinstance(key, str) or not cell:
        return False
    if not key.endswith(":" + cell):
        return False
    pre = key[: len(key) - len(cell) - 1]
    if aliases and pre in aliases:
        pre = aliases[pre]
    return norm_vol(pre) == norm_vol(vol)


def alias_map_for(data: Path) -> dict[str, str]:
    """工作区数据目录 → {旧册名: 现册名}（`books/*.yaml` 的 `aliases`，同 `u_migrate.books_table`）；没有 books 表给空。"""
    try:
        from ..u_migrate import books_table
        table = books_table(Path(data) / "feedback")
    except Exception:
        return {}
    return {a: n for n, al in table for a in (al or [])}


def recheck_since(history: list[dict]) -> str | None:
    """一条目的全部版本（按文件顺序）→ 这条复审**开出**的时刻；当前不是 open+recheck 返回 None。
    关过之后冒出的「只改候选／框／戳」的 open 行（`keeps_state`，旧副本合并写回）不算重开，开出时刻取关之前那一段的起点。"""
    from .pending_items import keeps_state
    since = None
    before_close = None
    for r in history:
        on = r.get("state") == "open" and bool((r.get("doc") or {}).get("recheck"))
        if on:
            if since is None and before_close is not None and keeps_state(r.get("op")):
                since = before_close
            else:
                since = since or r.get("at") or ""
            before_close = None
        else:
            if since is not None:
                before_close = since
            since = None
    return since


#: 书线有意开的「请选定」卡：开卡之前的裁定（旧人裁、旧 AI 裁定）不能关它，只有开卡（或重开）之后的裁定才算（GM2 12-27 对账干跑
#: 要关 7 张 12-25 开的卡，关它们的是 11-13、11-15 的旧裁定；原先靠 settle_skip_items.json（已删，现读登记表机制 settle_skip）点名挡，改成规则）。
#: 机器出单的普通卡（出单时裁定已存在、换包后重出）不在此列，照旧可被已有裁定关掉。
ASK_REASONS = frozenset({"hard_pair", "lib_unrecognized"})


def open_run_start(history: list[dict]) -> str | None:
    """一条目当前这一段连续 open 的**开出**时刻（关过又重开的取重开那一版）。当前不是 open 返回 None。

    只改候选／框／戳的行（`pending_items.keeps_state`）不算重开：关了之后冒出一行这样的 open（旧副本合并写回，殿本 13 张，
    GM2 12-27）按「没关过」算，开出时刻还是关之前那一段的起点，旧裁定才不会被误当成早于开卡。"""
    from .pending_items import keeps_state
    since = None
    before_close = None                  # 被关掉的那一段的起点
    for r in history:
        if r.get("state") == "open":
            if since is None and before_close is not None and keeps_state(r.get("op")):
                since = before_close
            else:
                since = since or r.get("at") or ""
            before_close = None
        else:
            if since is not None:
                before_close = since
            since = None
    return since


#: 机器自己开的卡的来源（`src` 首段）：出单／对账／换包／导入等。不在这里面的（`human:<谁>`、`script:<书线脚本>`）是人或书线主动开的，
#: 开卡本身就表示「旧裁定不算数，要重新选」。按性质判，不靠脚本名猜（各书脚本名各不相同：sj-manual-cand、qtw-chalou-…、gm2-fill63…）。
MACHINE_SRC = ("pipeline", "land:", "pack:", "rev:", "import:", "script:lib_text_check")


#: 这些 `by` 写的重开不是人主动开的：对账自己、管线、收单脚本。
MACHINE_BY = ("settle-sync", "pipeline", "machine", "land", "collect", "script:lib_text_check")
REOPEN_OPS = ("add", "reopen", "restore")


def reopened_by_hand(history: list[dict] | None) -> bool:
    """这一段 open 是不是**人／书线主动重开**的：关过（resolved／closed／withdrawn）之后，由 add／reopen／restore 开回来，
    写的人（`by`）不是对账、管线、收单这类机器。重开本身就表示「旧裁定不算数」，对账不许再用开卡之前的裁定关它
    （汉书 01 十张，汉书线 12-27 用 0.8.195 重开）。"""
    if not history:
        return False
    start = None
    for i, r in enumerate(history):
        if r.get("state") == "open":
            if start is None:
                start = i
        else:
            start = None
    if not start:
        return False
    r = history[start]
    if history[start - 1].get("state") == "open" or r.get("op") not in REOPEN_OPS:
        return False
    by = str(r.get("by") or r.get("actor") or "")
    return bool(by) and not by.startswith(MACHINE_BY)


def is_ask_card(it: dict, history: list[dict] | None = None) -> bool:
    """书线有意开的「请选定」卡：待审原因在 ASK_REASONS，或首版来源是人／书线主动开的（不是机器来源），
    或这一段 open 是人主动重开的。"""
    if reopened_by_hand(history):
        return True
    doc = it.get("doc") or {}
    reason = doc.get("pending_reason") or doc.get("reason") or it.get("reason") or it.get("pending_reason")
    if reason in ASK_REASONS:
        return True
    hist = history or [it]
    first = hist[0] if hist else it
    src = str(first.get("src") or it.get("src") or "")
    # 来源为空或不认识的，按「请选定」处理（不关）：宁可多开着，也不让来路不明的卡被旧裁定关掉（GM4 12-27）
    return not src.strip() or not src.startswith(MACHINE_SRC)


SEED_SOURCE = "cold_start_char_card"      # 种子级裁定（同 Worker seedCond）


def ask_answers(events, opened: str) -> list[dict]:
    """能回答「请选定」卡的裁定：开卡（这一段 open 开出）**之后**的人裁／确认过的读者票；AI 级、种子级都不算（总管 12-28，Worker 同口径）。"""
    return [e for e in events if (e.get("lv") or "human") in ("human", "reader") and str(e.get("src") or "") != SEED_SOURCE
            and str(e.get("voted_ts") or e.get("ts") or "") > opened]


def asks_user(it: dict, history: list[dict] | None = None) -> bool:
    """明确在问用户的卡：原因在 ASK_REASONS、人／书线手挂、人主动重开。这类只认开卡后的人裁／读者票（见 ask_answers）。
    来源为空或不认识的卡 is_ask_card 也算「请选定」（不许旧裁定关），但没有明说问用户，开卡后的 AI 裁定照旧能关。"""
    if reopened_by_hand(history):
        return True
    doc = it.get("doc") or {}
    if (doc.get("pending_reason") or doc.get("reason") or it.get("reason") or it.get("pending_reason")) in ASK_REASONS:
        return True
    hist = history or [it]
    src = str(hist[0].get("src") or it.get("src") or "")
    return src.startswith(("human:", "script:")) and not src.startswith(MACHINE_SRC)


def _ev_rank(e: dict):
    return (str(e.get("ts") or ""), str(e.get("id") or ""))


# 切坏／认不出／残坏票结案口径（GM2 12-22 定稿，GM4 实现）：最新票只是这三类、没有 confirm 等别的裁定，
# 书文该格仍是普通实字（c 非 □、无 fig、无 lacuna）→ 卡不结案，保持 open，书文不动。note 前缀由网站待审列表据此过滤。
KEEP_PREFIX = {"seg_defect": "待切分修·切坏票书文未改", "unrec": "认不出·待识字补候选", "damaged": "残坏·书文未改"}
KEEP_STAT = {"seg_defect": "kept_seg_fix", "unrec": "kept_unrec", "damaged": "kept_damaged"}
# 固定字段（Web 过滤用，只认它，不认 note 文字；字段名待 Web 定，改这两个常量即可）：值为 seg_defect／unrec／damaged；
# HOLD_FP 记挂标记时的候选指纹，候选变了（补了新候选）就自动清标记，让卡重新显示。state 仍是 open。
HOLD_FIELD = "settle_hold"
HOLD_FP = "settle_hold_fp"
HOLD_OFF = "settle_hold_off"


def _cands_fp(doc: dict) -> str:
    return json.dumps([doc.get("cands"), doc.get("alt")], ensure_ascii=False, sort_keys=True, default=str)


def is_plain_char(cell: dict | None) -> bool:
    """书文这格是不是「仍有字」：c 是普通实字，且没有 fig（图片格）、lacuna（缺文标记）。"""
    if not cell:
        return False
    c = cell.get("c")
    return bool(c) and c not in ("□", "■") and not cell.get("fig") and not cell.get("lacuna")


def _bt_root():
    """book-text 检出根：GUJI_BOOK_TEXT_ROOT，没设退回收单 workflow 一直在设的 GUJI_BOOK_TEXT（GM4 12-25：workflow 只设后者，前者没设时对账的书文核对会悄悄不做）。"""
    return os.environ.get("GUJI_BOOK_TEXT_ROOT") or os.environ.get("GUJI_BOOK_TEXT")


def _pack_gate_why(text_id: str, chapter: str, data, strict_u: bool = True) -> str | None:
    """这册书文跟没跟上现行 main 包：一致返回 None，对不上／未检返回原因（text_pack_gate）。"""
    from .. import text_pack_gate as _tpg
    if not _bt_root():     # 没设书文检出根＝读不到书文，不能当一致悄悄放过（land-web 快道的对账原来就没设，关错卡的正是这条路）：按未检不结案
        return "书文与现行 main 包未检：对账没设书文检出根（GUJI_BOOK_TEXT_ROOT／GUJI_BOOK_TEXT），读不到书文（本轮跳过这册，设好后下一趟自动补结）"
    t = text_id
    return _tpg.skip_reason(t, chapter.lstrip("0") or "0", Path(_bt_root()) / "Book" / t[-3] / t[-2] / t[-1] / t / "default", wsdir=data, datadir=data, strict_u=strict_u)


def book_text_reader(book_text_root: str | Path):
    """``text_of(item)`` 工厂：按条目 (text_id, vol, cell) 读 book-text default/<册>.char.json 里该格，返回格 dict 或 None。
    册文件读不到时返回 None（按旧口径结案，不猜）。"""
    root = Path(book_text_root)
    cache: dict[tuple, dict] = {}

    def text_of(item: dict):
        tid, vol, cell = item.get("_text_id") or item.get("text_id"), item.get("_vol") or item.get("vol"), item.get("cell")
        if not (tid and vol and cell):
            return None
        k = (tid, str(vol))
        if k not in cache:
            from ..text_pack_gate import _vol_names          # 条目册号可能是三位（宋書「022」），书文文件名是两位（22.char.json）：逐个写法试
            d0 = root / "Book" / tid[-3] / tid[-2] / tid[-1] / tid / "default"
            f = next((x for x in (d0 / f"{n}.char.json" for n in _vol_names(vol)) if x.is_file()), d0 / f"{vol}.char.json")
            m: dict = {}
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                for pg in d.get("pages", []):
                    for col in pg.get("columns", []):
                        for c in col.get("cells", []):
                            m[c.get("a")] = c
            except (OSError, ValueError):
                m = {}
            cache[k] = m
        return cache[k].get(str(cell))
    return text_of


def _no_answer(e: dict) -> bool:
    """这条票没给出字：v 是 unrec／seg_defect／damaged，或 confirm 却没有字（空值）。"""
    v = e.get("v")
    return v in KEEP_PREFIX or (v == "confirm" and not e.get("shape"))


def make_nu_text_ok(book_text_root, text_of):
    """无 u 票行配上的复审单（nu_vote）的最后一道：同时满足才关——
    ①卡现在的 u＝书文该格的 u；②书文现字＝事件字（＝票字）；
    ③点票时那一版 book-text 里该格键的 u ＝ 卡现在的 u（直接比点票当时与现在，不靠提交说明关键词；补格、改址、改格号、三史 50 页那类推送都会让格号挪动，这里一并挡住）；
    ④再加一道关键词保险：点票之后该册文件有「换包｜重放｜swap｜replay｜补格｜改址｜改格号｜增删格」提交也不关。
    任何一项读不到（没有历史、浅克隆取不到点票时的版本）＝不关。"""
    import subprocess
    root = Path(book_text_root)
    sw: dict[str, str] = {}
    old_u: dict[tuple, dict] = {}

    def fpath(tid, vol):
        return f"Book/{tid[-3]}/{tid[-2]}/{tid[-1]}/{tid}/default/{vol}.char.json"

    def git(*a):
        r = subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, timeout=180)
        return r.stdout.strip() if r.returncode == 0 else None

    def last_swap(tid, vol):
        k = f"{tid}/{vol}"
        if k not in sw:
            t = git("log", "-1", "--format=%cI", "-E", "--grep=换包|重放|swap|replay|补格|改址|改格号|增删格", "HEAD", "--", fpath(tid, vol))
            sw[k] = "?" if t is None else t
        return sw[k]

    def u_at_vote(tid, vol, voted_ts, cell):
        k = (tid, vol, voted_ts)
        if k not in old_u:
            m: dict = {}
            rev = git("rev-list", "-1", f"--before={voted_ts}", "HEAD", "--", fpath(tid, vol))
            raw = git("show", f"{rev}:{fpath(tid, vol)}") if rev else None
            if raw:
                try:
                    for pg in json.loads(raw).get("pages", []):
                        for col in pg.get("columns", []):
                            for c in col.get("cells", []):
                                m[c.get("a")] = c.get("u")
                except ValueError:
                    m = {}
            old_u[k] = m
        return old_u[k].get(str(cell))

    def ok(it, ev):
        cell = text_of(it)
        if not cell or cell.get("u") is None or it.get("u") is None or int(cell["u"]) != int(it["u"]):
            return False
        if cell.get("c") != ev.get("shape"):
            return False
        tid, vol = it.get("_text_id") or it.get("text_id"), str(it.get("_vol") or it.get("vol"))
        vt = str(ev.get("voted_ts") or "")
        if not vt:
            return False
        ou = u_at_vote(tid, vol, vt, it.get("cell"))
        if ou is None or int(ou) != int(it["u"]):
            return False
        t = last_swap(tid, vol)
        if t == "?":
            return False
        if t:
            import datetime as _dt
            try:
                st = _dt.datetime.fromisoformat(t).astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                return False
            if st >= vt:
                return False
        return True
    return ok


def make_recheck_text_rule(text_of, same=None, norm_of=None):
    """复审卡的「票字＝书文」放行（GM4 12-23：殿本 9 张复审卡，票和书文都是同一个字，对账却一直不关）。
    条件：卡是复审卡、命中裁定都不晚于复审开出；最新裁定是 confirm 带字；书文该格是普通实字且与它同字（``same(a, b)`` 按本书码位表算同字，缺省字面比）；
    且没有别的字的裁定比它更晚（旧的相反裁定不挡：新票就是为了解旧分歧）。返回 ``(ok(it, ev, hits), why(it, ev, hits))``。"""
    eq = same or (lambda a, b: a == b)

    def _check(it, ev, hits):
        intent = (it.get("doc") or {}).get("recheck_intent")
        if intent != "verify_landed":      # 没写意图的存量卡一律当 ask_again：有人带着疑问挂的，不替人关（GM4／总管 12-23）
            return False, f"复审卡开卡意图是 {intent or '没写（存量卡）'}，不是 verify_landed，不按「票字＝书文」关；开卡后有新票才关"
        if ev.get("v") != "confirm" or not ev.get("shape"):
            return False, "最新裁定不是带字的 confirm"
        cell = text_of(it)
        if not is_plain_char(cell):
            return False, "书文该格读不到实字"
        ch = cell.get("c")
        if norm_of is not None:        # 比「裁定字落进书文后的字」逐字相同（GM4 12-28：不用 same() 折叠；別→别 这类全书归一的对按落字比；归一表读不到由 norm_of 抛错停）
            from ..codepoint_canon import text_matches_ruling
            if not text_matches_ruling(ch, ev["shape"], norm_of(it), ev.get("lv") or "human"):
                return False, f"最新裁定字「{ev['shape']}」落进书文应为另一字，≠书文现字「{ch}」，卡保持开着"
        elif not eq(ch, ev["shape"]):
            return False, f"最新裁定字「{ev['shape']}」≠书文现字「{ch}」，卡保持开着"
        later_other = [e for e in hits if e is not ev and e.get("shape") and not eq(e["shape"], ev["shape"]) and _ev_rank(e) > _ev_rank(ev)]
        if later_other:
            return False, "有更晚的相反裁定"
        return True, ""

    return (lambda it, ev, hits: _check(it, ev, hits)[0]), (lambda it, ev, hits: _check(it, ev, hits)[1])


def jiazhu_ai_gate_block(it: dict, ev: dict) -> str | None:
    """夹注半格的 AI 级事件要过放行闸才算结案（GM2 12-22，用户 GUJI-817「与正文同一标准」）：
    AI 字等于机器首选或整理本字（release_tier=B）才放；不在 B 档、或字属混用字组（己已巳、日曰、千干…，纯文意判）一律留人审。
    返回不结案原因，放行（或不是 AI 级夹注格事件）返回 None。机器首选取卡上 lib_top 首位、整理本字取卡上 ref；缺依据按不放。
    不依赖暂停开关：开关关掉后这条规则仍把关（暂停期间 AI 事件根本不进来）。"""
    from ..ai_hold import is_jiazhu_key
    if ev.get("lv") != "ai" or not is_jiazhu_key(ev.get("key")):
        return None
    from .. import collect as C
    ch = str(ev.get("shape") or "")
    doc = it.get("doc") or {}
    lt = doc.get("lib_top") or []
    mach = (lt[0].get("c") if lt and isinstance(lt[0], dict) else (lt[0] if lt else "")) or ""
    rf = doc.get("ref")
    ref = (rf.get("c") if isinstance(rf, dict) else rf) or ""
    if not ch:
        return "无字"
    pairs = C.context_pairs()
    if ch in pairs:
        return "夹注格混用字组（%s）留人审" % ch
    tier = C.release_tier(ch, mach, ref, pairs, None, C.near_group_mates())
    return None if tier == "B" else f"夹注格 AI 字不在放行 B 档（{tier}）"


def _batch_has_no_nod_table(ws: str, batch) -> bool:
    """该批在点头放行表里一行都没有（三史首批 b01 这类只登已复核批＋夹注放行批名单的）：按批名认，逐格条件在 nod_settle_block 里核。
    点头表里有该批的行时，只认表里逐格点名的事件（防同批里没点名的格被顺带关）。"""
    from ..ai_hold import user_nod_rows
    b = str(batch or "").split("~", 1)[0]
    return not any(str(r.get("batch") or "").split("~", 1)[0] == b for r in user_nod_rows(ws).values())


def _nod_row_for_event(ws: str, eid, key, u, shape) -> dict | None:
    """用户点头放行格表（用户点头放行格.tsv）里有没有这条事件：事件 id＋册＋u＋AI 字全对上（不比书文现字：落字后现字已是 AI 字）。
    且表里记的原字≠AI 字（＝这次落字确实改了书文，不是换包填进 □ 碰巧同字）。"""
    from ..ai_hold import user_nod_rows
    row = user_nod_rows(ws).get(str(eid or ""))
    if not row:
        return None
    norm = lambda x: str(int(x)) if str(x).isdigit() else str(x)   # noqa: E731
    vol = str(key or "").split(":", 1)[0]
    if norm(row["vol"]) != norm(vol) or str(row["u"]) != str(u) or row["ch"] != str(shape or ""):
        return None
    if row["cur"] in ("", "*", "□") or row["cur"] == row["ch"]:
        return None
    return row


#: 卡面上出现这些词＝卡还有别的疑点（切字、框错、换图、冲突），点头放行规则不关（GM3 12-25）
_CARD_DOUBT_WORDS = ("护栏:conflict", "护栏：conflict", "冲突", "切错", "切字", "框错", "换图", "错位")


def _fill_excluded(ws, vol, u) -> bool:
    """换包填字清单里的格不算「这批落的字」（GM3 12-25）：缺省读 manager 仓 data/fill_first_choice/<书id>/（swap.booktext.read_fill_list），
    不看清单里的「卡状态」。书目录在、这册没清单＝没填过（提示后放行）；这本书还没目录＝明显提示后放行；清单根目录缺失或表头不对＝停。
    环境变量 GUJI_SETTLE_FILL_LISTS（冒号分隔、表头含「册」「u」列的 TSV）可额外追加。"""
    import csv
    import sys
    norm = lambda x: str(int(x)) if str(x).strip().isdigit() else str(x).strip()   # noqa: E731
    from ..swap.booktext import read_fill_list, fill_list_path
    try:
        rows = read_fill_list(ws, norm(vol))
    except FileNotFoundError:
        d = fill_list_path(ws, norm(vol)).parent
        if d.is_dir():
            print(f"ℹ 册 {vol}：填字清单里没有这册，按没填过放行", file=sys.stderr)
        elif d.parent.is_dir():
            print(f"⚠⚠ 书 {ws}：填字清单（data/fill_first_choice）还没有这本书的目录，按没填过放行；请 GM2 补目录", file=sys.stderr)
        else:
            raise SystemExit(f"✗ manager 没有填字清单根目录 {d.parent}：版本不带 data/fill_first_choice，对账停")
        rows = []
    except ValueError as e:
        raise SystemExit(f"✗ 填字清单读不了（{e}），对账停")
    if any(str(r.get("u", "")).strip() == str(u) for r in rows):
        return True
    for f in (os.environ.get("GUJI_SETTLE_FILL_LISTS") or "").split(":"):
        if not f.strip():
            continue
        try:
            with open(f, encoding="utf-8") as fh:
                for r in csv.DictReader(fh, delimiter="\t"):
                    if norm(r.get("册", "")) == norm(vol) and str(r.get("u", "")).strip() == str(u):
                        return True
        except OSError:
            continue
    return False


def _pack_guard_doubt(d, vol, cell) -> str | None:
    """包里该格（char_decide／seed_admit 页文件里 id＝<册>:<页:列:格>）的护栏标记：evidence.guard 属 conflict／never_match／open_set，
    或 doubts 里有「护栏」字样，返回说明；没有返回 None；读不到包／页／格＝也返回说明（不能核就不关，GM3 12-25）。"""
    from ..products_io import decide_page_dir
    from .reasons import LIB_GUARDS
    try:
        pg = int(str(cell).split(":")[0])
        f = decide_page_dir(Path(d), None, f"p{pg:04d}") / f"p{pg:04d}.json"
        raw = json.loads(f.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return "读不到包里这一页，核不了护栏"
    want = f"{str(vol).zfill(2)}:{cell}"
    found = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("id") == want:
                found.append(o)
            else:
                for v in o.values():
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(raw)
    if not found:
        return "包里找不到这一格，核不了护栏"
    for c in found:
        ev = c.get("evidence") or {}
        if ev.get("guard") in LIB_GUARDS:
            return f"包里该格护栏 {ev.get('guard')}"
        for w in c.get("doubts") or []:
            if "护栏" in str(w):
                return f"包里该格疑点 {w}"
    return None


def nod_settle_block(it: dict, ev: dict, hits: list[dict], text_of, ws: str | None = None) -> str | None:
    """已复核批里「用户点头」的 AI 夹注格事件能不能关卡（GM2／GM3 12-25）。全部满足才关，返回不关原因，能关返回 None：
    ①按（册＋u＋批名＋事件 id）逐格对上点头放行表（load_events 已核，事件带 nod 标记）；
    ②书文该格现字读回＝事件字；
    ③没有人裁、读者票、看不清/切坏等任何非 AI 的意见（有人的以人的为准，不由这条关）；没有更晚的 AI 相反事件；
    ④卡上没有别的疑点（切字、框错、换图页、冲突、复审、挂标记）；
    ⑤格所在页不在停落名单；备选切法列上的格暂不关。
    只影响关卡，不改 counts_as_pin 在落字／人裁优先／字形库里的含义。"""
    if text_of is None:
        return "读不到书文，不能核现字"
    cell = text_of(it)
    if not is_plain_char(cell) or str(cell.get("c") or "") != str(ev.get("shape") or ""):
        return "书文现字≠事件字（或读不到实字）"
    if any(e is not ev and (e.get("lv") != "ai" or e.get("v") in KEEP_PREFIX) for e in hits):
        return "该格另有人裁／读者票／看不清等非 AI 意见，以人的为准"
    if any(e is not ev and e.get("shape") != ev.get("shape") and _ev_rank(e) > _ev_rank(ev) for e in hits):
        return "有更晚的相反裁定"
    if _fill_excluded(ws, it.get("_vol") or it.get("vol") or "", it.get("u")):
        return "换包填字清单里的格（书文字可能是填进去的，不算这批落的）"
    doc = it.get("doc") or {}
    if doc.get("recheck") or doc.get(HOLD_FIELD):
        return "卡是复审卡或已挂标记"
    blob = json.dumps(doc, ensure_ascii=False)
    for w in _CARD_DOUBT_WORDS:
        if w in blob or w in str(it.get("why") or ""):
            return f"卡上有疑点（{w}）"
    if ws:
        from .. import land_stop
        vol = it.get("_vol") or it.get("vol") or ""
        try:
            pg = int(str(it["cell"]).split(":")[0])
        except (ValueError, KeyError):
            return "格号读不出页"
        why = land_stop.check(ws, vol, pg, it.get("u"))
        if why:
            return f"停落名单页：{why}"
        from ..ai_hold import _alt_col_of, _pack_vol_dir
        d = _pack_vol_dir(ws, vol)
        if d is None:
            return "找不到该册产物目录，核不了护栏／备选列"
        g = _pack_guard_doubt(d, vol, it["cell"])
        if g:
            return g
        if _alt_col_of(d, str(it["cell"])):
            return "备选切法列，暂不关"
    return None


class SkipRegistryUnreadable(RuntimeError):
    """读不到账校准登记表：对账一律不关卡（点名保护名单读不到，就不知道哪些卡不能关）。"""


def skip_items(path: Path | None = None) -> frozenset:
    """人工点名「对账不要关」的卡（item_id）：账校准登记表里 机制=settle_skip、状态=暂停 的行的「覆盖对象」
    （`account_registry.covered("settle_skip")`；GM4 12-27 迁入 EX-019～022）。等负责人定完（落字／重切）删行。
    读不到登记表（文件不在、读失败）抛 `SkipRegistryUnreadable`，`plan` 据此一张卡都不关。"""
    from .. import account_registry as R
    from ..retired_env import reject as _reject_env
    _reject_env("GUJI_SETTLE_SKIP_FILE", "（已删）对账不关名单在账校准登记表（机制=settle_skip）里改")
    f = path or R.REGISTRY_F
    try:
        if not f.exists():
            raise SkipRegistryUnreadable(f"登记表不存在：{f}")
        return frozenset(R.covered("settle_skip", f))
    except SkipRegistryUnreadable:
        raise
    except (OSError, ValueError, KeyError) as e:
        raise SkipRegistryUnreadable(f"登记表读不了：{type(e).__name__}: {e}") from e


#: 不是从网站票来的写入通道（`payload.channel`）。`console`（人点）、`web_vote`、`opinion` 和缺通道的老事件不在内。
SCRIPT_CHANNELS = frozenset({"script", "cell_file", "llm", "vision"})


def script_ai_supplement(ev: dict) -> bool:
    """脚本写的 AI 级**补依据**事件：``payload.by`` 是 ``basis-supplement/…``，不是网站投票人，没有读者票可配
    （12-29 汉书 72 张书名卡被当成网站票挡下）。读者票是 reader／human 级，永远不在此列。
    只认补依据事件：别的脚本 AI 事件（直接落字批）仍照旧留开，放宽与否另议。"""
    return ev.get("lv") == "ai" and bool(ev.get("supp")) and ev.get("chn") in SCRIPT_CHANNELS


def recheck_ai_allowed(item: dict, ev: dict, *, batch_ok=None, origin_ok=None) -> tuple[bool, str]:
    """U2 方案 B（与 Worker 同口径）：复审格（`recheck=1`）上 `level='ai'` 的落定裁定放行检查。
    非 AI 级直接放行；AI 级须满足 `recheck_batch_listed(batch)` 或 `recheck_origin_allowed(recheck_origin)`。
    注意：不绕过 `a/b` 夹注半格闸门，夹注闸门在 `load_events` 与 `plan` 中独立生效。"""
    if ev.get("lv") != "ai":
        return True, ""
    from ..ai_hold import recheck_batch_listed as _rbl, recheck_origin_allowed as _roa
    b_fn = batch_ok or _rbl
    o_fn = origin_ok or _roa
    batch = ev.get("batch")
    if batch and b_fn(batch):
        return True, "recheck_batch_listed"
    origin = (item.get("doc") or {}).get("recheck_origin")
    if origin and o_fn(origin):
        return True, "recheck_origin_allowed"
    return False, f"复审卡 AI 级裁定未在放行批或放行原因名单（batch={batch or '?'}，recheck_origin={origin or '?'}）"


def plan(items: Iterable[dict], events: Iterable[dict], histories: dict[str, list[dict]] | None = None,
         aliases: dict[str, str] | None = None, stats: dict | None = None, text_of=None,
         recheck_text_ok=None, recheck_text_why=None, nu_text_ok=None, ws: str | None = None, nod_text_of=None, ai_text_of=None, ai_same=None, ai_check: bool = False, ai_norm_of=None,
         recheck_batch_ok=None, recheck_origin_ok=None) -> list[dict]:
    """要标 resolved 的条目。

    ai_check（GUJI-886，GM2 12-27）：真时，AI 级带字的确认事件只有「书文这格现字（过码位归一 ai_same）＝事件字」才算落定、才关卡——被 ai_overwrite_hold 挡下（留现字）的、
    没落进书文的、读不到书文的都不算，卡继续开着（stats["ai_unlanded"] 记条目 id → 原因）。人裁、读者票、用户点头例外、□ 补字落了的都不受影响。

    items：条目当前版本（`ItemStore.items.values()`，要有 id、u、cell、state、doc；`vol` 取 `item["vol"]`，缺则看调用方塞的 `_vol`）；
    events：已过 `levels.settles_cell` 的事件摘要 `{id, u, key, ts}`；
    histories：条目 id → 全部版本（复审开出时刻用）；缺省时用当前版本的 `at`；
    aliases：旧册名 → 现册名（事件格键册段先换名再比）；
    text_of：``item → 书文该格 dict 或 None``（可选，不传＝旧行为）：传了就按切坏／认不出／残坏口径保持这类卡开着，
    条目 id → note 前缀记在 ``stats["keep_notes"]``（调用方决定要不要写 note），计数记 ``kept_seg_fix／kept_unrec／kept_damaged``。
    返回 `[{item, event, why, recheck}]`，每条目至多一项。登记表读不到＝一张都不关（`stats["skip_registry_unreadable"]`）。"""
    try:
        skip = skip_items()
    except SkipRegistryUnreadable as e:
        if stats is not None:
            stats["skip_registry_unreadable"] = str(e)
            for it in items:
                if it.get("state") == "open":
                    stats.setdefault("why_open", {})[it["id"]] = f"点名保护名单读不到（{str(e)[:120]}），一张都不关"
        return []
    by_u: dict[int, list[dict]] = {}
    for e in events:
        if e.get("u") is not None:
            by_u.setdefault(int(e["u"]), []).append(e)
    out = []
    items = list(items)
    for it in items:
        if it.get("state") != "open" or it.get("u") is None or not it.get("cell"):
            if stats is not None and it.get("state") == "open":
                stats.setdefault("why_open", {})[it["id"]] = "卡没有 u 或格号，对账认不到格"
            continue
        vol = it.get("_vol") or it.get("vol") or ""
        hits = [e for e in by_u.get(int(it["u"]), []) if key_is_cell(e.get("key"), vol, it["cell"], aliases)]

        def why_open(msg, _it=it):
            if stats is not None:
                stats.setdefault("why_open", {})[_it["id"]] = msg
        if not hits:
            n_u = len(by_u.get(int(it["u"]), []))
            why_open(f"该 u 的落定裁定 {n_u} 条，格键都对不上 {vol}:{it['cell']}" if n_u else "该 u 在决定表里没有已确认的落定裁定")
        if hits:
            def _gate(e):
                if ai_check and e.get("lv") == "ai" and not e.get("nod") and e.get("v") == "confirm" and e.get("shape"):
                    _c = ai_text_of(dict(it, _vol=vol)) if ai_text_of else None
                    _cur = (_c or {}).get("c") if isinstance(_c, dict) else None
                    _sh = str(e.get("shape"))
                    if ai_norm_of is not None:          # 比 AI 字落进书文后的字，逐字相同；不用 same() 折叠（GM4 12-28），归一表读不到由 ai_norm_of 抛错停
                        from ..codepoint_canon import text_matches_ruling
                        _landed = text_matches_ruling(_cur, _sh, ai_norm_of(it), "ai")
                    else:
                        _landed = bool(_cur and (_cur == _sh or (ai_same is not None and ai_same(_cur, _sh))))
                    if not _landed:
                        _why = "AI 事件字没写进书文（读不到书文／现字≠AI 字，含被「AI 不改书文现字」挡下的）：不算落定，卡留开"
                        if stats is not None:
                            stats.setdefault("ai_unlanded", {})[it["id"]] = _why
                        return _why
                if e.get("nod"):
                    why = nod_settle_block(it, e, hits, nod_text_of or text_of, ws)
                    if why and stats is not None:
                        stats.setdefault("nod_kept", {})[it["id"]] = why
                    return why
                return jiazhu_ai_gate_block(it, e)
            ok = [e for e in hits if not _gate(e)]
            if len(ok) < len(hits) and stats is not None:
                stats["jiazhu_gate_kept"] = stats.get("jiazhu_gate_kept", 0) + (0 if ok else 1)
            hits = ok
            if not hits:
                why_open("命中的裁定都被夹注 AI 闸挡下")
        if not hits:
            continue
        rc = bool((it.get("doc") or {}).get("recheck"))
        if rc:
            # U2 方案 B：复审格上的 AI 级事件须在放行批或放行原因名单（且不绕过上方夹注闸门）；在选 max(hits) 前过滤，免得未放行的晚 AI 事件盖住人裁。
            rc_allowed = []
            rc_ai_why = ""
            for e in hits:
                ok_rc, why_rc = recheck_ai_allowed(it, e, batch_ok=recheck_batch_ok, origin_ok=recheck_origin_ok)
                if ok_rc:
                    rc_allowed.append(e)
                else:
                    rc_ai_why = why_rc
            if not rc_allowed:
                if stats is not None:
                    stats["recheck_ai_held"] = stats.get("recheck_ai_held", 0) + 1
                    stats.setdefault("recheck_ai_cards", {})[it["id"]] = rc_ai_why
                why_open(rc_ai_why or "复审卡：AI 级裁定未在放行批或放行原因名单")
                continue
            hits = rc_allowed
            # 复审卡：切坏、残坏、空值票不是答案，不能关单。
            # 「认不出的字」(v=unrec) 本身就是无 Unicode 对应字的最终定案（导出写 unk／网站显示图片字，见 levels.SETTLED_VS），
            # 只有同格另有更早的「带字人裁 confirm」时才按分歧留开复核（如 KX 03:68:3:9b 旧人裁「丼」vs 新 unrec；用户 2026-12-26 定）。
            has_old_human_char = any(
                e.get("v") == "confirm" and e.get("lv") == "human" and e.get("shape")
                for e in by_u.get(int(it["u"]), ())
                if key_is_cell(e.get("key"), vol, it.get("cell"), aliases)
            )
            ans = [
                e for e in hits
                if not _no_answer(e) or (e.get("v") == "unrec" and not has_old_human_char)
            ]
            if not ans:
                if stats is not None:
                    stats["noanswer_kept"] = stats.get("noanswer_kept", 0) + 1
                    stats.setdefault("noanswer_cards", {})[it["id"]] = [e["id"] for e in hits]
                why_open("复审卡：只有没给出字的票（切坏／残坏／空值），或 unrec 与旧人裁有字冲突，不关")
                continue
            hits = ans
        if not rc:
            hist = (histories or {}).get(it["id"]) or [it]
            if is_ask_card(it, hist):                  # 「请选定」卡是问用户的：AI、种子、开卡前的裁定都不能关它
                opened = open_run_start(hist) or it.get("at") or ""
                fresh = ask_answers(hits, opened) if asks_user(it, hist) else [e for e in hits if str(e.get("voted_ts") or e.get("ts") or "") > opened]
                if not fresh:
                    if stats is not None:
                        stats["ask_kept"] = stats.get("ask_kept", 0) + 1
                    why_open(f"请选定卡：开卡 {opened} 之后还没有能关它的裁定（问用户的卡只认人裁／读者票；旧裁定不算）")
                    continue
                hits = fresh
        ev = max(hits, key=_ev_rank)
        if it.get("id") in skip:
            if stats is not None:
                stats["skip_list_kept"] = stats.get("skip_list_kept", 0) + 1
            why_open("点名保护名单")
            continue
        if not rc and text_of is None and ev.get("v") in KEEP_PREFIX and os.environ.get("GUJI_SETTLE_NOCHAR_CLOSE") != "1":
            # 切坏／认不出／残坏票不是「定了的字」（12-23 对账误关 75 张）：没有书文读口就看不出书文改没改，缺省不关（GUJI_SETTLE_NOCHAR_CLOSE=1 退回旧行为）
            if stats is not None:
                stats["kept_nochar_no_text"] = stats.get("kept_nochar_no_text", 0) + 1
                stats.setdefault("nochar_kept", {})[it["id"]] = ev["id"]
            why_open("最新裁定是切坏／认不出／残坏票，没有书文读口核不了，不关")
            continue
        if not rc and ev.get("v") == "confirm" and ev.get("shape"):
            # 同册同格新旧人裁不一致：不关卡、提示复核（12-23 脉经 1 28:10:10 旧人裁「卜」、新票「下」）；复审卡的新票就是为了解这个分歧，照旧关
            old_h = [e for e in hits if e is not ev and e.get("v") == "confirm" and e.get("lv") == "human" and e.get("shape") and e["shape"] != ev["shape"]]
            if old_h and os.environ.get("GUJI_SETTLE_CONFLICT_CLOSE") != "1":
                if stats is not None:
                    stats["conflict_kept"] = stats.get("conflict_kept", 0) + 1
                    stats.setdefault("conflict_cards", {})[it["id"]] = {"event": ev["id"], "shape": ev["shape"], "old": [(e["id"], e["shape"]) for e in old_h]}
                why_open("同格新旧人裁字不一致，提示复核，不关")
                continue
        if text_of is not None and not rc and all(e.get("v") in KEEP_PREFIX for e in hits) and ev.get("v") in KEEP_PREFIX and is_plain_char(text_of(it)):
            doc = it.get("doc") or {}
            fp = _cands_fp(doc)
            # 候选变化只对「认不出」放开；切坏、残坏不看候选（GM2 12-22：只在书文变／别的裁定／复审时放开）
            if ev["v"] == "unrec" and doc.get(HOLD_FIELD) == "unrec" and doc.get(HOLD_FP) not in (None, fp):
                # 挂标记后补了新候选：清标记、卡重新显示；之后同一套候选下不再重挂（HOLD_OFF），候选再变才重新评估
                if stats is not None:
                    stats.setdefault("hold_clear", {})[it["id"]] = "候选已变"
                    stats.setdefault("hold_off", {})[it["id"]] = fp
                why_open("认不出票：候选已变，本轮先放开保持标记给人看，不关")
                continue
            if ev["v"] == "unrec" and doc.get(HOLD_OFF) == fp:
                why_open("认不出票：这套候选下已放开过保持标记，卡留给人看，不关")
                continue                               # 已因候选变化放开过，这套候选下不再挂
            if stats is not None:
                stats[KEEP_STAT[ev["v"]]] = stats.get(KEEP_STAT[ev["v"]], 0) + 1
                stats.setdefault("hold_set", {})[it["id"]] = (ev["v"], KEEP_PREFIX[ev["v"]], fp)
            why_open("切坏／认不出／残坏票：挂保持标记，不关")
            continue
        if rc:
            since = recheck_since((histories or {}).get(it["id"]) or [it]) or it.get("at") or ""
            if ev.get("pick_ts") and not ev.get("voted_ts"):
                ev = {**ev, "voted_ts": ev["pick_ts"]}      # 页面点选事件：点选时间就是 voted_ts，下面照常和重挂时间比（早于重挂的继续留）
            if ev.get("nu_vote") and not (nu_text_ok is not None and nu_text_ok(it, ev)):
                if stats is not None:
                    stats["nu_ballot_kept"] = stats.get("nu_ballot_kept", 0) + 1       # 配的是无 u 票行：核不出格号没挪过就不关
                why_open("复审卡：配到的是没有 u 的读者票行，核不出格号没挪过，不关")
                continue
            if ev.get("voter") and not ev.get("voted_ts") and not script_ai_supplement(ev):
                # 网站票（有投票人）却找不到原始读者票：不能证明是重挂后的新票，复审单保持开着并计数（Web 12-22，不静默退回写入时间）
                if stats is not None:
                    stats["no_ballot_kept"] = stats.get("no_ballot_kept", 0) + 1
                why_open(f"复审卡：网站票（事件 {ev.get('id')}）找不到原始读者票，证明不了晚于复审重挂，不关")
                continue
            decided = ev.get("voted_ts") or ev.get("ts")
            if ev.get("lv") == "ai" and ev.get("supp"):
                # 补依据事件只给老决定补记依据，不是一次新裁定：按原事件时间和重挂时间比；原事件查不到＝证明不了是新的，留开
                if not ev.get("root_ts"):
                    if stats is not None:
                        stats["supp_root_kept"] = stats.get("supp_root_kept", 0) + 1
                    why_open(f"复审卡：补依据事件 {ev.get('id')} 查不到原事件时间，证明不了晚于复审重挂，不关")
                    continue
                decided = ev["root_ts"]
            if str(decided or "") <= since:       # 裁定没有晚于复审开出：这条复审还要人看（旧票补落按原始点票时间）
                if recheck_text_ok is not None and recheck_text_ok(it, ev, hits):
                    out.append({"item": it, "event": ev, "recheck": True,
                                "why": f"{WHY_RECHECK_SAME}{ev['id']}，{ev.get('ts') or '?'}）的字与书文现字相同，且没有更晚的相反裁定"})
                    continue
                why_open(f"复审卡：最新裁定 {ev.get('ts')}（{ev.get('lv')}，{ev.get('shape') or ev.get('v')}）不晚于复审开出 {since}；"
                         + (recheck_text_why(it, ev, hits) if recheck_text_why else "「票字＝书文」放行规则没开（GUJI_SETTLE_RECHECK_TEXT=1 且配 GUJI_BOOK_TEXT_ROOT）"))
                if stats is not None:
                    stats["recheck_kept"] = stats.get("recheck_kept", 0) + 1
                continue
        _opened = open_run_start((histories or {}).get(it["id"]) or [it]) or ""
        out.append({"item": it, "event": ev, "recheck": rc,
                    "why": f"{WHY_SETTLED}{ev['id']}，{ev.get('ts') or '?'}；{ev.get('lv') or '?'}级）；开卡 {_opened or '?'}"})
    if text_of is not None and stats is not None:
        # 清标记：已挂 HOLD_FIELD 的开着的卡，这一轮不在「保持」名单里（挂了复审、书文已改、来了别的裁定）→ 去掉标记，卡重新显示
        held_now = stats.setdefault("hold_set", {})
        for it in items:
            doc = it.get("doc") or {}
            if it.get("state") == "open" and doc.get(HOLD_FIELD) and it["id"] not in held_now:
                stats.setdefault("hold_clear", {}).setdefault(it["id"], "挂了复审" if doc.get("recheck") else "条件已变")
    return out


# ---- 读库／读盘 ----

# 12-12 起读 text_decision（老 events 的 confirm 已回填）。level 列是现行算出的级别；actor／原 payload.level 在 extra._ev；source 等没搬进专列的键在 extra 顶层
_EV_SQL = """SELECT e.id, e.u, e.ts, 'confirm' AS kind, COALESCE(json_extract(e.extra, '$._ev.actor'), 'user') AS actor, e.batch, e.level,
       COALESCE(json_extract(e.extra, '$._ev.target.key'), e.cell_key) AS k, e.unit AS unit,
       e.kind AS v, json_extract(e.extra, '$.source') AS source,
       CASE WHEN e.level = 'reader' THEN 'human' ELSE e.level END AS plevel,   -- 读者票被 editor 确认过（confirmed=1）按人裁算
       e.value AS shape,
       json_extract(e.extra, '$._ev.p.by') AS vby,
       json_extract(e.extra, '$._ev.p') AS pj,
       e.submitted_by AS sby, e.confirmed_by AS cby,
       json_extract(e.extra, '$.channel_detail') AS chd, json_extract(e.extra, '$.selection') AS sel,
       json_extract(e.extra, '$.artifact') AS art, json_extract(e.extra, '$._ev.p.channel') AS chn,
       json_extract(e.extra, '$.evidence') AS evd, json_extract(e.extra, '$._ev.p.note') AS pnote,
       json_extract(e.extra, '$.basis') AS ebasis,
       json_extract(e.extra, '$.overrides') AS ovr,
       json_extract(e.extra, '$.basis_class') AS ebc,
       json_extract(e.extra, '$.supplement_of') AS supp,
       json_extract(e.extra, '$.basis_note') AS bnt
  FROM text_decision e
 WHERE e.ws = ? AND e.confirmed = 1 AND e.u IN (SELECT value FROM json_each(?))
   AND e.unit = 'cell'
   AND e.kind IN (SELECT value FROM json_each(?))"""


_RETRACT_SQL = """SELECT e.u, COALESCE(json_extract(e.extra, '$._ev.target.key'), e.cell_key) AS k, e.ts
  FROM text_decision e
 WHERE e.ws = ? AND e.u IN (SELECT value FROM json_each(?))
   AND e.unit = 'cell' AND e.kind = 'skip'
   AND COALESCE(json_extract(e.extra, '$.retract'), json_extract(e.extra, '$._ev.p.retract'), 0) IN (1, 'true')"""


def drop_retracted(events: list[dict], retracts: list[tuple]) -> list[dict]:
    """被之后的「撤回」盖掉的落定裁定不算落定（SJ 12-25：认不出 unrec 已被 SJ-back-1130 retract 撤回、退回待审，
    对账仍拿它关了 17 张卡）。撤回＝同 u、同格键、更晚的 kind=skip＋retract 行；事件比撤回晚（撤回后又重新裁定）照算。
    所有裁定类型一视同仁。``retracts``：[(u, key, ts)]；ts 缺＝不比时间，按撤回在先处理不了，保守不丢事件。"""
    if not retracts:
        return events
    def _nk(k) -> str:
        k = str(k or "")
        a, _, rest = k.partition(":")
        return (str(int(a)) if a.isdigit() else a) + (":" + rest if rest else "")      # 册段 '022'／'22' 按数字对

    last: dict[tuple, str] = {}
    for u, k, ts in retracts:
        if u is None or not k or not ts:
            continue
        key = (int(u), _nk(k))
        if str(ts) > last.get(key, ""):
            last[key] = str(ts)
    out = []
    for e in events:
        rt = last.get((int(e["u"]), _nk(e.get("key")))) if e.get("u") is not None else None
        if rt and str(e.get("ts") or "") <= rt:
            continue
        out.append(e)
    return out


def _basis_note(p: dict, rest) -> str | None:
    """依据出处说明，读法同 land-web（extra 顶层并进 ``_ev.p``，同名以 p 为准）：``basis_note``，没有才退回 ``basis``。``rest[15]``＝extra.basis_note。"""
    return p.get("basis_note") or (rest[15] if len(rest) > 15 else None) or p.get("basis")


def _vision_only_event(rest) -> bool:
    """``rest`` 是 _EV_SQL 在 plevel 之后的列：[0] 字、[2] 事件载荷 p（JSON）、[11] extra.basis、[15] extra.basis_note。"""
    from ..ai_hold import vision_only_unbacked
    try:
        shape = (rest[0] if rest else None) or ""
        pj = rest[2] if len(rest) > 2 else None
        p = json.loads(pj) if isinstance(pj, str) and pj else (pj if isinstance(pj, dict) else {})
        if (p or {}).get("landed_only"):
            return True                       # 补记事件（landed_only）只记已落的字，不当「已放行」关卡
        basis = (rest[11] if len(rest) > 11 else None) or (p or {}).get("basis") or ""
        return vision_only_unbacked(str(basis), str(shape), (p or {}).get("ref"), machine=(p or {}).get("machine"), basis_class=(p or {}).get("basis_class"), basis_note=_basis_note(p or {}, rest))   # 与 land-web 同口径：只认结构化 basis_class
    except Exception:  # noqa: BLE001
        return False


def load_events(conn, ws: str, us: list[int], chunk: int = 1500) -> list[dict]:
    """这批 u 的够格裁定事件（按 `levels.settles_cell` 再过一遍：库里 `level` 列与 manager 口径的已知分歧不在此放行）。"""
    out: list[dict] = []
    from ..ai_hold import is_jiazhu_key, is_reviewed, jiazhu_ai_paused, jiazhu_batch_open, jiazhu_batch_cell_ok
    paused = jiazhu_ai_paused()
    derived: dict[str, str] = {}
    us = sorted(set(int(u) for u in us))
    for i in range(0, len(us), chunk):
        rows = conn.execute(_EV_SQL, (ws, json.dumps(us[i:i + chunk]), json.dumps(list(L.SETTLED_VS)))).fetchall()
        for r in rows:
            eid, u, ts, kind, actor, batch, level, key, unit, v, source, plevel, *rest = r
            vby = rest[1] if len(rest) > 1 else None
            if level == "reader":
                from ..reader_vote import anon_self_confirmed          # 匿名号自己确认自己的票不算编辑确认（CV0 12-23）
                if anon_self_confirmed({"submitted_by": rest[3] if len(rest) > 3 else None, "confirmed_by": rest[4] if len(rest) > 4 else None, "batch": batch}):
                    continue
            ev = {"kind": kind, "actor": actor, "batch": batch, "target": {"unit": unit, "key": key},
                  "payload": {k: x for k, x in (("v", v), ("source", source), ("level", plevel)) if x is not None}}
            if L.settles_cell(ev):
                if level == "ai" and _vision_only_event(rest):
                    # AI 只看图认字不算放行依据（用户 12-24）：这类决定落不了字，也就不能把卡关掉；卡留在待审（GM2 12-24，CV0 令）
                    continue
                nod = bool(level == "ai" and is_jiazhu_key(key) and paused and jiazhu_batch_open(batch) and is_reviewed(ws, batch)
                           and (_nod_row_for_event(ws, eid, key, u, rest[0] if rest else "") or _batch_has_no_nod_table(ws, batch)))
                if level == "ai" and is_jiazhu_key(key) and paused and not nod and not (
                        jiazhu_batch_open(batch) and jiazhu_batch_cell_ok(str(rest[0] or "") if rest else "", rest[2] if len(rest) > 2 else None, batch=batch)[0]):
                    # 夹注格（a/b）AI 放行暂停期间不算落定、不关卡（GM2 12-22，WYG：后汉书 123 张被 AI 文意放行误关）；
                    # 开关与 land-web 落字共用 ai_hold.jiazhu_ai_paused()；人裁／读者票（plevel=human）照常
                    continue
                pick = pick_time(level, source, rest[5:10], ts, shape=(rest[0] if rest else None)) if len(rest) >= 10 else None
                pnote = rest[10] if len(rest) > 10 else None
                if pick is None and level == "human" and rest[8:9] == ["cell_file"] and str(pnote or "").startswith("evt_"):
                    derived[eid] = str(pnote)        # 点名落字（land-web --cell-file）从页面点选事件派生：用出处事件的点选时间
                out.append({"id": eid, "u": u, "key": key, "ts": ts, "v": v, "lv": level, "batch": batch, "sby": rest[3] if len(rest) > 3 else None,
                            **({"ovr": rest[12]} if len(rest) > 12 and rest[12] else {}), **_basis_fields(rest, plevel, source, eid), **({"nod": True} if nod else {}), **({"shape": rest[0]} if rest and rest[0] else {}),
                            **({"chn": rest[8]} if len(rest) > 8 and rest[8] else {}), **({"supp": str(rest[14])} if len(rest) > 14 and rest[14] else {}),
                            **({"voter": str(vby).split(":", 1)[-1], "by": str(vby)} if vby else {}), **({"src": str(source)} if source else {}), **({"pick_ts": pick} if pick else {})})
    if derived:
        for e in out:
            note = derived.get(e["id"])
            if not note:
                continue
            # 出处写的是批次（evt_<批>）或具体事件 id：取同 u、同格键、id 以它开头、带点选时间的事件里最晚的
            cands = [o["pick_ts"] for o in out if o is not e and o.get("pick_ts") and o["u"] == e["u"] and o["key"] == e["key"]
                     and (o["id"] == note or str(o["id"]).startswith(note + "_"))]
            if cands:
                e["pick_ts"] = max(cands)
    rts: list[tuple] = []
    for i in range(0, len(us), chunk):
        for r in conn.execute(_RETRACT_SQL, (ws, json.dumps(us[i:i + chunk]))).fetchall():
            rts.append((r[0], r[1], r[2]))
    out = drop_retracted(out, rts)
    _stamp_voted(conn, ws, out)
    _stamp_root_ts(conn, ws, out, chunk)
    return out


def _stamp_root_ts(conn, ws: str, events: list[dict], chunk: int = 1500) -> None:
    """补依据事件（``extra.supplement_of``）补上原事件的写入时间 ``root_ts``；查不到就不补（plan 对复审单保持开着）。"""
    ids = sorted({e["supp"] for e in events if e.get("supp")})
    ts_of: dict = {}
    for i in range(0, len(ids), chunk):
        for r in conn.execute("SELECT id, ts FROM text_decision WHERE ws = ? AND id IN (SELECT value FROM json_each(?))",
                              (ws, json.dumps(ids[i:i + chunk]))).fetchall():
            ts_of[r[0]] = r[1]
    for e in events:
        if e.get("supp") and ts_of.get(e["supp"]):
            e["root_ts"] = ts_of[e["supp"]]


_SHOWN: set | None = None


def shown_events() -> set:
    """已核「点选时页面展示过这格」的事件 id（config/cluster_shown.txt，逐条对过页面库 cluster_judge 文档）。读不到当空（宁可不关）。"""
    global _SHOWN
    if _SHOWN is None:
        try:
            f = Path(__file__).resolve().parent.parent / "config" / "cluster_shown.txt"
            _SHOWN = {ln.strip() for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")}
        except OSError:
            _SHOWN = set()
    return _SHOWN


def _basis_fields(rest, plevel, source, eid="") -> dict:
    """事件上判「级别来路」和「第二依据」要用的字段：bc 依据类别（六类之一才算）、bnote 说明、ref／machine（事件自称的，关卡口径只作辅助）、
"""
    try:
        pj = rest[2] if len(rest) > 2 else None
        p = json.loads(pj) if isinstance(pj, str) and pj else (pj if isinstance(pj, dict) else {})
    except Exception:  # noqa: BLE001
        p = {}
    p = p if isinstance(p, dict) else {}
    out = {}
    bc = p.get("basis_class") or (rest[13] if len(rest) > 13 else None)
    if bc:
        out["bc"] = bc
    note = p.get("basis_note") or (rest[15] if len(rest) > 15 else None) or (rest[11] if len(rest) > 11 else None) or p.get("basis")
    if note:
        out["bnote"] = str(note)
    if eid in shown_events():
        out["shown"] = True            # 页面库 cluster_judge 文档已核：点选时页面展示过这格、u 对上（第 2 档结案要它；config/cluster_shown.txt）
    for k in ("ref", "machine"):
        if p.get(k):
            out[k] = p[k]
    return out


#: 第 2 档（本人整簇／整页点选、聊天整批同意，answerer.own_tier==2）的票：书文现字已等于点选字时可结案，不写字、不当金标，结案原因单独标
#: 「第 2 档＋书文已一致」（GM4／GM3 12-28 意见；GM3 点头前保持 False，点头后改 True）。认不出等无字票不走第 2 档。
#: 总开关关着时，只认 config/tier2_close_ok.tsv 点名的事件（协调者 12-28 来信 #151：只放这一批，不顺带放别的整簇点选）。
TIER2_CLOSE = False
TIER2_WHY = "第 2 档＋书文已一致"


_TIER2_OK = None


def tier2_named() -> set:
    """点名准按第 2 档结案的事件 id（config/tier2_close_ok.tsv）。读不到当空（宁可不关）。"""
    global _TIER2_OK
    if _TIER2_OK is None:
        try:
            f = Path(__file__).resolve().parent.parent / "config" / "tier2_close_ok.tsv"
            _TIER2_OK = {ln.strip() for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")}
        except OSError:
            _TIER2_OK = set()
    return _TIER2_OK


def effective_level(e: dict, is_owner=None) -> str:
    """关卡口径的「生效级别」：库里写 human 的裁定，只有作答者是**本人单独点过**的（answerer.own_tier==1，来源一并看）才按 human；
    第 2 档（整簇／整页确认）开着 TIER2_CLOSE 时记 human2（只在书文字已等于点选字时当依据）；
    内部写入者（要追到用户原票才算，追得到时原票自己就是依据）、别的会员、AI 代升人裁（全唐文 647 行）、没见过的写法都按 ai，
    没有第二依据不算依据。reader 等其余级别照原样。作答者分类只用 ``answerer``（不另写一套）。"""
    lv = e.get("lv") or "human"
    if lv != "human":
        return lv
    from ..answerer import own_tier
    t = own_tier(_answerer_row(e))
    if t == 1:
        return "human"
    return "human2" if (t == 2 and e.get("shown") and (TIER2_CLOSE or str(e.get("id") or "") in tier2_named())) else "ai"      # 第 2 档还要查得到点选时页面展示过这格（GM3 12-28），查不到按 AI 级


def ai_second_basis(e: dict) -> str | None:
    """AI 级事件有没有「看图以外的合格第二依据」：依据类别要是六类之一且过 ai_hold.basis_class_backed（整理本同字／机器首选同字要字对得上，
    用户定口径要有出处）；只看图、没写类别、老事件一律 None。返回类别名。"""
    from ..ai_hold import basis_class_backed
    from .. import basis_class as BC
    bc = e.get("bc")
    if not BC.valid_class(bc):
        return None
    return bc if basis_class_backed(bc, e.get("shape") or "", e.get("ref"), e.get("machine"), e.get("bnote")) else None


def verbal_correction_time(evd, shape, ts) -> str | None:
    """用户口头更正（不是页面点选，单独的来路标记，不冒充点选；KX 康熙 増/增 61 张复审卡，协调者 12-25）：事件 ``evidence.verbal_correction`` 要写全
    {msg_id 原话消息号, at 更正时间, quote 原文摘录, char 这格的字}，且 char＝事件这格的字（逐格写明，不是一句话盖一片）、at 不晚于事件写入时间；
    缺一样返回 None（卡继续开着）。只给 human 级用（pick_time 开头已挡 AI 级）。返回更正时间；是不是晚于开卡时间由复审卡的比较决定。"""
    try:
        evd = json.loads(evd) if isinstance(evd, str) else (evd or {})
    except Exception:  # noqa: BLE001
        return None
    vc = evd.get("verbal_correction") if isinstance(evd, dict) else None
    if not isinstance(vc, dict):
        return None
    msg, at, quote, ch = (str(vc.get(k) or "").strip() for k in ("msg_id", "at", "quote", "char"))
    if not (msg and at and quote and len(ch) == 1 and shape and ch == shape and len(at) >= 19):
        return None
    t = at[:19] + "Z" if not at.endswith("Z") else at
    if ts and str(ts)[:19] < t[:19]:
        return None                                    # 更正时间晚于事件写入：不可能，不认
    return t


def pick_time(level, source, flags, ts, shape=None) -> str | None:
    """人在页面上点选（artifact 页／整簇点选）的事件：返回可靠的点选时间，否则 None。

    这类事件由 console 账号写入，`extra._ev.p.by` 是点选的人（如 sheldon），不是网站投票人，也没有读者票可配 `voted_ts`；
    复审卡对它看**点选时间**（`pick_ts`）而不是「谁写的」（GM2 12-24，KX 康熙整簇点选 R-kx-cluster-1224 的 42 张复审卡被 no_ballot_kept 误挡）。
    认：level=human，且 source=artifact／extra.artifact／channel_detail=cluster_judge|requery_page／selection=整簇点选|逐格点选 之一。
    点选时间取 evidence 里的 clicked_at、recheck_page.at（复点页）里最晚的；evidence 没有时间就用事件 ts（可能是事后补落的写入时间，
    只在没有别的时间时退回）。ts 都没有→None（继续留，不让人事后补 voted_ts 凑数）。"""
    if level != "human":
        return None
    chd, sel, art, chn, evd = (list(flags) + [None] * 5)[:5]
    vc = verbal_correction_time(evd, shape, ts)
    if vc:
        return vc
    if not (source == "artifact" or art or chd in ("cluster_judge", "requery_page") or sel in ("整簇点选", "逐格点选")):
        return None
    times = []
    try:
        evd = json.loads(evd) if isinstance(evd, str) else (evd or {})
    except Exception:  # noqa: BLE001
        evd = {}
    if isinstance(evd, dict):
        times += [evd.get("clicked_at"), (evd.get("recheck_page") or {}).get("at") if isinstance(evd.get("recheck_page"), dict) else None]
    times = [str(t) for t in times if t]
    t = max(times) if times else (str(ts) if ts else "")
    if not t:
        return None
    return t[:19] + "Z" if len(t) >= 19 and not t.endswith("Z") else t


def _ms_iso(ms) -> str:
    import datetime as _dt
    return _dt.datetime.fromtimestamp(int(ms) / 1000, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp_voted(conn, ws: str, events: list[dict], *, stats: dict | None = None,
                 retries: int = 2, sleep_fn=None) -> None:
    """给事件补 ``voted_ts``＝用户点票的原始时间（GM4 12-22）。事件的 ``ts`` 是写入决定表的时刻：旧票（认不出等）事后补落，
    ts 会晚于复审重挂，冒充「重挂后的新票」把复审单关掉（史記 38 u26833）。原始点票在读者票行（level=reader，extra._vote.ts 毫秒）：
    取**同册（册号归一，038＝38）**同 u、同一投票人、不晚于事件写入时刻的最晚一张；找不到就不补（plan 对复审单保持开着并计数）。
    u 是每册各自编号，跨册会撞（汉书 01 册与 25 册都有 u11927）：不比册号会配到别册的票。"""
    us = sorted({e["u"] for e in events if e.get("u") is not None and e.get("voter")})
    if not us and not any(e.get("voter") for e in events):
        return
    import time as _time
    _sleep = sleep_fn or _time.sleep

    def _warn(label: str, err: Exception) -> None:
        msg = f"_stamp_voted {label}（已重试 {retries} 次，ws={ws}）：{type(err).__name__}: {str(err)[:160]}"
        if stats is not None:
            stats.setdefault("stamp_voted_errors", []).append(msg)
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::warning title=settle_sync {label}::{msg}", file=sys.stderr, flush=True)
        else:
            print(f"⚠ {msg}", file=sys.stderr, flush=True)

    def _query_retry(label: str, sql: str, params: tuple):
        last = None
        for attempt in range(retries + 1):
            try:
                return conn.execute(sql, params).fetchall()
            except Exception as e:  # noqa: BLE001
                last = e
                if attempt < retries:
                    _sleep(0.5 * (attempt + 1))
        _warn(label, last)
        return None

    ball: dict[tuple, list[str]] = {}
    for i in range(0, len(us), 1500):
        rows = _query_retry(
            "读读者票失败",
            """SELECT e.u, json_extract(e.extra, '$._vote.voter'), json_extract(e.extra, '$._vote.ts'), json_extract(e.extra, '$._vote.vol'), json_extract(e.extra, '$._vote.t')
  FROM text_decision e WHERE e.ws = ? AND e.level = 'reader' AND e.u IN (SELECT value FROM json_each(?))""",
            (ws, json.dumps(us[i:i + 1500])),
        )
        if rows is None:
            return
        from ..feedback.web_inbox import vote_time
        for u, voter, ms, bvol, bt in rows:
            ms = vote_time({"t": bt, "ts": ms})            # 优先点选时刻 t（网站 12-22 起带），旧票用 ts
            if voter and ms and bvol is not None:
                ball.setdefault((norm_vol(str(bvol)), int(u), str(voter)), []).append(_ms_iso(ms))
    # 缺 u 的老读者票（后来才用 `guji uid items-u` 补 u 的卡，票行 u 仍是空；康熙 04 的 42 张，KX 12-25）：按（册、格键余段、投票人）配；
    # 只配 u 为空的票行，且仍须是同册同格同一投票人、不晚于事件写入——有 u 的票照旧只按 u 配，不放宽
    keys = sorted({str(e.get("key")) for e in events if e.get("voter") and e.get("key") and len(str(e["key"]).split(":")) >= 4})
    nu_ball: dict[tuple, list[str]] = {}
    for i in range(0, len(keys), 1500):
        rows = _query_retry(
            "读无u读者票失败",
            """SELECT e.cell_key, json_extract(e.extra, '$._vote.voter'), json_extract(e.extra, '$._vote.ts'), json_extract(e.extra, '$._vote.vol'), json_extract(e.extra, '$._vote.t'), e.value
  FROM text_decision e WHERE e.ws = ? AND e.level = 'reader' AND e.u IS NULL AND e.cell_key IN (SELECT value FROM json_each(?))""",
            (ws, json.dumps(keys[i:i + 1500])),
        )
        if rows is None:
            rows = []
        from ..feedback.web_inbox import vote_time
        for ck, voter, ms, bvol, bt, bval in rows:
            ms = vote_time({"t": bt, "ts": ms})
            cp = str(ck or "").split(":")
            if voter and ms and bvol is not None and len(cp) >= 4 and norm_vol(str(bvol)) == norm_vol(cp[0]):
                nu_ball.setdefault((norm_vol(cp[0]), ":".join(cp[1:]), str(voter)), []).append((_ms_iso(ms), str(bval or "")))
    for e in events:
        parts = str(e.get("key") or "").split(":")
        evol = norm_vol(parts[0]) if len(parts) >= 4 else None            # 事件格键的册段（缺册段的格键配不了票：保持开着）
        ts = ([t for t in ball.get((evol, int(e["u"]), str(e.get("voter"))), []) if t <= str(e.get("ts") or "")]
              if e.get("u") is not None and evol is not None else [])
        nu = None
        if not ts and evol is not None:
            # 无 u 的票行没有身份证：点票后这册若换过包、格号挪过，同一格键可能已是另一个字。所以这类票只配「票字＝事件字」的，
            # 并标 nu_vote，由 plan 的 nu_text_ok 再核：卡现 u＝书文该格 u、书文现字＝票字、点票后该册没有换包／重放（GM2 12-25，协调者）
            hit = [(t, v) for t, v in nu_ball.get((evol, ":".join(parts[1:]), str(e.get("voter"))), []) if t <= str(e.get("ts") or "") and v and v == str(e.get("shape") or "")]
            ts = [t for t, _ in hit]
            nu = bool(ts)
        if ts:
            e["voted_ts"] = max(ts)
            if nu:
                e["nu_vote"] = True


def read_histories(path: Path) -> dict[str, list[dict]]:
    h: dict[str, list[dict]] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                h.setdefault(r["id"], []).append(r)
    return h


def pending_files(data: Path, skipped: list | None = None) -> list[Path]:
    """条目文件。目录名不是书 id 的（旧 bug 留下的 `pending/siku-zongmu/` 之类）跳过，不让整个工作区对账停摆；
    传 `skipped` 就把被跳过的目录名收进去（12-15 殿本 collect-all 对账连续失败：`ItemStore.open` 对工作区 id 目录抛 ValueError）。"""
    from ..textid import is_text_id
    root = Path(data) / "feedback" / "lists" / "pending"
    out = []
    for f in sorted(root.glob("*/*.items.jsonl")) if root.is_dir() else []:
        if is_text_id(f.parent.name):
            out.append(f)
        elif skipped is not None and f.parent.name not in skipped:
            skipped.append(f.parent.name)
    return out


def _hold_cell_u_mismatch(todo: list[dict], chapter: str, res: dict) -> list[dict]:
    """对账结案前核「卡上的格号在书文里是不是这个 u」：书文这格的 u ≠ 卡的 u、或书文没有这个格号，就不结案（落字没落到卡上那格，
    结案会让卡消失而字没落对）。要 ``GUJI_BOOK_TEXT_ROOT``（book-text 检出根）；没设就只在 stderr 提一句、照旧（缺省开，``GUJI_SETTLE_CELL_U_CHECK=0`` 关）。
    夹注 a／b 半格是两个字，不放宽。结果记在 ``res["cell_u_held"]``。"""
    import sys
    if not todo or not _waive.refuse_off("GUJI_SETTLE_CELL_U_CHECK"):
        return todo
    root = _bt_root()
    if not root:
        print("⚠ 对账没设 GUJI_BOOK_TEXT_ROOT，没核「卡格号＝书文里 u 所在格」", file=sys.stderr)
        return todo
    reader = book_text_reader(root)
    keep = []
    for t in todo:
        it = t["item"]
        c = reader(dict(it, _vol=chapter, _text_id=it.get("_text_id") or it.get("text_id")))
        if c is not None and c.get("u") is not None and it.get("u") is not None and int(c["u"]) == int(it["u"]):
            keep.append(t)
            continue
        why = ("书文里没有这个格号" if c is None else f"书文里 {it.get('cell')} 是 u{c.get('u')}，卡的 u 是 {it.get('u')}")
        res.setdefault("cell_u_held", []).append({"vol": chapter, "cell": it.get("cell"), "u": it.get("u"), "item": it["id"], "why": why})
    return keep


def _tpg_days(ws, vol, items) -> int | None:
    from .. import text_pack_gate as _g
    return _g.hold_days(ws, vol, [h.get("at") or "" for it in items for h in (it.get("_hist") or [])[:1]])


#: 对账真关（pending-settle --apply）的硬闸（协调者 12-28 令）：新关卡规则（只认本人单点／AI 级要第二依据／暂缓批整格不关）上线前一律拒绝。
#: 规则已随 0.8.211 发出；放开条件（骨架带 .central.json 和书文检出根、真实单子干跑依据读得到、GM 签）12-28 晚核过，0.8.212 起打开。
#: 改回 False 即重新拒绝（命令行入口和 sync_workspace 各拒一次）。自动对账的两处另有开关（land-web 的 LAND_WEB_SETTLE、collect-all「待审对账」步），不随本开关打开。
CLOSE_RULE_LIVE = True
REFUSED_EXIT = 77            # pending-settle --apply 被硬闸拒绝的退出码（75 是写库锁被占的临时失败）


#: 对账写进关卡理由的开头。中心库关单闸按这几条认「settle-sync 署名的关单是不是代码写的」（清单见
#: tools/dianjiao/ai_hold/关单理由格式.txt，和这里逐条一致，测试核对）。新增一种理由要两处一起改。
WHY_SETTLED = "对账：同册该格已有落定裁定（"
WHY_RECHECK_SAME = "对账：复审卡，最新裁定（"
CLOSE_WHY_PREFIXES = (WHY_SETTLED, WHY_RECHECK_SAME)


def run_source() -> str:
    """关卡写进 why 末尾的运行来源（协调者 12-28：以后查得到是哪个工作流／哪台机器关的）：GitHub 工作流写「［运行来源 工作流名 #run id］」，
    其他写「［运行来源 主机名］」。取不到就空串，不影响关卡。"""
    import os
    try:
        wf, rid = os.environ.get("GITHUB_WORKFLOW"), os.environ.get("GITHUB_RUN_ID")
        if wf:
            return f"［运行来源 {wf} #{rid or '?'}］"
        import socket
        return f"［运行来源 {socket.gethostname()}］"
    except Exception:  # noqa: BLE001
        return ""
CLOSE_RULE_REFUSAL = "✗ 对账真关（--apply）已拒绝：新关卡规则未上（0.8.208 才放开）。旧规则会拿任何落定事件关卡，12-28 误关过 230 多张。只演练（不加 --apply）照常。"


def load_live_cell_maps(
    book_text_root: str | Path | None, text_id: str, vol: str
) -> tuple[set[str] | None, dict[int, str], dict[str, int | None], str | None]:
    """读取 live book-text 该册的格键集合、`u -> cell`、`cell -> u` 映射与 `pack_sha` 审计值。
    安全守卫：书文根未设、册文件缺失/损坏、或格集合为空时返回 ``(None, {}, {}, None)``。"""
    if not book_text_root or not text_id or not vol:
        return None, {}, {}, None
    import hashlib
    root = Path(book_text_root)
    vol_s = str(vol)
    stripped = vol_s.lstrip("0") or "0"
    candidates = []
    for nm in (vol_s, stripped, stripped.zfill(2), stripped.zfill(3)):
        if nm not in candidates:
            candidates.append(nm)
    vdir = root / "Book" / text_id[-3] / text_id[-2] / text_id[-1] / text_id / "default"
    target = next((vdir / f"{nm}.char.json" for nm in candidates if (vdir / f"{nm}.char.json").is_file()), None)
    if target is None:
        return None, {}, {}, None
    try:
        raw = target.read_bytes()
        data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None, {}, {}, None
    if not isinstance(data, dict):
        return None, {}, {}, None
    live: set[str] = set()
    u_to_cell: dict[int, str] = {}
    cell_to_u: dict[str, int | None] = {}
    for pg in data.get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                a = c.get("a")
                if not a:
                    continue
                norm_a = P.norm_cell(str(a))
                live.add(norm_a)
                u_val = c.get("u")
                u_int = int(u_val) if isinstance(u_val, int) and not isinstance(u_val, bool) else None
                cell_to_u[norm_a] = u_int
                if u_int is not None:
                    u_to_cell[u_int] = norm_a
    if not live:
        return None, {}, {}, None
    pack_sha = str(data.get("pack_sha256") or data.get("pack_sha") or hashlib.sha256(raw).hexdigest())
    return live, u_to_cell, cell_to_u, pack_sha


def load_live_cell_index(book_text_root: str | Path | None, text_id: str, vol: str) -> tuple[set[str] | None, str | None]:
    """读取 live book-text 该册的格键集合与 `pack_sha` 审计值。
    安全守卫：书文根未设、册文件缺失/损坏、或格集合为空时返回 ``(None, None)``，调用方绝不据此撤卡或删卡。"""
    live, _u_to_cell, _cell_to_u, pack_sha = load_live_cell_maps(book_text_root, text_id, vol)
    return live, pack_sha


def is_pending_split_placeholder(item: dict) -> bool:
    """是否为合法的待拆格占位条目（marked `pending_split` / `split_placeholder` / `placeholder`）。"""
    doc = item.get("doc") or {}
    return bool(
        item.get("pending_split")
        or doc.get("pending_split")
        or doc.get("split_placeholder")
        or doc.get("placeholder")
    )


def detect_no_live_cells(
    items: Iterable[dict],
    live_cells: set[str] | None,
    *,
    vol: str = "",
    pack_sha: str | None = None,
    live_u_to_cell: dict[int, str] | None = None,
    live_cell_to_u: dict[str, int | None] | None = None,
) -> dict:
    """检测 `open` 条目中格号已不在 live book-text 里的条目（排除待拆占位）。
    安全守卫：
    - `live_cells` 为 None 或空集合时跳过检查，返回 `skipped=True`；
    - 格号缺失但该条 `u` 仍在 live 册中，或 `cell + 'a'` / `cell + 'b'` 仍存活时（如夹注拆分后卡片仍挂旧的无后缀地址），
      归类为 `stale_cell_addr`（附 `live_cell` 与 `live_u`），**绝不**计入 `no_live_cell` 自动撤下。"""
    if not live_cells:
        return {
            "vol": vol,
            "skipped": True,
            "reason": "live_vol_missing_or_empty",
            "live_cell_count": 0,
            "no_live_cell": [],
            "stale_cell_addr": [],
            "pack_sha": pack_sha,
        }
    u_map = live_u_to_cell or {}
    c_map = live_cell_to_u or {}
    found: list[dict] = []
    stale: list[dict] = []
    for it in items:
        if it.get("state") != "open":
            continue
        if is_pending_split_placeholder(it):
            continue
        cell = P.norm_cell(it.get("cell") or "")
        if cell and cell in live_cells:
            continue
        item_u = it.get("u")
        item_u_int = int(item_u) if isinstance(item_u, int) and not isinstance(item_u, bool) else None
        u_live_cell = u_map.get(item_u_int) if item_u_int is not None else None
        suffix_hits = (
            [cand for cand in (f"{cell}a", f"{cell}b") if cand in live_cells]
            if cell and not cell.endswith(("a", "b"))
            else []
        )
        if u_live_cell is not None or suffix_hits:
            live_cell = u_live_cell if u_live_cell is not None else suffix_hits[0]
            live_u = item_u_int if u_live_cell is not None else c_map.get(live_cell)
            match_kind = "u+suffix" if (u_live_cell is not None and live_cell in suffix_hits) else ("u" if u_live_cell is not None else "suffix")
            stale.append({
                "id": it["id"],
                "cell": cell,
                "u": item_u,
                "vol": vol,
                "live_cell": live_cell,
                "live_u": live_u,
                "match_kind": match_kind,
                "pending_reason": (it.get("doc") or {}).get("pending_reason"),
                "pack_sha": pack_sha,
            })
            continue
        found.append({
            "id": it["id"],
            "cell": cell,
            "u": item_u,
            "vol": vol,
            "pending_reason": (it.get("doc") or {}).get("pending_reason"),
            "pack_sha": pack_sha,
        })
    return {
        "vol": vol,
        "skipped": False,
        "live_cell_count": len(live_cells),
        "no_live_cell": found,
        "stale_cell_addr": stale,
        "pack_sha": pack_sha,
    }


def withdraw_no_live_cells(store, report: dict, *, by: str = BY, apply: bool = False) -> list[dict]:
    """按 `detect_no_live_cells` 报告撤下已消失格的条目（`state='withdrawn'` + `withdraw_reason='no_live_cell'` + `pack_sha`）。
    `apply=False` 为安全干跑，不修改 store；`report['skipped']` 为真时不执行任何写入。"""
    if report.get("skipped"):
        return []
    rows = list(report.get("no_live_cell") or [])
    if not rows or not apply:
        return rows
    done: list[dict] = []
    for entry in rows:
        r = store.items.get(entry["id"])
        if r is None or r.get("state") != "open":
            continue
        store.withdraw(
            entry["id"],
            by=by,
            why="no_live_cell",
            withdraw_reason="no_live_cell",
            pack_sha=entry.get("pack_sha"),
        )
        done.append(entry)
    return done


def sync_workspace(conn, ws: str, data: Path, apply: bool = False, by: str = BY, *,
                   only_cells: set[str] | None = None, only_vols: set[str] | None = None, only_batch: str | None = None,
                   report_no_live_cell: bool = False, withdraw_no_live_cell: bool = False,
                   book_text_root: str | Path | None = None) -> dict:
    """扫一个工作区数据目录的全部条目文件，对账。返回 `{files, open, resolved, recheck_kept, rows: [...]}`；
    `apply` 才追加版本（`ItemStore.resolve`），不重导整张单（网站按现算藏掉已落定的格，整张单不必动）。
    过滤（GM4 12-23，所有书通用）：``only_cells``（格号 ``页:列:格``，不带册前缀）、``only_vols``（册，如 04）只对账这些开着条目；
    ``only_batch``：只收「落定它的事件 id 含这个批次名」的（事件 id 形如 evt_<批>_NNN）。给了任一过滤，挂起／清除不结案标记也只碰过滤内的条目。
    U3：``report_no_live_cell`` 做只读无存活格干跑报告；``withdraw_no_live_cell`` 撤下确认已消失的 open 条目（附 `withdraw_reason='no_live_cell'` 与 `pack_sha`）。"""
    if apply and not CLOSE_RULE_LIVE:
        raise RuntimeError(CLOSE_RULE_REFUSAL)
    stores = []
    skipped: list[str] = []
    for f in pending_files(data, skipped):
        text_id, chapter = f.parent.name, f.name.split(".", 1)[0]
        s = P.ItemStore.open(data, text_id, chapter)
        stores.append((s, read_histories(f), chapter))
    us = sorted({int(r["u"]) for s, _, _ in stores for r in s.items.values()
                 if r.get("state") == "open" and r.get("u") is not None})
    events = load_events(conn, ws, us) if us else []
    aliases = alias_map_for(data)
    bt_root = book_text_root if book_text_root is not None else _bt_root()
    # 切坏／认不出／残坏票不结案（GM2 12-22）：Web 待审列表按 note 前缀过滤上线前不开（GUJI_SETTLE_KEEP=1 才开；GUJI_BOOK_TEXT_ROOT＝book-text 检出根）
    text_of = book_text_reader(bt_root) if os.environ.get("GUJI_SETTLE_KEEP") == "1" and bt_root else None
    _norm_cache: dict[str, object] = {}

    def _norm_of(it):          # 本书码位表（严格读：读不到抛 CodepointTableError，这一轮停，不当空表，GM4 12-28）
        from ..charnorm import load_norm_strict
        b = str(it.get("_vol") or it.get("vol") or "")      # 册 yaml（books/<册>.yaml）才有本册码位表
        if b not in _norm_cache:
            _norm_cache[b] = load_norm_strict(data, b or None)
        return _norm_cache[b]
    rt_ok = rt_why = None
    if bt_root and os.environ.get("GUJI_SETTLE_RECHECK_TEXT", "0") == "1":
        rt_ok, rt_why = make_recheck_text_rule(book_text_reader(bt_root), None, norm_of=_norm_of)
    if bt_root:
        import subprocess, sys   # 读书文前报检出的 commit（GM2 12-25：旧检出会让「书文现字＝事件字」一直不成立）
        try:
            _h = subprocess.run(["git", "-C", str(bt_root), "log", "-1", "--format=%h %cI %s"], capture_output=True, text=True, timeout=20).stdout.strip()
            print(f"对账读的 book-text 检出：{_h or '读不到 commit'}（不会自动拉；请先 git pull origin dev）", file=sys.stderr)
        except Exception:  # noqa: BLE001
            pass
    try:
        from ..charnorm import codepoints_of as _cpo, load_norm as _ln
        _ai_same = _ln(None, _cpo(data, "")).same        # 码位归一：戶／戸 这类按同字比，免得关不掉
    except Exception:  # noqa: BLE001 —— 读不到码位表：字面比（更严，宁留卡开）
        _ai_same = None
    nu_ok = make_nu_text_ok(bt_root, book_text_reader(bt_root)) if bt_root else None
    res = {"files": len(stores), "skipped_dirs": skipped, "open": 0, "resolved": 0, "recheck_resolved": 0, "recheck_kept": 0, "recheck_ai_held": 0, "no_ballot_kept": 0,
           "kept_seg_fix": 0, "kept_unrec": 0, "kept_damaged": 0, "noted": 0, "rows": []}
    if report_no_live_cell or withdraw_no_live_cell:
        res["no_live_cell"] = {"reports": [], "found": 0, "withdrawn": 0, "stale_cell_addr": [], "skipped_vols": []}
    for s, hist, chapter in stores:
        if only_vols is not None and chapter.lstrip("0") not in {v.lstrip("0") for v in only_vols}:
            continue
        opens = [dict(r, _vol=chapter, _text_id=s.text_id) for r in s.items.values() if r.get("state") == "open"
                 and (only_cells is None or str(r.get("cell")) in only_cells)]
        res["open"] += len(opens)
        if report_no_live_cell or withdraw_no_live_cell:
            live_cells, live_u_to_cell, live_cell_to_u, pack_sha = load_live_cell_maps(bt_root, s.text_id, chapter)
            nlc = detect_no_live_cells(
                opens, live_cells, vol=chapter, pack_sha=pack_sha,
                live_u_to_cell=live_u_to_cell, live_cell_to_u=live_cell_to_u,
            )
            res["no_live_cell"]["reports"].append(nlc)
            if nlc["skipped"]:
                res["no_live_cell"]["skipped_vols"].append(chapter)
            else:
                res["no_live_cell"]["found"] += len(nlc["no_live_cell"])
                if nlc.get("stale_cell_addr"):
                    res["no_live_cell"]["stale_cell_addr"].extend(nlc["stale_cell_addr"])
                if withdraw_no_live_cell and nlc["no_live_cell"]:
                    wd = withdraw_no_live_cells(s, nlc, by=by, apply=True)
                    res["no_live_cell"]["withdrawn"] += len(wd)
                    s.save()
                    # 从本轮 opens 中排除已撤下的条目
                    wd_ids = {x["id"] for x in wd}
                    opens = [r for r in opens if r["id"] not in wd_ids]
        st: dict = {}
        todo = plan(opens, events, hist, aliases, stats=st, text_of=text_of, recheck_text_ok=rt_ok, recheck_text_why=rt_why, nu_text_ok=nu_ok, ws=ws, nod_text_of=(text_of or (book_text_reader(bt_root) if bt_root else None)),
                   ai_text_of=(book_text_reader(bt_root) if bt_root else None), ai_same=_ai_same, ai_check=True, ai_norm_of=_norm_of)
        if only_batch:
            _drop_why(st, todo, [t for t in todo if only_batch in str(t["event"].get("id") or "")],
                      f"不在 --batch {only_batch} 过滤内（按裁定事件号匹配）")
            todo = [t for t in todo if only_batch in str(t["event"].get("id") or "")]
        if todo:                                   # 书文没跟上现行 main 包（对不上／未检）：这册的卡本轮都不结案，对上了下一趟自动补结（GM2 12-28，text_pack_gate）
            _why_tp = _pack_gate_why(s.text_id, chapter, data, strict_u=apply)
            if _why_tp:
                import sys as _sys_
                res.setdefault("pack_held", []).append({"vol": chapter, "n": len(todo), "why": _why_tp,
                                                        "days": _tpg_days(ws, chapter, [{"_hist": hist.get(t["item"]["id"])} for t in todo])})
                print(f"::warning title=书文与main包不一致::{ws} 册{chapter}：{len(todo)} 张卡本轮不结案。{_why_tp}", file=_sys_.stderr)
                _drop_why(st, todo, [], f"整册本轮不结案：{_why_tp}")
                todo = []
            elif todo and bt_root:          # 整册放行后，u 对不上的格（不到 2%）逐格不结案，等 u 对上再补
                from .. import text_pack_gate as _tpg2
                _t = s.text_id
                _bad = _tpg2.cell_holds(_t, chapter.lstrip("0") or "0", Path(bt_root) / "Book" / _t[-3] / _t[-2] / _t[-1] / _t / "default", wsdir=data, datadir=data)
                if _bad:
                    _held = [t for t in todo if _tpg2._tail3(t["item"].get("cell") or "") in _bad]
                    if _held:
                        res.setdefault("u_held", []).append({"vol": chapter, "n": len(_held), "days": _tpg_days(ws, chapter, [{"_hist": hist.get(t["item"]["id"])} for t in _held]), "cells": sorted({t["item"].get("cell") for t in _held})[:20]})
                        _hid = {t["item"]["id"] for t in _held}
                        _drop_why(st, _held, [], "这格的 u 在书文与身份账里对不上（本册其余格放行），等对上再补")
                        todo = [t for t in todo if t["item"]["id"] not in _hid]
        from .. import land_stop as _ls            # 停落名单（换图页 u 绑错，CV0 12-25）：名单页上的卡不按 u 结案；名单读不出时登记过的书的卡都不结（报在 stop_held）
        if todo and _ls.active():
            _keep = []
            for t in todo:
                _pp = str(t["item"].get("cell") or "").split(":")
                try:
                    _pg = int(_pp[1] if len(_pp) >= 4 else _pp[0])
                except ValueError:
                    _pg = None
                _w = _ls.check(s.text_id, chapter.lstrip("0") or "0", _pg, t["item"].get("u"))
                if _w:
                    res.setdefault("stop_held", []).append({"vol": chapter, "cell": t["item"].get("cell"), "u": t["item"].get("u"), "item": t["item"]["id"], "why": _w})
                    _drop_why(st, [t], [], f"停落名单：{_w}")
                else:
                    _keep.append(t)
            todo = _keep
        _n_cu = len(res.get("cell_u_held") or [])
        todo = _hold_cell_u_mismatch(todo, chapter, res)          # 卡格号≠书文里这个 u 所在格：不结案（GM2 12-25，和 land-web 的 vote_cell_mismatch 同口径）
        for _h in (res.get("cell_u_held") or [])[_n_cu:]:
            st.setdefault("why_open", {})[_h["item"]] = f"卡格号与书文里这个 u 所在格不一致：{_h['why']}"
        todo = _hold_no_basis(todo, data, s, chapter, ws, events, bt_root, res, st)
        res["no_ballot_kept"] += st.get("no_ballot_kept", 0)
        res["nu_ballot_kept"] = res.get("nu_ballot_kept", 0) + st.get("nu_ballot_kept", 0)
        res["recheck_kept"] += st.get("recheck_kept", 0)
        res["recheck_ai_held"] += st.get("recheck_ai_held", 0)
        done_ids = {t["item"]["id"] for t in todo}
        for r_ in opens:
            if r_["id"] not in done_ids:
                res.setdefault("not_closed", []).append({"vol": chapter, "cell": r_.get("cell"), "u": r_.get("u"), "item": r_["id"],
                                                         "why": (st.get("why_open") or {}).get(r_["id"]) or "没记下是哪条规则挡的（请把这张卡报给 GM）"})
        for k in ("kept_seg_fix", "kept_unrec", "kept_damaged"):
            res[k] += st.get(k, 0)
        for k in ("kept_nochar_no_text", "conflict_kept", "skip_list_kept", "ask_kept"):
            res[k] = res.get(k, 0) + st.get(k, 0)
        if st.get("conflict_cards"):
            res.setdefault("conflict_cards", {}).update(st["conflict_cards"])         # 提示复核：卡 id → 新票与旧人裁
        res["hold_cleared_planned"] = res.get("hold_cleared_planned", 0) + len(st.get("hold_clear") or {})
        if apply:
            for iid, (kind, prefix, fp) in (st.get("hold_set") or {}).items():
                doc = s.items[iid].get("doc") or {}
                if doc.get(HOLD_FIELD) == kind and doc.get(HOLD_FP) == fp:
                    continue                                    # 已挂过，不再追加版本
                old = doc.get("note") or ""
                s.set_fields(iid, {HOLD_FIELD: kind, HOLD_FP: fp, HOLD_OFF: None,
                                   "note": old if old.startswith(prefix) else prefix + (f"｜{old}" if old else "")},
                             by=by, why="对账：切坏／认不出／残坏票，书文该格仍有字，不结案（GM2 12-22 口径）", op="hold")
                res["noted"] += 1
            for iid, why in (st.get("hold_clear") or {}).items():
                doc = s.items[iid].get("doc") or {}
                note = doc.get("note") or ""
                for pf in KEEP_PREFIX.values():
                    if note.startswith(pf):
                        note = note[len(pf):].lstrip("｜")
                s.set_fields(iid, {HOLD_FIELD: None, HOLD_FP: None, "note": note or None,
                                   **({HOLD_OFF: st["hold_off"][iid]} if iid in (st.get("hold_off") or {}) else {})},
                             by=by, why=f"对账：清除不结案标记（{why}）", op="hold_clear")
                res["hold_cleared"] = res.get("hold_cleared", 0) + 1
        for t in todo:
            it = t["item"]
            res["resolved"] += 1
            res["recheck_resolved"] += t["recheck"]
            res["rows"].append({"book": s.text_id, "vol": chapter, "cell": it["cell"], "u": it["u"], "item": it["id"],
                                "event": t["event"]["id"], "recheck": t["recheck"],
                                "v": t["event"].get("v"), "shape": t["event"].get("shape")})
            if apply:
                s.resolve(it["id"], by=by, event=t["event"]["id"], why=str(t["why"]) + run_source())
        if apply:
            s.save()
            res["reader_writeback"] = res.get("reader_writeback", 0) + _reader_writeback(data, s.text_id, chapter, res["rows"], by)
    return res


def _reader_writeback(data: Path, text_id: str, chapter: str, rows: list[dict], by: str) -> int:
    """条目落定后把结果记回意见池里同格的读者改字意见（review/reader_items.py writeback）；没有意见池的书不管。"""
    root = Path(data) / "feedback" / "lists" / "opinions"
    if not (root / text_id).is_dir():
        return 0
    from ..opinions.ingest import vol3
    from ..opinions.store import open_store
    from . import reader_items as R
    pool = open_store(text_id, root=root, by=by)
    n = R.writeback(pool, [r for r in rows if r["book"] == text_id and vol3(r["vol"]) == vol3(chapter)], by=by, vol=chapter)
    if n:
        pool.save()
    return n


# ---- 对账「新单没列就关卡」前核依据（GM2 12-28；305 张 pipeline 自动关卡，关卡理由只有 pipeline） ----
# 卡开着、新单上没有了，只有该格在中心库里有够格裁定事件（load_events 口径）才可以关；没有就保持开着；读不到库＝一张也不关。
# reconcile(..., has_basis=...) 由 land 与 `guji pending reconcile` 传入。
_BLANK_CHARS = ("□", "〓", "▣", None, "")


def _is_figure(e: dict) -> bool:
    """旧写法的认不出票：v=figure 且没有字（还没迁成 unrec 的；GM3 12-28）。带字的 figure 是别的意思，不在此列。"""
    return e.get("v") == "figure" and not e.get("shape")


def _parse_t(t) -> float | None:
    import datetime as dt
    try:
        return dt.datetime.fromisoformat(str(t or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _answerer_row(e: dict) -> dict:
    """事件 → answerer.classify 要的行（submitted_by／by 原样带前缀，level 用事件级别）。"""
    return {"id": e.get("id"), "submitted_by": e.get("sby"), "by": e.get("by") or e.get("voter"), "level": e.get("lv") or "human",
            "source": e.get("src") or "", "extra": {"source": e.get("src") or ""}}


def owner_pred():
    """``is_owner(event)->bool``：事件是不是用户**本人**答的，用统一的作答者分类 ``answerer.is_own``（GM3 d8d539de，gm4_monitor 同一个）。
    先探一次登记名单：读不到抛 OwnerIdsMissing，由调用方当「读不到裁定」处理（关卡一律不关，监控记 0 并告警）。"""
    from .. import owner_ids as O
    from ..answerer import own_tier
    O.owner_bys(), O.member_codes(), O.anon_ids()
    return lambda e: own_tier(_answerer_row(e)) == 1


def user_unrec_answers(events: list[dict], is_owner, gap_s: int = 3600) -> int:
    """用户**本人**对这一格答了几次「认不出」（unrec 和无字 figure；AI、读者、别的会员都不数）。关卡（settle_sync）与监控
    （tools/gm4_monitor._two_unrec）共用这一个函数，以这里为准（GM3／GM4 12-28）。同一次作答的多条记录只算一次，去重次序：
    ①extra.overrides（转存事件指向原票，全唐文 12-05 原票与 12-23 转存隔 18 天）；②点选时刻 voted_ts／pick_ts 相同；
    ③都没有标识的才按事件时刻聚类（相差不到 gap_s 的并成一次，也并进时刻相近的已标识作答）。
    事件字段：id、v、lv、ts、voted_ts、pick_ts、ovr、voter／by、sby。"""
    evs = [e for e in events if (e.get("v") == "unrec" or _is_figure(e)) and is_owner(e)]
    parent: dict = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)
    by_key: dict = {}
    for e in evs:
        eid = str(e.get("id"))
        find(eid)
        if e.get("ovr"):
            union(eid, str(e["ovr"]))
        k = e.get("voted_ts") or e.get("pick_ts")
        if k:
            if k in by_key:
                union(eid, by_key[k])
            else:
                by_key[k] = eid
    ident = [e for e in evs if e.get("ovr") or e.get("voted_ts") or e.get("pick_ts")]
    for e in evs:
        if e in ident:
            continue
        t = _parse_t(e.get("ts"))
        if t is None:
            continue
        near = [str(x.get("id")) for x in evs if x is not e and (t2 := _parse_t(x.get("voted_ts") or x.get("pick_ts") or x.get("ts"))) is not None
                and abs(t - t2) < gap_s]
        for n in near:
            union(str(e.get("id")), n)
    return len({find(str(e.get("id"))) for e in evs})


def basis_ok_ids(withu: list[dict], events: list[dict], chapter: str, aliases, *, text_chars: dict | None = None, norm=None,
                 stopped=frozenset(), is_owner=None, held_batches=frozenset()) -> tuple[set, dict]:
    """哪些开卡「有合格依据」（关卡口径，GM3 12-28 四条）：以该格**最新**够格裁定（load_events 已滤掉 AI 只看图、夹注暂停期 AI、补记 landed_only）为准——
    - 停落名单／现字冻结命中（stopped 里的卡 id）：不关；
    - 最新是没给出字的票（认不出／切坏／残坏／空 confirm）：书文该格有字时不关（认不出：同一格**两次作答**才收，记「两次认不出，留原字」，
      按作答时刻数，网站原票和收单后写成 figure 的两条记录是同一次作答只算一次）；书文该格是 □ 类的认不出算定案可关；切坏／残坏不关；
    - 最新是带字裁定：要读得到书文现字，且现字就是该裁定字落进书文后的字（codepoint_canon.text_matches_ruling，不折叠异体），不同不关；
      读不到书文／归一表＝判不了，不关。
    返回 (id 集合, {id: 原因})。「格已删」另在 close_basis_checker 里处理。"""
    from ..codepoint_canon import text_matches_ruling
    by_u: dict[int, list[dict]] = {}
    for e in events:
        by_u.setdefault(int(e["u"]), []).append(e)
    ok: set = set()
    why: dict = {}
    for r in withu:
        if r["id"] in stopped:
            continue
        evs = [e for e in by_u.get(int(r["u"]), ()) if key_is_cell(e.get("key"), chapter, r["cell"], aliases)]
        if held_batches and any(e.get("batch") in held_batches for e in evs):
            continue        # 这格有暂缓批（登记表 human_batch_hold，如全唐文 647 行）的事件：整格不关，不落到更早的 AI 事件上去关，答复后删登记行就放开
        qual = [e for e in evs if (effective_level(e, is_owner) != "ai" or ai_second_basis(e))
                and not (effective_level(e, is_owner) == "human2" and (_no_answer(e) or _is_figure(e)))]     # AI 级（含升人裁）没有第二依据的不算依据
        if not qual:
            continue
        last = max(qual, key=_ev_rank)
        u_in_text = text_chars is not None and int(r["u"]) in text_chars
        cur = text_chars.get(int(r["u"])) if u_in_text else None
        if _no_answer(last) or _is_figure(last):
            blank = u_in_text and cur in _BLANK_CHARS       # u 不在书文（可能是换号 into）不走 blank 分支，交给「格已删」判断
            if (last.get("v") == "unrec" or _is_figure(last)) and u_in_text:
                n = user_unrec_answers(qual, is_owner) if is_owner is not None else 0          # 名单读不到（None）：两次认不出一律不关
                if blank:
                    ok.add(r["id"])                                    # 书文是 □ 类：认不出就是定案（无 Unicode 对应字，导出写 unk）
                elif n >= 2:
                    ok.add(r["id"])
                    why[r["id"]] = "两次认不出，留原字"
            continue
        if text_chars is None or norm is None:
            continue                                                   # 读不到书文或归一表：裁定字和现字比不了，不关
        lv = "ai" if effective_level(last, is_owner) == "ai" else "human"
        if text_matches_ruling(cur, last.get("shape"), norm, lv):
            ok.add(r["id"])
            if effective_level(last, is_owner) == "human2":
                why[r["id"]] = TIER2_WHY
    return ok, why


BATCH_CLOSE_IDS = "batch_close_ids"          # 登记表同目录下放单号清单的文件夹


def _batch_close_regs(ws: str, path: Path | None = None, today: str | None = None) -> list[tuple[str, str, frozenset | None]]:
    """登记表机制 batch_close_ok 的有效行 → ``[(批名, 批准时刻, 只许关的条目 id)]``；没写清单的第三项是 None（整批）。
    覆盖对象写「批名 批准时刻」或「批名 批准时刻 清单=文件名」。到期、读不出、格式不对＝没有这一行；清单读不到＝空集（一张都不关），不当成没限制。"""
    from datetime import date
    from .. import account_registry as AR
    today = today or date.today().isoformat()
    p = Path(path or AR.REGISTRY_F)
    out: list[tuple[str, str, frozenset | None]] = []
    try:
        rows = AR.mechanisms(p)
    except (AR.RegistryUnreadable, OSError):
        return []
    for d in rows:
        if d.get("机制") != "batch_close_ok" or d.get("状态") != "豁免" or ws not in d.get("ws", "").split(",") or (d.get("到期") or "") < today:
            continue
        c = (d.get("覆盖对象") or "").split()
        if len(c) == 2:
            out.append((c[0], c[1], None))
        elif len(c) == 3 and c[2].startswith("清单="):
            try:
                txt = (p.parent / BATCH_CLOSE_IDS / Path(c[2][3:]).name).read_text(encoding="utf-8")
                out.append((c[0], c[1], frozenset(x.strip() for x in txt.splitlines() if x.strip() and not x.startswith("#"))))
            except (OSError, UnicodeDecodeError):
                out.append((c[0], c[1], frozenset()))
    return out


def batch_close_rows(ws: str, path: Path | None = None, today: str | None = None) -> dict[str, str]:
    """用户点名同意「这一批的单也关」的批次：``{批名: 批准时刻}``（只认全等批名）。没有登记＝没有例外（宁可不关）。"""
    return {b: at for b, at, _ in _batch_close_regs(ws, path, today)}


def batch_close_only(ws: str, path: Path | None = None, today: str | None = None) -> dict[str, frozenset]:
    """只同意关一部分的批：``{批名: 只许关的条目 id}``（用户只看过一批里的一部分时，登记行必须带清单）。"""
    return {b: ids for b, _, ids in _batch_close_regs(ws, path, today) if ids is not None}


def batch_close_ids(withu: list[dict], events: list[dict], chapter: str, aliases, hists: dict, rows: dict[str, str], *,
                    only: dict[str, frozenset] | None = None, text_chars=None, stopped=frozenset(), held_batches=frozenset()) -> dict[str, dict]:
    """点名批例外（用户 12-28 点选「关掉这一批」）：返回 ``{卡 id: 那条裁定事件}``。整批同意不当人裁，只让这批的卡能关，逐格全部满足才算：
    ①格上最新的裁定是登记批里的 AI 带字裁定；②书文现字就是这个字；③格上没有任何非 AI 的意见（人裁、读者票、看不清、切坏），有就走原规则；
    ④卡这一段是批准时刻之前开的（之后新开的是新问题，不算批过）；⑤没停落、没冻结、不在暂缓批、卡没挂保持标记；
    ⑥登记行带单号清单（only）的批，只认清单里的卡：同批里用户没看过的格不跟着关。"""
    if not rows or text_chars is None:
        return {}
    by_u: dict[int, list[dict]] = {}
    for e in events:
        by_u.setdefault(int(e["u"]), []).append(e)
    out: dict[str, dict] = {}
    for r in withu:
        if r["id"] in stopped or (r.get("doc") or {}).get(HOLD_FIELD):
            continue
        evs = [e for e in by_u.get(int(r["u"]), ()) if key_is_cell(e.get("key"), chapter, r["cell"], aliases)]
        if not evs or any(e.get("lv") != "ai" or _no_answer(e) or _is_figure(e) or e.get("batch") in held_batches for e in evs):
            continue
        last = max(evs, key=_ev_rank)
        ok_at = rows.get(str(last.get("batch") or ""))
        if not ok_at or not last.get("shape") or text_chars.get(int(r["u"])) != last["shape"]:
            continue
        if only and r["id"] not in only.get(str(last["batch"]), (r["id"],)):
            continue
        opened = open_run_start(hists.get(r["id"]) or [r]) or r.get("at") or ""
        if not opened or str(opened) >= ok_at:
            continue
        out[r["id"]] = last
    return out


def _text_chars(text_id: str, chapter: str, root: str | Path | None = None):
    """书文这册 {u: 现字}；读不到返回 None。``root`` 缺省取环境里的书文检出根。"""
    try:
        from .. import text_pack_gate as G
        root = root or _bt_root()
        if not root:
            return None
        t = text_id
        doc = G.read_text_char(Path(root) / "Book" / t[-3] / t[-2] / t[-1] / t / "default", chapter)
        if not doc:
            return None
        return {int(c["u"]): c.get("c") for pg in doc.get("pages") or [] for col in pg.get("columns") or [] for c in col.get("cells") or []
                if c.get("u") is not None}
    except Exception:  # noqa: BLE001
        return None


def _stopped_ids(ws_id: str, chapter: str, withu: list[dict]) -> set | None:
    """停落名单（页／u，land_stop）或现字冻结（char_freeze）命中的开卡 id；名单读不出（读不出就不能当没有）返回 None。"""
    try:
        from .. import land_stop, char_freeze
        frozen = char_freeze.load(ws_id)
        out = set()
        vol = chapter.lstrip("0") or "0"
        for r in withu:
            try:
                pg = int(str(r["cell"]).split(":")[-3])
            except (ValueError, IndexError):
                pg = None
            if land_stop.check(ws_id, vol, pg, r["u"]) or (vol, int(r["u"])) in frozen:
                out.add(r["id"])
        return out
    except Exception:  # noqa: BLE001
        return None


def _gone_u_sets(text_id: str, chapter: str, data):
    """(书文里有的 u 集合, 账里现行的 u 集合, 账里标 gone（真删）的 u 集合, {并入别号的 u: 目标 u})；
    书文或账读不到、或是空的返回 None（格已删判不了，不关）。并入别号（into）的不是真删，卡要跟到目标 u，不在 gone 里。"""
    try:
        from .. import text_pack_gate as G
        from ..uid.ledger import Ledger
        root = _bt_root()
        if not root or not data:
            return None
        t = text_id
        vdir = Path(root) / "Book" / t[-3] / t[-2] / t[-1] / t / "default"
        doc = G.read_text_char(vdir, chapter)
        led = None
        for nm in G._vol_names(chapter):
            if (Path(data) / "feedback" / "uid" / f"{nm}.jsonl").is_file():
                led = Ledger.load(nm, Path(data) / "feedback" / "uid")
                break
        if not doc or led is None:
            return None
        tu = set(G.text_u(doc).values())
        lu = {int(u) for u in led.current().values()}
        ret = led.retired()
        gone = {int(u) for u, d in ret.items() if d.get("gone")}
        into = {int(u): int(d["into"]) for u, d in ret.items() if "into" in d}
        return (tu, lu, gone, into) if tu and lu else None
    except Exception:  # noqa: BLE001
        return None


def named_close_filter(ws, data, text_id: str, chapter: str, store, ids) -> tuple[set, dict] | None:
    """按格／按条目点名关卡（收单 resolve_items、落票 cellvotes._resolve_items、``pending resolve``）统一走这一个入口，和对账同一套依据判断
    （close_basis_checker：只认本人单点、AI 级要第二依据、暂缓批整格不关、书文是 □／没书文不关、停落／冻结不关）。点名只多一份名单，不免依据（GM4 #25）。
    返回 (允许关的条目 id 集合, {被拒的条目 id: 类别})；依据读不到（库、登记表、书文）返回 None＝一个都不许关。"""
    chk = close_basis_checker(ws, data, text_id, chapter, store)
    if chk is None:
        return None
    ids = list(ids)
    ok = {i for i in ids if i in store.items and chk(store.items[i])}
    return ok, {i: (chk.cat(store.items[i]) if i in store.items else "条目不在本册") for i in ids if i not in ok}


def _drop_why(st: dict, before: list[dict], after: list[dict], msg: str) -> None:
    """``before`` 里有、``after`` 里没有的卡记下原因（干跑要能说出每张卡挡在哪一步，来信 #162）。"""
    keep = {t["item"]["id"] for t in after}
    for t in before:
        if t["item"]["id"] not in keep:
            st.setdefault("why_open", {})[t["item"]["id"]] = msg


def _hold_no_basis(todo: list[dict], data, store, chapter: str, ws: str, events: list[dict], bt_root, res: dict, st: dict) -> list[dict]:
    """对账也过关卡依据（CV0 12-28）：``plan`` 说可关的，还要过 close_basis_checker（本人单点／AI 级要第二依据／暂缓批整格不关／裁定字＝书文现字）。
    只收紧不放宽；依据读不到整册本轮不关。挡下的记进 ``res["basis_held"]``。演练和真关同样过。"""
    if not todo:
        return todo
    chk = close_basis_checker(None, data, store.text_id, chapter, store, wsid=ws, events=events, bt_root=bt_root)
    keep, held = [], []
    for t in todo:
        it = t["item"]
        if chk is not None and chk(it):
            keep.append(t)
            continue
        why = "依据读不到" if chk is None else chk.cat(it)
        held.append({"vol": chapter, "cell": it.get("cell"), "u": it.get("u"), "item": it["id"], "why": why})
        st.setdefault("why_open", {})[it["id"]] = f"关卡依据不够：{why}"
    if held:
        res.setdefault("basis_held", []).extend(held)
    return keep


NONRULING_KINDS = {"duplicate": "重复卡", "cell_gone": "格已不存在", "misplaced": "挂错格", "self_withdrawn": "书线撤回自己挂的卡"}


def nonruling_close_check(kind: str, item: dict, store, *, keep: dict | None, text_id: str, chapter: str, data, by: str, has_human=None, has_basis=None) -> str | None:
    """手工关卡的正当「非裁定」出口（协调者 12-28）：重复卡／格已不存在／挂错格／书线撤回自己挂的卡。机器能核的就核，核不过返回理由（None＝可关）。
    这类关卡 doc.review 记 ``nonruling``、why 以「非裁定关（类）」开头，**不冒充已裁定**，单独计数。"""
    if kind not in NONRULING_KINDS:
        return f"close-kind 只认 {'、'.join(NONRULING_KINDS)}"
    if kind in ("duplicate", "misplaced"):
        if has_human is None or has_basis is None:
            return "查不到这格有没有人裁／读者票，不能按重复／挂错格关"
        if has_human(item) and not has_basis(item):
            return "被关的这张的格上有人裁或读者票、书文字又没落到票字，不许按重复／挂错格关（先落字或留这张）"
        if not keep or keep.get("id") == item.get("id"):
            return "要用 --keep-card 指出留下的那张（不能是它自己）"
        if keep.get("state") != "open":
            return f"留下的那张 {keep.get('id')} 不是开着的（{keep.get('state')}），不能把唯一一张关掉"
        same_cell, same_u = keep.get("cell") == item.get("cell"), (keep.get("u") is not None and keep.get("u") == item.get("u"))
        if kind == "duplicate" and not (same_cell or same_u):
            return "重复卡要求留下的那张和它同格或同 u"
        if kind == "misplaced" and same_cell:
            return "挂错格要求留下的那张在别的格（同格请用 duplicate）"
        return None
    if kind == "cell_gone":
        if item.get("u") is None:
            return "没有 u，账上查不到这格，不能认格已不存在"
        gs = _gone_u_sets(text_id, chapter, data)
        if gs is None:
            return "书文或身份账读不到，格已不存在判不了"
        t_us, l_us, g_us, _ = gs
        u = int(item["u"])
        return None if (u in g_us and u not in t_us and u not in l_us) else "账里这个 u 不是「已作废且书文、现行账都没有」，不能认格已不存在"
    src = str(item.get("src") or "")
    if not (src.startswith("human:") or src.startswith("script:")):
        return "只有人手／脚本自己挂的卡（src 是 human:／script:）能按撤回关"
    if src.split(":", 1)[1] != by:
        return f"这张卡是 {src} 挂的，只能由挂卡人自己撤回（你是 {by}）"
    if not by:
        return "环境变量 GUJI_ACTOR 没设，认不出是谁，不能按撤回关（不认 --by 自填）"
    if has_human is None or has_human(item):
        return "这格已有人作答（或查不到有没有），不能按撤回关"
    return None


def _unreadable_metric(text_id: str, chapter: str, n: int, why: str) -> None:
    """关卡「依据读不到」记进 scada（review/close_basis_unreadable，每册：1＝这趟读不到、本册一张没关；0＝读得到）；不为 0 就报（GM4 12-28）。写不进不影响关卡。"""
    try:
        from . import reopen_metrics as RM
        RM.emit_changed(text_id, chapter, "close_basis_unreadable", "关卡依据读不到（1＝本趟本册一张没关）", n, "count", {"why": why} if why else None)
    except Exception:  # noqa: BLE001
        pass


_PACK_BATCHES = None


def pack_backing_batches() -> set:
    """事件没自报 ref／machine 时，准由关卡对包补核的批次（config/pack_backing_batches.tsv）。读不到当空（宁可不关）。"""
    global _PACK_BATCHES
    if _PACK_BATCHES is None:
        try:
            f = Path(__file__).resolve().parent.parent / "config" / "pack_backing_batches.tsv"
            _PACK_BATCHES = {ln.split("\t")[0].strip() for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")}
        except OSError:
            _PACK_BATCHES = set()
    return _PACK_BATCHES


def _pack_backed(events: list[dict], wsid: str, chapter: str, text_chars: dict | None, wsdir=None) -> list[dict]:
    """关卡自己对包核「整理本同字／机器首选同字」（协调者 12-28，来信 #151）：事件自报的 ref／machine 一律不认，换成现行 main 包里读到的值，
    口径同 land-web（backing_verdict：同义异体、通假对字不收）。包读不到／对不上／核不过＝这条事件不算有依据，原因记在 ``pack_why``。
    没自报值的旧事件只有点名批次才对包补核（其余照旧不算依据，避免顺带放开别的批）。返回新列表，不改传入的事件。
    包在 GUJI_WORKSPACE（没设用 ``wsdir``）／GUJI_WORKSPACE_ROOT 下取。"""
    from .. import ai_hold as AH
    from .. import basis_class as BC
    need = (BC.REF_SAME, BC.MACHINE_SAME)
    named = pack_backing_batches()

    def _check(e):
        return e.get("bc") in need and bool(e.get("ref") or e.get("machine") or e.get("batch") in named)
    if not any(_check(e) for e in events):
        return events
    prev = os.environ.get("GUJI_WORKSPACE")
    if wsdir and not prev:
        os.environ["GUJI_WORKSPACE"] = str(Path(wsdir).resolve())
    out: list[dict] = []
    try:
        with AH.pack_session():
            for e in events:
                if not _check(e):
                    out.append(e)
                    continue
                e = {k: v for k, v in e.items() if k not in ("ref", "machine")}
                out.append(e)
                u, key = int(e["u"]), e.get("key")
                ref = AH.pack_ref_char(wsid, chapter, key, u)
                mach = AH.pack_machine_char(wsid, chapter, key, u)
                scores = AH.pack_candidate_scores(wsid, chapter, key, u)
                bv = AH.backing_verdict(e["bc"], str(e.get("shape") or ""), (text_chars or {}).get(u), ref, mach,
                                        None if scores is None else list(scores), card_open=True)
                if bv["ok"]:
                    e["ref"], e["machine"] = ref, mach
                else:
                    e["pack_why"] = bv["reason"]
    finally:
        if prev is None:
            os.environ.pop("GUJI_WORKSPACE", None)
    return out


def close_basis_checker(ws, data, text_id: str, chapter: str, store, *, wsid: str | None = None, events: list[dict] | None = None,
                        bt_root: str | Path | None = None):
    """返回 ``has_basis(item)->bool``（带 ``.cat(item)`` 说明没依据的类别、``.why`` 关卡原因）；读不到库（重试一次后）返回 None，调用方据此不关任何卡。

    「有没有依据」有两套口径，别混：放行依据（ai_hold／basis_class，AI 字能不能落进书文）与关卡依据（本函数，开着的卡能不能因「新单没列」自动关）；
    后者只认库里够格的裁定事件。对账（sync_workspace）也走它：``wsid``／``events``／``bt_root`` 给了就用现成的（事件要含本册开卡的全部 u），不再查库。"""
    items = [r for r in store.items.values() if r.get("state") == "open"]
    withu = [r for r in items if r.get("u") is not None]
    ok: set = set()
    why: dict = {}
    by_u_all: dict = {}
    stopped_all: set = set()
    unanswered: set = set()                        # 开卡后还没有人裁／读者票的「请选定」卡
    batch_ok: dict = {}                            # 用户点名同意关的那一批：卡 id → 裁定事件
    if withu:
        last = None
        for _try in range(2):                      # 读失败再试一次才判（网络抖一下不该整册不关）
            try:
                if events is None or not wsid:
                    from .._cv import central_marker
                    from ..datastore.connect import connect
                    wsid = str((central_marker(Path(ws)) or {}).get("ws") or "")
                    if not wsid:
                        from ..datastore.gitmode import ws_id_of      # git 模式书仓没有 .central.json，读 workspace.yaml 的 id
                        try:
                            wsid = ws_id_of(ws)
                        except (OSError, ValueError, KeyError):
                            wsid = ""
                    if not wsid:
                        raise OSError("没有中心库工作区标记")
                    events = load_events(connect(), wsid, sorted({int(r["u"]) for r in withu}))
                aliases = alias_map_for(data)
                text_chars = _text_chars(text_id, chapter) if bt_root is None else _text_chars(text_id, chapter, bt_root)
                try:
                    from ..charnorm import load_norm_strict
                    norm = load_norm_strict(data, chapter)
                except Exception:  # noqa: BLE001
                    norm = None
                stopped = _stopped_ids(wsid, chapter, withu)
                if stopped is None:
                    raise OSError("停落名单／现字冻结读不出")
                stopped_all = set(stopped)
                is_owner = owner_pred()          # 登记名单读不到会抛：按「读不到裁定」处理，本次一律不关
                from ..account_registry import batch_holds
                held = batch_holds("human_batch_hold", wsid)      # 账校准登记表读不出抛错，同样本次不关
                evs_checked = _pack_backed(events, wsid, chapter, text_chars, wsdir=ws)
                ok, why = basis_ok_ids(withu, evs_checked, chapter, aliases, text_chars=text_chars, norm=norm, stopped=stopped, is_owner=is_owner, held_batches=frozenset(held))
                by_u_all = {}
                for e in evs_checked:
                    by_u_all.setdefault(int(e["u"]), []).append(e)
                from .pending_items import items_path
                hists = read_histories(items_path(data, text_id, chapter))
                for r in withu:                      # 「请选定」卡：点名关（收单、落票、pending resolve）也只认开卡后的人裁／读者票
                    h = hists.get(r["id"]) or [r]
                    if r["id"] not in ok or (r.get("doc") or {}).get("recheck") or not asks_user(r, h):
                        continue
                    mine = [e for e in by_u_all.get(int(r["u"]), ()) if key_is_cell(e.get("key"), chapter, r["cell"], aliases)]
                    if not ask_answers(mine, open_run_start(h) or r.get("at") or ""):
                        ok = ok - {r["id"]}
                        unanswered.add(r["id"])
                batch_ok = batch_close_ids(withu, events, chapter, aliases, hists, batch_close_rows(wsid), only=batch_close_only(wsid), text_chars=text_chars, stopped=stopped, held_batches=frozenset(held))
                for i, e in batch_ok.items():        # 用户点名同意关的那一批（账校准登记表机制 batch_close_ok），逐格核过才进
                    ok = ok | {i}
                    unanswered.discard(i)
                    why[i] = f"用户点名同意关这一批（{e.get('batch')}）"
                last = None
                break
            except Exception as e:  # noqa: BLE001
                last = e
        if last is not None:
            print(f"⚠ 关卡前核依据：读不到裁定（{type(last).__name__}: {str(last)[:80]}），本次不关任何「新单没列」的卡", file=sys.stderr)
            _unreadable_metric(text_id, chapter, 1, f"{type(last).__name__}: {str(last)[:80]}")
            return None

    _unreadable_metric(text_id, chapter, 0, "")
    human_ids = {r["id"] for r in withu if any(
        e.get("lv") in ("human", "reader") and key_is_cell(e.get("key"), chapter, r["cell"], aliases)
        for e in by_u_all.get(int(r["u"]), ()))}

    gone_ids: set = set()
    into_ids: set = set()
    gone_note = ""
    gs = _gone_u_sets(text_id, chapter, data)
    if gs is None:
        gone_note = "书文或账读不到，格已删判不了"
    else:
        t_us, l_us, g_us, into_us = gs
        # 只对账里标 gone（真删）、书文也没有、账现行也没有的关；并入别号（into）的旧 u 不关，卡跟到目标 u（GM3 12-28）
        gone_ids = {r["id"] for r in withu if int(r["u"]) in g_us and int(r["u"]) not in t_us and int(r["u"]) not in l_us}
        into_ids = {r["id"] for r in withu if int(r["u"]) in into_us}
    gone_ids -= stopped_all                                           # 停落／冻结命中的不因格已删而关
    for i in gone_ids - human_ids - ok:
        why[i] = "格已删"                                           # 书文无此 u、账里也已退役，没人裁：卡没有格可落字，关并写明

    def has_basis(r):
        return r.get("id") in ok or (r.get("id") in gone_ids and r.get("id") not in human_ids)
    has_basis.human = lambda r: r.get("id") in human_ids          # 格上有人裁／读者票（任何形状）
    has_basis.gone = lambda r: r.get("id") in gone_ids
    has_basis.gone_note = gone_note
    has_basis.batch_event = lambda r: batch_ok.get(r.get("id"))     # 点名批例外命中的裁定事件；没命中 None

    def cat(r):
        if r.get("u") is None:
            return "没u"
        if r.get("id") in unanswered:
            return "请选定卡·开卡后没有人裁"
        if r.get("id") in into_ids:
            return "并入别号（into）·卡跟到目标 u，不关"
        if r.get("id") in gone_ids:
            return "格已删·有人裁（单列，不关）"                    # 没人裁的格已删已经关了，走不到这里
        pw = next((e["pack_why"] for e in by_u_all.get(int(r["u"]), ()) if e.get("pack_why")
                   and key_is_cell(e.get("key"), chapter, r["cell"], aliases)), None)
        if pw:
            return f"整理本／机器首选同字：现行包核不过（{pw}）"
        return "其他"                                              # AI 只看图的事件 load_events 已滤掉，看不出，混在这里
    has_basis.cat = cat
    has_basis.why = why
    return has_basis
