"""格引用的唯一出口（字格永久编号 `u`，GM4 留口 2026-11-24；CV0 T1 接上身份账）。

manager 里凡是要「这是哪一格」的身份（待审单、人裁事件、裁定、票、book-text 落格），都经 `cell_ref()` 取，
不自己拼格号。

- 该册**有字格身份账**（`<feedback>/uid/<册>.jsonl`，见 `guji_manager.uid`、`doc/参考/字格身份账.md`）：
  查该页现行账行的 map，返回整数 `u`；**查不到报 `UidMissing`，不回退格号**（CV0 条件：入账漏了要响，不能静默挂回位置）。
- 该册**还没启用 u**（没有账）：照旧恒等返回格号字符串。试点册先启用，其他册行为不变。

账按文件修改时间缓存，同一进程里账被追加后下一次调用自动重读。
"""
from __future__ import annotations

from pathlib import Path

from .uid.ledger import Ledger, UidMissing, ledger_path, parse_cell

__all__ = ["cell_ref", "cell_of", "is_uid", "UidMissing", "clear_cache"]

_CACHE: dict[tuple[str, str], tuple[float, Ledger]] = {}


def clear_cache() -> None:
    _CACHE.clear()


def _ledger(book: str, root: Path | str | None = None) -> Ledger | None:
    p = ledger_path(book, root)
    try:
        mt = p.stat().st_mtime_ns
    except FileNotFoundError:
        return None
    k = (book, str(p))
    hit = _CACHE.get(k)
    if hit and hit[0] == mt:
        return hit[1]
    led = Ledger.load(book, root)
    _CACHE[k] = (mt, led)
    return led


def is_uid(ref) -> bool:
    return isinstance(ref, int) and not isinstance(ref, bool)


_WARNED: set[str] = set()
SKIP_SHA_ENV = "GUJI_UID_SKIP_SHA_CHECK"     # =1：写入路径（盖 u）也不核 cells_sha（紧急逃生口，别常开）


def cell_ref(cell_id: str, *, root: Path | str | None = None, cells_sha: str | None = None) -> int | str:
    """完整格号 `册:页:列:格[a|b]` → 引用：有账的册返回 u（int），没账的册返回格号本身。

    ``cells_sha``（可选，本页产物戳，口径 ``uid.source.page_cells_sha``）：给了就只认「现行行或账里同页同 sha 的行」的 map，
    都对不上报 ``UidMissing``，**不回退同号**。没入账的备选切法（重放包）格号与主切法同号、位置不同，不传时会借到同号主格的 u
    （后汉书 05:222:7:18b：备选「一」借到主格「進」u34302，CV4 12-22）。不传时行为不变，每进程每册提示一次。"""
    book, page = parse_cell(cell_id)
    led = _ledger(book, root)
    if led is None:
        return cell_id
    if cells_sha:
        line = led.page(page)
        if not line or line.get("cells_sha") != cells_sha:
            line = led.by_sha(page, cells_sha)
        if line is None or cell_id not in (line.get("map") or {}):
            # 字块戳（「+」后半）不同、切分段（含 @alt 备选列状态）相同：格的身份由切分定，字块图重渲染不改身份 → 认同切分段的账行
            # （康熙 04 回放：事件戳字块段比账里行新，6 格切分段、格、u 全一致，不是错位）
            head = str(cells_sha).split("+", 1)[0]
            same = [d for d in led.lines if int(d.get("page") or 0) == int(page) and not d.get("for_sha")
                    and str(d.get("cells_sha") or "").split("+", 1)[0] == head and cell_id in (d.get("map") or {})]
            line = same[-1] if same else line
        if line is None or cell_id not in (line.get("map") or {}):
            # 卡／票上是网页写法的戳（长戳的 @alt 列表缩成 @alt~xxxxxxxx，review.item_frame.web_sha）：缩短后同页恰好对上一个戳才认（GM2 12-28）
            from .review.item_frame import web_sha as _ws
            hits = [d for d in led.lines if int(d.get("page") or 0) == int(page) and not d.get("for_sha") and not d.get("view")
                    and d.get("cells_sha") and _ws(d["cells_sha"]) == cells_sha and cell_id in (d.get("map") or {})]
            if len({d["cells_sha"] for d in hits}) == 1:
                line = hits[-1]
        u = (line or {}).get("map", {}).get(cell_id)
        if u is None:
            raise UidMissing(f"{cell_id}：{book} 身份账里第 {page} 页没有 cells_sha={cells_sha} 的行含这一格"
                             f"（产物没入账，例如没标 main 的备选切法重放包；不回退同号格）。先 guji uid advance {book} 入账再写")
        return int(u)
    if book not in _WARNED:
        _WARNED.add(book)
        import sys
        print(f"提示：{book} 的 cell_ref 没传 cells_sha，按页现行账行取 u；没入账的备选切法会借到同号主格的 u"
              "（离线读 u 的脚本请传 cells_sha）", file=sys.stderr)
    line = led.page(page)
    u = (line or {}).get("map", {}).get(cell_id)
    if u is None:
        raise UidMissing(f"{cell_id}：{book} 有字格身份账，但第 {page} 页现行账里没有这一格"
                         f"（切字后没入账？跑 guji uid advance {book}）")
    return int(u)


def cell_of(ref, book: str | None = None, *, root: Path | str | None = None) -> str:
    """`cell_ref` 的反函数（引用 → 当前格号）。ref 是 u（int）时要给 `book`；是字符串时恒等。"""
    if not is_uid(ref):
        return ref
    if not book:
        raise ValueError("u 是册内编号，cell_of(u) 要给 book")
    led = _ledger(book, root)
    cid = led.cell_of(ref) if led else None
    if cid is None:
        raise UidMissing(f"{book} u={ref}：现行账里没有（已作废或账不存在）")
    return cid
