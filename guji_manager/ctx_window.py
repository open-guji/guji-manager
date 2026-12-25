"""取一格的上下文窗口（文意判字用）。QTW 12-22 发现的真漏洞：夹注格格号带 a／b（086:21:9:4a），按格号取不到上下文，
三票在空上下文下只凭先验投了「已」，被放行（实为「紀」）。规矩：

- 先按 u 找格，不靠格号；给了格号就核「这个 u 的格在书文里的位置」与格号一致（``a``／``b`` 后缀照比，u 与格号对不上＝不送判）。
- 只给格号（没有 u）时按位置精确找；找不到时尾字母（a／b）去掉再找只当退路，且要原字对得上（给了 ``expect``）才用——a、b 是左右两半格，去掉后可能取到另一半。
- 前后字数太少（左右合计 < ``MIN_CTX``）的格不送判。

``mask_us``：这些 u 的邻格按 □ 给（见上）。

``window()`` → (窗口 dict, None) 或 (None, 不送判的原因)。"""
from __future__ import annotations

import re

MIN_CTX = 4          # 左右上下文合计至少这么多字才送判（卷首卷尾、整页缺字都会不够）
_PLACEHOLDER = set("□〓▣")


def _addr(cell: str) -> str:
    """去掉册前缀：``086:21:9:4a`` → ``21:9:4a``；已是三段不动。"""
    p = str(cell).split(":")
    return ":".join(p[-3:]) if len(p) >= 3 else str(cell)


def window(seq: list[dict], *, u=None, cell: str | None = None, width: int = 20, expect: str | None = None,
           min_ctx: int = MIN_CTX, mask_us=None) -> tuple[dict | None, str | None]:
    idx = None
    how = ""
    if u is not None:
        hit = [k for k, x in enumerate(seq) if x.get("u") == u]
        if not hit:
            return None, f"u={u} 在书文里找不到这一格"
        idx, how = hit[0], "u"
        if cell is not None:
            want, got = _addr(cell), str(seq[idx].get("a") or "")
            # 全唐文等书的书文格号不带 a／b 后缀：u 是权威，只核去掉后缀后的位置（页:列:格）一致
            if got and re.sub(r"[ab]$", "", want) != re.sub(r"[ab]$", "", got):
                return None, f"u={u} 在书文里是格 {got}，与格号 {cell} 对不上（疑串格）"
    elif cell is not None:
        want = _addr(cell)
        hit = [k for k, x in enumerate(seq) if str(x.get("a") or "") == want]
        if hit:
            idx, how = hit[0], "格号"
        else:
            base = re.sub(r"[ab]$", "", want)
            alt = [k for k, x in enumerate(seq) if re.sub(r"[ab]$", "", str(x.get("a") or "")) == base]
            if len(alt) == 1 and expect and seq[alt[0]].get("c") == expect:
                idx, how = alt[0], "去尾字母退路（原字对得上）"
            else:
                return None, f"格号 {cell} 在书文里找不到（夹注格 a／b 要按 u 取）"
    else:
        return None, "没给 u 也没给格号"
    mask = frozenset(mask_us or ())          # 换包填进 □、待审卡还开着的邻格：按 □ 给，不把未定的字当上下文（CV0 12-25）
    ch = lambda x: "□" if mask and x.get("u") in mask and x.get("u") != u else x.get("c", "")   # noqa: E731
    left = "".join(ch(x) for x in seq[max(0, idx - width):idx])
    right = "".join(ch(x) for x in seq[idx + 1:idx + width + 1])
    real = lambda s: "".join(ch for ch in s if ch not in _PLACEHOLDER)
    if len(real(left)) + len(real(right)) < min_ctx:
        return None, f"上下文太少（左 {len(real(left))}＋右 {len(real(right))} 字 < {min_ctx}），不送判"
    return {"L": left, "R": right, "cur": seq[idx].get("c", ""), "idx": idx, "how": how}, None
