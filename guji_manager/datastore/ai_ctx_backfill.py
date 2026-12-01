"""中心库：老文意裁定按来源回填 `payload.level=ai／machine`（2026-12-01 CV0 要，接 cv #2461）。

cv #2461 起评测口径（decide-bench 的 `vis_ruling_skip_human`）只读 `level=ai／machine` 的裁定，level 缺失／unknown 当来源不明一律跳。
12-01 之前写的裁定都没 level，本入口按 T1 对账（ai-team domain/GM/GM2/金标人判裁定对账T1-2026-12-01）列的 `payload.model` 与批名定性：

- **ai**：`model` 是 `claude-*`、`session*`、`ZM-wenyi-AI`（大模型会话判的；含「人抽样 0 错」「按人定的码位表两路盲读」这类 AI 判、人只抽检或定规则的）；
- **machine**：`model` 是 `src-text-text_layer／text_blank／text_ref`（新图源文本层逐位套），或没 model 的 `prompt_ver=src-2`（私用码记录）；
- **不动（留 unknown）**：已有 level 的、actor=user 的、人判来路（`HUMAN_CTX_MODELS`／`HUMAN_CTX_BATCHES`）、码表类
  `src-text-code_table／code_conflict`（表是人定的、机器逐格套，CV0 定不当人判，但也认不准是机器）、`UNKNOWN_BATCHES`（依据写「逐格看图」等
  分不清是会话看图还是人看图的批）、以及上面认不出的 model。**宁可留 unknown**：误把人判标成 ai 会让人裁泄漏进评测。

改法：`payload` 里加 `level`、`by`（＝model；src-2 记 `src-2`）、`level_backfill`；`actor`、id、ts、字、窗口一字不动，行序不变。
写库与核对同 `human_ctx_backfill`：按 `only_paths` 差分，events 只许 update 恰好这么多行。重跑是空操作。撤回：去掉带
`level_backfill==BASIS` 的这三项即可（`--revert`）。

    python -m guji_manager.datastore.ai_ctx_backfill                      # 演练：各工作区按类、按 model、按批的条数
    python -m guji_manager.datastore.ai_ctx_backfill --apply              # 实回填（写库要 PROD 令牌）
    python -m guji_manager.datastore.ai_ctx_backfill --revert [--apply]   # 撤回本入口回填的
"""
from __future__ import annotations

import json
from collections import Counter

from .human_ctx_backfill import RULINGS, check_import

BASIS = "GM2 2026-12-01 按 payload.model／批名回填 ai／machine（CV0 要，T1 对账口径）"
#: 依据分不清是会话看图还是人看图的批：留 unknown（全唐文）
UNKNOWN_BATCHES = frozenset({"jian-ref-gap-20261127", "seg-defect-20261127"})
#: 码表类：人定表、机器套，留 unknown
UNKNOWN_MODELS = frozenset({"src-text-code_table", "src-text-code_conflict"})
MACHINE_MODELS = frozenset({"src-text-text_layer", "src-text-text_blank", "src-text-text_ref"})
AI_MODELS = frozenset({"ZM-wenyi-AI"})


def _batch(d: dict) -> str:
    return str(d.get("batch") or "").split("~", 1)[0]


def classify(d: dict) -> tuple[str, str] | None:
    """一条事件 → (level, by)；不回填返回 None。"""
    from ..feedback.glyph_audit import HUMAN_CTX_BATCHES, HUMAN_CTX_MODELS
    p = d.get("payload") or {}
    if d.get("kind") != "ctx_ruling" or "level" in p or d.get("actor") == "user":
        return None
    m = p.get("model")
    b = _batch(d)
    if b in HUMAN_CTX_BATCHES or b in UNKNOWN_BATCHES or str(m or "") in HUMAN_CTX_MODELS or m in UNKNOWN_MODELS:
        return None
    if m in MACHINE_MODELS:
        return "machine", str(m)
    if m is None and p.get("prompt_ver") == "src-2":
        return "machine", "src-2"
    if isinstance(m, str) and (m.startswith("claude-") or m.startswith("session") or m in AI_MODELS):
        return "ai", m
    return None


def fix_line(line: str, basis: str = BASIS, revert: bool = False) -> tuple[str, str] | None:
    """一行事件 json → (改后的行, level)；不用改返回 None。键序保持，只动 payload 末尾三项。"""
    if not line.strip():
        return None
    d = json.loads(line)
    p = d.get("payload") or {}
    if revert:
        if d.get("kind") != "ctx_ruling" or p.get("level_backfill") != basis or p.get("level") not in ("ai", "machine"):
            return None
        lv = p.pop("level")
        p.pop("by", None)
        p.pop("level_backfill", None)
    else:
        c = classify(d)
        if c is None:
            return None
        lv, by = c
        p["level"], p["by"], p["level_backfill"] = lv, by, basis
    d["payload"] = p
    return json.dumps(d, ensure_ascii=False), lv


def plan_files(files: dict[str, bytes], basis: str = BASIS, revert: bool = False) -> dict:
    changed, rows = {}, []
    for path, b in sorted(files.items()):
        if not (path.startswith(RULINGS) and path.endswith(".jsonl")):
            continue
        lines = b.decode("utf-8").split("\n")
        hit = False
        for i, ln in enumerate(lines):
            r = fix_line(ln, basis, revert)
            if r is None:
                continue
            new, lv = r
            d = json.loads(new)
            rows.append({"path": path, "id": d["id"], "level": lv, "model": (d.get("payload") or {}).get("model"),
                         "batch": _batch(d)})
            lines[i] = new
            hit = True
        if hit:
            changed[path] = "\n".join(lines).encode("utf-8")
    return {"changed": changed, "rows": rows}


def _ws_paths(cur, revert: bool) -> dict[str, list[str]]:
    cond = ("json_extract(raw, '$.payload.level_backfill') = %s" if revert
            else "json_extract(raw, '$.payload.level') IS NULL AND actor IS NOT 'user'")
    cur.execute("SELECT ws, src_path FROM events WHERE kind = 'ctx_ruling' AND " + cond + " GROUP BY ws, src_path ORDER BY ws, src_path",
                (BASIS,) if revert else ())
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

    ap = argparse.ArgumentParser(prog="python -m guji_manager.datastore.ai_ctx_backfill", description=__doc__.splitlines()[0])
    ap.add_argument("--ws", action="append", default=None, help="只回填这些工作区（缺省：库里有没 level 裁定的全部）")
    ap.add_argument("--revert", action="store_true", help="撤回本入口回填的（按 level_backfill 认）")
    ap.add_argument("--apply", action="store_true", help="实写（不加只演练）")
    ap.add_argument("--list", action="store_true", help="输出逐条清单")
    args = ap.parse_args(argv)
    conn = connect()
    src = SqlSource(conn)
    hits = _ws_paths(conn.cursor(), args.revert)
    conn.commit()
    if args.ws:
        hits = {w: p for w, p in hits.items() if w in set(args.ws)}
    rep = {"apply": args.apply, "revert": args.revert, "basis": BASIS, "workspaces": {}}
    for ws, paths in hits.items():
        rev = src.status()
        with tempfile.TemporaryDirectory() as tmp:
            materialize(src, ws, tmp, prefixes=("workspace.yaml", *paths), with_images=False)
            root = Path(tmp)
            files = {f.relative_to(root).as_posix(): f.read_bytes() for f in root.rglob("*") if f.is_file()}
        p = plan_files(files, BASIS, args.revert)
        w = {"rev": rev, "rows": len(p["rows"]), "files": len(p["changed"]),
             "by_level": dict(Counter(r["level"] for r in p["rows"])),
             "by_model": dict(Counter(f"{r['level']}\t{r['model']}" for r in p["rows"]).most_common()),
             "by_batch": dict(Counter(f"{r['level']}\t{r['batch']}" for r in p["rows"]).most_common())}
        if args.list:
            w["list"] = p["rows"]
        rep["workspaces"][ws] = w
        if not p["changed"]:
            continue
        sc = scan_files([*((k, (lambda b=v: b)) for k, v in p["changed"].items()),
                         ("workspace.yaml", (lambda b=files["workspace.yaml"]: b))], ws)
        sc.ws = ws
        only = set(p["changed"])

        def guard(cur, ws=ws, rev=rev, only=only):
            # 只看要改的这几个文件（全唐文等工作区一直在写别的文件，按整个工作区判会永远过不去）
            cur.execute("SELECT pk FROM changes WHERE ws = %s AND rev > %s", (ws, rev))
            for (pk,) in cur.fetchall():
                pk = json.loads(pk) if isinstance(pk, str) else pk
                if pk and pk[0] in only:
                    raise SystemExit(f"{ws}：{pk[0]} 在 rev {rev} 之后有新写入；重跑")

        label = f"ai_ctx_backfill{'-revert' if args.revert else ''}:{ws}@{rev}"
        conn.commit()
        dry = import_scans(conn, [sc], label=label, actor="ai_ctx_backfill", dry_run=True, source="migrate", guard=guard, only_paths=only)
        w["import_plan"] = {k: v for k, v in dry.as_dict().items() if k in ("per_table", "rev_from")}
        check_import(dry.as_dict(), len(p["rows"]), len(only))
        if args.apply:
            conn.commit()
            ir = import_scans(conn, [sc], label=label, actor="ai_ctx_backfill", dry_run=False, source="migrate", guard=guard, only_paths=only)
            w["import"] = {k: ir.as_dict()[k] for k in ("import_id", "rev_from", "rev_to", "per_table")}
            if (w["import"].get("rev_to") or 0) <= (w["import"].get("rev_from") or 0):
                raise SystemExit(f"{ws}：写完库里没有新变更，写入没生效")
    rep["total"] = sum(w["rows"] for w in rep["workspaces"].values())
    rep["total_by_level"] = dict(sum((Counter(w["by_level"]) for w in rep["workspaces"].values()), Counter()))
    json.dump(rep, sys.stdout, ensure_ascii=False, indent=1, default=str)
    print()


if __name__ == "__main__":
    main()
