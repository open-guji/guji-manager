"""导出最后一道：书文现字是真字、新结果却是 □／图的格，留书文字（GM2 12-28，总管令；史記 38 册 113:6:8 u26833、51:3:21a u11161、49:1:8 u10523）。

起因：figure_cells 只管排除名单里的图片格／认不出行；包里 char_decide 自己出的 □（不在名单里，如 49:1:8）和日志说「字留着」却仍导成 □／图的格，
没有任何东西拿书文现字护住。这里在 from_pages_json 之后统一核一遍（按 u 找书文现格，没有 u 才按格号），与换包「有字变空」同一个「真字」判断
（``real_char.is_real_char``）。例外只有 ``allowed_us``＝允许变空表（``--waive swap_blank_ok="u=依据;…"``，台账 ai-team domain/GM/GM3/换包允许变空表/）点名的 u；
用户判非字的票本身不够（票可能挂错格、格子可能切坏）。用户写了部件描述的格书文若后来又被用户改过以书文为准，这里一律留书文字，由书线看图。首发册没有书文现字，不受影响。"""
from __future__ import annotations

from ..real_char import is_real_char


def _cells(doc: dict):
    for pg in (doc or {}).get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                yield pg, col, c


def keep_prev_real(char_doc: dict, prev_char: dict | None, allowed_cells=frozenset(), allowed_us=frozenset(), fig_doc: dict | None = None) -> list[dict]:
    """就地改 ``char_doc``；返回 [{a, u, old, new}]（new 是改前的新结果：'□'、'□[图]' 等）。"""
    if not prev_char:
        return []
    by_u, by_a = {}, {}
    for _, _, c in _cells(prev_char):
        ch = c.get("c")
        if is_real_char(ch) and c.get("fig") is None and c.get("unk") is None:
            if c.get("u") is not None:
                by_u[int(c["u"])] = ch
            by_a[c.get("a")] = ch
    out: list[dict] = []
    for _, _, c in _cells(char_doc):
        u = c.get("u")
        if c.get("a") in allowed_cells or (u is not None and int(u) in allowed_us):
            continue
        old = by_u.get(int(u)) if u is not None and by_u else (by_a.get(c.get("a")) if u is None else None)
        if old is None:
            continue
        new = c.get("c")
        isfig = c.get("fig") is not None or c.get("unk") is not None
        if is_real_char(new) and not isfig:
            continue
        out.append({"a": c.get("a"), "u": u, "old": old, "new": ("□[图]" if c.get("fig") is not None else "□[认不出]" if c.get("unk") is not None else str(new or "□"))})
        fid = c.pop("fig", None)
        c.pop("unk", None)
        c["c"] = old
        for k in ("lacuna", "guess", "guess_c", "zi"):
            c.pop(k, None)
        if fid and fig_doc is not None:
            fig_doc["figures"] = [f for f in fig_doc.get("figures") or [] if f.get("id") != fid]
    return out
