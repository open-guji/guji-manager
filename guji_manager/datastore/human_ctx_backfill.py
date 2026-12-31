"""中心库：把记成模型、其实是人判的文意裁定回填成人裁（2026-12-01 CV0 要、CV3 核查、GM2 做）。

快审页点选（`payload.model="user-quick-page"`）、形近字线人看图核（`"人看图核(形近字线)"`）两类裁定写入时 `actor`
写死了 model。新写的由 `guji ctx-ruling write --human-by`、cv `RulingStore.put(human_by=)` 记对；旧记录用本入口回填：
`kind=ctx_ruling`、`payload.model` 在 ``glyph_audit.HUMAN_CTX_MODELS`` 里或批名在 ``HUMAN_CTX_BATCHES`` 里、还没 `payload.level` 的行改成
`actor="user"`、`reviewer=<人>`、`payload.level="human"`、`payload.by=<人>`、`payload.level_backfill="<依据>"`；
别的字段（id、ts、字、窗口、u）一字不动，文件行序不变。

只动 `feedback/rulings/*.jsonl` 里有这类行的文件，按 ``only_paths`` 差分写库；写库前核：差分只有 events 表的 update、
条数等于要改的行数，文件登记 source_files 只许改这几个文件，别的表一行不动。已回填的（有 `payload.level`）跳过，重跑是空操作。

    python -m guji_manager.datastore.human_ctx_backfill --by sheldon                 # 演练：各工作区条数与逐条清单
    python -m guji_manager.datastore.human_ctx_backfill --by sheldon --apply         # 实回填（写库要 PROD 令牌）
"""
from __future__ import annotations

import json
from collections import Counter

RULINGS = "feedback/rulings/"
BASIS = "GM2 2026-12-01 按 payload.model 回填（CV0 要、CV3 核查）"


def _models():
    from ..feedback.glyph_audit import HUMAN_CTX_MODELS
    return HUMAN_CTX_MODELS


def _batches():
    from ..feedback.glyph_audit import HUMAN_CTX_BATCHES
    return HUMAN_CTX_BATCHES


def _is_target(d: dict) -> bool:
    p = d.get("payload") or {}
    return (d.get("kind") == "ctx_ruling" and not p.get("level")
            and (str(p.get("model") or "") in _models()
                 or str(d.get("batch") or "").split("~", 1)[0] in _batches()))


def fix_line(line: str, by: str, basis: str = BASIS) -> str | None:
    """一行事件 json → 改后的行（不用改返回 None）。键序保持，只改 actor／reviewer、payload 里加三项。"""
    if not line.strip():
        return None
    d = json.loads(line)
    p = d.get("payload") or {}
    if not _is_target(d):
        return None
    d["actor"], d["reviewer"] = "user", by
    p["level"], p["by"], p["level_backfill"] = "human", by, basis
    d["payload"] = p
    return json.dumps(d, ensure_ascii=False)


def plan_files(files: dict[str, bytes], by: str, basis: str = BASIS) -> dict:
    """``files``：{工作区相对路径: 字节}（rulings/*.jsonl）。→ {changed: {路径: 新字节}, rows: [...]}。"""
    changed, rows = {}, []
    for path, b in sorted(files.items()):
        if not (path.startswith(RULINGS) and path.endswith(".jsonl")):
            continue
        text = b.decode("utf-8")
        lines = text.split("\n")
        hit = False
        for i, ln in enumerate(lines):
            new = fix_line(ln, by, basis)
            if new is None:
                continue
            d = json.loads(new)
            rows.append({"path": path, "id": d["id"], "cell": (d.get("target") or {}).get("key"),
                         "char": d["payload"].get("char"), "model": d["payload"].get("model"),
                         "batch": str(d.get("batch") or "").split("~", 1)[0]})
            lines[i] = new
            hit = True
        if hit:
            changed[path] = "\n".join(lines).encode("utf-8")
    return {"changed": changed, "rows": rows}


def check_import(ir: dict, n_rows: int, n_files: int) -> None:
    bad = []
    for tbl, c in (ir.get("per_table") or {}).items():
        ins, upd, dele = c.get("insert", 0), c.get("update", 0), c.get("delete", 0)
        if tbl == "ctx_ruling":           # 12-15 起裁定在 ctx_ruling 表
            if ins or dele or upd != n_rows:
                bad.append(f"{tbl} {c}（应只改 {n_rows} 行）")
        elif tbl == "source_files":
            if ins or dele or upd > n_files:
                bad.append(f"{tbl} {c}")
        elif ins or upd or dele:
            bad.append(f"{tbl} {c}")
    if bad:
        raise SystemExit("差分超出预期，不写：" + "；".join(bad))


def _ws_with_hits(cur) -> dict[str, list[str]]:
    ms, bs = sorted(_models()), sorted(_batches())
    cur.execute("SELECT ws, src_path FROM ctx_ruling WHERE json_extract(raw, '$.payload.level') IS NULL AND ("
                "json_extract(raw, '$.payload.model') IN (" + ", ".join(["%s"] * len(ms)) + ") OR "
                "(CASE WHEN instr(json_extract(raw, '$.batch'), '~') > 0 THEN substr(json_extract(raw, '$.batch'), 1, instr(json_extract(raw, '$.batch'), '~') - 1) ELSE json_extract(raw, '$.batch') END) IN ("
                + ", ".join(["%s"] * len(bs)) + ")) GROUP BY ws, src_path ORDER BY ws, src_path", ms + bs)
    out: dict[str, list[str]] = {}
    for ws, p in cur.fetchall():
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
    from ..feedback.levels import is_ai_by

    ap = argparse.ArgumentParser(prog="python -m guji_manager.datastore.human_ctx_backfill",
                                 description=__doc__.splitlines()[0])
    ap.add_argument("--by", required=True, help="判这些字的人（账号名，如 sheldon）")
    ap.add_argument("--ws", action="append", default=None, help="只回填这些工作区（缺省：库里有这类行的全部）")
    ap.add_argument("--basis", default=BASIS, help="记进 payload.level_backfill 的依据")
    ap.add_argument("--apply", action="store_true", help="实回填（不加只演练）")
    args = ap.parse_args(argv)
    if is_ai_by(args.by):
        raise SystemExit(f"--by 要写人的账号，不能是 AI 名：{args.by!r}")
    conn = connect()
    src = SqlSource(conn)
    hits = _ws_with_hits(conn.cursor())
    conn.commit()
    if args.ws:
        hits = {w: p for w, p in hits.items() if w in set(args.ws)}
    rep = {"by": args.by, "apply": args.apply, "workspaces": {}}
    for ws, paths in hits.items():
        rev = src.status()
        with tempfile.TemporaryDirectory() as tmp:
            materialize(src, ws, tmp, prefixes=("workspace.yaml", *paths), with_images=False)
            root = Path(tmp)
            files = {f.relative_to(root).as_posix(): f.read_bytes() for f in root.rglob("*") if f.is_file()}
        p = plan_files(files, args.by, args.basis)
        w = {"rev": rev, "rows": len(p["rows"]), "files": sorted(p["changed"]),
             "by_model": dict(Counter(r["model"] for r in p["rows"])),
             "by_batch": dict(Counter(r["batch"] for r in p["rows"])), "list": p["rows"]}
        rep["workspaces"][ws] = w
        if not p["changed"]:
            continue
        sc = scan_files([*((k, (lambda b=v: b)) for k, v in p["changed"].items()),
                         ("workspace.yaml", (lambda b=files["workspace.yaml"]: b))], ws)
        sc.ws = ws
        only = set(p["changed"])

        def guard(cur, ws=ws, rev=rev):
            if cur.conn.changes_since(ws, rev):
                raise SystemExit(f"{ws} 在 rev {rev} 之后有新写入；重跑")

        conn.commit()
        dry = import_scans(conn, [sc], label=f"human_ctx_backfill:{ws}@{rev}", actor="human_ctx_backfill",
                           dry_run=True, source="migrate", guard=guard, only_paths=only)
        w["import_plan"] = dry.as_dict()
        check_import(w["import_plan"], len(p["rows"]), len(only))
        if args.apply:
            conn.commit()
            ir = import_scans(conn, [sc], label=f"human_ctx_backfill:{ws}@{rev}", actor="human_ctx_backfill",
                              dry_run=False, source="migrate", guard=guard, only_paths=only)
            w["import"] = {k: ir.as_dict()[k] for k in ("import_id", "rev_from", "rev_to", "per_table")}
            if not _wc_changes_since(src, ws, rev, limit=1):
                raise SystemExit(f"{ws}：写完库里没有新变更，写入没生效")
    rep["total"] = sum(w["rows"] for w in rep["workspaces"].values())
    json.dump(rep, sys.stdout, ensure_ascii=False, indent=1, default=str)
    print()


if __name__ == "__main__":
    main()


def _wc_changes_since(src, ws, rev, limit=None):
    from guji_manager.datastore.workcopy import changes_since  # 分表兼容（见 workcopy.changes_since）
    return changes_since(src, ws, rev, limit=limit)
