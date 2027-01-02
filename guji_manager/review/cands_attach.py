# -*- coding: utf-8 -*-
"""给已发册的待审卡现算 `cands/1`（候选字线，CV3；`guji audit cands`）。不重跑整册、不动任何产物。

和产线新步骤（cv `glyph_candidate` 3c、`context_rank` 4b）同一份算法：
1. 字块图过 r5 向量，对全字表取余弦前 50 并展开异体族（`glyph_candidate.rank_cell`）；
2. 候选池＝卡上 3a 候选（`db.candidates`，分是覆盖分）∪ 3c 前 10；图像分取 `a`／`c` 的大者；
3. 前后文取本页 `glyph_match`＋`context_decision` 产物（`context_rank.neighbor_texts`，与 4b 同读序同邻格规则）；
4. 填空模型把池按「图像分＋0.005·logp」重排（`ctx_fill.fuse`），再交 `cands_field.build_cands` 出表（整理本字排第一）。

填空模型或前后文取不到时只出图像序（`rank=None`），不当成失败。卡片 `id` 是 `册:页:列:格[a|b]`。
cv 的名字都经 `_cv` 门面（`glyph_candidate_mod`／`context_rank_mod`／`ctx_fill_mod`，cv ≥ 登记它们的版本）。
"""
from __future__ import annotations

from collections.abc import Callable

from ..alt_cut import alt_patch_key_of, alt_product      # noqa: F401  备选切法视图（脉经 4 备选列，CV4 12-22）
from .cands_field import build_cands

CAND_K = 10          # 3c 前几个并进池（同收尾 `glyph_analyzer` 的 cand_k）

#: `doc.cands.why`（CV3 12-22，SCADA 分类）：候选表为空时说明为什么空。现算路径只会出前两个；
#: `not_triggered`＝cv 按需 3c 没给这格算、manager 也没现算（现算路径对每张卡都算，所以这里不会写它）。
WHY_NONE = "none"                  # 现算过，没有候选
WHY_NO_PATCH = "no_patch"          # 取不到字块图，没法算


def empty_cands(why: str, by: str = "") -> dict:
    """空候选表＋原因（`list` 为空，网站 parseCands 对空表返回 undefined、照旧退回旧字段；推库闸仍把它当「没有候选」）。"""
    return {"v": "cands/1", "by": by, "top": 0, "list": [], "p_other": None, "why": why}


def ctx_lm_hint() -> str:
    """4b 填空模型（SikuRoBERTa）没加载时，区分是哪一环（CV3 12-21，QTW／WYG：缺 transformers、读不了官方 .bin）。

    cv 的 ctx_fill 优先读 `models/ctx_siku_v1/` 的 safetensors 分片；分片不在就退回联网取官方仓，官方仓只有旧 pytorch_model.bin，
    新 torch（≥2.6 默认 weights_only）读不了。所以正解是取回分片，**不要**改 weights_only=False（会执行权重文件里的代码）。"""
    try:
        import transformers  # noqa: F401
    except Exception as e:  # noqa: BLE001
        return f"没装 transformers（{type(e).__name__}）→ uv pip install transformers"
    try:
        from .._cv import cv_root_dir as cv_root
        d = cv_root() / "models" / "ctx_siku_v1"
        if not (d / "config.json").exists() or not list(d.glob("model.safetensors.part*")):
            return f"权重分片不在（{d}）→ guji model fetch（取回 ctx_siku_v1 的 safetensors 分片；缺它会退回官方 .bin，新 torch 读不了）"
    except Exception:  # noqa: BLE001
        pass
    return "transformers 和分片都在但仍加载失败：看上面的 cv 警告（现算候选时 4b 填空模型加载报的完整错误）"


def final_of(card: dict, cand50: list[list], fam_of: dict[str, str], ocr: dict | None = None) -> dict:
    """卡上 3a 候选＋3c 候选 → 收尾 `FinalRec` 形的 dict（只带 a／c 两路证据）。

    `ocr`（可选，12-17）：3c 已并进 3f 单字识别后的 `{字: {"img": 融合分, "rank": 识别名次, "s": 识别分}}`（`ocr_view`）。
    有的字 c 证据多带 `img`（图像分改用融合分排序，`pool_of`／`cands_field` 读它）与 `ocr`（名次与把握，进 `src.glyph_ocr`）；
    `c.sim` 仍是原余弦，显示不变。"""
    cands: dict[str, dict] = {}
    for x in (card.get("db") or {}).get("candidates") or []:
        c, s = x[0], x[1]
        cands.setdefault(c, {"char": c, "p": None, "evidence": {}})["evidence"]["a"] = {"sim": round(float(s), 4)}
    for c, s in cand50[:CAND_K]:
        ev = cands.setdefault(c, {"char": c, "p": None, "evidence": {}})["evidence"]
        ev["c"] = {"sim": round(float(s), 4), **({"fam_of": fam_of[c]} if c in fam_of else {})}
    for c, o in (ocr or {}).items():
        ev = (cands.get(c) or {}).get("evidence")
        if ev is not None and "c" in ev:
            ev["c"]["img"] = o["img"]
            if o.get("rank") is not None:
                ev["glyph_ocr"] = {"rank": o["rank"], "s": o["s"]}
    return {"cands": list(cands.values())}


def pool_of(final: dict) -> list[tuple[str, float]]:
    """池：[(字, 图像分)]，图像分取 a／c 的大者（与 cv `context_rank.pool_of` 同口径）；c 带 `img`（并了 3f 识别的融合分）时用它。"""
    out = []
    for fc in final["cands"]:
        v = [float(fc["evidence"][k].get("img", fc["evidence"][k]["sim"])) for k in ("a", "c") if k in fc["evidence"]]
        if v:
            out.append((fc["char"], max(v)))
    return out


def add_carve_partners(final: dict, card: dict, cand50: list[list], carve: dict[str, set[str]], topk: int = 5) -> int:
    """并刻形伙伴（与 cv 收尾 `cand_src`／`carve` 同口径，CV3 12-22 补缺口）：种子＝卡上 3a 候选前 `topk`（`glyph_analyzer.topk`，缺省 5）
    ＋3c 首位；种子在 `carve`（按刻形记的字对表）里的伙伴并进 cands，不在时才加，`p` 为 None、没有 a／c 证据（不进池、不改已有候选的次序与分），
    排在最后。**3c 一个候选都没有（cand50 空）时不并**：那多半是权重／向量包／字体有问题，不许让伙伴把故障顶成「有候选」（GM4 12-22）。
    返回并进几个。"""
    if not carve or not cand50:
        return 0
    seeds = [str(x[0]) for x in (card.get("db") or {}).get("candidates") or []][:topk] + [str(cand50[0][0])]
    have = {fc["char"] for fc in final["cands"]}
    n = 0
    for c in dict.fromkeys(seeds):
        for q in sorted(carve.get(c, ())):
            if q not in have:
                final["cands"].append({"char": q, "p": None, "evidence": {}})
                have.add(q)
                n += 1
    return n


def add_tie_partners(final: dict, card: dict) -> int:
    """平票／铁形近对退待审时把该在候选里的字并进 cands（不在才加，``p`` 为 None、没有 a／c 证据、不进池、不改已有候选的次序与分，
    排在最后），免得人看不到该在这几个字里挑：
    - 异体平票（cv v0.12.13 ``evidence.variant_tie={char, lib_top, …}``）：char、lib_top；
    - 铁形近对降级（cv v0.12.16 ``evidence.iron_near_pair={partner, gap, ref}``）：放行字（卡的 ``char``）、partner、ref；
    - 异体分类器冲突留审（cv dev 988b3b65 ``evidence.pair_clf_admit_conflict={pair, model, ref, coord, lib_top}``）：model、ref、coord、lib_top。
    一个候选都没有（多半是权重／向量包故障）时不并，免得把故障顶成「有候选」。返回并进几个。"""
    if not final["cands"]:
        return 0
    want: list = []
    vt = card.get("variant_tie")
    if isinstance(vt, dict):
        want += [vt.get("char"), vt.get("lib_top")]
    inp = card.get("iron_near_pair")
    if isinstance(inp, dict):
        want += [card.get("char"), inp.get("partner"), inp.get("ref")]
    pc = card.get("pair_clf_admit_conflict")
    if isinstance(pc, dict):                 # 异体分类器的字与整理本字／库首位冲突：这几个字都要摆出来让人挑
        want += [pc.get("model"), pc.get("ref"), pc.get("coord"), pc.get("lib_top")]
    have = {fc["char"] for fc in final["cands"]}
    n = 0
    for c in want:
        if isinstance(c, str) and c and c not in have:
            final["cands"].append({"char": c, "p": None, "evidence": {}})
            have.add(c)
            n += 1
    return n


def carve_of(ctx) -> tuple[str, dict[str, set[str]], int]:
    """本书收尾 `glyph_analyzer` 的刻形伙伴配置：`(carve 表名, 字对表, 3a 候选取几个)`。`cand_src` 没开或 `carve` 为空＝`("", {}, 5)`
    （产线没并，现算也不并）。读不到参数（旧 cv、没有引擎）同样不并。"""
    try:
        from .._cv import carve_pairs_table, glyph_analyzer_mod as GA
        p = ctx.params_for(GA.GlyphAnalyzerStep())
        name = str(getattr(p, "carve", "") or "")
        if not (getattr(p, "cand_src", False) and name):
            return "", {}, 5
        return name, carve_pairs_table(name), int(getattr(p, "topk", 5) or 5)
    except Exception:  # noqa: BLE001 — 取不到就不并
        return "", {}, 5


def cands_for_cells(card: dict, cand50: list[list], fam_of: dict[str, str], left: str, right: str, *,
                    lm=None, fuse=None, w: float = 0.005, topk: int = 10, by: str = "", ocr: dict | None = None,
                    carve: dict[str, set[str]] | None = None, carve_topk: int = 5) -> dict | None:
    """一格：（3c 结果、前后文）→ `cands/1`。`lm`＝填空模型（`ctx_fill.shared()`，None＝只出图像序），`fuse`＝`ctx_fill.fuse`。
    `carve`＝刻形字对表（书配置 `glyph_analyzer.carve`，空＝不并），见 `add_carve_partners`。"""
    final = final_of(card, cand50, fam_of, ocr)
    add_carve_partners(final, card, cand50, carve or {}, carve_topk)
    add_tie_partners(final, card)
    rank = None
    pool = pool_of(final)
    if lm is not None and fuse is not None and len(pool) >= 2 and (left or right):
        sem = lm.sem(left, right, [c for c, _ in pool])
        if sem is not None:
            sims = dict(pool)
            rank = {"ran": True, "ranked": [[c, round(f, 4), round(sims[c], 4), None if lp is None else round(lp, 3)]
                                            for c, f, lp in fuse(pool, sem, w)[:topk]]}
    ref = (card.get("ref") or {}).get("char")
    return build_cands(final, rank, ref, by=by, hint=card.get("refh"))


class NoCtxModel(RuntimeError):
    """4b 填空模型加载不了：不许悄悄只出图像序候选（见 `cands_for_cards`）。"""


def gc_params(ctx) -> dict:
    """本书 3c 的参数（`glyph_candidate`：`ocr_fuse`／`font_rerank*`／`topk` 等），现算候选与产线同口径。
    读不到（旧 cv、没有引擎）时给缺省：不并 OCR、不字体重排。"""
    from .._cv import glyph_candidate_mod as GC
    try:
        p = ctx.params_for(GC.GlyphCandidateStep())
        return {k: getattr(p, k) for k in ("topk", "fam_top", "fam_after", "ocr_fuse", "font_rerank", "font_rerank_k",
                                            "font_rerank_fonts") if hasattr(p, k)}
    except Exception:  # noqa: BLE001 — 取不到参数就按缺省
        return {}


def ocr_view(cands: list[list], ocr: list[list], sims, index: dict, lam: float, ocr_k: int = 20,
             floor: float = 1e-6) -> dict[str, dict]:
    """3f 识别并进 3c 后的每字融合分（与 cv `uni_ocr.fuse` 同式：余弦＋lam·ln 识别分），供 4b 重排时保留识别的影响。

    返回 `{字: {"img": 融合分, "rank": 识别名次（前 ocr_k 内才有）, "s": 识别分}}`；识别没出时为空。"""
    import math
    head = ocr[:ocr_k]
    if lam <= 0 or not head:
        return {}
    us = {str(c): float(x) for c, x in head}
    rk = {str(c): i + 1 for i, (c, _) in enumerate(head)}
    miss = max(min(us.values()) * 0.5, floor)
    out = {}
    for c, cos in cands:
        u = us.get(c)
        out[c] = {"img": round(float(cos) + lam * math.log(max(u if u is not None else miss, floor)), 4),
                  "rank": rk.get(c), "s": None if u is None else round(u, 4)}
    return out


def _pull_source(book: str, log=None) -> bool:
    """缺原图时按页表整册补取到 data_full（同 guji source pull <册>）；取不到返回 False，由调用方报「缺原图」。"""
    try:
        from types import SimpleNamespace
        from ..cli_source import cmd_pull
        if log:
            log(f"cands：缺原图，自动 source pull {book}（整册，需读令牌）…")
        cmd_pull(SimpleNamespace(book=book, book_id=None, vol=None, rev=None, to=None, workspace=None))
        return True
    except Exception as e:  # noqa: BLE001
        if log:
            log(f"cands：自动补取原图失败：{type(e).__name__}: {str(e)[:150]}")
        return False


def trait_p(book: str, ctx, page: int) -> dict[str, dict[str, float]]:
    """本页 3d `cell_traits` 里**有校准来源**的概率 → `{格 id: {defect, foreign}}`（`evidence.calibrated_keys` 点名的键，其余原始分不抄）。

    `defect`＝字框坏的概率，`foreign`＝带进邻字或框线的概率，都是分带平均（来源 `evidence.p_src`）。进卡的 `cands.p_map`，让审的人知道
    这格可能是切坏了，不是字认不出。换了备选切法的列读备选那份。没跑 3d、读不到产物＝空；校准表量过不准的书（书性质
    `seg.trait_p_fit`，现只有康熙字典：报 0.39 的格实际只坏约 4%）也是空。"""
    if ctx is None:
        return {}
    from ..book_policy import behavior
    from ..col_leak import ws_id
    if behavior(ws_id())["cands.trait_p_off"]:        # 认不出工作区（测试、离线小工具）是空串，按缺省写
        return {}
    try:
        recs = alt_product(book, ctx, "cell_traits", page).by_id()
    except Exception:  # noqa: BLE001 — 本页没有 3d 产物：不写 p_map
        return {}
    out = {}
    for i, r in recs.items():
        ev = r.evidence or {}
        pm = {k: round(float(ev["p_map"][k]), 4) for k in ev.get("calibrated_keys") or [] if k in (ev.get("p_map") or {})}
        if pm:
            out[i] = pm
    return out


def cands_for_cards(book: str, cards: list[dict], *, ctx, w: float = 0.005,
                    image_cache=None, log: Callable[[str], None] | None = None,
                    ocr_fuse: float | None = None) -> dict[str, dict]:
    """一批卡 → `{卡 id: cands/1}`。取不到字块图的卡不出（键缺席）。`ctx`＝引擎 `RunContext`（取本页产物、现切字块图）。

    3c 参数按本书配置（`gc_params`）：`ocr_fuse`＞0 时每格再过 3f 单字识别（要 onnxruntime 与 `guji model fetch`），
    并进 3c 候选、融合分也进 4b 重排（`ocr_fuse` 入参可覆盖书配置）；`font_rerank: max` 时前 `font_rerank_k` 名按各字体取大重排。"""
    from .._cv import (context_rank_mod as CR, ctx_fill_mod as CF, glyph_candidate_mod as GC,
                       normalize_patch, rare_patch, resolve_patch_key)
    import numpy as np

    lm = CF.shared()
    if lm is None:
        # 缺依赖直接报错停下，不再悄悄出「只有图像序、by 带 noctx」的候选（2026-12-21 用户定、CV4 做；汉书／后汉书／三国志／
        # 康熙字典／全唐文／脉经约 4.4 万条待审候选因云端缺 transformers 而没有上下文排序，无人察觉）。
        # 确要在没有填空模型的机器上出图像序候选，加 --waive allow_no_ctx_lm=<理由> --ticket <号>（只提醒，by 照旧带 noctx）。
        import os
        why = (f"4b 填空模型没加载：{ctx_lm_hint()}。候选没有上下文排序（by 会带 noctx）；"
               "修好后重跑；确要出只有图像序的候选加 --waive allow_no_ctx_lm=<理由> --ticket <号>")
        from .. import waive as _waive
        if not _waive.on("allow_no_ctx_lm"):
            raise NoCtxModel(why)
        if log:
            log(f"⚠ {why}（已放行：这批 cands 只有图像序，by 带 noctx）")
    L = GC._load()
    gp = gc_params(ctx)
    lam = float(gp.get("ocr_fuse") or 0.0) if ocr_fuse is None else float(ocr_fuse)
    rerank = gp.get("font_rerank") == "max"
    files = GC.font_files(gp.get("font_rerank_fonts") or "") if rerank else []
    uni = None
    if lam > 0:
        from .._cv import uni_ocr_mod as uni
    by = (f"{GC.model_version()} ctx={CF.model_version(w)} fuse=f1" + ("" if lm else " noctx")
          + (f" ocr={uni.model_version()}/{lam:g}" if uni else "") + (f" font=max(k{gp.get('font_rerank_k', 60)})" if files else ""))
    carve_name, carve, carve_k = carve_of(ctx)
    if carve:
        by += f" carve={carve_name}"
    out: dict[str, dict] = {}
    texts: dict[int, dict] = {}
    traits: dict[int, dict] = {}
    no_img = 0
    no_img_ids: list[str] = []
    no_img_why: dict[str, list[str]] = {}
    pulled = False
    for i, c in enumerate(cards):
        page = int(c["page"])
        akey = alt_patch_key_of(book, ctx, page, int(c["col"]), int(c["slot"]), c.get("sub") or "") if ctx is not None else None
        if akey:       # 备选列：同号的主切法格不是这格，只取备选那份字块图，取不到就是取不到（不退回主切法）
            try:
                img = ctx.image("char_patch", akey)
            except Exception:  # noqa: BLE001 — 切不出就当没图
                img = None
        else:
            img = rare_patch(book, page, int(c["col"]), int(c["slot"]), c.get("sub") or "", image_cache)
        if img is None and not akey and ctx is not None:
            key = resolve_patch_key(book, f"p{page:04d}c{int(c['col']):02d}s{int(c['slot'])}{c.get('sub') or ''}")
            try:
                img = ctx.image("char_patch", key)
            except Exception as e:  # noqa: BLE001 — 切不出就当没图，但把原因留给下面的日志
                img = None
                if "原图缺失" in str(e) and not pulled and _pull_source(book, log):
                    pulled = True        # 缺原图：整册自动补取一次再切（GM2 12-24，SGW 例：夹注半格现切要原图）
                    try:
                        img = ctx.image("char_patch", key)
                    except Exception as e2:  # noqa: BLE001
                        e = e2
                if img is None:
                    why = str(e)[:120]
                    if "原图缺失" in why:
                        why = f"缺原图，先跑 guji source pull {book} -w <工作区>（{why}）"
                    no_img_why.setdefault(f"{type(e).__name__}: {why}", []).append(key)
        if img is None:
            no_img += 1
            no_img_ids.append(str(c.get('id') or f"{page}:{c['col']}:{c['slot']}"))
            if c.get("id"):
                out[c["id"]] = empty_cands(WHY_NO_PATCH, by)
            continue
        if page not in texts:
            try:
                dec = None
                try:
                    dec = alt_product(book, ctx, "context_decision", page)
                except Exception:  # noqa: BLE001 — 没有定字产物就用 3a 第一候选当邻字
                    pass
                texts[page] = CR.neighbor_texts(alt_product(book, ctx, "glyph_match", page), dec)
            except Exception:  # noqa: BLE001 — 本页没有 3a 产物：这页的卡只出图像序
                texts[page] = {}
        q = L["cnn"].embed([normalize_patch(img)])
        s = np.asarray((q @ L["mat"].T)[0])
        s_rank = GC.font_rerank_sims(L, q[0], s, int(gp.get("font_rerank_k") or 60), files) if files else s
        cand50, fam_of = GC.rank_cell(s_rank, L["chars"], L["index"], L["family"], int(gp.get("topk") or 50),
                                      int(gp.get("fam_top") or 5), int(gp.get("fam_after") or 10))
        ocr_by = None
        if uni:
            try:
                o = uni.recognize([img], 50)[0]
                cand50 = uni.fuse(cand50, o, np.asarray(s_rank), L["index"], lam, topk=int(gp.get("topk") or 50))
                fam_of = {k: v for k, v in fam_of.items() if any(x == k for x, _ in cand50)}
                ocr_by = ocr_view(cand50, o, np.asarray(s_rank), L["index"], lam)
            except Exception as e:  # noqa: BLE001 — 识别失败只丢这一路，候选照出
                if log:
                    log(f"cands：{c['id']} 3f 识别失败（{type(e).__name__}），这格不并 OCR")
        left, right = texts[page].get(c["id"], ("", ""))
        res = cands_for_cells(c, cand50, fam_of, left, right, lm=lm, fuse=CF.fuse, w=w, by=by, ocr=ocr_by,
                             carve=carve, carve_topk=carve_k)
        out[c["id"]] = res = res or empty_cands(WHY_NONE, by)
        if page not in traits:
            traits[page] = trait_p(book, ctx, page)
        if traits[page].get(c["id"]):
            res["p_map"] = traits[page][c["id"]]
        if log and (i + 1) % 100 == 0:
            log(f"cands：{i + 1}/{len(cards)} 格")
    if log and no_img:
        log(f"cands：{no_img}/{len(cards)} 格取不到字块图，没出候选：{' '.join(no_img_ids)}"
            + "".join(f"\n  原因 {w}（{len(ks)} 格，如 {ks[0]}）" for w, ks in no_img_why.items())
            + "（多半是格号已漂移——先 guji pending remap <册> --apply；或缺原图／产物——guji source pull、guji products pack fetch）")
    return out


def attach(cards: list[dict], cands: dict[str, dict]) -> int:
    """把 cands 挂到卡上（`card["cands"]`），返回挂了几张。"""
    n = 0
    for c in cards:
        x = cands.get(c.get("id"))
        if x:
            c["cands"] = x
            if x.get("list"):          # 只有空表＋why 的不算「出了候选」
                n += 1
    return n


_CELL = __import__("re").compile(r"^(-?\d+):(-?\d+):(-?\d+)([ab]{0,2})$")


def cards_of_items(book: str, items: list[dict]) -> list[dict]:
    """开着的待审条目 → `cands_for_cards` 要的卡（条目是现行真源，不再经整张单的 `review.cards`）。

    格号 `页:列:格[a|b]`；3a 候选取条目 doc 的 `lib_top`（`[{c, s}]`，分是覆盖分）、整理本字取 `refc`／`ref.c`。
    都没有也行：只出 3c 图像序＋上下文序。`u` 带上，并入时与条目的 u 核对。"""
    out = []
    for r in items:
        m = _CELL.match(str(r.get("cell") or ""))
        if not m:
            continue
        d = r.get("doc") or {}
        ref = d.get("refc") or (d.get("ref") or {}).get("c")
        cand = [[x["c"], x["s"]] for x in (d.get("lib_top") or []) if isinstance(x, dict) and x.get("c") and x.get("s") is not None]
        out.append({"id": f"{book}:{r['cell']}", "page": int(m[1]), "col": int(m[2]), "slot": int(m[3]), "sub": m[4],
                    "u": r.get("u"), "ref": {"char": ref} if isinstance(ref, str) and len(ref) == 1 else None,
                    "refh": d.get("refh"),
                    "db": {"candidates": cand}})
    return out


def ring_cards(book: str, items: list[dict]) -> list[dict]:
    """叠格卡（`.1/.2`，殿本《康熙字典》字头圈里叠写的两字）的候选：cv 圈内读字（ring_read）读出的字（CV3 12-21）。

    叠格没有独立字块图（格是圈的上下半），3c 按图比对做不了；`doc.stack.ring_char` 就是 CV 对这一格读出的字，
    放成一个候选，`src.ring=1`，网站照 `cands` 显示。读不出（没有 `stack`／`ring_char`）的叠格不出卡。"""
    out = []
    for r in items:
        d = r.get("doc") or {}
        ch = (d.get("stack") or {}).get("ring_char")
        if not (isinstance(ch, str) and len(ch) == 1) or "." not in str(r.get("cell") or ""):
            continue
        out.append({"id": f"{book}:{r['cell']}", "u": r.get("u"),
                    "cands": {"v": "cands/1", "by": "ring_read@stack", "top": 1, "p_other": None,
                              "list": [{"c": ch, "p": None, "fam": ch, "src": {"ring": 1}}]}})
    return out
