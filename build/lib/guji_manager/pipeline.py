"""调用 pipeline 的唯一入口：子进程跑 `guji-cv`（不 import open_guji_cv 的内部）。

pipeline 的二进制由环境变量 `GUJI_CV_BIN` 指定（执行机上是任务点名那版 cv 的 venv 里的 `guji-cv`），没设或设成空串时找 PATH 上的 `guji-cv`。
子进程里会设 `GUJI_MANAGER_VERSION`，pipeline 把它记进 manifest（仅审计）。
"""

from __future__ import annotations

import json
import os
import subprocess

from . import SUPPORTED_CONTRACT, __version__


class IncompatiblePipeline(RuntimeError):
    pass


class PipelineUnavailable(RuntimeError):
    """`guji-cv` 起不来。`status`：`not_installed`（找不到命令）或 `cannot_run`（找到了但启动不了，或一跑就抛异常）。"""

    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


def cv_bin() -> str:
    return os.environ.get("GUJI_CV_BIN", "").strip() or "guji-cv"


def child_env(extra: dict | None = None) -> dict:
    return {**os.environ, "GUJI_MANAGER_VERSION": f"m{__version__}", **(extra or {})}


def run(args: list[str], *, capture: bool = False, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    exe = cv_bin()
    try:
        return subprocess.run([exe, *args], env=child_env(extra_env), text=True, errors="replace",
                              capture_output=capture)
    except FileNotFoundError as e:
        raise PipelineUnavailable(
            "not_installed",
            f"没装 open-guji-cv，或找不到它的命令 {exe}：先装 open-guji-cv（装法见 README「安装」），"
            f"或把 GUJI_CV_BIN 设成 guji-cv 的路径") from e
    except OSError as e:
        raise PipelineUnavailable("cannot_run", f"启动不了 {exe}：{e}（核对 GUJI_CV_BIN）") from e


def pipeline_version() -> dict:
    """`guji-cv version --json`。装的是契约成文前的老版本（没有 version 子命令）时按契约 0 处理；
    cv 自己抛异常（如只装了 wheel、没解资源包）不是契约问题，抛 `PipelineUnavailable`。"""
    p = run(["version", "--json"], capture=True)
    err = (p.stderr or "").strip()
    if p.returncode != 0 and "Traceback (most recent call last)" in err:
        raise PipelineUnavailable(
            "cannot_run",
            f"{cv_bin()} 装了但跑不起来：{err.splitlines()[-1]}（只装了 wheel 的话还缺资源包，用 cv 的 install_release.py 装）")
    if p.returncode != 0:
        return {"cv_version": None, "cv_commit": None, "contract_version": 0, "steps": []}
    return json.loads(p.stdout.strip().splitlines()[-1])


def check_compatible(info: dict | None = None) -> dict:
    """契约版本不在本 manager 支持范围就拒跑。"""
    info = info or pipeline_version()
    lo, hi = SUPPORTED_CONTRACT
    if not lo <= int(info.get("contract_version", 0)) <= hi:
        raise IncompatiblePipeline(
            f"pipeline {info.get('cv_version')} 讲契约 v{info.get('contract_version')}，"
            f"本 manager {__version__} 只支持 v{lo}–v{hi}（见 COMPAT.md）")
    return info
