"""AI 级放行「写了没落」只读比对（GM2 12-22，GM3 要）：每本书 AI 放行格数 / 漏落进 book-text 的格数。

为什么不用 consumed-sweep --ai：AI 级 confirm 写入时 consumed 为空（NULL），sweep 只取 consumed=0 的行，AI 行根本不在里面。
这里按 Worker 的 ``rows_page``（按 seq 翻页，一次一个 level，串行）把本书 ai／human／reader 的 confirm 行拉到本机再算，
不 LIKE、不按 cell_key 逐格查、不碰 pending_items。

口径（漏落再分：现文本是 □ 空位＝真没落；是别的字＝落后被改过或与现文本冲突，补前要人看）：
- 每个（册, u）取现行裁定：有人裁（level=human，或 level=reader 且 confirmed=1）则人裁（最新 ts）赢，AI 行记「人裁已盖」；
  没有人裁，取最新 ts 的 AI confirm。
- 与 book-text 现文本比（``charnorm.same``，码位归一后同字算已落，所以 canon_release 归一与否都算对得上）：
  对得上＝已落；对不上＝漏落；u 不在现文本＝无格。
- 只读：不写中心库、不写 book-text。
"""
from __future__ import annotations

import json
from pathlib import Path

from . import reader_vote as RV
from .decision_consume import Book, cell_matches

HUMAN = ("human", "reader")


from .card_state import NOCHAR_KINDS, pull_decisions as _pull, vol_of as _vol_of  # noqa: E402,F401  下沉到 card_state


def _tail(k) -> str:
    return ":".join(str(k or "").split(":")[-3:])


def load_revoked(*dirs) -> tuple[set, set]:
    """读「已撤放行」存档目录（如 ai-team domain/CV/QTW/撤放行存档-1222/）里的行 id 与格号：这些格不能补回来。"""
    import re
    ids, keys = set(), set()
    for d in dirs:
        for f in Path(d).glob("*"):
            if f.suffix not in (".json", ".tsv"):
                continue
            t = f.read_text(encoding="utf-8", errors="replace")
            ids |= set(re.findall(r"evt_[A-Za-z0-9_\-]+", t))
            keys |= {_tail(m) for m in re.findall(r'"(?:cellKey|cell_key|ck)": "(\d+:\d+:\d+:\d+[a-z]?)"', t)}
    return ids, keys


def _ts(x):
    from datetime import datetime, timezone
    try:
        d = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def swap_times(bk) -> dict[str, str]:
    """各册 book-text 文件上一次「按包落字」（换包／重放，提交说明含 换包|重放|swap|replay）的时间。读不到（没历史）的册不进结果。"""
    from . import land_web as LW
    try:
        LW._git(bk.wt, "fetch", "-q", "--depth=3000", "origin", "+refs/heads/dev:refs/remotes/origin/dev")
    except RuntimeError:
        pass
    out = {}
    for v, stem in bk.stems.items():
        if not stem:
            continue
        f = f"{LW.bt_dir(bk.text_id)}/{stem}.char.json"
        t = LW._git(bk.wt, "log", "-1", "--format=%cI", "-E", "--grep=换包|重放|swap|replay", "origin/dev", "--", f, check=False).strip()
        if t:
            out[v] = t
    return out


def classify(ai: list[dict], human: list[dict], names, lookup, same_for, *, stems=None, retired=None, revoked=(set(), set()),
             canon=None, swap_ts=None, ws_id: str = "", nochar=()) -> dict:
    """纯函数：ai／human 行 → {vol: {各计数, gaps:[明细]}}。

    每个 AI 放行格（册, u；现行＝无人裁时最新 ts 的 AI confirm）必落进下面一类：
      landed（含 landed_by_norm：靠码位归一才算同字）／human_covered（人裁盖，分 text_ok／text_differs）／
      no_cell（vol_missing 册不在 book-text／u_retired u 已作废／u_missing 现文本没这个 u）／gap。
    gap 再分：gap_blank（现文本空位）／gap_diff（现文本是别的字）。每个 gap 带 ``why``：
      blank：fill_ok 可补｜revoked 已撤放行不补｜pos_mismatch u 现在指别的格｜multi_ai 同格多条 AI 裁定且字不同｜
      diff：older_ai 现文本是同格较早一条 AI 的字（后来的 AI 裁定没落）｜pos_mismatch｜revoked｜other 现文本被改过或冲突，待人看。
    ``held_batch``：批次在暂不落名单（ai_hold）。
    ``canon(vol, ch)`` 给就用它算规范字（canon_release），``canon_value`` 记在明细里；不给则原样。"""
    stems = stems or {}
    retired = retired or {}
    rev_ids, rev_keys = revoked
    hum: dict[tuple, dict] = {}
    for r in human:
        v = _vol_of(r.get("book"), names)
        if v is None or not RV.human_like(r):
            continue
        k = (v, int(r["u"]))
        if k not in hum or str(r.get("ts")) > str(hum[k].get("ts")):
            hum[k] = r
    nc: dict[tuple, dict] = {}       # 人裁「无字」（figure／unrec／damaged）：同格最新一条
    for r in nochar:
        v = _vol_of(r.get("book"), names)
        if v is None or not RV.human_like(r):
            continue
        k = (v, int(r["u"]))
        if k not in nc or str(r.get("ts")) > str(nc[k].get("ts")):
            nc[k] = r
    allai: dict[tuple, list] = {}
    for r in ai:
        v = _vol_of(r.get("book"), names)
        if v is not None and r.get("value"):
            allai.setdefault((v, int(r["u"])), []).append(r)
    out: dict[str, dict] = {}
    zero = ("ai_cells", "landed", "landed_by_norm", "human_covered", "human_text_ok", "human_text_differs", "no_cell", "vol_missing",
            "u_retired", "u_missing", "nochar_held", "gap", "gap_blank", "gap_diff", "late_blank", "late_diff", "early_blank", "early_diff")
    # landed_ids：已落的现行 AI 行 id（sweep --ai --apply 标 consumed 用；不进 total）
    for (v, u), rows in sorted(allai.items()):
        r = max(rows, key=lambda x: str(x.get("ts")))
        o = out.setdefault(v, {**{k: 0 for k in zero}, "why": {}, "gaps": [], "landed_ids": []})
        o["ai_cells"] += 1
        h = hum.get((v, u))
        n_ = nc.get((v, u))
        if n_ is not None and (h is None or str(n_.get("ts")) > str(h.get("ts"))):
            o["nochar_held"] += 1          # 最新人裁是「无字」：AI 的字不盖书文，这格留待审，不算漏写
            _c = lookup(v, u)
            o.setdefault("nochar_cells", []).append({"u": u, "cell_key": n_.get("cell_key"), "kind": n_.get("kind"), "ai": r["value"], "ai_ts": r.get("ts"), "ai_batch": r.get("batch"),
                                                     "nochar_ts": n_.get("ts"), "nochar_by": n_.get("submitted_by"), "text": None if _c is None else _c.get("c"),
                                                     "would_overwrite": bool(_c is not None and not cell_matches(_c, r, same_for(v)))})
            continue
        cell = lookup(v, u)
        if h is not None:
            o["human_covered"] += 1
            o["human_text_ok" if cell is not None and cell_matches(cell, h, same_for(v)) else "human_text_differs"] += 1
            continue
        if cell is None:
            o["no_cell"] += 1
            o["vol_missing" if not stems.get(v) else "u_retired" if u in retired.get(v, ()) else "u_missing"] += 1
            continue
        if cell_matches(cell, r, same_for(v)):
            o["landed"] += 1
            o["landed_by_norm"] += cell.get("c") != r["value"]
            o["landed_ids"].append(r["id"])
            continue
        o["gap"] += 1
        blank = cell.get("c") in (None, "", "□", "〓", "▣") or bool(cell.get("lacuna"))
        o["gap_blank" if blank else "gap_diff"] += 1
        key = r.get("cell_key")
        others = {x["value"] for x in rows if x["value"] != r["value"]}
        from .ai_hold import held
        if r["id"] in rev_ids or _tail(key) in rev_keys:
            why = "revoked"
        elif held(ws_id, r.get("batch")):
            why = "held_batch"
        elif cell.get("a") and _tail(key) and cell["a"] != _tail(key):
            why = "pos_mismatch"
        elif blank:
            why = "multi_ai" if others else "fill_ok"
        else:
            why = "older_ai" if cell.get("c") in others else "other"
        st = _ts((swap_ts or {}).get(v))
        at = _ts(r.get("ts"))
        late = bool(st and at and at > st)         # AI 裁定晚于该册上次按包落字＝待落，等重放进文本；早于才是真要细查（无历史＝算早于）
        o[("late_" if late else "early_") + ("blank" if blank else "diff")] += 1
        k2 = ("blank_" if blank else "diff_") + why
        o["why"][k2] = o["why"].get(k2, 0) + 1
        o["gaps"].append({"u": u, "cell_key": key, "cell_a": cell.get("a"), "ai": r["value"], "canon": canon(v, r["value"]) if canon else r["value"],
                          "text": cell.get("c"), "why": k2, "late": late, "swap_ts": (swap_ts or {}).get(v), "id": r["id"], "by": r.get("submitted_by"), "batch": r.get("batch"), "ts": r.get("ts")})
    return out


def compare(text_id: str, *, revoked=(set(), set()), vols: set[str] | None = None, root: Path | None = None, client=None, book: Book | None = None,
            book_text_url: str | None = None) -> dict:
    from . import land_web as LW
    from .decisions_client import DecisionsClient
    db = LW._d1()
    ws = LW.ws_of(db, text_id)
    dc = client or DecisionsClient()
    bk = book or Book(text_id, ws, db, root or Path.home() / "land-web", book_text_url)
    ai = _pull(dc, ws, "ai")
    res = {"book": text_id, "ws": ws, "ai_rows": len(ai), "vols": {}, "total": {}}
    if not ai:
        return res
    human = _pull(dc, ws, "human") + _pull(dc, ws, "reader")
    nochar = _pull(dc, ws, "human", NOCHAR_KINDS) + _pull(dc, ws, "reader", NOCHAR_KINDS)
    from .charnorm import codepoints_of, load_norm
    norms: dict = {}

    def canon(v, ch):
        try:
            from .codepoint_canon import canon_release
            if bk._data is None:
                bk.same_report(v)
            norms.setdefault(v, load_norm(None, codepoints_of(bk._data, v)))
            return canon_release(ch, norms[v], level="ai")
        except BaseException:  # noqa: BLE001 —— 读不到 cv／码位表：原样，明细里 canon 列就是原字
            return ch
    retired = {}
    for v in bk.names:
        bk.lookup(v, 0)
        f = bk.wt / LW.bt_dir(text_id) / f"{bk.stems.get(v)}.char.json"
        if bk.stems.get(v) and f.exists():
            retired[v] = {x["u"] for x in json.loads(f.read_text(encoding="utf-8")).get("u_retired", []) if isinstance(x, dict) and "u" in x}
    res["vols"] = {v: o for v, o in classify(ai, human, bk.names, bk.lookup, bk.same_report, stems=bk.stems, retired=retired, revoked=revoked,
                                              canon=canon, swap_ts=swap_times(bk), ws_id=ws, nochar=nochar).items() if not vols or v in vols}
    for o in res["vols"].values():
        for k, n in o.items():
            if isinstance(n, int):
                res["total"][k] = res["total"].get(k, 0) + n
        for k, n in o["why"].items():
            res["total"].setdefault("why", {})[k] = res["total"].get("why", {}).get(k, 0) + n
    res["norm_missing"] = dict(bk.norm_missing)       # 归一表缺的册（按字面比算的，数字不可信）
    return res


def main(argv=None) -> int:
    import argparse
    p = argparse.ArgumentParser(prog="guji decision ai-gap", description=__doc__.split("\n")[0])
    p.add_argument("books", nargs="+", help="书 ID（工作区 id）")
    p.add_argument("--out", help="把完整结果（含漏落格明细）写到这个 json 文件；缺省只打汇总")
    p.add_argument("--samples", type=int, default=5)
    p.add_argument("--vols", help="只看这些册（逗号分隔）")
    p.add_argument("--fill-ids", help="把「空位可补」（fill_ok）的决定行 id 写到这个文件（一行一个）；配 land-web --from-batch <id…> --include-ai 只落这些格")
    p.add_argument("--skip-vols", help="--fill-ids 时跳过这些册（逗号分隔，如暂缓册 02,03）")
    p.add_argument("--reviewed-list", help="干跑清单（tsv）：现行 AI 字属「已复核批」、现文本还不是它、也不是人裁／已撤的格：册、格位、旧字、新字、批、类别、早晚、暂缓册标记")
    p.add_argument("--revoked-dir", action="append", default=[], help="已撤放行存档目录（可多次给）：里面的行 id／格号不能补回")
    a = p.parse_args(argv)
    vols = {x.strip() for x in (a.vols or "").split(",") if x.strip()} or None
    full = {}
    for b in a.books:
        r = compare(b, vols=vols, revoked=load_revoked(*a.revoked_dir))
        full[b] = r
        t = r["total"]
        print(f"{b}\t" + "\t".join(f"{k}={v}" for k, v in t.items() if k != "why") + f"\twhy={t.get('why', {})}")
    if a.reviewed_list:
        from .ai_hold import held_vols, is_reviewed
        L = ["册\t格位\tu\t旧字(现文本)\t新字\t批\t类别\t早晚\t暂缓册"]
        for b, r in full.items():
            hv = held_vols(r["ws"])
            for v, o in r["vols"].items():
                for g in o["gaps"]:
                    if is_reviewed(r["ws"], g["batch"]) and not g["why"].endswith(("revoked", "held_batch", "pos_mismatch")):
                        L.append("\t".join(map(str, [v, g["cell_key"], g["u"], g["text"], g["canon"], g["batch"], g["why"], "晚于" if g["late"] else "早于",
                                                     ("暂缓:" + hv[v]) if v in hv else ""])))
        Path(a.reviewed_list).write_text("\n".join(L) + "\n", encoding="utf-8")
        print(f"已复核批干跑清单 {len(L) - 1} 格 → {a.reviewed_list}")
    if a.fill_ids:
        from .ai_hold import held_vols
        skip0 = {x.strip() for x in (a.skip_vols or "").split(",") if x.strip()}
        ids = [g["id"] for r in full.values() for v, o in r["vols"].items()
               if v not in skip0 and v not in held_vols(r["ws"]) for g in o["gaps"] if g["why"] == "blank_fill_ok"]
        Path(a.fill_ids).write_text("\n".join(ids) + ("\n" if ids else ""), encoding="utf-8")
        print(f"fill_ok {len(ids)} 条 → {a.fill_ids}")
    if a.out:
        Path(a.out).write_text(json.dumps(full, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def sweep_ai(text_id: str, *, apply: bool = False, vols: set[str] | None = None, skip_vols: set[str] | None = None,
             revoked=(set(), set()), client=None, **kw) -> dict:
    """``consumed-sweep --ai``：不依赖 consumed 值（AI 行写入时 consumed 为空，to-land 看不见），按 seq 拉全量比对。
    ``apply``：只把「现行 AI 行、现文本已是这个字」的行标 consumed（不碰历史 NULL 的别的行，不整批置 0）；
    真缺口（空位可补）只列 id（``fill_ids``），落字走 ``land-web --from-batch <id…> --include-ai``（含 canon、手改守卫）。
    ``skip_vols`` 里的册（暂缓册）不标、不列。"""
    from . import land_web as LW
    from .decisions_client import DecisionsClient
    dc = client or DecisionsClient()
    db = LW._d1()
    ws = LW.ws_of(db, text_id)
    bk = kw.pop("book", None) or Book(text_id, ws, db, kw.pop("root", None) or Path.home() / "land-web")
    r = compare(text_id, vols=vols, revoked=revoked, client=dc, book=bk, **kw)
    from .ai_hold import held_vols
    skip = set(skip_vols or ()) | set(held_vols(r["ws"]))        # 登记表里的暂缓册（skip_vol_hold）一并跳过
    fill, to_mark, marked = [], 0, 0
    for v, o in r["vols"].items():
        if v in skip:
            continue
        to_mark += len(o["landed_ids"])
        fill += [g["id"] for g in o["gaps"] if g["why"] == "blank_fill_ok"]
        if apply and o["landed_ids"]:
            marked += dc.mark_consumed(r["ws"], o["landed_ids"], bk.text_version(v))
    return {"book": text_id, "ws": r["ws"], "total": r["total"], "to_mark": to_mark, "marked": marked, "fill_ids": fill}


# ── 人裁普查（12-22，总管令：人裁有字、正文不同或仍是 □ 的数，按书／原因）──────────────────────────────

_REAL_BY_NAMES = {"sheldon", "Sheldon", "sheldon-B"}      # 账号名；本人会员号／匿名号见 owner_ids


def is_real_human(r: dict) -> bool:
    """是不是真人点的：提交人是用户本人的账号（sheldon／Sheldon／sheldon-B／本人会员号／其匿名号），或来源匿名号是用户号。
    model、user（脚本记的）、anon:<线名>、各线脚本名 都不算。局限：别线脚本借用户名转写的行认不出来。"""
    by = str(r.get("submitted_by") or "")
    src = str(((r.get("extra") or {}).get("source")) or "")
    from .owner_ids import anon_ids, member_codes
    real = by in _REAL_BY_NAMES or by in {f"member:{c}" for c in member_codes()} | {f"anon:{a}" for a in anon_ids()}
    return real or any(a in src for a in anon_ids()) and by != "model"


#: cv ``U_BIND_ANON_ALLOW``（CV0 12-02）：按 u 钉的 anon 白名单，与 majority_gold.source_class 同口径算用户本人。
#: 定义放在这里（human_prov 从这里取），免得 decision_ai_gap ↔ human_prov 互相导入成环（dev 8f719afa 的搬定义部分）。
ANON_ALLOW = ("anon:sheldon", "anon:SJ-3a-1130", "anon:SJ-unrec-1130")


def human_tier(r: dict) -> str:
    """人裁行的来源三档（总管 12-22）：本人＝用户本人账号；模型＝明确是模型／脚本写的（model、claude-*、anon:<线名>、歲暫歸一批、各线脚本名）；
    不明＝旧通道通用名 user、local-dev@127.0.0.1 等（没有别的证据前一律按人裁，不降级、不许 AI 盖）。"""
    by = str(r.get("submitted_by") or "")
    batch = str(r.get("batch") or "")
    if is_real_human(r):
        return "本人"
    if by == "model" or by.startswith(("claude", "anon:")) or "歲暫歸一" in batch:
        return "模型"
    return "不明"


#: cv ``U_BIND_ANON_ALLOW``（CV0 12-02）：按 u 钉的 anon 白名单，与 majority_gold.source_class 同口径算用户本人；``human_tier`` 把它们记成「模型」，这里要认回来。
#: 定义放在这里（human_prov 从这里取），免得 decision_ai_gap ↔ human_prov 互相导入成环。
ANON_ALLOW = ("anon:sheldon", "anon:SJ-3a-1130", "anon:SJ-unrec-1130")
_TIER_RANK = {"本人": 2, "不明": 1, "模型": 0}


def _eff_ts(x: dict) -> str:
    """网站票的时间用 extra.vote_ts（ts 可能是收单时间，ZM 12-28）；没有就用 ts。"""
    ex = x.get("extra")
    if isinstance(ex, str):
        try:
            ex = json.loads(ex)
        except Exception:  # noqa: BLE001
            ex = None
    ex = ex or {}
    vts = ex.get("vote_ts") or ((ex.get("_ev") or {}).get("p") or {}).get("vote_ts")
    return str(vts or x.get("ts"))


def census_winner(rs: list[dict]) -> dict:
    """同格多条人裁取哪条（ZM 12-28）：
    ① 已 superseded 的旧票不参与（旧号错位票被改回行取代）；
    ② 来源不明的票不盖本人票：先按来源档（本人＞不明＞模型）；但「不明」行的字若和该格某条本人票（含已 superseded 的原票）同字，
       说明它是本人票的代收／重落副本（误字确认页、网站最后一票），算本人；
    ③ 同档取最晚（网站票按 vote_ts）。"""
    def tier(x):
        t = human_tier(x)
        return "本人" if t != "本人" and x.get("submitted_by") in ANON_ALLOW else t
    own_vals = {x.get("value") for x in rs if tier(x) == "本人"}

    def rank(x):
        t = tier(x)
        if t != "本人" and x.get("value") in own_vals:
            t = "本人"
        return (_TIER_RANK.get(t, 0), _eff_ts(x))
    # 已 superseded 的旧票不参与——但只有「后面确有更晚的未标行」时才算被取代；整批误标（CV0 12-13 consumed-sweep --legacy：最新人裁全被标 superseded、
    # 后面没有更晚的票）的行仍然参与，否则会拿更老的票当最新（GM4 12-28 344 格）。
    live = [x for x in rs if x.get("consumed_ver") != "superseded"]
    latest_live = max((_eff_ts(x) for x in live), default="")
    live += [x for x in rs if x.get("consumed_ver") == "superseded" and _eff_ts(x) > latest_live]
    return max(live or rs, key=rank)


def human_census(text_id: str, *, vols=None, root: Path | None = None, client=None, book: Book | None = None) -> dict:
    """只读：中心库该书全部人裁（level=human，或 reader 且 confirmed=1；每（册,u）取最新 ts）对 book-text 现字。
    分类：ok／ok_by_norm（码位归一同字）／blank（正文是 □ 空位）／diff（正文是别的字）／no_cell（vol_missing／u_retired／u_missing）／
    non_char（人裁值不是单个字，如待审标记，不比）。diff、blank 再分 pos_mismatch（u 现在指别的格）、
    later_ai（有晚于人裁的 AI 裁定且正文等于它）、older_human（正文等于同格较早的人裁）、other。"""
    from . import land_web as LW
    from .decisions_client import DecisionsClient
    db = LW._d1()
    ws = LW.ws_of(db, text_id)
    dc = client or DecisionsClient()
    bk = book or Book(text_id, ws, db, root or Path.home() / "land-web", None)
    rows = _pull(dc, ws, "human") + _pull(dc, ws, "reader")
    ai = _pull(dc, ws, "ai")
    hum: dict[tuple, list] = {}
    for r in rows:
        if not RV.human_like(r):
            continue
        v = _vol_of(r.get("book"), bk.names)
        if v is not None and (not vols or v in vols):
            hum.setdefault((v, int(r["u"])), []).append(r)
    aiby: dict[tuple, list] = {}
    for r in ai:
        v = _vol_of(r.get("book"), bk.names)
        if v is not None and r.get("value"):
            aiby.setdefault((v, int(r["u"])), []).append(r)
    retired = {}
    for v in bk.names:
        bk.lookup(v, 0)
        f = bk.wt / LW.bt_dir(text_id) / f"{bk.stems.get(v)}.char.json"
        if bk.stems.get(v) and f.exists():
            retired[v] = {x["u"] for x in json.loads(f.read_text(encoding="utf-8")).get("u_retired", []) if isinstance(x, dict) and "u" in x}
    res = {"book": text_id, "ws": ws, "human_cells": 0, "vols": {}, "total": {}}
    for (v, u), rs in sorted(hum.items()):
        r = census_winner(rs)
        o = res["vols"].setdefault(v, {"human_cells": 0, "ok": 0, "ok_by_norm": 0, "non_char": 0, "no_cell": 0, "vol_missing": 0, "u_retired": 0,
                                       "u_missing": 0, "blank": 0, "diff": 0, "tier_本人": 0, "tier_模型": 0, "tier_不明": 0, "why": {}, "gaps": []})
        o["human_cells"] += 1
        o["tier_" + human_tier(r)] += 1
        val = r.get("value") or ""
        if len(val) != 1 and not (len(val) == 2 and ord(val[0]) > 0xFFFF):
            o["non_char"] += 1
            continue
        cell = bk.lookup(v, u)
        if cell is None:
            o["no_cell"] += 1
            o["vol_missing" if not bk.stems.get(v) else "u_retired" if u in retired.get(v, ()) else "u_missing"] += 1
            continue
        if cell_matches(cell, r, bk.same_report(v)):
            o["ok"] += 1
            o["ok_by_norm"] += cell.get("c") != val
            continue
        blank = cell.get("c") in (None, "", "□", "〓", "▣") or bool(cell.get("lacuna"))
        o["blank" if blank else "diff"] += 1
        key = r.get("cell_key")
        later_ai = [x for x in aiby.get((v, u), []) if str(x.get("ts")) > str(r.get("ts")) and x["value"] == cell.get("c")]
        older_h = [x for x in rs if x is not r and x.get("value") == cell.get("c")]
        if cell.get("a") and _tail(key) and cell["a"] != _tail(key):
            why = "pos_mismatch"
        elif later_ai:
            why = "later_ai"
        elif older_h:
            why = "older_human"
        else:
            why = "other"
        k2 = ("blank_" if blank else "diff_") + why
        o["why"][k2] = o["why"].get(k2, 0) + 1
        o["gaps"].append({"u": u, "cell_key": key, "cell_a": cell.get("a"), "human": val, "text": cell.get("c"), "why": k2, "id": r.get("id"),
                          "by": r.get("submitted_by"), "ts": r.get("ts"), "batch": r.get("batch"), "tier": human_tier(r)})
    for o in res["vols"].values():
        for k, n in o.items():
            if isinstance(n, int):
                res["total"][k] = res["total"].get(k, 0) + n
        for k, n in o["why"].items():
            res["total"].setdefault("why", {})[k] = res["total"].get("why", {}).get(k, 0) + n
    res["human_cells"] = res["total"].get("human_cells", 0)
    res["norm_missing"] = dict(bk.norm_missing)
    return res


def ab_ai_census(text_id: str, *, root: Path | None = None, client=None) -> list[dict]:
    """只读：level=ai 放行、格号带 a/b 的裁定（每（册,u）取现行＝无人裁时最新 AI）对 book-text 现字（GM3 12-22 夹注格空上下文放行普查）。
    每行：册、u、格号、放行字、批次、现文字、按原格号找不找得到（cell_key 尾＝格 a）、是否有人裁盖。"""
    import re
    from . import land_web as LW
    from .decisions_client import DecisionsClient
    db = LW._d1()
    ws = LW.ws_of(db, text_id)
    dc = client or DecisionsClient()
    bk = Book(text_id, ws, db, root or Path.home() / "land-web", None)
    ai = [r for r in _pull(dc, ws, "ai") if re.search(r"[ab]$", str(r.get("cell_key") or ""))]
    hum = {}
    for r in _pull(dc, ws, "human") + _pull(dc, ws, "reader"):
        if r.get("level") == "human" or RV.reader_confirmed(r):
            v = _vol_of(r.get("book"), bk.names)
            if v is not None:
                hum[(v, int(r["u"]))] = r
    cur: dict[tuple, dict] = {}
    for r in ai:
        v = _vol_of(r.get("book"), bk.names)
        if v is None or not r.get("value"):
            continue
        k = (v, int(r["u"]))
        if k not in cur or str(r.get("ts")) > str(cur[k].get("ts")):
            cur[k] = r
    out = []
    for (v, u), r in sorted(cur.items()):
        cell = bk.lookup(v, u)
        key = r.get("cell_key")
        row = {"vol": v, "u": u, "cell_key": key, "ai": r["value"], "batch": r.get("batch"), "id": r.get("id"), "ts": r.get("ts"),
               "has_human": (v, u) in hum, "text": None if cell is None else cell.get("c"), "text_a": None if cell is None else cell.get("a")}
        row["cell_found"] = bool(cell is not None and cell.get("a") == _tail(key))
        row["same"] = bool(cell is not None and cell_matches(cell, r, bk.same_report(v)))
        out.append(row)
    return out
