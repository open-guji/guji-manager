"""`glyph-db` 子命令：跨书字形数据库（SQLite）的导入、重建、导出、自检。

2026-10-06 cv 大清理（overview#413）从退役的 v1 入口 `__main__.py` 搬来，挂在 `guji` 与 `guji-cv` 两个入口下。
函数体原样照搬，只把 `_book_out_dir` 一并带过来。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def cmd_glyph_db(args):
    """M8 跨书字形数据库：stats / export / rebuild / import-font / 自检。

    索引库（SQLite）的落盘位置统一交给 `core.workspace.glyph_db_path()` 解析
    （`GUJI_GLYPH_DB` → `GUJI_WORKSPACE/output/glyph.db` → 仓内默认），不再由
    `--store` 推出——`--store` 只表示「真源（JSONL+PNG）在哪」，是 rebuild 的
    读入口、export 的写出口。库路径只有这一处说了算，`glyph_match` /
    `seed_admit` 读的是同一个 `glyph_db_path()`，rebuild 之后不必手工搬库。
    （库路径 P0：以前这里写的是 `<store>/glyphdb.sqlite`，与真正被读取的
    `glyph_db_path()` 不是同一个文件——干净环境上 rebuild 看着成功，
    `glyph_match` 却读到空库，静默出错、exit 0。）

    （库路径 P0 另一半：`--store` 同样不能就地当裸路径用——它以前是相对 CWD
    的字面量，即使 `GUJI_WORKSPACE` 设对了也不会跟着走，在仓根跑会读到仓根
    遗留的 `glyph_store/`（94 条）而不是工作区里的 `output/glyph_store/`
    （16,557 条），且不报错、只让下游数字全线变小。现在统一过
    `core.workspace.glyph_store_path()`：不传按工作区解析，传相对路径按工作区
    解释，传绝对路径当覆盖。）
    """
    import os
    from ._cv import GlyphDB
    from ._cv import assert_workspace_declared, glyph_db_path, glyph_store_path

    if getattr(args, "workspace", None):
        os.environ["GUJI_WORKSPACE"] = str(Path(args.workspace).expanduser().resolve())
    if getattr(args, "allow_sample_db", False):
        os.environ["GUJI_ALLOW_SAMPLE_DB"] = "1"
    assert_workspace_declared()

    if args.action in PIN_ACTIONS:
        _pin_action(args)
        return
    if args.action == "backfill":      # 放行格回库（自己开关库，不走下面的公共 db 句柄）
        from .ops import lib_backfill as LB
        if args.from_pool:             # 一次性补历史册的第二步：合各册候选统一挑、入库
            import glob as _glob
            kw = {"cap": args.cap} if args.cap else {}
            rep = LB.run_pools(sorted(_glob.glob(str(Path(args.from_pool) / "*.pkl"))), apply=args.apply,
                               batch=args.batch, report=args.report, log=print, **kw)
            print(("✓ " if rep.get("admitted") else "（只报告，没动库）" if not args.apply else "") + LB.summary(rep))
            return
        if not args.books:
            raise SystemExit("backfill 要给 --books 册号（逗号分隔）")
        kw = {}
        if args.pool:
            Path(args.pool).mkdir(parents=True, exist_ok=True)
            for b in [x.strip() for x in args.books.split(",") if x.strip()]:
                rep = LB.run([b], pool=str(Path(args.pool) / f"{b}.pkl"), log=print,
                             **({"channels": tuple(x.strip() for x in args.channels.split(",") if x.strip())}
                                if args.channels else {}))
                print(f"  {b}: 候选 {rep.get('pooled', 0)} 格存到 {args.pool}/{b}.pkl；{LB.summary(rep)}")
            return
        if args.cap:
            kw["cap"] = args.cap
        if args.channels:
            kw["channels"] = tuple(x.strip() for x in args.channels.split(",") if x.strip())
        if args.steal_check:
            kw["steal_check"] = True
        if args.steal_cells_max is not None:
            kw["steal_cells_max"] = args.steal_cells_max
        rep = LB.run([b.strip() for b in args.books.split(",") if b.strip()], apply=args.apply,
                     batch=args.batch, report=args.report, log=print, **kw)
        print(("✓ " if rep.get("admitted") else "（只报告，没动库）" if not args.apply else "") + LB.summary(rep))
        return
    if args.action == "backfill-audit":   # 回库事后核：两轮产物比，只害不帮的回库字撤库
        from .ops import lib_round_audit as RA
        if not (args.books and args.before and args.after):
            raise SystemExit("backfill-audit 要给 --books 册号、--before 前一轮产物根、--after 后一轮产物根")
        rep = RA.run([b.strip() for b in args.books.split(",") if b.strip()], args.before, args.after,
                     batches={x.strip() for x in args.batches.split(",") if x.strip()} if args.batches else None,
                     top=args.top, apply=args.apply, batch=args.batch, report=args.report, log=print)
        for r in rep["withdraw"][:30]:
            print(f"  撤 {r['char']}：抢首位 {r['harm_top1']}、进前几 {r['harm_topn']}，回库例 {len(r['instances'])}，格 {' '.join(r['cells'][:3])}")
        print(("✓ " if rep.get("applied") else "（只报告，没动库）" if not args.apply else "") + RA.summary(rep))
        if rep.get("applied"):
            print("  接着 guji db sync 推上中心库；钉快照的书要出新快照、下一轮改钉")
        return
    if args.action == "keep-human":    # 人裁刻例改标／撤重复、不作废人裁（ops/keep_human.py）：只吃显式清单
        from .ops import keep_human as KH
        if not args.specs:
            raise SystemExit("keep-human 要给 --specs 清单（jsonl，一行一个实例）")
        rep = KH.run(args.specs, decided_by=args.decided_by, basis=args.basis, apply=args.apply,
                     batch=args.batch, log=print)
        if args.report:
            Path(args.report).write_text(json.dumps(rep, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(("✓ 已处理：" if args.apply and rep.get("applied") else "（只报告，没动）") + KH.summary(rep))
        if rep["refused"] or (rep.get("applied") or {}).get("errors"):
            sys.exit(1)
        return
    if args.action == "ai-audit":      # AI 定的改标／撤库（ops/glyph_audit_ai.py）：level=ai，不作废人裁，改标过放行闸
        from .ops import glyph_audit_ai as GA
        if not args.specs:
            raise SystemExit("ai-audit 要给 --specs 清单（jsonl 或 json 数组，一行一个实例）")
        if args.level != "ai":
            raise SystemExit("ai-audit 要写明 --level ai（只写 AI 级；人定的走 keep-human）")
        store = None
        if args.products:
            from ._cv import ProductStore
            store = ProductStore(Path(args.products))
        rep = GA.run(args.specs, decided_by=args.decided_by, basis=args.basis, level=args.level,
                     apply=args.apply, batch=args.batch, store=store, log=print)
        if args.report:
            Path(args.report).write_text(json.dumps(rep, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(("✓ 已处理：" if args.apply and rep.get("applied") else "（只报告，没动）") + GA.summary(rep))
        if rep["refused"] or (rep.get("applied") or {}).get("errors"):
            sys.exit(1)
        return
    if args.action == "mark-restored":  # 撤后原样补回的刻例：撤例行 reason 补 restored 备注（ops/glyph_restored.py）
        from .ops import glyph_restored as GR
        if not args.specs:
            raise SystemExit("mark-restored 要给 --specs 清单（tsv 带 instance_id 列，或一行一个实例）")
        rep = GR.run(args.specs, basis=args.basis, do_apply=args.apply, log=print)
        print(("✓ 已补 " if args.apply else "（只报告，没动）可补 ") + f"{rep['applied'] if args.apply else rep['ok']} 条，跳过 {rep['skipped']}，不合格 {len(rep['refused'])}"
              + ("；接着 guji db push --with-glyph --dry-run 看一眼再推（字形库账本缺省不推），推完读回" if args.apply and rep["applied"] else ""))
        if rep["refused"]:
            sys.exit(1)
        return
    if args.action == "rekey-list":     # 按批准的逐实例清单改刻例键（ops/glyph_rekey_list.py；殿本 12-04）
        from .ops import glyph_rekey_list as GK
        if not args.specs:
            raise SystemExit("rekey-list 要给 --specs 批准清单（glyph-db stale --rekey 出的 tsv）")
        rep = GK.run(args.specs, do_apply=args.apply, batch=args.limit, report=args.report, dedup=args.dedup, log=print)
        print(json.dumps({k: rep.get(k) for k in ("rows", "todo", "done", "clash", "clash_by_class", "out_of_list", "applied", "dedup")},
                         ensure_ascii=False))
        if rep["clash"] and not args.dedup:
            print(f"⚠ {rep['clash']} 条新键在库里已有实例（同格同字录了两遍），没改；用户批了去重再加 --dedup")
        if args.apply and rep["applied"]:
            print("✓ 已改，接着 guji db push --with-glyph --dry-run 看一眼再推（字形库账本缺省不推），推完读回")
        if rep["refused"]:
            sys.exit(1)
        return
    if args.action == "stale":          # 重切后刻例图过期清单（ops/glyph_stale.py，只读）
        from .ops import glyph_stale as GS
        rep = GS.run(args.books, thr=args.iou, report=args.report, rekey=args.rekey, book_text=args.book_text, log=print)
        print(json.dumps({k: rep[k] for k in ("stat", "rows", "report", "rekey")}, ensure_ascii=False))
        return
    if args.action == "ncc-check":      # 重切后例图错位自查：库图 vs 现行包同格字块 NCC（ops/glyph_ncc.py，只读）
        from .ops import glyph_ncc as GN
        if not args.books:
            raise SystemExit("ncc-check 要给 --books 册号（逗号分隔）")
        rep = GN.run([b.strip() for b in args.books.split(",") if b.strip()], thr=args.ncc_thr, human_only=args.human_only,
                     sample=args.sample, report=args.report, products=args.products, log=print)
        print(json.dumps(rep, ensure_ascii=False))
        return
    if args.action == "text-check":    # 库文一致：库里每个刻例的字对这一册文本
        from .ops import lib_text_check as LT
        if not args.books:
            raise SystemExit("text-check 要给 --books 册号（逗号分隔）")
        probe = None
        if args.probe_keys:
            import re
            probe = set()
            for ln in Path(args.probe_keys).read_text(encoding="utf-8").splitlines():
                ln = ln.strip().split("\t")[0]
                if ln and not ln.startswith("#"):
                    ln = re.sub(r"^v2:", "", ln)
                    probe.add(re.sub(r"^vol(\d+):", r"\1:", ln))      # 殿本旧册名 vol94 → 94
        rep = LT.run([b.strip() for b in args.books.split(",") if b.strip()], apply=args.apply,
                     batch=args.batch, report=args.report, log=print, probe_keys=probe)
        if rep["skipped_no_product"]:
            print(f"⚠ 本机没有 seed_admit 产物、没比的册：{', '.join(rep['skipped_no_product'])}（先 guji products pack fetch）")
        print(("✓ 已处理：" if args.apply else "（只报告，没动）") + LT.summary(rep))
        return
    db_path = glyph_db_path()
    store_dir = glyph_store_path(args.store)
    db = GlyphDB(db_path)
    if args.action == "rebind-audit":   # 回库贴错图核查（ops/rebind_audit.py）：默认只读出 TSV
        from .ops import rebind_audit as RA
        try:
            if args.undo:
                if not args.undo_file:
                    raise SystemExit("--undo 要给 --undo-file")
                print(RA.undo(db, args.undo_file))
            elif args.apply:
                if not (args.tsv and args.undo_file and args.confirmed_by):
                    raise SystemExit("--apply 要给 --tsv（已审的分类表）、--undo-file、--confirmed-by")
                from ._cv import EventLog
                print(RA.apply(db, RA.read_tsv(args.tsv), args.confirmed_by, args.undo_file,
                               include_rebind=args.include_rebind, elog=EventLog()))
            else:
                if not (args.after and args.before):
                    raise SystemExit("rebind-audit 要给 --after / --before（进库时间窗，ISO）")
                bk = {b.strip() for b in args.books.split(",") if b.strip()} if args.books else None
                rows = RA.plan(db, args.after, args.before, bk)
                if args.tsv:
                    RA.write_tsv(rows, args.tsv)
                print(f"{len(rows)} 例：{RA.summary(rows)}" + (f"；已写 {args.tsv}" if args.tsv else ""))
                if getattr(args, "show_rows", False):   # 任务库 command 单只留输出尾巴、拿不到 TSV：把要动的行（非 keep）打出来
                    for r in rows:
                        if r["action"] != "keep":
                            print("ROW\t" + "\t".join(str(r.get(k, "")) for k in ("action", "instance", "book", "char", "key", "bound", "status", "new_instance")))
        finally:
            db.close()
        return
    try:
        if args.action == "export":
            from ._cv import export_store
            summary = export_store(db, store_dir)
        elif args.action == "rebuild":
            from ._cv import assert_db_not_silently_empty, rebuild_from_store
            db.close()
            # 借库（2026-09-27，全唐文）：别的工作区的库一起装进本库，只为匹配、导出时跳过。
            # **只用于新书冷启动**（用户 09-27 定：两套书字形不一样，有人裁之后只用本书
            # 自己的字形）。来源：命令行 --extra-store，或工作区 workspace.yaml 的
            # `glyph_lib.borrow`（有人裁后把它清空、再 rebuild 一次就切到只用自有库）。
            # 不走 glyph_store_path()：它先看 GUJI_GLYPH_STORE，会把每个借库都解析成本书的库
            from ._cv import REPO_ROOT, workspace_root
            base = workspace_root() or REPO_ROOT
            no_borrow = getattr(args, "no_borrow", False)
            borrow = list(getattr(args, "extra_store", None) or [])
            if not borrow and not no_borrow and (base / "workspace.yaml").exists():
                import yaml
                wcfg = yaml.safe_load((base / "workspace.yaml").read_text(encoding="utf-8")) or {}
                borrow = list(((wcfg.get("glyph_lib") or {}).get("borrow")) or [])
            # 迁到中心库的工作区可写被借工作区的名字，解析到 db pull 拉好的只读副本（共享方案 S4）；
            # 条目可写对象 {from, scope, pin}（只借人裁、钉被借库快照），见 workcopy.BorrowSpec
            from .datastore.workcopy import local_borrow_stores, parse_borrow
            try:
                extras = [] if no_borrow else local_borrow_stores(base, [parse_borrow(x) for x in borrow])
            except SystemExit as e:
                print(e); sys.exit(1)
            import os
            jobs = getattr(args, "jobs", None) or (os.cpu_count() or 1)
            if extras:
                print(f"借库（冷启动）：{', '.join(map(str, extras))}")
                summary = rebuild_from_store(store_dir, db_path, extra_stores=extras, jobs=jobs)
            else:
                summary = rebuild_from_store(store_dir, db_path, jobs=jobs)
            db = None
            assert_db_not_silently_empty(db_path, store_dir)
            # 补放两次导出之间审进库、真源还没跟上的人裁（值守 #115，2026-09-27）；--no-replay 跳过
            if not getattr(args, "no_replay", False):
                from ._cv import feedback_root
                from .feedback.replay import replay_after_rebuild
                summary = {**summary, "replay": replay_after_rebuild(db_path, store_dir, feedback_root())}
        elif args.action == "drop-edition":
            if not args.edition:
                print("drop-edition 需要 --edition"); sys.exit(1)
            summary = db.drop_edition(args.edition)
        elif args.action == "import-font":
            from ._cv import import_fonts_from_manifest
            summary = import_fonts_from_manifest(
                db, args.manifest, only=args.edition,
                charset=args.charset, limit=args.limit,
                jobs=getattr(args, "jobs", None) or 1, vertical=args.vertical,
                use_pack=not getattr(args, "no_pack", False))
        elif args.action == "font-pack-push":
            summary = _font_pack_push(db, args)
        elif args.action == "set-edition":
            # 一本书一个 edition：把库里全部刻本字形并到 --edition（字形库 06）
            if not args.edition:
                print("set-edition 需要 --edition"); sys.exit(1)
            summary = db.set_book_edition(args.edition, title=args.title,
                                          dry_run=not args.apply)
        elif args.action == "selfcheck":
            # 字形库自检（字形库 03）：本书内 / 对兄弟工作区的库 / 对字体
            from ._cv import clustering_glyph_selfcheck as G
            db.close()
            db = None
            others = [] if args.no_others else G.sibling_libraries()
            font_db = G.pick_font_db(db_path, *[p for _, p in others])
            res = G.run_selfcheck(db_path, others, font_db, progress=True)
            out = G.save(res)
            summary = {k: v for k, v in res.items() if k not in ("findings", "all", "inst_sha")}
            summary["out"] = str(out)
        elif args.action == "repair":
            # 字头脏数据 + 同一格的机器副本；默认只报，--apply 才写
            from ._cv import evict_shadow_duplicates, label_mismatches, repair_glyph_heads, semantic_disagreements
            db.close()
            db = None
            summary = {
                "heads": repair_glyph_heads(db_path, dry_run=not args.apply),
                "shadow": evict_shadow_duplicates(db_path, dry_run=not args.apply),
                "labels": label_mismatches(db_path, apply=args.apply),
                "semantic_disagreements（只报不改，交人裁）":
                    semantic_disagreements(db_path),
            }
        else:
            # 本书套总账（并套口径，见 glyph_ledger 模块头）＋ 原来的表行数
            from ._cv import library_summary
            summary = library_summary(db_path, store_dir)
            summary["tables"] = db.stats()
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    finally:
        if db is not None:
            db.close()


def _font_pack_push(db, args) -> dict:
    """`glyph-db font-pack-push`：把库里已导好的字体域导成预建件、存进 R2（`clustering/font_pack.py`）。

    手动跑，要正式令牌（同 `products pack push-index`）。只推与清单、字表、竖排开关对得上的那几套：
    库里记的字体文件与字表 sha（`font_manifests`）和现在算的不一样就不推——包的键按现在的输入算，
    拿旧库的行配新键会让别的机器拷到不对的字形。"""
    from ._cv import clustering_font_pack as FP
    from ._cv import load_charset, load_manifest
    from ._cv import font_domain_manifest
    import hashlib
    specs, data = load_manifest(args.manifest)
    if args.edition:
        specs = [x for x in specs if x.edition_tag == args.edition]
    chars = load_charset(args.charset or data["charset"])
    have = font_domain_manifest(db.db_path)
    saved, skipped = [], []
    for spec in specs:
        man = have.get(spec.edition_tag) or {}
        want_fonts = {p.name: FP._sha_file(p) for p in spec.font_paths if p.exists()}
        if (man.get("fonts") != want_fonts or bool(man.get("vertical")) != bool(args.vertical)
                or man.get("chars_sha256") != hashlib.sha256("".join(chars).encode("utf-8")).hexdigest()):
            skipped.append({"edition": spec.edition_tag, "why": "库里这套字体域与清单／字表／--vertical 对不上，先重导"})
            continue
        saved.append(FP.save_pack(db, spec, chars, args.vertical))
    from .ops.derived_push import push_packs
    pushed = push_packs()
    if not getattr(args, "keep_pack", False):
        for f in saved:
            f.unlink(missing_ok=True)
    return {"saved": [f.name for f in saved], "pushed": pushed, "skipped": skipped}


#: 字形库按版本钉（GUJI-727，`ops/glyph_snapshot.py`）
PIN_ACTIONS = ("snapshot", "pin-build", "pin-list", "pin-verify", "snapshot-upload")



def _with_standing_exclude(ws, ex, G):
    """常驻排除名单（GM4 12-23，KX 定「出新钉继续带」）：``tools/dianjiao/glyph_exclude/<工作区 id>.tsv`` 有就并进本次 exclude，
    不靠人记着传 --exclude-list。名单行只增不自动删（刻例真退库后从名单里去掉）。"""
    from pathlib import Path
    try:
        from .datastore.pull import workspace_id
        wid = workspace_id(Path(ws))
    except Exception:  # noqa: BLE001
        return ex
    from . import ai_hold_dir as _ahd
    f = _ahd.resolve(Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "glyph_exclude" / f"{wid}.tsv")   # 常驻排除名单读不到＝抛 TablesUnavailable，不当没有
    if not f.exists():
        return ex
    st = G.load_exclude(f, "")
    if not st:
        return ex
    print(f"ⓘ 并入常驻排除名单 {f.name}：{len(st['instances'])} 个刻例（新钉也不参与匹配）")
    if not ex:
        return st
    return {"instances": sorted(set(ex["instances"]) | set(st["instances"])), "batches": ex["batches"],
            "list_sha256": (ex.get("list_sha256") or "") + "+" + st["list_sha256"],
            "list_name": (ex.get("list_name") or "") + "+" + st["list_name"]}


def _pin_action(args) -> None:
    """`glyph-db snapshot | pin-build | pin-list | pin-verify | snapshot-upload`。只写本机；
    清单推中心库走 `guji db push`（新清单登记的文本随 push 传 R2），`snapshot-upload --execute` 单独补传。"""
    from ._cv import workspace_root
    from ._cv import ops_glyph_snapshot as G
    ws = workspace_root()
    if ws is None:
        print("要 -w <工作区>"); sys.exit(1)
    need_pin = args.action in ("pin-verify", "snapshot-upload")
    if need_pin and not args.pin:
        print(f"{args.action} 要 --pin N"); sys.exit(1)
    if args.action == "snapshot":
        ex = G.load_exclude(args.exclude_list, args.exclude_batch or "")
        ex = _with_standing_exclude(ws, ex, G)
        out = G.snapshot(ws, note=args.note or "", require_clean=not args.allow_dirty,
                         gate_waive=args.gate_waive or "", exclude=ex)
    elif args.action == "pin-build":
        out = ([G.build_pinned_db(ws, args.pin, force=args.force)] if args.pin
               else G.ensure_pins(ws) if not args.force
               else [G.build_pinned_db(ws, n, force=True) for n in sorted(G.pins_in_use(ws))])
    elif args.action == "pin-list":
        out = G.list_pins(ws)
    elif args.action == "pin-verify":
        out = G.verify_remote(ws, args.pin, full=args.full)
    else:
        out = G.upload_blobs(ws, args.pin, execute=args.execute, full=args.full)
    print(json.dumps(out, ensure_ascii=False, indent=2))


def add_parser(sub) -> None:
    """在 `sub`（argparse 子命令表）上注册 `glyph-db`。"""
    p = sub.add_parser("glyph-db", help="跨书字形数据库（SQLite）")
    p.add_argument("action",
                   choices=["stats", "export", "rebuild",
                            "import-font", "drop-edition", "repair", "selfcheck",
                            "set-edition", "font-pack-push", "backfill", "backfill-audit", "text-check", "rebind-audit", "keep-human", "ai-audit", "mark-restored", "stale", "ncc-check", "rekey-list", *PIN_ACTIONS])
    p.add_argument("-w", "--workspace", default=None,
                   help="工作区仓根（含 books/、output/glyph.db）。同 v2 命令那个 -w：给了就覆盖"
                        "本次调用的 GUJI_WORKSPACE，不给就退回读环境变量。任务卡 #54 第13条：这个"
                        "命令以前只认 GUJI_WORKSPACE、没设也不报错，会静默去改 cv 仓自己的 output/。")
    p.add_argument("--allow-sample-db", action="store_true",
                   help="没有工作区时，显式声明就用仓内小样本库（本地试跑/装台子/跑单测才该用；"
                        "同控制台『允许用本地示例库』勾选框）。不加就直接报错退出。")
    p.add_argument("--no-others", action="store_true",
                   help="selfcheck 用：只在本书内比，不拿兄弟工作区的库当参照")
    p.add_argument("--apply", action="store_true",
                   help="repair / set-edition 用：真写库（不加只报告）")
    p.add_argument("--store", default=None,
                   help="字形库目录（真源）。不传按 core.workspace 解析"
                        "（GUJI_WORKSPACE 设了就是 <工作区>/output/glyph_store，"
                        "没设就是仓内样本库）；传相对路径按工作区解释，"
                        "传绝对路径当覆盖")
    p.add_argument("--extra-store", action="append", default=None,
                   help="rebuild 用，可重复：再借一个别的工作区的字形库真源进本库"
                        "（按原 edition 装，只为匹配；export 时跳过，不进本书真源）。"
                        "只用于新书冷启动；不给时读 workspace.yaml 的 glyph_lib.borrow")
    p.add_argument("--no-replay", action="store_true",
                   help="rebuild 用：不补放人裁事件（缺省会把真源水位线之后的人裁 confirm 重新进库）")
    p.add_argument("--no-borrow", action="store_true",
                   help="rebuild 用：不借任何库（无视 workspace.yaml 的 glyph_lib.borrow），只用本书自有库")
    p.add_argument("--edition", default=None,
                   help="版本 edition_tag（import-font 用于只导 manifest 里的某一套字体；"
                        "drop-edition / set-edition 用）")
    p.add_argument("--manifest", default="config/fonts/manifest.json",
                   help="字体清单（import-font 用）")
    p.add_argument("--vertical", action="store_true",
                   help="竖排本：括号类标点（「」《》…）渲染后转 90° 再入库——"
                        "竖排里它们是横放的，不转的话库里的模板跟书上对不上"
                        "（见 font_glyphs.VERTICAL_ROTATED_PUNCT）")
    p.add_argument("--charset", default=None,
                   help="字表文件（import-font 用，默认取 manifest 里的）")
    p.add_argument("--dedup", action="store_true", help="rekey-list 用：同格撞键的按「一格一例」去重（留人裁／范本／现行键高者，见 ops/glyph_rekey_list.py；用户批了才加）")
    p.add_argument("--limit", type=int, default=None,
                   help="rekey-list --apply 用：这次只改前 N 条待改的（分批，每批推完读回再跑下一批）；只导前 N 个字（import-font 冒烟测试用）")
    p.add_argument("--jobs", type=int, default=None,
                   help="并行进程数：import-font 渲染（缺省 1）；rebuild 算派生表示（缺省 CPU 数）。"
                        "渲染、归一、骨架、HOG 是纯 CPU，写库仍单线程，结果与单进程逐位相同")
    p.add_argument("--no-pack", action="store_true",
                   help="import-font 用：不找字体域预建件（本机或 R2），一律逐字渲染")
    p.add_argument("--keep-pack", action="store_true",
                   help="font-pack-push 用：推完把本机导出的包留在 cache/fontdb/（缺省删掉，省盘）")
    p.add_argument("--books", default=None,
                   help="backfill／text-check 用：册号，逗号分隔。backfill 把这些册机器放行、库里缺例的字核验后补进库"
                        "（ops/lib_backfill.py；不加 --apply 只报告）")
    p.add_argument("--probe-keys", default=None, metavar="文件",
                   help="text-check 用：格键清单（一行一个，v2:vol94:14:1:5 或 94:14:1:5 都行，#开头忽略）；这些格不管归哪类都量 drift_iou，"
                        "写进报告 drift_probe（只量不改类，校 key_drift 阈值用）；不能和 --apply 一起给")
    p.add_argument("--batch", default=None, help="backfill 用：批次名（缺省 auto-backfill-<年月日>，整批撤回按它）")
    p.add_argument("--cap", type=int, default=None, help="backfill 用：每字最多几例（缺省 20）")
    p.add_argument("--channels", default=None, help="backfill 用：收哪些放行通道，逗号分隔（缺省乙档 match_ref,rare_ref 加丙档 witness3 等，见 ops/lib_backfill.py）")
    p.add_argument("--pool", default=None,
                   help="backfill 用（一次性补历史册第一步）：只选格、核验，各册候选连图存到这个目录的 <册>.pkl，不挑不入库，可并行")
    p.add_argument("--from-pool", default=None,
                   help="backfill 用（第二步）：合这个目录里各册的候选，按册序统一挑有区别的例；加 --apply 入库")
    p.add_argument("--report", default=None, help="backfill／backfill-audit 用：逐格报告写到这个 json；stale 用：过期清单 tsv（缺省 ./glyph-stale.tsv）")
    p.add_argument("--book-text", default=None, help="stale --rekey 用：book-text 检出（核目标格现行字；缺省按册配置找本机仓，没有就取 GitHub raw）")
    p.add_argument("--rekey", default=None, help="stale 用：另出只读 rekey 清单 tsv（建账框对现格 IoU 唯一对上的；对不上的写 <它>.unmatched.tsv）")
    p.add_argument("--ncc-thr", type=float, default=0.8, help="ncc-check 用：库图与现格字块 NCC 低于它列入清单（缺省 0.8）")
    p.add_argument("--human-only", action="store_true", help="ncc-check 用：只比人裁来路的刻例")
    p.add_argument("--sample", type=int, default=None, help="ncc-check 用：每册固定种子抽 N 例（定期抽查，不全量）")
    p.add_argument("--iou", type=float, default=0.9, help="stale 用：入库时框与现框 IoU 低于它算图过期（缺省 0.9）")
    p.add_argument("--before", default=None, help="backfill-audit 用：前一轮（回库前的库跑的）产物根")
    p.add_argument("--after", default=None, help="backfill-audit 用：后一轮（回库后的库跑的）产物根")
    p.add_argument("--batches", default=None, help="backfill-audit 用：只认这些回库批次（逗号分隔；缺省全部带 backfill 标的机器刻例）")
    p.add_argument("--top", type=int, default=5, help="backfill-audit 用：新增待审格看后一轮前几名有没有新进回库字（缺省 5）")
    p.add_argument("--steal-check", action="store_true",
                   help="backfill 用：做抢首位核验（缺省不做）：候选整批模拟进库，本册放行格的库首位被抢、又没救回格的字不进")
    p.add_argument("--steal-cells-max", type=int, default=None,
                   help="backfill 用：抢首位核验每册最多回放几格放行格（缺省 8000，0＝全部）")
    p.add_argument("--tsv", default=None, help="rebind-audit 用：逐例分类表路径（plan 写出；--apply 读它，可先人看）")
    p.add_argument("--confirmed-by", default=None, help="rebind-audit --apply 用：谁确认的（必填，记进撤库原因）")
    p.add_argument("--undo-file", default=None, help="rebind-audit：--apply 记撤掉的旧例（含图）的 jsonl；--undo 读它回退")
    p.add_argument("--undo", action="store_true", help="rebind-audit 用：按 --undo-file 回退")
    p.add_argument("--show-rows", action="store_true", help="rebind-audit 用：把非 keep 的行（ROW\\t动作\\t库例\\t册\\t字\\t键\\t绑到\\t状态\\t新例）打到输出里，任务库 command 单只留输出尾巴时用")
    p.add_argument("--include-rebind", action="store_true", help="rebind-audit --apply 用：也执行 rebind（缺省只执行 withdraw）")
    p.add_argument("--specs", default=None,
                   help="keep-human 用：显式清单 jsonl（一行一个实例：relabel 带 char，evict 带 twin；最多 200 行）；mark-restored 用：tsv（instance_id 列）或一行一个实例；rekey-list 用：批准清单 tsv")
    p.add_argument("--decided-by", default=None, help="keep-human 用：定的人（必填，记进事件 reviewer 与入库 evidence）；ai-audit 用：AI 名（claude-… 或 *-AI）")
    p.add_argument("--basis", default=None, help="keep-human／ai-audit／mark-restored 用：依据（必填，记进每条事件与入库 evidence；mark-restored 记进撤例 reason）")
    p.add_argument("--level", default=None, choices=["ai"],
                   help="ai-audit 用：必须写 ai（AI 定的改标／撤库记 AI 级、actor=model，不作废人裁，改标过放行闸）")
    p.add_argument("--products", default=None,
                   help="ai-audit 用：产物根（读 align_ref 取整理本字核放行闸）；缺省按工作区")
    p.add_argument("--title", default=None, help="书名")
    p.add_argument("--pin", type=int, default=None,
                   help="pin-build / pin-verify / snapshot-upload 用：字形库版本号 N（g<N>）")
    p.add_argument("--note", default=None, help="snapshot 用：这一版的说明（记进清单）")
    p.add_argument("--force", action="store_true", help="pin-build 用：库在且对得上也重建")
    p.add_argument("--execute", action="store_true",
                   help="snapshot-upload 用：真传 R2（要正式令牌 GUJI_DATA_TOKEN；不加只演练）")
    p.add_argument("--full", action="store_true",
                   help="pin-verify / snapshot-upload 用：全量核对（缺省只核相对上一版新增或改动的条目）")
    p.add_argument("--gate-waive", default=None, metavar="理由",
                   help="snapshot 用：出版护栏（多字头实例、人裁×人裁冲突）没过也照出，理由记进清单 gate.waived")
    p.add_argument("--exclude-list", default=None, metavar="FILE",
                   help="snapshot 用：不参与匹配的刻例名单（tsv 带「实例号」或 instance_id 列，或一行一个实例号）；"
                        "只在钉版库里摘刻例，实例、人裁、真源与中心库都不动，下一版可放回")
    p.add_argument("--exclude-batch", default=None, metavar="批次名,…",
                   help="snapshot 用：按准入批次名（admissions.evidence.batch）整批不参与匹配，逗号分隔；与 --exclude-list 并用")
    p.add_argument("--allow-dirty", action="store_true",
                   help="snapshot 用：数据目录有没推的改动也出（快照就对不上中心库的 rev，只供试验）")


#: 并进 `guji` 的子命令（同插件接口 `guji.commands`；cv 侧由 `cli_v2.MANAGER_CLI_MODULES` 登记，拆分 P1）
COMMANDS = {"glyph-db": (add_parser, cmd_glyph_db)}
