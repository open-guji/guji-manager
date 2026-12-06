"""多数票对人裁金标（只读）：把多数票的结果（`majority.plan` 能入档的格）与中心库里同格 level=human 的落定事件按（册, u）对，数对上几格、错几格。

满 30 格 0 错才放开多数票（Book 12-05 建议，待用户定）。**只读，不写库、不写文件**（除 --out 的对照表）。
用法：python -m guji_manager.feedback.majority_gold <trials.jsonl> [--ws 工作区id] [--out 对照.tsv]
trials.jsonl 同 `feedback.majority` 的输入（一格一行 {book,cell,u,group,trials:[…]}，book 是册号如 033；中心库里按 `--text` 找）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .levels import event_level
from .majority import GROUPS, decide


def source_class(by, reviewer=None) -> str:
    """人裁来源分列（Book 12-05 起；12-06 更正口径，见 ai-team domain/GM/Book/最新口径.md）：
    用户本人（``voter.is_owner_by``：by 含 sheldon、本人匿名号 010088dc…、本人会员号 member:KPMPK8HK；cv 按 u 钉白名单
    ``U_BIND_ANON_ALLOW`` 里的 anon 也归这列；by 空而 reviewer=sheldon）｜member（其他会员，按人裁）｜
    线自判（``anon:<线名>``，各线自判，不是人裁，#1919）｜其他匿名（``anon:<16 位 hex>``，暂不判、保守留待审）｜来源不明。"""
    from ..voter import is_owner_by
    by, reviewer = str(by or ""), str(reviewer or "")
    if by:
        if is_owner_by(by) or by in _anon_allow():
            return "用户本人"
        if by.startswith("member:"):
            return "member"
        if by.startswith("anon:"):
            return "其他匿名" if re.fullmatch(r"[0-9a-f]{16}", by[5:]) else "线自判"
        return "来源不明"
    return "用户本人" if reviewer.lower() == "sheldon" else "来源不明"


def _anon_allow() -> tuple[str, ...]:
    try:
        from open_guji_cv.feedback.events import U_BIND_ANON_ALLOW
        return tuple(U_BIND_ANON_ALLOW)
    except Exception:  # noqa: BLE001  cv 早于这份名单
        return ("anon:sheldon",)


def compare(rows: list[dict], human: dict[tuple, str], groups=None, source: dict[tuple, str] | None = None) -> dict:
    """human：(册, u) → 人裁字；source：(册, u) → 来源类（缺省全算「来源不明」）。
    → {match, wrong, no_gold, no_majority, by_source:{类:{match,wrong}}, detail}。任一来源类出错就判不过。"""
    groups = GROUPS if groups is None else groups
    source = source or {}
    out = {"match": 0, "wrong": 0, "no_gold": 0, "no_majority": 0, "detail": [], "by_source": {}}
    for r in rows:
        ch, votes, why = decide(r.get("trials") or [])
        g = groups.get(r.get("group"), "")
        key = (r["book"], r["u"])
        if ch is None or ch not in g:
            out["no_majority"] += 1
            out["detail"].append((key, r.get("cell"), "无多数", why or "多数字不在组内", ""))
            continue
        h = human.get(key)
        if h is None:
            out["no_gold"] += 1
            out["detail"].append((key, r.get("cell"), ch, "无人裁", ""))
        elif h == ch:
            out["by_source"].setdefault(source.get(key, "来源不明"), {"match": 0, "wrong": 0})["match"] += 1
            out["match"] += 1
            out["detail"].append((key, r.get("cell"), ch, "对", h))
        else:
            out["by_source"].setdefault(source.get(key, "来源不明"), {"match": 0, "wrong": 0})["wrong"] += 1
            out["wrong"] += 1
            out["detail"].append((key, r.get("cell"), ch, "错", h))
    return out


def load_human(conn, ws: str, text: str, rows: list[dict], with_source: bool = False):
    """（册, u）→ 最新 level=human 的落定字（payload.shape）。只读库。"""
    from ..u_stamp import current_cell  # noqa: F401  (保证账可用)
    us = sorted({r["u"] for r in rows})
    out: dict[tuple, tuple] = {}
    for i in range(0, len(us), 400):
        q = ("SELECT id, ts, u, json_extract(target,'$.key'), json_extract(payload,'$.shape'), kind, actor, batch, level, "
             "json_extract(payload,'$.level'), json_extract(payload,'$.by'), reviewer FROM events WHERE ws=? AND stream='events' AND kind='confirm' "
             "AND u IN (SELECT value FROM json_each(?)) AND json_extract(payload,'$.v')='confirm'")
        for eid, ts, u, key, shape, kind, actor, batch, lv, plv, pby, rev in conn.execute(q, (ws, json.dumps(us[i:i + 400]))).fetchall():
            e = {"kind": kind, "actor": actor, "batch": batch, "payload": {"level": plv or lv}}
            if event_level(e) != "human" or not shape:
                continue
            book = str(key).split(":", 1)[0].zfill(3)
            if (book, u) not in out or (ts, eid) > out[(book, u)][0]:
                out[(book, u)] = ((ts, eid), shape, source_class(pby, rev))
    if with_source:
        return {k: v[1] for k, v in out.items()}, {k: v[2] for k, v in out.items()}
    return {k: v[1] for k, v in out.items()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("input")
    ap.add_argument("--ws", default="995ejelvk0")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    rows = [json.loads(x) for x in Path(a.input).read_text(encoding="utf-8").splitlines() if x.strip()]
    from .. import dbconfig
    from ..datastore.connect import connect
    dbconfig.apply_env()
    human, src = load_human(connect(), a.ws, "", rows, with_source=True)
    res = compare(rows, human, source=src)
    print(f"{len(rows)} 格：对上 {res['match']}，错 {res['wrong']}，无人裁 {res['no_gold']}，无多数 {res['no_majority']}（金标样本 {res['match'] + res['wrong']}，满 30 格 0 错才放开）")
    for k, v in sorted(res["by_source"].items()):
        print(f"  {k}：对 {v['match']}，错 {v['wrong']}")
    print("判过：" + ("是（每类 0 错且总样本 ≥30）" if res["wrong"] == 0 and res["match"] + res["wrong"] >= 30 else "否"))
    if a.out:
        Path(a.out).write_text("\n".join("\t".join(map(str, (k[0], k[1], *d[1:]))) for d in res["detail"] for k in [d[0]]) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
