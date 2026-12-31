"""中心库字形库：删「悬空范本」行（`glyph_exemplars` 里实例在 `glyph_instances`、`glyph_admissions` 都找不到的行）。

2026-12-01 CV0 派（CV3 查出殿本 75 条 role=seed 悬空范本）。定点入口，只动 `output/glyph_store/exemplars.jsonl`
这一个文件对应的 `glyph_exemplars` 行：不碰实例、入库、撤例、事件和人裁，也不走全量推的 ``--allow-delete``。

做法：从库里还原该工作区的字形库账本（只 jsonl，不取图），找出悬空范本行，从 exemplars.jsonl 去掉这些行，
按 ``only_paths={exemplars.jsonl}`` 差分写库（同 ``feedback.migrate_dedupe``）。写库前核：这次差分在 `glyph_exemplars`
上只有删除（加行号挪动），删除集合正好是要删的行；别的表一行不动。

册号换名：某行实例号的册段换成同册序的其他写法（`vol01`↔`01`↔`001`）后在实例或入库里找得到，就不算悬空，
单列 ``renamed``、不删（11-27 起各书改册名，实例号可能新旧并存）。

``--list``：只删清单里的（CV3 清单 json，元素带 ``instance_id``，可带 ``glyph_char``）；清单里有、但库里不悬空
（实例在、或换名能对上、或库里没这行）的单列出来，不删。不给清单＝删该工作区全部悬空范本（先演练看数）。

    python -m guji_manager.datastore.dangling_exemplars --ws siku-zongmu --list 清单.json          # 演练：列行
    python -m guji_manager.datastore.dangling_exemplars --ws siku-zongmu --list 清单.json --apply  # 实删
"""
from __future__ import annotations

import json
import re
from collections import Counter

GS = "output/glyph_store/"
EXEMPLARS = GS + "exemplars.jsonl"
ADMISSIONS = GS + "admissions.jsonl"
_VOL = re.compile(r"^(v\d+:)(vol)?0*(\d+)(:.*)$")


def vol_variants(instance_id: str) -> list[str]:
    """实例号册段换成同册序的其他写法：`v2:vol01:…` → `v2:01:…`、`v2:001:…`、`v2:1:…`、`v2:vol1:…`（不含自身）。
    册段不是数字（`v2:bxgb:…`）返回空。"""
    m = _VOL.match(instance_id)
    if not m:
        return []
    head, _, n, tail = m.groups()
    n = int(n)
    out = []
    for v in (f"vol{n:02d}", f"{n:02d}", f"{n:03d}", str(n), f"vol{n}"):
        x = f"{head}{v}{tail}"
        if x != instance_id and x not in out:
            out.append(x)
    return out


def _jsonl(b: bytes) -> list[dict]:
    return [json.loads(x) for x in b.decode("utf-8").splitlines() if x.strip()]


def plan(files: dict[str, bytes], wanted: list[dict] | None = None) -> dict:
    """``files``：{工作区相对路径: 字节}（至少 exemplars.jsonl、admissions.jsonl、instances/*.jsonl）。
    返回 {drop: [范本行], renamed: [...], not_dangling: [...], not_found: [...], new_exemplars: bytes}。"""
    if EXEMPLARS not in files:
        raise SystemExit(f"库里没有 {EXEMPLARS}")
    live = set()
    for p, b in files.items():
        if p.startswith(GS + "instances/") and p.endswith(".jsonl"):
            live |= {d["instance_id"] for d in _jsonl(b)}
    admitted = {d["instance_id"] for d in _jsonl(files.get(ADMISSIONS, b""))}
    known = live | admitted
    lines = files[EXEMPLARS].decode("utf-8").splitlines(keepends=True)
    rows = [(i, json.loads(x)) for i, x in enumerate(lines) if x.strip()]
    dangling = [(i, d) for i, d in rows if d["instance_id"] not in known]
    renamed = [{**d, "matches": [v for v in vol_variants(d["instance_id"]) if v in known]}
               for _, d in dangling if any(v in known for v in vol_variants(d["instance_id"]))]
    ren_ids = {d["instance_id"] for d in renamed}
    cand = [(i, d) for i, d in dangling if d["instance_id"] not in ren_ids]
    out = {"exemplar_rows": len(rows), "dangling": len(dangling), "renamed": renamed,
           "not_dangling": [], "not_found": []}
    if wanted is not None:
        by_id: dict[str, list] = {}
        for i, d in rows:
            by_id.setdefault(d["instance_id"], []).append(d)
        want_ids = {w["instance_id"]: w for w in wanted}
        cid = {d["instance_id"] for _, d in cand}
        for iid, w in want_ids.items():
            if iid not in by_id:
                out["not_found"].append(w)
            elif iid in ren_ids:
                pass                                         # 已在 renamed 里
            elif iid not in cid:
                out["not_dangling"].append(w)
        cand = [(i, d) for i, d in cand if d["instance_id"] in want_ids
                and want_ids[d["instance_id"]].get("glyph_char", d["char"]) == d["char"]]
        out["renamed"] = [d for d in renamed if d["instance_id"] in want_ids]
        out["list_rows"] = len(want_ids)
    drop = {i for i, _ in cand}
    out["drop"] = [d for _, d in cand]
    out["new_exemplars"] = "".join(x for i, x in enumerate(lines) if i not in drop).encode("utf-8")
    return out


def summary(p: dict) -> dict:
    drop = p["drop"]
    return {"exemplar_rows": p["exemplar_rows"], "dangling_in_ws": p["dangling"], "list_rows": p.get("list_rows"),
            "drop": len(drop),
            "drop_by_vol_added": dict(Counter(f"{d['instance_id'].split(':')[1]} {str(d.get('added_at'))[:16]}"
                                              for d in drop).most_common()),
            "drop_by_role": dict(Counter(d.get("role") for d in drop)),
            "renamed_not_dropped": p["renamed"], "listed_but_not_dangling": p["not_dangling"],
            "listed_but_not_in_db": p["not_found"]}


def check_import(ir: dict, n_drop: int) -> None:
    """差分只许是 glyph_exemplars 的删（加行号挪动）、删的条数等于要删的行数；文件登记 source_files 只许改 exemplars.jsonl
    那一行；别的表一行不动。"""
    bad = []
    for tbl, c in (ir.get("per_table") or {}).items():
        ins, upd, dele = c.get("insert", 0), c.get("update", 0), c.get("delete", 0)
        if tbl == "glyph_exemplars":
            if ins or upd or dele != n_drop:
                bad.append(f"{tbl} {c}")
        elif tbl == "source_files":
            if ins or dele or upd > 1:
                bad.append(f"{tbl} {c}")
        elif ins or upd or dele:
            bad.append(f"{tbl} {c}")
    if (ir.get("per_table") or {}).get("glyph_exemplars", {}).get("delete") != n_drop:
        bad.append(f"glyph_exemplars 删 {((ir.get('per_table') or {}).get('glyph_exemplars') or {}).get('delete')} 行，应为 {n_drop}")
    if bad:
        raise SystemExit("差分超出预期，不写：" + "；".join(bad))


def main(argv=None) -> None:
    import argparse
    import sys
    import tempfile
    from pathlib import Path

    from .._cv import connect, import_scans, scan_files
    from .._cv import materialize_materialize as materialize
    from ..datastore.sqlsource import SqlSource

    ap = argparse.ArgumentParser(prog="python -m guji_manager.datastore.dangling_exemplars",
                                 description=__doc__.splitlines()[0])
    ap.add_argument("--ws", required=True, help="工作区 id（殿本 siku-zongmu）")
    ap.add_argument("--list", default=None, help="只删这份清单里的（json 数组，元素带 instance_id）")
    ap.add_argument("--apply", action="store_true", help="实删（不加只演练）")
    ap.add_argument("--show", type=int, default=200, help="演练列出前几行")
    args = ap.parse_args(argv)
    wanted = json.loads(Path(args.list).read_text(encoding="utf-8")) if args.list else None
    conn = connect()
    src = SqlSource(conn)
    ws = args.ws
    rev = src.status()
    with tempfile.TemporaryDirectory() as tmp:
        materialize(src, ws, tmp, prefixes=("workspace.yaml", GS), with_images=False)
        root = Path(tmp)
        files = {f.relative_to(root).as_posix(): f.read_bytes() for f in root.rglob("*")
                 if f.is_file() and (f.name == "workspace.yaml" or f.suffix == ".jsonl")}
    p = plan(files, wanted)
    rep = {"ws": ws, "rev": rev, **summary(p),
           "rows": [{k: d.get(k) for k in ("instance_id", "char", "edition_tag", "role", "added_at")}
                    for d in p["drop"][:args.show]]}
    if p["drop"]:
        sc = scan_files([(EXEMPLARS, (lambda b=p["new_exemplars"]: b)),
                         ("workspace.yaml", (lambda b=files["workspace.yaml"]: b))], ws)
        sc.ws = ws

        def guard(cur, ws=ws, rev=rev):
            if cur.conn.changes_since(ws, rev):
                raise SystemExit(f"{ws} 在 rev {rev} 之后有新写入；重跑")

        conn.commit()
        dry = import_scans(conn, [sc], label=f"dangling_exemplars:{ws}@{rev}", actor="dangling_exemplars",
                           dry_run=True, source="migrate", guard=guard, allow_delete=True, only_paths={EXEMPLARS})
        rep["import_plan"] = dry.as_dict()
        check_import(rep["import_plan"], len(p["drop"]))
        if args.apply:
            conn.commit()
            ir = import_scans(conn, [sc], label=f"dangling_exemplars:{ws}@{rev}", actor="dangling_exemplars",
                              dry_run=False, source="migrate", guard=guard, allow_delete=True, only_paths={EXEMPLARS})
            rep["import"] = ir.as_dict()
            if not _wc_changes_since(src, ws, rev, limit=1):
                raise SystemExit(f"{ws}：写完库里没有新变更，写入没生效")
    rep["applied"] = bool(args.apply and p["drop"])
    json.dump(rep, sys.stdout, ensure_ascii=False, indent=1)
    print()


if __name__ == "__main__":
    main()


def _wc_changes_since(src, ws, rev, limit=None):
    from guji_manager.datastore.workcopy import changes_since  # 分表兼容（见 workcopy.changes_since）
    return changes_since(src, ws, rev, limit=limit)
