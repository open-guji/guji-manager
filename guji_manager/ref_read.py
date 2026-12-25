"""整理本字的公共读法（叶子模块，不 import manager 其它模块；GM3 12-24，CV4 656／CV3 refmap）。

align_ref 里整理本字有两处：``chars.align_char``（只收机器字与整理本对得上的格）和 ``coord.ref_char``（按几何位置给，不看机器字）。
只读 chars 的话，机器字≠整理本字的格（子／予、干／千 这类最该拦的）整理本字会是空。统一读法：chars.align_char → coord.ref_char（非占位符）。
备选切法由调用方先过 ``alt_cut.align_ref_alt``（它已把备选列换成 ``alt_draft`` 那份），本模块只管一页字典。
**coord 补来的字只用来拦、不用来放行**（放行侧另见 ``cand_gate.ref_policy_hold``）。"""
from __future__ import annotations

_PLACEHOLDER = set("□〓▣○ \u3000")


def _real(ch) -> bool:
    if not ch or not isinstance(ch, str) or len(ch) != 1 or ch in _PLACEHOLDER:
        return False
    o = ord(ch)
    return not (0xE000 <= o <= 0xF8FF or o >= 0xF0000)


def ref_sources(ar: dict | None) -> dict[str, tuple[str, str]]:
    """一页 align_ref 字典 → {格id: (字, 来源)}，来源 chars／coord；两处都没字的格不在表里。"""
    out: dict[str, tuple[str, str]] = {}
    ar = ar or {}
    for c in ar.get("chars") or []:
        if c.get("id") and _real(c.get("align_char")):
            out[c["id"]] = (c["align_char"], "chars")
    for c in ar.get("coord") or []:
        cid = c.get("id")
        if cid and cid not in out and _real(c.get("ref_char")):
            out[cid] = (c["ref_char"], "coord")
    return out


def ref_chars(ar: dict | None, ids=None) -> dict[str, str]:
    """{格id: 整理本字}（chars→coord；没有字的格给空串，调用方照旧 ``or ""``）。``ids`` 给了就只返回这些格。"""
    got = ref_sources(ar)
    keys = list(ids) if ids is not None else [c["id"] for c in (ar or {}).get("chars") or [] if c.get("id")] + [k for k in got]
    return {k: got.get(k, ("", ""))[0] for k in dict.fromkeys(keys)}
