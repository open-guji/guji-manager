# -*- coding: utf-8 -*-
"""CV 产物 → guji-page → guji-format 一章（A2：`NNN.pages.json` 生成；F3，overview#398）。只读产物，不改现有导出。

一章一组文件：`NNN.lines.md`、`NNN.pages.json`（版框/列条带/字格坐标 + 锚点）、`NNN.proof.json`（method/review/
channel/cand）、`NNN.norm.json`、`NNN.zi.json`；给了 `--punct`/`--entity` 就按锚点重挂后一并写出，并报告
多少条靠锚点、多少条退到偏移、多少条两头都对不上。格式见 `doc/formats/format_merge_a1.md`。

    python -m guji_manager.output.guji_format_export --products <products 根> --book vol02 --chapter 002 \\
        --meta meta.json --out out/ [--pages 1-188] [--split-table 裁剪框表.json] \\
        [--punct 002.punct.json --entity 002.entity.json] [--only pages]

`--meta` 同 `export_guji_page.py`。`--only pages` 只写 pages.json（A2 的最小交付）。

`--format char-cord`（F4，overview#419）出 book-text 新形态：`NNN.char.json`（字，文本真源）、`NNN.cord.json`
（只存像素框）、`NNN.norm.json`（按格位记例外），见 `guji_manager/formats/guji_char_cord.py`。走法是先照旧在内存里
出 pages.json，再纯转换；写出前核 schema、cord↔char 格位与页列号，并核 char 生成的分行稿与同一次导出的
lines.md 逐字相同。`--keys cv|lines` 选格位口径（缺省 cv，照 spec 02）。缺省 `--format legacy` = 原来那组文件。

    python -m guji_manager.output.guji_format_export --products <products 根> --book vol02 --chapter 002 \\
        --meta meta.json --out out/ --format char-cord --text-version 0.1.0 [--keys cv]

`--text-version` 在 char-cord 下必填、没有缺省（GUJI-679）：首次出写 0.1.0，已是 0.1.x 的册写 book-text 上的现行版本
（以前缺省写 0.1.0，出补丁前得先手工改回线上版本，踩过）。

**图（GUJI-740）**：char-cord 下缺省读本册的图片格（排除名单理由 figure）与插图块（`figure_region` 事件），用到图就多出
`NNN.fig.json` 与 `fig/NNN/<图 id>.png|webp`（从 cord 该页 `image.sha256` 那张页图裁，先找 `--page-images`、工作区原图，
sha 对得上才用，再取 R2 页图 `blob.open-guji.com`；`--no-fetch` 不上网）。`--prev-fig <book-text 现行 NNN.fig.json>`
沿用旧图 id、保留重绘图（导出到已有图的册要给）。`--no-figures` 不读插图块事件与图片格说明（图片格本身由 Step7 产物
定，照出，说明写「图形符号」）。
"""
from __future__ import annotations
from ..products_io import decide_pages, mixed_dirs

import argparse
import json
from pathlib import Path


from .char_cord_report import report as char_cord_report
from .guji_page_export import page_meta

from ..formats import guji_char_cord as cc
from ..formats import guji_format as gf
from ..formats import guji_page as gp
from ..formats.guji_page_cv import export_page


def _pages(spec: str | None, products: Path | None, book: str) -> list[int]:
    if not spec:
        if products is None:
            raise SystemExit("不给 --products 时要给 --pages")
        mx = mixed_dirs(products, book)
        if mx:
            print(f"   ⚠ {book}：char_decide/ 与 seed_admit/ 并存（迁移做了一半：老册没 migrate-name 就局部重跑）——"
                  f"按页并认：char_decide {mx[0]} 页，seed_admit 补 {mx[1]} 页")
        return sorted(int(p.stem[1:]) for p in decide_pages(products / book))
    out: list[int] = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-")
            out += range(int(a), int(b) + 1)
        elif part.strip():
            out.append(int(part))
    return out



def _clip_boxes(page: dict) -> None:
    """字框／格框略出图边（切分时贴边一格的外沿超出几十 px，殿本 vol59 p58）→ 裁到图内；整个在图外的不动，让检查报出来。"""
    W, H = (page.get("image") or {}).get("width"), (page.get("image") or {}).get("height")
    if not (W and H):
        return
    for k in ("glyphs", "cells"):
        for o in page.get(k, []):
            b = o.get("box")
            if not b or (b[0] >= 0 and b[1] >= 0 and b[0] + b[2] <= W and b[1] + b[3] <= H):
                continue
            x0, y0, x1, y1 = max(b[0], 0), max(b[1], 0), min(b[0] + b[2], W), min(b[1] + b[3], H)
            if x1 > x0 and y1 > y0:
                o["box"] = [x0, y0, x1 - x0, y1 - y0]

def page_shas(book: str, pages, products: Path | None) -> dict[int, str]:
    """各页现行切分的页状态戳（带 cv 的「@alt」后缀＝该页有两套切分），写进 cord 页的 `cells_sha`。取不到的页不给。"""
    from .._cv import ProductStore
    from ..uid import source
    st = ProductStore(products) if products else ProductStore()
    out: dict[int, str] = {}
    for p in pages:
        try:
            sha = source.cells_sha(st, book, int(p))
        except Exception:  # noqa: BLE001 —— 取不到戳不拦（老产物）
            continue
        if sha:
            out[int(p)] = sha
    return out


def stale_uid_pages(book: str, pages, products: Path | None) -> list[int]:
    """账上现行行带 cells_sha、而产物这一页的切分戳不同 → 这页没入账（11-26 殿本 vol07／vol20 换包：
    新包切分没 advance 就导，u 按格号照抄旧切分，丢格的旧 u 也没进作废）。取不到戳的页不算。"""
    from ..cell_ref import _ledger
    led = _ledger(book)
    if led is None or not led.exists:
        return []
    from .._cv import ProductStore
    from ..uid import source
    st = ProductStore(products) if products else ProductStore()
    out = []
    for p in pages:
        cur = led.page(int(p)) or {}
        if not cur.get("cells_sha"):
            continue
        try:
            sha = source.cells_sha(st, book, int(p))
        except Exception:  # noqa: BLE001 — 取不到戳不拦（老产物）
            continue
        if sha and sha != cur["cells_sha"]:
            out.append(int(p))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--products", default=None)
    ap.add_argument("--book", required=True)
    ap.add_argument("--chapter", required=True, help="book-text 章号 NNN，如 002")
    ap.add_argument("--meta", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pages", default=None, help="如 1-188 或 3,4,7；缺省 = 产物里有 seed_admit 的全部页")
    ap.add_argument("--split-table", default=None)
    ap.add_argument("--punct", default=None)
    ap.add_argument("--entity", default=None)
    ap.add_argument("--only", choices=("pages",), default=None, help="只对 legacy")
    ap.add_argument("--format", choices=("legacy", "char-cord"), default="legacy",
                    help="legacy = lines.md＋pages/proof/norm/zi.json；char-cord = char.json＋cord.json＋norm.json")
    ap.add_argument("--pending", help="char-cord：同版待审单 pending.json；单上的格写首选字、去 lacuna；不写 pending_reason（待审信息在 KV，book-text 只录首选字；需 guji-manager ≥ #429 的 apply_pending）")
    ap.add_argument("--keys", choices=cc.KEYS, default="cv", help="char-cord 的格位口径")
    ap.add_argument("--text-version", default=None,
                    help="char-cord 必填：char 的 version（首次 0.1.0；已有的册写 book-text 现行版本）")
    ap.add_argument("--no-figures", action="store_true", help="不读插图块事件与图片格说明（图片格照 Step7 产物出）")
    ap.add_argument("--prev-fig", default=None, help="book-text 现行的同章 fig.json：沿用图 id、保留重绘图")
    ap.add_argument("--page-images", default=None, help="页图目录（<页>.png），裁图先找这里")
    ap.add_argument("--no-fetch", action="store_true", help="裁图不取 R2 页图（只用本地）")
    ap.add_argument("--no-uid", action="store_true",
                    help="char-cord：册有字格身份账也不写 u（缺省有账就写 u、u_max、u_retired，char v0.6）")
    ap.add_argument("--prev-char", default=None,
                    help="char-cord 有身份账时：book-text 现行的同章 char.json，保 u 连续（旧版有、本次没导出的 u 记进 u_retired）；"
                         "缺省按册配置自动找（GUJI_BOOK_TEXT 本机仓，没有就取 GitHub main）")
    ap.add_argument("--no-cord-sha", action="store_true", help="char-cord：cord 页不写 cells_sha、两套切分页的格不加 u（旧口径，逐字节同以前）")
    ap.add_argument("--no-prev-char", action="store_true", help="不参考 book-text 现行 char（首次出、或明知不要连续）")
    ap.add_argument("--no-text-skip", action="store_true",
                    help="不理册配置 text_skip_pages（重装重复页等「留格不出正文」的页照出正文；只给排查用）")
    a = ap.parse_args(argv)
    if a.format == "char-cord" and not a.text_version:
        ap.error("--format char-cord 要给 --text-version：首次出写 0.1.0，已有的册写 book-text 上的现行版本"
                 "（<册目录>/index.json 的 chapters[].text_version）")

    meta = json.loads(Path(a.meta).read_text(encoding="utf-8"))
    if a.split_table:
        rows = [r for r in json.loads(Path(a.split_table).read_text(encoding="utf-8")) if r["vol"] == a.book]
        meta.setdefault("defaults", {})["split_rows"] = rows
    products = Path(a.products) if a.products else None
    pages, bad = [], 0
    plist = _pages(a.pages, products, a.book)
    if not a.no_text_skip:          # 册配置 text_skip_pages：重装重复页等「留格不出正文」（GM2 12-04，#1763）
        from ..text_skip import describe, skip_pages
        skip = {p: i for p, i in skip_pages(a.book).items() if p in set(plist)}
        if skip:
            plist = [p for p in plist if p not in skip]
            print(f"   不出正文的页 {len(skip)} 页（册配置 text_skip_pages）：{describe(skip)}")
    from ..feedback.vision import vision_pending_ids     # 看图判错待人审：导出记 review=pending
    pend = vision_pending_ids(a.book, plist, a.products)
    figure_alts, regions, _skipped, _desc = {}, {}, [], []
    if a.format == "char-cord" and not a.no_figures:
        from ..feedback.figures import book_text_reader, figure_cells, resolved_figure_regions
        from ..exclusion_page import default_sha_of
        _tc, _read_err = book_text_reader(a.book, no_prev_char=bool(a.no_prev_char))      # 书文现行字：认不出的格书文仍是真字就不导成 □（用户 12-28）
        if _read_err is not None:
            print(f"   ⚠ 读不到书文现字（{type(_read_err).__name__}），认不出格宁停不改：保留包里原字，不导成 □（见下单列）")
        _unread: list = []
        _kept: list = []

        figure_alts = figure_cells(a.book, sha_of=default_sha_of(), skipped=_skipped, unreadable=_unread, kept_for_review=_kept, described=_desc,
                                   text_char_of=_tc)
        if _desc:
            print(f"   认不出但用户写了部件描述的 {len(_desc)} 格，照用户的导（不护书文代用字），请书线核书文现字：{_desc[:10]}")
        if _kept:
            print(f"   ⚠ 排除名单里 {len(_kept)} 个『非字』格书文是真字，又没有「本人票＋新包也判非字」两边一致：留字、挂待审，请核：{_kept[:10]}")
        if _unread:
            print(f"   ⚠ {len(_unread)} 个认不出格读不到书文现字，保留包里原字、不导成 □，换包时请单列核：{_unread[:10]}")
        if _skipped:
            print(f"   排除名单里 {len(_skipped)} 格书文是真字（认不出）或后来有人裁字：不导成 □／图（导出后回读核实是否留住，见下）：{_skipped[:10]}")
        regions = {pg: r for pg, r in resolved_figure_regions(a.book).items() if pg in set(plist)}
    force_stack: set[str] = set()
    stack_notes: list = []
    if a.format == "char-cord" and not a.no_uid:
        # 账里已是叠格（.1/.2）的格：导出一律拆，整格上人给的字不落进这两格（康熙 03:35:3:14，KX 12-22）
        from ..u_stamp import export_uids as _eu
        _u = _eu(a.book)
        for k in ((_u or {}).get("map") or {}):
            kk = k.split(":", 1)[1] if k.startswith(f"{a.book}:") and k.count(":") >= 3 else k
            if "." in kk:
                force_stack.add(f"{a.book}:{kk.rsplit('.', 1)[0]}")
    from ..stacked import stack_rulings
    srul = stack_rulings(a.book)          # 叠格 .n 上的人裁／看图确认（cv 包里没有 .n 格，导出时补读；没有就是空）
    if srul:
        print(f"   叠格上有 {len(srul)} 条确认（人 {sum(r.level in ('human', 'reader') for r in srul.values())}）：优先于圈读数")
    for p in plist:
        try:
            page = export_page(a.products, a.book, p, page_meta(meta, p), pending_ids=pend, figure_alts=figure_alts,
                               stack_rulings=srul, force_stack=force_stack, stack_notes=stack_notes)
        except Exception as e:  # noqa: BLE001 — 缺产物的页报出来、不中断整章
            print(f"   ✗ p{p}: {type(e).__name__}: {e}")
            bad += 1
            continue
        _clip_boxes(page)
        errs = gp.check(page)
        if errs:
            print(f"   ✗ p{p} 检查不过：{errs[:3]}")
            bad += 1
        pages.append(page)
    for sid, why, glyphs, hc in stack_notes:
        print(f"   叠格：{sid}（读数「{glyphs}」，人给的整格字「{hc}」）：{why}")
    load = (lambda x: json.loads(Path(x).read_text(encoding="utf-8")) if x else None)
    files = gf.to_guji_format(pages, chapter=a.chapter, punct=load(a.punct), entity=load(a.entity))
    pj, md = files[f"{a.chapter}.pages.json"], files[f"{a.chapter}.lines.md"]
    back, _ = gf.from_guji_format(files)                      # 往返自检：读回来必须等于去 ext 的原页
    if back != [gp.strip_ext(p) for p in pages]:
        print("   ✗ 往返自检不过：guji-format 读回的 guji-page 与原页不同")
        bad += 1
    if a.format == "char-cord":
        conv = dict(zi=files[f"{a.chapter}.zi.json"], norm=files[f"{a.chapter}.norm.json"],
                    version=a.text_version, keys=a.keys, chapter=a.chapter)
        from ..u_stamp import export_uids
        uids = None if a.no_uid else export_uids(a.book)
        if uids is not None:
            print(f"   字格永久编号：账上 {len(uids['map'])} 格、u_max {uids['u_max']}、作废 {len(uids['u_retired'])} → char v0.6")
            stale = stale_uid_pages(a.book, plist, products)
            if stale:
                print(f"   ✗ 字格永久编号：{len(stale)} 页的产物切分不是账上现行那份（第 {stale[:10]} 页）——按格号取 u 会把号挂错格。"
                      f"先把这份切分入账（步骤）：①包已取到本机 products/{a.book} 时先演练 guji uid sync {a.book} -w <工作区> --local --no-push"
                      f"（看 entered 页数、via 里 gone/merge/new 是否合理）；②再 guji uid sync {a.book} -w <工作区> --local"
                      f"（若报「本地有改了还没推」，改用 guji db sync -w <工作区> --only feedback/uid/{a.book}.jsonl）；"
                      f"③写中心库前读写库锁、避开别线窗口；④再重导。没有本机包用 --label <包>；同一份切分重跑用 guji uid advance {a.book}")
                return 1
        prev_char = None
        if uids is not None and not a.no_prev_char:
            if a.prev_char:
                prev_char = load(a.prev_char)
            else:
                from ..uid.booktext import load_raw
                got = load_raw(a.book)
                prev_char = got[0] if got else None
                print(f"   保 u 连续：参考 book-text 现行 {got[2]}" if got
                      else "   保 u 连续：找不到 book-text 现行 char（首次出？），不参考")
        shas = None if a.no_cord_sha else page_shas(a.book, plist, products)
        if shas:
            print(f"   cord 页状态戳：{len(shas)} 页，其中两套切分（@alt）{sum('@alt' in v for v in shas.values())} 页（这些页的 cord 格加 u）")
        new, rep = cc.from_pages_json(pj, **conv, figure_regions=regions, prev_fig=load(a.prev_fig), uids=uids,
                                      prev_char=prev_char, cells_sha=shas)
        pre = None
        full_char = None
        if uids is not None and uids.get("dup_cells"):
            # 账里登记过「重复格，已作废」的格：导出不收（from_pages_json 跳过），但原稿 lines.md 里还有它们。核往返拿「不跳过」的那份 char 来比
            # （只多这批登记过的格，其余差异照旧报错；GM2 12-26，脉经 5:33:4:4b）
            _dm = dict(uids["map"])
            for _k in uids["dup_cells"]:
                _dm.setdefault(_k, -1)
            full_char = cc.from_pages_json(pj, **conv, figure_regions=regions, prev_fig=load(a.prev_fig), uids={**uids, "map": _dm, "dup_cells": []},
                                           prev_char=prev_char, cells_sha=shas)[0][f"{a.chapter}.char.json"]
        if a.pending:
            import copy
            pre = copy.deepcopy(full_char or new[f"{a.chapter}.char.json"])    # 核往返用改前的：9.1 的 lines.md 不知道待审原因
            pn = cc.apply_pending(new[f"{a.chapter}.char.json"], load(a.pending))
            print(f"   待审原因：写 {pn['stamped']} 格（去 lacuna {pn['lacuna_dropped']}），图片格不动 {pn['fig_skipped']}，"
                  f"单上有、char 里没有 {pn['missing']}")
        import copy as _copy
        _kp = _kept_pre = None
        if prev_char and not a.no_prev_char:
            from .keep_prev_real import keep_prev_real
            from .. import waive as _wv
            from .keep_prev_real import blank_ok_us     # 同一张「允许变空表」（--waive swap_blank_ok="书:册:u=依据"，台账 ai-team domain/GM/GM3/换包允许变空表/），不另立名单
            _ok_us = blank_ok_us({a.book, __import__("os").environ.get("GUJI_WORKSPACE", "").rstrip("/").rsplit("/", 1)[-1]} - {""}, a.chapter, _wv.reason("swap_blank_ok"))
            _ok_cells = set()          # 用户判非字的票本身不够：没进表的一律留书文字，列单交书线看图
            _char = new[f"{a.chapter}.char.json"]
            _rt_copy = _copy.deepcopy(_char)
            _mm: list = []
            _nu: list = []
            _kp = keep_prev_real(_char, prev_char, _ok_cells, _ok_us, new.get(f"{a.chapter}.fig.json"), mismatch_out=_mm, no_u_out=_nu)
            if _nu:
                print(f"   ✗ 书文整册没有 u、包里格有 u：{len(_nu)} 格要回写书文字但无法按 u 对格，不回写，请先补 u：" + "、".join(f"{x['a']}{x['old']}" for x in _nu[:12]))
                bad += 1
            _dtxt = {k.split(":", 1)[1]: str(figure_alts.get(k, "")) for k in _desc}
            if _kp or _mm or _nu:      # 写进报告文件（含用户有部件描述、被留书文字的格），不只打印
                import os as _os
                _os.makedirs(a.out, exist_ok=True)
                _rows = ["类别\t书\t章\t格号\tu\t书文字\t新结果\t用户描述"]
                _rows += [f"留书文字\t{a.book}\t{a.chapter}\t{x['a']}\t{x['u']}\t{x['old']}\t{x['new']}\t{_dtxt.get(x['a'], '')}" for x in _kp]
                _rows += [f"u与格号不一致\t{a.book}\t{a.chapter}\t{x['a']}\t{x['u']}\t{x['old']}\tprev_a={x['prev_a']}\t{_dtxt.get(x['a'], '')}" for x in _mm]
                _rows += [f"书文无u未回写\t{a.book}\t{a.chapter}\t{x['a']}\t{x['u']}\t{x['old']}\t\t{_dtxt.get(x['a'], '')}" for x in _nu]
                with open(_os.path.join(a.out, f"{a.chapter}.keep_real.tsv"), "w", encoding="utf-8") as _f:
                    _f.write("\n".join(_rows) + "\n")
                print(f"   留字报告：{a.out}/{a.chapter}.keep_real.tsv")
                _desck = [x for x in _kp if _dtxt.get(x['a'])]
                if _desck:
                    print(f"   ⚠ 其中用户有部件描述、暂留书文字的 {len(_desck)} 格（见报告文件，交书线看图）")
            if _mm:
                print(f"   ✗ 书文里的 u 与包里格号不一致 {len(_mm)} 格（切位可能改过），没写、不按格号硬套，请书线核：" + "、".join(f"u{x['u']} 包{x['a']}≠书文{x['prev_a']}（{x['old']}）" for x in _mm[:12]))
                bad += 1
            if _kp:
                _kept_pre = _rt_copy
                print(f"   ⚠ 新结果把书文现字（真字）导成 □／图的 {len(_kp)} 格，已留书文字（只有进了允许变空表（--waive swap_blank_ok）的格才可变空；其余请书线看图）："
                      + "、".join(f"{x['a']}{x['old']}←{x['new']}" for x in _kp[:12]) + ("…" if len(_kp) > 12 else ""))
            if _skipped:       # 回读核实：日志说「字留着」的格，最终 char 里真是真字
                from ..real_char import is_real_char as _irc
                _fin = {c.get("a"): c for _, _, c in _iter_cells(_char)}
                _lost = [k for k in _skipped if (_fin.get(k.split(":", 1)[1]) is not None
                         and (not _irc(_fin[k.split(":", 1)[1]].get("c")) or _fin[k.split(":", 1)[1]].get("fig") is not None))]
                print(f"   回读核实：排除名单放开的 {len(_skipped)} 格，{len(_skipped) - len(_lost)} 格最终是真字" + (f"；⚠ {len(_lost)} 格没留住：{_lost[:10]}" if _lost else ""))
                bad += bool(_lost)
        fig = new.get(f"{a.chapter}.fig.json")
        if fig is not None:
            for e in cc.crop_figures(fig, new[f"{a.chapter}.cord.json"], _image_loader(a), a.out):
                print(f"   ✗ {e}")
        dg = rep.get("u_retired_dangling") or []
        if dg:
            print(f"   作废号 into 目标不在本章 char 里 {len(dg)} 条，降成 gone（号照样退役）："
                  + "、".join(f"{x['u']}→{x['into']}" for x in dg[:12]) + ("…" if len(dg) > 12 else ""))
        ux = rep.get("u_unexported") or []
        if ux:
            print(f"   旧版有、本次没导出的 u {len(ux)} 个，记进 u_retired（gone，不复用）："
                  + "、".join(map(str, ux[:20])) + ("…" if len(ux) > 20 else ""))
        rv = rep.get("u_revived") or []
        if rv:
            print(f"   ⚠ 旧版已作废、本次又出现在格里的 u {len(rv)} 个（账与 book-text 不一致，请报 CV0）："
                  + "、".join(map(str, rv[:20])))
        cc.write_files(new, a.out)
        if uids is not None:        # 标注层（圈、书名框；没开框检测的册没有 in_frame，不出文件）
            from . import annotation_export as ae
            from .._cv import ProductStore
            char_doc = new[f"{a.chapter}.char.json"]
            ann_path = Path(a.out) / f"{a.chapter}.annotation.json"
            old_ann = json.loads(ann_path.read_text(encoding="utf-8")) if ann_path.exists() else None    # 输出目录里已有的标注层：人写的条目（source=human:*）重导不丢
            ruled = {k.rsplit(".", 1)[0] for k in srul}      # 叠格上有确认的整格 id：圈读数分低也进标注层
            opt = ae.options()      # 按书开关（workspace.yaml annotation:，缺省＝旧口径）
            ann = ae.build(char_doc, ae.read_frames(ProductStore(products) if products else ProductStore(), a.book,
                                                    [p["page"] for p in char_doc["pages"]], ruled, keep_all=opt["keep_all"]),
                           old_doc=old_ann, keep_all=opt["keep_all"], exclude=opt["exclude"], weak_ok=opt["weak_ok"])
            wrote = ae.write(Path(a.out) / f"{a.chapter}.annotation.json", ann)
            if wrote:
                print(f"   标注层：{len(ann['annotations'])} 条（圈 {sum(x['kind'] == 'circle' for x in ann['annotations'])}、"
                      f"书名框 {sum(x['kind'] == 'shuming' for x in ann['annotations'])}）→ {a.chapter}.annotation.json")
        _write_gaps(a, plist)
        st = cc.stats(new[f"{a.chapter}.char.json"], new[f"{a.chapter}.cord.json"])
        fr = rep["figures"]
        print(f"{a.book} 章 {a.chapter}（char-cord，keys={a.keys}）：{st['pages']} 页、{st['cells']} 格（有框 {st['boxed']}）、"
              f"阙文 {st['lacuna']}（其中带推测字 {st['guess_c']}）；没写进 cord 的 {rep['dropped']} → {a.out}")
        if fig is not None:
            print(f"   图：图片格 {fr['inline']}、插图块 {fr['block']}（占掉的格 {len(fr['dropped_cells'])}）、"
                  f"保留重绘 {fr['kept']} → {a.out}/fig/{a.chapter}/")
        base = cc.from_pages_json(pj, **conv)[0][f"{a.chapter}.char.json"] if regions else pre
        if base is None and full_char is not None:
            base = full_char
        if base is None and _kept_pre is not None:
            base = _kept_pre          # 往返核对用未加护字的那份（lines.md 来自包，不知道书文现字）
        bad += char_cord_report(new, md, roundtrip_char=base)
        return 1 if bad else 0
    if a.only == "pages":
        files = {k: v for k, v in files.items() if k.endswith(".pages.json")}
    gf.write_files(files, a.out)
    _write_gaps(a, plist)
    n_cells = sum(len(p["cells"]) for p in pj["pages"])
    n_box = sum(1 for p in pj["pages"] for c in p["cells"] if c.get("box"))
    print(f"{a.book} 章 {a.chapter}：{len(pages)} 页、{pj['n_chars']} 字元、{n_cells} 格（有框 {n_box}）→ {a.out}")
    idx = gf.anchor_index(pj)
    for name, path in (("punct", a.punct), ("entity", a.entity)):
        if path:
            _, rep = gf.reattach(load(path), idx, md)
            print(f"   {name}：按锚点 {rep['by_anchor']}、退到偏移 {rep['by_offset']}、对不上 {len(rep['lost'])}")
    return 1 if bad else 0


GAPS_SCHEMA = "guji-gaps/0.1"


def _iter_cells(doc: dict):
    for pg in (doc or {}).get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                yield pg, col, c


def _write_gaps(a, plist: list[int]) -> None:
    """册 yaml `gaps:` 里落在这一章的缺页 → `NNN.gaps.json`（没有就不写，也删掉同名旧文件）。

    单立一个文件，不进 lines.md／char.json：那两样是纯字流，坐标口径（页:列:格）和 book-text 校验器都按它走，
    插一行注记会把格位算错。网站读这个文件，在 `after_page` 那张图之后画缺页卡、文字版插 `note` 那一行。"""
    from .._cv import load_book
    try:
        from .._cv import gap_note, gaps_for_pages
    except ImportError:         # 老 cv（史記 0.7.103 等 patch 线）没有册 yaml `gaps:`，自然也没有缺页可写
        return
    gaps = gaps_for_pages(load_book(a.book).gaps, plist)
    path = Path(a.out) / f"{a.chapter}.gaps.json"
    if not gaps:
        path.unlink(missing_ok=True)
        return
    doc = {"schema": GAPS_SCHEMA, "book": a.book, "chapter": a.chapter,
           "gaps": [{**g, "note": gap_note(g)} for g in gaps]}
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"   缺页 {len(gaps)} 处 → {path.name}")


def _image_loader(a):
    """`(页, sha256) → PIL 图 | None`：`--page-images/<页>.png` → 工作区原图 → R2 页图；本地的 sha 对不上不用。"""
    import hashlib
    import io
    import urllib.request

    from PIL import Image

    def local(page: int) -> list[Path]:
        out = [Path(a.page_images) / f"{page}.png"] if a.page_images else []
        try:
            from .._cv import load_book
            out.append(Path(load_book(a.book).raw_path(page)))
        except Exception:  # noqa: BLE001 — 没有工作区就只看别的来源
            pass
        return out

    def load(page: int, sha: str | None):
        for p in local(page):
            if p.exists():
                data = p.read_bytes()
                if not sha or hashlib.sha256(data).hexdigest() == sha:
                    return Image.open(io.BytesIO(data))
        if sha and not a.no_fetch:
            url = f"https://blob.open-guji.com/sha256/{sha[:2]}/{sha}.png"
            req = urllib.request.Request(url, headers={"User-Agent": "open-guji-cv/export-fig"})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    data = r.read()
            except OSError as e:
                print(f"   ✗ 取 R2 页图失败 p{page}：{e}")
                return None
            if hashlib.sha256(data).hexdigest() == sha:
                return Image.open(io.BytesIO(data))
        return None
    return load


if __name__ == "__main__":
    raise SystemExit(main())
