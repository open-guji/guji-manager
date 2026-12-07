"""连中心库。2026-11-18 起中心库是 Cloudflare D1，只能经 guji-data Worker（``GUJI_DATA_URL``、``GUJI_DATA_TOKEN``）；
返回的连接模仿 psycopg（见 ``d1conn``）。``GUJI_DATA_SQLITE=<文件>`` 改连本机 SQLite（测试、核对）。

旧的 ``endpoint=``（Neon 端点 id）现在就是分支名：``connect(endpoint="exp/GUJI-9-x")`` 连那个实验分支。
"""
from __future__ import annotations

import os


def main_endpoint() -> str | None:
    """正式库在 D1 上就叫 main（旧代码拿它和 ``--endpoint`` 比，防止恢复演练打到正式库）。"""
    return "main"


def connect(endpoint: str | None = None, *, branch: str | None = None):
    from .d1conn import connect as d1_connect
    return d1_connect(branch or endpoint or "main")


# ---------------------------------------------------------------- 按分支连（原 `cli_db._pg_conn`，12-07 挪下来）

def current_branch() -> str:
    """缺省分支：``GUJI_DATA_BRANCH``，没设就是 main。"""
    return os.environ.get("GUJI_DATA_BRANCH") or "main"


def check_write_branch(branch: str) -> None:
    """只许写 main 或实验分支 ``exp/GUJI-<号>[-说明]``，别的直接退出。"""
    from .._cv import is_exp_branch
    if branch != "main" and not is_exp_branch(branch):
        raise SystemExit(f"只能写 main 或实验分支 exp/GUJI-<号>[-说明]，不能写 {branch}")


def branch_conn(branch: str | None = None):
    """连 ``branch``（缺省 ``GUJI_DATA_BRANCH`` 或 main）的中心库（D1，经 Worker；实验分支是独立的 D1 库）。"""
    branch = branch or current_branch()
    if branch == "main":
        return connect()
    check_write_branch(branch)
    return connect(endpoint=branch)
