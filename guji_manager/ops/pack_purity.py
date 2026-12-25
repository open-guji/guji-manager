"""产物纯净性：存包时记一笔，标 main 时拦（A32 精校步骤前移 A2/A3，2026-10-30 sheldon 定）。

为什么：册 007 的 r5、r6 都是混合产物——切分步是 0.5.12 的代码跑的、下游是 0.5.17，从中途步续跑时
沿用了 main 包的切分（`domain/CV/经验.md`）。close-check 1a 按「在跑它的那个版本下新鲜就行」
（用户 10-19 定）判，这种包照样算新鲜；读者在上面投了票，换回纯净产物时票要重落、单子多出两轮。
停在 v0.1 等网站读者的册，单子一挂就是几周，这类事要在**标 main（随后自动重出线上单）之前**拦住。

两样：

- **代码一致**（A2）：用存包时装的 cv（就是跑这份产物的 cv）按严格口径（`code_ok=False`）看每步每页，
  过期原因是「代码或版本变了」的页 = 这一步的产物不是这份代码跑的 = 混合。参数、人裁、共享输入变了不算
  （那是正常的过期，不是混版本），沿 DAG 传下来的「上游过期」也不重复计。
- **图源一致**（A3）：产物 `_source.json` 记的页表 rev 要等于册 yaml 的 `source_rev`；
  `_raw_index.json` 里每页原图的 sha 要等于该版页表里的 sha（页表按版本只增不改，见 `datastore/sources.py`）。
  册 yaml 没钉 `source_rev` 的只记「未钉」，不算不纯（新书冷启动时还没有页表版本可钉）。

结果写进产物包 manifest 的 `purity`；`pack promote` 见 `pure: false` 先照标，在 main 指针里记 `impure` 并提醒。
**暂不拦**（2026-10-30 实测）：册 007 近期两份全册重放包（A24，cv 0.5.32.dev14）切分步（border_detect…cell_shrink）
和 5-b rare_candidates 都是旧代码跑的产物、只重跑了定字层，严格口径下 134 页全「不纯」。这是现行「只重跑该重跑的」做法，
拦不拦、怎么分层（切分层钉住、定字层跟新）等用户定（A32 方案 A1）。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

#: 严格口径下「这一步自己的代码和产物对不上」的过期原因前缀（`Engine.stale_reason`）。cv ≥0.7.46 只改语料钉报「语料钉变了」，不在此列
CODE_REASONS = ("代码或版本变了", "代码或册配置变了")


def code_mixed(status: dict) -> dict[str, int]:
    """严格口径的 `Engine.status()` 结果 → {步: 代码对不上的页数}，没有就空。"""
    out: dict[str, int] = {}
    for sid, d in (status.get("steps") or {}).items():
        n = sum(1 for p in (d.get("pages") or {}).values()
                if p.get("status") == "stale" and not p.get("upstream_stale")
                and str(p.get("reason") or "").startswith(CODE_REASONS))
        if n:
            out[sid] = n
    return out


def _page_no(k) -> int | None:
    try:
        return int(str(k).lstrip("pP"))
    except ValueError:
        return None


def code_mixed_pages(status: dict) -> dict[str, list[int]]:
    """同 ``code_mixed``，但给页号：{步: [代码对不上的页]}（页单放行要按页分）。"""
    out: dict[str, list[int]] = {}
    for sid, d in (status.get("steps") or {}).items():
        pg = sorted(n for k, p in (d.get("pages") or {}).items()
                    if p.get("status") == "stale" and not p.get("upstream_stale")
                    and str(p.get("reason") or "").startswith(CODE_REASONS)
                    and (n := _page_no(k)) is not None)
        if pg:
            out[sid] = pg
    return out


def load_page_list(path: str | Path, book_name: str | None = None, vol: str | None = None) -> dict:
    """页单文件（TSV，表头「书 册 页 …」，如 ai-team domain/CV/A22/重跑前必补钉清单-1224/868漏字页-册页-定稿.tsv）
    → {file, sha256, pages: [本册的页]}。放宽「同一册不能混用新旧 cv 版本」只认这份文件里的页，不写死名单、
    交单时带文件和哈希（GUJI-868，用户 12-23 22:15 PST 答「只重认漏字页」）。
    ``book_name`` 给了只取该书的行（册号两种写法按数值认）；``vol`` 给了只取该册。"""
    import hashlib
    p = Path(path)
    raw = p.read_bytes()
    rows = [ln.rstrip("\n").split("\t") for ln in raw.decode("utf-8").splitlines() if ln.strip()]
    if not rows or rows[0][:3] != ["书", "册", "页"]:
        raise ValueError(f"页单 {p.name} 表头应以「书 册 页」开头，现在是 {rows[0][:3] if rows else '空'}")
    def _v(x: str) -> str:
        return str(int(x)) if x.strip().isdigit() else x.strip()
    pages = sorted({int(r[2]) for r in rows[1:]
                    if len(r) >= 3 and r[2].strip().isdigit()
                    and (book_name is None or r[0].strip() == book_name)
                    and (vol is None or _v(r[1]) == _v(str(vol)))})
    return {"file": p.name, "sha256": hashlib.sha256(raw).hexdigest(), "pages": pages}


def split_by_list(mixed_pages: dict[str, list[int]], allowed: set[int] | frozenset[int]) -> tuple[dict[str, int], dict[str, list[int]]]:
    """代码对不上的页按页单分：→ ({步: 名单外页数}, {步: [名单内页]})。名单外的仍算混版本（照旧拦）。"""
    outside: dict[str, int] = {}
    inside: dict[str, list[int]] = {}
    for sid, pgs in mixed_pages.items():
        out_n = sum(1 for g in pgs if g not in allowed)
        in_p = [g for g in pgs if g in allowed]
        if out_n:
            outside[sid] = out_n
        if in_p:
            inside[sid] = in_p
    return outside, inside


def page_versions(book_dir: Path, pages) -> dict[str, str]:
    """各页产物是哪版 cv 跑的：读 ``<册>/*/_manifest.jsonl`` 里该页各步行的 ``cv_version``，取定字步（char_decide／seed_admit）优先。
    → {页号: 版本}；读不到的页不写。"""
    want = {int(g) for g in pages}
    out: dict[str, str] = {}
    for step in ("char_decide", "seed_admit", "context_decide"):
        mp = Path(book_dir) / step / "_manifest.jsonl"
        if not mp.exists():
            continue
        for ln in mp.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            n = _page_no(r.get("key"))
            if n in want and r.get("cv_version") and str(n) not in out:
                out[str(n)] = str(r["cv_version"])
    return out


def _read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def source_check(book_dir: Path, yaml_rev: int | None, table: dict | None = None,
                 raw_name=None) -> dict:
    """图源一致。`book_dir` 是 `<products>/<册>`；`table` 是册 yaml 钉的那版页表（取不到给 None，只比 rev）；
    `raw_name(page) -> 文件名` 把页表的页号对到 `_raw_index.json` 的键（缺省 `<页>.png`，同 BookSpec.raw_pattern 缺省）。

    → {status: ok|unpinned|unknown|mismatch, yaml_rev, products_rev, bad_pages: [...]}"""
    mark = _read_json(Path(book_dir) / "_source.json") or {}
    prod_rev = mark.get("rev")
    out = {"yaml_rev": yaml_rev, "products_rev": prod_rev, "bad_pages": []}
    if yaml_rev is None:
        return {**out, "status": "unpinned"}
    if prod_rev is None:
        return {**out, "status": "unknown"}
    if int(prod_rev) != int(yaml_rev):
        return {**out, "status": "mismatch"}
    if table is not None:
        idx = _read_json(Path(book_dir) / "_raw_index.json") or {}
        name = raw_name or (lambda pg: f"{pg}.png")
        bad = []
        for row in table.get("pages", []):
            rec = idx.get(name(row["page"]))
            if rec is not None and rec.get("sha256") != row.get("sha256"):
                bad.append(row["page"])
        if bad:
            return {**out, "status": "mismatch", "bad_pages": bad[:50]}
    return {**out, "status": "ok"}


def verdict(mixed: dict[str, int], src: dict) -> bool:
    return not mixed and src.get("status") not in ("mismatch", "unknown")


def check(book_id: str, products_root: Path, src=None, page_list: dict | None = None) -> dict:
    """存包前的整册检查（只读）。要装着跑这份产物的 cv、本机有册 yaml 与数据目录；
    页表取不到（离线）就只比 rev。返回写进产物包 manifest 的 `purity`。

    ``page_list``（``load_page_list`` 的结果）：只有名单里的页允许与整册不是同一版 cv（GUJI-868 混版整册包）。
    名单内的页记进 ``purity.mixed_allowed``（文件名、哈希、页、各页版本），名单外照旧算混版本（``code_mixed``、会拦标 main）。"""
    from .._cv import core_cv_version as CV
    from .._cv import load_book
    from .._cv import Engine
    from .._cv import default_pipeline_id, load_pipeline

    book = load_book(book_id)
    eng = Engine(book, load_pipeline(default_pipeline_id(book)), log=lambda s: None)
    pages = book.resolve_pages("all")
    st = eng.status(pages=pages, code_ok=False)
    mixed = code_mixed(st)
    allowed_info = None
    if page_list and page_list.get("pages"):
        mixed, inside = split_by_list(code_mixed_pages(st), set(page_list["pages"]))
        if inside:
            allow_pgs = sorted({g for v in inside.values() for g in v})
            allowed_info = {"file": page_list.get("file"), "sha256": page_list.get("sha256"), "pages": allow_pgs,
                            "steps": {k: len(v) for k, v in inside.items()},
                            "versions": page_versions(Path(products_root) / book_id, allow_pgs)}

    table = None
    yaml_rev = getattr(book, "source_rev", None)
    mark = _read_json(Path(products_root) / book_id / "_source.json") or {}
    if yaml_rev is not None and mark.get("book_id") and mark.get("vol"):
        try:
            from .._cv import sources as S
            from .._cv import WorkerSource
            table = S.read_table(src or WorkerSource(), mark["book_id"], mark["vol"], int(yaml_rev))
        except Exception:  # noqa: BLE001 —— 取不到页表只比 rev
            table = None
    srcc = source_check(Path(products_root) / book_id, yaml_rev, table,
                        raw_name=lambda pg: book.raw_path(pg).name)
    out = {"pure": verdict(mixed, srcc), "code_mixed": mixed, "source": srcc,
           "pages": len(pages), "cv_version": CV.describe()[0],
           "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if allowed_info:
        out["mixed_allowed"] = allowed_info
    return out


from .._cv import describe_purity as describe  # noqa: E402,F401  —— 再导出：cli_products 标 main／存包打印用 PP.describe；实现在低层 datastore.packs（标 main 也要用，不能反向依赖 ops）
