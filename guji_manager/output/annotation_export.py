# -*- coding: utf-8 -*-
"""CV 找到的框（`in_frame`：书名框 shuming、圈 circle）→ book-text 的标注层 `NNN.annotation.json`（guji-format spec 11）。

只在 `guji_format_export --format char-cord` 带字格身份账（char v0.6+，每格有 u）时写。**从已导出的 char 取字与 u**，
不从 cv 的识字结果取：标注的 `text` 必须等于锚点之间各格 `c` 拼起来的字（校验器 F-OV-21 核），框的位置才由 cv 给。

- 圈（`kind=circle`）：圈内一个 CV 格（一个叠写的圈已被导成 `.1/.2` 两格，锚点起 `.1`、止 `.2`）。
  `role`：圈内字是数字（二…十、十一…）→ `stroke_count`（部外画；解不成 1–60 不写）；是「增」→ `zeng`；其余（流水线还没认对的）不写 role。
- 书名框（`kind=shuming`）：框内连续几格，锚点首尾；`text` 是框内字。
- 条目 id `n00001…` 按读序编；**重导不保证同号**（还没有像 u 那样的账；没有别处引用它，待有引用方再做 `--prev-annotation`）。

没有框的页不出条目；整册都没有 → 不写文件（并删掉同名旧文件）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .annotation_merge import apply_decisions, apply_glyph_marks, human_entries_as_decisions, human_glyph_marks, stroke_value  # noqa: F401 —— stroke_value 在 merge 里定义（避免 export↔merge 成环），这里原名转出

_KEY = re.compile(r"^(\d+):(\d+):(-?[1-9]\d*)([ab]{0,2})(?:\.([1-9]))?$")


def _cv_key(cell_id: str) -> str:
    """`册:页:列:格[ab]` → char 的格位 key `页:列:格[ab]`（叠格不在这里：叠写的圈按 `.1/.2` 另找）。"""
    return ":".join(cell_id.split(":")[1:])


RING_MIN_SCORE = 0.6          # 圈内读字分数下限：低于它的圈不进 cv 标注层


def options(ws=None) -> dict:
    """按书的标注层开关（工作区 `workspace.yaml` 的 `annotation:`；ws 缺省取环境变量 GUJI_WORKSPACE；读不到＝全缺省）：

    - `keep_all_frames: true`：**只给人看过图的册开**（康熙 04 等）。cv 找到的框一律进标注层——
      ①recall 二遍放宽的 weak 框也进（抽看是真框）；②圈不看圈内读字分数；③圈内字没认成笔画数／增的也标圈（不写 role，text＝书文现字，
      圈内数字另走圈内数字识别线）；④书名框跨 a→b 小行的续框（读序里 u 不连续）收进 parts。
    - `not_frames: ["04:109:6:24b", …]`：看图判定不是框（假圈）的 CV 格 id，开了 keep_all_frames 也不标。
    - `weak_frames_ok: ["04:12:2:24a", …]`：写了它（哪怕是空表），weak 书名框只标含其中某格的（人逐个看过图确认是真框的）；
      不写＝weak 框全标。圈不受它管。
    缺省（没写）＝旧口径，别的书一字不变。返回 {"keep_all": bool, "exclude": frozenset[str], "weak_ok": frozenset[str] | None}。"""
    import os
    root = ws if ws is not None else os.environ.get("GUJI_WORKSPACE")
    out = {"keep_all": False, "exclude": frozenset(), "weak_ok": None}
    try:
        f = Path(root) / "workspace.yaml" if root else None
        if f is None or not f.exists():
            return out
        import yaml
        d = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("annotation") or {}
        out["keep_all"] = bool(d.get("keep_all_frames"))
        out["exclude"] = frozenset(str(x) for x in d.get("not_frames") or [])
        if "weak_frames_ok" in d:
            out["weak_ok"] = frozenset(str(x) for x in d.get("weak_frames_ok") or [])
    except Exception:  # noqa: BLE001 —— 配置读不到就按旧口径
        pass
    return out


def frames_of(chars, confirmed: frozenset[str] | set[str] = frozenset(), *, keep_all: bool = False) -> list[dict]:
    """cell_shrink 的 char_index 视图 → 本页的框：[{kind, group, cells:[CV 格 id…]}]，按组内位置排，页内读序（列号、首格）。

    跨小行／跨列续框（cv `frame_detect.seam_open`，书名框 `in_frame` 带 `fid`／`part`）：同 `fid` 的各片合成一个框，
    格按片序（`part`）、片内按 `pos` 排；没带 `fid` 的（关着 seam_open、圈）仍按 (kind, group, 列) 归。
    框带 `pgedge`（'prev'｜'next'，框接上一页／下一页）的，框 dict 也带 `pgedge`，跨页配对在 `_build_cv`。
    `confirmed`：圈内字已有人／看图确认的 CV 格 id（叠格：`.1/.2` 的确认折回整格 id）；这些圈即使读数分低于 `RING_MIN_SCORE` 也进标注层。
    `keep_all`（`options()` 的按书开关）：weak 框、低分圈也留。"""
    groups: dict[tuple, list] = {}
    edges: dict[tuple, set] = {}
    strong: dict[tuple, bool] = {}
    opens: dict[tuple, dict] = {}
    for col in chars.columns:
        for ch in col.chars:
            fr = getattr(ch, "in_frame", None)
            if not isinstance(fr, dict) or "kind" not in fr:
                continue
            if fr.get("weak") and not keep_all:  # cv `frame_detect.recall` 二遍放宽才找到的框（误报率高）：只用来抹框线、进 cord fr，不进标注层
                continue
            rg = fr.get("ring")
            if fr["kind"] == "circle" and isinstance(rg, dict) and float(rg.get("score") or 0) < RING_MIN_SCORE and ch.id not in confirmed and not keep_all:
                continue                       # 圈内读字分数低（<0.6）：不自动放进标注层，留给判字卡预选＋读者确认（CV0 12-22）
            if fr.get("fid") is not None:
                key = (fr["kind"], "fid", int(fr["fid"]))
                order = (int(fr.get("part", 0)), int(fr.get("pos", 0)))
            else:
                key = (fr["kind"], int(fr.get("group", 0)), col.col)
                order = (0, int(fr.get("pos", 0)))
            groups.setdefault(key, []).append((order, col.col, ch.id))
            strong[key] = strong.get(key, False) or not fr.get("weak")
            opens.setdefault(key, []).append((order, bool(fr.get("top_open") or fr.get("cont") == "prev"), bool(fr.get("bottom_open") or fr.get("cont") == "next")))
            if fr.get("pgedge") in ("prev", "next"):          # cv 12-22：开口片在本页第一行头（prev）／最后一行尾（next），框接邻页
                edges.setdefault(key, set()).add(fr["pgedge"])
    out = []
    for key, mem in groups.items():
        mem.sort()
        kind = key[0]
        g = {"kind": kind, "group": 0 if key[1] == "fid" else key[1], "col": mem[0][1], "cells": [i for _, _, i in mem]}
        if keep_all and not strong.get(key):
            g["weak"] = True           # 整框都是 recall 二遍放宽找到的（`weak_frames_ok` 要逐个核）
        if keep_all:
            o = sorted(opens.get(key, []))
            if o and o[0][1]:
                g["open_head"] = True      # 框首片在片首开口（框接上一小行／上一列）
            if o and o[-1][2]:
                g["open_tail"] = True      # 框末片在片尾开口（框接下一小行／下一列）
        if keep_all and key[1] == "fid":
            g["fid"] = key[2]          # 带 fid 的框，_page_found 才会把跨行／跨列续框的各片收成 parts（缺省口径不带，行为不变）
        if len(edges.get(key, ())) == 1:                  # 同一框两头都开到邻页（prev＋next 都有）的不配，宁缺
            g["pgedge"] = next(iter(edges[key]))
        out.append(g)
    return out


def build(char: dict, frames_by_page: dict[int, list[dict]], *, source: str = "cv:frame_detect",
          old_doc: dict | None = None, decisions: list[dict] | None = None,
          keep_all: bool = False, exclude: frozenset[str] | set[str] = frozenset(),
          weak_ok: frozenset[str] | set[str] | None = None) -> dict | None:
    """char（已导出的 char.json dict，每格有 u）＋各页的框 → annotation.json dict；一条都没有 → None。

    人＞cv（用户 12-20）：``old_doc``（book-text 里现有的标注层）里 `source=human:*` 的条目、``decisions``（网站票的格式决定，
    `annotation_merge.decisions_from_votes`）都压过重叠的 cv 条目，重导不丢。"""
    doc = _build_cv(char, frames_by_page, source=source, keep_all=keep_all, exclude=exclude, weak_ok=weak_ok)
    if old_doc is None and not decisions:
        return doc
    ds = human_entries_as_decisions(old_doc, char) + list(decisions or [])
    doc = apply_decisions(doc, char, ds)[0] if ds else doc
    return apply_glyph_marks(doc, char, human_glyph_marks(old_doc))[0]       # 字形标注（异体字形／磨损污渍）重导带回


def refresh_by_u(old_doc: dict | None, char: dict) -> dict | None:
    """新包没有框信息时沿用旧标注层：每条（含 parts 各片）按 u 在新 char 里重取 anchor、text；u 在新 char 里没有的条目去掉。"""
    if not old_doc:
        return None
    from .annotation_merge import flat_cells
    by_u = {c["u"]: c for c in flat_cells(char) if isinstance(c.get("u"), int)}
    order = {c["u"]: i for i, c in enumerate(flat_cells(char)) if isinstance(c.get("u"), int)}
    flat = flat_cells(char)
    out = []
    for e in old_doc.get("annotations") or []:
        segs = [(e.get("u_start"), e.get("u_end"))] + [(q.get("u_start"), q.get("u_end")) for q in e.get("parts") or []]
        if any(a not in by_u or b not in by_u or order[a] > order[b] for a, b in segs):
            continue
        e = {k: v for k, v in e.items() if k != "parts"} | {}
        e2 = dict(e)
        a, b = segs[0]
        e2["anchor"] = {"start": by_u[a]["a"], "end": by_u[b]["a"]}
        text = "".join(c["c"] for c in flat[order[a]:order[b] + 1])
        if len(segs) > 1:
            parts = []
            for qa, qb in segs[1:]:
                parts.append({"anchor": {"start": by_u[qa]["a"], "end": by_u[qb]["a"]}, "u_start": qa, "u_end": qb})
                text += "".join(c["c"] for c in flat[order[qa]:order[qb] + 1])
            e2["parts"] = parts
        e2["text"] = text
        out.append(e2)
    if not out:
        return None
    return {**old_doc, "annotations": out}


def _page_found(pg: dict, frames: list[dict], *, keep_all: bool = False, exclude: frozenset[str] | set[str] = frozenset(),
                weak_ok: frozenset[str] | set[str] | None = None) -> tuple[list[dict], list[dict]]:
    """一页的框 → (本页 flat 格表, [{i0, i1, fr, span}])；框内格不连续、缺 u、含 □〓的不要（不冒险标）。"""
    flat = [c for col in pg["columns"] for c in col["cells"]]
    idx = {c["a"]: i for i, c in enumerate(flat)}
    found = []
    for fr in frames:
        if fr["kind"] not in ("circle", "shuming"):
            continue
        if exclude and any(cid in exclude for cid in fr["cells"]):
            continue                                         # 看图判定不是框的格（假圈）
        if weak_ok is not None and fr.get("weak") and fr["kind"] == "shuming" and not any(cid in weak_ok for cid in fr["cells"]):
            continue                                         # weak 框只标人看过图确认的（workspace.yaml annotation.weak_frames_ok）
        keys = []
        for cid in fr["cells"]:
            k = _cv_key(cid)
            if k in idx:
                keys.append(k)
            else:                                           # 叠写的圈：整格已拆成 k.1、k.2…
                keys += [x["a"] for x in flat if x["a"].startswith(k + ".")]
        keys = [k for k in keys if k in idx]
        if not keys:
            continue
        # 切成读序连续的几段：一段＝普通框；多段（跨列框，12-21 定方案 A）＝首段进 anchor、其余进 parts，
        # 只收书名框、各段都严格递增连续、不重叠；有格没导出（中间缺格）的整框不冒险标
        runs: list[list[str]] = [[keys[0]]]
        ok = True
        for k in keys[1:]:
            if idx[k] == idx[runs[-1][-1]] + 1:
                runs[-1].append(k)
            elif fr["kind"] == "shuming" and fr.get("fid") is not None and (idx[k] > idx[runs[-1][-1]] or keep_all):
                # keep_all：a 行末→b 行首的续框，读序里 b 行首格在 a 行末格之前（u 不连续、格序倒着），框的片序（part）才是读序，照片序收
                runs.append([k])
            else:
                ok = False
                break
        if ok and len(runs) > 1:
            seen = [idx[x] for r in runs for x in r]
            ok = len(seen) == len(set(seen))                 # 各片不能重叠
            if ok and keep_all:
                runs.sort(key=lambda r: idx[r[0]])           # 标注的 anchor／parts 须按 char 读序（u）递增（book-text F-OV-21）；text 随 char 的字序
        if not ok:
            continue                                         # 框内格不连续（有格没导出）：不冒险标
        spans = [flat[idx[r[0]]:idx[r[-1]] + 1] for r in runs]
        if any("u" not in c for sp in spans for c in sp):
            continue
        if not any(c["c"] for sp in spans for c in sp) or any(c["c"] in ("□", "〓") for sp in spans for c in sp):
            continue
        span = spans[0]
        found.append({"i0": idx[runs[0][0]], "i1": idx[runs[0][-1]], "fr": fr, "span": span, "parts": spans[1:]})
    if keep_all:
        found = _join_open_pieces(found, flat)
    return flat, found


def _join_open_pieces(found: list[dict], flat: list[dict]) -> list[dict]:
    """同一页里读序紧挨着的两条书名框，前一条末片开口（open_tail）或后一条首片开口（open_head），就是 cv 把一个跨小行／跨列的框
    切成了两个 fid（seam_open 没配上）：合成一条（只在 keep_all；框的两头都没开口的紧挨框仍分开，可能真是两个书名）。
    还要真在接缝上：换列（前一条末格在上一列、后一条首格在下一列），或同一列里从 a 行底（格号大）接到 b 行顶（格号落差 ≥ 3）；
    同列里格号相近的 a／b 两行并排各有各的框（《廣韻》《渠玉》），不是一个框。"""
    def seam(a: dict, b: dict) -> bool:
        pa, pb = flat[a["i1"]]["a"].split(":"), flat[b["i0"]]["a"].split(":")
        if pa[:2] != pb[:2]:
            return True                                       # 换列（或换页）
        ra, rb = int(re.match(r"\d+", pa[2]).group()), int(re.match(r"\d+", pb[2]).group())
        return ra - rb >= 3
    found = sorted(found, key=lambda f: f["i0"])
    out: list[dict] = []
    for f in found:
        p = out[-1] if out else None
        if (p and p["fr"]["kind"] == "shuming" and f["fr"]["kind"] == "shuming" and not p.get("parts") and not f.get("parts")
                and not p["fr"].get("pgedge") and not f["fr"].get("pgedge")
                and f["i0"] == p["i1"] + 1 and (p["fr"].get("open_tail") or f["fr"].get("open_head")) and seam(p, f)):
            p["span"] = p["span"] + f["span"]
            p["i1"] = f["i1"]
            p["fr"] = {**p["fr"], "open_tail": f["fr"].get("open_tail")}
            continue
        out.append(f)
    return out


def _join_pages(pages: list[tuple[int, list[dict], list[dict]]]) -> None:
    """跨页续框（cv `in_frame.pgedge`，12-22）：页 N 的 pgedge='next' 片与页 N+1 的 pgedge='prev' 片，页号连续、两页各恰一片、
    N 页那片收在本页最后一格、N+1 页那片从本页第一格起（位置天然唯一），就合成一个标注（锚点跨两页；中间不夹别的格）。
    配不上的保持原样（各片单独成条）。合并后落在 N 页那条里，N+1 页那片从它页的 found 里去掉。"""
    for (pa, flat_a, fa), (pb, flat_b, fb) in zip(pages, pages[1:]):
        if pb != pa + 1:
            continue
        tails = [f for f in fa if f["fr"]["kind"] == "shuming" and f["fr"].get("pgedge") == "next" and f["i1"] == len(flat_a) - 1]
        heads = [f for f in fb if f["fr"]["kind"] == "shuming" and f["fr"].get("pgedge") == "prev" and f["i0"] == 0]
        if len(tails) != 1 or len(heads) != 1:
            continue
        t, h = tails[0], heads[0]
        t["span"] = t["span"] + h["span"]
        t["parts"] = list(t.get("parts") or []) + list(h.get("parts") or [])     # 头片自己还有跨列／a→b 的后续片（只在 keep_all 才有 parts）
        t["fr"] = {**t["fr"], "pgedge": None}
        fb.remove(h)


def _build_cv(char: dict, frames_by_page: dict[int, list[dict]], *, source: str = "cv:frame_detect",
              keep_all: bool = False, exclude: frozenset[str] | set[str] = frozenset(),
              weak_ok: frozenset[str] | set[str] | None = None) -> dict | None:
    items: list[dict] = []
    pages = []
    for pg in char.get("pages") or []:
        flat, found = _page_found(pg, frames_by_page.get(pg["page"]) or [], keep_all=keep_all, exclude=exclude, weak_ok=weak_ok)
        pages.append((pg["page"], flat, found))
    _join_pages(pages)
    for pn, flat, found in pages:
        for f in sorted(found, key=lambda x: x["i0"]):
            fr, span = f["fr"], f["span"]
            text = "".join(c["c"] for c in span)
            it = {"id": f"n{len(items) + 1:05d}", "type": "frame", "kind": fr["kind"]}
            if fr["kind"] == "circle":
                if text == "增":
                    it["role"] = "zeng"
                elif stroke_value(text) is not None:
                    it["role"] = "stroke_count"
                elif text != "増" and not (keep_all and len({c["a"].split(".")[0] for c in span}) == 1):
                    continue                   # 圈里既不是笔画数也不是「增」：多半是把字形偏圆处误认成圈，不自动标
                    #                          （keep_all＝这册人看过图确认是真圈：照标，不写 role，圈内数字认错另走圈内数字线）
            if f.get("parts"):
                text += "".join(c["c"] for sp in f["parts"] for c in sp)
            it.update({"text": text, "anchor": {"start": span[0]["a"], "end": span[-1]["a"]},
                       "u_start": int(span[0]["u"]), "u_end": int(span[-1]["u"]), "source": source})
            if f.get("parts"):
                it["parts"] = [{"anchor": {"start": sp[0]["a"], "end": sp[-1]["a"]}, "u_start": int(sp[0]["u"]), "u_end": int(sp[-1]["u"])}
                               for sp in f["parts"]]
            items.append(it)
    if not items:
        return None
    from ..formats.guji_char_cord import ANNOTATION_SCHEMA_URL
    return {"$schema": ANNOTATION_SCHEMA_URL, "book_id": char["book_id"], "volume": char["volume"], "annotations": items}


def read_frames(store, book: str, pages, confirmed: frozenset[str] | set[str] = frozenset(), *, keep_all: bool = False) -> dict[int, list[dict]]:
    """各页产物里的框（cell_shrink 字块的 in_frame；没开框检测的册恒空）。"""
    from .._cv import steps as _steps  # noqa: F401 —— 注册各步的产物种类（读 char_index 视图要用），单独调本函数时也要
    from .._cv import page_key, read_view
    out: dict[int, list[dict]] = {}
    for p in pages:
        chars = read_view(store, book, "cell_shrink", page_key(int(p)), "char_index")
        if chars is not None:
            fr = frames_of(chars, confirmed, keep_all=keep_all)
            if fr:
                out[int(p)] = fr
    return out


def write(path: Path, doc: dict | None) -> bool:
    """写（或删）`NNN.annotation.json`；返回有没有写。"""
    if doc is None:
        path.unlink(missing_ok=True)
        return False
    from ..formats.guji_char_cord import validate
    errs = validate(doc, "annotation")
    if errs:
        raise ValueError(f"{path.name} 过不了 schema：{errs[:3]}")
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return True
