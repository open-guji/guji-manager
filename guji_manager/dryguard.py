"""演练（--dry-run）严格只读的总闸（GM4 12-02，接 #1621）。

``guji collect --dry-run`` 一进来就 ``enter()``：设环境变量 ``GUJI_DRY_RUN=1``（子进程跟着继承）。
此后所有「往外写」的出口先 ``guard("写什么")``：中心库写（D1 batch／整文件原文）、数据服务 PUT/POST/DELETE（包、原图）、
R2／COS 上传、git push（book-text／ai-team）、触发网站发布、收单游标。演练里碰到就直接抛 ``DryRunWriteError``，
不是悄悄跳过——跳过会掩盖「演练其实在写」的 bug。

只写本机工作区（拉库、草稿、报告、worktree 里的提交）不算外写，不拦。
"""
from __future__ import annotations

import os

ENV = "GUJI_DRY_RUN"


class DryRunWriteError(RuntimeError):
    """演练模式下碰到了写出口。"""


def active() -> bool:
    return os.environ.get(ENV, "").strip().lower() in ("1", "true", "yes")


def enter() -> None:
    os.environ[ENV] = "1"


def guard(what: str) -> None:
    if active():
        raise DryRunWriteError(f"演练模式（{ENV}=1）不许写：{what}")


# 这些 guji 子命令会写外部（中心库、book-text、网站）；演练里不许起
WRITE_CMDS = (("db", "sync"), ("db", "push"), ("db", "merge"), ("pending", "resolve"), ("pending", "settle"),
              ("products", "pack", "push"), ("swap",), ("source", "push"))


def guard_cmd(cmd) -> None:
    """``collect._run`` 起子命令前调：演练里不许起写类子命令。"""
    if not active():
        return
    words = [str(c) for c in cmd]
    for w in WRITE_CMDS:
        n = len(w)
        for i in range(len(words) - n + 1):
            if tuple(words[i:i + n]) == w:
                guard("子命令 " + " ".join(words[i:i + n]))
