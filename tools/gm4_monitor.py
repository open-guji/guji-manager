#!/usr/bin/env python3
"""GM4 数据驱动监控（只读）。每趟输出若干行 TVQ jsonl（ts,tag,value,n,window,unit,quality,src,detail；格式见报告第五节，n<20→UNCERTAIN），阈值另放 --thresholds 文件。
用法：GUJI_DATA_TOKEN_READ=… python3 gm4_monitor.py [--book-text /path/to/book-text] [--since 2026-12-08]
规则：一次一个查询、间隔 0.6s；按 ws 分段；不 LIKE 扫、不按 cell_key 逐格。只读，不写任何库。"""
import urllib.error, argparse, ast, collections, re, datetime as dt, glob, json, os, sys, time, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from guji_manager.human_follow import rehung_ok  # 与 ops/void_retire 共用
from guji_manager.review.cands_human import book_spellings
from guji_manager.ops.ruling_unlanded import deferred_of
from guji_manager.decisions_client import human_origin_problem

URL = "https://data.open-guji.com/v1/sql"
WS_ALL = ["995ejelvk0", "96mid1ogzk", "988g3f0wsu", "988g89tszv", "988g25ri0x", "99k3i35yww",
          "98y6h42f41", "988mhdsvsz", "988g44mdch", "98y4ks162q"]
NOW = dt.datetime.now(dt.timezone.utc)


class MonitorDeadline(Exception):
    pass


T0 = time.time()
DEADLINE_S = float(os.environ.get("GM4_MONITOR_DEADLINE_S", "2700"))     # 整轮总时限（缺省 45 分钟）；超了后面的读库一律抛 MonitorDeadline，由 _step 记成该项失败
Q_TIMEOUT_S = float(os.environ.get("GM4_MONITOR_Q_TIMEOUT_S", "60"))      # 单次读库超时
Q_TRIES = 3


def q(sql):
    """读中心库：单次 60 秒超时，最多 3 次、间隔 3／6 秒（只对 5xx、连接重置、超时重试，不并发）；整轮有总时限。"""
    if time.time() - T0 > DEADLINE_S:
        raise MonitorDeadline(f"整轮已超 {int(DEADLINE_S)} 秒总时限，不再读库")
    req = urllib.request.Request(URL, data=json.dumps({"query": {"sql": sql, "params": []}}).encode(),
                                 headers={"Authorization": "Bearer " + os.environ["GUJI_DATA_TOKEN_READ"],
                                          "User-Agent": "gm4-monitor", "x-guji-src": "gm4/gm4_monitor", "content-type": "application/json"})
    d = None
    for k in range(Q_TRIES):
        try:
            d = json.load(urllib.request.urlopen(req, timeout=Q_TIMEOUT_S))
            break
        except urllib.error.HTTPError as e:
            if e.code < 500 or k == Q_TRIES - 1:
                raise
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:      # 连接被重置／超时（12-28 11:57Z ghost_reopen_cards）
            if k == Q_TRIES - 1:
                raise
        time.sleep(3 * (k + 1))
    time.sleep(0.6)
    return [dict(zip(d["columns"], r)) for r in d["rows"]]


# 标签字典：name → (STATION, SIGNAL)。TVQ 五段式 SCOPE.BOOK_ID.VOL.STATION.SIGNAL（GM3 报告 5.2）。
TAGS = {
    "board_vs_live_pending_rel_diff": ("GM4B", "BOARD_VS_LIVE_REL_DIFF"),
    "board_pending_stale_vols": ("GM4B", "BOARD_STALE_VOLS"),
    "pending_open_without_u": ("GM4B", "OPEN_WITHOUT_U"),
    "reopen_on_human_cells": ("GM4B", "REOPEN_ON_HUMAN_CELLS"),
    "reopen_on_human_cells_with_reason": ("GM4B", "REOPEN_ON_HUMAN_CELLS_WITH_REASON"),
    "reopen_blocked": ("GM4B", "REOPEN_BLOCKED"),
    "changes_ws_null": ("GM2W", "CHANGES_WS_NULL"),
    "books_unregistered": ("GM2W", "BOOKS_UNREGISTERED"),
    "consumed_but_differs": ("GM4L", "CONSUMED_BUT_DIFFERS_CELLS"),
    "blank_held": ("GM4L", "BLANK_HELD_NO_CARD"),
    "blank_ghost": ("GM4L", "BLANK_GHOST_NO_CARD"),
    "text_vs_latest_human": ("GM4L", "TEXT_VS_LATEST_HUMAN_CELLS"),
    "anon_human_unlanded": ("GM4L", "ANON_HUMAN_UNLANDED"),
    "superseded_orphan": ("GM4L", "SUPERSEDED_ORPHAN"),
    "ballot_landed_no_event": ("GM4L", "BALLOT_LANDED_NO_EVENT"),
    "blank_no_card": ("GM4L", "BLANK_NO_CARD"),
    "ghost_reopen_cards": ("GM4B", "GHOST_REOPEN"),
    "closed_without_decision": ("GM4B", "CLOSED_WITHOUT_DECISION"),
    "closed_by_user_batch_consent": ("GM4B", "CLOSED_BY_USER_BATCH_CONSENT"),
    "closed_two_unrec": ("GM4B", "CLOSED_TWO_UNREC"),
    "ref_guard_refusals": ("GM4W", "REF_GUARD_REFUSALS_24H"),
    "recompute_success_rate": ("GM4R", "SUCCESS_RATE"),
    "recompute_single_gate_share": ("GM4R", "SINGLE_GATE_SHARE"),
    "recompute_repeat_stop": ("GM4R", "REPEAT_STOP"),
    "bench_types_stale_14d": ("GM4N", "BENCH_STALE_14D"),
    "human_decision_unconsumed": ("GM4L", "HUMAN_UNCONSUMED"),
    "human_decision_true_leak_candidates": ("GM4L", "TRUE_LEAK_CAND"),
    "human_decision_strong_simplified": ("GM4L", "STRONG_SIMPLIFIED"),
    "human_decision_unconsumed_by_reason": ("GM4L", "UNCONSUMED"),          # 实际 SIGNAL＝UNCONSUMED_<原因码>，见 REASON_CODE
    "human_decision_unconsumed_oldest_age": ("GM4L", "UNCONSUMED"),         # 实际 SIGNAL＝UNCONSUMED_<原因码>_AGE_D
    "ai_basis_unregistered": ("GM4W", "AI_BASIS_UNREGISTERED"),
    "ai_basis_days_to_enforce": ("GM4W", "AI_BASIS_DAYS_TO_ENFORCE"),
    "ai_basis_missing_cand_scores": ("GM4W", "AI_BASIS_MISSING_CAND_SCORES"),
    "void_human_exemplars": ("GM2V", "VOID_HUMAN_EXEMPLARS"),
    "vol_not_in_book_text": ("GM4P", "VOL_NOT_IN_BOOKTEXT"),
    "vol_unregistered_pages_without_cells": ("GM4P", "UNREG_PAGES_NO_CELLS"),
    "held_human_diff": ("GM4L", "HELD_HUMAN_DIFF_N"),
    "human_origin_days_to_enforce": ("GM4W", "HUMAN_ORIGIN_DAYS_TO_ENFORCE"),
    "human_origin_missing_ref": ("GM4W", "HUMAN_ORIGIN_MISSING_REF"),
    "monitor_step_failed": ("GM4W", "MONITOR_STEP_FAILED"),
}
#: 未落人裁的原因码。原因必须进 SIGNAL：tag 相同的行在 scada（line,tag,ts,window）主键上会互相覆盖，
#: 12-27 首跑 80 行只收进 75 行，殿本「书文已等于裁定 369」被「真漏候选 12」盖掉（GM4 自查）。
REASON_CODE = {"册不在book-text": "VOL_NOT_IN_BT", "u不在书文(已并入/重编)": "U_NOT_IN_TEXT",
               "书文已等于裁定(只是未标消费)": "TEXT_EQUALS", "书文≠裁定(真漏候选)": "TEXT_DIFFERS",
               "非confirm或无u": "NON_CONFIRM", "暂缓名单(有意不落)": "DEFERRED", "缺凭据的人级行": "NO_CREDENTIAL"}
THR = {}  # tag → {warn, alarm, dir}；阈值不随行上报，--thresholds 单独输出阈值表


OUT = []   # --out 指定时，同时把每行追加到该文件（接入契约要求落 domain/GM/GM4/metrics/YYYY-MM-DD.jsonl）


def emit(name, value, unit="", dim=None, n=None, total=None, warn=None, alarm=None, direction="gt", query=""):
    """接入契约 v0.2：读不到＝value:null＋MISSING（不用 0 冒充）；全厂类用 FLEET.ALL；n<20 或无分母＝UNCERTAIN。"""
    dim = dict(dim or {})
    st, sig = TAGS[name]
    ws = dim.pop("ws", None) or dim.pop("book_id", None) or "ALL"
    vol = str(dim.pop("vol", "ALL"))
    if name == "void_human_exemplars" and dim.get("cause"):
        sig = f"{sig}_{str(dim['cause']).upper()}"     # real／stale 是两个指标，不能同一个 tag 写两行
    if name == "recompute_repeat_stop" and dim.get("gate"):
        sig = f"{sig}_{str(dim['gate']).upper()}"     # 同册不同闸是两个指标，同 tag 会被覆盖（12-27 10:15Z 查出）
    if name in ("human_decision_unconsumed_by_reason", "human_decision_unconsumed_oldest_age"):
        sig = f"{sig}_{REASON_CODE.get(dim.get('reason'), 'OTHER')}" + ("_AGE_D" if name.endswith("age") else "")
    scope, obj = ("FLEET", "ALL") if ws == "ALL" else ("BOOK", ws)
    tag = f"{scope}.{obj}.{vol}.{st}.{sig}"
    THR[f"{scope}.*.*.{st}.{sig}"] = {"warn": warn, "alarm": alarm, "dir": direction}
    cnt = n if n is not None else total
    if value is None:
        q_ = "MISSING"
    else:
        q_ = "UNCERTAIN" if (cnt is None or cnt < 20) else "GOOD"
    det = dim
    if total is not None:
        det["total"] = total
    if query:
        det["query"] = query
    line = json.dumps({"ts": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"), "tag": tag, "value": value, "n": cnt,
                       "window": "snapshot", "unit": unit, "quality": q_, "src": "gm4_monitor@v1", "detail": det},
                      ensure_ascii=False)
    print(line)
    for f in OUT:
        f.write(line + "\n")


#: 被别的书借库的来源书（借库方案 B，GM2 12-23）：来源事件已撤（u_void 的 events 行／pin_state removed）、库里却仍记 human 的刻例，
#: 借出去就还是人裁。应为 0；不为 0 = 撤裁定后没跑 `ops.void_retire`（改挂或退样本）。
BORROW_SOURCE_WS = ["995ejelvk0", "988mhdsvsz", "96mid1ogzk"]      # 殿本也报：撤因分「真撤」「换切分/页表」两类，只有真撤告警


_STALE_RE = re.compile(r"页表\s*rev|格号不在现行账|没字可比|重切|抄件|窗口对不上|u\s*迁移|换图源")


def _human_admissions(ws):
    """该册 provenance=human（或来路改正过、evidence 带 prov_fix）且没标 stale 的刻例：[{ev, rb}]。按主键（ws, instance_id）翻页读一遍，每页 5000 行。"""
    out, last = [], ""
    while True:
        rows = q(f"SELECT instance_id, provenance, json_extract(evidence,'$.event') ev, json_extract(evidence,'$.rebind_from') rb, "
                 f"json_extract(evidence,'$.stale') st, json_extract(evidence,'$.prov_fix') pf FROM glyph_admissions WHERE ws='{ws}' AND instance_id>'{last.replace(chr(39), chr(39)*2)}' "
                 f"ORDER BY instance_id LIMIT 5000")
        out += [{"ev": r["ev"], "rb": r["rb"]} for r in rows if (r["provenance"] == "human" or r.get("pf")) and r["st"] is None and r["ev"]]   # 来路改正（provenance→auto、带 prov_fix）的也算：它们本来是人裁来路
        if len(rows) < 5000:
            return out
        last = rows[-1]["instance_id"]


def void_human_exemplars():
    for ws in BORROW_SOURCE_WS:
        ids = {"real": set(), "stale": set()}
        unv = set()
        for r in q(f"SELECT raw FROM list_rows WHERE ws='{ws}' AND dataset='u_void' AND raw LIKE '%\"stream\": \"events\"%'"):
            d = json.loads(r["raw"])
            i = d.get("id")
            if not i:
                continue
            if d.get("kind") == "u_unvoid":
                unv.add(i); unv.add(i.split("~")[0])
            elif d.get("kind") == "u_void":
                k = "stale" if (d.get("by") == "u-migrate" or _STALE_RE.search(d.get("reason") or "")) else "real"
                ids[k].add(i); ids[k].add(i.split("~")[0])
        for r in q(f"SELECT raw FROM events WHERE ws='{ws}' AND stream='pin_state'"):
            p = json.loads(r["raw"]).get("payload", {})
            if p.get("v") == "removed":
                ids["real"].update(p.get("events", []))
        # 读量（用户 12-23 在意）：旧写法对每 40 个事件号各发一条 glyph_admissions 的 json_extract IN 查询，每条都扫该册全部刻例行
        # （殿本一趟 447 条、约 5 万行一条）。改成每册只按主键翻页读一遍 human 刻例（带 ws、按 instance_id 翻页），本地对事件号。
        adm = _human_admissions(ws)
        for k in ("real", "stale"):
            lst = sorted(ids[k] - unv)
            want = set(lst)
            rows = [r for r in adm if r["ev"] in want]
            n = 0
            if k == "stale" and rows:
                # 已改挂到迁移副本、且副本在决定表现行有效的，不算异常（与 void_retire 同一判断 human_follow.rehung_ok）
                evs = sorted({r["ev"] for r in rows if r["rb"]})
                ok_ev = set()
                for j in range(0, len(evs), 40):
                    pp = ",".join("'" + x.replace("'", "''") + "'" for x in evs[j:j + 40])
                    ok_ev |= {r["id"] for r in q(f"SELECT id FROM text_decision WHERE ws='{ws}' AND level='human' AND id IN ({pp})")}
                n += sum(1 for r in rows if not rehung_ok({"rebind_from": r["rb"]}, r["ev"] in ok_ev, k))
            else:
                n += len(rows)
            # 真撤：应为 0，不为 0 告警；换切分/页表（stale）：只报数不告警（要换挂新格号，不退样本）
            emit("void_human_exemplars", n, "刻例", dim={"ws": ws, "cause": k}, n=len(lst),
                 warn=1 if k == "real" else None, alarm=1 if k == "real" else None,
                 query="来源事件已撤仍记 human 的刻例数；cause=real 应为 0（跑 ops.void_retire）；cause=stale 是页表rev/换切分，换挂不退")


def pdt(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def board_vs_live():
    live = {r["ws"]: r["n"] for r in q("select ws, count(*) n from pending_live where state='open' group by ws")}
    board = q("select book_id, sum(pending_review) pend, sum(pending_at < '%s') old, sum(pending_review is null) nulls, count(*) vols "
              "from progress_volume group by book_id" % (NOW - dt.timedelta(days=7)).strftime("%Y-%m-%d"))
    for b in board:
        lv = live.get(b["book_id"])
        if lv is None or b["pend"] is None:
            continue
        rel = abs(b["pend"] - lv) / max(1, b["pend"], lv)
        emit("board_vs_live_pending_rel_diff", round(rel, 3), dim={"ws": b["book_id"]}, n=b["pend"], total=lv,
             warn=0.1, alarm=0.3, query="progress_volume.pending_review vs pending_live open")
    # 册级：看板 pending_review ≠ pending_live open 数（含「看板>0 而 live 无行」，康熙第 20 册 5,920 即此类）。
    # 注意：pending_at 是「该册待审最后一次变更」，不是刷新时间，没变动的册 pending_at 老是正常的（史記 41、北行 12-22 核过），不能拿它当陈旧信号。
    lv = {(r["book"], r["vol"].lstrip("0") or "0"): r["n"] for r in
          q("select book, vol, count(*) n from pending_live where state='open' group by book, vol")}
    bad = collections.Counter()
    for r in q("select book_id, vol, pending_review pr from progress_volume where pending_review>0"):
        if lv.get((r["book_id"], r["vol"].lstrip("0") or "0"), 0) != r["pr"]:
            bad[r["book_id"]] += 1
    for ws_, n_ in bad.items():
        emit("board_pending_stale_vols", n_, dim={"ws": ws_}, warn=1, alarm=5,
             query="progress_volume.pending_review 与 pending_live open 逐册不等的册数")


def human_origin_remaining(hours=24):
    """level=human 写入出处核（decisions_client.human_origin_problem，GM3 12-28）：近 hours 小时非本人账号、没有 extra.human_ref／点选记录的
    条数（转拦日 enforce_from 当天这些线整批写不进去），按提交人和来源分；另报距转拦天数。只读。"""
    from guji_manager import decisions_client as DC
    cfg = DC._human_origin_cfg()
    ef = cfg.get("enforce_from")
    if ef:
        days = (dt.date.fromisoformat(ef) - NOW.date()).days
        emit("human_origin_days_to_enforce", days, "days", dim={"enforce_from": ef}, n=days, warn=None, direction="lt",
             query="config/human_origin.json enforce_from 与今天的天数差；到期无 human_ref 的非本人 human 写入一律拒（当天未清零先报总管，不自动延）")
    since = (NOW - dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for ws in WS_ALL:
        rows = q(f"select id, batch, submitted_by, source, confirmed_by, note, extra from text_decision where ws='{ws}' and level='human' and ts>='{since}'")
        bad, by = 0, collections.Counter()
        for r in rows:
            e = r["extra"]
            e = json.loads(e) if isinstance(e, str) else (e or {})
            d = {"id": r["id"], "level": "human", "by": r["submitted_by"], "source": r["source"], "confirmedBy": r["confirmed_by"], "note": r["note"], "batch": r["batch"], "extra": e}
            if DC.human_origin_problem(d, today=dt.date.fromisoformat(ef) if ef else None):
                bad += 1
                by[(re.sub(r"[\d_~]+.*$", "", str(r["submitted_by"] or ""))[:20] or "?", str(r["source"] or "")[:16])] += 1
        emit("human_origin_missing_ref", bad, "events", dim={"ws": ws, "hours": hours, "by": {f"{a}|{b}": n for (a, b), n in by.most_common(5)}},
             n=len(rows), total=len(rows), warn=0, query="近24h level=human 写入中非本人账号且无 human_ref／点选记录的条数（转拦日起拒写）")


def ai_basis_remaining(hours=24):
    """写入闸 basis 登记（GM3 12-28，config/ai_basis.json）到期自动转拦前，各书近 hours 小时内 level=ai 的 confirm 事件里
    「按新规则会被拒」的条数（认不出 basis／载荷值不合格），按书和提交人分。到期当天这些线整批写不进去，所以每天看剩多少。
    只读（text_decision 按 ws 分段）；另报距转拦天数。"""
    from guji_manager import ai_basis as AB
    since = (NOW - dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    until = AB.table().get("warn_until")
    if until:
        days = (dt.date.fromisoformat(until) - NOW.date()).days
        emit("ai_basis_days_to_enforce", days, "days", dim={"mode": AB.mode(), "warn_until": until}, n=days, warn=None, direction="lt",
             query="ai_basis.json warn_until 与今天的天数差；过了自动 enforce")
    for ws in WS_ALL:
        rows = q(f"select id, batch, value, submitted_by, extra from text_decision where ws='{ws}' and level='ai' and kind='confirm' and ts>='{since}'")
        bad, miss_sc, by = 0, 0, collections.Counter()
        parsed = []
        for r in rows:
            e = r["extra"]
            parsed.append((r, json.loads(e) if isinstance(e, str) else (e or {})))
        # 补依据是追加新行、原行不改（保留历史）：已被补写件 supplement_of 指到的原事件不再计缺口（补写件自己照常核）。补写总在原事件之后，窗口内成对出现
        superseded = {e.get("supplement_of") for _r, e in parsed if e.get("supplement_of")}
        for r, e in parsed:
            if r["id"] in superseded:
                continue
            p = {"level": "ai", "v": "confirm", "shape": r["value"],
                 **{k: e[k] for k in ("basis", "ref", "machine", "lib1", "basis_note", "no_cand_ok", "basis_class", "pair_kind", "cand", "cand_scores", "revert_of", "revert_reason", "note") if k in e}}
            why = AB.basis_problem(p)
            if why:
                bad += 1
                miss_sc += "cand_scores" in why         # 缺候选分数单列：补记命令没带 cand_scores，转硬拦前要清零（GM3 12-28）
                by[re.sub(r"\d.*$", "", str(r["submitted_by"] or ""))[:20] or "?"] += 1
        emit("ai_basis_unregistered", bad, "events", dim={"ws": ws, "hours": hours, "by_submitter": dict(by.most_common(5))},
             n=len(rows), total=len(rows), warn=0, query="近24h level=ai confirm 事件中 ai_basis.basis_problem 不过的条数")
        emit("ai_basis_missing_cand_scores", miss_sc, "events", dim={"ws": ws, "hours": hours},
             n=len(rows), total=len(rows), warn=0, query="其中因缺 cand_scores（ref_same／machine_same 带异字候选却没写候选分数）被拒的条数；清零前不转硬拦")


def open_no_u():
    for r in q("select ws, sum(u is null) nu, count(*) n from pending_live where state='open' group by ws"):
        emit("pending_open_without_u", r["nu"], dim={"ws": r["ws"]}, n=r["nu"], total=r["n"], warn=0, alarm=None,
             query="pending_live open and u is null")


def _run_answers(sql):
    return [(r["u"], r["kind"], r["level"], r["value"], r["ts"], r["submitted_by"], r["consumed"]) for r in q(sql)]


def _user_batch_consent(ws, vol, us, bt):
    """同册＋u 上有「用户整批同意」的有效 AI confirm（extra.basis=user_rule 或 basis_class=用户定口径，basis_note 带 cmsg_ 号），
    且值＝书文现字的 u 集合。没给 book-text 或册不在书文→空集（仍算未答，不藏）。"""
    if not bt or not us:
        return set()
    chars = _bt_chars(bt, ws, vol) or _bt_chars(bt, ws, str(vol).zfill(2)) or _bt_chars(bt, ws, str(vol).zfill(3))
    if not chars:
        return set()
    from guji_manager.review.cands_human import book_spellings
    sp = ",".join("'" + x + "'" for x in book_spellings(str(vol).lstrip("0") or "0"))
    ok, us = set(), list(us)
    for i in range(0, len(us), 150):
        part = us[i:i + 150]
        rows = q(f"select u, value, extra, ts, consumed_ver from text_decision where ws='{ws}' and book in ({sp}) and level='ai' and kind='confirm' "
                 f"and u in ({','.join(str(int(u)) for u in part)}) order by ts")
        last = {}
        for r in rows:
            if r.get("consumed_ver") == "superseded":
                continue
            last[r["u"]] = r
        for u, r in last.items():
            try:
                e = json.loads(r["extra"]) if isinstance(r["extra"], str) else (r["extra"] or {})
            except ValueError:
                e = {}
            if (e.get("basis") == "user_rule" or e.get("basis_class") == "用户定口径") and "cmsg_" in str(e.get("basis_note") or "") \
                    and chars.get(u) == r["value"]:
                ok.add(u)
    return ok


def _two_unrec(ws, vol, us):
    """同册＋u 上用户**本人**答过 ≥2 次「认不出」的 u 集合（GM3 12-28 口径：两次认不出收卡、留原字）。
    计数与关卡共用 ``guji_manager.review.settle_sync.user_unrec_answers``（只数本人账号、overrides→点选时刻→聚类去重），以关卡的为准。
    本人名单读不到：返回空集并告警（不当「没有」悄悄算）。"""
    if not us:
        return set()
    from guji_manager.review.cands_human import book_spellings
    from guji_manager.review.settle_sync import owner_pred, user_unrec_answers
    try:
        is_owner = owner_pred()
    except Exception as e:  # noqa: BLE001
        print(f"⚠ 本人账号名单读不到（{type(e).__name__}），两次认不出这项记 0", file=sys.stderr)
        return set()
    sp = ",".join("'" + x + "'" for x in book_spellings(str(vol).lstrip("0") or "0"))
    evs, us = collections.defaultdict(list), list(us)
    for i in range(0, len(us), 150):
        part = us[i:i + 150]
        for r in q(f"select id, u, ts, level, kind, value, submitted_by, extra from text_decision where ws='{ws}' and book in ({sp}) "
                   f"and (kind='unrec' or (kind='figure' and coalesce(value,'')='')) and u in ({','.join(str(int(u)) for u in part)})"):
            try:
                e = json.loads(r["extra"]) if isinstance(r.get("extra"), str) else (r.get("extra") or {})
            except ValueError:
                e = {}
            p = ((e.get("_ev") or {}).get("p") or {})
            evs[r["u"]].append({"id": r["id"], "v": r.get("kind") or "unrec", "shape": r.get("value") or "", "lv": r.get("level") or "human",
                                "ts": r.get("ts"), "sby": r.get("submitted_by"), "by": p.get("by"), "ovr": e.get("overrides"),
                                "voted_ts": e.get("voted_ts") or p.get("voted_ts"), "pick_ts": e.get("pick_ts") or p.get("pick_ts")})
    return {u for u, es in evs.items() if user_unrec_answers(es, is_owner) >= 2}


def _registered_closes(ws, cards):
    """账校准登记表机制 batch_close_ok（用户点名同意「这一批的单也关」）：关单行带的事件属于登记批、关单不早于批准时刻、
    登记带单号清单的只认清单里的单 → 这张单算用户整批同意（事件本身没带依据码，12-29 汉书 550 张被记成没作答）。返回 item_id 集合。"""
    if not cards:
        return set()
    from guji_manager.review.settle_sync import batch_close_only, batch_close_rows
    regs = batch_close_rows(ws)
    if not regs:
        return set()
    only = batch_close_only(ws)
    ev = {}
    for r in cards:
        try:
            raw = json.loads(r["raw"]) if isinstance(r.get("raw"), str) else (r.get("raw") or {})
        except ValueError:
            raw = {}
        eid = str(raw.get("event") or "").replace("'", "")
        if eid:
            ev[r["item_id"]] = eid
    batch, ids = {}, sorted(set(ev.values()))
    for i in range(0, len(ids), 150):
        part = ",".join("'" + x + "'" for x in ids[i:i + 150])
        for r in q(f"select id, batch from text_decision where ws='{ws}' and id in ({part})"):
            batch[r["id"]] = r["batch"]
    ok = set()
    for r in cards:
        b = batch.get(ev.get(r["item_id"]))
        if b in regs and pdt(r["at"]) >= pdt(regs[b]) and (only.get(b) is None or r["item_id"] in only[b]):
            ok.add(r["item_id"])
    return ok


def closed_without_decision(hours=24, bt=None):
    """近 hours 小时被关掉（op=resolve）的待审卡里，按「书＋册＋u」查不到任何作答（review.answers：用户本人/编辑）的张数。
    对账误关（把没人答的卡当「已落」关掉）的探针。每册一个查询。
    有「用户整批同意」（同册＋u 的有效 AI confirm：basis=user_rule、basis_note 带 cmsg_ 号、值＝书文现字）的卡单列
    closed_by_user_batch_consent，不计入本项；这个数照样报，不藏（ZM 12-28 建议）。"""
    from guji_manager.review.answers import answers_by_u
    since = (NOW - dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for ws in WS_ALL:
        rows = q(f"select item_id, u, vol, actor, at, raw from pending_items where ws='{ws}' and op='resolve' and state='resolved' and at>='{since}' and u is not null")
        per_vol = collections.defaultdict(dict)
        for r in rows:
            per_vol[r["vol"]][r["u"]] = r
        bad, consent, twou = [], [], []
        for vol, cs in per_vol.items():
            ans = answers_by_u(ws, vol, list(cs), _run_answers)
            nob = [u for u in cs if u not in ans]
            okc = _user_batch_consent(ws, vol, nob, bt) if nob else set()
            reg = _registered_closes(ws, [cs[u] for u in nob if u not in okc])
            okc = okc | {u for u in nob if cs[u]["item_id"] in reg}
            rest = [u for u in nob if u not in okc]
            two = _two_unrec(ws, vol, rest)
            bad += [cs[u] for u in rest if u not in two]
            consent += [cs[u] for u in nob if u in okc]
            twou += [cs[u] for u in rest if u in two]
        by = collections.Counter(r["actor"] for r in bad)
        emit("closed_without_decision", len(bad), "cards", dim={"ws": ws, "hours": hours, "by_actor": dict(by.most_common(5))},
             n=len(rows), total=len(rows), warn=0, query="近24h op=resolve 的卡，按书＋册＋u 查不到用户本人/编辑的作答（不含用户整批同意）")
        emit("closed_by_user_batch_consent", len(consent), "cards", dim={"ws": ws, "hours": hours},
             n=len(consent), total=len(rows), warn=None, query="近24h op=resolve 的卡，无作答但有用户整批同意（basis=user_rule＋cmsg_ 号，值＝书文现字）的 AI confirm")
        emit("closed_two_unrec", len(twou), "cards", dim={"ws": ws, "hours": hours}, n=len(twou), total=len(rows), warn=None,
             query="近24h op=resolve 的卡，同册＋u 用户已答 ≥2 次「认不出」（两次认不出收卡、留原字，GM3 12-28 口径）")


def _has_reopen_reason(raw):
    """卡 raw.doc 里有非空的重问理由：reopen_prior.reason、reopen_reason、reopen_cause。"""
    try:
        d = (json.loads(raw) if isinstance(raw, str) else (raw or {})).get("doc") or {}
    except (ValueError, AttributeError):
        return False
    rp = d.get("reopen_prior")
    return bool(str((rp.get("reason") if isinstance(rp, dict) else "") or "").strip()
                or str(d.get("reopen_reason") or "").strip() or str(d.get("reopen_cause") or "").strip())


def reopen_on_human_cells(hours=24):
    """近 hours 小时新开的复审卡里，落在「开卡前已有人答过」的格上的张数。必须按「书＋册＋u」查（u 各册重号，12-27 一份按 u 的清单错了 122/123），
    作答含 confirm／认不出／坏字／无字／非字／切分错／图形，用户本人账号的读者票也算（review.answers）。"""
    from guji_manager.review.answers import answers_by_u, answered
    since = (NOW - dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for ws in WS_ALL:
        cards = q(f"select u, vol, actor, recheck_since rs, raw from pending_live where ws='{ws}' and state='open' and recheck=1 "
                  f"and recheck_since>='{since}' and u is not null")
        hit, by, per_vol = set(), collections.Counter(), collections.defaultdict(dict)
        reasoned = set()
        for r in cards:
            per_vol[r["vol"]][r["u"]] = r
        for vol, cs in per_vol.items():
            ans = answers_by_u(ws, vol, list(cs), _run_answers)
            for u, r in cs.items():
                d = ans.get(u)
                if d and d.get("first_ts") and d["first_ts"] < r["rs"]:      # 开卡前已有人答过（看最早一条）
                    if _has_reopen_reason(r.get("raw")):
                        reasoned.add((vol, u))          # 带重问理由（reopen_prior.reason 等）：单列，不报警
                    else:
                        hit.add((vol, u))
                        by[r["actor"]] += 1
        emit("reopen_on_human_cells_with_reason", len(reasoned), "cells", dim={"ws": ws, "hours": hours}, n=len(reasoned), total=len(cards),
             warn=None, query="新开复审卡落在已有人答过的格，但卡里写了重问理由（raw.doc.reopen_prior.reason／reopen_reason／reopen_cause）")
        emit("reopen_on_human_cells", len(hit), "cells", dim={"ws": ws, "hours": hours, "by_actor": dict(by.most_common(5))},
             n=len(cards), total=len(cards), warn=0, query="新开复审卡落在开卡前已有人答过的格（书＋册＋u，含认不出/坏字/无字等作答）")


def ghost_reopen_cards(hours=24):
    """近 hours 小时里，现行 open、上一行是 resolved／closed／withdrawn、而最后一行只是改内容（补候选、框、戳、备注、机器刷新，
    不是明确的 add／reopen／restore）的卡数——旧副本合并把已结的卡悄悄写回开着（12-27：殿本 13 张，GM2）。正常应为 0。
    只读 pending_live（现行行）筛候选，再按册文件逐条看上一行，不整扫 pending_items。"""
    since = (NOW - dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    keep = "('edit','cands','frame','reframe','stamp','restamp','note','ai_notes','u','u-fill')"
    for ws in WS_ALL:
        cand = q(f"select src_path, item_id, ver, actor from pending_live where ws='{ws}' and state='open' and at>='{since}' "
                 f"and (op in {keep} or (op like 'machine:%' and op not like '%reopen%'))")
        hit, by = 0, collections.Counter()
        # 按册文件（src_path）成批查上一行：原先每张候选卡一次查询（N+1，康熙候选多时一个书跑 20 分钟）；现在每 80 张一次，
        # 同一批里按 item_id 取 src_line 最大的两行
        per_src = collections.defaultdict(list)
        for c in cand:
            per_src[c["src_path"]].append(c)
        for src, cs in per_src.items():
            for i in range(0, len(cs), 80):
                chunk = cs[i:i + 80]
                ids = ",".join("'" + str(c["item_id"]).replace("'", "''") + "'" for c in chunk)
                rows = q(f"select item_id, state, src_line from pending_items where ws='{ws}' and src_path='{src}' and item_id in ({ids})")
                last2 = collections.defaultdict(list)
                for r in sorted(rows, key=lambda r: r["src_line"], reverse=True):
                    if len(last2[r["item_id"]]) < 2:
                        last2[r["item_id"]].append(r["state"])
                for c in chunk:
                    st = last2.get(c["item_id"], [])
                    if len(st) == 2 and st[1] in ("resolved", "closed", "withdrawn"):
                        hit += 1
                        by[c["actor"]] += 1
        emit("ghost_reopen_cards", hit, "cards", dim={"ws": ws, "hours": hours, "by_actor": dict(by.most_common(5))},
             n=len(cand), total=len(cand), warn=0, query="现行 open、上一行已结、最后一行只是改内容的卡（正常 0）")


def ref_guard_refusals(hours=24):
    """真写防呆（scripts/ref_guard.py）近 hours 小时拒绝次数：数 manager 仓里标题「真写防呆拦下派发」的 issue（开着或近 hours 小时有更新）
    及其近 hours 小时的评论条数。正常 0；非 0 说明有派发被拦（用了 dev／未登记分支真写，或登记读不到）。读不到 GitHub→缺数，不当 0。"""
    tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not tok:
        emit("ref_guard_refusals", None, "runs", warn=0, query="没有 GH_TOKEN，读不到 issue（缺数，不是 0）")
        return
    since = (NOW - dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    req = urllib.request.Request("https://api.github.com/repos/open-guji/guji-manager/issues?state=all&per_page=30&since=" + since,
                                 headers={"Authorization": "Bearer " + tok, "User-Agent": "gm4-monitor", "Accept": "application/vnd.github+json"})
    d = json.load(urllib.request.urlopen(req, timeout=Q_TIMEOUT_S))
    hit = [x for x in d if x.get("title") == "真写防呆拦下派发"]
    n = sum(1 + int(x.get("comments") or 0) for x in hit)
    emit("ref_guard_refusals", n, "runs", dim={"hours": hours}, n=n, warn=0, query="manager 仓 issue「真写防呆拦下派发」近24h 的条数（开 issue 1＋评论数；评论每小时最多一条，是下限）")


def recompute_health():
    r = q("select state, stop_gate, count(*) n from recompute_runs group by 1,2")
    tot = sum(x["n"] for x in r)
    ok = sum(x["n"] for x in r if x["state"] in ("promoted", "landed", "verified"))
    last = (q("select max(created_at) m from recompute_runs") or [{}])[0].get("m")
    age_d = (NOW - pdt(last)).total_seconds() / 86400 if last else None
    stale = age_d is None or age_d > 3      # 源表三天没新行＝旧数，不当今天的成功率报（12-27：最后一行 12-22 10:08Z，一直是 0/60）
    emit("recompute_success_rate", None if (stale or not tot) else round(ok / tot, 3), n=None if stale else ok, total=tot,
         warn=0.5, alarm=0.0, direction="lt",
         query=f"recompute_runs state in promoted/landed/verified；源表最新行 {last}" + ("（超 3 天未写，不出数）" if stale else ""))
    for x in r:
        if tot and x["n"] / tot > 0.4:
            emit("recompute_single_gate_share", round(x["n"] / tot, 3), dim={"gate": x["stop_gate"]}, n=x["n"], total=tot, warn=0.4)
    for x in q("select vol, stop_gate, count(*) n from recompute_runs where state='stopped' group by 1,2 having count(*)>=2"):
        emit("recompute_repeat_stop", x["n"], dim={"vol": x["vol"], "gate": x["stop_gate"]}, warn=2)


def _cv0_stale_feed():
    """评测断档只认 CV0 推的陈旧判定（接入契约第 4 节，12-22 协调者／CV0 定）：ai-team domain/CV/CV0/metrics 里最新一天的
    BOOK.<册>.ALL.BENCH.<族>_STALE（0 ok／1 黄／2 红）。读不到→None（未知）。不再按 bench_runs max(ran_at) 自己算。"""
    base = os.path.join(os.environ.get("GUJI_AI_TEAM_DIR") or "/home/user/ai-team", "domain", "CV", "CV0", "metrics")
    fs = sorted(glob.glob(os.path.join(base, "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].jsonl")))
    if not fs:
        return None
    out = {}
    for ln in open(fs[-1], encoding="utf-8"):
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        m = re.fullmatch(r"BOOK\.([^.]+)\.ALL\.BENCH\.([A-Z]+)_STALE", str(r.get("tag") or ""))
        if m:
            v = r.get("value")
            out[(m.group(1), m.group(2))] = int(v) if isinstance(v, (int, float)) else None
    return out


def bench_stale():
    feed = _cv0_stale_feed()
    if feed is None:
        emit("bench_types_stale_14d", None, n=None, warn=1, query="未知：读不到 CV0 的 metrics（domain/CV/CV0/metrics）")
        return
    known = {k: v for k, v in feed.items() if v is not None}
    old = sum(1 for v in known.values() if v >= 1)
    emit("bench_types_stale_14d", old, n=old, total=len(known), warn=1, query="CV0 陈旧判定 _STALE≥1 的册×族数（契约第 4 节）")


def _lacks_credential(r):
    """人级行缺凭据（非本人账号、extra 里没有 human_ref／点选记录；只写「用户授权」不算）——判法同写入口的 ``human_origin_problem``。
    本人显示名没凭据的（warn_name）仍当本人票。12-29：全唐文 35 条脚本升的人级行被当成「本人票没消费」。"""
    try:
        ex = json.loads(r["extra"]) if isinstance(r.get("extra"), str) else (r.get("extra") or {})
    except ValueError:
        ex = {}
    bad = human_origin_problem({**r, "level": "human", "extra": ex})
    return bool(bad) and bad[0] != "warn_name"


def unlanded(since, bt):
    """已确认人裁 consumed≠1 的条数、真漏数（要 book-text 检出）与最老年龄。"""
    for ws in WS_ALL:
        rows = q(f"select id, u, book, cell_key, value, ts, kind, submitted_by, source, note, confirmed_by, batch, extra from text_decision "
                 f"where ws='{ws}' and ts>='{since}' and level='human' and confirmed=1 and (consumed is null or consumed=0)")
        nocred = [r for r in rows if _lacks_credential(r)]
        if nocred:          # 单列一类，不算进本人票没消费／真漏（协调者 12-29）
            oldest_n = min(pdt(r["ts"]) for r in nocred)
            emit("human_decision_unconsumed_by_reason", len(nocred),
                 dim={"ws": ws, "reason": "缺凭据的人级行", "oldest_age_h": round((NOW - oldest_n).total_seconds() / 3600, 1)},
                 n=len(nocred), total=len(rows), warn=None, query="level=human 但不是本人账号、没有消息号／点选记录的未消费行（不计入本人票）")
            rows = [r for r in rows if r not in nocred]
        if not rows:
            continue
        oldest = min(pdt(r["ts"]) for r in rows)
        emit("human_decision_unconsumed", len(rows), dim={"ws": ws, "oldest_age_h": round((NOW - oldest).total_seconds() / 3600, 1)},
             n=len(rows), warn=None, query="text_decision human confirmed consumed in (null,0)")
        if not bt:
            continue
        cache, leak, nofile = {}, 0, 0
        deferred = deferred_of(ws)          # 裁定未落暂缓.tsv：停收／停落／等字组定稿，有意不落，不算真漏（12-29 汉书 3 条误报）
        reason = collections.Counter()
        age = {}
        for r in rows:
            if r["kind"] != "confirm" or r["u"] is None:
                reason["非confirm或无u"] += 1
                continue
            vol = r["book"] if ws != "988mhdsvsz" else (r["cell_key"] or "?").split(":")[0]
            if (ws, vol) not in cache:
                fs = glob.glob(f"{bt}/Book/*/*/*/{ws}/default/{vol}.char.json")
                m = None
                if fs:
                    d = json.load(open(fs[0]))
                    m = {c["u"]: c.get("c") for pg in d["pages"] for col in pg["columns"] for c in col["cells"]}
                cache[(ws, vol)] = m
            m = cache[(ws, vol)]
            if m is None:
                nofile += 1
                why = "册不在book-text"
            elif r["u"] not in m:
                why = "u不在书文(已并入/重编)"
            elif m[r["u"]] == r["value"]:
                why = "书文已等于裁定(只是未标消费)"
            elif (str(r["book"]), str(r["u"])) in deferred or (str(r["book"]).lstrip("0"), str(r["u"])) in deferred:
                why = "暂缓名单(有意不落)"
            else:
                leak += 1
                why = "书文≠裁定(真漏候选)"
            reason[why] += 1
            a = (NOW - pdt(r["ts"])).total_seconds() / 3600
            age[why] = max(age.get(why, 0), a)
        for why, c in reason.items():
            emit("human_decision_unconsumed_by_reason", c, dim={"ws": ws, "reason": why, "oldest_age_h": round(age.get(why, 0), 1)},
                 n=c, total=len(rows), warn=None, query="按原因分类：对 book-text 现字，未扣更晚裁定与停落名单")
            emit("human_decision_unconsumed_oldest_age", round(age.get(why, 0) / 24, 2), "day",
                 dim={"ws": ws, "reason": why}, n=c, total=len(rows), query="同上，该原因下最老一张票的年龄（天）")
        emit("human_decision_true_leak_candidates", leak, dim={"ws": ws, "vol_not_in_book_text": nofile}, n=leak, total=len(rows),
             warn=1, alarm=None, query="未落地人裁字 ≠ book-text 现字（未扣更晚裁定与暂停名单，需人看）")


def _bt_chars(bt, ws, vol):
    fs = glob.glob(f"{bt}/Book/*/*/*/{ws}/default/{vol}.char.json")
    if not fs:
        return None
    d = json.load(open(fs[0]))
    return {c["u"]: c.get("c") for pg in d["pages"] for col in pg["columns"] for c in col["cells"]}


def _bt_pages(bt, ws, vol):
    fs = glob.glob(f"{bt}/Book/*/*/*/{ws}/default/{vol}.char.json")
    if not fs:
        return {}
    d = json.load(open(fs[0]))
    return {c["u"]: pg.get("page") for pg in d["pages"] for col in pg["columns"] for c in col["cells"]}


HOLD_DIR = os.environ.get("GM4_HOLD_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "dianjiao", "ai_hold"))
HELD_REVIEWED = os.environ.get("GM4_HELD_REVIEWED", os.path.expanduser("~/ai-team/domain/GM/GM4/停落已核.tsv"))


def _hold_batches(ws):
    """暂缓批名（登记表 human_batch_hold；GM3 读口 gm3/hold647 合入后用 account_registry.batch_holds，别各写一份名单）。
    dev 里还没有该函数时退回这里的临时清单（只一批）；读登记表失败抛错也退回，不静默当没有。"""
    try:
        from guji_manager.account_registry import batch_holds
        return set(batch_holds("human_batch_hold", ws))
    except ImportError:
        return {"H-qtw-r14-promote-1228"} if ws == "995ejelvk0" else set()


def _held_lists(ws):
    """停落名单里该书的 {册: (u 集, 页集)}（停落名单-u／-页、换图待核；读不到＝空，不报错）。"""
    out = {}
    for fn, col in (("停落名单-u.tsv", "u"), ("停落名单-页.tsv", "页"), ("换图待核.tsv", "页")):
        try:
            for ln in open(os.path.join(HOLD_DIR, fn), encoding="utf-8"):
                f = ln.rstrip("\n").split("\t")
                if ln.startswith("#") or len(f) < 5 and col == "页" or f[1] != ws:
                    continue
                v = f[2].lstrip("0") or "0"
                us, pgs = out.setdefault(v, (set(), set()))
                try:
                    (us if col == "u" else pgs).add(int(f[4] if col == "u" else f[3]))
                except ValueError:
                    pass
        except OSError:
            pass
    return out


KNOWN_DIFF = os.environ.get("GM4_KNOWN_DIFF", os.path.expanduser("~/ai-team/domain/GM/GM4/监控已知差异.tsv"))


def _held_reviewed(ws, path=None):
    """书线核过登记 {(册,u): 裁定 ts}：停落已核.tsv 列 ws、册、u、已核到的裁定ts、理由；那格又有更新的裁定就重报。
    path 缺省读停落已核；text_vs_latest_human 的基线（监控已知差异.tsv，同格式）也用它。"""
    out = {}
    try:
        for ln in open(path or HELD_REVIEWED, encoding="utf-8"):
            f = ln.rstrip("\n").split("\t")
            if ln.startswith("#") or len(f) < 4 or f[0] != ws:
                continue
            try:
                out[(f[1].lstrip("0") or "0", int(f[2]))] = f[3]
            except ValueError:
                pass
    except OSError:
        pass
    return out


def _ws_root():
    return os.environ.get("GUJI_WS_ROOT", "/home/user/guji-workspace")


def _norm_ok(norm, ws, *names):
    """归一表读空（0 条）＝没读到数据，不是「这本书没有归一」：按字面比会把只差码位的格报成真差异（12-28 殿本 删→刪、全唐文 內→内 被误报）。
    读空时对每个指标出一行「缺数据」（value:null＋MISSING），调用方跳过这本书；GUJI_WS_ROOT 要指向含各书 config/codepoints.yaml 的目录
    （先 guji db pull --only config/codepoints.yaml 拉齐）。"""
    if getattr(norm, "map", None):
        return True
    for nm in names:
        emit(nm, None, "cells", dim={"ws": ws, "why": f"归一表读空（GUJI_WS_ROOT={_ws_root()} 下找不到 {ws}* 的 config/codepoints.yaml），不报真差异"})
    return False


def _bt_snapshot_time(bt):
    """book-text 快照（HEAD 提交）的时间；读不到返回 None（不做待落判断）。人裁晚于它的格，书文里还没有是正常的。"""
    import subprocess
    try:
        o = subprocess.run(["git", "-C", str(bt), "log", "-1", "--format=%cI"], capture_output=True, text=True, timeout=20).stdout.strip()
        return dt.datetime.fromisoformat(o) if o else None
    except Exception:  # noqa: BLE001
        return None


PENDING_GRACE_H = 2   # 人裁比书文快照早不到这么久、书文里还没有＝待落（单列）；超过才算漏落

TVL_DUMP = None   # 列表＝逐格记下书文≠最新人裁的格（ws,册,u,书文,文意字,刻形字,时间,来源,提交人级,consumed）；缺省不记


def _match(norm, text, r):
    """书文现字符合这条最新人裁：等于文意栏字（reading）或票上的刻形字，过本书归一表（殿本 1.x 厯／歷、隸／𨽾：书文跟刻形，12-28 GM3 对数查出）。"""
    return norm.same(text, r["value"]) or bool(r.get("raw")) and norm.same(text, r["raw"])


def text_vs_latest_human(bt, ws_list=None):
    """书文现字 ≠ 该格「最新有效人裁」的格数（用户 12-27 要的指标；不看 consumed 标记，所以「标了已落却被改回去」也会露出来）。
    最新有效人裁＝text_decision（level=human、kind=confirm、unit=cell）与 events（kind=collate_verdict、level=human，payload.final）
    两张表合起来、同一 u 取 ts 最大的一条。同义形近字不折叠：写的是什么字就比什么字，差异交人看。
    按册分段查；book-text 里没有该册的算 skipped_vols，不进分母。"""
    if not bt:
        return
    from guji_manager.review.answers import _owner_ids
    from guji_manager.review.latest_human import effective_value, norm_for
    owners = _owner_ids()
    for ws in (ws_list or WS_ALL):
        norm = norm_for(ws, _ws_root())
        if not _norm_ok(norm, ws, "text_vs_latest_human"):
            continue
        norm_cut = 0
        # book 列各来源写法不一（'4'／'04'／'004'）：按册号归并成一组，再 IN 全部写法查，否则同一册会被拆成几组、各取各的「最新」
        groups = {}
        for r in q(f"select distinct book from text_decision where ws='{ws}' and level='human' and kind='confirm'"):
            b = str(r["book"]).strip()
            groups.setdefault(b.lstrip("0") or "0", b)
        cmp_n = diff_n = consumed_diff = skipped = 0
        anon_n = anon_diff = anon_marked = 0
        anon_oldest = None
        by_vol = collections.Counter()
        pairs = collections.Counter()
        oldest = None
        pending_n = on_card_n = 0
        held_lists = _held_lists(ws)
        hold_b = _hold_batches(ws)
        hold_u = {}
        waiting_user = 0
        held_rev = _held_reviewed(ws)
        known_diff = _held_reviewed(ws, KNOWN_DIFF)      # 已知不同的格（登记基线），裁定没变就不每天报；有更新的裁定再报
        known_n = 0
        held_n = held_card = held_reviewed_n = held_carved = held_cmp = 0
        held_by_vol = collections.Counter()
        snap = _bt_snapshot_time(bt)
        cutoff = snap - dt.timedelta(hours=PENDING_GRACE_H) if snap else None
        for key in sorted(groups):
            book = groups[key]
            sp = book_spellings(book)
            inl = "(" + ",".join("'" + x + "'" for x in sp) + ")"
            # 最新有效人裁＝人裁（含「无法识别／图形／破损」的空字裁定）＋编辑自确认的网站票（level=reader、web_ballot、confirmed=1；用户 12-25「按最新的走」，
            # 编辑票和本人同级比时间；匿名、未确认的读者票不算）。空字裁定若是最新＝这格没有「要落的字」，不比（康熙 03 u19439 □ 12-27 用户判无字，12-28 前误报）。
            _hb = "".join(f" and (batch is null or batch<>'{b}')" for b in hold_b)         # 暂缓批不当人裁（647 行，12-28 协调者令）
            rows = q(f"select u, value, ts, consumed, submitted_by sb, extra from text_decision where ws='{ws}' and book in {inl} and unit='cell' and u is not null and "
                     "((level='human' and kind in ('confirm','figure','unrec','damaged')) or (level='reader' and kind='confirm' and source='web_ballot' and confirmed=1 and value<>''))" + _hb)
            if hold_b:
                hold_u[key] = {int(x["u"]) for x in q(f"select u from text_decision where ws='{ws}' and book in {inl} and batch in (" + ",".join("'" + b + "'" for b in hold_b) + ")")}
            ev = q(f"select u, json_extract(raw,'$.payload.final') value, ts from events where ws='{ws}' and book in {inl} and kind='collate_verdict' "
                   "and level='human' and u is not null")
            latest = {}
            for r in rows:
                if r["u"] not in latest or r["ts"] >= latest[r["u"]]["ts"]:
                    latest[r["u"]] = {**r, "value": effective_value(r["value"], r.get("extra")), "raw": r["value"], "src": "td"}   # 有文意栏取文意栏；刻形字也认（殿本厯／歷：书文跟刻形）
            for r in ev:
                if r["value"] and (r["u"] not in latest or r["ts"] > latest[r["u"]]["ts"]):
                    latest[r["u"]] = {**r, "consumed": None, "raw": r["value"], "src": "ev"}
            m = None
            for x in sp:
                m = _bt_chars(bt, ws, x)
                if m is not None:
                    break
            if m is None:
                skipped += 1
                continue
            try:
                carded = {int(x["u"]) for x in q(f"select u from pending_live where ws='{ws}' and vol in {inl} and state='open' and u is not null")}
            except Exception:  # noqa: BLE001
                carded = set()                     # 读不到开卡情况＝都不排除（宁可多报）
            hu, hp = held_lists.get(key, (set(), set()))
            hpg = _bt_pages(bt, ws, next(x for x in sp if _bt_chars(bt, ws, x) is not None)) if hp else {}
            for u, r in latest.items():
                if u not in m:
                    continue                       # 已并入／重编的 u 另有「u不在书文」一类，不算在这里
                if not r["value"]:
                    continue                       # 最新有效裁定是空字（无法识别／图形／破损）：没有要落的字，不比
                cmp_n += 1
                if u in hu or hpg.get(u) in hp:    # 停落名单上的格：人裁字≠书文字不等于书文错，但书线看不到＝要有卡或已核
                    held_cmp += 1
                    if not _match(norm, m[u], r):
                        reviewed = held_rev.get((key, u))
                        if reviewed and str(r["ts"]) <= reviewed:
                            held_reviewed_n += 1
                        elif u in carded:
                            held_card += 1
                        else:
                            held_n += 1
                            held_by_vol[key.zfill(2)] += 1
                    elif not norm.same(m[u], r["value"]):
                        held_carved += 1           # 只等于刻形字、不等于文意字：不告警，另列
                sb = str(r.get("sb") or "")
                is_anon = r.get("src") == "td" and (sb.startswith("anon") or sb.startswith("member:")) and sb not in owners
                anon_n += is_anon
                if is_anon and not _match(norm, m[u], r):
                    anon_diff += 1
                    anon_marked += r.get("consumed") == 1
                    t = pdt(r["ts"])
                    anon_oldest = t if anon_oldest is None or t < anon_oldest else anon_oldest
                if not _match(norm, m[u], r) and u in carded:
                    on_card_n += 1                 # 这格网站上开着待审卡：已挂待审，等人点，不当漏落（12-28 ZM：殿本 02 u1302、42 u7973）
                elif not _match(norm, m[u], r) and cutoff is not None and pdt(r["ts"]) > cutoff:
                    pending_n += 1                 # 人裁比快照新（不到 2 小时）：还没来得及落，单列，不算漏落（12-28 殿本 8 格 04:30Z 票、04:48Z 快照）
                elif not _match(norm, m[u], r) and known_diff.get((key, u)) and str(r["ts"]) <= known_diff[(key, u)]:
                    known_n += 1                   # 基线：已登记的已知差异（裁定没变），不进 diff_n
                elif not _match(norm, m[u], r):
                    diff_n += 1
                    waiting_user += u in hold_u.get(key, ())        # 暂缓批的格：书文偏离的是排除批之后的真人裁，等用户答，不当新问题
                    if TVL_DUMP is not None:
                        TVL_DUMP.append((ws, key, u, m[u], r["value"], r.get("raw"), r["ts"], r.get("src"), str(r.get("sb") or "")[:6], r.get("consumed")))
                    by_vol[key.zfill(2)] += 1
                    pairs[f"{m[u]}→{r['value']}"] += 1      # 书文字→人裁字
                    if r.get("consumed") == 1:
                        consumed_diff += 1
                    t = pdt(r["ts"])
                    oldest = t if oldest is None or t < oldest else oldest
        emit("text_vs_latest_human", diff_n, "cells",
             dim={"ws": ws, "norm_table_size": len(norm.map), "pending_new_cells": pending_n, "on_open_card_cells": on_card_n, "snapshot_at": snap.isoformat() if snap else None, "waiting_user_hold_batch_cells": waiting_user, "known_baseline_cells": known_n, "consumed_marked_but_differs": consumed_diff, "skipped_vols_not_in_booktext": skipped,
                  "top_vols": dict(by_vol.most_common(5)), "top_pairs": dict(pairs.most_common(8)),
                  "oldest_age_h": round((NOW - oldest).total_seconds() / 3600, 1) if oldest else None},
             n=cmp_n, total=cmp_n, warn=0, query="book-text 现字 ≠ 最新有效人裁（text_decision＋events collate_verdict，按 u）")
        emit("held_human_diff", held_n, "cells",
             dim={"ws": ws, "on_open_card_cells": held_card, "reviewed_cells": held_reviewed_n, "carved_form_only_cells": held_carved,
                  "top_vols": dict(held_by_vol.most_common(5)),
                  "note": "停落名单上的格，最新人裁字（有文意栏且同属混用字组时取文意栏）≠书文字：不等于书文错；没开卡、书线也没登记「已核」的才计数"},
             n=held_cmp, total=held_cmp, warn=0, query="停落名单格 × 最新有效人裁 × book-text 现字；已核登记见 停落已核.tsv（那格又有更新裁定就重报）")
        # 标已落（consumed=1）而书文≠最新人裁：根因多是手改书文不留裁定事件（12-28 殿本 02 u21152）；GM2 land_gate 12-31 起强制拦，到时读回应降到 0
        emit("consumed_but_differs", consumed_diff, "cells", dim={"ws": ws, "of_diff_cells": diff_n}, n=cmp_n, total=cmp_n, warn=0,
             query="最新人裁行已标 consumed 而 book-text 现字≠它（含归一表、刻形字、待落与开卡格已剔除）")
        emit("anon_human_unlanded", anon_diff, "cells",
             dim={"ws": ws, "anon_cells_total": anon_n, "marked_consumed_but_differs": anon_marked,
                  "oldest_age_d": round((NOW - anon_oldest).total_seconds() / 86400, 1) if anon_oldest else None},
             n=anon_n, total=anon_n, warn=0,
             query="最新有效人裁的提交人是匿名号／会员号（level=human 但不是本人／编辑），书文现字≠该票；只记级别，不记号")


def superseded_orphans(bt, ws_list=None):
    """标了 consumed_ver=superseded 却没有更新人裁的行（text_decision 人裁、confirm）：这条人裁既没落也没人接（12-27 查出殿本 486 行／
    全唐文 229 行／史記 49 行，去重后 58 格书文≠裁定）。赢家＝同（册,u）另有非 superseded 的人裁行，或 events 里 ts 不早于它的人裁 collate_verdict。
    值＝书文≠裁定的行数（同值同 ts 的重复行各算一行）；detail 里带总孤儿数。只读，不撤标记（撤用 decision_consume audit --reset）。"""
    if not bt:
        return
    from guji_manager.review.cands_human import book_spellings as _bs
    from guji_manager.review.latest_human import effective_value, norm_for
    for ws in (ws_list or WS_ALL):
        norm = norm_for(ws, _ws_root())
        if not _norm_ok(norm, ws, "superseded_orphan"):
            continue
        groups = {}
        for r in q(f"select distinct book from text_decision where ws='{ws}' and level='human' and consumed_ver='superseded'"):
            b = str(r["book"]).strip()
            groups.setdefault(b.lstrip("0") or "0", b)
        total = differs = ok_text = skipped = 0
        for key in sorted(groups):
            sp = _bs(groups[key])
            inl = "(" + ",".join("'" + x + "'" for x in sp) + ")"
            rows = q(f"select id, u, value, ts, consumed_ver cv from text_decision where ws='{ws}' and book in {inl} and level='human' "
                     "and kind in ('confirm','figure') and unit='cell' and u is not null")
            ev = q(f"select u, ts from events where ws='{ws}' and book in {inl} and kind='collate_verdict' and level='human' and u is not null")
            by = collections.defaultdict(list)
            for r in rows:
                by[r["u"]].append(r)
            evt = collections.defaultdict(list)
            for e in ev:
                evt[e["u"]].append(e["ts"])
            m = None
            for x in sp:
                m = _bt_chars(bt, ws, x)
                if m is not None:
                    break
            for u, rs in by.items():
                for r in rs:
                    if r["cv"] != "superseded":
                        continue
                    if any(o["id"] != r["id"] and o["cv"] != "superseded" and o["ts"] >= r["ts"] for o in rs) or any(t >= r["ts"] for t in evt.get(u, [])):
                        continue
                    total += 1
                    if m is None:
                        skipped += 1
                    elif m.get(int(u)) is not None and norm.same(m.get(int(u)), effective_value(r["value"], r.get("extra"))):
                        ok_text += 1
                    elif m.get(int(u)) is not None:
                        differs += 1
        emit("superseded_orphan", differs, "rows", dim={"ws": ws, "orphan_total": total, "text_already_equal": ok_text, "vol_not_in_booktext": skipped},
             n=total, total=total, warn=0, query="superseded 且无更新人裁的行里，book-text 现字≠裁定（取文意栏、过归一表）的行数；找赢家只按（册＋u）")


def ballot_landed_no_event(bt, ws_list=None, since="2026-11-25"):
    """书文已含用户票的字、但中心库没有该票之后的人裁行（text_decision level=human 或 events collate_verdict）的格数，和最老票龄（12-27 康熙：
    land-web 直接落文本后，human 事件行 35 小时才补写）。票＝本人账号或编辑自确认的 web_ballot；按（册＋u）取最新票，只数书文＝票字的格。
    没有事件行时按事件对账、AI 放行的「已有人裁」检查、换包取人裁的路径可能看不到这条裁定。只读。"""
    if not bt:
        return
    from guji_manager.review.answers import _owner_ids
    from guji_manager.review.cands_human import book_spellings as _bs
    from guji_manager.review.latest_human import effective_value, norm_for
    owners = _owner_ids()
    for ws in (ws_list or WS_ALL):
        norm = norm_for(ws, _ws_root())
        if not _norm_ok(norm, ws, "ballot_landed_no_event"):
            continue
        groups = {}
        for r in q(f"select distinct book from text_decision where ws='{ws}' and source='web_ballot' and confirmed=1 and ts>='{since}'"):
            b = str(r["book"]).strip()
            groups.setdefault(b.lstrip("0") or "0", b)
        gap = total = skipped = 0
        oldest = None
        by_vol = collections.Counter()
        for key in sorted(groups):
            sp = _bs(groups[key])
            inl = "(" + ",".join("'" + x + "'" for x in sp) + ")"
            bal = q(f"select u, value, extra, ts, submitted_by sb, confirmed_by cb from text_decision where ws='{ws}' and book in {inl} and source='web_ballot' "
                    f"and confirmed=1 and kind='confirm' and unit='cell' and ts>='{since}' and u is not null and value<>''")
            bal = [r for r in bal if str(r["sb"]) in owners or str(r["sb"]).endswith(str(r["cb"]))]
            if not bal:
                continue
            hum = collections.defaultdict(list)
            for r in q(f"select u, ts, value, extra from text_decision where ws='{ws}' and book in {inl} and level='human' and unit='cell' and u is not null"):
                hum[r["u"]].append((r["ts"], effective_value(r["value"], r.get("extra"))))
            for r in q(f"select u, ts, json_extract(raw,'$.payload.final') value from events where ws='{ws}' and book in {inl} and kind='collate_verdict' and level='human' and u is not null"):
                hum[r["u"]].append((r["ts"], r["value"] or ""))
            m = None
            for x in sp:
                m = _bt_chars(bt, ws, x)
                if m is not None:
                    break
            if m is None:
                skipped += 1
                continue
            latest = {}
            for r in bal:
                if r["u"] not in latest or r["ts"] > latest[r["u"]]["ts"]:
                    latest[r["u"]] = r
            for u, r in latest.items():
                if m.get(u) is None or not norm.same(m[u], effective_value(r["value"], r.get("extra"))):
                    continue
                total += 1
                # 缺＝此票之后没有人裁行，且此前也没有「同字」的人裁行（12-27：已有同字人裁的 32 格不算缺，GM2 补写 17 格后对账）
                if any(t >= r["ts"] or (v and norm.same(v, effective_value(r["value"], r.get("extra")))) for t, v in hum.get(u, [])):
                    continue
                gap += 1
                by_vol[key.zfill(2)] += 1
                t = pdt(r["ts"])
                oldest = t if oldest is None or t < oldest else oldest
        emit("ballot_landed_no_event", gap, "cells",
             dim={"ws": ws, "landed_ballot_cells": total, "vols_not_in_booktext": skipped, "top_vols": dict(by_vol.most_common(5)),
                  "oldest_age_h": round((NOW - oldest).total_seconds() / 3600, 1) if oldest else None},
             n=total, total=total, warn=0, query="书文＝本人／编辑自确认网站票的字，但此票之后中心库没有 level=human 行或 collate_verdict 事件的格数（最新票按册＋u）")


def _is_blank(ch) -> bool:
    return bool(ch) and all(c in "□〓▣" or 0xE000 <= ord(c) <= 0xF8FF or ord(c) >= 0xF0000 for c in ch)


GHOST_PAGES_TSV = "/home/user/ai-team/domain/GM/GM2/幽灵格-账里没有该u-1227/按页归属表.tsv"   # 固定读口（GM2 的 225 页换包队名单）；读不到就报「未排除」
BOOK_NAME_WS = {"三国志": "988g44mdch", "汉书": "988g89tszv", "史記": "988g3f0wsu", "脉经": "99k3i35yww", "殿本": "96mid1ogzk", "全唐文": "995ejelvk0",
                "朱楓林集": "98y6h42f41", "康熙": "988mhdsvsz", "后汉书": "988g25ri0x"}


def _ghost_pages():
    """GM2 的 225 页换包队名单（书、册、页）→ {(ws, 册数字, 页)}；读不到＝None（指标里注明『未排除』）。"""
    try:
        out = set()
        for ln in open(GHOST_PAGES_TSV, encoding="utf-8").read().splitlines()[1:]:
            c = ln.split("\t")
            if len(c) >= 3 and c[0] in BOOK_NAME_WS:
                out.add((BOOK_NAME_WS[c[0]], int(c[1]), int(c[2])))
        return out
    except (OSError, ValueError):
        return None


def reopen_blocked(max_age_h=36):
    """对账被「已有人答过又没写重问理由」拦下的张数（GM2 12-28：对账真跑完写 progress_metric section=review key=reopen_blocked，含 0）。
    读不到行＝MISSING，不记 0；行比 max_age_h 小时旧＝过期，也记 MISSING（不当今天的数）。突然变多＝有脚本在无理由重开卡。"""
    try:
        rows = q("SELECT book_id, vol, value, detail, at FROM progress_metric WHERE section='review' AND key='reopen_blocked' AND writer='pending-reconcile' ORDER BY at DESC LIMIT 400")
    except Exception as e:  # noqa: BLE001
        emit("reopen_blocked", None, "cells", dim={"ws": "ALL", "why": f"读不到：{str(e)[:80]}"})
        return
    seen = set()
    for r in rows:
        k = (r["book_id"], r["vol"])
        if k in seen:
            continue
        seen.add(k)
        try:
            age_h = (NOW - dt.datetime.strptime(str(r["at"])[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc)).total_seconds() / 3600
        except Exception:  # noqa: BLE001
            age_h = None
        stale = age_h is None or age_h > max_age_h
        emit("reopen_blocked", None if stale else r["value"], "cells", dim={"ws": r["book_id"], "vol": r["vol"], "at": r["at"], "stale": stale}, n=20, warn=1, alarm=20)
    if not rows:
        emit("reopen_blocked", None, "cells", dim={"ws": "ALL", "why": "progress_metric 里还没有 reopen_blocked 行（GM2 的写入未上线或对账未真跑）"})


#: 写库登记闸每日检查（CV0 12-28，guji-workspace-data doc/写库登记闸与每日检查.md；GM2 接入）。应为 0，不为 0 就报。
#: ① ws 为空的变更行：脉经 12-27 留的 37 行在 rev≤3760508，从 3760508 之后数，走 changes_ws_rev 索引；
#: ② books 行 row_sha 与 source_files 登记 sha256 对不上的文件数：整表读 books（约 1.4 千行）加按主键对 source_files 约同数的行，不扫大表。
CHANGES_WS_NULL_AFTER_REV = 3760508


def write_registry_gate():
    try:
        n1 = q(f"SELECT count(*) AS n FROM changes WHERE ws IS NULL AND rev > {CHANGES_WS_NULL_AFTER_REV}")[0]["n"]
        emit("changes_ws_null", n1, "rows", dim={"ws": "ALL", "after_rev": CHANGES_WS_NULL_AFTER_REV}, n=20, warn=1, alarm=1)
    except Exception as e:  # noqa: BLE001
        emit("changes_ws_null", None, "rows", dim={"ws": "ALL", "why": f"读不到：{str(e)[:80]}"})
    try:
        total = q("SELECT count(*) AS n FROM books")[0]["n"]
        bad = q("SELECT b.ws AS ws, count(*) AS n FROM books b LEFT JOIN source_files s ON s.ws = b.ws AND s.src_path = b.src_path "
                "WHERE s.sha256 IS NOT b.row_sha GROUP BY b.ws")
        if not bad:
            emit("books_unregistered", 0, "files", dim={"ws": "ALL"}, n=total, warn=1, alarm=1)
        from guji_manager.datastore import archived      # 整本归档的书只删了登记行、books 行还在，不算对不上
        for r in bad:
            if r["ws"] in archived.load():
                continue
            emit("books_unregistered", r["n"], "files", dim={"ws": r["ws"]}, n=total, warn=1, alarm=1)
    except Exception as e:  # noqa: BLE001
        emit("books_unregistered", None, "files", dim={"ws": "ALL", "why": f"读不到：{str(e)[:80]}"})


BLANK_DUMP = None   # 列表＝逐格记下（ws,册,u,格号,类别）：卡／幽灵页／停落／主数；给对数用，缺省不记


def blank_no_card(bt, ws_list=None, main_row=True):
    """书文现字是 □／〓／私用区占位、却没有开着待审卡的格数（12-27，GM2 定口径）。按 书＋册＋u（册号按数字比）找开着的卡；没有 u 的格按格号找。
    主数＝没卡、不在停落名单、不在 225 页换包队的格；停落的、换包队的单列给数，不计入主数。225 页队按页（格号第一段）单列：
    那些页的格在账里没有 u，按 u 数会整个漏掉。汉书未上站册不在 book-text，不在这里。读不到换包队名单时 ghost_excluded=None＝『未排除』。"""
    if not bt:
        return
    from guji_manager import land_stop
    ghost = _ghost_pages()
    for ws in (ws_list or WS_ALL):
        files = sorted(glob.glob(f"{bt}/Book/*/*/*/{ws}/default/*.char.json"))
        if not files:
            continue
        total = main = held = ghost_n = with_card = 0
        by_vol = collections.Counter()
        bad_vols = []
        for f in files:
            stem = os.path.basename(f).split(".")[0]
            if not stem.isdigit():
                continue
            vol = int(stem)
            try:
                d = json.load(open(f))
                pages_ = d["pages"]
            except (OSError, ValueError, KeyError, TypeError):
                bad_vols.append(stem)          # 读不到的册单独报，不能当成 □（GM3 12-27 把写错路径的册数成了 □）
                continue
            blanks = []
            for pg in pages_:
                for col in pg["columns"]:
                    for c in col["cells"]:
                        if _is_blank(c.get("c")):
                            blanks.append(c)
            if not blanks:
                continue
            sp = book_spellings(stem)
            inl = "(" + ",".join("'" + x + "'" for x in sp) + ")"
            rows = q(f"select u, cell from pending_live where ws='{ws}' and vol in {inl} and state='open'")
            open_u = {int(r["u"]) for r in rows if r["u"] is not None}
            open_cell = {r["cell"] for r in rows}
            for c in blanks:
                total += 1
                a = c.get("a") or ""
                u = c.get("u")
                if (u is not None and int(u) in open_u) or a in open_cell:
                    with_card += 1
                    if BLANK_DUMP is not None:
                        BLANK_DUMP.append((ws, stem, u, a, "有卡"))
                    continue
                try:
                    page = int(a.split(":")[0])
                except ValueError:
                    page = None
                if ghost and page is not None and (ws, vol, page) in ghost:
                    ghost_n += 1
                    if BLANK_DUMP is not None:
                        BLANK_DUMP.append((ws, stem, u, a, "幽灵页"))
                    continue
                if land_stop.check(ws, vol, page, u):
                    held += 1
                    if BLANK_DUMP is not None:
                        BLANK_DUMP.append((ws, stem, u, a, "停落"))
                    continue
                main += 1
                if BLANK_DUMP is not None:
                    BLANK_DUMP.append((ws, stem, u, a, "主数"))
                by_vol[stem] += 1
        if not main_row:
            # 读者点不到的空字：停落名单格、换包队幽灵页上的格（没有卡也没有 u）；主数以 GM3 夜跑的 BLANK_NO_CARD_N 为准（12-28 下线我们这条）
            for nm, v in (("blank_held", held), ("blank_ghost", ghost_n if ghost is not None else None)):
                emit(nm, v, "cells", dim={"ws": ws, "blank_total": total}, n=total, total=total, warn=0,
                     query="书文是 □/〓/占位、没开卡、读者点不到的格数（停落名单／225 页换包队）；该降到 0，归 GM2")
            continue
        emit("blank_no_card", main, "cells",
             dim={"ws": ws, "blank_total": total, "with_open_card": with_card, "held_no_card": held,
                  "ghost_excluded": ghost_n if ghost is not None else None, "ghost_list": "loaded" if ghost is not None else "未排除", "unreadable_vols": bad_vols,
                  "top_vols": dict(by_vol.most_common(5))},
             n=total, total=total, warn=0, query="书文是 □/〓/占位却没有开着的待审卡的格数（册按数字比；停落和 225 页换包队单列不计入主数）")


def _pages_of(spec):
    out = set()
    for x in spec if isinstance(spec, list) else []:
        if isinstance(x, int):
            out.add(x)
        else:
            m = re.match(r"^(\d+)(?:-(\d+))?$", str(x))
            if m:
                out.update(range(int(m[1]), int(m[2] or m[1]) + 1))
    return out


def page_coverage(bt):
    """账有页而 book-text 无格：排除 page 0（compact 行）与册 yaml page_kinds 登记的 cover/roster/table/juanshou 页（SJ/WYG 12-22）。
    阈值：每册未登记缺页 ≥5 且 ≥ 同书中位数×3 才预警（空白页常态 1–4 页）；册不在 book-text 单独报。"""
    import statistics
    for ws in WS_ALL:
        pk = {}
        for r in q(f"select book, json_extract(doc,'$.page_kinds') pk from books where ws='{ws}'"):
            v = r["pk"]
            if v:
                try:
                    pk[r["book"]] = ast.literal_eval(v) if isinstance(v, str) else v
                except Exception:
                    pk[r["book"]] = {}
        led = collections.defaultdict(set)
        for r in q(f"select book, page from uid_ledger where ws='{ws}' group by book, page"):
            led[r["book"]].add(r["page"])
        miss, nofile = {}, []
        for b, pages in led.items():
            pages = {p for p in pages if p and p > 0}
            fs = (glob.glob(f"{bt}/Book/*/*/*/{ws}/default/{b}.char.json")
                  + (glob.glob(f"{bt}/Book/*/*/*/{ws}/default/{int(b):02d}.char.json")
                     + glob.glob(f"{bt}/Book/*/*/*/{ws}/default/{int(b):03d}.char.json") if b.isdigit() else []))
            if not fs:
                nofile.append(b)
                continue
            d = json.load(open(fs[0]))
            bp = {pg["page"] for pg in d["pages"] if any(c["cells"] for c in pg["columns"])}
            kinds = pk.get(b) or pk.get(b.zfill(2)) or {}
            ex = set()
            for k, v in kinds.items():
                if k in ("cover", "roster", "table", "juanshou", "blank", "sign"):
                    ex |= _pages_of(v)
            miss[b] = len(pages - bp - ex)
        if nofile:
            emit("vol_not_in_book_text", len(nofile), dim={"ws": ws, "vols": sorted(nofile)[:30]}, warn=1)
        if miss:
            med = statistics.median(miss.values())
            for b, n in miss.items():
                if n >= 5 and n >= med * 3:
                    emit("vol_unregistered_pages_without_cells", n, dim={"ws": ws, "vol": b, "ws_median": med}, warn=5,
                         query="uid_ledger pages − book-text 有格页 − page0 − page_kinds 登记页")


def strong_simplified(since, dict_path):
    """人裁（human/reader）里写了「强简体字」的格数（输入法带出简体的信号；字表＝CV4 simplified_strong.txt，12-17 审定）。
    只读；一个 ws 一次查询。阈值：自 since 起新增 ≥1 黄；侣、删刻本也见，只作线索。"""
    if not dict_path or not os.path.exists(dict_path):
        return
    strong = set()
    for l in open(dict_path, encoding="utf-8"):
        l = l.split("#")[0].strip()
        if l:
            strong |= set(l.replace(",", " ").split())
    inl = ",".join("'%s'" % c for c in sorted(c for c in strong if len(c) == 1))
    for ws in WS_ALL:
        rows = q("select count(distinct cell_key||u) n, sum(ts >= '%s') new from text_decision where ws='%s' "
                 "and level in ('human','reader') and value in (%s)" % (since, ws, inl))
        r = rows[0] if rows else {}
        emit("human_decision_strong_simplified", r.get("new") or 0, dim={"ws": ws}, n=r.get("n"), warn=1,
             query="text_decision human/reader value∈强简体字表，自 since 起新增条数（detail.total=全部累计）")


def _daily_due(name: str) -> bool:
    """一天一次的指标：今天（UTC）还没跑过就跑，并记下标记。标记目录 GM4_MONITOR_STATE（缺省 ~/.cache/gm4_monitor）。
    起因：12-23 void_human_exemplars 随每小时的监控一起跑，一天读上亿行（GM4／总管要各线降读量）。"""
    d = os.environ.get("GM4_MONITOR_STATE") or os.path.expanduser("~/.cache/gm4_monitor")
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, name + ".date")
    today = NOW.strftime("%Y-%m-%d")
    try:
        if open(f).read().strip() == today:
            return False
    except OSError:
        pass
    open(f, "w").write(today)
    return True


FAILED = []


def _step(fn, *args, **kw):
    """一项指标出错只报这一项失败，其余照出；失败记进 FAILED，main 最后以非 0 退出（总结果标红，不当成功）。"""
    try:
        return fn(*args, **kw)
    except Exception as e:  # noqa: BLE001      # 含 MonitorDeadline（总时限到了，后面各项都记成失败，不再读库）
        import traceback
        traceback.print_exc(file=sys.stderr)
        FAILED.append(f"{getattr(fn, '__name__', fn)}: {type(e).__name__}: {e}"[:200])
        try:
            emit("monitor_step_failed", 1, "steps", dim={"step": getattr(fn, "__name__", str(fn)), "error": f"{type(e).__name__}: {e}"[:160]},
                 n=1, total=1, warn=0, query="gm4_monitor 某一步抛错：只这一项失败，其余照出；整体退出码 1")
        except Exception:  # noqa: BLE001
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--book-text")
    ap.add_argument("--since", default="2026-12-08")
    ap.add_argument("--strong-dict", default=os.environ.get("GUJI_STRONG_SIMPLIFIED", "/home/user/open-guji/cv/config/dicts/simplified_strong.txt"), help="强简体字表（open-guji-cv config/dicts/simplified_strong.txt）；缺省不查")
    ap.add_argument("--daily", action="store_true", help="一天一次的指标（void_human_exemplars：读 u_void 事件加逐刻例回查，读量大）也跑；缺省按「今天跑过没有」的标记文件判，同一天只跑第一趟")
    ap.add_argument("--out", help="同时追加写到该 jsonl 文件（应为 ai-team domain/GM/GM4/metrics/YYYY-MM-DD.jsonl，scada 只读 metrics/）")
    ap.add_argument("--thresholds", help="把阈值表写到该文件（JSON）；阈值不放在指标行里")
    a = ap.parse_args()
    if a.out:
        OUT.append(open(a.out, "a", encoding="utf-8"))
    from guji_manager.datastore import archived        # 整本归档的书不出指标（用户 12-30）
    WS_ALL[:] = archived.keep_live(WS_ALL)
    BORROW_SOURCE_WS[:] = archived.keep_live(BORROW_SOURCE_WS)
    _step(ai_basis_remaining)
    _step(human_origin_remaining)
    _step(board_vs_live)
    _step(open_no_u)
    _step(reopen_on_human_cells)
    _step(reopen_blocked)
    _step(ghost_reopen_cards)
    _step(closed_without_decision, bt=a.book_text)
    _step(ref_guard_refusals)
    _step(recompute_health)
    _step(bench_stale)
    # 只在带 --daily 的那一趟（每日 11:07Z 全量档）跑；不靠标记文件——云端／Actions 每次新容器，标记留不下来（GM4 12-23）
    if a.daily:
        _step(write_registry_gate)
        _step(void_human_exemplars)
    _step(unlanded, a.since, a.book_text)
    if a.daily:
        _step(text_vs_latest_human, a.book_text)
        _step(superseded_orphans, a.book_text)
        _step(ballot_landed_no_event, a.book_text)
        _step(blank_no_card, a.book_text, main_row=False)
        # blank_no_card 主数（GM4L.BLANK_NO_CARD）12-28 下线：以 GM3 夜跑的 GM3L.BLANK_NO_CARD_* 为准（逐格对过：汉书差 2 格、其余书我多出的全是用户已判无字的格）；函数保留供对数
    _step(strong_simplified, a.since, a.strong_dict)
    if a.book_text:
        _step(page_coverage, a.book_text)
    if a.thresholds:
        json.dump(THR, open(a.thresholds, "w"), ensure_ascii=False, indent=1)
    if FAILED:
        print(f"⚠ gm4_monitor {len(FAILED)} 项失败：{FAILED}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
