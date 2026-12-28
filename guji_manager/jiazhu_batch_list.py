"""夹注点名批次名单（``tools/dianjiao/ai_hold/夹注格AI放行批.txt``）的读取，叶子模块（不依赖别的 manager 模块）。
``ai_hold.jiazhu_batch_open`` 与 ``release_write_guard.blind2_problem`` 都要问「这个批名在不在名单」，两边互相导入会成环，所以读文件放这里。"""
from __future__ import annotations

import re
from pathlib import Path

from . import ai_hold_dir as _ahd

LIST_FILE = Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "ai_hold" / "夹注格AI放行批.txt"
RECHECK_BATCH_LIST_FILE = Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "ai_hold" / "复审AI放行批.txt"
RECHECK_ORIGIN_LIST_FILE = Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "ai_hold" / "复审AI放行原因.txt"
RECHECK_ORIGIN_RE = re.compile(r"^[a-z0-9_]{1,64}$")


def batch_listed(batch, path: Path | None = None) -> bool:
    """批名精确匹配，``~`` 之后的分片后缀不计；一行一个批名，# 注释；读不到文件＝不在名单。"""
    b = str(batch or "").split("~", 1)[0]
    try:
        lines = (Path(path) if path else _ahd.resolve(LIST_FILE)).read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    return any(ln.strip() == b for ln in lines if ln.strip() and not ln.strip().startswith("#"))


def recheck_batch_listed(batch, path: Path | None = None) -> bool:
    """复审格 AI 放行批次名单（``复审AI放行批.txt``）精确匹配，剥离 ``~`` 分片后缀；读不到＝不在名单。
    注意：不绕过夹注格（a/b）闸门，``a/b`` 子格仍须单独过 ``夹注格AI暂停.txt`` / ``夹注格AI放行批.txt``。"""
    if not batch:
        return False
    return batch_listed(batch, path or _ahd.resolve(RECHECK_BATCH_LIST_FILE))


def recheck_origin_allowed(origin, path: Path | None = None) -> bool:
    """复审格 AI 放行原因名单（``复审AI放行原因.txt``）精确匹配；词条须符合 ``^[a-z0-9_]{1,64}$``，读不到＝不放行。"""
    tok = str(origin or "").strip()
    if not RECHECK_ORIGIN_RE.fullmatch(tok):
        return False
    try:
        lines = (Path(path) if path else _ahd.resolve(RECHECK_ORIGIN_LIST_FILE)).read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    return any(
        t == tok
        for ln in lines
        if (t := ln.strip()) and not t.startswith("#") and RECHECK_ORIGIN_RE.fullmatch(t)
    )

