"""册配置字典 → 页型表（2027-01-02，cv page_layout）。

册 yaml 的页级写法改成 `page_layout` 以后，顶层 `page_kinds` 没有了；直接读 yaml 原文、或读合并后生效字典的地方，
一律经这里取页型表 `{cover|table|roster|juanti|guanxian|juanshou|no_ref|…: [页…], table_cols|roster_cols|banxin_cols: {页: [列…]}}`。
cv 的 `kinds_of_layer` 新旧写法都认（旧写法：顶层 page_kinds、params 里的按页字段；生效字典里编译好的 params 也认）。
cv 太旧没有它时退回原样读顶层 page_kinds。
"""
from __future__ import annotations


def kinds_of(d: dict | None) -> dict:
    if not isinstance(d, dict):
        return {}
    try:
        from . import _cv
        f = _cv.page_kinds_of_layer
    except (AttributeError, ImportError):
        return dict(d.get("page_kinds") or {})
    try:
        return f(d)
    except ValueError:          # 旧写法两处写了不同的值等：照旧只看顶层 page_kinds（cv 读配置时会另报）
        if d.get("page_layout"):
            raise
        return dict(d.get("page_kinds") or {})
