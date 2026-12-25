# -*- coding: utf-8 -*-
"""AI 级字形库审改入口：`guji glyph-db ai-audit --level ai`（2026-12-04 CV0 转总管定、GM2 做）。

`guji glyph-db keep-human` 写的是人裁级（`confirm` level=human、`reviewer`＝定的人），AI 定的改标／撤库不能走它
（`is_ai_by` 名一律拒）。总管 12-04 定：AI 定的走这条——事件记 AI 级（`payload.level=ai`、`actor=model`、
`by`＝AI 名、`channel=script`），**不写人裁 confirm、不作废人裁、不改 book-text**，只动字形库：

- **撤库（evict）**：
  - 机器来路的刻例：照撤（普通撤库本来就不作废人裁）；
  - 人裁来路（含人判文意裁定的格）：只许「撤库保留字」（`keep_text: true`，不带 twin），且这格最后一条人裁定的
    要正是这份刻例的字——字不动、人裁不作废，只是这张刻例图不再当参照（看不清、污损）；不带 `keep_text` 一律拒
    （撤人裁刻例会作废人裁，AI 不能作废人裁）。
- **改标（relabel）**：只许改机器来路的刻例（人裁刻例 AI 不能改），改完仍是机器来路（`provenance=auto`），
  并且**过放行闸** `collect.release_gate`：AI 字 `char`、机器首选＝库里这份刻例现在的字、整理本字＝这格 `align_ref`
  的对位字（本机产物里有就以产物为准，清单 `ref` 与产物不一致整张拒；产物里没有才用清单的 `ref`，报告记
  `ref_src=spec`）、裁定 `ruling`（`conf`、可选 `ab`／`conf_ab`、`ev`／`sources`／`prompt_ver`）。B／A 档放，
  G 档要第二个独立证据（推翻机器首选且整理本无字或同机器首选的，只认看图路），C 档不放。
  旧切分留档的号（停放号、撤下号）对不上现行格的整理本字，不许改标。

收得和 keep-human 一样紧：只吃显式清单（`--specs` jsonl，最多 `MAX_LINES` 行，不吃通配）；必须给 `--decided-by`
（AI 名，`claude-…` 或 `*-AI`）和 `--basis`；有一行不合格整张不做。不加 `--apply` 只报告（dry-run）。
做完 `guji db push -w <工作区> --dry-run` 看一眼再推，推完读回 rev。事件进 `<feedback>/events/` 的一个批次
（缺省 `ai-audit-<年月日>-<清单 sha 前 8 位>`），整批可查可撤。消费器（`feedback/glyph_audit.py::_ai_level_error`）
对 `payload.level=ai` 的事件再核一遍上面各条（含按事件里记的输入重算放行闸），事件不经本入口直写也拦得住。
"""

from __future__ import annotations

import datetime
import hashlib
import json
from pathlib import Path

MAX_LINES = 200
LEVEL = "ai"
ACTOR = "model"
CHANNEL = "script"
RULING_KEYS = ("conf", "ab", "conf_ab", "ev", "evidence", "sources", "search", "prompt_ver")


def _is_han(ch) -> bool:
    return isinstance(ch, str) and len(ch) == 1 and ord(ch) >= 0x2E80


def load_specs(path: str | Path) -> tuple[list[dict], str]:
    """读清单 → ([{v, instance_id, char?, keep_text?, old_char?, ref?, ruling?, note?}], 清单 sha256)。

    认三种行：
    - 简写：`{"v": "evict", "instance_id": "v2:vol02:1:6:13", "keep_text": true, "old_char": "同"}`、
      `{"v": "relabel", "instance_id": "v2:vol17:73:2:10", "char": "錯", "old_char": "鍇", "ref": "錯",
      "ruling": {"conf": "high", "ev": ["vision"]}}`（`conf`／`ev` 等也可平铺在行上）；
    - glyph_audit 事件草稿：`{"kind": "glyph_audit", "key": …, "payload": {"v", "char", "instance_id", …}}`；
    - CV3 `decisions.json` 那种行：`{"id": …, "cur": 旧字, "status": "evict_keep"|"relabel", "char": …}`。
    行里的 `level`／`actor`／`decided_by` 不认（以命令行为准）。"""
    raw = Path(path).read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    text = raw.decode("utf-8")
    try:                                       # 整个文件是一个 JSON 数组（CV3 decisions.json）
        whole = json.loads(text)
        lines = whole if isinstance(whole, list) else None
    except ValueError:
        lines = None
    if lines is None:
        lines = [json.loads(s) for s in text.splitlines() if s.strip()]
    out = []
    for n, d in enumerate(lines, 1):
        if not isinstance(d, dict):
            raise ValueError(f"第 {n} 行不是对象")
        if isinstance(d.get("payload"), dict):
            if d.get("kind") not in (None, "glyph_audit"):
                raise ValueError(f"第 {n} 行 kind={d.get('kind')!r}，只认 glyph_audit")
            p = d["payload"]
            d = dict(p, instance_id=p.get("instance_id") or d.get("key"), note=p.get("source"),
                     old_char=p.get("char_self") or p.get("old_char"))
        elif "status" in d and "id" in d:      # CV3 decisions.json
            st = d.get("status")
            v = {"evict_keep": "evict", "evict": "evict", "relabel": "relabel"}.get(st)
            if v is None:
                raise ValueError(f"第 {n} 行 status={st!r}，只认 evict_keep／evict／relabel")
            d = dict(d, v=v, instance_id=d["id"], old_char=d.get("cur"), note=d.get("basis"),
                     keep_text=True if st == "evict_keep" else d.get("keep_text"))
        if d.get("v") not in ("relabel", "evict"):
            raise ValueError(f"第 {n} 行 v={d.get('v')!r}，只认 relabel／evict")
        if not d.get("instance_id"):
            raise ValueError(f"第 {n} 行没有 instance_id")
        if any(ch in str(d["instance_id"]) for ch in "*%?"):
            raise ValueError(f"第 {n} 行 instance_id 带通配符，只收显式格号")
        if d.get("keep_text") not in (None, True, False):
            raise ValueError(f"第 {n} 行 keep_text 只能写 true")
        if d.get("keep_text") and d["v"] != "evict":
            raise ValueError(f"第 {n} 行 keep_text（撤库保留字）只给 evict 用")
        if d.get("twin"):
            raise ValueError(f"第 {n} 行带 twin：撤重复是人裁级的事，走 keep-human")
        ruling = dict(d.get("ruling") or {})
        for k in RULING_KEYS:
            if k in d and k not in ruling:
                ruling[k] = d[k]
        out.append({"v": d["v"], "instance_id": str(d["instance_id"]), "char": d.get("char"),
                    "keep_text": bool(d.get("keep_text")), "old_char": d.get("old_char"),
                    "ref": d.get("ref"), "ruling": ruling or None, "note": d.get("note")})
    if not out:
        raise ValueError("清单是空的")
    if len(out) > MAX_LINES:
        raise ValueError(f"清单 {len(out)} 行，超过上限 {MAX_LINES}：这个入口只给小批显式清单用，大批要另议")
    ids = [d["instance_id"] for d in out]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise ValueError(f"清单里实例重复：{dup[:5]}")
    return out, sha


def ref_from_products(key: str, store=None) -> str | None:
    """这格 `align_ref` 的整理本对位字：读本机产物（`ProductStore`，册现名、旧名都试）。

    返回字（整理本这格没字给空串），产物里没有这一页／这一格返回 None。"""
    from ..feedback.glyph_audit import book_names
    parts = str(key).split(":")
    if len(parts) != 4:
        return None
    book, page, col, tail = parts
    sub = tail[-1] if tail[-1:] in ("a", "b") else ""
    try:
        pg, cl, sl = int(page), int(col), int(tail[:-1] if sub else tail)
    except ValueError:
        return None
    try:
        from .._cv import ProductStore, page_key
        store = store or ProductStore()
        for name in book_names(book):
            from ..alt_cut import store_align_ref
            ar = store_align_ref(store, name, pg)
            if ar is None:
                continue
            for c in getattr(ar, "chars", None) or []:
                if c.col == cl and c.slot == sl and (getattr(c, "sub", None) or "") == sub:
                    return c.align_char or ""
            return None
    except Exception:          # noqa: BLE001 —— 没有产物／读不了：交给清单的 ref
        return None
    return None


def gate_check(ch: str, machine: str, ref: str, ruling: dict | None, book: str | None) -> tuple[str | None, str]:
    """过放行闸：返回 (不放的原因或 None, 档位)。字组、刻形字对、同字判法与落库端同一份读法。"""
    from ..collect import carve_pairs_env, context_pairs, near_group_mates, release_gate, release_tier
    from ..charnorm import load_norm
    same = load_norm(book).same
    pairs, groups = context_pairs(book), near_group_mates()
    why = release_gate(ch, machine or "", ref or "", ruling, pairs, same, carve_pairs_env(book=book), groups, diff_hold=True, strict=True)      # 字形库改字不是 3a 文意判字，保持 12-03 旧口径
    return why, release_tier(ch, machine or "", ref or "", pairs, same, groups)


def plan(specs: list[dict], db, store=None) -> list[dict]:
    """逐行核，返回 [{…spec, ok, why, key, how, old_char, human, gate?}]。只读。"""
    from ..feedback.glyph_audit import OLD_CUT, _human_ctx_chars, book_aliases, cell_key, event_key
    from .keep_human import _latest_confirms, _shape
    amap = book_aliases()
    ctx_h = _human_ctx_chars({event_key(s["instance_id"], amap) for s in specs}, amap)

    def human(prov, iid) -> bool:
        return str(prov) == "human" or (cell_key(iid)[1] != OLD_CUT and event_key(iid, amap) in ctx_h)

    rows = []
    for s in specs:
        r = dict(s, ok=False, why="")
        iid = s["instance_id"]
        r["how"], r["key"] = cell_key(iid)[1], event_key(iid, amap)
        a = db.conn.execute("SELECT char, provenance FROM admissions WHERE instance_id=?", (iid,)).fetchone()
        fixed = db.conn.execute("SELECT 1 FROM admissions WHERE instance_id=? AND evidence LIKE '%prov_fix%'", (iid,)).fetchone()
        if a is None:
            r["why"] = "库里没有这个实例"
            rows.append(r)
            continue
        r["old_char"], r["provenance"], r["human"] = a[0], a[1], human(a[1], iid)
        if fixed:   # 来路已由 human 改正为 auto 的 AI 批样本（prov_fix，GM2 12-24）：AI 审计先不动，不当人裁，也不被 AI 退掉
            r["why"] = "来路已改正为 AI 批样本（evidence.prov_fix）：AI 审计先不动，要改看图核字后由人定"
            rows.append(r)
            continue
        if s.get("old_char") and s["old_char"] != a[0]:
            r["why"] = f"清单写的旧字 {s['old_char']!r} 和库里的 {a[0]!r} 不一样"
        elif s["v"] == "evict":
            if r["human"] and not s.get("keep_text"):
                r["why"] = "人裁来路的刻例 AI 只能「撤库保留字」（keep_text: true）；普通撤库会作废人裁，AI 不能作废人裁"
            else:
                r["ok"] = True
        else:
            ch = s.get("char")
            if r["human"]:
                r["why"] = f"人裁来路的刻例（{a[1]}）AI 不能改标；要改须人定，走 keep-human"
            elif r["how"] == OLD_CUT:
                r["why"] = "旧切分留档的号对不上现行格的整理本字，不改标（要改先按现格重截）"
            elif not _is_han(ch or ""):
                r["why"] = f"新字要是一个汉字，拿到 {ch!r}"
            elif ch == a[0]:
                r["why"] = "新字与库里的字相同，不用改"
            else:
                pref = ref_from_products(r["key"], store)
                sref = s.get("ref")
                if pref is not None and sref is not None and sref != pref:
                    r["why"] = f"清单写的整理本字 {sref!r} 和产物 align_ref 的 {pref!r} 不一样"
                    rows.append(r)
                    continue
                ref, ref_src = (pref, "align_ref") if pref is not None else (sref or "", "spec" if sref else "none")
                why, tier = gate_check(ch, a[0], ref, s.get("ruling"), r["key"].split(":")[0])
                r["gate"] = {"tier": tier, "machine": a[0], "ref": ref, "ref_src": ref_src,
                             "ruling": s.get("ruling") or {}}
                if why:
                    r["why"] = f"不过放行闸（{tier} 档）：{why}"
                else:
                    r["ok"] = True
        rows.append(r)
    # 人裁来路的撤库保留字：这格最后一条人裁要正是这份刻例的字
    keys = {r["key"] for r in rows if r["ok"] and r["v"] == "evict" and r.get("human") and r["how"] != OLD_CUT}
    last = _latest_confirms(keys) if keys else {}
    for r in rows:
        if not (r["ok"] and r["v"] == "evict" and r.get("human")) or r["how"] == OLD_CUT:
            continue
        ev = last.get(r["key"])
        shape = _shape(ev) if ev else None
        if shape != r["old_char"]:
            r["ok"], r["why"] = False, (f"{r['key']} 最后一条人裁是 {shape!r}，不是库里这份的字 {r['old_char']!r}，"
                                        "「保留字」对不上，要人看")
    return rows


def run(specs_path: str | Path, *, decided_by: str, basis: str, level: str = LEVEL, apply: bool = False,
        batch: str | None = None, store=None, log=print) -> dict:
    from .._cv import GlyphDB, glyph_db_path
    from ..feedback.levels import is_ai_by
    if level != LEVEL:
        raise SystemExit(f"ai-audit 只写 AI 级（--level ai），拿到 {level!r}；人定的改标／撤库走 keep-human")
    if not str(decided_by or "").strip() or not str(basis or "").strip():
        raise SystemExit("ai-audit 要给 --decided-by（AI 名）和 --basis（依据）")
    if not is_ai_by(decided_by):
        raise SystemExit(f"ai-audit 的 --decided-by 要是 AI 名（含 claude 或以 -AI 结尾），拿到 {decided_by!r}；"
                         "人定的走 keep-human")
    specs, sha = load_specs(specs_path)
    dbp = Path(glyph_db_path())
    db = GlyphDB(str(dbp))
    try:
        rows = plan(specs, db, store)
    finally:
        db.close()
    batch = batch or f"ai-audit-{datetime.date.today():%Y%m%d}-{sha[:8]}"
    bad = [r for r in rows if not r["ok"]]
    rep = {"db": str(dbp), "specs": str(specs_path), "list_sha": sha, "batch": batch, "apply": apply,
           "level": LEVEL, "decided_by": decided_by.strip(), "lines": len(rows), "ok": len(rows) - len(bad),
           "rows": [{k: r.get(k) for k in ("instance_id", "v", "old_char", "char", "keep_text", "human", "gate")}
                    for r in rows if r["ok"]],
           "refused": [{"instance_id": r["instance_id"], "why": r["why"]} for r in bad]}
    for r in rows:
        if r["ok"]:
            g = r.get("gate") or {}
            log(f"  ✓ {r['instance_id']} {r['v']} {r.get('old_char')}"
                + (f"→{r['char']}（{g.get('tier')} 档，整理本 {g.get('ref') or '空'}／{g.get('ref_src')}）"
                   if r["v"] == "relabel" else ("（保留字）" if r.get("keep_text") else "")))
    for r in bad:
        log(f"  ✗ {r['instance_id']}：{r['why']}")
    if bad:
        log(f"清单 {len(rows)} 行里 {len(bad)} 行不合格，整张清单不做（改好清单再来）")
        return rep
    if apply:
        rep["applied"] = _apply(rows, batch, sha, decided_by.strip(), basis.strip(), dbp)
    return rep


def _apply(rows: list[dict], batch: str, sha: str, by: str, basis: str, dbp) -> dict:
    from .._cv import EventLog, EventTarget, GlyphDB, export_store, glyph_store_path, make_event
    from ..feedback.glyph_audit import glyph_audit
    from ..feedback.levels import provenance
    prov = provenance(LEVEL, by, CHANNEL)
    elog = EventLog()
    seq = elog.latest_seq(batch)
    evs = []
    for r in rows:
        seq += 1
        book = r["key"].split(":")[0] if ":" in r["key"] else None
        tgt = EventTarget(step="glyph_audit", unit="cell", key=r["instance_id"], book=book)
        p = {"v": r["v"], "instance_id": r["instance_id"], "char_self": r.get("old_char"),
             "source": r.get("note") or "ai_audit", "basis": basis, "decided_by": by, "list_sha": sha, **prov}
        if r["v"] == "relabel":
            p.update(char=r["char"], provenance="auto", gate=r["gate"])
        else:
            p["target"] = r["instance_id"]
            if r.get("keep_text"):
                p["keep_text"] = True
        evs.append(make_event(batch, seq, "glyph_audit", tgt, p, actor=ACTOR))
    elog.append(evs)
    res = glyph_audit([(e, None) for e in evs], db_path=str(dbp))
    ok = [e for e in evs if not any(x.startswith(f"{e.id}:") for x in res.errors)]
    elog.mark_consumed("glyph_audit", ok, note=f"ai_audit：{by}；{basis}")
    db = GlyphDB(str(dbp))
    try:
        export_store(db, glyph_store_path())
    finally:
        db.close()
    return {"audit_events": len(evs), "done": res.added, "errors": res.errors}


def summary(rep: dict) -> str:
    a = rep.get("applied") or {}
    s = f"AI 级清单 {rep['lines']} 行（sha {rep['list_sha'][:12]}），合格 {rep['ok']}；批次 {rep['batch']}"
    if a:
        s += f"；已改标／撤 {a['done']}／{a['audit_events']}，错 {len(a['errors'])}"
        s += "。接着 guji db push --with-glyph --dry-run 看一眼再推（字形库账本缺省不推），推完读回 rev"
    return s
