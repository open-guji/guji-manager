#!/usr/bin/env python3
"""`guji text stage-export <册>`：为第三步（3a 文意判字、3b 标点、3c 专名）导出本地暂存书文（staging）。

背景（2026-12-30，用户定「2e 取消，整体挪到 3d，等 3a–3c 都做完了再落 book-text v0.1、待审上网」）：
  - 2d 出口标 ★main 包、入字格身份账（u）后，**不落 book-text、不开 pending_items**；
  - 3a（wenyi-batch / near-wenyi）和 3b/3c（build_segments_v2 / to_punct / text punct|entity）需要读序字流与 u；
  - 本命令把 ★main 包＋身份账导出到本机工作区 `reports/<册>/_staging/`（含 `<章>.char.json`、`<章>.cord.json`、
    `<章>.norm.json`、`umap.json`、最小 `index.json`），**绝不碰 book-text 仓、绝不往 D1 写待审条目**；
  - 3a 判完并重跑末步 `char_decide` 标新 ★main 后，再跑一遍本命令刷新 staging，给 3b/3c 直接在定字后的字流上标。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


def stage_dir(ws: Path, book: str) -> Path:
    return Path(ws) / "reports" / book / "_staging"


def umap_from_char(char_doc: dict) -> dict[str, int]:
    """从 `<章>.char.json` 抽出 `{格位 a: u}`（供 3b/3c `to_punct.py` 等使用）。"""
    out: dict[str, int] = {}
    for pg in char_doc.get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                if isinstance(c, dict) and c.get("a") and c.get("u") is not None:
                    out[str(c["a"])] = int(c["u"])
    return out


def write_staging_meta(out: Path, chapter: str, char_doc: dict, *, book: str, label: str, text_id: str,
                       title: str | None = None) -> dict:
    """在 staging 目录写出 `umap.json`（及 `{chapter}.umap.json`）、兼容 `text_sample` 的最小 `index.json` 与 `_staging_meta.json`。
    若同一目录已导出过同书其它册（多册共用 `--out` staging 目录），`index.json` 与 `_staging_meta.json` 按章合并，不覆盖兄弟册。"""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    umap = umap_from_char(char_doc)
    umap_text = json.dumps(umap, ensure_ascii=False)
    (out / "umap.json").write_text(umap_text, encoding="utf-8")
    (out / f"{chapter}.umap.json").write_text(umap_text, encoding="utf-8")
    tv = str(char_doc.get("version") or "0.1.0")
    pages = sorted({int(pg["page"]) for pg in (char_doc.get("pages") or []) if isinstance(pg, dict) and pg.get("page")})
    ent = {
        "n": int(chapter) if str(chapter).isdigit() else 0,
        "file": str(chapter),
        "title": title or str(chapter),
        "char_file": f"{chapter}.char.json",
        "cord_file": f"{chapter}.cord.json",
        "norm_file": f"{chapter}.norm.json",
        "punct_file": f"{chapter}.punct.json",
        "entity_file": f"{chapter}.entity.json",
        "pages": f"{pages[0]}-{pages[-1]}" if pages else "",
        "text_version": tv,
        "staging": True,
    }
    prev_chapters: list[dict] = []
    idx_p = out / "index.json"
    if idx_p.is_file():
        try:
            old_idx = json.loads(idx_p.read_text(encoding="utf-8"))
            if old_idx.get("staging") and old_idx.get("book_id") == text_id:
                prev_chapters = [c for c in (old_idx.get("chapters") or []) if str(c.get("file")) != str(chapter)]
        except (OSError, ValueError):
            prev_chapters = []
    merged_chapters = sorted(prev_chapters + [ent], key=lambda c: (int(c.get("n") or 0), str(c.get("file") or "")))
    idx = {"book_id": text_id, "staging": True, "total_chapters": len(merged_chapters), "chapters": merged_chapters}
    idx_p.write_text(json.dumps(idx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ch_meta = {
        "book": book,
        "chapter": str(chapter),
        "label": label,
        "text_id": text_id,
        "title": title or "",
        "text_version": tv,
        "cells_with_u": len(umap),
        "pages": len(pages),
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    prev_map: dict[str, dict] = {}
    meta_p = out / "_staging_meta.json"
    if meta_p.is_file():
        try:
            old_m = json.loads(meta_p.read_text(encoding="utf-8"))
            if old_m.get("text_id") == text_id:
                if isinstance(old_m.get("chapters"), dict):
                    prev_map.update(old_m["chapters"])
                elif old_m.get("chapter"):
                    prev_map[str(old_m["chapter"])] = {k: v for k, v in old_m.items() if k != "chapters"}
        except (OSError, ValueError):
            prev_map = {}
    prev_map[str(chapter)] = dict(ch_meta)
    meta = {**ch_meta, "chapters": prev_map}
    meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return meta


def export_staging(ws: Path, book: str, *, label: str, products: Path, chapter: str | None = None,
                   title: str | None = None, out: Path | None = None, no_fetch: bool = False,
                   skip_ai_blank: bool = False, text_version: str = "0.1.0") -> dict:
    """把产物包导出到本机 staging 目录（不碰 book-text，不碰 D1 待审）。"""
    import yaml
    from . import v01
    from .. import land_text as LT

    ws = Path(ws).resolve()
    products = Path(products).resolve()
    text_id = str((yaml.safe_load((ws / "workspace.yaml").read_text(encoding="utf-8")) or {}).get("id") or "")
    if not text_id or text_id == "None":
        sys.exit(f"✗ {ws}/workspace.yaml 没有 id（book-text 条目 id），导不出 staging")
    py = sys.executable
    env = {**os.environ, "GUJI_WORKSPACE": str(ws), "GUJI_PRODUCTS_DIR": str(products), "PYTHONIOENCODING": "utf-8"}
    if not no_fetch:
        if (products / book).exists():
            shutil.rmtree(products / book)
        subprocess.run([py, "-m", "open_guji_cv.cli_v2", "products", "pack", "fetch", book, "--label", label,
                        "--to", str(products), "-w", str(ws)], check=True, env=env)
    ch = v01.chapter_for(book, ws, chapter)
    dst = Path(out).resolve() if out else stage_dir(ws, book)
    if dst.exists():
        # 保留已生成的 punct/entity 草稿及共享目录下其它册的导出，仅替换本册导出文件
        for suffix in (".char.json", ".cord.json", ".norm.json", ".gaps.json", ".annotation.json"):
            (dst / f"{ch}{suffix}").unlink(missing_ok=True)
    dst.mkdir(parents=True, exist_ok=True)
    gate_dir = dst / "_gate"
    if not skip_ai_blank:
        u_rep = v01.blank_unbacked_ai(products, book, text_id, gate_dir, keep_text=None)
        pc_rep = v01.blank_unaccepted_pair_clf(products, book, text_id, gate_dir, keep_text=None)
    else:
        u_rep, pc_rep = None, None
    meta_file = LT.export_meta(book, dst / "_export_input")
    if meta_file is None:
        sys.exit(f"✗ {book} 没有导出用的 meta：cv 无 meta_{book}.json，册配置也缺 book_id／volume")
    cmd = LT.export_cmd(ws, book, chapter=ch, out=dst, text_version=text_version, meta=meta_file) + ["--no-prev-char"]
    rc = subprocess.run(cmd, env=env).returncode
    char_path = dst / f"{ch}.char.json"
    if rc or not char_path.exists():
        sys.exit(f"✗ {book} staging 导出失败（退出 {rc}）")
    char_doc = json.loads(char_path.read_text(encoding="utf-8"))
    meta = write_staging_meta(dst, ch, char_doc, book=book, label=label, text_id=text_id, title=title)
    if u_rep is not None:
        meta["blank_unbacked_ai"] = u_rep
    if pc_rep is not None:
        meta["blank_unaccepted_pair_clf"] = pc_rep
    meta["dir"] = str(dst)
    return meta


def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("stage-export", help="3a–3c 本地暂存导出：从 ★main 包出 char/cord/norm + umap + index（不写 book-text、不开待审）")
    p.add_argument("book", help="册名")
    p.add_argument("--label", required=True, help="产物包标签（通常为 2d 出口或 3a 重放后的 ★main 包）")
    p.add_argument("--chapter", default=None, help="章号（缺省按册配置推）")
    p.add_argument("--title", default=None, help="章题（写入暂存 index.json）")
    p.add_argument("--out", default=None, help="输出目录（缺省 <工作区>/reports/<册>/_staging）")
    p.add_argument("--products", default=None, help="沙箱产物根（缺省 GUJI_PRODUCTS_DIR 或 <工作区>/_staging_products）")
    p.add_argument("--no-fetch", action="store_true", help="沙箱里已有该包，不重取")
    p.add_argument("--skip-ai-blank", action="store_true", help="离线测试／无中心库时跳过 blank_unbacked_ai（正式流程不要加）")


def cmd_stage_export(a) -> int:
    ws = getattr(a, "workspace", None) or os.environ.get("GUJI_WORKSPACE")
    if not ws:
        sys.exit("✗ 要 -w <工作区> 或 GUJI_WORKSPACE")
    prods = Path(a.products) if a.products else Path(os.environ.get("GUJI_PRODUCTS_DIR") or (Path(ws) / "_staging_products"))
    meta = export_staging(
        Path(ws), a.book, label=a.label, products=prods, chapter=a.chapter, title=a.title,
        out=Path(a.out) if a.out else None, no_fetch=a.no_fetch, skip_ai_blank=a.skip_ai_blank,
    )
    print(f"staging 导出完成：{meta['dir']}（章 {meta['chapter']}，{meta['pages']} 页，{meta['cells_with_u']} 格带 u；未写 book-text、未开待审）")
    return 0


COMMANDS = {"stage-export": (add_parser, cmd_stage_export)}
