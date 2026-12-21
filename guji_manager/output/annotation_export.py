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

_DIGIT = {c: i + 1 for i, c in enumerate("一二三四五六七八九")} | {"十": 10}
_KEY = re.compile(r"^(\d+):(\d+):(-?[1-9]\d*)([ab]{0,2})(?:\.([1-9]))?$")


def stroke_value(text: str) -> int | None:
    """圈内数字字 → 笔画数：十＝10，十＋x＝10＋x，x＋十＝10x，单字＝本身；解不成 1–60 返回 None。同 cv `seg.ring_read.text_value`。"""
    if not text or any(c not in _DIGIT for c in text):
        return None
    if len(text) == 1:
        v = _DIGIT[text]
    elif len(text) == 2 and text[0] == "十" and text[1] != "十":
        v = 10 + _DIGIT[text[1]]
    elif len(text) == 2 and text[1] == "十":
        v = 10 * _DIGIT[text[0]]
    else:
        return None
    return v if 1 <= v <= 60 else None


def _cv_key(cell_id: str) -> str:
    """`册:页:列:格[ab]` → char 的格位 key `页:列:格[ab]`（叠格不在这里：叠写的圈按 `.1/.2` 另找）。"""
    return ":".join(cell_id.split(":")[1:])


def frames_of(chars) -> list[dict]:
    """cell_shrink 的 char_index 视图 → 本页的框：[{kind, group, cells:[CV 格 id…]}]，按组内位置排，页内读序（列号、首格）。"""
    groups: dict[tuple[str, int, int], list] = {}
    for col in chars.columns:
        for ch in col.chars:
            fr = getattr(ch, "in_frame", None)
            if not isinstance(fr, dict) or "kind" not in fr:
                continue
            if fr.get("weak"):                 # cv `frame_detect.recall` 二遍放宽才找到的框（误报率高）：只用来抹框线、进 cord fr，不进标注层
                continue
            groups.setdefault((fr["kind"], int(fr.get("group", 0)), col.col), []).append((int(fr.get("pos", 0)), ch.id))
    out = []
    for (kind, gi, colno), mem in groups.items():
        mem.sort()
        out.append({"kind": kind, "group": gi, "col": colno, "cells": [i for _, i in mem]})
    return out


def build(char: dict, frames_by_page: dict[int, list[dict]], *, source: str = "cv:frame_detect",
          old_doc: dict | None = None, decisions: list[dict] | None = None) -> dict | None:
    """char（已导出的 char.json dict，每格有 u）＋各页的框 → annotation.json dict；一条都没有 → None。

    人＞cv（用户 12-20）：``old_doc``（book-text 里现有的标注层）里 `source=human:*` 的条目、``decisions``（网站票的格式决定，
    `annotation_merge.decisions_from_votes`）都压过重叠的 cv 条目，重导不丢。"""
    doc = _build_cv(char, frames_by_page, source=source)
    if old_doc is None and not decisions:
        return doc
    from .annotation_merge import apply_decisions, human_entries_as_decisions
    ds = human_entries_as_decisions(old_doc, char) + list(decisions or [])
    return apply_decisions(doc, char, ds)[0] if ds else doc


def _build_cv(char: dict, frames_by_page: dict[int, list[dict]], *, source: str = "cv:frame_detect") -> dict | None:
    items: list[dict] = []
    for pg in char.get("pages") or []:
        pn = pg["page"]
        flat = [c for col in pg["columns"] for c in col["cells"]]
        idx = {c["a"]: i for i, c in enumerate(flat)}
        found = []
        for fr in frames_by_page.get(pn) or []:
            if fr["kind"] not in ("circle", "shuming"):
                continue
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
            i0, i1 = idx[keys[0]], idx[keys[-1]]
            if i1 < i0 or any(idx[k] != i0 + n for n, k in enumerate(keys)):
                continue                                         # 框内格不连续（有格没导出）：不冒险标
            span = flat[i0:i1 + 1]
            if any("u" not in c for c in span):
                continue
            text = "".join(c["c"] for c in span)
            if not text or any(c["c"] in ("□", "〓") for c in span):
                continue
            found.append((i0, fr, span, text))
        for i0, fr, span, text in sorted(found, key=lambda x: x[0]):
            it = {"id": f"n{len(items) + 1:05d}", "type": "frame", "kind": fr["kind"]}
            if fr["kind"] == "circle":
                if text == "增":
                    it["role"] = "zeng"
                elif stroke_value(text) is not None:
                    it["role"] = "stroke_count"
            it.update({"text": text, "anchor": {"start": span[0]["a"], "end": span[-1]["a"]},
                       "u_start": int(span[0]["u"]), "u_end": int(span[-1]["u"]), "source": source})
            items.append(it)
    if not items:
        return None
    from ..formats.guji_char_cord import ANNOTATION_SCHEMA_URL
    return {"$schema": ANNOTATION_SCHEMA_URL, "book_id": char["book_id"], "volume": char["volume"], "annotations": items}


def read_frames(store, book: str, pages) -> dict[int, list[dict]]:
    """各页产物里的框（cell_shrink 字块的 in_frame；没开框检测的册恒空）。"""
    from .._cv import steps as _steps  # noqa: F401 —— 注册各步的产物种类（读 char_index 视图要用），单独调本函数时也要
    from .._cv import page_key, read_view
    out: dict[int, list[dict]] = {}
    for p in pages:
        chars = read_view(store, book, "cell_shrink", page_key(int(p)), "char_index")
        if chars is not None:
            fr = frames_of(chars)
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
