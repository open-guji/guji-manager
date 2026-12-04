"""`guji glyph-db mark-restored`：给「撤了又原样补回」的刻例在撤例行上补审计备注（CV0 12-04 转总管）。

撤例表只增不删，补回后那条撤例还在；读库按 `ops/glyph_evicted.py` 判（撤例之后有准入、或撤例带 restored 标记
就算在库）。这里只做**审计卫生**：把实例最后一次撤例的 ``reason`` 后面接上 ``| restored <时间>: <依据>``，
让人一眼看出这条撤例已被补回。不撤、不进库、不动准入和实例，只改撤例行的 reason（中心库 glyph_evictions
同主键 (instance_id, at) 原地更新）。

只补满足「最后一次撤例之后已有准入（admitted_at ≥ 撤例 at）」的实例：没补回的拒绝，免得把真撤的标成在库；
已带 restored 的跳过（幂等）。
"""
from __future__ import annotations

import csv
import datetime
from pathlib import Path

MARK = "restored"


def load_ids(path: str | Path) -> list[str]:
    """tsv（带表头，取 instance_id 列；没有就取第一列）或纯文本一行一个。"""
    text = Path(path).read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    if not lines:
        return []
    if "\t" in lines[0]:
        rows = list(csv.reader(lines, delimiter="\t"))
        head = rows[0]
        col = head.index("instance_id") if "instance_id" in head else 0
        body = rows[1:] if "instance_id" in head else rows
        return [r[col].strip() for r in body if len(r) > col and r[col].strip()]
    return [ln.strip() for ln in lines]


def plan(conn, ids: list[str]) -> list[dict]:
    out = []
    for iid in ids:
        ev = conn.execute("SELECT reason, at FROM evictions WHERE instance_id=? ORDER BY at DESC LIMIT 1",
                          (iid,)).fetchone()
        adm = conn.execute("SELECT admitted_at FROM admissions WHERE instance_id=?", (iid,)).fetchone()
        live = conn.execute("SELECT 1 FROM instances WHERE instance_id=?", (iid,)).fetchone()
        r = {"instance_id": iid, "at": ev[1] if ev else None, "reason": ev[0] if ev else None,
             "admitted_at": adm[0] if adm else None}
        if ev is None:
            r.update(ok=False, why="没有撤例记录")
        elif MARK in str(ev[0] or ""):
            r.update(ok=False, why="已带 restored（跳过）", skip=True)
        elif adm is None or not live:
            r.update(ok=False, why="现不在库（没有准入或实例）：不是补回，不能标")
        elif str(adm[0]) < str(ev[1]):
            r.update(ok=False, why=f"准入 {adm[0]} 早于最后一次撤例 {ev[1]}：不是撤后补回")
        else:
            r["ok"] = True
        out.append(r)
    return out


def apply(conn, rows: list[dict], basis: str, now: str | None = None) -> int:
    now = now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    n = 0
    for r in rows:
        if not r.get("ok"):
            continue
        new = (str(r["reason"] or "").rstrip() + f" | {MARK} {now}: {basis}").lstrip(" |")
        n += conn.execute("UPDATE evictions SET reason=? WHERE instance_id=? AND at=?",
                          (new, r["instance_id"], r["at"])).rowcount
    conn.commit()
    return n


def run(ids_path: str, *, basis: str, do_apply: bool, log=print) -> dict:
    from .._cv import GlyphDB, export_store, glyph_db_path, glyph_store_path
    if not str(basis or "").strip():
        raise SystemExit("mark-restored 要给 --basis（谁定的、哪次补回）")
    ids = load_ids(ids_path)
    db = GlyphDB(str(glyph_db_path()))
    try:
        rows = plan(db.conn, ids)
        for r in rows:
            log(f"  {'✓' if r.get('ok') else ('·' if r.get('skip') else '✗')} {r['instance_id']} 撤 {r['at']} 准入 {r['admitted_at']}"
                + ("" if r.get("ok") else f"：{r['why']}"))
        bad = [r for r in rows if not r.get("ok") and not r.get("skip")]
        rep = {"ids": len(ids), "ok": sum(1 for r in rows if r.get("ok")), "skipped": sum(1 for r in rows if r.get("skip")),
               "refused": [{"instance_id": r["instance_id"], "why": r["why"]} for r in bad], "applied": 0}
        if bad:
            log(f"{len(bad)} 条不合格，整张清单不做")
            return rep
        if do_apply and rep["ok"]:
            rep["applied"] = apply(db.conn, rows, basis.strip())
            export_store(db, glyph_store_path())
    finally:
        db.close()
    return rep
