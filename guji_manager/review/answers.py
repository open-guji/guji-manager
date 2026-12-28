# -*- coding: utf-8 -*-
"""「这一格有没有人答过」的唯一查法（GM4 12-27）。以后所有「按 u 找裁定／作答」的地方都走这里，别各写各的。

教训（12-27）：
1. u 只在一册内唯一，各册重号。比对必须带「书＋册」，册号还有 '4'／'04'／'004'／'041' 几种写法（book_spellings）。
   GM4 一份清单只比 u，殿本 123 张里 122 张的「人裁」其实在别册。
2. 用户在网站卡上的作答不只有「有字的 confirm」：认不出（unrec）、坏字（damaged）、无字（nochar_ack）、非字（not_a_char）、
   切分错（seg_defect）、图形（figure）也都是作答。网站读者票（level=reader、source=web_ballot）如果是用户本人账号提交的，
   同样算用户答过（只用于「别重复问」，不盖人裁）。
3. 级别：owner＝用户本人账号（carved_origin.user_ids，含登录前默认署名 user，按现行代码算本人）；
   human＝其他 level=human 的作答（编辑）；reader＝普通读者（不算人裁、不拦重开）。
"""
from __future__ import annotations

import re
from typing import Callable

from .cands_human import book_spellings

#: 算「作答」的 kind。skip（跳过）不算。
ANSWER_KINDS = ("confirm", "seg_defect", "figure", "not_a_char", "damaged", "nochar_ack", "unrec")

def central_wsid(data_dir=None, workspace=None, *, marker=None, root_fn=None) -> str:
    """中心库工作区 id：先看 -w 指的工作区根的 ``.central.json``，没有再看数据目录（~/.guji-data/main/<ws>）；两处都有但不一致就报错停；
    都没有返回空串（调用方报「认不出中心库工作区」，不许因此跳过查重）。ZM 12-28：只看数据目录会让 -w 里明明有标记的开卡报认不出。
    ``marker``／``root_fn``＝cv 的 central_marker／workspace_root（调用方从 ``_cv`` 门面传进来：本模块不直接碰 cv，也不 import ``_cv``，免得拉进 import 环）。"""
    if marker is None:
        return ""
    w = workspace if workspace is not None else (root_fn() if root_fn else None)
    a = str(((marker(w) if w else None) or {}).get("ws") or "")
    b = str(((marker(data_dir) if data_dir else None) or {}).get("ws") or "")
    if a and b and a != b:
        raise RuntimeError(f"两处中心库工作区标记不一致：-w 工作区={a}，数据目录={b}")
    return a or b


_SAFE = re.compile(r"^[0-9A-Za-z_]+$")


def _sql(ws: str, book, us: list[int]) -> str:
    if not _SAFE.match(str(ws)):
        raise ValueError(f"ws 写法不对：{ws!r}")
    bs = book_spellings(book)
    for b in bs:
        if not _SAFE.match(b):
            raise ValueError(f"册号写法不对：{b!r}")
    kinds = ",".join(f"'{k}'" for k in ANSWER_KINDS)
    return ("SELECT u, kind, level, value, ts, submitted_by, consumed FROM text_decision "
            f"WHERE ws='{ws}' AND book IN ({','.join(repr(b) for b in bs)}) AND unit='cell' AND kind IN ({kinds}) "
            f"AND u IN ({','.join(str(int(u)) for u in us)})")


def _owner_ids() -> frozenset:
    from ..carved_origin import user_ids
    return user_ids()


def answers_by_u(ws: str, book, us, run: Callable[[str], list], *, owners: frozenset | None = None) -> dict[int, dict]:
    """{u: {"owner": 最新一条用户本人作答 | None, "human": 最新一条其他 human 级作答 | None, "n": 总行数, "first_ts": 最早一条作答的时刻}}，只返回有 owner 或 human 作答的 u。

    ``run(sql) -> [(u, kind, level, value, ts, submitted_by, consumed), ...]`` 按上面列顺序；查库出错直接抛，由调用方决定拦不拦（宁缺勿盖）。
    ``book`` 必给（册）。reader 级且不是用户本人账号的不进结果。"""
    us = sorted({int(u) for u in us if u is not None})
    owners = _owner_ids() if owners is None else owners
    out: dict[int, dict] = {}
    for i in range(0, len(us), 150):
        for u, kind, level, value, ts, by, consumed in run(_sql(ws, book, us[i:i + 150])):
            u = int(u)
            row = {"kind": kind, "level": level, "value": value or "", "ts": ts or "", "by_owner": by in owners, "consumed": consumed}
            slot = "owner" if by in owners else ("human" if level == "human" else None)
            if slot is None:
                continue
            d = out.setdefault(u, {"owner": None, "human": None, "n": 0})
            d["n"] += 1
            if row["ts"] and (not d.get("first_ts") or row["ts"] < d["first_ts"]):
                d["first_ts"] = row["ts"]            # 最早一条作答的时刻：判「开卡前已答过」用它，别用最新一条
            if d[slot] is None or row["ts"] >= d[slot]["ts"]:
                d[slot] = row
    return out


def answered(d: dict | None) -> dict | None:
    """该 u 最新的一条「有人答过」（owner 优先于 human，同级取最新）；没有返回 None。"""
    if not d:
        return None
    a, b = d.get("owner"), d.get("human")
    if a and b:
        return a if a["ts"] >= b["ts"] else b
    return a or b


def ai_settled_us(ws: str, book, us, run: Callable[[str], list]) -> set[int]:
    """这些 u 里，哪些格在中心库有过 AI 级的作答／落定行（kind 属 ANSWER_KINDS，level=ai）。

    网站读口（Worker pending-doc，12-24 Web）把「同格有过落定决定的普通卡」藏起来，AI 级的旧裁定也算落定：普通卡（没标复审）开在
    这种格上，开着却没人看得到（12-27 史記 4、脉经 1 张）。开卡时要么标复审、要么不开。查库出错直接抛，由调用方决定。"""
    us = sorted({int(u) for u in us if u is not None})
    out: set[int] = set()
    bs = book_spellings(book)
    for b in bs:
        if not _SAFE.match(b):
            raise ValueError(f"册号写法不对：{b!r}")
    if not _SAFE.match(str(ws)):
        raise ValueError(f"ws 写法不对：{ws!r}")
    kinds = ",".join(f"'{k}'" for k in ANSWER_KINDS)
    for i in range(0, len(us), 150):
        part = us[i:i + 150]
        for row in run("SELECT u FROM text_decision "
                       f"WHERE ws='{ws}' AND book IN ({','.join(repr(b) for b in bs)}) AND unit='cell' AND kind IN ({kinds}) "
                       f"AND level='ai' AND u IN ({','.join(str(int(u)) for u in part)})"):
            out.add(int(row[0]))
    return out
