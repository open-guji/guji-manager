"""换包时把挂在作废号上的人裁挪到新号（GM2，2026-12-23，三史换包前硬门槛）。

背景：人裁（text_decision 的 confirm 事件）按锚上的 u 绑格。换包按 u 对新旧版：旧 u 在新包里有（同格／改号）人裁跟着走；
但旧 u 已并入别号（`into`）、或已作废（gone）而新包在这个格址上发了新号时，书文里的格换了号，人裁还挂在旧号上＝挂空
（12-23 三史约 1.37 万不一致格里，人裁挂空共 41 行，后汉书 15、汉书 20、三国志 6）。

做法（纯函数 ``plan``，写事件另有 ``apply``）：
- 对每条带 u 的人裁／AI 钉：在对照表（``cell_table_by_u`` 的行）里找它的旧 u：
  * 旧 u 并入新包的 u（行 note「uN 并入 uM」，kind 同格／改号）→ 目标新格＝该行的新格，新 u＝M（沿 into 链到现行号）；
  * 旧 u 的行是「删」（作废号）→ 目标新格＝对照表里同格址的「新增」行（新包在这个格址发了新号）；
  * 找不到目标格 → ``没找到格``。
- 裁定字＝目标新格现字，或目标新格是占位（□〓▣）或正在待审 → ``挪``（写迁移事件：同事件根加 ``~h`` 后缀，锚改新 u、键改新格，
  payload 记 ``rehomed_from``，原事件不动）；裁定字≠新格现字 → ``不挪·字不同``，列清单交书线（不改书文）。
- 已有同事件根、锚 u＝目标新 u 的事件（上次已挪）→ ``已挪``，不再算挂空。
- 闸：用户人裁（level=human）还挂空（没找到格／字不同）的册，正式换包拦下，``--waive swap_rehome_waive=<理由>`` 放行。
"""
from __future__ import annotations
from .. import waive as _waive

import os
import re
from collections import defaultdict

PLACEHOLDER = set("□〓▣")
SUFFIX = "~h"
_INTO = re.compile(r"u(\d+) 并入 u(\d+)")


def _same(a, b, same):
    return a == b or bool(same and a is not None and b is not None and same(a, b))


def _targets(rows: list[dict], new_char_by_addr: dict[str, dict]) -> dict[int, dict]:
    """旧 u → {"new": 新格址, "nu": 新 u, "nc": 新格现字, "how": 依据}（只含需要挪的：并入别号、或作废号且同格址有新增行）。"""
    adds = {r["new"]: r for r in rows if r.get("kind") == "新增"}
    out: dict[int, dict] = {}
    for r in rows:
        note = str(r.get("note") or "")
        m = _INTO.search(note)
        if m and r.get("new") and r.get("kind") in ("同格", "改号"):
            ou = int(m.group(1))
            y = new_char_by_addr.get(r["new"]) or {}
            out[ou] = {"new": r["new"], "nu": y.get("u"), "nc": r.get("nc", ""), "how": f"并入 u{m.group(2)}"}
        elif r.get("kind") == "删" and r.get("u") is not None and r.get("old"):
            ou = int(r["u"])
            a = adds.get(r["old"])
            if a is not None:
                y = new_char_by_addr.get(a["new"]) or {}
                out[ou] = {"new": a["new"], "nu": y.get("u"), "nc": a.get("nc", ""), "how": "作废号，同格址新号"}
            else:
                out[ou] = {"new": "", "nu": None, "nc": "", "how": "作废号，新包同格址没有新号"}
    return out


def plan(rows: list[dict], pins: list[dict], new_char_by_addr: dict[str, dict], pending: set[str] | frozenset = frozenset(), same=None) -> list[dict]:
    """→ 每条挂空人裁一行：{id, u, shape, level, web, old_cell, new, nu, nc, how, 结果, 原因}。
    ``pins``＝{id, u, shape, level, key（册:页:列:格）, web（是否网站票）}；只含这一册的。``new_char_by_addr``＝新包 格址→格（要有 u）。
    没挂空（旧 u 在新包里照常有）的不出行。"""
    tg = _targets(rows, new_char_by_addr)
    done: dict[str, set] = defaultdict(set)          # 事件根 → 已有衍生行的 u
    for p in pins:
        done[str(p["id"]).split("~")[0]].add(p["u"])
    out: list[dict] = []
    for p in pins:
        t = tg.get(p["u"])
        if t is None or "~" in str(p["id"]):             # 旧 u 没问题；或本身就是衍生行
            continue
        base = {"id": p["id"], "u": p["u"], "shape": p.get("shape"), "level": p.get("level"), "web": bool(p.get("web")),
                "old_cell": p.get("key"), "new": t["new"], "nu": t["nu"], "nc": t["nc"], "how": t["how"]}
        if t["nu"] is not None and t["nu"] in done[str(p["id"]).split("~")[0]]:
            out.append({**base, "结果": "已挪", "原因": "同事件根已有新号的衍生行"})
        elif not t["new"] or t["nu"] is None:
            out.append({**base, "结果": "没找到格", "原因": t["how"]})
        elif _same(p.get("shape"), t["nc"], same):
            out.append({**base, "结果": "挪", "原因": "裁定字＝新格现字"})
        elif t["nc"] in PLACEHOLDER or t["new"] in pending:
            out.append({**base, "结果": "挪", "原因": "新格是占位／待审"})
        else:
            out.append({**base, "结果": "不挪·字不同", "原因": f"裁定「{p.get('shape')}」≠新格现字「{t['nc']}」"})
    return out


def unresolved(res: list[dict], level: str | None = "human") -> list[dict]:
    """还挂空的：没找到格、字不同（``level`` 给了只看这个级别，缺省看人裁）。"""
    return [x for x in res if x["结果"] in ("没找到格", "不挪·字不同") and (level is None or x.get("level") == level)]


def gate(res: list[dict]) -> tuple[str | None, str | None]:
    """→ (拦的原因, 放行时的备注)。用户人裁挂空没处理完就拦；``--waive swap_rehome_waive=<理由>`` 放行（备注里写明理由）。"""
    bad = unresolved(res)
    if not bad:
        return None, None
    ids = "、".join(f"{x['old_cell']}→{x['new'] or '无格'}「{x['shape']}」" for x in bad[:8])
    msg = (f"人裁挂空 {len(bad)} 条没处理完（并入别号／作废号上的人裁，新包格上没有对应或字不同；其中网站票 {sum(1 for x in bad if x['web'])}）：{ids}"
           f"；先 guji swap rehome 挪能挪的、字不同的交书线看图，确要放行设 --waive swap_rehome_waive=<理由>")
    w = _waive.reason("swap_rehome_waive")
    return (None, f"人裁挂空 {len(bad)} 条按理由放行：{w}") if w else (msg, None)


def tsv(res: list[dict]) -> str:
    cols = ("结果", "old_cell", "u", "new", "nu", "shape", "nc", "level", "web", "id", "how", "原因")
    return "结果\t旧格\t旧u\t新格\t新u\t裁定字\t新格现字\t级别\t网站票\t事件号\t依据\t原因\n" + "".join(
        "\t".join("" if x.get(c) is None else str(x.get(c)) for c in cols) + "\n" for x in res)


def pins_of(events, vol_of_key) -> list[dict]:
    """事件（EventLog 读出）→ 带 u 的 confirm 人裁／AI 钉：``vol_of_key(key)``→ 册名或 None（不是这一册就不要）。"""
    from ..feedback.levels import counts_as_pin, event_level
    out = []
    for e in events:
        if e.kind != "confirm" or e.target.unit != "cell" or not counts_as_pin(e):
            continue
        u = (e.target.anchor or {}).get("u")
        if u is None or not vol_of_key(str(e.target.key)):
            continue
        out.append({"id": e.id, "u": int(u), "shape": (e.payload or {}).get("shape"), "level": event_level(e),
                    "key": str(e.target.key), "web": "H-web" in e.id})
    return out


def apply(res: list[dict], events_by_id: dict, event_log) -> dict:
    """把 ``挪`` 的写成迁移事件（只追加）。→ {挪, files}。同事件根加 ``~h``，锚 u＝新号，键＝新格，payload.rehomed_from＝{id,u,key}。"""
    from .._cv import Event
    copies = []
    for x in res:
        if x["结果"] != "挪":
            continue
        e = events_by_id[x["id"]]
        d = e.model_dump(mode="json")
        d["id"] = e.id + SUFFIX
        d["batch"] = e.batch + SUFFIX
        pre = str(d["target"]["key"]).split(":")[0]
        d["target"]["key"] = f"{pre}:{x['new']}"
        an = {k: v for k, v in (d["target"].get("anchor") or {}).items() if k not in ("bbox", "migrated_from")}     # 旧格的框不带到新格；按 u 绑
        d["target"]["anchor"] = {**an, "u": int(x["nu"])}
        d["payload"] = {**(d.get("payload") or {}), "rehomed_from": {"id": e.id, "u": x["u"], "key": x["old_cell"]}}
        copies.append(Event.model_validate(d))
    files: set[str] = set()
    if copies:
        event_log.append(copies)
        files |= {str(event_log.batch_path(b)) for b in {c.batch for c in copies}}
    return {"挪": len(copies), "files": sorted(files)}
