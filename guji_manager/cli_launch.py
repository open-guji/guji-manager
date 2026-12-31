"""`guji text launch prepare <册> --label <main 包> -w <工作区> …`：2d 判停（`--gate-only`）与 3d 新书首发 prepare 段（无外部写，可交任务库 command 单并行）。

= 原 tools/开书/出v01.py：判停 → 交接单 → 第五步产物 → 导出 → 3b/3c 标点专名校验并随文本落 book-text 本地加章 → local_check。
其余参数原样交给 v01.main（--book-text --title --juan --punct --entity --staging --skip-punct-entity --gate-only --force --promote --chapter --no-fetch）。
设计：ai-team domain/GM/GM4/新书首发一条命令-设计-2026-11-28.md；2026-12-30 从 2e 整体挪到 3d。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("launch", help="2d 判停（--gate-only）与 3d 新书首发：prepare 段（出 v0.1、连同标点专名落 book-text 本地加章）")
    p.add_argument("action", choices=["prepare"])
    # 位置参数的 dest 故意不叫 book：叫 book 时 cv 的 install_workspace_option 会在本层再要一个必填 -w，
    # 而写在册名后面的 -w 已被 rest（REMAINDER）收走，文档写法 `prepare <册> -w <工作区>` 一律报缺 -w（12-31 实跑汉书发现）
    p.add_argument("vol", metavar="book", help="册名")
    p.add_argument("-w", "--workspace", default=None, help="工作区（也可写在册名后面）；缺省取 GUJI_WORKSPACE")
    p.add_argument("rest", nargs=argparse.REMAINDER, help="其余参数交 出v0.1（-w、--label、--book-text、--title、--punct、--entity、--skip-punct-entity …）")


def _arg(rest: list[str], *names: str) -> str | None:
    for i, x in enumerate(rest):
        if x in names and i + 1 < len(rest):
            return rest[i + 1]
        for n in names:
            if x.startswith(n + "="):
                return x.split("=", 1)[1]
    return None


def _git(bt, *args):
    import subprocess
    return subprocess.run(["git", "-C", str(bt), *args], capture_output=True, text=True, timeout=300)


def _checkout_is_current(bt) -> str | None:
    """书文检出必须是最新的完整检出，不然「书文里没有这章」的结论不可信（GM4 复核 12-27）：git fetch origin dev 成功、HEAD＝origin/dev、没开稀疏检出。
    返回拒绝原因；None＝通过（并打印检出提交号）。"""
    if _git(bt, "rev-parse", "--git-dir").returncode:
        return "书文检出不是 git 仓，核不了"
    if _git(bt, "config", "--get", "core.sparseCheckout").stdout.strip().lower() == "true":
        return "书文检出开着稀疏过滤，看不全，不放"
    f = _git(bt, "fetch", "-q", "origin", "dev")
    if f.returncode:
        return f"git fetch origin dev 没成（{f.stderr.strip()[:120]}），核不了"
    head, dev = _git(bt, "rev-parse", "HEAD").stdout.strip(), _git(bt, "rev-parse", "origin/dev").stdout.strip()
    if not head or head != dev:
        return f"书文检出 HEAD {head[:10]} ≠ origin/dev {dev[:10]}，先更新检出"
    print(f"书文检出提交 {head[:10]}（= origin/dev）")
    return None


def _git_has_chapter(bt, vdir: Path, ch: str) -> str | None:
    """直接问 origin/dev 上这册有没有（不看本机文件）；册号 6／06／006 三种写法任一有就算已入库。"""
    root = _git(bt, "rev-parse", "--show-toplevel").stdout.strip()
    try:
        rel = (Path(vdir).resolve() / "default").relative_to(Path(root).resolve())
    except ValueError:
        return "书文目录不在检出里，核不了"
    n = int(ch) if str(ch).isdigit() else None
    names = {ch} | ({str(n), f"{n:02d}", f"{n:03d}"} if n is not None else set())
    for nm in sorted(names):
        r = _git(bt, "ls-tree", "--name-only", "origin/dev", f"{rel}/{nm}.char.json")
        if r.returncode:
            return f"git ls-tree 失败（{r.stderr.strip()[:120]}），核不了"
        if r.stdout.strip():
            return f"已入库（origin/dev 上有 {rel}/{nm}.char.json）"
    return None


def archive_stale_landed(landed: Path, ws, book: str, rest: list[str]) -> str | None:
    """landed.json 在时的判断（GM2 12-27，汉书 20 册：12-21 老包 land 待审单留下的记录挡住了首发）。
    判据只有一条（GM4 与 GM2 12-27 定）：书文仓里没有这一章（default/<册>.char.json 不在、index.json 也没有该章；读不到书文仓＝不放）就放行，不看记录里是哪个包。
    放行＝把旧记录改名归档（landed.json.<包>.<时间>，不删），照首发往下走；其余一律返回拒绝原因（None＝已放行）。
    旧记录只有 digest／pack／at，没有待审单或人裁——那些在中心库，按格键、u 跟着格走，首发出 char 时由导出器读库带上，这里不挪。"""
    import json
    import time
    bt, label = _arg(rest, "--book-text"), _arg(rest, "--label")
    if not bt or not label:
        return "没给 --book-text／--label，核不了书文里有没有这一章"
    try:
        rec = json.loads(landed.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "旧记录读不了"
    import yaml
    from .launch.v01 import bt_dir, chapter_for, published_state
    why = _checkout_is_current(bt)
    if why:
        return why
    try:
        text_id = str(yaml.safe_load((Path(ws) / "workspace.yaml").read_text(encoding="utf-8")).get("id") or "")
    except OSError:
        return "读不到 workspace.yaml"
    st, _ = published_state(bt, text_id, chapter_for(book, Path(ws), _arg(rest, "--chapter")))
    if st == "new":
        why = _git_has_chapter(bt, bt_dir(Path(bt).resolve(), text_id), chapter_for(book, Path(ws), _arg(rest, "--chapter")))
        if why:
            return why
        try:
            idx = json.loads((bt_dir(Path(bt).resolve(), text_id) / "default" / "index.json").read_text(encoding="utf-8"))
            ch = chapter_for(book, Path(ws), _arg(rest, "--chapter"))
            if any(str(c.get("n", "")).zfill(len(ch)) == ch or str(c.get("file", "")).startswith(ch) for c in idx.get("chapters") or []):
                st = "published"
        except (OSError, ValueError):
            pass
    if st != "new":
        return "已入库（书文里已有这一章）" if st == "published" else "读不到书文仓（宁拦不放）"
    dst = landed.with_name(f"landed.json.{str(rec.get('pack') or 'nopack')}.{time.strftime('%Y%m%dT%H%M%S')}")
    landed.rename(dst)
    print(f"⚠ {book}：书文里还没有这一章、旧 landed.json 记的包 {rec.get('pack')}，旧记录已归档为 {dst.name}，按首发往下走")
    return None


def cmd_launch(a) -> int:
    from .launch import v01
    rest = list(a.rest)
    ws = None
    for i, x in enumerate(rest):
        if x in ("-w", "--workspace") and i + 1 < len(rest):
            ws = rest[i + 1]
    ws = ws or getattr(a, "workspace", None) or os.environ.get("GUJI_WORKSPACE")
    if not ws:
        sys.exit("✗ 要 -w <工作区> 或 GUJI_WORKSPACE")
    if "-w" not in rest and "--workspace" not in rest:
        rest += ["-w", ws]
    ws = str(Path(ws).expanduser().resolve())
    os.environ["GUJI_WORKSPACE"] = ws          # 以本次给的为准，别让上一本书留下的环境变量顶掉
    landed = Path(ws) / "reports" / a.vol / "_land" / "landed.json"
    if landed.exists():
        why = archive_stale_landed(landed, ws, a.vol, rest)
        if why is not None:
            sys.exit(f"✗ {a.vol} 已上过站（{landed}）：{why}；不是首发，换包走 guji land")
    os.environ.setdefault("GUJI_PRODUCTS_DIR", str(Path(ws) / "_launch_products"))
    rc = v01.main(["--book", a.vol, *rest])
    if rc:
        sys.exit(rc)
    return 0


COMMANDS = {"launch": (add_parser, cmd_launch)}
