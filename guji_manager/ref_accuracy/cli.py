"""`guji ref-accuracy` / `guji-manager ref-accuracy` 命令行入口。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .compare import run_comparison
from .render import render_markdown


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="guji ref-accuracy",
        description="生成古籍与通行电子参校本的准确性对照报告（四分类 + 增删共识 + 跳空槽位报警 + 对称 4-gram）",
    )
    ap.add_argument("--book-title", required=True, help="书名（用于报告标题）")
    ap.add_argument("--book-dir", required=True, help="book-text default 目录（含 *.char.json）")
    ap.add_argument("--vol", action="append", help="可选：只比对指定册号（可重复或逗号分隔，如 --vol 27,48）")
    ap.add_argument("--ref", action="append", required=True, help="参校本：名称=路径（可重复；支持 *.md 目录或单 *.txt）")
    ap.add_argument("--unihan", help="Unihan_Variants.txt 路径")
    ap.add_argument("--variant-ledger", help="本书异体账 JSON 路径")
    ap.add_argument("--non-variant", help="禁作异体的语义字对 JSON 路径")
    ap.add_argument("--extra-variant", help="补充异体字对 JSON 路径")
    ap.add_argument("--no-gm-dicts", action="store_true", help="不自动并入 guji-manager 内置 non_variant_pairs / variant_pairs_extra")
    ap.add_argument("--ngram-check", action="store_true", help="对 >=2 份参校本共同差异做对称 4-gram 检验")
    ap.add_argument("--max-indel-items", type=int, default=50, help="JSON 中每类增删/多字替换明细保留上限（默认 50）")
    ap.add_argument("--out-json", required=True, help="输出 JSON 路径")
    ap.add_argument("--out-md", required=True, help="输出 Markdown 报告路径")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    refs: list[tuple[str, Path]] = []
    for spec in args.ref:
        if "=" not in spec:
            ap.error(f"--ref 格式应为 名称=路径：{spec}")
        name, path_s = spec.split("=", 1)
        refs.append((name, Path(path_s)))

    out_obj, def_vols = run_comparison(
        args.book_title,
        Path(args.book_dir),
        refs,
        vol_filter=args.vol,
        unihan_path=Path(args.unihan) if args.unihan else None,
        ledger_path=Path(args.variant_ledger) if args.variant_ledger else None,
        non_var_path=Path(args.non_variant) if args.non_variant else None,
        extra_var_path=Path(args.extra_variant) if args.extra_variant else None,
        use_gm_dicts=not args.no_gm_dicts,
        ngram_check=args.ngram_check,
        max_indel_items=args.max_indel_items,
    )

    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(out_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    md = render_markdown(
        args.book_title,
        def_vols,
        out_obj["reports"],
        out_obj["ngram_check"],
        out_obj["indel_consensus"],
    )
    out_md = Path(args.out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(md, encoding="utf-8")

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    print(f"OK: {len(out_obj['reports'])} refs compared -> {out_md}")
    return 0
