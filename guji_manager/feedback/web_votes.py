"""网站精校页投票 → 人裁事件草稿（`guji cellvotes`，M10 精校，2026-10-21）。

精校页六档按钮（`/api/cellreview`）的票，从前要会话一步步摸清数据在哪、手搓草稿（ai-team
`team/CV/公众意见导入/web_opinions.py` 那套要 rev 快照工作区，中心库迁移后云端没有）。这里把**确定的那部分**
写死成一条流水：

    取票 → 去测试票、同格同来源留最新 → 按格归并 → 映射成事件 payload
         → 对正式库最新人裁（数据目录 feedback/events）→ 对格位（现行产物 vs 出单那一版的 book-text cord）
         → 分成「可写」与「挂起」两堆，各带理由

映射（与 web_opinions.py、`格级审阅页-数据流程.md` §五 同口径）：

    char   → confirm v=confirm shape=<字>
    cut    → confirm v=seg_defect quality=truncated（给了字就带 shape）
    jiazhu → confirm v=seg_defect reason=jiazhu_as_main（给了字就带 shape）
    main   → confirm v=seg_defect reason=main_as_jiazhu（给了字就带 shape）
    none   → **已停用**（2026-12-04 Book 定：会删格；网站不再发，读到的票丢弃计数）。旧的 not_a_char 路径只剩历史事件
    ai_confirm_none → confirm v=nochar_ack（人点确认「AI 判无字」：只结案，不写 □、不删格、不进排除名单；记入 structure.tsv 供 GM2 走 2b 补空位钉）
    released_unsure → v=release_withdraw（放行错判又给不出字：撤回放行、重开条目；collect 暂挂起列清单，执行待实现）
    released_wrong 票（web_inbox kind=released_wrong，无条目）：book、vol、a、u、choice、chosen_char；u 优先、对不上拒收；choice=char 按人裁落字
    figure → confirm v=figure alt=<说明>（「符号、篆字等」，GUJI-740；票上 `alt` 是卡片说明框里填的，可空）
    unrec  → confirm v=figure unk=<描述>（「认不出的字」，char v0.5 `unk`，2026-11-13：图上有字、认不出、Unicode 没有；票上 `unk` 是描述，可空，空时导出写「无法识别」；对 cv 同图片格）
    damaged → confirm v=damaged guess=<字>（「破损、阙字」，2026-10-25：录成阙字方框 □；票上带的字是「最像的字」，只进金标与括注，不进库）
    unsure → 不写（页面上的「其他」）

页面单选组（用户 2026-10-25）与档的对应：正常字符＝char；非字＝none；字框切分错误＝cut；小注或其他格式＝jiazhu；
符号、篆字等＝figure；破损、阙字＝damaged；其他＝unsure。

网站 10-21 起四档都能同时带一个字（用户：切分错了也先把字给上，格子先过、切分另修）。cut／jiazhu／main 带字照上
带 shape；**none、unsure、figure 带字自相矛盾（说没字／看不清／是图形又给了字），挂起交人看**。

figure 同格几票只是说明不同，算同一意见：取最新一票的说明（同格同来源本就只留最新）。和已有人裁比也只比「是不是图」，
说明改了不算推翻。

挂起（不写，交人看）的情形：同格意见不一致；格位对不上（现行 cv 重切过这一列，旧格号已不是那个字）；
和已有人裁一致的直接跳过，不重写。

**新人裁直接覆盖旧人裁（用户 2026-11-10 定）**：票和已有人裁不同就照写，payload 记 `overrides: <旧人裁 id>`，不用回网站再选一次，
复审单上有没有 prior 都一样。唯一例外：这票没给字（切分错了、破损等）而旧裁是明确的字，不拿它盖掉旧裁的字（跳过）。
下面「在网站上推翻旧人裁」一段是旧规矩，仅供对照。

**在网站上推翻旧人裁（M10 复盘第 5 项，10-23）**：复审单（`republish.py prep --recheck`）上的格带 `prior`
（{c, id}），网站卡片写明「已有判断：判为 X。这次提交的选择会替代它」。票投在这样的格上、且 `prior.id` 就是该格
现在最新的那条人裁，就是投票人看过旧裁、有意推翻：照写，payload 记 `overrides: <旧人裁 id>`（最新的人裁按时间生效）。
出单之后该格又来了新人裁（`prior.id` 不是最新那条）照旧挂起。`triage(sheet_prior=…)` 传 {格位: prior.id}。

挂起里能回网站让人再看的几类（`Draft.kind`：overturn 推翻旧裁、disagree 意见不一致、guess 说无字又给字、moved 格位变了）
由 `recheck_rows` 写成复审清单（`cellvotes draft` 的 `recheck.tsv`），直接交 `republish.py prep --recheck`。

**为什么要对格位**：票上的格号是出单那一版产物的格号。云端／别的机器上能拿到的是**现行**产物，现行 cv 可能把那一列
重切过——格号还在，字已经不是那个字。出单那一版的格框留在 book-text 的 `<册>.cord.json` 里，拿它和现行
`cell_shrink` 的框逐格比（目标格与同列各格框差都 ≤ tol，且同列格位集合相同）才放行。

本模块只读，不写事件；写入在 guji-manager `cli_cellvotes.py`（2026-11-02 搬走）（走控制台同一条写入路径，锚按现行产物算）。
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..formats.guji_char_cord import UNK_DEFAULT
from ..voter import anon_old_blocked, is_member, is_reader_anon, may_land, voter_by, voter_ident, voter_tag
from .levels import SETTLED_VS, event_level, is_ai_by, settles_cell

CHOICES = ("char", "unsure", "cut", "jiazhu", "main", "figure", "unrec", "damaged", "ai_confirm_none", "released_unsure")
#: 已停用的取值（Book 12-04 定：网站不再发 choice=none，它会删格；判无字改发 ai_confirm_none）。读到的票一律不收、计数。
RETIRED_CHOICES = ("none",)
A_RE = re.compile(r"^(\d+):(\d+):(-?\d+)([ab]{0,2})(?:\.([1-9]))?$")   # 末尾 .n＝叠格（char v0.8：圈十五＝.1 十、.2 五），第 5 组
#: 人裁里算「定了这一格」的 payload.v
HUMAN_VS = SETTLED_VS  # 口径只在 feedback/levels.py 定义一处（清理计划 1.8）
BOX_TOL = 8.0


def is_test(v: dict) -> bool:
    """验收测试票：note 以【测试】开头，或来源含 eden-test（与 web_opinions.py 同口径）。"""
    return str(v.get("note") or "").startswith("【测试】") or any(
        "eden-test" in str(v.get(k) or "") for k in ("aid", "src", "voter"))


def load_votes(path: Path) -> list[dict]:
    """jsonl（中心库快照，一行一票），或管理读接口原样存下的 ``{items: [...]}``。"""
    txt = Path(path).read_text(encoding="utf-8").strip()
    if not txt:
        return []
    if txt.startswith("{") and '"items"' in txt[:4000]:
        try:
            return list(json.loads(txt)["items"])
        except (json.JSONDecodeError, KeyError):
            pass
    return [json.loads(line) for line in txt.splitlines() if line.strip()]


def cell_order(a: str) -> tuple:
    m = A_RE.match(a)
    return (int(m[1]), int(m[2]), int(m[3]), m[4], int(m[5] or 0)) if m else (10**9, 0, 0, a, 0)


def vote_u(v: dict) -> int | None:
    """票上的字格永久编号（网站 D1 可空列 `u`，T5）；没有或不是正整数 → None。"""
    u = v.get("u")
    if isinstance(u, str) and u.isdigit():
        u = int(u)
    return u if isinstance(u, int) and not isinstance(u, bool) and u > 0 else None


def latest_votes(votes: list[dict], site_book: str, rev: str, *, u_any_rev: bool = False) -> tuple[list[dict], dict[str, int]]:
    """只留本书本 rev 的合法票，去测试票，同格同来源留最新一条。返回 (票, 丢弃计数)。
    带 u 的票（T2）：同格按 u 认（不按格号）；``u_any_rev`` 时别的 rev 的带 u 票也收（u 不随 rev 变）。"""
    dropped: dict[str, int] = defaultdict(int)
    best: dict[tuple, dict] = {}
    for v in votes:
        if v.get("book") != site_book or (v.get("rev") != rev and not (u_any_rev and vote_u(v) is not None)):
            dropped["别的书或别的 rev"] += 1
            continue
        if is_test(v):
            dropped["测试票"] += 1
            continue
        if (_aw := anon_old_blocked(v)):
            dropped[f"匿名票（无 role 的老票）：{_aw}"] += 1
            continue
        if not may_land(v) and not is_ai_by(voter_by(v)):
            dropped["读者票（匿名／reader，不自动落字，等 editor 确认）"] += 1   # 用户 12-12：reviewer／editor／admin 才自动落；AI 名的票照旧进来由放行闸挂起
            continue
        if v.get("choice") in RETIRED_CHOICES:
            dropped["choice=none 已停用（判无字改 ai_confirm_none）"] += 1
            continue
        if not A_RE.match(str(v.get("a") or "")) or v.get("choice") not in CHOICES or not v.get("voter"):
            dropped["字段不合法"] += 1
            continue
        if v["choice"] == "char" and len(v.get("char") or "") != 1:
            dropped["选字档没给单字"] += 1
            continue
        k = (("u", vote_u(v)) if vote_u(v) is not None else v["a"], voter_ident(v))
        if k not in best or (v.get("ts") or 0) >= (best[k].get("ts") or 0):
            best[k] = v
    return sorted(best.values(), key=lambda v: (cell_order(v["a"]), v.get("ts") or 0)), dict(dropped)


def payload_of(choice: str, char: str = "", alt: str = "", unk: str = "", no_glyph_lib: bool = False, approx: bool = False) -> dict | None:
    """``no_glyph_lib``：网站「磨损、污渍」勾选（12-15）。字认得出、照常定字，只是这张图不进字形库、不当训练样本；
    只对带图块的定字类（confirm／seg_defect／damaged）有意义，其余档（figure、unrec、nochar_ack…）本来就不进库，不写。"""
    p = _payload_of(choice, char, alt, unk)
    if p is not None and no_glyph_lib and p.get("v") in ("confirm", "seg_defect", "damaged"):
        p["no_glyph_lib"] = True
    if p is not None and approx and p.get("v") in ("confirm", "seg_defect"):
        p["approx"] = True     # 「异体字形」勾选（12-25）：Unicode 没收这个字形，所定的字是最相近的；正文照填，近似侧表／字形库近似标注认它（render.approx、consumers._apply_approx）
    return p


SEG_CHOICES = ("cut", "jiazhu", "main")


def _allowed_cards() -> set[str]:
    """用户已答「照落」的卡（config/seg_shown_pending.json 的 allow；feedback/seg_shown.py）。"""
    from .seg_shown import allowed_cards
    return allowed_cards()


def _is_owner_vote(v: dict) -> bool:
    """票是用户本人投的（登记的本人会员号／匿名号，或事件提交人记成本人）。口径与 land_web.is_owner_vote 同一份；实现在 voter.is_owner_vote（避免 voter↔web_votes 循环引用）。"""
    from ..voter import is_owner_vote
    return is_owner_vote(v)


# 切分档票里字算数的点选来源（kaiyuanguji-web ProofingPanel：cand 候选按钮、alt 相似字、custom 自己写、symbol 旧版特殊符号行）；
# machine（机器读字按钮）、preselect（「以前有人判为 X」的预勾确认按钮）是页面默认给的字，不算
SEG_PICK_LAND = ("cand", "alt", "custom", "symbol")
SEG_PICK_NOLAND = ("machine", "preselect")


def vote_char(v: dict) -> str:
    """票上算数的字。切分档（cut／jiazhu／main）：
    ① ``pick_src`` 是 machine／preselect（页面默认给的字）→ 不算字，只当切坏；
    ② ``pick_src`` 是 cand／alt／custom／symbol 且带字、**投票人是用户本人** → 照落，不再因「字≠页面现字」挡掉
       （12-23 用户在卡上选「照落」；早于已有人裁的票仍由 land_web.classify 让位，不会盖更晚的裁定）；
    ③ 其余（非本人的点选票、没有 pick_src 的旧票）仍按 0.8.110 的规矩：字≠页面现字就不落（跳过表见 seg_shown）。"""
    ch = v.get("char") or ""
    if v.get("choice") in SEG_CHOICES:
        src = v.get("pick_src")
        if src in SEG_PICK_NOLAND:
            return ""
        if ch and src in SEG_PICK_LAND and _is_owner_vote(v):
            return ch
    if v.get("choice") in SEG_CHOICES and ch and v.get("shown") and ch != v.get("shown") and str(v.get("item") or "") not in _allowed_cards():
        # 用户 12-23 01:10 PST 答：切分档票带的字与页面现字不同＝页面默认选中的候选，不落字、转人看（脉经 48:8:13 疾→㗋 事件）；
        # 字与现字相同的落了也是原字，照旧
        return ""
    return ch


def vote_approx(v: dict) -> bool:
    """票上「异体字形」勾选（edge `approx`，只认 True）。"""
    return v.get("approx") is True


def vote_worn(v: dict) -> bool:
    """票上「磨损、污渍」勾选（edge `no_glyph_lib`，只认 True）。"""
    return v.get("no_glyph_lib") is True


def _payload_of(choice: str, char: str = "", alt: str = "", unk: str = "") -> dict | None:
    if choice == "char":
        return {"v": "confirm", "shape": char} if char else None
    if choice == "cut":
        return {"v": "seg_defect", "quality": "truncated", **({"shape": char} if char else {})}
    if choice == "jiazhu":
        return {"v": "seg_defect", "reason": "jiazhu_as_main", **({"shape": char} if char else {})}
    if choice == "main":
        return {"v": "seg_defect", "reason": "main_as_jiazhu", **({"shape": char} if char else {})}
    if choice == "ai_confirm_none":       # 人点确认「AI 判无字」：只结案，不写 □、不删格、不进排除名单（Book 12-04 定稿）
        return {"v": "nochar_ack", "note": "ai_confirm"}
    if choice == "released_unsure":       # 放行错判又给不出字：撤回放行、重开条目回待审
        return {"v": "release_withdraw"}
    if choice == "figure":
        return {"v": "figure", **({"alt": alt} if alt else {})}
    if choice == "unrec":
        return {"v": "figure", "unk": unk or UNK_DEFAULT}
    if choice == "damaged":
        return {"v": "damaged", **({"guess": char} if char else {})}
    return None


def latest_human(events, *, include_seed: bool = True) -> dict[str, object]:
    """每格最后一条算钉的 confirm（`feedback.levels.counts_as_pin`：人裁＋AI 钉），key → Event。``events`` 是 Event 的可迭代。
    带 `target.anchor.u` 且册有字格身份账的（T2）：key 用这个 u **现在**的格号（重切、补删字后格号变了也跟着走）；
    u 已作废的不算任何一格的人裁。
    ``include_seed=False``：不算冷启动种子（source=cold_start_char_card，`levels.is_seed_event`）。AI 放行写裁定前查「有没有人裁」时用，
    种子不算对该格上下文的人裁、不压 AI 文意判字（GM4 12-06、用户 12-10 定）；待审扣除、统计等其余读口保持缺省 True。"""
    from ..u_stamp import current_cell
    from .levels import is_seed_event
    last: dict[str, object] = {}
    for e in events:
        t = e.target
        if not include_seed and is_seed_event(e):
            continue
        if not settles_cell(e):   # confirm＋格＋v∈HUMAN_VS＋算钉，口径在 levels 一处
            continue
        key = current_cell({"cell": t.key, "u": (t.anchor or {}).get("u")})
        if key is None:
            continue
        if (key in last and (e.payload or {}).get("v") == "nochar_ack" and event_level(e) != "human"
                and event_level(last[key]) == "human"):
            continue      # AI 判无字（basis=ai_nochar，level=ai，GM3 12-06）不压已有人裁，晚到也不压
        if key not in last or e.ts >= last[key].ts:
            last[key] = e
    return last


def resolve_u(votes: list[dict], cv_book: str) -> tuple[list[dict], list[tuple[dict, str]]]:
    """带 u 的票换成 u **现在**的格号（`a`，记 `_by_u`；原格号记 `a_at_vote`）→ (票, [(作废的票, 理由)])。
    册没账或票没 u 的原样。"""
    from ..u_stamp import _ledger, current_cell
    if _ledger(cv_book) is None:
        return list(votes), []
    out, gone = [], []
    for v in votes:
        u = vote_u(v)
        if u is None:
            out.append(v)
            continue
        cur = current_cell({"cell": f"{cv_book}:{v['a']}", "u": u})
        if cur is None:
            gone.append((v, f"u{u} 已并掉或删掉"))
            continue
        a = cur.split(":", 1)[1]
        out.append({**v, "a": a, "_by_u": True, **({"a_at_vote": v["a"]} if a != v["a"] else {})})
    return out, gone


def same_verdict(p: dict, q: dict, same=None) -> bool:
    """``same``：同字判定（charnorm）；``shape`` 归一后相同算一致（别／別），其余字段照旧字面比。"""
    eq = same or (lambda a, b: a == b)
    keys = ("v", "quality", "reason")
    if bool(q.get("approx")) != bool(p.get("approx")):          # 「异体字形」勾选与已有人裁不一致：勾了要补写，去掉勾选＝撤标记（12-25 总管；consumers._apply_approx 见不带 approx 的人裁就撤）
        return False
    if q.get("no_glyph_lib") and not p.get("no_glyph_lib"):     # 新票勾了「磨损、污渍」而已有人裁没标：要补写（反过来旧标记不因新票没勾而撤，免得老事件全被重写）
        return False
    if bool(p.get("unk")) != bool(q.get("unk")):      # 图片格 vs 无法识别字（同是 v=figure）：不算一致；描述改了不算推翻
        return False
    return all((p.get(k) or "") == (q.get(k) or "") for k in keys) and eq(p.get("shape") or "", q.get("shape") or "")


# ───────────────────────── 格位核对 ─────────────────────────

def cord_boxes(cord: dict) -> dict[int, tuple[int, dict[str, list]]]:
    """book-text ``<册>.cord.json`` → {页: (页宽, {格位 a: [x, y, w, h]（左上原点）})}。"""
    out = {}
    for p in cord.get("pages") or []:
        out[int(p["page"])] = (int((p.get("image") or {}).get("width") or 0),
                               {c["a"]: c["box"] for c in p.get("cells") or []})
    return out


def shrink_boxes(char_index: dict, page_width: int) -> dict[str, list]:
    """现行 cell_shrink 产物（``char_index``）→ {格位 a: [x, y, w, h]}；``bbox_page`` 是右上原点，换成左上。"""
    out = {}
    for col in char_index.get("columns") or []:
        for c in col.get("chars") or []:
            b = c.get("bbox_page")
            if not b or ":" not in str(c.get("id")):
                continue
            x0, y0, x1, y1 = b
            out[c["id"].split(":", 1)[1]] = [page_width - x1, y0, x1 - x0, y1 - y0]
    return out


def check_cell(a: str, old: dict[str, list], new: dict[str, list], tol: float = BOX_TOL) -> str | None:
    """同一格在出单版（old）与现行（new）里是不是同一个框。对得上返回 None，否则返回理由。"""
    pg, col = a.split(":")[:2]
    pre = f"{pg}:{col}:"
    so = {k for k in old if k.startswith(pre)}
    sn = {k for k in new if k.startswith(pre)}
    if a not in old:
        return "出单版 cord 里没有这一格"
    if a not in new:
        return "现行产物里没有这一格（本列重切过）"
    if so != sn:
        return f"本列格位变了（出单版 {len(so)} 格，现行 {len(sn)} 格）"
    worst = max(max(abs(u - w) for u, w in zip(old[k], new[k])) for k in so)
    if worst > tol:
        return f"本列格框变了（最大差 {worst:.0f}px）"
    return None


# ───────────────────────── 分流 ─────────────────────────

@dataclass
class Draft:
    key: str                     # 事件 target.key，如 vol04:15:8:20
    a: str
    payload: dict
    votes: list[dict]
    held: str = ""               # 非空＝挂起理由
    kind: str = ""               # 挂起的类别：overturn／disagree／guess／moved／none（无字缺省挂起）
    prior: object = None         # 要推翻的旧人裁 Event（overturn 才有）

    def row(self, source: str) -> dict:
        """控制台 ``/api/events`` 一行。"""
        ids = "、".join(f"{voter_tag(voter_ident(v))[:16]}" for v in self.votes)
        note = "；".join(v["note"] for v in self.votes if v.get("note"))
        # 来源三字段：网站投票落成的裁定，读者（会员／匿名真人）点的＝human，channel＝web_vote（2026-11-27，2.4）。
        # by＝投票人，会员写 ``member:<会员号>``、匿名写 ``anon:<短标识>``（多人用「、」连），另记会员／匿名各几票。
        by = "、".join(dict.fromkeys(voter_by(v) for v in self.votes))
        n_mem = sum(1 for v in self.votes if is_member(str(v.get("voter") or "")))
        # level 按 by 定（用户 2026-11-30）：至少一位投票人是真人账号（会员／匿名读者）＝human；全是 AI 名（如 anon:SJ-lac-1129-AI）＝ai。
        # 11-30 前这里硬编码 human，SJ-lac／pua-1129 的 13 条 AI 道写入因此被标 human。
        # 真人票全是非本人匿名号的只记读者级（CV0 12-25），不当人裁。
        people = [v for v in self.votes if not is_ai_by(voter_by(v))]
        level = "ai" if not people else ("reader" if all(is_reader_anon(v) for v in people) else "human")
        prov = {"level": level, "channel": "web_vote", **({"by": by} if by else {}),
                "voters": {"member": n_mem, "anon": len(self.votes) - n_mem}}
        return {"id": self.key, **self.payload, "note": note, "source": f"{source}；意见来源 {ids}", **prov}


@dataclass
class Triage:
    drafts: list[Draft] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)   # (格位, 理由)

    @property
    def ready(self) -> list[Draft]:
        return [d for d in self.drafts if not d.held]

    @property
    def held(self) -> list[Draft]:
        return [d for d in self.drafts if d.held]


#: AI 账号网站票可豁免 AI 放行闸的类型（GM3 12-03 豁免口径：不改字义的才豁免；凡改字一律不豁免）
AI_EXEMPT_KINDS = ("码位归一", "乱码修复")


def all_ai_voters(vs: list[dict]) -> bool:
    """这几票的投票人是不是全是 AI 名（`levels.is_ai_by`）——写出来就是 `level=ai` 的钉。"""
    return bool(vs) and all(is_ai_by(voter_by(v)) for v in vs)


def pair_hold_min() -> float:
    """整簇点选（via=pair）的票缓落分钟数（Web 12-24：留出撤销时间；0＝不缓）。逐格票不缓。"""
    import os
    try:
        return float(os.environ.get("GUJI_PAIR_HOLD_MIN") or 60)
    except ValueError:
        return 60.0


def is_cluster_vote(v: dict) -> bool:
    """整簇类的票：via=pair，或「同字逐图确认组」via=group 且带 grp（Web 12-24 22:14Z；不带 grp 的普通同字归并 via=group 不算，照旧）。"""
    return v.get("via") == "pair" or (v.get("via") == "group" and bool(v.get("grp")))


def pair_hold_due_ms(v: dict, now_ms: int | None = None) -> int | None:
    """这张票若是整簇票且还在缓落期内：返回到期时刻（毫秒，按点选时刻 ts／t）；不缓返回 None。"""
    import time
    if not is_cluster_vote(v):
        return None
    m = pair_hold_min()
    t = int(v.get("ts") or v.get("t") or 0)
    if m <= 0 or not t:
        return None
    due = t + int(m * 60000)
    return due if due > (int(time.time() * 1000) if now_ms is None else now_ms) else None


def drop_undone_pair_votes(votes: list[dict]) -> list[dict]:
    """同一投票人、同一条目：``via=pair_undo`` 的票之前（含同刻）的整簇票（``via=pair``，或 ``via=group`` 且带 grp）作废，
    撤销票本身也不再往下走（它的意思是「回到点选之前」，不是「看不出」）。只撤整簇票，不碰同格的单格票和不带 grp 的 group 票。
    撤销票带 grp 时只撤同 grp 的组票（pair 票照旧不看 grp）；每格各补一张撤销票，所以只撤部分格就只撤那几格（按条目＋投票人）。"""
    undo: dict[tuple, list[tuple[int, str]]] = {}
    for v in votes:
        if v.get("via") == "pair_undo":
            v.pop("char", None)                # 撤销票的意思是「回到点选之前」，带了字也忽略（不当 unsure 带字挂 guess）
            undo.setdefault((v.get("item"), v.get("voter")), []).append((int(v.get("ts") or 0), str(v.get("grp") or "")))
    if not undo:
        return votes

    def _undone(v: dict) -> bool:
        if not is_cluster_vote(v):
            return False
        for ts, g in undo.get((v.get("item"), v.get("voter")), ()):
            if int(v.get("ts") or 0) <= ts and (v.get("via") == "pair" or not g or g == str(v.get("grp") or "")):
                return True
        return False
    return [v for v in votes if v.get("via") != "pair_undo" and not _undone(v)]


def triage(votes: list[dict], cv_book: str, human: dict, *, include_none: bool = True,
           check: Callable[[str], str | None] | None = None, sheet_prior: dict[str, str] | None = None,
           same: Callable[[str | None, str | None], bool] | None = None,
           ai_exempt: tuple[str, str] | None = None) -> Triage:
    """``votes`` 已经过 latest_votes；``human`` 是 latest_human 的结果；
    ``check(a)`` 核格位（对得上返回 None，否则理由；只对要写的格调用），给 None 表示不核（调用方要自己担保）；
    ``sheet_prior`` {格位: 单上 prior.id}：投票人看过的旧人裁，票就是有意推翻它（见模块说明）。

    **AI 账号的票不经网站落（GM2 12-03，CV0／GM3 定 AI 来路要过放行闸）**：投票人全是 AI 名的格写出来是
    `level=ai` 的钉，collect 会照它改 book-text，绕过 ``collect.release_gate``，所以一律挂起（kind=``ai``，不回网站复审）；
    AI 判字走裁定库那条路（过闸）。只有 ``ai_exempt=(类型, 依据)``、类型在 ``AI_EXEMPT_KINDS``（码位归一、乱码修复）
    时照写，payload 记 ``exempt``／``exempt_basis``；用的人须在 ai-team 豁免登记表登一行。"""
    sheet_prior = sheet_prior or {}
    if ai_exempt is not None:
        kind_, basis_ = ai_exempt
        if kind_ not in AI_EXEMPT_KINDS or not str(basis_ or "").strip():
            raise ValueError(f"ai_exempt 类型只认 {AI_EXEMPT_KINDS}，且要写依据；收到 {ai_exempt!r}")
    out = Triage()
    _held = [(v, pair_hold_due_ms(v)) for v in votes]
    for v, due in _held:
        if due:
            out.skipped.append((v.get("a"), "整簇票缓落（点选后 %d 分钟内可撤销）" % pair_hold_min()))
    votes = [v for v, due in _held if not due]               # 缓着的票不写事件、不进字形库，也不标消费，到期后下一趟自然落
    votes = drop_undone_pair_votes(votes)                   # 整簇点选被同一人撤销（pair_undo，Web 12-24）：被撤的 pair 票不写
    votes, gone = resolve_u(votes, cv_book)                 # 带 u 的票按字格身份账挂到现在的格（T2）
    for v, why in gone:
        out.drafts.append(Draft(f"{cv_book}:{v['a']}", v["a"], {}, [v], held=f"格位对不上：{why}", kind="moved"))
    groups: dict[str, list[dict]] = defaultdict(list)
    for v in votes:
        groups[v["a"]].append(v)
    for a in sorted(groups, key=cell_order):
        vs = groups[a]
        guess = [v for v in vs if v["choice"] in ("unsure", "figure", "unrec", "ai_confirm_none", "released_unsure") and v.get("char")]
        if guess:
            what = ("说是图形又给了字：" if any(v["choice"] == "figure" for v in guess) else
                    "说认不出的字又给了字：" if any(v["choice"] == "unrec" for v in guess) else "说无字／看不清又给了字：")
            out.drafts.append(Draft(f"{cv_book}:{a}", a, {}, vs, held=what + "、".join(
                sorted({f"{v['choice']}={v['char']}" for v in guess})), kind="guess"))
            continue
        real = [v for v in vs if v["choice"] != "unsure"]
        if not real:
            out.skipped.append((a, f"只有「看不出」×{len(vs)}"))
            continue
        kinds = {(v["choice"], vote_char(v)) for v in real}
        key = f"{cv_book}:{a}"
        if len(kinds) > 1:
            out.drafts.append(Draft(key, a, {}, real, held="意见不一致：" + "、".join(
                sorted(f"{c}{'=' + ch if ch else ''}" for c, ch in kinds)), kind="disagree"))
            continue
        choice, char = next(iter(kinds))
        alt = next((str(v["alt"]).strip() for v in sorted(real, key=lambda v: v.get("ts") or 0, reverse=True)
                    if (v.get("alt") or "").strip()), "") if choice == "figure" else ""
        unk = next((str(v["unk"]).strip() for v in sorted(real, key=lambda v: v.get("ts") or 0, reverse=True)
                    if (v.get("unk") or "").strip()), "") if choice == "unrec" else ""
        worn = any(vote_worn(v) for v in sorted(real, key=lambda v: v.get("ts") or 0, reverse=True)[:1])   # 同格取最新一票的勾选
        p = payload_of(choice, char, alt, unk, worn, any(vote_approx(v) for v in sorted(real, key=lambda v: v.get("ts") or 0, reverse=True)[:1]))
        if p is None:
            out.skipped.append((a, f"{choice} 档不写"))
            continue
        h = human.get(key)
        if h is not None:
            if same_verdict(h.payload, p, same) and not (
                    p.get("unk") and any(v.get("unk_desc") for v in real) and (h.payload.get("unk") or "") != p["unk"]):
                out.skipped.append((a, f"与已有人裁 {h.id} 一致"))
                continue
            # 用户 11-10 定：网站上的新人裁直接覆盖旧人裁，不用回网站再选一次。
            # 唯一例外：这票没给字（切分错了／破损等），旧裁却是明确的字——不拿它去盖掉旧裁的字。
            if p["v"] == "nochar_ack" and h.payload.get("shape"):
                out.skipped.append((a, f"判无字确认不覆盖已有人裁 {h.id}（{h.payload.get('shape')}）"))
                continue
            if not char and h.payload.get("shape") and p["v"] != "not_a_char":
                out.skipped.append((a, f"这票没给字，不覆盖已有人裁 {h.id}（{h.payload.get('shape')}）"))
                continue
            p = {**p, "overrides": h.id}
        d = Draft(key, a, p, real)
        if all_ai_voters(real):
            if ai_exempt is None:
                d.held, d.kind = ("AI 账号的票：AI 来路要走裁定库过放行闸（release_gate），不经网站落；"
                                  f"码位归一／乱码修复可 --ai-exempt 豁免并登记"), "ai"
                out.drafts.append(d)
                continue
            d.payload = {**p, "exempt": ai_exempt[0], "exempt_basis": ai_exempt[1].strip()}
            p = d.payload
        if any(v.get("released_wrong") or v.get("unk_desc") for v in real) and not all(v.get("_by_u") for v in real):
            d.held, d.kind = "放行不一致／补描述票：u 对不上（册没有字格身份账或 u 不属于本册），拒收", "moved"
        elif p["v"] == "release_withdraw":
            d.held, d.kind = "撤回放行：collect 暂不执行（撤 AI confirm＋重开条目待实现），列清单交 GM3／GM4 手工处理", "withdraw"
        elif p["v"] == "not_a_char" and not include_none:
            d.held, d.kind = "无字：调用方显式不写（include_none=False）", "none"
        elif check is not None and not all(v.get("_by_u") for v in real):   # 全是按 u 认的票：u 就是身份，不再对框
            why = check(a)
            if why:
                d.held, d.kind = f"格位对不上：{why}", "moved"
        out.drafts.append(d)
    return out


# ───────────────────────── 复审清单 ─────────────────────────

RECHECK_KINDS = ("overturn", "disagree", "guess", "moved")


def vote_label(v: dict) -> str:
    """一票的大白话：选字「X」／没有字／看不清／切分错了「X」……"""
    ch = f"「{v['char']}」" if v.get("char") else ""
    return {"char": ch, "unsure": "看不清" + ch, "cut": "切分错了" + ch,
            "jiazhu": "小注当正文" + ch, "main": "正文当小注" + ch,
            "ai_confirm_none": "判无字（确认 AI）", "released_unsure": "放行错了、给不出字",
            "figure": "符号、篆字", "unrec": "认不出的字", "damaged": "破损、阙字" + ch}.get(v["choice"], v["choice"] + ch)


def recheck_rows(t: Triage) -> list[tuple[str, str, str, str, str]]:
    """挂起里能回网站再看的格 → (格位, 说明, 旧人裁 id, 旧人裁的字, 旧人裁时间)，交 `republish.py prep --recheck`。"""
    rows = []
    for d in t.held:
        if d.kind not in RECHECK_KINDS:
            continue
        got = "、".join(sorted({vote_label(v) for v in d.votes}))
        pid = pc = pts = ""
        if d.kind == "overturn":
            pl = d.prior.payload or {}
            pid, pc, pts = d.prior.id, pl.get("shape") or {"not_a_char": "无字"}.get(pl.get("v"), pl.get("v") or ""), str(d.prior.ts)
            note = f"上次投了{got}，和已有判断不同：要改就再选一次，不改就选「{pc}」"
        elif d.kind == "disagree":
            note = f"几票不一致（{got}），请定"
        elif d.kind == "guess":
            note = f"上次投的是{got}，既说看不出又给了字，请再定"
        else:
            note = f"切字改过，上次在旧框上投了{got}，请按现在的框再看"
        rows.append((d.a, note, pid, pc, pts))
    return rows


# ---------------------------------------------------------------- 核格位：现行产物 vs 出单版 cord
# （原 `cli_cellvotes._box_checker`／`_MAIN_ROOT`，12-07 挪来：collect 也用，领域代码不该 import CLI 模块）

#: `guji cellvotes --pack`／collect 用出单版包时记下主产物根（``box_checker`` 对包里缺的页退回它）
MAIN_ROOT: list = [None]


def box_checker(book: str, cord_path: Path, tol: float):
    """返回 check(a)：按页懒读现行 cell_shrink，和出单版 cord 比。缺这一页的产物就挂起（不猜）。"""
    from .._cv import ProductStore, page_key, read_view
    cord = cord_boxes(json.loads(Path(cord_path).read_text(encoding="utf-8")))
    store = ProductStore()
    main = ProductStore(MAIN_ROOT[0]) if MAIN_ROOT[0] else None
    cache: dict[int, dict | None] = {}

    def check(a: str) -> str | None:
        pg = int(a.split(":")[0])
        width, old = cord.get(pg, (0, {}))
        if pg not in cache:
            # 读 alt_cut 视图：收尾改用备选切法的列取 alt_columns 那份（出单 cord 也是这么导的），免得备选格误报框变了
            ci = read_view(store, book, "cell_shrink", page_key(pg), "char_index")
            if ci is None and main is not None:        # 出单版包没带这页（那页没重跑过）：用主产物
                ci = read_view(main, book, "cell_shrink", page_key(pg), "char_index")
            cache[pg] = None if ci is None else shrink_boxes(ci.model_dump(mode="json"), width)
            if cache[pg]:
                # 定字判空白墨点（blank_ink）的格导出时不进 cord：现行这边也不算，不然有这种格的列一律报「本列格位变了」
                # （殿本 19:157:9：包 20 格含 16、18 两个 blank_ink，cord 18 格，9:14 框差 1px 却被挡，GM2 12-03）。
                # 只去掉 cord 里本就没有的；cord 里有的照比。
                for k in blank_ink_ids(store, main, book, pg) - set(old):
                    cache[pg].pop(k, None)
        if cache[pg] is None:
            return f"现行产物缺第 {pg} 页（先 guji pipeline keben_body_v2 {book} --pages {pg} --to seed_admit）"
        return check_cell(a, old, cache[pg], tol)
    return check


def blank_ink_ids(store, main, book: str, pg: int) -> set[str]:
    """本页定字产物里判空白墨点（channel=blank_ink）的格位（无册前缀）；读不到给空集（照旧口径）。"""
    from .._cv import page_key
    from ..products_io import read_decide
    doc = None
    for st in (store, main):
        if st is None:
            continue
        try:
            doc = read_decide(st, book, page_key(pg))
        except Exception:  # noqa: BLE001
            doc = None
        if doc is not None:
            break
    if hasattr(doc, "model_dump"):
        doc = doc.model_dump(mode="json")
    out: set[str] = set()

    def walk(o):
        if isinstance(o, dict):
            if o.get("channel") == "blank_ink" and ":" in str(o.get("id") or ""):
                out.add(str(o["id"]).split(":", 1)[1])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(doc)
    return out
