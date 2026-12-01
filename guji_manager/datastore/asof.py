"""本机数据目录的人裁层钉到中心库某个 rev（`guji db asof <rev>`，GM2 2026-12-01，CV0 定）。

起因：A/B 两臂各自 `db pull` 取最新，两臂之间网站进了人裁，两臂读到的人裁不同，差异被当成开关效应
（史記 03 #20145/#20146：A 读 rev 1937954、B 读 1938730，中间 H-web-03 批 4 条 confirm 入库，
其中 3:227:1:11 一格两臂一个走人裁一个不走；`human_chars` 计数 4620→4621，只多 1 是因为另 3 格原来就有人裁）。

做不到整库按 rev 还原：`db pull` 按 `source_files` 登记的现行 sha 整文件核对，库里不存旧版内容。
所以只钉 **events 表**（人裁 events/、裁定 rulings/、看图 vision/ vis_glyph/、文意 wenyi/、字格身份账 uid/ 的逐行事件）：
- rev > N 的行里，N 之后才插入的（`changes` 里该行 N 之后第一条是 insert，或整批导入没有逐行记录）→ 从本机副本删掉；
- N 之前就有、N 之后改过的（第一条是 update，或删了又插回）→ 留现内容，计数报出（库里没有旧版内容）；
- N 之后删掉的行恢复不了，计数报出；
- 其它表（册 yaml、字形库、anchors…）N 之后的变更只计数提示，不钉。
钉过的副本在 `.central-state.json` 记 `as_of`：push／sync 拒绝（防止把剔过行的文件推回去），下次 pull 自动按 --force 整拉还原。
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

#: events 表里这些行按 rev 钉（同 scope.py 判 events 表的目录）
PINNED_TABLE = "events"


def _q(con, sql: str, params: tuple) -> list:
    cur = con.cursor()
    cur.execute(sql, params)
    return cur.fetchall()


def plan(con, ws: str, rev: int) -> dict:
    """查库：N 之后 events 表要剔的行、改过的行、删掉的行，其它表的变更计数。只读。"""
    rows = _q(con, "SELECT src_path, id FROM events WHERE ws = %s AND rev > %s", (ws, int(rev)))
    first: dict[tuple, str] = {}
    deleted = 0
    other: Counter = Counter()
    for tbl, op, pk in _q(con, "SELECT tbl, op, pk FROM changes WHERE ws = %s AND rev > %s ORDER BY rev", (ws, int(rev))):
        if tbl != PINNED_TABLE:
            other[tbl] += 1
            continue
        try:
            k = json.loads(pk) if isinstance(pk, str) else pk
        except ValueError:
            continue
        if not isinstance(k, list):          # 整批导入（{"bulk_rows": n}）：没有逐行记录，按 rev 算插入
            continue
        k = tuple(str(x) for x in k)
        first.setdefault(k, op)
        if op == "delete" and first[k] == "delete":
            deleted += 1
    drop: dict[str, set[str]] = {}
    updated = 0
    for src_path, eid in rows:
        if first.get((str(src_path), str(eid))) in ("update", "delete"):    # N 时就有（之后改过／删了又插回）：留现内容
            updated += 1
            continue
        drop.setdefault(str(src_path), set()).add(str(eid))
    return {"rev": int(rev), "drop": drop, "updated": updated, "deleted_after": deleted, "other_changes": dict(other)}


def apply(data: Path, p: dict) -> dict:
    """按 `plan` 的结果改本机数据目录：剔行（整个文件剔空就删文件），状态记 `as_of`。返回摘要。"""
    from .workcopy import read_state, write_state
    data = Path(data)
    st = read_state(data)
    if st is None:
        raise SystemExit(f"{data} 没拉过库（没有 .central-state.json），先 guji db pull")
    if st.get("as_of") is not None and int(st["as_of"]["rev"]) < p["rev"]:
        raise SystemExit(f"本机副本已钉在 rev {st['as_of']['rev']}，比 {p['rev']} 早，剔掉的行补不回来：先 guji db pull 整拉再钉")
    dropped, files_touched, removed_files, missing = 0, [], [], []
    for rel, ids in sorted(p["drop"].items()):
        f = data / rel
        if not f.is_file():
            missing.append(rel)
            continue
        lines = f.read_text(encoding="utf-8").splitlines(keepends=True)
        keep = []
        for ln in lines:
            s = ln.strip()
            if s:
                try:
                    if str(json.loads(s).get("id")) in ids:
                        dropped += 1
                        continue
                except ValueError:
                    pass
            keep.append(ln)
        if len(keep) == len(lines):
            continue
        if any(x.strip() for x in keep):
            f.write_text("".join(keep), encoding="utf-8")
            files_touched.append(rel)
        else:
            f.unlink()
            removed_files.append(rel)
    out = {"as_of": p["rev"], "state_rev": int(st.get("rev") or 0), "dropped_rows": dropped,
           "files_touched": len(files_touched), "files_removed": len(removed_files),
           "updated_kept": p["updated"], "deleted_after": p["deleted_after"], "other_changes": p["other_changes"]}
    if missing:
        out["missing_files"] = missing[:20]
    prev = (st.get("as_of") or {}).get("paths") or []
    write_state(data, **{k: v for k, v in st.items() if k != "at"},
                as_of={"rev": p["rev"], "paths": sorted(set(prev) | set(files_touched) | set(removed_files)),
                       "dropped_rows": dropped})
    return out


def pin(con, ws_dir: Path, rev: int, *, dry_run: bool = False) -> dict:
    from ..datastore.workcopy import data_dir
    from .._cv import central_marker
    m = central_marker(Path(ws_dir)) or {}
    if not m.get("ws"):
        raise SystemExit(f"{ws_dir} 没有 .central.json，认不出工作区")
    p = plan(con, str(m["ws"]), int(rev))
    if dry_run:
        return {"as_of": p["rev"], "would_drop": sum(len(v) for v in p["drop"].values()),
                "files": len(p["drop"]), "updated_kept": p["updated"], "deleted_after": p["deleted_after"],
                "other_changes": p["other_changes"]}
    return apply(data_dir(Path(ws_dir)), p)
