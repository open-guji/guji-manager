"""人裁出处核的历史行登记（CV0 12-28 来信 #160）：转拦日前已写进库的用户裁定，写法上没带凭据，逐行登记后放过。

- 表 ``config/human_origin_legacy.tsv``：``ws、id、book、u、value``，一行一条；**2026-12-28 截止，不再加**；登记过的长期有效。
- 放过条件：(ws, id) 在表里，且这次写的 book／u／value 和登记的全对上。改了字、换了格、同批名的新行一律照常要凭据。
- 迁移工具抄出新 id（``~u``、``~q``、``~ra``…）时，用 ``carry`` 在载荷里记 ``legacy_row``＝原登记行的 id；
  核对只认这个显式字段，**不按 id 前后缀认**。
本模块是叶子模块，不导入 manager 其他模块。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

TABLE = Path(__file__).resolve().parent / "config" / "human_origin_legacy.tsv"
#: 载荷／extra 里记原登记行 id 的键
KEY = "legacy_row"


def _vol(v) -> str:
    return str(v).lower().removeprefix("vol").lstrip("0") or "0"


@lru_cache(maxsize=1)
def table() -> dict:
    """{(ws, id): (book, u, value)}。表读不到＝空（谁都不放过）。"""
    out: dict = {}
    try:
        lines = TABLE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for ln in lines:
        if not ln or ln.startswith("#") or ln.startswith("ws\t"):
            continue
        f = ln.split("\t")
        if len(f) >= 5:
            out[(f[0], f[1])] = (_vol(f[2]), int(f[3]), f[4])
    return out


@lru_cache(maxsize=1)
def _ids() -> frozenset:
    return frozenset(i for _, i in table())


def registered(d: dict) -> bool:
    """这次写的这一行是不是登记过的历史行（或它显式标明的抄件）。"""
    ws, u, value = d.get("ws"), d.get("u"), d.get("value")
    book = d.get("book") or str(d.get("cellKey") or d.get("cell_key") or "").partition(":")[0]
    if not ws or u is None or not book or value in (None, ""):
        return False
    try:
        now = (_vol(book), int(u), str(value))
    except (TypeError, ValueError):
        return False
    ex = d.get("extra") if isinstance(d.get("extra"), dict) else {}
    return any(isinstance(i, str) and table().get((str(ws), i)) == now for i in (d.get("id"), ex.get(KEY)))


def carry(payload: dict, old_id: str | None) -> None:
    """抄件的载荷（事件 payload 或行 extra）里记上原登记行。原行已带 ``legacy_row`` 的随载荷一起抄过来，不改。"""
    if old_id and KEY not in payload and old_id in _ids():
        payload[KEY] = old_id
