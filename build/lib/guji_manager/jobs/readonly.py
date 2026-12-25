"""只读对照单判据（GM2 12-24，用户 12-24 21:52Z 同意「只做对照的单可以同时跑」）。

只给**影子判定**：算一张单会不会写同册共享状态，不改互斥索引（给生产库改唯一索引要用户另点头）。判据按 spec 展开的内容求写入面，
**不信单子自己的声明**（why／compare_to／readonly 只算旁证）；执行方存包前仍要自检包名不撞。

写入面：local（本机）、new_pack（R2 新包名）、central（中心库：书文、账、事件、字形库、标 main）。只读 ＝ 只有 local＋new_pack，
且包名与同册在跑单不同。
"""
from __future__ import annotations

READONLY_KINDS = frozenset({"rerun", "ab", "bench"})
# spec 里出现这些键且为真，就会写中心库（账、事件、字形库、标 main）
CENTRAL_FLAGS = ("main", "promote", "land", "collect", "push_ledger", "uid_sync", "events", "glyph_write", "db_push")
# 步骤名里出现这些就写中心库
CENTRAL_STEPS = frozenset({"land", "collect", "promote", "uid_sync", "events", "route_event_vote", "glyph_refresh", "db_push"})


def write_surface(spec: dict) -> set[str]:
    s = {"local"}
    if spec.get("kind") not in READONLY_KINDS:
        return s | {"central", "unknown_kind"}
    out = spec.get("output") or {}
    if out.get("pack"):
        s.add("new_pack")
    for k in CENTRAL_FLAGS:
        if spec.get(k) or out.get(k):
            s.add("central")
    st = spec.get("steps") or {}
    names = {st.get("from"), st.get("to")} | set(st.get("only") or [])
    if names & CENTRAL_STEPS:
        s.add("central")
    if spec.get("pin_args"):
        s.add("central")                          # 动钉子账
    if spec.get("kind") == "rerun" and not out.get("no_main"):
        s.add("central")                          # 新册首包会自动标 main、写账；只有 --no-main 的 rerun 由 manager 保证不标
    return s


def pack_name_key(spec: dict) -> tuple:
    out = spec.get("output") or {}
    return (str(spec.get("book")), str(spec.get("ws_glob")), str(spec.get("cv")), str(out.get("change")))


def is_readonly(spec: dict, running: list[dict] | None = None) -> tuple[bool, str]:
    """(是否只读, 理由)。running＝同册在跑／排队的单的 spec，用来查包名撞不撞。"""
    surf = write_surface(spec)
    if "unknown_kind" in surf:
        return False, f"kind {spec.get('kind')!r} 不在白名单"
    if "central" in surf:
        return False, "会写中心库（账／事件／字形库／标 main／钉子；rerun 没带 no_main 会自动标 main）"
    if "new_pack" in surf and not (spec.get("output") or {}).get("change"):
        return False, "存包但没有 output.change，包名不唯一"
    key = pack_name_key(spec)
    for r in running or []:
        if r is not spec and pack_name_key(r) == key and (spec.get("output") or {}).get("pack"):
            return False, "包名与同册在跑单相同"
    return True, "只写本机和新包名"
