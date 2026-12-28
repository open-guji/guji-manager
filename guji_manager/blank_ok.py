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


def _table_status(path: str) -> dict[tuple[str, str, int], str]:
    """台账 允许变空表.tsv → {(ws, 册去零, u): 状态}。列：书 ws 册 u 格号 书文现字 依据 事件号 看图人 日期 状态 备注；# 开头是注释。"""
    out: dict[tuple[str, str, int], str] = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip() or line.startswith("#") or line.startswith("书\t"):
                continue
            c = line.rstrip("\n").split("\t")
            if len(c) >= 11 and c[3].strip().isdigit():
                out[(c[1].strip(), c[2].strip().lstrip("0"), int(c[3]))] = c[10].strip()
    return out


def check_table(reason: str, table: str | None = None) -> None:
    """waive 里每格必须在允许变空表里且状态「生效」；表读不到、没给位置也报错，不放行（GM4 12-28）。表位置：参数或 ``GUJI_BLANK_OK_TABLE``。"""
    import os
    entries = parse(reason)
    if not entries:
        return
    path = table or os.environ.get("GUJI_BLANK_OK_TABLE", "")
    if not path:
        raise RuntimeError("--waive swap_blank_ok 要核允许变空表：没给表位置（环境变量 GUJI_BLANK_OK_TABLE 指向 允许变空表.tsv），不放行")
    try:
        st = _table_status(path)
    except OSError as e:
        raise RuntimeError(f"--waive swap_blank_ok 要核允许变空表：{path} 读不到（{type(e).__name__}），不放行") from e
    bad = [f"{i}:{v}:{u}（{'不在表里' if (i, v.lstrip('0'), u) not in st else '状态是「' + st[(i, v.lstrip('0'), u)] + '」'}）"
           for i, v, u, _w in entries if st.get((i, v.lstrip("0"), u)) != "生效"]
    if bad:
        raise RuntimeError("--waive swap_blank_ok 点名的格不在允许变空表里或状态不是「生效」：" + "、".join(bad))


def allowed(ids, vol, reason: str | None = None) -> dict[int, str]:
    """本书（``ids``：一个 id 或一组 id，如 ws 与书 id）本册的放行 {u: 依据}。``reason`` 缺省读 waive 的 swap_blank_ok。"""
    if reason is None:
        from . import waive as _w
        reason = _w.reason("swap_blank_ok")
    check_table(reason)
    want = {str(ids)} if isinstance(ids, str) else {str(x) for x in ids if x}
    v = str(vol).lstrip("0")
    return {u: why for i, vv, u, why in parse(reason) if i in want and vv.lstrip("0") == v}
