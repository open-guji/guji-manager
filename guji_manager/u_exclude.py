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
- 或：迁移后缀里含 `suffix`（给了才比；`~q`：含 `~q`、`~q~r`、`~q~r~r`、`~q~r~r~u`）、根批次在 `roots` 里（给了才比）、格在 `books` 里、页号在 `pages` 段内 → 排除。

注意中心库的 `book` 列跨工作区重名（漢書也有 vol01）：规则靠殿本特有的根批次名区分，查数时要带 `ws='siku-zongmu'`。

解除：等 CV0 通知，删掉对应条目、发 manager PATCH。
"""
from __future__ import annotations

import re

RULES: tuple[dict, ...] = (
    {"name": "zm01-roster-renum-rehuman", "batch_prefix": "ZM-vol01-roster-renum-rehuman",
     "why": "殿本 01 册职名页重编号重做人裁，部分重绑错位（CV0 12-02）"},
    # 87–129 页 ~q~r~r 迁移件（315 条，297 条没 u）出自下面 14 个根批次；同一批人裁的 ~q（锚 rev 3）、~q~r（rev 4）中间件
    # 也排除：册 yaml 一旦写 source_rev_compat [3,4]（cv feat/source-rev-compat），它们会重新过闸，补了 u 一样让错字生效。
    {"name": "zm01-p87-129-q", "suffix": "~q", "books": ("vol01", "01"), "pages": (87, 129),
     "roots": ("vol01-list:vol01-v1-rest-decide", "H-rerun-diff-vol01-1019", "vol01-list:vol01-v1-pending173-decide",
               "vol01-1-195,197-204,206-decide", "H-A34-vol01-legacy-handedits-1023b-anchored", "H-boxfix-vol01-2026-10-18",
               "H-A34-vol01-legacy-handedits-1023-anchored", "vol01-91-95-decide", "H-M7-variant-batch2-1020",
               "vol01-review8-1016-decide", "H-A34-vol01-legacy-handedits-1023c-anchored", "H-web-vol01-2026-10-18b",
               "vol01-81-90-decide", "H-A24-719-libfix-1025"),
     "why": "殿本 01 册 87–129 页 ~q~r~r 迁移件及其 ~q／~q~r 中间件，部分错位、补 u 会让错字生效（CV0 12-02）"},
    # 锚 rev 4 的原件（殿本 87–129 页只有这两批网站票，共 48 条）连同派生件：殿本写 source_rev_compat [3,4] 后会重新过闸（协调者 12-02 定）。
    {"name": "zm01-p87-129-rev34", "books": ("vol01", "01"), "pages": (87, 129),
     "roots": ("H-web-vol01-001-r6-2026-11-08", "H-web-vol01-001-r9-2026-11-09"),
     "why": "殿本 01 册 87–129 页锚 rev 3／4 的人裁原件（写 source_rev_compat 后重新过闸），补 u 前要先核（协调者 12-02）"},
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
        if (r.get("suffix") or r.get("roots")) and (not r.get("suffix") or r["suffix"] in suf) \
                and (not r.get("roots") or root in r["roots"]) and len(parts) >= 2 and parts[0] in r["books"]:
            try:
                pg = int(parts[1])
            except ValueError:
                continue
            lo, hi = r["pages"]
            if lo <= pg <= hi:
                return f"{r['name']}：{r['why']}"
    return None
