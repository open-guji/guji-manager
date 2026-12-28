"""「允许变空表」的唯一读法（GM2 12-28，总管令：换包、导出、排除失效名单三处只用这一个）。

``--waive swap_blank_ok="ws或书id:册:u=依据;…"``：三项全对才放行（各册 u 会重号，只写 u 的旧写法一律拒绝，不默认放行）。
台账 ai-team domain/GM/GM3/换包允许变空表/允许变空表.tsv。无 import（避开大环）。"""
from __future__ import annotations


def parse(reason: str) -> list[tuple[str, str, int, str]]:
    """→ [(ws或书id, 册, u, 依据)]；缺项、u 非数字、依据空的行丢掉。"""
    out = []
    for part in str(reason or "").split(";"):
        k, _, why = part.partition("=")
        bits = [x.strip() for x in k.split(":")]
        if len(bits) == 3 and why.strip() and bits[0] and bits[1] and bits[2].lstrip("uU").isdigit():
            out.append((bits[0], bits[1], int(bits[2].lstrip("uU")), why.strip()))
    return out


def allowed(ids, vol, reason: str | None = None) -> dict[int, str]:
    """本书（``ids``：一个 id 或一组 id，如 ws 与书 id）本册的放行 {u: 依据}。``reason`` 缺省读 waive 的 swap_blank_ok。"""
    if reason is None:
        from . import waive as _w
        reason = _w.reason("swap_blank_ok")
    want = {str(ids)} if isinstance(ids, str) else {str(x) for x in ids if x}
    v = str(vol).lstrip("0")
    return {u: why for i, vv, u, why in parse(reason) if i in want and vv.lstrip("0") == v}
