"""W2 配方回取与交单前预检（会话①做）。

配方＝产出现行 main 包的那张任务单（任务库 ``result(kind='pack', name=<main 标签>)`` → job.spec）＋包 manifest ``versions``。
预检（设计 4.2）：corpus 总号在钉子账；语料 verify 干净；``--params`` 每个键书层都写了且值同（复用 ``jobs.params_note``）；
manager／cv 下限；不许 ``GUJI_*_DRIFT=warn``、``--no-base-check``、``--allow-*``。不过的写进 ``Recipe.problems``，不交单。
"""
from __future__ import annotations

from .model import Recipe


def for_main(book: str, vol: str) -> Recipe:
    raise NotImplementedError("W2：会话①实现")
