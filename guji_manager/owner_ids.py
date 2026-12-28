"""用户本人的网站身份名单（会员号、匿名号）：唯一读取出口，名单本身不进仓。

来源（按次序）：环境变量 ``GUJI_OWNER_IDS``（JSON：``{"member": [...], "anon": [...]}``），
其次 ``GUJI_OWNER_IDS_FILE`` 指向的同格式文件。随密钥导出（gsecrets）下发。

读不到、格式坏、两个列表都空：抛 :class:`OwnerIdsMissing` ——**不当空名单**，否则本人的票会被静默当成别人的。
惰性读取（首次用到才读），所以不碰名单的命令不受影响。

内置名单（用户 12-24 定：本人的号公开也无所谓）是正式来源之一：环境变量／文件都没有时用它，不告警，不计划去掉。
别人的会员号、匿名号照旧不进仓。（开关 GUJI_OWNER_IDS_LEGACY_OK 12-28 已删；测试里 monkeypatch ``_legacy`` 返回 None 模拟读不到。）
"""
from __future__ import annotations

import json
import os
from functools import lru_cache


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
    from .retired_env import reject
    reject("GUJI_OWNER_IDS_LEGACY_OK", "不用设：外部名单没有时恒用内置本人名单；测试要「读不到」就 monkeypatch owner_ids._legacy 返回 None")
    old = _legacy()
    if old is not None:
        return old
    raise OwnerIdsMissing("本人名单读不到：请设 GUJI_OWNER_IDS（JSON）或 GUJI_OWNER_IDS_FILE（先 eval 密钥导出）")


def reset() -> None:
    """测试用：清缓存。"""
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
