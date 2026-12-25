# -*- coding: utf-8 -*-
"""网站读者在判字卡上标的「字外的框」（票里的 `fmt`）→ 合进 book-text 标注层 `NNN.annotation.json`（guji-format spec 11）。

判字分「识字」和「识格式」两件独立的事（用户 12-20）：字写进 char，框记在标注层；框的来源有两个，**人＞cv**：

- cv `frame_detect` 找到的框，由 `annotation_export.build` 在导出时写（`source=cv:frame_detect`）；
- 读者在卡上认可、改动、补标或撤销的框，由本模块按 u 合进现有标注层（`source=human:<投票人>`）。

票上的 `fmt`（`edge-functions/api/cellreview.js validateFmt`）：`{kind: none|circle|shuming|square|other, role?, span?, note?}`。
`kind=none` ＝ 读者认为这一格没有框，撤掉盖住这一格的 cv 框（人写的框不会被 cv 覆盖：重导时 `preserve_human` 把它带回）。
纯函数，不读写文件、不碰网络；落文件的是 `fmt_land.py`。
"""
from __future__ import annotations

import re

_DIGIT = {c: i + 1 for i, c in enumerate("一二三四五六七八九")} | {"十": 10}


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


KINDS = ("circle", "shuming", "square", "other")
ROLES = ("stroke_count", "zeng")
HUMAN = "human:"


def public_who(by) -> str:
    """出处里写的「谁」：book-text 是公开仓，会员号、匿名号（带冒号的 member:／anon: 之类）不许进文件，一律写 web。
    只留不带冒号的项目／会话名（如 KX）。（12-23 康熙 04 标注层的出处里漏了会员号）"""
    b = str(by or "").strip()
    return b if b and ":" not in b else "web"
_STACK = re.compile(r"^(.*)\.([1-9])$")          # 格位 a 末尾 .n ＝ 叠格（一个圈里叠写的两个字，各有 u）
SKIP_CHARS = ("□", "〓")                           # 阙文、图片格上不挂框（同 annotation_export.build）


def flat_cells(char: dict) -> list[dict]:
    """char 的所有格按读序（页、列、格）摊平。"""
    return [c for pg in char.get("pages") or [] for col in pg.get("columns") or [] for c in col.get("cells") or []]


def decisions_from_votes(votes: list[dict]) -> list[dict]:
    """网站票 → 格式决定：只收带 `fmt` 且带 u 的票，同一个 u 留最新一张。返回 [{u, fmt, by, ts}]（按 ts 升序）。
    哪些投票人算数（会员／本人）由调用方先筛。"""
    best: dict[int, dict] = {}
    for v in votes:
        fmt, u = v.get("fmt"), v.get("u")
        if not isinstance(fmt, dict) or not isinstance(u, int) or isinstance(u, bool) or u <= 0:
            continue
        if fmt.get("kind") not in ("none", *KINDS):
            continue
        ts = int(v.get("ts") or 0)
        if u not in best or ts >= best[u]["ts"]:
            best[u] = {"u": u, "fmt": fmt, "by": str(v.get("by") or v.get("voter") or ""), "ts": ts}
    return sorted(best.values(), key=lambda d: (d["ts"], d["u"]))


#: 字形标注（type=glyph，spec 11 §3.3，2026-12-25）：kind → 票上的勾选字段（也是人裁事件 payload 的同名字段）
GLYPH_KINDS = {"variant": "approx", "worn": "no_glyph_lib"}


def glyph_marks_from_votes(votes: list[dict]) -> list[dict]:
    """网站票 → 字形标记 [{u, kinds:[variant|worn…], by, ts}]。调用方先筛好投票人（会员／本人）并补好 `u`、`by`。

    **以最新一票为准**（12-25 总管：用户重投同一格、去掉勾选＝撤掉，与「字外的框」选「无」一致）：每个 u 取最新一票 L，
    L 是定字票（choice=char）就按 L 自己的勾选算——没勾的种类 `kinds` 里没有，落地时撤掉该格的同类标注（`apply_glyph_marks`）；
    L 不是定字票（改判认不出等）不动。标记里 kinds 为空表示「最新票没勾任何一项」，仍然返回，让落地端撤旧条目。"""
    by_u: dict[int, list[dict]] = {}
    for v in votes:
        u = v.get("u")
        if isinstance(u, int) and not isinstance(u, bool) and u > 0:
            by_u.setdefault(u, []).append(v)
    out = []
    for u, vs in by_u.items():
        vs.sort(key=lambda x: int(x.get("ts") or 0))
        last = vs[-1]
        if last.get("choice") != "char" or not last.get("char"):
            continue
        kinds = [k for k, f in GLYPH_KINDS.items() if last.get(f) is True]
        out.append({"u": u, "kinds": kinds, "by": str(last.get("by") or last.get("voter") or ""), "ts": int(last.get("ts") or 0)})
    return sorted(out, key=lambda d: (d["ts"], d["u"]))


def human_glyph_marks(old_doc: dict | None) -> list[dict]:
    """旧标注层里人写的字形条目 → 标记（重导时带回）。"""
    by_u: dict[int, dict] = {}
    for it in (old_doc or {}).get("annotations") or []:
        if it.get("type") != "glyph" or not str(it.get("source", "")).startswith(HUMAN) or it.get("kind") not in GLYPH_KINDS:
            continue
        m = by_u.setdefault(int(it["u_start"]), {"u": int(it["u_start"]), "kinds": [], "by": str(it["source"])[len(HUMAN):], "ts": 0})
        m["kinds"].append(it["kind"])
    return list(by_u.values())


def apply_glyph_marks(doc: dict | None, char: dict, marks: list[dict]) -> tuple[dict | None, dict]:
    """把字形标记合进标注层：每格每种至多一条，已有同 kind 条目（不论谁写的）不动、不改号；
    阙文 □、图片格、没有 u 的不标。标记里没有的种类，撤掉该格**人写的**（source=human:*）同类条目（cv 写的、frame 不碰）。"""
    items: list[dict] = [dict(x) for x in ((doc or {}).get("annotations") or [])]
    flat = flat_cells(char)
    pos = {c["u"]: i for i, c in enumerate(flat) if isinstance(c.get("u"), int)}
    rep = {"added": 0, "unchanged": 0, "removed": 0, "skipped": []}
    next_id = max([int(x["id"][1:]) for x in items if re.fullmatch(r"n\d{5}", str(x.get("id")))] + [0]) + 1
    for m in sorted(marks, key=lambda d: (d.get("ts") or 0, d["u"])):
        i = pos.get(m["u"])
        if i is None:
            rep["skipped"].append((m["u"], "u 不在 book-text 现文本"))
            continue
        c = flat[i]
        gone = [it for it in items if it.get("type") == "glyph" and it.get("u_start") == m["u"] and it.get("kind") not in m["kinds"]
                and str(it.get("source", "")).startswith(HUMAN)]
        if gone:
            items = [it for it in items if it not in gone]
            rep["removed"] += len(gone)
        if c["c"] in SKIP_CHARS or c.get("fig") is not None:
            rep["skipped"].append((m["u"], "阙文或图片格"))
            continue
        for kind in m["kinds"]:
            if any(it.get("type") == "glyph" and it.get("kind") == kind and it.get("u_start") == c["u"] for it in items):
                rep["unchanged"] += 1
                continue
            items.append({"id": f"n{next_id:05d}", "type": "glyph", "kind": kind, "text": c["c"],
                          "anchor": {"start": c["a"], "end": c["a"]}, "u_start": int(c["u"]), "u_end": int(c["u"]),
                          "source": f"{HUMAN}{public_who(m.get('by'))}"})
            next_id += 1
            rep["added"] += 1
    for it in items:
        if it.get("type") == "glyph" and it.get("u_start") in pos:
            it["text"] = flat[pos[it["u_start"]]]["c"]
    items.sort(key=lambda it: ((pos.get(it.get("u_start"), 10 ** 9)), it.get("type") != "frame", it.get("kind", "")))
    if not items:
        return None, rep
    from ..formats.guji_char_cord import ANNOTATION_SCHEMA_URL
    return {"$schema": ANNOTATION_SCHEMA_URL, "book_id": char["book_id"], "volume": char["volume"], "annotations": items}, rep


def _span_of(flat: list[dict], i: int, fmt: dict) -> tuple[int, int]:
    """决定落在第 i 格上：框住 [i0, i1]（下标，含两端）。圈：叠写的整组（k.1、k.2…）；别的：从本格起 span 格（过了章尾截断）。"""
    kind = fmt["kind"]
    if kind == "circle":
        base = _STACK.match(flat[i]["a"])
        if base:
            b = base.group(1)
            i0, i1 = i, i
            while i0 > 0 and (m := _STACK.match(flat[i0 - 1]["a"])) and m.group(1) == b:
                i0 -= 1
            while i1 + 1 < len(flat) and (m := _STACK.match(flat[i1 + 1]["a"])) and m.group(1) == b:
                i1 += 1
            return i0, i1
        return i, i
    n = int(fmt.get("span") or 1)
    return i, min(i + n - 1, len(flat) - 1)


def _role_for(text: str, fmt: dict) -> str | None:
    if fmt["kind"] != "circle":
        return None
    r = fmt.get("role")
    if r == "stroke_count":
        return r if stroke_value(text) is not None else None      # 圈内字解不成 1–60：不冒险写 role（校验器 F-OV-21 会拦）
    if r == "zeng":
        return r if text == "增" else None
    return "zeng" if text == "增" else "stroke_count" if stroke_value(text) is not None else None


def apply_decisions(doc: dict | None, char: dict, decisions: list[dict]) -> tuple[dict | None, dict]:
    """把格式决定合进标注层。返回 (新文档或 None（一条都没有），报告)。

    规则：每个决定只动盖住它那一格的条目——人＞cv：
    - none：删掉盖住这一格的所有 frame 条目（含人写的旧条目：后来的决定盖掉先前的）；
    - 圈／书名框／方框／其他：删掉盖住新框范围的 cv 条目（任何 kind）和同 kind 的人写条目，再写一条 `source=human:<by>`；
    - 已经是同一条（kind、role、范围、note 都一样）：不动，不重编号；
    - 范围内有阙文 □ 、没有 u、不连续：跳过，记进报告。
    条目 id 只增不改：新条目取现有最大号加一。同时把所有条目的 text 按 char 现字重算（文字被人裁改过，text 要跟着走）。"""
    items: list[dict] = [dict(x) for x in ((doc or {}).get("annotations") or [])]
    flat = flat_cells(char)
    pos = {c["u"]: i for i, c in enumerate(flat) if isinstance(c.get("u"), int)}
    report = {"applied": 0, "unchanged": 0, "removed": 0, "skipped": []}
    next_id = max([int(x["id"][1:]) for x in items if re.fullmatch(r"n\d{5}", str(x.get("id")))] + [0]) + 1

    def rng(it: dict) -> tuple[int, int] | None:
        a, b = pos.get(it.get("u_start")), pos.get(it.get("u_end"))
        return (a, b) if a is not None and b is not None and a <= b else None

    def runs(it: dict) -> list[tuple[int, int]]:
        """条目的各段（首段＋parts，跨列框）在 flat 里的范围。"""
        out = [r for r in [rng(it)] if r]
        for q in it.get("parts") or []:
            a, b = pos.get(q.get("u_start")), pos.get(q.get("u_end"))
            if a is not None and b is not None and a <= b:
                out.append((a, b))
        return out

    def covers(it: dict, i0: int, i1: int) -> bool:
        return any(r[0] <= i1 and r[1] >= i0 for r in runs(it))

    for d in sorted(decisions, key=lambda x: (x.get("ts") or 0, x["u"])):
        i = pos.get(d["u"])
        fmt = d["fmt"]
        if i is None:
            report["skipped"].append((d["u"], "u 不在 book-text 现文本"))
            continue
        if fmt["kind"] == "none":
            gone = [it for it in items if it.get("type") == "frame" and covers(it, i, i)]
            if gone:
                items = [it for it in items if it not in gone]
                report["removed"] += len(gone)
            else:
                report["unchanged"] += 1
            continue
        i0, i1 = _span_of(flat, i, fmt)
        span = flat[i0:i1 + 1]
        if any("u" not in c for c in span):
            report["skipped"].append((d["u"], "框内有格没有字格编号"))
            continue
        text = "".join(c["c"] for c in span)
        if not text or any(c["c"] in SKIP_CHARS or c.get("fig") is not None for c in span):
            report["skipped"].append((d["u"], "框内有阙文或图片格"))
            continue
        role = _role_for(text, fmt)
        note = (fmt.get("note") or "").strip() or None
        same = [it for it in items if it.get("type") == "frame" and it.get("kind") == fmt["kind"] and rng(it) == (i0, i1)
                and it.get("role") == role and (it.get("note") or None) == note and str(it.get("source", "")).startswith(HUMAN)]
        if same:
            report["unchanged"] += 1
            continue
        keep = []
        for it in items:
            if it.get("type") == "frame" and covers(it, i0, i1) and (not str(it.get("source", "")).startswith(HUMAN) or it.get("kind") == fmt["kind"]):
                report["removed"] += 1
                continue
            keep.append(it)
        items = keep
        new = {"id": f"n{next_id:05d}", "type": "frame", "kind": fmt["kind"]}
        next_id += 1
        if role:
            new["role"] = role
        new.update({"text": text, "anchor": {"start": span[0]["a"], "end": span[-1]["a"]}, "u_start": int(span[0]["u"]),
                    "u_end": int(span[-1]["u"]), "source": f"{HUMAN}{public_who(d.get('by'))}"})
        if note:
            new["note"] = note
        items.append(new)
        report["applied"] += 1
    for it in items:                                    # text 跟着 char 现字走（跨列框：各段按读序拼接）
        rs = runs(it)
        if rs:
            it["text"] = "".join(c["c"] for r in rs for c in flat[r[0]:r[1] + 1])
    order = {id(it): (rng(it) or (10 ** 9, 0)) for it in items}
    items.sort(key=lambda it: order[id(it)])
    if not items:
        return None, report
    from ..formats.guji_char_cord import ANNOTATION_SCHEMA_URL
    out = {"$schema": ANNOTATION_SCHEMA_URL, "book_id": char["book_id"], "volume": char["volume"], "annotations": items}
    return out, report


def human_entries_as_decisions(old_doc: dict | None, char: dict) -> list[dict]:
    """旧标注层里的人写条目 → 决定（重导时把它们带回新文档）。"""
    pos = {c["u"]: i for i, c in enumerate(flat_cells(char)) if isinstance(c.get("u"), int)}
    out = []
    for it in (old_doc or {}).get("annotations") or []:
        if it.get("type") != "frame" or not str(it.get("source", "")).startswith(HUMAN):
            continue
        a, b = pos.get(it.get("u_start")), pos.get(it.get("u_end"))
        if a is None or b is None or b < a:
            continue
        fmt = {"kind": it["kind"], **({"role": it["role"]} if it.get("role") else {}),
               **({"span": b - a + 1} if it["kind"] != "circle" and b > a else {}), **({"note": it["note"]} if it.get("note") else {})}
        out.append({"u": int(it["u_start"]), "fmt": fmt, "by": str(it["source"])[len(HUMAN):], "ts": 0})
    return out


def preserve_human(new_doc: dict | None, old_doc: dict | None, char: dict) -> tuple[dict | None, dict]:
    """重导（cv 重新找框）后，把旧文件里人写的条目带回新文档（人＞cv：压过重叠的 cv 条目）。"""
    out, rep = apply_decisions(new_doc, char, human_entries_as_decisions(old_doc, char))
    out, grep = apply_glyph_marks(out, char, human_glyph_marks(old_doc))      # 字形标注（glyph）重导也要带回
    return out, {**rep, "glyph_added": grep["added"]}
