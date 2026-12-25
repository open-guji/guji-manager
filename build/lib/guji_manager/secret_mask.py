# -*- coding: utf-8 -*-
"""令牌打码与环境变量「有/无」（GUJI-846，GM2 12-23）。

背景：12-23 有会话为看环境变量跑了 `echo $X`，令牌进了会话输出。规矩（guji-agent 特殊情况/看环境变量只看有无）：
看环境只打印变量名和有/无，不 echo、不 env、不 printenv、不 set -x。本模块给两件事：

- `mask(s)`：把一段将进日志、事件、任务库、报错的文字里的令牌打成 `***`。按**值的形状**认（GitHub PAT／ghp_、
  JWT、Bearer、URL 里的 `user:令牌@`、postgres:// 串）和**名字**认（`NAME=值`，名字含 TOKEN／SECRET／KEY／PASS／DSN／API／AUTH／
  CRED／PAT 等）；两路都认，免得漏改名的令牌（如 GUJI_API）。
- `env_presence(...)`：只回「变量名 → 有/无」，不返回值、长度、前缀。
"""
from __future__ import annotations

import fnmatch
import os
import re

#: 变量名里带这些词，值就当敏感（NAME=值 形态一律打码）
_NAME_WORDS = r"(?:TOKEN|SECRET|KEY|PASS|PASSWORD|PASSWD|DSN|API|AUTH|CRED|CREDENTIAL|PAT|PW)"
_NAME_ASSIGN = re.compile(rf"\b([A-Za-z][A-Za-z0-9_]*{_NAME_WORDS}[A-Za-z0-9_]*)(\s*[=:]\s*)(\"[^\"\n]*\"|'[^'\n]*'|\S+)", re.I)
_SHAPES = [
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{6,}(?:\.[A-Za-z0-9_-]*)?"),   # JWT
    re.compile(r"\bpostgres(?:ql)?://\S+", re.I),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)\bAuthorization\s*:\s*\S+(?:\s+\S+)?"),
    re.compile(r"(?<=://)[^/@\s]+@"),                     # https://user:令牌@host
]
_AGE = re.compile(r"\bAGE-SECRET-KEY-[A-Z0-9]{20,}")


def mask(s: str) -> str:
    """打码。幂等；不认识的文字原样保留。"""
    if not s:
        return s or ""

    def assign(m: "re.Match") -> str:
        v = m.group(3)
        if v.strip("\"'") in ("", "***"):
            return m.group(0)
        return f"{m.group(1)}{m.group(2)}***"

    s = _NAME_ASSIGN.sub(assign, s)
    s = _AGE.sub("***", s)
    for p in _SHAPES:
        s = p.sub(lambda m: "***@" if m.group(0).endswith("@") else "***", s)
    return s


#: 默认关心的变量名（Unix 通配）：只报名字和有无
DEFAULT_PATTERNS = ("GUJI_*", "SECRETS_*", "JOBSDB_*", "GH_*", "GITHUB_*", "CLOUDFLARE_*", "CLAUDE_*", "BA_*",
                    "*TOKEN*", "*SECRET*", "*PASSWORD*", "*API_KEY*")
#: 这些就算没设也要列出（报「无」），查问题时一眼看缺什么
EXPECTED = ("GUJI_DATA_TOKEN", "GUJI_DATA_TOKEN_READ", "GUJI_DATA_TOKEN_PROD", "GUJI_DATA_TOKEN_EXP", "JOBSDB_TOKEN",
            "JOBSDB_TOKEN_RO", "JOBSDB_TOKEN_RW", "GH_TOKEN", "GITHUB_TOKEN", "SECRETS_AGE_KEY", "CLAUDE_RELAY_TOKEN",
            "GUJI_JOBS_WHO", "GUJI_ACTOR")


def env_presence(patterns=DEFAULT_PATTERNS, expected=EXPECTED, environ=None) -> list[tuple[str, bool]]:
    """[(变量名, 有?)]，按名字排序。「有」＝已设且非空。只看名字和是否为空，值不进返回。"""
    env = os.environ if environ is None else environ
    names = set(expected)
    for k in env:
        if any(fnmatch.fnmatchcase(k.upper(), p.upper()) for p in patterns):
            names.add(k)
    return [(n, bool(env.get(n))) for n in sorted(names)]
