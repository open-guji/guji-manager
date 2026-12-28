"""排除失效名单（cv 重放、换包护真字，2026-12-28，CV0 2049 六条）：开跑前现算，写进工作区 `config/exclusion_lift.json`，cv 只读这份。

`figure_cells`（导出路径）已经护住「认不出但书文是真字／更晚有字人裁／非本人非字」的格；重放（cv Step7 `_exclusion_off`）与换包
（读 Step7 产物的 `report/slots`）读排除名单走 cv 的 `load_exclusions`，原来护不到。这里用**同一个判断**（`figure_cells` 跳过的格）
算出一份名单，写成 cv 认的文件（格式与停规矩见 cv `open_guji_cv/clustering/exclusion_lift.py`）：

    {"schema": 1, "made_at": "<UTC>", "exclusions_sha256": "<crop_exclusions.jsonl 字节的 sha256>",
     "cells": [{"id": "vol05:148:2:14", "u": 123456, "why": "text_char|later_char|unreadable|nonchar_kept"}, …]}

- **开跑时现算，不是每晚文件**：重放、换包开跑前跑 `guji exclusion-lift --write`；cv 看名单摘要与生成时间，过旧或名单后来变了就停。
- **按册＋u**：没有 u 的项（老事件无锚）cv 对不上，不猜格号、照旧排除，这里数出来单列让书线核（`no_u`）。
- 读不到书文现字的格（`why=unreadable`）也放开：宁停不改，保留包里原字。
- **限制**：gate／pipeline 来源行没有页图摘要（page_sha256），页图换过的册这份名单保护不到：换过图的册先不重放。账里对不上 u 的格 cv 停这一册（不照旧排除）。
- 放开后 cv 照常走放行闸，不直接落字；有更晚字人裁的按人裁。
"""
from __future__ import annotations

import os

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = 1


#: 重放真按这些来源的行排除（与 cv `exclusion_lift.LIFT_ORIGINS` 同）：不按来源挑（三国志 pipeline 365 格版心，总管 12-28）。
LIFT_ORIGINS = ("human", "rule", "gate", "pipeline")


def _is_pua(ch: str) -> bool:
    """私用区字（组字占位，如全唐文 007 u12862 U+10C000）：当真字护，不当占位。"""
    return bool(ch) and any(0xE000 <= ord(c) <= 0xF8FF or 0xF0000 <= ord(c) <= 0x10FFFD for c in ch)


def _allowed_blank(ids, vol):
    from ..blank_ok import allowed
    return allowed(ids, vol)


def _books(ex: dict) -> list[str]:
    """名单里有人裁行或规则行的册（不只图片格：not_text／damaged／crop_defect 等任何原因，书文现为真字都不许静默变 □，CV0 2049、总管 12-28）。"""
    return sorted({str(k).removeprefix("v2:").split(":")[0] for k, r in ex.items() if r.get("origin") in LIFT_ORIGINS or r.get("reason") == "figure"})


def _other_rows(ex: dict, book: str, have: set[str], tc) -> list[dict]:
    """人裁行／规则行里**不是图片格**的排除行：书文现字（按格号找）是真字且没在 figure 判断里处理过 → 放开（why=text_char_other）。
    按格号读书文现字；格号找不到（换过包）的不猜，留在排除；u 取该格在书文里的现 u（对不上 cv 当没有）。"""
    from ..real_char import is_real_char
    chars = getattr(tc, "chars", None) or {}
    u_by_a = getattr(tc, "u_by_a", None) or {}
    out = []
    for k, r in ex.items():
        if not k.startswith(f"{book}:") or r.get("origin") not in LIFT_ORIGINS or r.get("reason") == "figure" or k in have:
            continue
        ch = chars.get(k.split(":", 1)[1])
        if is_real_char(ch):                       # 统一判断（real_char）：私用区造字算真字，○ 阙文记号也护
            u = u_by_a.get(k.split(":", 1)[1])
            out.append({"id": k, "u": int(u) if u is not None else None, "why": "text_char_other"})
    return out


def build_lift(exclusions_path: str | Path | None = None, log=None, sha_of=None, books: list[str] | None = None,
               text_reader=None, now: datetime | None = None, blank_ok: dict | None = None) -> dict:
    """现算排除失效名单（不写文件）。`text_reader(book)` → (text_char_of, err)，缺省 `book_text_reader`（测试可换）。"""
    from .._cv import default_path, load_exclusions
    from .figures import book_text_reader, figure_cells
    path = Path(exclusions_path) if exclusions_path else Path(default_path())
    if not path.is_file():
        raise RuntimeError(f"排除名单 {path} 不存在或读不了：拒绝写失效名单（不当空名单照写）")
    ex = load_exclusions(str(path))
    reader = text_reader or book_text_reader
    _bo_all = blank_ok          # 测试可直接给 {u: 依据}；缺省按 ws＋册＋u 读允许变空表（blank_ok.allowed，唯一读法）
    try:                        # 工作区 id（.central.json 的 ws 或 workspace.yaml 的 id），不是 GUJI_WORKSPACE 的目录名
        from ..datastore.packs import _ws_name
        _ws_ids = {_ws_name()}
    except BaseException:  # noqa: BLE001  读不出归属：允许表一律不放行（不默认放行）
        _ws_ids = set()
    _ws_ids |= {x for x in (os.environ.get("GUJI_WS_ID", ""),) if x}
    cells: list[dict] = []
    allowed_blank: list[str] = []
    for book in books or _books(ex):
        tc, _err = reader(book)
        n0 = len(cells)
        skipped, u_out, why, described = [], {}, {}, []
        figure_cells(book, str(path), log=log, sha_of=sha_of, text_char_of=tc, skipped=skipped, u_out=u_out, why_out=why, described=described)
        u_by_a = getattr(tc, "u_by_a", None) or {}
        if _err is not None and any(k.startswith(f"{book}:") and r.get("origin") in LIFT_ORIGINS and r.get("reason") != "figure" for k, r in ex.items()):
            # 读不到书文现字（缺字格身份账／工作区配置等）：不许当「放出 0 格」——执行机上缺账就等于没有保护
            raise RuntimeError(f"{book}：读不到书文现字（{type(_err).__name__}: {str(_err)[:80]}），算不出排除失效名单：停下，不当 0 格处理。请先补身份账／工作区配置（workspace.yaml、字格身份账）再跑")
        for k in described:        # 用户写了部件描述的认不出：导出照用户的导，但书文现字是私用区组字（007 u12862）时重放、换包不许抹掉
            try:
                ch = tc(k, u_out.get(k) if u_out.get(k) is not None else u_by_a.get(k.split(":", 1)[1]))      # 事件没带 u：按格号补现 u（同下面 skipped 循环；全唐文 007:77:9:15 u12862）
            except Exception:  # noqa: BLE001
                ch = None
            if ch and _is_pua(ch):
                skipped.append(k)
                why[k] = "pua_char"
        for k in skipped:
            u = u_out.get(k)
            if u is None:                                       # 老事件没带 u：用该格现在书文里的 u（按格号），格号变过的拿不到就留 None，cv 会停这一册
                u = u_by_a.get(k.split(":", 1)[1])
            cells.append({"id": k, "u": int(u) if u is not None else None, "why": why.get(k, "text_char")})
        cells.extend(_other_rows(ex, book, {c["id"] for c in cells}, tc))
        blank_ok = _bo_all if _bo_all is not None else _allowed_blank(_ws_ids, book)
        mine = [c for c in cells[n0:]]               # 只过滤本册新加的格：允许表按册，别册的格不能用本册的表筛（同号 u 会误删）
        keep = [c for c in mine if c["u"] is None or c["u"] not in blank_ok]
        allowed_blank += [c["id"] for c in mine if c not in keep]
        cells = cells[:n0] + keep
    made = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        from .._cv import feedback_root
        ev_root = str(feedback_root())
    except Exception:  # noqa: BLE001
        ev_root = ""
    return {"schema": SCHEMA, "made_at": made,
            "events_root": ev_root,                                            # 事件日志位置（换包自查：空名单而排除表有 figure 行＝没读到事件日志）
            "figure_rows": sum(1 for r in ex.values() if r.get("reason") == "figure"),
            "exclusions_sha256": hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "",
            "allowed_blank": sorted(allowed_blank),                           # 允许变空表点名的格：不放开，照旧排除（允许表优先）
            "cells": sorted(cells, key=lambda c: c["id"])}


def lift_path(exclusions_path: str | Path | None = None) -> Path:
    from .._cv import default_path
    return Path(exclusions_path or default_path()).with_name("exclusion_lift.json")


def write_lift(doc: dict, exclusions_path: str | Path | None = None) -> Path:
    p = lift_path(exclusions_path)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)
    return p


def summary(doc: dict) -> str:
    cells = doc["cells"]
    by: dict[str, int] = {}
    for c in cells:
        by[c["why"]] = by.get(c["why"], 0) + 1
    no_u = [c["id"] for c in cells if c["u"] is None]
    s = f"排除失效名单：{len(cells)} 格（" + "、".join(f"{k} {v}" for k, v in sorted(by.items())) + "）"
    if no_u:
        s += f"；其中 {len(no_u)} 格没有 u（cv 对不上、照旧排除，请书线核）：{no_u[:8]}"
    if doc.get("allowed_blank"):
        s += f"；{len(doc['allowed_blank'])} 格在允许变空表（swap_blank_ok）里，允许表优先、不放开：{doc['allowed_blank'][:8]}"
    return s
