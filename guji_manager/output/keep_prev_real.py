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


def keep_prev_real(char_doc: dict, prev_char: dict | None, allowed_cells=frozenset(), allowed_us=frozenset(), fig_doc: dict | None = None, mismatch_out: list | None = None, no_u_out: list | None = None) -> list[dict]:
    """就地改 ``char_doc``；返回 [{a, u, old, new}]（new 是改前的新结果：'□'、'□[图]' 等）。"""
    if not prev_char:
        return []
    by_u, by_a, a_of_u = {}, {}, {}
    for _, _, c in _cells(prev_char):
        ch = c.get("c")
        if is_real_char(ch) and c.get("fig") is None and c.get("unk") is None:
            if c.get("u") is not None:
                by_u[int(c["u"])] = ch
                a_of_u[int(c["u"])] = c.get("a")
            by_a[c.get("a")] = ch
    out: list[dict] = []
    for _, _, c in _cells(char_doc):
        u = c.get("u")
        if c.get("a") in allowed_cells or (u is not None and int(u) in allowed_us):
            continue
        if u is not None and not by_u:      # 书文整册没有 u、包里格有 u：不回写，列单并提示先补 u（GM3 12-28）
            old = by_a.get(c.get("a"))
            if old is not None and not is_real_char(c.get("c")) or (old is not None and (c.get("fig") is not None or c.get("unk") is not None)):
                if no_u_out is not None:
                    no_u_out.append({"a": c.get("a"), "u": u, "old": old})
            continue
        old = by_u.get(int(u)) if u is not None else by_a.get(c.get("a"))
        if old is None:
            continue
        new = c.get("c")
        isfig = c.get("fig") is not None or c.get("unk") is not None
        if is_real_char(new) and not isfig:
            continue
        if u is not None and a_of_u.get(int(u)) != c.get("a"):       # 书文里这个 u 的格号与包里不一致（切位改过）：不写、列出、停下，不按格号硬套（GM4 12-28）
            if mismatch_out is not None:
                mismatch_out.append({"a": c.get("a"), "u": u, "prev_a": a_of_u.get(int(u)), "old": old})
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


_IDS = set(chr(c) for c in range(0x2FF0, 0x2FFC))
_STRUCT = ("左", "右", "上", "下", "旁", "部", "从", "從", "偏", "半", "外", "内", "內", "框")


def is_structural_desc(text: str) -> bool:
    """「有部件描述」的判据（GM4 12-28 C）：含 IDS 描述符或结构词；「待识」「缺字」一类批注不算。是否本人写、是否该格最新一条
    由读名单一侧（figures.described）保证，这里只滤掉不像部件描述的备注，免得单列清单里一堆假的。"""
    t = str(text or "")
    return any(ch in _IDS for ch in t) or any(w in t for w in _STRUCT)


def blank_ok_us(book, vol: str, reason: str) -> set[int]:
    """``--waive swap_blank_ok="书:册:u=依据;…"`` 里属于本书本册的 u（各册 u 会重号，只写 u 的行在导出里不放行；GM4 12-28）。"""
    out: set[int] = set()
    for part in str(reason or "").split(";"):
        k, _, why = part.partition("=")
        bits = [x.strip() for x in k.split(":")]
        if len(bits) == 3 and why.strip() and bits[2].lstrip("uU").isdigit() \
                and bits[0] in ({str(book)} if isinstance(book, str) else {str(x) for x in book}) and bits[1].lstrip("0") == str(vol).lstrip("0"):
            out.add(int(bits[2].lstrip("uU")))
    return out
