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
    if isinstance(m, str) and (m.startswith(("claude-", "session")) or m in AI_MODELS):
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
            else "json_extract(raw, '$.payload.level') IS NULL AND json_extract(raw, '$.actor') IS NOT 'user'")
    cur.execute("SELECT ws, src_path FROM ctx_ruling WHERE " + cond + " GROUP BY ws, src_path ORDER BY ws, src_path",
                (BASIS,) if revert else ())
    out: dict[str, list[str]] = {}
    for ws, p in cur.fetchall():
        out.setdefault(ws, []).append(p)
    return out


def _file_bytes(src, ws: str, path: str) -> tuple[bytes, bool]:
    """库里一个 rulings 文件的字节 → (字节, 是否和登记 sha 对不上)。只按这个文件取 events 行（不整表读），
    按行号拼回；对不上登记（上次写到一半）时照 events 现状续写，行号不连续就停。"""
    from hashlib import sha256

    from . import materialize as M
    reg = list(M._rows(src, "source_files", ws, ("src_path", "sha256", "n_lines", "final_newline"), src_path=[path]))
    rows = M._rows(src, "ctx_ruling", ws, ("src_path", "src_line", "raw"), src_path=[path])
    lines = {int(r["src_line"]): r["raw"] for r in rows if r["src_path"] == path}
    n = max(lines) + 1 if lines else 0
    if sorted(lines) != list(range(n)):
        raise SystemExit(f"{ws}：{path} 行号不连续，不能按 events 拼回，停下")
    fin = bool(reg[0]["final_newline"]) if reg else True
    b = ("\n".join(lines[i] for i in range(n)) + ("\n" if fin and n else "")).encode("utf-8")
    ok = bool(reg) and sha256(b).hexdigest() == reg[0]["sha256"]
    return b, not ok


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
        w = {"rows": 0, "files": 0, "by_level": Counter(), "by_model": Counter(), "by_batch": Counter(), "imports": []}
        rep["workspaces"][ws] = w
        with tempfile.TemporaryDirectory() as tmp:
            materialize(src, ws, tmp, prefixes=("workspace.yaml",), with_images=False)
            wsy = (Path(tmp) / "workspace.yaml").read_bytes()
        # 一个文件一次写库（12-01 殿本：35MB 的文件一次写到一半 D1 过载，分批不整体回滚，留下 events 改了、登记没跟上的文件）
        for path in paths:
            rev = src.status()
            b, rebuilt = _file_bytes(src, ws, path)
            p = plan_files({path: b}, BASIS, args.revert)
            changed = dict(p["changed"])
            if rebuilt and not changed:
                changed[path] = b          # 上次写了一半：行都改完了，只差登记，照现状重登
            if not changed:
                continue
            w["rows"] += len(p["rows"])
            w["files"] += 1
            for r in p["rows"]:
                w["by_level"][r["level"]] += 1
                w["by_model"][f"{r['level']}\t{r['model']}"] += 1
                w["by_batch"][f"{r['level']}\t{r['batch']}"] += 1
            if args.list:
                w.setdefault("list", []).extend(p["rows"])
            sc = scan_files([(path, (lambda b=changed[path]: b)), ("workspace.yaml", (lambda b=wsy: b))], ws)
            sc.ws = ws

            def guard(cur, ws=ws, rev=rev, path=path):
                # 只看要改的这个文件（全唐文等工作区一直在写别的文件，按整个工作区判会永远过不去）
                if cur.conn.changes_per_ws() and rev < cur.conn.changes_cutover():
                    raise SystemExit(f"{ws}：changes 已分表，基线 rev {rev} 早于切换点；先 db sync 再重跑")
                for (pk,) in cur.conn.changes_query(ws, "pk", "rev > %s", [rev]):
                    pk = json.loads(pk) if isinstance(pk, str) else pk
                    if pk and pk[0] == path:
                        raise SystemExit(f"{ws}：{path} 在 rev {rev} 之后有新写入；重跑")

            label = f"ai_ctx_backfill{'-revert' if args.revert else ''}:{ws}@{rev}"
            conn.commit()
            dry = import_scans(conn, [sc], label=label, actor="ai_ctx_backfill", dry_run=True, source="migrate", guard=guard,
                               only_paths={path})
            check_import(dry.as_dict(), len(p["rows"]), 1)
            if args.apply:
                conn.commit()
                ir = import_scans(conn, [sc], label=label, actor="ai_ctx_backfill", dry_run=False, source="migrate", guard=guard,
                                  only_paths={path})
                d = ir.as_dict()
                w["imports"].append({"path": path, "import_id": d["import_id"], "events": d["per_table"]["ctx_ruling"]["update"],
                                     "rebuilt": rebuilt})
        for k in ("by_level", "by_model", "by_batch"):
            w[k] = dict(w[k].most_common())
    rep["total"] = sum(w["rows"] for w in rep["workspaces"].values())
    rep["total_by_level"] = dict(sum((Counter(w["by_level"]) for w in rep["workspaces"].values()), Counter()))
    json.dump(rep, sys.stdout, ensure_ascii=False, indent=1, default=str)
    print()


if __name__ == "__main__":
    main()
