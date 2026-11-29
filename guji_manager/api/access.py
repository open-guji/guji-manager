"""只读凭据与只读连接。

**不用** ``dbconfig.tokens()``：那个顺序会依次试 ``GUJI_DATA_TOKEN``、``_PROD``、``_READ``，能落到可写令牌上。
这里每个库只认一个专用变量，没有就报错、不回退：

- 中心库（含产物包）：``GUJI_DATA_TOKEN_READ``，Worker ``/v1/whoami`` 须回角色 ``read``；
- 任务库：``JOBSDB_TOKEN_RO``，须回角色 ``jobsread``。``JOBSDB_TOKEN`` 读写共用一个名字，这里不读它。

变量名不能证明令牌只读（谁都可以把写令牌填进来），所以**连库前先问 whoami**，角色不对或问不到都拒绝。

``databases.toml`` 在这里只用来取地址、库名和 driver。``driver = "sqlite"``（本机文件，测试、核对用）不要令牌，
按 SQLite 只读模式打开，文件不在不新建。

另一道保险：连接外面套 ``ReadOnlyBackend``，只放 SELECT；产物包客户端只发 GET。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import ssl
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Mapping

from .. import dbconfig
from ..datastore import d1conn, d1sql
from ..jobs import d1 as jobs_d1
from .errors import ApiError

CENTRAL_TOKEN_ENV = "GUJI_DATA_TOKEN_READ"
JOBS_TOKEN_ENV = "JOBSDB_TOKEN_RO"
CENTRAL_ROLE = "read"
JOBS_ROLE = "jobsread"
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
TIMEOUT = 45
PACK_TRIES = 2


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """带令牌的请求不跟跳转（跟了会把 Authorization 带到别处）。"""

    def redirect_request(self, *a, **kw):
        return None


def _open(req: urllib.request.Request):
    """本模块自己发的请求都走这里（测试换掉它）。"""
    ca = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")     # 同现有连库代码
    ctx = ssl.create_default_context(cafile=ca) if ca else ssl.create_default_context()
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), _NoRedirect())
    return opener.open(req, timeout=TIMEOUT)


def http_get(url: str, token: str) -> bytes:
    """带令牌的 GET。404 → not_found，401／403 → credential_rejected，其余按上游错误。"""
    req = urllib.request.Request(url, method="GET", headers={"authorization": f"Bearer {token}",
                                                              "user-agent": "guji-manager-api"})
    last: ApiError | None = None
    for _ in range(PACK_TRIES):
        try:
            with _open(req) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise ApiError("credential_rejected", http_status=e.code) from None
            if e.code == 404:
                raise ApiError("not_found") from None
            if e.code != 429 and e.code < 500:
                raise ApiError("upstream_error", http_status=e.code) from None
            last = ApiError("upstream_unavailable", http_status=e.code)
        except Exception:  # noqa: BLE001 —— 网络层异常的原文带地址，不外传
            last = ApiError("upstream_unavailable")
    raise last  # type: ignore[misc]


def _spec(name: str) -> dict:
    try:
        return dbconfig.get(name)
    except (SystemExit, Exception):  # noqa: B014 —— dbconfig 用 SystemExit 报配置错，原文带路径
        raise ApiError("config_error", database=name) from None


def _url(spec: dict) -> str:
    url = str(spec.get("url") or "").rstrip("/")
    try:
        u = urllib.parse.urlsplit(url)
        ok = bool(u.hostname) and (u.scheme == "https" or (u.scheme == "http" and u.hostname in _LOCAL_HOSTS))
    except ValueError:
        ok = False
    if not ok:
        raise ApiError("config_error", "连库地址须是 https（本机测试可用 http://localhost）", database=spec["name"])
    return url


class ReadOnlyBackend:
    """套在中心库／任务库后端外面：只放 SELECT，写接口一律拒绝。下游异常在这里换成固定错误码。"""

    def __init__(self, inner):
        self.inner = inner

    def read(self, sql, params):
        if not re.match(r"^\s*(SELECT|WITH)\b", sql, re.I) or d1sql.is_write(sql):
            raise ApiError("internal_error", "只读接口拒绝执行非查询语句")
        try:
            return self.inner.read(sql, params)
        except (d1conn.OperationalError, jobs_d1.OperationalError):
            raise ApiError("upstream_unavailable") from None
        except Exception:  # noqa: BLE001 —— 原文可能带 SQL、地址
            raise ApiError("upstream_error") from None

    def batch(self, *a, **kw):
        raise ApiError("internal_error", "只读接口拒绝写操作")

    put_body = heads = batch

    def get_body(self, sha):
        raise ApiError("internal_error", "只读接口不取整文件原文")

    def close(self):
        self.inner.close()


def _sqlite_ro(path) -> sqlite3.Connection:
    try:
        p = Path(str(path or "")).expanduser()
        if not path or not p.is_file():
            raise FileNotFoundError
        return sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, isolation_level=None)
    except Exception:  # noqa: BLE001
        raise ApiError("config_error", "配置的 SQLite 文件打不开（只读模式，不新建）") from None


class _CentralSqlite(d1conn.SqliteBackend):
    def __init__(self, path):
        self.db = _sqlite_ro(path)
        self.bodies = {}


class _JobsSqlite(jobs_d1._SqliteBackend):
    def __init__(self, path):
        self.db = _sqlite_ro(path)


class PackReader:
    """产物包读客户端：给 ``datastore.packs`` 的读函数当 ``src`` 用（同 cv ``WorkerSource`` 的 ``_call``），只发 GET。"""

    def __init__(self, base: str, token: str, branch: str):
        self.base, self._token, self.branch = base, token, branch

    def _call(self, method: str, path: str, *, query: dict | None = None, raw: bool = False, **kw):
        if method != "GET" or kw.get("data") is not None or kw.get("body") is not None:
            raise ApiError("internal_error", "只读接口拒绝写操作")
        url = self.base + path
        if query:
            url += "?" + urllib.parse.urlencode(query, doseq=True)
        payload = http_get(url, self._token)
        if raw:
            return payload
        try:
            return json.loads(payload or b"null")
        except ValueError:
            raise ApiError("upstream_error", "数据服务回的不是 JSON") from None


class Access:
    """一次调用要用到的只读连接。``env`` 是进程环境的快照（``cli`` 随后会把凭据从 ``os.environ`` 里拿掉）。"""

    def __init__(self, env: Mapping[str, str]):
        self._env = dict(env)
        self._open: list = []

    def _token(self, var: str, role: str, base: str) -> str:
        tok = (self._env.get(var) or "").strip()
        if not tok:
            raise ApiError("credential_missing", f"缺只读令牌：请设环境变量 {var}（不回退到其他令牌变量）",
                           env=var)
        if not tok.isascii() or any(c.isspace() for c in tok) or tok.startswith("$"):
            raise ApiError("credential_rejected", f"环境变量 {var} 的值不像令牌（含空白、非 ASCII 字符或没展开的 $ 引用）",
                           env=var)
        try:
            who = json.loads(http_get(base + "/v1/whoami", tok))
            got = who.get("role")
        except ApiError as e:
            if e.code == "credential_rejected":
                raise ApiError("credential_rejected", env=var, **e.details) from None
            if e.code == "upstream_unavailable":
                raise
            raise ApiError("upstream_error", "无法核对令牌角色，拒绝使用", env=var) from None
        except (ValueError, AttributeError):
            raise ApiError("upstream_error", "无法核对令牌角色，拒绝使用", env=var) from None
        if got != role:
            raise ApiError("credential_not_readonly", f"环境变量 {var} 里的令牌不是只读角色 {role}，拒绝使用",
                           env=var, required_role=role)
        return tok

    def central(self) -> d1conn.Conn:
        spec = _spec("central")
        branch = str(spec.get("db") or "main")
        if spec["driver"] == "sqlite":
            backend = _CentralSqlite(spec.get("path"))
        elif spec["driver"] == "d1-worker":
            base = _url(spec)
            tok = self._token(CENTRAL_TOKEN_ENV, CENTRAL_ROLE, base)
            backend = d1conn.HttpBackend(branch, base=base, token=tok)
        else:
            raise ApiError("unsupported_backend", database="central")
        conn = d1conn.Conn(ReadOnlyBackend(backend), branch)
        self._open.append(conn)
        return conn

    def jobs(self) -> jobs_d1.JobsConn:
        spec = _spec("jobs")
        if spec["driver"] == "sqlite":
            backend = _JobsSqlite(spec.get("path"))
        elif spec["driver"] == "d1-worker":
            base = _url(spec)
            tok = self._token(JOBS_TOKEN_ENV, JOBS_ROLE, base)
            backend = jobs_d1._HttpBackend(base, [tok])
        else:       # pg-tunnel：Postgres 另要口令和角色名，没有同样的核对办法
            raise ApiError("unsupported_backend", database="jobs")
        conn = jobs_d1.JobsConn(ReadOnlyBackend(backend))
        self._open.append(conn)
        return conn

    def packs(self) -> PackReader:
        spec = _spec("central")
        if spec["driver"] != "d1-worker":
            raise ApiError("unsupported_backend", "产物包只能经 Worker 读", database="central")
        base = _url(spec)
        tok = self._token(CENTRAL_TOKEN_ENV, CENTRAL_ROLE, base)
        return PackReader(base, tok, str(spec.get("db") or "main"))

    def close(self) -> None:
        for c in self._open:
            try:
                c.close()
            except Exception:  # noqa: BLE001
                pass
        self._open = []
