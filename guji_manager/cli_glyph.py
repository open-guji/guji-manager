# -*- coding: utf-8 -*-
"""字形库与语料命令：recheck、glyphlib、rekey-cells、promote、corpus。

拆分 P1（`doc/design/拆分-pipeline与manager.md`）从 `cli_v2` 原样搬出；经 `cli_v2.MANAGER_CLI_MODULES` 登记。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from ._cv import cli_v2   # 共用辅助现取（测试 monkeypatch cli_v2 照样生效）



def _vol_current_pin(ws, vol, load_pins):
    """册现行的语料总号：以册 yaml 的 ``corpus:`` 为准（钉子账只追加，末行可能是撤掉没用的号，
    如 W1 试跑后殿本、史記各册账末行 b35 而 yaml 已指回原号，GM2 11-26）；yaml 没写才退回账末行。"""
    from ._cv import books_dir
    p = Path(books_dir(ws)) / f"{vol}.yaml"
    if p.exists():
        n = None
        try:   # 生效配置：合基础配置与运行覆盖 GUJI_BOOK_OVERRIDE（rerun_prep 换语料号走覆盖不改 yaml，11-26 #17727）
            from ._cv import book_config_effective
            n = book_config_effective(p).get("corpus")
        except Exception:  # noqa: BLE001 —— 合不出生效配置就读裸 yaml
            try:
                import yaml
                n = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("corpus")
            except Exception:  # noqa: BLE001 —— 读不出 yaml 就按老办法
                n = None
        if n is not None:
            return int(n)
    rows = load_pins(ws, vol)
    return rows[-1]["n"] if rows else None

def cmd_recheck(args) -> None:
    """Step5-a 点名重算：按字 / 判档 / 命中条目已撤，把格写进 manifest 的格级失效。
    只标不跑——跑还是 `guji pipeline <p> <book> --from glyph_match`，只重算点名格。"""
    from ._cv import page_key
    from ._cv import live_exemplars, recheck_reasons
    eng = cli_v2._engine(args.book, args.pipeline, params=getattr(args, "params", None), quiet=True)
    step = eng.pipeline.producer_of("glyph_match")
    sid = step.spec.id
    p = eng.ctx.params_for(step)
    chars = set((args.chars or "").replace(",", "").replace("，", "").replace(" ", ""))
    verdicts = {v for v in (args.verdicts or "").split(",") if v}
    if not (chars or verdicts or args.dead or args.all or args.glyph_diff):
        raise SystemExit("至少给一个：--chars / --verdicts / --dead / --all / --glyph-diff")
    if args.glyph_diff:
        return _recheck_glyph_diff(args, eng, step, p)
    live = None
    if args.dead:
        edition = p.edition
        if edition is None and getattr(eng.book, "edition", "keben") == "modern":
            edition = f"modern:{eng.book.id}"
        live = live_exemplars(p.db_path, edition)
    manifest = eng.store.manifest(eng.book.id, sid)
    pages = eng.book.resolve_pages(args.pages)
    reason = "recheck " + " ".join(x for x in (
        f"chars={''.join(sorted(chars))}" if chars else "",
        f"verdicts={','.join(sorted(verdicts))}" if verdicts else "",
        "dead" if args.dead else "", "all" if args.all else "") if x)
    n_pages = n_cells = n_total = 0
    by_why: dict[str, int] = {}
    for pg in pages:
        key = page_key(pg)
        if manifest.get(key) is None:
            continue
        if args.all:
            n_pages += 1
            if not args.dry_run:
                manifest.invalidate(key, reason)
            continue
        pm = eng.store.read(eng.book.id, sid, key, "glyph_match")
        if pm is None:
            continue
        ids: list[str] = []
        for col in pm.columns:
            for r in col.chars if col.ok else []:
                n_total += 1
                why = recheck_reasons(r, chars, verdicts, live)
                for w in why:
                    by_why[w] = by_why.get(w, 0) + 1
                if why:
                    ids.append(r.id)
        if ids:
            n_pages += 1
            n_cells += len(ids)
            if not args.dry_run:
                manifest.invalidate(key, reason, cells=ids)
    head = "[dry-run] " if args.dry_run else ""
    if args.all:
        print(f"{head}{sid}：{n_pages} 页整页失效")
    else:
        pct = f"{n_cells * 100 / n_total:.1f}%" if n_total else "-"
        print(f"{head}{sid}：{n_pages} 页 {n_cells}/{n_total} 格点名重算（{pct}）  "
              + "  ".join(f"{k} {v}" for k, v in sorted(by_why.items())))
    if n_pages and not args.dry_run:
        print(f"下一步：guji pipeline {eng.pipeline.id} {eng.book.id} --from {sid} "
              f"--pages {args.pages} -w <workspace>")


def _old_glyph_db(spec: str) -> str:
    """`--glyph-diff` 的旧库：`g<N>`／`N`（钉版库，缺了就建）或库文件路径。"""
    from pathlib import Path
    from ._cv import parse_pin, pinned_db_path
    n = parse_pin(spec) if not Path(spec).suffix else None
    if n is None:
        if not Path(spec).exists():
            raise SystemExit(f"--glyph-diff：库文件不存在：{spec}")
        return str(Path(spec))
    from ._cv import workspace_root
    from ._cv import build_pinned_db
    build_pinned_db(workspace_root(), n)
    return str(pinned_db_path(n))


def _recheck_glyph_diff(args, eng, step, p) -> None:
    """`guji recheck --glyph-diff <旧库>`：kNN 邻域差分（`ops/glyph_diff.py`），只点名换库后判决可能变的格。"""
    from ._cv import page_key
    from .ops.glyph_diff import load_view, page_affected
    from ._cv import _FontTier, db_fingerprint
    sid = step.spec.id
    old_db = _old_glyph_db(args.glyph_diff)
    if old_db == p.db_path:
        raise SystemExit(f"--glyph-diff 给的旧库就是本册现在读的库（{old_db}）：没有可比的")
    p_old = p.model_copy(update={"db_path": old_db, "db_fingerprint": db_fingerprint(old_db)})
    tier = _FontTier.rule(p.font_tier) is not None
    print(f"旧库 {old_db}\n新库 {p.db_path}", flush=True)
    old, new = load_view(p_old, font_tier=tier), load_view(p, font_tier=tier)
    manifest = eng.store.manifest(eng.book.id, sid)
    reason = f"recheck glyph-diff {args.glyph_diff}"
    n_pages = n_cells = n_total = 0
    by_why: dict[str, int] = {}
    for pg in eng.book.resolve_pages(args.pages):
        key = page_key(pg)
        if manifest.get(key) is None:
            continue
        pm = eng.store.read(eng.book.id, sid, key, "glyph_match")
        if pm is None:
            continue
        hit = page_affected(eng.ctx, pg, pm, p, old, new)
        n_total += sum(len(c.chars) for c in pm.columns if c.ok)
        for why in hit.values():
            for w in why:
                by_why[w] = by_why.get(w, 0) + 1
        if hit:
            n_pages += 1
            n_cells += len(hit)
            if not args.dry_run:
                manifest.invalidate(key, reason, cells=sorted(hit))
        if args.list:
            for cid, why in sorted(hit.items()):
                print(f"  {cid}\t{','.join(why)}")
    head = "[dry-run] " if args.dry_run else ""
    pct = f"{n_cells * 100 / n_total:.1f}%" if n_total else "-"
    print(f"{head}{sid}：{n_pages} 页 {n_cells}/{n_total} 格点名重算（{pct}）  "
          + "  ".join(f"{k} {v}" for k, v in sorted(by_why.items())))
    if n_pages and not args.dry_run:
        print(f"下一步：guji pipeline {eng.pipeline.id} {eng.book.id} --from {sid} "
              f"--pages {args.pages} -w <workspace>")


def cmd_corpus(args) -> None:
    """语料库（corpus-vN）清单：build 出新版、verify 对当前文件、list 列版本。P0 只登记，不改 Step／指纹。"""
    import os

    from ._cv import ops_corpus_pack as cp
    if args.action == "build-base":                   # 底库：不要 -w，写中心库的 corpus-base（共享方案 S2）
        from .datastore.connect import branch_conn as _pg_conn
        from ._cv import WorkerSource
        actor = os.environ.get("GUJI_ACTOR") or os.environ.get("USER") or None
        with _pg_conn() as conn:
            cli_v2._out(cp.publish_base(WorkerSource(), conn, note=args.note, actor=actor, dry_run=args.dry_run))
        return
    if args.action == "registry" or (args.action in ("upload", "fetch") and not args.workspace):
        # cv 自带的底库语料表（路径 → sha，`core/corpus_files.py`）：重写／传 R2／缺的取回原位
        from ._cv import ops_model_blobs as mb
        if args.action == "registry":
            from ._cv import core_corpus_files as cf
            from .cli_model import rewrite_registry
            cli_v2._out(rewrite_registry(cf.build_registry, args))
        elif args.action == "upload":
            from .ops import model_upload
            try:
                cli_v2._out(model_upload.upload_registry(execute=args.execute, kind="corpus"))
            except ValueError as e:
                print(f"✗ {e}", file=sys.stderr)
                sys.exit(1)
        else:
            r = mb.fetch_registry("corpus")
            cli_v2._out(r)
            if r["not_in_r2"]:
                sys.exit(1)
        return
    if not args.workspace:
        print("✗ 要给 -w 工作区", file=sys.stderr)
        sys.exit(2)
    ws = Path(args.workspace).expanduser().resolve()
    if not ws.is_dir():
        print(f"✗ 工作区 {ws} 不存在", file=sys.stderr)
        sys.exit(2)
    if args.action == "pin":                          # 册的钉子账：追加一行总号（分层版本）
        from ._cv import append_pin
        if not args.vol:
            print("✗ pin 要给 --vol <册 id>", file=sys.stderr)
            sys.exit(2)
        kw = {k: v for k, v in (("global_ver", args.global_ver), ("book_ver", args.book_ver),
                                ("vol_ver", args.vol_ver), ("same_output_as", args.same_output_as)) if v is not None}
        try:
            row = append_pin(ws, args.vol, from_n=args.from_n, note=args.note, dev=args.dev, **kw)
        except TypeError as e:
            if "same_output_as" not in str(e):
                raise
            print("✗ 装的 cv 还不认 --same-output-as（语料等价登记），先升 cv", file=sys.stderr)
            sys.exit(1)
        except (ValueError, FileNotFoundError) as e:
            print(f"✗ {e}", file=sys.stderr)
            sys.exit(1)
        cli_v2._out(row)
        tail = "，再加 corpus_dev: true（开发中，发版用 guji corpus release）" if args.dev else ""
        print(f"✓ 已追加钉子账；册 yaml 改成 corpus: {row['n']}{tail}（本命令不改册 yaml、不推中心库）")
        print(f"⚠ 钉子账 config/corpus-pack/pins/{args.vol}.json 必须和册 yaml 一起推（缺行 db sync 会失败）："
              f"guji db push --only books/{args.vol}.yaml config/corpus-pack/pins/{args.vol}.json（钉子账只许追加新行）")
        return
    if args.action in ("upload", "fetch"):            # 大文件（≥1MB）进／出 R2，清单只记哈希
        from ._cv import load_pins
        v = args.version
        if not v and args.vol:
            v = _vol_current_pin(ws, args.vol, load_pins)
        v = v or (cp.versions(ws) or [0])[-1]
        try:
            res = (cp.upload_blobs(ws, v, args.vol, execute=args.execute, all_items=args.all)
                   if args.action == "upload"
                   else cp.fetch_blobs(ws, v, args.vol))
        except (ValueError, FileNotFoundError) as e:
            print(f"✗ {e}", file=sys.stderr)
            sys.exit(1)
        cli_v2._out(res)
        if args.action == "upload" and args.execute:
            from .ops import github_mirror
            github_mirror.after_push(ws)
        return
    if args.action == "release":                      # 开发中的总号发版：三层清单齐了才放行
        from ._cv import release_pin
        if not args.vol or not args.version:
            print("✗ release 要给 --vol <册 id> 和 --version <总号>", file=sys.stderr)
            sys.exit(2)
        try:
            row = release_pin(ws, args.vol, args.version)
        except (ValueError, FileNotFoundError) as e:
            print(f"✗ {e}", file=sys.stderr)
            sys.exit(1)
        cli_v2._out(row)
        print("✓ 已发版；册 yaml 去掉 corpus_dev: true，再 guji corpus verify --vol 确认干净")
        return
    if args.action == "build" and args.vol:           # 册层清单
        try:
            out = cp.build_vol(ws, args.vol, args.note)
        except (FileNotFoundError, ValueError) as e:
            print(f"✗ {e}", file=sys.stderr)
            sys.exit(1)
        print(f"✓ 已写 {out}（接着 guji corpus pin --vol {args.vol} --vol-ver N 记进钉子账）")
        return
    if args.action in ("build", "init"):
        base = args.base
        if args.action == "init":                     # 新书：钉最新底库出 v1（两级清单）
            if cp.versions(ws):
                print(f"✗ {ws} 已有语料库版本 {cp.versions(ws)}；出新版用 guji corpus build --base latest",
                      file=sys.stderr)
                sys.exit(1)
            base = base or "latest"
        if base is not None:                          # 先把中心库的底库清单拉到本机
            from ._cv import BlobCache, WorkerSource
            from ._cv import refresh_corpus_base
            refresh_corpus_base(WorkerSource(), ws, cache=BlobCache(), always=True)
        try:
            out = cp.build(ws, args.version, args.note, base=base)
        except (FileExistsError, FileNotFoundError, ValueError) as e:
            print(f"✗ {e}", file=sys.stderr)
            sys.exit(1)
        print(f"✓ 已写 {out}（迁过的工作区接着 guji db push -w {ws}）")
    elif args.action == "verify":
        vs = cp.versions(ws)
        v = args.version
        if not v and args.vol:                        # 册：总号缺省取册 yaml 现钉的，没写再退回钉子账最新一行
            from ._cv import load_pins
            v = _vol_current_pin(ws, args.vol, load_pins)
        v = v or (vs[-1] if vs else 0)
        try:
            r = cp.verify(ws, v, args.vol)
        except FileNotFoundError as e:
            print(f"✗ {e}", file=sys.stderr)
            sys.exit(1)
        cli_v2._out(r)
        sys.exit(0 if r["clean"] else 1)
    else:
        cli_v2._out(cp.summary(ws))


def cmd_glyphlib(args) -> None:
    """共享刻例库（共享方案 S5）：build 从一本书精选刻例出 glyphlib-<族>-v<N>，加 --push 推进中心库。"""
    import os

    from .ops import glyphlib as gl
    actor = os.environ.get("GUJI_ACTOR") or os.environ.get("USER") or None
    if not args.workspace:
        print("✗ 要给 -w 来源书的工作区", file=sys.stderr)
        sys.exit(2)
    wss = args.workspace if isinstance(args.workspace, list) else [args.workspace]
    suspect: dict[str, dict] = {}
    for spec in args.suspect_since or []:
        w, _, day = spec.partition(":")
        suspect.setdefault(w, {})["since"] = day
    for spec in args.suspect_ids or []:
        w, _, f = spec.partition(":")
        rows = [x.split("\t") for x in Path(f).read_text(encoding="utf-8").splitlines() if x.strip()]
        head = rows[0] if rows else []
        if "instance" in head:          # 带表头的清单（如 CV3 疑错标-留一法-422.tsv：ws、instance 两列）：只取这本书的
            iw, ii = (head.index("ws") if "ws" in head else None), head.index("instance")
            ids = {r[ii] for r in rows[1:] if len(r) > ii and (iw is None or r[iw] == w)}
        else:
            ids = {r[0].strip() for r in rows}
        suspect.setdefault(w, {}).setdefault("ids", set()).update(ids)
    for spec in args.suspect_chars or []:
        w, _, chs = spec.partition(":")
        suspect.setdefault(w, {})["chars"] = suspect.get(w, {}).get("chars", "") + chs
    res = gl.build([Path(w).expanduser().resolve() for w in wss] if len(wss) > 1
                   else Path(wss[0]).expanduser().resolve(), args.name, min_batches=args.min_confirm,
                   per_char=args.per_char, actor=actor, note=args.note, gate_waive=args.gate_waive or "",
                   with_auto=set(args.auto_from) if args.auto_from else args.with_auto, diverse=args.diverse, suspect=suspect or None,
                   drop_suspect=args.drop_suspect)
    if args.push and res.get("suspect_in_lib"):
        print(f"✗ 库里有 {res['suspect_in_lib']} 张标了疑点的刻例，不推（共享库只能写一次）；"
              f"先查清，或加 --drop-suspect 重出", file=sys.stderr)
        cli_v2._out(res)
        sys.exit(1)
    if args.push:
        from .datastore.connect import branch_conn as _pg_conn
        from ._cv import upload_files
        with _pg_conn() as conn:
            res["push"] = gl.publish(conn, args.name, actor=actor,
                                     uploader=lambda imgs, ext="png": upload_files(imgs, bucket="main", ext=ext))
    cli_v2._out(res)


def cmd_pua_table(args) -> None:
    """PUA 码表共享层（v1 `pua-wyg`，v2 起 `pua-wenyuange`）：publish 把码表 jsonl 出成新版本 v<N> 推进中心库（升级脚本身份，旧版本不覆盖）。"""
    import os

    from .datastore.connect import branch_conn as _pg_conn
    from .ops import pua_table as pt
    actor = os.environ.get("GUJI_ACTOR") or os.environ.get("USER") or None
    from ._cv import WorkerSource
    with _pg_conn() as conn:
        cli_v2._out(pt.publish(WorkerSource(), conn, args.src, note=args.note, actor=actor, dry_run=args.dry_run))


def cmd_group(args) -> None:
    """配置组共享层 `group-<组>`：publish 把一份组配置 yaml 出成新版本 v<N>，publish-models 出一套组共用模型；
    都推进中心库（升级脚本身份，旧版本不覆盖）。"""
    import os

    from .datastore.connect import branch_conn as _pg_conn
    from .ops import group_config as gc
    actor = os.environ.get("GUJI_ACTOR") or os.environ.get("USER") or None
    from ._cv import WorkerSource
    if args.action == "publish-models":
        with _pg_conn() as conn:
            cli_v2._out(gc.publish_models(WorkerSource(), conn, args.name, args.src, args.file, actor=actor, dry_run=args.dry_run))
        return
    with _pg_conn() as conn:
        cli_v2._out(gc.publish(WorkerSource(), conn, args.name, args.src, note=args.note, actor=actor,
                               dry_run=args.dry_run))


def cmd_rekey_cells(args) -> None:
    """换图源后按格级对照表改键（GUJI-748）：glyph-db／json／jsonl／ids-bank 改，verify 核对。见 `ops/cell_rekey.py`。"""
    import os

    from .ops import cell_rekey as ck
    if getattr(args, "by_admission_pages", ""):
        if not args.shift_book or args.action != "glyph-db":
            print("✗ --by-admission-pages 要给 --shift-book <册>，且只用于 glyph-db", file=sys.stderr)
            sys.exit(2)
        import os as _os
        import sqlite3 as _sq
        if args.workspace:
            _os.environ["GUJI_WORKSPACE"] = str(Path(args.workspace).expanduser().resolve())
        from . import page_gate as _PG
        from ._cv import glyph_db_path
        _db = Path(args.db) if args.db else Path(glyph_db_path())
        _c = _sq.connect(f"file:{_db}?mode=ro", uri=True)
        try:
            _adm = {}
            for (_iid, _at) in _c.execute("SELECT instance_id, admitted_at FROM admissions"):
                _sp = ck._split_instance(_iid, args.shift_book)
                if _sp:
                    _adm[_sp[1]] = _at
        finally:
            _c.close()
        _pgs = {int(x) for x in args.by_admission_pages.replace("，", ",").split(",") if x.strip()}
        if getattr(args, "bbox_plan", ""):
            if not args.products:
                print("✗ --bbox-plan 要给 --products <本册产物根>", file=sys.stderr)
                sys.exit(2)
            _ok, _unp2 = ck.plan_bbox_backfill(args.shift_book, _pgs, _adm, _PG.load_local_ledger(args.shift_book), args.products)
            Path(args.bbox_plan).write_text("键\t现行格\tu\t入库时间\tbbox_page\n" + "".join(f"{x['key']}\t{x['new']}\t{x['u']}\t{x['at']}\t{x['bbox']}\n" for x in _ok), encoding="utf-8")
            Path(args.bbox_plan + ".unproven.tsv").write_text("键\tu\t原因\n" + "".join(f"{x['key']}\t{x.get('u','')}\t{x['why']}\n" for x in _unp2), encoding="utf-8")
            print(f"旧实例补框（只算不写）：能补 {len(_ok)} 个、证明不了 {len(_unp2)} 个（保持空）")
            sys.exit(0)
        cm, _notes, _unp = ck.plan_by_admission(args.shift_book, _pgs, _adm, _PG.load_local_ledger(args.shift_book), source="by-admission")
        print(f"按入库时间认 u：要改 {len(cm.move)} 个实例（改列 {len(cm.col_changed)}），证明不了 {len(_unp)} 个")
        for _x in _unp[:20]:
            print(f"  证明不了 {_x['key']}：{_x['why']}", file=sys.stderr)
        if getattr(args, "table", None):
            Path(args.table + ".by_admission.tsv").write_text("键\t新键\tu\t依据\n" + "".join(f"{x['key']}\t{x['new']}\t{x['u']}\t{x['why']}\n" for x in _notes), encoding="utf-8")
        if not cm.move:
            sys.exit(0)
    elif ck.is_offset_table(args.map):        # 按页列号偏移表（册 页 列偏移）：逐格核 u 和框，整页对得上才改（12-28，三国志按页换右侧补窗）
        if not args.shift_book or args.action not in ("glyph-db", "verify"):
            print("✗ 页列号偏移表要给 --shift-book <册>，且只用于 glyph-db／verify", file=sys.stderr)
            sys.exit(2)
        import os as _os
        import sqlite3 as _sq
        if args.workspace:
            _os.environ["GUJI_WORKSPACE"] = str(Path(args.workspace).expanduser().resolve())
        from . import page_gate as _PG
        from ._cv import glyph_db_path
        _db = Path(args.db) if args.db else Path(glyph_db_path())
        _c = _sq.connect(f"file:{_db}?mode=ro", uri=True)
        try:
            _keys, _ib = [], {}
            for (_iid, _bb) in _c.execute("SELECT instance_id, bbox FROM instances"):
                _sp = ck._split_instance(_iid, args.shift_book)
                if _sp:
                    _keys.append(_sp[1])
                    try:
                        _v = json.loads(_bb) if _bb else None
                        if isinstance(_v, (list, tuple)) and len(_v) == 4:
                            _ib[_sp[1]] = [float(x) for x in _v]
                    except (ValueError, TypeError):
                        pass
        finally:
            _c.close()
        cm, _bad = ck.build_offset_map(args.shift_book, ck.load_offset_table(args.map, args.shift_book), _keys,
                                       _PG.load_local_ledger(args.shift_book), source=Path(args.map).name, inst_boxes=_ib,
                                       allow_pages={int(x) for x in str(getattr(args, "allow_ambiguous_pages", "") or "").replace("，", ",").split(",") if x.strip()})
        for _pg, _ps in sorted(_bad.items()):
            print(f"✗ 第 {_pg} 页不改（{len(_ps)} 处对不上）：" + "；".join(_ps[:5]) + ("…" if len(_ps) > 5 else ""), file=sys.stderr)
        print(f"页列号偏移：要改 {len(cm.move)} 个实例，整页不改的页 {len(_bad)} 个")
        if not cm.move:
            sys.exit(1 if _bad else 0)
    elif ck.is_shift_table(args.map):         # A22 局部改号表（只列动了的格，没列的不动）
        if not args.shift_book:
            print("✗ 局部改号表含多册，要给 --shift-book <册>（如 vol01）", file=sys.stderr)
            sys.exit(2)
        cm = ck.load_shift_table(args.map, args.shift_book)
        if cm.col_changed:      # 改列号的行：改键前按（册,u）核是同一个字格，对不上整表拒（12-28）
            from . import page_gate as _PG
            _probs = ck.check_same_u(cm, _PG.load_local_ledger(args.shift_book))
            if _probs:
                print("✗ 改列号的行与账里的 u 对不上，整表拒绝：\n  " + "\n  ".join(_probs), file=sys.stderr)
                sys.exit(2)
    else:
        cm = ck.load_cell_map(args.map)
    if args.action in ("glyph-db", "verify"):
        if args.workspace:
            os.environ["GUJI_WORKSPACE"] = str(Path(args.workspace).expanduser().resolve())
        from ._cv import glyph_db_path
        db = Path(args.db) if args.db else Path(glyph_db_path())
        if args.action == "verify":
            evs = None
            if args.events:
                evs = [json.loads(ln) for f in args.events for ln in open(f, encoding="utf-8") if ln.strip()]
            res = ck.verify_glyph_db(db, cm, evs)
            cli_v2._out({"db": str(db), "map": cm.source, **res})
            sys.exit(0 if res["ok"] else 1)
        if args.rev is None:
            print("✗ 要给 --rev 旧页表 rev（停放 id 用）", file=sys.stderr)
            sys.exit(2)
        res = ck.rekey_glyph_db(db, cm, args.rev, dry_run=args.dry_run,
                                  note=args.rekey_note or ("raise-box-1076" if cm.partial else "siku-qiefen-v2"))
        if args.table:
            ck.write_glyph_table(res["rows"], args.table)
        cli_v2._out({"db": str(db), "map": cm.source, "dry_run": args.dry_run, **cm.counts(), **res["summary"]})
        return
    if not args.files:
        print("✗ 要给要改的文件", file=sys.stderr)
        sys.exit(2)
    out = []
    for f in args.files:
        if args.action == "json":
            out.append(ck.rekey_json(f, cm))
        elif args.action == "jsonl":
            out.append(ck.rekey_jsonl(f, cm, fields=tuple(args.field or ("id", "key"))))
        else:
            if args.rev is None:
                print("✗ 要给 --rev 旧页表 rev（停放 id 用）", file=sys.stderr)
                sys.exit(2)
            out.append(ck.rekey_ids_bank(f, cm, args.rev))
    cli_v2._out({"map": cm.source, "files": out})


def cmd_promote(args) -> None:
    """升格候选（共享方案 S7，先做语料部分）：只读、只出清单。"""
    from .ops.promote import mine_corpus
    if not args.workspace:
        print("✗ 要给 -w 工作区", file=sys.stderr)
        sys.exit(2)
    res = mine_corpus(Path(args.workspace).expanduser().resolve(), min_confusable=args.min_confusable)
    if args.out:
        Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"✓ 已写 {args.out}（形近新候选 {res['new']['confusable']}，异体新候选 {res['new']['variants']}）")
        return
    cli_v2._out(res)


def add_parser(sub) -> None:
    p = sub.add_parser("recheck",
                       help="[v2] Step5-a 点名重算：库变了不自动重跑，要吃新库就在这里点名格")
    p.add_argument("book")
    p.add_argument("--pipeline", default=cli_v2.DEFAULT_PIPELINE)
    p.add_argument("--pages", default="all")
    p.add_argument("--chars", default=None, help="记录里出现这些字的格（判定字/候选），如 𠊓,虜")
    p.add_argument("--verdicts", default=None, help="这些判档的格，如 unsure,diff")
    p.add_argument("--dead", action="store_true",
                   help="same 档命中的库条目已撤或字头已改（撤库后建议跑一次）")
    p.add_argument("--all", action="store_true", help="整页失效（不复用任何格）")
    p.add_argument("--glyph-diff", default=None, metavar="旧库",
                   help="换了字形库版本后只点名受影响的格：旧库给 g<N> 或库文件路径，新库＝本册现在读的库"
                        "（kNN 邻域差分，见 ops/glyph_diff.py）；与其它点名条件互斥")
    p.add_argument("--list", action="store_true", help="--glyph-diff 时逐格列出点名理由")
    p.add_argument("--params", default=None,
                   help="参数覆盖 JSON（同 guji pipeline --params）；如新库不是册 yaml 指的那份："
                        '{"glyph_match": {"db_path": "…/new.db"}}，之后跑 pipeline 也要带同样的 --params')
    p.add_argument("--dry-run", action="store_true", help="只数不写")
    p = sub.add_parser("corpus", help="[v2] 语料库清单：build 出新版／verify 对当前文件／list／"
                                      "build-base 出底库／init 新书钉最新底库／pin 追加册的钉子账（分层版本）")
    p.add_argument("action", choices=["build", "verify", "list", "build-base", "init", "pin", "release", "upload", "fetch",
                                      "registry"])
    p.add_argument("--drop-missing", action="store_true", help="registry：真要从表里删本机缺的已登记条目才加（缺省保留旧条目并报错）")
    p.add_argument("--version", type=int, default=None, help="build：指定版本号（缺省最大号+1）；verify：缺省最新")
    p.add_argument("--note", default="", help="build／build-base：写进清单的备注")
    p.add_argument("--base", default=None,
                   help="build／init：两级清单，引擎仓文件归底库（latest 或底库号）；不给 build 出单级清单")
    p.add_argument("--dry-run", action="store_true", help="build-base：只算不推")
    p.add_argument("--vol", default=None, help="册 id：build 出册层清单／pin 追加这册的钉子账／verify 按这册的总号对")
    p.add_argument("--dev", action="store_true", help="pin：开发中的总号（各层版本可以指向还没出的清单；发版用 release）")
    p.add_argument("--execute", action="store_true", help="upload：真传 R2（缺省只演练；要 GUJI_DATA_TOKEN）")
    p.add_argument("--all", action="store_true",
                   help="upload：改传引擎仓（cv）的全部底库文件，不论大小（缺省只传 ≥1MB 的大文件）；后来改过的按底库 repo_commit 从 git 取当时那版；之后 cv 不带底库文件时 fetch 也能取回")
    p.add_argument("--from-n", type=int, default=None, help="pin：这册还没有钉子账时，册 yaml 现在的 corpus: 号")
    p.add_argument("--global-ver", type=int, default=None, help="pin：全局层（底库）版本；不给沿用最新一行")
    p.add_argument("--book-ver", type=int, default=None, help="pin：整套书层（书库）版本")
    p.add_argument("--vol-ver", type=int, default=None, help="pin：册层版本")
    p.add_argument("--same-output-as", type=int, default=None,
                   help="pin：语料等价登记——新总号指纹沿用总号 N 的，这册读语料的步不过期（只登记产物逐字节不变的改动，--note 写证据；要 cv ≥ 本功能）")
    p.add_argument("-w", "--workspace", default=None, help="工作区目录（清单落在 <工作区>/corpus-pack/vN/）")
    p = sub.add_parser("glyphlib", help="[v2] 共享刻例库：build 从一本书精选刻例出新版本（--push 推进中心库）")
    p.add_argument("action", choices=["build"])
    p.add_argument("--name", required=True, help="新版本的工作区名，如 glyphlib-qkp-v1（每版只能写一次）")
    p.add_argument("-w", "--workspace", action="append", default=None,
                   help="来源书的工作区（已迁到中心库、已 db pull）；可多次，多本书合一个库，实例 id 各带来源前缀")
    p.add_argument("--min-confirm", type=int, default=2, help="人裁至少在几个不同批次确认过（缺省 2）")
    p.add_argument("--per-char", type=int, default=3, help="每字最多几张（缺省 3；多来源合计）")
    p.add_argument("--with-auto", action="store_true",
                   help="另收放行格回库例（证据带 backfill 与 verify），出库前再过一遍字体模板核验；标签保留 auto")
    p.add_argument("--auto-from", action="append", default=None, metavar="工作区 id",
                   help="只从这几本来源书收回库例（可多次；给了就不必再写 --with-auto）")
    p.add_argument("--diverse", action="store_true", help="每字按 5a 底座向量挑互相不像的（人裁先、回库后）")
    p.add_argument("--suspect-since", action="append", default=None, metavar="工作区:YYYY-MM-DD",
                   help="这本来源书在这天及以后入库的例标记疑点（可多次）")
    p.add_argument("--suspect-ids", action="append", default=None, metavar="工作区:文件",
                   help="这本来源书点名标记疑点的实例 id 清单（一行一个，tsv 取第一列；可多次）")
    p.add_argument("--suspect-chars", action="append", default=None, metavar="工作区:字串",
                   help="这本来源书这些字头的例标记疑点（如码位分歧待定的字；可多次）")
    p.add_argument("--drop-suspect", action="store_true", help="标了疑点的不收（不给只标记；标了疑点的库拒推）")
    p.add_argument("--note", default="", help="写进升格记录的备注")
    p.add_argument("--push", action="store_true", help="出完推进中心库（升级脚本身份，要写库权限）")
    p.add_argument("--gate-waive", default=None, metavar="理由",
                   help="出版护栏（多字头实例、人裁×人裁冲突）没过也照出，理由记进结果 gate.waived")
    p = sub.add_parser("pua-table", help="[v2] PUA 码表共享层（v1 pua-wyg，v2 起 pua-wenyuange）：publish 出新版本 v<N>（只读、不覆盖）")
    p.add_argument("action", choices=["publish"])
    p.add_argument("--from", dest="src", required=True, help="码表 jsonl（一行一码，键 code）")
    p.add_argument("--note", default="", help="写进版本清单的备注")
    p.add_argument("--dry-run", action="store_true", help="只演练，不写库")
    p = sub.add_parser("config-group", help="[v2] 配置组共享层 group-<组>：publish 出新版本 v<N>；publish-models 出一套组共用模型（只读、不覆盖；cv 组层）")
    p.add_argument("action", choices=["publish", "publish-models"])
    p.add_argument("name", help="组名，如 wenyuange、wuyingdian（旧名 wyg、wyd 已改名，拒出新版）")
    p.add_argument("--from", dest="src", required=True, help="publish：组配置 yaml（形状同 book_defaults.yaml，不带 meta:）；publish-models：来源书的数据目录")
    p.add_argument("--file", action="append", default=[], metavar="路径", help="publish-models：要放的文件，如 config/groups/l2model/jys.json（可多次）")
    p.add_argument("--note", default="", help="写进 meta 的备注")
    p.add_argument("--dry-run", action="store_true", help="只演练，不写库")
    p = sub.add_parser("rekey-cells", help="[v2] 换图源后按格级对照表改键：字形库、L2 表、金标/回放集、模板库出处（GUJI-748）")
    p.add_argument("action", choices=["glyph-db", "verify", "json", "jsonl", "ids-bank"],
                   help="glyph-db 改 glyph.db 实例 id；verify 核对改键后的库；json L2 表等按格当键的 JSON；"
                        "jsonl 金标/回放集；ids-bank IDS 模板库出处")
    p.add_argument("--map", default=None, help="格级对照表 old_new_cells/<册>.tsv[.gz]（--by-admission-pages 时不用）")
    p.add_argument("--by-admission-pages", default="", help="glyph-db：按入库时间认实例属于哪个 u 再改到它现在的格（不用表），只处理这些页（例 77,197）；搭配 --shift-book、先 --dry-run")
    p.add_argument("--rekey-note", default=None, help="glyph-db：改键批次名，写进 evictions 与幂等判断（缺省 siku-qiefen-v2；局部改号表缺省 raise-box-1076，与换图源那次分开判「改过没」）")
    p.add_argument("--allow-ambiguous-pages", default="", help="页偏移表：旧格先后被两个 u 用过的页（歧义）：人工点名后还要实例自带框证明（对目标 u 行 IoU≥0.5、对现占用者<0.5）才写；实例无框只列单子。例 77,197")
    p.add_argument("--bbox-plan", default="", help="glyph-db：旧实例补页图框清单（只算不写）：配 --by-admission-pages、--products <本册产物根>、--shift-book；写入 TSV 路径，证明不了的列在 .unproven.tsv")
    p.add_argument("--products", default=None, help="--bbox-plan：本册现行 main 包产物根（guji products pack fetch 取的 <根>/<册>）")
    p.add_argument("--shift-book", default=None, help="--map 是 A22 局部改号表（册 页 列 旧格 sub 新格）时：只改这一册（一册一次，表里没列的格不动）")
    p.add_argument("files", nargs="*", help="json／jsonl／ids-bank：要改的文件（原地改）")
    p.add_argument("-w", "--workspace", default=None, help="glyph-db／verify：工作区（取它的 glyph.db）")
    p.add_argument("--db", default=None, help="glyph-db／verify：直接给 glyph.db 路径")
    p.add_argument("--rev", default=None, help="旧页表 rev，停放 id 写成 <前缀>~r<rev>~册~页~列~格")
    p.add_argument("--dry-run", action="store_true", help="glyph-db：只推演不写")
    p.add_argument("--table", default=None, help="glyph-db：逐实例改键表写到这个 tsv")
    p.add_argument("--events", nargs="*", default=None, help="verify：迁移事件 jsonl，逐格核对字形")
    p.add_argument("--field", action="append", default=None, help="jsonl：格键所在字段（可多次，缺省 id、key）")
    p = sub.add_parser("promote", help="[v2] 升格候选：mine 从本书人裁挖形近对、异体对（只读，出清单待人审）")
    p.add_argument("action", choices=["mine"])
    p.add_argument("-w", "--workspace", default=None, help="书的工作区（已迁到中心库、已 db pull）")
    p.add_argument("--min-confusable", type=int, default=3, help="形近对在本书至少出现几次（缺省 3）")
    p.add_argument("--out", default=None, help="清单写到这个 JSON 文件；不给就打印")


#: 并进 `guji` 的子命令（同插件接口 `guji.commands`）
COMMANDS = {
    "recheck": (add_parser, cmd_recheck),
    "glyphlib": (add_parser, cmd_glyphlib),
    "pua-table": (add_parser, cmd_pua_table),
    "config-group": (add_parser, cmd_group),
    "rekey-cells": (add_parser, cmd_rekey_cells),
    "promote": (add_parser, cmd_promote),
    "corpus": (add_parser, cmd_corpus),
}
