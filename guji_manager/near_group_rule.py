"""形近字组「定稿口径」放行（``basis=near_group_rule``，GM 12-29，来信 #241／#243／#251）。

用途：三史重跑时形近字组内的格按组口径直接放行；本模块只管**现存待审卡**这一侧（写 AI 事件的闸），切分出包侧在 cv。
放行闸一向拒「待审原因 variant_tie」，这里开的例外只认同时满足下列条件的事件，别的照旧退审：

* 书是三史三书之一（书性质表 ``near.group_rule_scope``，行为键 ``near.group_rule_release``）；
* 事件是模型写的（``actor=model``）、依据类别 ``用户定口径``，``basis_note`` 带登记行的出处；
* 事件点名的组与口径版本在登记表 ``tools/dianjiao/ai_hold/形近字组定稿口径.tsv`` 里有一行（表现在是空的＝一条都不放）；
* 该行的规则本模块认得（现只有 ``follow_ref``：照整理本字），放行字、机器首选都在组内（分歧不出组）；
* **卡由闸自己从中心库待审表读**（事件只带卡号 ``card_id``）：卡还开着、格号与 u 对得上，建卡时间（第一版的 ``at``）不早于该行的重跑起始时间
  （用户同意的那句问的是「重跑时组内的格」，没提现有旧卡；旧卡重开也不算）；
* 卡上的待审原因（含 ``pending_reason_also``）和疑问码 ``why`` 只能是组内分歧那几类（白名单）：切字、遮挡、印章、看图起疑、参校字可疑、人跳过一律不过；
  机器首选、整理本字以卡上记的为准；
* 同义异体对（``FORM_FIRST_PAIRS``、登记表 class=same）、本书按刻形记的字对、登记混用字组照拦；
* 这格（按 u）中心库里已有人裁或本人作答的拒；书文现字 ``cur``（写入工具从书文读，键必须带）非空非□且不是放行字的拒。
读卡、查人裁任何一步出错＝拒。「两读皆通」没有可核的标记，闸拦不了：定稿表不许列这类组，加行前送 CV0 签。
叶子模块：不导入 release_write_guard。"""
from __future__ import annotations

import importlib
import json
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
# 白名单（CV0 #251）：只列组内分歧类，名单外一律拒
OK_REASONS = frozenset({"group_abstain", "group_conflict", "group_demoted", "group_ref_dissent", "group_unconfirmed", "hard_pair", "near_form_guard", "variant_tie"})
OK_WHY = frozenset({"none", "group_flow_disagree", "group_flow_abstain", "replace_align", "near_form", "witness3_near_pair"})
CARD_MARKS = ("ref_suspect", "occ", "needs_human")                     # 卡上带这些记号的不过
_CARD_ID = re.compile(r"pi_[0-9a-f]+$")
_NAME = re.compile(r"[0-9A-Za-z_]+$")


def _late(name: str):
    """晚绑定取包内模块：收单、待审那一大团模块静态 import 进来会并进老 import 环。"""
    return importlib.import_module("guji_manager." + name)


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


def _query(sql: str) -> list:
    """读中心库一条（测试里换掉它）。"""
    return _late("char_track")._http_query(sql, [])


def card(ws: str, u: int, card_id: str) -> dict | None:
    """从中心库待审表按卡号读卡 → {first_at, state, vol, cell, u, doc}；没有返回 None。先按 (ws, book, u) 索引找文件，再按 (ws, src_path, item_id) 取全部版本
    （建卡时间看第一版：后来才盖上 u 的旧卡不能当新卡）。"""
    if not (_NAME.match(ws) and _CARD_ID.match(card_id)):
        return None
    hit = [r for r in _query(f"SELECT src_path, item_id, vol FROM pending_items WHERE ws='{ws}' AND book='{ws}' AND u={int(u)}") if r[1] == card_id]
    if not hit:
        return None
    path = str(hit[0][0]).replace("'", "''")
    rows = [json.loads(r[0]) for r in _query(f"SELECT raw FROM pending_items WHERE ws='{ws}' AND src_path='{path}' AND item_id='{card_id}' ORDER BY src_line")]
    if not rows:
        return None
    last = rows[-1]
    return {"first_at": str(rows[0].get("at") or ""), "state": last.get("state"), "vol": str(hit[0][2]), "cell": str(last.get("cell") or ""),
            "u": last.get("u"), "doc": last.get("doc") or {}}


def human_answer(ws: str, vol: str, u: int) -> dict | None:
    """这格在中心库有没有本人作答或 human 级裁定。"""
    A = _late("review.answers")
    hit = A.answered(A.answers_by_u(ws, vol, [u], _query).get(int(u)))
    if hit:
        return hit
    # CV0 #257：ANSWER_KINDS 不含 skip（人跳过）和 char（人直接判字），史記人级 char 61、skip 13 行靠上面看不见：这两类也算本人／人级作答
    return _skip_char_answer(ws, vol, u, A)


def _skip_char_answer(ws: str, vol: str, u: int, A) -> dict | None:
    """这格在中心库有没有人级（level=human 或用户本人账号）的 skip／char 行；有返回最新一行，没有 None。查库出错抛出（调用方当拒）。"""
    if not (_NAME.match(str(ws)) and _NAME.match(str(vol))):
        raise ValueError("ws／册号写法不对")
    bs = ",".join(repr(b) for b in A.book_spellings(vol))
    owners = A._owner_ids()
    best = None
    for r in _query("SELECT u, kind, level, value, ts, submitted_by, consumed FROM text_decision "
                    f"WHERE ws='{ws}' AND book IN ({bs}) AND unit='cell' AND kind IN ('skip','char') AND u={int(u)}"):
        kind, level, value, ts, by = r[1], r[2], r[3], r[4], r[5]
        if level != "human" and by not in owners:
            continue
        row = {"kind": kind, "level": level, "value": value or "", "ts": ts or "", "by_owner": by in owners, "consumed": r[6]}
        if best is None or row["ts"] >= best["ts"]:
            best = row
    return best


def card_problem(c: dict, *, cell: str, vol: str, u: int, since: str) -> str | None:
    """卡本身够不够格走定稿口径。"""
    if c["state"] != "open":
        return f"卡现在是 {c['state']}，不是开着的"
    if c["u"] != u or c["cell"] != cell or c["vol"].lstrip("0") != vol.lstrip("0"):
        return f"卡是 {c['vol']}:{c['cell']}（u={c['u']}），事件是 {vol}:{cell}（u={u}），对不上"
    at = c["first_at"]
    if not _ISO.match(at) or at < since:                              # 时间戳同为 UTC「…Z」格式，按字串比
        return f"这张卡建于 {at or '（没记时间）'}，要在重跑起始时间 {since} 之后：没重跑的旧卡不靠这条口径关"
    d = c["doc"]
    reasons = [d.get("pending_reason"), *(d.get("pending_reason_also") or [])]
    bad = [str(r or "（空）") for r in reasons if r not in OK_REASONS]
    if bad:
        return f"卡上待审原因 {'、'.join(bad)} 不是组内分歧类，留人审"
    bad = sorted({str(w) for w in (d.get("why") or [])} - OK_WHY)
    if bad:
        return f"卡上疑问码 {'、'.join(bad)} 不在定稿口径放开的范围，留人审"
    flag = _late("near_wenyi").hold_flag_of(d)
    if flag and flag != "variant_tie":
        return f"卡上带 {flag} 标记，留人审"
    marks = [k for k in CARD_MARKS if d.get(k)]
    if marks:
        return f"卡上带 {'、'.join(marks)}，留人审"
    return None


def problem(p: dict, *, actor: str | None = None, key: str = "", norm=None, u=None, u_of=None, exempt=None) -> str | None:
    """→ 不过的原因（中文）；过 None。``p``＝事件载荷，``actor``＝事件的 actor，``key``＝``册:页:列:格``。"""
    from .cand_gate import mixed_groups_for, payload_book
    ch = p.get("shape")
    ws = payload_book(p)
    if not ws or not behavior(ws).get("near.group_rule_release"):      # 哪些书：性质表 near.group_rule_scope＋规则表（现只有三史）
        return f"形近字组定稿口径只限三史，这条是「{ws or '没带 ws／book_id'}」"
    if actor != "model":
        return f"定稿口径只给模型写的事件用，这条 actor={actor!r}"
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
    if p.get("hold_flag") not in (None, "", "variant_tie"):
        return f"带 {p['hold_flag']}：这类不在定稿口径放开的范围，留人审"
    if "cur" not in p:
        return "没带书文现字 cur（值可空，键要在）"
    cur = p.get("cur") or ""
    if cur not in ("", "□", ch):
        return f"书文现字「{cur}」与放行字「{ch}」不同，不盖"
    if p.get("basis_class") != BC.USER_RULE or row["src"] not in str(p.get("basis_note") or ""):
        return f"要写 basis_class=「{BC.USER_RULE}」，basis_note 带登记的出处「{row['src']}」"
    vol, _, cell = str(key).partition(":")
    if not isinstance(u, int) or isinstance(u, bool) or not cell:
        return "事件要带 u 和完整格号（册:页:列:格）"
    if u_of is not None:
        try:
            real = u_of(key)
        except Exception as ex:  # noqa: BLE001
            return f"格号 {key} 查不到 u（{type(ex).__name__}）"
        if isinstance(real, int) and not isinstance(real, bool) and real != u:
            return f"事件 u={u} 与格号 {key} 在册账里的 u={real} 不符，疑串格"
    again = canon_release(ch, norm, level="ai", exempt=exempt)
    if again != ch:
        return f"放行字「{ch}」未按本书码位表归一（应为「{again}」）"
    # 异体写法、刻形字对
    C = _late("collect")
    from .near_pairs import form_variant_block, same_class_pairs
    try:
        why = form_variant_block(ch, (machine, cur), same_pairs=same_class_pairs(), norm=norm, ws=ws)
        carved = C.carve_pairs_env(book=C.WENYI_BOOK_NAMES.get(ws), vol=vol).get(ch, set())
    except Exception as ex:  # noqa: BLE001
        return f"异体／刻形字对表读不到（{type(ex).__name__}），不放"
    if why:
        return why
    if machine != ch and machine in carved:
        return f"「{ch}／{machine}」是本书按刻形记的字对，照刻形，不走定稿口径"
    # 卡与人裁：从中心库读，读不到不放
    card_id = str(p.get("card_id") or "")
    try:
        c = card(ws, u, card_id)
        if c is None:
            return f"待审表里没有这张卡（card_id={card_id or '没带'}，u={u}）"
        why = card_problem(c, cell=cell, vol=vol, u=u, since=row["since"])
        if why:
            return why
        d = c["doc"]
        top = (d.get("lib_top") or [None])[0]
        top = top.get("c") if isinstance(top, dict) else (top[0] if isinstance(top, (list, tuple)) else top)
        ref = d.get("ref")
        ref = d.get("refc") or (ref.get("c") if isinstance(ref, dict) else ref)
        if top != machine or ref != ch:
            return f"事件里的机器首选／整理本字与卡上记的（{top!r}／{ref!r}）不一致"
        if human_answer(ws, vol, u):
            return f"这格（u={u}）中心库里已有人裁或本人作答，不盖"
    except Exception as ex:  # noqa: BLE001
        return f"读卡或查人裁出错（{type(ex).__name__}），不放"
    return None
