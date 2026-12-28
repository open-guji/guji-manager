# -*- coding: utf-8 -*-
"""出包前检查：字体齐全、罕见字索引（全字表向量包）版本与发布版一致（CV0 12-25）。

背景：本机缺字体时 cv 会拿残缺字体现建罕见字索引、不报错，`rare_ref` 静默少认字（康熙候选包 5 格）。
cv 的向量包版本号 `emb-<sha1(模型指纹, 字体集指纹, 渲染代码指纹, 额外图源)>`：字体少一档、模型或渲染代码变了，
本机版本就和发布清单（cv 仓 `config/hanzi/emb/*.json`，唯一真源，这里不写死）对不上。所以检查只有一条：
本机现役规格算出的版本 ∈ 已发布版本。

做法：
1. 缺字体（cv `font_files.missing()`）先 `guji font fetch`（取回到原位）；模型同理；
2. 版本对得上 → 放行；对不上 → 报错停单（`IndexGateError`），**不**往下现建残缺索引；
3. 版本号记进包 manifest 的 `rare_index`（`stamp()`），验收可核。

闸恒开（旧开关 GUJI_INDEX_GATE 12-28 已删）。本模块不在任何 Step 的 `code_deps` 里。"""
from __future__ import annotations

import os
import sys

#: 跑这些步骤的单才用罕见字索引
STEPS = ("rare_candidates", "glyph_candidate", "glyph_candidate_late")


class IndexGateError(RuntimeError):
    """字体不全或罕见字索引版本对不上发布版：停单，不继续现建。"""


def enabled() -> bool:
    """闸恒开（12-28 删了开关 GUJI_INDEX_GATE=0：0.8.173 起稳定；测试里 monkeypatch 本函数）。设着旧变量就报错。"""
    from ..retired_env import reject
    reject("GUJI_INDEX_GATE", "不用设：闸恒开；要跳过只在测试里 monkeypatch ops.index_gate.enabled")
    return True


def needed(steps) -> bool:
    return any(s in STEPS for s in steps or ())


def _missing_fonts() -> list[str]:
    from .._cv import core_font_files as fp
    return [m.get("path", "?") for m in fp.missing()]


def state() -> dict:
    """本机现状（只读）：`{current, published, fonts_missing, ok}`；算不出来 → 抛。"""
    from .._cv import clustering_emb_pack as emb_pack
    published = sorted(m["version"] for m in emb_pack.manifests())
    current = emb_pack.version_of(emb_pack.current_spec())
    miss = _missing_fonts()
    return {"current": current, "published": published, "fonts_missing": miss,
            "ok": not miss and current in published}


def ensure(log=print, fetch=None) -> dict:
    """先补字体、再核版本；通过返回 state，否则抛 IndexGateError（说明哪一步不行）。"""
    try:
        st = state()
    except Exception as e:  # noqa: BLE001 —— 算不出来也不放行：不知道对不对就不出包
        raise IndexGateError(f"罕见字索引版本算不出来（{type(e).__name__}: {e}）；"
                             f"先 guji font fetch、guji model fetch，仍不行报 CV0") from e
    if st["fonts_missing"]:
        log(f"  罕见字索引检查：缺 {len(st['fonts_missing'])} 个字体档，先 guji font fetch", flush=True)
        try:
            if fetch is None:
                from .._cv import ops_model_blobs as mb
                fetch = mb.fetch_registry
            r = fetch("font")
            if r.get("not_in_r2"):
                log(f"  ⚠️ R2 上没有 {len(r['not_in_r2'])} 个字体档", file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            raise IndexGateError(f"缺字体 {len(st['fonts_missing'])} 个且取不回（{type(e).__name__}: {e}）；"
                                 f"设好令牌后 guji font fetch，再出包") from e
        st = state()
    if st["fonts_missing"]:
        raise IndexGateError(f"字体仍缺 {len(st['fonts_missing'])} 个（{', '.join(st['fonts_missing'][:3])}…）；"
                             f"guji font fetch 没取全，不出包（残缺字体会建出残缺罕见字索引）")
    if st["current"] not in st["published"]:
        raise IndexGateError(f"罕见字索引版本对不上发布版：本机 {st['current']}，已发布 {', '.join(st['published']) or '无'}。"
                             f"多半是字体、模型或渲染代码与发布版不同；先 guji font fetch／guji model fetch，"
                             f"再 guji cache pull-rare-index --charset unicode-cjk-ab 核对；仍不行报 CV0，不要往下现建")
    return st


def check(steps, log=print) -> dict | None:
    """pipeline 起跑前调：不用罕见字索引的单、或关了闸 → None。"""
    if not enabled() or not needed(steps):
        return None
    st = ensure(log=log)
    log(f"  罕见字索引：{st['current']}（与发布版一致，字体齐）", flush=True)
    return st


_STAMP: dict = {}


def stamp(book: str | None = None) -> dict:
    """写进包 manifest 的 `rare_index`：版本、是否与发布版一致、缺字体数。算不出来也记（`unknown`），不抛。"""
    if _STAMP:
        return {**_STAMP, **({"tables": _BOOK_STAMP[book]} if book in _BOOK_STAMP else {})}
    try:
        st = state()
        _STAMP.update({"version": st["current"], "published": st["published"],
                       "fonts_missing": len(st["fonts_missing"]), "ok": st["ok"]})
    except Exception as e:  # noqa: BLE001
        return {"unknown": f"{type(e).__name__}: {e}"[:200]}
    return {**_STAMP, **({"tables": _BOOK_STAMP[book]} if book in _BOOK_STAMP else {})}


# ── 内容核对（不只比版本号：康熙漏认 5 格的包，标记也是发布版，索引却可能残缺）──────────────

#: 与发布包（int8，最大差约 0.004）逐行比的容差；残缺字体少一档，均值向量差远大于此
ROW_TOL = 0.02


def verify_table(f, cs, pack, tol: float = ROW_TOL) -> dict:
    """一张罕见字索引 `emb_<key>.npz` 对发布包：条数、包内字的行向量、校验值。

    → `{file, n, expect, digest, bad_rows, missing, ok, why}`。条数＝字表字数−包里记渲染失败的字；
    字表里在包里的字，行向量与包差都 ≤ tol；包外的字（现算的）只核有行。"""
    import hashlib
    import numpy as np
    from pathlib import Path
    f = Path(f)
    out = {"file": f.name, "n": 0, "expect": 0, "digest": None, "bad_rows": 0, "missing": 0, "ok": False, "why": ""}
    want = [c for c in cs if c not in pack.failed]
    out["expect"] = len(want)
    if not f.exists():
        out["why"] = "索引文件不在"
        return out
    z = np.load(f, allow_pickle=False)
    mat, names = z["mat"], [str(x) for x in z["chars"]]
    out["n"] = len(names)
    h = hashlib.sha1("".join(names).encode("utf-8"))
    h.update(np.ascontiguousarray(mat.astype(np.float32)).tobytes())
    out["digest"] = h.hexdigest()[:16]
    have = {c: i for i, c in enumerate(names)}
    miss = [c for c in want if c not in have]
    out["missing"] = len(miss)
    bad = 0
    ref = pack.index
    idx = [(have[c], ref[c]) for c in want if c in have and c in ref]
    if idx:
        a = mat[[i for i, _ in idx]].astype(np.float32)
        b = pack.mat[[j for _, j in idx]].astype(np.float32)
        bad = int((np.abs(a - b).max(axis=1) > tol).sum())
    out["bad_rows"] = bad
    out["ok"] = not miss and not bad and len(names) == len(want)
    if not out["ok"]:
        out["why"] = f"条数 {len(names)}/{len(want)}，缺 {len(miss)} 字，行向量与发布包不符 {bad} 行（疑用残缺字体建的）"
    return out


def table_source(f, pack) -> str:
    """索引表怎么来的：旁边 `.source.json` 记着发布版向量包版本 → 「拉取」；没有 → 「现建」（cv 现算的）。"""
    import json
    from pathlib import Path
    try:
        side = json.loads(Path(str(f) + ".source.json").read_text(encoding="utf-8"))
        if side.get("emb") == pack.version:
            return "拉取"
    except (OSError, ValueError):
        pass
    return "现建"


def pull_missing(book: str, pack=None, log=print) -> list[str]:
    """盘上缺的索引表先从发布版向量包落成（fp32，与现建逐位相同；没有 torch 的机器也能做）。
    字表里有包外的字（要现算）→ 这张不落，留给 cv 现建，建完出包前再核。返回落成的表名。"""
    import json
    from .._cv import book_charsets, book_corpus
    from .._cv import clustering_cnn_candidates as cc
    from .._cv import clustering_emb_pack as emb_pack
    pack = pack or emb_pack.load_current(precision="fp32")
    if pack is None:
        return []
    inst = cc.CnnCandidates(ckpt=cc.DEFAULT_CKPT)
    cs_base, cs_esc, _ = book_charsets(book, book_corpus(book))
    done = []
    for name, cs in (("base", cs_base), ("escalate", cs_esc)):
        if not cs:
            continue
        _k, f, _x = inst.emb_index_key(cs)
        if f.exists():
            continue
        try:
            mat, names = pack.materialize(cs, None)
        except KeyError as e:
            log(f"  罕见字索引 {name}：有字不在发布包里，留给 cv 现建，出包前再核（{str(e)[:60]}）", flush=True)
            continue
        if not len(names):
            continue
        cc._save_emb_index(f, mat, names)
        f.with_name(f.name + ".source.json").write_text(
            json.dumps({"emb": pack.version, "precision": "fp32"}, ensure_ascii=False) + "\n", encoding="utf-8")
        log(f"  罕见字索引 {name}：从发布包 {pack.version} 拉取落成 {len(names)} 字", flush=True)
        done.append(name)
    return done


def verify_book(book: str, pack=None) -> list[dict]:
    """某册要用的两档罕见字索引（base／escalate）逐张核；盘上还没有的不核（返回 why=索引文件不在）。"""
    from .._cv import book_charsets, book_corpus
    from .._cv import clustering_cnn_candidates as cc
    from .._cv import clustering_emb_pack as emb_pack
    if pack is None:
        pack = emb_pack.load_current(precision="int8")
        if pack is None:
            raise IndexGateError("拉不到发布版向量包，没法核索引内容（guji cache pull-rare-index 看详情）")
    inst = cc.CnnCandidates(ckpt=cc.DEFAULT_CKPT)
    cs_base, cs_esc, _ = book_charsets(book, book_corpus(book))
    res = []
    for name, cs in (("base", cs_base), ("escalate", cs_esc)):
        if not cs:
            continue
        _k, f, _x = inst.emb_index_key(cs)
        r = verify_table(f, cs, pack)
        r["table"] = name
        r["source"] = table_source(f, pack)
        res.append(r)
    return res


def check_book(book: str, log=print) -> list[dict]:
    """起跑前（索引已备好之后）调：内容对不上发布包 → 抛 IndexGateError。不用罕见字索引或关了闸另算。"""
    if not enabled():
        return []
    try:
        pull_missing(book, log=log)
    except Exception as e:  # noqa: BLE001 —— 拉不成就留给 cv 现建，出包前再核
        log(f"  罕见字索引：拉取失败（{type(e).__name__}: {e}），留给 cv 现建，出包前再核", flush=True)
    res = verify_book(book)
    bad = [r for r in res if not r["ok"] and r["why"] != "索引文件不在"]
    for r in res:
        log(f"  罕见字索引内容 {r['table']}：{r['n']}/{r['expect']} 行，校验 {r['digest']}"
            f"{'' if r['ok'] else '（' + r['why'] + '）'}", flush=True)
    if bad:
        raise IndexGateError("罕见字索引内容与发布包不符，不出包：" + "；".join(f"{r['table']} {r['why']}" for r in bad)
                             + "。删掉该 emb_*.npz 后 guji cache pull-rare-index --book 重落，或报 CV0")
    return res


def verify_for_pack(book: str, log=print) -> list[dict]:
    """存包前（跑完之后）再核一次内容：真由 cv 现建的表、跑批中途被换掉的表都在这里拦。
    不符 → IndexGateError（不存包）；表不在盘上不算错（没用到）。记 `_BOOK_STAMP`，manifest 写条数、校验值、来路。"""
    if not enabled():
        return []
    res = verify_book(book)
    bad = [r for r in res if not r["ok"] and r["why"] != "索引文件不在"]
    if bad:
        raise IndexGateError("存包前核罕见字索引内容不符，不存包：" + "；".join(
            f"{r['table']}（{r['source']}）{r['why']}" for r in bad))
    _BOOK_STAMP[book] = [{k: r[k] for k in ("table", "n", "expect", "digest", "source")}
                         for r in res if r["ok"]]
    return res


_BOOK_STAMP: dict = {}
