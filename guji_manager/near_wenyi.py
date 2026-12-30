"""`guji text near-wenyi`：退回待审的形近易混对／文意组格，一条命令走「挑格 → 出盲判材料 → 汇总三路 → 干跑／写 AI 级 confirm」。

背景（CV4 12-22，方案 ai-team domain/CV/CV4/near-wenyi-方案-1222）：cv witness3 收紧后，易混对格转待审，不能堆给人审；
各书线原来手动跑 guji-agent `templates/near-groups/majority_pipeline.py`（scan→prep→三路盲判→agg）再 `feedback.majority`。
本模块把前后几段做成一条命令；**盲判仍由书线会话的 Claude 子会话做（管线不调 API，用户 11-05 定）**，写入走 `wenyi_batch.finish`
（GM2 12-22 口径：三路同字、都 high、都非两读皆通／人名、字组在 `feedback.majority.GROUPS` 授权组内才写 AI 级 confirm；有人裁的不盖；其余只写 ai_notes、留待审）。
费用：全局花费账在 ai-team 一个文件里，`prep` 必须传 `--spent-so-far`，累计（含这批）超 30 美元就停下报，要 `--over-budget`；盲判由书线会话手动开，管线不调 API。

  scan  <书 id> --vols 1-32 --vol-width 2 --cv <cv 仓> --out <目录>    取现网待审单（只读，要 GUJI_DATA_TOKEN_READ），挑出该走文意的格 → cells.json
  prep  --dir <目录> --book-text <书目录> --spent-so-far <美元> [--chunk 250]              出 ctx.json＋三路盲判材料 chunks/{A,B,C}NN.txt（候选只有该格两个字）
  agg   --dir <目录>                                                  读 out/{A,B,C}NN.json → run/gate.json，打印放行／不放统计
  sample --dir <目录>                                                 抽 30 格放行／多数票格交看原图（可选；抽了就须全填「对」才写，有 1 错就停）
  apply --dir <目录> --batch R-<书>-near-wenyi-<月日> --cv <cv 仓> [--apply]   三路全同全 high→wenyi_batch.finish；≥2/3 独占第一→feedback.majority（缺省干跑）
  estimate --dir <目录>                                               按格数估费用（约 0.0037 美元/格，三路含读写）

盲判一步：每个 chunks/XNN.txt 交一个独立子会话（只读该文件、写 out/XNN.json，不读别路），A 路原序、B／C 路乱序。
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import random
import subprocess
import sys
import time
from pathlib import Path

#: 这些待审原因不是形近字问题（切分、缺字、符号、乱码、复查），不挑（同 majority_pipeline.SKIP_REASONS）
#: variant_tie＝cv v0.12.16 异体平票退待审：异体两可，按口径不能凭上下文放，当硬拦留人审（GM3 12-22，CV4 通知）
SKIP_REASONS = ("seg_", "symbol_cell", "garble_gate", "manual_cells_remapped", "recheck", "ref_lacuna", "lib_missing", "occluded_no_ref", "variant_tie", "iron_near_pair")
USD_PER_CELL = 0.0037     # 12-22 实测：2,738 格三路文意盲判（Sonnet 子会话，含读写）约 10 美元
BUDGET_USD = 30.0         # 单项 30 美元以内不用再问（用户 11-30）
CHUNK = 250
ROUTES = (("A", None), ("B", 7), ("C", 23))
#: 「判同也不放」的字对：文意判同不是独立证据（上下文取自整理本，两字都读得通时偏向整理本），这些对刻形有区别，必须看图
#: （CV3 12-22 02:36Z；太大 另有看图 16＋人点 11 全对，已在 cv 豁免常量里，不在此列）。判出结果只写备注，不写 confirm。
from .feedback.majority import IMAGE_ONLY_PAIRS   # 常量搬到 feedback/majority.py，plan 与本命令同一份（GM3 12-22）
#: 不判的字对：未末（GM3 12-22 02:39Z「先不判」）；刻形有区别的剌刺类一律不放（GM3 护栏）
from .near_pairs import NOT_JUDGED_PAIRS   # 与多数票、写入闸同一份


def is_jiazhu(cell: str) -> bool:
    """夹注半格（格号末位带 a／b）。读序未核、GM3 未点头前只判不放（CV3 12-22 02:36Z）。"""
    return str(cell).rsplit(":", 1)[-1][-1:] in ("a", "b")


def ctx_hash(c: dict) -> str:
    import hashlib
    return hashlib.sha1((c["L"][-8:] + "|" + c["R"][:8]).encode("utf-8")).hexdigest()[:6]


def _vols(spec: str, width: int) -> list[str]:
    out: list[str] = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out += [str(i).zfill(width) for i in range(int(a), int(b or a) + 1)]
    return out


def _lib_top(c: dict) -> list[str]:
    return [x["c"] if isinstance(x, dict) else x[0] for x in (c.get("lib_top") or [])]


def hold_flag_of(c: dict) -> str:
    """卡片上 cv 异体平票／铁形近对降级的 evidence 标记（cards.py 带出 variant_tie／iron_near_pair 键；也认 evidence 里和 pending_reason 原码）。
    命中＝硬拦，不送判；返回标记名，没有返回空。near_form_guard 整类不拦，只拦带这两个标记的格。"""
    ev = c.get("evidence") if isinstance(c.get("evidence"), dict) else {}
    for k in ("variant_tie", "iron_near_pair"):
        if c.get(k) or ev.get(k) or str(c.get("pending_reason") or "").startswith(k):
            return k
    d = c.get("demoted_from") or ev.get("demoted_from")
    if isinstance(d, dict) and d.get("by") == "iron_near_pair":
        return "iron_near_pair"
    return ""


def _variant_pairs_of(v2: dict) -> set:
    import itertools
    return {frozenset(p) for g in v2.values() if g.get("type") == "variant" for p in itertools.combinations(g["chars"], 2)}


def classify(vol: str, doc: dict, v2: dict) -> tuple[list[dict], collections.Counter]:
    """一册待审单 → 该走文意的格。口径同 majority_pipeline scan：①页面带 grp 的格；②不带 grp 但库首位与整理本字（或库第二位）
    同在 v2 登记表一个 `type=near` 组里。异体型（variant）、切分／缺字／符号等原因不挑。"""
    vpairs = _variant_pairs_of(v2)
    in_group: dict[str, set] = collections.defaultdict(set)
    for g, d in v2.items():
        for ch in d["chars"]:
            in_group[ch].add(g)
    cells, stat = [], collections.Counter()
    for c in (doc or {}).get("cells", []):
        stat["待审总数"] += 1
        if c.get("u") is None:
            stat["待审单没有 u（不挑，三国志有这种单）"] += 1
            continue
        r = c.get("pending_reason") or "?"
        g = c.get("grp")
        g = g.get("id") if isinstance(g, dict) else g
        lt = _lib_top(c)
        rec = {"vol": vol, "cell": f"{vol}:{c['cell']}", "u": c["u"], "machine": lt[0] if lt else "", "ref": c.get("refc") or "",
               "cur": "", "reason": r, "ai": "", "lt": lt}
        flag = hold_flag_of(c)       # 真实卡片只带 evidence 标记（网站把原码归进 variant_pair／near_form_guard，原码不会出现在 pending_reason）
        if flag:
            stat[f"带{flag}标记（硬拦，不送判）"] += 1
            continue
        if lt and rec["ref"] and frozenset((lt[0], rec["ref"])) in vpairs:
            stat["库首位与整理本互为异体形（单列，不当文意判同，不送判）"] += 1
            continue
        if g:
            if r.startswith(SKIP_REASONS):
                stat[f"带组但原因是{r}（不挑）"] += 1
                continue
            if v2.get(g, {}).get("type") == "variant":
                stat["带组·异体型（不挑）"] += 1
                continue
            if frozenset(rec["machine"] + rec["ref"]) in NOT_JUDGED_PAIRS:
                stat["不判的字对（未末、刺剌）"] += 1
                continue
            cells.append({**rec, "group": g, "src": "grp"})
            stat["带组·异义型"] += 1
            continue
        if r.startswith(SKIP_REASONS) or not lt:
            continue
        other = [rec["ref"]] if rec["ref"] and rec["ref"] != lt[0] else lt[1:2]
        for b in other:
            hs = sorted(x for x in in_group[lt[0]] & in_group[b] if v2[x]["type"] == "near")
            if hs and frozenset(lt[0] + b) in NOT_JUDGED_PAIRS:
                stat["不判的字对（未末、刺剌）"] += 1
                break
            if hs:
                cells.append({**rec, "group": hs[0], "pair": lt[0] + b, "src": "反查"})
                stat["不带组·反查命中异义字对"] += 1
                break
    return cells, stat


def _fetch(book: str, vol: str):
    """取一章待审（Worker /v1/web/pending-doc，要 GUJI_DATA_TOKEN_READ；12-24 起不再打网站 /api/pending）。found=false 视作没有待审。"""
    from .pending_doc import PendingDocError, fetch_pending_doc
    for _ in range(3):
        try:
            time.sleep(0.5)                          # 页间停顿（CV0 12-22）
            return vol, fetch_pending_doc(book, vol, script="guji-near-wenyi", timeout=120)
        except PendingDocError as e:
            print(f"  ⚠ {e}", file=sys.stderr)
    return vol, None


def pack_pending_doc(products: Path, vol: str, ws: Path | None = None, *, umap: dict[str, int] | None = None) -> dict:
    """从本地产物包构造与 Worker `/v1/web/pending-doc` 同形的待审单（不连 D1，3a 前移到 3d 之前用）。

    读取 `char_decide`／`seed_admit` 里机器未放行的格、补 `u`（身份账）、`glyph_match` 候选前五、`align_ref` 整理本字、
    `evidence`（保留 `variant_tie`／`iron_near_pair` 等硬拦标记）与 `pending_reason`（产物没写时用 `reasons_for_pending` 反推）。"""
    import os
    from .feedback.pending_cells import machine_pending
    from .final_review import pack as _pack
    from .review import reasons as RS

    products = Path(products)
    raw_cells, _, _ = machine_pending(products, vol)
    seed, align, _, gm = _pack._load_steps(str(products), vol)
    smap = {c["id"]: c for pg in seed.values() for col in pg.get("columns") or [] for c in col.get("chars") or []}
    ids: dict[str, int] = dict(umap) if umap is not None else {}
    if umap is None:
        if ws is not None:
            os.environ["GUJI_WORKSPACE"] = str(Path(ws).resolve())
        try:
            from .u_stamp import u_map_lenient
            got, _ = u_map_lenient(vol, [c["cell"] for c in raw_cells])
            for k, u in got.items():
                bare = k.split(":", 1)[1] if k.startswith(f"{vol}:") and k.count(":") == 3 else k
                ids[bare] = int(u)
        except Exception:  # noqa: BLE001 —— 无账或离线：u 留空，classify 会单列计数
            pass
    need_reason = [c for c in raw_cells if not c.get("pending_reason") or c.get("pending_reason") == "unknown"]
    inferred: dict[str, str] = {}
    if need_reason:
        try:
            doc_r = {"cells": [{"cell": f"{vol}:{c['cell']}", "why": (smap.get(f"{vol}:{c['cell']}") or {}).get("doubts") or []}
                               for c in need_reason]}
            gdb = (Path(ws) / "output" / "glyph.db") if ws and (Path(ws) / "output" / "glyph.db").exists() else None
            res_r = RS.reasons_for_pending(doc_r, products, vol, glyph_db=gdb)
            for k, (rv, _) in res_r.items():
                bare = k.split(":", 1)[1] if k.startswith(f"{vol}:") else k
                inferred[bare] = rv.value
        except Exception:  # noqa: BLE001 —— 缺 glyph.db 等：退回产物原值
            pass
    out = []
    for row in raw_cells:
        bare = row["cell"]
        cid = f"{vol}:{bare}"
        sc = smap.get(cid) or {}
        ev = sc.get("evidence") if isinstance(sc.get("evidence"), dict) else {}
        g = gm.get(cid) or {}
        cands = []
        for x in (g.get("candidates") or [])[:5]:
            ch = x.get("char") if isinstance(x, dict) else (x[0] if x else None)
            if ch:
                cands.append({"c": ch})
        if not cands and sc.get("char"):
            cands.append({"c": sc["char"]})
        al = align.get(cid) or {}
        refc = al.get("align_char") or al.get("ref_char") or _coord_ref(products, vol, cid) or ""
        grp = ev.get("group")
        pr = row.get("pending_reason")
        if not pr or pr == "unknown":
            pr = inferred.get(bare) or pr or "unknown"
        item = {
            "cell": bare,
            "u": ids.get(bare),
            "pending_reason": pr,
            "grp": grp,
            "lib_top": cands,
            "refc": refc,
            "evidence": ev,
        }
        out.append(item)
    return {"cells": out}


def cmd_scan(a) -> int:
    import concurrent.futures as cf
    v2 = json.loads((Path(a.cv) / "config/near_groups/v2.json").read_text(encoding="utf-8"))["groups"]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cells, stat, failed = [], collections.Counter(), []
    from_pack = getattr(a, "from_pack", None)
    if from_pack:
        ws = Path(a.workspace) if getattr(a, "workspace", None) else None
        for vol in _vols(a.vols, a.vol_width):
            try:
                d = pack_pending_doc(Path(from_pack), vol, ws=ws)
            except Exception as e:  # noqa: BLE001
                print(f"  ⚠ {vol} 从本地产物包读待审失败（{type(e).__name__}: {e}）", file=sys.stderr)
                failed.append(vol)
                continue
            cs, st = classify(vol, d, v2)
            cells += cs
            stat.update(st)
    else:
        with cf.ThreadPoolExecutor(1) as ex:       # 串行（CV0 12-22：别并发打线上库）
            for vol, d in ex.map(lambda v: _fetch(a.bookid, v), _vols(a.vols, a.vol_width)):
                if d is None:
                    failed.append(vol)
                    continue
                cs, st = classify(vol, d, v2)
                cells += cs
                stat.update(st)
    (out / "cells.json").write_text(json.dumps(cells, ensure_ascii=False), encoding="utf-8")
    print(f"取失败 {len(failed)} {failed[:5]}")
    for k, v in stat.items():
        print(f"  {k}：{v}")
    print(f"→ {out}/cells.json：{len(cells)} 格；{estimate_text(len(cells))}")
    return 0


LEDGER_DOC = "ai-team domain/CV/CV4/near-wenyi-方案-1222/花费账.tsv"   # 全局花费账：所有书、所有会话共用这一个文件（GM2 12-22）


def spend_line(dir_: str, cells: int) -> str:
    import time
    return "\t".join([time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), dir_, str(cells), f"{cells * USD_PER_CELL:.2f}"])


def estimate_text(n: int) -> str:
    usd = n * USD_PER_CELL
    return f"估算 {usd:.1f} 美元（{n} 格 × {USD_PER_CELL} 美元/格，三路盲判）" + ("" if usd <= BUDGET_USD else f"，**超过 {BUDGET_USD:.0f} 美元，停下报**")


def cmd_estimate(a) -> int:
    n = len(json.loads((Path(a.dir) / "cells.json").read_text(encoding="utf-8")))
    print(estimate_text(n))
    return 0


def make_chunks(ctx: list[dict], chunk: int = CHUNK, prompt: str = "") -> dict[str, str]:
    """ctx.json（wenyi_batch.prep 的输出，每格带 idx 以外的 L／R／cand）→ {文件名: 文本}。A 路原序，B／C 路乱序；idx＝ctx 下标。"""
    files: dict[str, str] = {}
    for route, seed in ROUTES:
        order = list(range(len(ctx)))
        if seed:
            random.Random(seed).shuffle(order)
        for n in range(0, len(order), chunk):
            seg = order[n:n + chunk]
            body = "\n".join(f"{i}\t{ctx_hash(ctx[i])}\t候选:{ctx[i]['cand']}\t{ctx[i]['L']}【？】{ctx[i]['R']}" for i in seg)
            files[f"{route}{n // chunk:02d}.txt"] = prompt + body
    return files


def cmd_prep(a) -> int:
    from .wenyi_batch import _prompt
    if a.spent_so_far is None:
        raise SystemExit(f"✗ prep 要 --spent-so-far <美元>（没有缺省）：取 {LEDGER_DOC} 里第 4 列的合计，所有书累计")
    d = Path(a.dir)
    cells = json.loads((d / "cells.json").read_text(encoding="utf-8"))
    rows = []
    for x in cells:
        pair = x.get("pair") or ((x.get("machine") or "") + (x.get("ref") or ""))
        cand = "".join(dict.fromkeys(pair))
        if len(cand) < 2:
            continue
        rows.append({k: x[k] for k in ("vol", "cell", "u", "machine", "ref")} | {"cand": cand, "group": x["group"]})
    (d / "cells_prep.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    import argparse
    from . import wenyi_batch as _wb
    bt_src = getattr(a, "staging", None) or a.book_text
    pre_launch = bool(getattr(a, "pre_launch", False) or getattr(a, "staging", None))
    rc = _wb.prep(argparse.Namespace(dir=str(d / "run"), cells=str(d / "cells_prep.json"), book_text=bt_src, cand="",
                                     wenyi_json=None, width=a.width, products=getattr(a, "products", None), book_id=getattr(a, "bookid", None),
                                     ws=getattr(a, "ws", None), fill_list=getattr(a, "fill_list", None), fill_book=getattr(a, "fill_book", None),
                                     no_nbr_mask=getattr(a, "no_nbr_mask", False), pre_launch=pre_launch))
    if rc:
        return rc
    ctx = json.loads((d / "run" / "ctx.json").read_text(encoding="utf-8"))
    spent = a.spent_so_far
    if spent + len(ctx) * USD_PER_CELL > BUDGET_USD and not a.over_budget:
        print(f"✗ {estimate_text(len(ctx))}；花费账已累计 {spent:.1f} 美元，加上这批会超 {BUDGET_USD:.0f}。停下，把格数和总价报协调者，同意后加 --over-budget", file=sys.stderr)
        return 3
    pr = _prompt(a.width).replace("why：一句白话，必须引用上下文里的原词。", "why：≤12字，引上下文原词。")
    pr = pr.replace('"isname":0或1,', '"isname":0或1,"h":该行第二列的 6 位哈希，原样抄回,') + "\n（每行格式：编号、哈希、候选、上下文。输出里 h 必须与该行哈希一致，用来核对没串行。）\n\n"
    files = make_chunks(ctx, a.chunk, pr)
    (d / "chunks").mkdir(exist_ok=True)
    (d / "out").mkdir(exist_ok=True)
    for name, txt in files.items():
        (d / "chunks" / name).write_text(txt, encoding="utf-8")
    print(f"花费账累计 {spent + len(ctx) * USD_PER_CELL:.1f}／{BUDGET_USD:.0f} 美元（含这批）。请把下面一行追加进 {LEDGER_DOC} 再推：\n{spend_line(str(d), len(ctx))}")
    print(f"{len(ctx)} 格 → {len(files)} 个盲判块（{d}/chunks）。每块交一个独立子会话：只读该块，写 {d}/out/<块名>.json；{estimate_text(len(ctx))}")
    return 0


#: 12-23：2:1 多数票不再放（用户 12-22 12:33 PST 口径；CV4：三国志 2:1 的 5 格全错）。想看分歧只留备注
MAJ_2OF3_ALLOWED = False


from . import wenyi_reason_check as _wrc  # noqa: E402


def gate_rows(ctx: list[dict], outs: dict[str, list[dict]], authorized, ruled_fn=None) -> tuple[list[dict], collections.Counter]:
    """三路输出 → wenyi_batch.finish 吃的 gate.json 行（GM2 12-22 口径）。`same`（才写 confirm 放行）须同时：三路同一个字、都 high、
    都不是两读皆通／人名、字在该格候选内、该格字组在多数票授权组内。其余格不写 confirm，只写 ai_notes、留网站待审。idx＝ctx 下标。"""
    by = {r: {x["idx"]: x for x in outs.get(r, [])} for r in "ABC"}
    rows, stat = [], collections.Counter()
    from . import cand_gate
    related = cand_gate.make_related()
    for i, c in enumerate(ctx):
        if len(c.get("cand", "")) > 3 and (c.get("machine") or c.get("ref")):
            # 混组格：cand 是整组并集（旧 prep 写法）→ 取本格字对（machine＋ref），不取组内全字（GM3 12-22，祇祗放揚）
            c = {**c, "cand": "".join(dict.fromkeys((c.get("machine") or "") + (c.get("ref") or "")))}
        t = [by[r].get(i) for r in "ABC"]
        if any(x is None for x in t):
            stat["缺一路（不放，不写备注）"] += 1
            continue
        x, y, z = t
        if any(q.get("h") != ctx_hash(c) for q in t):
            stat["哈希不符（判字代理串行，不放不写）"] += 1
            continue
        strict = (x["char"] == y["char"] == z["char"] and len(x["char"]) == 1 and x["char"] in c.get("cand", "")
                  and all(q["conf"] == "high" and not (q.get("both") or q.get("isname")) for q in t))
        votes = collections.Counter(q["char"] for q in t)
        top, k = votes.most_common(1)[0]
        unique_top = list(votes.values()).count(k) == 1
        maj = (MAJ_2OF3_ALLOWED and not strict and k >= 2 and unique_top and len(top) == 1 and top in c.get("cand", "")
               and not any(q.get("isname") or q.get("both") for q in t))   # 两读皆通、人名地名 → 留人审（GM3）
        same = strict
        why = None
        ctx_log = None
        if (strict or maj) and not authorized(c.get("group")):
            why = "字组不在多数票授权组（留待审）"
        elif (strict or maj) and any(p <= frozenset(c.get("cand", "")) for p in IMAGE_ONLY_PAIRS):   # 候选补全成三字组后，里头含须看图的字对也不放
            why = "字对判同也不放（须看图，留待审）"
        elif (strict or maj) and is_jiazhu(c["cell"]):
            why = "夹注半格只判不放（读序未核）"
        elif strict and (_ap := next((f"理由核：{_nm} 路{_p}" for _nm, _q in zip("ABC", t)
                                      if (_p := _wrc.answer_quote_problem(_q.get("why", ""), c.get("L") or "", c.get("R") or "", c.get("cand", ""), x["char"]))), None)):
            why = _ap
        # 12-24 候选与对位闸（CV3／CV4，只拦不放）：参校字不在候选里且放行字≠参校 → ref_not_in_cand；放行字等于邻格整理本字 → neighbor_shift
        if not why and (strict or maj):
            lib1 = (_lib_top(c) or [None])[0] or c.get("machine")
            if cand_gate.neighbor_gate_on() and not c.get("nbr"):
                stat["未核邻格（邻格闸已开但没有邻格整理本字）"] += 1
            why = cand_gate.check_cell(value=top if maj else x["char"], ref=c.get("ref"), lib1=lib1, cand=c.get("cand", ""), nbr=c.get("nbr"), related=related,
                                       ref_src=c.get("ref_src"), policy=True, book_id=c.get("book_id"), around=(c.get("L"), c.get("R")),
                                       ruled=(lambda c=c: ruled_fn(c, x["char"])) if ruled_fn else False)
            if not why:
                ctx_log = cand_gate.ctx_model_check(top if maj else x["char"], c.get("L"), c.get("R"),
                                                    ruled=(lambda c=c: ruled_fn(c, top if maj else x["char"])) if ruled_fn else False)[1]      # 只记日志的命中，和 hold 分开
                if ctx_log:
                    stat["语料上下文模型只记日志（字对没开放，不拦）"] += 1
            if not why and cand_gate.ctx_model_unchecked(top if maj else x["char"], (c.get("L"), c.get("R"))):
                stat["语料上下文模型没核（无前后文或模型没装；没核不等于没问题）"] += 1
            if why:
                hold_code = why.split("：")[0]
                stat[f"候选／对位闸 {hold_code}（留待审）"] += 1
                strict = maj = same = False
                rows.append(dict(k=i, vol=c["vol"], cell=c["cell"] if str(c["cell"]).count(":") == 3 else f"{c['vol']}:{c['cell']}", u=c["u"],
                                 machine=c.get("machine"), ref=c.get("ref"), ai=x["char"], cand=c.get("cand", ""), same=False, maj=False, major=None,
                                 a=x, b=y, c=z, group=c.get("group"), hold=why, cand_src=c.get("cand_src") or {}, nbr=c.get("nbr") or {}))
                continue
        if why:
            strict = maj = same = False
            stat[why] += 1
        cell = c["cell"] if str(c["cell"]).count(":") == 3 else f"{c['vol']}:{c['cell']}"
        rows.append(dict(k=i, vol=c["vol"], cell=cell, u=c["u"], machine=c.get("machine"), ref=c.get("ref"), ai=x["char"], cand=c.get("cand", ""),
                         same=same, maj=maj, major=top if maj else None, a=x, b=y, c=z, group=c.get("group"),
                         cand_src=c.get("cand_src") or {}, nbr=c.get("nbr") or {}, lib1=(_lib_top(c) or [None])[0] or c.get("machine") or "", ref_src=c.get("ref_src") or "unknown", book_id=c.get("book_id") or "",
                         ctx_full={"L": c.get("L") or "", "R": c.get("R") or ""}, **({"ctx_model_log": ctx_log} if ctx_log else {})))
        stat["放行（三路同字且都 high，授权组内）" if same else ("多数票（≥2/3 且独占第一，授权组内）" if maj else "不放（只写备注，留待审）")] += 1
    return rows, stat


def mark_held(rows: list[dict], held: dict, variant_groups=frozenset()) -> collections.Counter:
    """写入前再关一道：这格已有落定钉（人裁或 AI 钉，`web_votes.latest_human` 的结果）、或字组是异体型 → 不放（`same=False`，只写备注）。
    `wenyi_batch.finish` 只对 `same` 的格写 confirm，所以不会覆盖 level=human 或已有 AI 钉的格。"""
    stat: collections.Counter = collections.Counter()
    for r in rows:
        if not r["same"]:
            continue
        if r["cell"] in held:
            r["same"] = False
            stat["已有落定钉（人裁或 AI 钉），不盖"] += 1
        elif r.get("group") in variant_groups:
            r["same"] = False
            stat["异体对，不判字"] += 1
    return stat


def _ruling_vis_chars(p: dict) -> list[str]:
    from .feedback.majority import ruling_vis_chars
    return ruling_vis_chars(p)


def existing_vision_reads(vols) -> dict[str, set[str]]:
    from .feedback.majority import existing_vision_reads as f
    return f(vols)


def vision_carve_hold(rows: list[dict], reads: dict[str, set[str]], carve_of) -> collections.Counter:
    """strict 档（same）与多数票档（maj）落放行前的两道拦，判法同 `feedback.majority.hold_reason`（多数票档在 `majority.plan` 里也会再拦一次）：
    ①这格已有看图读法与要放的字不同 → 不放；②要放的字与该格另一候选／机器首选／整理本字是按刻形记的字对 → 不放。
    只把 same／maj 压成 False，原因记在 `hold`（备注读它）。"""
    from .feedback.majority import hold_reason, registry_variant_pairs, carved_char, carve_correct_on
    variants = registry_variant_pairs()
    from .collect import context_pairs
    pure_of: dict = {}
    stat: collections.Counter = collections.Counter()
    for r in rows:
        if not (r["same"] or r.get("maj")):
            continue
        ch = r.get("major") if r.get("maj") else r["ai"]
        others = set(r.get("cand") or "") | {r.get("machine"), r.get("ref")}
        _cv = (carved_char(r["cell"], r["vol"], ch, others, reads, carve_of, variants, machine=r.get("machine"), lib1=r.get("lib1"))
               if carve_correct_on(r.get("book_id")) else None)
        if _cv:
            r["carved"], r["carved_src"] = _cv              # 异义字对按文意改正、原刻字记校记（用户 12-29）
            stat["按文意改正、记原刻字"] += 1
        why = hold_reason(r["cell"], r["vol"], ch, others, reads, carve_of, variants, machine=r.get("machine"), ref=r.get("ref"),
                          pure=pure_of.setdefault(r["vol"], context_pairs(None)), carved=_cv[0] if _cv else None)
        if why and _cv:
            r.pop("carved", None); r.pop("carved_src", None)
            stat["按文意改正、记原刻字"] -= 1
        if why:
            stat["机器首选与整理本一致而文意相反，不放" if "机器首选与整理本一致" in why else "已有看图读法与文意相反，不放" if why.startswith("已有看图") else ("异体形不同须看图，不放" if "互为异体" in why else "刻形字对，不放")] += 1
            r["same"] = r["maj"] = False
            r["hold"] = why
    return stat


def cmd_agg(a) -> int:
    from .feedback import majority
    from . import cand_gate
    d = Path(a.dir)
    ctx = json.loads((d / "run" / "ctx.json").read_text(encoding="utf-8"))
    cells = {(x["vol"], x["u"]): x for x in json.loads((d / "cells_prep.json").read_text(encoding="utf-8"))}
    for c in ctx:
        c["group"] = c.get("group") or cells[(c["vol"], c["u"])]["group"]
    outs: dict[str, list[dict]] = {r: [] for r in "ABC"}
    for f in sorted((d / "out").glob("*.json")):
        outs[f.name[0]] += json.loads(f.read_text(encoding="utf-8"))
    _ws = getattr(a, "ws", None)
    ruled_fn = (lambda c, ch: cand_gate.ruled_cell(_ws, c.get("vol"), c.get("u"), ch)) if _ws else None
    if not _ws:
        print("⚠ near-wenyi agg 没给 --ws：文意模型闸查不了「用户裁过的格不进闸」（按没裁过算）", file=sys.stderr)
    rows, stat = gate_rows(ctx, outs, lambda g: g in majority.GROUPS, ruled_fn)
    (d / "run" / "gate.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print(f"{len(rows)} 格；{dict(stat)} → {d}/run/gate.json")
    return 0


# 书层刻形字对没登记、GM3／CV3 也还没书面确认「这本没有按刻形记的字对」前，这几本不真写（GM3 12-22）；确认后由他们说，再去掉这里
def no_apply_reason(bookid: str) -> str | None:
    """书性质 carve.confirmed=未确认 → 规则 R-no-apply-until-carve → 行为 near_wenyi.no_apply（原写死名单，GM3 12-27 并入书性质表）。"""
    from . import book_policy as _bp
    return _bp.behavior(bookid).get("near_wenyi.no_apply")


def first_apply_of(ledger: Path, bookid: str) -> bool:
    """花费账（ai-team 那一份 TSV）里有没有这本书先前的 `apply:<书id>` 记录；没有＝这本书第一次真写，必须先有过闸的 sample.tsv。"""
    return not (ledger.is_file() and any(f"apply:{bookid}" in x for x in ledger.read_text(encoding="utf-8").splitlines()))


def _sha1(p: Path) -> str:
    import hashlib
    return hashlib.sha1(p.read_bytes()).hexdigest()


def _agg_path(d: Path) -> Path:
    """agg 出的原版 gate（apply 写前核对会改写 gate.json，抽样核对认这份）。"""
    return d / "run" / "gate.agg.json"


def cmd_sample(a) -> int:
    """落放行前抽 30 格交看原图（GM3 12-22：0 错才写，有 1 错就停）。从放行／多数票格里随机抽，写 sample.tsv：
    头行 `# gate.json sha1=…`（抽的是哪份 gate），每格三列：格号、放X（候选）、结论（留空，看完填 对／错）。"""
    d = Path(a.dir)
    gp = _agg_path(d) if _agg_path(d).exists() else d / "run" / "gate.json"
    rows = json.loads(gp.read_text(encoding="utf-8"))
    pool = [r for r in rows if r["same"] or r.get("maj")]
    random.Random(1).shuffle(pool)
    ctxp = d / "run" / "ctx.json"
    ctx = json.loads(ctxp.read_text(encoding="utf-8")) if ctxp.exists() else []
    with open(d / "sample.tsv", "w", encoding="utf-8") as f:
        f.write(f"# gate.json sha1={_sha1(gp)}\n")
        for r in pool[:30]:
            c = ctx[r["k"]] if isinstance(r.get("k"), int) and r["k"] < len(ctx) else {}
            ch = r["major"] or r["ai"]
            f.write(f"{r['cell']}\t放{ch}（候选{r['cand']}）\t\t{(c.get('L') or '')[-14:]}【{ch}】{(c.get('R') or '')[:14]}\n")
    print(f"放行／多数票共 {len(pool)} 格，抽 {min(30, len(pool))} 格 → {d}/sample.tsv；第 3 列只能由用户点完后照抄（sample 页回收），AI 不填；填 对／错，并在头行下加一行 `# 结论来源=用户点 <页链接>`；第 4 列是上下文，细笔画对以文意为准，0 错才能 --apply")
    return 0


def check_sample(d: Path, gp: Path, pool_n: int) -> str | None:
    """`--apply` 前的抽样闸：sample.tsv 在、头行 sha1 与 gate 一致、有「结论来源=用户点」行（AI 填的结论不能过闸）、抽满 min(30, 池) 格（池子不足 30 格须全看，池为 0 不真写）、每格结论都填了、没有一个错。返回不过的原因，过了返回 None。"""
    sp = d / "sample.tsv"
    if not sp.exists():
        return "没有 sample.tsv，先 `near-wenyi sample`"
    lines = [x for x in sp.read_text(encoding="utf-8").splitlines() if x.strip()]
    if not lines or not lines[0].startswith("# gate.json sha1="):
        return "sample.tsv 缺头行 `# gate.json sha1=…`"
    if lines[0].split("=", 1)[1].strip() != _sha1(gp):
        return "sample.tsv 抽的不是现在这份 gate.json（sha1 不符），重新 sample"
    if not any(x.startswith("# 结论来源=用户点") for x in lines[1:3]):
        return "sample.tsv 缺第二行 `# 结论来源=用户点 <页链接>`：首次真写的抽样结论必须是用户点的，AI 填的不算（GM3／总管 12-22 对齐口径）"
    body = [x.split("\t") for x in lines[1:] if not x.startswith("#")]
    if pool_n <= 0:
        return "放行／多数票池为 0 格，没有可写的格：不真写，回报 GM3"
    need = min(30, pool_n)                      # 池子不足 30 格须全看（GM3 12-22：史記 19 格全看即满足）
    if len(body) < need:
        return f"只抽了 {len(body)} 格，要 {need} 格" + ("（池子不足 30 格，须全看）" if pool_n < 30 else "")
    bad = [x[0] for x in body if len(x) < 3 or x[2].strip() != "对"]
    if bad:
        return f"{len(bad)} 格结论不是「对」（空白或有错）：{bad[:5]}。有 1 错就停，报 GM3"
    return None


from . import ai_hold as _ai_hold


def route_models_of(a) -> list[str | None]:
    """A、B、C 三路各自的模型。``--route-models a,b,c`` 优先；只给 ``--model`` 就当三路都是它（会被「至少两个不同模型」拦下）。"""
    rm = [x.strip() for x in (getattr(a, "route_models", None) or "").split(",") if x.strip()]
    if rm and len(rm) != len(ROUTES):
        raise SystemExit(f"✗ --route-models 要按 A,B,C 写 {len(ROUTES)} 个模型，现在是 {len(rm)} 个")
    return rm or [getattr(a, "model", None)] * len(ROUTES)


def cmd_apply(a) -> int:
    """三路全同且全 high → `wenyi_batch.finish`（ctx_ruling＋AI 级 confirm＋ai_notes）；否则 ≥2/3 同字且独占第一 → `feedback.majority`（授权组内）。
    缺省干跑；有 sample.tsv 时 `--apply` 要核过（头行记 gate.json 的 sha1，每格结论填「对」，有 1 错就停）；没有则只提示（GM3：抽样可选，首次真跑建议抽）。有人裁、已有 AI 钉、异体型组的格两条路都不盖。"""
    from . import wenyi_batch
    from .feedback import majority
    if not a.batch:
        raise SystemExit("✗ apply 要 --batch（如 R-<书>-near-wenyi-<月日>）")
    a.book_name = a.book_name or a.bookid          # 给了书 id 就认书名（carve_pairs_env 按 WENYI_BOOK_NAMES 映射），免得没传 --book-name 时书名 TSV 不读
    if not a.cv:
        raise SystemExit("✗ apply 要 --cv <cv 仓>（读 v2.json 里的异体型组，异体对不判字）")
    d = Path(a.dir)
    gp = d / "run" / "gate.json"
    ap = _agg_path(d)
    if not ap.exists():
        ap.write_bytes(gp.read_bytes())               # 留 agg 原版；抽样的 sha1 对它
    rows = json.loads(ap.read_text(encoding="utf-8"))
    if a.apply:
        if not a.bookid or not a.ledger:
            raise SystemExit("✗ --apply 要给 <书id> 和 --ledger <花费账.tsv>（ai-team domain/CV/CV4/near-wenyi-方案-1222/花费账.tsv）：查这本书是不是第一次真写")
        _why = no_apply_reason(a.bookid)
        if _why:
            raise SystemExit(f"✗ {_why}")
        # 12-27 总管：解除 no_apply 后，整批真写会把没同意的格一起写进去。真写要么这批已登已复核批，要么给逐格清单只写清单内的格。
        _only = getattr(a, "only_cells", None)
        _reviewed = bool(a.workspace) and bool(a.batch) and _ai_hold.is_reviewed(a.workspace, a.batch)
        if _only:
            _raw = Path(_only).read_bytes()
            _sha = hashlib.sha256(_raw).hexdigest()[:16]
            keep = {tuple(x.split("\t")[:2]) for x in _raw.decode("utf-8").splitlines() if x.strip() and not x.startswith("#")}
            print(f"--only-cells 清单 {_only}：{len(keep)} 行，sha256 前 16 位 {_sha}")
            _exp = getattr(a, "expect_sha", None)
            if _exp and not _sha.startswith(_exp):
                raise SystemExit(f"✗ 清单 sha {_sha} 与 --expect-sha {_exp} 不符：清单被改过，先停，找 GM2／WYG 核")
            _mx = getattr(a, "max_cells", None)
            if _mx and len(keep) > _mx:
                raise SystemExit(f"✗ 清单 {len(keep)} 行，多于 --max-cells {_mx}：先停")
            keep = {(v.zfill(2) if v.isdigit() else v, c) for v, c in keep}
            rows = [r for r in rows if (str(r["vol"]).zfill(2) if str(r["vol"]).isdigit() else str(r["vol"]), r["cell"]) in keep]
            if not rows:
                raise SystemExit("✗ --only-cells 清单里的格一个都没对上本批")
            print(f"--only-cells：只写清单内的 {len(rows)} 格")
        elif not _reviewed:
            raise SystemExit("✗ 真写要给 --only-cells <逐格清单.tsv（册\t格号）>，或这批已登已复核批（-w 给书的 workspace）：不许整批真写")
        from .release_write_guard import real_model_problem
        _rm = route_models_of(a)
        _al = bool(getattr(a, "model_alias", False))
        _bad = next((b for b in (real_model_problem(m, alias_ok=_al) for m in _rm) if b), None)
        if _bad:
            raise SystemExit("✗ apply：" + _bad)
        from .release_write_guard import _same_model_all
        if _same_model_all([m.lower() for m in _rm]):
            raise SystemExit("✗ apply：三路是同一个模型，只算一路文意证据，写入闸会整批拒。--route-models 按 A,B,C 三路写各自的模型（至少两个不同模型）")
        first = first_apply_of(Path(a.ledger), a.bookid)
        if first or (d / "sample.tsv").exists():          # 每本书第一次真写必须有过闸的抽样；之后的批次抽样可选，抽了就必须过闸
            why = check_sample(d, ap, sum(1 for r in rows if r["same"] or r.get("maj")))
            if why:
                raise SystemExit(f"✗ {'这本书第一次真写，' if first else ''}抽样闸不过：{why}")
    v2 = json.loads((Path(a.cv) / "config/near_groups/v2.json").read_text(encoding="utf-8"))["groups"]
    variant_groups = frozenset(g for g, x in v2.items() if x.get("type") == "variant")
    from ._cv import EventLog, feedback_root
    from .feedback.web_votes import latest_human
    held = latest_human(EventLog(feedback_root()).iter_all(), include_seed=False)
    st = mark_held(rows, held, variant_groups)
    for r in rows:                                   # maj 档同样不盖已有钉
        if r.get("maj") and r["cell"] in held:
            r["maj"] = False
    from .collect import carve_pairs_env
    from .feedback.majority import carve_config_problems
    bad_cfg = carve_config_problems({r["vol"] for r in rows if r["same"] or r.get("maj")}, a.book_name)
    if bad_cfg and not a.no_carve_config:
        raise SystemExit("✗ 刻形字对配置查不到，刻形守卫会无声放过：\n  " + "\n  ".join(bad_cfg) + "\n  补配置（书层 ref_carved_pairs、GUJI_CARVE_PAIRS、--book-name），或明知如此加 --no-carve-config")
    if bad_cfg:
        (d / "no_carve_config.txt").write_text("\n".join(bad_cfg) + "\n", encoding="utf-8")
        a.batch_note = "；无书层刻形字对配置（--no-carve-config）"
    from .feedback.majority import carve_empty_notes
    for line in carve_empty_notes({r["vol"] for r in rows if r["same"] or r.get("maj")}, a.book_name):
        print(line)
    carve_cache: dict[str, dict] = {}
    carve_of = lambda v: carve_cache.setdefault(v, carve_pairs_env(book=a.book_name, vol=v))
    st2 = vision_carve_hold(rows, existing_vision_reads({r["vol"] for r in rows if r["same"] or r.get("maj")}), carve_of)
    if st2:
        print(f"写前再核（看图读法／刻形字对）：{dict(st2)}")
    gp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    if st:
        print(f"写前再核：{dict(st)}")
    ns = argparse.Namespace(dir=str(d / "run"), batch=a.batch, subclass="A", model=a.model, route_models=",".join(route_models_of(a)) if (a.model or getattr(a, "route_models", None)) else None, model_alias=bool(getattr(a, "model_alias", False)), by="AI文意", products=a.products,
                            fetch=a.fetch, workspace=a.workspace, ws=getattr(a, "ws", None), apply=a.apply, sync=a.sync, note_extra=getattr(a, "batch_note", ""))
    rc = wenyi_batch.finish(ns)
    if a.apply and rc == 0:
        print(f"→ 请把这一行追加进花费账（记这本书已真写过）：{spend_line(str(d), 0)}\tapply:{a.bookid}\t{a.batch}")
    maj = [r for r in rows if r.get("maj")]
    if maj:
        mi = d / "majority_in.jsonl"
        mi.write_text("\n".join(json.dumps({"book": r["vol"], "cell": r["cell"], "u": r["u"], "group": r["group"],
                                            "trials": [{**{k: q.get(k) for k in ("char", "conf", "both", "isname")}, "model": m} for q, m in zip((r["a"], r["b"], r["c"]), route_models_of(a))], "model": a.model,
                                            "ref": r.get("ref"), "machine": r.get("machine"), "cand": r.get("cand"), "nbr": r.get("nbr") or {}, "lib1": r.get("lib1") or "", "ref_src": r.get("ref_src") or "", "book_id": r.get("book_id") or ""}, ensure_ascii=False)
                                for r in maj) + "\n", encoding="utf-8")
        argv = [str(mi), "--groups", ",".join(sorted({r["group"] for r in maj} & set(majority.GROUPS))), "--batch", a.batch + "-maj", "--out", str(d / "dry-maj.tsv")]
        if a.book_name:
            argv += ["--book-name", a.book_name]
        if bad_cfg:
            argv.append("--no-carve-config")
        if a.apply:
            argv.append("--apply")
        if getattr(a, "ws", None):
            argv += ["--ws", str(a.ws)]
        if getattr(a, "products", None):
            argv += ["--products", str(a.products)]
        rc = majority.main(argv) or rc
    return rc


def recheck_cells(cells: list[tuple[str, str]], info: dict[str, set[str]], reads: dict, carve_of, variants) -> list[tuple]:
    """已放行的多数票／文意格回查（只读）：cells＝[(格号, 放行字)]，info＝{格号: 该格库首位／整理本字／机器字}，用 `majority.hold_reason`
    的三道拦（看图读法相反、刻形字对、异体形不同）过一遍，→ [(格号, 放行字, 另一字们, 原因)]（只列被拦的）。"""
    from .feedback.majority import hold_reason
    out = []
    for cell, ch in cells:
        fields = {x for x in info.get(cell, ()) if x}
        oth = fields - {ch}
        if fields and ch not in fields:                       # 写串防线同一条（GM3 12-22）：放行字须在本格候选（字形前三／整理本／机器字）里
            out.append((cell, ch, "".join(sorted(fields)), "放行字不在本格候选内（疑写串）"))
            continue
        why = hold_reason(cell, cell.split(":")[0], ch, oth, reads, carve_of, variants, pair_machine_rule=False)       # recheck 只有合并候选集，没有单独的机器首选，太大／問間 那条不核
        if why:
            out.append((cell, ch, "".join(sorted(oth)), why))
    return out


def cmd_recheck(a) -> int:
    """`near-wenyi recheck <书id> --products <产物根>/<书id> --out <tsv> [--basis wenyi_majority,wenyi_2lu]`（只读）：
    取中心库里这本书 AI 级文意放行的格（`text_decision` extra.basis），用产物里的库首位（glyph_match 第一候选）、整理本字（align_ref）、
    机器字（seed_admit）补齐，再过三道拦，列出现在会被拦的格。不写库、不改事件；有人裁覆盖的格跳过。需先 `guji products pack fetch`。"""
    from .decisions_client import DecisionsClient
    from .reader_vote import reader_confirmed
    if not (a.bookid and a.products and a.out):
        raise SystemExit("✗ recheck 要 <书id> --products <产物根>/<书id> --out <tsv>")
    basis = [b for b in (a.basis or "wenyi_majority,wenyi_2lu").split(",") if b]
    human: set[str] = set()
    if a.cells:                                    # 本机还没推库的放行格：--cells <tsv>（格号\t放行字）代替查中心库
        cells = [tuple(x.split("\t")[:2]) for x in Path(a.cells).read_text(encoding="utf-8").splitlines() if x.count("\t") >= 1 and x.split("\t")[0].count(":") == 3]
        return _recheck_run(a, cells, human)
    # 取数口径（CV0 12-22：中心库被全表扫描拖慢）：只用 /v1/decision/list 按 seq 翻页，串行、页间停顿；不用 LIKE 扫 extra、不逐格查，筛选在本机做。
    import time
    cl = DecisionsClient()
    latest: dict[str, tuple] = {}
    for level in ("ai", "human", "reader"):
        cur = 0
        while True:
            rows, cur, more = cl.rows_page(a.bookid, since_seq=cur, level=level)
            for r in rows:
                if r.get("kind") != "confirm":
                    continue
                if level == "human" or (level == "reader" and reader_confirmed(r)):    # 网站票先记 reader 级，land-web 核过才置 confirmed=1，同样算人裁（Web 12-24）
                    human.add(r["cell_key"])
                    continue
                if level == "reader":
                    continue
                ex = r.get("extra") if isinstance(r.get("extra"), dict) else {}
                if ex.get("basis") in basis and (r["cell_key"] not in latest or r["ts"] > latest[r["cell_key"]][1]):
                    latest[r["cell_key"]] = (r.get("value"), r["ts"])
            if not more:
                break
            time.sleep(0.5)
    for k in list(latest):
        if k in human:
            del latest[k]
    return _recheck_run(a, [(k, v[0]) for k, v in sorted(latest.items())], human)


def _coord_ref(products, vol, cell) -> str:
    """align_ref 的 chars 没有这格整理本字时退到 coord.ref_char（12-24 公共读法，CV4 656）；读不到返回空。"""
    try:
        from .alt_cut import align_ref_alt
        from .ref_read import ref_chars
        pg = int(str(cell).split(":")[1])
        from .ai_hold import _alt_col_of
        if _alt_col_of(Path(products) / vol, ":".join(str(cell).split(":")[1:4])):
            return ""          # 备选切法列：这里只有书文格号没有 u，号可能差一格，不取（CV0 12-25）
        return ref_chars(align_ref_alt(Path(products) / vol, f"p{pg:04d}.json"), [cell]).get(cell) or ""
    except Exception:  # noqa: BLE001
        return ""


def _recheck_run(a, cells: list[tuple[str, str]], human: set[str]) -> int:
    from .feedback.majority import existing_vision_reads, registry_variant_pairs
    from .final_review import pack
    from .collect import carve_pairs_env
    info: dict[str, set[str]] = {}
    byvol: dict[str, list[str]] = collections.defaultdict(list)
    for cell, _ in cells:
        byvol[cell.split(":")[0]].append(cell)
    for vol, ids in sorted(byvol.items()):
        try:
            seed, align, _, gm = pack._load_steps(a.products, vol)
        except Exception as e:  # noqa: BLE001
            print(f"⚠ {vol} 册产物读不了（{type(e).__name__}），这册 {len(ids)} 格没核（先 guji products pack fetch）", file=sys.stderr)
            continue
        smap = {x["id"]: x for pg in seed.values() for col in pg["columns"] for x in col.get("chars", [])}
        for cell in ids:
            g = gm.get(cell) or {}
            cand = [(x.get("char") if isinstance(x, dict) else x[0]) for x in (g.get("candidates") or [])[:3]]     # 字形前三（GM3 12-22：库首位不够，户戸 要看前三）
            _a = align.get(cell) or {}
            info[cell] = {*(cand), _a.get("align_char") or _coord_ref(a.products, vol, cell), (smap.get(cell) or {}).get("char") or ""} - {""}
    miss = [k for k, _ in cells if not info.get(k)]
    reads = existing_vision_reads(set(byvol))
    cc: dict = {}
    carve_of = lambda v: cc.setdefault(v, carve_pairs_env(book=a.book_name or a.bookid, vol=v))
    hits = recheck_cells(cells, info, reads, carve_of, registry_variant_pairs())
    Path(a.out).write_text("格号\t放行字\t另一字们（库首位／整理本／机器）\t原因\n" + "".join("\t".join(h) + "\n" for h in hits), encoding="utf-8")
    print(f"{a.bookid}：AI 级文意放行 {len(cells)} 格（已剔人裁覆盖 {len(human & {k for k, _ in cells})}），产物里查不到库首位／整理本 {len(miss)} 格，现在会被拦 {len(hits)} 格 → {a.out}（只读，没改任何东西）")
    return 0


def readback_cells(rows: list[dict], book_text: Path, canon=None) -> tuple[list[tuple], collections.Counter]:
    """写后读回（只读）：放行格（gate 行：vol／cell／u／放行字）对 book-text 现字。→ (没落的 [(格号, 放行字, 现字, 原因)], 计数)。
    AI 级 confirm 不会自己进 book-text：要 `guji feedback land-web --include-ai --from-batch <批>`（或 collect）落字；
    book-text 里仍是 □＋lacuna＝待审占位没动（12-22 三史／全唐文 12-15 批大量没落，脉经 11 格同因）。"""
    cache: dict[str, dict | None] = {}
    bad, st = [], collections.Counter()
    for r in rows:
        if not (r.get("same") or r.get("maj")):
            continue
        ch = r.get("major") or r.get("ai")
        vol = str(r["vol"])
        if vol not in cache:
            fn = book_text / f"{vol}.char.json"
            cache[vol] = None if not fn.exists() else {x["u"]: x for pg in json.loads(fn.read_text(encoding="utf-8"))["pages"] for col in pg["columns"] for x in col["cells"]}
        m = cache[vol]
        if m is None:
            st["册缺（book-text 里没这册）"] += 1
            continue
        x = m.get(r.get("u"))
        if x is None:
            st["u 不在 book-text"] += 1
        elif not x.get("lacuna") and x.get("c") in {ch, (canon(ch, vol) if canon else ch)}:      # 写前按本书码位表落规范字（canon_release），读回也认规范字
            st["已落"] += 1
        else:
            st["没落"] += 1
            bad.append((r["cell"], ch, x.get("c") or "", "待审占位 □（lacuna），AI 级决定还没落字" if x.get("lacuna") else "现字与放行字不同（后来被别的裁定改过？）"))
    return bad, st


def cmd_readback(a) -> int:
    """写后读回（只读）：本批放行格在 book-text（或 3a 重放后的 staging 目录）里是不是真是放行字。没落的格列出，并提示补落命令。"""
    d = Path(a.dir)
    gp = _agg_path(d) if _agg_path(d).exists() else (d / "gate.json" if (d / "gate.json").exists() else d / "run" / "gate.json")
    from .charnorm import codepoints_of, load_norm
    from .codepoint_canon import canon_release
    norms: dict = {}

    def canon(ch, vol):
        if vol not in norms:
            try:
                norms[vol] = load_norm(None, codepoints_of(a.workspace, vol)) if a.workspace else load_norm(None)
            except Exception:  # noqa: BLE001      读不到本书码位表：同 wenyi_batch，退回不带书表的归一
                norms[vol] = load_norm(None)
        return canon_release(ch, norms[vol], level="ai") or ch
    bt_dir = Path(getattr(a, "staging", None) or a.book_text)
    is_staging = bool(getattr(a, "staging", None)) or (bt_dir / "_staging_meta.json").exists()
    bad, st = readback_cells(json.loads(gp.read_text(encoding="utf-8")), bt_dir, canon)
    print("  ".join(f"{k}：{v}" for k, v in st.items()))
    if a.out:
        Path(a.out).write_text("格号\t放行字\t现字\t原因\n" + "".join("\t".join(b) + "\n" for b in bad), encoding="utf-8")
    if bad:
        if is_staging:
            print(f"✗ {len(bad)} 格没落进 staging 书文（{a.out or '加 --out 看清单'}）。请确认已重跑末步 char_decide 标新 ★main 并刷新 `guji text stage-export`，再读回一遍")
        else:
            print(f"✗ {len(bad)} 格没落进 book-text（{a.out or '加 --out 看清单'}）。补落：`guji feedback land-web --include-ai --from-batch <批名> --apply`（先不带 --apply 干跑），再读回一遍；"
                  "写了没落等于没写")
        return 1
    print("✓ 全部已落")
    return 0


def add_parser(sub) -> None:
    p = sub.add_parser("near-wenyi", help="退回待审的形近易混对／文意组格：scan→prep→(三路盲判)→agg→apply 一条龙")
    p.add_argument("action", choices=["scan", "prep", "agg", "sample", "apply", "estimate", "recheck", "readback"])
    p.add_argument("bookid", nargs="?", help="scan：书 id")
    p.add_argument("--vols"); p.add_argument("--vol-width", type=int, dest="vol_width"); p.add_argument("--cv"); p.add_argument("--out")
    p.add_argument("--from-pack", dest="from_pack", default=None, help="scan：本地产物根（不连 D1 /v1/web/pending-doc，从 ★main 包直接挑未放行格；3a 在 3d 前跑时用）")
    p.add_argument("--cells", help="recheck：本机还没推库的放行格 TSV（格号<TAB>放行字），给了就不查中心库"); p.add_argument("--dir"); p.add_argument("--book-text", dest="book_text"); p.add_argument("--staging", dest="staging", default=None, help="prep／readback：本地 staging 书文目录（含 <册>.char.json，未进 book-text 时替代 --book-text，并自动启用 --pre-launch）"); p.add_argument("--pre-launch", dest="pre_launch", action="store_true", help="prep：未上站新册模式（不查 D1 pending_live／fill_first_choice，按 staging 的 □ 与包内未放行判邻格）"); p.add_argument("--ws", default=None); p.add_argument("--fill-list", dest="fill_list", default=None); p.add_argument("--fill-book", dest="fill_book", default=None); p.add_argument("--no-nbr-mask", dest="no_nbr_mask", action="store_true")
    p.add_argument("--chunk", type=int, default=CHUNK); p.add_argument("--width", type=int, default=25)
    p.add_argument("--batch"); p.add_argument("--model", default=None, help="apply：真实模型名（必填，如 claude-sonnet-5-5；claude-session 等占位不认）"); p.add_argument("--route-models", dest="route_models", default=None, help="apply：A,B,C 三路各自的真实模型名，逗号分隔，至少两个不同模型"); p.add_argument("--model-alias", dest="model_alias", action="store_true", help="apply：--model 写的是别名 sonnet／opus／haiku（完整型号未核实），记 model_alias"); p.add_argument("--apply", action="store_true", help="apply：真写（缺省干跑）")
    p.add_argument("--products"); p.add_argument("--fetch", action="store_true"); p.add_argument("-w", "--workspace", default=None)
    p.add_argument("--expect-sha", dest="expect_sha"); p.add_argument("--max-cells", dest="max_cells", type=int); p.add_argument("--only-cells", dest="only_cells", help="apply：逐格清单（册<TAB>格号），真写只写清单内的格"); p.add_argument("--sync", action="store_true"); p.add_argument("--basis", help="recheck：extra.basis，逗号分隔（缺省 wenyi_majority,wenyi_2lu）"); p.add_argument("--spent-so-far", type=float, dest="spent_so_far", help="prep：全局花费账已累计的美元（必填，无缺省）"); p.add_argument("--book-name", dest="book_name", help="apply：书名（全唐文／史記／脉经读 tools/dianjiao/carve_pairs/<书名>.tsv）"); p.add_argument("--no-carve-config", action="store_true", dest="no_carve_config", help="apply：书层没有刻形字对配置也继续（会记进备注）"); p.add_argument("--ledger", help="apply：花费账 TSV 路径（查这本书先前有没有 apply 记录；没有就必须有过闸的 sample.tsv）"); p.add_argument("--over-budget", action="store_true", dest="over_budget", help="prep：估算超过 30 美元也出材料（须先报）")


def _cmd(a) -> None:
    if a.action == "scan":
        if not (a.bookid and a.vols and a.vol_width and a.cv and a.out):
            raise SystemExit("✗ scan 要 <书id> --vols --vol-width --cv <cv 仓> --out <目录>")
        sys.exit(cmd_scan(a))
    if a.action == "recheck":
        sys.exit(cmd_recheck(a))
    if a.action == "readback":
        if not (a.dir and (a.book_text or a.staging)):
            raise SystemExit("✗ readback 要 --dir <本批目录> --book-text <书目录>（或 --staging <暂存目录>）")
        sys.exit(cmd_readback(a))
    if not a.dir:
        raise SystemExit("✗ 要 --dir <scan 的输出目录>")
    if a.action == "prep":
        if not (a.book_text or a.staging):
            raise SystemExit("✗ prep 要 --book-text <书目录，含 <册>.char.json>（或 --staging <暂存目录>）")
        sys.exit(cmd_prep(a))
    sys.exit({"agg": cmd_agg, "sample": cmd_sample, "apply": cmd_apply, "estimate": cmd_estimate}[a.action](a))


COMMANDS = {"near-wenyi": (add_parser, _cmd)}
