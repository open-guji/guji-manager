"""人裁晚于该页定字产物、且没体现在包里的格（0.8.118，全上古文 001 的 107/133/160/170 页：#31336 只重放 49 页，其余页沿用 14:41Z 之前的定字产物）。

标 main／换包前逐页比：该页定字产物的时间（定字步 `_manifest.jsonl` 里该页最大 ts）与该页每格最新用户人裁的时间；
产物早于人裁、而且人裁没体现在包里（格不在包里、没放行，或字与人裁字不同）→ 拦，列页号；人裁字与包里字相同的只提示。
产物没记时间的页按内容比（没体现就报，不凭时间放行）。参考脚本：ai-team domain/CV/CV4/全上古文001人裁未生效-1223/stale_human.py。
只读，不写库、不写包。"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

TOL = 120.0                      # 秒：产物时间与人裁时间差在这以内当同时（打包重写时间的抖动）


def _ts(s) -> float | None:
    import datetime
    try:
        return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return None


def _same(a: str, b: str) -> bool:
    return unicodedata.normalize("NFC", str(a or "")) == unicodedata.normalize("NFC", str(b or ""))


def page_cells(root: Path | str, book: str) -> dict[int, dict]:
    """{页: {"ts": 定字产物时间（秒，没记＝None）, "cells": {格号: (字, 放行, 来路)}}}。读不出的页文件当没有格。"""
    from ..products_io import decide_pages, layer_strict
    out: dict[int, dict] = {}
    mts: dict[Path, dict[str, float]] = {}
    for f in decide_pages(root, book):
        m = re.match(r"p(\d+)", f.stem)
        if not m:
            continue
        mf = f.parent / "_manifest.jsonl"
        if f.parent not in mts:
            d: dict[str, float] = {}
            if mf.exists():
                for ln in mf.read_text(encoding="utf-8", errors="replace").splitlines():
                    try:
                        r = json.loads(ln)
                        t = r.get("ts")
                        if isinstance(t, (int, float)):
                            d[str(r["key"])] = max(d.get(str(r["key"]), 0.0), float(t))
                    except (ValueError, KeyError, TypeError):
                        continue
            mts[f.parent] = d
        cells: dict[str, tuple] = {}
        try:
            cols = layer_strict(json.loads(f.read_text(encoding="utf-8"))).get("columns") or []
            for c in cols:
                for ch in c.get("chars") or []:
                    cells[str(ch.get("id"))] = (ch.get("char"), bool(ch.get("admit")), ch.get("provenance"))
        except (OSError, ValueError, KeyError):
            pass
        out[int(m.group(1))] = {"ts": mts[f.parent].get(f.stem), "cells": cells}
    return out


def latest_human(rows: list[dict]) -> dict[str, dict]:
    """每格最新一条用户人裁（level=human、unit=cell、kind=confirm、有字）。"""
    best: dict[str, dict] = {}
    for r in rows:
        if r.get("level") != "human" or r.get("unit") != "cell" or r.get("kind") != "confirm":
            continue
        k, v = r.get("cell_key"), r.get("value")
        if not k or not v:
            continue
        if k not in best or str(r.get("ts") or "") >= str(best[k].get("ts") or ""):
            best[k] = r
    return best


def scan(root: Path | str, book: str, rows: list[dict], tol: float = TOL, pages: set[int] | None = None) -> dict:
    """→ {"blocked": [{页, 格, 人裁字, 包里字, 放行, 来路, 人裁时间, 依据}], "same": 件数, "pages": [被拦页], "no_ts_pages": [产物没记时间的页]}。
    ``pages`` 给了只看这些页（部分页单只管本单跑的页，其余页另报）。"""
    pc = page_cells(root, book)
    blocked: list[dict] = []
    same = 0
    no_ts: set[int] = set()
    for k, r in latest_human(rows).items():
        try:
            pg = int(k.split(":")[1])
        except (IndexError, ValueError):
            continue
        if pages is not None and pg not in pages:
            continue
        p = pc.get(pg)
        if p is None:
            continue                                     # 包里没有这一页的定字产物（别的检查管）
        t = _ts(r.get("ts"))
        pt = p["ts"]
        if pt is None:
            no_ts.add(pg)
            late = True                                  # 没记时间：按内容比
            basis = "产物没记时间，按内容比"
        else:
            late = t is not None and t > pt + tol
            basis = "人裁晚于产物"
        if not late:
            continue
        cell = p["cells"].get(k)
        ch, adm, prov = cell if cell else (None, False, None)
        if cell and adm and _same(ch, r.get("value")):
            same += 1
            continue
        blocked.append({"page": pg, "key": k, "human": r.get("value"), "pack": ch, "admit": adm, "provenance": prov,
                        "ts": r.get("ts"), "batch": r.get("batch"), "basis": basis})
    return {"blocked": blocked, "same": same, "pages": sorted({b["page"] for b in blocked}), "no_ts_pages": sorted(no_ts)}


def summary(res: dict, book: str = "<册>") -> str | None:
    pg = res.get("pages") or []
    if not pg:
        return None
    return (f"人裁晚于该页定字产物且没体现在包里 {len(res['blocked'])} 格、{len(pg)} 页（{'、'.join(map(str, pg[:12]))}{'…' if len(pg) > 12 else ''}）；"
            f"补跑：以此包为 base，--from char_decide --pages {','.join(map(str, pg))} 重交（人裁字与包里字相同的 {res.get('same', 0)} 格不拦）")


def local_rows(ws: str, book: str, branch: str = "main") -> list[dict] | None:
    """本机 decisions/<册>.jsonl（db pull 落的）；没有这个文件＝None（调用方记「没读到决定表」，不当通过也不拦）。"""
    from ..decisions_sync import _dirs, _read_lines, _safe_book
    root, _ = _dirs(Path("."), ws, branch)
    f = root / f"{_safe_book(book)}.jsonl"
    return _read_lines(f) if f.is_file() else None


def main(argv: list[str] | None = None) -> int:
    """python3 -m guji_manager.ops.stale_human <包根目录> <册> <decisions/<册>.jsonl> [容差秒]：只读，列被拦的格；退出码 1＝有被拦的页。"""
    import sys
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) < 3:
        print(main.__doc__)
        return 2
    rows = [json.loads(ln) for ln in Path(a[2]).read_text(encoding="utf-8").splitlines() if ln.strip()]
    res = scan(a[0], a[1], rows, float(a[3]) if len(a) > 3 else TOL)
    for b in res["blocked"]:
        print("p%04d" % b["page"], b["key"], "人裁" + str(b["human"]), "包" + str(b["pack"]), "放行" + str(b["admit"]), b["provenance"], b["ts"], b["batch"], b["basis"], sep="\t")
    print(f"册 {a[1]}：被拦 {len(res['blocked'])} 格 {len(res['pages'])} 页；字相同已放行 {res['same']} 格；产物没记时间的页 {len(res['no_ts_pages'])}", file=sys.stderr)
    return 1 if res["pages"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
