"""读者票算不算「已确认＝人裁」的统一判法（CV0 2026-12-23，cv dev 0f4054b3；manager 读口同口径）。

text_decision 里 level=reader、confirmed=1 的网站读者票原来一律当 human。现在：确认人和提交人是**同一个匿名号**、
又不在白名单（用户本人号、U_BIND_ANON_ALLOW）的，不算编辑确认，只当未确认的候选，不放行（中心库实查只有全唐文 47、脉经 12 条，12-19 自确认）。
会员票、由别的号确认的不变。

判法优先用 cv 的 `core.voters.anon_allowed`（新 cv）；旧 cv 没有 core.voters 时用 `feedback.events` 的 `is_owner_anon`／`U_BIND_ANON_ALLOW` 退回同一套算法。
匿名号不写进本文件（公开仓）。要读的列：submitted_by、confirmed_by、batch。"""
from __future__ import annotations

#: SQL 里要多取的列（和 level、confirmed 一起）
COLS = "submitted_by, confirmed_by, batch"


def _owner_anon(by: str) -> bool:
    """本人匿名号（manager 自己的名单，在仓外 owner_ids；前缀互含）——白名单内仍算人裁。"""
    try:
        from .owner_ids import owner_anon_map
        h = by[5:] if by.startswith("anon:") else by
        return any(h and k and (h.startswith(k) or k.startswith(h)) for k in owner_anon_map())
    except Exception:                                                 # noqa: BLE001
        return False


def _allowed(by: str, batch) -> bool:
    if _owner_anon(by):
        return True
    from . import _cv
    try:
        return bool(_cv.anon_allowed(by, batch))
    except (ImportError, AttributeError):
        pass
    try:
        E = _cv.feedback_events_mod                                   # 旧 cv：同一套白名单在 feedback.events
        base = str(batch or "").split("~", 1)[0]
        return bool(E.is_owner_anon(by) or any(by.startswith(x) or base.startswith(x) for x in E.U_BIND_ANON_ALLOW))
    except Exception:                                                 # noqa: BLE001
        return False


def anon_self_confirmed(row: dict) -> bool:
    """匿名读者票由投票人自己确认（confirmed_by 与 submitted_by 是同一个匿名号，前缀互含），且不在白名单。行缺列＝False（保持旧口径）。"""
    by = str(row.get("submitted_by") or row.get("by_") or "")
    if not by.startswith("anon:"):
        return False
    cb = str(row.get("confirmed_by") or "")
    if not cb:
        return False
    a, b = by[5:], (cb[5:] if cb.startswith("anon:") else cb)
    if not (a and b and (a.startswith(b) or b.startswith(a))):
        return False
    return not _allowed(by, row.get("batch"))


def reader_confirmed(row: dict) -> bool:
    """这行是不是「已确认的读者票」且确认有效（level=reader、confirmed 真、不是匿名自确认）。"""
    c = row.get("confirmed")
    return row.get("level") == "reader" and (c is True or c == 1 or c == "1") and not anon_self_confirmed(row)


def human_like(row: dict) -> bool:
    """level=human，或有效确认的读者票。"""
    return row.get("level") == "human" or reader_confirmed(row)
