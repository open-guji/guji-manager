"""中心库：老裁定事件缺 `payload.level` 的，按现行读口回填成显式 level（2026-12-04，用户经 Book／CV0 要，GM2 做）。

用户 12-04 原话：「没写 level 的老用户票照样算人裁：同意。尽快把旧的格式全都更新。」回填后读口（manager `levels.event_level`、
cv `events.event_level`、中心库 `events.level` 虚拟列、Worker `pendinglive.ts`）可去掉「缺 level 按 actor 推」的兜底。

**口径：写进去的 level ＝ 现行 `event_level` 算出的值**，所以回填前后所有读者看到的级别一条都不变：

- 批次覆盖表 `LEVEL_BATCH_OVERRIDES` 命中的（SJ-settle／circle-1127 等）→ ai，先于 actor 规则；
- 其余没写 level 的：actor≠model → human（含 reviewer 是 AI 名、匿名投票人的，现行就算人裁，原样写死）；
  actor=model 的批次在 `HUMAN_MODEL_BATCHES` → human，其余 → ai；
- **订正**：已写了 `payload.level` 却被覆盖表改判 ai 的（SJ-lac／pua-1129、SJ-cmp-1201、SJ-歸一-1127*、SJ-tail-1201 写成 human），
  改写成 ai，原值记 `level_was`；
- 不动：人授意批（`HUMAN_MODEL_BATCHES`，actor=model 判 human；事件闸不许 actor=model 配 level=human，仍由批次表认）、
  改写后仍不合事件模型的（推库闸会拒）、`event_level` 给 None 的（看图结论、文意裁定、模型判断来源、level=machine）、非裁定类（needs_review／cell_review／
  admit_candidate，库里虚拟列算 note），以及已写对的。

改法：`payload` 末尾加 `level`、`level_backfill`（订正的再加 `level_was`）；`actor`、id、ts、字、窗口一字不动，行序不变。
只改 `feedback/events/` 下文件。写库同 `ai_ctx_backfill`：一个文件一次 `import_scans(only_paths=…)`，events 只许 update 恰好这么多行，
带守卫（取 rev 后这个文件有新写入就停）。重跑是空操作。撤回：`--revert` 去掉带 `level_backfill==BASIS` 的项（订正的还原 `level_was`）。

    python -m guji_manager.datastore.level_backfill                    # 演练：各工作区按组、按批的条数（只读）
    python -m guji_manager.datastore.level_backfill --apply            # 实回填（写库要 PROD 令牌，等用户点卡）
    python -m guji_manager.datastore.level_backfill --revert [--apply] # 撤回本入口回填的
"""
from __future__ import annotations

import json
import re
from collections import Counter

from ..feedback.levels import LEVEL_BATCH_OVERRIDES, is_ai_by
from ..feedback.levels import legacy_event_level as event_level
from .human_ctx_backfill import check_import

BASIS = "GM2 2026-12-04 按现行 event_level 回填显式 level（用户 12-04 定，去读口兜底前）"
EVENTS = "feedback/events/"
#: 非裁定类事件：不回填（库里虚拟列给 note）
NOTE_KINDS = frozenset({"needs_review", "cell_review", "admit_candidate"})
#: 本该回填但不动的条数（报数用）
SKIPPED: Counter = Counter()
_ANON = re.compile(r"(anon:)?[0-9a-f]{16}")


def _batch(d: dict) -> str:
    return str(d.get("batch") or "").split("~", 1)[0]


def group(d: dict, lv: str) -> str:
    """报数用的分组（不影响写什么）。"""
    p = d.get("payload") or {}
    if "level" in p:
        return f"订正 {p['level']}→{lv}（覆盖表）"
    b = _batch(d)
    if b.startswith(LEVEL_BATCH_OVERRIDES):
        return "ai·覆盖表"
    if d.get("actor") == "model":
        return "human·人授意批" if lv == "human" else "ai·actor=model"
    r = str(d.get("reviewer") or p.get("by") or "")
    if _ANON.fullmatch(r):
        return "human·匿名投票人"
    if is_ai_by(r):
        return "human·actor=user、reviewer 是 AI 名"
    return "human·actor=user、reviewer 是人或线名" if r else "human·actor=user、无 reviewer"


def classify(d: dict) -> str | None:
    """一条事件 → 要写的 level；不用改返回 None。"""
    from .event_check import is_note_kind
    if is_note_kind(d):
        return None
    lv = event_level(d)
    if lv is None:
        return None
    cur = (d.get("payload") or {}).get("level")
    if cur == lv:
        return None
    if cur is not None and cur not in ("human", "ai"):
        return None
    if d.get("actor") == "model" and lv == "human":
        SKIPPED["人授意批（HUMAN_MODEL_BATCHES），留批次表认"] += 1
        return None          # 人授意批（HUMAN_MODEL_BATCHES）：事件闸不许 actor=model 配 level=human，留批次表认，不改 actor
    from .event_check import check_event
    why = check_event({**d, "payload": {**(d.get("payload") or {}), "level": lv}})   # 按改写后的行校验
    if why:
        SKIPPED[f"改写后不合事件模型：{why[:60]}"] += 1
        return None          # 改写后仍不合事件模型（推库闸会拒）：不动，报数另列
    return lv


def fix_line(line: str, basis: str = BASIS, revert: bool = False) -> tuple[str, str, str] | None:
    """一行事件 json → (改后的行, level, 分组)；不用改返回 None。键序保持，只动 payload 末尾。"""
    if not line.strip():
        return None
    d = json.loads(line)
    p = d.get("payload")
    if not isinstance(p, dict):
        return None
    if revert:
        if p.get("level_backfill") != basis:
            return None
        lv = p.pop("level", None)
        p.pop("level_backfill", None)
        if "level_was" in p:
            p["level"] = p.pop("level_was")
        g = "撤回"
    else:
        lv = classify(d)
        if lv is None:
            return None
        g = group(d, lv)
        if "level" in p:
            p["level_was"] = p.pop("level")
        p["level"], p["level_backfill"] = lv, basis
    d["payload"] = p
    return json.dumps(d, ensure_ascii=False), str(lv), g


def plan_file(path: str, b: bytes, basis: str = BASIS, revert: bool = False) -> tuple[bytes | None, list[dict]]:
    if not (path.startswith(EVENTS) and path.endswith(".jsonl")):
        return None, []
    lines = b.decode("utf-8").split("\n")
    rows = []
    for i, ln in enumerate(lines):
        r = fix_line(ln, basis, revert)
        if r is None:
            continue
        new, lv, g = r
        d = json.loads(new)
        rows.append({"path": path, "id": d["id"], "level": lv, "group": g, "batch": _batch(d)})
        lines[i] = new
    return ("\n".join(lines).encode("utf-8") if rows else None), rows


def _ws_paths(cur, only_ws=None) -> dict[str, list[str]]:
    cur.execute("SELECT DISTINCT ws, src_path FROM events WHERE stream = 'events' ORDER BY ws, src_path")
    out: dict[str, list[str]] = {}
    for ws, p in cur.fetchall():
        if only_ws and ws not in only_ws:
            continue
        if p.startswith(EVENTS) and p.endswith(".jsonl"):
            out.setdefault(ws, []).append(p)
    return out


def main(argv=None) -> None:
    import argparse
    import sys
    import tempfile
    from pathlib import Path

    from .._cv import connect, import_scans, scan_files
    from .._cv import materialize_materialize as materialize
    from ..datastore.sqlsource import SqlSource
    from .ai_ctx_backfill import _file_bytes

    ap = argparse.ArgumentParser(prog="python -m guji_manager.datastore.level_backfill", description=__doc__.splitlines()[0])
    ap.add_argument("--ws", action="append", default=None, help="只回填这些工作区（缺省：全部）")
    ap.add_argument("--revert", action="store_true", help="撤回本入口回填的（按 level_backfill 认）")
    ap.add_argument("--apply", action="store_true", help="实写（不加只演练）")
    ap.add_argument("--check-import", action="store_true", help="演练时也逐文件跑 import_scans 演练核行数（慢）")
    ap.add_argument("--batch-files", type=int, default=1, help="一次导入几个文件（缺省 1；撞库多时调大，如 25）")
    ap.add_argument("--only-path", action="append", default=None,
                    help="只处理这些文件路径（如 feedback/events/xxx.jsonl，可多次；免扫全库）")
    ap.add_argument("--list", metavar="TSV", help="逐条清单写到这个文件")
    args = ap.parse_args(argv)
    conn = connect()
    src = SqlSource(conn)
    hits = _ws_paths(conn.cursor(), set(args.ws) if args.ws else None)
    conn.commit()
    if args.only_path:
        keep = set(args.only_path)
        hits = {ws: [p for p in ps if p in keep] for ws, ps in hits.items()}
        hits = {ws: ps for ws, ps in hits.items() if ps}
    rep = {"apply": args.apply, "revert": args.revert, "basis": BASIS, "workspaces": {}}
    lst = open(args.list, "w", encoding="utf-8") if args.list else None
    if lst:
        lst.write("ws\tpath\tid\tlevel\tgroup\tbatch\n")
    for ws, paths in hits.items():
        w = {"rows": 0, "files": 0, "by_level": Counter(), "by_group": Counter(), "by_batch": Counter(), "imports": []}
        rep["workspaces"][ws] = w
        wsy = None
        step = max(1, args.batch_files)
        for i0 in range(0, len(paths), step):
            rev = src.status()          # 先取 rev 再读这批文件：之后这批里任何文件有新写入，守卫就停
            todo = []                   # [(path, 新字节, 行)]
            for path in paths[i0:i0 + step]:
                b, rebuilt = _file_bytes(src, ws, path)
                new, rows = plan_file(path, b, BASIS, args.revert)
                if new is None and rebuilt:
                    print(f"{ws}：{path} 与登记 sha 对不上（上次写了一半？），先跳过，报出来", file=sys.stderr)
                    w.setdefault("sha_mismatch", []).append(path)
                    continue
                if new is None:
                    continue
                w["rows"] += len(rows)
                w["files"] += 1
                for r in rows:
                    w["by_level"][r["level"]] += 1
                    w["by_group"][r["group"]] += 1
                    w["by_batch"][f"{r['group']}\t{r['batch']}"] += 1
                    if lst:
                        lst.write(f"{ws}\t{path}\t{r['id']}\t{r['level']}\t{r['group']}\t{r['batch']}\n")
                todo.append((path, new, rows))
            if not todo or not (args.apply or args.check_import):
                continue
            if wsy is None:
                with tempfile.TemporaryDirectory() as tmp:
                    materialize(src, ws, tmp, prefixes=("workspace.yaml",), with_images=False)
                    wsy = (Path(tmp) / "workspace.yaml").read_bytes()
            scans = [(path, (lambda b=new: b)) for path, new, _ in todo] + [("workspace.yaml", (lambda b=wsy: b))]
            sc = scan_files(scans, ws)
            sc.ws = ws
            pset = {path for path, _, _ in todo}
            nrows = sum(len(rows) for _, _, rows in todo)

            def guard(cur, ws=ws, rev=rev, pset=pset):
                if cur.conn.changes_per_ws() and rev < cur.conn.changes_cutover():
                    raise SystemExit(f"{ws}：changes 已分表，基线 rev {rev} 早于切换点；先 db sync 再重跑")
                for (pk,) in cur.conn.changes_query(ws, "pk", "rev > %s", [rev]):
                    pk = json.loads(pk) if isinstance(pk, str) else pk
                    if pk and pk[0] in pset:
                        raise SystemExit(f"{ws}：{pk[0]} 在 rev {rev} 之后有新写入；重跑")

            label = f"level_backfill{'-revert' if args.revert else ''}:{ws}@{rev}"
            conn.commit()
            dry = import_scans(conn, [sc], label=label, actor="level_backfill", dry_run=True, source="migrate", guard=guard,
                               only_paths=pset)
            check_import(dry.as_dict(), nrows, len(pset))
            if args.apply:
                conn.commit()
                ir = import_scans(conn, [sc], label=label, actor="level_backfill", dry_run=False, source="migrate",
                                  guard=guard, only_paths=pset)
                d = ir.as_dict()
                w["imports"].append({"paths": sorted(pset), "import_id": d["import_id"], "events": d["per_table"]["events"]["update"]})
        for k in ("by_level", "by_group", "by_batch"):
            w[k] = dict(w[k].most_common())
    if lst:
        lst.close()
    rep["skipped"] = dict(SKIPPED.most_common())
    rep["total"] = sum(w["rows"] for w in rep["workspaces"].values())
    rep["total_by_level"] = dict(sum((Counter(w["by_level"]) for w in rep["workspaces"].values()), Counter()))
    rep["total_by_group"] = dict(sum((Counter(w["by_group"]) for w in rep["workspaces"].values()), Counter()))
    json.dump(rep, sys.stdout, ensure_ascii=False, indent=1, default=str)
    print()


if __name__ == "__main__":
    main()
