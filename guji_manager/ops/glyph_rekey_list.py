"""`guji glyph-db rekey-list`：按**批准的逐实例清单**改刻例键（殿本 12-04，用户卡上「同意改」14,254 条）。

`glyph-db stale --rekey` 出的清单（ops/glyph_stale.py `REKEY_COLS`）只列旧键刻例（``vol01:页:列:格``、
``qiefen-*-evicted:v2:…``、``v2~r2~…``）里「建账框对现格 IoU≥0.9 恰好一格、目标格现行字＝库图字」的。
`rekey-cells` 吃整册格级表、按格号改本册**所有**实例，不合这里「只改清单上的」；所以另开这个入口：

- 只改清单上 ``rekey=rekey`` 且有尺寸（``size_diff`` 非空）的行；无尺寸、对不上的行不在清单里就不碰。
- 新键 ＝ 旧键解析出的 ``v2:<册>:页:列:格``（``glyph_stale.old_key_v2``，册段原样，如 ``vol01``），
  且页列格必须等于清单 ``target_cell`` 去掉册号那段，不等整张清单拒做。
- 改名同 `ops/cell_rekey._rename`（instances／derived／exemplars／admissions／cluster_members／approx_labels／pairs），
  旧 id 记一行撤例 ``rekey:<note>:->新键``（中心库分得清「改键挪走」与「漏了」，推库不报悬空范本），
  准入 evidence 记 ``rekeyed_from``；``instances.page/col/idx`` 跟新键，``bbox`` 不动（清单已核过框对现格 IoU≥0.9）。
- 新键在库里已有实例（同格现行另有一例）→ **不改**，记 ``clash`` 单列给人定；字头不符、旧键不在库 → 整张清单拒做。
- 已改过（旧键没了、新键在且 evidence.rekeyed_from＝旧键）→ 跳过，可重跑、可分批（``--batch N`` 每次只改前 N 条待改的）。

改完照常导出账本；推中心库要 ``guji db push --with-glyph``（字形库账本缺省不推），推完读回。"""
from __future__ import annotations

import csv
import datetime
import json
from pathlib import Path

from .cell_rekey import _ID_TABLES, _rename, parse_cell
from .glyph_stale import old_key_v2

NOTE = "stale-rekey-1204"


def load_rows(path: str | Path) -> list[dict]:
    lines = [ln for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    rows = list(csv.DictReader(lines, delimiter="\t"))
    need = {"instance_id", "char", "target_cell", "rekey", "size_diff"}
    if rows and not need <= set(rows[0]):
        raise SystemExit(f"清单缺列 {sorted(need - set(rows[0]))}（要 glyph-db stale --rekey 出的表）")
    return rows


def new_key(row: dict) -> str | None:
    v2 = old_key_v2(row["instance_id"])
    if not v2:
        return None
    _pre, book, rest = v2.split(":", 2)
    tgt = str(row.get("target_cell") or "").split(":", 1)
    if len(tgt) != 2 or rest != tgt[1]:
        return None
    return v2


def plan(conn, rows: list[dict]) -> dict:
    lab = {}
    ev_of = {}
    todo, done, clash, refused, out_of_list = [], [], [], [], []
    for r in rows:
        if r.get("rekey") != "rekey" or not str(r.get("size_diff") or "").strip():
            out_of_list.append(r["instance_id"])
            continue
        old = r["instance_id"]
        new = new_key(r)
        if not new:
            refused.append({"instance_id": old, "why": f"旧键解析不出、或页列格对不上目标格 {r.get('target_cell')}"})
            continue
        o = conn.execute("SELECT COALESCE(a.char, i.label) FROM instances i LEFT JOIN admissions a USING(instance_id) "
                         "WHERE i.instance_id=?", (old,)).fetchone()
        n = conn.execute("SELECT a.evidence FROM instances i LEFT JOIN admissions a USING(instance_id) "
                         "WHERE i.instance_id=?", (new,)).fetchone()
        if o is None:
            try:
                ev = json.loads(n[0]) if (n and n[0]) else {}
            except ValueError:
                ev = {}
            if n is not None and isinstance(ev, dict) and ev.get("rekeyed_from") == old:
                done.append(old)
            else:
                refused.append({"instance_id": old, "why": "旧键不在本机库（先 db pull；或已被别的改动挪走）"})
            continue
        if o[0] != r["char"]:
            refused.append({"instance_id": old, "why": f"库里字头是「{o[0]}」，清单写「{r['char']}」"})
            continue
        if n is not None:
            clash.append({"instance_id": old, "new": new, "char": r["char"]})
            continue
        lab[old] = o[0]
        todo.append({"old": old, "new": new, "char": o[0]})
    if len({t["new"] for t in todo}) != len(todo):
        refused.append({"instance_id": "*", "why": "清单里有两条改到同一个新键"})
    return {"todo": todo, "done": done, "clash": clash, "refused": refused, "out_of_list": out_of_list}


def apply(conn, todo: list[dict], *, note: str = NOTE, now: str | None = None) -> int:
    now = now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    missing = [t for t in _ID_TABLES if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()]
    if missing:
        raise SystemExit(f"glyph.db 缺表 {missing}，先 `guji glyph-db rebuild`")
    for t in todo:
        _rename(conn, t["old"], t["new"])
        conn.execute("INSERT INTO evictions (instance_id, char, reason, at) VALUES (?,?,?,?)",
                     (t["old"], t["char"], f"rekey:{note}:->{t['new']}", now))
        _b, pg, col, slot, _sub = parse_cell(t["new"].split(":", 1)[1])
        conn.execute("UPDATE instances SET page=?, col=?, idx=?, updated_at=? WHERE instance_id=?",
                     (str(pg), col, slot, now, t["new"]))
        ev = conn.execute("SELECT evidence FROM admissions WHERE instance_id=?", (t["new"],)).fetchone()
        if ev is not None:
            try:
                evd = json.loads(ev[0]) if ev[0] else {}
            except ValueError:
                evd = {}
            evd = {**(evd if isinstance(evd, dict) else {"_raw": evd}), "rekeyed_from": t["old"], "rekey": note}
            conn.execute("UPDATE admissions SET evidence=? WHERE instance_id=?",
                         (json.dumps(evd, ensure_ascii=False), t["new"]))
        conn.execute("UPDATE exemplars SET added_at=? WHERE instance_id=?", (now, t["new"]))
    conn.commit()
    return len(todo)


def run(list_path: str, *, do_apply: bool, batch: int | None = None, report: str | None = None,
        note: str = NOTE, log=print) -> dict:
    from .._cv import GlyphDB, export_store, glyph_db_path, glyph_store_path
    rows = load_rows(list_path)
    db = GlyphDB(str(glyph_db_path()))
    try:
        p = plan(db.conn, rows)
        rep = {"rows": len(rows), "todo": len(p["todo"]), "done": len(p["done"]), "clash": len(p["clash"]),
               "out_of_list": len(p["out_of_list"]), "refused": p["refused"], "applied": 0}
        if report:
            with open(report, "w", encoding="utf-8") as f:
                f.write("instance_id\tnew\tchar\tstatus\n")
                for t in p["todo"]:
                    f.write(f"{t['old']}\t{t['new']}\t{t['char']}\ttodo\n")
                for t in p["clash"]:
                    f.write(f"{t['instance_id']}\t{t['new']}\t{t['char']}\tclash\n")
        if p["refused"]:
            for r in p["refused"][:20]:
                log(f"  ✗ {r['instance_id']}：{r['why']}")
            log(f"{len(p['refused'])} 条不合格，整张清单不做")
            return rep
        if do_apply and p["todo"]:
            todo = p["todo"][:batch] if batch else p["todo"]
            rep["applied"] = apply(db.conn, todo, note=note)
            export_store(db, glyph_store_path())
    finally:
        db.close()
    return rep
