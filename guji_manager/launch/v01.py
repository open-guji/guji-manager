#!/usr/bin/env python3
"""一册出 v0.1：判停 → 收口单 → 导出 → book-text 加章 → 校验，一条命令串起来。

全唐文 004（2026-11-08）手工走 S4 收口＋S14 入库时，要串 6～7 个脚本、手改 book-text 三个文件；
本脚本把能机器做的都做了（含第五步产物 `guji output export md`＋`guji pipeline collate`，原 Step9，close-check 第 12 项要），只在两处停下：
  1. 判停：待审格里有「算法再处理」类（切分对位、切分缺陷、列宽出带……）就停，列出格号、按页归并，
     不往下导出——这正是 S4「还有算法再处理就不出 v0.1」。
  2. 推东西（中心库、R2、book-text 远端、网站）一律不做，末尾打印要跑的命令。

用法（cv 的 venv；PYTHONPATH 带 guji-manager；沙箱产物根）：
  GUJI_PRODUCTS_DIR=<沙箱> python guji launch prepare（本模块） -w <工作区> --book 004 --label <main 包标签> \
      --book-text <book-text 检出> --title 卷三至卷六 [--gate-only] [--force]

产出 <工作区>/reports/<册>/_v01/：cells.tsv、summary.json、交接单.md（剩余格默认全「留人审」，
Sheldon 11-05 定收口单只有 放行／留人审／算法再处理 三去向，机器没把握的格预选留人审）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import date
from pathlib import Path

# 这些原因是切分／版面的毛病，算法能修（改册配置、格位表、换 cv），出 v0.1 前要再跑一轮
ALGO = {"seg_defect", "col_width_out_of_band", "machine_changed"}
# 参校本没对齐（用户 12-24 13:45 PST「改为只算待审、不挡首发」）：只算待审、留人审，不判停；条数单列在汇总里（算进待审率，不悄悄消失）
UNALIGNED = {"seg_col_unaligned", "seg_page_unaligned"}
UNALIGNED_FATE = "留人审（参校未对齐，只算待审）"
# 单页零星残留（用户 12-08 同意）：同页算法再处理格 ≤ SOFT_MAX 且全是 seg_defect（空页墨点、残缺字）→ 转留人审，不判停；
# 整页整列没对位（seg_col_unaligned／seg_page_unaligned 等）或同页多格仍判停
SOFT_MAX = 3


def first_entry_rows(rows: list) -> list:
    """第一次进库的字：lib_missing 且本书库 0 例（detail 以 all_zero 开头）。2c 判停看过关线（``first_entry_verdict``；原 12-15 复盘要求清零，2027-01-01 用户改为压到低水平）。"""
    return [x for x in rows if x["reason"] == "lib_missing" and str(x.get("detail", "")).startswith("all_zero")]


# 2c 过关线（用户 2027-01-01 定：不再要求清零，压到低水平即可；认不出的字本步清不掉）：
# 单册残余 ≤ 15 格、同一个字 ≤ 5 格（批内「残余 ≤ 本批待审 1%」见 plugins/guji/scripts/first_entry_batch.py，单册闸看不到整批）。
# 每个残余格须在收口单写明去处（转 2d 形近字／转改字或 3a／认不出留待审），闸数不了这一条。
FIRST_ENTRY_MAX_VOL = 15
FIRST_ENTRY_MAX_CHAR = 5


def first_entry_verdict(rows: list, max_vol: int = FIRST_ENTRY_MAX_VOL, max_char: int = FIRST_ENTRY_MAX_CHAR,
                        routed: set | None = None) -> dict:
    """2c 过关线：{ok, n, over_vol, over_chars:{字: 格数}, max_vol, max_char, routed}。n=0 恒过。
    ``routed``：已转走的格号（转 2d 形近字、转改字或 3a，收口单写了去处）——不算进 2c 残余，由接收的那一步自己的闸管。"""
    routed = routed or set()
    all_fe = first_entry_rows(rows)
    fe = [x for x in all_fe if x.get("cell") not in routed]
    per = Counter(x["ref"] for x in fe if x["ref"])
    over_chars = {c: k for c, k in per.most_common() if k > max_char}
    over_vol = len(fe) > max_vol
    return {"ok": not over_vol and not over_chars, "n": len(fe), "over_vol": over_vol,
            "over_chars": over_chars, "max_vol": max_vol, "max_char": max_char, "routed": len(all_fe) - len(fe)}


def lib_count_fn(ws: Path, text_id: str):
    """本书刻例数：优先中心库导出的 glyph_store/exemplars.jsonl（不含借库），没有再读 glyph.db。"""
    home = Path(os.environ.get("GUJI_DATA_HOME", Path.home() / ".guji-data"))
    ex = home / os.environ.get("GUJI_DATA_BRANCH", "main") / text_id / "output/glyph_store/exemplars.jsonl"
    if ex.exists():
        n = Counter(json.loads(l)["char"] for l in ex.open(encoding="utf-8") if l.strip())
        return (lambda ch: n.get(ch, 0)), ex
    db = ws / "output/glyph.db"
    return None, (db if db.exists() else None)


def gate(products: Path, book: str, ws: Path, text_id: str, out: Path, label: str | None = None) -> dict:
    from guji_manager.review import reasons as RS
    from guji_manager.review.pending_reason import specs
    fn, src = lib_count_fn(ws, text_id)
    if src is None:     # 没有字形库：反推会把字类格标成 stage_missing、ref_ocr_diff 等也可能标偏（真库下第一命中是 lib_sparse_dissent，CV4 12-24）
        from guji_manager import waive as _waive
        if not _waive.on("v01_allow_no_glyphdb"):
            raise SystemExit(f"✗ {book}：没有字形库（exemplars.jsonl／{ws / 'output/glyph.db'}），待审原因不可靠，不写。"
                             "先 `guji db pull -w <工作区>` 带上字形库；确无字形库才加 --waive v01_allow_no_glyphdb=<理由> --ticket <号>（报表标「原因不可靠」）。")
        print(f"⚠ {book}：缺字形库，待审原因不可靠（已放行 v01_allow_no_glyphdb）", file=sys.stderr)
    if fn is not None:
        RS.lib_counts = lambda _p: fn
    # 原因归类要读 SQLite：传 exemplars.jsonl 进去读不了，lib_missing 就没有细分（all_zero 永远数不出来，2c 判停等于没有）
    db = ws / "output/glyph.db"
    if db.exists() and db.stat().st_size:
        src_db = db
    else:
        src_db = src
        if fn is not None:          # 没有 glyph.db：按本书刻例数细分，借库有无看不出，一律当没有（宁可多拦）
            RS.lib_split_counts = lambda _p: (lambda ch: (fn(ch), 0))
    sp = specs()
    from guji_manager import seg_verified as SV
    sv = SV.load(ws, book, label)             # 书仓 seg-verified/<册>.txt；有效就以它为准（产物根旧文件另提示）
    legacy = RS._verified_cells(Path(products) / book)      # 产物根旧文件 12-28 起停用：读到只提示，不扣
    if legacy:
        sv.notes.append(f"seg-verified：产物根的旧文件 {book}/seg-verified.txt（{len(legacy)} 行）已停用、不再生效；请改放书仓 seg-verified/{book}.txt（新格式见 seg_verified.py）")
    for t in sv.notes:
        print("⚠ " + t, file=sys.stderr)
    _kw = {} if sv.cells is None else {"seg_verified": sv.cells}      # 没有书仓清单时调用形状不变
    cells = RS.book_cells(products, book, **_kw)
    doc = {"cells": [{"cell": f"{book}:{k}", "why": c.doubts} for k, c in cells.items()]}
    res = RS.reasons_for_pending(doc, products, book, glyph_db=src_db, **_kw)
    sv_stat = None
    if sv.cells:       # 有书仓清单（有扣的格）：再跑一遍不扣清单，原始计数一起报（免得缺陷被人工划掉看不出）
        raw_cells = RS.book_cells(products, book, seg_verified=set())
        raw_res = RS.reasons_for_pending({"cells": [{"cell": f"{book}:{k}", "why": c.doubts} for k, c in raw_cells.items()]},
                                         products, book, glyph_db=src_db, seg_verified=set())
        _sd = lambda rr: {k for k, (r_, _d) in rr.items() if r_.value == "seg_defect"}
        raw_sd, now_sd = _sd(raw_res), _sd(res)
        _col = lambda ks: {":".join(k.split(":")[1:3]) for k in ks}
        sv_stat = {"source": sv.source, "lines": sv.n_lines,
                   "seg_defect_raw": len(raw_sd), "seg_defect": len(now_sd),
                   "cells_removed": len(raw_sd - now_sd), "cols_removed": len(_col(raw_sd) - _col(now_sd)),
                   "changed_reasons": dict(Counter(raw_res[k][0].value for k in raw_res if k in res and raw_res[k][0] != res[k][0])),   # 只应有 seg_defect
                   "by": sv.meta.get("核对人", ""), "date": sv.meta.get("日期", ""), "basis": sv.meta.get("依据", ""),
                   "ai_basis_cells_removed": (len(raw_sd - now_sd) if sv.meta.get("依据") == "AI看图" else 0),
                   "not_ok_lines": len(sv.kept),
                   "top20_cols_removed": sorted(_col(raw_sd) - _col(now_sd), key=lambda x: [int(t) if t.isdigit() else 0 for t in x.split(":")])[:20]}
    rows = []
    for cell, (r, d) in sorted(res.items(), key=lambda kv: [int(x) if x.isdigit() else 0 for x in kv[0].split(":")]):
        s = sp.get(r) or sp.get(r.value) or {}
        g = (lambda k: s.get(k) if isinstance(s, dict) else getattr(s, k, None))
        c = cells.get(cell.split(":", 1)[1]) or cells.get(cell)
        _dd = d or ""
        if sv.cells is not None and r.value != "seg_defect":
            _k = cell.split(":", 1)[1] if ":" in cell else cell
            if _k in sv.cells or _k.rsplit(":", 1)[0] in sv.cells:      # 被清单盖住、因别的原因仍待审：留「已核切分」备注（不为此开卡）
                _dd = (_dd + "；" if _dd else "") + f"已核切分（{sv.meta.get('核对人', '')}，{sv.meta.get('依据', '')}，{sv.meta.get('日期', '')}）"
        rows.append({"cell": cell, "reason": r.value, "category": str(g("category") or ""),
                     "owner": str(g("owner") or ""), "detail": _dd,
                     "char": (c.char or "") if c else "", "ref": (c.ref or "") if c else "",
                     "fate": "算法再处理" if r.value in ALGO else (UNALIGNED_FATE if r.value in UNALIGNED else "留人审")})
    out.mkdir(parents=True, exist_ok=True)
    with (out / "cells.tsv").open("w", encoding="utf-8") as f:
        f.write("cell\tpending_reason\tcategory\towner\tdetail\tchar\tref\t去向\n")
        for x in rows:
            f.write("\t".join([x["cell"], x["reason"], x["category"], x["owner"], x["detail"], x["char"], x["ref"], x["fate"]]) + "\n")
    if os.environ.get("GUJI_V01_ALIGN_GATE") == "1":        # 缺省关（首发口径要用户定）：未对位·待审的页（列）转留人审
        align_relief(products, book, rows)
    if sv.recorded:        # AI 看图清单只记录、不扣：首发报告里列条数和列号（没有人看过）
        _ai_cols = sorted({":".join(k.split(":")[:2]) for k in sv.recorded}, key=lambda x: [int(t) if t.isdigit() else 0 for t in x.split(":")])
        print(f"seg-verified：依据=AI看图的清单 {len(sv.recorded)} 格／{len(_ai_cols)} 列只记录、不扣（没有人看过）：{'、'.join(_ai_cols[:20])}", file=sys.stderr)
    pg = defaultdict(list)
    for x in rows:
        if x["fate"] == "算法再处理":
            pg[x["cell"].split(":")[1]].append(x)
    for xs in pg.values():
        if len(xs) <= SOFT_MAX and all(x["reason"] == "seg_defect" for x in xs):
            for x in xs:
                x["fate"] = "留人审（单页零星切分残留）"
    algo = [x for x in rows if x["fate"] == "算法再处理"]
    unal = [x for x in rows if x["reason"] in UNALIGNED]
    by_page = defaultdict(list)
    for x in algo:
        by_page[int(x["cell"].split(":")[1])].append(x)
    summ = {"book": book, "label": label, "n": len(rows), "by_reason": dict(Counter(x["reason"] for x in rows).most_common()),
            "algo": len(algo), "unaligned": len(unal), "unaligned_pages": sorted({int(x["cell"].split(":")[1]) for x in unal}),
            "first_entry": len(first_entry_rows(rows)),
            "first_entry_chars": sorted({x["ref"] for x in first_entry_rows(rows) if x["ref"]}),
            "algo_pages": {p: [f'{x["cell"]} {x["reason"]} {x["char"]}' for x in v] for p, v in sorted(by_page.items())},
            "lib_counts_from": str(src) if src else None,
            "reasons_reliable": src is not None,
            "seg_verified": sv_stat, "seg_verified_notes": sv.notes,
            "seg_verified_ai_recorded": {"cells": len(sv.recorded), "cols": sorted({":".join(k.split(":")[:2]) for k in sv.recorded}),
                                         "by": sv.meta.get("核对人", ""), "date": sv.meta.get("日期", "")} if sv.recorded else None}
    if sv_stat:
        print(f"seg-verified：清单（{sv_stat['source']}，{sv_stat['lines']} 行，{sv_stat['by']} {sv_stat['date']} {sv_stat['basis']}）扣掉 seg_defect "
              f"{sv_stat['cells_removed']} 格／{sv_stat['cols_removed']} 列；原始计数 {sv_stat['seg_defect_raw']} → 现 {sv_stat['seg_defect']}；"
              f"前 20 列：{'、'.join(sv_stat['top20_cols_removed'])}", file=sys.stderr)
        if sv_stat["basis"] == "AI看图":
            print(f"  其中依据为 AI 看图的 {sv_stat['ai_basis_cells_removed']} 格（单独计数）", file=sys.stderr)
    (out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"rows": rows, "summary": summ}


def align_relief(products: Path, book: str, rows: list) -> int:
    """判停改认 align-gate（`seg_align_gate`，只看切分侧证据）：seg_page_unaligned／seg_col_unaligned 的格，所在页（S01）或列（S02）
    被判「未对位·待审」（切分无恙、只是整理本对不上位）就从「算法再处理」转「留人审」；判「疑切分」的照旧停。
    同一格号只认它自己那页／列的结论；别的算法原因（seg_defect、col_width_out_of_band 等）不动。返回转了几格。"""
    from guji_manager import seg_align_gate as ag
    ok_keys = {r["key"] for r in ag.run([book], products, read={}) if r.get("verdict") == "未对位·待审"}
    n = 0
    for x in rows:
        if x["fate"] != "算法再处理" or x["reason"] not in ("seg_page_unaligned", "seg_col_unaligned"):
            continue
        parts = x["cell"].split(":")                       # 册:页:列:格
        page_key, col_key = ":".join(parts[:2]), ":".join(parts[:3])
        if page_key in ok_keys or col_key in ok_keys:
            x["fate"] = "留人审（未对位·待审，align-gate）"
            n += 1
    return n


def _u_map_skip_stacked(book: str, cells: Iterable[str]) -> dict[str, int]:
    """同 `u_stamp.u_map`，但叠格在账里拆成 `.1`/`.2`（如康熙圆圈笔画数 `05:22:3:8` → `05:22:3:8.1`、`.2`）时，
    跳过裸格号（不误抛 UidMissing，也不借用 .1 的 u）。其余缺号照旧抛 `UidMissing`。"""
    from guji_manager.u_stamp import _cell_ref, _ledger, u_map
    led = _ledger(book)
    cur = led.current() if led is not None and led.exists else None
    if cur is None:
        return u_map(book, cells)
    keep, skipped = [], 0
    for c in cells:
        bare = str(c).split(":", 1)[1] if str(c).count(":") == 3 else str(c)
        full = f"{book}:{bare}"
        if full not in cur and f"{full}.1" in cur:
            skipped += 1
            continue
        keep.append(c)
    if skipped:
        print(f"ℹ {book}：{skipped} 个叠格在身份账里已拆成 .1/.2，跳过裸格号查 u", file=sys.stderr)
    return u_map(book, keep, ref=_cell_ref())


def blank_open_pending(products: Path, book: str, text_id: str, out: Path) -> dict:
    """首次导出 v0.1 时认中心库待审（GM2 12-24，总管令）：格上有开着的待审卡、又没有本人裁定的，一律出 □。

    做法：在**沙箱产物包**（``GUJI_PRODUCTS_DIR`` 里取来的那份，不是 R2 上的包）的 ``char_decide`` 里把这些格改成未放行
    （``admit=False``、``pending_reason=open_pending_card``），导出时走原来的未放行→□ 路径，阙文、往返检查都一致。
    只用于从没发布过的册（book-text 现行里已有这一章就拒，那样仍是「待审保书文」）。
    对卡：卡有 u 就按账里 格→u 对，卡没有 u 才按格号对；卡的 u 与格的 u 不一致、或卡指的格包里没有，列进 unmatched，不猜。
    本人裁定（level=human／reader 的裁定）过的格不动，列进 skipped_human。报告写 ``blank_by_pending.tsv``。"""
    import glob
    from guji_manager.decisions_client import DecisionsClient
    from guji_manager.pending_stats import load_items
    cards = load_items(text_id, text_id, {int(book)}, settled=True).get(f"{int(book):03d}", {}).get("cells", [])
    from guji_manager.products_io import decide_pages, layer as _layer
    files = [str(f) for f in decide_pages(products, book)]       # 新旧目录名都认
    cells: dict[str, tuple[str, dict, dict]] = {}          # 格号(不带册) → (文件, 整份 json, 格)
    docs: dict[str, dict] = {}
    for fp in files:
        d = docs[fp] = json.loads(Path(fp).read_text(encoding="utf-8"))
        for col in _layer(d)["columns"]:
            for x in col["chars"]:
                bare = str(x["id"]).split(":", 1)[1] if str(x["id"]).startswith(f"{book}:") else str(x["id"])
                cells[bare] = (fp, d, x)
    ids = _u_map_skip_stacked(book, list(cells))
    human_u, human_key = set(), set()
    dc = DecisionsClient()
    for level in ("human", "reader"):
        cur = 0
        while True:
            rows, cur, more = dc.rows_page(text_id, since_seq=cur, level=level, book=str(book))
            for r in rows:
                if r.get("u") is not None:
                    human_u.add(int(r["u"]))
                elif r.get("cell_key"):
                    human_key.add(str(r["cell_key"]).split(":", 1)[-1] if str(r["cell_key"]).count(":") == 3 else str(r["cell_key"]))
            if not more:
                break
    hit, unmatched, skipped = [], [], []
    for c in cards:
        key = str(c.get("cell") or "")
        key = key.split(":", 1)[1] if key.count(":") == 3 else key
        u = c.get("u")
        if key not in cells:
            unmatched.append((key, u, c.get("id"), "包里没有这个格"))
            continue
        cu = ids.get(key)
        if u is not None and cu is not None and int(u) != int(cu):
            unmatched.append((key, u, c.get("id"), f"卡的 u {u} 与账里这格的 u {cu} 不一致"))
            continue
        if (u is not None and int(u) in human_u) or (cu is not None and cu in human_u) or key in human_key:
            skipped.append((key, cu, c.get("id"), "本人裁定过"))
            continue
        fp, d, x = cells[key]
        if x.get("admit") is False or not x.get("char"):
            continue                                   # 本来就是 □／没字，不用动
        hit.append((key, cu, c.get("id"), x.get("char"), x.get("pending_reason") or ""))
        x["admit"] = False
        x["pending_reason"] = x.get("pending_reason") or "open_pending_card"
    for fp in {cells[k[0]][0] for k in hit}:
        Path(fp).write_text(json.dumps(docs[fp], ensure_ascii=False), encoding="utf-8")
    out.mkdir(parents=True, exist_ok=True)
    with (out / "blank_by_pending.tsv").open("w", encoding="utf-8") as fh:
        fh.write("类\t格号\tu\t卡\t包字\t说明\n")
        for k, u, i, ch, why in hit:
            fh.write(f"变□\t{k}\t{u or ''}\t{i}\t{ch}\t{why}\n")
        for k, u, i, why in unmatched:
            fh.write(f"对不上\t{k}\t{u or ''}\t{i}\t\t{why}\n")
        for k, u, i, why in skipped:
            fh.write(f"没动\t{k}\t{u or ''}\t{i}\t\t{why}\n")
    return {"cards": len(cards), "blanked": len(hit), "unmatched": len(unmatched), "skipped_human": len(skipped)}


def _row_basis_class(r: dict) -> str | None:
    """中心库事件行里的 basis_class（载荷 p.basis_class；extra 可能是 dict 或 JSON 串）。"""
    ex = r.get("extra")
    if isinstance(ex, str):
        try:
            ex = json.loads(ex)
        except ValueError:
            ex = {}
    ex = ex if isinstance(ex, dict) else {}
    pl = ((ex.get("_ev") or {}).get("p") or {}) if isinstance(ex.get("_ev"), dict) else {}
    return pl.get("basis_class") or ex.get("basis_class") or r.get("basis_class")


def _row_flag(r: dict, name: str):
    """事件行载荷里的布尔标记（如 landed_only）；读不出＝None。"""
    ex = r.get("extra")
    if isinstance(ex, str):
        try:
            ex = json.loads(ex)
        except ValueError:
            ex = {}
    ex = ex if isinstance(ex, dict) else {}
    pl = ((ex.get("_ev") or {}).get("p") or {}) if isinstance(ex.get("_ev"), dict) else {}
    return pl.get(name) or ex.get(name) or r.get(name)


def _row_vol(r: dict) -> str | None:
    """事件行属于哪一册（册号混写 2／02／002 按数值归一）：先看 cell_key 首段（书 ID 写错的行也靠它），再看 book 列。"""
    for v in (str(r.get("cell_key") or "").split(":", 1)[0], str(r.get("book") or "")):
        if v.isdigit():
            return str(int(v))
    return None


def _assert_one_vol(rows, who: str) -> None:
    """u 每册各自编号：传进来的行里有两个以上的册就直接报错（GM2 12-27，只按 u 对会跨册撞号、误挡或漏挡）。"""
    vols = {v for v in (_row_vol(r) for r in rows) if v is not None}
    if len(vols) > 1:
        raise ValueError(f"{who} 的行含多个册 {sorted(vols, key=int)[:6]}：u 每册各自编号，要按册分开调用")


def latest_ai_confirms(ai) -> dict[int, dict]:
    """各 u 最新的 AI 级单字 confirm 事件（blank_unbacked_ai 与换包 swap 共用，GM2 12-25：别各写一份判断）。
    只收单册的行；多册直接报错（12-27）。"""
    ai = list(ai)
    _assert_one_vol(ai, "latest_ai_confirms")
    latest: dict[int, dict] = {}
    for r in ai:
        if r.get("kind") != "confirm" or r.get("unit", "cell") != "cell" or r.get("u") is None or len(str(r.get("value") or "")) != 1:
            continue
        u = int(r["u"])
        if u not in latest or (str(r.get("ts")), int(r.get("seq") or 0)) > (str(latest[u].get("ts")), int(latest[u].get("seq") or 0)):
            latest[u] = r
    return latest


def human_ruled_u(rows) -> set[int]:
    """护住 AI 字的人裁 u：只算下了字结论的（kind=confirm 且带 value）；切分不好（seg_defect）等不是字裁定，不护（GM4 02fa6e1e；首发与换包共用）。"""
    rows = list(rows)
    _assert_one_vol(rows, "human_ruled_u")
    return {int(r["u"]) for r in rows if r.get("u") is not None and r.get("kind", "confirm") == "confirm" and r.get("value")}


def _jiazhu_row_fails_s25(r: dict, char) -> bool:
    """事件行是夹注半格（cell_key 末位 a／b）且 ``ai_hold.jiazhu_ai_allowed`` 不放（没 ctx、没 §25 第二证据、异体、挂标记…）。"""
    key = str(r.get("cell_key") or r.get("key") or "")
    if not key or key.count(":") != 3 or key[-1:] not in "ab":
        return False
    ex = r.get("extra")
    if isinstance(ex, str):
        try:
            ex = json.loads(ex)
        except ValueError:
            ex = {}
    ex = ex if isinstance(ex, dict) else {}
    pj = {**{k: v for k, v in ex.items() if k != "_ev"}, **(((ex.get("_ev") or {}).get("p")) or {})}
    from guji_manager.ai_hold import jiazhu_ai_allowed
    return not jiazhu_ai_allowed(str(char), pj)[0]


def is_unbacked_ai_char(r: dict | None, char, u, human_u) -> bool:
    """这格的字是不是「没依据的 AI 字」：该 u 最新 AI 事件 ``r`` 的字＝``char``、事件没有合法 basis_class、该 u 没有 human／reader 级裁定。"""
    from guji_manager.basis_class import valid_class
    if r is None or u is None or int(u) in human_u:
        return False
    if char == r.get("value") and _row_flag(r, "landed_only"):
        return True            # 补记事件（landed_only／keep_only，GM4 basis-supplement）只记「书文已落」的字：首发、换包带新字都不当依据（CV0 12-25）；现字＝AI 字的格换包不受影响（没有新字要放）
    if char == r.get("value") and _jiazhu_row_fails_s25(r, char):
        return True            # 夹注半格（a／b）：AI 字要过 §25（ai_hold.jiazhu_ai_allowed）才算有依据——swap、v0.1 首发共用这一处（GM3 12-27，0.8.199）
    return char == r.get("value") and not valid_class(_row_basis_class(r))


def published_state(book_text, text_id: str, chapter: str) -> tuple[str, dict | None]:
    """这一章在 book-text 里发没发布过：('new', None)＝确认没有这一章；('published', {格号: 现字})＝已有；
    ('unknown', None)＝没给 book-text／读不到（当已发布处理，宁拦不放；GM2 12-26，CV0 补依据到期核查）。"""
    if not book_text:
        return "unknown", None
    try:
        bt = bt_dir(Path(book_text).resolve(), text_id)
        if not bt.parent.is_dir():
            return "unknown", None
        f = bt / "default" / f"{chapter}.char.json"
        if not f.exists():
            return "new", None
        d = json.loads(f.read_text(encoding="utf-8"))
        return "published", {c["a"]: c.get("c") for pg in d.get("pages") or [] for col in pg.get("columns") or [] for c in col.get("cells") or []}
    except Exception:  # noqa: BLE001
        return "unknown", None


def _has_real_char(c) -> bool:
    return bool(c) and c not in ("□", "〓", "▣", "　", " ")


def blank_unbacked_ai(products: Path, book: str, text_id: str, out: Path, rows_ai=None, rows_human=None, umap=None, keep_text: dict | None = None) -> dict:
    """首次导出 v0.1 必做（CV0／GM3 12-25，朱楓林集册 2 实测）：包里放行、字就是 AI 事件的字，而 AI 事件没有 basis_class（也没补过依据）
    ——一律出 □、挂待审（pending_reason=ai_unbacked）。起因：cv 把 AI 钉直接当已放行写进包（channel=human、provenance=human、
    没有待审卡），``blank_open_pending`` 拦不住；册 2 有 181 格这样的格。本人（human／reader 级）裁定过的格不动。
    认法按**事件**不按包的 provenance：该 u 最新的 AI 级 confirm 事件，字＝包字、没有合法 basis_class、该 u 没有 human／reader 级裁定。
    补了依据（``guji basis-supplement``，新 AI 事件带 basis_class）的照常放。读不到中心库＝拒绝首发（不能当没有）。
    ``keep_text``（已发布的章重出时才给，{格号: book-text 现字}）：书文现字是实字的格**不改包**（不出 □、不整章替换成 □），只在清单里记「保现字，待挂卡」，
    挂待审卡由调用方另做；书文是 □／空的格照旧出 □ 挂待审（GM2 12-26，CV0 补依据到期核查）。"""
    import glob
    from guji_manager.basis_class import valid_class
    from guji_manager.products_io import decide_pages, layer as _layer
    files = [str(f) for f in decide_pages(products, book)]       # 新旧目录名都认
    cells: dict[str, tuple[str, dict, dict]] = {}
    docs: dict[str, dict] = {}
    for fp in files:
        d = docs[fp] = json.loads(Path(fp).read_text(encoding="utf-8"))
        for col in _layer(d)["columns"]:
            for x in col["chars"]:
                bare = str(x["id"]).split(":", 1)[1] if str(x["id"]).startswith(f"{book}:") else str(x["id"])
                cells[bare] = (fp, d, x)
    ids = umap if umap is not None else _u_map_skip_stacked(book, list(cells))
    key_of = {int(u): k for k, u in ids.items() if u is not None}

    def pull(level):
        from guji_manager.decisions_client import DecisionsClient
        dc, out_, cur = DecisionsClient(), [], 0
        names = ({str(book), str(int(book)), str(int(book)).zfill(2), str(int(book)).zfill(3)} if str(book).isdigit() else {str(book)})   # 册号混写 2／02／002
        for b in names:
            cur = 0
            while True:
                rows, cur, more = dc.rows_page(text_id, since_seq=cur, level=level, book=b)
                out_ += rows
                if not more:
                    break
        return out_
    try:
        ai = rows_ai if rows_ai is not None else pull("ai")
        hum = rows_human if rows_human is not None else pull("human") + pull("reader")
    except Exception as e:  # noqa: BLE001
        sys.exit(f"✗ 读不到中心库的 AI／人裁事件（{e}）：不首发（不能把『没读到』当『没有 AI 字』）")
    from guji_manager import ai_hold as _H
    human_u = human_ruled_u(hum)
    latest = latest_ai_confirms(ai)
    hit, bh_hit, kept, kept_text = [], [], 0, []
    for u, r in sorted(latest.items()):
        key = key_of.get(u)
        if key is None or key not in cells or u in human_u:
            continue
        fp, d, x = cells[key]
        if x.get("admit") is False or x.get("char") != r["value"]:
            continue                                    # 本来就是 □／包字不是这个 AI 字：不是这条 AI 事件放进来的
        unbacked = is_unbacked_ai_char(r, x["char"], u, human_u)
        batch_why = None if unbacked else _H.held(text_id, r.get("batch"), "ai", vol=book, u=u, char=x["char"])
        if not unbacked and not batch_why:
            kept += 1
            continue
        if keep_text is not None and _has_real_char(keep_text.get(key)):
            kept_text.append((key, u, x["char"], r.get("batch") or "", r.get("id") or "", keep_text.get(key)))     # 已发布的实字：不动包、不变 □
            continue
        if batch_why:
            bh_hit.append((key, u, x["char"], r.get("batch") or "", r.get("id") or "", batch_why))
            x["admit"] = False
            x["pending_reason"] = "ai_batch_held"
        else:
            hit.append((key, u, x["char"], r.get("batch") or "", r.get("id") or ""))
            x["admit"] = False
            x["pending_reason"] = "ai_unbacked"
    # AI不落格.tsv（书线／GM4 登记的「AI 字不落」格，按格号或第 5 列 u，人裁照落）：首发也照这张表出 □ 挂待审，不能只管换包和收单（GM2 12-27，汉书 20 册 207 格重判前先挡）
    nl_k, nl_u = _H.ai_no_land_cells(text_id, str(book)), _H.ai_no_land_us(text_id, str(book))
    _nou = _H.ai_no_land_missing_u(text_id, str(book))
    if _nou:        # 首发：名单里本册还有没填 u 的行就拦下点名（首发后格才有 u；只按格号挡，换包后格号一变就静默失效；GM4 12-28）
        _lines = [f"{k}（u={ids.get(k)}）{why}" for k, why in _nou[:20]]
        raise SystemExit(f"✗ {book}：AI不落格.tsv 里本册 {len(_nou)} 行没有第 5 列 u，首发前要补上（格号→u 取下面括号里的现行 u，填进该行第 5 列）：\n  " + "\n  ".join(_lines))
    _bad = []       # 带 u 的行核现行包：u 不在包里，或格号在包里却是别的 u → 点名拦下（u 来自待审卡，不来自书文；GM4 12-28）
    _have_u = {int(v) for v in ids.values() if v is not None}
    for _k, _u in _H.ai_no_land_rows(text_id, str(book)):
        if _u not in _have_u:
            _bad.append(f"{_k} u={_u}：这个 u 不在现行包里")
        elif _k not in ("-", "") and _k in cells and ids.get(_k) is not None and int(ids[_k]) != _u:
            _bad.append(f"{_k} u={_u}：现行包该格号的 u 是 {ids[_k]}，不是 {_u}")
        elif _k not in ("-", "") and _k not in cells:
            _bad.append(f"{_k} u={_u}：这个格号不在现行包里（u 在，格号可能写错）")
    if _bad:
        raise SystemExit(f"✗ {book}：AI不落格.tsv 里本册 {len(_bad)} 行的 u／格号和现行包对不上，首发前改对：\n  " + "\n  ".join(_bad[:20]))
    nl_hit = []
    for key, (fp, d, x) in cells.items():
        u = ids.get(key)
        if u is None or int(u) in human_u or not (key in nl_k or int(u) in nl_u):
            continue
        if not x.get("admit") or not _has_real_char(x.get("char")) or any(h[0] == key for h in hit) or any(h[0] == key for h in bh_hit):
            continue
        if keep_text is not None and _has_real_char(keep_text.get(key)):
            continue
        nl_hit.append((key, int(u), x["char"]))
        x["admit"] = False
        x["pending_reason"] = "ai_no_land"
    for fp in {cells[k[0]][0] for k in hit} | {cells[k[0]][0] for k in bh_hit} | {cells[k[0]][0] for k in nl_hit}:
        Path(fp).write_text(json.dumps(docs[fp], ensure_ascii=False), encoding="utf-8")
    out.mkdir(parents=True, exist_ok=True)
    if nl_hit:
        with (out / "blank_ai_no_land.tsv").open("w", encoding="utf-8") as fh:
            fh.write("格号\tu\t包字\n")
            for row in nl_hit:
                fh.write("\t".join(str(v) for v in row) + "\n")
    if bh_hit:
        with (out / "blank_ai_batch_held.tsv").open("w", encoding="utf-8") as fh:
            fh.write("格号\tu\t包字(AI字)\t批\t事件\t暂不落原因\n")
            for row in bh_hit:
                fh.write("\t".join(str(v) for v in row) + "\n")
    with (out / "blank_unbacked_ai.tsv").open("w", encoding="utf-8") as fh:
        fh.write("格号\tu\t包字(AI字)\t批\t事件\n")
        for row in hit:
            fh.write("\t".join(str(v) for v in row) + "\n")
    if kept_text:
        with (out / "keep_text_unbacked_ai.tsv").open("w", encoding="utf-8") as fh:
            fh.write("格号\tu\t包字(AI字)\t批\t事件\t书文现字\t处理\n")
            for row in kept_text:
                fh.write("\t".join(str(v) for v in row) + "\t保现字，待挂待审卡\n")
    return {"ai_cells": len(latest), "blanked": len(hit), "ai_batch_held": len(bh_hit), "ai_no_land": len(nl_hit), "backed_kept": kept, **({"kept_text": len(kept_text)} if keep_text is not None else {})}


def human_gap(pack_char_by_u: dict, rows) -> list[tuple]:
    """首发前对照（协调者 12-28，GM2）：每个 u 取本人／读者最新一票的带字裁定（kind=confirm 且有 value；认不出等不算），
    和包里这个 u 的字比：不同（含包里 u 的格已是 □）列出来 (u, 裁定字, 包字)。包里没有这个 u 的不报（册里没这格）。
    首发导出的字取自定字包（cv 在出包时带入当时的人裁），人裁晚于出包时间就不在包里——这里补上「首发前自动对一遍」。"""
    import unicodedata
    last: dict[int, tuple] = {}
    for r in rows:
        if r.get("u") is None or r.get("kind", "confirm") != "confirm" or not r.get("value") or r.get("level") not in ("human", "reader"):
            continue
        u, ts = int(r["u"]), str(r.get("ts") or "")
        if u not in last or ts > last[u][0]:
            last[u] = (ts, str(r["value"]))
    nf = lambda x: unicodedata.normalize("NFC", str(x or ""))      # noqa: E731
    return [(u, v, pack_char_by_u[u]) for u, (_, v) in sorted(last.items()) if u in pack_char_by_u and nf(pack_char_by_u[u]) != nf(v)]


def human_not_in_pack(products: Path, book: str, text_id: str, out: Path, rows_human=None) -> list[tuple]:
    """读定字包里每格的 u 和字，和中心库本人／读者最新裁定对（``human_gap``）；写 ``human_not_in_pack.tsv``。读不到中心库抛错（不当没有）。"""
    from guji_manager.products_io import decide_pages, layer as _layer
    cells: dict[str, str] = {}
    for fp in decide_pages(products, book):
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        for col in _layer(d)["columns"]:
            for x in col["chars"]:
                bare = str(x["id"]).split(":", 1)[1] if str(x["id"]).startswith(f"{book}:") else str(x["id"])
                cells[bare] = x.get("char") if x.get("admit") is not False else "□"
    um = _u_map_skip_stacked(book, list(cells))
    by_u = {int(u): cells[k] for k, u in um.items() if k in cells}
    if rows_human is None:
        from guji_manager.decisions_client import DecisionsClient
        dc, rows_human = DecisionsClient(), []
        names = ({str(book), str(int(book)), str(int(book)).zfill(2), str(int(book)).zfill(3)} if str(book).isdigit() else {str(book)})
        for lv in ("human", "reader"):
            for b in names:
                cur = 0
                while True:
                    rs, cur, more = dc.rows_page(text_id, since_seq=cur, level=lv, book=b)
                    rows_human += rs
                    if not more:
                        break
    gap = human_gap(by_u, rows_human)
    out.mkdir(parents=True, exist_ok=True)
    (out / "human_not_in_pack.tsv").write_text("u\t裁定字\t包里的字\n" + "".join("\t".join(map(str, g)) + "\n" for g in gap), encoding="utf-8")
    return gap


def blank_unaccepted_pair_clf(products: Path, book: str, text_id: str, out: Path, keep_text: dict | None = None) -> dict:
    """首次导出 v0.1 时拦未验收的异体分类器（pair_clf）放行格（CV4 12-25 P0-3 读口核查）：
    没过 `pair_clf_gate.accepted()`（不在过关清单／权重指纹不符／合并上界超 1%／已停放）的格在沙箱产物包里改为未放行，
    防止首次落字绕过 `swap.booktext.hold_unaccepted_pair_clf` 直接写入书文。"""
    import glob
    from guji_manager.pair_clf_gate import unaccepted as unaccepted_pair_clf
    from guji_manager.products_io import decide_pages, layer as _layer
    files = [str(f) for f in decide_pages(products, book)]       # 新旧目录名都认
    hit: list[tuple[str, str, str]] = []
    for fp in files:
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        changed = False
        for col in (_layer(d) or {}).get("columns") or []:
            for x in col.get("chars") or []:
                if not x.get("admit") or not unaccepted_pair_clf(x, text_id):
                    continue
                if keep_text is not None and _has_real_char(keep_text.get(str(x.get("id") or "").split(":", 1)[-1])):
                    continue                    # 已发布的实字不动（只在已发布的章重出时给 keep_text）
                pair = ((x.get("evidence") or {}).get("pair_clf_admit") or {}).get("pair") or ""
                if isinstance(pair, (list, tuple)):
                    pair = "".join(pair)
                hit.append((str(x.get("id") or ""), str(x.get("char") or ""), str(pair)))
                x["admit"] = False
                x["pending_reason"] = "pair_clf_unaccepted"
                changed = True
        if changed:
            Path(fp).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    if hit:
        out.mkdir(parents=True, exist_ok=True)
        with (out / "blank_unaccepted_pair_clf.tsv").open("w", encoding="utf-8") as fh:
            fh.write("格号\t包字\t字对\n")
            for row in hit:
                fh.write("\t".join(row) + "\n")
    return {"blanked": len(hit)}


def handoff(out: Path, book: str, label: str, rows: list, man: dict) -> None:
    by = Counter(x["reason"] for x in rows)
    L = [f"# 第 {book} 册 v0.1 交接单（{date.today()}，guji text launch prepare 生成）", "",
         f"- 底：产物包 `{label}`（cv {man.get('cv_version') or '?'}），须已标 main。",
         f"- 待审 {len(rows)} 格；收口去向：全部**留人审**（放行 0、算法再处理 0），交精校。",
         "- 逐格：同目录 `cells.tsv`。", "", "| pending_reason | 格数 |", "|---|---|"]
    L += [f"| {k} | {n} |" for k, n in by.most_common()]
    left = [x for x in rows if x["fate"].startswith("留人审（")]
    if left:
        L += ["", "## 切分残留（人定不再重跑，留人审）", "", "| 格 | 原因 | 机器字 |", "|---|---|---|"]
        L += [f'| {x["cell"]} | {x["reason"]} {x["detail"]} | {x["char"]} |' for x in left]
    hp = [x for x in rows if x["reason"] == "hard_pair"]
    if hp:
        L += ["", "## 极难字（hard_pair，要看文意）", "", "| 格 | 机器字 |", "|---|---|"]
        L += [f'| {x["cell"]} | {x["char"]} |' for x in hp]
    out.mkdir(parents=True, exist_ok=True)
    (out / "交接单.md").write_text("\n".join(L) + "\n", encoding="utf-8")


def chapter_for(book: str, ws: Path, given: str | None = None) -> str:
    """册号 → book-text 章号。位数按全书册数统一（用户 11-27 定，cv ``core.volume_id``）：不到 10 册一位（1、2），
    10–99 册两位，别处不再写死三位（脉经第 2 册曾被补成 002）。取法同 guji land：``swap.chapter_of``（读册 yaml 的
    ``volume_width``；没写 chapter_width 就等于册号位数；老书照旧生效）。
    ``--chapter`` 显式给的数字：能读到册配置就补到配置的位数，读不到就原样用，不再强补三位。"""
    import re
    os.environ.setdefault("GUJI_WORKSPACE", str(ws))
    from guji_manager.swap import chapter_of
    if given:
        if not re.fullmatch(r"\d+", given):
            sys.exit(f"✗ --chapter 要是数字：{given}")
        try:
            from guji_manager._cv import volume_of
            v = volume_of(book)
            if v.volume is not None:
                return str(int(given)).zfill(v.chapter_width)
        except Exception:  # noqa: BLE001  cv 太旧或册配置读不到：原样
            pass
        return given
    try:
        return chapter_of(book)
    except SystemExit:
        sys.exit(f"✗ {book} 推不出章号：给 --chapter N")


def bt_dir(bt: Path, text_id: str) -> Path:
    return bt / "Book" / text_id[-3] / text_id[-2] / text_id[-1] / text_id


def _cn_num(s: str) -> int | None:
    """「三十一」「百一」「二十」「7」→ 整数（1–999）；认不出返回 None"""
    if s.isdigit():
        return int(s)
    D = {"〇": 0, "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    tot = cur = 0
    for ch in s:
        if ch == "百":
            tot, cur = tot + (cur or 1) * 100, 0
        elif ch == "十":
            tot, cur = tot + (cur or 1) * 10, 0
        elif ch in D:
            cur = D[ch]
        else:
            return None
    return tot + cur or None


def text_layout_of(ws: Path) -> dict | None:
    """书仓 workspace.yaml 的目录模式 text_layout（guji-format spec/07 §3.3a）；没写返回 None（按 vol-juan）。"""
    import yaml
    t = (yaml.safe_load((ws / "workspace.yaml").read_text(encoding="utf-8")) or {}).get("text_layout")
    if t is None:
        return None
    if not isinstance(t, dict) or t.get("mode") not in ("vol-juan", "vol-collection-juan", "hui", "juan", "pian"):
        sys.exit(f"✗ {ws}/workspace.yaml 的 text_layout 不合规格（spec/07 §3.3a）：{t!r}")
    return t


def parse_collection_juan(spec: str | None) -> list[dict]:
    """套书（vol-collection-juan）册条目的 juan：--juan「shang:12-16,qin:1」→ [{collection, juan:[首,末]}]，按册内次序。
    卷号只在 collection 内唯一，不能从章题猜，必须给 --juan。"""
    if not spec:
        sys.exit("✗ 套书（text_layout.mode=vol-collection-juan）要给 --juan「<collection>:<首>-<末>,…」，卷号不能从章题猜")
    out = []
    for part in spec.split(","):
        code, sep, rng = part.strip().partition(":")
        if not sep or not re.fullmatch(r"[a-z][a-z0-9-]*", code):
            sys.exit(f"✗ --juan 段「{part}」要写成 <collection>:<首>-<末>（collection 用小写 code）")
        a, _, b = rng.partition("-")
        lo, hi = int(a), int(b or a)
        if not (1 <= lo <= hi):
            sys.exit(f"✗ 卷号 {code}:{lo}-{hi} 不合法")
        out.append({"collection": code, "juan": [lo, hi]})
    return out


def parse_juan(spec: str | None, title: str, mode: str | None = None) -> list | None:
    """册含的原书卷号 [起, 止]：优先 --juan「3-6」；没给就从章题「卷三至卷六」「总目三、卷一至卷二」里取；取不到（序、总目）返回 None 不写。
    index.json 的章条目 ``juan`` 是对校（book-text-util）按册取对照本卷的固定字段，不再让它解析章题。
    套书（mode=vol-collection-juan）走 parse_collection_juan。"""
    if mode == "vol-collection-juan":
        return parse_collection_juan(spec)
    if spec:
        a, _, b = spec.partition("-")
        lo, hi = int(a), int(b or a)
    else:
        m = re.search(r"卷([\d〇零一二三四五六七八九十百]+)(?:\s*[至到—–-]\s*卷?([\d〇零一二三四五六七八九十百]+))?", title)
        if not m:
            return None
        lo, hi = _cn_num(m[1]), _cn_num(m[2] or m[1])
        if lo is None or hi is None:
            return None
    if not (1 <= lo <= hi):
        sys.exit(f"✗ 卷号 {lo}-{hi} 不合法")
    return [lo, hi]


def resolve_layers(punct_arg: str | Path | None, entity_arg: str | Path | None, staging_arg: str | Path | None,
                   ws: Path, book: str, chapter: str) -> tuple[Path | None, Path | None]:
    """定位 3b 标点与 3c 专名文件：显式 `--punct`／`--entity` 优先；否则从 `--staging`（或工作区默认 `reports/<册>/_staging`）
    找 `<章>.punct.json` 与 `<章>.entity.json`。显式给了却不存在直接报错。"""
    def _explicit(arg, label):
        if not arg:
            return None
        p = Path(arg).resolve()
        if not p.is_file():
            sys.exit(f"✗ {label} 文件不存在：{p}")
        return p

    p_path = _explicit(punct_arg, "--punct")
    e_path = _explicit(entity_arg, "--entity")
    st_dir = Path(staging_arg).resolve() if staging_arg else (ws / "reports" / book / "_staging")
    if p_path is None and st_dir.is_dir():
        cand = st_dir / f"{chapter}.punct.json"
        if cand.is_file():
            p_path = cand
    if e_path is None and st_dir.is_dir():
        cand = st_dir / f"{chapter}.entity.json"
        if cand.is_file():
            e_path = cand
    return p_path, e_path


def require_punct_entity(punct_p: Path | None, entity_p: Path | None, *, skip: bool = False) -> str | None:
    """3d 出 v0.1 标点／专名齐备检查（用户 2026-12-30 定：一般要求 3a–3c 补齐，可以跳过）。
    `skip=True` 或两层都在返回 None；缺任一层返回拒绝原因。"""
    if skip:
        return None
    missing = []
    if punct_p is None:
        missing.append("3b 标点（--punct 或 staging 里的 <章>.punct.json）")
    if entity_p is None:
        missing.append("3c 专名（--entity 或 staging 里的 <章>.entity.json）")
    if not missing:
        return None
    return (f"3d 出 v0.1 缺 {'、'.join(missing)}：默认要求 3a–3c 补齐后再落 book-text v0.1；"
            "若本册暂不做标点／专名（如字典类或阶段性先出字文本），请显式加 --skip-punct-entity")


def validate_layers(char_doc: dict, punct_p: Path | None, entity_p: Path | None) -> list[str]:
    """用 `text_sample.check_punct`／`check_entity` 校验 3b/3c 文件与本次导出的 `char.json`（含 u 对位）一致。返回问题清单，空＝过。"""
    from guji_manager import text_sample as TS
    probs: list[str] = []
    pdoc = json.loads(punct_p.read_text(encoding="utf-8")) if punct_p is not None else None
    edoc = json.loads(entity_p.read_text(encoding="utf-8")) if entity_p is not None else None
    if pdoc is not None:
        probs += [f"[punct] {x}" for x in TS.check_punct(char_doc, pdoc, edoc)]
    if edoc is not None:
        probs += [f"[entity] {x}" for x in TS.check_entity(char_doc, edoc)]
    return probs


def bt_add_chapter(bt: Path, text_id: str, chapter: str, export: Path, title: str, note: str, juan: list | None = None,
                   text_layout: dict | None = None, *, punct: Path | None = None, entity: Path | None = None) -> None:
    """book-text 条目加一章（已有同章则换文本、版本不动由调用方定）：拷文件（有 NNN.gaps.json 一并拷、写 gaps_file；有 NNN.annotation.json 同理、写 annotation_file；
    3d 给了 punct／entity 时一并拷入并写 punct_file／punct_version、entity_file／entity_version）、改 index／manifest 章数；版本记录打印出来，调用方写进提交信息（book-text 不再有 CHANGES.md）。"""
    d = bt_dir(bt, text_id)
    dd = d / "default"
    for kind in ("char", "cord", "norm"):
        src = export / f"{chapter}.{kind}.json"
        if not src.exists():
            sys.exit(f"✗ 导出里没有 {src.name}")
        shutil.copyfile(src, dd / src.name)
    gaps = export / f"{chapter}.gaps.json"          # 缺页旁挂（guji-gaps/0.1，导出时册 yaml 有落在本章的 gaps 才有）
    if gaps.exists():
        shutil.copyfile(gaps, dd / gaps.name)
    else:
        (dd / gaps.name).unlink(missing_ok=True)    # 重出时缺页已撤：删掉旧文件，条目也不写 gaps_file
    ann = export / f"{chapter}.annotation.json"      # 标注层（圈、书名框；导出时有 in_frame 才有，guji-annotation/0.1，spec 07 §3.3）
    if ann.exists():
        shutil.copyfile(ann, dd / ann.name)
    else:
        (dd / ann.name).unlink(missing_ok=True)     # 重出时标注已撤：删旧文件，条目也不写 annotation_file
    cord = json.loads((export / f"{chapter}.cord.json").read_text(encoding="utf-8"))
    pages = sorted({int(p.get("page", 0)) for p in cord.get("pages", []) if isinstance(p, dict) and p.get("page")})
    char = json.loads((export / f"{chapter}.char.json").read_text(encoding="utf-8"))
    tv = char.get("version") or "0.1.0"
    idx_p = dd / "index.json"
    idx = json.loads(idx_p.read_text(encoding="utf-8"))
    prev_ent = next((c for c in idx.get("chapters") or [] if c.get("file") == chapter), {})
    ent = {"n": int(chapter), "file": chapter, "title": title, "char_file": f"{chapter}.char.json",
           "cord_file": f"{chapter}.cord.json", "norm_file": f"{chapter}.norm.json",
           "pages": f"{pages[0]}-{pages[-1]}" if pages else "", "text_version": tv, "proofing": True}
    if gaps.exists():
        ent["gaps_file"] = gaps.name                 # 网站／阅读包按它读缺页（Web 11-23 要），与 cord_file 同级
    if ann.exists():
        ent["annotation_file"] = ann.name            # 标注层文件名；book-text 校验 F-OV-21 按它核
    # 3d 标点／专名层随 v0.1 一起落库；若本次未传而旧条目已有，保留旧字段
    pv = ev = None
    if punct is not None:
        dst_p = dd / f"{chapter}.punct.json"
        if Path(punct).resolve() != dst_p.resolve():
            shutil.copyfile(punct, dst_p)
        pv = str(json.loads(dst_p.read_text(encoding="utf-8")).get("version") or "0.1.0")
        ent["punct_file"] = dst_p.name
        ent["punct_version"] = pv
    elif prev_ent.get("punct_file"):
        ent["punct_file"] = prev_ent["punct_file"]
        if prev_ent.get("punct_version"):
            ent["punct_version"] = prev_ent["punct_version"]
    if entity is not None:
        dst_e = dd / f"{chapter}.entity.json"
        if Path(entity).resolve() != dst_e.resolve():
            shutil.copyfile(entity, dst_e)
        ev = str(json.loads(dst_e.read_text(encoding="utf-8")).get("version") or "0.1.0")
        ent["entity_file"] = dst_e.name
        ent["entity_version"] = ev
    elif prev_ent.get("entity_file"):
        ent["entity_file"] = prev_ent["entity_file"]
        if prev_ent.get("entity_version"):
            ent["entity_version"] = prev_ent["entity_version"]
    if juan:
        ent["juan"] = juan
    if text_layout:
        idx["text_layout"] = text_layout             # 目录模式镜像（真源 book-index Book 条目；书仓 workspace.yaml 同写）
    chs = [c for c in idx["chapters"] if c.get("file") != chapter] + [ent]
    idx["chapters"] = sorted(chs, key=lambda c: int(c["n"]))
    idx["total_chapters"] = len(idx["chapters"])
    idx_p.write_text(json.dumps(idx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    man_p = d / "manifest.json"
    man = json.loads(man_p.read_text(encoding="utf-8"))
    for v in man.get("versions", []):
        if v.get("key") == "default":
            v["chapters_total"] = len(idx["chapters"])    # E14-2：写已入库章数，不写全书册数
    man_p.write_text(json.dumps(man, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"版本记录: {text_id}/{chapter} | 文本 | →{tv} | {note}")
    if pv is not None:
        print(f"版本记录: {text_id}/{chapter} | 标点 | →{pv} | 3d 随 v0.1 首次入库")
    if ev is not None:
        print(f"版本记录: {text_id}/{chapter} | 专名 | →{ev} | 3d 随 v0.1 首次入库")
    layers = "".join([f"，punct {pv}" if pv else "", f"，entity {ev}" if ev else ""])
    print(f"book-text：{d} 加章 {chapter}（{ent['pages']}，text_version {tv}{layers}），总章数 {len(idx['chapters'])}")


def step9(py: str, book: str, ws: Path, env: dict) -> None:
    """第五步产物（原 Step9；close-check 第 12 项，R5 要它）：从刚取的 main 包本地出 reports/<册>/<册>.md 与对勘 html。

    任务库包里不带这些产物（它跨页、不进 products/），出 0.1.0 前在取包这台机器上补（A31 11-16 定口径）。
    只读产物；对勘证人读书配置 `references:`。失败不拦导出，末尾 close-check 会报第 12 项。"""
    # export 的 rest 是 REMAINDER：-w 写在册 id 之后会被吞进 rest，报「缺 -w」（12-24 001 v0.1 踩到）；-w 要写在 md 之前
    for cmd in (["export", "-w", str(ws), "md", book], ["collate", book, "--console", "", "-w", str(ws)]):
        rc = subprocess.run([py, "-m", "open_guji_cv.cli_v2", *cmd], env=env).returncode
        if rc:
            print(f"⚠ 第五步产物 `guji {' '.join(cmd)}` 退出码 {rc}：close-check 第 12 项会挂，修好后单跑这条补上")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-w", "--workspace", required=True)
    ap.add_argument("--book", required=True)
    ap.add_argument("--label", required=True, help="main 包标签（guji products pack list <册>）")
    ap.add_argument("--book-text")
    ap.add_argument("--title", help="章题，如「卷三至卷六」")
    ap.add_argument("--juan", help="本册含的原书卷号「3-6」，写进章条目 juan（对校按它取对照本的卷）；不给就从 --title 取。"
                    "套书（workspace.yaml text_layout.mode=vol-collection-juan）必给「shang:12-16,qin:1」")
    ap.add_argument("--gate-only", action="store_true", help="只判停、出收口清单（2d 出口判停闸）")
    ap.add_argument("--force", action="store_true", help="有算法再处理也往下走（只在人定放行时用）")
    ap.add_argument("--allow-first-entry", action="store_true",
                    help="本书库 0 例的新字（lib_missing/all_zero）还有剩也往下走（2c 没做完时的人定放行，须在收口单写明）")
    ap.add_argument("--first-entry-max-vol", type=int, default=FIRST_ENTRY_MAX_VOL,
                    help=f"2c 过关线：本册库 0 例新字（lib_missing/all_zero）残余格数上限（缺省 {FIRST_ENTRY_MAX_VOL}，超了要先入库或定口径）")
    ap.add_argument("--first-entry-max-char", type=int, default=FIRST_ENTRY_MAX_CHAR,
                    help=f"2c 过关线：同一个字的残余格数上限（缺省 {FIRST_ENTRY_MAX_CHAR}，超了是系统性问题，先定口径）")
    ap.add_argument("--first-entry-routed", default="", metavar="文件",
                    help="2c 过关线：已转走的格号清单（每行一个或 TSV 首列；转 2d 形近字／转改字或 3a，收口单写明去处），不算 2c 残余")
    ap.add_argument("--allow-no-hardgate", default="", metavar="理由",
                    help="--gate-only：切分硬闸证据缺／不过／不是本包也过 2d 出口（人定放行时用，理由记进 step2_exit.json）")
    ap.add_argument("--allow-no-pair", default="", metavar="理由",
                    help="--gate-only：本册生效配置没挂按对分类器也过 2d 出口（这部书确实不做时用，理由记进 step2_exit.json）")
    ap.add_argument("--promote", metavar="WHY", help="顺手把包标 main（写令牌），WHY 是 dev cv 包进 main 的理由")
    ap.add_argument("--chapter", help="book-text 章号（三位，如 001）；不给按册配置 volume 推，推不出时取册号数字补成三位")
    ap.add_argument("--no-fetch", action="store_true", help="沙箱里已有该包，不重取")
    ap.add_argument("--punct", default=None, help="3d：3b 产出的 <章>.punct.json（不给时自动从 --staging 或 reports/<册>/_staging 找）")
    ap.add_argument("--entity", default=None, help="3d：3c 产出的 <章>.entity.json（不给时自动从 --staging 或 reports/<册>/_staging 找）")
    ap.add_argument("--staging", default=None, help="3d：3a–3c 本地 staging 目录（缺省 reports/<册>/_staging），自动读取其中的 punct／entity 文件")
    ap.add_argument("--skip-punct-entity", action="store_true",
                    help="3d：允许跳过 3b 标点／3c 专名先出字文本 v0.1（默认要求 3a–3c 补齐，特殊书可显式跳过）")
    ap.add_argument("--republish-keep-text", action="store_true",
                    help="该册 book-text 已有这一章（发布过，或读不到 book-text）时才用：缺省直接拒绝（「没依据的 AI 字」会把已发布的实字出成 □、整章替换）；"
                         "带本开关则书文现字是实字的格不改包、只在 keep_text_unbacked_ai.tsv 里记『保现字待挂卡』，书文是 □ 的格照旧出 □")
    ap.add_argument("--allow-human-gap", action="store_true", help="首发前对照发现本人／读者已裁定而包里没体现的格，也往下走（只在人定放行时用）")
    ap.add_argument("--blank-open-pending", action="store_true",
                    help="首次导出：中心库里开着待审卡、又没有本人裁定的格一律出 □（只用于没发布过的册；该册 book-text 已有这一章就拒；"
                         "报告 reports/<册>/_v01/blank_by_pending.tsv）。缺省关")
    a = ap.parse_args(argv)
    ws, book = Path(a.workspace).resolve(), a.book
    if not os.environ.get("GUJI_PRODUCTS_DIR"):
        sys.exit("✗ 先设沙箱 GUJI_PRODUCTS_DIR（取包会整册覆盖 <产物根>/<册>）")
    products = Path(os.environ["GUJI_PRODUCTS_DIR"])
    import yaml
    text_id = str(yaml.safe_load((ws / "workspace.yaml").read_text(encoding="utf-8")).get("id") or "")
    if not text_id or text_id == "None":
        sys.exit(f"✗ {ws}/workspace.yaml 没有 id（book-text 条目 id），出不了 v0.1")
    py = sys.executable
    env = {**os.environ, "GUJI_WORKSPACE": str(ws), "PYTHONIOENCODING": "utf-8"}
    if not a.no_fetch:
        if (products / book).exists():
            shutil.rmtree(products / book)
        subprocess.run([py, "-m", "open_guji_cv.cli_v2", "products", "pack", "fetch", book, "--label", a.label,
                        "--to", str(products), "-w", str(ws)], check=True, env=env)
    out = ws / "reports" / book / "_v01"
    chapter = None
    punct_p = entity_p = None
    layout = juan = None
    if not a.gate_only:
        chapter = chapter_for(book, ws, a.chapter)
        _st, _keep = published_state(a.book_text, text_id, chapter)
        if _st != "new":
            if not a.republish_keep_text:
                sys.exit(f"✗ {book} 在 book-text 里已有这一章（发布过）或读不到 book-text（给 --book-text 核）：重出 v0.1 会把「没依据的 AI 字」出成 □、整章替换已发布的实字，拒绝。"
                         f"确要重出：带 --republish-keep-text（书文实字保现字，只列清单挂待审卡）")
            if _keep is None:
                sys.exit("✗ --republish-keep-text 要读得到 book-text 里这一章的现字（--book-text 路径不对或章读不了）")
        else:
            _keep = None
        if not (a.book_text and a.title):
            sys.exit("✗ 往下走要 --book-text 和 --title")
        punct_p, entity_p = resolve_layers(a.punct, a.entity, a.staging, ws, book, chapter)
        layer_why = require_punct_entity(punct_p, entity_p, skip=(a.skip_punct_entity or _st == "published"))
        if layer_why:
            sys.exit(f"✗ {book}：{layer_why}")
        layout = text_layout_of(ws)                        # 先验目录模式与 --juan，别等导出完才报
        juan = parse_juan(a.juan, a.title, (layout or {}).get("mode"))
        if a.blank_open_pending:
            _bt = Path(a.book_text).resolve()
            if (bt_dir(_bt, text_id) / "default" / f"{chapter}.char.json").exists():
                sys.exit(f"✗ {book} 在 book-text 里已有这一章（发布过）：这个开关只给首次出 v0.1，已发布的册仍是「待审保书文」，不开")
            _r = blank_open_pending(products, book, text_id, out)
            print(f"待审卡 {_r['cards']} 张：变 □ {_r['blanked']} 格；对不上 {_r['unmatched']}（不猜，见 {out}/blank_by_pending.tsv）；"
                  f"本人裁定过没动 {_r['skipped_human']}")
        _u = blank_unbacked_ai(products, book, text_id, out, keep_text=_keep)          # 必做，没有开关（CV0／GM3 12-25）
        print(f"没依据的 AI 字：AI 事件 {_u['ai_cells']} 格，包里放行的无 basis_class 的 {_u['blanked']} 格变 □ 挂待审（{out}/blank_unbacked_ai.tsv）；补过依据照放 {_u['backed_kept']}" + (f"；暂不落AI批次.tsv 登记的 {_u['ai_batch_held']} 格出 □（{out}/blank_ai_batch_held.tsv）" if _u.get("ai_batch_held") else "") + (f"；AI不落格.tsv 登记的 {_u['ai_no_land']} 格出 □（{out}/blank_ai_no_land.tsv）" if _u.get("ai_no_land") else "") + (f"；已发布实字保现字（不动包）{_u['kept_text']} 格，见 {out}/keep_text_unbacked_ai.tsv，请挂待审卡" if _u.get("kept_text") else ""))
        _pc = blank_unaccepted_pair_clf(products, book, text_id, out, keep_text=_keep)  # 必做，没有开关（CV4 12-25 P0-3 读口核查）
        if _pc["blanked"]:
            print(f"未验收 pair_clf：{_pc['blanked']} 格变 □ 挂待审（{out}/blank_unaccepted_pair_clf.tsv）")
        if _st == "new":                                                                  # 首发前对照：有本人／读者裁定而包里没体现的格，列单拦下，书线落完再发
            try:
                _gap = human_not_in_pack(products, book, text_id, out)
            except Exception as e:  # noqa: BLE001
                sys.exit(f"✗ 首发前核人裁读不到（{type(e).__name__}: {str(e)[:100]}）：不首发（不能把没读到当没有）")
            if _gap and not a.allow_human_gap:
                sys.exit(f"✗ {book} 有 {len(_gap)} 格本人／读者已裁定、包里没体现（{out}/human_not_in_pack.tsv）：先落完人裁再首发；确要先发加 --allow-human-gap")
    g = gate(products, book, ws, text_id, out, label=a.label)
    s = g["summary"]
    print(f"待审 {s['n']} 格：{s['by_reason']}")
    if s["unaligned"]:
        print(f"ℹ 其中参校本未对齐 {s['unaligned']} 格（{len(s['unaligned_pages'])} 页），只算待审、不挡首发（用户 12-24 定）")
    stop = False                 # 2d 出口（--gate-only）四项一起查、一起报；3d 出 v0.1 仍是一项不过就停
    if s["algo"]:
        print(f"✗ 算法再处理 {s['algo']} 格（{len(s['algo_pages'])} 页），不出 v0.1：")
        for p, v in s["algo_pages"].items():
            print(f"  p{p}: " + "；".join(v))
        print(f"  清单 {out}/cells.tsv；按页画框看图（tools/开书/全唐文/draw_page.py），改册配置／格位表后重跑")
        if not a.force:
            if not a.gate_only:
                return 2
            stop = True
        else:
            for x in g["rows"]:          # 人看过、定为修不了也不值得再跑的（如空页墨点）：转留人审，交接单单列
                if x["fate"] == "算法再处理":
                    x["fate"] = "留人审（切分残留，--force）"
    if s["first_entry"]:
        chars = "".join(s["first_entry_chars"])
        _routed = set()
        if a.first_entry_routed:
            _routed = {ln.split("\t")[0].strip() for ln in Path(a.first_entry_routed).read_text(encoding="utf-8").splitlines() if ln.strip()}
            _routed = {c if c.count(":") == 3 else f"{book}:{c}" for c in _routed}
        fv = first_entry_verdict(g["rows"], a.first_entry_max_vol, a.first_entry_max_char, _routed)
        if fv["ok"]:
            print(f"✓ 2c 过关线：第一次进库的新字残余 {fv['n']} 格（{len(s['first_entry_chars'])} 字：{chars[:60]}），"
                  f"在线内（单册 ≤{fv['max_vol']}、单字 ≤{fv['max_char']}；已转走不计 {fv['routed']} 格）；这些格留待审，须在收口单写明去处"
                  f"（清单 {out}/cells.tsv 里 detail=all_zero:*；整批 ≤1% 用 first_entry_batch.py 核）")
        else:
            why = []
            if fv["over_vol"]:
                why.append(f"本册 {fv['n']} 格 > {fv['max_vol']}")
            if fv["over_chars"]:
                why.append("单字超 " + str(fv["max_char"]) + "：" + "、".join(f"{c}{k}格" for c, k in fv["over_chars"].items()))
            print(f"✗ 第一次进库的新字还有 {s['first_entry']} 格（{len(s['first_entry_chars'])} 字：{chars[:60]}），超 2c 过关线（{'；'.join(why)}）："
                  f"先出新字快审页入库，或系统性的先定口径，再出 v0.1"
                  f"（guji-agent「lib_missing 新字快审」；清单 {out}/cells.tsv 里 detail=all_zero:*）")
            if not a.allow_first_entry:
                if not a.gate_only:
                    return 2
                stop = True
    if a.gate_only:
        from . import step2_exit
        ok = step2_exit.check(py, ws, book, a.label, env, out,
                              allow_no_hardgate=a.allow_no_hardgate, allow_no_pair=a.allow_no_pair)
        return 0 if ok and not stop else 2
    step9(py, book, ws, env)
    import re
    m = re.match(r"cv(.+?)(?:pg([0-9a-f]+))?-c", a.label)          # 包标签：cv<版本>[pg<commit>]-c<语料>-g-…
    man = {"cv_version": (m.group(1) if m else None)}
    if a.promote:                     # 标 main（开书授权内）；dev cv 出的包 main 要 --why
        subprocess.run([py, "-m", "open_guji_cv.cli_v2", "products", "pack", "promote", book, "-w", str(ws),
                        "--label", a.label, "--note", f"{book} v0.1：待审 {s['n']}，收口全留人审",
                        "--why", a.promote], check=True, env={**env, "GUJI_AUTO_ONLINE_LISTS": "0"})
    handoff(out, book, a.label, g["rows"], man)
    bt = Path(a.book_text).resolve()
    online = bt_dir(bt, text_id) / "default" / f"{chapter}.char.json"
    tv = json.loads(online.read_text(encoding="utf-8")).get("version") if online.exists() else "0.1.0"
    # 字块图要原图：没有就取；prep 按 data_full/*/<册> 找图，图在 data_full/<册> 的书（全唐文）补一层链接（E14-5）
    if not (ws / "data_full" / book).is_dir():
        subprocess.run([py, "-m", "open_guji_cv.cli_v2", "source", "pull", book, "-w", str(ws)], env=env)
    if (ws / "data_full" / book).is_dir() and not list((ws / "data_full").glob(f"*/{book}")):
        (ws / "data_full" / "_vol").mkdir(exist_ok=True)
        (ws / "data_full" / "_vol" / book).symlink_to(Path("..") / book)
    # 导出（原 cv republish.py from-pack，cv #1974 已删）：参数同 guji land 收尾的导出（land_text.export_cmd）。
    # 首发时 book-text dev 上还没有这一章，所以文本版本取本机检出、不带 --prev-char，不走 land_text.refresh_export。
    from guji_manager import land_text as LT
    export = LT.export_dir(ws, book)
    if export.exists():
        shutil.rmtree(export)
    export.mkdir(parents=True, exist_ok=True)
    meta = LT.export_meta(book, export.parent / "export-input")
    if meta is None:
        sys.exit(f"✗ {book} 没有导出用的 meta：cv 无 meta_{book}.json，册配置也缺 book_id／volume")
    rc = subprocess.run(LT.export_cmd(ws, book, chapter=chapter, out=export, text_version=tv, meta=meta),
                        env={**env, "GUJI_PRODUCTS_DIR": str(products)}).returncode
    if rc or not (export / f"{chapter}.char.json").exists():
        print(f"✗ 导出失败（退出 {rc}），不写 book-text")
        return rc or 1
    char_doc = json.loads((export / f"{chapter}.char.json").read_text(encoding="utf-8"))
    from guji_manager.ops.blank_cards import launch_uncovered     # 首发后 □ 必有卡：导出里的 □ 都要在待审名单里（名单里的格 guji land 才开卡）
    _unc = launch_uncovered(char_doc, [x["cell"] for x in g["rows"]])
    if _unc:
        (out / "blank_uncovered.tsv").write_text("格号\tu\t页\n" + "".join(f"{x['cell']}\t{x['u']}\t{x['page']}\n" for x in _unc), encoding="utf-8")
        print(f"✗ 导出里有 {len(_unc)} 个 □ 不在待审名单里（首发后会是 □ 又没卡，清单 {out}/blank_uncovered.tsv）：{', '.join(x['cell'] for x in _unc[:8])}")
        if not a.force:
            return 2
    if punct_p is not None or entity_p is not None:
        lprobs = validate_layers(char_doc, punct_p, entity_p)
        if lprobs:
            (out / "layer_check.txt").write_text("\n".join(lprobs) + "\n", encoding="utf-8")
            print(f"✗ 3b/3c 标点／专名机检未过（{len(lprobs)} 项，见 {out}/layer_check.txt）：" + "；".join(lprobs[:6]))
            if not a.force:
                return 2
    layer_note = "＋标点＋专名" if (punct_p and entity_p) else ("＋标点" if punct_p else ("＋专名" if entity_p else "（跳过标点／专名）"))
    note = (f"3d 首发 v0.1{layer_note}：产物包 {a.label}（cv {man.get('cv_version') or '?'}），待审 {s['n']} 格（收口全留人审），"
            f"proofing: true")
    bt_add_chapter(bt, text_id, chapter, export, a.title, note, juan, layout, punct=punct_p, entity=entity_p)
    subprocess.run([py, "scripts/local_check.py", "--dev"], cwd=bt)
    vdir = bt_dir(bt, text_id) / "default"
    print("\n接下来（3d 收尾推东西，人或总览线做）：")
    print(f"  0. 出口检查（R5）：guji close-check {book} --tier rough -w {ws}（第五步产物上面已出在 reports/{book}/）")
    print(f"  1. book-text：git add Book/…/{text_id} && git commit && git pull --rebase origin dev && git push origin HEAD:dev")
    print(f"  2. guji source pull {book} -w {ws}（出单格图要原图；图在 data_full/{book} 时建 data_full/_vol/{book} 链接）")
    print(f"  3. 出待审单（3d 首次上线，自动带上 3a ai_notes 与 3b/3c sent）：先看计划 guji land {book} -w {ws} --text-id {text_id} "
          f"--export-char {export}/{chapter}.char.json --text-vdir {vdir}；计数合理再加 --apply"
          "（开条目、推条目与线上单、发站；首发上线要先问用户，不想发站加 --no-publish）")
    print("  4. guji db pull → guji db push --dry-run（看 0 成批 delete、glyph_exported false）→ guji db push")
    print(f"  5. 网站：pages-books.json 加 {book}（3 位册号）、触发 iiif（vols={book}）与 proofing-sync（only={text_id}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
