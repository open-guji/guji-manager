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
