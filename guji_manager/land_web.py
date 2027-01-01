"""网站待审票快道落定（``guji land-web``，GM4 12-05，用户定「分钟内、线性、只碰相关文件」）。

和 ``guji collect`` 的区别：不整拉中心库、不下产物包、不算全书绑定表、不落 AI 裁定、不整推；耗时只随涉及的册数增长。

    读票（web_inbox，按条目取最新一票）
      → 分流：快道＝会员票、choice=char 或切分档带了字（cut／jiazhu／main）、带 u、条目现行（ver 对得上、未结）、册有身份账、u 在 book-text 现文本、册还在 0.x
              其余（匿名票、切分／图形／破损等档、没 u、条目已换版、冻结册……）留给定时 collect，列进报告
      → 核库：同 u 上已有不早于票的人裁 → 让位；已有同字人裁 → 不重写事件
      → 写人裁事件（只带 u 锚，level=human、actor=user、channel=web_vote、by=member:<会员号>）：
        骨架工作区只拉 ``books/``，事件写一个新文件，``guji db push --only`` 推这一个文件
      → book-text：部分克隆（blob:none、depth 1、稀疏）只检出涉及的册，按 u 找格改字，
        每册走 ``swap.booktext.do_book``（与 collect 同一套：校验字跟改、升 patch 版、local_check、推 dev）

cv 认只带 u 锚的人裁作钉的前提（GM2 12-05）：level=human、actor=user、by 不是 ``anon:``；该页 cells_sha 在身份账里；
册配置没写 ``human_by_u: false``。所以匿名票先不走快道。

缺省只干跑（``--apply`` 才写）。
"""
from __future__ import annotations
from . import waive as _waive

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from . import page_gate
from . import frame_char_check as _fcc
from . import land_stop as _land_stop
from .u_migrate import book_of_prefix
from .util import vcs
from .owner_ids import anon_ids, member_codes, owner_anon_map
from .voter import NOT_OWNER_WINDOW_MS, ANON_LOOKUP_WHY, ANON_NUMBER_WHY, ANON_WAIT_WHY, ANON_WINDOW_WHY, anon_old_blocked, is_member, is_owner_by, may_land, voter_by, voter_tag, vote_reviewer
from .reader_vote import anon_self_confirmed
from .feedback.web_votes import vote_char
from .volkey import cmp_key

A_RE = re.compile(r"^(\d+):(\d+):(\d+)([ab]{0,2})(?:\.([1-9]))?$")   # 末尾 .n＝叠格（char v0.8），每个叠格各有 u、各是一条票
# 本人匿名号 → 人裁 by：名单在仓外，见 owner_ids


def is_anon_hex(voter) -> bool:
    """网站匿名读者号（16 位小写十六进制）。用户 12-19 定：匿名号的票与库里人裁不冲突就落（按 sheldon 人裁，source 留匿名号）。"""
    return bool(re.fullmatch(r"[0-9a-f]{16}", str(voter or "")))
# 不给字的档（GM4 12-05 第三期）：只写人裁事件（网站待审即消失）；图片格（figure 不带 unk）同 collect 落 □，
# 认不出（unrec＝figure＋unk）、破损阙字（damaged）、确认 AI 判无字（ai_confirm_none→nochar_ack）文本不动，等重放
NOCHAR_CHOICES = ("figure", "unrec", "damaged", "ai_confirm_none")
NOCHAR_CELL_CHARS = ("", "□", "〓", "▣")      # 书文里本来就表示「无字」的占位（▣ 是认不出，史記等书用）
NOCHAR_KINDS = ("figure", "unrec", "damaged")       # 库里人裁行的 kind：认不出／图片格／破损（没有字，但是裁定）


def nochar_blocks_ai(pr: dict | None, v: dict) -> bool:
    """AI 级的字遇到「格上最新人裁是无字（认不出／图片格／破损）」：不盖书文，这格留待审（SJ 12-24，史記 21 u14993／u14995）。
    按 u 认格、看 level 不看 actor；``pr`` 是 ``human_by_book_u`` 取到的该格最新人裁（含读者已确认票），它之后用户或读者自己点了字，
    ``pr`` 就是那条有字的行，不走这里（照常落）。收单、land-web、换包、每日漏落检查同一口径。"""
    return bool(pr) and v.get("_level") == "ai" and str(pr.get("v") or "") in NOCHAR_KINDS
FAST_CHOICES = ("char", "cut", "jiazhu", "main")   # 切分档（截断／夹注当正文／正文当夹注）带了字的也落字（用户 12-05）
from .card_state import _vnorm, _cell_norm, open_cards, _d1, q, chunks, ws_of  # noqa: E402,F401  下沉到 card_state，这里保留旧名
def _guji_bin() -> str:
    """GUJI_BIN > 当前 python 同目录的 guji > PATH 里的 guji。夜跑在 systemd 里 PATH 没有 venv/bin 时，裸 guji 找不到＝归一表读不到（12-28 夜跑落地缺口每格重建骨架、超时 2400s 的一个可能原因）。"""
    e = os.environ.get("GUJI_BIN")
    if e:
        return e
    sib = Path(sys.executable).parent / "guji"
    return str(sib) if sib.exists() else "guji"


GUJI = [_guji_bin()]


def card_blocks_ai(card: dict | None, ai_iso: str | None) -> str | None:
    """开着的待审卡对 AI 字的判断（land-web 与 collect 共用，GM2 12-25 总管定同一规则）：卡的最后动作（开／重开／补候选）晚于 AI 裁定
    ＝有人看过、拿不准，AI 字不落；卡早于 AI 裁定（且批已复核，别处核）照落；卡或 AI 裁定的时间读不出＝分不清，也不落。
    返回理由或 None。``ai_iso``：AI 裁定的 ISO 时间（Z 结尾字符串，可比大小）。"""
    if not card:
        return None
    if not card["t"]:
        return f"格上开着待审卡 {card['id']}，时间分不清，AI 字不落，待核"
    if not ai_iso:
        return f"格上开着待审卡 {card['id']}，读不到 AI 裁定的时间，AI 字不落，待核"
    if card["t"] > ai_iso:
        return f"待审卡 {card['id']} 在 AI 裁定之后开／重开／动过（{card['t']}），AI 字不落，等卡上定"
    return None


def ai_card_after(v: dict, cards: dict) -> str | None:
    """AI 级的字遇到开着的待审卡：卡的最后动作（开／重开／补候选）晚于 AI 裁定＝有人看过、拿不准，AI 字不落；
    卡早于 AI 裁定（且批已复核，别处核）照落；卡时间读不出＝分不清，也不落。返回理由或 None（WYG 12-24）。"""
    if v.get("_level") != "ai" or not isinstance(v.get("u"), int):
        return None
    c = cards.get((_vnorm(v.get("_vol")), int(v["u"]))) or cards.get((_vnorm(v.get("_vol")), _cell_norm(v.get("a"))))
    if not c:
        return None
    return card_blocks_ai(c, iso(v["ts"]))


#: 「这条是人裁」：level=human，或会员读者票被 editor 确认过（level=reader 且 confirmed=1，按 human 算）。text_decision 的口径在 Worker service/decision.ts
HUMAN_COND = "(level = 'human' OR (level = 'reader' AND confirmed = 1))"
OWNER_COND = "level = 'human'"          # 本人人裁（不含读者被 editor 确认的行）


# ── 中心库读 ────────────────────────────────────────────────────────────────────

def book_names(db, ws: str) -> list[str]:
    """工作区的册名（``books/<册>.yaml``）。"""
    return sorted(r["src_path"][6:-5] for r in q(db, "SELECT src_path FROM source_files WHERE ws = ? AND src_path LIKE 'books/%'", [ws])
                  if r["src_path"].endswith(".yaml"))


def ledger_names(db, ws: str) -> set[str]:
    return {r["src_path"][len("feedback/uid/"):-6] for r in
            q(db, "SELECT src_path FROM source_files WHERE ws = ? AND src_path LIKE 'feedback/uid/%'", [ws])}


def ledger_u_sets(db, ws: str, vols) -> dict[str, set[int]]:
    """各册身份账里发过的全部 u（含已作废的）；账读不到的册不进结果（不拦）。读法同推库闸 ``pending_u_gate``。"""
    import json as _json
    out: dict[str, set[int]] = {}
    for vol in sorted({v for v in vols if v}):
        allu: set[int] = set()
        path = f"feedback/uid/{vol}.jsonl"
        rows = q(db, "SELECT raw FROM uid_ledger WHERE ws = ? AND src_path = ?", [ws, path])
        for r in rows:
            try:
                d = _json.loads(r["raw"])
            except (ValueError, TypeError):
                continue
            if isinstance(d, dict) and d.get("kind") == "uid_ledger":
                allu |= {int(x) for x in (d.get("map") or {}).values()}
                allu |= {int(x["u"]) for x in d.get("lineage") or [] if isinstance(x, dict) and "u" in x}
        out[vol] = allu          # 账存在但读不出任何 u 也要进结果（空集）：classify 据此拒绝，不当「没读到账＝不核」放行
    return out


def ledger_sha_maps(db, ws: str, vols) -> dict[str, dict[int, dict[str, set[int]]]]:
    """各册身份账里「页 → {cells_sha → 该行 map 里的 u 集}」（含历史行，``for_sha`` 别名行也算：它的 u 取自主行）。
    票带 ``page_sha`` 时据此核：投票当时那页的状态在账里有没有、票的 u 在不在那一行里（CV4 12-22）。账读不到的册不进结果（不核）。"""
    import json as _json
    out: dict[str, dict[int, dict[str, set[int]]]] = {}
    for vol in sorted({v for v in vols if v}):
        pages: dict[int, dict[str, set[int]]] = {}
        for r in q(db, "SELECT raw FROM uid_ledger WHERE ws = ? AND src_path = ?", [ws, f"feedback/uid/{vol}.jsonl"]):
            try:
                d = _json.loads(r["raw"])
            except (ValueError, TypeError):
                continue
            if isinstance(d, dict) and d.get("kind") == "uid_ledger" and d.get("cells_sha") and d.get("page") is not None:
                pages.setdefault(int(d["page"]), {}).setdefault(str(d["cells_sha"]), set()).update(
                    int(x) for x in (d.get("map") or {}).values())
        out[vol] = pages
    return out


def page_sha_not_in_ledger(v: dict, vol: str | None, ledger_sha: dict | None) -> str | None:
    """票带 ``page_sha``（投票当时那页的状态戳）就核：账里同页同戳的行有、且票的 u 在那一行 map 里才过；否则只拒这一张，
    原因含「页状态账里没有」。没带戳（旧票）、册没读到账＝不核，行为同旧。"""
    ps = v.get("page_sha")
    if not (isinstance(ps, str) and ps.strip()) or ledger_sha is None or vol not in ledger_sha:
        return None
    try:
        page = int(str(v.get("a") or "").split(":")[0])
    except ValueError:
        return None
    from .web_sha import resolve_ledger_page_sha
    page_map = ledger_sha[vol].get(page, {})
    hit = resolve_ledger_page_sha(ps, page_map)
    if hit is None:
        return f"页状态账里没有（page_sha={ps[:24]}，第 {page} 页；投票当时的切分没入账，不借现行格）"
    us = page_map[hit]
    if isinstance(v.get("u"), int) and v["u"] not in us:
        return f"页状态账里这一行没有 u={v['u']}（page_sha={hit[:24]}，第 {page} 页）"
    return None


def ledger_retired_sets(db, ws: str, vols) -> dict[str, set[int]]:
    """各册身份账里已退役（并入别格 into／没了 gone）且现行 map 里不在的 u。重切换包后旧单上的格会进这里：
    票若投在这种 u 上，投票人看到的是旧包的框（SJ 史記 30:2:7:10，12-05 截断图上的票 12-20 才被落进 book-text）。读不到账的册不进结果。"""
    import json as _json
    out: dict[str, set[int]] = {}
    for vol in sorted({v for v in vols if v}):
        live: set[int] = set()
        gone: set[int] = set()
        rows = q(db, "SELECT raw FROM uid_ledger WHERE ws = ? AND src_path = ?", [ws, f"feedback/uid/{vol}.jsonl"])
        for r in rows:
            try:
                d = _json.loads(r["raw"])
            except (ValueError, TypeError):
                continue
            if isinstance(d, dict) and d.get("kind") == "uid_ledger":
                live |= {int(x) for x in (d.get("map") or {}).values()}
                gone |= {int(x["u"]) for x in d.get("lineage") or [] if isinstance(x, dict) and "u" in x and ("into" in x or x.get("gone"))}
        out[vol] = gone - live
    return out


def ledger_cells(db, ws: str, vols, lines_out: dict | None = None) -> dict[str, dict[int, str]]:
    """各册身份账现行的 u → 格号（页:列:格，不带册前缀）：每页取最后一行（不算别名行），同 ``Ledger.current``。
    12-22 后汉书 01 撤回换包后账与 book-text 有 12 格键位错位：u 同、格号不同，票按哪边认格都可能错位（GM4/GM2）。读不到账的册不进结果。"""
    import json as _json
    out: dict[str, dict[int, str]] = {}
    for vol in sorted({v for v in vols if v}):
        last: dict[int, dict] = {}
        rows = q(db, "SELECT raw FROM uid_ledger WHERE ws = ? AND src_path = ? ORDER BY src_line", [ws, f"feedback/uid/{vol}.jsonl"])
        for r in rows:
            try:
                d = _json.loads(r["raw"])
            except (ValueError, TypeError):
                continue
            if isinstance(d, dict) and d.get("kind") == "uid_ledger" and lines_out is not None:
                lines_out.setdefault(vol, []).append(d)            # 页闸（page_gate）要整册账行，顺手留下，不多读库
            if isinstance(d, dict) and d.get("kind") == "uid_ledger" and not d.get("view") and int(d.get("page") or 0) > 0:
                last[int(d["page"])] = d
        cells: dict[int, str] = {}
        for _, d in sorted(last.items()):
            for k, u in (d.get("map") or {}).items():
                cells.setdefault(int(u), k.split(":", 1)[1] if ":" in k else k)
        out[vol] = cells
    return out


def ledger_cell_mismatch(v: dict, bt_a: str | None, cells: dict[int, str] | None) -> str | None:
    """身份账里这个 u 现行的格号 ≠ book-text 里这个 u 的格号：不落（任何档），列进报告交人看。
    账与文本两边对同一个 u 指的不是同一格（换包撤回、重切后账没跟上等），按 u 落字会落到错的位置或让票的所见对不上。
    账里没这个 u（已退役）由 ``stale_sheet`` 管；读不到账不核。
    12-23 起人裁事件补落（--from-batch）和点名落字（--cell-file）也核：后汉书／汉书／三国志书文 u 与账有 1.4 万格错位（WYG），只按 u 会落到隔壁格（GM4）。"""
    if not cells or not bt_a or not isinstance(v.get("u"), int):
        return None
    la = cells.get(int(v["u"]))
    if la is not None and la != bt_a:
        from .ops.uid_book_diff import same_slot
        if same_slot(la, bt_a):
            return None            # 同格位、同 u：整格／半格写法不同（:2 对 :2a），按 u 落书文里那一格（12-28）
        return f"身份账里 u {v['u']} 在 {la}，book-text 里在 {bt_a}（账与文本格号不一致，不落，等对齐）"
    return None


def _look_event_ok(ws: str, vol, u, eid: str, char: str) -> tuple[bool, str]:
    """放行行的事件核对：库里读得到该 id，是该格当前有效（时间最晚）的 human confirm，值＝放行字。读不到＝不放行。"""
    try:
        from .decisions_client import DecisionsClient
        rows, _ = DecisionsClient().list_page(ws, book=str(vol), u=int(u))
    except Exception as e:  # noqa: BLE001
        return False, f"库里读不到（{type(e).__name__}）"
    hs = [r for r in rows if r.get("level") == "human" and r.get("kind") == "confirm"]
    if not hs:
        return False, "该格库里没有 human confirm"
    last = max(hs, key=lambda r: str(r.get("ts") or ""))
    if last.get("id") != eid:
        return False, f"该格当前有效的 human 事件是 {last.get('id')}，不是放行行的 {eid}（有更晚人裁或事件号不对）"
    if last.get("value") != char:
        return False, f"事件的字是「{last.get('value')}」，放行行是「{char}」"
    return True, ""


def cell_file_a_mismatch(v: dict, bt_a: str | None) -> str | None:
    """点名表（--cell-file）给了「格号」列：u 和格号两样都要对上 book-text 现文本，对不上就不落（WYG 12-23，三史书文 u 与账错位）。
    格号可带册前缀（册:页:列:格）；没给格号的行不核（只按 u，老用法）。"""
    if not str(v.get("item") or "").startswith("cell-") or not v.get("a") or not bt_a:
        return None
    a = str(v["a"])
    a = a.split(":", 1)[-1] if a.count(":") == 3 else a
    from .ops.uid_book_diff import same_slot
    if a != bt_a and not same_slot(a, bt_a):
        return f"点名表格号 {v['a']} ≠ book-text 里 u {v.get('u')} 的格号 {bt_a}（u 与格号对不上，不落，转待审）"
    return None


def _suffix(a: str) -> tuple[str, str]:
    """格号末段的夹注后缀：``8:21a`` → (``8:21``, ``a``)；没有后缀 → (原样, "")。"""
    m = re.match(r"^(.*?\d)([a-z]?)$", a)
    return (m.group(1), m.group(2)) if m else (a, "")


def vote_cell_mismatch(v: dict, bt_a: str | None, *, siblings=None, box_same: bool | None = None) -> str | None:
    """票上的格号 ≠ book-text 里这个 u 现在所在的格号：不落、列出来看、票不标已消费（GM2 12-25，协调者令；后汉书 03:127 卡 u22463 在 7:3，
    书文里 u22463 现在在 7:2、7:3 是 u22464——用户看的是 7:3 的图，字却会落到 7:2）。字档、切分档一视同仁；不自动改落到 u 所在格，先列出来人看。
    格号可带册前缀（册:页:列:格）；票没带格号的不核。``GUJI_LAND_VOTE_A_CHECK=0`` 关（缺省开）。
    夹注后缀：a 对 b 一律拦（左右半格是两个字）；**一边有后缀、一边没有**（卡 ``8:21a``、书文 ``8:21``，只是写法不同）仅当 ``siblings``（书文这册全部格号）
    里这个位次没有另一半格、且 ``box_same``（卡的框与书文这格的框是同一处）为真才放行，否则拦（12-25 待审线补充）。"""
    if not _waive.refuse_off("GUJI_LAND_VOTE_A_CHECK") or not v.get("a") or not bt_a:
        return None
    a = str(v["a"])
    a = a.split(":", 1)[-1] if a.count(":") == 3 else a
    if a == bt_a:
        return None
    (va, vs), (ba, bs) = _suffix(a), _suffix(bt_a)
    if va == ba and bool(vs) != bool(bs) and siblings is not None and box_same:
        if not any(x != bt_a and _suffix(x)[0] == ba for x in siblings):
            return None
    return f"票的格号 {v['a']} ≠ book-text 里 u {v.get('u')} 现在的格号 {bt_a}（票所见的格和 u 现在指的格不是同一个，不落、不标已消费，列出来看）"


def stale_sheet(v: dict, bt_a: str | None, retired: set[int] | None) -> str | None:
    """票所见的单是不是旧包的（不是现行 main 包／book-text 现行切分）：是就返回理由，票不落、转人审。
    ① 票的 u 已在身份账退役（重切后格没了或并进别格）——任何档都拦；
    ② 切分档（cut／jiazhu／main）：票上格号 ≠ book-text 现行这个 u 的格号——切分判断依赖框，格号变了说明框变了。
    字档（char）u 认格，格号变（同框改号）不拦。"""
    if v.get("_from_event"):
        return None
    if retired and isinstance(v.get("u"), int) and int(v["u"]) in retired:
        return f"票的 u {v['u']} 已在身份账退役（重切换包后格没了或并入别格，票所见是旧包的单）"
    if v.get("choice") in ("cut", "jiazhu", "main") and bt_a and v.get("a") and str(v["a"]) != str(bt_a):
        return f"切分档票所见格号 {v['a']} ≠ book-text 现行 {bt_a}（旧包的单，框已变）"
    return None


def _lvl_ok(v: dict, ws: str | None = None) -> bool:
    return (v.get("_cf_level") or v.get("_level")) != "ai" or _land_stop.ai_allowed(ws, v.get("vol"), v.get("u"), v.get("char"))


def card_boxes(db, ws: str, pairs) -> dict[tuple, dict | None]:
    """票所见的卡版本 (item_id, ver) → 该版本出卡时存的框 box（没存＝None）。按 item_id 分块、一次 json_each，不 LIKE。
    pending_items 是历史行，同 (item, ver) 取 rev／行号最大的一行。"""
    want = {(i, str(v)) for i, v in pairs if i and v is not None}
    out: dict[tuple, dict | None] = {}
    best: dict[tuple, tuple] = {}
    for ch in chunks(sorted({i for i, _ in want}), 200):
        for r in q(db, "SELECT item_id, ver, rev, src_line, json_extract(raw, '$.box') AS box FROM pending_items WHERE ws = ? "
                       "AND item_id IN (SELECT value FROM json_each(?))", [ws, json.dumps(ch)]):
            k = (r["item_id"], str(r["ver"]))
            if k not in want:
                continue
            key = (r["rev"] or 0, r["src_line"] or 0)
            if k not in best or key > best[k]:
                best[k] = key
                b = r["box"]
                try:
                    b = json.loads(b) if isinstance(b, str) else b
                except ValueError:
                    b = None
                out[k] = b if isinstance(b, dict) else None
    return out


def current_items(db, ws: str, ids) -> dict[str, dict]:
    """条目现行版本：同 item_id 取 rev 最大、同 rev 取行号最大的一行。

    读法（GM4 12-23）：pending_items 没有 (ws,item_id) 索引（pending_items_item 以 src_path 打头），
    `item_id IN (…)` 只走 ws 前缀＝每 90 个 id 整读该 ws 全部历史行（12-22 23Z/12-23 00Z 读量高峰的嫌疑）。
    先读小表 pending_live（open/resolved 的现行行，按 ws 前缀只有几千行）；pending_live 里没有的（已关等）
    合并成**一次** json_each 查询回历史表，最多整读一次该 ws，而不是 N/90 次。"""
    out: dict[str, dict] = {}
    want = sorted(set(ids))
    if not want:
        return out
    for ch in chunks(want, 500):
        for r in q(db, "SELECT item_id, ver, state, u, src_path, src_line, rev FROM pending_live WHERE ws = ? "
                       "AND item_id IN (SELECT value FROM json_each(?))", [ws, json.dumps(ch)]):
            k = r["item_id"]
            if k not in out or (r["rev"], r["src_line"]) > (out[k]["rev"], out[k]["src_line"]):
                out[k] = r
    miss = [i for i in want if i not in out]
    if miss:
        for r in q(db, "SELECT item_id, ver, state, u, src_path, src_line, rev FROM pending_items WHERE ws = ? "
                       "AND item_id IN (SELECT value FROM json_each(?))", [ws, json.dumps(miss)]):
            k = r["item_id"]
            if k not in out or (r["rev"], r["src_line"]) > (out[k]["rev"], out[k]["src_line"]):
                out[k] = r
    return out


def human_by_book_u(db, ws: str, us=None, names=None, only_owner: bool = False) -> dict[tuple, dict]:
    """**公共函数**：读中心库人裁，每个（册, u）取最新一条 confirm（level=human，ts 最大）。键＝（册名, u）。

    u 只在一册内唯一，**只按 u 联接会把别册同号的人裁配上**（GM3/GM4/SJ 都踩过，#1896）：各线统计、核对人裁一律调这个，不要自写联接。
    ``us`` 给就只查这些 u（分批、走 u 索引）；缺省（None）取这个工作区全部带 u 的人裁，大库慎用、能给 us 就给。
    册名取格号的册段，按 ``names``（工作区册名，缺省读库）归到册名，别名也认。
    返回值每项含 id、u、ts、book、k（目标格号）、shape（人裁字）、v。"""
    if names is None:
        names = book_names(db, ws)
    # 12-12 起读 text_decision（老 events 的 confirm 已回填）；k 取原事件的格号（_ev.target.key，没补零），没有（网站新写）才用 cell_key
    sel = ("SELECT id, u, ts, book, COALESCE(json_extract(extra, '$._ev.target.key'), cell_key) AS k, value AS shape, kind AS v, level, submitted_by AS by_, confirmed, confirmed_by, batch, consumed_ver, json_extract(extra, '$._ev.target.anchor.source_rev') AS src_rev, COALESCE(json_extract(extra, '$._ev.p.vote_ts'), json_extract(extra, '$.vote_ts')) AS vts, COALESCE(json_extract(extra, '$.reading'), json_extract(extra, '$._ev.p.reading')) AS reading "
           f"FROM text_decision WHERE ws = ? AND {OWNER_COND if only_owner else HUMAN_COND}")
    if us is None:
        batches = [(f"{sel} AND u IS NOT NULL", [ws])]
    else:
        batches = [(f"{sel} AND u IN ({','.join('?' * len(ch))})", [ws, *ch]) for ch in chunks(sorted(us))]
    out: dict[tuple, dict] = {}
    from .account_registry import batch_holds
    held = batch_holds("human_batch_hold", ws)         # 登记表机制 human_batch_hold：暂缓的批（如全唐文 user-authorized/AGY 647 行）不当人裁取字，事件本身不动、带到期日
    for sql, params in batches:
        for r in q(db, sql, params):
            if held and r.get("batch") in held:
                continue
            if r.get("level") == "reader" and anon_self_confirmed(r):          # 匿名号自己确认自己的票不算人裁（CV0 12-23）
                continue
            if r.get("reading"):        # 人裁带文意栏时取文意栏（混用字组：刻形「巳」文意「已」书文落「已」；12-28 殿本 30 格误按 shape 改回），唯一取法见 review.latest_human
                from .review.latest_human import effective_value
                r["raw_shape"] = r["shape"]
                r["shape"] = effective_value(r["shape"], {"reading": r["reading"]})
            pre = str(r.get("k") or "").split(":", 1)[0] or str(r.get("book") or "")
            vol = (book_of_prefix(pre, names) if names else None) or pre
            key = (vol, int(r["u"]))
            cur = out.get(key)
            if cur is None:
                r["ties"] = []
                out[key] = r
                continue
            # 赢家按 (ts, id) 定序（12-27 GM3：原先 ts >= 同时刻取 SQL 返回顺序最后一条，顺序不固定，
            # 并列副本 x／x~q／x~q~r 换一次赢家就互相被标 superseded）。同 ts 同字的副本记进赢家的 ties，互不算取代。
            if ((r["ts"] or ""), str(r["id"])) > ((cur["ts"] or ""), str(cur["id"])):
                r["ties"] = [t for t in cur.get("ties", []) if (r["ts"] or "") == (cur["ts"] or "") and r.get("shape") == cur.get("shape")]
                if (r["ts"] or "") == (cur["ts"] or "") and r.get("shape") == cur.get("shape"):
                    r["ties"].append(cur["id"])
                out[key] = r
            elif (r["ts"] or "") == (cur["ts"] or "") and r.get("shape") == cur.get("shape"):
                cur.setdefault("ties", []).append(r["id"])
    return out


def admin_stale_same_ballot(v: dict, det: dict) -> bool:
    """staff 会员（reviewer／editor／admin，见 voter.STAFF_ROLES）投的读者票（level=reader 且尚未 confirmed）、
    框与列已核过（char_only=True，只是旧账字陈旧）、且书文现字已等于票字：可安全回填 confirmed=1 / consumed=1，
    不动书文，好让 settle-sync 自然关单。reader 与匿名票一律不自动回填。"""
    td = v.get("_td")
    if not isinstance(td, dict) or not td.get("id") or not td.get("ws"):
        return False
    if td.get("confirmed") or str(td.get("level") or "") != "reader":
        return False
    if not det.get("char_only"):
        return False
    if v.get("choice") in NOCHAR_CHOICES or v.get("choice") == "figure":
        return False
    from .voter import STAFF_ROLES, is_member
    return bool(is_member(v.get("voter")) and str(v.get("role") or "").lower() in STAFF_ROLES)


def nothing_to_write(apply: bool, ready: list, cf_same: list, extra: list | None = None) -> bool:
    """干跑，或既没有要落的票、也没有「书文已是这个字、事件照写」的点名格或待回填 confirmed/consumed 的 admin 同字票：不写事件、直接返回结果。"""
    return not apply or not (ready or any(v.get("_vol") for v in cf_same) or extra)


human_by_u = human_by_book_u      # 旧名（#1896 以前的调用点）


# ── 读票、分流 ──────────────────────────────────────────────────────────────────

from .textid import WS_ALIAS  # noqa: E402,F401  旧工作区名 → 书 ID（共用，见 textid）


def event_votes(db, ws: str, batches: list[str], include_ai: bool = False) -> list[dict]:
    """``--from-batch``：已在库的人裁事件（confirm、level=human、带 u、有 shape）当作「已落事件的票」，只核 book-text 补落字。"""
    cond = "(level IN ('human', 'ai') OR (level = 'reader' AND confirmed = 1))" if include_ai else HUMAN_COND   # include_ai：AI 级 confirm 也补落（GM4 12-17）
    ids = [b for b in batches if b.startswith(("w_", "evt_"))]               # w_…／evt_… 是决定 id：按 id 落单条（evt_ 是 AI 放行行，GM2 12-22 补）
    bts = [b for b in batches if not b.startswith(("w_", "evt_"))]
    rows = q(db, "SELECT id, book, u, ts, level, batch, value AS shape, submitted_by AS by_, confirmed, confirmed_by, COALESCE(json_extract(extra, '$._ev.target.key'), cell_key) AS k, json_extract(extra, '$._ev.target.anchor.page_sha') AS page_sha, CASE WHEN json_extract(extra, '$.basis') = 'glyph_wenyi' THEN extra ELSE json_patch(json_remove(extra, '$._ev'), COALESCE(json_extract(extra, '$._ev.p'), '{}')) END AS pj, json_extract(extra, '$.basis') AS basis "
                 f"FROM text_decision WHERE ws = ? AND {cond} AND kind = 'confirm' AND (batch IN ({','.join('?' * len(bts)) or 'NULL'}) OR id IN ({','.join('?' * len(ids)) or 'NULL'}))", [ws, *bts, *ids])
    # pj：from-events 写库时 _ev.p 只留 v／shape／level／by／channel／note，ctx、wenyi、vision_reads 在 extra 顶层；文意＋字形通道的夹注格要读到这些证据才核得了，所以取整个 extra。其他 basis：extra 顶层的证据（ctx、machine、ref、cand、basis_class 等）并进 _ev.p，同名键以 _ev.p 为准（12-25 KX：log.append 写的夹注点名批在库里 _ev.p 被裁成 v／shape／level／by／channel／note，读不到 ctx＝半格一律被拦；闸仍自己核包里的整理本／机器首选）
    out = []
    drops: dict[str, list[str]] = {}          # 读回用：库里有、但在进「待落票」前就被挡掉的行（原因 → 行 id）。数对不上时要能说清去哪了（GM2 12-23）

    def drop(why, r):
        drops.setdefault(why, []).append(str(r["id"]))
    event_votes.last_total = len(rows)
    event_votes.last_drops = drops
    for r in rows:
        if r["u"] is None or not r["shape"]:
            drop("无 u 或无字", r)
            continue
        from .review.latest_human import effective_value
        r["shape"] = effective_value(r["shape"], r.get("pj"))    # 混用字组（己已巳…）书文落文意栏，不按刻形改回去（同上面读人裁的取法；12-29）
        if r.get("level") == "reader" and anon_self_confirmed(r):          # 同上
            drop("匿名读者自确认", r)
            continue
        if str(r.get("batch") or "").startswith("revert-"):            # 撤回事件（--revert-file 写的）记的是改回后的字，不是要落的 AI 裁定
            drop("撤回事件不当落字票", r)
            continue
        by = str(r.get("by_") or "")
        from .ai_hold import held
        if held(ws, r.get("batch"), r.get("level"), vol=r.get("book"), u=r.get("u"), char=r.get("value")):                  # 暂不落的 AI 批次（AI单格放行.tsv 里的格放过）（tools/dianjiao/ai_hold，QTW 12-22）；人裁不拦
            drop("暂不落AI批次", r)
            continue
        if r.get("level") == "ai":                                    # AI 级优先认结构化自证（basis_class 等，如 3a 文意裁定）；历史无依据老批仍只认已复核批或本书自审
            from .ai_hold import ai_auto_landable, is_reviewed
            if not is_reviewed(ws, r.get("batch")) and not ai_auto_landable(ws, r)[0]:
                from .ai_hold import self_reviewed
                _ok_sr, _ = self_reviewed(ws, str(r["book"]), r.get("u"), str(r.get("shape") or ""), key=r.get("k"), p=r.get("pj"))
                if not _ok_sr:                                       # 书线本书自审登记的格（默认关，GUJI_SELF_REVIEW=1）：只放清单里的格，记 ai 级
                    drop("AI批次未列入已复核批", r)
                    continue
                r["_selfrev"] = True
        from .ai_hold import blocked_human
        if blocked_human(ws, str(r["book"]), int(r["u"])):          # 按格挡住的人裁（不落人裁格.tsv）：只拦落字，记录不改
            drop("不落人裁格", r)
            continue
        from .ai_hold import is_jiazhu_key, jiazhu_ai_paused, jiazhu_ai_allowed, jiazhu_batch_open
        if r.get("level") == "ai" and is_jiazhu_key(r.get("k")) and jiazhu_ai_paused():   # 夹注格（a/b）AI 放行暂停落字（GM3 12-22）；点名批次只决定「哪批可以走」，每格仍过代码检查（GM2 12-23 审）
            from .ai_hold import jiazhu_batch_cell_ok, jiazhu_ai_hard_stop
            if jiazhu_ai_hard_stop():                                 # 暂停文件写 stop：夹注格 AI 一格都不落（CV0 12-24 728）
                drop("夹注格(a/b)AI全停", r)
                continue
            ok_, why_ = (jiazhu_batch_cell_ok(str(r["shape"]), r.get("pj"), batch=r.get("batch")) if jiazhu_batch_open(r.get("batch"))
                         else jiazhu_ai_allowed(str(r["shape"]), r.get("pj")))
            if not ok_:
                drop("夹注格(a/b)AI放行暂停", r)
                continue
        if r.get("level") == "ai":                                   # AI不落格.tsv（按格号排除）：与 collect 同口径（GM4 12-23 查出 land-web 不查这张表，两条路口径不一致）
            from .ai_hold import ai_no_land_cells
            _k = str(r.get("k") or "")
            _k = _k.split(":", 1)[1] if _k.count(":") >= 3 else _k
            from .ai_hold import ai_no_land_us
            if _k in ai_no_land_cells(ws, str(r["book"])) or (r.get("u") is not None and int(r["u"]) in ai_no_land_us(ws, str(r["book"]))):
                drop("AI不落格", r)
                continue
        if r.get("level") == "ai":                                   # 已撤放行的 AI 字（撤放行格.tsv）：带 --include-ai 也不落
            from .ai_hold import retracted
            if r["shape"] in retracted(ws, str(r["book"])).get(int(r["u"]), ()):
                drop("已撤放行", r)
                continue
        if r.get("level") == "ai":                                   # 没有合法 basis_class 的老 AI 事件＝无依据，不落（与 v0.1 首发、换包同一判断 launch.v01.is_unbacked_ai_char；夹注半格另过 §25）（GM3 12-27）
            from .launch.v01 import is_unbacked_ai_char
            from . import ai_hold as _ah
            _exc = bool(r.get("_selfrev"))                                  # 书线看图自审登记的格
            if not _exc and _ah.CELL_RELEASE is not None:                    # AI单格放行.tsv 逐格登记的例外（书＋册＋u＋字）放过
                try:
                    _exc = bool(_ah.CELL_RELEASE(ws, r["book"], r["u"], r["shape"]))
                except (OSError, ValueError, KeyError):
                    _exc = False
            if not _exc and is_unbacked_ai_char({"value": r["shape"], "extra": r.get("pj"), "cell_key": r.get("k")}, r["shape"], r["u"], set()):
                drop("AI事件无依据(无basis_class或夹注不过§25)", r)
                continue
        if by.startswith("anon:") and by[5:] not in owner_anon_map():     # anon:<线名> 是脚本／成员号，不是用户本人（SJ 12-05）：不当人裁落
            drop("anon:线名非人裁", r)
            continue
        key = str(r.get("k") or "")
        out.append({"item": r["id"], "vol": r["book"], "a": key.split(":", 1)[-1], "u": int(r["u"]), "char": r["shape"], "page_sha": r.get("page_sha"), "pj": r.get("pj"), "_level": r.get("level"), "_basis": r.get("basis") or "", "_selfrev": bool(r.get("_selfrev")),
                    "choice": "char", "_from_event": True, "_no_event": True, "_by": by,
                    "ts": int(dt.datetime.fromisoformat(r["ts"].replace("Z", "+00:00")).astimezone(dt.timezone.utc).timestamp() * 1000)})
    return out


SRC_RE = re.compile(r"^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.:-]+)?$")        # 线名／用途（同 x-guji-src 格式）；会员号、匿名号不许混进来


def _read_cells(path) -> list[dict] | None:
    """点名表：册、u、字、格号（可空）、出处、**human_ref（可选，cmsg_ 消息号或 GUJI- 票，人裁级凭据）**、**级别（ai／human／reader）**、**来源（线名／用途）**、批（可空）。
    级别与来源必填：落字同时写带 u 的事件（level 照实记，AI 判的只能记 ai，不因走这条命令变人裁）；level=human 须有出处（用户原话／evt／卡号）。
    reader＝读者级（非用户本人的网站读者／匿名票，书线看图核过）：也须有出处，且只在书文现字已等于票字时补一条读者级事件，不改书文（12-24，匿名老票 25 格）。"""
    if not path:
        return None
    import csv
    out = []
    with open(path, encoding="utf-8", newline="") as f:
        for n, r in enumerate(csv.DictReader(f, delimiter="\t"), 2):
            lv = (r.get("级别") or "").strip().lower()
            src = (r.get("来源") or "").strip()
            prov = (r.get("出处") or "").strip() or None
            if lv not in ("ai", "human", "reader"):
                raise SystemExit(f"点名表第 {n} 行：「级别」必填，只认 ai／human／reader（AI 判的写 ai，读者／匿名票写 reader），现为 {lv!r}")
            if not SRC_RE.match(src) or src.lower().startswith(("member", "anon")):
                raise SystemExit(f"点名表第 {n} 行：「来源」必填，写线名／用途，ASCII（如 GM2/fill-gap），不许是会员号／匿名号，现为 {src!r}")
            if lv in ("human", "reader") and not prov:
                raise SystemExit(f"点名表第 {n} 行：级别={lv} 必须写「出处」（用户原话的时间与位置／evt_／卡号／看图结论文件）")
            href = (r.get("human_ref") or "").strip() or None          # 可选列 human_ref：用户原话消息号 cmsg_… 或 Jira 票 GUJI-n（人裁级的写入凭据，写入闸 human_origin 只认它）
            if href and not re.match(r"^(cmsg_[0-9A-Za-z]{10,}|GUJI-\d+|evt_[0-9A-Za-z_-]{6,})$", href):
                raise SystemExit(f"点名表第 {n} 行：human_ref 只认用户消息号（cmsg_…）或 Jira 票（GUJI-n）、原始点选事件号（evt_…），现为 {href!r}")
            ent = {"vol": r["册"], "u": int(r["u"]), "char": r["字"], "prov": prov, "a": (r.get("格号") or "").strip(),
                   "level": lv, "src": src, "batch": (r.get("批") or "").strip() or None, "human_ref": href}
            bc = (r.get("依据类别") or "").strip()                      # 可选列（只对 AI 级）：看图以外的依据类别（六类之一）＋说明；没有这两项的 AI 行不能填 □，事件也关不了待审卡
            note = (r.get("依据说明") or "").strip()
            if bc and lv == "ai":
                from . import basis_class as BC
                if not BC.valid_class(bc):
                    raise SystemExit(f"点名表第 {n} 行：「依据类别」只认 {'、'.join(BC.ALL_CLASSES)}，现为 {bc!r}")
                if bc in BC.NEEDS_QUOTE and not ("「" in note and "」" in note):
                    raise SystemExit(f"点名表第 {n} 行：依据类别「{bc}」要在「依据说明」里用「…」引出原文")
                ent["basis_class"] = bc
                ent["basis_note"] = note
            ps = (r.get("page_sha") or r.get("页状态戳") or "").strip()        # 可选列：判字时那页的状态戳（账里该页现行行的 cells_sha）；有就按「有戳比」核页状态，不再按时间比（GM3 12-28，三国志 65 格）
            if ps:
                ent["page_sha"] = ps
            out.append(ent)
    return out



def _base_who(v: dict, voter: str, level: str) -> str:
    if is_owner_vote(v):
        return "owner"
    if level == "reader" or is_reader_vote(v):
        return "reader"
    if is_member(voter):
        return "member"
    return "anon"


def vote_prov(v: dict, level: str) -> dict:
    """网站票／点选事件的 payload.prov（prov/1）。依据通道 human，blind 读票里的盲看标记、没有写 null（不许猜）。"""
    from . import prov as _prov
    who = _base_who(v, str(v.get("voter") or ""), level)
    extra = {"who": who}
    if v.get("_script"):                  # 脚本代写（整簇点选落字、会员票同步）：who=script，原票的类别放 orig_who（只记类别）；现在没有调用方打这个标记，留作接口
        extra = {"who": "script", "orig_who": who}
    blind = v.get("blind") if isinstance(v.get("blind"), bool) else None
    return _prov.build_prov([_prov.src("human", v.get("char"), indep=True, **extra)], by="human", blind=blind, view="image",
                            cands=v.get("cands") if isinstance(v.get("cands"), (list, tuple, str)) else None)


def cell_event_rows(votes: list[dict], ts: str, source_revs: dict | None = None) -> list[dict]:
    """点名落字的事件（cv 事件信封，同 event_rows 的 target 形状）：id 由（册,u,字,级别,来源,出处）定，重跑同 id 幂等不重复；
    level／by 照点名表记（by＝来源线名）；channel=cell_file；actor 按级别（human→user，ai→model）。"""
    out = []
    for i, v in enumerate(votes, 1):
        a = v.get("_bt_a") or v.get("a") or ""
        page, col, slot = A_RE.match(a).groups()[:3]
        eid = "evt_cf_" + hashlib.sha256(json.dumps([v["_vol"], int(v["u"]), v["char"], v["_cf_level"], v["_cf_src"], v.get("prov")], ensure_ascii=False).encode()).hexdigest()[:20]
        batch = v.get("_cf_batch")
        p = {"v": "confirm", "shape": v["char"], "level": v["_cf_level"], "channel": "cell_file", "by": v["_cf_src"],
             "source": "点名落字（land-web --cell-file）" + (f"；出处 {v['prov']}" if v.get("prov") else ""), "note": v.get("prov") or ""}
        if v["_cf_level"] in ("human", "reader"):       # 人裁级点名落字带出处结构字段 human_ref（decisions_client.human_origin_problem 只认它；只验格式）：名单行自带，或从出处文字里取消息号／Jira 票
            import re as _re
            _m = _re.search(r"cmsg_[0-9A-Za-z]{10,}|GUJI-\d+", str(v.get("human_ref") or "") or str(v.get("prov") or ""))
            if not _m:
                _m = _re.search(r"evt_[0-9A-Za-z_-]{6,}", str(v.get("human_ref") or "") or str(v.get("prov") or ""))   # 原始点选事件号／批号：写入闸到事件库核本人点过这格
            if _m:
                p["human_ref"] = _m.group(0)
            _c = _re.search(r"cg_[0-9A-Za-z_]{6,}", str(v.get("prov") or ""))
            if _c and not _m:
                p["cluster"] = _c.group(0)              # 整簇点选的簇 id（点选记录键，写入闸 human_origin 认非空 cluster）
            _a = _re.search(r"https://claude\.ai/artifact/[0-9A-Za-z_-]+", str(v.get("prov") or ""))
            if _a and not _m and not _c and "点选" in str(v.get("prov") or ""):   # 只提一句对照页链接的不算点选
                p["artifact"] = _a.group(0)             # 点选页链接（点选记录键 artifact，写入闸 human_origin 认链接；QTW 12-28，CV0 要求点选页回收自动带凭据）
        if v["_cf_level"] == "ai":
            p["basis"] = "cell_file"      # AI 级点名落字的 basis 登记代码（config/ai_basis.json；出处在 note，GM3 12-28）
            if v.get("_cf_basis_class"):   # 依据类别与闸从现行包读到的整理本字／机器首选（对账关卡按 basis_class＋ref／machine 认第二依据）
                p["basis_class"] = v["_cf_basis_class"]
                if v.get("_cf_basis_note"):
                    p["basis_note"] = v["_cf_basis_note"]
                for _k in ("ref", "machine", "cand_scores"):
                    if v.get(f"_cf_{_k}"):
                        p[_k] = v[f"_cf_{_k}"]
        from . import prov as _prov
        p["prov"] = _prov.build_prov([_prov.src("unknown", v["char"], indep=False, backfill=True)], by="model", blind=None, view="none")   # 点名落字：事后点名，不是判定当时的记录（GM3 12-27）
        if "整簇" in (v.get("prov") or "") or "整簇" in str(batch or "") or "cluster" in str(batch or ""):
            p["not_gold"] = True            # 整簇点选不当逐格真值（CV0 12-24 规定；12-27：--cell-file 写入的整簇票原先没带，cf-variant-clicks-1224 共 30 条漏认）
        rev = (source_revs or {}).get(v["_vol"])
        out.append({"actor": "user" if v["_cf_level"] in ("human", "reader") else "model", "batch": batch, "id": eid, "kind": "confirm", "payload": p,
                    "reviewer": v["_cf_src"], "seq": i, "source_format": "server",
                    "target": {"anchor": {"u": int(v["u"]), **({"source_rev": rev} if rev is not None else {})},
                               "book": v["_vol"], "col": int(col), "key": f"{v['_vol']}:{a}", "page": int(page), "slot": int(slot),
                               "step": "char_decide", "unit": "cell"},
                    "ts": ts})
    return out


def _pj_dict(pj) -> dict:
    if isinstance(pj, str):
        try:
            pj = json.loads(pj)
        except ValueError:
            return {}
    return pj if isinstance(pj, dict) else {}


def _pj_basis(pj) -> str:
    if isinstance(pj, str):
        try:
            pj = json.loads(pj)
        except ValueError:
            return ""
    return str((pj or {}).get("basis") or "") if isinstance(pj, dict) else ""


def iso(ms) -> str:
    return dt.datetime.fromtimestamp(int(ms) / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _landable_voter(v: dict) -> bool:
    voter = str(v.get("voter") or "")
    return is_member(voter) or voter in owner_anon_map() or is_anon_hex(voter)


def latest_votes(rows: list[dict]) -> list[dict]:
    """每条目取最新一张票；但后到的匿名票（不落）不盖住先到的成员／本人票：有成员／本人票就取其中最新的（GM4 12-18，脉经 2 册 5:2:7）。"""
    by_item: dict[str, list[dict]] = {}
    for r in rows:
        v = r.get("value") or {}
        if v.get("item"):
            by_item.setdefault(v["item"], []).append(v)
    out = []
    for vs in by_item.values():
        from .feedback.web_votes import drop_undone_pair_votes
        vs = drop_undone_pair_votes(vs)           # 先按投票人处理整簇撤销：甲撤自己的 pair 票，不盖乙的票（总管 12-24）
        if not vs:
            continue
        vs.sort(key=lambda x: (int(x.get("ts") or 0), 1 if x.get("via") == "pair_undo" else 0))     # 同一时刻时「撤销整簇点选」排在后面（Web 12-24）；fetch_ballots 已把 t（点选时刻）换进 ts；没有 t 的旧票照旧
        mine = [x for x in vs if _landable_voter(x)]
        out.append((mine or vs)[-1])
    return out


def undone_pair_votes(rows: list[dict]) -> list[dict]:
    """被同一投票人撤销的整簇票（via=pair，之后有同人同条目的 pair_undo）：已落字的要撤回，所以单独列出。"""
    from .feedback.web_votes import drop_undone_pair_votes, is_cluster_vote
    by_item: dict[str, list[dict]] = {}
    for r in rows:
        v = r.get("value") or {}
        if v.get("item"):
            by_item.setdefault(v["item"], []).append(v)
    out = []
    for vs in by_item.values():
        kept = {id(x) for x in drop_undone_pair_votes(list(vs))}
        out += [x for x in vs if is_cluster_vote(x) and id(x) not in kept]
    return out


def classify_undone(p: dict, cur: str | None, prior: dict | None, same=lambda a, b: a == b) -> str:
    """被撤销的整簇票现在要不要撤回：书文还是点选的字、且其后没有更晚且字不同的人裁 → 待撤回；否则写明为什么不动。"""
    if cur is None:
        return "书文里找不到这格（格号变了？），不动"
    if not same(cur, p.get("char") or ""):
        return "书文现字不是点选的字（没落或已被改），不用撤回"
    if prior and ruling_ts(prior) > iso(p.get("ts") or 0) and prior.get("shape") != p.get("char"):
        return "其后有更晚的别的人裁，不动"
    return "待撤回"


def vote_payload(v: dict) -> dict:
    from .feedback.web_votes import payload_of
    from .feedback.web_votes import vote_char
    from .feedback.web_votes import vote_approx, vote_worn
    return payload_of(v.get("choice") or "char", vote_char(v), v.get("alt") or "", v.get("unk") or "", vote_worn(v), vote_approx(v)) or {}


def is_reader_vote(v: dict) -> bool:
    """这张票是读者票（text_decision 里 level=reader 被 editor 确认的行，或票上 role=reader／_td 是 reader 级）。"""
    td = v.get("_td") if isinstance(v.get("_td"), dict) else {}
    return v.get("_level") == "reader" or v.get("role") == "reader" or td.get("level") == "reader"


def is_owner_vote(v: dict) -> bool:
    """这张票是 Sheldon 本人投的（登记的本人会员号／匿名号，或事件的提交人记成本人）：他在改自己以前的裁定，照旧以最新的为准。"""
    voter = str(v.get("voter") or "")
    return voter in member_codes() or voter in anon_ids() or voter in owner_anon_map() or is_owner_by(v.get("_by")) \
        or is_owner_by(f"member:{voter}") or is_owner_by(f"anon:{voter}")


def owner_gated_vote(v: dict) -> bool:
    """要对本人人裁的票：读者票；另加 ``GUJI_STAFF_NO_OVERRIDE_OWNER=1`` 时，editor／reviewer／admin 的会员票也一律不盖本人人裁（缺省关）。
    用户 12-25 20:14Z 在 GM4 项目卡上选「所有书都按最新的走」（cmsg_011JpjHKnSssr3vWRrBWnBVd1zyy2ahDqKuEWCisinhzZh）：editor 票与本人裁定不同时按时间最新的一票走，
    取代 19:48Z 那条；所以缺省不拦 staff 票，由 classify 的「票早于已有人裁，让位」按时间判（用户后投盖会员先投，会员后投盖用户先投）。"""
    if is_reader_vote(v):
        return True
    from .voter import STAFF_ROLES
    return os.environ.get("GUJI_STAFF_NO_OVERRIDE_OWNER") == "1" and v.get("role") in STAFF_ROLES


def reader_vs_owner(v: dict, prior: dict | None) -> str | None:
    """读者票遇到不同的 Sheldon 本人人裁（库里 level=human，不是读者确认行）：不落，进待核清单并报出来（殿本 01:88:6:6b，12-22）。
    不论谁早谁晚——读者票不能盖本人人裁。字相同（同一回事）不算冲突。"""
    if prior and owner_gated_vote(v) and not is_owner_vote(v) and prior.get("level") == "human" and not same_ruling(prior, v):
        return f"读者票与 Sheldon 本人人裁 {prior.get('id')}（{prior.get('shape') or prior.get('v')}）不同，不落，待核"
    return None


def ruling_ts(pr: dict | None) -> str:
    """已有人裁「是什么时候定的」：用原票时刻（事件载荷 vote_ts，land-web 写的人裁带它），没有才用行的 ts。
    行 ts 是落库／写事件的时刻，代恢复、重写、补依据生成的行更晚，拿它和后来的票比会把先投的裁定当成更晚的（用户 12-25 20:14Z「按最新的走」，GM2 复审补）。"""
    pr = pr or {}
    return str(pr.get("vts") or pr.get("ts") or "")


def same_ruling(prior: dict, v: dict) -> bool:
    """库里人裁与这张票裁的是同一回事：给字的比字（shape），不给字的比 v。"""
    if v.get("choice") in NOCHAR_CHOICES:
        # 网站「认不出」(unrec) 的写入载荷是 figure，但读者票行原样存的是 kind=unrec：两边按 figure 比，否则这张票自己的行被当成「不同的已有人裁」让位，永远落不下去（脉经 2 册 u3927，MJ 12-28）
        _n = lambda k: "figure" if k == "unrec" else k  # noqa: E731
        return _n(prior.get("v")) == _n(vote_payload(v).get("v")) and not prior.get("shape")
    if v.get("no_glyph_lib") is True and not prior.get("no_glyph_lib"):    # 新票勾了「磨损、污渍」，已有人裁没标：不算同一回事，要补写
        return False
    if (v.get("approx") is True) != bool(prior.get("approx")):               # 「异体字形」勾选与已有人裁不一致：勾了补写，去掉勾选＝撤标记（12-25）
        return False
    return prior.get("shape") == v.get("char")


def u_not_in_book(vol: str | None, u, ledger_u: dict[str, set[int]] | None) -> str | None:
    """**u 属于这一册的硬校验**（GM 痛点 #2：u 只在册内唯一，别册同号会串）。``ledger_u`` 是 :func:`ledger_u_sets` 的结果；
    给了（不是 None）就必须核：册的账没读到 u、或 u 不在这册账里，一律拒（返回理由），不再「账读不到就放行」。
    ``ledger_u is None`` 只给单测／不连库的调用用。"""
    if ledger_u is None or vol is None:
        return None
    if vol not in ledger_u:
        return f"册 {vol} 的身份账没读到（不放行 u {u}）"
    if int(u) not in ledger_u[vol]:
        return f"票的 u {u} 不在册 {vol} 的身份账里（跨册串号？）"
    return None


def text_char_for_norm(norm, ch: str, level: str = "ai", lc_keys=None) -> tuple[str, str | None]:
    """票字 ``ch`` 要写进书文的字：是本书归一表的键就写归一后的字（local_check 的 F-OV-19 不许 char 里出现非本书码位的键，一格不合格把整册退回）。
    事件仍记原票字（调用方只改 ``to``）。→ (书文字, 不落的理由｜None)。``level``：``human``＝用户本人／editor 等会员的票，``reader``／``ai``。
    - 明确归一的键（不在暂不归一、拆判豁免里，或在「书码位优先于拆判豁免」表里）：不分级别都写归一字。
    - 暂不归一／拆判豁免的键：human 票照原字落（同旧行为），只在原字过不了 local_check（``lc_keys``＝book-text 码位表里本册的键）时才剔这一格；
      reader／ai 票一律只剔这一格，点名。"""
    if not norm or not ch:
        return ch, None
    target = norm.map.get(ch)
    if target is None or target == ch:
        return ch, None
    from .codepoint_canon import canon_release, force_pairs
    if (ch, target) in force_pairs():
        return target, None
    out = canon_release(ch, norm, level="ai")
    if out and out != ch:
        return out, None
    if level == "human" and (lc_keys is None or ch not in lc_keys):
        return ch, None                           # 暂不归一／拆判豁免，用户或会员点的原字照落（旧行为）；原字不触 F-OV-19 才落
    why = (f"票字「{ch}」是本书归一表的键（归一为「{target}」），但这一对暂不归一／拆判豁免，{level} 票不能自动改写"
           + ("，原字又过不了 local_check" if level == "human" else "") + "；直接落会让 local_check 整册退回，这一格不落，待书线定")
    return ch, why


def local_check_keys(wt: Path, text_id: str, stem: str) -> set | None:
    """book-text 码位表（scripts/codepoints.json）里本册的归一表的键＝local_check F-OV-19 会拒的字；读不到返回 None。"""
    try:
        cp = json.loads(_git(wt, "show", "HEAD:scripts/codepoints.json"))
    except Exception:  # noqa: BLE001
        return None
    m = dict(cp.get("default") or {})
    for bid in {text_id, bt_dir(text_id).rsplit("/", 1)[-1]}:
        b = (cp.get("books") or {}).get(bid) or {}
        vols = b.get("_vols")
        if vols and not any(str(stem).startswith(str(x)) for x in vols):
            continue
        for k, x in b.items():
            if k != "_vols":
                m[k] = x
    return {k for k, x in m.items() if x}


def classify(v: dict, vol: str | None, ledgers: set[str], item: dict | None, prior: dict | None,
             ledger_u: dict[str, set[int]] | None = None, ledger_sha: dict | None = None) -> str | None:
    """快道收不收这票：None＝收；否则是留给 collect 的理由。``ledger_u``（各册身份账发过的 u）给了就核 u 属于这一册
    （u 只在册内唯一，票的册段与 u 对不上＝跨册串号，GM2 12-06 总结可提升②）；该册没读到账的不核。"""
    if v.get("choice") not in FAST_CHOICES + NOCHAR_CHOICES:
        return f"档 {v.get('choice')}（快道不收）"
    if v.get("choice") in FAST_CHOICES and len(vote_char(v)) != 1:
        return "票上没有一个字"
    if (_aw := anon_old_blocked(v)):
        return _aw
    if not may_land(v):
        return f"读者票（role={v.get('role')}，不自动落字，等 editor 确认）"
    voter = str(v.get("voter") or "")
    if not is_member(voter) and voter not in owner_anon_map() and not is_anon_hex(voter):
        return "匿名票（cv 不按 u 钉 anon 人裁）"
    if voter not in owner_anon_map() and is_anon_hex(voter) and prior and not same_ruling(prior, v):
        return f"匿名票与已有人裁 {prior['id']} 不一致，不覆盖"
    if not isinstance(v.get("u"), int):
        return "票没带 u"
    if not A_RE.match(str(v.get("a") or "")):
        return "格号格式不对"
    if vol is None:
        return "册名对不上工作区的册"
    if vol not in ledgers:
        return "册没有身份账"
    why_u = u_not_in_book(vol, v["u"], ledger_u)
    if why_u:
        return why_u
    if item is None:
        return "库里没有这个条目"
    if item.get("state") == "closed":           # 已撤下（格没了／换单关掉）；resolved 的照收：人裁高于 AI 等别的结案
        return "条目已撤下（closed）"
    if item.get("state") == "withdrawn":        # 人工撤回的卡：上面的票不落字，进报告（Web 12-22）
        return "条目已撤回（withdrawn）：票不落字"
    if item.get("u") is not None and int(item["u"]) != int(v["u"]):
        return f"票的 u {v['u']} 与条目 u {item['u']} 不一致"
    if (why_sha := page_sha_not_in_ledger(v, vol, ledger_sha)):
        return why_sha
    if prior and ruling_ts(prior) >= iso(v["ts"]) and not same_ruling(prior, v):
        return f"票早于已有人裁 {prior['id']}，让位"
    return None


# ── book-text（部分克隆） ─────────────────────────────────────────────────────────

def bt_dir(text_id: str) -> str:
    return f"Book/{text_id[-3]}/{text_id[-2]}/{text_id[-1]}/{text_id}/default"


def _git(cwd, *args, check=True) -> str:
    p = vcs.git(cwd, *args, check=False, harden=False)
    if check and p.returncode:
        raise RuntimeError(f"git {' '.join(args[:3])} 失败：{(p.stderr or p.stdout).strip()[-400:]}")
    return p.stdout


def partial_clone(dest: Path, url: str = "https://github.com/open-guji/book-text") -> Path:
    """book-text 部分克隆：只要目录树，文件内容按需取。已有就只取最新 dev。"""
    if not (dest / ".git").exists():
        subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", "--depth", "1", "--single-branch",
                        "-b", "dev", url, str(dest)], check=True)
        _git(dest, "sparse-checkout", "set", "--no-cone", "/scripts/")
        _git(dest, "checkout", "-q", "dev")
    _git(dest, "fetch", "-q", "--depth", "1", "origin", "+refs/heads/dev:refs/remotes/origin/dev")
    _git(dest, "fetch", "-q", "--depth", "1", "origin", "+refs/heads/main:refs/remotes/origin/main")
    _git(dest, "checkout", "-q", "-B", "dev", "refs/remotes/origin/dev")
    _git(dest, "reset", "-q", "--hard", "refs/remotes/origin/dev")
    return dest


def sparse_vols(wt: Path, text_id: str, read: list[str], write: list[str] = ()) -> None:
    """稀疏检出：``read`` 的册只要 char.json（按 u 对格）；``write`` 的册要整册文件（改字、校验字跟改、升版）。"""
    d = bt_dir(text_id)
    top = d.rsplit("/", 1)[0]                   # 条目根的 manifest.json（default 是否 original 看它）、README 等
    pats = ["/scripts/", f"/{top}/*.json", f"/{top}/*.md", f"/{d}/index.json", f"/{d}/*.md"] + [f"/{d}/{s}.char.json" for s in read]
    if _land_stop.active():                      # 第四道（卡框比书文 cord 框）要 cord.json
        pats += [f"/{d}/{s}.cord.json" for s in read]
    pats += [f"/{d}/{s}.*" for s in write] + [f"/{d}/fig/{s}/" for s in write]
    _git(wt, "sparse-checkout", "set", "--no-cone", *pats)


def vol_stem(names: list[str], vol: str) -> str | None:
    """book-text 文件名里这一册的前缀（史記 02、全唐文 001、朱楓林集 001…）：按数字认。"""
    m = re.fullmatch(r"(?:vol|v)?0*(\d+)", vol)
    n = int(m.group(1)) if m else None
    for s in names:
        if s == vol or (n is not None and s.isdigit() and int(s) == n):
            return s
    return None


def u_index(char: dict) -> dict[int, dict]:
    out = {}
    for p in char.get("pages") or []:
        for c in p.get("columns") or []:
            for cell in c.get("cells") or []:
                if isinstance(cell.get("u"), int):
                    out[cell["u"]] = cell
    return out


AUTO_COMMIT_RE = re.compile(r"land-web|网站票快道|网站人裁定字|collect|收单|swap|换包|重放|replay|merge", re.I)


def later_edit(wt: Path, rel: str, u: int, since_iso: str, *, max_commits: int = 40) -> str:
    """控制台自动补落用（CV0 12-29）：``since_iso``（裁定时刻）之后这一格在书文里改过没有。"" ＝查清了、没改过；否则是不落的原因。
    和 ``manual_edit_since`` 不同：换包、批量改字都算改过；历史取不到、查不完也不落。"""
    try:
        _git(wt, "fetch", "-q", f"--shallow-since={since_iso}", "origin", "+refs/heads/dev:refs/remotes/origin/dev")
        _git(wt, "fetch", "-q", "--deepen=1", "origin", "+refs/heads/dev:refs/remotes/origin/dev")
        out = _git(wt, "log", f"--since={since_iso}", "--format=%H", "refs/remotes/origin/dev", "--", rel).split()
    except Exception:  # noqa: BLE001
        return "裁定后的书文历史取不到"
    if len(out) > max_commits:
        return "裁定后提交太多，查不完"

    def cell_c(rev: str) -> str | None:
        cell = u_index(json.loads(_git(wt, "show", f"{rev}:{rel}"))).get(int(u))
        return None if cell is None else (cell.get("c") or "")
    for h in out:
        try:
            new, old = cell_c(h), cell_c(h + "~1")
        except Exception:  # noqa: BLE001
            return "裁定后的书文历史取不到"
        if new != old:
            return f"裁定后书文改过这一格（{h[:10]}：{old or '无'}→{new or '无'}）"
    return ""


def is_auto_commit(subject: str) -> bool:
    """书文提交是不是自动落字／换包那一类。``fix(…)`` 开头的是人工修错字提交，哪怕标题里提到收单／land-web 也算手改
    （全唐文 #771「止住收单/land-web 回滚」）。"""
    return bool(AUTO_COMMIT_RE.search(subject)) and not subject.startswith("fix")


def manual_edit_since(wt: Path, rel: str, u: int, since_iso: str, to_char: str, *, max_commits: int = 40,
                      strict: bool = False, docs: dict | None = None) -> dict | None:
    """**手改守卫**（SJ 12-20：史記 30 册 2:7:10 被 12-05 的旧网站票回落成「第」，覆盖了 SJ 后来手改对的「十」）：
    旧裁定（``since_iso``）落字前查 book-text dev 在这之后有没有人改过这一格（按 u）。有一个不是自动流程（land-web／收单／换包／重放）
    的提交把这格改成了别的字（≠要落的字），就返回 ``{commit, subject, old, new}``，调用方把这格留给人（不落）。
    查不动（取不到历史、提交太多）：缺省返回 None＝不拦（新票的快道不能卡住）；``strict``（早先裁定重落）返回原因、不落。"""
    def unsure(why: str) -> dict | None:
        return {"commit": "", "subject": why, "old": "", "new": ""} if strict else None

    shallow = True
    try:
        shallow = _git(wt, "rev-parse", "--is-shallow-repository").strip() != "false"
        _git(wt, "fetch", "-q", f"--shallow-since={since_iso}", "origin", "+refs/heads/dev:refs/remotes/origin/dev")
        _git(wt, "fetch", "-q", "--deepen=1", "origin", "+refs/heads/dev:refs/remotes/origin/dev")      # 最早那个提交要有父，才比得出它改没改这格
    except Exception:  # noqa: BLE001 —— 裁定比 dev 头还新时 shallow-since 会报错，下面按历史够不够长再判
        pass
    try:
        if shallow and not _git(wt, "log", "-1", "--format=%H", f"--until={since_iso}", "refs/remotes/origin/dev").strip():
            return unsure("书文历史取不到裁定时刻")
        out = _git(wt, "log", "--reverse", f"--since={since_iso}", "--format=%H\t%s", "refs/remotes/origin/dev", "--", rel).strip()
    except Exception:  # noqa: BLE001
        return unsure("书文历史取不到")
    rows = [r.split("\t", 1) for r in out.splitlines() if r.strip()]
    if not rows:
        return None
    if len(rows) > max_commits:
        return unsure(f"裁定后提交太多（{len(rows)} 个），查不完")

    seen = {} if docs is None else docs       # 同一文件多格共用解析结果

    def cell_c(rev: str) -> str | None:
        k = (rev, rel)
        if k not in seen:
            try:
                seen[k] = u_index(json.loads(_git(wt, "show", f"{rev}:{rel}")))
            except Exception:  # noqa: BLE001
                return None
        cell = seen[k].get(int(u))
        return None if cell is None else (cell.get("c") or "")
    for h, subj in rows:
        if is_auto_commit(subj):
            continue
        new, old = cell_c(h), cell_c(h + "~1")
        if new is None or old is None or new == old:
            continue
        if new != to_char:
            return {"commit": h[:10], "subject": subj[:60], "old": old, "new": new}
    return None


def ruling_times(text_id: str, vol: str, us: set[int]) -> dict[int, tuple[str, str]]:
    """中心库现行人裁 ``{u: (裁定时刻, 字)}``（``human_by_book_u``，每个（册, u）最新一条）。"""
    db = _d1()
    got = human_by_book_u(db, ws_of(db, text_id), us=us)
    return {u: (str(r.get("ts") or ""), str(r.get("shape") or "")) for (v, u), r in got.items() if v == vol}


def hold_reverts(history: Path, rel: str, vol: str, items: list[tuple], u_of: dict, *, text_id: str,
                 vote_ts: dict | None = None, ai_ts: dict | None = None, same=None) -> tuple[list[tuple], list[tuple]]:
    """收单落字前的“裁定之后书文又改过就不落”（CV0 12-29 签，全唐文 028／045 被旧人裁改回）。

    ``items``＝``plan_edits`` 的 apply（格号, 现字, 要落的字, 来源）。现字空／□／〓 的格也查（人工故意留 □ 的不许旧批填回），
    只是查不清时照落，免得补阙字卡住。
    裁定时刻：本轮票取投票时刻；否则取中心库这个 u 最新人裁（字要相同，不同＝有更晚的别字人裁，不落）；AI 格取 AI 裁定时刻。
    用户在那次手改之后又裁了同一个字，裁定时刻更晚，照落。→ ``(照落, [(格号, 现字, 要落的字, 来源, 原因)])``。"""
    eq = same or (lambda p, q: p == q)
    check = [x for x in items if isinstance(u_of.get(x[0]), int)]
    if not check:
        return items, []
    try:
        rulings = ruling_times(text_id, vol, {u_of[x[0]] for x in check})
        err = ""
    except Exception as e:  # noqa: BLE001
        rulings, err = {}, f"读不到现行人裁（{type(e).__name__}）"
    held: dict[str, str] = {}
    docs: dict = {}
    for a, old, new, src in (x[:4] for x in check):
        blank = old in ("", "□", "〓")
        if err:
            if not blank:
                held[a] = err
            continue
        ruled = rulings.get(u_of[a])
        ai = str(src).startswith("AI")
        since = (vote_ts or {}).get(a)
        if not since and ruled and eq(ruled[1], new):
            since = ruled[0]
        if not since and ai:
            since = (ai_ts or {}).get(a) or (ruled[0] if ruled else "") or "2026-10-01T00:00:00Z"
        if not since and ruled and not blank:
            held[a] = f"有更晚的人裁是「{ruled[1]}」，这条旧裁定不落"
            continue
        if not since:
            since = "2026-10-01T00:00:00Z"      # 找不到裁定时刻：有过手改就不落
        me = manual_edit_since(history, rel, u_of[a], since, new, max_commits=200, strict=not blank, docs=docs)
        if me:
            held[a] = (f"裁定后 book-text 手改过（{me['commit']} {me['subject']}：{me['old']}→{me['new']}）" if me["commit"]
                       else me["subject"])
    return [x for x in items if x[0] not in held], [(*x[:4], held[x[0]]) for x in items if x[0] in held]


# ── 写事件 ──────────────────────────────────────────────────────────────────────

def vote_page_sha(v: dict) -> dict:
    """票里带的页状态戳 → ``{"page_sha": …}``（写进 ``target.anchor``，CV4／GM4 12-22）。

    戳是**投票当时**那页的状态（cv ``rulings.page_cells_sha`` 口径，含 ``@alt`` 备选状态），由出卡的待审条目带到网页、
    网页随票送回；这里**原样转抄**，不用落字当下的现行页状态去补——补了就把新状态盖到旧票上，核对（只认账里同戳的行）
    再也拦不住「票是对旧切分投的」。没带（旧票、条目没戳）或不是非空字符串就不写这个键，不写空串。"""
    ps = v.get("page_sha")
    return {"page_sha": ps} if isinstance(ps, str) and ps.strip() else {}


def seg_payload(v: dict) -> dict | None:
    """票上的「调整切分」（``seg``，seg/1，Sheldon 12-29）→ 事件 ``payload.seg``；没有、或形状不合法（边缘与 Worker 已校验过，这里再兜一次）返回 None。
    与选字同一权限：只有走到 ``event_rows`` 的票（能落字的）才记；「确认无字」票网页不带 seg。不改切分产物，草稿由 ``seg_land`` 出。"""
    sg = v.get("seg")
    if not isinstance(sg, dict) or v.get("choice") == "ai_confirm_none":
        return None
    from .seg_land import seg_shape_error
    if seg_shape_error(sg):
        return None
    keep = ("v", "mode", "space", "wh", "cells_sha", "from", "orig", "top", "bottom")
    return {k: sg[k] for k in keep if k in sg}


def seg_char_confirm_payload(v: dict, base: dict) -> dict | None:
    """切分档（cut／jiazhu／main）本人票自己点选／填的字 → 同格再落的一条 ``confirm``（level=human）的 payload；不满足返回 None。
    只认 ``pick_src`` 是 cand／alt／custom／symbol 且带一个字、投票人是用户本人（口径同 ``web_votes.vote_char``，默认带出的 machine／preselect 不算）。
    不含 damaged（那是「最像的字」猜测，不是读出的字，GM4 逐格定，12-24）。原来的 seg_defect 事件照写，切分问题照样进待修。"""
    from .feedback import web_votes as W
    ch = v.get("char") or ""
    if v.get("choice") not in W.SEG_CHOICES or len(ch) != 1 or v.get("pick_src") not in W.SEG_PICK_LAND or not W._is_owner_vote(v):
        return None
    cp = {k: base[k] for k in base if k not in ("v", "quality", "reason", "shape", "guess", "alt", "unk", "no_glyph_lib", "approx", "seg")}
    cp.update({"v": "confirm", "shape": ch, "note": (base.get("note") or ""), "via_seg_choice": v.get("choice")})
    return cp


def event_rows(votes: list[dict], batch: str, reviewer: str, ts: str, source_revs: dict | None = None, *, only_confirm: bool = False) -> list[dict]:
    """``source_revs``：{册: 页表 rev}，换过图源的册事件要带 ``anchor.source_rev``（RevGate；u 是现行切分上的，取现行 rev）。"""
    rid = "land-web-" + hashlib.sha256(json.dumps([(v["item"], v["ver"], v.get("char") or v.get("choice"), v["ts"]) for v in votes],
                                                   ensure_ascii=False).encode()).hexdigest()[:16]
    out = []
    extra: list[dict] = []
    for i, v in enumerate(votes, 1):
        page, col, slot = A_RE.match(v["a"]).groups()[:3]   # 叠格 .n 与同格号的整格共用 slot，key 里带 .n 区分
        _anon_other = is_anon_hex(v.get("voter")) and str(v.get("voter") or "") not in owner_anon_map()      # 非本人登记的匿名号：只记读者级（用户 12-24 只说「不冲突的落」，没说是本人投的；协调者 20:38Z），不写 by=sheldon
        p = {**vote_payload(v), "level": "reader" if _anon_other else "human", "channel": "web_vote",
             "by": owner_anon_map().get(str(v.get("voter") or "")) or ("web-anon-reader" if _anon_other else voter_by(v)),
             "source": f"网站精校意见（land-web）；意见来源 {voter_tag(v.get('voter'))[:16]}",
             "voters": {"anon": 0, "member": 1} if is_member(str(v.get("voter") or "")) else {"anon": 1, "member": 0}, "note": v.get("note") or "", "request_id": rid,
             "item": v["item"], "item_ver": v["ver"], "vote_ts": iso(v["ts"])}
        p["prov"] = vote_prov(v, p["level"])
        sg = seg_payload(v)
        if sg:
            p["seg"] = sg                       # 网站「调整切分」（seg/1，页坐标折线）：原样记进事件，seg_land 据此出整列钉草稿（Web 12-29）
        if v.get("via"):
            for _g in ("grp", "grp_n", "grp_shown"):
                if v.get(_g) is not None:
                    p[_g] = v[_g]                # 整簇点选的组信息跟着事件走（via=pair／pair_undo）
            p["via"] = str(v["via"])            # 网站「同字歸並」一次确认多格：每格仍是普通票，via=group，同组 t 相同（Web 12-22）
        if v.get("_overrides"):
            p["overrides"] = v["_overrides"]
        def _row(pl, eid, seq):
            return {"actor": "user", "batch": batch, "id": eid, "kind": "confirm", "payload": pl,
                    "reviewer": vote_reviewer(pl.get("by"), reviewer), "seq": seq, "source_format": "server",
                    "target": {"anchor": {"u": int(v["u"]), **({"source_rev": (source_revs or {})[v["_vol"]]}
                                                              if (source_revs or {}).get(v["_vol"]) is not None else {}),
                                          **vote_page_sha(v)},
                               "book": v["_vol"], "col": int(col), "key": f"{v['_vol']}:{v['a']}",
                               "page": int(page), "slot": int(slot), "step": "char_decide", "unit": "cell"},
                    "ts": ts}
        out.append(_row(p, f"evt_{batch}_{i:06d}", i))
        cp = seg_char_confirm_payload(v, p)
        if cp:                                  # 本人在切分档自己点选／填的字：同时落一条定字 confirm（原 seg_defect 事件保留，切分问题照样进待修）
            extra.append(_row(cp, f"evt_{batch}_{len(votes) + len(extra) + 1:06d}", len(votes) + len(extra) + 1))
    return extra if only_confirm else out + extra     # only_confirm：存量补账（seg_confirm_backfill）只要 confirm 行


def same_char_owner_events(ready: list[dict], batch: str, reviewer: str, ts: str, books_dir, prior: dict | None = None) -> list[dict]:
    """本人票（网站票行 ``_td``）票字＝书文现字、这轮不改文本的：返回带 ``anchor.source_rev`` 的 human confirm 行（换过图源的册才写）。
    选「空（无字）」类（choice 非 char）不在此列：它们要改书文，不能当同字处理。"""
    from ._cv import RevGate
    gate = RevGate(books_dir=books_dir)
    def _has_ev(v):          # 同（册,u）已有同字、带 source_rev 的 human 行：不再写（GM2 12-24）
        pr = (prior or {}).get((v.get("_vol"), int(v["u"]))) if isinstance(v.get("u"), int) else None
        return bool(pr and pr.get("level") == "human" and pr.get("shape") == v.get("char") and pr.get("src_rev") is not None)
    def _superseded(v):      # 同（册,u）已有更晚、字不同的人裁：旧票不补事件（票的字已被后来裁定取代）
        pr = (prior or {}).get((v.get("_vol"), int(v["u"]))) if isinstance(v.get("u"), int) else None
        return bool(pr and ruling_ts(pr) > iso(v["ts"]) and pr.get("shape") != v.get("char"))
    same = [v for v in ready if isinstance(v.get("_td"), dict) and not v.get("_changed") and not v.get("_no_event")
            and v.get("choice") == "char" and v.get("char") and is_owner_vote(v) and v.get("_vol") and gate.rev(v["_vol"]) is not None
            and not _has_ev(v) and not _superseded(v)]
    if not same:
        return []
    return event_rows(same, batch + "-sr", reviewer, ts, {v["_vol"]: gate.rev(v["_vol"]) for v in same}, only_confirm=False)


def nochar_unlanded(v: dict, cell: dict) -> bool:
    """本人票选了无字类（认不出／破损／确认无字），书文这格却还是实字：返回 True（land-web 不自动落，只列出）。
    ``确认无字``（ai_confirm_none）是确认本来就无字，书文是 □／〓 才算一致，同判。"""
    return bool(is_owner_vote(v) and v.get("choice") in NOCHAR_CHOICES and v.get("choice") != "figure"
                and (cell.get("c") or "") not in NOCHAR_CELL_CHARS and not cell.get("lacuna"))


def ballot_confirms(ready: list[dict]) -> dict[str, list[dict]]:
    """票本身就是 text_decision 里的一行（``_td``，12-13 起网站精校票存那里）：管理员以上的票核过，**确认这一行**
    （confirmed_by＝投票人会员号），不再另写一行人裁。→ ``{工作区: [{id, by}]}``。老 web_inbox 票没有 ``_td``，走原来的另写人裁。"""
    out: dict[str, list[dict]] = {}
    for v in ready:
        td = v.get("_td")
        if isinstance(td, dict) and td.get("id") and td.get("ws") and v.get("voter"):
            out.setdefault(str(td["ws"]), []).append({"id": str(td["id"]), "by": str(v["voter"])})
    return out


def consume_plan(ready: list[dict], decision_ids: dict[int, tuple[str, str]], landed: dict[str, dict], tvs: dict[str, str],
                 text_id: str) -> dict[tuple[str, str], list[str]]:
    """落完 book-text 后哪些决定可以标 consumed → ``{(工作区, consumed_ver): [决定 id]}``。

    ``decision_ids``：id(票) → (工作区, 决定 id)（票自己的行或这轮新写的人裁行）。
    要改字的格：这一册推成功（pushed／merged）才算；本来就一致的格：已经落着，直接算。认不出／破损／确认无字这类不改文本的：
    ver 记 ``no-text``（文本等重放，不是 land-web 的事）。1.x 册的 PR 还没合、没推成的，不标，下轮再来。"""
    out: dict[tuple[str, str], list[str]] = {}
    for v in ready:
        got = decision_ids.get(id(v))
        if not got:
            continue
        vol = v["_vol"]
        if v.get("choice") in NOCHAR_CHOICES and v.get("choice") != "figure":       # figure（不带 unk）同 collect 落 □，是改文本的
            ver = "no-text"
        else:
            if v.get("_changed") and (landed.get(vol) or {}).get("status") not in ("pushed", "merged"):
                continue
            ver = str(tvs.get(vol, "?"))
        out.setdefault((got[0], ver), []).append(got[1])
    return out


SKELETON_KEY = "land_web_skeleton"
_SKELETON_PREFIXES = ("books/", "config/", "feedback/")


def _refuse_real_workspace(data: Path) -> None:
    """骨架目录每趟重置状态（base 清空）。若 ``--root`` 指到了真工作区（基准里有骨架不会拉的路径），
    清空基准会让之后推库报「本机文本已变」（史記 12-23：base 只剩 44 条）。认出来就拒，不动它。"""
    f = data / ".central-state.json"
    if not f.is_file():
        return
    try:
        st = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if st.get(SKELETON_KEY):
        return
    other = [k for k in (st.get("base") or {}) if not str(k).startswith(_SKELETON_PREFIXES)]
    if other:
        raise SystemExit(f"land-web 的骨架目录 {data.parent} 看着是真工作区（状态基准里有 {len(other)} 个骨架不会拉的文件，如 {other[0]}），"
                         "拒绝重置它的 .central-state.json；--root／GUJI_LAND_WEB_ROOT 请指向专用目录（缺省 ~/land-web）")


def skeleton(ws: str, ws_dir: Path, db) -> Path:
    """只拉 ``books/`` 的骨架工作区（push --only 要的：workspace.yaml、册配置）。"""
    from .datastore.workcopy import data_dir
    # 骨架的数据目录固定放 <root>/data-home（ws_dir＝<root>/ws/<ws>），不落到环境里的 GUJI_DATA_HOME／默认 ~/.guji-data/main：
    # 那是同工作区 id 的真副本共用的目录，写骨架状态会让之后 `guji db pull` 把全部文件当「改了没推」（12-27 夜跑后汉书 34、全唐文 250 个文件）。
    # land-web.run 已设同一个目录；decision_consume 等不经 run 的调用方靠这里隔离。
    old_home = os.environ.get("GUJI_DATA_HOME")
    os.environ["GUJI_DATA_HOME"] = str(Path(ws_dir).parent.parent / "data-home")
    try:
        return _skeleton_body(ws, ws_dir, db, data_dir)
    finally:
        if old_home is None:
            os.environ.pop("GUJI_DATA_HOME", None)
        else:
            os.environ["GUJI_DATA_HOME"] = old_home


def _skeleton_body(ws: str, ws_dir: Path, db, data_dir) -> Path:
    from .datastore import gitmode
    repo = gitmode.local_repo(ws)
    if repo is not None:
        # 书仓为真源的书（git 模式）：不建 D1 骨架，骨架目录直接指向本机书仓，之后 db pull／push --only 都走 git
        if ws_dir.is_symlink() or ws_dir.exists():
            import shutil
            shutil.rmtree(ws_dir) if ws_dir.is_dir() and not ws_dir.is_symlink() else ws_dir.unlink()
        ws_dir.parent.mkdir(parents=True, exist_ok=True)
        ws_dir.symlink_to(repo, target_is_directory=True)
        return repo
    ws_dir.mkdir(parents=True, exist_ok=True)
    (ws_dir / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
    (ws_dir / "workspace.yaml").write_text(q(db, "SELECT raw FROM workspaces WHERE ws = ?", [ws])[0]["raw"], encoding="utf-8")
    data = data_dir(ws_dir)
    data.mkdir(parents=True, exist_ok=True)
    _refuse_real_workspace(data)
    # 每趟重置状态：全局 rev＝库里此刻最新（push --only 的守卫只看这之后范围内有没有人改过；rev 0 会撞「整批导入」）
    from .datastore.changes_tables import REV_HEAD_EXPR
    rev = q(db, f"SELECT {REV_HEAD_EXPR} AS r")[0]["r"]
    (data / ".central-state.json").write_text(json.dumps({"ws": ws, "rev": int(rev), "base": {}, SKELETON_KEY: True}), encoding="utf-8")
    have = {r["src_path"] for r in q(db, "SELECT src_path FROM source_files WHERE ws = ? AND src_path IN "
                                         "('config/codepoints.yaml', 'config/book_defaults.yaml', 'config/volume_fold_hold.jsonl')", [ws])}
    _guji(["db", "pull", "--force", "-w", str(ws_dir), "--only", "books/", *sorted(have)])   # 骨架只读，--force：状态每趟重置     # 码位表（校验字跟改按归一比）
    # 12-28：记下「中心库登记了哪些码位表」，之后 charnorm.required_norm 对不上就停（原先读不到＝悄悄逐字面比）
    from .charnorm import NORM_MARKER, group_ref_of
    expected = sorted(p for p in have if p.endswith("codepoints.yaml") or p.endswith("book_defaults.yaml"))
    bd = data / "config" / "book_defaults.yaml"
    gref = group_ref_of(bd.read_text(encoding="utf-8")) if bd.is_file() else None
    if gref:    # 配置组的码位表（优先级最低一层，cv 读；12-28 起 charnorm 也读）：把组版本文件放进骨架，并列入「该有」
        rows = q(db, "SELECT raw FROM files WHERE ws = ? AND src_path = ?", [f"group-{gref[0]}", f"config/group/v{gref[1]}.yaml"])
        if rows:
            gp = data / "config" / "group" / f"v{gref[1]}.yaml"
            gp.parent.mkdir(parents=True, exist_ok=True)
            gp.write_text(rows[0]["raw"], encoding="utf-8")
            expected.append(f"config/group/v{gref[1]}.yaml")
    (data / NORM_MARKER).write_text(json.dumps({"expected": sorted(expected)}), encoding="utf-8")
    return data


def ensure_decisions(ws_dir: Path, vols=()) -> None:
    """1.x 册落字前补齐人裁账（text_decision → 数据目录 feedback/decisions）。骨架只拉 books/，不带决定表；
    swap.booktext 的 1.x 守卫（require_human）读不到人裁就拦（殿本 01 册 12-22：云端一直 guard-stop）。
    守卫本身保留：拉了仍读不到时照拦，这里只在拉失败时报出册号。"""
    try:
        _guji(["db", "pull", "--force", "-w", str(ws_dir), "--only", "feedback/events"])
    except RuntimeError as e:
        print(f"[land-web] 补人裁账失败（册 {','.join(sorted(vols))}）：{str(e)[:300]}；守卫仍会拦", flush=True)


HUMAN_READ_FLOOR = 0.4      # 读到的人裁格数 / 中心库人裁格数 的下限：低于它按「没读全」拦（12-22 殿本 01 册实测读到约 0.56：改了切分的旧格按 source_rev 不采信，属正常）


def center_human_cells(data: Path, vol: str) -> set[str]:
    """中心库（本机刚拉的决定表）该册定字人裁涉及的格号集合（册段统一成 vol 的写法）：
    ``<vol>.jsonl`` 里 level=human 的 confirm，加三位册段文件（``00<vol>.jsonl``）里被会员确认的网站票（level 仍写 reader、confirmed=1）。值须是单字。"""
    out: set[str] = set()
    from .human_follow import spelling_files
    for f, ballots in spelling_files(data, vol):
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            v = r.get("value")
            from .human_follow import is_valid_human_row
            ok = is_valid_human_row(r, ballots)
            if r.get("kind") == "confirm" and ok and isinstance(v, str) and len(v) == 1 and r.get("cell_key"):
                out.add(f"{vol}:{str(r['cell_key']).split(':', 1)[1]}")
    return out


from .human_follow import human_u_follow  # noqa: E402,F401  —— 12-23 挪到底层模块（collect 也用，避免成环）


def human_ledger_problem(vol: str, center: set[str], read: dict | None, floor: float = HUMAN_READ_FLOOR) -> str | None:
    """1.x 落字前核人裁账读全了没有；有问题返回原因（含册号与两边条数），没问题 None。
    读不到、中心库有人裁而读到 0、读到的比中心库的少过 ``floor``、读到的格中心库里没有的占多数，一律拦。"""
    if read is None:
        return f"册 {vol}：读不到人裁账（没装 cv 或没有决定表）"
    n_c, n_r = len(center), len(read)
    if n_c and n_r == 0:
        return f"册 {vol}：中心库有定字人裁 {n_c} 格，守卫读到 0 格"
    if n_c and n_r < n_c * floor:
        return f"册 {vol}：中心库定字人裁 {n_c} 格，守卫只读到 {n_r} 格（低于 {int(floor * 100)}%）"
    stray = [a for a in read if f"{vol}:{a}" not in center]
    if n_r and len(stray) > n_r * 0.5:
        return f"册 {vol}：读到的 {n_r} 格里 {len(stray)} 格中心库没有（决定表没拉齐？）"
    return None


def _guji(args: list[str], env=None) -> str:
    p = subprocess.run([*GUJI, *args], capture_output=True, text=True, env={**os.environ, **(env or {})})
    if p.returncode:
        raise RuntimeError(f"guji {' '.join(args[:3])} 失败：{(p.stderr or p.stdout).strip()[-800:]}")
    return p.stdout


# ── 主流程 ──────────────────────────────────────────────────────────────────────

BOOK_TEXT_REPO = "open-guji/book-text"


def one_x_allowed(allow_1x, vol: str) -> bool:
    """``allow_1x``：True＝所有 1.x 册都落；册名集合＝只这些册（定时轮按书配，如殿本 01、02、03、05）。"""
    if isinstance(allow_1x, (set, frozenset, list, tuple)):
        return vol in set(allow_1x)
    return bool(allow_1x)


def _gh(args: list[str]) -> subprocess.CompletedProcess:
    import shutil
    gh = shutil.which("gh")
    if not gh:
        return subprocess.CompletedProcess(args, 127, "", "没有 gh")
    return subprocess.run([gh, *args], capture_output=True, text=True)


def open_1x_pr(vol: str) -> str | None:
    """``swap/<册>-1x`` 上还开着的 PR（投 dev）：有就返回地址；确认没有返回空串；**查询失败返回 None**（调用方这册本轮跳过，
    不能当成「没有」去删分支，GM2 12-06 审 #2004）。"""
    owner = BOOK_TEXT_REPO.split("/")[0]
    p = _gh(["api", f"repos/{BOOK_TEXT_REPO}/pulls?state=open&base=dev&head={owner}:swap/{vol}-1x", "--jq", "[.[].html_url]"])
    if p.returncode:
        return None
    try:
        urls = json.loads(p.stdout or "null")
    except ValueError:
        return None
    if not isinstance(urls, list):
        return None
    return urls[0] if urls else ""


def branch_1x_state(vol: str) -> str | None:
    """``swap/<册>-1x`` 分支现状：``absent``（没有）｜``merged``（分支头就是某个已合 PR 的头，可安全删）｜
    ``unsafe``（有不属于已合 PR 的提交，不能删也不能往上推）｜None（查询失败）。"""
    owner = BOOK_TEXT_REPO.split("/")[0]
    r = _gh(["api", f"repos/{BOOK_TEXT_REPO}/git/ref/heads/swap/{vol}-1x", "--jq", ".object.sha"])
    if r.returncode:
        return "absent" if "404" in (r.stderr or r.stdout) or "Not Found" in (r.stderr or r.stdout) else None
    sha = r.stdout.strip()
    if not sha:
        return None
    r = _gh(["api", f"repos/{BOOK_TEXT_REPO}/pulls?state=closed&base=dev&head={owner}:swap/{vol}-1x&per_page=100",
             "--jq", "[.[] | select(.merged_at != null) | .head.sha]"])
    if r.returncode:
        return None
    try:
        heads = json.loads(r.stdout or "[]")
    except ValueError:
        return None
    if sha in heads:
        return "merged"
    return "merged" if branch_content_in_dev(vol, sha) else "unsafe"


def branch_content_in_dev(vol: str, sha: str, max_files: int = 40) -> bool:
    """``swap/<册>-1x`` 比 dev 多出来的提交，改到的每个文件在分支头和 dev 头上内容（blob）相同＝内容已在 dev，按已合算
    （12-26：分支上的 land-web 提交 dev 上已有同样改动，因 SHA 不同被当未合，殿本 01 册约 14 小时落不了字；不按 SHA，按内容）。
    保守：查不到、文件太多、任何一个文件内容不同（含 dev 上更新过）都返回 False，仍按未合挡。
    返回 True 时分支上没有 dev 没有的内容，落字时 ``drop_1x_branch`` 删掉它再按 dev 重建是安全的。"""
    r = _gh(["api", f"repos/{BOOK_TEXT_REPO}/compare/dev...{sha}", "--jq", "[.status,.ahead_by,([.files[]?|[.filename,.status]])]|tojson"])
    if r.returncode:
        return False
    try:
        status, ahead, files = json.loads(r.stdout or "[]")
    except ValueError:
        return False
    if status not in ("ahead", "diverged", "identical", "behind") or ahead is None:
        return False
    if not ahead:
        return True
    if not files or len(files) > max_files:
        return False
    for path, fstat in files:
        a = _gh(["api", f"repos/{BOOK_TEXT_REPO}/contents/{path}?ref={sha}", "--jq", ".sha"])
        b = _gh(["api", f"repos/{BOOK_TEXT_REPO}/contents/{path}?ref=dev", "--jq", ".sha"])
        missing = lambda x: x.returncode and ("404" in (x.stderr or x.stdout) or "Not Found" in (x.stderr or x.stdout))   # noqa: E731
        if missing(a) and missing(b):
            continue
        if a.returncode or b.returncode or not a.stdout.strip() or a.stdout.strip() != b.stdout.strip():
            return False
    return True


def drop_1x_branch(vol: str) -> bool:
    """删掉已合 PR 留下的 ``swap/<册>-1x``（只在 ``branch_1x_state`` 确认是 merged 时删）。返回删没删成。"""
    if branch_1x_state(vol) != "merged":
        return False
    return _gh(["api", "-X", "DELETE", f"repos/{BOOK_TEXT_REPO}/git/refs/heads/swap/{vol}-1x"]).returncode == 0


def merge_1x_pr(url: str) -> tuple[bool, str]:
    """草稿 PR 转正、squash 合进 dev、删分支。返回（成没成，原因）。"""
    m = re.search(r"/pull/(\d+)", url or "")
    if not m:
        return False, f"认不出 PR 号：{url}"
    n = m.group(1)
    r = _gh(["pr", "ready", n, "-R", BOOK_TEXT_REPO])
    if r.returncode:
        return False, f"转正失败：{(r.stderr or r.stdout).strip()[-200:]}"
    r = _gh(["api", "-X", "PUT", f"repos/{BOOK_TEXT_REPO}/pulls/{n}/merge", "-f", "merge_method=squash"])
    if r.returncode:
        return False, f"合并失败：{(r.stderr or r.stdout).strip()[-200:]}"
    r = _gh(["api", f"repos/{BOOK_TEXT_REPO}/pulls/{n}", "--jq", ".head.ref"])
    if r.returncode == 0 and r.stdout.strip().startswith("swap/"):
        _gh(["api", "-X", "DELETE", f"repos/{BOOK_TEXT_REPO}/git/refs/heads/{r.stdout.strip()}"])
    return True, ""


SHA_MISS_ALARM = 3


def sha_miss_streak(root: Path, text_id: str, items: set[str]) -> list[str]:
    """页状态核不上的票按条目累计连续趟数（存 ``<root>/sha_miss.json``）：这一趟没再核不上的清零；
    连续 ``SHA_MISS_ALARM`` 趟以上的返回条目 id（要告警，不能一直静默）。只在 apply 的趟里记。"""
    f = Path(root) / "sha_miss.json"
    try:
        allc = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        allc = {}
    old = allc.get(text_id) or {}
    cur = {i: int(old.get(i, 0)) + 1 for i in items}
    allc[text_id] = cur
    try:
        Path(root).mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(allc, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return sorted(i for i, n in cur.items() if n >= SHA_MISS_ALARM)


def readback_counts(decided: int, filtered: int, fast: int, slow: dict, skipped: dict, drops: dict | None = None) -> dict:
    """落字读回之一（账平）：库里的裁定数＝已落或已同字＋各种「没落」原因的数；对不上就是静默丢了（殿本 12-02 五条 AI 裁定没落上三个月没人发现，GM2 12-23）。
    ``decided``＝读到的裁定行数，``filtered``＝被 --vols／--items／skip 筛掉的，``fast``＝进了待落的，``slow``／``skipped``＝各原因计数，``drops``＝读票时就挡掉的。"""
    nd = sum(len(v) for v in (drops or {}).values())
    parts = {"已进待落": fast, "没落(slow)": sum(slow.values()), "没落(已同字等)": sum(skipped.values()), "读票时挡掉": nd, "筛掉": filtered}
    unacc = decided - sum(parts.values())
    return {"decided": decided, "accounted": parts, "unaccounted": unacc, "ok": unacc == 0,
            "dropped_at_read": {k: len(v) for k, v in (drops or {}).items()}}


from .readback import readback_text  # noqa: E402,F401  —— 12-27 挪到底层模块（collect 也用，避免 collect→land_web 成环）


def run(text_id: str, *args, root: Path = Path.home() / "land-web", **kw) -> dict:
    """骨架的数据目录一律放 ``<root>/data-home``：不顺着环境里的 GUJI_DATA_HOME 落到别人的副本
    （数据目录＝$GUJI_DATA_HOME/<分支>/<工作区 id>，同工作区 id 的副本共用；史記 12-23：骨架把 SJ 新拉的 gdh_p 的 base 清空）。
    子进程（guji db pull／push）继承这个环境变量。"""
    root = Path(root)
    old = os.environ.get("GUJI_DATA_HOME")
    os.environ["GUJI_DATA_HOME"] = str(root / "data-home")
    try:
        return _run(text_id, *args, root=root, **kw)
    finally:
        if old is None:
            os.environ.pop("GUJI_DATA_HOME", None)
        else:
            os.environ["GUJI_DATA_HOME"] = old


#: 用户（本人／会员）投的「非字」票：切坏／认不出／残坏。不是字，但表明这格有问题；AI 字在这类票之后不落，除非切分已重切（GM3 12-25，CV0／协调者令）
from .human_follow import NONCHAR_TICKET_KINDS  # noqa: E402,F401


from .human_follow import drop_superseded, ledger_recut_after, nonchar_ticket_block  # noqa: E402,F401  共用判断（collect／换包同一把尺）


def nonchar_tickets_by_u(db, ws: str, us, names=None) -> dict[tuple, list]:
    """每个（册, u）上的用户非字票 [{kind, ts, page}]（level=human／reader，不论确认与否、不论谁投的），走 u 索引分批读；只给 AI 票用。"""
    if names is None:
        names = book_names(db, ws)
    out: dict[tuple, list] = {}
    ks = ",".join("'%s'" % k for k in (*NONCHAR_TICKET_KINDS, "confirm"))
    last_char: dict[tuple, str] = {}
    for ch in chunks(sorted(us)):
        sql = ("SELECT u, book, kind, ts, value AS val, COALESCE(json_extract(extra, '$._ev.target.key'), cell_key) AS k FROM text_decision "
               f"WHERE ws = ? AND level IN ('human', 'reader') AND kind IN ({ks}) AND u IN ({','.join('?' * len(ch))})")
        for r in q(db, sql, [ws, *ch]):
            parts = str(r.get("k") or "").split(":")
            pre = parts[0] or str(r.get("book") or "")
            vol = (book_of_prefix(pre, names) if names else None) or pre
            try:
                page = int(parts[1])
            except (IndexError, ValueError):
                page = None
            if r["kind"] == "confirm":               # 用户后来点了字：取用户最新一票，旧非字票不再拦（KX 12-25 查出 u4622 12-18 点「丘」被漏）
                if str(r.get("val") or "").strip():
                    last_char[(vol, int(r["u"]))] = max(last_char.get((vol, int(r["u"])), ""), str(r.get("ts") or ""))
                continue
            out.setdefault((vol, int(r["u"])), []).append({"kind": r["kind"], "ts": r.get("ts") or "", "page": page})
    return drop_superseded(out, last_char)


def route_event_vote(v: dict, prior: dict, owner_prior: dict, led_u, ai_cards: dict, reader_prior: dict, slow, slow_rows: list,
                     nc_prior: dict | None = None, recut=None) -> bool:
    """事件票（--from-batch／点名）逐票分流：True＝进快道落字，False＝留着（原因记进 slow／slow_rows）。从 _run 主循环原样挪出来，好直接测。
    本书自审的 AI 票（``_selfrev``）另加一条：同 u 已有读者票（本人未收单的、会员的）字不同就不落，读者票高于 AI。"""
    pr = prior.get((v["_vol"], int(v["u"]))) if v["_vol"] else None
    if v["_vol"] is None:
        slow["册名对不上工作区的册"] += 1
    elif (why_u := u_not_in_book(v["_vol"], v["u"], led_u)):
        slow[why_u] += 1
        slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char") or "", why_u))
    elif (why_r := reader_vs_owner(v, owner_prior.get((v["_vol"], int(v["u"]))))):
        slow[why_r.split("（")[0] if "（" in why_r else why_r] += 1
        slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char") or "", why_r))
    elif pr and ruling_ts(pr) > iso(v["ts"]) and pr.get("shape") != v["char"] and pr.get("shape") != v.get("_raw_char"):
        slow["有更晚的别的人裁"] += 1
    elif (why_c := ai_card_after(v, ai_cards)):
        slow["AI 字遇待审卡（卡在 AI 裁定之后动过或时间不清），不落"] += 1
        slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char") or "", why_c))
    elif nochar_blocks_ai(pr, v):
        slow["AI 字不盖人裁无字（认不出／图片格／破损），留待审"] += 1
        slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char") or "", "最新人裁是" + str(pr.get("v")) + "（无字），AI 字不盖"))
    elif pr and v.get("_level") == "ai" and pr.get("shape") and pr.get("shape") == v.get("_raw_char") != v["char"]:
        v["char"] = pr["shape"]            # 人裁字＝点名的字，只是书码位表想把它归一：人裁不归一，按人裁字落（殿本 07 𡌨、03 內、02 歷 被误当「与人裁不同」挡下，GM4 12-23）
        return True
    elif pr and v.get("_level") == "ai" and pr.get("shape") and pr.get("shape") != v["char"]:   # AI 级就算比人裁晚也不盖，带 override_human／放行批次也一样（12-23，同 cv human_chars）
        slow["AI 字与已有人裁不同（人裁优先）"] += 1
    elif v.get("_level") == "ai" and (why_rd := reader_conflict(v, reader_prior)):
        slow["AI 字遇读者票（含未收单的本人票／会员票），不落"] += 1
        slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char") or "", why_rd))
    elif v.get("_level") == "ai" and (why_nc := nonchar_ticket_block(v, nc_prior or {}, recut)):
        slow["AI 字遇用户切坏／认不出／残坏票（之后没重切），不落"] += 1
        slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char") or "", why_nc))
    else:
        return True
    return False


def cell_is_selfrev(ws: str, c: dict) -> bool:
    """点名表（--cell-file）的一格是不是靠本书自审放行的：AI 级、既没登进已复核批也不满足结构化自证 ai_auto_landable（_run 前面已核过它在自审清单里）。点名路径也打 ``_selfrev``，
    和 --from-batch 过同一段 ``route_event_vote``（不盖人裁、不盖读者票）。"""
    from .ai_hold import ai_auto_landable, is_reviewed
    return bool(c.get("level") == "ai" and not (c.get("batch") and is_reviewed(ws, c["batch"])) and not ai_auto_landable(ws, c)[0])


def cell_file_nod(ws: str, v: dict, vol, cur: str) -> dict | None:
    """点名行的用户点头例外。点名行没有事件 id（``item`` 是 cell-册-u），按事件 id 查点头表永远查不到（CV0 12-28）。
    改按册＋u＋AI 字＋书文现字对点头表，而且从严：那一行的出处要带用户原话消息号（cmsg_…），转引的卡号不算。"""
    import re as _re
    from .ai_hold import user_nod_rows
    norm = lambda x: str(int(x)) if str(x).isdigit() else str(x)   # noqa: E731
    for row in user_nod_rows(ws).values():
        if norm(row["vol"]) != norm(vol) or str(row["u"]) != str(v.get("u")) or row["ch"] != v.get("char"):
            continue
        if row["cur"] != cur and not (row["cur"] == "□" and cur in ("", "□", "〓")):
            continue
        if _re.search(r"cmsg_[0-9A-Za-z]{10,}", str(row.get("src") or "")):
            return row
    return None


def cell_file_basis_problem(ws: str, v: dict, cell: dict, changed: bool) -> str | None:
    """点名表 AI 行的依据核查。写了依据类别：按现行包读整理本字／机器首选核（与关卡、``basis-supplement`` 同一套 ``basis_class_backed``／``backing_verdict``），
    核过的值记在 ``v`` 上随事件写出。没写：要改书文（多半是填 □）就不落；只补事件（书文已是该字）照旧写，但这种事件关不了卡。
    本书自审登记的格（``_selfrev``，依据在登记表里已核）和用户逐格点头的例外不在此查。"""
    cls = v.get("_cf_basis_class")
    ch = v["char"]
    if not cls:
        if not changed or v.get("_selfrev"):
            return None
        if cell_file_nod(ws, v, v.get("vol"), cell.get("c") or ""):
            return None
        return "AI 点名填字没写「依据类别」（点名表加「依据类别」「依据说明」两列）"
    from .ai_hold import (backing_verdict, basis_class_backed, pack_candidate_scores, pack_machine_char,
                          pack_ref_char)
    from . import basis_class as BC
    vol, a, u = str(v.get("vol")), v.get("a"), v.get("u")
    ref, mach = pack_ref_char(ws, vol, a, u), pack_machine_char(ws, vol, a, u)
    note = v.get("_cf_basis_note") or v.get("prov")
    if not basis_class_backed(cls, ch, ref, mach, note):
        return f"依据类别「{cls}」核不过（现行包整理本字「{ref or '读不到'}」、机器首选「{mach or '读不到'}」，点名字「{ch}」）"
    if cls in (BC.REF_SAME, BC.MACHINE_SAME):
        scores = pack_candidate_scores(ws, vol, a, u)
        bv = backing_verdict(cls, ch, cell.get("c"), ref, mach, None if scores is None else list(scores), card_open=True)
        if not bv["ok"]:
            return bv["reason"]
        v["_cf_cand_scores"] = scores
    v["_cf_ref"], v["_cf_machine"] = ref, mach
    return None


def reader_conflict(v: dict, reader_prior: dict) -> str | None:
    """同 u 已有读者票（level=reader，不论确认与否、不论本人还是会员）而字与这张 AI 票不同：返回原因。读者票高于 AI（总负责 12-24：本书自审不盖人裁、本人未收单票、会员票）。"""
    key = (v.get("_vol"), int(v["u"])) if isinstance(v.get("u"), int) else None
    bad = sorted({r for r in (reader_prior.get(key) or ()) if r and r != v.get("char") and r != v.get("_raw_char")})
    return f"同 u 已有读者票「{'、'.join(bad)}」，与 AI 字「{v.get('char')}」不同，读者票优先，不落（列出，不静默）" if bad else None


def reader_votes_by_u(db, ws: str, us, names=None) -> dict[tuple, set]:
    """每个（册, u）上的读者票字集合（kind=confirm、level=reader，不论 confirmed、不论谁投的），走 u 索引分批读；只给本书自审的票用。"""
    if names is None:
        names = book_names(db, ws)
    out: dict[tuple, set] = {}
    for ch in chunks(sorted(us)):
        sql = ("SELECT u, book, value AS shape, COALESCE(json_extract(extra, '$._ev.target.key'), cell_key) AS k FROM text_decision "
               f"WHERE ws = ? AND level = 'reader' AND kind = 'confirm' AND u IN ({','.join('?' * len(ch))})")
        for r in q(db, sql, [ws, *ch]):
            pre = str(r.get("k") or "").split(":", 1)[0] or str(r.get("book") or "")
            vol = (book_of_prefix(pre, names) if names else None) or pre
            out.setdefault((vol, int(r["u"])), set()).add(r["shape"])
    return out


def _run(text_id: str, *, apply: bool = False, items: set[str] | None = None, vols: set[str] | None = None,
        reviewer: str = "sheldon", root: Path = Path.home() / "land-web", book_text_url: str | None = None,
        ws: str | None = None, from_batches: list[str] | None = None, allow_1x: bool | set[str] = False,
        merge_1x: bool = False, include_ai: bool = False,
        skip_vols: set[str] | None = None, cell_votes: list[dict] | None = None, provenance: str | None = None,
        guard_later_edit: bool = False) -> dict:
    from .feedback import web_inbox
    from .textid import require_text_id
    if apply:
        from . import ai_hold_dir as _ahd
        try:
            _ahd.require()
        except _ahd.TablesUnavailable as e:        # 安装包／旧 seed 里没有名单：不落，不当空表（12-25）
            raise SystemExit(f"不落：{e}。用检出目录 pip install -e 装的 manager（或联网取 dev 名单）再跑。")
    if cell_votes and apply and not (provenance or os.environ.get("GUJI_PROVENANCE") or all(c.get("prov") for c in cell_votes)):
        raise SystemExit("点名格落字要给出处：--provenance GUJI-n／evt_…（或设 GUJI_PROVENANCE，或点名表加「出处」列），book-text check_cell_provenance 要看提交信息")
    text_id = require_text_id(text_id, what="书 ID")        # 不收工作区 id（siku-zongmu）／册名；中心库工作区另用 --ws
    T: dict[str, float] = {}
    t0 = time.time()

    def tick(k):
        nonlocal t0
        T[k] = round(time.time() - t0, 2)
        t0 = time.time()

    db = _d1()
    ws = ws or ws_of(db, text_id)                # 中心库工作区：多数书＝书 ID；殿本是 siku-zongmu
    undone_pairs: list[dict] = []
    res_undo: list = []
    if cell_votes:                       # 各书线点名的格（册, u, 字）直接落：不读库票、不写事件；字仍过 canon，u 要在身份账里（GM2 12-22，SJ 13 格）
        from .ai_hold import ai_auto_landable, is_reviewed, self_reviewed
        _unrev = sorted({c.get("batch") or "(没写批)" for c in cell_votes if c["level"] == "ai" and not (c.get("batch") and is_reviewed(ws, c["batch"]))
                         and not ai_auto_landable(ws, c)[0]
                         and not self_reviewed(ws, str(c.get("vol") or c.get("book") or ""), c.get("u"), str(c.get("char") or ""), key=c.get("a"), p=c.get("pj"))[0]})
        if _unrev:                       # 与 --from-batch 同口径：无结构化自证依据的 AI 级点名仍只落已复核批；人裁级不受影响
            raise SystemExit(f"点名表有 AI 级的格，批未复核，不落：{_unrev[:5]}。AI 级须带结构化 basis_class（如文意＋引句），或写「批」列并登进 tools/dianjiao/ai_hold/已复核批.tsv"
                             f"（列：ws<TAB>批名<TAB>复核人<TAB>日期<TAB>备注）。人的判断用 级别=human 并写出处。")
        now = int(time.time() * 1000)
        rows = votes = [{"item": f"cell-{c['vol']}-u{int(c['u'])}", "vol": str(c["vol"]), "a": c.get("a", ""), "u": int(c["u"]), "char": c["char"],
                         "_level": c["level"], "choice": "char", "_from_event": True, "_no_event": True, "ts": now,
                         "_cell_file": True, "_selfrev": cell_is_selfrev(ws, c), "_cf_level": c["level"], "_cf_src": c["src"], "prov": c.get("prov"), "page_sha": c.get("page_sha"),
                         "_cf_basis_class": c.get("basis_class"), "_cf_basis_note": c.get("basis_note"),
                         "_cf_batch": c.get("batch") or f"cf-{re.sub(r'[^A-Za-z0-9_.-]', '-', c['src'])}-{dt.datetime.now(dt.timezone.utc):%Y%m%d}"} for c in cell_votes]
    elif from_batches:
        rows = votes = event_votes(db, ws, from_batches, include_ai)
    else:
        rows, _ = web_inbox.fetch("cellreview", book=text_id)
        votes = latest_votes(rows)
        undone_pairs = undone_pair_votes(rows)
    _decided = getattr(event_votes, "last_total", None) if from_batches and not cell_votes else None
    _drops = dict(getattr(event_votes, "last_drops", {})) if _decided is not None else {}
    _n0 = len(votes)
    if items:
        votes = [v for v in votes if v.get("item") in items]
    tick("读票")
    names = book_names(db, ws)
    leds = ledger_names(db, ws)
    for v in votes:
        v["_vol"] = book_of_prefix(str(v.get("vol") or ""), names) if v.get("vol") else None
        if v["_vol"] not in names:
            v["_vol"] = None
    if vols:
        votes = [v for v in votes if v["_vol"] in vols]
    if skip_vols:                                # 暂停的册（如全唐文 060 等解冻）：票原样留着，下次不跳了再落
        votes = [v for v in votes if v["_vol"] not in skip_vols]
    _filtered = _n0 - len(votes)
    ws_dir = root / "ws" / ws
    data = skeleton(ws, ws_dir, db)         # 只拉 books/ 与码位表（约 2 秒）：归一比字、推事件都要
    from .charnorm import NormMissing, required_norm
    _norm: dict = {}
    # 12-28：该有归一表读不到的册整册停（票留着、报「缺」），不退成逐字面比（只差码位的格会被当成不同字误落／漏落）
    norm_missing: dict = {}
    for _vv in sorted({v["_vol"] for v in votes if v.get("_vol")}):
        try:
            _norm[_vv] = required_norm(data, _vv).same
        except NormMissing as _e:
            norm_missing[_vv] = str(_e)[:200]
    if norm_missing:
        print(f"[land-web] 缺归一表，这些册本趟不落：{', '.join(sorted(norm_missing))}（{next(iter(norm_missing.values()))}）", flush=True)
        votes = [v for v in votes if v.get("_vol") not in norm_missing]

    _tnorm: dict = {}

    _lcc: dict = {}

    def _lck(vol):
        if vol not in _lcc:
            _lcc[vol] = local_check_keys(wt, text_id, stems.get(vol, ""))
        return _lcc[vol]

    def _text_norm(vol):                         # 本书归一表（只认数据目录里的码位表）；读不到＝不归一，行为同旧
        if vol not in _tnorm:
            try:
                from .charnorm import load_norm_strict
                _tnorm[vol] = load_norm_strict(data, vol)
            except Exception:  # noqa: BLE001
                _tnorm[vol] = None
        return _tnorm[vol]

    def same(vol, p_, q_):
        if vol not in _norm:
            _norm[vol] = required_norm(data, vol).same        # 缺会抛 NormMissing（上面已按册预检，漏网的这里也停，不退字面比）
        return _norm[vol](p_, q_)
    from .codepoint_canon import canon_release          # 12-22 GM3：AI 级事件票落字前按本书码位表落规范字（人裁/表外/暂不归一/拆判字组不动）
    for v in votes:
        if v.get("_from_event") and v.get("_level") == "ai" and v.get("char") and v.get("_vol"):
            from .charnorm import load_norm_strict
            v["_raw_char"] = v["char"]            # 归一前的字：下面与已有人裁比字用（人裁字＝AI 原字时，人裁不归一、照落，GM4 12-23）
            v["char"] = canon_release(v["char"], load_norm_strict(data, v["_vol"]), level="ai") or v["char"]     # 读表失败抛错中止，不落旧码位
    cur = current_items(db, ws, {v["item"] for v in votes if not v.get("_from_event")})
    for v in votes:                              # 旧票没带 u：用它投的条目的 u（条目已按账补过 u；票与条目一一对应）
        it = cur.get(v.get("item")) if not v.get("_from_event") else None
        if not isinstance(v.get("u"), int) and it and it.get("u") is not None:
            v["u"], v["_u_from_item"] = int(it["u"]), True
    led_u = ledger_u_sets(db, ws, {v.get("_vol") for v in votes if isinstance(v.get("u"), int)} & leds)
    retired_u = ledger_retired_sets(db, ws, {v.get("_vol") for v in votes if isinstance(v.get("u"), int)} & leds)
    led_sha = ledger_sha_maps(db, ws, {v.get("_vol") for v in votes if isinstance(v.get("page_sha"), str) and v.get("page_sha")} & leds)
    prior = human_by_u(db, ws, {int(v["u"]) for v in votes if isinstance(v.get("u"), int)}, names)
    owner_prior = (human_by_u(db, ws, {int(v["u"]) for v in votes if isinstance(v.get("u"), int) and owner_gated_vote(v)}, names, only_owner=True)
                   if any(owner_gated_vote(v) for v in votes) else {})        # 读者票要对的是 Sheldon 本人人裁（level=human），不是读者确认行
    reader_prior = (reader_votes_by_u(db, ws, {int(v["u"]) for v in votes if v.get("_level") == "ai" and isinstance(v.get("u"), int)}, names)
                    if any(v.get("_level") == "ai" for v in votes) else {})        # 所有 AI 票都对读者票（12-24 CV0 定：AI 批不盖用户／会员票，含未收单）；按 u 索引分批读
    nc_prior = (nonchar_tickets_by_u(db, ws, {int(v["u"]) for v in votes if v.get("_level") == "ai" and isinstance(v.get("u"), int)}, names)
                if any(v.get("_level") == "ai" for v in votes) else {})            # 用户切坏／认不出／残坏票：AI 字不盖（之后没重切的）
    tick("核库")
    fast, slow, skipped = [], Counter(), Counter()
    ai_cards = open_cards(db, ws, [v["u"] for v in votes if v.get("_level") == "ai" and isinstance(v.get("u"), int)],
                          [(v.get("_vol"), v.get("a")) for v in votes if v.get("_level") == "ai" and v.get("_vol") and v.get("a")]) \
        if any(v.get("_level") == "ai" for v in votes) else {}                # 开着的待审卡（AI 字不盖有人拿不准的格）
    cf_same: list = []              # 点名落字里书文已是这个字的格（不改文本，事件照写）
    nochar_open: list = []          # 用户本人选了认不出／破损／确认无字、书文却还是字的格：不自动落，每轮列出（12-24 总管）
    from . import fold_hold as _FH
    fold_hold = _FH.load(data)                    # 册名折叠名单：点名格的旧票不落（脉经 1:14:9:16b，12-23）
    slow_rows = []
    ow_held: list[dict] = []                     # 「AI 不改书文现字」挡下的格：跑完统一挂待审卡（ai_ow_cards，GM2 12-27）
    swap_wait: list[tuple] = []                  # 被「账与文本格号不一致」拦下的票：不丢，列进「待换包后落」，每轮重试，换包读回后自然落（WYG 12-23）
    from .feedback.web_votes import pair_hold_due_ms, pair_hold_min
    pair_due: list[int] = []
    for v in votes:
        _hd = None if v.get("_from_event") else pair_hold_due_ms(v)
        if _hd:                                  # 整簇点选的票缓落一阵（留撤销时间）：不落字、不写事件、不标消费，到期自然落；记最早到期时刻供定时轮唤醒
            pair_due.append(_hd)
            slow[f"整簇票缓落（点选后 {pair_hold_min():g} 分钟内可撤销）"] += 1
            continue
        if v.get("_from_event"):
            if route_event_vote(v, prior, owner_prior, led_u, ai_cards, reader_prior, slow, slow_rows, nc_prior):
                fast.append(v)
            continue
        pr = prior.get((v["_vol"], int(v["u"]))) if isinstance(v.get("u"), int) and v["_vol"] else None
        if isinstance(v.get("u"), int) and v["_vol"] and (why_r := reader_vs_owner(v, owner_prior.get((v["_vol"], int(v["u"]))))):
            slow[why_r.split(" ")[0]] += 1
            slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char") or "", why_r))
            continue
        if v["_vol"] and _FH.blocks(fold_hold, _FH.cell_key(v["_vol"], str(v.get("a") or "")), v.get("ts")):
            slow["册名折叠名单：旧票不落（volume_fold_hold）"] += 1
            slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char") or "", "册名折叠名单：旧票不落"))
            continue
        landed_ev = bool(pr and v.get("choice") in FAST_CHOICES + NOCHAR_CHOICES and same_ruling(pr, v)
                         and ruling_ts(pr) >= iso(v["ts"]))
        why = classify(v, v["_vol"], leds, cur.get(v["item"]), pr, led_u, led_sha)
        if landed_ev:                            # 事件已在：不重写，但 book-text 还要核（以前收单写了事件没落字的格）
            v["_prior_lvl"] = str((pr or {}).get("level") or "?")
            if why and not why.startswith("条目"):
                skipped[f"已有同字裁定（已落；级别 {v['_prior_lvl']}）"] += 1
                continue
            v["_no_event"] = True
            fast.append(v)
            continue
        if why:
            slow[why.split("（")[0] if why.startswith("档") else why] += 1
            slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char") or "", why))
            continue
        if pr and not same_ruling(pr, v):
            v["_overrides"] = pr["id"]
        fast.append(v)
    # book-text：按 u 找格
    root.mkdir(parents=True, exist_ok=True)
    wt = partial_clone(root / "book-text", book_text_url or "https://github.com/open-guji/book-text")
    all_names = [n[:-len(".char.json")] for n in _git(wt, "ls-tree", "--name-only", "HEAD", bt_dir(text_id) + "/").split()
                 if n.endswith(".char.json")]
    all_names = [Path(n).name for n in all_names]
    _none = [v for v in votes if v.get("choice") == "none" and v.get("_vol") and isinstance(v.get("u"), int)]
    if _none:                                    # 旧档「不是字」（choice=none）：快道不收，原先连列单都没进（脉经 1:58:11:20、1:18:9:20a，MJ 12-24）：书文是实字的列出来
        _nst = {vol: vol_stem(all_names, vol) for vol in {v["_vol"] for v in _none}}
        for v in _none:
            st_ = _nst.get(v["_vol"])
            if not st_:
                continue
            try:
                doc_ = json.loads(_git(wt, "show", f"HEAD:{bt_dir(text_id)}/{st_}.char.json"))
            except Exception:  # noqa: BLE001
                continue
            c_ = next((c for pg in doc_["pages"] for col in pg["columns"] for c in col["cells"] if c.get("u") == v["u"]), None)
            if c_ and (c_.get("c") or "") not in NOCHAR_CELL_CHARS and not c_.get("lacuna"):
                nochar_open.append((v["_vol"], v.get("a"), v.get("item"), "none（不是字）", c_.get("c"),
                                    ("本人" if is_owner_vote(v) else "别的会员") + "票选「不是字」，书文仍是字，没落（待书线看图）", v.get("char") or ""))
    if undone_pairs:                             # 整簇票被撤销：已落字的列出来（撤回走 --revert-file 窄口，总管 12-24）
        _stem_names = {vol: vol_stem(all_names, vol) for vol in {(book_of_prefix(str(p.get("vol") or ""), names) or "") for p in undone_pairs}}
        _prior_u = human_by_u(db, ws, {int(p["u"]) for p in undone_pairs if isinstance(p.get("u"), int)}, names)
        undo_rows = []
        for p_ in undone_pairs:
            vol_ = book_of_prefix(str(p_.get("vol") or ""), names)
            st_ = _stem_names.get(vol_)
            cur_ = None
            if st_ and isinstance(p_.get("u"), int):
                try:
                    doc_ = json.loads(_git(wt, "show", f"HEAD:{bt_dir(text_id)}/{st_}.char.json"))
                    cur_ = next((c.get("c") for pg in doc_["pages"] for col in pg["columns"] for c in col["cells"] if c.get("u") == p_["u"]), None)
                except Exception:  # noqa: BLE001
                    cur_ = None
            undo_rows.append((vol_, p_.get("a"), p_.get("u"), p_.get("char"), cur_, classify_undone(p_, cur_, _prior_u.get((vol_, p_.get("u")))), p_.get("item")))
        res_undo = undo_rows
    by_vol: dict[str, list[dict]] = {}
    for v in fast:
        by_vol.setdefault(v["_vol"], []).append(v)
    stems = {vol: vol_stem(all_names, vol) for vol in by_vol}
    sparse_vols(wt, text_id, [s for s in stems.values() if s])
    idx = json.loads((wt / bt_dir(text_id) / "index.json").read_text(encoding="utf-8")) if (wt / bt_dir(text_id) / "index.json").exists() else {}
    tick(f"取 book-text（{len(by_vol)} 册）")
    plan: dict[str, list] = {}
    led_cells_all: dict[str, dict[int, str]] = {}
    fc_checker = None                            # 框图自检（frame_char_check）：AI 级落字前核「要落的字与 u 现行格的机器首选／整理本对齐字」；GUJI_FRAMECHECK=off|warn|reject（缺省 warn）
    fc_warns: list[str] = []
    fc_bug = 0                                   # 框图自检程序出错的格数（和「读不到」分开报）
    led_lines_all: dict[str, list | None] = {}   # 册 → 身份账行（land_stop 第二道逐格比框用）
    look_used: list[tuple] = []                   # 看图确认放行表：这趟用了哪些行
    look_invalid: list[tuple] = []                # 有行但失效的票（不悄悄跳过，干跑里列）
    frame_stat: dict[str, int] = {}              # 第二道统计：「有戳比／无戳按时间比／比不了」× 对上／对不上，AI 排后单列
    ledger_char_stale: list[tuple] = []          # 书文已是票字、框对得上，只是编号账现行行记的字旧了（只计数、不判失败）
    same_frame_bad: list[tuple] = []             # 书文现字已是票字（归一后）、但框／号对不上：已落、框不符，另列给 CV4 看图时优先抽
    frame_bad: list[tuple] = []                  # 框对不上／比不了的票（票号、两边的字和框、原因），单列报告，不落、不标已消费
    card_stat: dict[str, int] = {}               # 第四道统计：卡框 对上／对不上／页图版本不同／卡无框（老卡）
    card_bad: list[tuple] = []                   # 卡框对不上的票，单列报告，不落、不标已消费（交 MJ／CV4 看图，不自动改挂别的格）
    _cards: dict[tuple, dict | None] = {}
    if _land_stop.frame_on(ws):
        try:
            _cards = card_boxes(db, ws, {(v.get("item"), v.get("ver")) for v in fast if v.get("item")})
        except Exception as e:  # noqa: BLE001
            print(f"  第四道：取卡框失败（{type(e).__name__}: {str(e)[:100]}），本轮按卡无框处理")
    _cord_cache: dict[str, dict] = {}
    _geom_pages = _land_stop.load_geom_pages() if _land_stop.active() else {}
    gate_all: dict[str, tuple] = {}              # 页闸（page_gate）：册 → (错位页表｜None＝整册不落, 说明)
    gate_held: dict[tuple, int] = {}             # (册, 页) → 因页闸晚落的票数
    gate_user: list[tuple] = []                  # 页闸跳过的用户本人票，报告单列
    gate_report: list[str] = []
    ready: list[dict] = []
    stale_same_admin: list[dict] = []
    tvs: dict[str, str] = {}
    one_x_vols: set[str] = set()
    one_x_direct_vols: set[str] = set()      # GUJI_LAND_1X_DIRECT=1：这些册直推 dev
    for vol, vs in sorted(by_vol.items()):
        s = stems[vol]
        if not s:
            for v in vs:
                slow["book-text 没有这一册"] += 1
            continue
        tv = next((c.get("text_version") for c in idx.get("chapters", []) if str(c.get("file", "")).startswith(s)), None) \
            or idx.get("text_version") or "0"
        tvs[vol] = str(tv)
        if str(tv).split(".")[0] not in ("0", ""):
            if not one_x_allowed(allow_1x, vol):
                slow[f"册已 {tv}（1.x 要人点头）"] += len(vs)
                continue
            if os.environ.get("GUJI_LAND_1X_DIRECT") == "1":     # 1.x 直推 dev（swap/booktext.do_book 同一开关）：不开 PR、不用 swap 分支，旧 PR／分支状态不挡
                one_x_vols.add(vol)
                one_x_direct_vols.add(vol)
                pr = ""
                st = "absent"
            else:
                pr = open_1x_pr(vol)
                if pr is None:                           # 查不到就当不知道：这册本轮跳过，不删分支、不推
                    slow["查不到 1.x PR 状态（本轮跳过）"] += len(vs)
                    continue
                if pr:                                   # 上一个 1.x PR 还没合：不往同一分支推新提交（12-05 殿本册01 卡死）
                    if apply and merge_1x:               # 转正了却没合成（合并失败）的：补合一次，下轮再落新票
                        ok, why = merge_1x_pr(pr)
                        slow[f"上个 1.x PR {'补合成功，下轮再落' if ok else '未合：' + why[:60]}（{pr}）"] += len(vs)
                    else:
                        slow[f"上个 1.x PR 未合（{pr}）"] += len(vs)
                    continue
                st = branch_1x_state(vol)
                if st not in ("absent", "merged"):       # 分支上有不属于已合 PR 的提交，或查不到：不删、不推
                    slow[f"swap/{vol}-1x 分支{'查不到状态' if st is None else '有未合提交'}（本轮跳过）"] += len(vs)
                    continue
            one_x_vols.add(vol)
        char = json.loads((wt / bt_dir(text_id) / f"{s}.char.json").read_text(encoding="utf-8"))
        ui = u_index(char)
        if vol not in led_cells_all:
            _ll: dict = {}
            try:
                led_cells_all.update(ledger_cells(db, ws, {vol}, lines_out=_ll))
                led_lines_all[vol] = _ll.get(vol)
                gate_all[vol] = page_gate.gate_vol(vol, page_gate.ledger_from_lines(vol, _ll[vol]) if _ll.get(vol) else None, char)
            except Exception as e:  # noqa: BLE001
                gate_all[vol] = (None, f"{vol}：读账失败（{type(e).__name__}: {str(e)[:120]}），整册跳过")
        _bad, _gnote = gate_all[vol]
        if _gnote:
            print(f"  {_gnote}")
        if _bad is None:
            slow["页闸：账或书文没取到，整册跳过"] += len(vs)
            gate_report.append(f"{text_id} 册{vol}：{_gnote}（{len(vs)} 票晚落）")
            continue
        for v in vs:
            cell = ui.get(int(v["u"]))
            if cell is None:
                slow["u 不在 book-text 现文本（等重放）"] += 1
                slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), "u 不在 book-text 现文本"))
                continue
            if cell.get("fig") is not None and v.get("choice") != "figure":
                slow["以图代字格"] += 1
                continue
            v["_bt_a"] = cell["a"]
            from .ai_hold import ai_auto_landable as _aial, is_reviewed as _isrev
            if v.get("_selfrev") or (v.get("_cell_file") and v.get("_cf_level") == "ai" and not _isrev(ws, v.get("_cf_batch"))
                                     and not _aial(ws, {"batch": v.get("_cf_batch"), "vol": v.get("vol"), "u": v.get("u"), "char": v.get("char"), "a": v.get("a"), "basis_class": v.get("_cf_basis_class"), "basis_note": v.get("_cf_basis_note"), "extra": v.get("pj")})[0]):   # 本书自审登记的格：登记的现字要与书文现字一致（换包／改字后过期就不落）
                from .ai_hold import self_reviewed
                _ok_sr, _why_sr = self_reviewed(ws, str(v.get("vol")), v.get("u"), str(v.get("char") or ""), key=v.get("a"), cur=cell.get("c"), p=v.get("pj"))
                if not _ok_sr:
                    slow["本书自审登记过期／对不上"] += 1
                    slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), _why_sr))
                    continue
            _pg = page_gate.page_of(cell["a"])
            if _bad and _pg in _bad:                  # 账与书文这一页有真错位格：整页不落，不写事件、不标已消费，页对上后下一趟自然补落
                slow["页闸：账与书文错位页（整页晚落）"] += 1
                slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"),
                                  f"页闸：{vol} 页{_pg} 账与书文错位 {_bad[_pg]['n']} 格，整页晚落"))
                gate_held[(vol, _pg)] = gate_held.get((vol, _pg), 0) + 1
                if is_owner_vote(v):
                    gate_user.append((vol, _pg, v.get("a"), v.get("item"), v.get("char")))
                continue
            if (v.get("_cf_level") or v.get("_level")) == "ai" and v.get("char"):
                from .ai_hold import ai_overwrite_hold, registry_basis_class, pack_ref_char, pack_machine_char, pack_unreadable, user_nod
                _nod = (cell_file_nod(ws, v, vol, cell.get("c") or "") if v.get("_cell_file") else None) or (user_nod(ws, v.get("item"), vol, v.get("u"), v["char"], cell.get("c") or "")
                        or (user_nod(ws, _pj_dict(v.get("pj")).get("supplement_of"), vol, v.get("u"), v["char"], cell.get("c") or "") if _pj_dict(v.get("pj")).get("supplement_of") else None))     # 补依据的新事件认老事件的点头例外     # 用户点头的逐格例外（卡 GUJI-878 评论；registry 用户点头放行格.tsv）
                _pjd = _pj_dict(v.get("pj"))
                _vn, _ak, _au = str(v.get("vol")), v.get("a"), v.get("u")
                # 依据：只看 payload.basis_class（自审的格没有载荷字段时取登记表依据折成的类）；整理本字、机器首选**闸自己从现行包按 u 取现址读**，不信事件自称的 ref／machine
                # （CV0 12-24 22:50Z）；读不到＝None＝不认依据、通假对不放。
                _why_ow = ai_overwrite_hold(cell.get("c") or "", v["char"], (v.get("_basis") or _pj_basis(v.get("pj"))),
                                            selfrev=bool(v.get("_selfrev")), same=lambda _a, _b: same(vol, _a, _b), book=ws,
                                            ref=pack_ref_char(ws, _vn, _ak, _au), nod=_nod,
                                            machine=pack_machine_char(ws, _vn, _ak, _au),
                                            basis_class=_pjd.get("basis_class") or v.get("_cf_basis_class") or (registry_basis_class(ws, _vn, _au) if v.get("_selfrev") else None),
                                            basis_note=(_pjd.get("basis_note") or _pjd.get("basis") or v.get("_cf_basis_note")), landed_only=bool(_pjd.get("landed_only")),
                                            ow_ev=_pjd,
                                            cell=(str(vol), str(v.get("u"))),
                                            human=bool(prior.get((v["_vol"], int(v["u"]))) or reader_prior.get((v["_vol"], int(v["u"])))) if isinstance(v.get("u"), int) and v.get("_vol") else None)
                if _nod and not _why_ow:
                    print(f"  ⓘ 用户点头例外：{vol} u={v.get('u')} 「{cell.get('c')}」→「{v['char']}」按 {_nod['src']}（{_nod['batch']}）放过「AI 不改现字」")
                if _why_ow:                                     # CV0 12-24 21:17Z：AI 不改书文已有字，留现字挂待审（人裁、读者票不在此列）
                    _nopack = pack_unreadable(ws, _vn, _ak, _au)
                    if _nopack:                                 # 整理本字、机器首选都读不到（没取包／包不是中心 main 原样／格对不上）：单列计数，整格不落、照旧挂着（GM3 12-24）
                        slow["读不到现行包（整格不落）"] += 1
                        _why_ow = "读不到现行包（整理本字、机器首选都取不到）：" + _why_ow
                    else:
                        slow["AI 不改书文已有字（留现字挂待审）"] += 1
                    slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), _why_ow))
                    if cell.get("c") and v.get("char") and not same(vol, cell.get("c"), v["char"]):
                        ow_held.append({"vol": str(v.get("_vol") or vol), "a": cell["a"], "u": cell.get("u", v.get("u")), "cur": cell.get("c"), "new": v["char"],
                                        "batch": v.get("_cf_batch") or v.get("batch") or "", "why": _why_ow})
                    from .cand_gate import lib_top_info, suspect_log   # 疑刻本异文单列表（库首位／是否现字／分差取自载荷，没带留空）
                    _t, _ic, _gp = lib_top_info(v.get("pj"), cell.get("c"), lambda p_, q_: same(vol, p_, q_))
                    suspect_log([(vol, v.get("a"), v.get("u"), cell.get("c"), v.get("char"), "自审" if v.get("_selfrev") else "land-web", _t, _ic, _gp)])
                    continue
            _why_stop = _land_stop.check(ws, vol, _pg, cell.get("u", v["u"]))     # 页／u 停落名单（GM4 12-24，land_stop）：按现行书文该格所在页判；不写事件、不标已消费，名单行撤掉后下一趟补落
            if _why_stop:
                slow["停落名单（页／u）"] += 1
                slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), _why_stop))
                swap_wait.append((v.get("vol"), v.get("u"), v.get("a"), v.get("item"), v.get("char"), _why_stop))
                continue
            _why_ab = _land_stop.ab_blocked(ws, cell.get("a"), v.get("char"), char)      # 四本夹注半格（a/b）先收着／票字与相邻格同字：不写事件、不标已消费，单列（GM2 12-24 14:42Z）
            if _why_ab and "相邻" in _why_ab:        # 叠字看图放行表（MJ 12-25）：只跳「票字与相邻格同字」，不分票级；框／页状态戳／u／字任一变了失效
                _pg_d = page_gate.page_of(cell["a"])
                _crow_d = _land_stop.cur_row(led_lines_all.get(vol), _pg_d)
                _rcd = _land_stop._row_cell(_crow_d, int(cell.get("u", v["u"]))) if _crow_d else None
                _hit_d, _inv_d = _land_stop.double_release(ws, vol, v, (_rcd[1] if _rcd else None), (_crow_d or {}).get("cells_sha"))
                if _hit_d:
                    print(f"  ⓘ 叠字放行：{vol} u={v.get('u')} 跳过「{_why_ab}」（核框人 {_hit_d['核框人']}：{_hit_d['依据']}）")
                    look_used.append((vol, v.get("u"), v.get("char"), "叠字放行表", _why_ab))
                    _why_ab = None
                elif _inv_d:
                    print(f"  ⚠ 叠字放行行失效：{vol} u={v.get('u')}——{_inv_d}（仍按原闸拦：{_why_ab}）")
                    look_invalid.append((vol, v.get("u"), v.get("char"), v.get("item"), _inv_d, _why_ab))
                else:
                    print(f"  ⓘ 相邻同字被挡：{vol} u={v.get('u')} 字{v.get('char')}；若看图确认是叠字，可登叠字看图放行表：现行框={json.dumps(_rcd[1]) if _rcd else None} 页状态戳={(_crow_d or {}).get('cells_sha')}")
            if _why_ab and (v.get("_cf_level") or v.get("_level")) in (None, "human"):     # 看图确认放行表也可跳这一道（只对 human；GM2 12-24 21:47Z）
                _pg_ab = page_gate.page_of(cell["a"])
                _crow_ab = _land_stop.cur_row(led_lines_all.get(vol), _pg_ab)
                _rc = _land_stop._row_cell(_crow_ab, int(cell.get("u", v["u"]))) if _crow_ab else None
                _hit_ab, _inv_ab = _land_stop.look_release(ws, vol, v, "human", (_rc[1] if _rc else None), (_crow_ab or {}).get("cells_sha"),
                                                           lambda w_, vo_, u_, e_, c_: _look_event_ok(w_, vo_, u_, e_, c_))
                if _hit_ab:
                    print(f"  ⓘ 看图放行：{vol} u={v.get('u')} 跳过「{_why_ab}」，按放行行「{_hit_ab['事件id']}」（看图人 {_hit_ab['看图人']}）")
                    look_used.append((vol, v.get("u"), v.get("char"), _hit_ab["事件id"], _why_ab))
                    _why_ab = None
                elif _inv_ab:
                    print(f"  ⚠ 看图放行行失效：{vol} u={v.get('u')}——{_inv_ab}（仍按原闸拦：{_why_ab}）")
                    look_invalid.append((vol, v.get("u"), v.get("char"), v.get("item"), _inv_ab, _why_ab))
            if _why_ab:
                slow["夹注半格先收着／票字与相邻格同字先不落"] += 1
                slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), _why_ab))
                swap_wait.append((v.get("vol"), v.get("u"), v.get("a"), v.get("item"), v.get("char"), _why_ab))
                continue
            if _land_stop.frame_on(ws):      # 四本的第二道（CV0 12-24）：AI 级另开关；其余票逐格比投票时与现在的框和字，比不了＝对不上
                _lvl = v.get("_cf_level") or v.get("_level")
                _why2, _det2 = (None, {})
                _stamp_ai = ((_land_stop.cur_row(led_lines_all.get(vol), int(str(v.get("a") or "0").split(":")[0] or 0)) or {}).get("cells_sha"))
                _ai_ok = _land_stop.ai_allowed(ws, vol, v.get("u"), v.get("char"), _stamp_ai)
                if _lvl == "ai" and not _ai_ok:
                    _why2 = "AI 级排后（本册没有「已按页核过」，见 已按页核过册.tsv）"
                else:
                    _why2, _det2 = _land_stop.frame_check(v, led_lines_all.get(vol), text_char=cell.get("c"), same=lambda _a, _b: same(vol, _a, _b), bt_u=cell.get("u"), bt_char_of=lambda _u, _ui=ui: (_ui.get(int(_u)) or {}).get("c"))
                _ai_hold = _lvl == "ai" and not _ai_ok
                _samech = (v.get("choice") not in NOCHAR_CHOICES and v.get("choice") != "figure" and bool(cell.get("c")) and cell.get("c") not in "□〓▣○"
                           and bool(v.get("char")) and same(vol, cell["c"], v["char"]))        # 书文现字已是票字（码位归一后同字）：已落，框不符也不是「被压的票」，另列
                if _why2 and _lvl != "ai":     # 看图确认放行表（GM4 12-24，GM2 同意）：这票有放行行才跳第二道；其余闸（停落名单、第三四道、页闸、人裁优先）照跑
                    _pg_l = int(str(v.get("a") or "0").split(":")[0] or 0)
                    _crow = _land_stop.cur_row(led_lines_all.get(vol), _pg_l)
                    _hit, _inv = _land_stop.look_release(ws, vol, v, "human" if _lvl in (None, "human") else _lvl, _det2.get("now_box"), (_crow or {}).get("cells_sha"),
                                                         lambda w_, vo_, u_, e_, c_: _look_event_ok(w_, vo_, u_, e_, c_))
                    if _hit:
                        print(f"  ⓘ 看图放行：{vol} u={v.get('u')} 跳过第二道「{_why2}」，按放行行「{_hit['事件id']}」（看图人 {_hit['看图人']}，{_hit['依据位置']}）")
                        look_used.append((vol, v.get("u"), v.get("char"), _hit["事件id"], _why2))
                        _why2 = None
                    elif _inv:
                        print(f"  ⚠ 看图放行行失效：{vol} u={v.get('u')}——{_inv}（仍按第二道拦：{_why2}）")
                        look_invalid.append((vol, v.get("u"), v.get("char"), v.get("item"), _inv, _why2))
                _fk, _dest = _land_stop.classify(_ai_hold, _samech, _why2, _det2.get("basis"))
                frame_stat[_fk] = frame_stat.get(_fk, 0) + 1
                if _det2.get("col_shift_ok"):      # 补格后同列格号整体后移、u 与框没变：按 u 落到现行格，留旧格→新格记录（GM2 12-28）
                    _m = _det2["col_shift_ok"]
                    print(f"  ⓘ 补格后格号后移放行：{vol} u={_m['u']} 旧格 {_m['from']} → 现格 {_m['to']}")
                if _dest == "samechar" and _det2.get("char_only"):     # 书文已是票字、框和列都对得上，只是账里记的字旧了：已同字，另列「账字待更新」，只计数、不判失败（GM2 12-25）
                    skipped["已同字已落（账字待更新，框对得上）"] += 1
                    ledger_char_stale.append((vol, v.get("u"), v.get("a"), v.get("item"), v.get("char"), _lvl, _det2.get("then_char"), cell.get("c"), _det2.get("now_cell")))
                    if admin_stale_same_ballot(v, _det2):
                        stale_same_admin.append(v)
                    continue
                if _dest == "samechar":        # 字碰巧相同也可能落在了挪号的格上：给 CV4 看图时优先抽，不当作被压的票，也不写事件、不标已消费
                    skipped["已同字已落、但框／号比不了或对不上（另列已落框不符.tsv，不改书文）"] += 1       # 读回账里补上这一类（原先漏记，殿本 848、史記 29 都是它）
                    same_frame_bad.append((vol, v.get("u"), v.get("a"), v.get("item"), v.get("char"), _lvl, _why2,
                                           _det2.get("then_cell"), _det2.get("then_char"), _det2.get("then_box"), _det2.get("now_cell"), _det2.get("now_char"), _det2.get("now_box"), cell.get("c"), _det2.get("basis")))
                    continue
                if _why2:
                    slow["停落名单第二道（框／AI 级）"] += 1
                    slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), _why2))
                    frame_bad.append((vol, v.get("u"), v.get("a"), v.get("item"), v.get("char"), _lvl, _why2,
                                      _det2.get("then_cell"), _det2.get("then_char"), _det2.get("then_box"), _det2.get("now_cell"), _det2.get("now_char"), _det2.get("now_box"), cell.get("c"), _det2.get("basis")))
                    continue
            if _land_stop.frame_on(ws):      # 第三道（GM2 12-24）：不看票，书文里带这个 u 的格的 cord 框和字，直接比账现行行；投票前就挂错的也能拦
                if vol not in _cord_cache:
                    try:
                        _cord_cache[vol] = json.loads((wt / bt_dir(text_id) / f"{s}.cord.json").read_text(encoding="utf-8"))
                    except Exception:  # noqa: BLE001
                        _cord_cache[vol] = {}
                _pg3 = page_gate.page_of(cell["a"])
                _cp3 = next((p_ for p_ in _cord_cache[vol].get("pages", []) if p_.get("page") == _pg3), None)
                _row3 = _land_stop.cur_row(led_lines_all.get(vol), _pg3)
                _why3, _det3 = _land_stop.bt_frame_check(cell["a"], int(cell.get("u", v["u"])), (_cp3 or {}).get("cells", []), _row3,
                                                         text_char=cell.get("c"), same=lambda _a, _b: same(vol, _a, _b))
                if _why3 and _cp3 is not None and _row3 is not None and _row3.get("cells_sha") \
                        and _land_stop.geom_page_ok(ws, vol, _pg3, _row3["cells_sha"], _geom_pages, cord_page=_cp3):
                    _why3 = None          # 框几何不同、u 都对的名单页（CV4 102 页，GM4 geom_page_ok）：不因框几何不同拦
                if _why3 and (v.get("_cf_level") or v.get("_level")) in (None, "human") and _land_stop.third_char_release(_det3, _why3, v.get("char"), same=lambda _a, _b: same(vol, _a, _b)):
                    _hit3, _ = _land_stop.look_release(ws, vol, v, "human", _det3.get("ledger_box"), (_row3 or {}).get("cells_sha"), lambda w_, vo_, u_, e_, c_: _look_event_ok(w_, vo_, u_, e_, c_))
                    if _hit3:             # 看图放行表也可跳第三道「账现行字≠书文现字」这一个原因（票字＝账现行字，书文还没跟上账；GM2 12-24 21:43Z）
                        print(f"  ⓘ 看图放行：{vol} u={v.get('u')} 跳过第三道「{_why3}」，按放行行「{_hit3['事件id']}」")
                        look_used.append((vol, v.get("u"), v.get("char"), _hit3["事件id"], _why3))
                        _why3 = None
                if _why3 and not (_cp3 is None and _row3 is None):
                    slow["第三道（书文框比账现行框）"] += 1
                    slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), _why3))
                    swap_wait.append((v.get("vol"), v.get("u"), v.get("a"), v.get("item"), v.get("char"), _why3))
                    continue
            if _land_stop.frame_on(ws) and _lvl_ok(v, ws):      # 第四道：卡自带投票时的框，比书文现在这格的框
                _cb = _cards.get((v.get("item"), str(v.get("ver")))) if v.get("item") else None
                _cp = None
                if _cb and _cb.get("xywh"):
                    if vol not in _cord_cache:
                        try:
                            _cord_cache[vol] = json.loads((wt / bt_dir(text_id) / f"{s}.cord.json").read_text(encoding="utf-8"))
                        except Exception:  # noqa: BLE001
                            _cord_cache[vol] = {}
                    _pgn = page_gate.page_of(cell["a"])
                    _cp = next((p_ for p_ in _cord_cache[vol].get("pages", []) if p_.get("page") == _pgn), None)
                _gok = False
                if _cp is not None:                  # 名单页（框几何不同、u 对）：账现行页状态戳与名单一致才算
                    _rows = [d for d in (led_lines_all.get(vol) or []) if isinstance(d, dict) and d.get("kind") == "uid_ledger" and d.get("page") == _pgn and not d.get("view") and d.get("cells_sha")]
                    _gok = _land_stop.geom_page_ok(ws, vol, _pgn, _rows[-1]["cells_sha"] if _rows else None, _geom_pages, cord_page=_cp)
                _why4, _det4 = _land_stop.card_frame_check(_cb, _cp, cell["a"], cell.get("u", v["u"]), page_geom_ok=_gok)
                _k4 = "卡无框（老卡，只按账比）" if _det4.get("basis") == "nobox" else ("页图版本不同" if _det4.get("imgdiff") else ("卡框·" + _det4.get("kind", "对不上") if (_why4 or _det4.get("kind")) else "卡框对上"))
                card_stat[_k4] = card_stat.get(_k4, 0) + 1
                if _why4:
                    slow["第四道（卡框比书文框）"] += 1
                    slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), _why4))
                    card_bad.append((vol, v.get("u"), v.get("a"), v.get("item"), v.get("ver"), v.get("char"), _why4, _det4.get("card_box"), _det4.get("bt_box"), _det4.get("iou"), cell.get("c"), _det4.get("kind"), _det4.get("near_cell")))
                    continue
            why_stale = stale_sheet(v, cell["a"], retired_u.get(vol))
            if why_stale:                         # 旧包的单上投的票：不落字、不写事件，留给人（根治 12-20 史記 30 册「第第六」）
                slow["票所见是旧包的单（重切后格变了）"] += 1
                slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), why_stale))
                continue
            why_led = ledger_cell_mismatch(v, cell["a"], led_cells_all.get(vol))
            if not why_led:
                why_led = cell_file_a_mismatch(v, cell["a"])
            if not why_led:
                _sib = {c_["a"] for c_ in ui.values() if c_.get("a")}
                _same_box = None
                if v.get("a") and _suffix(str(v["a"]).split(":", 1)[-1] if str(v["a"]).count(":") == 3 else str(v["a"]))[0] == _suffix(cell["a"])[0]:
                    try:         # 只差后缀写法时才比框：卡自带投票时的框 vs 书文这格的 cord 框（同 card_frame_check）
                        _cb5 = _cards.get((v.get("item"), str(v.get("ver")))) if v.get("item") else None
                        if vol not in _cord_cache:
                            _cord_cache[vol] = json.loads((wt / bt_dir(text_id) / f"{s}.cord.json").read_text(encoding="utf-8"))
                        _cp5 = next((p_ for p_ in _cord_cache[vol].get("pages", []) if p_.get("page") == page_gate.page_of(cell["a"])), None)
                        _w5, _d5 = _land_stop.card_frame_check(_cb5, _cp5, cell["a"], cell.get("u", v["u"]))
                        _same_box = (_w5 is None and _d5.get("basis") == "card")
                    except Exception:  # noqa: BLE001 —— 比不了就当不是同一处（拦）
                        _same_box = None
                why_led = vote_cell_mismatch(v, cell["a"], siblings=_sib, box_same=_same_box)
            if why_led:                           # 账与文本对这个 u 指的格号不同：不落，进报告（12-22 后汉书 01）
                slow["票的格号≠书文里 u 的格号（不落、不标已消费）" if why_led.startswith("票的格号") else "身份账与 book-text 格号不一致"] += 1
                slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), why_led))
                swap_wait.append((v.get("vol"), v.get("u"), v.get("a"), v.get("item"), v.get("char"), why_led))
                continue
            if v.get("char") and v.get("choice") not in NOCHAR_CHOICES and v.get("choice") != "figure" \
                    and (v.get("_cf_level") or v.get("_level")) == "ai" and _fcc.mode() != "off":      # 只核 AI 级落字；网页点选票（本人／会员，_level 为空）是人的判断，不拿机器首选去比（12-25 MJ：脉经 4 格本人人裁被当 AI 级误报）
                try:
                    if fc_checker is None:
                        fc_checker = _fcc.FrameChecker(ws, conn=db)
                    _fc_why = _fcc.gate(fc_checker, vol, v.get("u"), v["char"])
                    _fc_note = None if _fc_why else _fcc.note(fc_checker, vol, v.get("u"), v["char"])
                except (AttributeError, TypeError, NameError, KeyError, IndexError, ImportError, AssertionError) as e:
                    # 程序出错（不是数据读不到）：这道自检等于没跑，单独计数、报告里单列，别和「真读不到」混（12-25 ZM：HttpBackend 没有 execute，一直报读不到）
                    _fc_why, _fc_note = None, None
                    fc_bug += 1
                    if fc_bug <= 5:
                        fc_warns.append(f"框图自检程序出错（{type(e).__name__}: {str(e)[:80]}）：{vol} u{v.get('u')}")
                except Exception as e:  # noqa: BLE001 —— 真读不到（库连不上、包取不到）不挡落字，只记一笔
                    _fc_why, _fc_note = None, None
                    if len(fc_warns) < 20:
                        fc_warns.append(f"框图自检读不到（{type(e).__name__}）：{vol} u{v.get('u')}")
                if _fc_why:
                    slow["框图自检不过（字与 u 现行格对不上）"] += 1
                    slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), _fc_why))
                    continue
                if _fc_note and len(fc_warns) < 200:
                    fc_warns.append(_fc_note)
            ch = v.get("choice")
            if ch == "figure":                   # 图片格：同 collect 落 □（去阙文／猜字标记）；已是以图代字格的不动
                to = "□"
                changed = cell.get("fig") is None and (cell.get("c") != "□" or any(cell.get(k) for k in ("lacuna", "guess", "guess_c", "zi")))
                src = "图片格（land-web）"
            elif ch in NOCHAR_CHOICES:           # 认不出／破损／确认无字：只写事件，文本等重放
                to, changed, src = None, False, ""
                if nochar_unlanded(v, cell):
                    nochar_open.append((vol, v.get("a"), v.get("item"), ch, cell.get("c"),
                                        "本人票选无字，书文仍是字，没落（待书线看图）" if not v.get("char") else
                                        "本人票选无字、同时填了字，与书文不同，没落（待书线看图；用户 12-05：事件带了字也应落地，要用户再看）", v.get("char") or ""))
            else:
                to, src = v["char"], "票（land-web）"
                _why_nk = None
                if v["char"] != "□" and ch not in NOCHAR_CHOICES:
                    _lvl = "ai" if v.get("_level") == "ai" else ("human" if (is_owner_vote(v) or may_land(v)) and not is_reader_vote(v) else "reader")
                    to, _why_nk = text_char_for_norm(_text_norm(vol), v["char"], _lvl, _lck(vol) if _lvl == "human" else None)     # 票字是本书归一表的键：书文落归一后的字，事件仍记原票字（ZM 12-26：殿本 54 册 59:9:8 內→内，一格退整册）
                if _why_nk:                      # 不宜自动归一（暂不归一／刻形保留）：直接落会被 local_check 整册退回，只剔这一格并点名，不标已消费
                    slow["票字是本书归一表的键且不宜自动归一（不落、不标已消费）"] += 1
                    slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), _why_nk))
                    continue
                if v["char"] == "□":             # 人裁 □ 按阙文落（#1844）：文本已是阙文 □ 就不再改（免得每轮空升版）
                    changed = cell.get("c") != "□" or not cell.get("lacuna")
                else:
                    changed = not (cell.get("c") and same(vol, cell["c"], v["char"])) or bool(cell.get("lacuna"))
            if v.get("_cell_file") and v.get("_cf_level") == "ai" and v.get("char"):
                _why_bc = cell_file_basis_problem(ws, v, cell, changed)
                if _why_bc:                        # AI 点名行没有看图以外的合格依据：不填 □、不写事件（汉书 997 张卡关不掉就是这样落的，12-28）
                    slow["AI 点名行缺依据／依据核不过（不落、不写事件）"] += 1
                    slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), _why_bc))
                    continue
            if v.get("_no_event") and not changed:
                skipped[f"已有同字裁定（已落；级别 {v.get('_prior_lvl') or '?'}）"] += 1
                if v.get("_cell_file"):
                    cf_same.append(v)            # 书文已是这个字：不改文本，但事件照写（换包／重放才认得出处）
                continue
            # 点名格（--cell-file）是当下明说的要求，不查；--from-batch 重放早先批照查（CV0 来信 #218）
            if changed and not v.get("_cell_file") and ch not in NOCHAR_CHOICES and ch != "figure":
                # 事件早已写过的旧票（_no_event）也要查：此前跳过这步，人工改对的字每轮又被改回（全唐文 028／045，12-29）
                me = manual_edit_since(wt, f"{bt_dir(text_id)}/{s}.char.json", int(v["u"]), iso(v["ts"]), v["char"],
                                       strict=bool(v.get("_no_event")), max_commits=200 if v.get("_no_event") else 40)
                if me:                           # 票之后有人手改过这格：旧票不回落手改（要回落，人先写一条更晚的人裁）
                    why = (f"票之后 book-text 手改过（{me['commit']} {me['subject']}：{me['old']}→{me['new']}），旧票不回落" if me["commit"]
                           else f"旧票重落前查不清（{me['subject']}），不落")
                    slow[why.split("（")[0]] += 1
                    slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), why))
                    continue
            if changed and guard_later_edit and v.get("_from_event") and (cell.get("c") or "") not in ("", "□", "〓"):
                why = later_edit(wt, f"{bt_dir(text_id)}/{s}.char.json", int(v["u"]), iso(v["ts"]))
                if why:
                    slow["裁定后书文动过或查不清，不自动翻回"] += 1
                    slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), why))
                    continue
            if changed and v.get("_cell_file") and v.get("_cf_level") == "reader":     # 读者级点名只补事件、不改书文
                slow["读者级点名只补事件，书文现字与票字不同，不落"] += 1
                slow_rows.append((v.get("vol"), v.get("a"), v.get("item"), v.get("choice"), v.get("char"), "读者级点名只补事件，书文现字与票字不同，不落"))
                continue
            v["_changed"] = bool(changed)
            ready.append(v)
            if changed:
                plan.setdefault(vol, []).append((cell["a"], cell.get("c") or "", to, src))
    tick("按 u 对格")
    res = {"book": text_id, "votes": len(rows), "latest": len(votes), "fast": len(ready),
           "events_new": sum(1 for v in ready if not v.get("_no_event")),
           "change_text": sum(len(x) for x in plan.values()), "vols_changed": sorted(plan),
           "slow": dict(slow), "skipped": dict(skipped), "plan": {k: [list(x) for x in v] for k, v in plan.items()}, "times": T}
    res["norm_missing"] = norm_missing
    res["page_gate"] = {"held": {f"{k[0]}:{k[1]}": n for k, n in sorted(gate_held.items())}, "held_votes": sum(gate_held.values()),
                        "bad_pages": {vol: {pg: o["n"] for pg, o in sorted(b[0].items())} for vol, b in gate_all.items() if b[0]},
                        "vol_skipped": gate_report, "owner_votes_held": [list(x) for x in gate_user]}
    for (_gv, _gp), _gn in sorted(gate_held.items()):
        print(f"页闸跳过：{text_id} 册{_gv} 页{_gp} 错位格 {gate_all[_gv][0][_gp]['n']}，这次晚落 {_gn} 票")
    if gate_user:
        print(f"⚠ 页闸跳过了用户本人的票 {len(gate_user)} 条：{gate_user[:8]}", file=sys.stderr)
    res["readback"] = readback_counts(_n0 if _decided is None else _decided,
                                      _filtered, len(ready), dict(slow), dict(skipped), _drops)
    if not res["readback"]["ok"]:
        print(f"⚠ 读回：裁定数对不上，{res['readback']['unaccounted']} 条去向不明：{res['readback']}", file=sys.stderr)
    res["undo_pairs"] = [{"vol": r[0], "cell": r[1], "u": r[2], "pair_char": r[3], "book_char": r[4], "status": r[5], "item": r[6]} for r in res_undo]
    if res_undo:
        (out / "撤销整簇待撤回.tsv").write_text("册\t格号\tu\t点选字\t书文现字\t状态\t条目\n" + "".join("\t".join(str(x) for x in r) + "\n" for r in res_undo), encoding="utf-8")
        _todo = [r for r in res_undo if r[5] == "待撤回"]
        if _todo:
            print(f"⚠ 整簇票被撤销、书文还是点选的字，待撤回 {len(_todo)} 格：{[(r[0], r[1]) for r in _todo[:8]]}", file=sys.stderr)
    res["pair_hold_due"] = dt.datetime.fromtimestamp(min(pair_due) / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if pair_due else None
    try:                                         # 干跑也报：本轮会补写几条同字本人票的事件（应只出现在换过图源的册）
        res["same_char_events_planned"] = len(same_char_owner_events(ready, "dry", reviewer, "", data / "books", prior))
    except Exception as e:  # noqa: BLE001
        res["same_char_events_planned"] = f"算不出：{type(e).__name__}"
    sha_miss = [r for r in slow_rows if "页状态账里" in str(r[5])]
    wd_votes = [r for r in slow_rows if "已撤回（withdrawn）" in str(r[5])]
    res["page_sha_miss"] = [{"vol": r[0], "cell": r[1], "item": r[2], "why": r[5]} for r in sha_miss]
    res["reader_vs_owner"] = [{"vol": r[0], "cell": r[1], "item": r[2], "why": r[5]} for r in slow_rows if "读者票与 Sheldon 本人人裁" in str(r[5])]
    res["withdrawn_votes"] = [{"vol": r[0], "cell": r[1], "item": r[2]} for r in wd_votes]
    res["page_sha_alarm"] = sha_miss_streak(root, text_id, {str(r[2]) for r in sha_miss}) if apply else []
    if res["page_sha_alarm"]:
        print(f"⚠ 票的页状态连续 {SHA_MISS_ALARM} 趟以上在账里核不上（这些票一直留在待落清单）：{res['page_sha_alarm'][:10]}", file=sys.stderr)
    wd = root / "待换包后落"
    wd.mkdir(parents=True, exist_ok=True)
    if not cell_votes and not from_batches and not vols and not items:       # 只有整书全票的一轮才覆盖这张清单；点名／补落／只落几册的不动它
      (wd / f"{text_id}.tsv").write_text("册\tu\t票上格号\t条目\t字\t原因\n" + "".join("\t".join(str(x) for x in r) + "\n" for r in swap_wait), encoding="utf-8")
    res["swap_wait"] = len(swap_wait)
    try:                                          # AI 改现字被挡的格 → 待审卡（干跑只出计划；殿本有写库锁不自动开；每书每轮 30 张上限）
        from . import ai_ow_cards as _ow
        res["ai_ow_cards"] = _ow.run(ws, text_id, ow_held, root, apply=apply)
    except Exception as e:  # noqa: BLE001 —— 挂卡是附带，出错不挡落字，但要报
        res["ai_ow_cards"] = {"error": f"{type(e).__name__}: {str(e)[:120]}"}
        print(f"⚠ AI 改现字挂待审卡这步出错（落字不受影响）：{res['ai_ow_cards']['error']}", file=sys.stderr)
    res["card_stat"] = card_stat
    res["card_bad"] = len(card_bad)
    if card_bad:
        (wd / f"{text_id}.卡框对不上.tsv").write_text("册\tu\t格号\t卡item\t卡ver\t票字\t原因\t卡框xywh\t书文框\tIoU\t书文现字\t类型\t邻格\n"
                                                  + "".join("\t".join("" if x is None else str(x) for x in r) + "\n" for r in card_bad), encoding="utf-8")
    res["frame_bad"] = len(frame_bad)
    res["same_frame_bad"] = len(same_frame_bad)
    res["ledger_char_stale"] = len(ledger_char_stale)
    res["frame_check_bug"] = fc_bug
    if fc_bug:
        print(f"  ✗ 框图自检程序出错 {fc_bug} 格：这道自检没有真正跑，要修代码，不是库读不到")
    if fc_warns:
        res["frame_char_warn"] = len(fc_warns)
        print(f"  框图自检提示 {len(fc_warns)} 条（GUJI_FRAMECHECK={_fcc.mode()}；reject 时对不上的不落）：")
        for _w in fc_warns[:20]:
            print("   ", _w)
    if ledger_char_stale:
        (wd / f"{text_id}.账字待更新.tsv").write_text("册\tu\t票上格号\t票号\t票字\t级别\t账里记的字\t书文现字\t现行格号\n"
                                                  + "".join("\t".join("" if x is None else str(x) for x in r) + "\n" for r in ledger_char_stale), encoding="utf-8")
    if same_frame_bad:
        (wd / f"{text_id}.已落框不符.tsv").write_text("册\tu\t票上格号\t票号\t票字\t级别\t原因\t投票时格号\t投票时字\t投票时框\t现行格号\t现行字\t现行框\t书文现字\t比对依据\n"
                                                      + "".join("\t".join("" if x is None else str(x) for x in r) + "\n" for r in same_frame_bad), encoding="utf-8")
    res["look_release"] = {"used": look_used, "invalid": look_invalid}
    res["frame_stat"] = frame_stat                # 字比较只对账里记了字（chars）的行有效，其余只靠框
    if frame_bad:                                # 框对不上／比不了：不静默，单列（票号、两边的字和框）
        (wd / f"{text_id}.框对不上.tsv").write_text("册\tu\t票上格号\t票号\t票字\t级别\t原因\t投票时格号\t投票时字\t投票时框\t现行格号\t现行字\t现行框\t书文现字\t比对依据\n"
                                                    + "".join("\t".join("" if x is None else str(x) for x in r) + "\n" for r in frame_bad), encoding="utf-8")
    anon_wait = [r for r in slow_rows if r[5] in (ANON_WAIT_WHY, ANON_WINDOW_WHY, ANON_NUMBER_WHY, ANON_LOOKUP_WHY)]
    res["anon_wait"] = len(anon_wait)
    if anon_wait and not cell_votes and not from_batches:     # 匿名老票等用户定：票照留不作废，列清单（册、格、条目、档、字、原因）
        aw = root / "等用户定-匿名票"
        aw.mkdir(parents=True, exist_ok=True)
        (aw / f"{text_id}.tsv").write_text("册\t格\t条目\t档\t字\t原因\n" + "".join("\t".join(str(x) for x in r) + "\n" for r in anon_wait), encoding="utf-8")
    out = root / "runs" / f"{text_id}-{time.strftime('%Y%m%dT%H%M%S')}"
    out.mkdir(parents=True, exist_ok=True)
    res["nochar_unlanded"] = [{"vol": r[0], "cell": r[1], "item": r[2], "choice": r[3], "book_char": r[4], "voted_char": r[6]} for r in nochar_open]
    res["nochar_unlanded_with_char"] = [x for x in res["nochar_unlanded"] if x["voted_char"]]       # 选了无字却带了字（与书文不同）：单独一栏，别和纯无字混在一起
    if nochar_open:
        print(f"⚠ 用户本人选了无字、书文仍是字的格 {len(nochar_open)} 个（不自动落，待书线看图）：{[(r[0], r[1]) for r in nochar_open[:8]]}", file=sys.stderr)
        (out / "本人无字票未落.tsv").write_text("册\t格\t条目\t档\t现书文\t说明\t票上填的字\n" + "".join("\t".join(str(x) for x in r) + "\n" for r in nochar_open), encoding="utf-8")
    (out / "留给collect.tsv").write_text("册\t格\t条目\t档\t字\t理由\n" + "".join("\t".join(str(x) for x in r) + "\n" for r in slow_rows),
                                        encoding="utf-8")
    res["stale_same_admin_planned"] = len(stale_same_admin)
    if nothing_to_write(apply, ready, cf_same, extra=stale_same_admin):   # 点名格书文已是这个字时 ready 为空、但事件照写（cf_same）；staff 同字票（stale_same_admin）要回填 confirmed/consumed：别在这里提前返回
        res["out"] = str(out)
        (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        return res
    # 写事件
    from . import dryguard
    dryguard.guard("land-web 写人裁事件")
    stamp = dt.datetime.now(dt.timezone.utc)
    batch = f"H-web-{text_id}-lw-{stamp.strftime('%Y-%m-%d-%H%M%S')}"
    new = [v for v in ready if not v.get("_no_event") and not v.get("_td")]       # 老 web_inbox 票：另写一行人裁
    cf = [v for v in ready if v.get("_cell_file")] + [v for v in cf_same if v.get("_vol")]
    if cf:               # 点名落字同写带 u 的事件：先写事件、写成功才落书文；写不成功抛错，书文一格不落（重跑同 id 幂等）
        from ._cv import RevGate
        from . import decisions_sync
        _g = RevGate(books_dir=data / "books")
        _evs = []
        for _b in sorted({v["_cf_batch"] for v in cf}):
            _evs += cell_event_rows([v for v in cf if v["_cf_batch"] == _b], stamp.strftime("%Y-%m-%dT%H:%M:%SZ"), {v["_vol"]: _g.rev(v["_vol"]) for v in cf})
        _sub = decisions_sync.submit_events(ws, _evs, by="land-web")
        res["cell_file_events"] = {"rows": len(_evs), "inserted": _sub["inserted"], "already": len(_evs) - _sub["inserted"]}
        tick("点名事件")
    decision_ids: dict[int, tuple[str, str]] = {id(v): (str(v["_td"]["ws"]), str(v["_td"]["id"]))
                                                for v in ready if isinstance(v.get("_td"), dict) and v["_td"].get("id")}
    from .decisions_client import DecisionsClient
    dc = DecisionsClient()
    if stale_same_admin:
        # 框与列已核过（char_only=True）且书文已是票字的 staff（reviewer/editor/admin）读者票：只回填原票行的 confirmed=1 / consumed=1，不动书文、不造重复事件
        sc_conf = ballot_confirms(stale_same_admin)
        sc_n_conf = sum(dc.confirm_many(w, items) for w, items in sorted(sc_conf.items()))
        sc_cons: dict[tuple[str, str], list[str]] = {}
        for v in stale_same_admin:
            td = v["_td"]
            ver = str(tvs.get(v["_vol"], "") or "")
            if ver:
                sc_cons.setdefault((str(td["ws"]), ver), []).append(str(td["id"]))
        sc_n_cons = 0
        for (w, ver), ids in sorted(sc_cons.items()):
            try:
                sc_n_cons += dc.mark_consumed(w, ids, ver)
            except Exception as e:  # noqa: BLE001 —— 标记失败不影响已确认状态，下轮补
                res.setdefault("consume_errors", []).append(str(e)[:200])
        res["stale_same_admin_confirmed"] = sc_n_conf
        res["stale_same_admin_consumed"] = sc_n_cons
        tick("admin同字旧账票回填")
    conf = ballot_confirms(ready)                       # 网站票就是 text_decision 里的一行：确认它本身，不另写人裁行（Sheldon 12-13）
    if conf:
        res["confirmed"] = sum(dc.confirm_many(w, items) for w, items in sorted(conf.items()))
        tick("确认票")
    if new:
        from ._cv import RevGate
        gate = RevGate(books_dir=data / "books")
        evs = event_rows(new, batch, reviewer, stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
                         {v["_vol"]: gate.rev(v["_vol"]) for v in new})
        from . import decisions_sync
        sub = decisions_sync.submit_events(ws, evs)        # 单字决定不再写 events：经 Worker /v1/decision/submit-many 进 text_decision（同 id 幂等）
        if sub["inserted"] != len(evs):
            res["events_already"] = len(evs) - sub["inserted"]
        decision_ids.update({id(v): (ws, e["id"]) for v, e in zip(new, evs)})
        res["batch"] = batch
        res["events"] = len(evs)
        tick("写事件推库")
    # 用户本人的网站票、票字＝书文现字（不改文本）：票本身（reader 级）没有事件信封、没有 source_rev，换过图源的册里
    # RevGate 会把它当无锚丢掉，人裁就悬空了（殿本 12-24 67 条）。补写一条带 source_rev 的 human confirm，不动书文，别人的票不算
    same_ev = same_char_owner_events(ready, batch, reviewer, stamp.strftime("%Y-%m-%dT%H:%M:%SZ"), data / "books", prior)
    if same_ev:
        from . import decisions_sync
        _s = decisions_sync.submit_events(ws, same_ev)
        res["same_char_events"] = {"rows": len(same_ev), "inserted": _s["inserted"]}
        tick("同字本人票补带 source_rev 的事件")
    # 写 book-text：每册一个提交（与 collect 同一个 do_book）。有要改的字才检出整个条目目录：local_check 的格式校验、
    # 整理本校验按整条目查，缺文件会误报（史記整条目约 200 MB，首次约 30 秒；克隆留着，之后只取变了的文件）
    if plan:
        _git(wt, "sparse-checkout", "set", "--no-cone", "/scripts/", f"/{bt_dir(text_id).rsplit('/', 1)[0]}/")
    from .collect import apply_edits, reconcile_char_edits
    from .formats.guji_char_cord import dumps
    from .swap.booktext import do_book
    landed = {}
    if apply and any(v in one_x_vols for v in plan):
        ensure_decisions(ws_dir, [v for v in plan if v in one_x_vols])
    for vol, edits in sorted(plan.items()):
        if vol in one_x_vols and apply:
            from .swap.booktext import load_human
            os.environ["GUJI_WORKSPACE"] = str(ws_dir)
            hm = load_human(vol)
            center = center_human_cells(data, vol)
            from .charnorm import required_norm
            same_ = required_norm(data, vol).same             # 缺归一表抛 NormMissing，不退字面比（该册已在上面预检）
            fu = human_u_follow(data, vol, json.loads((wt / bt_dir(text_id) / f"{stems[vol]}.char.json").read_text(encoding="utf-8")), same_)
            eff = None if hm is None else {**hm, **{a: c for a, c in fu["follow"].items() if a not in hm}}     # 按格号读到的 ∪ 按 u 跟上的
            miss_cells = [k for k, _ in fu["no_u"] if hm is not None and k.split(":", 1)[1] not in hm]
            bad = human_ledger_problem(vol, center, eff)
            print(f"[land-web] 1.x 册 {vol} 人裁账：中心库 {len(center)} 格；按格号读到 {None if hm is None else len(hm)}、按 u 跟到现格再加 "
                  f"{0 if eff is None or hm is None else len(eff) - len(hm)}（字不同 {len(fu['diff'])}，己已巳等）；仍跟不上 {len(fu['lost']) + len(miss_cells)} 格"
                  f"（u 已不在现文本 {len(fu['lost'])}：{[x[1] for x in fu['lost']][:20]}；无 u 且格号也读不到 {len(miss_cells)}：{miss_cells[:20]}）"
                  + (f"；拦：{bad}" if bad else "；通过"), flush=True)
            if bad:
                landed[vol] = {"status": "guard-stop", "why": bad, "commit": None, "n": len(edits)}
                continue
        s = stems[vol]
        vdir = wt / bt_dir(text_id)
        char = json.loads((vdir / f"{s}.char.json").read_text(encoding="utf-8"))
        cef = vdir / f"{s}.char-edits.json"
        ce_doc = json.loads(cef.read_text(encoding="utf-8")) if cef.exists() else None
        ce_new, edits, _notes, ce_changed = reconcile_char_edits(ce_doc, edits, f"land-web {batch}")
        if not edits:
            continue
        if ce_changed:
            if ce_new is None:
                cef.unlink()
            else:
                cef.write_text(json.dumps(ce_new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        new_char = apply_edits(char, edits)
        exp = out / "export" / vol
        exp.mkdir(parents=True, exist_ok=True)
        new_char["version"] = char.get("version", new_char.get("version"))
        (exp / f"{s}.char.json").write_text(dumps(new_char), encoding="utf-8", newline="\n")
        (exp / f"{s}.cord.json").write_bytes((vdir / f"{s}.cord.json").read_bytes())
        _lv = Counter("AI级" if v.get("_level") == "ai" else "人裁" for v in ready if v.get("_vol") == vol)     # 标题按事件级别写，不一律写「人裁」（12-23 KX 康熙 03 增 47 格是 AI 级）
        _lv_s = "、".join(f"{k}{n}" for k, n in sorted(_lv.items())) or "人裁"
        title = f"{vol}：网站票定字 {len(edits)} 格直接落文本（land-web，patch；{_lv_s}）"
        one_x = vol in one_x_vols
        if one_x and vol not in one_x_direct_vols:
            drop_1x_branch(vol)                  # 上一个 1.x PR 已合、分支还在：确认是已合 PR 的头才删，免得推送非快进被拒
        evts = [str(v["item"]) for v in ready if v.get("_vol") == vol and str(v.get("item", "")).startswith("evt_")][:3]
        cprov = {c["prov"] for c in (cell_votes or []) if c.get("prov") and cmp_key(c["vol"]) == cmp_key(vol)}
        prov = provenance or (" ".join(sorted(cprov)) if cprov else None) or (" ".join(evts) if evts else None)   # 提交信息「版本记录」行要带出处（GUJI／evt_／op_），否则 book-text 每日合并检查报缺
        r = do_book(wt, ws_dir, vol, text_id, exp, note=f"{vol} 网站票快道落定：{len(edits)} 格" + (f"；批次 {batch}" if new else "") + (f"；出处 {prov}" if prov else ""), push=True,
                    provenance=prov, source="land-web",
                    pending={}, out_dir=out / "book-text", merge=False, title=title, store_lineage=False,
                    detail=["定字（" + _lv_s + "）：" + "、".join(f"{a} {o or '□'}→{c}" for a, o, c, _ in edits[:40])])
        landed[vol] = {"status": r.get("status"), "why": r.get("why"), "commit": r.get("commit"), "n": len(edits)}
        if apply and r.get("status") in ("pushed", "committed", "merged"):          # 读回：重读 book-text，逐格核现字＝要落的字
            rb = readback_text(wt, bt_dir(text_id), s, edits, lambda x_, y_, _v=vol: same(_v, x_, y_))
            landed[vol]["readback"] = {"n": rb["n"], "ok": rb["ok"], "bad": rb["bad"][:20]}
            if rb["bad"]:
                res.setdefault("readback_errors", []).append({"vol": vol, "bad": rb["bad"][:20]})
                print(f"⚠ 读回：{vol} 册落了 {rb['n']} 格、读回对上 {rb['ok']}、对不上 {len(rb['bad'])}：{rb['bad'][:10]}", file=sys.stderr)
        if one_x and r.get("pr"):
            landed[vol]["pr"] = r["pr"]
            if merge_1x and r.get("status") == "pr-opened":     # 已过 local_check：按用户 12-05「落，按小版本升」投 dev 自合
                ok, why = merge_1x_pr(r["pr"])
                landed[vol]["status"] = "merged" if ok else "pr-opened"
                if not ok:
                    landed[vol]["why"] = why
                else:       # 1.x 册 PR 合了才算落成：补记看板 bt.land（do_book 只在直推时记）
                    from .swap.booktext import note_land as _note_land, _chapter as _ch_of
                    _note_land(ws_dir, vol, _ch_of(vol), merge=False, source="land-web", commit=r.get("commit"))
        tick(f"book-text {vol}")
    res["book_text"] = landed
    # 落完标 consumed（只标真落了的）：以后待落地一眼可见；漏标靠 `guji decision consumed-audit` 兜底核
    marked = 0
    for (w, ver), ids in sorted(consume_plan(ready, decision_ids, landed, tvs, text_id).items()):
        try:
            marked += dc.mark_consumed(w, ids, ver)
        except Exception as e:  # noqa: BLE001 —— 标记失败不影响已落的文本，下轮 sweep 补
            res.setdefault("consume_errors", []).append(str(e)[:200])
    res["consumed"] = marked
    res["out"] = str(out)
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def add_parser(sub) -> None:
    p = sub.add_parser("land-web", help="网站待审票快道落定：会员改字票 → 只带 u 锚的人裁事件 → book-text（缺省干跑）")
    p.add_argument("text_id", help="书 ID（如 988g3f0wsu；不叫 book：cv 入口见 book 参数就要求 -w）")
    p.add_argument("--apply", action="store_true", help="真写：推人裁事件、推 book-text dev（缺省只干跑出计划）")
    p.add_argument("--items", nargs="+", default=None, help="只落这些条目（pi_…）")
    p.add_argument("--vols", nargs="+", default=None, help="只落这些册（工作区册名，如 02）")
    p.add_argument("--from-batch", nargs="+", default=None, dest="from_batches",
                   help="不读网站票：把这些批次里已在库的人裁事件（带 u、有 shape）补落到 book-text（不写新事件）")
    p.add_argument("--cell-file", help="tsv（带表头；册、u、字、级别 ai/human/reader、来源 线名/用途 必填；格号、出处、批、依据类别、依据说明 可选（AI 级填 □ 必须给依据类别）；level=human／reader 必须有出处；reader 只补事件不改书文）：各书线点名的格直接落，字过 canon；落字同时写带 u 的事件（level 照点名表记，同点名重跑同 id 不重复；事件写不成功则书文不落）")
    p.add_argument("--revert-file", help="单格撤回（把书文改回改前的字、作废落下现字的 AI 行、写撤回事件）：tsv 列 册、格号、u、现字、原字、原因、出处、线名；默认干跑，加 --apply 才写")
    p.add_argument("--void-extra", action="store_true", help="配合 --revert-file：同意作废指定批（撤回表「批」列）以外、同样落下现字的 AI 事件；不加就整格拒、并醒目列出这些事件")
    p.add_argument("--anon-landed", action="store_true", help="配合 --revert-file：要撤的字是非本人的匿名／读者票经 land-web「网站人裁定字」提交落的（不是 AI 行）：窄口只核书文提交史，不作废任何决定行")
    p.add_argument("--undo-pairs", action="store_true", help="已落字后的整簇撤销：被同一会员撤销的 pair 票，窄口全满足才改回落前字（缺省干跑，加 --apply 才写）")
    p.add_argument("--max-cells", type=int, default=20, help="--revert-file 每次最多格数（缺省 20）")
    p.add_argument("--provenance", help="提交信息出处（GUJI-n／evt_…）；--cell-file 落字必给（或点名表有「出处」列、或设 GUJI_PROVENANCE）")
    p.add_argument("--guard-later-edit", action="store_true",
                   help="配 --from-batch：书文现字不是□、裁定之后这格在书文里改过（换包、批量改字都算）或历史取不到的，不落、列清单（控制台自动补落用）")
    p.add_argument("--include-ai", action="store_true", help="配 --from-batch：AI 级（level=ai）confirm 也补落字（缺省只落人裁）")
    p.add_argument("--allow-1x", nargs="*", default=None, metavar="册",
                   help="1.x 册也落（改已发布文本：须用户点头；book-text 照常升 patch，do_book 对 1.x 要求人裁在账）；"
                        "后面跟册名就只落这些册，不跟＝所有 1.x 册。上一个 swap/<册>-1x PR 没合的册这轮跳过")
    p.add_argument("--merge-1x", action="store_true",
                   help="1.x 册开的 PR 过了 local_check 就转正、squash 合进 dev、删分支（用户 12-05「落，按小版本升」）")
    p.add_argument("--skip-vols", nargs="+", default=None, help="这些册不落（暂停／冻结的册；票留着）")
    p.add_argument("--ws", default=None, help="中心库工作区（缺省＝书 ID；殿本 96mid1ogzk 自动对 siku-zongmu）")
    p.add_argument("--reviewer", default=os.environ.get("GUJI_REVIEWER", "sheldon"))
    p.add_argument("--root", default=os.environ.get("GUJI_LAND_WEB_ROOT", str(Path.home() / "land-web")),
                   help="book-text 部分克隆、骨架工作区、报告放哪")


# ---- 单格撤回（--revert-file）：把一格书文改回改前的字；不是落票（GM2 12-24，GM4／QTW 全唐文 086／088）----
REVERT_COLS = ("册", "格号", "u", "现字", "原字", "原因", "出处", "线名")
# 可选列「批」：要撤的那批名（可多个，逗号分隔，前缀匹配）。落下现字的 AI 行不在这些批里的，单独醒目列出，加 --void-extra 才作废（GM3 12-25，KX 1225b 事件）


def read_revert_file(path, max_cells: int = 20) -> list[dict]:
    """列：册、格号、u、现字（书文现在的字，即被 AI 落上的）、原字（要改回的字）、原因、出处、线名。与 guji uid retire-cell 的前列同名同序。"""
    import csv
    out = []
    with open(path, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        miss = [c for c in REVERT_COLS if c not in (rd.fieldnames or [])]
        if miss:
            raise SystemExit(f"撤回表缺列：{miss}（需要 {'、'.join(REVERT_COLS)}）")
        for n, r in enumerate(rd, 2):
            src = (r.get("线名") or "").strip()
            if not SRC_RE.match(src) or src.lower().startswith(("member", "anon")):
                raise SystemExit(f"撤回表第 {n} 行：「线名」写 ASCII 线名／用途（不许会员号／匿名号），现为 {src!r}")
            if not (r.get("出处") or "").strip() or not (r.get("原因") or "").strip():
                raise SystemExit(f"撤回表第 {n} 行：「出处」「原因」必填")
            if len(r["现字"].strip()) != 1 or len(r["原字"].strip()) != 1 or r["现字"].strip() == r["原字"].strip():
                raise SystemExit(f"撤回表第 {n} 行：现字、原字各一个字且不同")
            out.append({"vol": r["册"].strip(), "a": r["格号"].strip(), "u": int(r["u"]), "cur": r["现字"].strip(), "old": r["原字"].strip(),
                        "why": r["原因"].strip(), "prov": r["出处"].strip(), "src": src,
                        "batches": [x.strip() for x in re.split(r"[,，、\s]+", (r.get("批") or "").strip()) if x.strip()]})
    if len(out) > max_cells:
        raise SystemExit(f"撤回表 {len(out)} 格超过上限 {max_cells}（--max-cells 可调）")
    return out


def newer_rulings(rows: list[dict], commit_ts: str, *, skip_ballots: bool = True) -> list[dict]:
    """落字提交之后这一格（按册＋u 取的决定行）有没有别的裁定：时间晚于落字提交、没作废的行（读者票行不算，它们就是落字的那批票）。
    --anon-landed 撤回用：有更新的 AI／人裁就不退（GM2 12-24：退之前查 12-19 之后没有更新的裁定）。"""
    out = []
    for x in rows:
        if str(x.get("status") or "") == "void" or str(x.get("batch") or "").startswith("revert-"):
            continue
        if skip_ballots and str(x.get("id") or "").startswith("cr:i:"):
            continue
        if str(x.get("ts") or "") > commit_ts:
            out.append(x)
    return out


def cell_history(wt: Path, rel: str, u: int, *, max_commits: int = 60, since: str = "2026-11-01") -> list[dict]:
    """这格（按 u）在 book-text 里的字的变化史，新→旧：[{sha, msg, c}]（每个动过这个文件的提交里这格的字）。"""
    if _git(wt, "rev-parse", "--is-shallow-repository").strip() == "true":      # 部分克隆是 depth 1：先按日期补历史（只补提交，文件内容按需取）
        _git(wt, "fetch", "-q", "--shallow-since=" + since, "origin", "+refs/heads/dev:refs/remotes/origin/dev")
    shas = _git(wt, "log", f"-n{max_commits}", "--format=%H", "origin/dev", "--", rel).split()
    hist = []
    for sha in shas:
        try:
            doc = json.loads(_git(wt, "show", f"{sha}:{rel}"))
        except Exception:  # noqa: BLE001
            continue
        cell = u_index(doc).get(u)
        msg = _git(wt, "show", "-s", "--format=%B", sha)
        ts_ = _git(wt, "show", "-s", "--format=%cI", sha).strip()
        hist.append({"sha": sha, "msg": msg, "ts": ts_, "c": None if cell is None else cell.get("c")})
    return hist


def revert_check(hist: list[dict], cur: str, old: str, ai_ids: list[str], ai_batches: list[str]) -> tuple[bool, str, str | None]:
    """从提交史核「改前字」：现字要等于最新提交里的字；最近一次改这格的提交必须是落了现字的 AI 提交（提交信息带那条 AI 行的 id 或批名），
    且它之前的字＝撤回表写的原字。落字之后该格又被别的提交改过（含改走再改回）＝最近一次改动不是 AI 提交，拒。返回 (ok, 说明, 提交)。"""
    if not hist:
        return False, "查不到这格的提交史", None
    if hist[0]["c"] != cur:
        return False, f"现字不符：book-text 现为 {hist[0]['c']!r}，表写 {cur!r}", None
    for i, h in enumerate(hist):
        nxt = hist[i + 1] if i + 1 < len(hist) else None
        if nxt is None:
            return False, "提交史里找不到这格的改动（历史太长或这格自建册起就是现字）", None
        if nxt["c"] != h["c"]:                 # h 是最近一次改这格的提交；nxt 是它之前
            ids = [x for x in ai_ids if x and x in h["msg"]] + [b for b in ai_batches if b and b in h["msg"]]
            # land-web 落字提交的标题是固定写法，信息只列前 40 格、不带 AI 行 id／批名（--cell-file 落字就是这样）：
            # 标题对得上、且这格确有落现字的 AI 行（ai_ids 非空）也认；父提交的字仍要等于原字（下面核）（GM2 12-24）
            if not ids and ai_ids and re.search(r"网站票定字 \d+ 格直接落文本（land-web", (h["msg"] or "").splitlines()[0] if h["msg"] else ""):
                ids = ["land-web 标题"]
            if not ids:
                return False, f"最近一次改这格的提交 {h['sha'][:10]} 不是落 AI 裁定的提交（提交信息没有那条 AI 行的 id／批名）：之后被别的提交改过，不能盖回", h["sha"]
            if nxt["c"] != old:
                return False, f"改前字不符：提交 {h['sha'][:10]} 之前是 {nxt['c']!r}，表写 {old!r}", h["sha"]
            return True, f"改前字 {old!r} 核实（落字提交 {h['sha'][:10]}）", h["sha"]
    return False, "未找到改动", None


def undo_hist_check(hist: list[dict], cur: str, old: str, *, pair_ts: int | None = None, item: str | None = None,
                    a: str | None = None) -> tuple[bool, str, str | None]:
    """整簇撤销的书文核对：现字＝最新提交里的字；落字提交＝最近一次改这格的提交，它的父提交这格的字＝要改回的字；
    落字之后没有别的提交改过这格（最近一次改动就是落字提交，由取法保证）。给了 ``pair_ts``（pair 票点选毫秒）时再核出处（GM2 12-24）：
    落字提交时间不早于 pair 票，且满足其一：提交信息含该条目 id；含「格号 原字→现字」；标题是 land-web 落字的固定写法（信息只列前 40 格，超过的不在信息里），
    对不上记「落字提交对不上」，防止撤掉别人手改成同字的。返回 (ok, 说明, 落字提交)。"""
    if not hist:
        return False, "查不到这格的提交史", None
    if hist[0]["c"] != cur:
        return False, f"现字不符：book-text 现为 {hist[0]['c']!r}，要撤的是 {cur!r}", None
    for i, h in enumerate(hist):
        nxt = hist[i + 1] if i + 1 < len(hist) else None
        if nxt is None:
            return False, "提交史里找不到这格的改动（历史太长或自建册起就是现字）", None
        if nxt["c"] != h["c"]:
            if nxt["c"] != old:
                return False, f"落字前的字不符：提交 {h['sha'][:10]} 之前是 {nxt['c']!r}，要改回 {old!r}", h["sha"]
            if pair_ts is not None:
                try:
                    early = dt.datetime.fromisoformat(str(h.get("ts"))) < dt.datetime.fromtimestamp(pair_ts / 1000, dt.timezone.utc)
                except (TypeError, ValueError):
                    early = True
                msg = h.get("msg") or ""
                title = msg.splitlines()[0] if msg else ""
                landweb_title = bool(re.search(r"网站票定字 \d+ 格直接落文本（land-web", title))      # 提交信息只列前 40 格，一册一次落超过 40 格时后面的不在信息里（GM2 12-24）：
                #   标题是 land-web 落字的固定写法 + 时间不早于 pair 票 + 这格在该提交前后的内容确是 旧字→票字（hist 取的就是父提交与该提交，已核）也认
                if early or not ((item and item in msg) or (a and f"{a} {old}→{cur}" in msg) or landweb_title):
                    return False, f"落字提交对不上（提交 {h['sha'][:10]}：{'早于 pair 票' if early else '提交信息没有该条目／该格的改字记录'}）", h["sha"]
            return True, f"落字前的字 {old!r} 核实（落字提交 {h['sha'][:10]}）", h["sha"]
    return False, "未找到改动", None


def undo_gate(p: dict, undo: dict, cur: str | None, others: list[dict]) -> str:
    """整簇撤销窄口（GM2 12-24）：全部满足才返回 ""，否则返回不撤回的原因。p＝被撤的 pair 票，undo＝同人同条目的 pair_undo 票，
    cur＝书文现字，others＝该 u 在 pair 票之后的所有别的裁定行（人裁、读者、会员、AI，不含这张 pair 票和撤销票本身）。"""
    voter = str(p.get("voter") or "")
    if not voter or voter != str(undo.get("voter") or ""):
        return "投票人对不上"
    if not is_member(voter):
        return "投票人不是会员号（匿名或读不出的不走窄口）"
    if int(undo.get("ts") or 0) <= int(p.get("ts") or 0):
        return "撤销票不晚于 pair 票"
    if cur is None or cur != (p.get("char") or ""):
        return "书文现字不是 pair 票的字"
    if others:
        return f"该 u 在 pair 票之后还有别的裁定 {len(others)} 条（{others[0].get('id')}），不动"
    if not p.get("_td") or not isinstance(p["_td"], dict) or not p["_td"].get("id"):
        return "pair 票没有对应的决定行 id，对不上要作废的那一条"
    return ""


def reopen_cards(ws: str, text_id: str, cells: list[tuple[str, str]], root: Path, *, note: str = "整簇点选已被撤销，请再看一次",
                 src: str = "script:pair-undo", cands: dict | None = None, expect_u: dict | None = None) -> list[dict]:
    """整簇撤销后把待审卡重开：对每格 ``guji pending add --recheck --recheck-intent ask_again``（备注「整簇点选已被撤销」），再 db sync。
    已经是开着的复审卡就跳过（幂等）。在 root 下建干净的本地工作区（只拉册配置与该册待审清单）。"""
    import subprocess
    home = root / "pend-home"
    wsd = root / "pend-ws" / ws
    wsd.mkdir(parents=True, exist_ok=True)
    (wsd / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
    (wsd / "workspace.yaml").write_text(f"id: {ws}\n", encoding="utf-8")
    env = {**os.environ, "GUJI_DATA_HOME": str(home), "GUJI_WORKSPACE": str(wsd)}
    out = []
    def run(*args):
        return subprocess.run(["guji", *args], capture_output=True, text=True, env=env)
    for vol in sorted({v for v, _ in cells}):
        rel = f"feedback/lists/pending/{ws}/{vol}.items.jsonl"
        r = run("db", "pull", "-w", str(wsd), "--only", f"books/{vol}.yaml", rel)
        if r.returncode:
            out += [{"vol": v, "cell": a, "ok": False, "why": "拉待审清单失败：" + (r.stderr or r.stdout)[-120:]} for v, a in cells if v == vol]
            continue
        link = wsd / "books"
        if not link.exists():
            link.symlink_to(home / "main" / ws / "books")
        last: dict = {}
        for ln in (home / "main" / ws / rel).read_text(encoding="utf-8").splitlines():
            d = json.loads(ln)
            last[d.get("cell")] = d
        for v, a in cells:
            if v != vol:
                continue
            d = last.get(a) or {}
            if d.get("state") == "open" and (d.get("doc") or {}).get("recheck_intent") == "ask_again":
                out.append({"vol": v, "cell": a, "ok": True, "why": "卡已是开着的复审卡，跳过"})
                continue
            old_reason = str((d.get("doc") or {}).get("pending_reason") or "")
            r = run("pending", "add", vol, a, "-w", str(wsd), "--text-id", text_id, "--chapter", vol.zfill(3), "--recheck", "--recheck-intent", "ask_again",
                    "--note", note, "--src", src,
                    *(["--allow-unknown", "--unknown-why", "整簇撤销重开，旧卡没记原因"] if old_reason in ("", "unknown", "recheck") else []),
                    *(["--expect-u", f"{a}={(expect_u or {})[(v, a)]}"] if (expect_u or {}).get((v, a)) is not None else []),   # 账里该格的 u 对不上就拒开（防旧址指错格，GM4 12-26）
                    *[x for c in (((cands or {}).get((v, a)) or "") if isinstance((cands or {}).get((v, a)), str) else ()) for x in ("--cand", c)],
                    *(["--cand-by", "GM4：候选＝书文现字（cv 没算 3c 候选，点选页点了『都不是／看不清／切分』的格补挂）"] if (cands or {}).get((v, a)) else []))
            out.append({"vol": v, "cell": a, "ok": r.returncode == 0, "why": (r.stderr or r.stdout)[-120:] if r.returncode else "已重开"})
        if any(o["ok"] for o in out if o["vol"] == vol):
            r = run("db", "sync", "-w", str(wsd), "--only", rel)
            if r.returncode:
                out.append({"vol": vol, "cell": "*", "ok": False, "why": "db sync 失败：" + (r.stderr or r.stdout)[-120:]})
    return out


def pair_undo_ticket(ids: list[str], undo_ctx: dict | None) -> str:
    """整簇撤销的删单号：``pair_undo:<条数>:<首个条目号>``。只用条目号（pi_…），不用票行号（cr:i:…:<投票人号>~ts 带会员号／匿名号，不进作废记录）。"""
    items = sorted({str(v.get("item")) for v in (undo_ctx or {}).values() if v.get("item")})
    return f"pair_undo:{len(ids)}:{items[0] if items else 'anon-batch'}"


def revert_void_args(todo: list, ids: list[str]) -> tuple[str, str]:
    """单格撤回作废 AI 行的 (删单号, 批准出处)：删单号只放条数和这批 id 的短摘要，不放条目原号（票行号里可能带投票人号）。"""
    import hashlib
    digest = hashlib.sha1("\n".join(sorted(ids)).encode("utf-8")).hexdigest()[:8]
    prov = " ".join(sorted({c["prov"] for c, *_ in todo}))[:100]
    return f"revert:{len(ids)}:h{digest}", f"单格撤回（出处 {prov}）"


def run_revert(text_id: str, cells: list[dict], *, apply: bool = False, root: Path = Path.home() / "land-web", ws: str | None = None,
               undo_ctx: dict | None = None, void_extra: bool = False) -> dict:
    """单格撤回：书文改回原字（号不变；cord／实体／标点和落字走同一套 do_book）、作废落下现字的那条 AI 行（void 留档可 restore）、
    写一条带 u 的撤回事件（level=ai、批 revert-…，land-web 不当落字票）；待审卡不动。有本人裁定、对不上历史的格一律拒。默认只干跑。"""
    from .textid import require_text_id
    from .decisions_client import DecisionsClient
    text_id = require_text_id(text_id, what="书 ID")
    db = _d1()
    ws = ws or ws_of(db, text_id)
    names = book_names(db, ws)
    dc = DecisionsClient()
    root.mkdir(parents=True, exist_ok=True)
    wt = partial_clone(root / "book-text")
    all_names = [Path(n).name[:-len(".char.json")] for n in _git(wt, "ls-tree", "--name-only", "HEAD", bt_dir(text_id) + "/").split() if n.endswith(".char.json")]
    res: dict = {"cells": [], "applied": False}
    todo = []
    stems = {c["vol"]: vol_stem(all_names, c["vol"]) for c in cells}
    sparse_vols(wt, text_id, [s for s in stems.values() if s])
    prior = human_by_u(db, ws, {c["u"] for c in cells}, names)
    for c in cells:
        vol = book_of_prefix(c["vol"], names) if names else c["vol"]
        s = stems.get(c["vol"])
        r = {"vol": c["vol"], "a": c["a"], "u": c["u"], "cur": c["cur"], "old": c["old"], "ok": False}
        res["cells"].append(r)
        if not s:
            r["why"] = "book-text 没有这一册"
            continue
        rel = f"{bt_dir(text_id)}/{s}.char.json"
        char = json.loads((wt / rel).read_text(encoding="utf-8"))
        cell = u_index(char).get(c["u"])
        if cell is None:
            r["why"] = "u 不在 book-text 现文本"
            continue
        if cell.get("a") != c["a"] or cell.get("c") != c["cur"]:
            r["why"] = f"对不上：book-text 这个 u 现在是 {cell.get('a')} {cell.get('c')!r}，表写 {c['a']} {c['cur']!r}（防删错）"
            continue
        pr = prior.get((vol, c["u"])) or prior.get((c["vol"], c["u"]))
        uc = (undo_ctx or {}).get((c["vol"], c["u"]))
        if uc is not None:                       # 整簇撤销的窄口（GM2 12-24）：闸已在 undo_gate 里全部核过；这里只核书文提交史
            hist = cell_history(wt, rel, c["u"])
            ok_, why_, sha_ = undo_hist_check(hist, c["cur"], c["old"], pair_ts=uc.get("pair_ts"), item=uc.get("item"), a=c["a"])
            if ok_ and uc.get("anon"):               # 匿名票落字的撤回：真人裁的格不能借它退；落字提交之后有更新的裁定也不退
                _h = next((h for h in hist if h["sha"] == sha_), None)
                _rows = u_rows(dc, ws, vol, c["u"])
                _human = [x for x in _rows if x.get("level") == "human" and str(x.get("status") or "") != "void"
                          and str(x.get("batch") or "").startswith(("H-sheldon", "H-user")) ]
                _new = newer_rulings(_rows, str((_h or {}).get("ts") or ""))
                if pr:
                    ok_, why_ = False, f"有本人裁定（{pr.get('id')} {pr.get('shape') or pr.get('v')}），不借匿名撤回退掉"
                elif _human:
                    ok_, why_ = False, f"这格有用户人裁（{_human[0].get('id')}），不退"
                elif _new:
                    ok_, why_ = False, f"落字提交之后还有更新的裁定（{_new[0].get('id')} {_new[0].get('level')} {_new[0].get('value')!r}），不退"
            r.update(ok=ok_, why=why_, commit=sha_, void_ids=list(uc["ballot_ids"]), card_note="待审卡要重开（pending add --recheck --recheck-intent ask_again）", undo=True)
            if ok_:
                todo.append((c, vol, s, rel, char, [{"id": i_} for i_ in uc["ballot_ids"]]))
            continue
        if pr:
            r["why"] = f"有本人裁定（{pr.get('id')} {pr.get('shape') or pr.get('v')}），不撤回"
            continue
        rows, cur_seq = [], 0
        while True:
            rr, cur_seq, more = dc.rows_page(ws, since_seq=cur_seq, level="ai", book=vol)
            rows += [x for x in rr if x.get("u") == c["u"] and x.get("kind") == "confirm"]
            if not more:
                break
        landing = [x for x in rows if x.get("value") == c["cur"]]
        want = c.get("batches") or []
        _bs = lambda x: str(x.get("batch") or "")
        if want:
            extra = [x for x in landing if not any(_bs(x).startswith(w) for w in want)]
        else:                                   # 没写「批」列：落下现字的 AI 行来自多个批就分不清要撤哪批，全算额外
            extra = list(landing) if len({_bs(x) for x in landing}) > 1 else []
        if extra:
            r["extra_void"] = [{"id": x["id"], "batch": x.get("batch"), "value": x.get("value")} for x in extra]
            res.setdefault("extra_void_WARNING", []).append(f"{c['vol']} {c['a']}：除指定批外，还有 {len(extra)} 条落下现字的 AI 事件会被一并作废（"
                                                            + "；".join(f"{x['id']}@{x.get('batch')}" for x in extra[:5]) + "）；要连它们一起作废请加 --void-extra")
            if not void_extra:
                r["why"] = "要作废指定批以外的 AI 事件，见 extra_void；确认要作废请加 --void-extra（或在撤回表「批」列写全这些批）"
                continue
        ok, why, sha = revert_check(cell_history(wt, rel, c["u"]), c["cur"], c["old"], [x["id"] for x in landing], [x.get("batch") for x in landing])
        r.update(ok=ok, why=why, commit=sha, void_ids=[x["id"] for x in landing], card_note="待审卡不动（保持开着）")
        if ok:
            todo.append((c, vol, s, rel, char, landing))
    if not apply or not todo:
        return res
    from . import dryguard
    dryguard.guard("land-web 单格撤回")
    if not undo_ctx:                             # 硬删闸提到改书文之前：删单号／批准出处不合格就整批不动（免得书文改了、决定行没作废）
        from .hard_delete import HardDeleteRefused, record_text
        _pre = sorted({x["id"] for c, vol, s, rel, char, landing in todo for x in landing})
        if _pre:
            try:
                _t, _a = revert_void_args(todo, _pre)
                record_text("单格撤回：改回改前字，作废落下现字的 AI 行", _t, _a)
            except HardDeleteRefused as e:
                res["stopped"] = f"硬删闸拒绝（{e}），书文不动；补好删单号／批准出处后重跑"
                return res
    from . import decisions_sync
    from .collect import apply_edits, reconcile_char_edits
    from .formats.guji_char_cord import dumps
    from .swap.booktext import do_book
    _git(wt, "sparse-checkout", "set", "--no-cone", "/scripts/", f"/{bt_dir(text_id).rsplit('/', 1)[0]}/")      # 改字要检出整个条目目录：local_check 的格式校验按整条目查，缺文件会误报（同 land-web 落字）
    stamp = dt.datetime.now(dt.timezone.utc)
    ts = stamp.strftime("%Y-%m-%dT%H:%M:%SZ")
    out = root / "runs" / f"{text_id}-revert-{time.strftime('%Y%m%dT%H%M%S')}"
    out.mkdir(parents=True, exist_ok=True)
    # 1 事件先写（写不成功抛错，书文不动）
    evs = []
    for c, vol, s, rel, char, landing in todo:
        v = {"_vol": vol, "u": c["u"], "char": c["old"], "_bt_a": c["a"], "_cf_level": "ai", "_cf_src": c["src"], "prov": c["prov"],
             "_cf_batch": f"revert-{re.sub(r'[^A-Za-z0-9_.-]', '-', c['src'])}-{stamp:%Y%m%d}"}
        (e,) = cell_event_rows([v], ts, None)
        e["id"] = "evt_rv_" + hashlib.sha256(json.dumps([vol, c["u"], c["cur"], c["old"], c["prov"]], ensure_ascii=False).encode()).hexdigest()[:20]
        e["payload"]["channel"] = "revert"
        e["payload"]["basis"] = "revert"           # 撤回事件的 basis 登记代码（config/ai_basis.json）：带被撤事件号与理由（GM3 12-28）
        e["payload"]["revert_of"] = [x["id"] for x in landing]
        e["payload"]["revert_reason"] = str(c["why"])
        e["payload"]["note"] = f"撤回 {','.join(x['id'] for x in landing)[:200]}：{c['why']}；出处 {c['prov']}"
        evs.append(e)
    sub = decisions_sync.submit_events(ws, evs, by="land-web")
    res["events"] = {"rows": len(evs), "inserted": sub["inserted"]}
    if undo_ctx:                                 # 整簇撤销：先作废那条 pair 票转成的人裁并读回，再改书文（GM2 12-24）；失败就停，不动书文
        _ids = sorted({x["id"] for c, vol, s, rel, char, landing in todo for x in landing})
        if _ids:                                  # 匿名票落字的撤回（--anon-landed）没有要作废的决定行：票行留着读者级，由 voter 闸挡着不再落
            from .hard_delete import HardDeleteRefused
            try:                                  # 删单号只放条目号，不放票行号：票行号 cr:i:…:<投票人号>~ts 里带会员号／匿名号，不能进作废记录（GM4 12-25 复核）
                vr = dc.void(ws, ids=_ids, dry_run=False, by="GM4-pair-undo", reason="整簇点选被同一会员撤销（via=pair_undo）：作废该票，书文改回落前字",
                             ticket=pair_undo_ticket(_ids, undo_ctx), approval="整簇点选撤销规则（GM2 12-24，同一会员撤销自己的整簇票）")
            except HardDeleteRefused as e:        # 新闸拒删：停在书文改动之前，只跳过这批，别抛出去让整条命令崩（事件已写，重跑幂等）
                res["stopped"] = f"作废被硬删闸拒绝（{e}），书文不动；补删单号／批准出处后重跑"
                return res
            res["void"] = {"ids": _ids, "deleted": vr.get("deleted")}
            if not vr.get("deleted"):
                res["stopped"] = "作废没有生效（deleted 为空），书文不动；重跑幂等"
                return res
    # 2 书文改回（同落字的 apply_edits／do_book）
    byv: dict = {}
    vol_of_stem: dict = {}
    for c, vol, s, rel, char, landing in todo:
        byv.setdefault(s, []).append((c["a"], c["cur"], c["old"], "revert"))
        vol_of_stem[s] = vol
    res["book_text"] = {}
    for s, edits in byv.items():
        vdir = wt / bt_dir(text_id)
        char = json.loads((vdir / f"{s}.char.json").read_text(encoding="utf-8"))
        cef = vdir / f"{s}.char-edits.json"
        ce_doc = json.loads(cef.read_text(encoding="utf-8")) if cef.exists() else None
        ce_new, edits2, _n, ce_changed = reconcile_char_edits(ce_doc, edits, "land-web revert")
        if ce_changed:
            if ce_new is None:
                cef.unlink()
            else:
                cef.write_text(json.dumps(ce_new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        new_char = apply_edits(char, edits2)
        # 改回 □ 的格要恢复阙文标记（lacuna），否则读回比对不过、□ 也不再是未识别占位（GM2 12-24：退 6 格时漏了）
        _back = {e[0] for e in edits2 if e[2] == "□"}
        if _back:
            for _p in new_char.get("pages", []):
                for _c in _p.get("columns", []):
                    for _x in _c.get("cells", []):
                        if _x.get("a") in _back and _x.get("c") == "□":
                            _x["lacuna"] = True
        exp = out / "export" / vol_of_stem[s]
        exp.mkdir(parents=True, exist_ok=True)
        new_char["version"] = char.get("version", new_char.get("version"))
        (exp / f"{s}.char.json").write_text(dumps(new_char), encoding="utf-8", newline="\n")
        (exp / f"{s}.cord.json").write_bytes((vdir / f"{s}.cord.json").read_bytes())
        provs = " ".join(sorted({c["prov"] for c, vol, s2, *_ in todo if s2 == s}))
        r = do_book(wt, root / "ws" / ws, vol_of_stem[s], text_id, exp, note=f"{s} 单格撤回：{len(edits)} 格；出处 {provs}", push=True, provenance=provs, source="land-web",
                    pending={}, out_dir=out / "book-text", merge=False, title=f"{s}：单格撤回 {len(edits)} 格改回改前字（land-web --revert-file；{provs[:60]}）",
                    store_lineage=False, detail=["撤回：" + "、".join(f"{a} {o}→{n}" for a, o, n, _ in edits[:40])])
        res["book_text"][s] = {"status": r.get("status"), "commit": r.get("commit")}
        if r.get("status") in ("pushed", "committed", "merged"):
            rb = readback_text(wt, bt_dir(text_id), s, edits, lambda x_, y_: x_ == y_)
            res["book_text"][s]["readback"] = {"n": rb["n"], "ok": rb["ok"], "bad": rb["bad"][:20]}
            if rb["bad"]:
                res.setdefault("readback_errors", []).append({"vol": s, "bad": rb["bad"][:20]})
    # 3 作废落下现字的 AI 行（留档，可 restore）
    ids = [] if undo_ctx else sorted({x["id"] for c, vol, s, rel, char, landing in todo for x in landing})
    _all_ok = all(v.get("status") in ("pushed", "committed", "merged") for v in res["book_text"].values())
    if ids and _all_ok and not res.get("readback_errors"):
        from .hard_delete import HardDeleteRefused
        try:
            vr = dc.void(ws, ids=ids, dry_run=False, by="GM2-revert", reason=f"单格撤回：改回改前字，作废落下现字的 AI 行（出处 {' '.join(sorted({c['prov'] for c, *_ in todo}))[:100]}）",
                         ticket=revert_void_args(todo, ids)[0], approval=revert_void_args(todo, ids)[1])
            res["void"] = {"ids": ids, "deleted": vr.get("deleted")}
        except HardDeleteRefused as e:            # 书文已改回，只是没作废那几行：报出来，别抛（抛了命令中断、结果丢失）
            res["void_refused"] = f"书文已改回，但硬删闸拒绝作废决定行（{e}）；补删单号／批准出处后用 ruling_void 补作废"
            print("  ✗ " + res["void_refused"])
    if undo_ctx and todo and _all_ok and not res.get("readback_errors"):      # 书文读回对了才重开待审卡（GM2 12-24）
        res["card_reopen"] = reopen_cards(ws, text_id, [(vol, c["a"]) for c, vol, *_ in todo], root)
    res["applied"] = bool(res.get("void")) and _all_ok and not res.get("readback_errors")
    if not _all_ok:
        res["not_voided"] = "书文没落成（见 book_text 状态），AI 行未作废；修好后重跑（事件同 id 幂等）"
    return res


def u_rows(dc, ws: str, vol: str, u: int) -> list[dict]:
    """这一格（册＋u）在决定表里的全部行：list_page 带 ws、册、u，limit=30，册名各种写法都取，每次读间隔 0.08 秒（GM2 12-24：别整册三级全读）。"""
    from .volkey import spellings
    out, seen = [], set()
    for sp in spellings(vol):
        after = None
        while True:
            part, after = dc.list_page(ws, book=sp, u=u, limit=30, after=after)
            out += [x for x in part if x.get("id") not in seen and not seen.add(x.get("id"))]
            time.sleep(0.08)
            if not after:
                break
    return out


def run_undo_pairs(text_id: str, *, apply: bool = False, root: Path = Path.home() / "land-web", ws: str | None = None) -> dict:
    """已落字后的整簇撤销（GM4 12-24，GM2 四条）：被同一会员撤销的 pair 票，窄口全部满足才把书文改回落前的字；
    默认干跑，列「会撤的格、跳过的格和原因」。顺序：回退事件→作废 pair 票转成的决定行并读回→书文→（待审卡重开另列）。"""
    from .textid import require_text_id
    from .decisions_client import DecisionsClient
    from .volkey import spellings
    from .feedback.web_votes import drop_undone_pair_votes, is_cluster_vote
    from .feedback import web_inbox
    text_id = require_text_id(text_id, what="书 ID")
    db = _d1()
    ws = ws or ws_of(db, text_id)
    names = book_names(db, ws)
    rows, _ = web_inbox.fetch("cellreview", book=text_id)
    by_item: dict[str, list[dict]] = {}
    for r in rows:
        v = r.get("value") or {}
        if v.get("item"):
            by_item.setdefault(v["item"], []).append(v)
    pairs = []                                    # (被撤的 pair 票, 撤销票)
    for vs in by_item.values():
        undos = [x for x in vs if x.get("via") == "pair_undo"]
        if not undos:
            continue
        kept = {id(x) for x in drop_undone_pair_votes(list(vs))}
        for x in vs:
            if is_cluster_vote(x) and id(x) not in kept:
                u_ = max((y for y in undos if y.get("voter") == x.get("voter")), key=lambda y: int(y.get("ts") or 0), default=None)
                pairs.append((x, u_ or {}))
    res: dict = {"checked": len(pairs), "cells": [], "skipped": [], "applied": False}
    if not pairs:
        return res
    dc = DecisionsClient()
    root.mkdir(parents=True, exist_ok=True)
    wt = partial_clone(root / "book-text")
    all_names = [Path(n).name[:-len(".char.json")] for n in _git(wt, "ls-tree", "--name-only", "HEAD", bt_dir(text_id) + "/").split() if n.endswith(".char.json")]
    sparse_vols(wt, text_id, [x for x in {vol_stem(all_names, str(p_.get("vol") or "")) for p_, _u in pairs} if x])
    seg_cache: dict[tuple, list[dict]] = {}
    cells, ctx = [], {}
    for p_, u_ in pairs:
        vol = book_of_prefix(str(p_.get("vol") or ""), names)
        a, uid = p_.get("a"), p_.get("u")
        def skip(why, _a=a, _u=uid, _v=p_.get("vol")):
            res["skipped"].append({"vol": _v, "cell": _a, "u": _u, "why": why})
        st = vol_stem(all_names, str(p_.get("vol") or ""))
        if not vol or not st or not isinstance(uid, int):
            skip("册／u 对不上")
            continue
        rel = f"{bt_dir(text_id)}/{st}.char.json"
        cell = u_index(json.loads((wt / rel).read_text(encoding="utf-8"))).get(uid)
        cur = None if cell is None else cell.get("c")
        if (vol, uid) not in seg_cache:                  # 只按要撤的这个 u 读，不整册三级全读
            seg_cache[(vol, uid)] = u_rows(dc, ws, vol, uid)
        mine = {str((p_.get("_td") or {}).get("id") or ""), str((u_.get("_td") or {}).get("id") or "")}
        pts = iso(p_.get("ts") or 0)
        others = [x for x in seg_cache[(vol, uid)] if x.get("u") == uid and (x.get("ts") or "") > pts and x.get("id") not in mine
                  and not str(x.get("batch") or "").startswith("revert-") and str(x.get("status") or "") != "void"
                  and not (x.get("level") == "reader" and (x.get("extra") or {}).get("_vote", {}).get("via") == "pair_undo"
                           and (x.get("extra") or {}).get("_vote", {}).get("item") == p_.get("item"))]
        why = undo_gate(p_, u_, cur, others)
        if why:
            skip(why)
            continue
        hist = cell_history(wt, rel, uid)
        old = next((hist[i + 1]["c"] for i, h in enumerate(hist[:-1]) if hist[i + 1]["c"] != h["c"]), None)
        if not old or len(old) != 1 or len(cur or "") != 1:
            skip("找不到落字前的字（或不是单字）")
            continue
        cells.append({"vol": str(p_.get("vol")), "a": a, "u": uid, "cur": cur, "old": old, "why": "整簇点选被同一会员撤销（via=pair_undo）",
                      "prov": f"pair_undo:{p_.get('item')}", "src": "GM4-pair-undo"})
        ctx[(str(p_.get("vol")), uid)] = {"ballot_ids": [str(p_["_td"]["id"])], "item": p_.get("item"), "pair_ts": int(p_.get("ts") or 0)}
    if cells:
        rv = run_revert(text_id, cells, apply=apply, root=root, ws=ws, undo_ctx=ctx)
        res["cells"] = rv["cells"]
        res.update({k: rv[k] for k in ("events", "void", "book_text", "readback_errors", "stopped", "applied", "card_reopen") if k in rv})
        res.setdefault("card_reopen", [f"（--apply 且书文读回对了才重开）guji pending add {c['vol']} {c['a']} --recheck --recheck-intent ask_again" for c in cells])
    return res


def cmd_land_web(a) -> int:
    if getattr(a, "undo_pairs", False):
        res = run_undo_pairs(a.text_id, apply=a.apply, root=Path(a.root), ws=a.ws)
        print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
        return 0
    if getattr(a, "revert_file", None):
        _cells = read_revert_file(a.revert_file, a.max_cells)
        _ctx = None
        if getattr(a, "anon_landed", False):      # 落字的是非本人的匿名／读者票（land-web 网站人裁定字提交），不是 AI：只核书文提交史（提交信息有「格号 原字→现字」、时间不早于 12-10 票），不查 AI 行
            _ctx = {(c["vol"], c["u"]): {"ballot_ids": [], "item": None, "pair_ts": NOT_OWNER_WINDOW_MS[0], "anon": True} for c in _cells}
        res = run_revert(a.text_id, _cells, apply=a.apply, root=Path(a.root), ws=a.ws, undo_ctx=_ctx, void_extra=getattr(a, 'void_extra', False))
        print(json.dumps(res, ensure_ascii=False, indent=1))
        bad = [c for c in res["cells"] if not c["ok"]]
        if a.apply and (res.get("readback_errors") or bad):
            return 2
        return 1 if bad else 0
    res = run(a.text_id, apply=a.apply, items=set(a.items) if a.items else None, vols=set(a.vols) if a.vols else None,
              reviewer=a.reviewer, root=Path(a.root), ws=a.ws, from_batches=a.from_batches,
              allow_1x=False if a.allow_1x is None else (set(a.allow_1x) if a.allow_1x else True), merge_1x=a.merge_1x, include_ai=a.include_ai, cell_votes=_read_cells(a.cell_file), provenance=a.provenance,
              skip_vols=set(a.skip_vols) if a.skip_vols else None, guard_later_edit=a.guard_later_edit)
    show = {k: v for k, v in res.items() if k != "plan"}
    print(json.dumps(show, ensure_ascii=False, indent=1))
    if a.apply and not a.from_batches:        # 字落完顺带把票上「字外的框」（fmt）落进标注层：识字与识格式各落各的（GM4 12-20）
        try:
            import importlib
            fmt_land = importlib.import_module("guji_manager.fmt_land")     # 晚绑定：fmt_land 要用本模块的读票／部分克隆，静态 import 会成环
            fr = fmt_land.run(a.text_id, apply=True, vols=set(a.vols) if a.vols else None, root=Path(a.root), ws=a.ws)
            if fr.get("fmt_votes"):
                print("fmt-land：" + json.dumps({k: v for k, v in fr.items() if k != "skipped" or v}, ensure_ascii=False, default=str))
        except Exception as e:  # noqa: BLE001 —— 格式落地失败不影响已落的字；单独跑 `guji fmt-land` 补
            print(f"fmt-land 失败（不影响字的落定，可单独跑 guji fmt-land {a.text_id} --apply）：{e}")
    for vol, xs in sorted((res.get("plan") or {}).items()):
        print(f"  {vol}：" + "、".join(f"{a} {o or '□'}→{c}" for a, o, c, _ in xs[:12]) + ("…" if len(xs) > 12 else ""))
    bad = [v for v in (res.get("book_text") or {}).values() if v.get("status") not in ("pushed", "committed", "merged")]
    rb = res.get("readback") or {}
    if (rb and not rb.get("ok")) or res.get("readback_errors"):      # 读回对不上：不能静默成功（GM2 12-23）
        print("读回失败：裁定数与落上数对不上，或落完重读 book-text 现字不是要落的字（见上）", file=sys.stderr)
        return 2
    return 1 if bad else 0


COMMANDS = {"land-web": (add_parser, cmd_land_web)}
