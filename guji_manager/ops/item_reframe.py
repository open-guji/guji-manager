"""待审条目补框（CV0 12-23）：给开着的条目加顶层 `box`（按 u 取现行切分的框，`review.item_frame`）。

    python -m guji_manager.ops.item_reframe -w <工作区> --book 1 --pages 11 [--apply] [--only-alt] [--out 报告目录]

缺省只列计划（干跑）。范围由 `--pages`（页号列表／区间）和 `--only-alt`（只页状态戳带 @alt 的页，即两套切分）定。
**不动**：已有同样 box 的、没有 u 的、已关／已裁／已撤下的条目；不改 state、u、候选、卡号、doc。
**已投过**：该 u 在中心库 text_decision 里有任何票（读者／人裁）的条目只列出、不写（GM4 12-23：还有 web_inbox 未收票、暂停的匿名票、三史待换包后落的票，
这些本脚本读不到，所以真重发前由 GM4 停一趟收单，并给出这些名单经 `--skip-u 文件` 排除）。
写：追加一版（`op=reframe`，ver+1），`ItemStore.save()`，只推这一册的条目文件（`db sync --only`）；读回同册文件核 box。
找不到框的（u 不在现行账、本机没这页产物）列进报告 `_miss.tsv`，不带框、不猜。"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def _pages(s: str | None) -> set[int] | None:
    if not s:
        return None
    out: set[int] = set()
    for part in s.split(","):
        a, _, b = part.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return out


def plan(store, book: str, pages: set[int] | None, only_alt: bool, skip_u: set[int], voted_u: set[int], frame_of=None, fix_existing: bool = False):
    """→ (写入清单 [(条目, box)], 已有同框数, 缺框清单, 被排除清单 [(条目, 原因)])。纯函数，不写任何东西。"""
    from ..review import item_frame as F
    frame_of = frame_of or F.frame_of_u
    todo, same, miss, skip = [], 0, [], []
    memo: dict = {}
    for r in (store.by_state("open", "resolved") if fix_existing else store.by_state("open")):
        if fix_existing and not r.get("box"):
            continue                                   # 只纠已带框的（框来自旧包等）；没带框的走补框，已有票的照旧不动
        u = r.get("u")
        m = re.match(r"^(-?\d+):", str(r.get("cell") or ""))
        if not m or (pages is not None and int(m.group(1)) not in pages):
            continue
        if not isinstance(u, int) or isinstance(u, bool):
            miss.append((r, "条目没有 u"))
            continue
        ms: list = []
        box = frame_of(book, u, memo, miss=ms)
        if box is None:
            miss.append((r, ms[0] if ms else "取不到框"))
            continue
        if only_alt and not F.has_alt(box.get("cells_sha")):
            continue
        if fix_existing:
            voted_u = ()                               # 纠正已写的框不涉及票：状态、u、候选都不动
        if u in skip_u:
            skip.append((r, "名单排除（收单方给的未收票／暂停票／待换包后落）"))
            continue
        if u in voted_u:
            skip.append((r, "该 u 已有票"))
            continue
        if r.get("box") == box:
            same += 1
            continue
        todo.append((r, box))
    return todo, same, miss, skip


def plan_restamp(store, book: str, frame_of=None, pages: set[int] | None = None):
    """补页状态戳（GM2 12-25）：开着、顶层 page_sha 为空的条目，按 u 取现行切分的框，戳＝框的 cells_sha。
    条目已有 box 而 box.cells_sha 与现行不同（框是旧切分的）→ 不补，列进 stale（不猜）；没 u／取不到框 → miss。
    → (写入清单 [(条目, box, sha)], 缺框清单, 旧框清单)。纯函数，不写任何东西。不碰 state、u、候选、卡号。"""
    from ..review import item_frame as F
    frame_of = frame_of or F.frame_of_u
    todo, miss, stale = [], [], []
    memo: dict = {}
    for r in store.by_state("open"):
        if r.get("page_sha"):
            continue
        m = re.match(r"^(-?\d+):", str(r.get("cell") or ""))
        if not m or (pages is not None and int(m.group(1)) not in pages):
            continue
        u = r.get("u")
        if not isinstance(u, int) or isinstance(u, bool):
            miss.append((r, "条目没有 u"))
            continue
        ms: list = []
        box = frame_of(book, u, memo, miss=ms)
        from ..web_sha import valid_page_sha
        cs = valid_page_sha(box.get("cells_sha")) if box is not None else None
        if box is None or not cs:
            why_m = ms[0] if ms else ("页状态戳不合规（未通过白名单校验）" if box is not None and box.get("cells_sha") else "取不到框／页状态戳")
            miss.append((r, why_m))
            continue
        old = (r.get("box") or {}).get("cells_sha") or (r.get("doc") or {}).get("page_sha")
        if old and old != cs:
            stale.append((r, f"条目的戳 {str(old)[:12]}… 与现行 {cs[:12]}… 不同（开卡后换过切分），不补"))
            continue
        todo.append((r, {**box, "cells_sha": cs}, cs))
    return todo, miss, stale


def plan_restamp_stale(store, ledger_lines: list[dict], pages: set[int] | None = None, srcs=("promote", "advance")):
    """换旧戳（MJ 12-28）：开着、戳不是该页现行账行的条目，在**同时满足**下列条件时把戳换成现行账行的（只换戳，不动框、格号、u、候选、状态、票）：
    ① 条目旧戳在该页账里找得到那一行（原样或网页写法 web_sha 相等，非 view 行）；② 现行行的 src 在 ``srcs`` 里（只动正常补格／前进，
    uidsync 等别的来由不动）；③ u 在现行行里，且现行格号＝条目格号（卡已挪到 u 现在的格）；④ 这个 u 在旧行、现行行里都有框且 IoU≥0.5。
    任一条读不出或不满足就不换，列进 skip（带原因）。→ (写入清单 [(条目, 新戳)], skip [(条目, 原因)])。纯函数，不写任何东西。"""
    from ..land_stop import _col_map, _col_shift_ok, _iou, _row_cell
    from ..web_sha import web_sha
    from ..review.pending_items import norm_cell
    by_pg: dict[int, list[dict]] = {}
    for d in ledger_lines or []:
        if isinstance(d, dict) and d.get("kind") == "uid_ledger" and d.get("page") is not None and not d.get("view"):
            by_pg.setdefault(int(d["page"]), []).append(d)
    todo, skip = [], []
    for r in store.by_state("open"):
        old_sha = r.get("page_sha") or (r.get("box") or {}).get("cells_sha") or (r.get("doc") or {}).get("page_sha")
        m = re.match(r"^(-?\d+):", str(r.get("cell") or ""))
        if not old_sha or not m or (pages is not None and int(m.group(1)) not in pages):
            continue
        rows = by_pg.get(int(m.group(1))) or []
        cur = next((d for d in reversed(rows) if d.get("cells_sha")), None)
        if cur is None:
            skip.append((r, "账里这一页没有现行行"))
            continue
        new = web_sha(cur["cells_sha"])
        if old_sha in (cur["cells_sha"], new):
            continue                                    # 已是现行戳
        old = next((d for d in reversed(rows) if old_sha in (d.get("cells_sha"), web_sha(d.get("cells_sha")))), None)
        if old is None:
            skip.append((r, f"旧戳 {str(old_sha)[:12]}… 账里找不到"))
            continue
        if cur.get("src") not in srcs:
            skip.append((r, f"现行行来由 {cur.get('src')}（{cur.get('by')}），不在 {','.join(srcs)}"))
            continue
        u = r.get("u")
        if not isinstance(u, int) or isinstance(u, bool):
            skip.append((r, "条目没有 u"))
            continue
        o, c = _row_cell(old, u), _row_cell(cur, u)
        if o is None or c is None:
            skip.append((r, f"u{u} 在{'旧行' if o is None else '现行行'}里没有"))
            continue
        if norm_cell(c[0]) != norm_cell(r["cell"]):
            skip.append((r, f"卡格 {r['cell']}≠u 现行格 {norm_cell(c[0])}（先挪卡）"))
            continue
        if not o[1] or not c[1]:
            skip.append((r, "账里没记框"))
            continue
        iou = _iou(o[1], c[1])
        if iou < 0.5:
            skip.append((r, f"框对不上（IoU {iou:.3f}）"))
            continue
        # 同「补格后格号后移」放行条件（GM2 12-28 复核）：旧行到现行之间每一行都是正常来由，本列和邻列 u 集合不变或只多新插入的 u（有 u 丢了＝串位，不换）
        _ri = rows.index(old) if old in rows else None
        _rc = rows.index(cur) if cur in rows else None
        if _ri is None or _rc is None or _ri >= _rc or any(str(d.get("src") or "") not in srcs for d in rows[_ri + 1:_rc + 1]):
            skip.append((r, "旧行到现行之间有非 promote／advance 的账行"))
            continue
        try:
            _col = int(str(c[0]).split(":")[-2])
        except (ValueError, IndexError):
            skip.append((r, "现格列号读不出"))
            continue
        _bad = next((why for cc in (_col - 1, _col, _col + 1) if _col_map(old, cc) != _col_map(cur, cc)
                     for ok, why in [_col_shift_ok(rows, old, cur, u, u, cc)] if not ok), None)
        if _bad:
            skip.append((r, f"本列或邻列 u 变了（{_bad}）"))
            continue
        todo.append((r, new))
    return todo, skip


def voted_us(conn, ws: str, vol: str, us: list[int]) -> set[int]:
    """中心库 text_decision 里这册这些 u 有票的（按册＋u，分段查）。"""
    out: set[int] = set()
    us = sorted(set(us))
    for i in range(0, len(us), 50):
        part = us[i:i + 50]
        from ..volkey import spellings              # 册名写法不一（01／001）的旧行也算这册（12-28）
        _bk = spellings(vol)
        rows = conn.execute(f"SELECT DISTINCT u FROM text_decision WHERE ws=? AND book IN ({','.join('?' * len(_bk))}) AND unit='cell' "
                            f"AND u IN ({','.join('?' * len(part))})", (ws, *_bk, *part)).fetchall()
        out |= {int(r[0]) for r in rows if r[0] is not None}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("-w", "--workspace", required=True)
    ap.add_argument("--book", required=True, help="册号（身份账名、条目章号），如 1")
    ap.add_argument("--pages", default=None)
    ap.add_argument("--only-alt", action="store_true")
    ap.add_argument("--skip-u", default=None, help="每行一个 u 的文件：收单方给的排除名单")
    ap.add_argument("--cells", default=None, help="只补这些格（逗号分隔，页:列:格）")
    ap.add_argument("--limit", type=int, default=0, help="最多写几条（试写用，0＝不限）")
    ap.add_argument("--fix-existing", action="store_true", help="只纠已带框的条目（开着或已裁；框来自旧包／旧口径）：与现行产物重算的框不同就换，不管有没有票")
    ap.add_argument("--restamp", action="store_true", help="补页状态戳：开着且顶层 page_sha 为空的条目，按 u 取现行框，戳＝cells_sha；条目旧戳与现行不同的不补（列 _stale.tsv）。不看有没有票（只加戳，不动状态、u、候选）")
    ap.add_argument("--restamp-stale", action="store_true", help="换旧戳：开着、戳不是该页现行账行的条目，旧行能找到、现行行是 promote/advance、u 格号＝卡格、框 IoU≥0.5 才换成现行戳（只动戳；MJ 12-28）")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--no-pull", action="store_true")
    ap.add_argument("--out", default=None)
    ap.add_argument("--by", default="GM2")
    a = ap.parse_args(argv)
    import os
    ws = Path(a.workspace).resolve()
    os.environ["GUJI_WORKSPACE"] = str(ws)
    from .. import land
    from ..review import pending_items as P
    from ..datastore.connect import connect
    from .._cv import data_root
    data = Path(data_root(ws) or ws)
    from ..online_lists import ident
    text_id = ident(a.book, str(ws))[0] or P.text_id_of_ws(ws)
    rel = str(P.items_path(data, text_id, a.book).relative_to(data))
    # 按 u 取框要这册的字格身份账（feedback/uid/<册>.jsonl）：一起拉（只读，不推）
    if not a.no_pull and land.db_only(ws, "pull", [rel, f"feedback/uid/{a.book}.jsonl"], force=True) != 0:
        print("✗ 拉条目文件失败，不继续", file=sys.stderr)
        return 1
    store = P.ItemStore.open(data, text_id, a.book)
    skip_u = {int(x) for x in Path(a.skip_u).read_text().split()} if a.skip_u else set()
    pages = _pages(a.pages)
    cand = [r["u"] for r in store.by_state("open") if isinstance(r.get("u"), int)]
    conn = connect()
    if a.restamp_stale:
        return _restamp_stale_main(a, ws, data, store, rel, text_id, pages, P, land)
    if a.restamp:
        return _restamp_main(a, ws, data, store, rel, text_id, pages, P, land)
    voted = voted_us(conn, _ws_name(ws), a.book, cand)
    todo, same, miss, skip = plan(store, a.book, pages, a.only_alt, skip_u, voted, fix_existing=a.fix_existing)
    if a.cells:
        want = {P.norm_cell(x) for x in a.cells.split(",")}
        todo = [(r, b) for r, b in todo if r["cell"] in want]
    if a.limit:
        todo = todo[:a.limit]
    print(f"{text_id}/{a.book}：开着的条目 {len(store.by_state('open'))}，要补框 {len(todo)}，已有同框 {same}，缺框 {len(miss)}，已投/排除 {len(skip)}")
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "_miss.tsv").write_text("".join(f"{r['id']}\t{r['cell']}\tu{r.get('u')}\t{why}\n" for r, why in miss), encoding="utf-8")
        (out / "_skip.tsv").write_text("".join(f"{r['id']}\t{r['cell']}\tu{r.get('u')}\t{why}\n" for r, why in skip), encoding="utf-8")
        (out / "_todo.tsv").write_text("".join(f"{r['id']}\t{r['cell']}\tu{r.get('u')}\t{json.dumps(b, ensure_ascii=False)}\n" for r, b in todo), encoding="utf-8")
    if not a.apply:
        print("（只列计划；--apply 才写）")
        return 0
    if not todo:
        return 0
    import shutil
    bak = Path(a.out or ".") / f"备份-{a.book}.items.jsonl"
    bak.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(store.path, bak)
    for r, box in todo:
        store.put(r, op="reframe", by=a.by, why="补框（按 u，现行切分）", box=box)
    n = store.save()
    print(f"写了 {n} 行，备份 {bak}")
    if land.db_only(ws, "sync", [rel]) != 0:
        print("✗ 推条目文件失败（已写本机，下次先补推）", file=sys.stderr)
        return 1
    central = _central_ok(conn, _ws_name(ws), a.book, todo)
    print(f"读回中心库：{central}/{len(todo)} 条 box 一致")
    back = P.ItemStore.open(data, text_id, a.book)
    ok = sum(1 for r, box in todo if (back.items.get(r["id"]) or {}).get("box") == box)
    print(f"读回本机：{ok}/{len(todo)} 条 box 一致")
    return 0 if ok == len(todo) and central == len(todo) else 1


def _restamp_main(a, ws, data, store, rel, text_id, pages, P, land) -> int:
    todo, miss, stale = plan_restamp(store, a.book, pages=pages)
    if a.cells:
        want = {P.norm_cell(x) for x in a.cells.split(",")}
        todo = [t for t in todo if t[0]["cell"] in want]
    if a.limit:
        todo = todo[:a.limit]
    print(f"{text_id}/{a.book}：开着 {len(store.by_state('open'))}，要补戳 {len(todo)}，缺框 {len(miss)}，旧戳与现行不同 {len(stale)}")
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "_miss.tsv").write_text("".join(f"{r['id']}\t{r['cell']}\tu{r.get('u')}\t{why}\n" for r, why in miss), encoding="utf-8")
        (out / "_stale.tsv").write_text("".join(f"{r['id']}\t{r['cell']}\tu{r.get('u')}\t{why}\n" for r, why in stale), encoding="utf-8")
        (out / "_todo.tsv").write_text("".join(f"{r['id']}\t{r['cell']}\tu{r.get('u')}\t{sha}\n" for r, box, sha in todo), encoding="utf-8")
    if not a.apply:
        print("（只列计划；--apply 才写）")
        return 0
    if not todo:
        return 0
    import shutil
    bak = Path(a.out or ".") / f"备份-{a.book}.items.jsonl"
    bak.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(store.path, bak)
    for r, box, sha in todo:
        extra = {"page_sha": sha, "doc": {**(r.get("doc") or {}), "page_sha": sha}}
        if not r.get("box"):
            extra["box"] = box
        store.put(r, op="restamp", by=a.by, why="补页状态戳（按 u，现行切分；GM2 12-25）", **extra)
    n = store.save()
    print(f"写了 {n} 行，备份 {bak}")
    if land.db_only(ws, "sync", [rel]) != 0:
        print("✗ 推条目文件失败（已写本机，下次先补推）", file=sys.stderr)
        return 1
    back = P.ItemStore.open(data, text_id, a.book)
    ok = sum(1 for r, box, sha in todo if (back.items.get(r["id"]) or {}).get("page_sha") == sha)
    print(f"读回本机：{ok}/{len(todo)} 条戳一致")
    return 0 if ok == len(todo) else 1


def _restamp_stale_main(a, ws, data, store, rel, text_id, pages, P, land) -> int:
    lp = data / "feedback" / "uid" / f"{a.book}.jsonl"
    lines = [json.loads(x) for x in lp.read_text(encoding="utf-8").splitlines() if x.strip()] if lp.exists() else []
    if not lines:
        print(f"✗ 读不到身份账 {lp}，不继续", file=sys.stderr)
        return 1
    todo, skip = plan_restamp_stale(store, lines, pages=pages)
    if a.cells:
        want = {P.norm_cell(x) for x in a.cells.split(",")}
        todo = [t for t in todo if t[0]["cell"] in want]
    if a.limit:
        todo = todo[:a.limit]
    print(f"{text_id}/{a.book}：开着 {len(store.by_state('open'))}，要换戳 {len(todo)}，不换 {len(skip)}")
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "_skip.tsv").write_text("".join(f"{r['id']}\t{r['cell']}\tu{r.get('u')}\t{why}\n" for r, why in skip), encoding="utf-8")
        (out / "_todo.tsv").write_text("".join(f"{r['id']}\t{r['cell']}\tu{r.get('u')}\t{r.get('page_sha') or (r.get('box') or {}).get('cells_sha')}\t{sha}\n" for r, sha in todo), encoding="utf-8")
    if not a.apply or not todo:
        if not a.apply:
            print("（只列计划；--apply 才写）")
        return 0
    import shutil
    bak = Path(a.out or ".") / f"备份-{a.book}.items.jsonl"
    bak.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(store.path, bak)
    for r, sha in todo:
        extra = {"page_sha": sha, "doc": {**(r.get("doc") or {}), "page_sha": sha}}
        if r.get("box"):
            extra["box"] = {**r["box"], "cells_sha": sha}
        store.put(r, op="restamp", by=a.by, why="换旧戳（补格挪号后，按现行账行；MJ 12-28）", **extra)
    n = store.save()
    print(f"写了 {n} 行，备份 {bak}")
    if land.db_only(ws, "sync", [rel]) != 0:
        print("✗ 推条目文件失败（已写本机，下次先补推）", file=sys.stderr)
        return 1
    back = P.ItemStore.open(data, text_id, a.book)
    ok = sum(1 for r, sha in todo if (back.items.get(r["id"]) or {}).get("page_sha") == sha)
    print(f"读回本机：{ok}/{len(todo)} 条戳一致")
    return 0 if ok == len(todo) else 1


def _central_ok(conn, ws: str, vol: str, todo) -> int:
    """中心库 pending_live 里这些条目的最后一版 box 与写入的一致的条数（每次 50 个 id，D1 变量数有限）。"""
    want = {r["id"]: box for r, box in todo}
    ids = sorted(want)
    n = 0
    for i in range(0, len(ids), 50):
        part = ids[i:i + 50]
        rows = conn.execute(f"SELECT item_id, raw FROM pending_live WHERE ws=? AND vol=? AND item_id IN ({','.join('?' * len(part))})", (ws, vol, *part)).fetchall()
        for iid, raw in rows:
            try:
                n += json.loads(raw).get("box") == want[iid]
            except (TypeError, ValueError):
                pass
    return n


def _ws_name(ws: Path) -> str:
    import yaml
    try:
        return str((yaml.safe_load((ws / "workspace.yaml").read_text(encoding="utf-8")) or {}).get("id") or ws.name)
    except Exception:  # noqa: BLE001
        return ws.name


if __name__ == "__main__":
    raise SystemExit(main())
