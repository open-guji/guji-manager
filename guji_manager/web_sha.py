"""页状态戳给网页用的写法（从 review.item_frame 下沉：cell_ref、land_stop 也要用，免得 import 环）。"""
from __future__ import annotations


import hashlib
import re

#: 允许写入卡片／账本的完整页状态戳格式（白名单）：
#: - 标准格式：`<64位小写hex>[@alt(<列号列表>|~<8位hex>)]+<64位小写hex>`
#: - `web_sha` 缩短格式：`<32..64位小写hex>@alt~<8位hex>+<64位小写hex>`
_ALT_PART = r"(?:@alt(?:\d+(?:,\d+)*|~[0-9a-f]{8}))?"
_VALID_PAGE_SHA = re.compile(
    rf"^(?:[0-9a-f]{{64}}{_ALT_PART}|[0-9a-f]{{32,64}}@alt~[0-9a-f]{{8}})\+[0-9a-f]{{64}}$"
)
#: 仅用于只读核对历史残缺票（`op=frame` 缺 char_patch 时写出的 `<前段>+`），绝不用于新写入
_LEGACY_PREFIX_SHA = re.compile(rf"^[0-9a-f]{{64}}{_ALT_PART}\+$")


def is_valid_page_sha(sha: str | None) -> bool:
    """严格白名单：只认格式完整合规的页状态戳（前后两段 64 位 hex 都齐备，或合规 web_sha 缩短形式）。"""
    return isinstance(sha, str) and bool(_VALID_PAGE_SHA.fullmatch(sha))


def web_sha(sha: str | None, limit: int = 137) -> str | None:
    """页状态戳给网页用的写法（cord 页的 `cells_sha` 与条目 `box.cells_sha` 必须同一个函数出，网页按字符串相等判过期）。
    cv 的戳形如 `<sha>@alt6,12+<sha>`，备选列很多时会超过网页的长度限制（137）：这时把「@alt」后的列表换成它的短哈希 `@alt~xxxxxxxx`，
    仍保留「@alt」＝有两套切分的标记。"""
    if not sha or len(sha) <= limit:
        return sha
    head, _, rest = str(sha).partition("@alt")
    cols, plus, tail = rest.partition("+")
    if not rest:
        return sha[:limit]
    mid = f"@alt~{hashlib.sha1(cols.encode()).hexdigest()[:8]}{plus}{tail}"
    return head[:max(32, limit - len(mid))] + mid          # 超出的部分从第一段 sha 的尾巴上让（只求同输入同输出、仍带 @alt）


def valid_page_sha(sha: str | None, limit: int = 137) -> str | None:
    """白名单过滤并转为网页写法：输入与输出都必须符合 `_VALID_PAGE_SHA`，否则返回 None。"""
    if not is_valid_page_sha(sha):
        return None
    out = web_sha(sha, limit=limit)
    return out if is_valid_page_sha(out) else None


def resolve_ledger_page_sha(ps: str | None, page_map: dict[str, set[int]]) -> str | None:
    """在同页 `uid_ledger` 的 `{cells_sha: u集}` 里找票对应的合法戳：
    1) 白名单内的完整戳：只做精确匹配；
    2) 历史残缺戳（`<64hex>[@alt...]+`）：只在同页账里**恰好唯一**匹配一条合规完整戳时返回；
    其余一律返回 None。"""
    if not isinstance(ps, str) or not ps or not page_map:
        return None
    if is_valid_page_sha(ps):
        return ps if ps in page_map else None
    if _LEGACY_PREFIX_SHA.fullmatch(ps):
        hits = [k for k in page_map if is_valid_page_sha(k) and k.startswith(ps)]
        return hits[0] if len(hits) == 1 else None
    return None

