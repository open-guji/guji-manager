"""严格模式：被「平移页」跳过的页上，有带 u 不带框的钉（人裁／AI 钉）→ 入账失败，不静默丢绑定（CV0 12-23 汉书 12 p36）。

这类钉只有 u、没有框也没有补锚档：页没补上账（新切分没有 u），cv 就找不到格。判据同 ``u_migrate.boxless_ai_pins``／``boxless_copies``。"""
from __future__ import annotations


def boxless_u_pins_on_pages(book: str, pages) -> list[dict]:
    """现行事件里：落在 ``pages`` 页上、带 u、无 bbox、没补锚档的钉。→ [{event, key, u, page}]。"""
    from .. import u_migrate as M
    from .._cv import EventLog
    from ..feedback.levels import counts_as_pin
    from pathlib import Path
    want = {int(p) for p in pages}
    log = EventLog()
    fb = Path(log.events_dir).parent
    patched = M.anchor_patch_ids(fb, book)
    out = []
    cand = []
    for e in log.iter_all(raw=True):
        t, a = e.target, (e.target.anchor or {})
        if e.kind != "confirm" or t.unit != "cell" or a.get("bbox") or e.id in patched:
            continue
        u = a.get("u")
        if not isinstance(u, int) or isinstance(u, bool):
            continue
        parts = str(t.key).split(":")
        if len(parts) != 4:
            continue
        try:
            pg = int(parts[1])
        except ValueError:
            continue
        if pg in want:
            cand.append((e, parts[0], pg, u))
    # 册段先收齐再一次 prefix_books（旧名 012、别名册 01→1 都归到现册名；12-23 CV0）
    pmap = M.prefix_books({seg for _, seg, _, _ in cand}, M.books_table(fb)) if cand else {}
    for e, seg, pg, u in cand:
        if (seg == str(book) or pmap.get(seg, seg) == str(book)) and counts_as_pin(e):
            out.append({"event": e.id, "key": str(e.target.key), "u": u, "page": pg})
    return out
