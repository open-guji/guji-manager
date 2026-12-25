"""``guji swap main-audit`` 的命令行部分（读包清单、取包、逐册比对、可选自动换包）。逻辑在 :mod:`.main_audit`；
本模块依赖 online_lists（包清单、命令前缀），所以单拆一个文件，免得 online_lists ↔ main_audit 成 import 环。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from .main_audit import STEPS, compare_cord, cord_path, sync_text


def _fetch(vol: str, ws: str, label: str, root: Path, env: dict) -> Path | None:
    from ..online_lists import GUJI
    dest = root / vol
    pj = dest / ".pack.json"
    if pj.exists():
        try:
            if json.loads(pj.read_text(encoding="utf-8")).get("label") == label:
                return dest
        except Exception:  # noqa: BLE001
            pass
    root.mkdir(parents=True, exist_ok=True)
    rc = subprocess.run([*GUJI, "products", "pack", "fetch", vol, "--label", label, "-w", ws, "--to", str(root), "--force",
                         "--steps", ",".join(STEPS)], env=env, capture_output=True, text=True)
    if rc.returncode or not dest.is_dir():
        print(f"{vol}: 取包 {label} 失败：{(rc.stdout + rc.stderr).strip()[-200:]}", file=sys.stderr)
        return None
    return dest


def audit_books(ws: str, book_text: Path, text_id: str, books: list[str], root: Path) -> list[dict]:
    from ..online_lists import _cfg, _packs, _pypath, ident
    c = _cfg()
    tok = os.environ.get("GUJI_DATA_TOKEN_READ") or os.environ.get("GUJI_DATA_TOKEN", "")
    env = {**os.environ, "PYTHONPATH": _pypath(c["cv"]), "GUJI_WORKSPACE": ws, "GUJI_DATA_TOKEN": tok}
    rows = []
    for vol in books:
        r = {"book": vol, "label": "", "status": "", "pages": 0, "bad_pages": [], "bad_cells": 0, "no_sha": 0}
        rows.append(r)
        bid, ch = ident(vol, ws)
        try:
            star = next((p for p in _packs(vol, ws, env) if p["star"]), None)
        except RuntimeError as e:
            r["status"] = f"读包清单失败：{str(e)[:80]}"
            continue
        if not star:
            r["status"] = "无★main包"
            continue
        r["label"] = star["label"]
        cp = cord_path(book_text, text_id, ch or vol)
        if not cp:
            r["status"] = "book-text无此册cord"
            continue
        pack = _fetch(vol, ws, star["label"], root, env)
        if not pack:
            r["status"] = "取包失败"
            continue
        cmp = compare_cord(json.loads(cp.read_text(encoding="utf-8")), pack)
        r.update(pages=cmp["pages"], bad_pages=cmp["bad_pages"], bad_cells=cmp["bad_cells"], no_sha=len(cmp["no_sha"]))
        r["status"] = "一致" if not cmp["bad_pages"] else "不一致"
        if cmp["no_sha"] and not cmp["bad_pages"]:
            r["status"] = f"一致（{len(cmp['no_sha'])}页cord没记产物sha，未核）"
    return rows


def write_report(ws: str, rows: list[dict]) -> Path:
    out = Path(ws) / "reports" / "_main_audit.tsv"
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# 口径不可靠（cord 页产物 sha），仅供参考，见 ops/main_vs_booktext",
             "册\t★main包\t状态\t页数\t不一致页数\t不一致页\t不一致页上格数"]
    for r in rows:
        lines.append("\t".join(map(str, (r["book"], r["label"], r["status"], r["pages"], len(r["bad_pages"]),
                                            ",".join(map(str, r["bad_pages"])), r["bad_cells"]))))
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def cmd_main_audit(a, books: list[str]) -> int:
    print("⚠ main-audit 按 cord 页产物 sha 比，口径与包文件对不上，「不一致」不等于切分不同、「一致」也不保证（GM2 12-25 核过）；"
          "要判书文是否跟着 ★main，用 python3 -m guji_manager.ops.main_vs_booktext（比换包时记下的包切分指纹，旧册报「不知道」）", file=sys.stderr)
    root = Path(os.environ.get("GUJI_MAIN_AUDIT_ROOT") or (Path.home() / "main-audit"))
    rows = audit_books(str(Path(a.workspace).resolve()), Path(a.book_text), a.text_id, books, root)
    for r in rows:
        extra = f"：{len(r['bad_pages'])} 页 {r['bad_cells']} 格（页 {','.join(map(str, r['bad_pages'][:12]))}）" if r["bad_pages"] else ""
        print(f"{r['book']}\t{r['label']}\t{r['status']}{extra}")
    print(f"报告：{write_report(str(Path(a.workspace).resolve()), rows)}")
    try:                                    # 列首缺字（口径 F，只告警不拦；没参校本印「未核」，GM2 12-24）
        from ..ops import head_gap_report as HG
        for b in books:
            f = HG.find_book_text_char(Path(a.book_text), a.text_id, b)
            print(f"{b}\t" + (HG.head_gap_line(HG.head_gap_check(f, a.text_id, b)) if f else "列首缺字：未核（读不到书文 char.json）"))
    except Exception as e:                  # noqa: BLE001
        print(f"列首缺字：未核（{type(e).__name__}: {e}）")
    if getattr(a, "fix", False):
        from ..online_lists import _cfg, _pypath
        ws = str(Path(a.workspace).resolve())
        env = {**os.environ, "PYTHONPATH": _pypath(_cfg()["cv"]), "GUJI_WORKSPACE": ws, "GUJI_DB_NO_GLYPH": "1"}
        for r in rows:
            if r["status"] != "不一致":
                continue
            from ..online_lists import GUJI, ident
            res = sync_text(r["book"], ws, a.text_id, Path(a.book_text), r["label"], env, guji=GUJI, ident=ident)
            r["status"] = f"{res['status']}：{res['why']}"[:200]
            print(f"{r['book']}\t换包\t{r['status']}")
        write_report(ws, rows)
        return 0 if all(r["status"].startswith(("一致", "synced", "ok")) for r in rows) else 1
    return 0 if all(r["status"].startswith("一致") for r in rows) else 1
