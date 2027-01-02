"""开书体检：自动探测目录页／表页／校官职名短列页，建议册 `page_kinds`（只读；`--write` 才改本机册 yaml）。

背景（Book 12-08）：二十四史约 10 部文渊阁写本，首跑后都要手工数卷首目录页、表页的页范围再重切；
cv v0.10.36 已有逐页判据（`detectors/special_page.py`，CV1 12-04，汉书 694 页银标上定的阈值），
本模块把它接进开书体检（1e/1f），出**建议的 `page_kinds`** 与待看图清单。**不进任何 Step、不进指纹、不改产物。**

每页三种信号，合成一类：

- `table`：版框内长横线 ≥3 条（cv 判据）。再加一条本模块的护栏：版面列数 ≥5。书衣（封面）的粗外框会被当成长横线，
  但只有 1–2 列（晋书册 01 p1、p99 实测），没有这条护栏会被误判成表页。
- `toc`（卷首目录页，建议写进 `page_kinds.roster`）：每个列带都有墨、但没几列墨到底、墨尾均值 <70% 列高（cv 判据）。
  同样要求列数 ≥5。**殿本职名页（每列字一直排到版框底）不是这一类**，抓不到，见 ai-team CV1 12-07 复核。
- `short`（校官职名／卷题短列页，也写进 `page_kinds.roster`，但**必须看图**）：页闸 `border_detect_gate` 因「探出列数远少于版式列数」（≤70%）
  拒收（`reject: column_count`）、页上有墨、又不是表页或目录页。晋书册 01 的 p2、p100 手工声明的就是这类。

- `spread`（双叶横拼页，建议写进 `page_kinds.cover`，GUJI-792 第2项，12-16）：页图宽是册中位的 ~1.4 倍（页闸旗 `page_size_odd：双叶横拼`），
  版心列数对不上整页（汉书 32 p120：书名页＋校官职名页拼一张图）。每册 p1 的封面＋校官名拼页同式、早已声明 cover；册中间出现的同式页
  （卷首书名＋职名叶）按几何切必碎，seg check 报需钉子、premain 报 INK_BLANK，与 p1 一样不当正文。物理尺寸判据，不看墨形。

再按册内连续段平滑：同类相邻（中间隔 ≤ `GAP` 页、隔着的页自己判成正文）并成一段，补进去的页单列出来（`filled`），
人声明范围时也是整段写。孤页（单页成段）标低信心。

**点名优先**：册配置已经点名的页（`page_kinds` 任一类）不改、不重复建议；探测与点名不一致的页列在 `disagree` 里。

本模块在 ops，只读 `products.store` 的 JSON 和原图，不 import steps。不在任何 Step 的 `code_deps` 里。
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

#: 目录页（卷首目录）按册内连续段补洞：段内隔着 ≤GAP 页「自己判成正文」的页，并进这一段
GAP = 2
#: 表页的补洞页数：表页段里常有几页只剩外框的疏表（汉书册 06 p82–84），比目录页放得宽
TABLE_GAP = 4
#: 列数护栏：表页／目录页至少这么多列（书衣外框只有 1–2 列）
MIN_COLS = 5
#: 校官职名短列页：整页（上下左右各让 6%／5%）墨比例至少这么高才算「有字」（空白页不算；晋书册 01 p2 为 0.018、p100 为 0.024）
SHORT_INK_MIN = 0.008
#: 短列页：页闸探出列数至多占版式列数的这个比例（晋书册 01：p2 4/9、p100 5/9 是职名页；p8、p148 是 8/9 的正文或空栏页，不算）
SHORT_COLS_FRAC = 0.7
#: 弱目录页（只在紧挨着强目录页时才并进去）：每列有墨、墨到底的列 ≤WEAK_FULL_MAX、墨尾均值 <WEAK_MEAN_END。
#: 目录条目里夹着几条长的（子目、小注）时 cv 判据（≤1 条到底、均值 <0.7）会漏：南史册 01 手工声明 3–75 里漏 17 页、北史册 01 漏 16 页。
#: 单页放宽会把卷末少字页、短正文页误认成目录，所以必须连着强目录页才算。
WEAK_FULL_MAX = 3
WEAK_MEAN_END = 0.85
#: 高信心自动写入：强目录／表页（不含弱特征并入页、补洞页、孤页、短列页）连成至少这么多页的段
MIN_RUN = 3
#: 建议写进 `page_kinds` 的哪一类（目录页走职名页分支，不定字数；cv `row_segment.roster_pages`）
KIND_OF = {"table": "table", "toc": "roster", "short": "roster", "zhiming": "roster", "juanti": "juanti", "guanxian": "guanxian"}


def _special():
    from .._cv import special_page_mod
    return special_page_mod


def cv_has_sparse_kinds() -> bool:
    """cv 的 special_page 有没有卷题页／官衔页判据（d455251 起）。没有时 `scan` 不认这两类，命令必须明说，不能把它们默默当 body。"""
    sp = _special()
    return all(hasattr(sp, n) for n in ("classify_juanti", "classify_guanxian", "sparse_col_features", "guanxian_features"))


def is_spread(gate: dict | None) -> bool:
    """页闸旗里有「page_size_odd：双叶横拼」（页图宽高比册中位异常，两叶拼一张）。"""
    return any("page_size_odd" in str(f) and "双叶" in str(f) for f in ((gate or {}).get("flags") or []))


def page_class(feat: dict | None, gate: dict | None, ink: float = 0.0, sparse: dict | None = None,
               gx: dict | None = None) -> tuple[str, str]:
    """一页的特征（cv `page_features` 输出）＋页闸 manifest＋整页墨比例 → (类, 依据)。类：table／toc／short／body。

    `feat` 为 None（版框不足 3 条竖线或框高 <500px，校官职名页常如此）时 table／toc 判不了，只剩 short 这一条看页闸。
    """
    sp = _special()
    # 官衔页（欽定四庫全書书名框＋校官衔名，无版框，双叶拼页，cv special_page.classify_guanxian，GM2 12-24）：先于 spread 判，
    # 否则被一刀当封面跳过、一字不出。旧 cv 没有就跳过。
    if gx is not None and getattr(sp, "classify_guanxian", None) and sp.classify_guanxian(gx):
        kind = getattr(sp, "guanxian_kind", lambda f: "spread")(gx)
        return "guanxian", {"spread": f"双叶拼页＋书名框＋框外 {gx['short_cols']} 条衔名短列",
                            "names": f"衔名叶（无框、{gx['short_cols']} 条衔名短列）",
                            "title": "书名叶（欽定四庫全書双线框）"}.get(kind, "官衔页")
    if is_spread(gate):
        return "spread", "页闸旗 page_size_odd：双叶横拼（两叶拼一张，版心列数对不上）"
    n_cols = int((feat or {}).get("n_cols") or 0)
    got = sp.classify_special(feat)
    if got == "table" and n_cols >= MIN_COLS:
        return "table", f"长横线 {feat['hl']} 条，{n_cols} 列"
    # 职名页（疏字、各列多写到框底，殿本卷首职名页、SGW 衔名页）：cv classify_zhiming（cv #2756，12-08）；旧 cv 没有就跳过。先 table、再 zhiming、再 toc
    zh = getattr(sp, "classify_zhiming", None)
    if zh and n_cols >= MIN_COLS and zh(feat):
        return "zhiming", f"职名页特征：列间空 {feat['gap']:.2f}、{feat['n_full']}/{n_cols} 列墨到底"
    if got == "roster" and n_cols >= MIN_COLS:
        return "toc", f"{n_cols} 列都有墨、墨到底的列 {feat['n_full']}、墨尾均值 {feat['mean_end']:.2f}"
    if (got == "body" and feat and n_cols >= MIN_COLS and feat["n_filled"] >= n_cols
            and feat["n_full"] <= WEAK_FULL_MAX and feat["mean_end"] < WEAK_MEAN_END):
        return "toc_weak", f"弱目录特征：墨到底的列 {feat['n_full']}、墨尾均值 {feat['mean_end']:.2f}（只在紧挨强目录页时并入）"
    # 卷题页（版框齐、只 1–2 列有字，cv special_page.classify_juanti）：该出字，不能判 cover／blank 跳过
    cj = getattr(sp, "classify_juanti", None)
    if cj and sparse is not None and cj(sparse):
        return "juanti", f"{sparse['n_cols']} 列版框、只有 {sparse['n_text']} 列有字（有字列占比和 {sparse['fill_sum']:.2f}）"
    if gate:
        rej = [str(r) for r in (gate.get("reject") or [])]
        exp = gate.get("expected_cols")
        nc = gate.get("n_cols")
        if (any(r.startswith("column_count") for r in rej) and exp and nc is not None and nc <= SHORT_COLS_FRAC * exp
                and ink >= SHORT_INK_MIN and got == "body"):
            return "short", f"页闸探出 {nc} 列（版式 {exp}）拒收，页上有字"
    return "body", ""


def to_ranges(pages) -> list[tuple[int, int]]:
    ps = sorted(set(int(p) for p in pages))
    out: list[tuple[int, int]] = []
    for p in ps:
        if out and p == out[-1][1] + 1:
            out[-1] = (out[-1][0], p)
        else:
            out.append((p, p))
    return out


def fmt_ranges(pages) -> list:
    """页号 → 册 yaml 写法：单页写整数，连续段写 `"a-b"`。"""
    return [a if a == b else f"{a}-{b}" for a, b in to_ranges(pages)]


def smooth(classes: dict[int, str], *, gap: int = GAP, skip: set[int] | None = None, table_gap: int = TABLE_GAP) -> dict:
    """逐页类 → 建议。`classes`：{页: table／toc／toc_weak／short／body}。`skip`：册配置已点名的页（不建议、也不当洞补、不当桥）。

    1. toc 段向两侧延伸：紧挨着的 `toc_weak` 页并进来（`extended`）；
    2. 补洞：同类两头夹着、自己判成 body（或没并进来的 toc_weak）、且没被点名的页，最多 `gap` 页（表页 `table_gap` 页，`filled`）；table 与 toc 之间不补。
    返回 {kind: {"pages", "extended", "filled", "isolated"}}，kind ∈ table／toc／short。
    """
    skip = skip or set()
    pages = sorted(classes)
    out: dict[str, dict] = {k: {"pages": set(), "extended": set(), "filled": set(), "isolated": []} for k in ("table", "toc", "short", "zhiming")}
    for k in out:
        hit = {p for p in pages if classes[p] == k and p not in skip}
        out[k]["pages"] |= hit
        if k == "toc":
            grew = True
            while grew:
                grew = False
                for p in pages:
                    if classes[p] == "toc_weak" and p not in skip and p not in out[k]["pages"] \
                            and (p - 1 in out[k]["pages"] or p + 1 in out[k]["pages"]):
                        out[k]["pages"].add(p)
                        out[k]["extended"].add(p)
                        grew = True
        have = sorted(out[k]["pages"])
        for a, b in zip(have, have[1:]):
            mid = [p for p in range(a + 1, b)]
            if 0 < len(mid) <= (table_gap if k == "table" else gap) and all(p in classes and classes[p] in ("body", "toc_weak") and p not in skip for p in mid):
                out[k]["pages"].update(mid)
                out[k]["filled"].update(mid)
    for k, d in out.items():
        # 孤页：本类里前后一页都不在本类的页（short 本来就是零散的，不标）
        if k not in ("short", "zhiming"):
            d["isolated"] = sorted(p for p in d["pages"] if p - 1 not in d["pages"] and p + 1 not in d["pages"])
        for f in ("pages", "extended", "filled"):
            d[f] = sorted(d[f])
    return out


def _declared(book) -> dict[str, list[int]]:
    from .._cv import _expand_pages
    return {k: sorted(set(_expand_pages(list(v)))) for k, v in (getattr(book, "page_kinds", None) or {}).items() if v}


def scan(book, store, pages: list[int]) -> dict:
    """对册里 `pages` 逐页探测。要 `border_detect` 产物（竖线、上下框）和原图；缺哪页记在 `missing`。

    返回 {"rows": {页: {"class", "why", "feat"}}, "missing": [页], "declared": {类: [页]}}。"""
    import numpy as np
    from PIL import Image
    from .._cv import core_step_page_key as page_key
    sp = _special()
    rows: dict[int, dict] = {}
    missing: list[int] = []
    for p in pages:
        raw = store.read_raw(book.id, "border_detect", page_key(p))
        img = Path(book.raw_path(p))
        b = (raw or {}).get("borders")
        if not b or not img.exists():
            missing.append(p)
            continue
        gray = np.array(Image.open(img).convert("L"))
        w = gray.shape[1]
        xs = [w - v["x_at_top"] for v in b.get("verticals") or []]          # x_at_top：右上原点
        feat = sp.page_features(gray, b["top"]["y_at_right"], b["bottom"]["y_at_right"], xs)
        sparse_fn, gx_fn = getattr(sp, "sparse_col_features", None), getattr(sp, "guanxian_features", None)
        sparse = sparse_fn(gray, b["top"]["y_at_right"], b["bottom"]["y_at_right"], xs) if sparse_fn else None
        gx = gx_fn(gray) if gx_fn else None                       # 官衔页三种形态（双叶拼／只有衔名叶／只有书名叶），单叶也要判
        gate = ((store.read_raw(book.id, "border_detect_gate", page_key(p)) or {}).get("border_detect_gate_manifest"))
        h = gray.shape[0]
        ink = float(sp._binarize(gray)[int(.06 * h):int(.94 * h), int(.05 * w):int(.95 * w)].mean())
        cls, why = page_class(feat, gate, ink, sparse, gx)
        rows[p] = {"class": cls, "why": why, "feat": feat, "ink": round(ink, 4)}
    return {"rows": rows, "missing": missing, "declared": _declared(book)}


def suggest(res: dict, *, gap: int = GAP, blind: bool = False, table_gap: int = TABLE_GAP) -> dict:
    """`scan` 的结果 → 建议（点名页不动）与不一致清单。`blind`：当作册里没点名（验证用：拿手工声明当金标时）。"""
    rows = res["rows"]
    declared = {} if blind else res["declared"]
    named = {p for v in declared.values() for p in v}
    classes = {p: r["class"] for p, r in rows.items()}
    sm = smooth(classes, gap=gap, skip=named, table_gap=table_gap)
    page_kinds: dict[str, list[int]] = {}
    for k in ("table", "toc", "short", "zhiming"):
        if sm[k]["pages"]:
            kind = KIND_OF[k]
            page_kinds[kind] = sorted(set(page_kinds.get(kind, [])) | set(sm[k]["pages"]))
    # 点名与探测的对照：用「不跳过点名页」的平滑结果比（点名页会被相邻强目录页带成目录段，和人写整段的习惯一致）
    sm_all = smooth(classes, gap=gap, skip=None, table_gap=table_gap)
    got_kind = {}
    for k in ("table", "toc", "short", "zhiming"):
        for p in sm_all[k]["pages"]:
            got_kind.setdefault(p, KIND_OF[k])
    disagree = []
    for kind in ("table", "roster"):
        for p in declared.get(kind, []):
            if p in rows and got_kind.get(p) != kind:
                disagree.append({"page": p, "declared": kind, "detected": rows[p]["class"] if p not in got_kind else got_kind[p]})
    for p in declared.get("body", []):
        if p in got_kind:
            disagree.append({"page": p, "declared": "body", "detected": got_kind[p]})
    cover_swap: dict[str, list[int]] = {}
    for p in declared.get("cover", []):          # 点名 cover 却是卷题页／官衔页：这类页该出字，不是封面（用户 12-24）
        if classes.get(p) in ("guanxian", "juanti"):
            cover_swap.setdefault(classes[p], []).append(p)
            disagree.append({"page": p, "declared": "cover", "detected": classes[p]})
    counts = Counter(c for c in classes.values())
    confident: dict[str, list[int]] = {}
    for k in ("table", "toc"):
        d = sm[k]
        weak = set(d["extended"]) | set(d["filled"])
        core = [p for p in d["pages"] if p not in weak]
        keep = [a for a, b in to_ranges(core) if b - a + 1 >= MIN_RUN for a in range(a, b + 1)]
        if keep:
            confident.setdefault(KIND_OF[k], []).extend(keep)
    for k, sure in (("guanxian", True), ("juanti", False)):
        ps = sorted(p for p, c in classes.items() if c == k and p not in named)
        if ps:
            page_kinds[k] = ps
            if sure:                                  # 官衔页：双叶拼＋书名框＋短列三条同时成立；卷题页先看联系表再 --write-all
                confident[k] = ps
    spread = sorted(p for p, c in classes.items() if c == "spread" and p not in named)
    if spread:
        page_kinds["cover"] = sorted(set(page_kinds.get("cover", [])) | set(spread))
        confident["cover"] = spread                   # 物理尺寸判据，高信心
    confident = {k: sorted(v) for k, v in confident.items()}
    res = dict(res, declared=declared)
    return {
        "book": None,
        "n_pages": len(rows),
        "missing": res["missing"],
        "counts": dict(counts),
        "detail": {k: {f: sm[k][f] for f in ("pages", "extended", "filled", "isolated")} for k in sm},
        "page_kinds": {k: fmt_ranges(v) for k, v in page_kinds.items()},
        "new_pages": page_kinds,
        "confident_pages": confident,
        "disagree": disagree,
        "declared": declared,
        "cover_swap": {k: sorted(v) for k, v in cover_swap.items()},
    }


def _rt():
    """ruamel 往返读写（册 yaml 的写法：序列缩进 2、短横后 2）；原在已删的 ops/page_kinds_migrate。"""
    from ruamel.yaml import YAML
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    y.allow_unicode = True
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def _use_page_layout(data) -> bool:
    """这册写新写法 page_layout 吗：已经写了 page_layout，或没有旧的顶层 page_kinds 且装的 cv 认 page_layout（2027-01-02）。"""
    if not hasattr(data, "get"):
        return False
    if data.get("page_layout") is not None:
        return True
    if data.get("page_kinds") is not None:
        return False
    try:
        from .. import _cv
        _cv.page_layout_add_kind
    except (AttributeError, ImportError):
        return False
    return True


def merge_into_yaml(text: str, add: dict[str, list[int]]) -> tuple[str | None, dict[str, list[int]]]:
    """把建议并进册 yaml 的 `page_kinds`（只加页，不改已有的任何一项、不动别处）。返回 (新文本 | None 表示无变化, 实际新增 {类: 页})。

    已有的写法保留原样（含 `"39-96"` 这类区间串）；新增页以 ruamel 序列追加。往返读写，注释和排版尽量保留。"""
    from .._cv import _expand_pages
    import io
    y = _rt()
    data = y.load(text)
    if not hasattr(data, "get"):
        return None, {}
    if _use_page_layout(data):                 # 新写法：经 cv 的 page_layout_edit 加（已点名的页不动）
        from .. import _cv
        added = {}
        for kind, pages in add.items():
            got = _cv.page_layout_add_kind(data, kind, pages)
            if got:
                added[kind] = got
        if not added:
            return None, {}
        buf = io.StringIO()
        y.dump(data, buf)
        return buf.getvalue(), added
    pk = data.get("page_kinds")
    added: dict[str, list[int]] = {}
    if pk is None:
        data["page_kinds"] = pk = {}
    named = {p for v in pk.values() if isinstance(v, (list, tuple)) for p in _expand_pages(list(v))}
    roster_named = {p for p in _expand_pages(list(pk.get("roster") or []))} if hasattr(pk, "get") else set()
    for kind, pages in add.items():
        # 职名页分支可以和官衔页／卷题页同页（cv ≥ v0.12.33），其余页型一页一种
        fresh = [p for p in sorted(set(pages)) if p not in (roster_named if kind == "roster" else named)]
        if not fresh:
            continue
        cur = pk.get(kind)
        from ruamel.yaml.scalarstring import DoubleQuotedScalarString as Q
        new_items = [Q(x) if isinstance(x, str) else x for x in fmt_ranges(fresh)]   # 区间串加引号，同 `"39-96"` 的写法
        if cur is None:
            pk[kind] = new_items
        else:
            cur.extend(new_items)
        added[kind] = fresh
        if kind == "roster":
            roster_named.update(fresh)
        else:
            named.update(fresh)
    if not added:
        return None, {}
    buf = io.StringIO()
    y.dump(data, buf)
    return buf.getvalue(), added


def print_report(res: dict, *, show: int = 40) -> None:
    c = res["counts"]
    print(f"{res['book']} · 页型探测 · 扫 {res['n_pages']} 页"
          + (f"（缺产物或原图 {len(res['missing'])} 页）" if res["missing"] else "")
          + "：" + "，".join(f"{k} {v}" for k, v in sorted(c.items())))
    names = {"table": "表页（建议 page_kinds.table）", "toc": "卷首目录页（建议 page_kinds.roster）",
             "short": "校官职名／卷题短列页（建议 page_kinds.roster，**必须看图**）",
             "zhiming": "疏字职名页（建议 page_kinds.roster，**必须看图**；SGW 封面可能误报）"}
    for k, label in (("guanxian", "官衔页（欽定四庫全書＋校官衔名，建议 page_kinds.guanxian，按正文出字）"),
                     ("juanti", "卷题页（只有 1–2 列有字，建议 page_kinds.juanti，按正文出字，先看联系表）")):
        if res["page_kinds"].get(k):
            print(f"\n{label}：{len(res['page_kinds'][k])} 页 {res['page_kinds'][k]}")
    if res["page_kinds"].get("cover"):
        print(f"\n双叶横拼页（建议 page_kinds.cover）：{len(res['page_kinds']['cover'])} 页 {fmt_ranges(res['page_kinds']['cover'])}")
    for k in ("table", "toc", "short", "zhiming"):
        d = res["detail"][k]
        if not d["pages"]:
            continue
        print(f"\n{names[k]}：{len(d['pages'])} 页 {fmt_ranges(d['pages'])}")
        if d["extended"]:
            print(f"  弱特征并入页（紧挨强目录页，特征偏弱）：{fmt_ranges(d['extended'])}")
        if d["filled"]:
            print(f"  补洞页（自己判成正文、夹在两段之间）：{fmt_ranges(d['filled'])}")
        if d["isolated"]:
            print(f"  孤页（低信心，先看图）：{fmt_ranges(d['isolated'])}")
    if res["page_kinds"]:
        print("\n建议并进册 yaml：")
        print("page_kinds:")
        for k, v in res["page_kinds"].items():
            print(f"  {k}: {json.dumps(v, ensure_ascii=False)}")
    else:
        print("\n没探到需要新声明的特殊页。")
    if res["disagree"]:
        print(f"\n册配置点名与探测不一致 {len(res['disagree'])} 页（点名优先，不改；逐个看图）：")
        for d in res["disagree"][:show]:
            print(f"  p{d['page']}：点名 {d['declared']}，探测 {d['detected']}")
        if len(res["disagree"]) > show:
            print(f"  …另 {len(res['disagree']) - show} 页，见 --json")


def guanxian_recipe(book, pages: list[int]) -> tuple[dict, list[int]]:
    """官衔页要写进册配置的页级参数（GM2 12-24：副本端到端汉书05 p1 53 格、史記05 p1 54 格全对）。

    官衔页无版框，第一步探不出线，要给：``border_detect.vline_overrides``（cv ``guanxian_layout`` 按墨带算的列窗）、
    ``border_detect／border_detect_gate／column_gate.expected_cols_pages``、``border_detect.col_kind_pages`` 全标 body
    （不标的话相邻窄窗会被「假竖线劈开的半列」判掉，史記 05 p1 最淡两列因此 0 格）、职名页分支 ``roster``。
    返回 ({step: {参数: {页: 值}}}, 算不出窗的页)。"""
    import cv2
    sp = _special()
    fn = getattr(sp, "guanxian_layout", None)
    params: dict[str, dict] = {}
    bad: list[int] = []
    for p in pages:
        gray = cv2.imread(str(book.raw_path(p)), 0) if fn else None
        L = fn(gray) if gray is not None else None
        if not L:
            bad.append(p)
            continue
        params.setdefault("border_detect", {}).setdefault("vline_overrides", {})[p] = L["vlines"]
        params["border_detect"].setdefault("col_kind_pages", {})[p] = {c: "body" for c in range(1, L["n_cols"] + 1)}
        for st in ("border_detect", "border_detect_gate", "column_gate"):
            params.setdefault(st, {}).setdefault("expected_cols_pages", {})[p] = L["n_cols"]
    return params, bad


def merge_params_into_yaml(text: str, add: dict[str, dict]) -> tuple[str | None, int]:
    """把 ``{step: {参数: {页: 值}}}`` 并进册 yaml 的 ``params``（只加没写过的页，不改已有项）。返回 (新文本｜None, 新增页数)。"""
    import io
    y = _rt()
    data = y.load(text)
    if not hasattr(data, "get"):
        return None, 0
    n = 0
    if _use_page_layout(data):                 # 新写法：按页列数、按列页型写进 page_layout，别的（vline_overrides）照旧进 params
        from .. import _cv
        add = {st: dict(kv) for st, kv in add.items()}
        per: dict[int, dict] = {}
        for st in list(add):
            cols = add[st].pop("expected_cols_pages", None)
            for pg, v in (cols or {}).items():
                per.setdefault(int(pg), {})["cols"] = v
            ck = add[st].pop("col_kind_pages", None)
            for pg, cs in (ck or {}).items():
                per.setdefault(int(pg), {}).setdefault("columns", {}).update({str(c): k for c, k in cs.items()})
            if not add[st]:
                add.pop(st)
        for pg, e in per.items():
            n += _cv.page_layout_add_page_params(data, pg, e)
    params = data.get("params")
    if params is None and add:
        data["params"] = params = {}
    for st, kv in add.items():
        sub = params.get(st)
        if sub is None:
            params[st] = sub = {}
        for field, byp in kv.items():
            cur = sub.get(field)
            if cur is None:
                sub[field] = cur = {}
            for pg, val in byp.items():
                if pg not in cur:
                    cur[pg] = val
                    n += 1
    if not n:
        return None, 0
    buf = io.StringIO()
    y.dump(data, buf)
    return buf.getvalue(), n


def remove_pages_from_kind(text: str, kind: str, pages: list[int]) -> tuple[str | None, list[int]]:
    """把 `pages` 从册 yaml `page_kinds.<kind>` 里拿掉（区间串展开后重写）。返回 (新文本 | None 无变化, 实际拿掉的页)。"""
    from .._cv import _expand_pages
    import io
    from ruamel.yaml.scalarstring import DoubleQuotedScalarString as Q
    y = _rt()
    data = y.load(text)
    if _use_page_layout(data):
        from .. import _cv
        gone = _cv.page_layout_remove_kind(data, kind, pages)
        if not gone:
            return None, []
        buf = io.StringIO()
        y.dump(data, buf)
        return buf.getvalue(), gone
    pk = data.get("page_kinds") if hasattr(data, "get") else None
    cur = None if pk is None else pk.get(kind)
    if not isinstance(cur, (list, tuple)):
        return None, []
    have = sorted(set(_expand_pages(list(cur))))
    gone = [p for p in sorted(set(pages)) if p in have]
    if not gone:
        return None, []
    left = [p for p in have if p not in set(gone)]
    cur.clear()
    cur.extend(Q(x) if isinstance(x, str) else x for x in fmt_ranges(left))
    if not left:
        del pk[kind]
    buf = io.StringIO()
    y.dump(data, buf)
    return buf.getvalue(), gone
