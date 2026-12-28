"""wenyi-batch gate 的理由核（GM3 12-28，GM4【1679】）：两路原始输出的 why 要像真读过该格上下文写的。

只拦不放，不新增表；why 本来就随事件写进 payload.routes[i].why（confirm_payload），这里只在 gate 读两路输出时核：
- 单格：why 里 「」 内的引文，必须有一段（≥4 字，不足 4 字的整句）能在本格上下文（左右各取到的原文，待判字当通配）里找到；
  没有引文、或所有引文都对不上，该格不放（hold=理由核）。
- 整批：同一句 why 在一批里占比过高、或 why 去重后太少（模板批量生成的特征），整批停下。
"""
from __future__ import annotations

import collections
import re

_PUNCT = re.compile(r"[\s，。、；：！？「」『』（）()【】…·,.;:!?\"'—-]")
_QUOTE = re.compile(r"「([^」]+)」")
#: 刻本常见互用的写法，核引文时按同字看（輙輒、爲為、衆眾 …），免得把真引文误当对不上
_NORM = str.maketrans({"輙": "輒", "爲": "為", "衆": "眾", "於": "于", "㑹": "會", "會": "會", "乆": "久", "虚": "虛", "嵗": "歲", "廼": "乃", "皆": "皆"})
MIN_RUN = 4
DUP_FRAC = 0.2       # 同一句 why 占一批多少以上算雷同
DUP_MIN = 5          # 且至少出现这么多次
DISTINCT_MIN = 0.5   # 去重后的 why 数占比低于此（n≥10）也停


def _norm(s: str) -> str:
    return _PUNCT.sub("", s or "").translate(_NORM)


def quote_problem(why: str, left: str, right: str, cand: str = "", ai: str = "") -> str | None:
    """该路 why 的引文能否在本格上下文里找到。返回问题描述；没问题返回 None。"""
    qs = [_norm(q) for q in _QUOTE.findall(why or "")]
    qs = [q for q in qs if q]
    if not qs:
        return "理由里没有「」引文，核不了是否读过本格上下文"
    wild = set(cand or "") | ({ai} if ai else set())
    ctx = _norm(left) + "？" + _norm(right)
    for q in qs:
        n = min(MIN_RUN, len(q))
        for i in range(len(q) - n + 1):
            seg = q[i:i + n]
            if all(ch in wild for ch in seg):      # 全是待判候选字的片段（如只引「已」）不算对得上
                continue
            pat = "".join("." if ch in wild else re.escape(ch) for ch in seg)
            if re.search(pat, ctx):
                return None
    return "理由里的引文（" + "、".join(qs[:2]) + "）在本格上下文里找不到"


def batch_problem(whys: list[str]) -> str | None:
    """整批 why 雷同度。返回非空＝整批停。"""
    ws = [(w or "").strip() for w in whys]
    n = len(ws)
    if n < 10:
        return None
    top, cnt = collections.Counter(ws).most_common(1)[0]
    if cnt >= DUP_MIN and cnt / n >= DUP_FRAC:
        return f"同一句理由出现 {cnt}/{n} 次（「{top[:20]}」）：像模板批量生成，不是逐格读上下文判的"
    if len(set(ws)) / n < DISTINCT_MIN:
        return f"{n} 条理由去重后只有 {len(set(ws))} 条：像模板批量生成"
    return None
