"""`guji uid …`：字格身份账（字格永久编号 u）。格式与口径见 `doc/参考/字格身份账.md`。

    guji uid advance vol31 [-w <工作区>] [--products <产物根>] [--pages 1-20,33] [--dry-run]
                                     # 切字后入账：现行产物每页的切分 cells_sha 与账不同就入一行（同一份重跑不动）
    guji uid init vol31 --from-book-text <book-text 仓> --text-id <书 ID> [--edition default] [--with-products]
    guji uid init vol31 --char 031.char.json --cord 031.cord.json   # 直接给文件
                                     # 用现行 book-text 建第一份账：char 带 u（v0.6）就照抄，不带按读序 1..N
    guji uid show vol31 [--page 12] [--cell vol31:12:3:4 | --u 1234] [--json]
    guji uid verify vol31 [--products …]   # 账自洽；给了产物再核每页现行切分都入了账
    guji uid table vol31 [--pages …] [-o 格级表.tsv]   # 账上「上一份切分→当前切分」出 old_new_cells 同格式的格级表
                                     # （给 cellvotes migrate、ops cell-rekey、swap 用，不再另跑框 IoU；T2）
    guji uid migrate-plan vol31 -o <目录> [--items <章>.items.jsonl …]
                                     # 存量裁定／人裁／待审条目配 u 的**提案**（不写库）：rulings.jsonl、human.jsonl、
                                     # items.jsonl、清单.tsv、守恒.json（T2，口径见 guji_manager/u_migrate.py）
    guji uid web-backfill vol28 --ws siku-zongmu --site-book 96mid1ogzk --site-vol 028 -o <目录> [--write]
                                     # 中心库 web_inbox 里没带 u 的网站旧票（精校票、改字意见）按账补 u（只补字段、换新 seq）；
                                     # 账读中心库 uid_ledger 表。口径见 guji_manager/u_web_backfill.py

`guji pipeline` 跑完、该册已有账时自动 advance（`hooks.finished`），一般不用手跑。
写账只写本地数据目录 `<feedback>/uid/`；推中心库另跑 `guji db sync`。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path


def _pages(spec: str | None) -> list[int] | None:
    if not spec:
        return None
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out += range(int(a), int(b) + 1)
        elif part:
            out.append(int(part))
    return out


def _store(a):
    from .._cv import ProductStore
    return ProductStore(Path(a.products)) if getattr(a, "products", None) else ProductStore()


def _ws(a) -> None:
    if getattr(a, "workspace", None):
        os.environ["GUJI_WORKSPACE"] = str(Path(a.workspace).resolve())


def _print(d, as_json: bool = True) -> None:
    print(json.dumps(d, ensure_ascii=False, indent=None if as_json else 1))


def _strict_pins(a):
    """严格模式（--strict-shift-pins；runner 的 uid advance 一律带它）：跳过平移页而页上有带 u 不带框的钉 → 失败。
    12-27：不再认环境变量 GUJI_REVGATE_STRICT（cv 的页表 rev 闸自己还读它，那是 cv 的事；manager 这边只认命令行）。"""
    if not getattr(a, "strict_shift_pins", False):
        return None
    from .shift_pins import boxless_u_pins_on_pages
    return lambda pages: boxless_u_pins_on_pages(a.book, pages)


def _no_label_hint(book) -> str:
    """手跑 ``uid advance`` 没带 --label：这次入的账行没有主包标签，之后 db push／sync 会被 uid_push_gate 拒（账只跟 main 包走）。提前说，别等推库才拒。"""
    return (f"ⓘ {book}：没带 --label，这次入的账行不带主包标签，之后推库会被 uid_push_gate 拒（账只跟 main 包走）。"
            f"包已标 main：加 --products <main 包根> --label <main 标签>；只是本机试跑：别推库（或设 GUJI_NO_UID_ADVANCE=1）。")


def _open_split_cards(r: dict, a) -> None:
    """拆半裁定不符：把「裁定退回待审」落成真卡——两半各开一张复审卡（候选＝原裁定字），在本册待审清单里可见；失败点名、不静默。"""
    import tempfile
    from pathlib import Path as _P
    from ..land_web import reopen_cards
    from .archive import ws_id
    ws = ws_id()
    cells = [(a.book, c) for x in r["split_ruling_unmatched"] for c in x["halves"]]
    cands = {(a.book, c): x["ruling"] for x in r["split_ruling_unmatched"] for c in x["halves"]}
    with tempfile.TemporaryDirectory(prefix="split-cards-") as td:
        try:
            res = reopen_cards(ws, ws, cells, _P(td), note="夹注拆半后旧号的裁定字与两半都对不上：旧号已作废，请看图定这两半各是什么字（原裁定字作候选）",
                               src="script:advance-split", cands=cands)
        except Exception as e:  # noqa: BLE001
            print(f"✗ {r['book']}：拆半裁定不符开卡失败（{e}）；这些格没有待审卡，要手开：{cells[:8]}", file=sys.stderr)
            return
    bad = [x for x in res if not x.get("ok")]
    print(f"ⓘ {r['book']}：拆半裁定不符开卡 {sum(1 for x in res if x.get('ok'))}/{len(cells)} 张" + (f"；失败 {bad[:5]}" if bad else ""), file=sys.stderr)


def cmd_advance(a) -> None:
    from . import advance
    _ws(a)
    bt = "auto"
    if a.no_book_text:
        from .booktext import BookTextUnreadable, load_raw_or_absent
        try:
            _raw, _absent = load_raw_or_absent(a.book, None, None)
        except BookTextUnreadable as e:
            sys.exit(f"✗ {a.book}：{e}；读不到 book-text 就不能只看账发号")
        if not _absent:
            sys.exit(f"✗ {a.book} 在 book-text（main／dev）里有这册书文：不许 --no-book-text 只看账发号（会发出书文已用过的号，如史記 08–14 表格格）。去掉这个参数")
        bt = None
    elif a.book_text:
        from . import booktext
        bt = booktext.load(a.book, repo=a.book_text)
        if bt is None:
            sys.exit(f"✗ {a.book_text} 里找不到 {a.book} 的 char.json（书 id／章号按册配置）")
    from .booktext import ReviveInRetired
    sh = None
    if getattr(a, "shift", None):
        from .shift import load_shift_table
        sh = load_shift_table(a.shift, a.book, getattr(a, "shift_book", None))
        if not sh:
            sys.exit(f"✗ {a.shift} 里没有册 {a.book} 的平移行")
    if getattr(a, "shift_revs", None):
        if sh:
            sys.exit("✗ --shift 和 --shift-revs 只能给一个")
        from .shift import auto_shifts, rev_history
        from .archive import ws_id, book_id as _bid
        from ..datastore import sources as S
        from .ledger import Ledger as _L
        o, _, n = a.shift_revs.partition(":")
        src_ = S._client()
        bid_, vol_ = _bid(ws_id()), S.norm_vol(str(a.book))
        nrev = int(n.lstrip("rR")) if n else S.revisions(src_, bid_, vol_)[-1]
        # 旧 rev 不靠人填：每页按账行时间对页表 rev 历史自动算；人填的数字（auto 以外）只用来核对，对不上就停（CV0 12-23）
        hist = rev_history(src_, bid_, vol_, extra_rev=nrev)
        _led = _L.load(a.book)
        page_ts = {int(d["page"]): d.get("ts") for d in (_led.page(p) for p in sorted({int(x["page"]) for x in _led.lines if x.get("page")})) if d}
        try:
            sh, used = auto_shifts(hist, nrev, page_ts, right=False, expect_old=None if o in ("auto", "") else int(o.lstrip("rR")))
        except ValueError as e:
            sys.exit(f"✗ {e}")
        from collections import Counter as _C
        print(f"ⓘ 平移按页表 rev 历史自动算（旧 rev 按各页账行时间）→ r{nrev:03d}：{len(sh)} 页有平移，旧 rev 分布 {dict(_C(used.values()))}", file=sys.stderr)
    if not getattr(a, "label", None) and not a.dry_run:
        print(_no_label_hint(a.book), file=sys.stderr)
    try:
        r = advance(a.book, _store(a), _pages(a.pages), dry_run=a.dry_run, force=a.force, booktext=bt, shift=sh,
                    skip_shift_suspect=bool(getattr(a, "skip_shift_suspect", False)),
                    strict_shift_pins=_strict_pins(a), label=getattr(a, "label", None),
                    skip_char_suspect=bool(getattr(a, "skip_char_suspect", False)))
    except ReviveInRetired as e:
        sys.exit(f"✗ {e}")
    _print({k: v for k, v in r.items() if k not in ("merge_report", "merge_check")})
    for x in r.get("restore_blocked") or []:
        print(f"⚠ {r['book']} 第 {x['page']} 页退回旧切分，照当初号还原被挡、整页没入账：" + "；".join(x["why"]) + "（书线定怎么处理）", file=sys.stderr)
    if r.get("mass_new_pages"):
        print(f"⚠ {r['book']} 这些页整页大批发了新号（可能是退回到已被 compact 掉的旧切分，认不出）：" + "；".join(f"第 {x['page']} 页 {x['new']}/{x['cells']} 格" for x in r["mass_new_pages"][:20]) + "。书文已有号的话先核，别直接推", file=sys.stderr)
    if r.get("compacted_unknown_pages"):
        print(f"⚠ {r['book']}：账压缩过，第 {r['compacted_unknown_pages'][:20]} 页发了新号、认不出是不是退回旧切分；要查用 guji uid restore 取归档", file=sys.stderr)
    if r.get("restored_pages"):
        print(f"ⓘ {r['book']} 退回旧切分，已照当初的格号→u 还原（没发新号）：第 {r['restored_pages'][:20]} 页", file=sys.stderr)
    _mc = r.get("merge_check") or {}
    if any(str(v).startswith("没比") for v in _mc.values()):
        print(f"⚠ {r['book']} 并号闸有项没比（不是通过）：{_mc}", file=sys.stderr)
    for rep in r.get("merge_report") or []:
        for x in rep["conflicts"]:
            print(f"⚠ {r['book']} 第 {rep['page']} 页并号被拦：旧格 u{x['u']}「{x['char']}」不并进 {x['into']}（新格字「{x.get('new_char')}」"
                  f"{('，裁定级别 ' + x['level']) if x.get('level') else ''}），记 gone", file=sys.stderr)
        for x in rep["notes"]:
            print(f"ⓘ {r['book']} 第 {rep['page']} 页并号：幸存号 u{x['u']} 的裁定「{x['ruling']}」≠ 新格字「{x['new_char']}」"
                  f"（{x['into']}，并进 {x['absorbed']}{('，级别 ' + x['level']) if x.get('level') else ''}）：只报不拦", file=sys.stderr)
    if r.get("char_suspect"):
        pgs = sorted(int(p) for p in r["char_suspect"])
        print(f"⚠ {r['book']}：{len(pgs)} 页「号上的旧字」与「格上新认的字」对不上，没入账、其余页{'照算' if a.dry_run else '已入'}："
              + "；".join(f"第 {p} 页 {r['char_suspect'][p][0]}/{r['char_suspect'][p][1]} 格（{'、'.join(r['char_suspect'][p][2][:2])}）" for p in pgs[:20])
              + "。停下的页账里还是旧切分：换书文用 --only-pages 避开，查清后再单页入账", file=sys.stderr)
        print(f"✗ 退出码 3：停下的页 {pgs}", file=sys.stderr)
    if r.get("shift_suspect"):
        lst = "；".join(f"第 {p} 页 dx≈{v[0]} dy≈{v[1]}" for p, v in list(r["shift_suspect"].items())[:12])
        print(f"⚠ {r['book']}：{len(r['shift_suspect'])} 页疑似整页平移（换了页图），没入账、其余页已入：{lst}。"
              "这些页上带 u 的裁定只能按旧格号找；正式入账要 --shift 平移表或 --shift-revs <旧rev[:新rev]>；这不算成功，退出码 3（执行机 runner 认得它：记 partial、不挡本单）", file=sys.stderr)
        tail = f"；还原被挡页 {sorted(x['page'] for x in r['restore_blocked'])}" if r.get("restore_blocked") else ""
        print(f"✗ 退出码 3：已入账，跳过平移页 {sorted(int(p) for p in r['shift_suspect'])}{tail}", file=sys.stderr)   # 最后一行，页号完整（执行机 runner 认它）
        sys.exit(3)
    if r.get("split_ruling_unmatched"):
        print(f"⚠ {r['book']}：夹注拆半、旧号裁定字与两半都对不上 {len(r['split_ruling_unmatched'])} 处（两半发新号、旧号 gone）："
              + "；".join(f"第{x['page']}页 u{x['u']}「{x['ruling']}」→{x['halves']}" for x in r["split_ruling_unmatched"][:8]), file=sys.stderr)
        if not a.dry_run:
            _open_split_cards(r, a)
    if r.get("no_manifest_pages"):
        print(f"⚠ {r['book']}：第 {r['no_manifest_pages'][:12]} 页的 cell_shrink 没有 manifest 上游记录（干跑只报；真推会拒，要补齐产物）", file=sys.stderr)
    if r.get("gone_with_text"):
        print(f"⚠ {r['book']}：退役 u 里有 {len(r['gone_with_text'])} 个在书文里挂着字（干跑只报；真推会拒，要 GUJI_UID_GONE_LIST 逐格写理由）："
              + "、".join(f"u{u}(第{pg}页「{c}」)" for u, pg, c in r["gone_with_text"][:12]), file=sys.stderr)
    from .retired_hang import report as _hang
    h = _hang(r["book"], r.get("gone_u") or [])
    if h and h["gone"]:
        print(f"ⓘ 这次退役 {h['gone']} 个 u；其上还挂着 人裁 {h['human']} 条、人钉 {h['pin']} 条、待审条目 {h['pending']} 条"
              "（只报不改：按 u 绑的人裁人钉已不绑格，待审条目指向已不存在的格；要不要作废／转待审由书线看清单定）", file=sys.stderr)
    if r.get("char_suspect") and not r.get("restore_blocked"):
        sys.exit(3)
    if r.get("restore_blocked"):       # 有页没入账就不能报成功（CV0 12-28）；放最后，页号完整（执行机 runner 认它）
        print(f"✗ 退出码 3：其余页照办，还原被挡页 {sorted(x['page'] for x in r['restore_blocked'])}", file=sys.stderr)
        sys.exit(3)


def cmd_rewrite(a) -> None:
    """按 book-text 重写点名页的账行（要 main 包产物；缺省只试算）。"""
    import json as _json
    from . import booktext, rewrite as _rw, source
    from .ledger import Ledger, verify
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    r = booktext.load_raw(a.book, repo=a.book_text)
    if r is None:
        sys.exit("✗ 找不到 book-text char.json")
    char = r[0]
    pages = _pages(a.pages)
    store = _store(a)
    cuts = {p: source.from_products(store, led.book, p) for p in pages}
    pl = _rw.plan(led, char, cuts, pages)
    print(_json.dumps({"stat": pl["stat"], "skip": pl["skip"]}, ensure_ascii=False))
    for x in pl["probs"]:
        print(f"⚠ 拒绝：{x}", file=sys.stderr)
    if pl["probs"] or not a.write:
        if not a.write:
            print("（干跑；加 --write 真写本地账，先备份）")
        sys.exit(1 if pl["probs"] else 0)
    if not pl["lines"]:
        print("没有要写的")
        return
    import datetime as _dt, shutil
    bak = led.path.with_name(led.path.name + ".bak-rewrite-" + _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%S"))
    shutil.copy2(led.path, bak)
    led.append(pl["lines"])
    errs = verify(Ledger.load(a.book))
    print(_json.dumps({"写": len(pl["lines"]), "备份": str(bak), "verify": errs[:5]}, ensure_ascii=False))
    if errs:
        sys.exit(1)


def cmd_remap_page(a) -> None:
    """按明列映射单改一页账（remap.py）。缺省干跑；--write 先备份、写后 verify。"""
    import datetime as _dt
    import shutil
    from . import booktext, remap as _rm
    from .ledger import Ledger, verify
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    try:
        r, _absent = booktext.load_raw_or_absent(a.book, repo=a.book_text)
    except booktext.BookTextUnreadable as e:
        sys.exit(f"✗ {e}（读不到或查不清书文有没有这册：停下，不当没有）")
    if r is None:          # main、dev 都确认没有这册书文（没出过书文）：按空书文跑，新号只看账（12-28，WYG 汉书 41）
        print(f"ⓘ {a.book}：book-text（main、dev）确认没有这册书文，按没有书文跑（新号取账的最大值之上）", file=sys.stderr)
        r = ({"pages": [], "u_max": 0, "u_retired": []}, None, "(没有书文)")
    sheet = _rm.parse_sheet(Path(a.list).read_text(encoding="utf-8"))
    pack_chars = None
    if a.products:
        pack_chars = _pack_chars(Path(a.products), a.book, a.page)
    cut_boxes = None
    if sheet.get("same_box"):
        from . import source
        cut = source.from_products(_store(a), led.book, a.page)
        if cut is None or getattr(cut, "stale", None):
            sys.exit(f"✗ 读不到第 {a.page} 页包里的框（{getattr(cut, 'stale', None) or '没有 Step3 产物'}），!框同格 没法核（--products 给完整产物根）")
        cut_boxes = {k.split(":", 1)[1]: v for k, v in (cut.boxes or {}).items()}
    pl = _rm.plan(led, a.page, sheet, r[0], pack_chars=pack_chars, blockers=lambda us: _retire_blockers(a.book, us),
                  cut_boxes=cut_boxes, decisions=lambda us: _retire_blockers(a.book, us, cards=False),
                  rulings=lambda us: _u_rulings(a.book, us))
    for x in pl.get("overlaps") or []:
        print("框同格：" + x)
    for k in sorted(set(pl["map_before"]) | set(pl["map_after"])):
        b, f = pl["map_before"].get(k), pl["map_after"].get(k)
        if b != f:
            print(f"{k}: {b} → {f}")
    for x in pl["probs"]:
        print(f"⚠ 拒绝：{x}", file=sys.stderr)
    if pl["probs"]:
        sys.exit(1)
    if not a.write:
        print("（干跑，整页检查全过；加 --write 真写本地账，先备份；推库另跑 db push --only feedback/uid/<册>.jsonl）")
        return
    bak = led.path.with_name(led.path.name + ".bak-remap-" + _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%S"))
    shutil.copy2(led.path, bak)
    led.append(pl["lines"])
    from . import alias as _al2
    al = _al2.clean_lines(Ledger.load(a.book), {a.page})     # 作废的号同页别名行里一起去掉（脉经 4:8、5:33）
    if al:
        led = Ledger.load(a.book); led.append([n for n, _ in al])
    led2 = Ledger.load(a.book)
    errs = verify(led2)
    back = (led2.page(a.page) or {}).get("map") == {k: v for k, v in pl["map_after"].items()}
    print(json.dumps({"写": 1, "备份": str(bak), "verify": errs[:5], "读回一致": back, "别名行清理": [(n["id"][-24:], b) for n, b in al]}, ensure_ascii=False))
    if errs or not back:
        sys.exit(1)


def cmd_clean_alias(a) -> None:
    """别名行里的作废号清理（alias.py）。缺省只列；--write 先备份、追加新别名行、读回。"""
    import datetime as _dt
    import shutil
    from . import alias as _al2
    from .ledger import Ledger, verify
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    pages = {a.page} if a.page else None
    al = _al2.clean_lines(led, pages)
    for n, b in al:
        print(f"第 {n['page']} 页 {n.get('view')}：去掉作废号 {b}")
    print(f"共 {len(al)} 行别名行含作废号")
    if not al or not a.write:
        return
    bak = led.path.with_name(led.path.name + ".bak-alias-" + _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%S"))
    shutil.copy2(led.path, bak)
    led.append([n for n, _ in al])
    errs = verify(Ledger.load(a.book))
    again = _al2.clean_lines(Ledger.load(a.book), pages)
    print(json.dumps({"写": len(al), "备份": str(bak), "verify": errs[:5], "还剩": len(again)}, ensure_ascii=False))
    if again:
        sys.exit(1)


def _pack_chars(root: Path, book: str, page: int) -> dict:
    """包里这页每格的字：{页:列:格 → 字}，读包里这页的定字产物（新旧目录名都认）。"""
    for d in (root / book, root / book.lstrip("0"), root):
        from ..products_io import decide_page_dir, layer as _layer
        f = decide_page_dir(d, None, f"p{page:04d}") / f"p{page:04d}.json"      # 新旧目录名都认
        if f.exists():
            j = _layer(json.loads(f.read_text(encoding="utf-8")))
            return {ch["id"].split(":", 1)[1]: ch.get("char") for col in j["columns"] for ch in col.get("chars", [])}
    sys.exit(f"✗ 包里没有第 {page} 页的 char_decide（--products 给产物根）")


def _retire_blockers(book: str, us: list[int], cards: bool = True) -> list[str]:
    """作废 u 的人裁／待审卡（中心库，按 ws＋册＋u；pending_live 只数 open）。查不到库算不过。"""
    from ..datastore.connect import connect
    from .._cv import workspace_root
    import yaml
    ws = None
    root = workspace_root()
    if root is not None:
        try:
            ws = str(yaml.safe_load((Path(root) / "workspace.yaml").read_text(encoding="utf-8")).get("id"))
        except Exception:  # noqa: BLE001
            ws = None
    if not ws:
        return ["查不到工作区 id，没法查人裁／待审卡"]
    vols = sorted(_book_spellings(book))
    out: list[str] = []
    try:
        c = connect()
        qu = ",".join(["%s"] * len(us)); qv = ",".join(["%s"] * len(vols))
        for u, lv, kd in c.execute(f"SELECT u,level,kind FROM text_decision WHERE ws = %s AND book IN ({qv}) AND u IN ({qu})", [ws] + vols + us).fetchall():
            out.append(f"u{u} 有{lv}决定（{kd}），不能作废")
        for u, cell, st in (c.execute(f"SELECT u,cell,state FROM pending_live WHERE ws = %s AND vol IN ({qv}) AND u IN ({qu})", [ws] + vols + us).fetchall() if cards else []):
            if st == "open":
                out.append(f"u{u} 在 {cell} 有开着的待审卡，不能作废")
    except Exception as e:  # noqa: BLE001
        return [f"查人裁／待审卡失败：{e}"]
    return out


from ..decisions_client import book_spellings as _book_spellings


def _u_rulings(book: str, us: list[int]) -> dict | None:
    """挂在这些 u 上的裁定 {u: [(level, kind, value)]}（中心库，按 ws＋册＋u）；查不到返回 None（调用方当不过）。"""
    from ..datastore.connect import connect
    from .._cv import workspace_root
    import yaml
    try:
        ws = str(yaml.safe_load((Path(workspace_root()) / "workspace.yaml").read_text(encoding="utf-8")).get("id"))
        vols = sorted(_book_spellings(book))
        c = connect()
        qu = ",".join(["%s"] * len(us)); qv = ",".join(["%s"] * len(vols))
        out: dict = {}
        for u, lv, kd, val in c.execute(f"SELECT u,level,kind,value FROM text_decision WHERE ws = %s AND book IN ({qv}) AND u IN ({qu})", [ws] + vols + us).fetchall():
            out.setdefault(int(u), []).append((lv, kd, val))
        return out
    except Exception:  # noqa: BLE001
        return None


def cmd_align_page(a) -> None:
    """换页图后账和书文按页一起对齐（align.py）：缺省干跑，出方案、对照表、□补字清单、要移的卡；--write 写账行（先备份）。"""
    import csv as _csv
    import datetime as _dt
    import shutil
    from . import align as _al, booktext, source
    from .adopt import bt_cells
    from .ledger import Ledger, verify
    if a.write and not os.environ.get("GUJI_ALIGN_PAGE_WRITE_OK", "").strip():
        sys.exit("✗ align-page --write 现在只许干跑：正式写账要等用户点头（账改了而书文还没按对照表换，两边格号会暂时对不上）。"
                 "用户答复后设 GUJI_ALIGN_PAGE_WRITE_OK=<答复的出处> 再写（GM2 12-25，总管令）。")
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    r = booktext.load_raw(a.book, repo=a.book_text)
    if r is None:
        sys.exit("✗ 找不到 book-text char.json（--book-text 给仓目录）")
    bt_pg = {}
    for pg in r[0].get("pages") or []:
        if int(pg["page"]) == a.page:
            for col in pg.get("columns") or []:
                for x in col.get("cells") or []:
                    bt_pg[x["a"]] = (x.get("u") if isinstance(x.get("u"), int) else None, x.get("c"))
    pack = _pack_chars(Path(a.products), a.book, a.page)
    cut = source.from_products(_store(a), led.book, a.page)
    cut_boxes = {k.split(":", 1)[1]: v for k, v in (cut.boxes or {}).items()} if cut is not None and not getattr(cut, "stale", None) else None
    if getattr(a, "by_order", False):
        cut_boxes = None             # 按字序配：不看新框（旧框位不可信时用；plan 里加了实字对 ≥3 的硬闸）
    row = led.page(a.page)
    us = sorted({int(u) for u in (row["map"].values() if row else [])} | {u for u, _ in bt_pg.values() if u})
    decided, cards = _decided_and_cards(a.book, us)
    bt_boxes = {x["a"]: x["box"] for pg in ((r[1] or {}).get("pages") or []) if int(pg.get("page", -1)) == a.page for x in pg.get("cells") or [] if x.get("box")}
    if getattr(a, "by_order", False):
        bt_boxes = {}
    seen = _read_blank_seen(a.retire_blank, a.book) if getattr(a, "retire_blank", None) else None
    pl = _al.plan(led, a.page, bt_pg, pack, blank_seen=seen, cut_boxes=cut_boxes, decided_u=decided, carded_u={u for _, u, _, _ in cards}, card_cells=_card_cells(cards), bt_boxes=bt_boxes or None, by=a.by or "GM2", by_order=bool(getattr(a, "by_order", False)),
                  forced_pairs=(_read_pair_map(a.pair_map, a.book) if getattr(a, "pair_map", None) else None),
                  issue_floor=booktext.with_remote(a.book, booktext.from_char(*r)).floor())
    print(f"列偏移（包列－书文列）：{pl['shift']}" + ("（整体平移）" if len(pl['shift']) == 1 else "") + (f"；仅位置对应的列 {pl['positional_cols']}" if pl.get("positional_cols") else ""))
    print(f"配对 {len(pl['pairs'])} 格；新增格 {len(pl['adds'])}；□补字 {len(pl['fills'])}；复活 {len(pl.get('revived') or [])} 个；账里退役 {len(pl['gone'])} 个；□尾格退役公开号 {len(pl.get('tail_retired') or [])} 个；包字≠书文字待抽看 {len(pl.get('mism') or [])} 格；位置 {pl.get('pos')}；并号：实字改用最终号 {len(pl.get('into_final') or [])}、□退役 {len(pl.get('into_retired') or [])}")
    for x, u, f, k in pl.get("card_ok") or []:
        at = [c for _, v, c, _ in cards if v == f and c != k]
        print(f"ⓘ 放行：书文 {x} 的 u{u}（并入 u{f}）不算被卡压着：旧号无卡，两号无人裁／读者票；u{f} 开着的卡"
              + (f"现在 {'、'.join(at)}，随号挪到 {k}（换书文后重挂；目前只干跑）" if at else f"已在新格 {k}"))
    if seen is not None:
        here = {u for u, _ in bt_pg.values() if u} & set(seen)
        used = pl.get("blank_used") or {}
        print(f"看图清单：本页 {len(here)} 个号，按清单退 {len(used)} 个；其余保留或本来就按盖住规则退（有裁定／读者票、卡还开着、书文有字的一律保留）")
    for x in pl["probs"]:
        print(f"⚠ 拒绝：{x}", file=sys.stderr)
    if a.out:
        out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
        rows = _al.table_rows(pl, bt_pg, pack)
        with open(out / f"{a.book}-{a.page}-对照表.tsv", "w", encoding="utf-8", newline="") as f:
            w = _csv.writer(f, delimiter="\t"); w.writerow(["旧格", "新格", "旧字", "新字", "类别", "IoU", "标点锚", "专名锚", "说明"]); w.writerows(rows)
        with open(out / f"{a.book}-{a.page}-□尾格退役.tsv", "w", encoding="utf-8", newline="") as f:
            w = _csv.writer(f, delimiter="\t"); w.writerow(["书文格", "u", "理由"]); w.writerows([(x, u, f"看图无字、无裁定无卡（{pl['blank_used'][u]}）" if u in (pl.get("blank_used") or {}) else "无字无裁定无卡，旧位置被新包已配上的格盖住") for x, u in pl.get("tail_retired") or []])
        with open(out / f"{a.book}-{a.page}-并号清单.tsv", "w", encoding="utf-8", newline="") as f:
            w = _csv.writer(f, delimiter="\t"); w.writerow(["书文格", "书文旧u", "最终u", "处理"])
            w.writerows([(x, u, fu, "实字改用最终号（书文号会变）") for x, u, fu in pl.get("into_final") or []])
            w.writerows([(x, u, fu or "", "□ 退役（旧号已并入，公开号随之作废）") for x, u, fu in pl.get("into_retired") or []])
        with open(out / f"{a.book}-{a.page}-字不同待抽看.tsv", "w", encoding="utf-8", newline="") as f:
            w = _csv.writer(f, delimiter="\t"); w.writerow(["书文格", "新格", "书文字", "包字"]); w.writerows([(x, k, bt_pg[x][1], pack.get(k)) for x, k in pl.get("mism") or []])
        with open(out / f"{a.book}-{a.page}-□补字.tsv", "w", encoding="utf-8", newline="") as f:
            w = _csv.writer(f, delimiter="\t"); w.writerow(["旧格", "新格", "u", "补的字"]); w.writerows(pl["fills"])
        mv = []
        newmap = {u: k for k, u in pl["map_after"].items()}
        for iid, u, cell, st in cards:
            nk = newmap.get(u)
            mv.append([iid, u, cell, nk or "", "有裁定·不动" if u in decided else ("同格" if nk == cell else "要移")])
        with open(out / f"{a.book}-{a.page}-卡.tsv", "w", encoding="utf-8", newline="") as f:
            w = _csv.writer(f, delimiter="\t"); w.writerow(["卡id", "u", "卡格", "新格", "处理"]); w.writerows(mv)
        print(f"对照表、□补字、卡清单写到 {out}")
    if pl["probs"]:
        sys.exit(1)
    if not a.write:
        print("（干跑，整页检查全过；加 --write 写账行（先备份）；书文一侧用对照表走 guji swap book-text --only-pages（换完会列待审卡要不要挪；目前只干跑不写卡）；推库另跑 db push --only）")
        return
    bak = led.path.with_name(led.path.name + ".bak-align-" + _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%S"))
    shutil.copy2(led.path, bak)
    led.append(pl["lines"] + _alias_replacements(led, a.page, pl))
    errs = verify(Ledger.load(a.book))
    back = (Ledger.load(a.book).page(a.page) or {}).get("map") == {f"{led.book}:{k}": v for k, v in pl["map_after"].items()}
    print(json.dumps({"写": 1, "备份": str(bak), "退回": f"cp {bak} {led.path}", "verify": errs[:5], "读回一致": back}, ensure_ascii=False))
    if errs or not back:
        sys.exit(1)


def _alias_replacements(led, page: int, pl: dict) -> list[dict]:
    """align-page 写主行后，同页别名行（alt_base／alt_cand，``view``）里引用了这次退役的 u 的，重登一行盖过它：
    只留主行还在用的 u（别名行的 u 必须都是同页主行在用的，``verify``；后汉书 24:142、三国志 01:92 写完 verify 报错，GM2 12-27）。
    主行不动；别名行不发号。同页同种同 for_sha 已有更新的别名行时旧的不再核（ledger.verify 的取代规则）。"""
    import datetime as _dt
    import hashlib
    main_u = {int(u) for u in pl["map_after"].values()}
    latest: dict[tuple, dict] = {}
    for d in led.lines:
        if d.get("view") and int(d.get("page", -1)) == int(page):
            latest[(d.get("view"), d.get("for_sha"))] = d
    out = []
    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for (view, for_sha), d in latest.items():
        keep = {k: u for k, u in (d.get("map") or {}).items() if int(u) in main_u}
        if len(keep) == len(d.get("map") or {}):
            continue
        n = dict(d)
        n["map"] = keep
        if isinstance(d.get("boxes"), dict):
            n["boxes"] = {k: v for k, v in d["boxes"].items() if k in keep}
        if isinstance(d.get("chars"), dict):
            n["chars"] = {k: v for k, v in d["chars"].items() if k in keep}
        n["ts"] = now
        n["src"] = "align-page-alias"
        n["by"] = "GM2"
        n["via"] = {"view": len(keep), "dropped": len(d.get("map") or {}) - len(keep)}
        n["why"] = "align-page 退役了别名行引用的 u，重登别名行只留主行还在用的 u"
        h = hashlib.sha256(json.dumps([for_sha, keep, view, "alias"], ensure_ascii=False).encode()).hexdigest()[:12]
        n["id"] = f"uid-{led.book}-p{int(page):04d}-{h}-{view}"
        out.append(n)
    return out


def _card_cells(cards: list) -> dict[int, list[str]]:
    """开着的卡按 u 归组 → {u: [卡格…]}。"""
    out: dict[int, list[str]] = {}
    for _, u, cell, _ in cards:
        out.setdefault(int(u), []).append(str(cell or ""))
    return out


def _read_blank_seen(path: str, book: str) -> dict[int, str]:
    """书线看图清单（TSV，表头：册、u、看图结论、出处）→ {u: 出处}，只取本册。看图结论只认「无字」，出处必填。"""
    import csv
    want = _book_spellings(book)
    out: dict[int, str] = {}
    with open(path, encoding="utf-8", newline="") as f:
        for n, r in enumerate(csv.DictReader(f, delimiter="\t"), 2):
            if str(r.get("册") or "").strip() not in want:
                continue
            if (r.get("看图结论") or "").strip() != "无字" or not (r.get("出处") or "").strip():
                sys.exit(f"✗ 看图清单第 {n} 行：「看图结论」只认「无字」，「出处」必填（看图图片或结论文件）")
            out[int(r["u"])] = r["出处"].strip()
    return out


def _read_pair_map(path: str, book: str) -> dict[str, str]:
    """书线看图定的落点表（TSV，表头：册、旧格、新格、出处）→ {旧格: 新格}（格＝页:列:格，不带册），只取本册，出处必填。只供 --by-order 用。"""
    import csv
    want = _book_spellings(book)
    out: dict[str, str] = {}
    with open(path, encoding="utf-8", newline="") as f:
        for n, r in enumerate(csv.DictReader(f, delimiter="\t"), 2):
            if str(r.get("册") or "").strip() not in want:
                continue
            if not (r.get("旧格") or "").strip() or not (r.get("新格") or "").strip() or not (r.get("出处") or "").strip():
                sys.exit(f"✗ 落点表第 {n} 行：旧格、新格、出处都必填（出处＝看图依据）")
            out[r["旧格"].strip()] = r["新格"].strip()
    return out


def _decided_and_cards(book: str, us: list[int]):
    """页上这些 u 的人裁（level 不是 ai；AI 裁定可重生）和开着的卡。查不到库就当有（保守不退役）——返回 (有裁定的 u 集, [(卡id, u, 卡格, 状态)])。"""
    from ..datastore.connect import connect
    from .._cv import workspace_root
    import yaml
    root = workspace_root()
    ws = None
    if root is not None:
        try:
            ws = str(yaml.safe_load((Path(root) / "workspace.yaml").read_text(encoding="utf-8")).get("id"))
        except Exception:  # noqa: BLE001
            ws = None
    if not ws or not us:
        return set(us) if us else set(), []
    vols = sorted(_book_spellings(book))
    dec: set[int] = set(); cards: list = []
    try:
        c = connect()
        qv = ",".join(["%s"] * len(vols))
        for i in range(0, len(us), 40):
            ch = us[i:i + 40]
            qu = ",".join(["%s"] * len(ch))
            dec |= {int(u) for (u,) in c.execute(f"SELECT u FROM text_decision WHERE ws = %s AND book IN ({qv}) AND level <> %s AND u IN ({qu})", [ws] + vols + ["ai"] + ch).fetchall()}
            cards += [(i_, int(u), cell, st) for i_, u, cell, st in c.execute(
                f"SELECT item_id,u,cell,state FROM pending_live WHERE ws = %s AND vol IN ({qv}) AND state = %s AND u IN ({qu})", [ws] + vols + ["open"] + ch).fetchall()]
        on_card = {i_: u for i_, u, _, _ in cards}          # 读者票可能只记卡号、不带 u：按卡号再查一遍，有票的卡不许随号走
        ids = sorted(on_card)
        for i in range(0, len(ids), 40):
            ch = ids[i:i + 40]
            qi = ",".join(["%s"] * len(ch))
            dec |= {on_card[x] for (x,) in c.execute(f"SELECT item FROM text_decision WHERE ws = %s AND item IN ({qi}) AND level <> %s", [ws] + ch + ["ai"]).fetchall()}
    except Exception as e:  # noqa: BLE001
        print(f"⚠ 查裁定／卡失败，保守当全部有裁定：{e}", file=sys.stderr)
        return set(us), []
    return dec, cards


def cmd_init(a) -> None:
    from . import init_from_book_text
    from .source import load_json
    _ws(a)
    if a.char:
        char = load_json(a.char)
        cord = load_json(a.cord) if a.cord else None
    elif a.from_book_text:
        if not a.text_id:
            sys.exit("--from-book-text 要给 --text-id <书 ID>")
        from ..textid import require_text_id
        a.text_id = require_text_id(a.text_id, what="--text-id")
        from ..online_lists import book_text_dir
        from ..swap import chapter_of
        d = Path(book_text_dir(a.from_book_text, a.text_id)) / a.edition
        ch = a.chapter or chapter_of(a.book)
        char = load_json(d / f"{ch}.char.json")
        cp = d / f"{ch}.cord.json"
        cord = load_json(cp) if cp.exists() else None
    else:
        sys.exit("要给 --from-book-text <仓> --text-id <书 ID>，或 --char <文件>")
    if cord is None:
        print("⚠ 没有 cord：账里不带框，之后 advance 只能按字序列对照", file=sys.stderr)
    store = _store(a) if a.with_products else None
    _print(init_from_book_text(a.book, char, cord, dry_run=a.dry_run, store=store))


def retire_into_line(led, pairs: list[tuple[int, int]], *, why: str = "", by: str | None = None) -> tuple[dict | None, list[str]]:
    """并账记录：旧 u（须已作废、不在现行账里）→ 新 u（须在现行账里）。写成册级一行（page=0、map 空、lineage 记 into），
    不动各页的「上一份／当前一份」（换单对照表照旧按页配对）。``retired()`` 取最后一次记的，所以会盖过原先的 gone。
    → (账行或 None, 问题)。"""
    from .ledger import make_line
    cur = set(led.current().values())
    ret = led.retired()
    probs, lin = [], []
    for old, new in pairs:
        if old in cur:
            probs.append(f"u{old} 还在现行账里（{led.cell_of(old)}），不能并")
        elif old not in ret and old > led.u_max():
            probs.append(f"u{old} 账里没发过")
        elif new not in cur:
            probs.append(f"u{new} 不在现行账里")
        elif ret.get(old, {}).get("into") == new:
            probs.append(f"u{old} 已并入 u{new}（不用再记）")
        else:
            lin.append({"u": old, "into": new, "was": "gone" if ret.get(old, {}).get("gone") else
                        (f"into:{ret[old]['into']}" if old in ret else "untracked")})
    if not lin:
        return None, probs
    d = make_line(led.book, 0, None, {}, lineage=lin, src="retire-into", by=by,
                  via={"retire_into": len(lin)})
    d["id"] = d["id"] + "-ri" + "-".join(str(x["u"]) for x in lin)[:40]
    if why:
        d["why"] = why
    return d, probs


def cmd_retire_into(a) -> None:
    from .ledger import Ledger, verify
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    try:
        pairs = [tuple(int(x) for x in p.split(":")) for p in a.pairs]
    except ValueError:
        sys.exit("✗ 参数写成 旧u:新u，如 26626:34455")
    d, probs = retire_into_line(led, pairs, why=a.why)
    for p in probs:
        print(f"⚠ {p}", file=sys.stderr)
    if d is None:
        sys.exit(1 if probs else 0)
    for x in d["lineage"]:
        print(f"u{x['u']}（原 {x['was']}）→ 并入 u{x['into']}（现 {led.cell_of(x['into'])}）")
    if not a.write:
        print("（干跑；加 --write 真写）")
        return
    led.append([d])
    errs = verify(Ledger.load(a.book))
    print(json.dumps({"写": 1, "并": len(d["lineage"]), "verify": errs[:5]}, ensure_ascii=False))
    if errs:
        sys.exit(1)


def cmd_retarget_into(a) -> None:
    """改并入目标：已记 into 的旧 u 改并到另一个现行 u（并错了目标，后汉书 11:201 等，12-25 CV0）。缺省干跑，列新旧两边 u 的人裁／用户票／读者票／开着的卡
    （按书＋册＋u；level 非 ai 都算）：有就停（退出码 1，不写）；没有也要过和 align-page 同一道写闸才许 --write。``--scan``：只列现有并号里字对不上的。"""
    from .ledger import Ledger, verify
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    if a.scan:
        return _scan_into(a, led)
    if not a.pairs:
        sys.exit("✗ 要给 旧u:新u（或 --scan）")
    try:
        pairs = [tuple(int(x) for x in p.split(":")) for p in a.pairs]
    except ValueError:
        sys.exit("✗ 参数写成 旧u:新u，如 35500:35501")
    ret = led.retired()
    probs = [f"u{o} 现在不是并入记录（{ret.get(o)}），用 retire-into" for o, _ in pairs if "into" not in ret.get(o, {})]
    d, p2 = retire_into_line(led, pairs, why=a.why or "改并入目标", by=a.by)
    probs += p2
    for p in probs:
        print(f"⚠ {p}", file=sys.stderr)
    if d is None or probs:
        sys.exit(1)
    us = sorted({u for pr in pairs for u in pr} | {int(ret[o]["into"]) for o, _ in pairs})
    dec, cards = _decided_and_cards(a.book, us)
    for x in d["lineage"]:
        print(f"u{x['u']}（原并入 {x['was']}）→ 改并入 u{x['into']}（现 {led.cell_of(x['into'])}）")
    if dec or cards:
        print(f"✗ 新旧两边 u 上有人裁／用户票／读者票 {sorted(dec)}、开着的卡 {[(i, u, c) for i, u, c, _ in cards]}：停下，报总管和 CV0，不写", file=sys.stderr)
        sys.exit(1)
    print("新旧两边 u 上没有人裁、用户票、读者票、开着的卡。")
    if not a.write:
        print("（干跑；写要等这批页获准换，并过写闸 GUJI_ALIGN_PAGE_WRITE_OK）")
        return
    if not os.environ.get("GUJI_ALIGN_PAGE_WRITE_OK", "").strip():
        sys.exit("✗ 写账要等用户点头：设 GUJI_ALIGN_PAGE_WRITE_OK=<答复的出处>（同 align-page 写闸，GM2 12-25，总管令）")
    import datetime as _dt
    import shutil
    bak = led.path.with_name(led.path.name + ".bak-retarget-" + _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%S"))
    shutil.copy2(led.path, bak)
    led.append([d])
    led2 = Ledger.load(a.book)
    errs = verify(led2)
    back = all((led2.retired().get(x["u"]) or {}).get("into") == x["into"] for x in d["lineage"])
    print(json.dumps({"写": 1, "改": len(d["lineage"]), "备份": str(bak), "退回": f"cp {bak} {led.path}", "verify": errs[:5], "读回一致": back}, ensure_ascii=False))
    if errs or not back:
        sys.exit(1)


def _scan_into(a, led) -> None:
    """列现有并号里并错目标的嫌疑：书文里旧 u 那格的字 ≠ 目标 u 现址那格的书文字，且目标同列附近有同字的现行格（只列，不写）。"""
    from . import booktext
    r = booktext.load_raw(a.book, repo=a.book_text)
    if r is None:
        sys.exit("✗ 找不到 book-text char.json（--book-text 给仓目录）")
    cell_of_u, ch_of = {}, {}
    for pg in r[0].get("pages") or []:
        for col in pg.get("columns") or []:
            for x in col.get("cells") or []:
                ch_of[x["a"]] = x.get("c")
                if isinstance(x.get("u"), int):
                    cell_of_u[x["u"]] = x["a"]
    cur_u = {u: k for k, u in led.current().items()}
    n = bad = 0
    for o, rr in sorted(led.retired().items()):
        if "into" not in rr or o not in cell_of_u:
            continue
        n += 1
        oa, tk = cell_of_u[o], cur_u.get(rr["into"])
        if tk is None:
            continue
        ta = tk.split(":", 1)[1]
        oc, tc = ch_of.get(oa), ch_of.get(ta)
        if oc in (None, "", "□") or tc in (None, "", "□") or oc == tc:
            continue
        pg_, col_ = ta.split(":")[0], ta.split(":")[1]
        near = [(k.split(":", 1)[1], u) for k, u in led.current().items() if k.split(":")[1] == pg_ and k.split(":")[2] == col_ and ch_of.get(k.split(":", 1)[1]) == oc]
        bad += 1
        print(f"u{o}（书文 {oa}「{oc}」）并入 u{rr['into']}（{ta}「{tc}」）字不同；同列有同字现行格 {near[:3]}")
    print(f"书文在用的并入号 {n} 个，字不同 {bad} 个（只列，没写）")


def cmd_adopt(a) -> None:
    """以 book-text 为准补登书侧新发的 u 与退役（撤回换包后账缺号，12-22）。缺省只试算；--write 追加行并读回核对。"""
    from . import adopt as _ad
    from .ledger import Ledger, verify
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    if a.char:
        from .source import load_json
        char = load_json(a.char)
    else:
        from . import booktext
        r = booktext.load_raw(a.book, repo=a.book_text)
        if r is None:
            sys.exit(f"✗ 找不到 {a.book} 的 book-text char.json（--book-text 给仓目录，或 --char 给文件）")
        char = r[0]
    only = None
    if a.cell:
        try:
            only = {c.split("=")[0]: int(c.split("=")[1]) for c in a.cell}
        except (ValueError, IndexError):
            sys.exit("✗ --cell 写成 页:列:格=u，如 29:4:11=27837")
    pages = set(_pages(a.pages)) if a.pages else None
    allow = {int(x) for x in a.allow_gone.split(',') if x.strip()} if a.allow_gone else None
    pl = _ad.plan(led, char, only=only, pages=pages, allow_gone=allow)
    if a.skip_refused_pages and pl["reused"] and len(pl["reused"]) == len(pl["probs"]) and only is None:
        skip = {p for p, _, _ in pl["reused"]}
        keep = (pages if pages is not None else set(_ad.bt_cells(char)[0]) | {int(d.get("page") or 0) for d in led.lines}) - skip
        print(f"整页不写（页上有作废号又被 book-text 使用）：{sorted(skip)}", file=sys.stderr)
        for p, cell, u in pl["reused"]:
            print(f"  未入账 {cell} u{u}", file=sys.stderr)
        pl = _ad.plan(led, char, pages=keep, allow_gone=allow)
    for k, u in pl["new"]:
        print(f"新号 u{u} → {k}")
    for u, k in pl["moved"]:
        print(f"挪号 u{u} → {k}")
    print(f"退役 {len(pl['gone'])}：{pl['gone']}；追加账行 {len(pl['lines'])}；其余账与 book-text 不一致的格 {pl['other_diff']}（不动）")
    for p in pl["probs"]:
        print(f"⚠ 拒绝：{p}", file=sys.stderr)
    if pl["probs"]:
        sys.exit(1)
    if not pl["lines"]:
        print("没有要补的")
        return
    if not a.write:
        print("（干跑；加 --write 真写本地账，先备份；推库另跑 db push --only feedback/uid/<册>.jsonl）")
        return
    import datetime as _dt
    import shutil
    bak = led.path.with_name(led.path.name + ".bak-adopt-" + _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%S"))
    shutil.copy2(led.path, bak)
    led.append(pl["lines"])
    led2 = Ledger.load(a.book)
    errs = verify(led2)
    after = {"u_max": led2.u_max(), "写": len(pl["lines"]), "备份": str(bak), "verify": errs[:5]}
    print(json.dumps(after, ensure_ascii=False))
    if errs:
        sys.exit(1)


def revive_line(led, u: int, cell: str, *, box: list | None = None, char: str | None = None,
                why: str = "", by: str | None = None, unmerge: bool = False, bt_u2a: dict | None = None) -> tuple[dict | None, list[str]]:
    """复活：已作废（gone）的 u 回到 ``cell``（新切分漏切了这格，看图确认后人工补回）。抄这一页现行最后一行
    （cells_sha 不变，cv 照旧按它找行），map 里插入这格（按读序），lineage 记 ``{u, revived: true}``；
    ``retired()`` 遇 revived 把它从作废号里拿掉。→ (账行或 None, 问题)。"""
    from .ledger import _CELL, make_line
    full = cell if cell.startswith(led.book + ":") else f"{led.book}:{cell}"
    m = _CELL.match(full)
    probs: list[str] = []
    if not m:
        return None, [f"不是格号：{cell}"]
    page = int(m["page"])
    cur, ret = led.current(), led.retired()
    if u in cur.values():
        probs.append(f"u{u} 还在现行账里（{led.cell_of(u)}），不用复活")
    elif u > led.u_max():
        probs.append(f"u{u} 账里没发过")
    elif u not in ret:
        probs.append(f"u{u} 没记作废")
    elif "into" in ret[u] and not unmerge:
        probs.append(f"u{u} 已并入 u{ret[u]['into']}，要先确认不是同一格；复活只收 gone 的")
    elif unmerge:
        # 撤并入（12-28 脉经 3、5 册：并入的号书文还在用）：只收 into 的号，且书文里这个号正挂在这一格，写明点名
        if not (why or "").strip():
            probs.append("--unmerge 要写 --why（出处）")
        if "into" not in ret[u]:
            probs.append(f"u{u} 不是并入的号（--unmerge 只收并入的）")
        if bt_u2a is None or bt_u2a.get(int(u)) != (cell[len(led.book) + 1:] if cell.startswith(led.book + ":") else cell):
            probs.append(f"u{u} 书文里不在 {cell}（书文是 {None if bt_u2a is None else bt_u2a.get(int(u))}），--unmerge 只收书文仍在用的号")
    if full in cur:
        probs.append(f"{full} 现行已有 u{cur[full]}")
    last = led.page(page)
    if last is None:
        probs.append(f"第 {page} 页没有账行")
    if probs:
        return None, probs

    def key(k):
        x = _CELL.match(k)
        return (int(x["col"]), int(x["slot"]), x["sub"])
    umap = dict(sorted({**last["map"], full: int(u)}.items(), key=lambda kv: key(kv[0])))
    boxes = dict(last.get("boxes") or {})
    if unmerge and not box:      # 保留旧格号和框：取账里这个号最后一次在这一格时记的框
        for d in reversed(led.lines):
            if d.get("map") and int(d["map"].get(full, -1)) == int(u) and (d.get("boxes") or {}).get(full):
                box = list(d["boxes"][full]); break
        if not box:
            return None, [f"{full} 账里找不到 u{u} 的旧框，--box 要自己给"]
    if box:
        boxes[full] = list(box)
    chars = dict(last.get("chars") or {})
    if char:
        chars[full] = char
    d = make_line(led.book, page, last.get("cells_sha"), umap, boxes=boxes or None, chars=chars or None,
                  lineage=[{"u": int(u), "revived": True, "cell": full, **({"unmerged_from": int(ret[u]["into"])} if unmerge else {})}], src="revive", by=by,
                  via={"revive": 1, "from": last["id"]})
    if why:
        d["why"] = why
    return d, []


def cmd_rollback_restore(a) -> None:
    """补退回旧切分时被重发新号的页：按当初那一行的「格号→u」还原（缺省干跑；--write 追加账行，推库另跑）。"""
    from . import _RULINGS_STATUS, _open_card_us, _rulings_by_u, _touched_since, booktext, repair_rollback
    from .ledger import Ledger, verify
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    r = booktext.load_raw(a.book, repo=a.book_text)
    if r is None:
        sys.exit("✗ 找不到 book-text char.json（--book-text 给 dev 检出的仓目录）")
    bt = booktext.from_char(*r)
    ruled = _rulings_by_u(a.book)
    if a.write and not _RULINGS_STATUS.get(a.book, "").startswith("已比"):
        sys.exit(f"✗ 读不到中心库裁定（{_RULINGS_STATUS.get(a.book)}），不写")
    before = set(verify(led))
    pages = _pages(a.pages) or sorted({int(d["page"]) for d in led.lines if int(d.get("page") or 0) > 0})
    new: list[dict] = []
    fixed: dict[int, int] = {}
    blocked: dict[int, list[str]] = {}
    for pg in pages:
        old = dict((led.page(pg) or {}).get("map") or {})
        lines, why = repair_rollback(led, pg, bt, ruled, _open_card_us, _touched_since)
        if why:
            blocked[pg] = why
        if not lines:
            continue
        diff = [(k, old.get(k), u) for k, u in lines[0]["map"].items() if old.get(k) != u]
        fixed[pg] = len(diff)
        print(f"第 {pg} 页还原 {len(diff)} 格（现号→原号）：" + "、".join(f"{k.split(':', 1)[1]} {x}→{y}" for k, x, y in diff[:8])
              + ("…" if len(diff) > 8 else ""))
        new += lines
        led.lines += lines
    for pg, why in sorted(blocked.items()):
        print(f"⚠ 第 {pg} 页没动：" + "；".join(why))
    bad = [e for e in verify(led) if e not in before]
    print(json.dumps({"册": a.book, "可还原页": len(fixed), "格": sum(fixed.values()), "挡住页": sorted(blocked), "verify新问题": bad[:5]}, ensure_ascii=False))
    if bad:
        sys.exit("✗ 还原后账核不过，没写")
    if not a.write:
        print("（干跑；加 --write 真写）")
        return
    if new:
        led.lines = led.lines[:len(led.lines) - len(new)]
        led.append(new)
        print(f"已写 {len(new)} 行；推库另跑 guji db push --only feedback/uid/{a.book}.jsonl")


def cmd_retire_plan(a) -> None:
    """按现行 main 包重算要退的号（只标 gone）：缺省干跑出名单；--write 先备份、写后 verify，推库另跑。见 retire_plan.py。"""
    from pathlib import Path as _P

    from .._cv import ProductStore
    from . import retire_plan as RP
    from .ledger import Ledger, verify
    _ws(a)
    ws_root = Ledger.load(a.book).path.parent.parent.parent          # <数据目录>/main/<ws>
    store = ProductStore(_P(a.products)) if a.products else ProductStore()
    r = RP.plan(a.book, store, ws_root, a.label)
    dry = r.pop("_dry")
    print(json.dumps({k: (len(v) if isinstance(v, (list, dict)) and k in ("可退", "保留") else v) for k, v in r.items()},
                     ensure_ascii=False))
    if a.out:
        out = _P(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "可退.tsv").write_text("u\n" + "".join(f"{u}\n" for u in r["可退"]), encoding="utf-8")
        (out / "保留.tsv").write_text("u\t理由\n" + "".join(f"{u}\t{'、'.join(w)}\n" for u, w in sorted(r["保留"].items())), encoding="utf-8")
    if not a.write:
        print("（干跑；加 --write 真写，需 --glyph-checked）")
        return
    if not a.glyph_checked:
        sys.exit("✗ 刻例（字形库实例）按 u 的引用本命令没核，人核完加 --glyph-checked 再写")
    if r["保留"] or r["into_u"] or r["reverted_pages"] or r["stack_pages"] or r["notes"]:
        sys.exit("✗ 有被挡住的号／并号／退页／叠格并回／没读到的来源，先人看，不写")
    from .promote import sync
    led = Ledger.load(a.book)
    bak = RP.backup(led.path)
    tmp = _P(a.out or ".") / "可退.tsv"
    res = sync(a.book, a.label, os.environ.get("GUJI_WORKSPACE"), products=a.products or "local", src="retire-plan",
               push=False, retire_list=tmp if a.out else None, allow_retire=not a.out)
    errs = verify(Ledger.load(a.book))
    print(json.dumps({"写": res.get("entered"), "备份": str(bak), "verify": errs[:5]}, ensure_ascii=False))
    if errs:
        sys.exit(1)


def retire_pages_lines(led, pages: list[int], why: str, in_use: set[int], refs: dict[str, set[int]]) -> tuple[list[dict], list[str]]:
    """空白页退号：每页追加一行，map 空、cells_sha 同现行行（之后 advance 认「没变」，不会重发），lineage 把现行每个 u 记 gone。
    页上任何一个号书文在用／有决定、待审、事件锚挂着就整页不退。→ (账行, 问题)。上限 u_max 不动（只追加 gone，不改号的发放）。"""
    from .ledger import make_line
    probs, out = [], []
    for pg in pages:
        last = led.page(pg)
        if last is None:
            probs.append(f"第 {pg} 页账里没有行")
            continue
        us = sorted({int(u) for u in (last.get("map") or {}).values()})
        if not us:
            probs.append(f"第 {pg} 页现行行已没有号，不用退")
            continue
        hit = sorted(u for u in us if u in in_use)
        for name, st in refs.items():
            hit += sorted(u for u in us if u in st)
        if hit:
            probs.append(f"第 {pg} 页有 {len(set(hit))} 个号被书文／裁定／待审／事件挂着，不退：{sorted(set(hit))[:6]}")
            continue
        d = make_line(led.book, pg, last.get("cells_sha"), {}, lineage=[{"u": u, "gone": True, "why": "blank_page"} for u in us],
                      src="retire-blank", via={"retire_blank": len(us), "from": last.get("id")})
        d["id"] = d["id"] + "-rb"
        if why:
            d["why"] = why
        out.append(d)
    return out, probs


def cmd_retire_pages(a) -> None:
    """空白页退号（12-23 总管放行：史記 12 页）：只标 gone、不删行、写前备份、写后 verify；推库另跑 guji db push --only。"""
    from . import booktext as BT
    from . import retire_plan as RP
    from .ledger import Ledger, verify
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    if a.write and not (a.why or "").strip():
        sys.exit("✗ --write 要给 --why（看图依据和放行人）")
    try:
        pages = sorted({int(x) for x in a.pages})
    except ValueError:
        sys.exit("✗ 页号写整数")
    ws_root = led.path.parent.parent.parent
    refs, notes = RP.collect_refs(a.book, ws_root)
    if a.central_checked:       # 决定已在中心库 text_decision／pending_live 按（册,u）查过（本机不再有 feedback/decisions）
        notes = [n for n in notes if not n.startswith("没读到决定")]
    for n in notes:
        print(f"⚠ {n}", file=sys.stderr)
    try:
        bt = BT.load(a.book)
    except BT.BookTextUnreadable as e:
        sys.exit(f"✗ {e}")
    if bt is None:
        sys.exit(f"✗ 找不到 {a.book} 的 book-text（GUJI_BOOK_TEXT／册配置）：不核书文在用的号不敢退。设好再跑")
    bt_us = {u for cs in bt.cells.values() for u, _, _ in cs}
    lines, probs = retire_pages_lines(led, pages, a.why or "", bt_us, refs)
    for p in probs:
        print(f"⚠ {p}", file=sys.stderr)
    for d in lines:
        print(f"第 {d['page']} 页：退 {len(d['lineage'])} 个号（{d['lineage'][0]['u']}…{d['lineage'][-1]['u']}）")
    if notes and a.write:
        sys.exit("✗ 有没读到的来源（决定／待审），先 guji db pull 补齐再写")
    if probs and a.write:
        sys.exit("✗ 有被挡住的页，先人看，不写（整批都不写）")
    if not a.write:
        print(f"（干跑；共 {len(lines)} 页可退；加 --write --why 真写）")
        return
    bak = RP.backup(led.path)
    before = led.u_max()
    led.append(lines)
    after = Ledger.load(a.book)
    errs = verify(after)
    print(json.dumps({"写": len(lines), "退号": sum(len(d['lineage']) for d in lines), "备份": str(bak),
                      "u_max": f"{before}→{after.u_max()}", "verify": errs[:5]}, ensure_ascii=False))
    if errs or after.u_max() != before:
        sys.exit(1)


def cmd_set_umax(a) -> None:
    """把账的 u_max 抬到 N（追加一条册级 page=0 行，只增不改；N 不得低于现有 u_max；缺省只报，--write 才写）。
    用于 book-text 里已发的号高过账 u_max（adopt 之前、或这些号不登账只占号）时，让不看 book-text 的机器也不会重发。"""
    from .ledger import Ledger, make_line, verify
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    cur = led.u_max()
    if a.n < cur:
        sys.exit(f"✗ {a.book} 账 u_max 已是 {cur}，不能降到 {a.n}")
    if a.n == cur:
        print(f"{a.book} u_max 已是 {cur}，不用动")
        return
    print(json.dumps({"册": a.book, "u_max": f"{cur}→{a.n}"}, ensure_ascii=False))
    if not a.write:
        print("（干跑；加 --write 真写）")
        return
    line = make_line(led.book, 0, None, {}, lineage=[], src="set-umax", via={"why": a.why or "按 book-text 已发号抬 u_max"})
    line["u_max"] = a.n
    led.append([line])
    errs = verify(Ledger.load(a.book))
    print(json.dumps({"写": 1, "u_max": Ledger.load(a.book).u_max(), "verify": errs[:5]}, ensure_ascii=False))
    if errs:
        sys.exit(1)


def cmd_revive(a) -> None:
    from .ledger import Ledger, verify
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    try:
        u, cell = a.target.split(":", 1)
        u = int(u)
        box = [int(x) for x in a.box.split(",")] if a.box else None
    except ValueError:
        sys.exit("✗ 参数写成 u:页:列:格，如 37207:229:1:1；--box 写 x,y,w,h")
    from . import booktext as _BT
    try:
        _bt0 = _BT.load(a.book, repo=getattr(a, "book_text", None))
        _BT.check_revive(led.book, [u], _bt0, absent=_bt0 is None)
    except (_BT.ReviveInRetired, _BT.BookTextUnreadable) as e:
        sys.exit(f"✗ {e}")
    u2a = None
    if getattr(a, "unmerge", False):
        u2a = dict(_bt0.u2a) if _bt0 is not None else None
        if not (a.why or "").strip():
            sys.exit("✗ --unmerge 要写 --why（出处）")
    d, probs = revive_line(led, u, cell, box=box, char=a.char, why=a.why, unmerge=getattr(a, "unmerge", False), bt_u2a=u2a)
    for p in probs:
        print(f"⚠ {p}", file=sys.stderr)
    if d is None:
        sys.exit(1)
    print(f"u{u} 复活到 {d['lineage'][0]['cell']}（第 {d['page']} 页，cells_sha 同现行行 {d['cells_sha']}）")
    if not a.write:
        print("（干跑；加 --write 真写）")
        return
    led.append([d])
    errs = verify(Ledger.load(a.book))
    print(json.dumps({"写": 1, "verify": errs[:5]}, ensure_ascii=False))
    if errs:
        sys.exit(1)


def _open_pending_u(book: str) -> dict[int, str]:
    """本册开着待审卡的 u → 卡 id（pending_live state=open）。读不到中心库（没令牌）＝空表，并提示。"""
    try:
        from ..datastore.connect import connect
        from .._cv import workspace_id
        ws = workspace_id(Path(os.environ["GUJI_WORKSPACE"]))
        conn = connect()
        out: dict[int, str] = {}
        for vol in {str(book), str(book).lstrip("0") or "0", str(book).zfill(2), str(book).zfill(3)}:
            for r in conn.execute("SELECT u, item_id FROM pending_live WHERE ws = %s AND vol = %s AND state = 'open'", [ws, vol]).fetchall():
                if r[0] is not None:
                    out[int(r[0])] = r[1]
        return out
    except Exception as e:  # noqa: BLE001
        print(f"⚠ 读不到待审卡（{type(e).__name__}），不能核换回的格上有没有开着的卡", file=sys.stderr)
        return {}


def _unmerge_names(path: str, book: str) -> set[tuple[str, int]]:
    """名单 tsv（列：工作区、册、格、放回的号）→ 本工作区本册的 {(册:页:列:格, u)}。一行都对不上就停。"""
    import csv
    from .._cv import workspace_id
    ws = workspace_id(Path(os.environ["GUJI_WORKSPACE"]))
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    if not rows or not {"工作区", "册", "格", "放回的号"} <= set(rows[0]):
        sys.exit(f"✗ {path} 要有表头：工作区、册、格、放回的号")
    out = {(f"{book}:{x['格']}", int(x["放回的号"])) for x in rows if x["工作区"] == ws and x["册"] == book}
    if not out:
        sys.exit(f"✗ {path} 里没有 {ws} 册 {book} 的行")
    return out


def cmd_rebind(a) -> None:
    """书文用的号被账换成了别的号、原号在账里记 gone 且没人用 → 追加行把原号换回（缺省只报，--write 才写）。"""
    from . import booktext as _BT
    from . import rebind as _RB
    from .ledger import Ledger, verify
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    r = _BT.load_raw(a.book, repo=a.book_text)
    if r is None:
        sys.exit("✗ 找不到 book-text char.json")
    pend = _open_pending_u(a.book)
    um = bool(getattr(a, "unmerge", False))
    if um and a.write and not (a.why or "").strip():
        sys.exit("✗ --unmerge --write 要写 --why（出处）")
    if um and a.write and not a.only:
        sys.exit("✗ --unmerge --write 要给 --only <名单.tsv>：只放回名单里的号（书文落后的页按书文框放回会放错，名单外一律不动）")
    only = _unmerge_names(a.only, led.book) if um and a.only else None
    lines, rep = _RB.plan(led, r[0], _pages(a.pages), pending_u=pend, unmerge=um, cord=r[1] if um else None, only=only)
    if um and (a.why or "").strip():
        for d in lines:
            if d.get("src") == "rebind":
                d["why"] = a.why
    _n_rb = sum(int((d.get("via") or {}).get("rebind") or 0) for d in lines if d.get("src") == "rebind")
    if _n_rb != len(rep["换回"]):         # 写的行与要换的格数对不上：直接拒写（三国志 13 册 6 格写了 5 行，WYG 12-25）
        sys.exit(f"✗ 要换回 {len(rep['换回'])} 格，账行里只记了 {_n_rb} 个换回，不写")
    bt = _BT.from_char(*r)
    try:
        _BT.check_revive(led.book, {int(x["u"]) for d in lines for x in d["lineage"] if x.get("revived")}, bt)
    except _BT.ReviveInRetired as e:
        sys.exit(f"✗ {e}")
    print(json.dumps({"换回": len(rep["换回"]), "不动": len(rep["不动"]), "页": len(lines)}, ensure_ascii=False))
    if only is not None:
        miss = only - {(x["cell"], x["书u"]) for x in rep["换回"]}
        if miss:
            print(f"⚠ 名单里有 {len(miss)} 个没放回：" + "、".join(f"{c} u{u}" for c, u in sorted(miss)[:10]), file=sys.stderr)
    for x in rep["不动"][:20]:
        print(f"  不动 {x['cell']} 书u{x['书u']} 账u{x['账u']}：{x['why']}", file=sys.stderr)
    if a.out:
        Path(a.out).write_text("格\t书u\t账u\t字\t去向\n" + "".join(
            f"{x['cell']}\t{x['书u']}\t{x['账u']}\t{x['字']}\t换回\n" for x in rep["换回"]) + "".join(
            f"{x['cell']}\t{x['书u']}\t{x['账u']}\t{x['字']}\t不动：{x['why']}\n" for x in rep["不动"]), encoding="utf-8")
    if not a.write:
        print("（干跑；加 --write 真写）")
        return
    if not lines:
        return
    import shutil
    if getattr(led, "path", None) and Path(led.path).exists():
        _bak = f"{led.path}.pre-rebind.{__import__('time').strftime('%Y%m%dT%H%M%S')}"
        shutil.copyfile(led.path, _bak)
        print(f"备份 {_bak}")
    led.append(lines)
    errs = verify(Ledger.load(a.book))
    print(json.dumps({"写": len(lines), "verify": errs[:5]}, ensure_ascii=False))
    if errs:
        sys.exit(1)


def cmd_dedup_ids(a) -> None:
    """本地账里 id 重复的行改名（切回旧切分时旧版本入账写出的重复 id，推库闸拦）。只改本地文件，推库另跑。"""
    from .ledger import Ledger, fix_dup_ids, verify
    _ws(a)
    if not Ledger.load(a.book).exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    fixed = fix_dup_ids(a.book, write=a.write)
    for i, o, n in fixed:
        print(f"第 {i} 个账行：{o} → {n}")
    if not fixed:
        print("没有重复 id")
    elif not a.write:
        print("（干跑；加 --write 真写）")
    else:
        errs = verify(Ledger.load(a.book))
        print(json.dumps({"改名": len(fixed), "verify": errs[:5]}, ensure_ascii=False))
        if errs:
            sys.exit(1)


def cmd_normalize(a) -> None:
    """账里册名两种写法并存／同一入账记了两次：键册段统一成现名、相邻完全相同的行留后一行（先备份）；只改本地，推库另跑。"""
    from .ledger import Ledger, normalize_ledger, verify, write_ledger
    from .names import canon_book
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    n0 = len(led.lines)
    r = normalize_ledger(led, book=canon_book(a.book), aliases=a.alias or ())
    errs = verify(led)
    print(json.dumps({"行数": [n0, len(led.lines)], "改键行": r["keys_renamed"], "删重复行": len(r["dropped"]),
                      "id改名": len(r["renamed"]), "verify": errs[:5]}, ensure_ascii=False))
    if not a.write:
        print("（干跑；加 --write 真写，会先备份）")
    elif errs:
        sys.exit("✗ verify 不过，没写")
    else:
        print(f"备份：{write_ledger(led)}")


def cmd_compact(a) -> None:
    """压缩账：每页只留最后一行＋别名行，老行并成一行册级汇总（作废号、u_max 不丢）。只改本地，推库另跑 db push --only … --allow-delete。"""
    from .compact import check_equivalent, compact
    from .ledger import Ledger, default_root, verify, write_ledger
    _ws(a)
    books = [a.book] if a.book else sorted(p.stem for p in default_root().glob("*.jsonl"))
    tot = [0, 0, 0, 0]
    bad = 0
    for b in books:
        old = Ledger.load(b)
        if not old.exists:
            print(f"{b}：没有账，跳过", file=sys.stderr)
            continue
        new = Ledger.load(b)
        rep = compact(new, slim=a.slim)
        pre = set(verify(old))                  # 压缩前就有的问题不算压缩的错（报出来、不挡）
        errs = check_equivalent(old, new) + [e for e in verify(new) if e not in pre]
        print(json.dumps({"book": b, **rep, "check": errs[:3]}, ensure_ascii=False))
        if errs:
            bad += 1
            continue
        tot[0] += rep["rows"][0]; tot[1] += rep["rows"][1]; tot[2] += rep["bytes"][0]; tot[3] += rep["bytes"][1]
        if a.write and rep["bytes"][0] != rep["bytes"][1]:
            if a.archive:                       # 压缩前先把原账整本存进私有 R2（存不成就不压）
                from . import archive
                arch = archive.put(archive.ws_id(), b, old.path, "pre-compact")
                print(json.dumps({"book": b, "archived": arch}, ensure_ascii=False))
            write_ledger(new, backup=not a.no_backup)
    print(json.dumps({"册数": len(books), "行": tot[:2], "字节": tot[2:], "不过的册": bad}, ensure_ascii=False))
    if not a.write:
        print("（干跑；加 --write 真写本地账（先备份 .bak-…）；推库：guji db push -w <工作区> --only feedback/uid/ --allow-delete）")
    if bad:
        sys.exit(1)


def cmd_archive(a) -> None:
    """把本地账整本存进私有 R2（按书 ID 分目录）；--list 看已有的。"""
    from . import archive
    from .ledger import Ledger, default_root
    _ws(a)
    ws = archive.ws_id()
    if a.list:
        _print({"ws": ws, "book_id": archive.book_id(ws), "files": archive.listing(ws)})
        return
    books = [a.book] if a.book else sorted(p.stem for p in default_root().glob("*.jsonl"))
    for b in books:
        led = Ledger.load(b)
        if not led.exists:
            print(f"{b}：没有账，跳过", file=sys.stderr)
            continue
        _print({"book": b, "rows": len(led.lines), **archive.put(ws, b, led.path, a.label)})


def cmd_restore(a) -> None:
    """从私有 R2 取回账（--name 给文件名）：缺省只报行数，--write 写回本地账（先备份）；推库另跑 db push --only … --allow-delete。"""
    from . import archive
    from .ledger import Ledger, ledger_path
    _ws(a)
    raw = archive.get(archive.ws_id(), a.name)
    n = sum(1 for x in raw.splitlines() if x.strip())
    print(json.dumps({"book": a.book, "name": a.name, "rows": n, "bytes": len(raw)}, ensure_ascii=False))
    if not a.write:
        print("（只看；加 --write 写回本地账，先备份成 .bak-…）")
        return
    p = ledger_path(a.book)
    if p.exists():
        import datetime as dt
        p.with_name(p.name + ".bak-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")).write_bytes(p.read_bytes())
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(raw)
    print(f"已写 {p}")


def cmd_show(a) -> None:
    from .ledger import Ledger
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"{led.path}：没有账（{a.book} 还没启用 u）")
    if a.cell:
        from .ledger import parse_cell
        _, pg = parse_cell(a.cell)
        u = (led.page(pg) or {}).get("map", {}).get(a.cell)
        _print({"cell": a.cell, "u": u, "history": led.history(u) if u else []})
        return
    if a.u is not None:
        _print({"u": a.u, "cell": led.cell_of(a.u), "retired": led.retired().get(a.u), "history": led.history(a.u)})
        return
    if a.page is not None:
        prev, cur = led.page_pair(a.page)
        if cur is None:
            sys.exit(f"第 {a.page} 页没有入账")
        if a.json:
            _print(cur)
            return
        print(f"{a.book} 第 {a.page} 页：入账 {sum(1 for d in led.lines if int(d['page']) == a.page)} 次，现行 {cur['id']}"
              f"（{cur.get('src')}，{cur.get('ts')}，cells_sha={cur.get('cells_sha')}）")
        print(f"  {len(cur['map'])} 格；本次 {json.dumps(cur.get('via') or {}, ensure_ascii=False)}")
        for k, v in cur["map"].items():
            print(f"  {k}\t{v}\t{(cur.get('chars') or {}).get(k, '')}")
        for x in cur.get("lineage") or []:
            if not x.get("new"):
                print(f"  谱系 {json.dumps(x, ensure_ascii=False)}")
        return
    lat = led.latest()
    pages = [p for p in lat if p > 0]
    out = {"book": a.book, "path": str(led.path), "lines": len(led.lines), "pages": len(pages),
           "cells": sum(len(lat[p]["map"]) for p in pages), "u_max": led.u_max(), "retired": len(led.retired()),
           "no_cells_sha": sum(1 for p in pages if not lat[p].get("cells_sha"))}
    _print(out)


def cmd_verify(a) -> None:
    from .ledger import Ledger, verify
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"{led.path}：没有账")
    errs = verify(led)
    if a.products or a.check_products:
        from . import source
        store = _store(a)
        pages = _pages(a.pages) or source.product_pages(store, a.book)
        for pg in pages:
            sha = source.cells_sha(store, a.book, pg)
            if sha and led.by_sha(pg, sha) is None:
                errs.append(f"第 {pg} 页现行切分（cells_sha {sha[:12]}…）没入账")
    for e in errs:
        print(f"✗ {e}")
    print(f"{a.book}：{len(led.lines)} 行，u_max={led.u_max()}，问题 {len(errs)} 条", file=sys.stderr)
    if errs:
        sys.exit(1)


def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("uid", help="字格身份账（字格永久编号 u）：advance／init／show／verify")
    s = p.add_subparsers(dest="uid_cmd", required=True)

    def common(q, products=True):
        q.add_argument("book", help="册（如 vol31）")
        q.add_argument("-w", "--workspace", default=None, help="工作区（定 feedback 根；缺省 GUJI_WORKSPACE）")
        if products:
            q.add_argument("--products", default=None, help="产物根（缺省按工作区）")

    q = s.add_parser("sync", help="把 main 包（缺省现行 main）的切分入账并推中心库：标 main 钩子漏了时补，执行机／自检也用它")
    common(q)
    q.add_argument("--label", default=None, help="包标签（缺省现行 main）")
    q.add_argument("--local", action="store_true", help="用本机现行产物（已铺好这份包），不另取")
    q.add_argument("--no-push", action="store_true", help="只入本机账，不拉不推中心库")
    q.add_argument("--reconfirm", action="store_true", help="这个包已对过账也再记一笔带时间的（重标 main 后自检才不报缺）")
    q.add_argument("--retire-list", default=None,
                   help="只放行清单里的 u（每行第一列是 u）退号；清单外还有要退的号／页就照旧停（比 --allow-retire 整册放行稳）")
    q.add_argument("--allow-non-main", action="store_true",
                   help="包标签不是现行 main 包也入账（备选包入账用；行的 src 带 +non-main 留记录）。缺省拦下")
    q.add_argument("--allow-retire", action="store_true",
                   help="放行：这份包会让账里已有的号合并／消失（缺省停下，防旧包盖新账；人工核过再加）")

    q = s.add_parser("audit", help="自检：有账的书每册现行 main 包入过账没有；--submit 给缺的交 uidsync 单")
    q.add_argument("--submit", action="store_true", help="给缺的册交 uidsync 单（同册同标签只跑一次）")
    q.add_argument("--cv", default=None, help="uidsync 单用哪版 cv（缺省按册用产出 main 包的那版，解析不出退回 main）")

    q = s.add_parser("advance", help="切字后入账（同一份切分重跑不动）")
    common(q)
    q.add_argument("--pages", default=None, help="只入这些页（如 1-20,33）")
    q.add_argument("--dry-run", action="store_true", help="只算不写")
    q.add_argument("--force", action="store_true", help="cells_sha 没变也重入一行")
    q.add_argument("--label", default=None, help="--products 指的包的标签（要是已标 main 的包）；账行记 label，推库闸（uid_push_gate）凭它认是 main 包入的账；不给的行推库会被拦")
    q.add_argument("--book-text", default=None, metavar="仓",
                   help="参考这份 book-text 已发的号（缺省按 GUJI_BOOK_TEXT 找，找不到就不参考）")
    q.add_argument("--no-book-text", action="store_true", help="不参考 book-text，只看账")
    q.add_argument("--shift", metavar="TSV", help="拆页重拆换图后的平移表（册 页 dx dy，或 CV0 已换页表）：旧账框按它挪到新图坐标再配 u；账行记 shift")
    q.add_argument("--skip-shift-suspect", action="store_true",
                   help="疑似整页平移的页不入账、只报，其余页照常入（执行机收尾前本机临时入账用；正式入账别用，要 --shift）")
    q.add_argument("--skip-char-suspect", action="store_true",
                   help="整页字对不上（疑似绑到邻格）的页不入账、逐页列出，其余页照常入账（缺省：有一页就整册不入）；退出码 3")
    q.add_argument("--strict-shift-pins", action="store_true",
                   help="严格模式（runner 的 uid advance 一律带）：跳过的平移页上有带 u 不带框的钉就整次失败，不静默丢绑定")
    q.add_argument("--shift-revs", metavar="auto|旧rev[:新rev]", help="平移直接从页表算：旧 rev 按各页账行时间自动对页表 rev 历史（auto），人填数字只核对、对不上就停；新缺省取最新正式版；只认单一 crop，缩放旋转报错")
    q.add_argument("--shift-book", metavar="书名", help="平移表有「书」列时只取这本书的行（汉书／新唐书）")

    q = s.add_parser("init", help="用 book-text 现行 char＋cord 建第一份账")
    common(q)
    q.add_argument("--from-book-text", default=None, metavar="仓", help="book-text 仓目录")
    q.add_argument("--text-id", default=None, help="书 ID（如 96mid1ogzk）")
    q.add_argument("--edition", default="default", help="版本目录（缺省 default）")
    q.add_argument("--chapter", default=None, help="章号（缺省按册号三位）")
    q.add_argument("--char", default=None, help="直接给 char.json")
    q.add_argument("--cord", default=None, help="直接给 cord.json")
    q.add_argument("--with-products", action="store_true",
                   help="对上现行产物：某页格号集合与 char 一致就记该页 cells_sha（cv 能直接用这一行）")
    q.add_argument("--dry-run", action="store_true")

    q = s.add_parser("retire-into", help="并账：已作废（gone）的旧 u 改记为并进现行某格的 u（重切后同一格换了号、自动没认上时用；缺省只报）")
    q.add_argument("book", help="cv 册（如 vol16）")
    q.add_argument("pairs", nargs="+", metavar="旧u:新u", help="如 26626:34455（可多对）")
    q.add_argument("--why", default="", help="说明（看图确认等），记进账行")
    q.add_argument("--write", action="store_true", help="真写（只追加一行册级记录 page=0）；推库另跑 db push --only feedback/uid/<册>.jsonl")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("retarget-into", help="改并入目标：已并入的旧 u 改并到另一个现行 u（缺省干跑，列新旧两边的人裁／票／开卡，有就停；--scan 只列并错嫌疑）")
    q.add_argument("book", help="cv 册（如 11）")
    q.add_argument("pairs", nargs="*", metavar="旧u:新u", help="如 35500:35501（可多对）")
    q.add_argument("--why", default="", help="说明，记进账行")
    q.add_argument("--by", default=None, help="经手人")
    q.add_argument("--scan", action="store_true", help="只列现有并号里书文字对不上的（要 --book-text）")
    q.add_argument("--book-text", default=None, metavar="仓")
    q.add_argument("--write", action="store_true", help="写（要过写闸 GUJI_ALIGN_PAGE_WRITE_OK）")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("adopt-book-text", help="以 book-text 为准补登书侧新发的 u 与退役（撤回换包后账缺号：新号格、被顶掉的旧号去向、u_retired）；缺省只试算")
    q.add_argument("book", help="cv 册（如 01）")
    q.add_argument("--book-text", default=None, metavar="仓", help="book-text 仓目录（要检出到要对的提交）")
    q.add_argument("--char", default=None, help="直接给 char.json")
    q.add_argument("--cell", action="append", metavar="页:列:格=u", help="只补点名的格（须与 book-text 一致）；缺省自动找账上没有的 u")
    q.add_argument("--pages", default=None, help="只看这些页，如 29,31,71-80")
    q.add_argument("--allow-gone", default=None, metavar="u,u", help="被顶掉的旧号在 book-text 里没去处、也没记作废，人看图确认可退役的（逗号分隔）；缺省这种情况拒绝")
    q.add_argument("--skip-refused-pages", action="store_true",
                   help="只有「作废号又被 book-text 使用」这类拒绝时：那些页整页不写并逐格列出，其余页照常补登（缺省有一条拒绝就整批不写）")
    q.add_argument("--write", action="store_true", help="真写本地账（先备份、写后 verify）；推库另跑 db push --only feedback/uid/<册>.jsonl")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("remap-page", help="按明列映射单改一页账（u 对、格址错位；整页算好一次写，占位的号可互换）；缺省干跑")
    q.add_argument("book", help="cv 册（如 33）")
    q.add_argument("--page", type=int, required=True)
    q.add_argument("--list", required=True, help="映射单（每行 格号=u 或 作废 u，# 依据:／# 经手人: 必写）")
    q.add_argument("--book-text", default=None, metavar="仓")
    q.add_argument("--products", default=None, help="包产物根（<根>/<册>/char_decide），核三方字")
    q.add_argument("--write", action="store_true")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("align-page", help="换页图后账和书文按页一起对齐（按列内顺序＋认字对位，列号整体平移；格号变、u 不变；缺省干跑，出对照表／□补字／要移的卡）")
    q.add_argument("book", help="cv 册（如 28）")
    q.add_argument("--page", type=int, required=True)
    q.add_argument("--book-text", default=None, metavar="仓")
    q.add_argument("--products", required=True, help="新包产物根（<根>/<册>/char_decide、cell_shrink 等）")
    q.add_argument("--out", default=None, help="把对照表、□补字清单、卡清单写到这个目录")
    q.add_argument("--by", default=None, help="经手人（写进账行）")
    q.add_argument("--retire-blank", default=None, metavar="TSV", help="书线看图清单（册、u、看图结论=无字、出处）：清单里的空格无裁定、无读者票、无开着的卡就退号，不要求被新框盖住（用户 12-28）")
    q.add_argument("--by-order", action="store_true", help="只按列内字序配、不看框位（旧书文框位不可信，如盖章列旧切分框乱）：实字必须一一同字、≥3 个，人裁／卡／空位退役等其余闸不松（WYG 12-30）")
    q.add_argument("--pair-map", default=None, metavar="TSV", help="书线看图定的落点表（册、旧格、新格、出处）：--by-order 下 □ 格没字序可对时按页图指定新格；普通模式下框位配完后这几对按表覆盖（如旧框盖住夹注两字）；其余闸照旧")
    q.add_argument("--write", action="store_true", help="写账行（先备份）；书文一侧走 swap book-text --only-pages")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("clean-alias", help="别名行（备选切法）里的作废号去掉：cv 按 (页, cells_sha) 读别名行不核作废，会借到已作废的 u（缺省只列，--write 先备份再追加新别名行）")
    q.add_argument("book", help="cv 册")
    q.add_argument("--page", type=int, default=None)
    q.add_argument("--write", action="store_true")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("rewrite-from-book-text", help="按 book-text 重写点名页的账行（撤回换包后同 u 换格／账有书无；要 main 包产物 --products；缺省只试算）")
    q.add_argument("book", help="cv 册（如 04）")
    q.add_argument("--book-text", default=None, metavar="仓")
    q.add_argument("--pages", required=True, help="如 1,19,48")
    q.add_argument("--products", default=None, help="main 包产物根（缺省按工作区）")
    q.add_argument("--write", action="store_true")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("dedup-ids", help="本地账里 id 重复的行改名加 -r<n>（切回旧切分时旧版本入账写出的重复 id，推库被拦时用；缺省只报）")
    q.add_argument("book", help="cv 册（如 031）")
    q.add_argument("--write", action="store_true", help="真写本地账；推库另跑 db push --only feedback/uid/<册>.jsonl")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("normalize", help="账里册名两种写法并存（1:／01: 混写）、同一入账记了两次：键统一成现名、相邻完全相同的行留后一行（缺省只报；--write 先备份）")
    q.add_argument("book", help="册现名（如 1）")
    q.add_argument("--alias", action="append", help="要并掉的旧册段（缺省并数值相等的写法），可多次")
    q.add_argument("--write", action="store_true", help="真写本地账（先备份）；推库另跑 db push --only feedback/uid/<册>.jsonl")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("compact", help="压缩账：每页只留最后一行＋别名行，老行并成一行册级汇总（作废号、u_max 不丢；缺省只报）")
    q.add_argument("book", nargs="?", help="册；不给＝本地 feedback/uid/ 下全部册")
    q.add_argument("--write", action="store_true", help="真写本地账（先备份）；推库另跑 db push --only feedback/uid/ --allow-delete")
    q.add_argument("--no-backup", action="store_true", help="不留 .bak（推库前已另备份时用）")
    q.add_argument("--slim", action="store_true", help="保留行再去掉 chars 与 lineage（作废号先并进汇总）；代价：下次重切旧格没有字、只能按同格号配")
    q.add_argument("--archive", action="store_true", help="--write 时先把原账整本 gzip 存进私有 R2（Worker /v1/archive/uid，按书 ID 分目录，需 main 令牌）；存不成不压")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("archive-ready", help="哪些册满足「整理完」五条（冻结、无待办、与 book-text 对得上、无在途任务、静置 30 天）；只报告，不归档")
    q.add_argument("--days", type=int, default=30, help="静置天数（缺省 30）")
    q.add_argument("--ws", default=None, help="只看这个工作区")

    q = s.add_parser("archive", help="把本地账整本存进私有 R2（按书 ID 分目录，Worker /v1/archive/uid，需 main 令牌）；--list 看已有的")
    q.add_argument("book", nargs="?", help="册；不给＝本地 feedback/uid/ 下全部册")
    q.add_argument("--label", default="manual", help="文件名里的标签（缺省 manual；压缩前的是 pre-compact，整理完冷存用 released）")
    q.add_argument("--list", action="store_true", help="只列这本书已有的归档文件")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("restore", help="从私有 R2 取回账（--name 给文件名；缺省只看行数，--write 写回本地账）")
    q.add_argument("book", help="册")
    q.add_argument("--name", required=True, help="归档文件名（guji uid archive --list 看）")
    q.add_argument("--write", action="store_true")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("revive", help="复活：已作废（gone）的 u 回到原格（新切分漏切了这格、看图确认后人工补回；缺省只报）")
    q.add_argument("book", help="cv 册（如 vol20）")
    q.add_argument("target", metavar="u:页:列:格", help="如 37207:229:1:1")
    q.add_argument("--box", default=None, help="这格的框 x,y,w,h（cord 空间，可取旧 cord）")
    q.add_argument("--char", default=None, help="这格的字（记进账行 chars，字序列兜底用）")
    q.add_argument("--why", default="", help="说明（看图确认等），记进账行")
    q.add_argument("--unmerge", action="store_true", help="撤并入：把并入别号、但书文仍在用的号放回旧格（只收 into 的号、书文里正挂在这一格；框取账里旧框）")
    q.add_argument("--book-text", default=None, metavar="仓", help="book-text 仓目录（核复活的号不在 u_retired 里；缺省按册配置找）")
    q.add_argument("--write", action="store_true", help="真写（追加该页一行）；推库另跑 db push --only feedback/uid/<册>.jsonl")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("retire-plan", help="按现行 main 包重算要退的号，剔掉书文在用、还有裁定／待审／事件挂着的，出名单；缺省干跑，--write 只标 gone")
    q.add_argument("book", help="cv 册")
    q.add_argument("--label", default=None, help="包标签（缺省现行 main）")
    q.add_argument("--products", default=None, help="产物根（缺省本机产物根）")
    q.add_argument("-o", "--out", default=None, help="名单目录（可退.tsv、保留.tsv）")
    q.add_argument("--write", action="store_true")
    q.add_argument("--glyph-checked", action="store_true", help="刻例按 u 的引用人核过了（本命令没核）")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("retire-pages", help="空白页退号：点名页的现行号全记 gone（map 清空、cells_sha 不变，之后不重发）；书文在用／有裁定待审事件挂着的整页不退；缺省干跑，--write 先备份、写后 verify")
    q.add_argument("book", help="cv 册")
    q.add_argument("pages", nargs="+", help="页号，可多个")
    q.add_argument("--why", default="", help="看图依据、放行人（--write 时必给）")
    q.add_argument("--central-checked", action="store_true", help="这些号在中心库 text_decision／pending_live 里按（册,u）查过没有挂着的（本命令只读本机文件，读不到中心库）")
    q.add_argument("--write", action="store_true")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("rollback-restore", help="退回旧切分被重发新号的页，按当初那行还原号（缺省干跑；还原不了的页报原因、不动）")
    q.add_argument("book", help="cv 册")
    q.add_argument("--pages", default=None, help="只看这些页（如 77,126-128）；缺省全册")
    q.add_argument("--book-text", required=True, metavar="仓", help="book-text 仓目录（dev 检出）")
    q.add_argument("--write", action="store_true", help="追加账行；推库另跑")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("set-umax", help="把账 u_max 抬到 N（册级行，只增不改；book-text 已发的号高过账 u_max 时用，缺省只报）")
    q.add_argument("book", help="cv 册")
    q.add_argument("n", type=int)
    q.add_argument("--why", default="")
    q.add_argument("--write", action="store_true")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("rebind", help="书文的号被账换成了别的号、原号在账里记 gone 且没人用：追加行把原号换回（殿本抬头格，缺省只报）")
    q.add_argument("book", help="cv 册")
    q.add_argument("--pages", default=None)
    q.add_argument("--book-text", default=None, metavar="仓")
    q.add_argument("-o", "--out", default=None, help="清单 tsv")
    q.add_argument("--unmerge", action="store_true", help="整册批量撤并错的号：账里记并入、书文还在用的号放回书文那一格（占位的号书文在用则不动）")
    q.add_argument("--why", default="", help="--unmerge --write 必填：出处")
    q.add_argument("--only", default=None, metavar="TSV", help="--unmerge：只放回名单里的号（列：工作区、册、格、放回的号）；--write 必填")
    q.add_argument("--write", action="store_true", help="真写（每页追加一行）；推库另跑 db push --only")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("show", help="看账：全册概况／一页／一格／一个 u 的来历")
    common(q, products=False)
    q.add_argument("--page", type=int, default=None)
    q.add_argument("--cell", default=None, help="完整格号（册:页:列:格）")
    q.add_argument("--u", type=int, default=None)
    q.add_argument("--json", action="store_true")

    q = s.add_parser("verify", help="核账自洽；--check-products 再核现行切分都入了账")
    common(q)
    q.add_argument("--check-products", action="store_true")
    q.add_argument("--pages", default=None)

    q = s.add_parser("table", help="账上「上一份切分→当前切分」出格级对照表（old_new_cells 同格式）")
    common(q, products=False)
    q.add_argument("--pages", default=None)
    q.add_argument("-o", "--out", default=None, help="写到文件（缺省打到 stdout）")

    q = s.add_parser("migrate-plan", help="存量裁定／人裁／待审条目配 u 的提案（只出文件，不写库）")
    common(q, products=False)
    q.add_argument("-o", "--out", required=True, help="输出目录")
    q.add_argument("--items", nargs="*", default=None, help="待审条目文件（<数据目录>/feedback/lists/pending/<书>/<章>.items.jsonl）")
    q.add_argument("--write", action="store_true",
                   help="真写本地数据目录（只追加）：裁定、人裁各抄一条带 u 的（id、批次加 ~u，ts、seq 不变）；待审条目追加补 u 的新版本。"
                        "推中心库另跑 guji db push --only（写入.json 列了文件）")
    q.add_argument("--close", action="store_true",
                   help="收口（u_migrate.rescue_human／close_out）：清单上的人裁按异体、列内近邻同字再救一批；其余裁定、人裁作废记档"
                        "（feedback/lists/u_void/<册>.jsonl，原事件不动），字不同的人裁转待审条目（recheck），格号不在账的条目撤下。出 收口.tsv／收口.json")
    q.add_argument("--review-items", default=None, help="转待审的条目写进哪个文件（缺省 --items 第一个）")
    q.add_argument("--bind-products", default=None,
                   help="收口先用 cv 绑定认格（book_bindings）读哪份产物（现行 main 包的目录；缺省工作区产物）")
    q.add_argument("--no-pack-chars", action="store_true",
                   help="不用主包 char_decide 的字覆盖账行字（缺省覆盖：账行字来自入账时的 book-text，落后时字对不上）")
    q.add_argument("--no-bind", action="store_true", help="收口不跑 cv 绑定认格（没装 cv／没产物时）")
    q.add_argument("--old-name", action="append", default=[], metavar="册段",
                   help="把格号册段写这个名字的人裁也当本册的（可多次）；不改册 yaml、不影响 cv 读法。"
                        "用于老册名切分不同、先只按 u 对、对不上的留在老名下（脉经 02→2，12-05）")

    q = s.add_parser("tidy-recheck", help="u 迁移转待审的条目：同格并成一条、补候选字（现行字＋旧人裁字＋票字）")
    q.add_argument("book", help="cv 册（读身份账取现行字）")
    q.add_argument("--items", nargs="+", required=True, help="条目文件")
    q.add_argument("--write", action="store_true", help="真写（只追加新版本）；缺省只报数")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("stamp", help="事件文件里册有账却没带 u 的行就地补 u（只补锚在同一份切分上的；推库闸拦下时用，缺省只报）")
    q.add_argument("files", nargs="+", help="事件文件（feedback/events/*.jsonl、feedback/rulings/*.jsonl）")
    q.add_argument("--write", action="store_true", help="真改文件（只给没带 u 的行加 u，别的行逐字节不动）")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("check-u", help="自检：有账册每格最新人裁没 u、也没记作废／转待审的；~u 人裁抄件缺补锚档的（都应为 0；有则退出码 1）")
    q.add_argument("books", nargs="*", help="册（缺省：事件里出现的、有账的全部册）")
    q.add_argument("-o", "--out", default=None, help="清单写到这个 tsv")
    q.add_argument("-v", "--verbose", action="store_true", help="0 的册也列")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("check-vol", help="册名自检：同书两册 yaml 数值相同又互无 aliases、事件册段对不上任何册 yaml、manager 与 cv 对同一册段认作不同册、账名无册 yaml（有则退出码 1）")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("scan-revived", help="只读：扫身份账里作废号被复活、顶掉更晚新号的格（汉书 41:109 同类），--out 写 tsv")
    q.add_argument("books", nargs="*", help="册（缺省全部）")
    q.add_argument("-o", "--out", default=None)
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("nochar-list", help="判无字格清单（2b 补空位钉候选）：basis=ai_nochar（AI 直接写库）与人点确认分开标")
    q.add_argument("books", nargs="*", help="册（缺省全部）")
    q.add_argument("-o", "--out", default=None, help="写到这个 tsv")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("items-u", help="待审条目活着却没 u 的按身份账补 u（缺省只报；--write 追加 op=u-fill 一版）")
    q.add_argument("books", nargs="*", help="册（缺省：有账的全部册）")
    q.add_argument("--write", action="store_true")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("anchor-fill", help="~u 人裁抄件补锚档：原件有档的照抄；无框无档的按身份账取 u 在现行切分的框（缺省只报数）")
    q.add_argument("books", nargs="*", help="册（缺省：有 ~u 抄件的全部册）")
    q.add_argument("--write", action="store_true", help="真写 feedback/anchors/<册>.jsonl（只追加）")
    q.add_argument("-o", "--out", default=None, help="补不了的清单（jsonl）")
    q.add_argument("--ai", action="store_true", help="另补 AI 钉（level=ai 的 confirm、带 u、无框无档）：切分类升版整册重切后用，防按时间戳掉绑")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("anchor-shift", help="换图重拆后给平移页上带框的确认补新图坐标的锚（先 advance --shift-revs；缺省只报数）")
    q.add_argument("book", help="册")
    q.add_argument("--shift-revs", required=True, metavar="auto|旧rev[:新rev]", help="同 advance：旧 rev 按各条事件的裁决时间自动对页表 rev 历史（auto）；人填数字只核对，对不上就停")
    q.add_argument("--write", action="store_true", help="真写 feedback/anchors/<册>.jsonl（只追加）")
    q.add_argument("--count-only", action="store_true", help="只数：带框确认里锚还停在换图前坐标的条数（不互核、不写；-o 写清单）")
    q.add_argument("-o", "--out", default=None, help="对不上、没写的清单（jsonl）；--count-only 时是需补锚的清单")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("rehome-pins", help="换包前：把挂在并入别号／作废号上的人裁挪到新号（对旧、新 char 的对照表；缺省只报，--write 写迁移事件）")
    q.add_argument("book", help="册")
    q.add_argument("--old", required=True, help="现行 book-text 的 NN.char.json")
    q.add_argument("--new", required=True, help="新包的 NN.char.json")
    q.add_argument("--write", action="store_true", help="真写：挪的追加迁移事件（事件根加 ~h，原事件不动）")
    q.add_argument("--pending", default=None, help="待审格址清单（每行一个 页:列:格），裁定字≠新格字但新格在待审里的也挪")
    q.add_argument("-o", "--out", default=None, help="清单 tsv（含挪、不挪、没找到格、已挪）")
    q.add_argument("-w", "--workspace", default=None)

    q = s.add_parser("check-u-report", help="本机各工作区跑 check-u，非 0 通知 CV0 和该书项目（只报不改；执行方定时用）")
    q.add_argument("--roots", nargs="+", default=None, help="找工作区的根目录（缺省 ~ 与当前目录）")
    q.add_argument("--notify", action="store_true", help="非 0 且和上次不同就发通知")

    q = s.add_parser("web-backfill", help="网站旧票（web_inbox 精校票、改字意见）按账补 u（缺省只出提案）")
    q.add_argument("book", help="cv 册（如 vol28）")
    q.add_argument("--ws", required=True, help="中心库工作区（如 siku-zongmu）")
    q.add_argument("--site-book", required=True, help="网站书 ID（如 96mid1ogzk）")
    q.add_argument("--site-vol", required=True, help="网站册号（票上的 vol／volume，如 028）")
    q.add_argument("--branch", default="main", help="中心库分支（缺省 main）")
    q.add_argument("-o", "--out", required=True, help="输出目录：配上.jsonl、清单.tsv、结果.json")
    q.add_argument("--write", action="store_true", help="真写中心库 web_inbox（只补 u 字段、换新 seq；写前先记 D1 时间旅行书签）")


def cmd_table(a) -> None:
    from collections import Counter

    from ..u_table import table_rows, to_tsv
    from .ledger import Ledger
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账")
    rows = table_rows(led, _pages(a.pages))
    txt = to_tsv(rows)
    if a.out:
        Path(a.out).write_text(txt, encoding="utf-8")
        print(json.dumps({"rows": len(rows), **Counter(r["类别"] for r in rows), "out": a.out}, ensure_ascii=False),
              file=sys.stderr)
    else:
        sys.stdout.write(txt)


def _cv_bound(book: str, products: str | None) -> dict[str, str]:
    """cv 绑定（book_bindings → usable）：{事件 id: 现格号}。跑不了（没装 cv、没产物）就报一行、返回空（收口照旧）。"""
    try:
        from .._cv import EventLog, ProductStore, bindings_usable, book_bindings
        rows = book_bindings(book, log=EventLog(), store=ProductStore(Path(products)) if products else None, refresh=True)
    except Exception as ex:                 # noqa: BLE001
        print(f"⚠ cv 绑定认格没跑成（{type(ex).__name__}: {ex}），收口不用这一步", file=sys.stderr)
        return {}
    out = {}
    for eid, row in rows.items():
        cell = bindings_usable(row)
        if cell:
            out[eid] = cell
    return out


def _overlay_pack_chars(led, book: str, products: str | None) -> int:
    """账行 ``chars`` 是入账（init 自 book-text）时的字：book-text 落后于主包（格里还是 □）时，按字对不上、人裁配不上 u。
    这里用现行主包 char_decide／seed_admit 的字（``source.from_products``）覆盖内存里的账行字：只覆盖空／□ 或与主包不同的格，
    且格号集合一致才用（切分没变）；不写盘。→ 覆盖格数（GM4 12-12，MJ 诊断）。跑不了就报一行、返回 0。"""
    try:
        from .._cv import ProductStore
        from . import source
        store = ProductStore(Path(products)) if products else ProductStore()
    except Exception as ex:                 # noqa: BLE001
        print(f"⚠ 主包字覆盖没跑成（{type(ex).__name__}: {ex}），仍用账行里的字", file=sys.stderr)
        return 0
    n = 0
    for pg, line in led.latest().items():
        try:
            cut = source.from_products(store, book, int(pg))
        except Exception:                   # noqa: BLE001
            continue
        if cut is None or cut.stale or not cut.cells:
            continue
        if {c.id for c in cut.cells} != set((line.get("map") or {}).keys()):
            continue
        ch = line.setdefault("chars", {})
        for c in cut.cells:
            if c.c and c.c != "□" and ch.get(c.id) != c.c:
                ch[c.id] = c.c
                n += 1
    return n


def cmd_migrate_plan(a) -> None:
    from .. import u_migrate as M
    from .._cv import RULING_KIND, EventLog, RulingStore, replay_key
    from ..feedback.levels import counts_as_pin
    from ..feedback.web_votes import HUMAN_VS
    from .ledger import Ledger
    _ws(a)
    led = Ledger.load(a.book)
    if not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账，先 guji uid init／advance")
    pre = f"{a.book}:"
    rul: dict[str, dict] = {}
    rul_ev: dict[str, object] = {}
    hum_ev: dict[str, object] = {}
    store = RulingStore()
    if store.log.events_dir.exists():
        for e in sorted((e for e in store.log.iter_all(raw=True) if e.kind == RULING_KIND), key=replay_key):
            p = e.payload or {}
            if str(p.get("cell") or "").startswith(pre):
                rul[p["cell"]] = p
                rul_ev[p["cell"]] = e
    hum: dict[str, dict] = {}
    log = EventLog()
    # 收口时记过作废／转待审的（u_void）不再配 u：重跑 migrate-plan 不把作废的旧裁定、人裁抄回来（史記 08，11-26）
    voided, rul_void = M.void_ids(log, a.book)
    raw = [e for e in log.iter_all(raw=True) if M.is_human_cell(e, HUMAN_VS, counts_as_pin)]
    # 事件格号的册段按册 yaml 归到现册名（aliases：01／vol01 → 1／01；同数值另有一册 yaml 的不并，GM2 12-05）
    pmap = M.prefix_books({str(e.target.key).split(":", 1)[0] for e in raw}, M.books_table(Path(log.events_dir).parent))
    pmap.update({str(x): a.book for x in (a.old_name or [])})
    apre = M.alias_pre(a.book, pmap)
    for _v in apre[1:]:                         # 别名册名下记的作废档也算（u_void/<别名>.jsonl）
        voided |= M.void_ids(log, _v[:-1])[0]
    def _iso(t) -> str:
        return t.strftime("%Y-%m-%dT%H:%M:%SZ") if hasattr(t, "strftime") else str(t)
    for c in [c for c, e in rul_ev.items() if e.id in voided or _iso(e.ts) <= rul_void.get(c, "")]:
        rul.pop(c, None)
        rul_ev.pop(c, None)
    gated = {e.id for e in log.iter_all() if M.is_human_cell(e, HUMAN_VS, counts_as_pin)}
    canon = lambda k: M.canon_key(k, pmap)      # noqa: E731
    for e in sorted((e for e in raw if e.id in gated), key=lambda e: (e.ts, e.batch, e.seq)):
        t = e.target
        if not str(t.key).startswith(apre):
            continue
        an = t.anchor or {}
        ck = canon(t.key)
        if e.id in voided:
            hum.pop(ck, None)
            continue
        hum[ck] = {"id": e.id, "cell": ck, "shape": (e.payload or {}).get("shape"),
                      "reading": (e.payload or {}).get("reading"),
                      "cells_sha": an.get("cells_sha"), "u": an.get("u")}
        hum_ev[e.id] = e
    # 页表 rev 闸挡掉的（换图源前的旧事件，cv 不采信；换算件 ~r 另挂在新格号上）：每格最新的是它、又没 u → 作废记档
    rev_void = [{"stream": "events", "id": e.id, "key": k,
                 "reason": "页表 rev 不符（换图源前的旧事件，cv 本就不采信；换算件另挂新格号）"}
                for k, e in M.latest_by_key(raw, apre, canon).items()
                if e.id not in gated and not isinstance((e.target.anchor or {}).get("u"), int)]
    items = []
    for f in a.items or []:
        cur: dict[str, dict] = {}
        for line in Path(f).read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                cur[r["id"]] = r
        items += [{**r, "_file": f} for r in cur.values() if r.get("state") != "closed"]
    from ..charnorm import load_norm
    if not a.no_pack_chars:
        print(f"主包字覆盖账行字 {_overlay_pack_chars(led, a.book, a.bind_products)} 格", file=sys.stderr)
    res = M.plan(led, rulings=list(rul.values()), humans=list(hum.values()), items=items, same=load_norm(a.book).same)
    if a.old_name:
        n_old = M.old_name_gate(led, res, hum_ev, a.old_name, same=load_norm(a.book).same)
        print(f"老册名 {'、'.join(a.old_name)}：账上字对不上、不配 u {n_old} 条（进清单，留在老册名下）", file=sys.stderr)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name in ("rulings", "human", "items"):
        with open(out / f"{name}.jsonl", "w", encoding="utf-8") as fh:
            for x in res[name]:
                fh.write(json.dumps(x, ensure_ascii=False) + "\n")
    with open(out / "清单.tsv", "w", encoding="utf-8") as fh:
        fh.write("类别\t键\t理由\n")
        for x in res["清单"]:
            fh.write(f"{x['类别']}\t{x['键']}\t{x['理由']}\n")
    (out / "守恒.json").write_text(json.dumps({"守恒": res["守恒"], "裁定迁出方式": res["迁出方式"], "人裁迁出方式": res["人裁迁出方式"]},
                                             ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"守恒": res["守恒"], "裁定迁出方式": res["迁出方式"], "人裁迁出方式": res["人裁迁出方式"], "out": str(out)}, ensure_ascii=False))
    co = rescued = None
    if a.close:
        from .._cv import variant_group
        vg: dict = {}

        def variant(x, y):
            if not x or not y or x == y:
                return False
            if x not in vg:
                vg[x] = variant_group(x)
            return y in vg[x]
        taken = {int(h["u"]) for h in hum.values() if h.get("u") is not None} | {int(x["u"]) for x in res["human"]}
        # ⓪ 先用 cv 绑定认格：「格号不在账」「字不同、切分变过」的人裁多是整列平移，cv 按锚框顺移绑对了（11-26 救回 61 格）
        bound = {} if a.no_bind else _cv_bound(a.book, a.bind_products)
        by_bind, left = M.bind_rescue(led, res["清单"], bound, same=load_norm(a.book).same, variant=variant, taken=taken)
        rescued, rest = M.rescue_human(led, left, same=load_norm(a.book).same, variant=variant,
                                       taken=taken | {int(x["u"]) for x in by_bind})
        rescued = by_bind + rescued
        co = M.close_out(led, rest, human_u=taken | {int(x["u"]) for x in rescued})
        co["void"] += rev_void
        summ = {"人裁救回": dict(Counter(x["how"] for x in rescued)), "作废": dict(Counter(v["stream"] for v in co["void"])),
                "转待审": len(co["review"]), "撤下": len(co["withdraw"])}
        with open(out / "收口.tsv", "w", encoding="utf-8") as fh:
            fh.write("去向\t类别\t键\t理由\n")
            for x in rescued:
                fh.write(f"救回\t人裁\t{x['cell']}\t{x['how']} → u{x['u']}{'（现 ' + x['now'] + '）' if x.get('now') else ''}\n")
            for v in co["void"]:
                fh.write(f"作废\t{'裁定' if v['stream'] == 'rulings' else '人裁'}\t{v['key']}\t{v['reason']}\n")
            for r in co["review"]:
                fh.write(f"转待审\t人裁\t{r['cell']}\t{r['detail']}\n")
            for w_ in co["withdraw"]:
                fh.write(f"撤下\t待审条目\t{w_['id']}\t{w_['reason']}\n")
        (out / "收口.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"收口": summ}, ensure_ascii=False))
    if a.write:
        M.check_close_inputs(co, a.review_items or ((a.items or [None])[0]))      # 先核再写：别写一半才报错
        w = M.apply(res, ruling_events=rul_ev, human_events=hum_ev, ruling_log=store.log, event_log=EventLog())
        if co is not None:
            c = M.write_close(a.book, co, rescued=rescued, unscreened=w["裁定没抄"], human_events=hum_ev,
                              event_log=EventLog(), review_file=a.review_items or ((a.items or [None])[0]))
            w["收口"] = {k: v for k, v in c.items() if k != "files"}
            w["files"] = sorted(set(w["files"]) | set(c["files"]))
        (out / "写入.json").write_text(json.dumps(w, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"写入": w}, ensure_ascii=False))


def cmd_web_backfill(a) -> None:
    from .. import u_web_backfill as B
    from ..charnorm import load_norm
    from ..datastore.connect import connect
    if a.write:        # 改网站票挂在哪一格（直连中心库写 web_inbox），和收单同时跑会落错格：同一把写库锁（别人持锁退出码 75；只干跑不查，12-28）
        from ..cli_db import _write_lock_guard
        _write_lock_guard(a.ws, "ops", False)
    conn = connect(branch=a.branch)
    try:
        led = B.load_ledger(conn, a.ws, a.book)
    except LookupError as e:
        sys.exit(f"✗ {e}")
    if not led.exists:
        sys.exit(f"✗ 中心库没有 {a.ws}/{a.book} 的字格身份账")
    try:
        same = load_norm(a.book).same
    except Exception:                       # 没装 cv、读不到书配置：退化成 ==
        same = None
    rows = B.load_votes(conn, a.site_book, a.site_vol)
    res = B.plan_rows(B.Resolver(led, same), rows, B.load_vote_events(conn, a.ws, a.book))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "配上.jsonl", "w", encoding="utf-8") as fh:
        for f in res["fills"]:
            fh.write(json.dumps({k: f[k] for k in ("kind", "key", "格", "set", "how")}, ensure_ascii=False) + "\n")
    with open(out / "清单.tsv", "w", encoding="utf-8") as fh:
        fh.write("类别\t键\t格\t理由\n")
        for x in res["清单"]:
            fh.write(f"{x['kind']}\t{x['key']}\t{x['格']}\t{x['理由']}\n")
    summ = {"册": a.book, "网站": f"{a.site_book}/{a.site_vol}", "守恒": res["守恒"], "方式": res["方式"],
            "配上的u已作废": res["配上的u已作废"]}
    if a.write:
        summ["写"] = B.apply(conn, res["fills"])
    (out / "结果.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    _print(summ)


def stamp_lines(lines: list[str], ledger_of) -> tuple[list[str], list[dict], list[dict]]:
    """一个事件文件的各行 → (新各行, 补上 [{id, cell, u}], 补不上 [{id, cell, why}])。

    只补「锚在同一份切分上」的：人裁锚 `cells_sha` 主段＝账上该页某行主段（`u_migrate.plan_human` 的「锚同切分」），
    裁定 `payload.cells_sha` 命中账行（`plan_rulings` 的「直接」）。别的（锚是旧切分、没锚）不猜，列出来交
    `guji uid migrate-plan`。没带 u 的判定同推库闸（`u_stamp.lacks_u`）。`ledger_of(册)` → `Ledger`（没账 → None）。"""
    from .. import u_migrate as M
    from ..u_exclude import why_excluded
    from ..u_stamp import lacks_u
    cache: dict = {}

    def led(book):
        if book not in cache:
            lg = ledger_of(book)
            cache[book] = lg if lg is not None and lg.exists else None
        return cache[book]
    out, done, left = [], [], []
    for line in lines:
        if not line.strip():
            out.append(line)
            continue
        e = json.loads(line)
        cell = lacks_u(e.get("kind"), e.get("target"), e.get("payload"), lambda b: led(b) is not None)
        if not cell:
            out.append(line)
            continue
        ex = why_excluded(e)
        if ex:
            left.append({"id": e.get("id"), "cell": cell, "why": f"u 回填排除名单 {ex}"})
            out.append(line)
            continue
        lg = led(cell.split(":", 1)[0])
        if e.get("kind") == "ctx_ruling":
            got, _ = M.plan_rulings(lg, [e["payload"]])
            hit = [x for x in got if x["how"] == "直接"]
            if hit:
                e["payload"]["u"] = hit[0]["u"]
        else:
            an = (e.get("target") or {}).get("anchor") or {}
            got, _ = M.plan_human(lg, [{"id": e.get("id"), "cell": cell, "cells_sha": an.get("cells_sha")}])
            hit = [x for x in got if x["how"] == "锚同切分"]
            if hit:
                e["target"].setdefault("anchor", {})
                e["target"]["anchor"]["u"] = hit[0]["u"]
        if hit:
            done.append({"id": e.get("id"), "cell": cell, "u": hit[0]["u"]})
            out.append(json.dumps(e, ensure_ascii=False))
        else:
            left.append({"id": e.get("id"), "cell": cell, "why": "锚不在账上的同一份切分（或没锚）：用 guji uid migrate-plan"})
            out.append(line)
    return out, done, left


def cmd_stamp(a) -> None:
    from .ledger import Ledger
    _ws(a)
    tot_done, tot_left = 0, 0
    for f in a.files:
        p = Path(f)
        lines = p.read_text(encoding="utf-8").split("\n")
        new, done, left = stamp_lines(lines, Ledger.load)
        tot_done += len(done)
        tot_left += len(left)
        print(f"{f}：补 u {len(done)}、补不上 {len(left)}")
        for x in left[:20]:
            print(f"   ✗ {x['id']}（{x['cell']}）：{x['why']}")
        if a.write and done:
            p.write_text("\n".join(new), encoding="utf-8")
    if not a.write and tot_done:
        print("（只报数；加 --write 真改）")
    if tot_left:
        sys.exit(1)


def cmd_check_u(a) -> None:
    """全库自检：有账册每格最新人裁没 u、也没记作废／转待审的（GM2 口径）。有就列出并退出码 1。"""
    from .. import u_migrate as M
    from .._cv import EventLog
    from ..feedback.levels import counts_as_pin
    from ..feedback.web_votes import HUMAN_VS
    from .ledger import Ledger
    _ws(a)
    log = EventLog()
    raw = [e for e in log.iter_all(raw=True) if M.is_human_cell(e, HUMAN_VS, counts_as_pin)]
    fb = Path(log.events_dir).parent
    # 事件格号的册段按册 yaml 归到现册名（aliases：01／vol01 → 1／01，GM4 12-05 #1878 起；GM2 12-05 改按 yaml、
    # 同数值另有一册 yaml 的不并）：别名册以前被当成「没账」跳过，漏查
    pmap = M.prefix_books({str(e.target.key).split(":", 1)[0] for e in raw}, M.books_table(fb))
    books = a.books or sorted(set(pmap.values()))
    # 册名并存／悬空（GM2 12-06，只报不计入退出码）：02.yaml 与 2.yaml 并存且互无 aliases、事件册段对不上任何册 yaml
    vc = M.vol_conflicts(M.books_table(fb), {str(e.target.key).split(":", 1)[0] for e in raw})
    for g in vc["coexist"]:
        print("ⓘ 册名并存且互无 aliases：" + "、".join(g) + "（数值相同；cv 不会互读事件，请书线定是不是同一册，是就在现名册 yaml 写 aliases）")
    if vc["orphan"]:
        print("ⓘ 事件册段对不上任何册 yaml（册名写错或册 yaml 已删）：" + "、".join(vc["orphan"]))
    total, rows, n_anc = 0, [], 0
    no_ledger = []
    for b in books:
        apre = M.alias_pre(b, pmap)
        if not Ledger.load(b).exists:
            no_ledger.append((b, sum(1 for e in raw if str(e.target.key).startswith(apre))))
            continue
        voided = M.void_seen(log, b) | {x for v in apre[1:] for x in M.void_seen(log, v[:-1])}
        bad = M.unaccounted(M.latest_by_key(raw, apre, lambda k: M.canon_key(k, pmap)), voided)
        # 第二项（11-25）：~u 抄件要有补锚档（cv 按事件 id 查框；缺了老人裁判 unanchored、seed_admit 报 human_unbound）
        mine = [e for e in raw if str(e.target.key).startswith(apre) and e.id not in voided]   # 记过作废的不用绑
        pid = M.anchor_patch_ids(fb, b)
        anc = M.missing_anchor_copies(mine, pid)
        nob = [e for e in M.boxless_copies(mine, pid) if e not in anc]     # 第三项：~u 抄件无框无档（guji uid anchor-fill 补）
        total += len(bad) + len(anc) + len(nob)
        n_anc += len(anc) + len(nob)
        rows += [f"{b}\t{e.target.key}\t{e.id}\t没u没记档" for e in bad]
        rows += [f"{b}\t{e.target.key}\t{e.id}\t抄件缺补锚档" for e in anc]
        rows += [f"{b}\t{e.target.key}\t{e.id}\t抄件无框无档" for e in nob]
        if bad or anc or nob or a.verbose:
            print(f"{b}\t{len(bad)}" + (f"\t缺补锚档 {len(anc)}" if anc else "") + (f"\t无框无档 {len(nob)}" if nob else ""))
    # 第四项（11-26，只报不计入退出码）：待审条目活着却没 u（换单开条目没盖 u；guji uid items-u --write 补）
    from .._cv import chapter_of
    n_item = 0
    for b in books:
        if not Ledger.load(b).exists:
            continue
        ch = chapter_of(b, None)
        k = sum(len(M.live_items_without_u(f)) for f in (M.item_files(fb, ch) if ch else []))
        if k:
            n_item += k
            print(f"{b}\t活条目没u {k}")
    if n_item:
        print(f"ⓘ 待审条目活着却没 u {n_item} 条（只报；guji uid items-u --write 补）")
    if a.out:
        Path(a.out).write_text("册\t格\t事件\t问题\n" + "".join(r + "\n" for r in rows), encoding="utf-8")
    # 有人裁事件却没有身份账的册：check-u 查不了（事件里的册名与账名对不上，或根本没建账），别静默当成 0（只报，不计入退出码）
    if no_ledger:
        print("ⓘ 有人裁事件但没有同名身份账、check-u 没查：" + "、".join(f"{b} {n} 条" for b, n in no_ledger)
              + "（册名与账名对不上请核；没建账的 guji uid init）")
    print(f"合计 {total}" + (f"（其中 ~u 抄件绑不上格 {n_anc}：guji uid anchor-fill 补）" if n_anc else ""))
    if total:
        sys.exit(1)


def cmd_check_vol(a) -> None:
    """册名自检：把 check-u 里只提示的并存／悬空升成独立命令，另比 manager 与 cv 两处认册结果、账名与册 yaml。有问题退出码 1。"""
    from collections import Counter
    from .. import u_migrate as M
    from .._cv import EventLog
    from ..feedback.levels import counts_as_pin
    from ..feedback.web_votes import HUMAN_VS
    _ws(a)
    log = EventLog()
    fb = Path(log.events_dir).parent
    table = M.books_table(fb)
    cnt = Counter(str(e.target.key).split(":", 1)[0] for e in log.iter_all(raw=True)
                  if M.is_human_cell(e, HUMAN_VS, counts_as_pin) and ":" in str(e.target.key))
    print(f"读了：册 yaml {len(table)} 个（{fb.parent / 'books'}）、人裁事件册段 {len(cnt)} 种、身份账 {len(M.ledger_books(fb))} 册")
    if not table:
        print("❌ 没读到册 yaml（books/ 目录空或找不到）：-w 指对工作区没有？")
        sys.exit(1)
    r = M.vol_check(table, cnt, M.ledger_books(fb))
    heads = {"coexist": "册名并存、数值相同且互无 aliases（cv 不会互读事件；是同一册就在现名册 yaml 写 aliases，不是就各留各的并在册说明里写明）",
             "orphan": "事件册段对不上任何册 yaml（册名写错或册 yaml 已删）",
             "diff": "manager 与 cv 认册不一致（同一事件册段两边读到不同册；以 cv 为准，要么在册 yaml 写 aliases 要么别用数值猜）",
             "ledger_no_yaml": "有身份账却没有同名册 yaml（账名对不上册表）"}
    n = 0
    for k, h in heads.items():
        if r[k]:
            n += len(r[k])
            print(f"✗ {h}：")
            for x in r[k]:
                print("   " + x)
    print(f"check-vol 合计 {n}" + ("" if n else "（册名表自洽）"))
    if n:
        sys.exit(1)


def cmd_scan_revived(a) -> None:
    """作废号被复活的扫描（只读，见 uid/revived_scan.py）；current=是 1 表示这页现行行里就是复活的号。"""
    from . import ledger as L, revived_scan as RS
    _ws(a)
    books = a.books or sorted(p.stem for p in L.default_root().glob("*.jsonl"))
    rows = []
    for b in books:
        rows += RS.scan(L.Ledger.load(b))
    head = "册\t页\t格\t复活的号\t顶掉的新号\t人换过\t现行\t账行时间\t来源\n"
    out = head + "".join("\t".join(map(str, [r["book"], r["page"], r["cell"], r["revived"], ",".join(map(str, r["replaced_new"])),
                                                int(r["human_renumbered"]), int(r["current"]), r["ts"], r["src"]])) + "\n" for r in rows)
    if a.out:
        Path(a.out).write_text(out, encoding="utf-8")
    cur = [r for r in rows if r["current"]]
    print(f"扫 {len(books)} 册：疑似被复活 {len(rows)} 格，其中现行 {len(cur)}" + (f"（→ {a.out}）" if a.out else ""))
    if not a.out:
        print(out)


def cmd_nochar_list(a) -> None:
    """判无字清单（2b 补空位钉候选）：ai_nochar（AI 判无字直接写库）与 human_ack（人点确认）分开标，便于抽查。"""
    from .. import u_migrate as M
    from .._cv import EventLog
    from ..feedback.levels import SETTLED_VS  # noqa: F401
    _ws(a)
    log = EventLog()
    fb = Path(log.events_dir).parent
    evs = [e for e in log.iter_all(raw=True) if getattr(e, "kind", None) == "confirm"]
    pmap = M.prefix_books({str(e.target.key).split(":", 1)[0] for e in evs}, M.books_table(fb))
    rows, skipped = M.nochar_cells(evs, set(SETTLED_VS), lambda k: M.canon_key(k, pmap))
    if a.books:
        rows = [r for r in rows if r["cell"].split(":", 1)[0] in set(a.books)]
    cnt: dict[str, int] = {}
    for r in rows:
        cnt[r["source"]] = cnt.get(r["source"], 0) + 1
    out = "册\t页\t列\t格\t来源\t事件\t时间\t谁\t备注\n" + "".join(
        "\t".join([*(r["cell"].split(":") + [""] * 4)[:4], r["source"], r["event"], r["ts"], r["by"], r["note"]]) + "\n" for r in rows)
    if a.out:
        Path(a.out).write_text(out, encoding="utf-8")
    print("判无字格 %d：" % len(rows) + "、".join(f"{k} {v}" for k, v in sorted(cnt.items())) + f"；因已有人裁字跳过 {skipped}"
          + (f"（→ {a.out}）" if a.out else ""))


def cmd_items_u(a) -> None:
    from .. import u_migrate as M
    from .._cv import EventLog, chapter_of
    _ws(a)
    fb = Path(EventLog().events_dir).parent
    books = a.books or sorted(p.stem for p in (fb / "uid").glob("*.jsonl"))
    by = os.environ.get("GUJI_ACTOR", "") or "u-fill"
    tot = Counter()
    for b in books:
        ch = chapter_of(b, None)
        for f in (M.item_files(fb, ch) if ch else []):
            r = M.fill_items_u(f, b, by=by, write=a.write)
            if r["补"] or r["缺格"]:
                print(f"{b}\t{f.relative_to(fb.parent)}\t补 {r['补']}" + (f"\t现行账没这格 {r['缺格']}：{r['缺格列表'][:5]}" if r["缺格"] else ""))
            tot.update({k: v for k, v in r.items() if k != "缺格列表"})
    print(json.dumps({"补": tot["补"], "缺格": tot["缺格"], "write": a.write}, ensure_ascii=False))


def cmd_anchor_fill(a) -> None:
    """~u 人裁抄件补锚档：原件有档的抄一行；无框无档的按身份账取 u 在现行切分里的框。只追加 ``feedback/anchors/<册>.jsonl``。
    产物用现行产物根（``GUJI_PRODUCTS_DIR``）：先把各册 main 包取下来（``guji products pack fetch <册> --to …``）。"""
    from .. import u_migrate as M
    from .._cv import EventLog, ProductStore
    from ..feedback.levels import counts_as_pin
    from ..feedback.web_votes import HUMAN_VS
    from .ledger import Ledger
    _ws(a)
    log = EventLog()
    fb = Path(log.events_dir).parent
    raw = [e for e in log.iter_all(raw=True) if M.is_human_cell(e, HUMAN_VS, counts_as_pin)]
    # 册段按册 yaml 归到现册名（别名册 01→1：抄件键是旧名，账与产物包都在现名下；以前报「账里没有本页现行切分」，GM4 12-12）
    pmap = M.prefix_books({str(e.target.key).split(":", 1)[0] for e in raw if str(e.id).endswith(M.SUFFIX)},
                          M.books_table(fb))
    books = a.books or sorted(set(pmap.values()) or {str(e.target.key).split(":", 1)[0] for e in raw if str(e.id).endswith(M.SUFFIX)})
    store = ProductStore()
    out, bads = {}, []
    _r0 = M.anchor_exclude_rules(fb) if getattr(a, "ai", False) else None      # 全局名单读一次，对所有册用
    if a.write and _r0 is not None:          # 写之前先核名单读得到（早于任何写入）
        if _r0.get("missing"):
            sys.exit(f"✗ 读不到补框排除名单 {_r0['missing']}：不写（不能把『没读到』当『没有要排除的』）。"
                     "名单全局一份放中心库 corpus-base:config/anchor_fill_exclude.json（要令牌与网）；过渡期可用 env GUJI_ANCHOR_EXCLUDE_FILE 指到本地合并文件；名单存在但这本书没条目是正常的。")
    for b in books:
        mine = [e for e in raw if pmap.get(str(e.target.key).split(":", 1)[0], str(e.target.key).split(":", 1)[0]) == b]
        if a.write:
            M.copy_anchor_patches(log, [(e.id[:-len(M.SUFFIX)], e.id, b) for e in mine if str(e.id).endswith(M.SUFFIX)])
        patched = M.anchor_patch_ids(fb, b)
        todo = M.boxless_copies(mine, patched)
        if getattr(a, "ai", False):
            aipins = [e for e in log.iter_all(raw=True)
                      if pmap.get(str(e.target.key).split(":", 1)[0], str(e.target.key).split(":", 1)[0]) == b]
            from ..feedback.glyph_audit import voided_event_ids
            _rules, _void = _r0, voided_event_ids()
            if _rules.get("missing"):
                print(f"⚠ 读不到补框排除名单 {_rules['missing']}：干跑照出，但 --write 会拒写", file=sys.stderr)
            _ai = M.boxless_ai_pins(aipins, patched, counts_as_pin)
            _skip = [(e, M.why_anchor_excluded(e, b, _rules, _void)) for e in _ai]
            todo += [e for e, w in _skip if not w]
            nou = M.boxless_ai_nou(aipins, patched, counts_as_pin)
            for e, w in _skip:
                if w:
                    bads.append({"book": b, "event": e.id, "key": str(e.target.key), "u": (e.target.anchor or {}).get("u"), "why": f"排除：{w}"})
            for e in nou:
                bads.append({"book": b, "event": e.id, "key": str(e.target.key), "u": None, "why": "无框无 u 的 AI 事件：不补，退回待审（不要按旧格号 uid stamp）"})
            if nou or any(w for _, w in _skip):
                out.setdefault(b, {}).update({"无框无u的AI事件": len(nou), "排除": sum(1 for _, w in _skip if w)})
        todo = list({e.id: e for e in todo}.values())          # 同一事件只补一次（人裁抄件和 AI 钉两路、重复读出都会让它出现两遍）
        if not todo:
            continue
        lines, bad = M.u_anchor_fill(b, todo, Ledger.load(b), store)
        bads += [{"book": b, **x} for x in bad]
        if a.write and lines:
            M.append_anchor_lines(fb / "anchors" / f"{b}.jsonl", lines)
        out.setdefault(b, {}).update({"补": len(lines), "补不了": len(bad), **({"why": dict(Counter(x["why"] for x in bad))} if bad else {})})
    if a.out and bads:
        Path(a.out).write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in bads), encoding="utf-8")
    _print(out)


def cmd_rehome_pins(a) -> None:
    """换包前对旧、新 char：挂在并入别号／作废号上的人裁挪到新号（swap/u_rehome.py；缺省只报，--write 写 ~h 迁移事件）。"""
    from .. import u_migrate as M
    from .._cv import EventLog
    from ..swap import booktext as B
    from ..swap import u_rehome as RH
    _ws(a)
    old, new = json.loads(Path(a.old).read_text(encoding="utf-8")), json.loads(Path(a.new).read_text(encoding="utf-8"))
    rows = B.cell_table_by_u(old, new)
    if rows is None:
        raise SystemExit("旧或新 char 有格没带 u，不能按 u 对（先 uid advance／adopt）")
    new_by_addr = {x_a: x for x_a, x in B._chars(new)}
    log = EventLog()
    fb = Path(log.events_dir).parent
    evs = [e for e in log.iter_all(raw=True)]
    pmap = M.prefix_books({str(e.target.key).split(":", 1)[0] for e in evs if e.kind == "confirm"}, M.books_table(fb))
    pins = RH.pins_of(evs, lambda k: pmap.get(k.split(":", 1)[0], k.split(":", 1)[0]) == str(a.book))
    pend = set(Path(a.pending).read_text(encoding="utf-8").split()) if a.pending else set()
    res = RH.plan(rows, pins, new_by_addr, pend, B._same_fn() if hasattr(B, "_same_fn") else None)
    cnt = {}
    for x in res:
        cnt[x["结果"]] = cnt.get(x["结果"], 0) + 1
    print(f"{a.book}：挂空人裁 {len(res)} 条（{cnt}），用户人裁未处理 {len(RH.unresolved(res))}")
    for x in RH.unresolved(res)[:20]:
        print(f"  {x['old_cell']} u{x['u']} 「{x['shape']}」→ {x['new'] or '无格'} {x['原因']}")
    if a.out:
        Path(a.out).write_text(RH.tsv(res), encoding="utf-8")
    if a.write:
        r = RH.apply(res, {e.id: e for e in evs if e.kind == "confirm"}, log)
        print(f"已写迁移事件 {r['挪']} 条：{r['files'][:3]}")


def _fresh_chars(book: str, page: int, store) -> dict[str, str]:
    """现行 char_decide 的 {"列:格": 字}；产物比现行切分旧（或没有）→ 空，不拿旧读数认格。"""
    from .._cv import cells_step, page_key
    key = page_key(page)
    cut, dec = store.manifest(book, cells_step(book)).get(key), store.manifest(book, "char_decide").get(key)
    if cut is None or dec is None or float(dec.ts) < float(cut.ts):
        return {}
    raw = store.read_raw(book, "char_decide", key) or {}
    cols = (raw.get("char_decide") or raw).get("columns") or []
    return {str(c["id"]).split(":", 2)[2]: c.get("char") for col in cols for c in col.get("chars") or [] if c.get("id")}


def cmd_anchor_shift(a) -> None:
    """换图重拆后：给平移页上带框的确认事件（人裁、AI 钉）补新图坐标的锚（先 `uid advance --shift-revs` 入账，再跑这个）。
    框按两版页表的平移（右上原点：右缘、上缘）挪；再与 u 在新账行里对应的格互核，对不上不写、报出来。缺省只报数，--write 追加 feedback/anchors/<册>.jsonl。"""
    from .. import u_migrate as M
    from .._cv import EventLog, ProductStore, _cell_index, _cells_versions
    from ..datastore import sources as S
    from ..feedback.levels import counts_as_pin
    from . import anchor_shift as AS
    from .archive import ws_id, book_id as _bid
    from .ledger import Ledger
    from .source import page_cells_sha
    _ws(a)
    from .shift import auto_shifts, rev_history
    o, _, n = a.shift_revs.partition(":")
    expect = None if o in ("auto", "") else int(o.lstrip("rR"))
    src = S._client()
    bid, vol = _bid(ws_id()), S.norm_vol(str(a.book))
    new_rev = int(n.lstrip("rR")) if n else S.revisions(src, bid, vol)[-1]
    hist = rev_history(src, bid, vol, extra_rev=new_rev)
    shifts, old_rev = {}, "auto"
    log = EventLog()
    fb = Path(log.events_dir).parent
    evs = [e for e in log.iter_all(raw=True) if e.kind == "confirm" and e.target.unit == "cell" and counts_as_pin(e)]
    pmap = M.prefix_books({str(e.target.key).split(":", 1)[0] for e in evs}, M.books_table(fb))
    patch_box: dict[str, list] = {}
    pf = fb / "anchors" / f"{a.book}.jsonl"
    if pf.exists():
        for ln in pf.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                d = json.loads(ln)
                if (d.get("anchor") or {}).get("bbox"):
                    patch_box[d["event"]] = d["anchor"]["bbox"]      # 后者覆盖（cv 同口径）
    items = []
    for e in evs:
        k = str(e.target.key).split(":")
        if len(k) != 4 or pmap.get(k[0], k[0]) != str(a.book):
            continue
        an = e.target.anchor or {}
        bb = patch_box.get(e.id) or an.get("bbox")
        if bb:
            pg = int(k[1])
            try:      # 按这条事件自己的裁决时间定旧 rev（12-22 已换过图的页，现行版不是裁决当时那版）
                sh, used = auto_shifts(hist, new_rev, {pg: e.ts}, right=True, expect_old=expect)
            except ValueError as ex:
                sys.exit(f"✗ {e.id}：{ex}")
            if pg in sh:
                items.append({"event": e.id, "key": str(e.target.key), "ts": e.ts, "shape": (e.payload or {}).get("shape"),
                              "u": an.get("u"), "page": pg, "bbox": bb, "shift": sh[pg], "old_rev": used[pg], "level": str((e.payload or {}).get("level") or "")})
    led, store, memo = Ledger.load(a.book), ProductStore(), {}

    def cells_of(page):
        """现行切分的 {(列, 格, 左右): (框, 类)}；没有现行产物 → None。按框认格不靠账。"""
        if page not in memo:
            vs = _cells_versions(a.book, page, store)
            memo[page] = _cell_index(vs[-1][3]) if vs and vs[-1][0] == "current" else None
        return memo[page]

    def cell_box(page, u):
        idx = cells_of(page)
        sha = page_cells_sha(a.book, page, store)
        line = led.by_sha(page, sha) if sha else None
        if line is None or idx is None:
            return None, "本页没有现行切分产物或账里没有这份切分（先 uid advance --shift-revs）"
        inv = {int(v): c for c, v in line["map"].items()}
        cell = inv.get(int(u))
        if cell is None:
            return None, f"u{u} 不在本页现行账行"
        _, _, col, rest = cell.split(":")
        slot = rest.rstrip("abcdefghijklmnopqrstuvwxyz")
        hit = idx.get((int(col), int(slot), rest[len(slot):]))
        return (hit[0], cell) if hit else (None, f"现行切分里没有 {cell} 的框")

    def match_box(page, bbox):
        """现行切分里和这个框重合的格（按 iou 降序）＋现行读字；读字只认比现行切分新的 char_decide。"""
        idx = cells_of(page)
        if idx is None:
            return []
        hits = sorted(((AS._iou(bbox, box), col, slot, sub) for (col, slot, sub), (box, _k) in idx.items()), reverse=True)
        chars = _fresh_chars(a.book, page, store)
        out = []
        for v, col, slot, sub in hits[:2]:
            cid = f"{a.book}:{page}:{col}:{slot}{sub}"
            out.append((v, cid, chars.get(f"{col}:{slot}{sub}")))
        return out

    if getattr(a, "count_only", False):      # 只数：哪些带框确认的锚还停在换图前的坐标（不互核、不写）
        from collections import Counter as _C0
        _print({"book": a.book, "new_rev": new_rev, "需补锚的带框确认": len(items), "按旧rev": dict(_C0(x["old_rev"] for x in items)),
                "按级别": dict(_C0(str((x.get("level") or "")) for x in items)), "页数": len({x["page"] for x in items}),
                "样例": [f"{x['key']} {x['event']} 旧r{x['old_rev']} 平移{x['shift']}" for x in items[:10]]})
        if a.out:
            Path(a.out).write_text("".join(json.dumps({k: v for k, v in x.items()}, ensure_ascii=False) + "\n" for x in items), encoding="utf-8")
        return
    rows, bad = AS.plan(items, shifts, cell_box, new_rev, old_rev, match_box=match_box)
    if a.write and rows:
        pf.parent.mkdir(parents=True, exist_ok=True)
        raw = pf.read_text(encoding="utf-8") if pf.exists() else ""
        with open(pf, "a", encoding="utf-8") as fh:
            if raw and not raw.endswith("\n"):
                fh.write("\n")
            fh.writelines(json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n" for d in rows)
    if a.out and bad:
        Path(a.out).write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in bad), encoding="utf-8")
    from collections import Counter as _C
    _print({"book": a.book, "shift_pages": len({x["page"] for x in items}), "旧rev分布": dict(_C(x["old_rev"] for x in items)), "boxed_events": len(items), "补": len(rows), "对不上": len(bad),
            "write": a.write, "new_rev": new_rev})
    for x in bad[:20]:
        print(f"⚠ {x['key']} {x['event']}：{x['why']}", file=sys.stderr)


def cmd_checku_report(a) -> None:
    from . import checku_report as R
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV", "GUJI_WORKSPACE")}
    guji = str(Path(sys.executable).with_name("guji"))
    r = R.run(a.roots or [str(Path.home()), os.getcwd()], notify=a.notify, guji=guji, env=env)
    _print({ws: {"total": x["total"], **({"error": x["error"]} if "error" in x else {})} for ws, x in r.items()})
    if any(x["total"] for x in r.values()):
        sys.exit(1)


def cmd_tidy_recheck(a) -> None:
    """就地整理 u 迁移转待审的条目：同格并成一条、补候选字（现行字＋旧人裁字＋票字）。"""
    from .. import u_migrate as M
    from ..review import pending_items as P
    from .ledger import Ledger
    _ws(a)
    led = Ledger.load(a.book)
    cur = led.current() if led.exists else {}
    chars: dict[str, str] = {}
    if led.exists:
        for pg in sorted({int(k.split(":")[1]) for k in cur}):
            line = led.page(pg) or {}
            for k, c in (line.get("chars") or {}).items():
                chars[k.split(":", 1)[1]] = c
    out = {}
    for f in a.items:
        st = P.ItemStore(Path(f))
        r = M.tidy_recheck(st, chars)
        n = st.save() if a.write else 0
        out[f] = {**r, "写行": n}
    _print(out)


def cmd_sync(a) -> None:
    from .promote import sync
    ws = str(Path(a.workspace).resolve()) if a.workspace else os.environ.get("GUJI_WORKSPACE")
    r = sync(a.book, a.label, ws, products="local" if a.local else a.products, push=not a.no_push,
             reconfirm=a.reconfirm, allow_retire=a.allow_retire, retire_list=getattr(a, 'retire_list', None),
             allow_non_main=getattr(a, "allow_non_main", False))
    _print(r)
    held = sorted(x["page"] for x in r.get("restore_blocked") or [])
    if held:
        for x in r["restore_blocked"]:
            print(f"⚠ {a.book} 第 {x['page']} 页退回旧切分，照当初号还原被挡、整页没入账：" + "；".join(x["why"]) + "（书线定怎么处理）", file=sys.stderr)
        print(f"✗ 还原被挡页 {held}", file=sys.stderr)          # 最后一行：执行机失败原因里带上，自检认它停交
    if r["status"] == "blocked_restore":
        sys.exit(3)
    if r["status"] in ("pull_failed", "push_failed", "blocked_retire", "blocked_non_main", "blocked_main_unreadable"):
        sys.exit(1)


def cmd_audit(a) -> None:
    from . import audit
    r = audit.run(submit=a.submit, cv=a.cv)
    _print({"missing": r["missing"], "submitted": r["submitted"]})


def cmd(a) -> None:
    {"sync": cmd_sync, "audit": cmd_audit, "stamp": cmd_stamp, "items-u": cmd_items_u, "retire-into": cmd_retire_into, "adopt-book-text": cmd_adopt, "rewrite-from-book-text": cmd_rewrite, "remap-page": cmd_remap_page, "align-page": cmd_align_page, "retarget-into": cmd_retarget_into, "clean-alias": cmd_clean_alias, "revive": cmd_revive, "rebind": cmd_rebind, "set-umax": cmd_set_umax, "rollback-restore": cmd_rollback_restore, "retire-pages": cmd_retire_pages, "retire-plan": cmd_retire_plan, "dedup-ids": cmd_dedup_ids, "normalize": cmd_normalize, "compact": cmd_compact, "archive": cmd_archive, "archive-ready": lambda a: __import__("guji_manager.uid.archive_ready", fromlist=["cmd"]).cmd(a), "restore": cmd_restore, "check-u": cmd_check_u, "check-vol": cmd_check_vol, "nochar-list": cmd_nochar_list, "scan-revived": cmd_scan_revived, "check-u-report": cmd_checku_report, "anchor-fill": cmd_anchor_fill, "anchor-shift": cmd_anchor_shift, "rehome-pins": cmd_rehome_pins, "tidy-recheck": cmd_tidy_recheck, "advance": cmd_advance, "init": cmd_init, "show": cmd_show, "verify": cmd_verify, "table": cmd_table,
     "migrate-plan": cmd_migrate_plan, "web-backfill": cmd_web_backfill}[a.uid_cmd](a)


COMMANDS = {"uid": (add_parser, cmd)}
