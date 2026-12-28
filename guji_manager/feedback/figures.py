"""图片格与插图块的人裁读出（GUJI-740，2026-10-24）：Step9 导出写 char `fig`、cord `marks.figure`、fig.json 用。

设计见 book-text `docs/design/2026-10-图片格与插图设计.md` §五，格式见 guji-format spec 09（guji-fig v0.1）。

两种图，两条来路：

| | 人怎么定 | 事件 | 落到哪 | 本模块 |
|---|---|---|---|---|
| **图片格**（一格是图形，不是字；另有「无法识别字」借同一条路，见 `figure_cells`） | 定字台／网站精校票 `choice=figure` | `confirm`，`payload.v="figure"`、`alt` | `crop_exclude` 进排除名单，理由 `figure`；Step7 照排除格处理（不进库、不出卡），`report/slots` 占位出 □ | `figure_cells` |
| **插图块**（占几列、半页、整页） | 控制台在页上画框 | `figure_region`（页级，一页一条，后到覆盖） | 不配消费者，不让产物过期 | `resolved_figure_regions` |

`figure_region` 的单位键 `figure:<册>:<页>`，payload：

    {"regions": [{"box": [x, y, w, h], "col": 3, "span": 4, "alt": "河圖", "fig": "p52-fig1"}, …]}

- `box`：canvas 像素（与 book-text cord 同一坐标），左上原点；
- `col`：图块右边第一列的列号（cv 物理列号，同格位 key 的「列」）；`span`：占几列（缺省 1）；
- `alt`：说明，可空（导出写「图形符号」）；`fig`：图 id，可空（导出按 `p<页>-fig<n>` 起）；
- 同一页再画一次就整页覆盖；`regions: []` 撤掉本页全部插图块。
"""
from __future__ import annotations

from pathlib import Path

from ..formats.guji_page_cv import UnkDesc   # 定义在 formats（分层低一层），这里只用

#: 人定是图时没写说明的，导出写这个（spec 09 §3.2）
DEFAULT_ALT = "图形符号"


class FigureLogUnreadable(RuntimeError):
    """名单里有图片格／认不出行而事件日志读不到：宁停不改。"""


def _tag_of(rec: dict, prefix: str) -> str:
    for tag in rec.get("evidence") or []:
        if isinstance(tag, str) and tag.startswith(prefix):
            return tag[len(prefix):]
    return ""


def _alt_of(rec: dict) -> str:
    return _tag_of(rec, "alt=")


def figure_cells(book: str, exclusions_path: str | Path | None = None, log=None, sha_of=None, text_char_of=None, skipped: list | None = None, unreadable: list | None = None, described: list | None = None, nonchar_confirmed=None, kept_for_review: list | None = None, u_out: dict | None = None, why_out: dict | None = None) -> dict[str, str]:
    """本册判成图片格或无法识别字的格 → 说明：`{裸 id（vol05:148:2:14）: alt}`（没写说明的是空串）。

    **无法识别字**（char v0.5 `unk`，2026-11-13）：人判「这是个字但认不出、Unicode 里也没有」，事件仍是 `confirm`、
    `payload.v="figure"`，另带 `payload.unk`（部件描述或 IDS，如「左王右旦」；没写取「无法识别」）。对 cv 它就是图片格
    （进排除名单理由 `figure`，不进库、不出卡，字位占住出 □），区别只在导出：值是 `UnkDesc`，导出写 `unk` 而不是 `fig`。

    「是不是图」以排除名单为准（Step7、`report/slots` 读的就是它，三处同口径）；说明取这一格最新一条
    `v=figure` 事件的 `alt`／`unk`（后来改过的以事件为准，后来改回图片格就不再是无法识别字），
    没有事件可读时取名单 evidence 里的 `alt=`／`unk=`。

    **读名单时护住真字（用户 12-28：认不出不改字）——只管导出这一路**：重放、换包走 cv 的 `load_exclusions`（Step7、report/slots），这里护不到，要改 cv 才能接同一个判断（GM4 12-28 查出，待 GM2／CV2 定）。导出读排除名单时，排除行进了名单也不能把真字换成 □：
    ① 这一格最后一条人裁是「定了字」（`confirm`＋真字 `shape`，晚于最后一条 figure 事件）→ 跳过，更晚的字人裁压过旧排除行；
    ② ``text_char_of(key)`` 给出书文现字是真字、而这一格是「无法识别字」且**用户没写部件描述**（`UnkDesc` 是默认「无法识别」，即答认不出）→ 跳过，字留着；用户写了部件描述（如「左王右旦」）是本人明确作答、最新人裁，照用户的导，不护书文代用字，格 key 记进 ``described`` 供书线看（GM4 12-28 定）。
    ③ **宁停不改**：「无法识别字」格给了 ``text_char_of`` 却读不出书文现字（抛错、或按 u 找不到现格）→ 同样跳过（保留包里原字，不当图／无字），格 key 记进 ``unreadable``，换包时单列让人核。
    ④ **真非字（图片格，不带认不出）书文却是真字**（MJ 12-28，脉经 1:18:9:20a「頭」：非本人会员答非字、对图是字、排除行还在）：只有「最后一条 figure 事件是用户本人的票」且 ``nonchar_confirmed(key)``（新包同格也判不是字）为真，才照非字走；否则留字、记进 ``kept_for_review``（报数、挂待审）。没给 ``nonchar_confirmed`` 就当没确认。口径与「清理第三步过期开关」的删格规则（两边一致才删）同一套：判非字要两边一致。
    跳过的格 key 追加进 ``skipped``（调用方报数，不静默）。``u_out`` 给了就填 {key: 事件锚上的 u}、``why_out`` 填 {跳过的 key: later_char／text_char／unreadable／nonchar_kept}，
    给 `feedback/exclusion_lift.py` 现算 cv 的排除失效名单用（重放、换包也护真字，CV0 2049）。"""
    from .._cv import default_path, load_exclusions
    pre = f"{book}:"
    ex = load_exclusions(str(exclusions_path) if exclusions_path else default_path())
    if sha_of is not None:      # 页图换过的规则行不再排除；人裁行照旧（exclusion_page.partition）
        from ..exclusion_page import effective_rows
        keep = {id(r) for r in effective_rows(ex.values(), sha_of)}
        ex = {k: r for k, r in ex.items() if id(r) in keep}
    out: dict[str, str] = {}
    for k, r in ex.items():
        if k.startswith(pre) and r.get("reason") == "figure":
            unk = _tag_of(r, "unk=")
            out[k] = UnkDesc(unk) if unk else _alt_of(r)
    if not out:
        return out
    from .._cv import EventLog, iter_events_readonly, replay_key
    from .levels import FIGURE_VS, UNK_DEFAULT_DESC, counts_as_pin, unk_of
    try:
        evs = sorted(iter_events_readonly(log or EventLog()), key=replay_key)
    except FileNotFoundError as _e:
        # 排除名单里这册有「图片格／认不出」行，行就是从事件来的：事件日志读不到是「该有却读不到」，不能当没有事件照导
        # （会把书文真字导成 □，GM4 2090）；这册名单里没有这类行时上面已经返回，确实没有事件的新书不受影响。
        raise FigureLogUnreadable(f"{book}：排除名单里有 {len(out)} 条图片格／认不出行，但读不到事件日志（{_e}）：停下，不导成 □") from _e
    later_char: dict[str, bool] = {}
    u_of: dict[str, int] = {}          # 事件锚上的 u：名单里的格号是进名单当时的，换过包的册要按 u 找书文现格（GM4 12-28）
    for e in evs:
        if e.kind != "confirm" or e.target.key not in out or not counts_as_pin(e):
            continue
        p = e.payload or {}
        if p.get("v") == "confirm" and p.get("shape") and _real_shape(p.get("shape")):
            later_char[e.target.key] = True              # 之后若再来 figure 事件会改回 False
            continue
        _a = getattr(e.target, "anchor", None) or {}
        _u = _a.get("u") if isinstance(_a, dict) else getattr(_a, "u", None)
        if _u is not None:
            u_of[e.target.key] = int(_u)
        if p.get("v") in FIGURE_VS:
            later_char[e.target.key] = False
            if unk_of(p):
                out[e.target.key] = UnkDesc(unk_of(p))
            elif p.get("alt"):
                out[e.target.key] = str(p["alt"])
            elif isinstance(out[e.target.key], UnkDesc):
                out[e.target.key] = ""                          # 后来改回图片格：不再是无法识别字
    drop = {k for k, v in later_char.items() if v}
    why: dict[str, str] = {k: "later_char" for k in drop}
    if u_out is not None:
        u_out.update(u_of)
    own_fig = {}                         # key → 最后一条 figure 事件是不是用户本人的票
    for e in evs:
        if e.kind == "confirm" and e.target.key in out and (e.payload or {}).get("v") in FIGURE_VS:
            own_fig[e.target.key] = _is_own(e)
    if text_char_of is not None:
        for k, v in out.items():
            if not isinstance(v, UnkDesc) and k not in drop:           # 真非字票：书文是真字时要两边一致才照非字走
                try:
                    ch0 = text_char_of(k, u_of.get(k))
                except Exception:  # noqa: BLE001
                    ch0 = None
                if ch0 and _real_shape(ch0) and not (own_fig.get(k) and nonchar_confirmed is not None and nonchar_confirmed(k)):
                    drop.add(k)
                    why.setdefault(k, "nonchar_kept")
                    if kept_for_review is not None:
                        kept_for_review.append(k)
                continue
            if isinstance(v, UnkDesc):
                if str(v).strip() not in ("", UNK_DEFAULT_DESC):          # 用户写了部件描述：本人明确作答，照导，列给书线看
                    if described is not None:
                        described.append(k)
                    continue
                try:
                    ch = text_char_of(k, u_of.get(k))
                except Exception:  # noqa: BLE001
                    ch = None
                    _bad = True
                else:
                    _bad = ch is None
                if _bad:                                   # 读不出书文现字：宁停不改，保留原字，单列
                    drop.add(k)
                    why.setdefault(k, "unreadable")
                    if unreadable is not None:
                        unreadable.append(k)
                elif ch and _real_shape(ch):
                    drop.add(k)
                    why.setdefault(k, "text_char")
    for k in sorted(drop):
        if why_out is not None:
            why_out[k] = why.get(k, "text_char")
        out.pop(k, None)
        if skipped is not None:
            skipped.append(k)
    return out


def book_text_reader(book: str, no_prev_char: bool = False):
    """书文现行字读口 → ``(text_char_of, 读不出的异常或 None)``：给 `figure_cells` 的 ``text_char_of``（导出与排除失效名单共用，同一个判断）。
    读不到（异常）→ 返回的闭包一律抛该异常（宁停不改）；书文现行 char 确认没有（首次出册）→ 返回 ""；书有身份账只按 u 找，没 u 当读不出。"""
    cur: dict = {}
    cur_u: dict = {}
    u_by_a: dict = {}
    err = None
    if no_prev_char:        # --no-prev-char 不许绕过保护：这册已有书文（或读不出有没有）就拒绝（GM4 2085，不留能绕过检查的口子）
        try:
            from ..uid.booktext import load_raw
            _have = load_raw(book)
        except Exception as _e:  # noqa: BLE001
            raise SystemExit(f"✗ {book}：--no-prev-char 要先确认书文里没有这册，现在读不出（{type(_e).__name__}）：拒绝，保护不能关") from _e
        if _have:
            raise SystemExit(f"✗ {book}：书文里已有这册，--no-prev-char 会关掉「认不出而书文是真字不导成 □」的保护：拒绝（首次出册才可用）")
        return (lambda k, u=None: ""), None
    try:
        from ..uid.booktext import load_raw
        got = load_raw(book)
        if got:
            cells = [c for pg in got[0].get("pages") or [] for col in pg.get("columns") or [] for c in col.get("cells") or []]
            cur = {c["a"]: c.get("c") or "" for c in cells}
            cur_u = {c["u"]: c.get("c") or "" for c in cells if c.get("u") is not None}
            u_by_a = {c["a"]: c["u"] for c in cells if c.get("u") is not None}
    except Exception as e:  # noqa: BLE001
        err = e

    def tc(k, u=None):
        if err is not None:
            raise err
        if not cur:
            return ""
        if cur_u:
            return cur_u.get(u) if u is not None else None
        return cur.get(k.split(":", 1)[1])
    tc.chars, tc.u_by_a = cur, u_by_a      # 按格号查现字／u（排除失效名单对「非图片格」的排除行用）
    return tc, err


def _is_own(e) -> bool:
    """事件是不是用户本人的票（payload.by／提交人在登记的本人账号里；与 decision_ai_gap.human_tier 同口径）。"""
    from ..decision_ai_gap import ANON_ALLOW, human_tier
    p = e.payload or {}
    row = {"submitted_by": p.get("by") or "", "level": "human", "extra": {"_ev": {"p": p, "actor": getattr(e, "actor", "user")}}, "batch": getattr(e, "batch", "")}
    return human_tier(row) == "本人" or row["submitted_by"] in ANON_ALLOW


def _real_shape(ch) -> bool:
    """真字：不是 □〓▣○ 等占位符、不是空白（与 consumers._is_real_char 同口径）。"""
    from ..real_char import is_real_char
    return is_real_char(ch, circle_is_placeholder=True)


def region_key(book: str, page: int) -> str:
    return f"figure:{book}:{page}"


def resolved_figure_regions(book: str, log=None) -> dict[int, list[dict]]:
    """本册各页的插图块：`{页: [{box, col, span, alt, fig?}, …]}`。每页取最新一条 `figure_region`。"""
    from .._cv import EventLog, iter_events_readonly, replay_key
    from .levels import counts_as_pin
    try:
        evs = sorted(iter_events_readonly(log or EventLog()), key=replay_key)
    except FileNotFoundError:
        return {}
    pre = f"figure:{book}:"
    last: dict[int, list[dict]] = {}
    for e in evs:
        if e.kind != "figure_region" or not e.target.key.startswith(pre) or not counts_as_pin(e):
            continue
        tail = e.target.key[len(pre):]
        if not tail.isdigit():
            continue
        regs = []
        for r in (e.payload or {}).get("regions") or []:
            box = r.get("box")
            if not (isinstance(box, list) and len(box) == 4 and isinstance(r.get("col"), int)):
                raise ValueError(f"{e.id}：插图块要有 box=[x,y,w,h] 与整数 col，收到 {r}")
            regs.append({"box": [float(v) if not float(v).is_integer() else int(v) for v in box],
                         "col": int(r["col"]), "span": int(r.get("span") or 1), "alt": str(r.get("alt") or ""),
                         **({"fig": str(r["fig"])} if r.get("fig") else {})})
        last[int(tail)] = sorted(regs, key=lambda r: r["col"])
    return {pg: regs for pg, regs in sorted(last.items()) if regs}


# ───────────────────────── 控制台画框（GUJI-737 收尾，2026-10-24） ─────────────────────────
# 控制台「插图块」卡：人在页图上拖框，后端按本页各列的横向范围算出 `col`／`span`，校验后写一条 `figure_region`。
# 坐标一律是 canvas 像素（左上原点，同 book-text cord）；cv 产物是右上原点，这里换算（`formats.guji_page.tr_bbox_to_xywh`）。

#: 框盖住一列宽度的多少算「占了这一列」
COL_COVER = 0.5


def page_columns(store, book: str, page: int) -> tuple[int, int, list[dict]]:
    """本页尺寸与各列横向范围：`(W, H, [{col, x, w}, …])`，列按 `col` 升序。

    范围取 Step4 `cell_shrink` 该列各格字框的并（换成左上原点）；没有字框的列不列（插图页常见，`col` 由人填）。
    尺寸取 Step1 `border_detect`（与导出 `guji_page_cv` 同源）；缺产物抛 `ProductMissing`。"""
    from .._cv import page_key
    from .._cv import ProductMissing
    from ..formats.guji_page import tr_bbox_to_xywh
    key = page_key(page)
    bd = store.read_raw(book, "border_detect", key)
    if bd is None:
        raise ProductMissing(f"{book} 第 {page} 页没有 border_detect 产物")
    b = bd["borders"]
    W, H = int(b["width"]), int(b["height"])
    ci = store.read_raw(book, "cell_shrink", key) or {}
    cols = []
    for c in (ci.get("char_index") or {}).get("columns") or []:
        boxes = [tr_bbox_to_xywh(ch["bbox_page"], W) for ch in c.get("chars") or []
                 if ch.get("bbox_page") is not None and ch.get("cell_type") != "empty"]
        if not boxes or not isinstance(c.get("col"), int):
            continue
        x0 = min(bx[0] for bx in boxes)
        x1 = max(bx[0] + bx[2] for bx in boxes)
        cols.append({"col": int(c["col"]), "x": x0, "w": x1 - x0})
    return W, H, sorted(cols, key=lambda c: c["col"])


def columns_for_box(columns: list[dict], box: list) -> tuple[int, int] | None:
    """框占了哪几列：盖住某列宽度 ≥ `COL_COVER` 的算占。返回 `(最小列号, 列数)`；一列都没占 → None。
    占的列号不连续（中间夹着没被盖住的列）→ ValueError（插图块按整列替换，不能跳列）。"""
    x, _, w, _ = (float(v) for v in box)
    hit = []
    for c in columns:
        ov = min(x + w, c["x"] + c["w"]) - max(x, c["x"])
        if c["w"] > 0 and ov / c["w"] >= COL_COVER:
            hit.append(c["col"])
    if not hit:
        return None
    hit.sort()
    if hit != list(range(hit[0], hit[0] + len(hit))):
        raise ValueError(f"框占的列不连续：{hit}")
    return hit[0], len(hit)


def normalize_regions(regions: list[dict], columns: list[dict], W: int, H: int) -> list[dict]:
    """控制台交来的一页插图块 → `figure_region` payload 的 `regions`（同 `resolved_figure_regions` 的形状）。

    - `box` 四个数、宽高为正，裁到页内（取整）；
    - 没给 `col` 就按框算（`columns_for_box`），算不出（这几列没字框）就报错让人填；给了 `col` 没给 `span`，从这列数到框盖住的最左一列，算不出取 1；
    - `alt` 去空白、限 60 字（同网站精校卡）；`fig` 只许 `[a-z0-9][a-z0-9-]*`；
    - 同页两块占的列不许重叠（导出会拒）。"""
    import itertools
    import re
    out = []
    for i, r in enumerate(regions, 1):
        box = r.get("box")
        if not (isinstance(box, list) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box)):
            raise ValueError(f"第 {i} 块：box 要是 [x, y, w, h]")
        x, y, w, h = (float(v) for v in box)
        x0, y0 = max(0, round(x)), max(0, round(y))
        x1, y1 = min(W, round(x + w)), min(H, round(y + h))
        if x1 - x0 < 4 or y1 - y0 < 4:
            raise ValueError(f"第 {i} 块：框太小或在页外")
        nb = [x0, y0, x1 - x0, y1 - y0]
        col, span = r.get("col"), r.get("span")
        auto = columns_for_box(columns, nb)
        if col in (None, ""):
            if auto is None:
                raise ValueError(f"第 {i} 块：这几列没有字框，算不出占哪几列，请填列号和列数")
            col, span = auto
        elif span in (None, ""):          # 手填了列号：从这一列数到框盖住的最左一列
            lo = int(col)
            span = auto[0] + auto[1] - lo if auto is not None and auto[0] <= lo < auto[0] + auto[1] else 1
        col, span = int(col), int(span)
        if col < 1 or span < 1:
            raise ValueError(f"第 {i} 块：列号、列数要是正整数")
        alt = str(r.get("alt") or "").strip()
        if len(alt) > 60:
            raise ValueError(f"第 {i} 块：说明超过 60 字")
        fig = str(r.get("fig") or "").strip()
        if fig and not re.fullmatch(r"[a-z0-9][a-z0-9-]*", fig):
            raise ValueError(f"第 {i} 块：图 id 只许小写字母、数字和连字符：{fig!r}")
        out.append({"box": nb, "col": col, "span": span, "alt": alt, **({"fig": fig} if fig else {})})
    out.sort(key=lambda r: r["col"])
    for a, b in itertools.pairwise(out):
        if b["col"] < a["col"] + a["span"]:
            raise ValueError(f"两块插图占的列重叠：列 {a['col']}–{a['col'] + a['span'] - 1} 与列 {b['col']} 起")
    return out
