"""人裁出处核的历史行登记（CV0 12-28 来信 #160／#161）：转拦日前已写进库的用户裁定，写法上没带凭据，逐行登记后放过。

- 表 ``config/human_origin_legacy.tsv``：一行一条；**2026-12-28 截止，不再加**；登记过的长期有效。
- 放过要同时满足：(ws, id) 在表里；这次写的 book／u／value 和登记的全对上；同一格没有**更新且不一样**的人裁
  （用户后来改过字，旧字不能盖回去）。查库失败按不放过。
- 迁移工具抄出新 id（``~u``、``~q``、``~ra``…）时，用 ``carry`` 在载荷里记 ``legacy_row``＝原登记行的 id；
  核对要求这个显式字段在、且新 id 由原 id 加 ``~…`` 派生，两条缺一不认。
本模块是叶子模块，不导入 manager 其他模块。
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

TABLE = Path(__file__).resolve().parent / "config" / "human_origin_legacy.tsv"
#: 载荷／extra 里记原登记行 id 的键
KEY = "legacy_row"


def _vol(v) -> str:
    return str(v).lower().removeprefix("vol").lstrip("0") or "0"


def _ts(v):
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


@lru_cache(maxsize=1)
def table() -> dict:
    """{(ws, id): (book, u, value, kind, ts)}。表读不到＝空（谁都不放过）。"""
    out: dict = {}
    try:
        lines = TABLE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for ln in lines:
        if not ln or ln.startswith("#") or ln.startswith("ws\t"):
            continue
        f = ln.split("\t")
        if len(f) >= 7:
            out[(f[0], f[1])] = (_vol(f[2]), int(f[3]), f[4], f[5], f[6])
    return out


@lru_cache(maxsize=1)
def _ids() -> frozenset:
    return frozenset(i for _, i in table())


def _overridden(rows, book: str, value: str, kind: str, ts: str) -> bool:
    """同一格有没有比登记行更新、且裁得不一样的人裁。时间认不出的按「更新」算。"""
    base = _ts(ts)
    for r_book, r_kind, r_value, r_ts in rows:
        if r_book and _vol(r_book) != book:
            continue
        t = _ts(r_ts)
        if (t is None or base is None or t > base) and (str(r_kind or ""), str(r_value or "")) != (kind, value):
            return True
    return False


def registered(d: dict, rulings=None) -> bool:
    """这次写的这一行是不是登记过的历史行（或它显式标明的抄件），且没有被同一格更新的人裁改过。

    ``rulings(ws, u, cell_key)`` → 库里这一格的人裁 ``[(book, kind, value, ts)]``；不给、或读不到＝不放过。"""
    ws, u, value, did = d.get("ws"), d.get("u"), d.get("value"), d.get("id")
    cell_key = d.get("cellKey") or d.get("cell_key")
    book = d.get("book") or str(cell_key or "").partition(":")[0]
    if not ws or u is None or not book or value in (None, ""):
        return False
    try:
        now = (_vol(book), int(u), str(value))
    except (TypeError, ValueError):
        return False
    ex = d.get("extra") if isinstance(d.get("extra"), dict) else {}
    ids = [did]
    old = ex.get(KEY)
    if isinstance(old, str) and isinstance(did, str) and did.startswith(old + "~"):   # 抄件：显式字段加号从原号派生，两条都要
        ids.append(old)
    for i in ids:
        row = table().get((str(ws), i)) if isinstance(i, str) else None
        if row is None or row[:3] != now or rulings is None:
            continue
        try:
            rows = rulings(str(ws), now[1], cell_key)
        except Exception as e:  # noqa: BLE001
            import sys
            print(f"⚠ 核同一格更新人裁失败（{type(e).__name__}），历史行 {i} 不放过", file=sys.stderr)
            return False
        return not _overridden(rows, now[0], row[2], row[3], row[4])
    return False


def carry(payload: dict, old_id: str | None) -> None:
    """抄件的载荷（事件 payload 或行 extra）里记上原登记行。原行已带 ``legacy_row`` 的随载荷一起抄过来，不改。"""
    if old_id and KEY not in payload and old_id in _ids():
        payload[KEY] = old_id
