"""命令行入口：`python -m guji_manager.qc4f <子命令> ...`"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from .gates import evaluate_gates, flatten_metrics_for_gates
from .glyph_u_audit import audit_glyph_instances, fetch_active_glyph_instances
from .glyph_visual_audit import run_visual_4c_audit
from .index_meta_audit import run_index_meta_audit
from .ref_diff_audit import run_ref_diff_audit
from .seg_defect_audit import load_book_text_vol, run_seg_defect_audit


def _write_json(path: str | None, data: Any) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if path:
        Path(path).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)


def _write_tsv(path: str | None, rows: list[dict[str, Any]]) -> None:
    if not path or not rows:
        return
    keys = list(rows[0].keys())
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, delimiter="\t")
        w.writeheader()
        w.writerows(rows)


def _load_json_opt(path: str | None) -> dict[str, Any] | None:
    if not path:
        return None
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m guji_manager.qc4f", description="4f 质量控制（QC）通用工具集")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_sd = sub.add_parser("seg-defect", help="4f-1: D1 seg_defect + 选字 与 book-text 坐标对账")
    p_sd.add_argument("--ws", required=True, help="中心库工作区/书ID")
    p_sd.add_argument("--bt-default", required=True, help="book-text default/ 目录路径")
    p_sd.add_argument("--out-tsv", help="明细 TSV 输出路径")
    p_sd.add_argument("--out-json", help="指标 JSON 输出路径")

    p_gu = sub.add_parser("glyph-u", help="4f-2: glyph_instances u 覆盖率核查（只读；导出回填计划供正式推库）")
    p_gu.add_argument("--ws", required=True)
    p_gu.add_argument("--bt-default", required=True)
    p_gu.add_argument("--out-tsv")
    p_gu.add_argument("--out-json")
    p_gu.add_argument("--out-plan", help="导出精确匹配 raw.u 候选计划 JSON（严禁直写 D1，需走官方推库更新校验值）")

    p_gv = sub.add_parser("glyph-visual", help="4f-3: 视觉 4c 切片余弦聚类与离群自检")
    p_gv.add_argument("--ws", required=True)
    p_gv.add_argument("--max-per-char", type=int, default=10)
    p_gv.add_argument("--workers", type=int, default=12)
    p_gv.add_argument("--outlier-thresh", type=float, default=0.45)
    p_gv.add_argument("--severe-thresh", type=float, default=0.35)
    p_gv.add_argument("--out-tsv")
    p_gv.add_argument("--out-json")

    p_rd = sub.add_parser("ref-diff", help="4f-4: 4d 独立参校本逐卷对齐")
    p_rd.add_argument("--bt-default", required=True)
    p_rd.add_argument("--ref-dir", required=True)
    p_rd.add_argument("--rare-max-freq", type=int, default=3)
    p_rd.add_argument("--out-tsv")
    p_rd.add_argument("--out-json")

    p_im = sub.add_parser("index-meta", help="4f-5: book-text default/index.json 元数据出口核查")
    p_im.add_argument("--bt-default", required=True)
    p_im.add_argument("--out-tsv")
    p_im.add_argument("--out-json")

    p_cg = sub.add_parser("check-gates", help="汇总各项 JSON 指标并评估 4f 出口门禁")
    p_cg.add_argument("--seg-defect")
    p_cg.add_argument("--glyph-u")
    p_cg.add_argument("--visual")
    p_cg.add_argument("--ref4d")
    p_cg.add_argument("--meta")
    p_cg.add_argument("--out-json")

    args = ap.parse_args(argv)

    if args.cmd == "seg-defect":
        rows, metrics = run_seg_defect_audit(args.ws, Path(args.bt_default))
        _write_tsv(args.out_tsv, rows)
        _write_json(args.out_json, metrics)
        return 0

    if args.cmd == "glyph-u":
        bt_dir = Path(args.bt_default)
        instances = fetch_active_glyph_instances(args.ws)
        bt_index: dict[str, dict[str, dict[str, Any]]] = {}
        for cf in sorted(bt_dir.glob("*.char.json")):
            vol = cf.name.removesuffix(".char.json")
            cidx, _ = load_book_text_vol(bt_dir, vol)
            # 转换 by_key 为 (u, char) 以支持回填计划
            by_key_u: dict[str, tuple[str | None, str]] = {k: (None, ch) for k, ch in cidx["by_key"].items()}
            for u, (k, ch) in cidx["by_u"].items():
                by_key_u[k] = (u, ch)
            bt_index[vol] = {"by_u": cidx["by_u"], "by_key": by_key_u}
        issues, metrics, plan = audit_glyph_instances(instances, bt_index)
        metrics["ws"] = args.ws
        metrics["backfill_planned"] = len(plan)
        if args.out_plan:
            _write_json(args.out_plan, plan)
        _write_tsv(args.out_tsv, issues)
        _write_json(args.out_json, metrics)
        return 0

    if args.cmd == "glyph-visual":
        instances = fetch_active_glyph_instances(args.ws)
        outliers, metrics = run_visual_4c_audit(
            instances,
            max_per_char=args.max_per_char,
            workers=args.workers,
            outlier_thresh=args.outlier_thresh,
            severe_thresh=args.severe_thresh,
        )
        metrics["ws"] = args.ws
        _write_tsv(args.out_tsv, outliers)
        _write_json(args.out_json, metrics)
        return 0

    if args.cmd == "ref-diff":
        selected, metrics = run_ref_diff_audit(
            Path(args.bt_default),
            Path(args.ref_dir),
            rare_max_freq=args.rare_max_freq,
        )
        _write_tsv(args.out_tsv, selected)
        _write_json(args.out_json, metrics)
        return 0

    if args.cmd == "index-meta":
        issues, metrics = run_index_meta_audit(Path(args.bt_default))
        _write_tsv(args.out_tsv, issues)
        _write_json(args.out_json, metrics)
        return 0

    if args.cmd == "check-gates":
        flat = flatten_metrics_for_gates(
            seg_defect=_load_json_opt(args.seg_defect),
            glyph_u=_load_json_opt(args.glyph_u),
            visual=_load_json_opt(args.visual),
            ref4d=_load_json_opt(args.ref4d),
            meta=_load_json_opt(args.meta),
        )
        report = evaluate_gates(flat)
        _write_json(args.out_json, report)
        return 0 if report["overall"] != "FAIL" else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
