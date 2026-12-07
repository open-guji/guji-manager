"""调 git 的唯一入口。环境加固照 ``jobs/safe_checkout._git``：

- ``LC_ALL=C``／``LANG=C``：报错是英文原话，调用方按关键词认错不受本机语言影响；
- ``GIT_TERMINAL_PROMPT=0``：要凭据时直接失败，不在无人值守的机器上卡住等输入；
- ``-c core.quotePath=false``：中文路径原样输出，不转成 ``"\\344\\271…"``。

旧的各份 ``_git`` 报错约定各不相同（抛自己的异常／返回 None／返回 bytes），迁过来时在本模块外留一层薄包装，
约定用参数写明：``check=False`` 拿回 ``CompletedProcess`` 自己判；没有加固的旧副本迁来时传 ``harden=False``，行为不变。
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

HARDENED_ENV = {"LC_ALL": "C", "LANG": "C", "GIT_TERMINAL_PROMPT": "0"}


class GitError(RuntimeError):
    """``check=True`` 时 git 非零退出。``returncode``／``stderr``／``stdout`` 留着给调用方看。"""

    def __init__(self, msg: str, *, returncode: int, stdout="", stderr=""):
        super().__init__(msg)
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def git(repo: str | Path, *args: str, check: bool = True, text: bool = True, timeout: float | None = None,
        capture: bool = True, input=None, encoding: str | None = None,
        harden: bool = True) -> subprocess.CompletedProcess:
    """``git -C <repo> <args>``，返回 ``CompletedProcess``。

    ``check=True``：非零退出抛 ``GitError``（消息带前三个参数与 stderr 末尾）；``check=False``：原样返回，调用方自己判。
    ``text=False`` 时 stdout／stderr 是 bytes。``capture=False`` 不接管输出（直接打到终端）。
    ``harden=False``：不加 ``core.quotePath=false``、不改环境（只给迁来的旧副本保持原样用）。
    """
    cmd = ["git"]
    kw: dict = {}
    if harden:
        cmd += ["-c", "core.quotePath=false"]
        kw["env"] = {**os.environ, **HARDENED_ENV}
    for k, v in (("encoding", encoding), ("timeout", timeout), ("input", input)):
        if v is not None:       # 没给的不传：与迁来的旧副本调 subprocess.run 的参数逐个一致（测试替身也认）
            kw[k] = v
    cmd += ["-C", str(repo), *args]
    r = subprocess.run(cmd, capture_output=capture, text=text, check=False, **kw)
    if check and r.returncode:
        err = r.stderr or r.stdout or ""
        if isinstance(err, bytes):
            err = err.decode("utf-8", "replace")
        raise GitError(f"git {' '.join(args[:3])} 失败：{err.strip()[-400:]}",
                       returncode=r.returncode, stdout=r.stdout, stderr=r.stderr)
    return r
