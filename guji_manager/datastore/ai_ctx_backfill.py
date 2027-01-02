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

from .human_ctx_backfill import RULINGS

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
