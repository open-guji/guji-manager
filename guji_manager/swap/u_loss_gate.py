"""换包放行闸：书文现行某格的 u，换包后在新包里没有了（账已把它作废，或账在该格给了别的号）→ 拦下，列出，不许静默改公开号。

背景（12-25 补登线）：汉书、后汉书、三国志 273 页 2,335 格的书文还在用账里已作废的号，直接换包会把其中 1,169 格的公开号改掉。
``u_handoff`` 只把「旧有、新没有」的 u 补记成 gone，不拦；这里补上拦。新包是按账导出的，所以新包上的 u 就是账现行的号。

只看新旧包都有的页（整页缺失归 ``page_drop_block``）；旧书文已作废的 u（旧 ``u_retired``）不算；
旧 u 在新包别处还活着（格址挪了、号没丢）不算——那是 ``cell_table_by_u`` 按 u 对格的正常路径。
放行：``--waive swap_u_loss_waive=<理由>``（整册；理由写进输出）。"""
from __future__ import annotations
from .. import waive as _waive

import os

COLS = ("页", "旧格", "旧u", "新包该格的u", "类别")


def _cells(char: dict) -> dict[str, dict]:
    return {x["a"]: x for pg in (char or {}).get("pages") or [] for col in pg["columns"] for x in col["cells"] if x.get("u") is not None}


def _page(addr: str) -> int | None:
    try:
        return int(addr.split(":")[0])
    except (ValueError, IndexError):
        return None


def lost_cells(old_char: dict, new_char: dict) -> list[tuple]:
    """[(页, 旧格, 旧u, 新包该格的u 或 "", 类别)]；类别：``账给了别号`` ／ ``该格账里没有号``，带新包 u_retired 里的 gone／into。"""
    old, new = _cells(old_char), _cells(new_char)
    live = {int(x["u"]) for x in new.values()}
    old_ret = {int(r["u"]) for r in (old_char or {}).get("u_retired") or [] if isinstance(r, dict) and "u" in r}
    new_ret = {int(r["u"]): ("into" if r.get("into") is not None or r.get("to") is not None else "gone")
               for r in (new_char or {}).get("u_retired") or [] if isinstance(r, dict) and "u" in r}
    new_pages = {_page(a) for a in new}
    out = []
    for a, x in old.items():
        u = int(x["u"])
        pg = _page(a)
        if u in live or u in old_ret or pg not in new_pages:
            continue
        nu = new.get(a, {}).get("u")
        kind = ("账给了别号" if nu is not None else "该格账里没有号") + f"（{new_ret.get(u, '新包没登记')}）"
        out.append((pg, a, u, "" if nu is None else int(nu), kind))
    out.sort(key=lambda r: (r[0] if r[0] is not None else -1, r[1]))
    return out


def tsv(rows: list[tuple]) -> str:
    return "\t".join(COLS) + "\n" + "".join("\t".join(str(c) for c in r) + "\n" for r in rows)


def block(old_char: dict, new_char: dict) -> tuple[str | None, list[tuple]]:
    """(拦截原因或 None, 清单)。"""
    rows = lost_cells(old_char, new_char)
    if not rows:
        return None, rows
    waive = _waive.reason('swap_u_loss_waive')
    pages = sorted({r[0] for r in rows if r[0] is not None})
    if waive:
        return None, rows
    return (f"书文现行有 {len(rows)} 格的 u 在新包里没有了（账已作废该号、或账在该格给了别的号），涉及 {len(pages)} 页"
            f"{pages[:12]}{'…' if len(pages) > 12 else ''}；换了会改公开号。例：" + "；".join(f"{r[1]}=u{r[2]}（{r[4]}）" for r in rows[:4])
            + "。清单见 swap_u_loss.tsv；先按页对齐（align-page）或排整册重导，确要换设 --waive swap_u_loss_waive=<理由>"), rows
