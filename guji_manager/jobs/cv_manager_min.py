# -*- coding: utf-8 -*-
"""交单时按单子钉的 cv 版本抬执行方 manager 下限（2026-12-22，GM2；CV0／GM4 提）。

「cv 版本 → 最低 manager」的唯一来源是 cv 仓的 `config/data_cutovers.yaml`（CV0 的读口／数据契约切换登记表），
经 cv 门面 `data_cutovers_min_manager(cv)` 读；manager 不另建表。例：cv ≥0.12.13 产出 variant_tie（异体平票），
manager <0.8.80 不认。旧执行机若领了这类单，结果会悄悄缺一块；交单这一侧把单子的 ``manager_min`` 抬上去，任务库领单闸就挡掉旧执行机。

表读自**交单机装着的 cv**（新），不是册钉的旧 cv；读到的是「钉的 cv 版本」对应的要求。交单机装的 cv 太旧、没有这张表时，
退回下面 ``_OLD_CV_FALLBACK``（只含已知两行，**只是兜底**）并打一句警告，不静默放过。
只看 cv 版本号（标签，或提交往前最近的 tag）；解不出版本号就放过。已经够高的 ``manager_min`` 不降。
"""
from __future__ import annotations

import sys

from .spec import version_n
from .submit_light import _cv_tag, cv_tuple

#: 交单机装的 cv 没有 data_cutovers 时的兜底（与 cv 表同值；表里新增的行读不到时这里没有，只能升 cv）
_OLD_CV_FALLBACK: list[tuple[str, str]] = [("0.10.68", "0.7.152"), ("0.12.13", "0.8.80")]


def _table_min(tag: str) -> str | None:
    """cv 表：钉的 cv 版本需要的最低 manager；表不可用抛 AttributeError／ImportError。"""
    from .._cv import data_cutovers_min_manager
    return data_cutovers_min_manager(tag)


def need_for_cv(tag: str | None, *, log=sys.stderr) -> str | None:
    """cv 版本号 → 要求的最低 manager，没有要求返回 None。"""
    t = cv_tuple(tag)
    if t is None:
        return None
    try:
        return _table_min(str(tag))
    except Exception as e:                       # noqa: BLE001 —— 装的 cv 太旧、没有登记表
        print(f"⚠ 交单机装的 cv 读不到 data_cutovers 登记表（{type(e).__name__}），按内置兜底（只含已知两行）核 manager 下限；"
              "请升级本机 cv", file=log)
        best = None
        for since, need in _OLD_CV_FALLBACK:
            if t >= tuple(int(x) for x in since.split(".")) and (best is None or version_n(need) > version_n(best)):
                best = need
        return best


def raise_for_cv(raw: dict, *, log=sys.stderr) -> str | None:
    """单子钉的 cv 版本需要更高的 manager 且 ``manager_min`` 低于它 → 改单子并返回新值；否则 None。"""
    try:
        tag = _cv_tag(raw.get("cv_ref"), raw.get("cv"))
        need = need_for_cv(tag, log=log)
    except Exception as e:                       # noqa: BLE001 —— 解不出版本就放过
        print(f"⚠ 没核 cv 版本对应的 manager 下限（{type(e).__name__}）", file=log)
        return None
    if not need:
        return None
    cur = raw.get("manager_min")
    if cur and version_n(cur) >= version_n(need):
        return None
    raw["manager_min"] = need
    print(f"⚠ 单子钉的 cv {tag} 要求 manager ≥{need}（cv 的 data_cutovers 表）；manager_min 抬到 {need}", file=log)
    return need
