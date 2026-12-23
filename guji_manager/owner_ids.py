"""用户本人的网站身份名单（会员号、匿名号）：唯一读取出口，名单本身不进仓。

来源（按次序）：环境变量 ``GUJI_OWNER_IDS``（JSON：``{"member": [...], "anon": [...]}``），
其次 ``GUJI_OWNER_IDS_FILE`` 指向的同格式文件。随密钥导出（gsecrets）下发。

读不到、格式坏、两个列表都空：抛 :class:`OwnerIdsMissing` ——**不当空名单**，否则本人的票会被静默当成别人的。
惰性读取（首次用到才读），所以不碰名单的命令不受影响。

过渡期（GUJI_OWNER_IDS_LEGACY_OK 缺省为开）：来源都没有时，由 ``_legacy`` 提供旧版内置名单并在 stderr 告警一次；
去掉内置名单后此退路即消失。
"""
from __future__ import annotations

import json
import os
import sys
from functools import lru_cache


_LEGACY_USED = False


def legacy_used() -> bool:
    """本进程是否走了内置旧名单退路（名单缺失）。收单／对账结果据此明说，别让它悄悄过去。"""
    return _LEGACY_USED


class OwnerIdsMissing(RuntimeError):
    """本人名单读不到或格式不对：必须停下，不能当空名单继续。"""


def _parse(raw: str, where: str) -> tuple[frozenset[str], frozenset[str]]:
    try:
        d = json.loads(raw)
        mem = frozenset(str(x).strip() for x in d.get("member", []) if str(x).strip())
        anon = frozenset(str(x).strip().lower() for x in d.get("anon", []) if str(x).strip())
    except Exception as e:                                     # noqa: BLE001
        raise OwnerIdsMissing(f"本人名单格式不对（{where}）：{type(e).__name__}") from None
    if not mem and not anon:
        raise OwnerIdsMissing(f"本人名单是空的（{where}）：拒绝当空名单用")
    return mem, anon


def _legacy() -> tuple[frozenset[str], frozenset[str]] | None:
    return frozenset({"KPMPK8HK"}), frozenset({"010088dcf43c462b"})


@lru_cache(maxsize=1)
def _load() -> tuple[frozenset[str], frozenset[str]]:
    raw = os.environ.get("GUJI_OWNER_IDS", "").strip()
    if raw:
        return _parse(raw, "环境变量 GUJI_OWNER_IDS")
    path = os.environ.get("GUJI_OWNER_IDS_FILE", "").strip()
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                return _parse(f.read(), "文件 GUJI_OWNER_IDS_FILE")
        except OSError as e:
            raise OwnerIdsMissing(f"本人名单文件读不到：{type(e).__name__}") from None
    old = _legacy() if os.environ.get("GUJI_OWNER_IDS_LEGACY_OK", "1") != "0" else None
    if old is not None:
        global _LEGACY_USED
        _LEGACY_USED = True
        print("警告：名单缺失，走了退路：GUJI_OWNER_IDS 未设置，本人名单用内置旧名单（过渡期；请 eval 密钥导出）", file=sys.stderr)
        return old
    raise OwnerIdsMissing("本人名单读不到：请设 GUJI_OWNER_IDS（JSON）或 GUJI_OWNER_IDS_FILE（先 eval 密钥导出）")


def reset() -> None:
    """测试用：清缓存。"""
    global _LEGACY_USED
    _LEGACY_USED = False
    _load.cache_clear()


def member_codes() -> frozenset[str]:
    return _load()[0]


def anon_ids() -> frozenset[str]:
    return _load()[1]


def owner_bys() -> frozenset[str]:
    """裁定事件 ``payload.by`` 里本人的写法（精确匹配）。"""
    m, a = _load()
    return frozenset({"sheldon", "anon:sheldon"} | {f"member:{c}" for c in m} | {f"anon:{x}" for x in a})


def owner_anon_map() -> dict[str, str]:
    """本人匿名号 → 人裁 by。"""
    return {x: "sheldon" for x in anon_ids()}
