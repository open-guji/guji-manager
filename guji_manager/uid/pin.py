"""入账时人定「这一格接哪个旧 u」（12-25 MJ，脉经 5 册 46 页半格并整格）。

自动配对把旧半格并成整格时，偶尔会把书文在用的旧 u 记成退役、给整格发新号（或接成别的 u），
而书文那几格的 u 本来就该延续下去。以前只能 ``GUJI_UID_GONE_LIST`` 放行退役（书文跟着丢号）或手改账。
这里给一个只增不改的口子：``GUJI_UID_PIN_LIST=<TSV>``，逐格写「册、新格、接的 u、并进来的 u、理由」，
``enter_page`` 配完对后按它改这一页的 map 与谱系，再照常过所有闸（书文挂字退役闸、字闸、verify）。

TSV 列（有表头行也行，``#`` 开头的行跳过）：``册<TAB>格<TAB>u<TAB>并入<TAB>理由``
  - 格：新切分里的格号，可带册前缀（``5:46:2:1`` 或 ``46:2:1``）；
  - u：这格要接的旧 u，必须是该页现行账行里在用的号；
  - 并入：逗号分隔的旧 u（可空），记 ``{u: x, into: u}``；也必须是该页现行在用的号；
  - 理由：必填（看图依据），记进账行 ``pins``。

拒绝（抛 ``PinError``，整次不写）：格不在新切分里、u／并入不在该页现行账行、u 已被本页别的格配上、
同一 u 钉了两格、理由空。只动点名的格；钉名单里别的册、别的页不影响本页。"""
from __future__ import annotations

import csv
import os
from pathlib import Path


class PinError(SystemExit):
    pass


def load(path: str | None, book: str) -> dict[int, list[dict]]:
    """按页分组的钉：``{页: [{cell, u, into: [..], why}]}``；只取 ``book`` 这一册的行。"""
    if not path:
        return {}
    out: dict[int, list[dict]] = {}
    for row in csv.reader(Path(path).read_text(encoding="utf-8").splitlines(), delimiter="\t"):
        if not row or not row[0].strip() or row[0].lstrip().startswith("#") or row[0].strip() in ("册", "book"):
            continue
        row = (row + [""] * 5)[:5]
        b, cell, u, into, why = (x.strip() for x in row)
        if str(b).lstrip("0") != str(book).lstrip("0"):
            continue
        if not why:
            raise PinError(f"✗ GUJI_UID_PIN_LIST：{b} {cell} u{u} 没写理由（看图依据必填）")
        parts = cell.split(":")
        if len(parts) == 3:
            parts = [str(book)] + parts
        if len(parts) != 4:
            raise PinError(f"✗ GUJI_UID_PIN_LIST：格号 {cell!r} 不是 页:列:格（可带册前缀）")
        full = ":".join([str(book)] + parts[1:])
        try:
            uu = int(u)
            ins = [int(x) for x in into.replace("，", ",").split(",") if x.strip()]
        except ValueError:
            raise PinError(f"✗ GUJI_UID_PIN_LIST：{cell} 的 u／并入不是整数：{u!r} {into!r}") from None
        out.setdefault(int(parts[1]), []).append({"cell": full, "u": uu, "into": ins, "why": why})
    return out


def from_env(book: str) -> dict[int, list[dict]]:
    return load(os.environ.get("GUJI_UID_PIN_LIST"), book)


def apply(m, page: int, prev_us: set[int], pins: list[dict]) -> list[dict]:
    """就地改 ``m``（``match.PageMatch``：map、lineage、via）。返回记进账行的 ``pins``。"""
    if not pins:
        return []
    seen: set[int] = set()
    applied: list[dict] = []
    pinned_us = {int(p["u"]) for p in pins}
    for p in pins:                                   # 并入号又是另一条钉的号：后写的会盖掉前面的并入（GM2 12-25 建议提示）
        clash = sorted(set(int(x) for x in p["into"]) & (pinned_us - {int(p["u"])}))
        if clash:
            import sys as _sys
            print(f"⚠ 第 {page} 页钉 {p['cell']}←u{p['u']} 的并入号 {clash} 也是别的钉的号：后写的会盖掉前面的并入，核对钉单", file=_sys.stderr)
    for p in pins:
        cell, u, ins = p["cell"], int(p["u"]), [int(x) for x in p["into"]]
        if u in seen:
            raise PinError(f"✗ 钉 u{u} 写了两格（第 {page} 页）")
        seen.add(u)
        if cell not in m.map:
            raise PinError(f"✗ 钉的格 {cell} 不在这次切分里（第 {page} 页）")
        for x in [u] + ins:
            if x not in prev_us:
                raise PinError(f"✗ 钉 {cell}：u{x} 不是第 {page} 页现行账行里在用的号（只许接本页的旧号）")
        holder = next((k for k, v in m.map.items() if int(v) == u and k != cell), None)
        if holder is not None:
            raise PinError(f"✗ 钉 {cell}←u{u}：u{u} 已经配给了本页的 {holder}（先把那格也钉了，或核对配法）")
        old = int(m.map[cell])
        m.map[cell] = u
        drop = {u} | set(ins)
        new_lineage = []
        for x in m.lineage:
            xu = int(x["u"]) if x.get("u") is not None else None
            if xu in drop and (x.get("gone") or x.get("into") is not None):
                continue                                   # 不再退役／并入：后面按钉重记
            if xu == old and old != u and (x.get("new") or x.get("split_from") is not None):
                continue                                   # 被顶掉的是这次新发的号：不留痕（号作废，不复用）
            if x.get("into") is not None and int(x["into"]) == old and old != u:
                x = {**x, "into": u}                       # 原本并进被顶掉那号的，改并进钉的号
            new_lineage.append(x)
        if old != u and old in prev_us and old not in ins:
            ins = ins + [old]                              # 被顶掉的旧号也有去处：并进钉的号
        for x in ins:
            if x == u:
                continue
            if any(int(v) == x for v in m.map.values()):
                raise PinError(f"✗ 钉 {cell}：并入的 u{x} 还配在本页别的格上，不能并")
            new_lineage.append({"u": x, "into": u})
        m.lineage[:] = new_lineage
        m.via["pin"] = m.via.get("pin", 0) + 1
        applied.append({"cell": cell, "u": u, "into": sorted(set(ins) - {u}), "replaced": old if old != u else None, "why": p["why"]})
    return applied
