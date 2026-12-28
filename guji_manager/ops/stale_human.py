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


def pack_record(root: Path | str, book: str) -> dict:
    """存包时记进 page_check 的紧凑快照：{decide_ts: {页: 产物时间}, human_cells: {格: 字}（包里放行且来路 human 的格）}。
    存包之后才写的人裁，标 main／换包／交单时拿这份跟当下的决定表现查（`live`），不靠存包那刻的结论。"""
    pc = page_cells(root, book)
    dts = {str(pg): p["ts"] for pg, p in pc.items() if p["ts"] is not None}
    hc = {k: v[0] for p in pc.values() for k, v in p["cells"].items() if v[1] and v[2] == "human" and v[0]}
    return {"decide_ts": dts, "human_cells": hc}


def live(page_check: dict | None, rows: list[dict] | None, tol: float = TOL, pages: set[int] | None = None) -> dict:
    """用当下的决定表行 `rows` 对存包时记的快照再核一遍：→ {"status": ok|stale|unchecked, "pages": [...], "cells": n, "msg": str}。
    晚于该页产物的每格最新用户人裁：包里该格是放行的 human 且字相同才算体现，否则算没体现（保守：字相同但来路不是 human 也报）。
    旧包没有快照、或没读到决定表（rows 为 None）→ unchecked（明说没查，不当通过）。"""
    snap = (page_check or {}).get("snapshot")
    if page_check is None or snap is None:
        return {"status": "unchecked", "pages": [], "cells": 0, "msg": "旧包没记定字产物时间和人裁快照，没法核人裁新旧"}
    if rows is None:
        return {"status": "unchecked", "pages": [], "cells": 0, "msg": "没读到决定表，人裁新旧没查"}
    dts, hc = snap.get("decide_ts") or {}, snap.get("human_cells") or {}
    bad: list[tuple] = []
    for k, r in latest_human(rows).items():
        try:
            pg = int(k.split(":")[1])
        except (IndexError, ValueError):
            continue
        if pages is not None and pg not in pages:
            continue
        pt = dts.get(str(pg))
        t = _ts(r.get("ts"))
        late = True if pt is None else (t is not None and t > pt + tol)
        if not late:
            continue
        if _same(hc.get(k), r.get("value")):
            continue
        bad.append((pg, k, r.get("value")))
    pg = sorted({b[0] for b in bad})
    if not pg:
        return {"status": "ok", "pages": [], "cells": 0, "msg": ""}
    return {"status": "stale", "pages": pg, "cells": len(bad),
            "msg": f"人裁晚于定字产物且没体现 {len(bad)} 格、{len(pg)} 页（{'、'.join(map(str, pg[:12]))}{'…' if len(pg) > 12 else ''}）；"
                   f"以此包为 base，--from char_decide --pages {','.join(map(str, pg[:30]))} 重交"}


def central_rows(ws: str, book: str) -> list[dict] | None:
    """当下中心库该册的用户人裁行（按册、level=human，按序号翻页）；读不到返回 None。
    册名写法不止一种（01、001、1：补记行、网站票和包里的写法可能不同，12-23 殿本 01:88:6:6b 的「務」补记在「001」下），
    每种写法各取一遍合并（按册＋序号分段，量小），键首段统一成调用方给的册名。"""
    try:
        from ..decisions_client import DecisionsClient
        c = DecisionsClient()
        from ..volkey import spellings
        from ..reader_vote import reader_confirmed
        names = spellings(book)
        out: list[dict] = []
        seen: set = set()
        for nm in names:
            seq = 0
            for lv in ("human", "reader"):
                seq = 0
                while True:
                    rows, seq, more = c.rows_page(ws, since_seq=seq, level=lv, book=nm)
                    for r in rows:
                        if lv == "reader" and not reader_confirmed(r):
                            continue
                        ck = str(r.get("cell_key") or "")
                        if ":" in ck and _vol_norm(ck.split(":", 1)[0]) == _vol_norm(book):
                            r = dict(r, cell_key=book + ck[ck.index(":"):])
                        if r.get("id") is None or r.get("id") not in seen:
                            seen.add(r.get("id"))
                            out.append(r)
                    if not more:
                        break
        return out
    except Exception:  # noqa: BLE001
        return None


def main_block(books, *, what: str, load, ws: str, pages: set[int] | None = None) -> None:
    """换包／落书文前：现行 main 包存包时的快照对当下决定表再核一遍；人裁晚于产物且没体现就停（--waive allow_stale_human=<理由> --ticket <号> 放行）。
    ``load(册)``＝现行 main 包的 manifest（取不到返回 None），``ws``＝工作区名（都由调用方给：这个模块不 import datastore，免得拉进 import 环）。
    pages＝页单换包的范围：范围外页的人裁新旧不拦（后汉书 29:126 被 12、110、129 页误拦，GM2 12-26）。
    没查成（旧包没快照、读不到决定表）只打印「没查」，不当通过也不拦（旧 main 包都没快照，拦了没法换包）。"""
    import os
    import sys
    from .. import waive as _waive
    if _waive.on("allow_stale_human"):
        return
    bad = []
    for b in books:
        try:
            man = load(b)
        except BaseException:  # noqa: BLE001
            continue
        res = live((man or {}).get("page_check"), central_rows(ws, b), pages=pages)
        if res["status"] == "stale":
            bad.append(f"{b}：{res['msg']}")
        elif res["status"] == "unchecked":
            print(f"⚠ {what}：{b} 人裁新旧没查（{res['msg']}）", file=sys.stderr)
    if bad:
        print(f"✗ {what}：现行 main 包里有用户人裁晚于定字产物、没体现——" + "；".join(bad) +
              "。补跑后再换；确要继续：--waive allow_stale_human=<理由> --ticket <号>", file=sys.stderr)
        raise SystemExit(3)


def _vol_norm(x: str) -> str:
    from ..volkey import number_key
    return number_key(x)


def local_rows(ws: str, book: str, branch: str = "main") -> list[dict] | None:
    """本机 decisions/ 下属于该册的人裁行（db pull 落的）；一个文件都没有＝None（调用方记「没读到决定表」，不当通过也不拦）。

    册名按数值认：01、001、1 是同一册（补记行、网站票的册名写法和包里不一定一样，只读 `<册>.jsonl`
    会漏掉整批，12-23 殿本 01:88:6:6b 被误报「人裁總」就是补记的「務」在 001.jsonl 里）。键首段统一成调用方给的册名。"""
    from ..decisions_sync import _dirs, _read_lines, _safe_book
    root, _ = _dirs(Path("."), ws, branch)
    want = _vol_norm(book)
    files = [f for f in sorted(root.glob("*.jsonl")) if _vol_norm(f.stem) == want]
    exact = root / f"{_safe_book(book)}.jsonl"
    if exact.is_file() and exact not in files:
        files.append(exact)
    if not files:
        return None
    rows: list[dict] = []
    for f in files:
        for r in _read_lines(f):
            ck = str(r.get("cell_key") or "")
            if ":" in ck and _vol_norm(ck.split(":", 1)[0]) == want:
                r = dict(r, cell_key=book + ck[ck.index(":"):])
            rows.append(r)
    return rows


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
