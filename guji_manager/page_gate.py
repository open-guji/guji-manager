"""按页跳过错位页（GM2，12-24；GM4 提、协调者定做）。

背景：账（身份账 ``feedback/uid/<册>.jsonl``）与 book-text 的 u／格号错位（换包、重切后账没跟上）时，按 u 落字会落到隔壁格。
现有 ``land_web.ledger_cell_mismatch`` 只拦「这一格」；同一页其余格往往也错位，漏网的就写错。这里把同一份只读对账
（``ops.uid_book_diff.diff_vol``）做成通用闸：落字前对每册先对一次账，有真错位格的**页**整页不落，其余页照常。

真错位 = 四类：U_RETIRED_REUSED、BOOK_U_UNLEDGERED、U_MOVED、CELL_U_DIFF（与对账指标同口径）。
LEDGER_ONLY／BOOK_ONLY／BOOK_NO_U／PAGE_BOOK_SHORT／FORM_ONLY 不算，免得换包后没落的页把整册堵死。

land_web 每册入口和 collect 落字前共用 ``gate_vol``／``apply_to_cells``。被跳过的格不写事件、不标已消费，页对上后下一趟自然补落。
全局关闭口已删（GM3 12-27）：要关须发版。
"""
from __future__ import annotations

import os
from collections import Counter
from pathlib import Path

REAL = ("U_RETIRED_REUSED", "BOOK_U_UNLEDGERED", "U_MOVED", "CELL_U_DIFF")


def ledger_from_lines(vol: str, lines: list[dict]):
    """账行（已是 dict、kind=uid_ledger）→ ``Ledger``；不碰磁盘。"""
    from .uid.ledger import KIND, Ledger
    return Ledger(vol, Path("."), [d for d in lines if isinstance(d, dict) and d.get("kind") == KIND])


def load_local_ledger(vol: str):
    """本机身份账（feedback/uid）；册名两种写法都试。读不到返回 None。"""
    from ._cv import feedback_root
    from .uid.ledger import Ledger
    for n in dict.fromkeys([str(vol), str(vol).zfill(2), str(vol).lstrip("0").zfill(2)]):
        if (Path(feedback_root()) / "uid" / f"{n}.jsonl").exists():
            led = Ledger.load(n, Path(feedback_root()) / "uid")
            return led if led.exists else None
    return None


def bad_pages(led, char: dict) -> dict[int, dict]:
    """{页: {"n": 真错位格数, "classes": {类: 数}}}；账或书文是空的不在这里判（调用方先判）。"""
    from .ops.uid_book_diff import diff_vol
    res = diff_vol(led, char)
    out: dict[int, dict] = {}
    for cls, a, _lu, _bu in res["rows"]:
        if cls not in REAL:
            continue
        try:
            pg = int(str(a).split(":")[0])
        except ValueError:
            continue
        o = out.setdefault(pg, {"n": 0, "classes": Counter()})
        o["n"] += 1
        o["classes"][cls] += 1
    return out


_FIX = {
    "U_RETIRED_REUSED": "书文用了账里已作废的号：号不许复活；先看这页是不是撤换包后书侧另发的号，若是跑 adopt-book-text 补登，否则请书线定",
    "BOOK_U_UNLEDGERED": "书文里这格的号账里没有：跑 adopt-book-text 补登（缺省干跑）",
    "U_MOVED": "同一个号账里在别的格：多是换包后格位挪了而账没跟上，跑 adopt-book-text 干跑看挪号",
    "CELL_U_DIFF": "同一格两边号不同（账先发、书侧另发）：跑 adopt-book-text；被顶掉的旧号没去处时按提示加 --allow-gone（先查无人裁／待审再退）",
}


def fix_lines(vol: str, bad: dict[int, dict], limit: int = 12) -> list[str]:
    """每个错位页一行：页、各类格数、修法（换包前 / 换包后收尾告警用，12-28）。"""
    out = []
    for pg in sorted(bad)[:limit]:
        cl = bad[pg]["classes"]
        out.append(f"第 {pg} 页 " + "、".join(f"{k}×{n}" for k, n in cl.items()) + "：" + "；".join(_FIX[k] for k in cl))
    if len(bad) > limit:
        out.append(f"……另有 {len(bad) - limit} 页")
    cmd = f"guji uid adopt-book-text {vol} --pages {','.join(str(x) for x in sorted(bad)[:20])}"
    out.append(f"命令（干跑，拒绝信息里有 --allow-gone 做法）：{cmd}")
    return out


def page_of(a: str) -> int | None:
    try:
        return int(str(a).split(":")[0])
    except ValueError:
        return None


def gate_vol(vol: str, led, char: dict | None) -> tuple[dict[int, dict] | None, str]:
    """返回 (错位页表, 说明)。表为 None＝这册整册不落（账或书文没取到，说明里写原因）；空表＝全页放行。
    账存在但是空（书还没登过账）不闸：说明里写「无账，不闸」，保持旧行为。"""
    if char is None:
        return None, f"{vol}：书文没取到，整册跳过"
    if led is None or not getattr(led, "exists", False):
        return {}, f"{vol}：无身份账，页闸不适用"
    try:
        return bad_pages(led, char), ""
    except Exception as e:  # noqa: BLE001
        return None, f"{vol}：页闸对账失败（{type(e).__name__}: {str(e)[:150]}），整册跳过"


def apply_to_cells(cells: dict, bad: dict[int, dict]) -> tuple[dict, dict[int, list]]:
    """cells：{格号「页:列:格」: 任意值}。返回 (放行的, {页: [被跳过的格号]})。"""
    keep, held = {}, {}
    for k, v in cells.items():
        pg = page_of(k)
        if pg is not None and pg in bad:
            held.setdefault(pg, []).append(k)
        else:
            keep[k] = v
    return keep, held


def report_line(book: str, vol: str, held_pages: dict[int, int], bad: dict[int, dict]) -> list[str]:
    """日志／待落报告：「书名 册 页号 错位格数（晚落 N 格）」。"""
    return [f"页闸跳过：{book} 册{vol} 页{pg} 错位格 {bad[pg]['n']}（{dict(bad[pg]['classes'])}），这次晚落 {n} 格"
            for pg, n in sorted(held_pages.items())]
