# -*- coding: utf-8 -*-
"""Step9-9.0 进度复查：一个页范围内，每页还挂着哪些待办。

用户 2026-09-20：「在第九步做一个总进度复查——检查页范围内还有哪些待办（即使还有待办，
也允许执行 9.1 或 9.2）」。所以这不是闸，是**看板**：只报数、给深链，不拦 9.1/9.2。

每页七个数，来源各不相同，别混：

| 列 | 意思 | 从哪来 |
|---|---|---|
| `stale` | 这一页有几步产物过期/缺失/失败（含人裁失效） | `Engine.status`（指纹 + `invalidated`） |
| `review_new` | **Step7 待人裁**：未放行、没裁过、不在名单 | `seed_admit` 产物 × 事件日志 |
| `review_decided` | **已裁未放行**：人裁过了，机器没采信（库里没这个字形/字与库形不符） | 同上 |
| `cut` | 切线待裁的格位（多候选、没人裁过） | `review/cards.cut_pending` |
| `defect` | 排除名单上但是字的格（seg_defect/damaged，文本出阙文） | `report/slots` |
| `excluded` | 排除名单上的非字格 | 同上 |
| `cols_bad` | Step3 没解出来 / 没过闸的列（版心除外） | `cells` 产物 |
| `rebind` | **人裁待重核**：重切后切开/合并/找不到、或补不出锚的人裁位（不再采信，等人重看） | `feedback/bindings.py`（总览/15） |

`review_new` **必须与定字裁决台的出卡数逐 id 相等**——两边都从「未放行 ∧ 未裁过」算。
2026-09-20 之前只有一个 `review`（= 未放行），把已裁未放行的 42 格和真待裁的 31 格加成
73 报给人，裁决台却只给 31 张卡，人以为剩 42 件事无处可做（总览/13 §一·3）。

`stale` 非零意味着下面几列的数是**旧产物**算的——先重跑再信数。
"""
from __future__ import annotations

from .._cv import load_book
from .._cv import Engine
from .._cv import default_pipeline_id, load_pipeline
from .._cv import page_key
from .._cv import ProductStore
from .._cv import CELLS_KIND, cells_step, page_slots
from ..products_io import active_step, exists_decide

COLS = ("stale", "review_new", "review_decided", "cut", "defect", "excluded", "cols_bad", "rebind", "cols_cut_nonbody")
TODO = tuple(k for k in COLS if k not in ("excluded", "review_decided", "cols_cut_nonbody"))
"""「无待办」看这几列：非字是已了结的账，已裁未放行是人做完了等机器的账，都不是要人做的事。
`cols_cut_nonbody`（切字兜底判成非正文而整列拒收的列：版心／split／页边）单列计数、**暂不进待办**：第一步（layout）判的版心是版式如此，
兜底判的（`col_kind_src=cut`）才可能把正文列判成版心／劈成 split 半列而整列丢字（汉书 13:24/26/32），看板以前把它们和真版心一起藏在「坏列」之外。
先看各书的量再定要不要进待办（四层守恒监控 P0-3）。"""


def is_cut_nonbody(error: str | None) -> bool:
    """列拒因是「第一步没判出类型，切字兜底判定本列位是…，非正文」（`column_geometry.col_kind_guess` 兜底，`col_kind_src=cut`）。
    第一步判的版心拒因是「Step1 判定本列位是版心」，不算。"""
    e = error or ""
    return "non_body_column" in e and "没判出类型" in e


def page_progress(book: str, pages: list[int], store: ProductStore | None = None) -> dict:
    """→ `{"book", "pages": [{"page", 七个数, "stale_steps": [...]}], "totals": {...}}`。"""
    from ..review.cards import cut_pending
    from .._cv import decided_view

    st = store or ProductStore()
    bk = load_book(book)
    eng = Engine(bk, load_pipeline(default_pipeline_id(bk)), store=st, log=lambda s: None)
    status = eng.status(pages=pages)
    stale_steps: dict[int, list[str]] = {pg: [] for pg in pages}
    from ..ops.decide_gate_check import DETECT_ONLY_STEPS
    for sid, d in status["steps"].items():
        if sid in DETECT_ONLY_STEPS:      # 只检测的出口 gate 没跑不算过期（cv decide_gate，11-28）
            continue
        for pg, row in d["pages"].items():
            if row["status"] != "fresh":
                stale_steps[int(pg)].append(f"{sid}:{row['status']}")
    cut = cut_pending(book, pages, st)
    cut_by_page: dict[int, int] = {}
    for (pg, _col, _slot) in cut:
        cut_by_page[pg] = cut_by_page.get(pg, 0) + 1
    decided, stale = decided_view(book)
    # 名单上人给过字、但那条裁决已失效（overview#403 缺口 A）：定字台把它放回来出卡（`cards`），
    # 这里同口径记进待人裁，`review_new` 才与出卡数逐 id 相等。
    requeued = {k for k, v in stale.items() if (v.get("verdict") or {}).get("shape")}
    rebind_by_page = _rebind_pending(book, pages, st)

    step3 = cells_step(book)
    rows = []
    totals = {k: 0 for k in COLS}
    for pg in pages:
        row = {"page": pg, "stale": len(stale_steps[pg]), "stale_steps": stale_steps[pg],
               "review_new": 0, "review_decided": 0, "cut": cut_by_page.get(pg, 0),
               "defect": 0, "excluded": 0, "cols_bad": 0, "rebind": rebind_by_page.get(pg, 0), "cols_cut_nonbody": 0}
        cells = st.read(book, step3, page_key(pg), CELLS_KIND)
        if cells is not None:
            # 版心（筒子页第 10 列）被闸按 `non_body_column` 拒掉、半文半表页册配置点名的表格列（`table_column`，
            # cv GUJI-772）都是版式如此，不是待办。
            row["cols_bad"] = sum(1 for c in cells.columns
                                  if not c.ok and "non_body_column" not in (c.error or "")
                                  and "table_column" not in (c.error or ""))
            row["cols_cut_nonbody"] = sum(1 for c in cells.columns if not c.ok and is_cut_nonbody(c.error))
        if exists_decide(st, book, page_key(pg)) and cells is not None:
            try:
                for s in page_slots(st, book, pg, []):
                    if s.kind == "blank":
                        continue
                    if (s.excluded or s.defect) and s.id in requeued and not s.char:
                        row["review_new"] += 1
                    elif s.excluded:
                        row["excluded"] += 1
                    elif s.defect:
                        row["defect"] += 1
                    elif not s.admit:
                        row["review_decided" if s.id in decided else "review_new"] += 1
            except Exception as e:  # noqa: BLE001 —— 一页读坏不拖垮整张看板
                row["stale_steps"].append(f"slots:{type(e).__name__}")
                row["stale"] += 1
        else:
            row["stale_steps"].append(f"{active_step()}:missing" if cells is not None else f"{step3}:missing")
            row["stale"] = len(row["stale_steps"])
        for k in COLS:
            totals[k] += row[k]
        rows.append(row)
    return {"book": book, "pages": rows, "totals": totals,
            "n_pages": len(pages), "n_clean": sum(1 for r in rows if not any(r[k] for k in TODO))}


def _rebind_pending(book: str, pages: list[int], store) -> dict[int, int]:
    """每页「人裁待重核」位数：取每个字位最后一条裁决的绑定状态，不采信的计入。
    绑定表按页缓存、Step3 或裁决变了才重算（`feedback/bindings.py`）；算不出来就当 0，不拖垮看板。"""
    try:
        from .._cv import book_bindings, bindings_usable as usable
        rows = book_bindings(book, store=store, pages=pages)
    except Exception:
        return {}
    latest: dict[str, dict] = {}
    for r in sorted(rows.values(), key=lambda r: r["ts"]):
        latest[r["key"]] = r
    try:
        from .._cv import stale_human_marks
        stale = stale_human_marks(book)
    except Exception:
        stale = {}
    out: dict[int, int] = {}
    for r in latest.values():
        cut = stale.get(r["key"])
        if cut and r["ts"].replace("-", "").replace(":", "")[:len(cut)] <= cut:
            continue          # 已手工撤销（作废表 / 库内 human_stale）：不算待办，这一格已回到自动流程
        if usable(r) is None:
            pg = int(r["key"].split(":")[1])
            out[pg] = out.get(pg, 0) + 1
    return out


def format_table(doc: dict) -> str:
    head = f"{'页':>4} {'过期':>4} {'待裁':>4} {'已裁':>4} {'切线':>4} {'阙文':>4} {'非字':>4} {'坏列':>4} {'重核':>4}  说明"
    lines = [head]
    for r in doc["pages"]:
        if not any(r[k] for k in TODO):
            continue
        note = " ".join(r["stale_steps"][:3]) + ("…" if len(r["stale_steps"]) > 3 else "")
        lines.append(f"{r['page']:>4} {r['stale']:>4} {r['review_new']:>4} {r['review_decided']:>4} "
                     f"{r['cut']:>4} {r['defect']:>4} {r['excluded']:>4} {r['cols_bad']:>4} {r['rebind']:>4}  {note}")
    t = doc["totals"]
    lines.append(f"合计 {doc['n_pages']} 页，{doc['n_clean']} 页无待办；过期 {t['stale']} · "
                 f"Step7 待人裁 {t['review_new']} · 已裁未放行 {t['review_decided']} · 切线 {t['cut']} · "
                 f"阙文 {t['defect']} · 非字 {t['excluded']} · 坏列 {t['cols_bad']} · 人裁待重核 {t['rebind']}"
                 + (f" · 兜底拒列 {t['cols_cut_nonbody']}（切字兜底判版心／split 而整列没切，不算待办，看图核）" if t.get("cols_cut_nonbody") else ""))
    return "\n".join(lines)
