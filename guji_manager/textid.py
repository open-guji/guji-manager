"""书 id 硬校验（GM「共同痛点」#2，#1839 之后补全各入口）。

book-text 的书 id 是 10 位小写字母数字（如 ``995ejelvk0``）。**工作区 id**（中心库 ``workspace.yaml`` 的 ``id``，如殿本 ``siku-zongmu``）
和册名（``vol04``、``02``）都不是书 id：混用会把条目写进 ``pending/siku-zongmu/``、发站发到不存在的书、tag 打错书。
各入口收到 ``--text-id``／``text_id`` 一律过 :func:`require_text_id`；不合格直接报错并指出像哪一种。
"""
from __future__ import annotations

import re

TEXT_ID_RE = re.compile(r"[0-9a-z]{10}")
#: 已知的「中心库工作区 id → 书 id」别名（同 land_web.WS_ALIAS 的反向），只用来把报错说得更具体
WS_TO_BOOK = {"siku-zongmu": "96mid1ogzk"}
#: 旧工作区名 → 书 ID（12-18 中心库殿本工作区改名为书 ID；land-web、网站收件、借库名都认它，别各写一份）
WS_ALIAS = dict(WS_TO_BOOK)


def is_text_id(x: object) -> bool:
    return isinstance(x, str) and TEXT_ID_RE.fullmatch(x) is not None


def explain(x: object) -> str:
    s = str(x)
    if s in WS_TO_BOOK:
        return f"{s!r} 是中心库工作区 id，不是书 id（这本书的书 id 是 {WS_TO_BOOK[s]}）"
    if re.fullmatch(r"(vol)?\d{1,3}", s):
        return f"{s!r} 是册名，不是书 id"
    return f"{s!r} 不是 10 位小写字母数字的书 id（如 995ejelvk0）"


def require_text_id(x: object, *, what: str = "书 id") -> str:
    """合格返回原值；否则 ``SystemExit``（CLI 入口）。库函数里想捕获用 :func:`check_text_id`。"""
    try:
        return check_text_id(x, what=what)
    except ValueError as e:
        raise SystemExit(f"✗ {e}") from None


def check_text_id(x: object, *, what: str = "书 id") -> str:
    if not is_text_id(x):
        raise ValueError(f"{what}不合规：{explain(x)}。书 id 与中心库工作区 id、册名不能混用")
    return str(x)
