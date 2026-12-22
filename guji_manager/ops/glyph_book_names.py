"""字形库实例号里的册名核对（只报警、不改库，GM2 12-22，CV4 要）。

实例号 `v2:<册>:页:列:格` 的册段若是旧册名（例：脉经现名 `2`，库里还是 `v2:02:…`），匹配时「排除自身」按新键排，
排不掉旧键，实例就会跟自己比出高置信（脉经 1:28:10:10 的「卜」）。册 yaml 的 `aliases` 写了旧名，cv 读库时才会换名；
没写、又不能按数值唯一对上现名的，就是这里要报的。

只读本机 glyph.db（一条 `SELECT instance_id`，不碰中心库），按册段汇总，不逐行判。
"""
from __future__ import annotations

import sqlite3
from collections import Counter
from contextlib import closing


def book_segment(iid: str) -> str | None:
    """`v2:<册>:页:列:格` → 册；不是 v2 键返回 None（旧式无前缀键不在这里管）。"""
    p = str(iid).split(":")
    return p[1] if len(p) >= 5 and p[0] == "v2" else None


def stale_segments(counts: dict[str, int], table: list[tuple[str, list[str]]]) -> list[dict]:
    """counts: {册段: 实例数}；table: [(现名, aliases)]。返回册段不是现名、又认不到现名的行 `{seg, n}`
    （认得到的——写了 aliases 或按数值唯一对上——cv 能换名，不报）。没有册表不报（认不了）。"""
    if not table:
        return []
    from ..jobs.book_check import resolve_name
    names = {n for n, _ in table}
    out = []
    for seg, n in sorted(counts.items()):
        if seg in names:
            continue
        name, _ = resolve_name(seg, table)
        if name is None:
            out.append({"seg": seg, "n": n})
    return out


def count_segments(db_path) -> dict[str, int]:
    c: Counter = Counter()
    with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as conn:
        for (iid,) in conn.execute("SELECT instance_id FROM instances WHERE instance_id LIKE 'v2:%'"):
            s = book_segment(iid)
            if s is not None:
                c[s] += 1
    return dict(c)


def warnings_for(db_path, table, *, book: str = "") -> list[str]:
    """交单前预检用：返回 0 或 1 条警告文字。"""
    bad = stale_segments(count_segments(db_path), table)
    if not bad:
        return []
    total = sum(b["n"] for b in bad)
    names = "、".join(f"{b['seg']}×{b['n']}" for b in bad[:8]) + (" …" if len(bad) > 8 else "")
    return [f"{book + '：' if book else ''}字形库实例号里有 {total} 条用了现行册名对不上、册 yaml 又没写 aliases 的旧册名（{names}）："
            "匹配时排不掉自身、会自己匹配自己；请给对应册 yaml 补 aliases（只报警，不拦单）"]
