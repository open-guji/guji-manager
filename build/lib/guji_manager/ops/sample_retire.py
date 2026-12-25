"""只退样本（不删实例）：刻例退出字形库样本，实例、图块、人裁事件都不动（方案 C，CV0／GM4 12-22 定）。

撤了的人裁（ruling_void／u_void）留下的刻例，来路仍记 provenance=human，定字时会被当人裁。本模块在字形库真源
（``output/glyph_store/*.jsonl``）上做五件事，纯文件操作、可演练、可还原：

1. ``exemplars.jsonl`` 删这些实例的范本行（样本）；
2. ``glyphs.jsonl`` 对应字头 ``n_confirmed`` 同减（字头剩 0 例留空壳，不删）；
3. ``admissions.jsonl`` 来路 ``human*`` → ``human_revoked_<日期>``（evidence 原样不动，来源事件号还在；不改成 auto，auto 可能被借出去）；
4. ``evictions.jsonl`` 每例追加一行审计，reason 为「只退样本 <批名>」（过 glyph_store_sync 删除护栏，整批可按批名还原）；
5. ``instances/``、``patches/`` 一概不碰。

入口 ``retire(store, iids, batch, ...)``：缺省 ``dry_run=True`` 只返回计划；``dry_run=False`` 才写。``restore(store, iids, backup)`` 按备份目录里
原 jsonl 把这些实例的四处行放回（只放回本批动过的行，别的行不动）。写后用 ``verify`` 读回。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

REVOKED_PREFIX = "human_revoked_"
FILES = ("exemplars.jsonl", "glyphs.jsonl", "admissions.jsonl", "evictions.jsonl")


def _read(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def _dump(rows: list[dict]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)


def _is_human(p) -> bool:
    s = str(p or "")
    return s.startswith("human") and not s.startswith(REVOKED_PREFIX)


def plan(store: Path, iids: set[str]) -> dict:
    store = Path(store)
    ex = _read(store / "exemplars.jsonl")
    adm = {r["instance_id"]: r for r in _read(store / "admissions.jsonl")}
    gl = {(r.get("edition_tag"), r["char"]): r for r in _read(store / "glyphs.jsonl")}
    ev = _read(store / "evictions.jsonl")
    hit = [r for r in ex if r["instance_id"] in iids]
    per_char: dict[tuple, int] = {}
    for r in hit:
        per_char[(r.get("edition_tag"), r["char"])] = per_char.get((r.get("edition_tag"), r["char"]), 0) + 1
    rows = []
    for (tag, ch), n in sorted(per_char.items(), key=lambda x: x[0][1]):
        g = gl.get((tag, ch))
        cur = (g or {}).get("n_confirmed")
        have = sum(1 for r in ex if r["char"] == ch and r.get("edition_tag") == tag)
        rows.append({"char": ch, "exemplar_rows": have, "n_confirmed": cur, "retire": n, "after": have - n})
    return {"exemplars_hit": len(hit), "missing_in_exemplars": sorted(iids - {r["instance_id"] for r in hit}),
            "admissions_human": sum(1 for i in iids if _is_human((adm.get(i) or {}).get("provenance"))),
            "admissions_missing": sorted(i for i in iids if i not in adm), "per_char": rows, "evictions_rows": len(ev)}


def retire(store: Path, iids: set[str], batch: str, *, date: str | None = None, dry_run: bool = True,
           reason_prefix: str = "只退样本", now: str | None = None) -> dict:
    store = Path(store)
    iids = set(iids)
    out = plan(store, iids)
    out["dry_run"] = dry_run
    if dry_run:
        return out
    date = date or time.strftime("%Y%m%d", time.gmtime())
    now = now or time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    ex = _read(store / "exemplars.jsonl")
    keep, gone = [], []
    for r in ex:
        (gone if r["instance_id"] in iids else keep).append(r)
    dec: dict[tuple, int] = {}
    for r in gone:
        dec[(r.get("edition_tag"), r["char"])] = dec.get((r.get("edition_tag"), r["char"]), 0) + 1
    gl = _read(store / "glyphs.jsonl")
    for g in gl:
        n = dec.get((g.get("edition_tag"), g["char"]))
        if n:
            g["n_confirmed"] = max(0, int(g.get("n_confirmed") or 0) - n)
    adm = _read(store / "admissions.jsonl")
    n_adm = 0
    for a in adm:
        if a["instance_id"] in iids and _is_human(a.get("provenance")):
            a["provenance"] = f"{REVOKED_PREFIX}{date}"
            n_adm += 1
    ev = _read(store / "evictions.jsonl")
    ch_of = {r["instance_id"]: r["char"] for r in gone}
    for i in sorted(iids):
        if i in ch_of:
            ev.append({"at": now, "char": ch_of[i], "instance_id": i, "reason": f"{reason_prefix} {batch}"})
    (store / "exemplars.jsonl").write_text(_dump(keep), encoding="utf-8")
    (store / "glyphs.jsonl").write_text(_dump(gl), encoding="utf-8")
    (store / "admissions.jsonl").write_text(_dump(adm), encoding="utf-8")
    (store / "evictions.jsonl").write_text(_dump(ev), encoding="utf-8")
    out.update({"written": True, "exemplars_removed": len(gone), "admissions_changed": n_adm, "evictions_added": len(ch_of)})
    return out


def verify(store: Path, iids: set[str], batch: str) -> dict:
    """写后读回：这些实例不在 exemplars、来路已 revoked、evictions 有本批审计行。返回各项不合格的清单。"""
    store = Path(store)
    iids = set(iids)
    ex = {r["instance_id"] for r in _read(store / "exemplars.jsonl")}
    adm = {r["instance_id"]: r.get("provenance") for r in _read(store / "admissions.jsonl")}
    ev = {r["instance_id"] for r in _read(store / "evictions.jsonl") if batch in str(r.get("reason") or "")}
    return {"still_in_exemplars": sorted(iids & ex),
            "not_revoked": sorted(i for i in iids if i in adm and not str(adm[i]).startswith(REVOKED_PREFIX)),
            "no_audit": sorted(iids - ev)}


def restore(store: Path, iids: set[str], backup: Path, batch: str) -> dict:
    """按备份目录（退前的 jsonl）把这些实例的行放回：exemplars 补回行、glyphs 回原 n_confirmed、admissions 回原来路、evictions 删本批审计行。"""
    store, backup = Path(store), Path(backup)
    iids = set(iids)
    cur_ex = _read(store / "exemplars.jsonl")
    have = {r["instance_id"] for r in cur_ex}
    add = [r for r in _read(backup / "exemplars.jsonl") if r["instance_id"] in iids and r["instance_id"] not in have]
    (store / "exemplars.jsonl").write_text(_dump(cur_ex + add), encoding="utf-8")
    old_gl = {(g.get("edition_tag"), g["char"]): g for g in _read(backup / "glyphs.jsonl")}
    gl = _read(store / "glyphs.jsonl")
    touched = {(r.get("edition_tag"), r["char"]) for r in add}
    for g in gl:
        k = (g.get("edition_tag"), g["char"])
        if k in touched and k in old_gl:
            g["n_confirmed"] = old_gl[k]["n_confirmed"]
    (store / "glyphs.jsonl").write_text(_dump(gl), encoding="utf-8")
    old_adm = {a["instance_id"]: a for a in _read(backup / "admissions.jsonl")}
    adm = _read(store / "admissions.jsonl")
    for a in adm:
        if a["instance_id"] in iids and a["instance_id"] in old_adm:
            a["provenance"] = old_adm[a["instance_id"]]["provenance"]
    (store / "admissions.jsonl").write_text(_dump(adm), encoding="utf-8")
    ev = [r for r in _read(store / "evictions.jsonl") if not (r["instance_id"] in iids and batch in str(r.get("reason") or ""))]
    (store / "evictions.jsonl").write_text(_dump(ev), encoding="utf-8")
    return {"exemplars_restored": len(add)}


def _event_id(ev) -> str | None:
    try:
        e = json.loads(ev) if isinstance(ev, str) else (ev or {})
    except ValueError:
        return None
    x = e.get("event")
    return (x.get("id") if isinstance(x, dict) else x) or None


def find_samples(admissions: list[tuple], exemplar_ids: set[str], evicted_ids: set[str], event_ids: set[str]) -> dict:
    """撤了这些事件后，还当样本的刻例：来路是人裁（含 human_stale，不含已 revoked）、来源事件号在 ``event_ids``（含 ``<id>~u`` 同源件）、
    还在 exemplars 里、没被撤例。``admissions`` 是 (instance_id, char, provenance, evidence) 行。纯函数，不连库。
    返回 {"retire": [{iid, char, event}], "already_out": n（来源已撤但样本里已没有／已撤例）, "not_human": n}。"""
    base = {e[:-2] if e.endswith("~u") else e for e in event_ids} | set(event_ids)
    retire, already, not_human = [], 0, 0
    for iid, ch, prov, ev in admissions:
        eid = _event_id(ev)
        if not eid or (eid not in base and (eid[:-2] if eid.endswith("~u") else eid) not in base):
            continue
        if not _is_human(prov):
            not_human += 1
            continue
        if iid not in exemplar_ids or iid in evicted_ids:
            already += 1
            continue
        retire.append({"iid": iid, "char": ch, "event": eid})
    return {"retire": retire, "already_out": already, "not_human": not_human}


def find_samples_in_center(conn, ws: str, event_ids: set[str]) -> dict:
    """连中心库只读：按 ws 前缀（主键）读 glyph_admissions／glyph_exemplars／glyph_evictions，再 ``find_samples``。"""
    adm = conn.execute("SELECT instance_id, char, provenance, evidence FROM glyph_admissions WHERE ws=?", (ws,)).fetchall()
    ex = {r[0] for r in conn.execute("SELECT instance_id FROM glyph_exemplars WHERE ws=?", (ws,)).fetchall()}
    from .glyph_evicted import evicted_now          # 统一判法：撤例之后又有准入（admitted_at ≥ 撤例 at）算在库，不算撤了
    evs = [{"instance_id": i, "at": at, "reason": rs} for i, at, rs in
           conn.execute("SELECT instance_id, at, reason FROM glyph_evictions WHERE ws=?", (ws,)).fetchall()]
    ads = [{"instance_id": r[0], "admitted_at": r[1]} for r in
           conn.execute("SELECT instance_id, admitted_at FROM glyph_admissions WHERE ws=?", (ws,)).fetchall()]
    evicted = evicted_now(evs, ads)
    return find_samples(adm, ex, evicted, event_ids)


def retire_db(conn, iids: set[str], batch: str, *, date: str | None = None, reason_prefix: str = "只退样本",
              now: str | None = None, keep_provenance: bool = False) -> dict:
    """同 ``retire``，但改本机 glyph.db（``guji db push --with-glyph`` 导出会按 glyph.db 重导 store，
    只改 jsonl 推不上去，12-23 实测）。删 exemplars 行、glyphs.n_confirmed 同减、admissions human*→human_revoked_<日期>
    （auto 来路不动）、evictions 加一行审计。实例、图块、人裁事件不碰。要读回再 commit 由调用方定。"""
    date = date or time.strftime("%Y%m%d", time.gmtime())
    now = now or time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    n_ex = n_adm = 0
    missing = []
    for i in sorted(iids):
        rows = conn.execute("SELECT e.glyph_id, g.char FROM exemplars e JOIN glyphs g USING(glyph_id) WHERE e.instance_id=?",
                            (i,)).fetchall()
        if not rows:
            missing.append(i)
            continue
        for gid, ch in rows:
            conn.execute("DELETE FROM exemplars WHERE glyph_id=? AND instance_id=?", (gid, i))
            conn.execute("UPDATE glyphs SET n_confirmed=MAX(0, COALESCE(n_confirmed,0)-1) WHERE glyph_id=?", (gid,))
            conn.execute("INSERT INTO evictions (instance_id, char, reason, at) VALUES (?,?,?,?)",
                         (i, ch, f"{reason_prefix} {batch}", now))
            n_ex += 1
        r = conn.execute("SELECT provenance FROM admissions WHERE instance_id=?", (i,)).fetchone()
        if r and _is_human(r[0]) and not keep_provenance:   # keep_provenance：裁定有效只因图不净退样本（全唐文「刺」），来路不标作废
            conn.execute("UPDATE admissions SET provenance=? WHERE instance_id=?", (f"{REVOKED_PREFIX}{date}", i))
            n_adm += 1
    conn.commit()
    return {"exemplars_removed": n_ex, "admissions_changed": n_adm, "missing_in_exemplars": missing}
