"""页状态戳给网页用的写法（从 review.item_frame 下沉：cell_ref、land_stop 也要用，免得 import 环）。"""
from __future__ import annotations


def web_sha(sha: str | None, limit: int = 137) -> str | None:
    """页状态戳给网页用的写法（cord 页的 `cells_sha` 与条目 `box.cells_sha` 必须同一个函数出，网页按字符串相等判过期）。
    cv 的戳形如 `<sha>@alt6,12+<sha>`，备选列很多时会超过网页的长度限制（137）：这时把「@alt」后的列表换成它的短哈希 `@alt~xxxxxxxx`，
    仍保留「@alt」＝有两套切分的标记。"""
    if not sha or len(sha) <= limit:
        return sha
    import hashlib
    head, _, rest = str(sha).partition("@alt")
    cols, plus, tail = rest.partition("+")
    if not rest:
        return sha[:limit]
    mid = f"@alt~{hashlib.sha1(cols.encode()).hexdigest()[:8]}{plus}{tail}"
    return head[:max(32, limit - len(mid))] + mid          # 超出的部分从第一段 sha 的尾巴上让（只求同输入同输出、仍带 @alt）
