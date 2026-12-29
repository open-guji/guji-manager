"""形近字组「定稿口径」放行（``basis=near_group_rule``，GM 12-29，来信 #241／#243）。

用途：三史重跑时形近字组内的格按组口径直接放行；本模块只管**现存待审卡**这一侧（写 AI 事件的闸），切分出包侧在 cv。
放行闸一向拒「待审原因 variant_tie」，这里开的例外只认同时满足下列条件的事件，别的照旧退审：

* 书是三史三书之一（书性质表 ``near.group_rule_scope``，行为键 ``near.group_rule_release``）；
* 事件点名的组与口径版本在登记表 ``tools/dianjiao/ai_hold/形近字组定稿口径.tsv`` 里有一行（表现在是空的＝一条都不放）；
* 该行的规则本模块认得（现只有 ``follow_ref``：照整理本字），放行字在组内，机器首选也在组内（分歧不出组）；
* 依据类别 ``用户定口径``，``basis_note`` 带该行登记的出处（关卡照现有依据规则认它，同义异体对也有效）；
* 只管重跑后新开的卡：载荷 ``card_at``（这张卡的开卡时间）不早于该行登记的重跑起始时间。用户同意的那句问的是「重跑时组内的格」，没提现有旧卡；
* 铁形近对、diff_hold 照拦；登记混用字组（己已巳、日曰…）走自己的文意口径，不从这里放；u 与格号、码位归一照核。
叶子模块：不导入 release_write_guard。"""
from __future__ import annotations

import re
from pathlib import Path

from . import ai_hold_dir as _ahd
from . import basis_class as BC
from .book_policy import behavior
from .codepoint_canon import canon_release

BASIS = "near_group_rule"
RULES = ("follow_ref",)
TABLE = Path(__file__).resolve().parents[1] / "tools" / "dianjiao" / "ai_hold" / "形近字组定稿口径.tsv"
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
STILL_HELD = ("iron_near_pair", "diff_hold")                           # 这两种待审原因／标记照拦，只放开 variant_tie


def rows() -> list[dict]:
    """登记表：组、规则、版本、出处、重跑起始时间（缺一列的行不算）。读法同别的运行时名单（缺省取 manager dev 最新版）；读不到＝空。"""
    try:
        text = _ahd.read_text(TABLE)
    except (OSError, _ahd.TablesUnavailable):
        return []
    out = []
    for ln in text.splitlines():
        c = [x.strip() for x in ln.split("\t")]
        if ln.startswith("#") or len(c) < 5 or not all(c[:5]):
            continue
        out.append({"group": frozenset(c[0]), "rule": c[1], "ver": c[2], "src": c[3], "since": c[4]})
    return out


def problem(p: dict, *, key: str = "", norm=None, u=None, u_of=None, exempt=None) -> str | None:
    """→ 不过的原因（中文）；过 None。``p``＝事件载荷。"""
    from .cand_gate import mixed_groups_for, payload_book
    ch = p.get("shape")
    ws = payload_book(p)
    if not ws or not behavior(ws).get("near.group_rule_release"):      # 哪些书：性质表 near.group_rule_scope＋规则表（现只有三史）
        return f"形近字组定稿口径只限三史，这条是「{ws or '没带 ws／book_id'}」"
    group, ver = frozenset(str(p.get("group") or "")), str(p.get("rule_ver") or "")
    row = next((r for r in rows() if r["group"] == group and r["ver"] == ver), None)
    if row is None:
        return f"组「{''.join(sorted(group))}」版本「{ver}」不在定稿口径登记表里，照旧退审"
    if row["rule"] not in RULES:
        return f"定稿口径的规则「{row['rule']}」闸还不认得，不放"
    if ch not in group:
        return f"放行字「{ch}」不在定稿组「{''.join(sorted(group))}」里"
    machine = p.get("machine") if "machine" in p else p.get("lib1")
    if not machine or machine not in group:
        return f"机器首选（{machine!r}）要带上且在定稿组内：分歧出了组就不是这条口径管的"
    if p.get("ref") != ch:                                             # follow_ref
        return f"follow_ref：放行字要等于整理本字，现在 ref={p.get('ref')!r}、放行字「{ch}」"
    if any(ch in g and machine != ch and machine in g for g in mixed_groups_for(p)):
        return f"「{ch}／{machine}」是登记混用字组，走混用字组的文意口径"
    flag, reason = str(p.get("hold_flag") or ""), str(p.get("pending_reason") or "")
    if flag.startswith(STILL_HELD) or reason.startswith(STILL_HELD):
        return f"带 {flag or reason}：这类不在定稿口径放开的范围，留人审"
    if p.get("basis_class") != BC.USER_RULE or row["src"] not in str(p.get("basis_note") or ""):
        return f"要写 basis_class=「{BC.USER_RULE}」，basis_note 带登记的出处「{row['src']}」"
    at = str(p.get("card_at") or "")
    if not _ISO.match(at) or at < row["since"]:                          # 时间戳同为 UTC「…Z」格式，按字串比
        return f"这张卡的开卡时间（card_at={at or '没带'}）要在重跑起始时间 {row['since']} 之后：没重跑的旧卡不靠这条口径关"
    if u_of is not None and key and u is not None:
        try:
            real = u_of(key)
        except Exception as ex:  # noqa: BLE001
            return f"格号 {key} 查不到 u（{type(ex).__name__}）"
        if isinstance(real, int) and not isinstance(real, bool) and real != u:
            return f"事件 u={u} 与格号 {key} 在册账里的 u={real} 不符，疑串格"
    again = canon_release(ch, norm, level="ai", exempt=exempt)
    if again != ch:
        return f"放行字「{ch}」未按本书码位表归一（应为「{again}」）"
    return None
