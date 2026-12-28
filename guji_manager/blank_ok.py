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


def check_ledger(entries, table_path: str | None = None) -> None:
    _check_ledger_impl(entries, table_path)


def _check_ledger_impl(entries, table_path: str | None = None) -> None:
    """--waive 里每一格必须在台账（ai-team domain/GM/GM3/换包允许变空表/允许变空表.tsv，路径用环境变量 GUJI_BLANK_OK_TABLE）里，
    且状态以「生效」开头（「待确认」不放行）；台账读不到、环境变量没设也报错（GM4 12-28：待确认的状态不能只靠人记）。"""
    import os
    if not entries:
        return
    path = table_path or os.environ.get("GUJI_BLANK_OK_TABLE", "")
    if not path:
        raise SystemExit("✗ swap_blank_ok 写了放行格，但没设 GUJI_BLANK_OK_TABLE（允许变空表台账路径）：放行必须有台账，状态为「生效」才算")
    try:
        lines = [x for x in open(path, encoding="utf-8").read().splitlines() if x.strip() and not x.startswith("#")]
    except OSError as e:
        raise SystemExit(f"✗ 读不到允许变空表台账 {path}（{type(e).__name__}）：不放行") from e
    head = lines[0].split("\t") if lines else []
    try:
        ib, iw, iv, iu, ist = (head.index(k) for k in ("书", "ws", "册", "u", "状态"))
    except ValueError as e:
        raise SystemExit(f"✗ 允许变空表台账表头不对（要有 书、ws、册、u、状态 列）：{path}") from e
    ok = set()
    for ln in lines[1:]:
        c = ln.split("\t")
        if len(c) > max(ib, iw, iv, iu, ist) and c[ist].strip().startswith("生效") and c[iu].strip().isdigit():
            for who in (c[ib].strip(), c[iw].strip()):
                ok.add((who, c[iv].strip().lstrip("0"), int(c[iu])))
    bad = [f"{i}:{v}:{u}" for i, v, u, _w in entries if (i, v.lstrip("0"), u) not in ok]
    if bad:
        raise SystemExit(f"✗ swap_blank_ok 里 {len(bad)} 格不在允许变空表台账里或状态不是「生效」：{bad[:6]}；先在台账加行（看图人、日期必填）并改生效")


def allowed(ids, vol, reason: str | None = None) -> dict[int, str]:
    """本书（``ids``：一个 id 或一组 id，如 ws 与书 id）本册的放行 {u: 依据}。``reason`` 缺省读 waive 的 swap_blank_ok。
    waive 里写了放行格就先过台账校验（``check_ledger``）。"""
    if reason is None:
        from . import waive as _w
        reason = _w.reason("swap_blank_ok")
    check_ledger(parse(reason))
    want = {str(ids)} if isinstance(ids, str) else {str(x) for x in ids if x}
    v = str(vol).lstrip("0")
    return {u: why for i, vv, u, why in parse(reason) if i in want and vv.lstrip("0") == v}
