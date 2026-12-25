"""关卡前核书文：书文里仍是 □ 的格，卡不因「新单没列」而关（GM2 12-25，三国志 14 有 240 格卡被关、书文仍 □）。
``guji pending reconcile``（cli_pending）和 land（land.plan_book 调用处）共用。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def _git_show_json(repo: Path, rev: str, rel: str) -> dict | None:
    """``git show <rev>:<rel>`` 读成 JSON，读不到返回 None。本地小函数，不 import swap.booktext（那会把本模块拉进大 import 环，GM2 12-25）。"""
    import subprocess
    r = subprocess.run(["git", "-C", str(repo), "show", f"{rev}:{rel}"], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 else None


def blank_cells_in_book_text(repo, text_id: str, chapter: str) -> frozenset | None:
    """书文里仍是 □（非图／标记）的格号；没给书文路径或读不到返回 None——调用方据此**跳过「新单没列就关卡」这一步**
    （宁可少关不误关，GM4／总管 12-25）。repo 缺省读环境 GUJI_BOOK_TEXT（指向 book-text dev 检出）。"""
    repo = repo or os.environ.get("GUJI_BOOK_TEXT")
    if not repo:
        print("⚠ 没给书文路径（--book-text／GUJI_BOOK_TEXT）：书文里的 □ 核不了，本次跳过「新单没列就关卡」", file=sys.stderr)
        return None
    try:
        from ..online_lists import book_text_dir
        f = Path(book_text_dir(str(repo), text_id)) / "default" / f"{chapter}.char.json"
        d = None
        try:                                    # 先读 origin/dev（同 land --text／swap 的口径），读不到再读检出里的文件
            rel = f.relative_to(Path(repo)).as_posix()
            d = _git_show_json(Path(repo), "refs/remotes/origin/dev", rel)
        except Exception:  # noqa: BLE001
            d = None
        if d is None:
            d = json.loads(f.read_text(encoding="utf-8"))
        return frozenset(x["a"] for p in d.get("pages", []) for c in p.get("columns", []) for x in c.get("cells", [])
                         if x.get("c") == "□" and x.get("fig") is None and x.get("unk") is None)
    except (OSError, ValueError, KeyError, IndexError, SystemExit) as e:
        print(f"⚠ 读不到书文 {text_id}/{chapter}（{type(e).__name__}）：书文里的 □ 核不了，本次跳过「新单没列就关卡」", file=sys.stderr)
        return None
