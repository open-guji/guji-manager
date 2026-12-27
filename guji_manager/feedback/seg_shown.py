"""（开关 GUJI_SEG_SHOWN_LAND 12-27 已删，放行一律走 allow 表）原：跳过表里没标 hold 的行一律放行（GM4 按用户卡的答复开）；hold 行（殿本 43 u127「以」有更晚的用户整簇裁定、史記 30 u70「第」两边都有人裁待 SJ 看图）仍拦。缺省关＝行为不变。
切分档票「票字≠票时现字」的旧事件跳过表（GM2 12-23，GM4 要求；见 config/seg_shown_pending.json）。

0.8.110 起 ``web_votes.vote_char`` 对新票不再给字；0.8.110 之前已写进决定表的带字人裁事件（脉经 48:8:13 疾→㗋 等）仍在库里，
收单落字时由这里按（册, u, 字）认出并跳过（不删不改事件），列进说明交用户点卡。
用户答「照落」：把对应行从 ``skip`` 删掉（或整表清空），再把卡号加进 ``allow``——``vote_char`` 对 allow 里的卡不再拦。
这个判断只写在这一处，land-web（vote_char）和 collect（落字前）共用。"""
from __future__ import annotations

import json
import os
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "config" / "seg_shown_pending.json"


def _load(path: Path | None = None) -> dict:
    p = path or FILE
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"skip": [], "allow": []}
    return {"skip": d.get("skip") or [], "allow": d.get("allow") or []}


def allowed_cards(path: Path | None = None) -> set[str]:
    """用户已明确答「照落」的卡号。"""
    return {str(x) for x in _load(path)["allow"]}


def blocked(book: str, u, ch: str, path: Path | None = None) -> str:
    """（册, u, 字）在跳过表里且对应卡没被放行：返回说明，否则空串。"""
    if u is None or not ch:
        return ""
    d = _load(path)
    allow = {str(x) for x in d["allow"]}
    from ..retired_env import reject as _reject_env
    _reject_env("GUJI_SEG_SHOWN_LAND", "把要放行的卡号写进 seg_shown_pending.json 的 allow")
    for r in d["skip"]:
        if str(r.get("book")) == str(book) and r.get("u") == int(u) and r.get("char") == ch and str(r.get("card")) not in allow:
            return f"切分档带字待用户定（卡 {r.get('card')}，事件 {r.get('id')}）"
    return ""
