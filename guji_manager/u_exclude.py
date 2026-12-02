"""u 回填排除名单：这些人裁事件（及其迁移件）一律不补字格永久编号 u（2026-12-02，CV0 定，抄 CV4）。

起因：殿本 01 册（旧名 vol01）批次 `ZM-vol01-roster-renum-rehuman-20261120`（335 条，87–129 页，职名页重编号后重做的人裁）
部分重绑错位；同页段上的 `~q~r~r` 迁移件（旧批次迁过三次、没 u、包现在不采信）里也有约 28 格人裁字与图不符。给它们补 u
会让这些错字立刻在包里生效、进 book-text。详情 ai-team `domain/文本/降待审/殿本/88页数字差解释-2026-12-02.md`。

谁看这张表（都只「不补」，不删、不作废已有事件）：
- `u_stamp.stamp_human`（manager EventLog 写入前盖 u）：名单内的不盖；`require_u` 因而整批拒写并点名排除名单；
- `guji uid stamp`（`uid.cli.stamp_lines`）：名单内的不补、列进「补不上」；
- `guji uid migrate-plan`（`u_migrate.plan_human`／`rescue_human`／`bind_rescue`）：名单内的直接进清单、不迁不救；
- `guji uid anchor-fill`（`u_migrate.u_anchor_fill`）：名单内的 `~u` 抄件不补锚档。

匹配（`why_excluded`）：事件的**根批次**（批次名去掉 `~q`／`~r`／`~u` 等迁移后缀；没批次时从事件 id `evt_<批次>_<序号>~…` 里取）
- 前缀是 `batch_prefix` → 排除（含它所有派生件：`~u`、`~q`、`~q~r~r`……）；
- 或：迁移后缀里含 `suffix`（如 `~q~r~r`，含它再抄的 `~q~r~r~u`）、格在 `books` 里、页号在 `pages` 段内 → 排除。

解除：等 CV0 通知，删掉对应条目、发 manager PATCH。
"""
from __future__ import annotations

import re

RULES: tuple[dict, ...] = (
    {"name": "zm01-roster-renum-rehuman", "batch_prefix": "ZM-vol01-roster-renum-rehuman",
     "why": "殿本 01 册职名页重编号重做人裁，部分重绑错位（CV0 12-02）"},
    {"name": "zm01-p87-129-qrr", "suffix": "~q~r~r", "books": ("vol01", "01"), "pages": (87, 129),
     "why": "殿本 01 册 87–129 页 ~q~r~r 迁移件，部分错位、补 u 会让错字生效（CV0 12-02）"},
)

_ID = re.compile(r"^evt_(.+)_\d+((?:~[a-z]+)*)$")
_SUF = re.compile(r"((?:~[a-z]+)*)$")


def _get(e, k):
    return e.get(k) if isinstance(e, dict) else getattr(e, k, None)


def split_batch(batch: str | None, eid: str | None) -> tuple[str, str]:
    """(根批次, 迁移后缀串)。批次 `X~q~r~r` → (X, ~q~r~r)；没批次用 id `evt_X_000001~q~r~r`。"""
    if batch:
        m = _SUF.search(batch)
        suf = m.group(1) if m else ""
        return batch[:len(batch) - len(suf)], suf
    m = _ID.match(eid or "")
    return (m.group(1), m.group(2)) if m else ("", "")


def _cell(e) -> str | None:
    t = _get(e, "target")
    if t is not None:
        k = t.get("key") if isinstance(t, dict) else getattr(t, "key", None)
        if k:
            return str(k)
    c = _get(e, "cell")                         # u_migrate 的清单行 {id, cell, …}
    return str(c) if c else None


def why_excluded(e) -> str | None:
    """事件（cv 事件对象、库表行 dict、或 u_migrate 的 {id, cell} 行）在排除名单里 → 名单名与理由；不在 → None。"""
    root, suf = split_batch(_get(e, "batch"), _get(e, "id"))
    if not root and not suf:
        return None
    cell = _cell(e) or ""
    parts = cell.split(":")
    for r in RULES:
        if r.get("batch_prefix") and root.startswith(r["batch_prefix"]):
            return f"{r['name']}：{r['why']}"
        if r.get("suffix") and r["suffix"] in suf and len(parts) >= 2 and parts[0] in r["books"]:
            try:
                pg = int(parts[1])
            except ValueError:
                continue
            lo, hi = r["pages"]
            if lo <= pg <= hi:
                return f"{r['name']}：{r['why']}"
    return None
