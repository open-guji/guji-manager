"""册号的几种口径（2026-12-07 深度清理二期，`doc/参考/深度清理与架构整理路线.md` 四·6）。

册号在 manager 里有好几份「归一」，名字都叫 `vol_key`／`norm_vol`，**口径其实不同**，不能互换：

1. **比较键**——判断两个写法是不是同一册。
   - 严格口径（`number_key`／`same_volume`）：只有**纯数字**的册名按数值比（`02`≡`2`≡`002`），
     带字母的原样比。这与 cv `core.volume_alias.same_number` 一致；要按书 yaml 现名／旧名解析时
     一律用 `resolve`（委托 cv `resolve_volume`），manager 不再自己猜 02≡2 以外的东西。
   - 宽口径（`label_key`）：网页、Worker、看板上的册标签（`vol01`、`001`、`1` 混着来），取第一段数字
     去前导零（同 Worker `normVol` 的意图）；没有数字原样。只用于对账、计数这类「宽认」的场合。
2. **R2 键**（`r2_key`）——R2 正式桶、页表、`by-ws` 指针里的册号：按全书册数定位数（给了 `width` 就补到
   该位数，至少两位；没给时已补零的 `01`／`001` 原样，别的补两位）。认不出数字就抛 `ValueError`。
   `datastore.sources.norm_vol` 就是它。
3. **显示**（`display`）——给人看的一律用册 yaml 的**现名**原样（给了 `books` 就先 `resolve` 到现名），
   不去零、不补位。

另有「定宽三位文件名」（`opinions/textsrc.vol_key`、`central_gc._vol_key` 补到三位），是书文本仓等处的
文件命名约定，不是上面任一种比较口径，留在原处；新代码别照抄，先看这里选口径。
与册号无关、只是同名的 `_vol` helper（`swap/booktext`、`swap/finish`、`eval/group_progress`、
`datastore/ruling_void`）不归这里。
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

__all__ = ["display", "label_key", "number_key", "r2_key", "resolve", "same_volume"]


# ---------------------------------------------------------------- 1. 比较键

def number_key(vol) -> str:
    """严格比较键：纯数字去前导零，别的原样（`01`→`1`，`vol01`→`vol01`）。

    与 cv `same_number` 一致：`number_key(a) == number_key(b)` 当且仅当 `a == b` 或 `same_number(a, b)`。"""
    v = str(vol or "")
    return str(int(v)) if v.isdigit() else v


def same_volume(a, b) -> bool:
    """两个册名是不是同一册（严格口径）：字面相同，或 cv `same_number`（纯数字且数值相等）。"""
    from ._cv import same_number
    return str(a) == str(b) or bool(same_number(str(a), str(b)))


def resolve(name, books: Mapping | Iterable) -> tuple[str | None, str]:
    """册名 → 书里的现名（委托 cv `resolve_volume`）：返回 `(现名, "exact"|"alias"|"number")` 或 `(None, "")`。"""
    from ._cv import resolve_volume
    return resolve_volume(str(name), books)


def label_key(vol) -> str:
    """宽比较键：取第一段数字去前导零（`01`／`001`／`vol01`／`1` 同口径）；没有数字原样。"""
    m = re.search(r"\d+", str(vol))
    return str(int(m.group())) if m else str(vol)


# ---------------------------------------------------------------- 2. R2 键

def r2_key(vol, width: int | None = None) -> str:
    """R2 册号。`11`、`vol11`、11 → `11`；`3`、`vol3` → `03`。

    册号位数按全书册数定（2026-11-02，`core/volume_id.py`）：给了 `width` 就补到这个位数；
    没给时，纯数字串已经补过零的（`001`、`01`）原样保留，别的补到 2 位。全唐文 248 册用 `001`–`248`。"""
    s = str(vol)
    m = re.search(r"(\d+)$", s)
    if not m:
        raise ValueError(f"认不出册号：{vol!r}")
    if width:
        return f"{int(m.group(1)):0{max(2, int(width))}d}"
    if re.fullmatch(r"\d{2,3}", s):
        return s
    return f"{int(m.group(1)):02d}"


# ---------------------------------------------------------------- 3. 显示

def display(vol, books: Mapping | Iterable | None = None) -> str:
    """给人看的册名：给了 `books` 就解析到现名（认不出就原样），否则原样；不去零、不补位。"""
    if books is not None:
        hit, _ = resolve(vol, books)
        if hit is not None:
            return hit
    return str(vol)
