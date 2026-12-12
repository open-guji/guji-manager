# -*- coding: utf-8 -*-
"""人裁刻例改标／撤重复、**不作废人裁**的入口：`guji glyph-db keep-human`（2026-12-01 CV0 要、GM2 做）。

普通的 `glyph_audit` 改标（relabel）撤人裁刻例时，若这格最后一条人裁定的就是旧字，会往
`stale_verdicts.tsv` 记一笔，把这格此刻以前的人裁全部作废（`_void_or_report`）。这是对的缺省：
刻例被判错，人裁多半也错了。但有一种情形人裁本身没错、只是要换个写法——字形归一（殿本 45 例「别」改
「別」，Sheldon 12-01 定），这时作废会让这一格掉回机器字。撤纯重复（同格同字同图的两份实例，留一份）
也一样，撤掉的那份是人裁来路，作废会连累留下的那份。

这个入口只做这两件事，而且收得很紧：

- 只吃**显式清单**（`--specs` jsonl，一行一个实例），最多 `MAX_LINES` 行，不吃通配、不按条件挑；
- 必须给 `--decided-by`（定的人）和 `--basis`（依据），连同清单 sha 写进每条事件和入库 evidence；
- 改标（relabel）：实例要是人裁来路、新字是一个与旧字不同的汉字，这格最后一条人裁要正是旧字
  （是别的字说明人后来又裁过，不归这里管）。工具先写一条同格的人裁 confirm（照抄最后那条人裁的
  target，含锚，换成新字；`reviewer`＝定的人），再写 `keep_human` 改标事件。消费器
  （`feedback/glyph_audit.py::_keep_human_error`）会再核一遍「最后一条人裁已是新字」，对不上就不做；
  旧切分留档的号（停放号、撤下号）坐标不是现行格，不写 confirm，也不作废；
- 撤重复（evict）：要给 `twin`（留下的那份），消费器核同格、同字、同图块、留下的也是人裁来路；
- 撤库保留字（evict＋`keep_text: true`，不带 twin；审阅页 evict_keep，2026-12-02 史記自检批 1）：只撤这份刻例，
  格里的字不动。要这格最后一条人裁正是这份刻例的字；清单行可带 `old_char` 再核一遍库里的字。

不加 `--apply` 只报告。做完要 `guji db sync -w <工作区>` 推库。事件都进 `<feedback>/events/` 的
一个批次（缺省 `keep-human-<年月日>-<清单 sha 前 8 位>`），整批可查可撤。
"""

from __future__ import annotations

import datetime
import hashlib
import json
from pathlib import Path

MAX_LINES = 200


def _is_han(ch: str) -> bool:
    return isinstance(ch, str) and len(ch) == 1 and ord(ch) >= 0x2E80


def load_specs(path: str | Path) -> tuple[list[dict], str]:
    """读清单 → ([{v, instance_id, char?, twin?, note?}], 清单 sha256)。

    认两种行：
    - 简写：`{"v": "relabel", "instance_id": "v2:vol01:7:6:18", "char": "別"}`、
      `{"v": "evict", "instance_id": "v2:01:11:6:10", "twin": "v2:1:11:6:10"}`；
    - glyph_audit 事件草稿（CV3 交的 `bie_specs`）：`{"kind": "glyph_audit", "key": …, "payload": {"v", "char", "instance_id", "source"}}`。"""
    raw = Path(path).read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    out = []
    for n, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        d = json.loads(line)
        # 清单行自带 level／actor 时不能悄悄被忽略（12-12 待办 #18：原来一律写人裁级、actor=user）
        lv = d.get("level") or (d.get("payload") or {}).get("level")
        if lv not in (None, "", "human"):
            raise ValueError(f"第 {n} 行 level={lv!r}：keep-human 只写人裁级；AI 级的改标／撤库走 `guji glyph-db ai-audit --level ai`")
        if isinstance(d.get("payload"), dict):
            if d.get("kind") not in (None, "glyph_audit"):
                raise ValueError(f"第 {n} 行 kind={d.get('kind')!r}，只认 glyph_audit")
            p = d["payload"]
            d = {"v": p.get("v"), "instance_id": p.get("instance_id") or d.get("key"),
                 "char": p.get("char"), "twin": p.get("twin"), "note": p.get("source"),
                 "keep_text": p.get("keep_text"), "old_char": p.get("char_self")}
        if d.get("v") not in ("relabel", "evict"):
            raise ValueError(f"第 {n} 行 v={d.get('v')!r}，只认 relabel／evict")
        if not d.get("instance_id"):
            raise ValueError(f"第 {n} 行没有 instance_id")
        if any(ch in str(d["instance_id"]) for ch in "*%?"):
            raise ValueError(f"第 {n} 行 instance_id 带通配符，只收显式格号")
        if d.get("keep_text") not in (None, True):
            raise ValueError(f"第 {n} 行 keep_text 只能写 true")
        if d.get("keep_text") and (d["v"] != "evict" or d.get("twin")):
            raise ValueError(f"第 {n} 行 keep_text（撤库保留字）只给不带 twin 的 evict 用")
        out.append({k: d.get(k) for k in ("v", "instance_id", "char", "twin", "note", "keep_text", "old_char")})
    if not out:
        raise ValueError("清单是空的")
    if len(out) > MAX_LINES:
        raise ValueError(f"清单 {len(out)} 行，超过上限 {MAX_LINES}：这个入口只给小批显式清单用，大批要另议")
    ids = [d["instance_id"] for d in out]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise ValueError(f"清单里实例重复：{dup[:5]}")
    return out, sha


def _shape(ev) -> str | None:
    """人裁定的字：confirm 的 `shape`；人判文意裁定（ctx_ruling）的 `char`。"""
    p = ev.payload or {}
    return p.get("char") if ev.kind == "ctx_ruling" else p.get("shape")


def _latest_confirms(keys: set[str]) -> dict:
    """{字位 id: 最后一条人裁事件}：带 shape 的人裁级 confirm（`is_human_shape_event`），加人判的文意裁定（`is_human_ctx_ruling`，2026-12-01）。"""
    from .._cv import EventLog, RulingLog, feedback_root, replay_key
    from ..feedback.glyph_audit import event_key, is_human_ctx_ruling, is_human_shape_event, norm_cell, voided_event_ids
    # 只认人裁级（AI 钉、覆盖表里的 ai 批不算）；册名 vol01／01／1 视同一格（12-04 CV0：u9384 读成 ZM-cmpqc 的「天」）
    want = {norm_cell(k): k for k in keys}
    best: dict = {}
    voided = voided_event_ids()          # 只追加作废行、原事件没删的人裁不算（12-05）
    for ev in EventLog().iter_all_cached():
        if ev.kind != "confirm" or getattr(ev, "id", None) in voided:
            continue
        k = want.get(norm_cell(ev.target.key))
        if k is None or not is_human_shape_event(ev):
            continue
        if k not in best or replay_key(ev) > replay_key(best[k]):
            best[k] = ev
    try:
        rulings = list(RulingLog(feedback_root()).iter_all_cached())
    except Exception:      # noqa: BLE001 —— 没有裁定库：只看 confirm
        rulings = []
    for ev in rulings:
        k = want.get(norm_cell(event_key(ev.target.key)))
        if k is None or not is_human_ctx_ruling(ev) or not _shape(ev):
            continue
        if k not in best or replay_key(ev) > replay_key(best[k]):
            best[k] = ev
    return best


def plan(specs: list[dict], db) -> list[dict]:
    """逐行核，返回 [{…spec, ok, why, old_char, key, how, need_confirm, confirm_from}]。只读。"""
    from ..feedback.glyph_audit import OLD_CUT, _human_ctx_chars, book_aliases, cell_key, event_key, same_cell
    amap = book_aliases()
    # 人判的文意裁定也算人裁（2026-12-01 CV0）：普通 glyph_audit 会把这些格当人裁作废，所以这里也要放它们走 keep-human
    ctx_h = _human_ctx_chars({event_key(s["instance_id"], amap) for s in specs if s.get("instance_id")}, amap)

    def human(prov, iid) -> bool:
        return str(prov) == "human" or (cell_key(iid)[1] != OLD_CUT and event_key(iid, amap) in ctx_h)

    rows = []
    for s in specs:
        r = dict(s, ok=False, why="")
        iid = s["instance_id"]
        a = db.conn.execute("SELECT char, provenance FROM admissions WHERE instance_id=?", (iid,)).fetchone()
        r["how"] = cell_key(iid)[1]
        r["key"] = event_key(iid, amap)          # 事件读出来的样子：册段已换新名（vol01→01）
        if a is None:
            r["why"] = "库里没有这个实例"
        elif s.get("old_char") and s["old_char"] != a[0]:
            r["why"] = f"清单写的旧字 {s['old_char']!r} 和库里的 {a[0]!r} 不一样"
        elif s.get("keep_text") and not human(a[1], iid):
            r["old_char"], r["ok"], r["machine"] = a[0], True, True   # 机器来路：撤了本来就不作废，照撤
        elif not human(a[1], iid):
            r["why"] = f"不是人裁来路（{a[1]}，也没有人判文意裁定），用普通 glyph_audit 就不会作废人裁"
        else:
            r["old_char"] = a[0]
            if s["v"] == "relabel":
                if not _is_han(s.get("char") or ""):
                    r["why"] = f"新字要是一个汉字，拿到 {s.get('char')!r}"
                elif s["char"] == a[0]:
                    r["why"] = "新字与库里的字相同，不用改"
                else:
                    r["ok"] = True
            elif s.get("keep_text"):
                r["ok"] = True                     # 「这格最后一条人裁是这个字」在下面核
            else:
                t = s.get("twin") or ""
                b = db.conn.execute("SELECT char, provenance FROM admissions WHERE instance_id=?", (t,)).fetchone()
                if not t or t == iid or not same_cell(iid, t):
                    r["why"] = f"twin {t!r} 不是同一格的另一份实例"
                elif b is None:
                    r["why"] = f"库里没有 twin {t}"
                elif b[0] != a[0] or not human(b[1], t):
                    r["why"] = f"twin {t} 是 {b[0]}／{b[1]}，不是同字的人裁实例"
                else:
                    r["ok"] = True
        rows.append(r)
    # 撤重复时，同一格的两份不能都撤
    gone = {r["instance_id"] for r in rows if r["ok"] and r["v"] == "evict"}
    for r in rows:
        if r["ok"] and r["v"] == "evict" and r.get("twin") and r["twin"] in gone:
            r["ok"], r["why"] = False, "twin 也在撤的清单里，两份都撤会丢人裁"
    # 改标、撤库保留字：查这格最后一条人裁
    keys = {r["key"] for r in rows if r["ok"] and (r["v"] == "relabel" or r.get("keep_text")) and r["how"] != OLD_CUT}
    last = _latest_confirms(keys) if keys else {}
    for r in rows:
        if not (r["ok"] and r.get("keep_text")) or r["how"] == OLD_CUT or r.get("machine"):
            continue
        ev = last.get(r["key"])
        shape = _shape(ev) if ev else None
        if shape != r["old_char"]:
            r["ok"], r["why"] = False, (f"{r['key']} 最后一条人裁是 {shape!r}，不是库里这份的字 {r['old_char']!r}，"
                                        "「保留字」对不上，要人看")
    for r in rows:
        if not (r["ok"] and r["v"] == "relabel"):
            continue
        r["need_confirm"] = False
        if r["how"] == OLD_CUT:
            continue
        ev = last.get(r["key"])
        shape = _shape(ev) if ev else None
        if ev is None:
            r["ok"], r["why"] = False, f"{r['key']} 没有人裁 confirm，这个入口不管（先查它的人裁从哪来）"
        elif shape == r["char"]:
            pass                                   # 已经是新字（同格另一份实例已写过），不再写
        elif shape != r["old_char"]:
            r["ok"], r["why"] = False, f"{r['key']} 最后一条人裁是 {shape}，既不是旧字 {r['old_char']} 也不是新字，要人看"
        else:
            r["need_confirm"], r["confirm_from"] = True, ev
    # 同一格（bare 与 v2: 两份）只写一条 confirm
    seen = set()
    for r in rows:
        if r.get("need_confirm"):
            k = (r["key"], r["char"])
            if k in seen:
                r["need_confirm"] = False
            seen.add(k)
    return rows


def run(specs_path: str | Path, *, decided_by: str, basis: str, apply: bool = False,
        batch: str | None = None, log=print) -> dict:
    from .._cv import GlyphDB, glyph_db_path
    if not str(decided_by or "").strip() or not str(basis or "").strip():
        raise SystemExit("keep-human 要给 --decided-by（定的人）和 --basis（依据）")
    from ..feedback.levels import is_ai_by
    if is_ai_by(decided_by):
        # 这里写的 confirm 是 level=human 的人裁，不过放行闸；AI 定的改字要走裁定库（GM2 12-03，AI 放行闸核查）
        raise SystemExit(f"keep-human 只收人定的改标／撤库，--decided-by {decided_by!r} 是 AI 名")
    specs, sha = load_specs(specs_path)
    dbp = Path(glyph_db_path())
    db = GlyphDB(str(dbp))
    try:
        rows = plan(specs, db)
    finally:
        db.close()
    batch = batch or f"keep-human-{datetime.date.today():%Y%m%d}-{sha[:8]}"
    bad = [r for r in rows if not r["ok"]]
    rep = {"db": str(dbp), "specs": str(specs_path), "list_sha": sha, "batch": batch, "apply": apply,
           "lines": len(rows), "ok": len(rows) - len(bad),
           "confirms": sum(bool(r.get("need_confirm")) for r in rows),
           "refused": [{"instance_id": r["instance_id"], "why": r["why"]} for r in bad]}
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
    prov = provenance("human", by, "script")     # 定的人是人；经脚本写入
    elog = EventLog()
    seq = elog.latest_seq(batch)
    common = {"basis": basis, "decided_by": by, "list_sha": sha}
    confirms, audits = [], []
    conf_id: dict[tuple, str] = {}
    for r in rows:
        if r.get("need_confirm"):
            src = r["confirm_from"]
            seq += 1
            same = [x["instance_id"] for x in rows if x["v"] == "relabel" and x["key"] == r["key"]]
            tgt = src.target.model_copy(deep=True)
            if src.kind == "ctx_ruling":          # 人判文意裁定的格：照它的格写一条人裁 confirm（步骤记 char_decide）
                tgt = EventTarget(step="char_decide", unit="cell", key=r["key"], book=src.target.book,
                                  anchor=src.target.anchor)
            ev = make_event(batch, seq, "confirm", tgt,
                            {"v": "confirm", "shape": r["char"], "source": "keep_human 改标（人裁不作废）",
                             "from_char": r["old_char"], "supersedes": src.id, "instance_ids": same, **common, **prov},
                            actor="user", reviewer=by)
            confirms.append(ev)
            conf_id[(r["key"], r["char"])] = ev.id
    for r in rows:
        seq += 1
        book = r["key"].split(":")[0] if ":" in r["key"] else None
        tgt = EventTarget(step="glyph_audit", unit="cell", key=r["instance_id"], book=book)
        p = {"v": r["v"], "instance_id": r["instance_id"], "keep_human": True, "char_self": r.get("old_char"),
             "source": r.get("note") or "keep_human", **common}
        if r["v"] == "relabel":
            p["char"] = r["char"]
            if (r["key"], r["char"]) in conf_id:
                p["confirm_event"] = conf_id[(r["key"], r["char"])]
        else:
            p["target"] = r["instance_id"]
            if r.get("keep_text"):
                p["keep_text"] = True
            else:
                p["twin"] = r["twin"]
        audits.append(make_event(batch, seq, "glyph_audit", tgt, p, actor="user", reviewer=by))
    elog.append(confirms + audits)
    res = glyph_audit([(e, None) for e in audits], db_path=str(dbp))
    ok = [e for e in audits if not any(x.startswith(f"{e.id}:") for x in res.errors)]
    elog.mark_consumed("glyph_audit", ok, note=f"keep_human：{by}；{basis}")
    db = GlyphDB(str(dbp))
    try:
        export_store(db, glyph_store_path())
    finally:
        db.close()
    return {"confirm_events": len(confirms), "audit_events": len(audits), "done": res.added,
            "errors": res.errors}


def summary(rep: dict) -> str:
    a = rep.get("applied") or {}
    s = (f"清单 {rep['lines']} 行（sha {rep['list_sha'][:12]}），合格 {rep['ok']}，要写人裁 confirm {rep['confirms']} 条；"
         f"批次 {rep['batch']}")
    if a:
        s += f"；已写 confirm {a['confirm_events']}、改标／撤 {a['done']}／{a['audit_events']}，错 {len(a['errors'])}"
        s += "。接着 guji db sync 推库"
    return s
