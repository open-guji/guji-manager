# -*- coding: utf-8 -*-
"""guji book-effective：云端／别的机器导出某册在中心库里真实生效的配置（GM2 12-09，CV1 要）。

背景：验收方（grid_text_fit 验收，cv 12-09）在云端没有书仓、也没拉过册 yaml，A/B 时缺 column_grid／period_prior／
col_pitch／max_raised_hint 等册参数，「关」「开」两臂产物逐字节一致，开关没生效却看不出来。
`guji db pull --vol` 只拉册 yaml，不带基础配置 `config/book_defaults.yaml` 与配置组副本，`guji book show --effective`
会静默少两层。本命令一步做齐：轻量拉（册 yaml＋基础配置＋所引组）→ 调 cv 的 `book show --effective --json` → 落盘。

不需要手工克隆：`--repo <书 id>` 浅克隆书仓到临时目录（套书缺省在仓里 code/，空壳目录会丢这层）＋专用数据目录，中心库只读不写。
用法：guji book-effective 001 --repo 995ejelvk0 --out /tmp/be    （私仓先 add_repo；已有书仓：-w <目录>）

输出（`--out` 目录，缺省 ./book-effective）：
  <册>.effective.json   cv `book show --effective --json` 全文（生效值、逐字段来源层、参数来源、字形库来源、层告警）
  <册>.override.json    可直接给 `ab_isolated.py --override @文件` 或 `--override "$(cat 文件)"` 的运行覆盖：
                         册配置里与版面有关的键（period_prior、column_grid、col_pitch…）＋ params 里 border_detect／column_gate／
                         row_segment／cell_shrink 各字段（来源非「运行覆盖」的）；身份、图源、钉子类键不进。
终端打印：每册关键键、来源层、拉到的 rev、组版本。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

#: override 里带的册顶层键（版面类；身份／图源／钉子类 cv 的 FORBIDDEN_IN_OVERRIDE 本来也不许）
LAYOUT_KEYS = ("period_prior", "column_grid", "col_pitch", "expected_cols", "chars_per_line", "frame_bar_strategy",
               "max_raised_hint", "col_tail_ratio", "jiazhu_ratio")
#: override 里带的 params 步骤
LAYOUT_STEPS = ("border_detect", "border_detect_gate", "column_gate", "row_segment", "cell_shrink")
SHOW_KEYS = ("cv_version", "period_prior", "column_grid", "col_pitch", "expected_cols", "chars_per_line",
             "max_raised_hint", "frame_bar_strategy")


def build_override(doc: dict, *, steps=LAYOUT_STEPS, keys=LAYOUT_KEYS) -> dict:
    """从 `book show --effective --json` 的结果造运行覆盖：只取非「运行覆盖」层来的值。"""
    eff = doc.get("effective") or {}
    src = doc.get("source") or {}
    out: dict = {k: eff[k] for k in keys if k in eff and src.get(k) != "运行覆盖"}
    params: dict = {}
    for flat, rec in (doc.get("params_source") or {}).items():
        step, _, field = flat.partition(".")
        if step in steps and field and rec.get("layer") != "运行覆盖":
            params.setdefault(step, {})[field] = rec.get("value")
    if params:
        out["params"] = params
    return out


def _pull(ws_dir: Path, vols: list[str], branch: str | None, force: bool = False) -> dict:
    from ._cv import BlobCache, WorkerSource
    from .cli_db import only_workspace
    from .datastore import workcopy as wc
    if branch:
        os.environ["GUJI_DATA_BRANCH"] = branch
    res = only_workspace("pull", ws_dir, ["config/book_defaults.yaml"], vol=vols, force=force)
    src = WorkerSource(branch=branch or os.environ.get("GUJI_DATA_BRANCH") or "main")
    res["groups"] = wc.refresh_group_configs(src, ws_dir, cache=BlobCache())
    return res


def _show(vol: str, ws_dir: Path) -> dict:
    r = subprocess.run(["guji", "book", "show", vol, "--effective", "--json", "-w", str(ws_dir)],
                       capture_output=True, text=True, env=dict(os.environ))
    if r.returncode != 0:
        raise SystemExit(f"guji book show {vol} 失败：{(r.stderr or r.stdout).strip()[-600:]}")
    txt = r.stdout
    return json.loads(txt[txt.index("{"):])


def _clone_repo(book: str) -> Path:
    """书 id／owner/仓名 → 浅克隆到 <tmp>/guji-book-effective/<仓>/ws（已有就 fetch 最新）。

    书仓不只是 workspace.yaml：套书缺省（code/code.yaml 的 seg_set）、书级代码都在仓里，空壳目录会让
    `book show` 静默丢掉「套书缺省」层（max_raised_hint 等就在这层），所以必须真克隆。"""
    repo = book if "/" in book else None
    if repo is None:
        from .jobs import spec as SP
        repo = SP.ws_repo_of(book, discover=False)
        if not repo:
            raise SystemExit(f"jobs/spec.py WS_REPOS 里没有书 {book}：改传 --repo guji-workspace/<仓名>，或 -w 指已有书仓")
    base = Path(tempfile.gettempdir()) / "guji-book-effective" / repo.replace("/", "__")
    ws = base / "ws"
    url = f"https://github.com/{repo}"
    if (ws / ".git").is_dir():
        cmds = [["git", "-C", str(ws), "fetch", "--depth", "1", "origin"], ["git", "-C", str(ws), "reset", "--hard", "FETCH_HEAD"]]
    else:
        base.mkdir(parents=True, exist_ok=True)
        cmds = [["git", "clone", "--depth", "1", url, str(ws)]]
    for c in cmds:
        r = subprocess.run(c, capture_output=True, text=True, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
        if r.returncode != 0:
            raise SystemExit(f"取书仓 {repo} 失败：{(r.stderr or r.stdout).strip()[-300:]}\n"
                             f"云端先 add_repo 这个仓（私仓必须），或自己克隆后用 -w")
    return ws


def cmd_book_effective(args) -> int:
    vols = [v for v in args.vols if v]
    if args.repo:
        ws_dir = _clone_repo(args.repo)
        # 专用数据目录：不碰本机真在整理的那份副本（也就可以放心 force 拉）；子进程 guji book show 继承
        os.environ["GUJI_DATA_HOME"] = str(ws_dir.parent / "data")
    else:
        w = args.workspace or os.environ.get("GUJI_WORKSPACE")
        if not w:
            raise SystemExit("要 --repo <书 id 或 owner/仓名>（云端，自动浅克隆书仓）或 -w <书仓目录>")
        ws_dir = Path(w).expanduser().resolve()
    pulled = None
    bad = False
    if not args.no_pull:
        pulled = _pull(ws_dir, vols, args.branch, force=bool(args.repo) or args.force)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if pulled:
        print(f"拉取：rev {pulled.get('rev')}，{pulled.get('files')} 个文件；基础配置＋册 yaml；配置组 {pulled.get('groups') or '无'}")
    for v in vols:
        doc = _show(v, ws_dir)
        ov = build_override(doc)
        (out / f"{v}.effective.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        (out / f"{v}.override.json").write_text(json.dumps(ov, ensure_ascii=False, indent=1), encoding="utf-8")
        eff, src = doc.get("effective") or {}, doc.get("source") or {}
        if not doc.get("pipeline"):
            bad = True
            print(f"✗ 册 {v}：解析不出管线／套书缺省层（书仓缺 code/ 或 seg_set 登记不到），生效值不全，别用这份当真实参数", file=sys.stderr)
        print(f"\n# 册 {v}（管线 {doc.get('pipeline')}）")
        for k in SHOW_KEYS:
            if k in eff:
                print(f"  {k}: {json.dumps(eff[k], ensure_ascii=False)}    # {src.get(k, '?')}")
        for flat, rec in (doc.get("params_source") or {}).items():
            if flat.split(".")[0] in LAYOUT_STEPS:
                print(f"  params.{flat}: {json.dumps(rec.get('value'), ensure_ascii=False)[:100]}    # {rec.get('layer')}")
        for w_ in doc.get("layer_warnings") or []:
            print(f"  ⚠ {w_}")
        print(f"  → {out / (v + '.effective.json')}\n  → {out / (v + '.override.json')}")
    if not (out / f"{vols[0]}.override.json").read_text().strip().strip("{}").strip():
        print("⚠ override 为空：册配置里没有版面类键，核对 --ws／册号", file=sys.stderr)
    return 4 if bad else 0


def add_parser(sub) -> None:
    p = sub.add_parser("book-effective", help="[v2] 导出某册中心库里真实生效的配置（含基础配置、配置组、来源层），云端自动克隆书仓（GM2 12-09）")
    p.add_argument("vols", nargs="+", help="册号（如 001、vol50），可多个")
    p.add_argument("-w", "--workspace", default=None, help="已有书仓目录（与 --repo 二选一）")
    p.add_argument("--repo", default=None, help="书 id（如 995ejelvk0）或书仓 owner/仓名：浅克隆书仓到临时目录（要 git 能读到该仓；私仓先 add_repo）")
    p.add_argument("--branch", default=None, help="中心库分支（缺省 main）")
    p.add_argument("--out", default="book-effective", help="输出目录（缺省 ./book-effective）")
    p.add_argument("--force", action="store_true", help="-w 模式：本机副本有没推的改动也丢掉重拉（--repo 模式用专用数据目录，自动 force）")
    p.add_argument("--no-pull", action="store_true", help="不拉库，读本机已有副本")


def _cmd(args) -> None:
    sys.exit(cmd_book_effective(args))


COMMANDS = {"book-effective": (add_parser, _cmd)}
