# -*- coding: utf-8 -*-
"""把「AI 级确认被记成 provenance=human」的字形库入库行改成机器来路（GM2 12-23，康熙 03/04 起）。

背景：入库口 `glyphdb_admit` 在 0f36a9ab（v0.8.93）前一律写 human，不看事件 level；这批行 evidence 里没有 level。
只改 admissions 的 provenance（human→--to，缺省 auto）并在 evidence 补 ``level:"ai"``、``prov_fix``；样本图、
exemplars、instances 都不动。

只吃**显式清单**（逐条 tsv，列 instance_id／admission_char／class）；只改 class=ai_only 的行，且逐行再核：
本库里这行仍是 human、字与清单相同，否则跳过并报原因。缺省干跑；``--apply`` 才写，写前把被改行的原整行存成
``--backup`` jsonl，``--revert`` 按备份改回。写的是**本机拉库后的 glyph.db**，做完要 ``guji db sync`` 推库
（中心库的 glyph_admissions 由工作区 glyph.db 推上去，直接改中心库会被下次推库盖回）。
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from pathlib import Path

TAG = "GM2-1223"


def _rows(tsv: Path) -> list[dict]:
    """class=ai_only：human→auto 并补 level；class=auto_nolevel：已是 auto（别线先改的），只补 evidence.level=ai。"""
    with tsv.open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f, delimiter="\t") if r.get("class") in ("ai_only", "auto_nolevel", "restore_human", "set_level_human", "set_level_ai", "tag_cluster")]


def plan(conn: sqlite3.Connection, items: list[dict]) -> tuple[list[dict], dict]:
    ok, skip = [], {}
    for it in items:
        r = conn.execute("SELECT instance_id, char, provenance, evidence, admitted_at FROM admissions WHERE instance_id=?",
                         (it["instance_id"],)).fetchone()
        if r is None:
            why = "not_in_db"
        elif it["class"] in ("set_level_human", "set_level_ai"):
            # CV3 刻例→来源事件 level 表（CV0 12-22 口径）：只补 evidence.level，不改来路；已有 level 的不碰
            ev = json.loads(r[3]) if r[3] else {}
            if r[1] != it["admission_char"] or ev.get("level"):
                why = "level_not_applicable"
            else:
                ok.append({"instance_id": r[0], "char": r[1], "provenance": r[2], "evidence": r[3], "admitted_at": r[4],
                           "level_only": "human" if it["class"] == "set_level_human" else "ai",
                           "level_event": it.get("event") or ""})
                continue
        elif it["class"] == "tag_cluster":
            # 整簇点选入库的行（用户点一簇、没逐格看图）：evidence 记「整簇点选」和簇号，不能当训练标签或逐格金标（CV3 12-23）
            ev = json.loads(r[3]) if r[3] else {}
            if r[1] != it["admission_char"] or not it.get("event") or ev.get("selection"):
                why = "tag_not_applicable"
            else:
                ok.append({"instance_id": r[0], "char": r[1], "provenance": r[2], "evidence": r[3], "admitted_at": r[4],
                           "tag_cluster": it["event"]})
                continue
        elif it["class"] == "restore_human":
            # 用户本人对同 u 同字有 confirm、别的口把来路改成了 auto：改回 human，evidence 指向用户那条事件
            if r[2] != "auto" or r[1] != it["admission_char"] or not it.get("event") or not it.get("batch"):
                why = "restore_not_applicable"
            else:
                ok.append({"instance_id": r[0], "char": r[1], "provenance": r[2], "evidence": r[3], "admitted_at": r[4],
                           "restore": {"event": it["event"], "batch": it["batch"], "ts": it.get("ts", "")}})
                continue
        elif it["class"] == "auto_nolevel":
            ev = json.loads(r[3]) if r[3] else {}
            if r[2] != "auto" or r[1] != it["admission_char"] or ev.get("level") or ev.get("confirmed"):
                why = "auto_nolevel_not_applicable"
            else:
                ok.append({"instance_id": r[0], "char": r[1], "provenance": r[2], "evidence": r[3], "admitted_at": r[4]})
                continue
        elif r[2] != "human":
            why = f"prov_{r[2]}"                       # 已被别的口改过（如统一写入线改的 auto／撤的 human_revoked_*）
        elif r[1] != it["admission_char"]:
            why = "char_changed"
        else:
            ok.append({"instance_id": r[0], "char": r[1], "provenance": r[2], "evidence": r[3], "admitted_at": r[4]})
            continue
        skip[why] = skip.get(why, 0) + 1
    return ok, skip


def apply(conn: sqlite3.Connection, ok: list[dict], to: str) -> int:
    n = 0
    for r in ok:
        try:
            ev = json.loads(r["evidence"]) if r["evidence"] else {}
        except ValueError:
            ev = {"raw_evidence": r["evidence"]}
        if r.get("tag_cluster"):
            ev["selection"] = "整簇点选"
            ev["cluster"] = r["tag_cluster"]
            ev["not_gold"] = True                       # 不当逐格金标／训练标签
            cur = conn.execute("UPDATE admissions SET evidence=? WHERE instance_id=? AND provenance=?",
                               (json.dumps(ev, ensure_ascii=False), r["instance_id"], r["provenance"]))
            n += cur.rowcount
            continue
        if r.get("level_only"):
            ev.update(level=r["level_only"], level_fix="GM2-1223-cv3")
            if r.get("level_event"):
                ev["human_event"] = r["level_event"]
                ev["level_basis"] = "补认"                     # 原来源仍记未知，不冒充；level 依据是这条同格同字的人裁          # 来源事件是 AI、同 u 同字另有用户本人的人裁：记那条人裁事件
            cur = conn.execute("UPDATE admissions SET evidence=? WHERE instance_id=? AND provenance=?",
                               (json.dumps(ev, ensure_ascii=False), r["instance_id"], r["provenance"]))
            n += cur.rowcount
            continue
        if r.get("restore"):
            rs = r["restore"]
            ev.update(prev_event=ev.get("event"), prev_batch=ev.get("batch"), event=rs["event"], batch=rs["batch"],
                      level="human", prov_fix=TAG, prov_was=r["provenance"])
            if rs["ts"]:
                ev["ts"] = rs["ts"]
            cur = conn.execute("UPDATE admissions SET provenance='human', evidence=? WHERE instance_id=? AND provenance=?",
                               (json.dumps(ev, ensure_ascii=False), r["instance_id"], r["provenance"]))
            n += cur.rowcount
            continue
        ev.update(level="ai", prov_fix=TAG, prov_was=r["provenance"])
        ev.pop("confirmed", None)                      # 绝不写 confirmed（CV0：写了会被别的书借走当人裁）
        cur = conn.execute("UPDATE admissions SET provenance=?, evidence=? WHERE instance_id=? AND provenance=?",
                           (to if r["provenance"] == "human" else r["provenance"], json.dumps(ev, ensure_ascii=False),
                            r["instance_id"], r["provenance"]))
        n += cur.rowcount
    conn.commit()
    return n


def revert(conn: sqlite3.Connection, backup: Path) -> int:
    n = 0
    for line in backup.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        cur = conn.execute("UPDATE admissions SET provenance=?, evidence=? WHERE instance_id=? AND (json_extract(evidence,'$.prov_fix')=? OR json_extract(evidence,'$.level_fix')=?)",
                           (r["provenance"], r["evidence"], r["instance_id"], TAG, "GM2-1223-cv3"))
        n += cur.rowcount
    conn.commit()
    return n


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="glyph-prov-fix", description=__doc__.split("\n")[0])
    p.add_argument("--db", required=True, help="本机拉库后的 glyph.db")
    p.add_argument("--list", help="逐条 tsv（instance_id／admission_char／class）")
    p.add_argument("--to", default="auto", help="新来路（缺省 auto）")
    p.add_argument("--backup", help="被改行的备份 jsonl（--apply 必给；--revert 读它）")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--revert", action="store_true")
    a = p.parse_args(argv)
    conn = sqlite3.connect(a.db)
    if a.revert:
        if not a.backup:
            raise SystemExit("--revert 要 --backup")
        print(f"已改回 {revert(conn, Path(a.backup))} 行")
        return 0
    if not a.list:
        raise SystemExit("要 --list")
    ok, skip = plan(conn, _rows(Path(a.list)))
    print(f"可改 {len(ok)} 行；跳过 {sum(skip.values())}：{skip or '无'}")
    if not a.apply:
        print("（干跑，没写；加 --apply 并给 --backup）")
        return 0
    if not a.backup:
        raise SystemExit("--apply 必给 --backup（写前备份被改行）")
    bk = Path(a.backup)
    if bk.exists():
        raise SystemExit(f"备份已存在，不覆盖：{bk}")
    bk.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in ok), encoding="utf-8")
    n = apply(conn, ok, a.to)
    print(f"已改 {n} 行（备份 {bk}）；请 guji db sync 推库并读回对账")
    return 0 if n == len(ok) else 1


if __name__ == "__main__":
    sys.exit(main())
