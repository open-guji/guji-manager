"""land 收尾的 book-text 一步（GM4 11-25，用户同意）：包放行的字写回 book-text。

对账待审单（land.py）只管条目；这里补上「包里放行（含 provenance=human 的人裁放行）的字，文本里还是 □／不同」：
  1. 导出：本包 ``output/guji_format_export --format char-cord``（参数同 cv ``republish.py from-pack``；本机现成产物，只读）→ ``reports/<册>/_land/export/<章>.char/cord.json``；
  2. 计划（只读）：与 book-text origin/dev 的 ``<章>.char.json`` 逐格走 ``swap/booktext.merge_chars``（同包同切分，对照表＝格号自对自），
     规则同 swap：人裁最高、新结果覆盖旧、待审格只录首选字、归一同字不算冲突；写 ``reports/<册>/_land/text-plan.tsv``；
  3. 落（``--text-apply``）：只有计划里有字要改的册才走 ``swap/booktext.do_book``（独立 worktree、bump、local_check、推 dev；
     1.x 册按 swap 现行规矩开 PR）。无变化的册不碰 book-text，不产生空提交。
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

from .human_follow import nonchar_ruled as _nc_ruled
from .review import pending_items as P

EXPORT_TIMEOUT = 900


def export_dir(ws: Path, book: str) -> Path:
    return ws / "reports" / book / "_land" / "export"


def export_meta(book: str, out_dir: Path) -> Path | None:
    """导出用的 meta（同 cv ``republish.py`` 的 ``meta_file``）：cv 仓有 ``meta_<册>.json`` 就用；殿本 volNN 按固定模板现生成；
    非殿本按册配置（book_id、volume 必有，书名／版本取 book_title／book_edition）现生成到 out_dir。都不成给 None。"""
    import re
    from ._cv import cv_repo
    try:
        f = cv_repo() / "doc/formats/samples/guji_format_v0.1" / f"meta_{book}.json"
    except Exception:  # noqa: BLE001 —— cv 不是检出安装：照下面现生成
        f = None
    if f is not None and f.exists():
        return f
    m = re.fullmatch(r"vol(\d+)", book)
    if not m and re.fullmatch(r"\d+", book) and f"vol{int(book)}" in (_book_dict(book).get("aliases") or []):
        m = re.fullmatch(r"(\d+)", book)      # 12-20 殿本册号统一两位：册 yaml 带别名 volNN 的按殿本模板（cv_book 仍用 volNN）
        book_cv = f"vol{int(book)}"
    else:
        book_cv = book
    if m:
        n = int(m.group(1))
        meta = {"defaults": {"book": {"id": "96mid1ogzk", "edition": "siku-zongmu", "title": "欽定四庫全書總目（武英殿刻本）"},
                             "volume": {"index": n, "cv_book": book_cv},
                             "snapshot": f"guji-workspace 96mid1ogzk-欽定四庫全書總目武英殿刻本 本地产物（{book}）"}}
    else:
        from ._cv import volume_of
        v = volume_of(book)
        if not (v.book_id and v.volume):
            return None
        d = _book_dict(book)
        bk = {"id": v.book_id, "title": d.get("book_title") or d.get("title") or book}
        if d.get("book_edition"):
            bk["edition"] = d["book_edition"]
        meta = {"defaults": {"book": bk, "volume": {"index": v.volume, "cv_book": book},
                             "snapshot": f"{v.book_id} 本地产物（{book}）"}}
    out_dir.mkdir(parents=True, exist_ok=True)
    g = out_dir / f"meta_{book}.json"
    g.write_text(json.dumps(meta, ensure_ascii=False) + "\n", encoding="utf-8")
    return g


def _book_dict(book: str) -> dict:
    """生效的册配置（册 yaml ∪ 基础配置），读不到给空。"""
    try:
        from ._cv import book_config_effective, book_yaml_path
        return book_config_effective(book_yaml_path(book), apply_override=False)
    except Exception:  # noqa: BLE001
        return {}


def dev_text_version(book_text: Path, text_id: str, chapter: str) -> str:
    """book-text origin/dev 上这一章的现行文本版本（index.json chapters[].text_version）；没有就停。"""
    from .swap import booktext as B
    src = Path(book_text).resolve()
    rel = B._bt_dir(src, text_id).relative_to(src).as_posix() + "/default"
    idx = _show_dev(src, f"{rel}/index.json") or {}
    for c in idx.get("chapters", []):
        if str(c.get("file")) == chapter or f"{c.get('n', 0):03d}" == chapter or str(c.get("file", "")).startswith(chapter + "."):
            if c.get("text_version"):
                return c["text_version"]
    if idx.get("text_version"):
        return idx["text_version"]
    raise SystemExit(f"✗ book-text dev {rel}/index.json 里 {chapter} 没有 text_version：不导出、不写 book-text")


def _products(ws: Path) -> Path:
    env = os.environ.get("GUJI_PRODUCTS_DIR")
    return Path(env).expanduser() if env else ws / "products"


def export_cmd(ws: Path, book: str, *, chapter: str, out: Path, text_version: str, meta: Path,
               prev_char: Path | None = None, only_pages: str | None = None) -> list[str]:
    """导出命令，参数同 cv ``republish.py from-pack``：本包导出器、char-cord、cv 格位口径、现行文本版本、meta、四庫拆页表。

    不走 ``guji export format <册> …``：cv ≥0.9.7 的 ``guji export`` 把册号后面全当 REMAINDER，-w／--out／--chapter 吃不到；
    那条命令也缺省只出 pages 格式、不出 char.json（MJ 11-27）。"""
    cmd = [sys.executable, "-m", "guji_manager.output.guji_format_export", "--products", str(_products(ws)), "--book", book,
           "--chapter", chapter, "--out", str(out), "--format", "char-cord", "--keys", "cv", "--text-version", text_version,
           "--meta", str(meta)]
    try:
        from ._cv import cv_repo
        split = cv_repo() / "doc/formats/samples/guji_page_v0.2/split_table_siku.json"
    except Exception:  # noqa: BLE001
        split = None
    if split is not None and split.exists():
        cmd += ["--split-table", str(split)]
    if prev_char is not None:
        cmd += ["--prev-char", str(prev_char)]
    if only_pages:
        cmd += ["--only-pages", only_pages]
    return cmd


EXPORT_MARK = "_export_status.json"


def mark_export(out: Path, status: str, **extra) -> None:
    """导出目录里的状态标记：``failed``（导出没成，保留文件便于查错）／``ok``（成功，带产物目录等）。swap 读它：见 failed 就拒。"""
    import datetime as _dt
    out.mkdir(parents=True, exist_ok=True)
    (out / EXPORT_MARK).write_text(json.dumps({"status": status, "at": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **extra},
                                              ensure_ascii=False), encoding="utf-8")


def export_mark_problem(export: Path) -> tuple[str, str] | None:
    """读导出目录的标记 → ("failed"|"none", 说明)；成功标记返回 None。没有标记的旧导出（_cycle 下的）只告警（返回 "none"），不拒。"""
    f = Path(export) / EXPORT_MARK
    if not f.exists():
        return "none", f"{export} 没有导出状态标记（旧导出），无法确认它是不是成功的那次"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return "failed", f"{f} 读不出，当作失败"
    if d.get("status") == "ok":
        return None
    return "failed", f"导出失败标记（{d.get('at')}，{d.get('why') or '导出没成'}）"


def refresh_export(ws: Path, book: str, *, chapter: str, book_text: Path, text_id: str, only_pages: str | None = None) -> Path:
    """本机产物 → 导出目录（每次现导，保证是当前 ★main 包）。出不来抛 SystemExit（别拿旧导出写文本）。

    文本版本与「保 u 连续」用的现行 char 都取 book-text origin/dev（后面计划、落文本也是对 dev）。"""
    from .swap import booktext as B
    out = export_dir(ws, book)
    if out.exists():                                   # 旧导出不留：导出失败时别让旧 char.json 混过检查
        import shutil
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    mark_export(out, "failed", why="导出开始、还没跑完（异常退出也留这条）")   # 先写失败标记：中途失败／被打断都不会被后面的 swap 当成功导出
    side = out.parent / "export-input"
    side.mkdir(parents=True, exist_ok=True)
    meta = export_meta(book, side)
    if meta is None:
        mark_export(out, "failed", why="没有导出用的 meta")
        raise SystemExit(f"✗ {book} 没有导出用的 meta：cv 无 meta_{book}.json，册配置也缺 book_id／volume；不写 book-text")
    src = Path(book_text).resolve()
    B._git(src, "fetch", "-q", "origin", B.DEV_REFSPEC)
    tv = dev_text_version(src, text_id, chapter)
    rel = B._bt_dir(src, text_id).relative_to(src).as_posix() + "/default"
    prev = _show_dev(src, f"{rel}/{chapter}.char.json")
    prev_f = None
    if prev:
        prev_f = side / f"{chapter}.char.json"
        prev_f.write_text(json.dumps(prev, ensure_ascii=False), encoding="utf-8")
    cmd = export_cmd(ws, book, chapter=chapter, out=out, text_version=tv, meta=meta, prev_char=prev_f, only_pages=only_pages)
    print("→ " + " ".join(cmd), file=sys.stderr)
    r = subprocess.run(cmd, env={**os.environ, "GUJI_WORKSPACE": str(ws), "PYTHONIOENCODING": "utf-8"}, timeout=EXPORT_TIMEOUT)
    if r.returncode or not (out / f"{chapter}.char.json").exists():
        why = f"退出 {r.returncode}" if r.returncode else f"退出 0 但没出 {chapter}.char.json"
        mark_export(out, "failed", why=f"导出失败（{why}）")
        raise SystemExit(f"✗ {book} 导出失败（{why}）：不写 book-text；导出目录 {out} 带失败标记留着查错，swap 会拒用")
    mark_export(out, "ok", products=str(_products(ws)), text_version=tv)
    return out


def _show_dev(src: Path, rel: str) -> dict | None:
    from .swap.booktext import _show
    return _show(src, "refs/remotes/origin/dev", rel)


def parse_pages(spec: str) -> set[int]:
    """``176``、``47,80``、``10-12`` → 页号集合（带「页:列」的项只取页号；要列见 :func:`parse_scope`）。"""
    return set(parse_scope(spec))


def parse_scope(spec: str) -> dict[int, set[int] | None]:
    """``--only-pages`` 的范围：``176``、``47,80``、``10-12`` 整页；``12:12``、``54:6``、``12:3-5`` 只这页这几列（GM2 12-04，脉经局部落钉）。
    → {页: None（整页）| {列,…}}；同一页既给整页又给列时按整页。"""
    out: dict[int, set[int] | None] = {}
    for t in (spec or "").replace("，", ",").replace("：", ":").split(","):
        t = t.strip()
        if not t:
            continue
        if ":" in t:
            pg, cs = t.split(":", 1)
            pg = int(pg)
            cols = _num_range(cs, t)
            if not cols:
                raise SystemExit(f"✗ --only-pages 列号不对：{t!r}")
            if pg not in out:
                out[pg] = set(cols)
            elif out[pg] is not None:
                out[pg] |= cols
            continue
        for pg in _num_range(t, t):
            out[pg] = None
    if not out:
        raise SystemExit(f"✗ --only-pages 没给页号：{spec!r}")
    return out


def _num_range(t: str, whole: str) -> set[int]:
    t = t.strip()
    try:
        if "-" in t[1:]:
            i = t.index("-", 1)
            return set(range(int(t[:i]), int(t[i + 1:]) + 1))
        return {int(t)}
    except ValueError:
        raise SystemExit(f"✗ --only-pages 看不懂：{whole!r}") from None


def _col_of(a: str) -> int | None:
    """格号 ``页:列:行[ab]`` 的列号。"""
    parts = str(a).split(":")
    try:
        return int(parts[1])
    except (IndexError, ValueError):
        return None


def _col_sort(keys, seen_order: list) -> list:
    """列号排序随 book-text 现行这页的先后（升序或降序）；None 放最后。"""
    nums = [k for k in seen_order if k is not None]
    desc = len(nums) > 1 and nums[0] > nums[-1]
    return sorted(keys, key=lambda c: (c is None, -(c or 0) if desc else (c or 0)))


def _merge_cols(kind: str, old_pg: dict | None, new_pg: dict | None, cols: set[int]) -> dict:
    """同一页按列拼：``cols`` 这几列（列框、格、记号）取包，其余列按 book-text 现行。"""
    base = copy.deepcopy(old_pg if old_pg is not None else {**new_pg, "columns": [], "cells": [], "marks": []})
    src = new_pg or {"columns": [], "cells": [], "marks": []}
    pick = lambda xs, f: [x for x in xs if f(x) in cols]
    drop = lambda xs, f: [x for x in xs if f(x) not in cols]
    if kind == "char":                       # char：pages[].columns[].cells[]，列是 {"col", "cells"}
        cs = drop(base.get("columns") or [], lambda c: c.get("col")) + copy.deepcopy(pick(src.get("columns") or [], lambda c: c.get("col")))
        ks = _col_sort({c.get("col") for c in cs}, [c.get("col") for c in base.get("columns") or []])
        base["columns"] = [c for k in ks for c in cs if c.get("col") == k]
        return base
    # cord：pages[].columns[]（列框）、cells[]（平铺，按格号认列）、marks[]（带 col）
    for k, f in (("columns", lambda c: c.get("col")), ("marks", lambda m: m.get("col"))):
        if base.get(k) is not None or src.get(k):
            xs = drop(base.get(k) or [], f) + copy.deepcopy(pick(src.get(k) or [], f))
            if k == "columns":
                ks = _col_sort({c.get("col") for c in xs}, [c.get("col") for c in base.get("columns") or []])
                xs = [c for kk in ks for c in xs if c.get("col") == kk]
            base[k] = xs
    by_col: dict = {}
    for x in base.get("cells") or []:
        if _col_of(x["a"]) not in cols:
            by_col.setdefault(_col_of(x["a"]), []).append(x)
    for x in src.get("cells") or []:
        if _col_of(x["a"]) in cols:
            by_col.setdefault(_col_of(x["a"]), []).append(copy.deepcopy(x))
    seen_order = list(dict.fromkeys(_col_of(x["a"]) for x in base.get("cells") or []))
    base["cells"] = [x for c in _col_sort(by_col, seen_order) for x in by_col[c]]
    return base


def cord_box_changes(export: Path, *, book_text: Path, text_id: str, chapter: str) -> int:
    """导出 cord 与 book-text dev 现行 cord 比，格框（cells[].box，按格号 a）变了的格数。
    只改框、字不变（钉子修切分）时计划的改字数是 0，没有这一项框就一直落不到 book-text（网站画的是 cord）。MJ 12-22。"""
    from .swap import booktext as B
    src = Path(book_text).resolve()
    rel = B._bt_dir(src, text_id).relative_to(src).as_posix() + "/default"
    old = _show_dev(src, f"{rel}/{chapter}.cord.json")
    new = B._load(Path(export) / f"{chapter}.cord.json")
    if not old or not new:
        return 0

    def boxes(doc):
        return {c.get("a"): c.get("box") for pg in doc.get("pages", []) for c in pg.get("cells", []) if c.get("a")}

    bo, bn = boxes(old), boxes(new)
    return sum(1 for a, b in bn.items() if a in bo and bo[a] != b)


def restrict_export(export: Path, *, book_text: Path, text_id: str, chapter: str,
                    pages: set[int] | dict[int, set[int] | None]) -> Path:
    """只落这几页／这几列（GM2 12-03 全唐文对齐 main 切分；12-04 加「页:列」，脉经局部落钉）：另出一份导出，
    范围外的页（char＋cord）、范围内页的范围外列换回 book-text dev 现行，这样计划和落文本（do_book）只看得到范围内的差异；
    范围外包与文本的一般差异（异体来回等）不跟着落。
    范围外旧 u 照留：从新包 ``u_retired`` 里拿掉；两边同一个 u 出现在不同格就停（包把格挪出了范围，不能只落一半）；
    包里还在、拼出来却没了的旧 u 也停（包把格挪进了范围外）。"""
    import shutil
    from .swap import booktext as B
    from .formats.guji_char_cord import dumps
    scope = {p: None for p in pages} if isinstance(pages, (set, frozenset, list, tuple)) else dict(pages)
    src = Path(book_text).resolve()
    rel = B._bt_dir(src, text_id).relative_to(src).as_posix() + "/default"
    out = export.parent / "export-only"
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(export, out)
    docs, olds, news = {}, {}, {}
    for kind in ("char", "cord"):
        old = _show_dev(src, f"{rel}/{chapter}.{kind}.json")
        new = B._load(export / f"{chapter}.{kind}.json")
        if not old or not new:
            raise SystemExit(f"✗ --only-pages：book-text dev 或导出里没有 {chapter}.{kind}.json")
        olds[kind], news[kind] = old, copy.deepcopy(new)
        have_new = {int(p["page"]): p for p in new["pages"]}
        have_old = {int(p["page"]): p for p in old["pages"]}
        miss = sorted(set(scope) - set(have_new) - set(have_old))
        if miss:
            raise SystemExit(f"✗ --only-pages：包和 book-text 都没有这些页：{miss}")
        keep = []
        for n in sorted(set(have_new) | set(have_old)):
            if n not in scope:
                if n in have_old:
                    keep.append(have_old[n])
            elif scope[n] is None:
                if n in have_new:
                    keep.append(have_new[n])
            else:
                keep.append(_merge_cols(kind, have_old.get(n), have_new.get(n), scope[n]))
        new["pages"] = keep
        docs[kind] = new
    ch = docs["char"]
    seen: dict[int, str] = {}
    for a, x in B._chars(ch):
        if "u" in x:
            u = int(x["u"])
            if u in seen:
                raise SystemExit(f"✗ --only-pages：u{u} 同时在 {seen[u]} 和 {a}（包把格挪出了范围），范围要把两边都带上")
            seen[u] = a
    in_new = {int(x["u"]): a for a, x in B._chars(news["char"]) if "u" in x}
    lost = sorted((u, a, in_new[u]) for a, x in B._chars(olds["char"]) if "u" in x
                  for u in [int(x["u"])] if u in in_new and u not in seen)
    if lost:
        u, a, b = lost[0]
        raise SystemExit(f"✗ --only-pages：u{u}（现行 {a}，包里挪到 {b}）拼完没了，共 {len(lost)} 个；范围要把两边都带上")
    if ch.get("u_retired"):
        ch["u_retired"] = [r for r in ch["u_retired"] if not (isinstance(r, dict) and "u" in r and int(r["u"]) in seen)]
        # 并进别格（into）而 into 这格不在拼出来的 char 里＝并格发生在范围外的页（书文那页保现行、不带）：这条退役记录也不带，否则升版检查「into 在本章找不到」
        # （12-25 三国志12 干跑：页 141 的 27557→27556，页 141 不在 47、48 页范围里）
        _drop = [r for r in ch["u_retired"] if isinstance(r, dict) and r.get("into") is not None and int(r["into"]) not in seen]
        if _drop:
            print(f"--only-pages：{len(_drop)} 条并格退役记录的目标格在范围外页，不带进这次落（u {', '.join(str(r['u']) for r in _drop[:8])}）", file=sys.stderr)
            ch["u_retired"] = [r for r in ch["u_retired"] if r not in _drop]
    if "u_max" in ch:
        ch["u_max"] = max(int(ch["u_max"]), max(seen, default=0))
    for kind, d in docs.items():
        (out / f"{chapter}.{kind}.json").write_text(dumps(d), encoding="utf-8", newline="\n")
    return out


def pending_in_scope(pending: dict[str, dict], pages: dict[int, set[int] | None] | None) -> dict[str, dict]:
    """``--only-pages`` 时只留范围内的待审格：范围外格不做首选字回填（回填会把别页 □ 填成首选字，超出这次要落的范围）。
    格号 ``页:列:格``；pages 为 None 不限。"""
    if not pages:
        return pending
    out = {}
    for a, v in pending.items():
        try:
            pg, col = int(str(a).split(":")[0]), int(str(a).split(":")[1])
        except (ValueError, IndexError):
            continue
        if pg in pages and (pages[pg] is None or col in pages[pg]):
            out[a] = v
    return out


def open_pending(store: P.ItemStore) -> dict[str, dict]:
    """条目 → ``fill_pending_blanks`` 要的 {格号: 带首选字信息的 doc}。"""
    return {r["cell"]: {**(r.get("doc") or {}), "cell": r["cell"], "src": r.get("src")} for r in store.items.values() if r["state"] == "open"}


def table_cells_in(chars) -> list[str]:
    """导出 char.json 里的表格格（col≥100000）格号。表格格暂不落书文（CV0 12-22：身份办法定之前，表格格只在验收链里用）。"""
    from .table_cols import cell_col, is_table_col
    out = []
    for a, *_ in chars:
        c = cell_col(a)
        if c is not None and is_table_col(c):
            out.append(a)
    return out


def text_plan(ws: Path, book: str, *, text_id: str, book_text: Path, pending: dict[str, dict], export: Path, human: dict | None = None,
              fill_pages: dict | None = None) -> dict:
    """只读计划：返回 {changes:[(格,现行字,包字,落字,类别)], counts, table}；不写 book-text。"""
    from .swap import booktext as B
    ch = B._chapter(book)
    src = Path(book_text).resolve()
    B._git(src, "fetch", "-q", "origin", B.DEV_REFSPEC)
    rel = B._bt_dir(src, text_id).relative_to(src).as_posix() + "/default"
    old = _show_dev(src, f"{rel}/{ch}.char.json")
    new = B._load(export / f"{ch}.char.json")
    if not old or not new:
        why = f"book-text dev 或导出里没有 {ch}.char.json"
        if not old and new:                  # 章号位数不对（WYG 汉书 12-07：册配置 volume_width=2，book-text 首次入库写成 001）
            from .swap import chapter_variants
            alt = [v for v in chapter_variants(ch) if v != ch and _show_dev(src, f"{rel}/{v}.char.json")]
            if alt:
                why += (f"；但 dev 上有 {alt[0]}.char.json：章号位数与册配置（volume_width）不一致，"
                        f"用 python -m guji_manager.ops.renumber 把 book-text 改成 {ch}，或改册配置")
        return {"status": "blocked", "why": why}
    from .formats.guji_char_cord import half_jz_lacuna_runs
    in_text = {a for a, _x in B._chars(old)}
    tbl = [a for a in table_cells_in(B._chars(new)) if a not in in_text]
    if tbl:      # 书文里没有的表格格不从这条路落：导出里有就拦，不静默落、不静默丢（表格走 ops.table_land）
        return {"status": "blocked", "why": f"导出里有表格格 {len(tbl)} 个（col≥100000，如 {tbl[:3]}）：表格格暂不落书文（只在验收链里用；表格另由 ops.table_land 落），"
                                            f"别把开了 table_chars 的包当 ★main 落文本"}
    from . import tables as _TB
    try:         # 书文已有的表格带进来再比（do_book 同）：不带会把整张表报成「包里没有」
        _TB.carry_char(old, new)
    except _TB.TableError as e:
        return {"status": "blocked", "why": str(e)}
    half = [(d, [k for k in ks if k not in pending]) for d, ks in half_jz_lacuna_runs(new)]
    half_out = [d for d, ks in half if ks]
    if half_out:     # 导出器只提示（GM4 12-03）；这里把关：整段阙文的单边夹注格必须在待审条目里、让人看图，否则是切坏格静默落
        return {"status": "blocked", "why": f"单边夹注整段阙文 {len(half_out)} 段不在待审条目里（多半是切分把整格切成半格，"
                                            f"请切分线改钉；确是有字没认出的先开待审条目）：{half_out[:5]}"}
    # 配格同 do_book（swap.cell_table）：新旧都带 u 就按 u 对，不再按格号自对自——
    # 史記 15:238（12-04）重切后页首多一空格位、格号整体 +1，按格号比把包字往下挪一格报成 15 格 machine_change
    # book-text 带 u、包有格没 u：不能按格号对，拦下（同 do_book 的 u_handoff）
    u_block, _g = B.u_handoff(old, copy.deepcopy(new), book)
    if u_block:
        return {"status": "blocked", "why": u_block}
    rows = B.cell_table_by_u(old, new)
    pair = "u"
    if rows is None:                         # 老册（无 u）：照旧按格号自对自
        rows = [{"old": a, "new": a, "kind": "同格"} for a, _ in B._chars(new)]
        pair = "格号"
    new_cord = B._load(export / f"{ch}.cord.json")
    new_c = copy.deepcopy(new)
    hum = human if human is not None else (B.load_human(book) or {})
    from .charnorm import load_norm, required_norm
    from .datastore.workcopy import data_dir
    try:
        _dd = data_dir(ws)
    except SystemExit:
        _dd = None
    # 12-28：该有的码位表读不到抛 NormMissing（不退字面比）；没有数据目录＝没有表可读才空
    extra = required_norm(_dd, book).map if _dd is not None else {}
    norm = load_norm(book, extra)
    same = norm.same
    edits = (_show_dev(src, f"{rel}/{ch}.char-edits.json") or {}).get("edits") or []
    prot_old, _pre = B.protected_cells(old, hum, edits, same)
    prot_new, _probs = B.human_ledger(rows, prot_old, new_c)      # 人裁／手改按对照表换到新格号（同 remap_in_repo）
    seats = B.blank_seat_cells(new_cord)
    from . import ai_hold as _AH
    # 逐格裁定（同 swap）：用户本人裁定、包字＝裁定字才改书文实字；读者票／AI／会员票只护现字不改字（CV0 12-24 保现字门）；
    # 书线已确认错字清单（GUJI_SWAP_FIX_LIST）为例外通道。读不到裁定＝不给 ai_hold（只认人裁保护），与原先一致
    hold_report: dict = {}
    try:
        ai_hold = B.load_ai_hold(text_id, book, old, report=hold_report)
    except B.StopListUnreadable:           # 停落名单读不出／格式坏：直接停，不当「读不到裁定」往下走（否则停落格被当成普通格，GM4 12-28）
        raise
    except (SystemExit, Exception):        # 没有中心库令牌／连不上
        ai_hold = None
    rulings_unread = ai_hold is None       # 读不到（含读到一半失败）≠ 这册没有裁定（后者读到空 dict，正常放行）
    from . import waive as _waive
    user_only = _waive.refuse_off("GUJI_SWAP_USER_ONLY", off=("0",))      # 保现字门关闭口已删（12-28）：恒 True，设成 0 报错
    fix_ok, _fx_notes, _fx_errs = B.load_fix_list(os.environ.get("GUJI_SWAP_FIX_LIST"), book, int(ch) if str(ch).isdigit() else 0, old, ws_id=text_id)
    if _fx_errs:
        return {"status": "blocked", "why": "；".join(_fx_errs)}
    chars = B.merge_chars(old, new_c, rows, set(pending), prot_new, same, seats, norm, ai_hold, _AH.block_new(text_id, book) or None,
                          hold_auto=hold_report.get("auto") or frozenset(),
                          nonuser=(hold_report.get("nonuser") or frozenset()) if user_only else None, fix_ok=fix_ok,
                          strict_blank=B.swap_keep_text(book, text_id),
                          unbacked_ai=hold_report.get("unbacked_ai") or None,
                          # 夹注 □ 只在有依据时才填（与 swap 同一条）；读不到裁定（ai_hold=None）时 backed_u 是空表＝从严，全留 □
                          backed_u=B._backed_u(old, ai_hold, hold_report.get("unbacked_ai")),
                          held_ruling=hold_report.get("stop_held_val") or {},
                          pair_hold=_AH.pair_holds(text_id, book) or None)
    _ol = set((hold_report.get("levels") or {})) | set(ai_hold or {}) | set(hold_report.get("stop_held") or {}) | set(hold_report.get("no_u_keys") or ())
    _ruled = {r["new"] for r in rows if r.get("new") and r.get("old") in _ol}
    filled = B.fill_pending_blanks(new_c, pending_in_scope(pending, fill_pages), prot_new, seats, norm,
                                   tops=B.pack_top_chars(ws, ch), same=same, ruled=_ruled | _nc_ruled(ws, ch, new_c))
    if filled:
        chars["pending_first_choice"] = filled
    old_of = {r["new"]: r["old"] for r in rows if r["new"] and r["old"]}
    changes = []
    for kind, lst in chars.items():
        if kind == "dup_new":
            continue
        for a, cur, nw, out in lst:
            if out != cur:
                changes.append((a, cur, nw, out, kind, old_of.get(a, "")))
    changes.sort(key=lambda x: [int(t) if t.isdigit() else t for t in B.re.split(r"(\d+)", x[0]) if t])
    f = ws / "reports" / book / "_land" / "text-plan.tsv"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("格\t现行字\t包字\t落字\t类别\tbook-text格\n" + "".join("\t".join("" if v is None else str(v) for v in c) + "\n" for c in changes), encoding="utf-8")
    counts: dict[str, int] = {}
    for c in changes:
        counts[c[4]] = counts.get(c[4], 0) + 1
    # 格号对不上（增删格、改号）：上面按格号自对自的计划看不出来，要走 swap 的格级对照表（do_book）。
    # 以前计划 0 格就不落，swap 撞 StaleBase 重跑时条目已是新包、land 判「没变」，文本就停在旧包（GM4 12-03 全唐文 030 b14）
    if pair == "u":
        structure = sum(1 for r in rows if r["kind"] != "同格")
    else:
        ok_, nk_ = {a for a, _ in B._chars(old)}, {a for a, _ in B._chars(new)}
        structure = len(ok_ ^ nk_)
    return {"status": "planned", "half_jz_pending": [d for d, _ in half], "changes": changes, "counts": counts, "table": str(f), "n": len(changes), "structure": structure,
            "pair": pair,
            "conflicts": [(a, nw, out) for a, _c, nw, out in chars.get("protected_conflict") or []],
            "rulings_unread": rulings_unread}


def text_apply(ws: Path, book: str, *, text_id: str, book_text: Path, pending: dict[str, dict], export: Path, note: str,
               fill_pages: dict | None = None, provenance: str | None = None) -> dict:
    """落文本：独立 worktree 里走 swap 的 ``do_book``（人裁最高、bump、local_check、推 dev；1.x 册开 PR）。"""
    from .swap import booktext as B
    src = Path(book_text).resolve()
    sp = (B._bt_dir(Path("."), text_id).as_posix().lstrip("./"),)
    wt = B._worktree(src, Path(str(src) + "-swap").resolve(), sparse=sp)
    out_dir = ws / "reports" / "_swap" / "book-text" / book
    r = B.do_book(wt, ws, book, text_id, export, note=note, push=True, pending=pending, out_dir=out_dir, fill_pages=fill_pages, provenance=provenance, source="land-text")
    return {k: v for k, v in r.items() if k not in ("char_detail", "left", "review")}
