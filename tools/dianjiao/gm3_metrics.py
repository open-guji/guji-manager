"""GM3 每日只读指标：放行质量五个比值（数据驱动报告 12-22 第四、五节）→ guji-scada 的 TVQ 行（jsonl）。

只读、不连库：输入全是本机文件（事件行用 DecisionsClient.rows_page 串行拉到本机，见 --help 末尾的做法；不得用 LIKE 扫 extra/batch、不逐格查）。
输出一行一指标：{"ts","tag","value","n","window","unit","quality","src","detail"}，tag 五段式 BOOK.<ws>.ALL.<STATION>.<SIGNAL>，
STATION：GM3A 放行质量、GM3L 落地、GM3W 撤回、GM3C 配置、BENCH 基准。n<20 时 quality=UNCERTAIN（与 scada 小样本保护同口径）。

指标（阈值见报告 4.3，WARN／BLOCK 由 scada 判，不在这里写死）：
- RELEASE_OUT_OF_CAND_RATE：AI 放行字不在（本格候选∪机器首选∪整理本）的格 ÷ 带候选信息的 AI 放行格（行里没 cand/machine/ref 的不计，数进 detail.no_ctx）
- CARVE_PAIR_HIT_RATE：放行字与（候选/机器首选/整理本里另一字）互为刻形字对的格 ÷ 同分母
- AI_CONSUMED_NULL：level=ai、kind=confirm 且 consumed 为空、入库超过 1 小时的行数
- LAND_GAP_RATE：真漏（放行早于该册上次按包落字、book-text 现字≠放行字、无更高优先级裁定覆盖）÷ 放行格；晚于上次落字的是「待落」，另报 LAND_PENDING_COUNT／LAND_PENDING_STALE（超 3 天）；暂缓批改报 *_HELD（需 --landed 或 --ai-gap）
- WITHDRAW_RATE：撤回档案里的行 ÷（现存放行行＋撤回档案行），按批；需 --void-archive
- BENCH.<族>_AGE_D：门禁结果年龄（scada gates.json），族＝READ（3a）／DEC／CUT，按书给最新一次年龄；陈旧规则归 CV0（接入契约 §4），这里只出数
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

MIN_N = 20
SRC = "gm3_metrics@v1"


def _row(ts: str, tag: str, value, n: int, window: str, unit: str, detail: dict | None = None, src: str = SRC) -> dict:
    return {"ts": ts, "tag": tag, "value": value, "n": n, "window": window, "unit": unit,
            "quality": "GOOD" if n >= MIN_N else "UNCERTAIN", "src": src, "detail": detail or {}}


NEW_RELEASE_SINCE = "2026-12-28T00:00:00Z"
_REGISTERED_BASIS = frozenset(("文意", "全书固定写法", "整理本同字", "机器首选同字", "机器测量", "用户定口径"))      # 缺记录率只对这之后的新放行报警；之前的存量单列（NCR-7F9995，GM3 12-28）


def _extra(r: dict) -> dict:
    ex = r.get("extra")
    return ex if isinstance(ex, dict) else {}


def _ctx_chars(r: dict) -> set[str]:
    """放行行自带的本格对照字（多数票事件 12-22 起带 cand／machine／ref）。"""
    ex = _extra(r)
    out: set[str] = set()
    for k in ("cand", "cands", "machine", "ref"):
        v = ex.get(k, r.get(k))
        if isinstance(v, str):
            out |= set(v)  # cand 事件里是「干千于平手」这种串，一字一候选（12-27 前整串当一个候选，误报候选外）
        elif isinstance(v, (list, tuple)):
            out |= {x for x in v if isinstance(x, str) and x}
    return out


def _fold(c: str) -> str:
    """繁→简折叠：与写入一致闸共用 ``guji_manager.charnorm.fold_trad_simp``；脚本单独拷出去用时退回本地 opencc。"""
    try:
        from guji_manager.charnorm import fold_trad_simp
        return fold_trad_simp(c)
    except Exception:  # noqa: BLE001
        try:
            from opencc import OpenCC
            return OpenCC("t2s").convert(c)
        except Exception:  # noqa: BLE001
            return c


def _in_ctx(v: str, ctx: set[str], norm=None) -> bool:
    """放行字是否在本格对照字里。先按本书码位表归一两边（norm＝CharNorm.canon；书级码位归一不算候选外，如三国志 别→別），再折繁简。"""
    if v in ctx or _fold(v) in {_fold(c) for c in ctx}:   # 先不归一比一次：码位表可把 戶→戸，而 户（丶头）与 戶 本是繁简（全唐文户戸刻形，12-27 误报 23 格）
        return True
    if norm is not None:
        v, ctx = norm(v) or v, {norm(c) or c for c in ctx}
        return v in ctx or _fold(v) in {_fold(c) for c in ctx}
    return False


def ai_confirms(rows: list[dict]) -> list[dict]:
    """每格（册+u 为主、否则 cell_key）取最新一条 AI 级 confirm；有人裁 confirm 的格剔出（人裁高于 AI）。"""
    key = lambda r: (r.get("u") if r.get("u") not in (None, "") else r.get("cell_key"))
    human = {key(r) for r in rows if r.get("kind") == "confirm" and r.get("level") == "human"}
    latest: dict = {}
    for r in rows:
        if r.get("kind") != "confirm" or r.get("level") != "ai":
            continue
        k = key(r)
        if k in human:
            continue
        if k not in latest or str(r.get("ts", "")) > str(latest[k].get("ts", "")):
            latest[k] = r
    return list(latest.values())


def carve_from_config(ws: str, data_dir: str):
    """和放行闸同一个函数（collect.carve_pairs_env）：书层 ref_carved_pairs ∪ 书名 TSV。返回字对集合；读不到书层配置又没有书名 TSV → None（无表，不能写 0）。"""
    import os
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from guji_manager import book_pairs as BP, collect as CO
    old = os.environ.get("GUJI_BOOK_CONFIG_DIR")
    os.environ["GUJI_BOOK_CONFIG_DIR"] = str(data_dir)
    try:
        found = BP.load(data_dir).found
        m = CO.carve_pairs_env(book=ws)
    finally:
        if old is None:
            os.environ.pop("GUJI_BOOK_CONFIG_DIR", None)
        else:
            os.environ["GUJI_BOOK_CONFIG_DIR"] = old
    if not found and not m:
        return None
    return {frozenset((a, b)) for a, bs in m.items() for b in bs}


def _has_model(e: dict) -> bool:
    ms = [e.get("model"), e.get("models"), e.get("llm")] + [x.get("model") for x in (e.get("routes") or []) if isinstance(x, dict)]
    return any(ms)


def wenyi_evidence(ws: str, rows: list[dict], ts: str) -> list[dict]:
    """文意放行（basis 以 wenyi 开头）证据字段三项，按格取最新 AI confirm；只减不增为合格（写入守卫 12-27 起核证据）：
    WENYI_EVIDENCE_MISSING_N＝载荷里没有 routes／votes（缺字段无法核；wenyi_mixed 单路文意不算）；
    WENYI_COUNTER_N＝票里有少数票或某路把握不是 high（有反证）；
    WENYI_VOTES_NO_MODEL_N＝票全同但没记模型（票数可核、独立性不可核）。来源：另一线 12-27 回放（GM3 近形文意批字对表-1227）。"""
    miss = counter = nomodel = tot = 0
    for r in ai_confirms(rows):
        e = _extra(r)
        b = str(e.get("basis") or "")
        if not b.startswith("wenyi") or b == "wenyi_mixed":
            continue
        tot += 1
        votes, routes = e.get("votes"), e.get("routes")
        if not votes and not routes:
            miss += 1
            continue
        if (isinstance(votes, dict) and len(votes) > 1) or any(isinstance(x, dict) and (x.get("conf") != "high" or x.get("char") != r.get("value")) for x in routes or []):
            counter += 1
        elif not _has_model(e):
            nomodel += 1
    mk = lambda m, v: _row(ts, f"BOOK.{ws}.ALL.GM3L.{m}", v, max(tot, 1), "all", "count", {"wenyi_cells": tot})
    return [mk("WENYI_EVIDENCE_MISSING_N", miss), mk("WENYI_COUNTER_N", counter), mk("WENYI_VOTES_NO_MODEL_N", nomodel)]


def release_quality(ws: str, rows: list[dict], carve: set[frozenset] | None, ts: str, norm=None) -> list[dict]:
    """放行字不在候选率、刻形字对命中率（按批 + 全书）。carve=None 表示刻形表读不到：不出刻形行，改出 CARVE_TABLE 状态行。"""
    by_batch: dict[str, list[dict]] = collections.defaultdict(list)
    for r in ai_confirms(rows):
        by_batch[str(_extra(r).get("batch") or r.get("batch") or "")].append(r)
    out: list[dict] = []
    tot = collections.Counter()
    tot_cls = collections.Counter()
    tot_unreg = collections.Counter()
    for batch, rs in sorted(by_batch.items()):
        known = oc = ch = 0
        oc_cells, ch_cells = [], []
        for r in rs:
            ctx = _ctx_chars(r)
            if not ctx:
                continue
            known += 1
            v = r.get("value")
            if not _in_ctx(v, ctx, norm):
                oc += 1
                oc_cells.append([r.get("cell_key"), r.get("u"), v])
            if carve and any(frozenset((v, c)) in carve for c in ctx if c != v and (norm is None or (norm(c) or c) != (norm(v) or v))):
                ch += 1
                ch_cells.append([r.get("cell_key"), r.get("u"), v])
        tot.update(known=known, oc=oc, ch=ch, rows=len(rs))
        for r in rs:        # 12-28 GM3：缺记录率「全书」窗口只算 NEW_RELEASE_SINCE 起的新放行；之前的存量单列出数（RELEASE_CAND_MISSING_STOCK，INFO_ONLY，不报警）
            if _extra(r).get("supplement_of"):     # 补依据／补记事件是给老放行再记一条，不是新放行；老事件已按自己的时间算，不重复计（12-28 殿本 91 条「缺候选」全是这类）
                tot["supplement_skipped"] += 1
                continue
            fresh = str(r.get("ts") or "") >= NEW_RELEASE_SINCE
            tot["new_rows" if fresh else "stock_rows"] += 1
            if fresh:     # 12-28：写入闸警告档只往 stderr 打前 20 条、没人看；新放行里依据类别不在登记表的数在这里出数（AI_BASIS_UNREGISTERED）
                _bc = str(_extra(r).get("basis_class") or "无依据类")
                if _bc not in _REGISTERED_BASIS:
                    tot["basis_unreg"] += 1
                    tot_unreg[_bc] += 1
            if not _ctx_chars(r):
                tot["new_miss" if fresh else "stock_miss"] += 1
        for r in rs:    # 没带候选的格按依据类分：整理本同字／机器测量等本来不靠上下文；基于文意却没存 ctx 的才是记录缺口（12-27 全唐文 1.0 的真相）
            if not _ctx_chars(r):
                ex = _extra(r)
                tot_cls[str(ex.get("basis_class") or "无依据类")] += 1
                if (ex.get("ctx") or {}).get("L") or (ex.get("ctx") or {}).get("R"):
                    tot["ctx_present"] += 1
        w = f"batch:{batch}"
        # 数据覆盖：事件没带候选（cand／machine／ref）的比例。写入器不带候选，候选外与刻形比值就算不出，写入前一致闸也空转（12-22 CV4 审出）
        out.append(_row(ts, f"BOOK.{ws}.ALL.GM3A.RELEASE_CAND_MISSING_RATE", round((len(rs) - known) / len(rs), 4), len(rs), w, "ratio",
                        {"batch": batch, "missing": len(rs) - known}))
        if known:
            out.append(_row(ts, f"BOOK.{ws}.ALL.GM3A.RELEASE_OUT_OF_CAND_RATE", round(oc / known, 4), known, w, "ratio",
                            {"batch": batch, "out_cells": oc_cells[:50], "no_ctx": len(rs) - known}))
            if carve is not None:
                out.append(_row(ts, f"BOOK.{ws}.ALL.GM3A.CARVE_PAIR_HIT_RATE", round(ch / known, 4), known, w, "ratio",
                                {"batch": batch, "hit_cells": ch_cells[:50]}))
    if tot["rows"]:
        if tot["new_rows"]:
            out.append(_row(ts, f"BOOK.{ws}.ALL.GM3A.RELEASE_CAND_MISSING_RATE", round(tot["new_miss"] / tot["new_rows"], 4), tot["new_rows"], "all", "ratio",
                            {"since": NEW_RELEASE_SINCE, "missing": tot["new_miss"]}))
        out.append(_row(ts, f"BOOK.{ws}.ALL.GM3A.AI_BASIS_UNREGISTERED", tot["basis_unreg"], tot["new_rows"], "all", "count",
                        {"since": NEW_RELEASE_SINCE, "by_class": dict(tot_unreg.most_common(12)), "note": "新放行里依据类别不在登记表（文意／全书固定写法／整理本同字／机器首选同字／机器测量／用户定口径）的条数；写入闸 2027-01-11 前只告警"}))
        out.append(_row(ts, f"BOOK.{ws}.ALL.GM3A.RELEASE_CAND_MISSING_STOCK", tot["stock_miss"], tot["stock_rows"], "all", "count",
                        {"before": NEW_RELEASE_SINCE, "stock_rows": tot["stock_rows"], "missing": tot["stock_miss"], "missing_by_basis_class": dict(tot_cls.most_common(8)),
                         "missing_but_ctx_present": tot["ctx_present"], "note": "存量单列，不报警；新放行缺失率见 RELEASE_CAND_MISSING_RATE（窗口 all，只算 since 之后）"}))
    # 文意类放行里既没存上下文（extra.ctx.L/R）、依据文字里也没引文（【字】或「…」）的比例：这才是「文意放行没留上下文证据」（旧名 EVENT_CTX_MISSING_RATE 量的是候选字缺失，名字误导，12-27 改名）
    wy = [r for r in ai_confirms(rows) if str(_extra(r).get("basis_class") or "") == "文意" or (_extra(r).get("wenyi") or {}).get("char")]
    if wy:
        import re as _re
        def _has(r):
            ex = _extra(r)
            c = ex.get("ctx") or {}
            t = " ".join(str(x) for x in (ex.get("basis"), r.get("note")) if x)
            return bool(c.get("L") or c.get("R") or _re.search(r"【.】|「[^」]{4,}」", t))
        miss = [r for r in wy if not _has(r)]
        out.append(_row(ts, f"BOOK.{ws}.ALL.GM3A.WENYI_CTX_MISSING_RATE", round(len(miss) / len(wy), 4), len(wy), "all", "ratio",
                        {"missing": len(miss), "sample": [[r.get("cell_key"), r.get("u")] for r in miss[:20]]}))
    if tot["known"]:
        out.append(_row(ts, f"BOOK.{ws}.ALL.GM3A.RELEASE_OUT_OF_CAND_RATE", round(tot["oc"] / tot["known"], 4), tot["known"], "all", "ratio",
                        {"no_ctx": tot["rows"] - tot["known"]}))
    cr = _row(ts, f"BOOK.{ws}.ALL.GM3C.CARVE_TABLE_ROWS", len(carve) if carve is not None else None, 1, "all", "count",
              {"source": "loaded" if carve is not None else "none"} if carve is not None else {"source": "none", "nodata": True})
    cr["quality"] = "GOOD" if carve is not None else "UNCERTAIN"  # 配置类状态值，不是比值，n=1 不套小样本保护；读不到表＝null（接入契约 §2），不写 −1／0
    out.append(cr)
    return out


def consumed_null(ws: str, rows: list[dict], now: datetime, ts: str, grace_h: float = 1.0) -> list[dict]:
    n_ai = n_null = 0
    by_batch = collections.Counter()
    for r in ai_confirms(rows):   # 按格取最新一条（12-27 前按行数：全唐文 4081 行 vs 2683 格，同格被覆盖的旧行也算，口径虚高）
        n_ai += 1
        if r.get("consumed") is None:
            try:
                age = (now - datetime.fromisoformat(str(r["ts"]).replace("Z", "+00:00"))).total_seconds() / 3600
            except (KeyError, ValueError):
                age = grace_h + 1
            if age > grace_h:
                n_null += 1
                by_batch[str(_extra(r).get("batch") or "")] += 1
    return [_row(ts, f"BOOK.{ws}.ALL.GM3L.AI_CONSUMED_NULL", n_null, n_ai, "all", "count", {"top_batches": by_batch.most_common(10)})]


def land_gap(ws: str, rows: list[dict], landed: dict[str, str], ts: str, hold_batches=frozenset()) -> list[dict]:
    """landed：{"<册>|<u>": book-text 现字}。放行行 vol 取 row['vol']（缺则取 cell_key 冒号前）。"""
    per: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    gap_cells: dict[str, list] = collections.defaultdict(list)
    for r in ai_confirms(rows):
        b = str(_extra(r).get("batch") or "")
        if is_held(b, hold_batches):
            continue
        vol = str(r.get("vol") or str(r.get("cell_key", "")).split(":")[0])
        cur = landed.get(f"{vol}|{r.get('u')}")
        if cur is None:                    # 册不在 book-text／u 作废：不算漏落（GM2 口径「无格」）
            continue
        per[b][0] += 1
        if cur != r.get("value"):
            per[b][1] += 1
            gap_cells[b].append([vol, r.get("u"), r.get("value"), cur])
    out = []
    tn = tg = 0
    for b, (n, g) in sorted(per.items()):
        tn += n
        tg += g
        out.append(_row(ts, f"BOOK.{ws}.ALL.GM3L.LAND_GAP_RATE", round(g / n, 4), n, f"batch:{b}", "ratio", {"batch": b, "gap": g, "cells": gap_cells[b][:30]}))
    if tn:
        out.append(_row(ts, f"BOOK.{ws}.ALL.GM3L.LAND_GAP_RATE", round(tg / tn, 4), tn, "all", "ratio", {"gap": tg}))
    return out


def withdraw_rate(ws: str, rows: list[dict], archived: list[dict], ts: str) -> list[dict]:
    """撤回档案（u_void/*.jsonl 或各线存的整行）按批对现存放行行。放行行被硬删又没档案的，这里看不见——所以数偏小。"""
    cur = collections.Counter(str(_extra(r).get("batch") or "") for r in ai_confirms(rows))
    arc = collections.Counter()
    for a in archived:
        b = str(_extra(a).get("batch") or a.get("batch") or "")
        if a.get("level", "ai") == "ai" and a.get("kind", "confirm") == "confirm":
            arc[b] += 1
    out = []
    for b in sorted(set(cur) | set(arc)):
        n = cur[b] + arc[b]
        out.append(_row(ts, f"BOOK.{ws}.ALL.GM3W.WITHDRAW_RATE", round(arc[b] / n, 4) if n else 0.0, n, f"batch:{b}", "ratio", {"batch": b, "withdrawn": arc[b], "kept": cur[b]}))
    return out


def load_hold_file(path: str) -> list[str]:
    """暂缓批名清单：一行一个批名（可带 * 通配）；# 开头是注释。"""
    return [ln.strip() for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.lstrip().startswith("#")]


def is_held(batch: str, patterns) -> bool:
    import fnmatch
    return any(fnmatch.fnmatchcase(batch, p) for p in patterns)


def hold_age(since: str, now: datetime, ts: str, limit_days: float = 7.0) -> list[dict]:
    """暂缓满 limit_days 天仍没恢复就报：HOLD_AGE_DAYS 超限时 detail.overdue=true（豁免不能变永久）。"""
    age = (now - datetime.fromisoformat(since + "T00:00:00+00:00")).total_seconds() / 86400
    return [_row(ts, "FLEET.ALL.ALL.GM3L.HOLD_AGE_DAYS", round(age, 1), 20, "hold", "day", {"since": since, "limit_days": limit_days, "overdue": age > limit_days})]


def ai_gap_adapter(ai_gap: dict, ts: str, now: datetime | None = None, hold_ws: set[str] = frozenset(),
                   hold_batches=frozenset(), pending_days: float = 3.0) -> list[dict]:
    """GM2 ai-gap all.json（按册 gaps 明细）→ 各书、各批落地漏落。

    gap 明细的 late 标记：late=True＝放行事件晚于该册上次按包落字（swap_ts）＝**待落**（正常等待，下次落字会带上），
    late=False＝放行在上次落字之前仍没进 book-text＝**真漏**。
    - LAND_GAP_RATE（告警只看它）＝真漏 ÷（已落＋真漏＋待落）
    - LAND_PENDING_COUNT＝待落格数；LAND_PENDING_STALE＝待落且放行已超过 pending_days 天的格数（等太久，也告警）
    暂缓（hold_ws 整本／hold_batches 批名）的行改写 LAND_GAP_RATE_HELD，不进告警。整本暂缓是临时豁免（三史 12-22，等 WYG 给批名清单）。
    """
    import re
    out = []
    for ws, x in ai_gap.items():
        real, pend, stale = collections.Counter(), collections.Counter(), collections.Counter()
        landed = collections.Counter()
        for y in x["vols"].values():
            for g in y.get("gaps", []):
                b = g.get("batch", "")
                if g.get("late"):
                    pend[b] += 1
                    try:
                        age = ((now or datetime.now(timezone.utc)) - datetime.fromisoformat(str(g["ts"]).replace("Z", "+00:00"))).total_seconds() / 86400
                    except (KeyError, ValueError):
                        age = 0
                    if age > pending_days:
                        stale[b] += 1
                else:
                    real[b] += 1
            for i in y.get("landed_ids", []):
                m = re.match(r"evt_(.+)_\d+(~u)?$", i)
                landed[m.group(1) if m else i] += 1
        src = SRC + "+gm2_ai_gap"

        def sig(b, base):
            return base + "_HELD" if (ws in hold_ws or is_held(b, hold_batches)) else base

        tot = collections.Counter()
        for b in sorted(set(real) | set(pend) | set(landed)):
            n = real[b] + pend[b] + landed[b]
            held = ws in hold_ws or is_held(b, hold_batches)
            if real[b] or pend[b]:
                out.append(_row(ts, f"BOOK.{ws}.ALL.GM3L.{sig(b, 'LAND_GAP_RATE')}", round(real[b] / n, 4), n, f"batch:{b}", "ratio",
                                {"batch": b, "real_gap": real[b], "pending": pend[b], "pending_stale": stale[b], "hold": held}, src=src))
            if not held:
                tot.update(real=real[b], pend=pend[b], stale=stale[b], n=n)
        if tot["n"]:
            out.append(_row(ts, f"BOOK.{ws}.ALL.GM3L.LAND_GAP_RATE", round(tot["real"] / tot["n"], 4), tot["n"], "all", "ratio", {"real_gap": tot["real"], "pending": tot["pend"]}, src=src))
            out.append(_row(ts, f"BOOK.{ws}.ALL.GM3L.LAND_PENDING_COUNT", tot["pend"], tot["n"], "all", "count", {}, src=src))
            out.append(_row(ts, f"BOOK.{ws}.ALL.GM3L.LAND_PENDING_STALE", tot["stale"], tot["n"], "all", "count", {"days": pending_days}, src=src))
    return out


#: scada 门禁类 → 接入契约的 bench 族（CV0 §4：LAY/CUT/READ/DEC）；other 不进（归哪族由 CV0 定）
FAM = {"read3a": "READ", "decide": "DEC", "cut": "CUT"}


def bench_age(gates: dict, now: datetime, ts: str, active: set[str] | None = None) -> list[dict]:
    """scada gates.json → 每书每类最新一次门禁的年龄（天）；ran_at 两种格式（ISO／紧凑 20261128-111115）都认；（12-22 起：BENCH.<族>_AGE_D 由 CV0 一处推，这里只留 3a 放行门禁年龄 GM3A.READ3A_GATE_AGE_D——scada 门禁里 read-3a* 类，口径与 CV0 的「识字族」不同。）"""
    def parse(s: str):
        for f in ("%Y-%m-%dT%H:%M:%SZ", "%Y%m%d-%H%M%S"):
            try:
                return datetime.strptime(s, f).replace(tzinfo=timezone.utc)
            except ValueError:
                pass
        return None

    def cls(b: str) -> str:
        return "read3a" if b.startswith("read-3a") else "decide" if b.startswith("decide") else \
            "cut" if b.startswith("cut") or b in ("layout", "page-type", "page-survey", "seal-box") else "other"

    latest: dict[tuple[str, str], tuple[datetime, str]] = {}
    for r in gates.get("results", []):
        t = parse(str(r.get("ran_at", "")))
        if t is None:
            continue
        k = (r["book_id"], cls(r["bench"]))
        if k not in latest or t > latest[k][0]:
            latest[k] = (t, r.get("cv_version", ""))
    out = [_row(ts, f"BOOK.{b}.ALL.GM3A.READ3A_GATE_AGE_D", round((now - t).total_seconds() / 86400, 1), 20, "latest", "day", {"cv": cv, "gate_class": c}, src=SRC)
           for (b, c), (t, cv) in sorted(latest.items()) if c == "read3a"]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="GM3 每日只读指标 → scada TVQ jsonl（不连库）")
    ap.add_argument("--ws", help="书库名（配 --events）")
    ap.add_argument("--events", help="本机事件行 jsonl（DecisionsClient.rows_page 串行拉到本机后存的行，每行一个 dict）")
    ap.add_argument("--carve-tsv", help="刻形字对表 tsv（列 a、b）；缺省不出刻形行，只出 CARVE_TABLE_ROWS=null")
    ap.add_argument("--carve-from-config", metavar="数据目录",
                    help="刻形字对和放行闸同一来源：该书数据目录（含 config/book_defaults.yaml、books/*.yaml）的书层 ref_carved_pairs ∪ tools 下书名 TSV，"
                         "即调 collect.carve_pairs_env(book=ws)；读不到书层配置且没有书名 TSV 才算「无表」(−1)。优先于 --carve-tsv")
    ap.add_argument("--norm-dir", metavar="数据目录", help="本书码位表（config/codepoints.yaml＋book_defaults.yaml 的 codepoints，charnorm.codepoints_of）：放行字与对照字先按它归一再比")
    ap.add_argument("--landed", help="落地索引 json：{\"<册>|<u>\": 现字}")
    ap.add_argument("--hold-batch", action="append", default=[], help="登记暂缓落册的批名，不算漏落（可多次）")
    ap.add_argument("--hold-file", help="暂缓批名清单（ai-team domain/GM/GM3/metrics/hold-batches.txt；一行一批，可带 *）")
    ap.add_argument("--hold-since", default="2026-12-21", help="暂缓起始日（清单没有恢复日；满 7 天报一次）")
    ap.add_argument("--hold-ws", action="append", default=[], help="整本暂缓落册（临时豁免；批名清单到手后改用 --hold-batch）")
    ap.add_argument("--void-archive", help="撤回档案 jsonl")
    ap.add_argument("--ai-gap", help="GM2 ai-gap all.json（按册漏落明细）")
    ap.add_argument("--gates", help="scada gates.json")
    ap.add_argument("--active", help="活跃书 id，逗号分隔（配 --gates）")
    ap.add_argument("--out", required=True, help="输出 jsonl")
    ap.add_argument("--now", help="覆盖当前时间（ISO，测试用）")
    a = ap.parse_args(argv)
    now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else datetime.now(timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    out: list[dict] = []
    if a.events:
        if not a.ws:
            raise SystemExit("✗ --events 要配 --ws")
        rows = [json.loads(x) for x in Path(a.events).read_text(encoding="utf-8").splitlines() if x.strip()]
        carve = None
        if a.carve_from_config:
            carve = carve_from_config(a.ws, a.carve_from_config)
        elif a.carve_tsv:
            carve = set()
            for ln in Path(a.carve_tsv).read_text(encoding="utf-8").splitlines()[1:]:
                p = ln.split("\t")
                if len(p) >= 2 and p[0] and p[1]:
                    carve.add(frozenset((p[0], p[1])))
        norm = None
        if a.norm_dir:
            from guji_manager.charnorm import CharNorm, codepoints_of
            cn = CharNorm(codepoints_of(a.norm_dir))
            norm = cn.canon if cn else None
        out += release_quality(a.ws, rows, carve, ts, norm)
        out += wenyi_evidence(a.ws, rows, ts)
        out += consumed_null(a.ws, rows, now, ts)
        if a.landed:
            out += land_gap(a.ws, rows, json.loads(Path(a.landed).read_text(encoding="utf-8")), ts, set(a.hold_batch))
        if a.void_archive:
            arc = [json.loads(x) for x in Path(a.void_archive).read_text(encoding="utf-8").splitlines() if x.strip()]
            out += withdraw_rate(a.ws, rows, arc, ts)
    if a.ai_gap:
        out += ai_gap_adapter(json.loads(Path(a.ai_gap).read_text(encoding="utf-8")), ts, now, set(a.hold_ws), list(a.hold_batch) + (load_hold_file(a.hold_file) if a.hold_file else []))
        if a.hold_file or a.hold_batch or a.hold_ws:
            out += hold_age(a.hold_since, now, ts)
    if a.gates:
        act = {x for x in (a.active or "").split(",") if x}
        out += bench_age(json.loads(Path(a.gates).read_text(encoding="utf-8")), now, ts, act or None)
    Path(a.out).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    print(f"✓ 写 {len(out)} 行 → {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
