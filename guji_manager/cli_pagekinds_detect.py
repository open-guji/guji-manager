# -*- coding: utf-8 -*-
"""guji start pagekinds-detect <册>：开书体检自动识别目录页、表页、校官职名短列页，建议册 `page_kinds`（GM1 12-08）。

只读（`--write` 才改本机册 yaml，**不推库**，推库另走 `guji db push`）。判据与护栏见 `ops/page_kinds_detect.py`。
前提：册的 `border_detect` 产物和原图已在本机（`guji start source pull`；1f 试跑里 border_detect 本来就先跑）。
缺 border_detect 产物时加 `--run`：只跑第一步 border_detect，不动别的步。

退出码：0 没有需要新声明的页；1 有建议（或点名与探测不一致）；2 没法探测（没产物、没原图）。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from ._cv import DEFAULT_PIPELINE, _add_override, _engine


def _write_sheet(book, rows: dict, out: Path, per_kind: int = 12) -> list[str]:
    """每类抽至多 `per_kind` 页（均匀取），拼成一张缩略图联系表，叠图给人看（1e 出口「每个新页型有叠图给用户看过」）。"""
    from PIL import Image, ImageDraw
    made = []
    out.mkdir(parents=True, exist_ok=True)
    for cls in ("table", "toc", "short", "zhiming", "guanxian", "juanti"):
        ps = sorted(p for p, r in rows.items() if r["class"] == cls or (cls == "toc" and r["class"] == "toc_weak"))
        if not ps:
            continue
        step = max(1, len(ps) // per_kind)
        pick = ps[::step][:per_kind]
        tiles = []
        for p in pick:
            im = Image.open(book.raw_path(p)).convert("L")
            im.thumbnail((280, 420))
            t = Image.new("L", (280, 440), 255)
            t.paste(im, (0, 20))
            ImageDraw.Draw(t).text((4, 4), f"p{p}", fill=0)
            tiles.append(t)
        cols = min(6, len(tiles))
        nrow = (len(tiles) + cols - 1) // cols
        sheet = Image.new("L", (280 * cols, 440 * nrow), 255)
        for i, t in enumerate(tiles):
            sheet.paste(t, ((i % cols) * 280, (i // cols) * 440))
        f = out / f"{book.id}-{cls}.png"
        sheet.save(f)
        made.append(str(f))
    return made


def _cmd_title_pin(args) -> int:
    from . import seg_pin as SP
    from .ops import title_leaf_pin as TLP
    out = Path(args.sheet or ".")
    rc = 0
    for pg in args.title_pin:
        page = int(pg)
        try:
            d, notes = TLP.build(args.book, page)
        except Exception as e:  # noqa: BLE001
            print(f"✗ p{page}：{e}", file=sys.stderr)
            rc = 1
            continue
        item = SP.make_item(d, "书名叶逐字框（title_leaf_boxes 起稿，人看叠图确认）")
        errs, warns = SP.lint_item(item)
        ov = SP.overlay(d, [], out / f"title-pin-{args.book}-{page}.png")
        print(f"p{page}：{len(d.cells)} 格；" + "；".join(notes) + (f"；叠图 {ov}" if ov else "；叠图没出（缺列图）"))
        for w in warns:
            print("  ⚠", w)
        if errs:
            print("  ✗ 格式有问题，不写：" + "；".join(errs), file=sys.stderr)
            rc = 1
        elif args.write:
            SP.write_item(SP.items_path(), item)
            print(f"  ✓ 已写本机钉子 {item['id']}（不推库；之后 guji db push、交单 --from row_segment --pages {page}）")
    return rc


#: guanxian／juanti 页型要的最低 cv（CV1 #2882，v0.12.33）
NEED_CV = (0, 12, 33)


def _yaml_cv_pin(f: Path):
    import re
    m = re.search(r'^cv_version:\s*"?v?(\d+)\.(\d+)\.(\d+)', f.read_text(encoding="utf-8"), re.M) if f.exists() else None
    return tuple(int(x) for x in m.groups()) if m else None


def _cmd_text_pin(args) -> int:
    """--text-pin 页 --col N --runs 7b,4s：衔名页单列按已知字数分格起钉（ops/roster_pin.py）。"""
    from . import seg_pin as SP
    from .ops import roster_pin as RP
    out = Path(args.sheet or ".")
    if not (args.col and args.runs):
        print("✗ --text-pin 要同时给 --col 列号 和 --runs 字数（如 7b,4s ＝大字 7＋小字 4）", file=sys.stderr)
        return 2
    rc = 0
    for pg in args.text_pin:
        page = int(pg)
        try:
            if args.runs.lower().startswith("title:"):       # title:6,2,4 ＝ 大字 6＋右行 a 2＋左行 b 4
                nb_, na_, nbb_ = (int(x) for x in args.runs.split(":", 1)[1].split(","))
                d, notes = RP.build_title(args.book, page, args.col, nb_, na_, nbb_)
            else:
                d, notes = RP.build(args.book, page, args.col, RP.parse_runs(args.runs))
        except Exception as e:  # noqa: BLE001
            print(f"✗ p{page}：{e}", file=sys.stderr)
            rc = 1
            continue
        item = SP.make_item(d, "衔名页按已知字数分格（roster_pin 起稿，人看叠图确认）")
        errs, warns = SP.lint_item(item)
        ov = SP.overlay(d, [], out / f"text-pin-{args.book}-{page}-c{args.col}.png")
        print(f"p{page} 第{args.col}列：{len(d.cells)} 格；" + "；".join(notes) + (f"；叠图 {ov}" if ov else "；叠图没出（缺列图）"))
        for w in warns:
            print("  ⚠", w)
        if errs:
            print("  ✗ 格式有问题，不写：" + "；".join(errs), file=sys.stderr)
            rc = 1
        elif args.write:
            SP.write_item(SP.items_path(), item)
            print(f"  ✓ 已写本机钉子 {item['id']}（不推库）")
    return rc


def cmd_pagekinds_detect(args) -> int:
    if getattr(args, "text_pin", None):
        return _cmd_text_pin(args)
    if getattr(args, "title_pin", None):
        return _cmd_title_pin(args)
    from .ops import page_kinds_detect as PKD
    eng = _engine(args.book, args.pipeline, quiet=True)
    book, store = eng.book, eng.store
    pages = book.resolve_pages(args.pages)
    if not PKD.cv_has_sparse_kinds():
        print("⚠ cv 版本不够：本 cv 的 special_page 没有卷题页（juanti）／官衔页（guanxian）判据，这两类页会被当成 body／封面漏掉，"
              "结果不可信。请升 cv 到含 d455251 的版（≥ 发出 juanti／guanxian 页型的版本）再跑。", file=sys.stderr)
        if not getattr(args, "allow_old_cv", False):
            return 2
    sc = PKD.scan(book, store, pages)
    if not sc["rows"]:
        print(f"✗ {book.id}：没有可探测的页（border_detect 产物或原图缺）。先 `guji start source pull {book.id}`，"
              f"再 `guji pipeline {args.pipeline} {book.id} --from border_detect --to border_detect --pages all --no-pack`",
              file=sys.stderr)
        return 2
    res = PKD.suggest(sc, gap=args.gap, blind=args.blind, table_gap=args.table_gap)
    res["book"] = book.id
    if args.sheet:
        res["sheets"] = _write_sheet(book, sc["rows"], Path(args.sheet))
    if args.json:
        res["rows"] = {str(p): {"class": r["class"], "why": r["why"]} for p, r in sc["rows"].items()}
        print(json.dumps(res, ensure_ascii=False))
    else:
        PKD.print_report(res)
        for f in res.get("sheets", []):
            print(f"联系表：{f}")
    if (args.write or args.write_all) and args.blind:
        print("✗ --blind 与 --write 不能同用", file=sys.stderr)
        return 2
    todo = res["new_pages"] if args.write_all else res["confident_pages"]
    if args.exclude:
        from ._cv import _expand_pages
        bad = set(_expand_pages(args.exclude))
        todo = {k: [p for p in v if p not in bad] for k, v in todo.items()}
        todo = {k: v for k, v in todo.items() if v}
    swap = res.get("cover_swap") or {}
    if (args.write or args.write_all) and (todo.get("guanxian") or todo.get("juanti") or swap.get("guanxian")) \
            and not getattr(args, "allow_old_cv", False):
        from ._cv import books_dir
        pin = _yaml_cv_pin(Path(books_dir()) / f"{book.id}.yaml")
        if pin is not None and pin < NEED_CV:
            print(f"✗ 不写：册 yaml 钉的 cv 是 {'.'.join(map(str, pin))}，低于 {'.'.join(map(str, NEED_CV))}，认不得 guanxian／juanti 页型；"
                  "写进去后旧 cv 一读配置就报「未知页型」，连拉原图都失败（史記 05 12-25）。"
                  "这册的页型随换包一起写：先换钉 cv ≥ v" + ".".join(map(str, NEED_CV)) + "（或这张单子 --cv 指定）再写；"
                  "确要现在写加 --allow-old-cv。", file=sys.stderr)
            return 2
    if getattr(args, "swap_cover", False) and (args.write or args.write_all) and swap.get("guanxian"):
        from ._cv import books_dir
        f = Path(books_dir()) / f"{book.id}.yaml"
        new, gone = PKD.remove_pages_from_kind(f.read_text(encoding="utf-8"), "cover", swap["guanxian"])
        if new:
            f.write_text(new, encoding="utf-8")
            print(f"已把 {PKD.fmt_ranges(gone)} 从 page_kinds.cover 拿掉（识别为官衔页，要出字；本机，不推库）")
            todo = {**todo, "guanxian": sorted(set(todo.get("guanxian", [])) | set(gone))}
    if todo.get("guanxian"):                       # 官衔页走职名页分支（不定字数），与 guanxian 同页（cv ≥ v0.12.33 允许）
        todo = {**todo, "roster": sorted(set(todo.get("roster", [])) | set(todo["guanxian"]))}
    if (args.write or args.write_all) and todo:
        from ._cv import books_dir
        f = Path(books_dir()) / f"{book.id}.yaml"
        new, added = PKD.merge_into_yaml(f.read_text(encoding="utf-8"), todo)
        if new:
            f.write_text(new, encoding="utf-8")
            print(f"\n已写 {f}（本机；不推库）：" + "；".join(f"{k} +{PKD.fmt_ranges(v)}" for k, v in added.items()))
            left = {k: [p for p in v if p not in set(added.get(k, [])) and p not in {q for x in (f2 for f2 in [res["declared"]]) for vv in x.values() for q in vv}] for k, v in res["new_pages"].items()}
            left = {k: v for k, v in left.items() if v}
            if left:
                print("低信心页没写（看联系表后用 --write-all，或手工加）：" + "；".join(f"{k} {PKD.fmt_ranges(v)}" for k, v in left.items()))
            gx_pages = todo.get("guanxian") or []
            if gx_pages:
                recipe, bad = PKD.guanxian_recipe(book, gx_pages)
                new2, n = PKD.merge_params_into_yaml(f.read_text(encoding="utf-8"), recipe)
                if new2:
                    f.write_text(new2, encoding="utf-8")
                    print(f"官衔页列窗等页级参数已写（{n} 项；vline_overrides、各步 expected_cols_pages、col_kind_pages 全 body）。"
                          "已同时点名 page_kinds.roster（cv ≥ v0.12.33 允许与 guanxian 同页）。")
                if bad:
                    print(f"✗ 官衔页 {bad} 算不出列窗（认不出书名框或框外没有衔名列），请看图手写。")
            print("写完后：看联系表或叠图确认，再重跑受影响的步（页型进 Step 参数指纹，旧产物会过期）。")
    return 1 if (res["new_pages"] or res["disagree"]) else 0


def add_parser(sub) -> None:
    p = sub.add_parser("pagekinds-detect",
                       help="[v2] 开书体检：自动探测目录页／表页／校官职名短列页，建议册 page_kinds（只读；--write 改本机册 yaml）")
    p.add_argument("book")
    p.add_argument("--pipeline", default=DEFAULT_PIPELINE)
    p.add_argument("--pages", default="all", help="页范围，缺省整册")
    p.add_argument("--gap", type=int, default=2, help="同类两段之间隔着几页「自己判成正文」的页时并成一段，缺省 2")
    p.add_argument("--table-gap", type=int, default=4, help="表页两段之间隔几页「自己判成正文」的页时并成一段（疏表页常只剩外框），缺省 4")
    p.add_argument("--sheet", default=None, help="把每类抽样页拼成联系表 PNG 存到这个目录，给人看图确认")
    p.add_argument("--blind", action="store_true", help="验证用：当作册里没点名页型（拿手工声明当金标比对时用；不要和 --write 一起）")
    p.add_argument("--write", action="store_true", help="只把高信心页（强目录／表页连成 ≥3 页的段）并进本机册 yaml 的 page_kinds（只加页，不改已有项；不推库）；弱特征并入、补洞、孤页、短列页留给联系表看图")
    p.add_argument("--swap-cover", action="store_true", help="与 --write 同用：册里点名 cover、却被识别为官衔页的页（如每册 p1），从 cover 拿掉改点名 guanxian（并走 roster 分支＋自动列窗）；本机改，不推库")
    p.add_argument("--exclude", nargs="*", default=None, help="写入时剔除这些页（看联系表判成误报的页，如 48-50），写法同页范围")
    p.add_argument("--write-all", action="store_true", help="含低信心页一起写（看过联系表再用）")
    p.add_argument("--text-pin", nargs="+", metavar="页", default=None,
                   help="衔名页单列按已知字数分格起钉：给页号，配 --col 和 --runs（如 7b,4s），出叠图，看过再加 --write")
    p.add_argument("--col", type=int, default=None, help="--text-pin：列号（右起，同 column_warp）")
    p.add_argument("--runs", default=None, help="--text-pin：这一列字数，N[b|s] 逗号分隔，b 大字 s 小字；书名叶一栏写 title:大字数,右行a数,左行b数（如 title:6,2,4）")
    p.add_argument("--allow-old-cv", action="store_true", help="cv 太旧、没有卷题页／官衔页判据时仍要跑（这两类页会漏掉，只给旧三类用）")
    p.add_argument("--title-pin", nargs="+", default=None, metavar="页",
                   help="书名叶（官衔页 title 形态）逐字框钉：给页号，起稿并出叠框图（--sheet 目录或当前目录，看图后再加 --write 写本机钉子，不推库）")
    p.add_argument("--json", action="store_true")
    _add_override(p)


def _cmd(args) -> None:
    sys.exit(cmd_pagekinds_detect(args))


COMMANDS = {"pagekinds-detect": (add_parser, _cmd)}
