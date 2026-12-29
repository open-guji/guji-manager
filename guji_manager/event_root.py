# -*- coding: utf-8 -*-
"""事件号的「根」：迁移抄件在原号后面加 ``~q``／``~r``／``~u``（可连加，如 ``~q~r~r~u``），内容和 ts 不变，是同一条裁定。

拿刻例 evidence.event 去对作废集、撤销集、事件表时，原号和抄件号要当同一条（GM2 12-28，CV3 查出：按原号查不到，
会把抄件来路误判成「已撤」或「找不到」）。只剥这三种；``~basis_…``、``~数字`` 等不是迁移抄件，不剥。
"""
from __future__ import annotations

import re

_MIG = re.compile(r"(?:~[qru])+$")


def root_id(eid) -> str:
    return _MIG.sub("", str(eid or ""))


def with_roots(ids) -> set[str]:
    """集合里每个号加上它的根号：给「集合包含」判断用。"""
    out = set()
    for i in ids or ():
        out.add(i)
        out.add(root_id(i))
    return out


def in_roots(eid, roots: set) -> bool:
    """eid 或它的根号在 roots（已经过 ``with_roots`` 展开）里。"""
    return bool(eid) and (eid in roots or root_id(eid) in roots)
