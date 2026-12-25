"""格键／刻例 id 的册号一律取键首段（CV0 12-22：pair-events 把命令行 --book 的书 ID 原样写进 EventTarget.book，
键是 03:…，写出 36 行 book 与 cellKey 首段不一致）。"""
from __future__ import annotations


def book_of_key(key: str | None) -> str | None:
    """`册:页:列:格[ab]`（刻例 id 前面可带 `v2:`）→ 册号；不是格键（ctx:… 等）→ None。"""
    if not isinstance(key, str):
        return None
    parts = key.split(":")
    if parts and parts[0] == "v2":
        parts = parts[1:]
    if len(parts) < 4 or not parts[0] or not parts[1].lstrip("-").isdigit():
        return None
    return parts[0]


def resolve_book(key: str | None, given: str | None, *, what: str = "--book") -> str | None:
    """事件的 book：键是格键就取键首段；给的 given 与它不一致 → ValueError，说明该填册号（不是书 ID）。键不是格键 → given 原样。"""
    b = book_of_key(key)
    if b is None:
        return given
    if given and str(given) != b:
        raise ValueError(f"{what}={given} 与格键 {key} 的册号 {b} 不一致：unit=cell 的 book 必须是册号（{b}），不是书 ID")
    return b


def check_books(keys, given: str | None, *, what: str = "--book") -> None:
    """批量核：把所有不一致的一次报全。"""
    bad = []
    for k in keys:
        try:
            resolve_book(k, given, what=what)
        except ValueError:
            bad.append(k)
    if bad:
        b0 = book_of_key(bad[0])
        raise ValueError(f"{what}={given} 与 {len(bad)} 个格键的册号不一致（如 {bad[:3]}，应填册号 {b0}，不是书 ID）：unit=cell 的 book 必须取键首段")
