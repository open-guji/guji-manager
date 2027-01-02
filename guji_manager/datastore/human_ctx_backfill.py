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
