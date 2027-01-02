"""gm3_metrics 每晚入口（只读）：按 seq 增量把各书 AI 放行事件拉到本机 → 调 gm3_metrics 出指标 → 写当天 jsonl。

- 取数：DecisionsClient.rows_page(level="ai")，按书一次一本、串行、页间停 1 秒；每书把 next_seq 记在 state/<ws>.seq，事件追加到 state/<ws>.jsonl
  （第二次起只拉新增）。不用 LIKE，不逐格查，不碰 pending_items。
- 出文件：<out-dir>/YYYY-MM-DD.jsonl（日期＝洛杉矶日期）。**不静默**：不管成败都写文件，第一行恒为
  FLEET.ALL.ALL.GM3L.RUN_STATUS（1＝全书成功，0＝有书失败，detail.failed 列书与原因；quality BAD 表示整次没出结果）；
  任何失败进程退出码 1。没出当天文件本身也是信号：scada 看 RUN_STATUS 的 ts 超过 26 小时就报。
- 只出不需要书仓的指标：放行字不在候选、刻形字对、AI_CONSUMED_NULL、（有 --void-archive 时）撤回率、基准年龄（--gates）。
  落地漏落（LAND_*）要 book-text 现字索引或 GM2 的 ai-gap，等 GM2 的落地索引生成器后接入（--ai-gap／--landed 透传）。
- 推送：本脚本不推 git；由执行机任务／CI 在跑完后把文件 commit 到 ai-team main（只 add 自己的文件，先 pull --rebase）。
"""
from __future__ import annotations

import argparse
import collections
import os
import json
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gm3_metrics as gm  # noqa: E402
import gm3_daily_checks as dc  # noqa: E402

DEFAULT_WS = ["988g25ri0x", "988g44mdch", "988g89tszv", "995ejelvk0", "99k3i35yww", "988mhdsvsz", "988g3f0wsu", "96mid1ogzk"]


def pull_ws(client, ws: str, state: Path, sleep_s: float = 1.0, max_pages: int = 200) -> tuple[int, int]:
    """增量拉一本书的 AI 事件，返回 (新增行数, 当前 next_seq)。"""
    seq_f, rows_f = state / f"{ws}.seq", state / f"{ws}.jsonl"
    seq = int(seq_f.read_text()) if seq_f.exists() else 0
    n = 0
    with rows_f.open("a", encoding="utf-8") as fo:
        for _ in range(max_pages):
            rows, nxt, more = client.rows_page(ws, since_seq=seq, level="ai")
            for r in rows:
                fo.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += len(rows)
            seq = max(seq, nxt)
            seq_f.write_text(str(seq))  # 每页落一次，中途断了下次接着拉
            if not more:
                break
            time.sleep(sleep_s)
        else:
            raise RuntimeError(f"{ws}: 超过 {max_pages} 页还有更多（停在 seq {seq}，下次接着拉）")
    return n, seq


def pull_human_all(client, ws: str, sleep_s: float = 1.0, max_pages: int = 200) -> list[dict]:
    """人裁行每次全量拉（人裁会被硬删，增量文件里会留着已删的行，守恒对账要的是「现在库里有什么」）。"""
    out, seq = [], 0
    for _ in range(max_pages):
        rows, nxt, more = client.rows_page(ws, since_seq=seq, level="human")
        out += rows
        seq = max(seq, nxt)
        if not more:
            return out
        time.sleep(sleep_s)
    raise RuntimeError(f"{ws}: 人裁行超过 {max_pages} 页")


def pull_void_rows(client, ws: str, books, sleep_s: float = 0.3) -> list[dict]:
    """撤销留档（decision_void_log）按册查；接口要给 id／void_batch／book／u 之一。"""
    out = []
    for b in sorted(books):
        out += (client.void_log(ws, book=b, limit=5000) or {}).get("rows", [])
        time.sleep(sleep_s)
    return out


def daily_checks(client, ws: str, state: Path, ts: str, a, ai_rows: list[dict]) -> list[dict]:
    """12-27 新增的每日只读对账：假人裁、（册,u）、人裁格守恒、溯源缺失、撤回率。任何一步出错抛出，由 run() 记进 failed。"""
    human = pull_human_all(client, ws, a.sleep)
    books = {str(r.get("book")) for r in ai_rows + human if r.get("book")}
    void_rows = pull_void_rows(client, ws, books)
    out = dc.fake_human(ws, human, ts)
    out += dc.u_integrity(ws, ai_rows + human, ts)
    cur = dc.human_cells(human)
    pf = state / f"{ws}.human_cells.json"
    prev = set(json.loads(pf.read_text(encoding="utf-8"))["cells"]) if pf.exists() else None
    out += dc.human_conservation(ws, cur, prev, dc.voided_human_cells(void_rows), ts)
    pf.write_text(json.dumps({"ts": ts, "cells": sorted(cur)}, ensure_ascii=False), encoding="utf-8")
    out += dc.prov_missing(ws, ai_rows, getattr(a, "prov_since", None), ts)
    out += gm.withdraw_rate(ws, ai_rows, dc.void_archive(void_rows), ts)
    return out


def due_only(ws: str, vols: dict) -> tuple[dict, int]:
    """只留「按现行规矩该落而没落」的漏（与 GM2 ``ops.ai_gap_daily`` 同口径）：现文本是空位（blank_*）；不是撤放行／暂不落批／错位；
    批已登进「已复核批」（没登的 AI 不许落，不算漏）；册不在暂缓册；不在停落名单（页、u）。其余不是漏落，从明细里剔掉（计数在 excluded）。
    不剔的话，换包暂停的书、AI 没复核的批会把 LAND_GAP_RATE 顶到 0.4 以上，是误报（12-27 干跑后汉书实测 858/2115）。"""
    from guji_manager.ai_hold import held_vols, is_reviewed
    from guji_manager.ops.ai_gap_daily import _stop
    stu, stp = _stop(ws)
    hv = held_vols(ws)
    out, dropped = {}, 0
    for v, o in vols.items():
        keep = []
        for g in o.get("gaps", []):
            page = str(g["cell_key"]).split(":")[1] if str(g["cell_key"]).count(":") >= 3 else ""
            vv = str(v).lstrip("0")
            ok = (v not in hv and str(g["why"]).startswith("blank_") and not str(g["why"]).endswith(("revoked", "held_batch", "pos_mismatch"))
                  and is_reviewed(ws, g["batch"]) and (vv, str(g["u"])) not in stu and (vv, page) not in stp)
            if ok:
                keep.append(g)
            else:
                dropped += 1
        out[v] = {**o, "gaps": keep}
    return out, dropped


def require_book_config(ws: str, state: Path) -> str:
    """把该书书配置拉到 land 子进程自己的数据目录（state/land-home）并确认码位表读得到；读不到抛 RuntimeError。"""
    cd = fetch_book_config(ws, state, "land-home")
    if not cd or not Path(cd).is_dir():
        raise RuntimeError(f"{ws}：书配置目录缺失（{cd}），码位表读不到，不继续算落地／用户裁定比对")
    if not any(Path(cd).glob("config/*.yaml")) and not any(Path(cd).glob("books/*.yaml")):     # 有的书（脉经）只有 books/*.yaml、没有 config/，码位表本来就空，这是正常的；一个 yaml 都没有才是没拉到
        raise RuntimeError(f"{ws}：书配置目录里一个 yaml 都没有（{cd}），没拉到，不继续算")
    return cd


def ai_blocked_rows(ws: str, ts: str, r: dict) -> list[dict]:
    """GM2 0.8.198「AI 缺省不改书文现字」的实际影响（总管 12-28）：书文是真字、现行 AI 放行字和它不同、无人裁（compare 的 diff_* 类，不含已撤／错位／暂不落批）＝被挡下的格。
    AI_OVERWRITE_BLOCKED_N＝被挡格数；AI_OVERWRITE_BLOCKED_NO_CARD_N＝其中同格没有开着的待审卡（应为 0：挡了就要挂卡，卡由 0.8.199 的 ai_ow_cards 开）。"""
    from guji_manager import land_web as LW
    cells = [(v, g) for v, o in (r.get("vols") or {}).items() for g in o.get("gaps", [])
             if str(g.get("why", "")).startswith("diff_") and not str(g["why"]).endswith(("revoked", "held_batch", "pos_mismatch"))]
    nocard = []
    if cells:
        db = LW._d1()
        cards = LW.open_cards(db, r.get("ws") or ws, [g["u"] for _, g in cells])
        nocard = [(v, g) for v, g in cells if (LW._vnorm(v), g["u"]) not in cards and (v, g["u"]) not in cards]
    by = collections.Counter(v for v, _ in cells)
    tot = max(sum(o.get("ai_cells", 0) for o in (r.get("vols") or {}).values()), 1)
    return [gm._row(ts, f"BOOK.{ws}.ALL.GM3L.AI_OVERWRITE_BLOCKED_N", len(cells), tot, "all", "count", {"by_vol": dict(by.most_common(30))}),
            gm._row(ts, f"BOOK.{ws}.ALL.GM3L.AI_OVERWRITE_BLOCKED_NO_CARD_N", len(nocard), tot, "all", "count",
                    {"cells": [[v, g["u"], g["cell_key"], g["ai"], g["text"]] for v, g in nocard[:100]]})]


def _pack_sig(ws: str, vol: str, state: Path, label: str | None) -> str | None:
    """现 main 包（label）里这册的页分类指纹：只下载这一册的包、只解 align_ref 到临时目录，算完删。读不到返回 None。需要产物库读权限（GUJI 数据令牌）。"""
    import shutil
    from guji_manager.datastore import packs as PK
    from guji_manager.ref_cover import counts_from_products, sig_of
    wsd = Path(state) / "ws" / ws
    wsd.mkdir(parents=True, exist_ok=True)
    (wsd / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
    tmp = Path(tempfile.mkdtemp(prefix="refcov-"))
    old = os.environ.get("GUJI_WORKSPACE")
    try:
        os.environ["GUJI_WORKSPACE"] = str(wsd)       # packs._ws_name() 按工作区目录的 .central.json 认工作区（只在这次调用里设）
        PK.fetch_products(vol, tmp, label=label, force=True, steps=["align_ref"])
        c = counts_from_products(tmp, vol)
        return sig_of(c) if c else None
    except BaseException as e:  # noqa: BLE001
        if isinstance(e, KeyboardInterrupt):
            raise
        return None
    finally:
        if old is None:
            os.environ.pop("GUJI_WORKSPACE", None)
        else:
            os.environ["GUJI_WORKSPACE"] = old
        shutil.rmtree(tmp, ignore_errors=True)


def ref_cover_rows(ts: str, today: str, state: Path | None = None, soon_days: int = 7, max_fetch: int = 12,
                   main_label=None, pack_sig=None) -> list[dict]:
    """参校覆盖登记（guji_manager/config/ref_coverage.json，指纹算法 ref_cover.py）按书四项（总管 12-28），不靠本机产物根：
    先读 R2 的 main 指针标签（便宜），和登记里 packs[册].label 一样＝同一个包，指纹必然一样；标签变了才下载那一册的包算指纹（每晚最多 max_fetch 册，
    超了的记验不了）。
    REF_COVER_EXPIRED_VOLS_N＝登记已过期的册数（过期＝登记里的册全部）；REF_COVER_SIG_MISMATCH_N＝换了包且指纹对不上的册数；
    REF_COVER_UNVERIFIABLE_N＝读不到 main 指针／包／对位数据的册数（单列，不并进对不上）；REF_COVER_EXPIRES_SOON_N＝离到期不足 7 天（1／0，detail 有天数）。
    前两项大于 0 告警：这些册整理本为空的格会从严，多出待审。"""
    from datetime import date
    if main_label is None:
        from guji_manager.datastore.packs import main_label as _ml
        main_label = _ml
    if pack_sig is None:
        pack_sig = lambda ws, vol, label: _pack_sig(ws, vol, state or Path(tempfile.gettempdir()), label)  # noqa: E731
    d = json.loads((Path(__import__("guji_manager").__file__).parent / "config" / "ref_coverage.json").read_text(encoding="utf-8"))
    td = date.fromisoformat(today)
    out, fetched = [], 0
    for book, ent in (d.get("books") or {}).items():
        packs = ent.get("packs") or {}
        exp = str(ent.get("expires") or "")
        days = (date.fromisoformat(exp) - td).days if exp else None
        expired = days is not None and days < 0
        mism, unver, changed = [], [], []
        if not expired:
            for vol, pk in packs.items():
                cur, pname = None, vol
                for cand in dict.fromkeys((vol, vol.zfill(2), vol.zfill(3))):       # 包按册名存，有的书是 001／01 写法，登记里是 1
                    try:
                        lab = main_label(cand, ws=book)
                    except BaseException as e:  # noqa: BLE001
                        if isinstance(e, KeyboardInterrupt):
                            raise
                        lab = None
                    if lab and cur is None:
                        cur, pname = lab, cand                      # 先找到的当候选
                    if lab and lab == pk.get("label"):
                        cur, pname = lab, cand                      # 登记标签正是某个包名现行的：对得上（全唐文 01–05 是旧空包，现行包是 001–005）
                        break
                if cur is None:
                    unver.append(vol)
                elif cur == pk.get("label"):
                    continue
                elif fetched >= max_fetch:
                    unver.append(vol)
                else:
                    fetched += 1
                    changed.append(vol)
                    sg = pack_sig(book, pname, cur)
                    if sg is None:
                        unver.append(vol)
                    elif sg != pk.get("sig"):
                        mism.append(vol)
        n = max(len(packs), 1)
        R = lambda m, v, dt=None: gm._row(ts, f"BOOK.{book}.ALL.GM3L.{m}", v, n, "all", "count", dt or {})  # noqa: E731
        out += [R("REF_COVER_EXPIRED_VOLS_N", len(packs) if expired else 0, {"expires": exp, "days_left": days}),
                (R("REF_COVER_SIG_MISMATCH_N", len(mism), {"vols": mism[:60], "label_changed_vols": changed[:60]})
                 if not (packs and not expired and len(unver) == len(packs))      # 一册都没验成（读不到 main 指针／包）：缺数，不报 0
                 else R("REF_COVER_SIG_MISMATCH_N", None, {"nodata": True, "why": "没有一册验成"}) | {"quality": "MISSING"}),
                R("REF_COVER_UNVERIFIABLE_N", len(unver), {"vols": unver[:60]}),
                R("REF_COVER_EXPIRES_SOON_N", 1 if (days is not None and 0 <= days < soon_days) else 0, {"expires": exp, "days_left": days})]
    return out


def ref_pack_content_rows(ts: str, today: str, run=None, force: bool = False) -> list[dict]:
    """参校登记内容自检（GM4 12-28 同意每周一次；写登记前必查、每晚只核标签）：登记的包要有识别结果，登记页要有对位字（ref_cover_selfcheck）。
    只在洛杉矶周一出行（force 可强制）；REF_PACK_CONTENT_PROBLEMS_N＝问题数，大于 0 告警。其余日子不出行。"""
    from datetime import date
    if not force and date.fromisoformat(today).weekday() != 0:
        return []
    if run is None:
        from guji_manager.ref_cover_selfcheck import run as run
    return [gm._row(ts, f"BOOK.{book}.ALL.GM3L.REF_PACK_CONTENT_PROBLEMS_N", len(probs), max(len(probs), 1), "all", "count", {"problems": probs[:20]})
            for book, probs in run().items()]


def ref_state_rows(ts: str, state_of=None) -> list[dict]:
    """参校登记按包指纹判（0.8.206）每本书的运行时状态册数：ok＝指针带摘要且对得上（按页认），old＝0.8.206 之前标的旧指针（按标签核），
    strict＝从严（新指针没摘要、manifest 缺／摘要对不上、读不出），UNCHECKED＝读不到 main 指针（重试后仍失败，不静默）。
    REF_STATE_STRICT_VOLS、REF_STATE_UNCHECKED_VOLS 大于 0 告警；old 册数随新标 main 下降（两周后删标签路径看它归零）。"""
    from guji_manager import collect as C
    if state_of is None:
        state_of = C._ref_state
    d = json.loads((Path(__import__("guji_manager").__file__).parent / "config" / "ref_coverage.json").read_text(encoding="utf-8"))
    out = []
    for book, ent in (d.get("books") or {}).items():
        cnt = collections.Counter()
        un = []
        for vol in ent.get("packs") or {}:
            n0 = C.UNCHECKED["n"]
            st = state_of(book, vol)[0]
            if C.UNCHECKED["n"] > n0:
                un.append(vol)
            cnt[st] += 1
        n = max(len(ent.get("packs") or {}), 1)
        R = lambda m, v, dt=None: gm._row(ts, f"BOOK.{book}.ALL.GM3L.{m}", v, n, "all", "count", dt or {})  # noqa: E731
        out += [R("REF_STATE_OK_VOLS", cnt["ok"]), R("REF_STATE_OLD_VOLS", cnt["old"]),
                R("REF_STATE_STRICT_VOLS", cnt["strict"] - len(un)), R("REF_STATE_UNCHECKED_VOLS", len(un), {"vols": un[:60]})]
    return out


def no_ref_seg_rows(ws: str, ts: str, state: Path) -> list[dict]:
    """无参校段从严（manager 0eac87b5 起）的实际拦格数：ctx_ruling 事件 payload 的 gate_code="no_ref_seg"（gate 原因以「[no_ref_seg] 」开头）。
    按格取最新一条带 ctx_ruling 载荷的事件：有 gate_code＝被拦；有 gate 字段但没 gate_code＝没被它拦；连 gate 字段都没有的旧事件＝未知（不算 0）。
    NO_REF_SEG_GATED_N＝被拦格数；_NO_CARD_N＝其中同格没有开着的待审卡（应为 0）；_UNKNOWN_N＝旧事件格数（口径不可知）。"""
    from guji_manager import land_web as LW
    f = Path(state) / f"{ws}.jsonl"
    latest: dict = {}
    for ln in f.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        r = json.loads(ln)
        e = gm._extra(r)
        pl = e if ("gate" in e or "gate_code" in e or "admit_ok" in e) else (((e.get("_ev") or {}).get("p")) or {})
        if not (isinstance(pl, dict) and (pl.get("group") or "gate" in pl or "admit_ok" in pl or "gate_code" in pl)):
            continue
        k = (str(r.get("book") or "").lstrip("0"), r.get("u"))
        if r.get("u") is None:
            continue
        if k not in latest or str(r.get("ts", "")) > str(latest[k][0]):
            latest[k] = (r.get("ts", ""), pl)
    gated = [k for k, (_, pl) in latest.items() if pl.get("gate_code") == "no_ref_seg" or str(pl.get("gate") or "").startswith("[no_ref_seg]")]
    unknown = sum(1 for _, (_, pl) in latest.items() if "gate" not in pl and "gate_code" not in pl)
    nocard = []
    if gated:
        db = LW._d1()
        wsid = LW.ws_of(db, ws)
        cards = LW.open_cards(db, wsid, [u for _, u in gated])
        nocard = [k for k in gated if k not in cards and (LW._vnorm(k[0]), k[1]) not in cards]
    tot = max(len(latest), 1)
    R = lambda m, v, d=None: gm._row(ts, f"BOOK.{ws}.ALL.GM3L.{m}", v, tot, "all", "count", d or {})
    return [R("NO_REF_SEG_GATED_N", len(gated), {"by_vol": dict(collections.Counter(k[0] for k in gated).most_common(30))}),
            R("NO_REF_SEG_NO_CARD_N", len(nocard), {"cells": [[k[0], k[1]] for k in nocard[:100]]}),
            R("NO_REF_SEG_UNKNOWN_N", unknown, {"note": "旧事件没有 gate 字段，口径不可知，不算 0"})]


def land_rows_one(a, ws: str, ts: str, now: datetime, root: Path) -> list[dict]:
    """一本书的落地缺口／待落滞留＋用户裁定被盖（在子进程里跑，跑完进程退出、内存归还）。"""
    from guji_manager.decision_ai_gap import compare
    # 落地比对要读书的码位表（config/codepoints.yaml、book_defaults、册 yaml），子进程用自己的 land-home：先拉进去；
    # 读不到就报错进 failed，不能当「0 条码位」继续算（12-27 Ops 重跑：全唐文 USER_RULING_OVERRIDDEN_N 78 条多是 戶/戸 码位假报）
    cfg = require_book_config(ws, Path(a.state_dir))
    no_books = not any(Path(cfg).glob("books/*.yaml"))        # 册 yaml 没拉到：码位表缺各册那层，用户裁定被盖的比对会把 戶/戸 这类当成被改（12-27 全唐文 75 条假报）
    r = compare(ws, root=root, book_text_url=getattr(a, "book_text_url", None))
    blocked = ai_blocked_rows(ws, ts, r)
    try:
        blocked += no_ref_seg_rows(ws, ts, Path(a.state_dir))
    except BaseException as e:  # noqa: BLE001
        if isinstance(e, KeyboardInterrupt):
            raise
        blocked.append(gm._row(ts, f"BOOK.{ws}.ALL.GM3L.NO_REF_SEG_GATED_N", None, 0, "all", "count", {"nodata": True, "error": f"{type(e).__name__}: {e}"[:200]}) | {"quality": "MISSING"})
    r["vols"], r["excluded"] = due_only(r.get("ws") or ws, r.get("vols") or {})
    hold_file = getattr(a, "hold_file", None)
    pats = gm.load_hold_file(hold_file) if hold_file else []
    out = gm.ai_gap_adapter({r.get("ws") or ws: r}, ts, now, hold_batches=pats) + blocked
    del r
    try:
        out += user_ruling_rows(ws, ts, root, getattr(a, "book_text_url", None), cfg)
        if no_books:
            out[-3]["detail"]["books_missing"] = True      # 册 yaml 没拉到：只有 config/ 的码位表，个别册的专用码位可能缺，数仅供参考
    except BaseException as e:  # noqa: BLE001
        if isinstance(e, KeyboardInterrupt):
            raise
        out.append(gm._row(ts, f"BOOK.{ws}.ALL.GM3L.USER_RULING_OVERRIDDEN_N", None, 0, "all", "count", {"nodata": True, "error": f"{type(e).__name__}: {e}"[:200]}) | {"quality": "MISSING"})
    try:
        out += mixed_noreading_rows(ws, ts, getattr(a, "state_dir", None))
    except BaseException as e:  # noqa: BLE001
        if isinstance(e, KeyboardInterrupt):
            raise
        out.append(gm._row(ts, f"BOOK.{ws}.ALL.GM3L.USER_MIXED_NO_READING_N", None, 0, "all", "count", {"nodata": True, "error": f"{type(e).__name__}: {e}"[:200]}) | {"quality": "MISSING"})
    try:
        out += user_nochar_rows(ws, ts, root, getattr(a, "book_text_url", None), getattr(a, "state_dir", None))
    except BaseException as e:  # noqa: BLE001
        if isinstance(e, KeyboardInterrupt):
            raise
        out.append(gm._row(ts, f"BOOK.{ws}.ALL.GM3L.USER_NOCHAR_TEXT_HAS_CHAR_N", None, 0, "all", "count", {"nodata": True, "error": f"{type(e).__name__}: {e}"[:200]}) | {"quality": "MISSING"})
    try:
        out += blank_no_card_rows(ws, ts, root, getattr(a, "book_text_url", None), getattr(a, "state_dir", None), _ghost_tsv(a))
    except BaseException as e:  # noqa: BLE001
        if isinstance(e, KeyboardInterrupt):
            raise
        out.append(gm._row(ts, f"BOOK.{ws}.ALL.GM3L.BLANK_NO_CARD_N", None, 0, "all", "count", {"nodata": True, "error": f"{type(e).__name__}: {e}"[:200]}) | {"quality": "MISSING"})
    return out


BLANK = ("□", "〓", "▣")


def _ghost_tsv(a) -> str | None:
    """幽灵页名单在 ai-team 的位置：从 --out-dir（ai-team/domain/GM/GM3/metrics）往上推。"""
    try:
        t = Path(a.out_dir).resolve().parents[3] / "domain/GM/GM2/幽灵格-账里没有该u-1227/按页归属表.tsv"
        return str(t) if t.exists() else None
    except (AttributeError, IndexError):
        return None


def _ghost_pages_of(tsv: str | None):
    """复用 tools/gm4_monitor.py 的 _ghost_pages()（GM4 的读法，不另写）；tsv 给了就改它的固定读口（执行机上 ai-team 克隆的位置不同）。读不到 None。"""
    import importlib.util
    try:
        sp = importlib.util.spec_from_file_location("gm4_monitor_x", Path(__file__).resolve().parents[1] / "gm4_monitor.py")
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        if tsv:
            m.GHOST_PAGES_TSV = tsv
        return m._ghost_pages()
    except BaseException as e:  # noqa: BLE001
        if isinstance(e, KeyboardInterrupt):
            raise
        return None


def blank_no_card_rows(ws: str, ts: str, root: Path, book_text_url=None, state: Path | None = None, ghost_tsv: str | None = None, dump: Path | None = None) -> list[dict]:
    """书文是 □、没有开着的待审卡、也没有「认不出」类人裁的格（GM2 书文空位缺卡统计-1227；总管 12-27 改口径）。
    缺字标记 lacuna 是 v0.1 程序打的、不是人确认的，所以不再靠它排除；只排除有用户／读者的无字裁定（figure／unrec／damaged）的格。
    人裁了字但书文还是 □ 的格要算（落字缺口，不是缺卡，但同样静默）。
    幽灵格（u 不在现行账里，等整册换包）单列 BLANK_NO_CARD_GHOST_N，不进下面各数。拆两类：ai_has＝AI 有单字判断没落；ai_none＝其余（AI 没字；含人裁了字书文仍 □ 的）。
    输出：BLANK_NO_CARD_N（存量，不告警）、_AI_HAS_N／_AI_NONE_N、BLANK_NO_CARD_NEW_N（比上次多出的格，应为 0，告警看它）。
    上次的格集存 state/<ws>.blank_nocard.json。"""
    from guji_manager import land_web as LW, decision_ai_gap as G
    from guji_manager.decision_consume import Book
    from guji_manager.decisions_client import DecisionsClient
    db = LW._d1()
    wsid = LW.ws_of(db, ws)
    bk = Book(ws, wsid, db, root, book_text_url)
    blanks, pages, addrs = {}, {}, {}
    for v in bk.names:
        s_ = bk.stems.get(v)
        f = bk.wt / LW.bt_dir(ws) / f"{s_}.char.json" if s_ else None
        if not f or not f.exists():
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        us = [c["u"] for pg in d.get("pages", []) for col in pg.get("columns", []) for c in col.get("cells", [])
              if c.get("c") in BLANK and c.get("u") is not None]
        if us:
            blanks[v] = us
            for pg in d.get("pages", []):
                for col in pg.get("columns", []):
                    for c in col.get("cells", []):
                        if c.get("c") in BLANK and c.get("u") is not None:
                            pages[(v, c["u"])] = str(pg.get("page"))
                            addrs[(v, c["u"])] = c.get("a")
    tot = sum(len(x) for x in blanks.values())
    miss: dict[str, list] = {}
    ghost_page: dict[str, list] = {}     # GM2 幽灵页（换包队，按页）里的格：GHOST_PAGE_N；和下面按 u 的幽灵格（GHOST_N）不是一回事
    held: dict[str, list] = {}           # 停落名单（页、u）里的格：本来就暂不处理，单列 BLANK_NO_CARD_HELD_N，不进「该处理」
    ghost: dict[str, list] = {}          # 幽灵格：书文有这个 u、现行字格账里没有（等 WYG 整册换包，不算「该处理」；换包后自己归零）
    cls = {"ai_has": 0, "ai_none": 0, "other": 0}
    await_reseg: dict[str, list] = {}    # 用户判切分错、等重切的格（ZM 12-28）：BLANK_AWAIT_RESEG_N
    if blanks:
        dc = DecisionsClient()
        nk = tuple(G.NOCHAR_KINDS) + ("not_a_char", "nochar_ack")      # 用户判「非字」「无字确认」也是已判（ZM 12-28）
        nochar = {(G._vol_of(r.get("book"), bk.names), int(r["u"])) for r in G._pull(dc, wsid, "human", nk) + G._pull(dc, wsid, "reader", nk)
                  if G.RV.human_like(r)}
        reseg = {(G._vol_of(r.get("book"), bk.names), int(r["u"])) for r in G._pull(dc, wsid, "human", ("seg_defect",)) + G._pull(dc, wsid, "reader", ("seg_defect",))
                 if G.RV.human_like(r)} - nochar
        aiv = {}
        for r in sorted(G._pull(dc, wsid, "ai"), key=lambda x: str(x.get("ts"))):
            if r.get("value"):
                aiv[(G._vol_of(r.get("book"), bk.names), int(r["u"]))] = r["value"]
        cards = LW.open_cards(db, wsid, [u for x in blanks.values() for u in x])
        try:
            from guji_manager import land_stop            # 停落名单（页、u、换图待核、几何），同 GM4 的读法
            stop_check = land_stop.check
        except BaseException:  # noqa: BLE001
            stop_check = lambda *x: False  # noqa: E731
        ghost_pages = _ghost_pages_of(ghost_tsv)          # GM2 的幽灵页（换包队）名单，读法复用 gm4_monitor._ghost_pages()
        live = LW.ledger_cells(db, wsid, list(blanks))        # 现行账里的 u；读不到账的册不进结果（不判幽灵）
        for v, us in blanks.items():
            for u in us:
                if (v, u) in nochar or (LW._vnorm(v), u) in cards or (v, u) in cards:
                    continue
                if (v, u) in reseg:        # 用户点了「切分错」：等重切，不算无卡也不算完成，单列
                    await_reseg.setdefault(v, []).append(u)
                    continue
                if v in live and u not in live[v]:
                    ghost.setdefault(v, []).append(u)
                    continue
                try:
                    pg_i = int(str(pages.get((v, u), "")))
                except ValueError:
                    pg_i = None
                if ghost_pages and pg_i is not None and (wsid, int(str(v).lstrip("0") or 0), pg_i) in ghost_pages:
                    ghost_page.setdefault(v, []).append(u)
                    continue
                if stop_check(wsid, int(str(v).lstrip("0") or 0), pg_i, u):
                    held.setdefault(v, []).append(u)
                    continue
                miss.setdefault(v, []).append(u)
                cls["ai_has" if (v, u) in aiv else "ai_none"] += 1
    # 按 u 没卡、但同一格址开着一张卡（卡挂在旧 u 上，卡 u 过期）：单列 CARD_STALE_U_N，不进主数，给 GM2 修卡用（GM2 12-28）
    stale: dict[str, list] = {}
    if miss:
        for v, us in list(miss.items()):
            want = {LW._cell_norm(addrs.get((v, u)) or ""): u for u in us if addrs.get((v, u))}
            found = set()
            for ch in LW.chunks(sorted(want), 400):
                for r_ in LW.q(db, "SELECT vol, cell FROM pending_live WHERE ws = ? AND state = 'open' AND cell IN (SELECT value FROM json_each(?))", [wsid, json.dumps(ch)]):
                    if LW._vnorm(r_["vol"]) == LW._vnorm(v):
                        found.add(LW._cell_norm(r_["cell"]))
            hit = [u for k, u in want.items() if k in found]
            if hit:
                stale[v] = hit
                miss[v] = [u for u in us if u not in set(hit)]
        miss = {v: x for v, x in miss.items() if x}
        cls = {"ai_has": sum(1 for v, us in miss.items() for u in us if (v, u) in aiv), "ai_none": 0, "other": 0}
        cls["ai_none"] = sum(len(x) for x in miss.values()) - cls["ai_has"]
    if dump is not None:       # 逐格清单（交书线开卡前去重用）：类、册、u、格号、AI 现行字
        Path(dump).mkdir(parents=True, exist_ok=True)
        with open(Path(dump) / f"{ws}.tsv", "w", encoding="utf-8") as f:
            f.write("类\t册\tu\t格号\tAI现行字\n")
            for v, us in sorted(miss.items()):
                for u in us:
                    f.write(f"{'AI有字' if (v, u) in aiv else 'AI没字'}\t{v}\t{u}\t{addrs.get((v, u))}\t{aiv.get((v, u), '')}\n")
    n = sum(len(x) for x in miss.values())
    cur = sorted(f"{v}:{u}" for v, x in miss.items() for u in x)
    new, base = 0, False
    if state is not None:
        pf = Path(state) / f"{ws}.blank_nocard.json"
        base = not pf.exists()       # 第一次（没有上次格集）当基线：新增记缺数（detail.baseline），不报 0
        if pf.exists():
            try:
                new = len(set(cur) - set(json.loads(pf.read_text(encoding="utf-8"))))
            except ValueError:
                pass
        pf.write_text(json.dumps(cur), encoding="utf-8")
    det = {"by_vol": {v: len(x) for v, x in miss.items()}, "blank_total": tot}
    gn = sum(len(x) for x in ghost.values())
    R = lambda m, val, d=None: gm._row(ts, f"BOOK.{ws}.ALL.GM3L.{m}", val, max(tot, 1), "all", "count", d or {})
    return [R("BLANK_NO_CARD_N", n, det), R("BLANK_NO_CARD_AI_HAS_N", cls["ai_has"]), R("BLANK_NO_CARD_AI_NONE_N", cls["ai_none"]),
            R("BLANK_NO_CARD_STALE_U_N", sum(len(x) for x in stale.values()), {"by_vol": {v: len(x) for v, x in stale.items()}, "u_sample": {v: x[:20] for v, x in list(stale.items())[:10]}, "note": "同一格址开着的卡挂在旧 u 上"}),
            R("BLANK_NO_CARD_GHOST_PAGE_N", sum(len(x) for x in ghost_page.values()), {"by_vol": {v: len(x) for v, x in ghost_page.items()}, "list": "loaded" if _ghost_pages_of(ghost_tsv) is not None else "未排除"}),
            R("BLANK_NO_CARD_HELD_N", sum(len(x) for x in held.values()), {"by_vol": {v: len(x) for v, x in held.items()}, "note": "停落名单里的格；换包队＝GHOST_N"}),
            R("BLANK_AWAIT_RESEG_N", sum(len(x) for x in await_reseg.values()), {"by_vol": {v: len(x) for v, x in await_reseg.items()}, "note": "用户判切分错、等重切；不算无卡也不算完成"}),
            R("BLANK_NO_CARD_GHOST_N", gn, {"by_vol": {v: len(x) for v, x in ghost.items()}}),
            (R("BLANK_NO_CARD_NEW_N", new, {"u_sample": {v: x[:20] for v, x in list(miss.items())[:10]}}) if not base
             else R("BLANK_NO_CARD_NEW_N", None, {"baseline": True}) | {"quality": "MISSING"})]


def swap_pending_rows(ws: str, ts: str, query=None) -> list[dict]:
    """换包前后待审卡数核对（GM2 manager 0.8.200：progress_metric section=review，key=swap_pending_before／after，每册只留最近一次换包）。
    「缺」（value 空、value_text=缺）不当 0。SWAP_PENDING_DROP_VOLS_N＝后<前的册数（换包后待审卡变少，要看是不是被误关；应为 0，告警）；
    SWAP_PENDING_MISSING_N＝前或后记缺的册数（单列）；detail 列各册前／后数。只覆盖 guji swap 这条路。没有任何换包记录＝缺数，不报 0。"""
    if query is None:
        from guji_manager.char_track import _http_query as query
    rows = query("SELECT vol, key, value, value_text FROM progress_metric WHERE book_id = ? AND section = 'review' "
                 "AND key IN ('swap_pending_before', 'swap_pending_after')", [ws])
    by: dict = {}
    for vol, key, val, vt in rows:
        by.setdefault(str(vol), {})[key.rsplit("_", 1)[1]] = None if (val is None or vt == "缺") else int(val)
    if not by:
        return [gm._row(ts, f"BOOK.{ws}.ALL.GM3L.SWAP_PENDING_DROP_VOLS_N", None, 0, "all", "count", {"nodata": True, "why": "没有换包前后待审数记录"}) | {"quality": "MISSING"}]
    drop = {v: (d["before"], d["after"]) for v, d in by.items() if d.get("before") is not None and d.get("after") is not None and d["after"] < d["before"]}
    miss = [v for v, d in by.items() if d.get("before") is None or d.get("after") is None]
    tot = len(by)
    return [gm._row(ts, f"BOOK.{ws}.ALL.GM3L.SWAP_PENDING_DROP_VOLS_N", len(drop), tot, "all", "count",
                    {"vols": {v: {"before": b, "after": a} for v, (b, a) in sorted(drop.items())[:60]}, "all_vols": tot}),
            gm._row(ts, f"BOOK.{ws}.ALL.GM3L.SWAP_PENDING_MISSING_N", len(miss), tot, "all", "count", {"vols": sorted(miss)[:60]})]


def ai_ow_held_rows(ts: str, ws_list=None) -> list[dict]:
    """AI_OW_HELD_N：pending_live 里 src=script:ai-ow-held 且 state=open 的卡数（AI 改现字被挡、已开复审卡；GM2 manager 0.8.199 起开卡）。"""
    from guji_manager import land_web as LW
    db = LW._d1()
    out = []
    for ws in ws_list or PENDING_WS:
        n = LW.q(db, "SELECT count(*) AS n FROM pending_live WHERE ws = ? AND state = 'open' AND src = 'script:ai-ow-held'", [ws])[0]["n"]
        out.append(gm._row(ts, f"BOOK.{ws}.ALL.GM3L.AI_OW_HELD_N", int(n), max(int(n), 1), "all", "count", {}))
    return out


def cv_version_check() -> dict:
    """装的 open-guji-cv 和 manager 的 CV_PIN（.github/workflows/test.yml）是否一致；读不到就如实写 None，不当一致（Ops 12-28）。"""
    import re
    out = {"installed": None, "pin": None, "match": None}
    try:
        from importlib.metadata import version
        out["installed"] = version("open-guji-cv")
    except Exception:  # noqa: BLE001
        pass
    try:
        t = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
        m = re.search(r"CV_PIN:\s*v?([0-9.]+)", t)
        out["pin"] = m.group(1) if m else None
    except Exception:  # noqa: BLE001
        pass
    if out["installed"] and out["pin"]:
        out["match"] = out["installed"] == out["pin"]
    return out


def auto_ws(root: Path | None = None) -> list[str]:
    """在库书清单（GM4 12-28：书单不写死，新书自动进）：固定八本＋朱楓林集，再加中心库工作区里 book-text 已有 char.json 的书。
    查不动就只用固定的，不让夜跑因此停。"""
    out = list(DEFAULT_WS) + ["98y6h42f41"]
    try:
        from guji_manager import land_web as LW
        from guji_manager.decision_consume import Book
        db = LW._d1()
        for r in LW.q(db, "SELECT ws FROM workspaces ORDER BY ws", []):
            w = r["ws"]
            if w in out or not LW.book_names(db, w):
                continue
            try:
                if Book(w, w, db, root or Path.home() / "land-web", None).files:
                    out.append(w)
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    return out


PENDING_WS = DEFAULT_WS + ["98y6h42f41"]      # 朱楓林集不在夜跑八本里，待审无原因这条也数它（GM2 12-27 要求）


def pending_no_reason_rows(ts: str, ws_list=None) -> list[dict]:
    """PENDING_NO_REASON_N（应为 0）：pending_live 里 state=open、原因（raw.doc.pending_reason）为空或 unknown 的条数（复审卡也算，GM2 口径），按书；detail 按册分布＋前 20 条 item_id。
    读小表 pending_live（按 ws 主键前缀），一本一次；包层面（出包时）要按 manager review.reasons 反推后再数，不在这里。"""
    from guji_manager import land_web as LW
    db = LW._d1()
    out = []
    for ws in ws_list or PENDING_WS:
        rs = LW.q(db, "SELECT vol, item_id FROM pending_live WHERE ws = ? AND state = 'open' "
                      "AND (reason IS NULL OR reason = '' OR reason = 'unknown')", [ws])
        by = collections.Counter(str(r["vol"]) for r in rs)
        tot = LW.q(db, "SELECT count(*) AS n FROM pending_live WHERE ws = ? AND state = 'open'", [ws])[0]["n"]
        out.append(gm._row(ts, f"BOOK.{ws}.ALL.GM3L.PENDING_NO_REASON_N", len(rs), max(int(tot), 1), "all", "count",
                           {"by_vol": dict(by.most_common(20)), "item_ids": [r["item_id"] for r in rs[:20]], "open_total": tot}))
    return out


def land_child_main(a) -> int:
    """子进程入口：--land-child WS --child-out FILE。写 jsonl，最后一行 {"_peak_mb": …}。"""
    import resource
    now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else datetime.now(timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    root = Path(getattr(a, "land_root", None) or Path.home() / "land-web")
    rows = land_rows_one(a, a.land_child, ts, now, root)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    with open(a.child_out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        f.write(json.dumps({"_peak_mb": peak}) + "\n")
    return 0


def _land_missing_row(ws: str, ts: str, why: str) -> dict:
    """落地缺口子进程超时／被杀：落一行「没测到」（quality=MISSING、值空），看板不能把没数当 0 或正常（12-28 全唐文／史記／殿本超时）。"""
    return gm._row(ts, f"BOOK.{ws}.ALL.GM3L.LAND_GAP_RATE", None, 0, "all", "ratio", {"nodata": True, "why": why}) | {"quality": "MISSING"}


def land_rows(a, ts: str, now: datetime, failed: dict | None = None, timeout_s: int = 2400) -> list[dict]:
    """落地缺口／待落滞留／暂缓年龄／用户裁定被盖：每本书开一个子进程（12-27：一进程跑八本峰值 1.7G，执行机总共 7.7G、:37 还有 5G 的渲染，被杀的先是夜跑）。
    某本书子进程失败或被杀只记进 failed["<ws>:land"]（RUN_STATUS 如实写），不影响别的书；峰值内存记进 detail。"""
    import subprocess
    failed = failed if failed is not None else {}
    out, peaks = [], {}
    for ws in a.ws:
        with tempfile.TemporaryDirectory() as td:
            of = Path(td) / "o.jsonl"
            argv = [sys.executable, str(Path(__file__).resolve()), "--land-child", ws, "--child-out", str(of), "--now", ts,
                    "--state-dir", str(a.state_dir), "--out-dir", str(a.out_dir)]
            for k in ("land_root", "book_text_url", "hold_file"):
                if getattr(a, k, None):
                    argv += ["--" + k.replace("_", "-"), str(getattr(a, k))]
            env = {**os.environ, "GUJI_DATA_HOME": str(Path(a.state_dir) / "land-home")}   # compare→land_web.skeleton() 会把 <data>/.central-state.json 的 base 清空：别写到拉书配置用的 data-home（12-27 16:43Z 次日 db pull 全判「改了没推」）
            try:
                cp = subprocess.run(argv, capture_output=True, text=True, timeout=timeout_s, env=env)
            except subprocess.TimeoutExpired:
                failed[f"{ws}:land"] = f"超时 {timeout_s}s"
                out.append(_land_missing_row(ws, ts, failed[f"{ws}:land"]))
                continue
            if cp.returncode != 0:
                why = f"被信号 {-cp.returncode} 杀（多半内存）" if cp.returncode < 0 else f"退出码 {cp.returncode}"
                failed[f"{ws}:land"] = (why + "：" + (cp.stderr or "").strip().splitlines()[-1:][0] if (cp.stderr or "").strip() else why)[:300]
                out.append(_land_missing_row(ws, ts, failed[f"{ws}:land"]))
                continue
            for ln in of.read_text(encoding="utf-8").splitlines():
                if not ln.strip():
                    continue
                r = json.loads(ln)
                if "_peak_mb" in r:
                    peaks[ws] = r["_peak_mb"]
                else:
                    out.append(r)
    hold_file = getattr(a, "hold_file", None)
    pats = gm.load_hold_file(hold_file) if hold_file else []
    if pats:
        import re
        m = re.search(r"^#\s*since:\s*(\d{4}-\d{2}-\d{2})", Path(hold_file).read_text(encoding="utf-8"), re.M)
        since = getattr(a, "hold_since", None) or (m.group(1) if m else "2026-12-21")
        out += gm.hold_age(since, now, ts)
    out.append(gm._row(ts, "FLEET.ALL.ALL.GM3L.LAND_CHILD_PEAK_MB", max(peaks.values()) if peaks else None, len(peaks), "day", "count", {"by_ws": peaks}))
    return out


def user_ruling_known(ws: str) -> dict:
    """账校准登记表里 机制=user_ruling_known、该书、未到期的豁免行（覆盖对象＝「册:u」逗号分隔）→ {(册, u): 原因}。例外登记只留这一张表（GM4）；到期后不再豁免，回到计数。"""
    out = {}
    try:
        from guji_manager import account_registry as AR
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        for d in AR.mechanisms():
            if d.get("机制") != "user_ruling_known" or d.get("ws") != ws or (d.get("到期") or "9999") < today:
                continue
            for it in d.get("覆盖对象", "").split(","):
                v, _, u = it.strip().partition(":")
                if v and u:
                    # 「册:u:人裁字>书文字」＝书线已核这一对（12-28 GM2）：人裁字或书文字变了就不再豁免，重新报；不带「>」的照旧整格豁免
                    u, _, pair = u.partition(":")
                    out[(v.lstrip("0"), u, pair) if pair else (v.lstrip("0"), u)] = f'{d.get("键")} {d.get("原因", "")[:40]}'
    except Exception:  # noqa: BLE001 —— 表读不出就一条也不豁免（更严）
        pass
    return out


def reading_same(rows: list[dict], text: str) -> bool:
    """旧控制台给己已巳记两栏：extra.shape 是刻形、extra.reading 是文意字（ZM 12-27）。刻形是己已巳而 reading 有值时拿 reading 比；该格任一人裁行的 reading 等于书文就算一致。"""
    for x in rows:
        ex = dc._extra(x)
        if ex.get("reading") and str(ex["reading"]) == str(text):
            return True
    return False


MIXED_GROUPS_FALLBACK = ("己已巳", "日曰", "千干", "戍戌")      # 只在读不到登记表时兜底（12-28 之前写死的五组去掉未末：它是 partial，不是 mixed）


def mixed_sets(ws: str | None = None, with_partial: bool = True) -> list[frozenset]:
    """混用字组：和放行闸同一个入口（cand_gate.mixed_groups，带书，含书级组如殿本士土、按书覆盖）；读不到才用兜底。
    字都折叠繁简后比（和闸一致）。用户人裁 value 是刻形，extra.reading 才是文意，书文写文意字。"""
    from guji_manager import cand_gate as CG
    try:
        gs = [frozenset(g) for g in CG.mixed_groups(ws)]
    except Exception:  # noqa: BLE001
        gs = []
    gs = gs or [frozenset(CG._fold(c) for c in g) for g in MIXED_GROUPS_FALLBACK]
    return gs + (partial_sets(ws) if with_partial else [])


def partial_sets(ws: str | None = None) -> list[frozenset]:
    """部分混用字组（wenyi_kind=partial：全局的未末；按书覆盖成 partial 的，如全唐文日曰）：刻形和文意都不能单凭，
    用户点选没有 reading 时同样判不了，所以和混用字组一起算「判不了」（登记表读不到就空）。"""
    from guji_manager import cand_gate as CG
    try:
        import importlib
        from guji_manager import _cv
        bn = importlib.import_module("guji_manager.collect").WENYI_BOOK_NAMES.get(ws, ws) if ws else ""
        doc = json.loads((Path(_cv.near_registry_mod.REPO) / "config" / "near_groups" / "wenyi.json").read_text(encoding="utf-8"))
        gr = doc.get("groups") or {}
        ids = {k for k, g in gr.items() if g.get("wenyi_kind") == "partial" and g.get("layer", "global") == "global"}
        ids |= {o["group"] for o in doc.get("overrides") or [] if o.get("book") and not o.get("drop") and o.get("wenyi_kind") == "partial" and str(o["book"]) in str(bn)}
        return [frozenset(CG._fold(c) for c in gr[k].get("chars") or []) for k in sorted(ids) if k in gr]
    except Exception:  # noqa: BLE001
        return []


def _in_group(groups, *chars) -> bool:
    from guji_manager import cand_gate as CG
    f = [CG._fold(c) for c in chars]
    return any(all(x in g for x in f) for g in groups)


def mixed_undecidable(rows: list[dict], human: str, text: str, groups=None) -> bool:
    """混用字组里的格、用户人裁的字和书文是同组不同字、且没有任何一条人裁带 extra.reading：判不了（不能当一致也不能当被盖）。"""
    if human == text or not _in_group(groups if groups is not None else mixed_sets(), human, text):
        return False
    return not any(dc._extra(x).get("reading") for x in rows)


def mixed_noreading(rows: list[dict], is_owner, groups=None) -> list[list]:
    """用户本人点过、字落在混用字组里、该格所有人裁行都没有 extra.reading 的格（本人最新一条 confirm 为准）：[册, u, 格号, 用户点的字]。
    这种点选是刻形还是文意判不了，不管点的字和书文是否相同（相同可能只是巧合：用户点「巳」、书文「巳」、上下文却是「戊己」）。"""
    groups = groups if groups is not None else mixed_sets()
    by: dict = {}
    for x in rows:
        k = (str(x.get("book") or "").lstrip("0"), x.get("u"))
        if x.get("u") is not None:
            by.setdefault(k, []).append(x)
    out = []
    for (b, u), rs in sorted(by.items(), key=lambda t: (t[0][0], t[0][1])):
        cf = [x for x in rs if x.get("kind") == "confirm" and x.get("value") and is_owner(x)]
        if not cf:
            continue
        last = max(cf, key=lambda x: str(x.get("ts")))
        if len(str(last["value"])) == 1 and _in_group(groups, last["value"]) and not any(dc._extra(x).get("reading") for x in rs):
            out.append([b, u, last.get("cell_key"), last["value"]])
    return out


USER_NOCHAR_KINDS = {"figure": "认不出", "unrec": "认不出", "not_a_char": "非字", "damaged": "破损", "nochar_ack": "非字"}
_PLACEHOLDERS = (None, "", "□", "〓", "▣")


def user_nochar_cells(rows: list[dict], is_owner, text_of, placeholder: bool = False) -> list[list]:
    """用户本人最后一条裁定不是字（认不出／非字／破损），书文这格却仍是一个字：[册, u, 格号, 类, 书文字]（MJ／总管 12-28）。
    最新一条按有效时间取（网站票用 vote_ts）；已 superseded 的行只有「后面有更晚的未标行」才算被取代（和 census 同口径）。
    书文是 □／〓／▣ 的算一致；格没了的不报。"""
    from guji_manager.decision_ai_gap import _eff_ts
    by: dict = {}
    for x in rows:
        if x.get("u") is not None and x.get("unit", "cell") == "cell" and is_owner(x):
            by.setdefault((str(x.get("book") or "").lstrip("0"), x["u"]), []).append(x)
    out = []
    for (b, u), rs in sorted(by.items(), key=lambda t: (t[0][0], t[0][1])):
        live = [x for x in rs if x.get("consumed_ver") != "superseded"]
        lt = max((_eff_ts(x) for x in live), default="")
        live += [x for x in rs if x.get("consumed_ver") == "superseded" and _eff_ts(x) > lt]
        last = max(live, key=_eff_ts)
        kind = USER_NOCHAR_KINDS.get(last.get("kind"))
        if not kind:
            continue
        t = text_of(b, u)
        if placeholder:        # 书文是 ▣／〓 这类非 □ 的占位符（GM4 清单口径）：单列，不当「仍是字」
            if t in ("▣", "〓"):
                out.append([b, u, last.get("cell_key"), kind, t])
            continue
        if t is None or t in _PLACEHOLDERS:
            continue
        out.append([b, u, last.get("cell_key"), kind, t, str(last.get("ts"))[:10], str(last.get("submitted_by") or "")[:12]])
    return out


def user_nochar_rows(ws: str, ts: str, root: Path, book_text_url=None, state: Path | None = None) -> list[dict]:
    """USER_NOCHAR_TEXT_HAS_CHAR_N：用户本人最后一票是「认不出／非字／破损」、书文这格仍是字的格数（存量，不告警）；
    _NEW_N＝比上次多出的（告警看它）。detail 按类分。"""
    from guji_manager import land_web as LW
    from guji_manager.decision_ai_gap import human_tier, _vol_of
    from guji_manager.decision_consume import Book
    from guji_manager.decisions_client import DecisionsClient
    from guji_manager.human_prov import ANON_ALLOW
    db = LW._d1()
    bk = Book(ws, ws, db, root, book_text_url)
    cl = DecisionsClient()
    rows = pull_human_all(cl, ws, sleep_s=0.3)
    seq, more = 0, True
    while more:
        rs, seq2, more = cl.rows_page(ws, since_seq=seq, level="reader")
        rows += [x for x in rs if x.get("confirmed")]
        seq = max(seq, seq2)
    own = lambda x: human_tier({**x, "extra": dc._extra(x)}) == "本人" or x.get("submitted_by") in ANON_ALLOW  # noqa: E731

    def text_of(b, u):
        v = _vol_of(b, bk.names)
        c = bk.lookup(v, u) if v else None
        return None if c is None else c.get("c")
    cells = user_nochar_cells(rows, own, text_of)
    ph = user_nochar_cells(rows, own, text_of, placeholder=True)
    keys = sorted(f"{c[0]}:{c[1]}" for c in cells if c[3] in ("非字", "破损"))     # 告警只看明确裁定（非字／破损）；「认不出」按 CV0 12-24 不算人裁无字，字可以留，只计存量
    new, base = 0, False
    if state is not None:
        pf = Path(state) / f"{ws}.user_nochar_clear.json"
        base = not pf.exists()
        if pf.exists():
            try:
                new = len(set(keys) - set(json.loads(pf.read_text(encoding="utf-8"))))
            except ValueError:
                pass
        pf.write_text(json.dumps(keys), encoding="utf-8")
    by_kind = dict(collections.Counter(c[3] for c in cells))
    R = lambda m, val, d: gm._row(ts, f"BOOK.{ws}.ALL.GM3L.{m}", val, max(len(cells), 1), "all", "count", d)  # noqa: E731
    return [R("USER_NOCHAR_TEXT_PLACEHOLDER_N", len(ph), {"by_kind": dict(collections.Counter(c[3] for c in ph)), "cells": ph[:200], "note": "用户本人最后一票不是字、书文是 ▣／〓（不是 □）；存量，不告警"}),
            R("USER_NOCHAR_TEXT_HAS_CHAR_N", len(cells), {"by_kind": by_kind, "cells": cells[:200], "note": "用户本人最后一票不是字、书文仍是字；告警 NEW_N 只看非字／破损，认不出只计存量"}),
            (R("USER_NOCHAR_TEXT_HAS_CHAR_NEW_N", new, {}) if not base
             else R("USER_NOCHAR_TEXT_HAS_CHAR_NEW_N", None, {"baseline": True}) | {"quality": "MISSING"})]


def mixed_noreading_rows(ws: str, ts: str, state: Path | None = None) -> list[dict]:
    """USER_MIXED_NO_READING_N：混用字组里用户本人的点选没有 reading（判不了刻形还是文意）。存量，只减不增；不告警。"""
    from guji_manager.decision_ai_gap import human_tier
    from guji_manager.decisions_client import DecisionsClient
    from guji_manager.human_prov import ANON_ALLOW
    client = DecisionsClient()
    rows = pull_human_all(client, ws, sleep_s=0.3)
    seq, more = 0, True
    while more:                                       # 读者级票里本人的号也算（is_real_human）
        rs, seq2, more = client.rows_page(ws, since_seq=seq, level="reader")
        rows += rs
        seq = max(seq, seq2)
    own = lambda x: human_tier({**x, "extra": dc._extra(x)}) == "本人" or x.get("submitted_by") in ANON_ALLOW  # noqa: E731
    cells = mixed_noreading(rows, own, mixed_sets(ws))
    new, base = 0, False             # 比上次多出的格；第一次没有上次格集＝基线，不报 0
    keys = sorted(f"{c[0]}:{c[1]}" for c in cells)
    if state is not None:
        pf = Path(state) / f"{ws}.mixed_noreading.json"
        base = not pf.exists()
        if pf.exists():
            try:
                new = len(set(keys) - set(json.loads(pf.read_text(encoding="utf-8"))))
            except ValueError:
                pass
        pf.write_text(json.dumps(keys), encoding="utf-8")
    return [gm._row(ts, f"BOOK.{ws}.ALL.GM3L.USER_MIXED_NO_READING_N", len(cells), max(len(cells), 1), "all", "count",
                    {"cells": cells[:200], "by_book": dict(collections.Counter(c[0] for c in cells))}),
            (gm._row(ts, f"BOOK.{ws}.ALL.GM3L.USER_MIXED_NO_READING_NEW_N", new, max(len(cells), 1), "all", "count", {}) if not base
             else gm._row(ts, f"BOOK.{ws}.ALL.GM3L.USER_MIXED_NO_READING_NEW_N", None, 0, "all", "count", {"baseline": True}) | {"quality": "MISSING"})]


def norm_same(cfg: str, vol: str, a: str, b: str) -> bool:
    """用夜跑自己拉到的书配置（码位表）核两个字是否码位归一同字。不靠 decision_consume 的 same()：那里读不到表时静默退成字面比（12-27 Ops 上 83 格假报）。"""
    try:
        from guji_manager.charnorm import codepoints_of, load_norm
        return bool(load_norm(None, codepoints_of(cfg, vol)).same(a, b))
    except BaseException:  # noqa: BLE001
        return False


def user_ruling_rows(ws: str, ts: str, root: Path, book_text_url=None, cfg: str | None = None) -> list[dict]:
    """USER_RULING_OVERRIDDEN_N（目标 0）：用户本人的最新裁定与书文现字不一致，且不是码位归一、不是 u 换格错位、同格没有更晚的别的会员票压过。
    census 每格取最新一条人裁（含 reader 已确认票），gaps 里 tier==本人 的才算；why 分类进 detail（later_ai＝被更晚的 AI 盖了；other＝书文被别的路径改了）。"""
    from guji_manager.decision_ai_gap import human_census, human_tier
    from guji_manager.human_prov import ANON_ALLOW
    r = human_census(ws, root=root)
    cells = [(v, g) for v, o in r.get("vols", {}).items() for g in o.get("gaps", []) if g.get("tier") in ("本人", "不明")]     # 来源不明的旧通道人裁同样受保护，分两项数（总管 12-28）
    total = sum(o.get("tier_本人", 0) for o in r.get("vols", {}).values())
    total_unk = sum(o.get("tier_不明", 0) for o in r.get("vols", {}).values())
    real, skipped = [], collections.Counter()
    known = user_ruling_known(ws)
    later, hrows = {}, collections.defaultdict(list)
    if cells:   # 同格在这条 confirm 之后用户本人又写了别种裁定（认不出 unrec 等；census 只比 confirm）→ 以后者为准，不算被盖
        from guji_manager.decisions_client import DecisionsClient
        want = {(str(v).lstrip("0"), g["u"]) for v, g in cells}
        for x in pull_human_all(DecisionsClient(), ws, sleep_s=0.3):
            k = (str(x.get("book") or "").lstrip("0"), x.get("u"))
            if k in want:
                hrows[k].append(x)
            if k in want and x.get("kind") != "confirm" and (human_tier({**x, "extra": dc._extra(x)}) == "本人" or x.get("submitted_by") in ANON_ALLOW):
                later.setdefault(k, []).append(str(x.get("ts")))
    undecided: list = []
    mixed_groups_ws = mixed_sets(ws)
    for v, g in cells:
        k = (str(v).lstrip("0"), g["u"])
        if str(g["why"]).endswith("pos_mismatch"):
            skipped["pos_mismatch"] += 1
        elif (str(v).lstrip("0"), str(g["u"])) in known or (str(v).lstrip("0"), str(g["u"]), f'{g["human"]}>{g["text"]}') in known:
            kk = (str(v).lstrip("0"), str(g["u"]))
            skipped["已知登记：" + known.get(kk, known.get(kk + (f'{g["human"]}>{g["text"]}',), ""))] += 1
        elif cfg and norm_same(cfg, v, g["human"], g["text"]):
            skipped["码位归一同字（夜跑自己用书配置核）"] += 1
        elif mixed_undecidable(hrows.get(k, []), g["human"], g["text"], mixed_groups_ws):
            skipped["混用字刻形人裁、没有 reading（判不了，单列）"] += 1
            undecided.append([v, g["u"], g["cell_key"], g["human"], g["text"]])
        elif reading_same(hrows.get(k, []), g["text"]):
            skipped["reading（文意字）与书文同字"] += 1
        elif any(t > str(g["ts"]) for t in later.get(k, [])):
            skipped["后有用户别种裁定（认不出等）"] += 1
        else:
            real.append((v, g))
    def pack(tier: str, tag: str, tot: int) -> list[dict]:
        rr = [(v, g) for v, g in real if g.get("tier") == tier]
        by = {}
        for _, g in rr:
            by[g["why"]] = by.get(g["why"], 0) + 1
        ai = [(v, g) for v, g in rr if str(g["why"]).endswith("later_ai")]
        det = {"tier": tier, "by_why": by, "skipped": dict(skipped), "undecided_mixed": undecided[:100],
               "norm_rows": len(__import__("guji_manager.charnorm", fromlist=["x"]).codepoints_of(cfg, None)) if cfg else None,
               "cells": [[v, g["u"], g["cell_key"], g["human"], g["text"], g["why"], g.get("id") or g.get("ev")] for v, g in rr[:200]]}
        out = [gm._row(ts, f"BOOK.{ws}.ALL.GM3L.{tag}", len(rr), max(tot, 0), "all", "count", det)]
        if tier == "本人":
            out.append(gm._row(ts, f"BOOK.{ws}.ALL.GM3L.USER_RULING_AI_OVERRIDE_N", len(ai), max(tot, 0), "all", "count", {"cells": [[v, g["u"], g["cell_key"]] for v, g in ai[:50]]}))
        return out
    return pack("本人", "USER_RULING_OVERRIDDEN_N", total) + pack("不明", "USER_RULING_OVERRIDDEN_UNKNOWN_N", total_unk)


def carve_for(specs: list[str], ws: str) -> str | None:
    """该书用哪张刻形表；没有就 None（不能拿别的书的表来算）。"""
    for sp in specs or []:
        if "=" in sp:
            w, _, path = sp.partition("=")
            if w == ws:
                return path
        elif ws == "995ejelvk0":
            return sp
    return None


CONFIG_WARN: dict[str, str] = {}      # 书配置只拉到一部分的书（不算失败，但要让人看见）


def fetch_book_config(ws: str, state: Path, home: str = "data-home") -> str | None:
    """只读拉该书的书层配置（config/book_defaults.yaml、books/*.yaml，约 4 秒、几百 KB）到数据目录，返回数据目录；拉不到返回 None。"""
    import os
    # 书仓为真源（git 模式）的书：config/、books/ 已迁进书仓、中心库里的行已清，从中心库拉会 MaterializeError（01-01、01-02 夜跑 8 本书因此失败）。
    # 改从书仓稀疏克隆 config/ 与 books/（要书仓读令牌：gitmode.TOKEN_ENV；没有就让 GitModeError 抛出去，记进 failed，不当「0 条码位」算）。
    try:
        from guji_manager.datastore import archived as _archived, gitmode as _gitmode
        _is_git = ws in _archived.git_books()
    except Exception:  # noqa: BLE001 —— 读不到登记就按老路（中心库）走
        _is_git = False
    if _is_git:
        dst = state / home / "gitcfg" / ws
        _gitmode.lender_copy(ws, dst, paths=("config", "books"))
        return str(dst) if dst.is_dir() else None
    # 用本脚本自己的数据目录：执行机上 ~/.guji-data 是各会话共用的，别人改了书配置没推，拉取就拒绝（12-27 10:31Z 首跑后汉书、全唐文因此失败）
    os.environ["GUJI_DATA_HOME"] = str(state / home)
    import shutil
    stf = state / home / "main" / ws / ".central-state.json"
    try:
        if stf.is_file() and json.loads(stf.read_text(encoding="utf-8")).get("land_web_skeleton"):   # 别的步骤（land-web 骨架）把基线清空过：这个目录只是只读缓存，删了重拉
            shutil.rmtree(stf.parent, ignore_errors=True)
    except (OSError, ValueError):
        shutil.rmtree(stf.parent, ignore_errors=True)
    wsd = state / "ws" / ws
    wsd.mkdir(parents=True, exist_ok=True)
    (wsd / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
    # 进程内调 manager 的只读拉取（不依赖 PATH 里有 guji：systemd 环境里没有，12-22 10:30Z 首次定时因此失败）
    from guji_manager.cli_db import only_workspace
    try:
        only_workspace("pull", wsd, ["config/book_defaults.yaml", "config/codepoints.yaml", "books/"])
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ != "MaterializeError":
            raise
        # 中心库里个别 books/<册>.yaml 登记的 sha 和内容对不上（12-27 全唐文 books/121–123 等 5 个）：整批拉不下来。
        # 退一步只拉 config/ 两个文件，不让一本书整个夜跑失败；坏的册 yaml 记进 CONFIG_WARN（RUN_STATUS.detail.warn），交库的负责人修。
        CONFIG_WARN[ws] = f"books/ 还原后 sha 不符，只拉了 config/（{str(e)[:160]}）"
        only_workspace("pull", wsd, ["config/book_defaults.yaml", "config/codepoints.yaml"])
    home = Path(os.environ["GUJI_DATA_HOME"])
    d = home / "main" / ws
    return str(d) if d.is_dir() else None


def la_date(now: datetime) -> str:
    return (now.astimezone(timezone.utc) - timedelta(hours=8)).strftime("%Y-%m-%d")  # 洛杉矶标准时间（冬令）；夏令差 1 小时可忽略


def run(a, client=None) -> int:
    now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else datetime.now(timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    state = Path(a.state_dir)
    state.mkdir(parents=True, exist_ok=True)
    if a.ws is None:
        a.ws = auto_ws(Path(getattr(a, "land_root", None) or Path.home() / "land-web")) if getattr(a, "land", False) else list(PENDING_WS)
    from guji_manager.datastore import archived      # 整本归档的书不跑（用户 12-30；不跳的话落地子进程每晚失败、RUN_STATUS 报坏）
    a.ws = archived.keep_live(a.ws)
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows_out: list[dict] = []
    failed: dict[str, str] = {}
    pulled: dict[str, int] = {}
    if client is None and not a.no_pull:
        try:
            from guji_manager.decisions_client import DecisionsClient
            client = DecisionsClient()
        except BaseException as e:  # 含 SystemExit（没令牌）
            failed["*"] = f"连中心库失败：{e}"
    for ws in a.ws:
        if "*" in failed:
            break
        try:
            if not a.no_pull:
                pulled[ws], _ = pull_ws(client, ws, state, a.sleep)
            ev = state / f"{ws}.jsonl"
            if not ev.exists():
                raise RuntimeError("本机没有事件文件")
            with tempfile.TemporaryDirectory() as td:
                o = Path(td) / "o.jsonl"
                argv = ["--ws", ws, "--events", str(ev), "--out", str(o), "--now", ts]
                if a.book_config and not a.no_pull:
                    cd = fetch_book_config(ws, state)
                    if cd:
                        argv += ["--carve-from-config", cd, "--norm-dir", cd]
                else:
                    tsv = carve_for(a.carve_tsv, ws)
                    if tsv:
                        argv += ["--carve-tsv", tsv]
                if a.void_archive:
                    argv += ["--void-archive", a.void_archive]
                gm.main(argv)
                rows_out += [json.loads(x) for x in o.read_text(encoding="utf-8").splitlines() if x.strip()]
        except BaseException as e:
            if isinstance(e, KeyboardInterrupt):
                raise
            failed[ws] = f"{type(e).__name__}: {e}"[:300]
        if client is not None and not a.no_pull and getattr(a, "checks", True) and ws not in failed:
            try:
                ai = [json.loads(x) for x in (state / f"{ws}.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
                rows_out += daily_checks(client, ws, state, ts, a, ai)
            except BaseException as e:
                if isinstance(e, KeyboardInterrupt):
                    raise
                failed[f"{ws}:checks"] = f"{type(e).__name__}: {e}"[:300]
    if getattr(a, "land", False) and not a.no_pull:
        try:
            rows_out += land_rows(a, ts, now, failed)
            try:
                rows_out += ref_cover_rows(ts, la_date(now), state)
            except BaseException as e:  # noqa: BLE001
                if isinstance(e, KeyboardInterrupt):
                    raise
                failed["ref_cover"] = f"{type(e).__name__}: {e}"[:300]
            try:
                rows_out += ref_state_rows(ts)
            except BaseException as e:  # noqa: BLE001
                if isinstance(e, KeyboardInterrupt):
                    raise
                failed["ref_state"] = f"{type(e).__name__}: {e}"[:300]
            try:
                rows_out += ref_pack_content_rows(ts, la_date(now))
            except BaseException as e:  # noqa: BLE001
                if isinstance(e, KeyboardInterrupt):
                    raise
                failed["ref_pack_content"] = f"{type(e).__name__}: {e}"[:300]
            try:
                rows_out += pending_no_reason_rows(ts)
                rows_out += ai_ow_held_rows(ts)
                for _ws in PENDING_WS:
                    rows_out += swap_pending_rows(_ws, ts)
            except BaseException as e:  # noqa: BLE001
                if isinstance(e, KeyboardInterrupt):
                    raise
                failed["pending_no_reason"] = f"{type(e).__name__}: {e}"[:300]
        except BaseException as e:
            if isinstance(e, KeyboardInterrupt):
                raise
            failed["land"] = f"{type(e).__name__}: {e}"[:300]
    if a.snapshot and not a.active:
        try:
            sm = json.loads(Path(a.snapshot).read_text(encoding="utf-8")).get("series_matrix") or []
            a.active = ",".join(x["series_id"] for x in sm if (x.get("active_vols") or 0) > 0)
        except Exception as e:
            failed["snapshot"] = f"{type(e).__name__}: {e}"[:300]
    if a.gates:
        try:
            with tempfile.TemporaryDirectory() as td:
                o = Path(td) / "o.jsonl"
                argv = ["--gates", a.gates, "--out", str(o), "--now", ts]
                if a.active:
                    argv += ["--active", a.active]
                gm.main(argv)
                rows_out += [json.loads(x) for x in o.read_text(encoding="utf-8").splitlines() if x.strip()]
        except BaseException as e:
            failed["bench"] = f"{type(e).__name__}: {e}"[:300]
    cvv = cv_version_check()
    if cvv.get("match") is False:
        CONFIG_WARN["cv"] = f"装的 open-guji-cv {cvv['installed']} 和 manager 的 CV_PIN {cvv['pin']} 不一致"
    ok = not failed
    status = {"ts": ts, "tag": "FLEET.ALL.ALL.GM3L.RUN_STATUS", "value": 1 if ok else 0, "n": len(a.ws),
              "window": f"day:{la_date(now)}", "unit": "count", "quality": "GOOD" if ok else "BAD", "src": gm.SRC + "+nightly",
              "detail": {"failed": failed, "warn": CONFIG_WARN, "cv": cvv, "pulled": pulled, "rows": len(rows_out)}}
    path = out_dir / f"{la_date(now)}.jsonl"
    if not ok and path.exists():  # 同一天已有成功的完整文件，别拿失败的覆盖它；失败另存 .failed.jsonl（退出码仍是 1）
        try:
            if json.loads(path.read_text(encoding="utf-8").splitlines()[0]).get("value") == 1:
                path = out_dir / f"{la_date(now)}.failed.jsonl"
        except Exception:
            pass
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [status] + rows_out), encoding="utf-8")
    # 退出码和文件对得上：每次都写一份 <日期>.last-run.json（退出码、失败原因、本次写到哪个文件）；
    # 同日已有成功文件时失败行另存 .failed.jsonl，当天主文件仍是 RUN_STATUS=1，这时看这份就知道退出 1 的原因
    try:
        (out_dir / f"{la_date(now)}.last-run.json").write_text(json.dumps(
            {"ts": ts, "exit": 0 if ok else 1, "file": path.name, "failed": failed, "warn": CONFIG_WARN, "rows": len(rows_out)}, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    print(f"{'✓' if ok else '✗'} {path}：{len(rows_out)} 行；失败 {failed or '无'}", file=sys.stderr)
    return 0 if ok else 1


def main(argv=None) -> int:
    os.environ.setdefault("GUJI_ACTOR", "GM3-metrics")        # 查库请求的 x-guji-src 带线名（GM4 12-28）；夜跑只读，没有 --apply／写库调用
    os.environ.setdefault("GUJI_SRC", "gm3_metrics_nightly")
    if argv is None:
        argv = sys.argv[1:]
    if "--land-child" in argv:   # 子进程：只算一本书的落地类指标
        cp = argparse.ArgumentParser()
        cp.add_argument("--land-child"); cp.add_argument("--child-out"); cp.add_argument("--now"); cp.add_argument("--state-dir"); cp.add_argument("--out-dir")
        cp.add_argument("--land-root"); cp.add_argument("--book-text-url"); cp.add_argument("--hold-file")
        return land_child_main(cp.parse_args(argv))
    ap = argparse.ArgumentParser(description="gm3_metrics 每晚入口（只读，增量拉事件，不静默）")
    ap.add_argument("--ws", nargs="*", default=None, help="缺省＝auto_ws()：固定八本＋朱楓林集＋book-text 已有的在库书（新书自动进）")
    ap.add_argument("--state-dir", required=True, help="本机增量状态目录（每书 .seq／.jsonl）")
    ap.add_argument("--out-dir", required=True, help="输出目录（ai-team 的 domain/GM/GM3/metrics）")
    ap.add_argument("--carve-tsv", action="append", default=[],
                    help="刻形字对表，可多次：WS=路径（只用于该书）；不带 WS= 的路径只用于全唐文 995ejelvk0（现只有它有表）。没有表的书出 CARVE_TABLE_ROWS=-1（无数据），不出刻形命中率行，绝不写 0")
    ap.add_argument("--book-config", action="store_true", default=True,
                    help="（缺省开）刻形表和放行闸同一来源：拉每本书的书层配置，用 collect.carve_pairs_env；此时 --carve-tsv 不用")
    ap.add_argument("--no-book-config", dest="book_config", action="store_false")
    ap.add_argument("--void-archive", help="（旧）撤回档案 jsonl；缺省不用，撤回率改读中心库撤销留档")
    ap.add_argument("--no-checks", dest="checks", action="store_false", default=True, help="不做 12-27 的每日对账（假人裁、(册,u)、人裁格守恒、prov、撤回率）")
    ap.add_argument("--prov-since", default="2026-12-28", help="prov/1 生效日（UTC 日期；此后写的 AI 放行行必须带合格 prov）")
    ap.add_argument("--land", action="store_true", help="落地缺口／待落滞留／暂缓年龄（要本机能读 book-text 与 D1；Ops 服务器开）")
    ap.add_argument("--land-root", help="--land 的工作目录（部分克隆 book-text、书配置放这里；缺省 ~/land-web）")
    ap.add_argument("--book-text-url", help="--land 的 book-text 来源（缺省 GitHub；Ops 可给 file:///…/catalog/book-text）")
    ap.add_argument("--hold-file", help="暂缓批名清单（ai-team domain/GM/GM3/metrics/hold-batches.txt）")
    ap.add_argument("--hold-since", help="暂缓起始日（缺省 2026-12-21）")
    ap.add_argument("--gates", help="scada gates.json（先用 curl 取到本机）")
    ap.add_argument("--active", help="活跃书 id，逗号分隔（配 --gates；也可用 --snapshot 自动取）")
    ap.add_argument("--snapshot", help="scada snapshot.json：自动取活跃书（series_matrix.active_vols>0）")
    ap.add_argument("--sleep", type=float, default=1.0, help="页间停几秒")
    ap.add_argument("--no-pull", action="store_true", help="不连库，只用本机已有事件文件（测试）")
    ap.add_argument("--now")
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
