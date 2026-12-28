"""AI 级放行事件的 basis 登记表与载荷核值（GM3 12-28，总管定口径；GM4【1717】文意 basis 绕闸）。

旧闸只认 ``basis`` 以 wenyi 开头的事件要带 ref／machine 载荷，basis 写成中文自由文本的整个绕过；载荷也只查键在不在。
这里：① level=ai 的 confirm 事件，basis 必须是 ``config/ai_basis.json`` 登记过的代码，认不出就算「未登记」；
② 登记过的代码按表核必带载荷、核值（单字、非占位、和放行字对得上）；③ ``mode``＝warn 只记录不拦（先回放、通知书线改写法），enforce 才拒写。
自由说明放 ``basis_note``／``note``，不放 ``basis``。人裁、会员票不走这里（调用方已只放 level=ai）。叶子模块，不导入 release_write_guard。"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from functools import lru_cache
from pathlib import Path

CFG = Path(__file__).parent / "config" / "ai_basis.json"
_SRC = re.compile(r"[/\\]|\.(?:tsv|png|jpe?g|md|json|pdf|txt)\b|cmsg_\w+|evt_\w+|GUJI-\d+", re.I)


@lru_cache(maxsize=1)
def table() -> dict:
    return json.loads(CFG.read_text(encoding="utf-8"))


def mode(today: date | None = None) -> str:
    """enforce／warn，只看配置表（不加环境开关）；warn_until 过了自动 enforce（例外默认到期从严）。"""
    t = table()
    m = t.get("mode", "enforce")
    if m == "warn" and t.get("warn_until") and (today or date.today()).isoformat() > t["warn_until"]:
        return "enforce"
    return m


def code_of(basis) -> str | None:
    """basis → 登记表里的代码键（带 * 的是前缀）；认不出 → None。"""
    b = str(basis or "")
    if not b:
        return None
    codes = table()["codes"]
    if b in codes:
        return b
    for k in codes:
        if k.endswith("*") and b.startswith(k[:-1]):
            return k
    return None


def _one(v) -> bool:
    if not isinstance(v, str) or len(v) != 1:
        return False
    o = ord(v)
    return not (v in "〓□▣" or 0xE000 <= o <= 0xF8FF or o >= 0xF0000)


def basis_problem(p: dict) -> str | None:
    """→ 不过的原因（中文）；过 None。只看 level=ai 的 confirm（别的返回 None）。no_cand_ok 与 ai_nochar 类照旧豁免载荷。"""
    if p.get("level") != "ai" or p.get("v") != "confirm":
        return None
    b = p.get("basis")
    code = code_of(b)
    if code is None:
        hint = ""
        bc = p.get("basis_class")
        if bc in table().get("旧自由文本_basis_class映射", {}):
            hint = f"；按 basis_class「{bc}」应写 basis=\"{table()['旧自由文本_basis_class映射'][bc]}\"，说明放 basis_note"
        shown = "（空）" if not b else ("（中文自由文本）" if re.search(r"[\u4e00-\u9fff]", str(b)) else f"「{b}」")
        return f"AI 放行事件的 basis 必须是登记过的类别，认不出{shown}{hint}；自由说明请放 basis_note／note"
    ch, ref = p.get("shape"), p.get("ref")
    mach = p.get("machine") if "machine" in p else p.get("lib1")
    if code in ("wenyi*", "glyph_wenyi") and not p.get("no_cand_ok"):
        if not _one(ref):
            return f"{b} 的 ref（整理本字）要是单个真字，现在是 {ref!r}"
        if not _one(mach) and not _one(p.get("lib1")):
            return f"{b} 的 machine／lib1（机器首选）要是单个真字，现在是 {mach!r}"
    elif code == "ref_same":
        if not (_one(ref) and ref == ch):
            return f"ref_same 要求 ref（{ref!r}）是单字且等于放行字「{ch}」"
    elif code == "machine_same":
        if not (_one(mach) and mach == ch):
            return f"machine_same 要求 machine（{mach!r}）是单字且等于放行字「{ch}」"
    elif code == "align_ref_same":
        if not _one(ref):
            return f"align_ref_same 的 ref 要是单个真字，现在是 {ref!r}"
    elif code in ("book_fixed", "measure", "supplement_wenyi"):
        if not str(p.get("basis_note") or "").strip():
            return f"{b} 要有 basis_note（说明）"
    elif code == "user_rule":
        if not _SRC.search(str(p.get("basis_note") or "")):
            return "user_rule 的 basis_note 要含原话出处（路径／cmsg／evt／GUJI 号）"
    return None


_WARNED = [0]      # 本进程里警告档记了多少条（可读 ai_basis._WARNED[0] 汇总）


def gate(p: dict, *, where: str = "") -> str | None:
    """check_event 里调的入口：warn 档只往 stderr 记一行、返回 None；enforce 档返回原因。"""
    why = basis_problem(p)
    if not why:
        return None
    if mode() == "enforce":
        return why
    _WARNED[0] += 1
    if _WARNED[0] <= 20:                      # 批量写时别刷屏：只打前 20 条，其余只计数
        print(f"⚠️  [ai_basis·警告档，将来会拒写] {where} {why}" + ("（此后只计数，不再逐条打印）" if _WARNED[0] == 20 else ""), file=sys.stderr)
    return None


def supplement_code(basis_class: str) -> str:
    """补依据命令（basis_supplement）写事件时，basis_class → 登记代码（说明文字放 basis_note，不放 basis）。"""
    return table()["补依据_basis_class映射"][basis_class]
