"""事件／决定 id 的内容指纹（统一入口，12-25 脉经 13 格被吞的教训）。

序号来自本机镜像的 ``latest_seq``，别的会话同时写同一批会算出同一个 id；中心库对同 id 幂等（已有的原样返回），
内容不同也被吞。撞号时给 id 末尾加内容指纹：不同内容不同号，同内容重写＝同 id（幂等）。
``basis_supplement.content_fp`` 与这里同一做法（补依据的指纹字段是老事件 id＋类别＋AI 字）。"""
from __future__ import annotations

import hashlib


def content_fp(*parts) -> str:
    return hashlib.sha1("|".join("" if p is None else str(p) for p in parts).encode("utf-8")).hexdigest()[:8]


_FP = __import__("re").compile(r"-[0-9a-f]{8}$")


def fp_id(base_id: str, *content) -> str:
    """``base_id`` 末尾已带指纹的不再叠加；否则加 ``-<8 位指纹>``。"""
    return base_id if _FP.search(base_id) else f"{base_id}-{content_fp(*content)}"


def row_content(d: dict) -> tuple:
    """决定行（提交入参）的内容键：册、u、u2、种类、字、格键、级别。"""
    return tuple(d.get(k) for k in ("book", "u", "u2", "kind", "value", "cellKey", "level"))
