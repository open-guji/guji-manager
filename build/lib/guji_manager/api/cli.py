"""``guji-manager api <操作> [--input request.json] [--json]``。

stdout 只输出**一个** JSON 对象（纯 ASCII，中文按 ``\\uXXXX`` 转义，Windows 管道下也不会编码出错）；
执行中别处打印的内容改道 stderr。退出码见 ``errors.CODES``，成功是 0。

执行期间把凭据类环境变量从 ``os.environ`` 里拿掉（本进程不会误用写令牌，万一起子进程它也拿不到），返回前放回。
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import json
import os
import re
import sys

from . import API_VERSION
from .errors import ApiError

MAX_INPUT_BYTES = 64 * 1024
_SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|_KEY|DSN|AUTH", re.I)
_BEARER = re.compile(r"Bearer\s+\S+", re.I)
_USAGE = "用法：guji-manager api <操作> [--input <request.json 或 ->] [--json]；全部操作见 guji-manager api describe"


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ApiError("invalid_request", _USAGE)


def _parse(argv: list[str]) -> argparse.Namespace:
    ap = _Parser(prog="guji-manager api", add_help=False, allow_abbrev=False)
    ap.add_argument("op")
    ap.add_argument("--input")
    ap.add_argument("--json", action="store_true")      # 输出总是 JSON；这个开关只为调用写法明确
    return ap.parse_args(argv)


def read_params(path: str | None) -> dict:
    """请求文件 ``{"api_version": 1, "params": {…}}``，两个键都可省；``-`` 读 stdin；不给就是空参数。"""
    if path is None:
        return {}
    try:
        if path == "-":
            data = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        else:
            with open(path, "rb") as f:
                data = f.read(MAX_INPUT_BYTES + 1)
    except (OSError, ValueError):
        raise ApiError("invalid_request", "请求文件读不了") from None
    if len(data) > MAX_INPUT_BYTES:
        raise ApiError("invalid_request", f"请求超过 {MAX_INPUT_BYTES} 字节")
    try:
        req = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise ApiError("invalid_request", "请求不是合法的 UTF-8 JSON") from None
    if not isinstance(req, dict) or set(req) - {"api_version", "params"}:
        raise ApiError("invalid_request", "请求须是对象，只认 api_version、params 两个键")
    ver = req.get("api_version", API_VERSION)
    if type(ver) is not int or ver != API_VERSION:
        raise ApiError("invalid_request", f"本版只支持 api_version {API_VERSION}", supported=[API_VERSION])
    params = req.get("params", {})
    if not isinstance(params, dict):
        raise ApiError("invalid_request", "params 须是对象")
    return params


def _log(msg: str) -> None:
    print(f"[api] {msg}", file=sys.stderr)


@contextlib.contextmanager
def _without_credentials():
    """拿掉凭据类环境变量，交出原环境的快照；退出时原样放回。"""
    saved = dict(os.environ)
    for k in saved:
        if _SECRET_NAME.search(k):
            os.environ.pop(k, None)
    try:
        yield saved
    finally:
        os.environ.clear()
        os.environ.update(saved)


def _default(v):
    if isinstance(v, _dt.datetime):
        from ..jobs.d1 import iso_z
        return iso_z(v)
    return str(v)


def _redact(v, secrets: list[str]):
    """返回内容里万一混进了凭据（备注、报错里贴过令牌），抹掉。"""
    if isinstance(v, str):
        for s in secrets:
            v = v.replace(s, "***")
        return _BEARER.sub("Bearer ***", v)
    if isinstance(v, dict):
        return {_redact(k, secrets): _redact(x, secrets) for k, x in v.items()}
    if isinstance(v, list):
        return [_redact(x, secrets) for x in v]
    return v


def _dispatch(argv: list[str], env: dict, state: dict) -> dict:
    from .access import Access
    from .ops import OPS, validate
    args = _parse(argv)
    op = OPS.get(args.op)
    if op is None:
        raise ApiError("unknown_operation")
    state["op"] = op.name
    params = validate(op, read_params(args.input))
    access = Access(env)
    try:
        data, page = op.run(access, params)
    finally:
        access.close()
    body = {"api_version": API_VERSION, "ok": True, "op": op.name, "data": data}
    if page is not None:
        body["page"] = page
    return json.loads(json.dumps(body, default=_default, allow_nan=False))   # datetime 等转成纯 JSON 值


def execute(argv: list[str]) -> tuple[int, dict]:
    """→ (退出码, 返回对象)。"""
    state: dict = {"op": None}
    secrets: list[str] = []
    try:
        with contextlib.redirect_stdout(sys.stderr), _without_credentials() as env:
            secrets = sorted({v.strip() for k, v in env.items() if _SECRET_NAME.search(k) and len(v.strip()) >= 8},
                             key=len, reverse=True)
            body = _dispatch(argv, env, state)
        return 0, _redact(body, secrets)
    except ApiError as e:
        err = e
    except ImportError as e:      # 个别路径要 cv（如实验分支的产物包桶名）
        _log(f"缺模块：{type(e).__name__}")
        err = ApiError("dependency_missing")
    except (Exception, SystemExit) as e:  # 原文可能带地址、路径、令牌：stderr 也只记类型名
        _log(f"内部错误：{type(e).__name__}")
        err = ApiError("internal_error")
    _log(f"{state['op'] or '-'} 失败：{err.code}")
    body = {"api_version": API_VERSION, "ok": False, "op": state["op"], "error": err.body()}
    return err.exit_code, _redact(body, secrets)


def main(argv: list[str] | None = None) -> int:
    out = sys.stdout
    code, body = execute(list(sys.argv[1:] if argv is None else argv))
    out.write(json.dumps(body) + "\n")
    out.flush()
    return code
