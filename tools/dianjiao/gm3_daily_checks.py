"""GM3 每日只读对账（12-27 审查计划 P1-4）：假人裁、（册,u）对得上、人裁格守恒、溯源字段缺失、撤回档案。

只读、不连库：输入是调用方拉到本机的行（``DecisionsClient.rows_page`` 串行翻页、``void_log`` 按册查），输出同 ``gm3_metrics`` 的 TVQ 行。
**读不到＝value:null＋MISSING，不写 0**（接入契约 §2）。阈值见 ai-team ``domain/GM/GM3/metrics/thresholds.yaml``，action 只准 notify。

标签（站名 GM3L＝账目对账，GM3A＝放行记录，GM3W＝撤回）：
- GM3L.FAKE_HUMAN_N／FAKE_HUMAN_NEW_N（近 7 天新写的，才是告警对象；存量是历史基线）：level=human 的 confirm 行里，按 ``decision_ai_gap.human_tier`` 判为「模型」（submitted_by 是 model／claude／anon:<线名>，批名带「歲暫歸一」）的行数。
  这是中心库一侧的「假人裁」线索（人裁级别写在模型行上）；包里标 human 而库里什么都没有的那种，要有包才查得出（GM2 的 pin_state），这里查不到。
- GM3L.U_KEY_MISMATCH_N：行的 cell_key 首段（册）与 book 字段对不上的行数（u 只在一册内唯一；册号错了就是误配用户票的来路）。
- GM3L.U_MULTI_BOOK_N：同一个 u 出现在多个册里的 u 数，只记数，不告警（正常；按 u 单查才出事，出事看上一条）。
- GM3L.HUMAN_CELLS_N／HUMAN_CELLS_LOST_N：人裁格（册|u）总数；与上次记录比，消失又没在撤销留档里的格数。换包／整册重跑把人裁格弄丢就是这条涨。
  第一次没有上次记录：LOST 写 null＋MISSING（detail.nobase）。
- GM3A.PROV_MISSING_RATE：prov 生效日（--prov-since）以后写的 AI 放行行里，没有合格 prov（``guji_manager.prov.check_prov``）的占比；没有生效日以后的行＝null。
- GM3W.WITHDRAW_RATE：沿用 ``gm3_metrics.withdraw_rate``，档案来自撤销留档（decision_void_log）。
"""
from __future__ import annotations

import collections
import json
from datetime import datetime, timedelta

import gm3_metrics as gm

SRC = "gm3_daily_checks@v1"


def _row(ts, tag, value, n, window, unit, detail=None, quality=None):
    r = gm._row(ts, tag, value, n, window, unit, detail, src=SRC)
    if value is None:
        r["quality"], r["n"] = "MISSING", (n if n else None)
    elif quality:
        r["quality"] = quality
    return r


def _extra(r):
    ex = r.get("extra")
    if isinstance(ex, str):
        try:
            ex = json.loads(ex)
        except ValueError:
            ex = {}
    return ex if isinstance(ex, dict) else {}


def _book(r):
    return str(r.get("book") or "").lstrip("0")


def fake_human(ws, human_rows, ts, tier=None, days=7):
    if tier is None:
        from guji_manager.human_prov import model_tier

        def tier(r):      # 用户本人 anon 白名单（anon:sheldon 等）不算假人裁
            return "模型" if model_tier(r) else "其他"
    cells, by = [], collections.Counter()
    n = new = 0
    cut = (datetime.fromisoformat(ts.replace("Z", "+00:00")) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for r in human_rows:
        if r.get("kind") != "confirm" or r.get("level") != "human":
            continue
        n += 1
        rr = {**r, "extra": _extra(r)}
        if tier(rr) == "模型":
            by[str(r.get("submitted_by") or "")] += 1
            if str(r.get("ts") or "") >= cut:
                new += 1
            if len(cells) < 50:
                cells.append([r.get("book"), r.get("u"), r.get("value"), r.get("submitted_by"), r.get("batch")])
    return [_row(ts, f"BOOK.{ws}.ALL.GM3L.FAKE_HUMAN_N", sum(by.values()), n, "all", "count", {"by": by.most_common(10), "cells": cells, "note": "历史存量基线，看涨不看绝对值"}),
            _row(ts, f"BOOK.{ws}.ALL.GM3L.FAKE_HUMAN_NEW_N", new, n, f"rolling:{days}d", "count", {"days": days})]


def u_integrity(ws, rows, ts):
    mism, per_u, sample = 0, collections.defaultdict(set), []
    for r in rows:
        if r.get("u") in (None, ""):
            continue
        head = str(r.get("cell_key") or "").split(":")[0].lstrip("0")
        if head and _book(r) and head != _book(r):
            mism += 1
            if len(sample) < 30:
                sample.append([r.get("book"), r.get("u"), r.get("cell_key"), r.get("id")])
        per_u[r["u"]].add(_book(r))
    multi = sum(1 for s in per_u.values() if len(s) > 1)
    return [_row(ts, f"BOOK.{ws}.ALL.GM3L.U_KEY_MISMATCH_N", mism, len(rows), "all", "count", {"rows": sample}),
            _row(ts, f"BOOK.{ws}.ALL.GM3L.U_MULTI_BOOK_N", multi, len(per_u), "all", "count", {"note": "只记数，不告警"})]


def human_cells(human_rows) -> set[str]:
    return {f"{_book(r)}|{r['u']}" for r in human_rows if r.get("kind") == "confirm" and r.get("level") == "human" and r.get("u") not in (None, "")}


def human_conservation(ws, cur: set[str], prev: set[str] | None, voided: set[str], ts):
    out = [_row(ts, f"BOOK.{ws}.ALL.GM3L.HUMAN_CELLS_N", len(cur), len(cur) or 1, "all", "cells")]
    if prev is None:
        out.append(_row(ts, f"BOOK.{ws}.ALL.GM3L.HUMAN_CELLS_LOST_N", None, 0, "day", "cells", {"nobase": True}))
    else:
        lost = sorted(prev - cur - voided)
        out.append(_row(ts, f"BOOK.{ws}.ALL.GM3L.HUMAN_CELLS_LOST_N", len(lost), len(prev) or 1, "day", "cells",
                        {"cells": lost[:50], "explained_by_void": len((prev - cur) & voided)}))
    return out


def prov_missing(ws, ai_rows, since: str | None, ts):
    tag = f"BOOK.{ws}.ALL.GM3A.PROV_MISSING_RATE"
    if not since:
        return [_row(ts, tag, None, 0, "all", "ratio", {"nodata": "没给 prov 生效日"})]
    from guji_manager.prov import check_prov
    rs = [r for r in gm.ai_confirms(ai_rows) if str(r.get("ts", "")) >= since]
    if not rs:
        return [_row(ts, tag, None, 0, f"since:{since}", "ratio", {"nodata": "生效日以后没有 AI 放行行"})]
    bad, by = 0, collections.Counter()
    for r in rs:
        p = _extra(r).get("prov")
        if p is None or check_prov(p):
            bad += 1
            by[str(r.get("batch") or "")] += 1
    return [_row(ts, tag, round(bad / len(rs), 4), len(rs), f"since:{since}", "ratio", {"missing": bad, "top_batches": by.most_common(10)})]


def void_archive(void_rows):
    """撤销留档行 → withdraw_rate 要的「被撤的整行」（row.extra 是 JSON 串）。"""
    out = []
    for v in void_rows:
        row = v.get("row")
        if isinstance(row, str):
            try:
                row = json.loads(row)
            except ValueError:
                continue
        if isinstance(row, dict) and not v.get("restored_at"):
            out.append({**row, "extra": _extra(row)})
    return out


def voided_human_cells(void_rows) -> set[str]:
    return human_cells(void_archive(void_rows))
