# -*- coding: utf-8 -*-
"""书性质表 → 规则表 → 行为（GM3 12-27，计划 P2）。

三层：``config/book_traits.json``（书是什么，事实/声明，每条带出处与日期）→ ``config/book_rules.json``（口径：性质组合→行为，唯一出处）→ 本模块算出的行为。
代码里要知道「这本书怎么处理」一律调 ``behavior(书id)``，不再在代码里写书 id 或另开配置表／环境变量。
只照搬现行口径（等价改写）；env 覆盖口仍在各读口里，由「清理过期开关」线处理。
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

CFG = Path(__file__).parent / "config"
TRAITS_F = CFG / "book_traits.json"
RULES_F = CFG / "book_rules.json"

#: 行为键的缺省值（也是全部合法的行为键）
DEFAULTS: dict = {
    "ref.release_only_same": False,       # 放行只认「放行字＝整理本字」（WYG 名下书）
    "coord.relaxed": False,               # coord 补来的整理本字也可作放行支持
    "ref_diff.off_for_diff_meaning": False,  # 关掉「字不同」档（只对含义不同的字对、现字空/□/已是该字）
    "land.auto_hold": None,               # 标 main 后不自动 land 的原因（None＝不拦）
    "land_stop.covered": False,           # 格号移位书：走第二到第四道（比框）、AI 只落已按页核过册
    "ai.overwrite_wenyi": False,
    "ai.overwrite_exempt_only": True,
    "wenyi.book_name": None,             # cv 混用字组登记表里本书的书名（None＝只用全书通用组）
    "seg.hint_flags": (),                 # seg check 只当提示的旗（书级口径；史記 BLOCK，A22 11-14）
    "swap.keep_text": False,              # 换包「书文有字就不改」（总管 12-22，先只康熙）
    "swap.no_image_ledger": None,         # 页图上线闸不要求书影账的原因（None＝要；旁车照要、重裁页照比摆位）
    "write.lock_doc": None,               # 写库锁文件路径（ai-team 仓内；None＝这本书没有写库锁文件）
    "doctor.datadir_strict": False,       # swap doctor：数据目录有问题报错（False＝只警告）
    "cards.manual_lock": None,            # 有人工写库锁的书：脚本不自动写待审清单，只出计划（原因文字；None＝可自动开卡）
    "ref_diff.enabled": True,            # 「字不同」档（放行字≠整理本字→ref_differs 待审）缺省开（CV0／协调者 12-24 20:10）
    "ref_empty.enabled": False,          # 「整理本空」档缺省关
    "ref_gap.overturn_ok": False,        # ref_gap 里 AI 推翻机器首选不套硬拦（机器首选质量差的书，SJ 12-15）
    "near_wenyi.no_apply": None,          # near-wenyi 不真写的原因（None＝可写）：书层刻形字对没登记、GM3／CV3 没书面确认（12-22）
    "cv.floor_uidsync": None,             # uidsync 单用 cv 的版本下限（"0.11.29"）
    "near.shared_models": None,           # 与同系列另几本各存一份、内容须一致的形近字模型：组名（None＝没有；`guji policy near-share` 按它比）
    "near.group_rule_release": False,     # 形近字组定稿口径放行（只给三史重跑；near_group_rule 闸读）
    "near.single_form": "",               # 用户看过图、确认本书只有一种写法的字（一串字）：照整理本写，不因登记了异体留空（`single_form_ok` 判一格）
    "lib_backfill.fold_chars": "",        # 参校字进刻例收紧时跳过的书层归一字对的两形（如 巿市）；空＝不跳
    "cv.floor_rerun": None,               # 局部重算（rerun／ab 单）cv 版本下限（"v0.12.21"）
    "seg_selfcheck.clip_edge_ink": None,  # 出单切坏自检：同字矮一截还要列端边线压墨≥它（None＝书没登记，调用方退回殿本口径）
    "col_leak.wide_window_skip": False,   # 超宽窗只读提示整册不报（列本来宽窄不齐的书）
    "seg_selfcheck.frame": None,          # 出单切坏自检：查不查带框（None＝没登记）
    "cands.trait_p_off": False,          # 待审卡不写 3d 的「字框坏／带进邻字」概率（校准表在这本书上量过不准）
    "wenyi.correct_carve": True,          # 异义字对：刻本刻的字与文意不同时按文意改正、原刻字记校记（用户 12-29 01:58 PST 定）；关＝照旧按刻形拦
    "guard.exempt_groups": (),           # 「整理本对齐字＝机器字＝库首位」时库护栏豁免的字组（CV0 12-25 08:34Z 令：三史五组暂时全关＝空）          # AI 文意可改书文已有字（GUJI-886 未答，现无书开）
}


#: 性质键的类别（GM3 12-27 定名）。declared＝人定的事实（带出处）；measured＝从数据量出（带 measured_at 与 basis，不手改）；
#: exception＝事故／临时状态（不是书的性质），必须带 expires 与 exit_condition，将来迁入例外登记（「清理第三步过期开关」线）。
KEY_CLASS: dict[str, str] = {
    "text.medium": "declared", "text.jiazhu": "declared", "genre": "declared", "image.source": "declared",
    "ref.kind": "declared", "ref.authority": "declared", "ref.source": "declared", "ref.align": "declared", "ref.diff_noise": "declared",
    "char.variant_policy": "declared", "publish.web": "declared",
    "write.lock": "declared", "write.lock_doc": "declared", "wenyi.registry_name": "declared", "seg.hint_flags": "declared", "swap.keep_text": "declared", "publish.image_path": "declared", "layout.grid": "declared", "layout.slots_per_col": "declared", "layout.jiazhu_rows": "declared", "set.group": "declared", "near.shared_models": "declared", "near.group_rule_scope": "declared", "layout.col_width_uneven": "measured",
    "seg.trait_p_fit": "measured", "ref.align_measured": "measured", "ai.overwrite_verified": "measured", "uid.stable": "measured", "publish.state": "measured", "glyph.lib": "measured",
    "carve.single_form": "declared", "carve.confirmed": "exception", "cv.floor_uidsync": "declared", "cv.floor_rerun": "declared", "char.fold_skip": "declared",
    "ref.coverage": "measured", "human.cover": "measured", "glyph.frozen_snapshot": "declared", "machine.top_quality": "measured", "text.jiazhu_density": "measured",
}


def load(traits_path: Path | None = None, rules_path: Path | None = None) -> tuple[dict, list]:
    t = json.loads((traits_path or TRAITS_F).read_text(encoding="utf-8"))
    r = json.loads((rules_path or RULES_F).read_text(encoding="utf-8"))
    return t.get("books") or {}, r.get("rules") or []


def _match(tv: dict | None, want) -> bool:
    """性质取值是否满足规则条件；条件写 ``"*"``＝只要登记了这条性质（带出处）就算，用来把性质取值本身（版本号等）传给行为。"""
    if want == "*":
        return bool(tv and tv.get("value"))
    return (tv or {}).get("value") == want


def _eval(book: dict, rules: list) -> tuple[dict, dict[str, list[str]]]:
    """→ (行为, {行为键: [命中的规则 id]})。同键多条命中：布尔取或，字符串用「；」并列。"""
    out = dict(DEFAULTS)
    why: dict[str, list[str]] = {}
    tr = book.get("traits") or {}
    for ru in rules:
        if not all(_match(tr.get(k), v) for k, v in (ru.get("when") or {}).items()):
            continue
        for k, v in (ru.get("then") or {}).items():
            if isinstance(v, str) and "{reason}" in v:
                reason = next(((tr.get(c) or {}).get("reason") for c in ru["when"] if (tr.get(c) or {}).get("reason")), "")
                v = v.replace("{reason}", reason or "")
            if isinstance(v, str) and "{value}" in v:
                kv = next(((tr.get(c) or {}).get("value") for c, w in ru["when"].items() if w == "*"), "")
                v = v.replace("{value}", str(kv))
            if isinstance(v, list):
                out[k] = tuple(dict.fromkeys([*out.get(k, ()), *v]))
            elif isinstance(v, bool):
                out[k] = bool(out.get(k)) or v
            else:
                out[k] = v if not out.get(k) else f"{out[k]}；{v}"
            why.setdefault(k, []).append(ru["id"])
    return out, why


_cache: dict = {}


def _books_rules() -> tuple[dict, list]:
    if "v" not in _cache:
        _cache["v"] = load()
    return _cache["v"]


def reload() -> None:
    _cache.clear()


def behavior(book_id: str | None) -> dict:
    """书 id → 行为字典（未登记的书＝全缺省，即最严/不特殊处理）。读不到表抛 OSError/ValueError，由调用方按各自的失败口径处理。"""
    books, rules = _books_rules()
    memo = _cache.setdefault("b", {})
    if memo.get("src") is not rules or memo.get("defaults") != DEFAULTS:   # 换过表或改过缺省（测试里会直接换）就重算
        memo.clear()
        memo["src"], memo["defaults"] = rules, dict(DEFAULTS)
    k = (id(books), book_id or "")
    if k not in memo:
        memo[k] = _eval(books.get(book_id or "") or {}, rules)[0]
    return dict(memo[k])                                   # 给副本，调用方改了不影响下次


def single_form_ok(book_id: str | None, ch: str | None, ref: str | None, lib_top: str | None) -> bool:
    """这格能不能按「本书只有一种写法」照整理本写：字在本书名单里，且整理本字、库首位都是它。库首位是另一写法的格不算（可能真刻了别的形，留待审）。"""
    return bool(ch) and ch == ref == lib_top and ch in (behavior(book_id).get("near.single_form") or "")


def books_where(key: str) -> list[str]:
    """行为键为真（非缺省）的书 id 列表（按登记顺序）。"""
    books, rules = _books_rules()
    return [b for b in books if behavior(b).get(key) not in (None, False)]


def names() -> dict[str, str]:
    """书名 → 书 id（已登记的书）。"""
    books, _ = _books_rules()
    return {bk["name"]: b for b, bk in books.items() if bk.get("name")}


def explain(book: str, books: dict | None = None, rules: list | None = None) -> dict:
    """书（id 或书名）→ {id,name,traits,behavior,why}；找不到→ KeyError。"""
    if books is None or rules is None:
        books, rules = _books_rules()
    bid = book if book in books else next((b for b, bk in books.items() if bk.get("name") == book), None)
    if bid is None:
        raise KeyError(book)
    beh, why = _eval(books[bid], rules)
    return {"id": bid, "name": books[bid].get("name"), "traits": books[bid].get("traits") or {}, "behavior": beh, "why": why}


_ID_RE = re.compile(r"""["'](9[0-9a-z]{9})["']""")


def lint(books: dict | None = None, rules: list | None = None, today: str | None = None, scan_code: bool = False) -> dict:
    """查重复、查过期、查矛盾。→ {"error":[…], "warn":[…]}；error 非空＝不合格。"""
    if books is None or rules is None:
        books, rules = load()
    today = today or date.today().isoformat()
    err: list[str] = []
    warn: list[str] = []
    ids = [r.get("id") for r in rules]
    for i in {x for x in ids if ids.count(x) > 1}:
        err.append(f"规则 id 重复：{i}")
    whens: dict = {}
    for ru in rules:
        key = json.dumps(ru.get("when"), sort_keys=True, ensure_ascii=False)
        if key in whens and (ru.get("then") == whens[key].get("then")):
            err.append(f"规则重复（条件与行为都相同）：{ru['id']} 与 {whens[key]['id']}")
        whens[key] = ru
        for f in ("id", "when", "then", "source", "since"):
            if not ru.get(f):
                err.append(f"规则 {ru.get('id')} 缺字段 {f}")
        for k in (ru.get("then") or {}):
            if k not in DEFAULTS:
                err.append(f"规则 {ru.get('id')} 的行为键 {k} 不在 DEFAULTS（未登记的行为）")
    used = {k for ru in rules for k in (ru.get("when") or {})}
    seen_names: dict = {}
    for b, bk in books.items():
        n = bk.get("name")
        if n in seen_names:
            err.append(f"书名重复：{n}（{b}、{seen_names[n]}）")
        seen_names[n] = b
        for k, tv in (bk.get("traits") or {}).items():
            for f in ("value", "source", "date"):
                if not tv.get(f):
                    err.append(f"{n or b}.{k} 缺 {f}（出处与日期必填，查不到就不登记）")
            ex = tv.get("expires")
            if ex and ex < today:
                err.append(f"{n or b}.{k} 已过期（{ex}）：到期按更严处理，须复核或续期并写明出处")
            elif ex and ex < _plus3(today):
                warn.append(f"{n or b}.{k} 3 天内到期（{ex}）")
            if tv.get("status") == "待核":
                warn.append(f"{n or b}.{k} 出处待核")
            kc = KEY_CLASS.get(k)
            if kc is None:
                err.append(f"{n or b}.{k} 性质键没在 KEY_CLASS 登记类别（新键先定名再用；开关、临时状态、行为不是性质）")
            elif kc == "exception" and not (tv.get("expires") and tv.get("exit_condition")):
                err.append(f"{n or b}.{k} 是例外类，必须带 expires 与 exit_condition")
            elif kc == "measured" and not (tv.get("measured_at") or tv.get("status") == "待核" or k in ("uid.stable", "ref.align_measured")):
                warn.append(f"{n or b}.{k} 度量类缺 measured_at／basis")
            if k not in used:
                warn.append(f"{n or b}.{k} 没有任何规则用到（只是记录）")
    for b, bk in books.items():   # GUJI-886（用户 12-27「按建议走」）：开「AI 文意改现字」的书，须有「用户点过的字」核对数：≥100 格且 0 错；康熙、殿本 672 格是用户另批的例外
        if _eval(bk, rules)[0].get("ai.overwrite_wenyi") is True:
            v = ((bk.get("traits") or {}).get("ai.overwrite_verified") or {}).get("value")
            v = v if isinstance(v, dict) else {}
            if v.get("exception"):
                continue
            n, e = v.get("n"), v.get("errors")
            if not (isinstance(n, int) and isinstance(e, int) and n >= 100 and e == 0):
                err.append(f"{bk.get('name') or b} 开了 ai.overwrite_wenyi 但没有够数的核对（ai.overwrite_verified 要 n≥100、errors=0，或带 exception 写明用户批准出处）：现为 {v or '无'}")
    for ru in rules:
        if not any(all(_match((bk.get('traits') or {}).get(k), v) for k, v in (ru.get("when") or {}).items()) for bk in books.values()):
            warn.append(f"规则 {ru['id']} 现在没有书命中（空规则；缺省行为留用）")
    try:
        for ru in json.loads(RULES_F.read_text(encoding="utf-8")).get("disabled_rules") or []:
            warn.append(f"规则 {ru.get('id')} 已停用：{ru.get('disabled_reason')}；要开回条件：{ru.get('reopen')}")
    except (OSError, ValueError):
        pass
    if scan_code:
        known = set(books)
        for p in sorted(Path(__file__).parent.rglob("*.py")):
            if p.name == "book_policy.py":
                continue
            hits = sorted(set(_ID_RE.findall(p.read_text(encoding="utf-8", errors="replace"))))
            if hits:
                unk = [h for h in hits if h not in known]
                warn.append(f"代码写死书 id：{p.relative_to(Path(__file__).parent)} 共 {len(hits)} 个" + (f"（其中 {len(unk)} 个性质表未登记）" if unk else ""))
    return {"error": err, "warn": warn}


def _plus3(d: str) -> str:
    from datetime import timedelta
    return (date.fromisoformat(d) + timedelta(days=3)).isoformat()
