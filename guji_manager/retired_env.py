"""已删环境变量的拦截（GM4 清开关 12-27）：删掉一个绕行口后，要是谁的环境里还设着旧变量，直接报错并说明新用法，
不让它悄悄失效（失效＝闸比他以为的更严，或更糟：他以为放行了其实没放）。不引本包任何模块。"""
from __future__ import annotations

import os
import sys


def reject(name: str, use: str) -> None:
    """``name``（含 GUJI_ 前缀）在环境里设了任何非空值就 SystemExit；``use`` 写新用法。"""
    if os.environ.get(name, "").strip():
        raise SystemExit(f"❌ 环境变量 {name} 已删除，现在设它不起作用，请去掉它。新用法：{use}")


#: 已退役的环境变量：设了任何非空值都算（报错的、或已不再读的）。清单随包带；与 tests/data/env_registry.json 的 retired 一致由测试守着。
RETIRED_ANY = (
    "GUJI_ALLOW_GLYPH_SHRINK",
    "GUJI_ALLOW_STALE_GLYPH_EXPORT",
    "GUJI_ALLOW_WHOLE_BENCH",
    "GUJI_BORROW_ALLOW_EMPTY",
    "GUJI_GUARD_IN_DB",
    "GUJI_LAND_ALLOW_NO_GLYPHDB",
    "GUJI_PIN_GAP_OK",
    "GUJI_SWAP_NONCHAR_HOLD",       # 换包「用户本人答过无字／非字不填」保护 12-28 起固定开启（GM3＋GM4＋GM2）
    "GUJI_V01_ALLOW_NO_GLYPHDB",
    "GUJI_WRITE_WINDOW",          # 固定分钟写库窗口（write_window.py）12-28 删除；写库互斥以写库锁为准
    "GUJI_WRITE_WINDOW_LOG",
    "GUJI_ADMIT_NO_PRODUCTS_OK",
    "GUJI_AI_OVERWRITE",
    "GUJI_INDEX_GATE",
    "GUJI_PREP_PIN_GATE",
    "GUJI_PUSH_REGCHECK",
    "GUJI_UID_SKIP_SHIFT_CHECK",
    "GUJI_EVENTS_SKIP_REPORT",
    "GUJI_OWNER_IDS_LEGACY_OK",
    "GUJI_DECISIONS_STRICT",
    "GUJI_CELLVOTES_ALLOW_HUMAN_FILE",
    "GUJI_COLLECT_NOPACK_SKIP",
    "GUJI_DB_ALLOW_NO_U",
    "GUJI_LAND_STOP_COLLECT",
    "GUJI_REF_GAP_OVERTURN_OK_BOOKS",
    "GUJI_SWAP_USER_ONLY_WHY",
    "GUJI_AI_OVERWRITE_WENYI_BOOKS",
    "GUJI_ALLOW_EVICTED_REPUSH",
    "GUJI_ALLOW_LOST_HUMAN_BOOKS",
    "GUJI_ALLOW_NO_CTX_LM",
    "GUJI_ALLOW_PAGE_DROP",
    "GUJI_ALLOW_PENDING_NO_U",
    "GUJI_ALLOW_REMOTE_EXP",
    "GUJI_ALLOW_REPLAY_MAIN",
    "GUJI_ALLOW_STALE_HUMAN",
    "GUJI_ANCHOR_CHECK_ALLOW",
    "GUJI_AUTO_LAND_HOLD",
    "GUJI_COORD_RELAX",
    "GUJI_DB_FULL_PULL",
    "GUJI_INVALIDATE_ALLOW",
    "GUJI_JOBS_HEAVY_POOL",
    "GUJI_JOBS_REQUIRE_STAMP",
    "GUJI_JOBS_SKIP_ML_CHECK",
    "GUJI_LOCK_SKIP",
    "GUJI_LOCK_WAIVE",
    "GUJI_NO_MERGE_PAGES",
    "GUJI_NO_REF_SEG",
    "GUJI_PAGE_GATE_OFF",
    "GUJI_REF_DIFF",
    "GUJI_REF_DIFF_OFF_BOOKS",
    "GUJI_REF_EMPTY",
    "GUJI_REF_ONLY",
    "GUJI_REF_ONLY_BOOKS",
    "GUJI_REV_ANCHOR_WAIVE",
    "GUJI_SEG_ALLOW_INCOMPLETE",
    "GUJI_SEG_ALLOW_NO_IMAGE",
    "GUJI_SEG_SHOWN_LAND",
    "GUJI_SETTLE_SKIP_FILE",
    "GUJI_SWAP_ADD_WAIVE",
    "GUJI_SWAP_ALLOW_CHAR_DELETE",
    "GUJI_SWAP_ALLOW_EMPTY_CODEPOINTS",
    "GUJI_SWAP_BLANK_OK",
    "GUJI_SWAP_CHANGE_WAIVE",
    "GUJI_SWAP_DELETE_OK",
    "GUJI_SWAP_EXCLUDED_OK",
    "GUJI_SWAP_GATE_UNREAD_OK",
    "GUJI_SWAP_HALF_OK",
    "GUJI_SWAP_HOLD_WAIVE",
    "GUJI_SWAP_HUMAN_WAIVE",
    "GUJI_SWAP_MASS_WAIVE",
    "GUJI_SWAP_MERGE_OK",
    "GUJI_SWAP_NO_AI_HOLD_REASON",
    "GUJI_SWAP_NO_NORM_REASON",
    "GUJI_SWAP_PAGE_WAIVE",
    "GUJI_SWAP_PENDING_EMPTY_OK",
    "GUJI_SWAP_REHOME_WAIVE",
    "GUJI_SWAP_U_LOSS_WAIVE",
    "GUJI_UID_BLANK_GATE",
    "GUJI_UID_SKIP_RETIRED_CHECK",
    "GUJI_UID_SYNC_ALLOW_RETIRE",
    "GUJI_VISION_ONLY_WRITE_OK",
    "GUJI_ZERO_PAGE_WAIVE",
)
#: 安全闸的关闭口：只有设成「关」才算（设成开是合法的，如 GUJI_AI_HOLD_GUARD=on）。
RETIRED_OFF = (
    "GUJI_AUTO_ADMIT_STALE_GUARD",
    "GUJI_RECOMPUTE_SKIP_V01",
    "GUJI_AI_HOLD_GUARD",
    "GUJI_ANCHOR_CHECK",
    "GUJI_BOX_GATE",
    "GUJI_CTX_MODEL_GATE",
    "GUJI_GLYPH_ALT_GATE",
    "GUJI_GLYPH_U_STRICT",
    "GUJI_ITEM_BOX",
    "GUJI_LAND_BLANK_GUARD",
    "GUJI_LAND_VOTE_A_CHECK",
    "GUJI_OLDKEY_GUARD",
    "GUJI_SETTLE_CELL_U_CHECK",
    "GUJI_SRCREV_CHECK",
    "GUJI_SWAP_USER_ONLY",
    "GUJI_U_CELL_GATE",
)
_OFF_VALUES = ("0", "off", "false", "no")
#: 反向写法：设成「开」才算。
RETIRED_ON = ("GUJI_NO_SRCREV_CHECK", "GUJI_NO_BOOK_NORM")
_ON_VALUES = ("1", "true", "yes", "on")


def scan(env=None) -> list[str]:
    """环境里还设着的已退役变量**名**（只返回名字，绝不返回值）；读不出不抛。"""
    try:
        env = os.environ if env is None else env
        hit = [n for n in RETIRED_ANY if str(env.get(n, "")).strip()]
        hit += [n for n in RETIRED_OFF if str(env.get(n, "")).strip().lower() in _OFF_VALUES]
        hit += [n for n in RETIRED_ON if str(env.get(n, "")).strip().lower() in _ON_VALUES]
        if str(env.get("GUJI_LAND_STOP", "")).strip().lower() in _OFF_VALUES:
            hit.append("GUJI_LAND_STOP")
        return sorted(set(hit))
    except Exception:  # noqa: BLE001 —— 启动检查不许影响启动
        return []


def startup_note(say=None) -> list[str]:
    """启动时调一次：有就把名字写 stderr（或 ``say``），返回名字表。出错不影响启动。"""
    hit = scan()
    if hit:
        msg = "⚠ 环境里还设着已退役的变量（这些变量已不起作用或一用就报错；只记名字）：" + "、".join(hit)
        try:
            (say or (lambda m: print(m, file=sys.stderr)))(msg)
        except Exception:  # noqa: BLE001
            pass
    return hit
