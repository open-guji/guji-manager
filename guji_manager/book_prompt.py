"""文意提示词里的书名从哪来：cv ≥0.12.53 由书层 ``book_title``／``book_edition`` 自动拼，不用每本书放
``config/groups/book_prompt.json``（用户 12-28）；更早的 cv 只认那个文件，缺了 char_decide 静默跳过所有文意组。"""
from __future__ import annotations

import re

FILE = "config/groups/book_prompt.json"
TITLE_FALLBACK_CV = (0, 12, 53)
#: 号比上面大、却不带自动取书名的版本：v0.12.54 是从 v0.12.51 单切的排除失效名单版（12-29）
WITHOUT_TITLE_FALLBACK = frozenset({(0, 12, 54)})
MISSING = (f"没有 {FILE}，也用不上自动取书名（书层没写 book_title，或钉的 cv 早于 "
           f"{'.'.join(map(str, TITLE_FALLBACK_CV))}）")


def has_title(defaults_text: str) -> bool:
    return bool(re.search(r"^book_title:\s*[^\s#]", defaults_text or "", re.M))


def ok(has_file: bool, defaults_text: str, cv_version) -> bool:
    """这份配置在这个 cv 版本下有没有书名可填。版本不明（没写、写的是提交号）按没有自动取书名算。"""
    m = re.match(r"v?(\d+)\.(\d+)\.(\d+)", str(cv_version or "").strip())
    v = tuple(map(int, m.groups())) if m else None
    return has_file or (has_title(defaults_text) and v is not None and v >= TITLE_FALLBACK_CV and v not in WITHOUT_TITLE_FALLBACK)


def cv_pin(book_yaml_text: str) -> str:
    """册 yaml 钉的 ``cv_version``；没写返回空串。"""
    m = re.search(r"^cv_version:\s*[\"']?([^\s\"'#]+)", book_yaml_text or "", re.M)
    return m.group(1) if m else ""
