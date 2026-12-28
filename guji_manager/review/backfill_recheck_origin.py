"""历史复审条目回填工具（U1）：把被覆写成 `pending_reason="recheck"` 的历史条目恢复出真实原因与 `recheck_origin`。

用法：
    python -m guji_manager.review.backfill_recheck_origin <data_dir_or_items_file> [--dry-run | --apply] [--by <actor>] [--json]

默认 `--dry-run`（只读统计，不改文件）。
处理规则：
- 只扫描当前 `state == "open"` 且 `doc.recheck` 为真的条目（也支持 `--include-all` 扫描全部状态）。
- 若该条当前 `pending_reason` 为 `"recheck"` 或缺失，则从该条历史版本中找最近一条非 `"recheck"` / 非空 / 非 `"unknown"` 的 `pending_reason` 恢复。
- 按 `pending_items.infer_recheck_origin` 推断 `recheck_origin`（显式值 → `reopen_cause` → `reopen_reason`/`detail`/`note` → 上一版非 `recheck` 的 `pending_reason`）。
- 无法推断 `recheck_origin` 时保留为 `None` 并在报告里记为 `unresolved_origin`，不崩溃、不瞎猜。
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Iterable

from . import pending_items as P

BY = "backfill-recheck-origin"


def _iter_item_files(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    root = target / "feedback" / "lists" / "pending"
    if root.is_dir():
        return sorted(root.glob("*/*.items.jsonl"))
    return sorted(target.glob("*.items.jsonl"))


def _read_histories(path: Path) -> dict[str, list[dict]]:
    hist: dict[str, list[dict]] = {}
    if not path.exists():
        return hist
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            hist.setdefault(rec["id"], []).append(rec)
    return hist


def _last_non_recheck_reason(history: Iterable[dict]) -> str | None:
    found: str | None = None
    for rec in history:
        doc = rec.get("doc") or {}
        pr = str(doc.get("pending_reason") or "").strip()
        if pr and pr not in ("recheck", "unknown"):
            found = pr
    return found


def plan_file(path: Path, *, include_all: bool = False) -> dict:
    """分析单个 `.items.jsonl`，返回需回填的条目清单与统计（纯读不写）。"""
    histories = _read_histories(path)
    changes: list[dict] = []
    origin_counts: Counter[str] = Counter()
    scanned = 0
    for iid, hist in histories.items():
        cur = hist[-1]
        if not include_all and cur.get("state") != "open":
            continue
        doc = cur.get("doc") or {}
        if not doc.get("recheck"):
            continue
        scanned += 1
        cur_pr = str(doc.get("pending_reason") or "").strip()
        prev_pr = _last_non_recheck_reason(hist[:-1])
        new_pr = prev_pr if (cur_pr in ("", "recheck") and prev_pr) else None

        prev_doc = {"pending_reason": prev_pr} if prev_pr else (hist[-2].get("doc") if len(hist) >= 2 else None)
        origin = P.infer_recheck_origin(
            doc,
            prev_doc=prev_doc,
            reopen_cause=doc.get("reopen_cause"),
            reopen_reason=doc.get("reopen_reason"),
        )
        cur_origin = str(doc.get("recheck_origin") or "").strip()
        new_origin = origin if (origin and origin != cur_origin) else None

        if new_pr or new_origin:
            origin_counts[origin or "unresolved"] += 1
            changes.append({
                "id": iid,
                "cell": cur.get("cell"),
                "state": cur.get("state"),
                "old_pending_reason": cur_pr or None,
                "new_pending_reason": new_pr or (cur_pr or None),
                "old_recheck_origin": cur_origin or None,
                "new_recheck_origin": new_origin or (cur_origin or None),
            })
        elif not cur_origin:
            origin_counts["unresolved"] += 1
    return {
        "file": str(path),
        "scanned": scanned,
        "planned": len(changes),
        "origin_counts": dict(origin_counts),
        "changes": changes,
    }


def apply_file(path: Path, plan: dict, *, by: str = BY) -> int:
    """按 `plan_file` 的结果追加新版本行到 `.items.jsonl`；返回写入条数。"""
    changes = plan.get("changes") or []
    if not changes:
        return 0
    store = P.ItemStore(path)
    written = 0
    for ch in changes:
        r = store.items.get(ch["id"])
        if r is None:
            continue
        doc = dict(r.get("doc") or {})
        if ch["new_pending_reason"] and ch["new_pending_reason"] != ch["old_pending_reason"]:
            doc["pending_reason"] = ch["new_pending_reason"]
        if ch["new_recheck_origin"] and ch["new_recheck_origin"] != ch["old_recheck_origin"]:
            doc["recheck_origin"] = ch["new_recheck_origin"]
        # 不触碰状态，保持原 state（使用 edit op 避免误触发 _guard_reopen）
        store.put(r, op="edit", by=by, why="U1 回填 pending_reason 与 recheck_origin", doc=doc)
        written += 1
    store.save()
    return written


def backfill(target: Path, *, apply: bool = False, dry_run: bool | None = None,
             include_all: bool = False, by: str = BY) -> dict:
    """扫描目录或单文件；缺省干跑（`dry_run=True` 或未传 `apply=True`）。"""
    effective_apply = (not dry_run) if dry_run is not None else bool(apply)
    files = _iter_item_files(Path(target))
    reports = []
    total_scanned = total_planned = total_applied = 0
    totals_origin: Counter[str] = Counter()
    for f in files:
        rep = plan_file(f, include_all=include_all)
        total_scanned += rep["scanned"]
        total_planned += rep["planned"]
        totals_origin.update(rep["origin_counts"])
        if effective_apply and rep["planned"]:
            rep["applied"] = apply_file(f, rep, by=by)
            total_applied += rep["applied"]
        else:
            rep["applied"] = 0
        reports.append(rep)
    return {
        "target": str(target),
        "apply": effective_apply,
        "dry_run": not effective_apply,
        "files": len(files),
        "scanned": total_scanned,
        "planned": total_planned,
        "applied": total_applied,
        "origin_counts": dict(totals_origin),
        "reports": reports,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="U1：回填历史复审条目的 pending_reason 与 recheck_origin（默认干跑）")
    ap.add_argument("target", help="工作区数据目录或单个 .items.jsonl 文件路径")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="只统计不写盘（默认）")
    mode.add_argument("--apply", action="store_true", help="追加新版本行写入文件")
    ap.add_argument("--include-all", action="store_true", help="同时检查非 open 状态的复审条目")
    ap.add_argument("--by", default=BY, help="写入版本的 by 字段")
    ap.add_argument("--json", action="store_true", help="输出 JSON 报告")
    a = ap.parse_args(argv)
    dry_run = bool(a.dry_run or not a.apply)
    res = backfill(Path(a.target), apply=not dry_run, dry_run=dry_run, include_all=bool(a.include_all), by=a.by)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        act = "待回填（干跑）" if dry_run else "已写入"
        print(f"文件 {res['files']}，复审条目 {res['scanned']}，{act} {res['planned']}（实写 {res['applied']}）")
        if res["origin_counts"]:
            print("recheck_origin 分布：" + "、".join(f"{k}={v}" for k, v in sorted(res["origin_counts"].items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
