# -*- coding: utf-8 -*-
"""待审格的候选列表 `cands/1`（候选字线，CV3，规格 Claude Doc「候选字线：待审格格式、3c／4b 接口与 benchmark」第一节）。

待审格上只留**一份**候选列表：每个字带各来源的原始分、异体族；卡片按钮就是它的前几个。
网站和控制台只照表显示，不再自己拼 `ref`／`lib_top`／`alt`（旧字段照出，网站先读 `cands`、没有才退回旧字段）。

输入是 cv 产物里这一格的记录（普通 dict，不 import cv）：
- `final`：收尾 `glyph_analyzer` 的 `FinalRec`（`cands[{char, p, evidence{a, b, c}}]`）；
- `rank`：`context_rank` 的 `CtxRec`（`ran`、`ranked[[字, 融合分, 图像分, 填空 logp]…]`）；
- `ref`：整理本对位字（有就进表、排第一，只作候选来源，不进上下文分）。

## 格式

```json
{"v": "cands/1", "by": "cv0.9.12 a=… c=r5@… ctx=siku@bb25260d/w0.005 fuse=f1", "top": 3,
 "list": [{"c": "鶴", "p": null, "fam": "鶴", "src": {"a": 0.9518, "c": 0.9095, "ctx": -8.11}}, …],
 "p_other": null}
```

| 键 | 含义 |
|---|---|
| `v` | 格式版本 |
| `by` | 出表的算法版本，以后分组量命中率靠它 |
| `top` | 卡片顶上直接显示几个（缺省 3），其余折叠在「更多」里 |
| `list[]` | 全部候选，**序号即名次**，最多 `MAX_LIST` 个 |
| `list[].c` | 字（单字） |
| `list[].p` | 校准概率，**只在第三步收尾 `p_src` 非空的格才有**（形近组方法，现在只有殿本宫官），原样抄；其余写 null，只按名次显示 |
| `list[].fam` | 异体族键：并进来的字写它所属的头名字，其余写自己；同族字排在一起时看这个 |
| `list[].src` | 各来源原始分：`a` 库相似度（3a）、`c` 图像余弦（3c）、`b` 形近组方法分（`{方法: 分}`）、`ctx` 填空 logp（4b）、`glyph_ocr` 单字识别 `{rank, s}`（cv 3f，只供参考）、`ref`＝1 参校本字 |
| `p_other` | 「都不对」的概率；现在恒 null（不从 `p_map` 推，也不另算 1−Σp） |
| `p_map` | 图像毛病的概率，键 cut／border／residue／stain…（第三步收尾 `p_map`），有才写，原样抄 |

排序：整理本字排第一（只有整理本这一份证据、而单字识别首选把握 ≥0.95 时，识别首选排第一、整理本字第二，见 `_ocr_first`，12-23）；其次是带校准 `p` 的字（按 p）；其余按 `context_rank` 的融合分（有就用），没有就按图像分（`a`／`c` 的大者）。`a` 与 `c` 不同尺度（3a 覆盖分／CNN 融合 cov，对 r5 余弦），取大者的口径与测试集上量过的融合一致，上线后分书核对。融合分口径在 cv `clustering/ctx_fill`。
**不做**：不改放行、不替人选字；表里的 `ctx` 只是上下文对这个字的填空对数概率，不是「应该选它」。

## 人点了什么

分析时由 `pick_fields()` 从卡的 `cands` 加票里的 `pick_rank` 算出 `pick_from`（人点的字是哪些来源给的，如 `["a","c"]`；不叫 `pick_src`，那是网站票里「点自候选／相似字／机器字…」的既有键）、`pick_rank`（在表里第几位，从 1 起，不在表里为 null）、
`pick_shown`（点的时候这个字是否已经显示在外面，即名次 ≤ `top` 或在卡上原有按钮里）。网站票本身只带 `pick_src`／`pick_rank`／`cands_by`（kaiyuanguji-web #965，`cands_by` 即这张卡的 `cands.by`），这三个键不进票、事后现算。
"""
from __future__ import annotations

SCHEMA = "cands/1"
TOP = 3
MAX_LIST = 30
FUSE = "f1"


def _num(x, nd: int = 4):
    return None if x is None else round(float(x), nd)


def _src_of(fc: dict | None, rk: list | None, ref: bool, fill: bool = False) -> dict:
    src: dict = {}
    ev = (fc or {}).get("evidence") or {}
    a = (ev.get("a") or {}).get("sim")
    if a is not None:
        src["a"] = _num(a)
    c = (ev.get("c") or {}).get("sim")
    if c is not None:
        src["c"] = _num(c)
    b = {k: _num(v) for k, v in (ev.get("b") or {}).items() if isinstance(v, (int, float))}
    if b:
        src["b"] = b
    g = ev.get("glyph_ocr")
    if isinstance(g, dict) and g.get("rank") is not None:   # 单字识别（cv 3f glyph_ocr）名次与把握，只供人参考，不进放行闸
        src["glyph_ocr"] = {"rank": g.get("rank"), "s": _num(g.get("s"))}
    if rk is not None and len(rk) > 3 and rk[3] is not None:
        src["ctx"] = _num(rk[3], 3)
    if ref:
        src["ref"] = 1
    if fill:
        src["ref_fill"] = 1       # 补缺本（第二参校本）读法，非整理本字
    return src


def _img(fc: dict | None) -> float:
    ev = (fc or {}).get("evidence") or {}
    v = [float(ev[k].get("img", ev[k]["sim"])) for k in ("a", "c") if k in ev and ev[k].get("sim") is not None]
    return max(v) if v else float("-inf")


OCR_FIRST_MIN = 0.95
"""单字识别（cv 3f glyph_ocr）首选的把握不低于它，才可能排到整理本字前面（见 `_ocr_first`）。"""
OCR_FIRST_CTX_MARGIN = 3.0
"""上下文支持整理本字的门槛：整理本字的填空 logp 比识别首选高出这么多（自然对数），就算有上下文证据、不挪。"""
OCR_FIRST_ENV = "GUJI_CANDS_OCR_FIRST"
"""总开关，**暂缺省关**（GM2 12-23 要求先关着合入）；设 1/on 开。打开前置三条（见 changelog.d/cv0-cands-ocr-first.md）：收窄规则看图错 0、KX 看过新抽一批、网站「同字歸並」整组确认改完上站（它取候选首位当建议字）。康熙＋另一种版式各一册量完、首位没越改越错，就在同一版里改成缺省开（用户 12-21「通用修复稍验证就对所有书打开」），不长期关着。"""


def _ocr_first_on() -> bool:
    import os
    return os.environ.get(OCR_FIRST_ENV, "0").strip().lower() in ("1", "on", "true", "yes")


def _registered_variant(a: str, b: str) -> bool:
    """两字是不是已登记的同字异形对（cv `seed_admit_pick.is_variant_pair`：登记表 variant 组，排除文意组与 near 组）。读不到 cv 当不是（只会少挪）。"""
    try:
        from .._cv import is_variant_pair
        return bool(is_variant_pair(a, b))
    except Exception:  # noqa: BLE001
        return False


def _ocr_first(fcs: dict, rks: dict, ref: str) -> str | None:
    """整理本字只有「整理本」这一份证据时，单字识别首选（rank 1、把握 ≥ `OCR_FIRST_MIN`）的刻形字排在它前面（GM4 12-23 康熙 04：
    167 格待审建议字是整理本字压过识别首选，羙→美、觧→解、飲→飮…；用户「刻的是什么形状就写什么形状」）。返回要排第一的字，不挪给 None。

    还要两条都满足才挪（KX 12-23 看图：只按把握挪 95 格，对 63、错 9、看不准 23）：两字是**已登记的同字异形对**（`_registered_variant`），
    且识别首选有**第二路支持**（库相似度全表最高，或图像分不低于整理本字）。
    整理本字有别的证据就不挪：①有校准 `p`（形近组方法判过）；②识别首选就是它；③库相似度 `a` 在全表最高（字形库支持）；
    ④上下文填空 logp 比识别首选高出 `OCR_FIRST_CTX_MARGIN`（上下文支持）。识别首选不在候选池里也不挪（不凭空加字）。
    只改给人看的候选先后：不删候选，不碰放行（放行不读 cands）。"""
    if not _ocr_first_on():
        return None
    top = None
    for c, fc in fcs.items():
        g = ((fc or {}).get("evidence") or {}).get("glyph_ocr")
        if isinstance(g, dict) and g.get("rank") == 1:
            top = c
            break
    if top is None or top == ref:
        return None
    g = fcs[top]["evidence"]["glyph_ocr"]
    if g.get("s") is None or float(g["s"]) < OCR_FIRST_MIN:
        return None
    if not _registered_variant(ref, top):
        return None             # 只挪已登记的同字异形对：封/圭、刃/刀、註/注、游/斿 这类不同的字不动（KX 12-23 看图 95 格，错的把握也有 0.999）
    tf = fcs[top].get("evidence") or {}
    rf = fcs.get(ref) or {}
    if rf.get("p") is not None:
        return None
    # 第二路支持：识别首选的库相似度 a 是全表最高，或图像 c 不低于整理本字（识别把握单独分不出对错）
    t_a = (tf.get("a") or {}).get("sim")
    all_a = [float(x) for x in (((fc.get("evidence") or {}).get("a") or {}).get("sim") for fc in fcs.values()) if x is not None]
    lib_ok = t_a is not None and all_a and float(t_a) >= max(all_a)
    t_c, r_c = (tf.get("c") or {}).get("sim"), ((rf.get("evidence") or {}).get("c") or {}).get("sim")
    img_ok = t_c is not None and (r_c is None or float(t_c) >= float(r_c))
    if not (lib_ok or img_ok):
        return None
    ra = ((rf.get("evidence") or {}).get("a") or {}).get("sim")
    if ra is not None:
        oa = [((fc.get("evidence") or {}).get("a") or {}).get("sim") for c, fc in fcs.items() if c != ref]
        oa = [float(x) for x in oa if x is not None]
        if not oa or float(ra) >= max(oa):
            return None
    rc, tc = rks.get(ref), rks.get(top)
    if rc is not None and tc is not None and len(rc) > 3 and len(tc) > 3 and rc[3] is not None and tc[3] is not None \
            and float(rc[3]) - float(tc[3]) >= OCR_FIRST_CTX_MARGIN:
        return None
    return top


def build_cands(final: dict | None, rank: dict | None, ref: str | None = None, *,
                by: str = "", top: int = TOP, max_list: int = MAX_LIST, hint: str | None = None) -> dict | None:
    """一格的 cv 记录 → `cands/1`。什么候选都没有时返回 None（不写这个键，网站退回旧字段）。

    `hint`：补缺本（第二参校本，精度中）的读法——没有整理本对位字（`ref`）时补缺，有 `ref` 但读法不同时投第二意见
    （cv `align_ref.fill_second_opinion`，12-20）；与 `ref` 相同的不重复给。不排第一（补缺本约四分之一与图不符），
    插在第二位（`ref` 在时紧随其后），`src.ref_fill=1`。"""
    fcs = {fc["char"]: fc for fc in (final or {}).get("cands") or [] if fc.get("char")}
    rks = {r[0]: r for r in (rank or {}).get("ranked") or [] if rank and rank.get("ran", True) and r}
    ref = ref if isinstance(ref, str) and len(ref) == 1 else None
    # 有校准 p 的字（形近组方法按 p 判的那几个，p_src 非空才有）排最前、按 p；其余按融合分，没有融合分按图像分
    withp = sorted((c for c, fc in fcs.items() if fc.get("p") is not None), key=lambda c: -float(fcs[c]["p"]))
    if rks:
        rest = [r[0] for r in sorted(rks.values(), key=lambda r: -r[1])]
        rest += [c for c in sorted(fcs, key=lambda c: -_img(fcs[c])) if c not in rks]
    else:
        rest = sorted(fcs, key=lambda c: -_img(fcs[c]))
    order = withp + [c for c in rest if c not in withp]
    if ref:
        order = [ref] + [c for c in order if c != ref]
        ocr = _ocr_first(fcs, rks, ref)
        if ocr:
            order = [ocr] + [c for c in order if c != ocr]       # 识别首选在前，整理本字紧随其后（仍在表里、仍标 ref）
    hint = hint if isinstance(hint, str) and len(hint) == 1 and hint != ref else None
    if hint:
        order = [c for c in order if c != hint]
        order.insert(min(1, len(order)), hint)
    out = []
    for c in order[:max_list]:
        fc = fcs.get(c)
        fam = ((fc or {}).get("evidence") or {}).get("c", {}).get("fam_of") or c
        p = (fc or {}).get("p")
        out.append({"c": c, "p": None if p is None else round(float(p), 4), "fam": fam,
                    "src": _src_of(fc, rks.get(c), c == ref, c == hint)})
    if not out:
        return None
    res = {"v": SCHEMA, "by": by, "top": min(top, len(out)), "list": out, "p_other": None}
    pm = (final or {}).get("p_map")
    if pm:
        res["p_map"] = pm          # 图像毛病的概率（cut／border／residue／stain…），第三步收尾原样抄，不当 p_other
    return res


def pick_fields(cands: dict | None, picked: str, shown: list[str] | tuple[str, ...] = ()) -> dict:
    """人点了 `picked`：→ `{pick_from, pick_rank, pick_shown}`（没有 `cands` 或点的是表外字时 pick_rank 为 None）。

    `shown`：点的时候卡上已经显示出来的字（含卡上原有按钮）；名次 ≤ `top` 的也算显示了。"""
    lst = (cands or {}).get("list") or []
    for i, it in enumerate(lst):
        if it.get("c") == picked:
            return {"pick_from": sorted((it.get("src") or {}).keys()), "pick_rank": i + 1,
                    "pick_shown": i + 1 <= int(cands.get("top") or TOP) or picked in shown}
    return {"pick_from": [], "pick_rank": None, "pick_shown": picked in shown}
