# -*- coding: utf-8 -*-
"""按格补库（GM2 12-23）：给事件号，或「册＋u」，把这几格的人裁事件**不看已消费账**、走和自动入库同一套检查
（`glyphdb_admit`：绑定核对、已撤样本、人裁不被 AI 盖、框重、叠格……）写进本机 glyph.db。

用在：事件被记成已消费但库里没有（旧版的误记）、要对指定格重入（脉经 5 条补记票、殿本漏库 7 条）。
**不改 consumed 账**（只增不删；没有删除行）。0.8.160 起：写前备份本机 glyph.db、写后读回（库里字≠最晚人裁字的报「读回不符」）、首次入库的字拒绝。（台账是追加账，删行推库会被拒）；写的是本机 glyph.db，之后走正常 `guji db push --with-glyph`。
缺省干跑（只报会入几条、挡几条和原因）；`--apply` 才写。需要 `GUJI_WORKSPACE`（册配置、产物、缓存同 route）。

    python3 -m guji_manager.ops.admit_cells --events evt_a,evt_b [--apply]
    python3 -m guji_manager.ops.admit_cells --book 02 --u 12345,12346 [--apply]   # 取该 u 上最晚的一条人裁 confirm
"""
from __future__ import annotations

import argparse
import json
import sys


def pick_events(events, ids=None, book=None, us=None):
    """从事件列表里选：按事件号，或按（册, u）取每个 u 上最晚的 confirm。"""
    out = []
    if ids:
        want = set(ids)
        out = [e for e in events if e.id in want]
    if book and us:
        best = {}
        for e in events:
            if e.kind != "confirm" or str(e.target.book or "").lstrip("0") != str(book).lstrip("0"):
                continue
            a = e.target.anchor
            u = (a or {}).get("u") if isinstance(a, dict) else None
            if u in us and (u not in best or str(e.ts) > str(best[u].ts)):
                best[u] = e
        out += list(best.values())
    seen, res = set(), []
    for e in out:
        if e.id not in seen:
            seen.add(e.id)
            res.append(e)
    return res


def _first_time(pairs, db_path) -> dict[str, str]:
    """{事件号: 字}：事件的字在本机字形库 glyphs 里一例都没有（首次入库）。"""
    from .._cv import GlyphDB, fold_compat, glyph_db_path
    from ..feedback.consumers import _unmojibake
    db = GlyphDB(str(glyph_db_path(db_path)))
    out = {}
    try:
        for e, _d in pairs:
            ch = fold_compat(_unmojibake((e.payload or {}).get("shape") or (e.payload or {}).get("char")))
            if not ch:
                continue
            n = db.conn.execute("SELECT COUNT(*) FROM exemplars x JOIN glyphs g ON g.glyph_id = x.glyph_id WHERE g.char = ?", (ch,)).fetchone()[0]
            if not n:
                out[e.id] = ch
    finally:
        db.close()
    return out


def _backup(db_path) -> str:
    import shutil
    import time
    from .._cv import glyph_db_path
    src = str(glyph_db_path(db_path))
    dst = f"{src}.bak-admit-{time.strftime('%Y%m%dT%H%M%S')}"
    shutil.copy2(src, dst)
    return dst


def run(log, table, ids=None, book=None, us=None, apply=False, db_path=None) -> dict:
    from ..feedback.consumers import glyphdb_admit
    from .._cv import feedback_write_lock

    with feedback_write_lock(log.root):
        evs = pick_events(list(log.iter_all()), ids, book, set(us or []))
        found = {e.id for e in evs}
        pairs = []
        for e in evs:
            for d in table.destinations(e):
                if d.consumer == "glyphdb_admit":
                    pairs.append((e, d))
                    break
        first = _first_time(pairs, db_path)            # 目标字在本库里还没有刻例＝第一次入库，只能用户定：拒
        if first:
            pairs = [(e, d) for e, d in pairs if e.id not in first]
        backup = None
        if apply and pairs:
            backup = _backup(db_path)                  # 写前备份本机 glyph.db
        res = glyphdb_admit(pairs, dry_run=not apply, **({"db_path": db_path} if db_path else {}))
        readback = {}
        if apply and pairs:                            # 写后读回：每格库里的字要等于最晚人裁的字
            from ..feedback.auto_admit import readback_mismatch
            readback = readback_mismatch(pairs, set(), db_path)
        return {"首次字拒绝": first, "备份": backup, "读回不符": readback,"选中事件": len(evs), "有glyphdb_admit去向": len(pairs), "没找到的事件号": sorted(set(ids or []) - found),
                "result": res.to_dict() if hasattr(res, "to_dict") else {"added": res.added, "skipped": res.skipped,
                                                                        "errors": res.errors, "reasons": res.reasons},
                "apply": apply}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--events", default="", help="事件号，逗号分隔")
    ap.add_argument("--book", default="")
    ap.add_argument("--u", default="", help="u，逗号分隔（配 --book）")
    ap.add_argument("--u-file", default="", help="一行一个 u（配 --book；井号开头的行跳过）")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    from .._cv import EventLog, RouteTable, feedback_root
    log = EventLog(feedback_root())
    table = RouteTable.load(log.root / "routes.yaml")
    ids = [x for x in a.events.split(",") if x]
    us = [int(x) for x in a.u.split(",") if x]
    if a.u_file:
        us += [int(l.split()[0]) for l in open(a.u_file, encoding="utf-8") if l.strip() and not l.lstrip().startswith("#")]
    if not ids and not (a.book and us):
        ap.error("要 --events，或 --book 加 --u")
    r = run(log, table, ids, a.book or None, us, a.apply)
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
