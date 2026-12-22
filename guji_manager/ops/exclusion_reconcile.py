# -*- coding: utf-8 -*-
"""排除名单与人裁对账：同一格以**最新的人裁**为准（GM4 12-21 提，史記 04 p122／40 p200 三格）。

为什么要有它
------------
`config/crop_exclusions.jsonl` 里理由是 `figure`（图片格／无法识别字）、`damaged`、`not_a_char` 的人裁行，
管着一格「是不是字」：名单上有，Step7 就不放行、导出写 □＋unk。后来同一格又有人看图定了字（`confirm`＋`shape`），
照规矩应当是最新人裁说了算——但名单行只在 `crop_exclude` 消费**那条新事件**时才撤（`consumers._lift_exclusions`），而

- 12-12 起单字人裁搬进中心库 `text_decision`，新写的决定不一定再经 `crop_exclude`；
- 早先（lift 出现之前）已记账的字裁，之后再不会被消费一次；
- 消费那一刻按事件**格号**对不上（重切改号）就撤不掉。

结果就是字裁在、图片格行也在，导出 □＋unk，换包校验报「人裁账不平」。本模块是**状态式**的对账：不管哪条事件消费过没有，
每次直接拿名单行对着该格现在的人裁判一遍，所以幂等、可反复跑。

规则（Sheldon 12-21 经 GM4 定）
------------------------------
- 同一格取**最新一条人裁**（level=human，或被 editor 确认的读者票）：字裁（`confirm`＋单个汉字）、图片格（`figure`／`unrec`）、
  非字（`not_a_char`）、破损（`damaged`）四类参与比较，按 `ts`（同刻按 id）定先后；`skip`／`seg_defect` 等不参与。
- 最新的是**字裁**，且比名单行的来源事件新 → 名单行撤到 `crop_exclusions_retired.jsonl`（`retired_by=reconcile:latest_human`），那格回到正常流程。
- 最新的是 figure／not_a_char／damaged → 名单行保留（较新的图片格压过较早的字裁）；那格名单里没有行的，列为 `missing`
  （只报告，`add=True` 才补写，补写的行 `source_event` 记那条事件）。
- AI／模型的事件（level≠human、`actor=model`、`submitted_by=model`、没在白名单里的 `anon:`）一律不参与，既压不过人裁，也撤不了排除。
- 格身份按 **u**（册内唯一）匹配：名单行的 `source_event` 在 `text_decision` 里的 (册, u) 就是这格；来源事件没有 u 时退回按格号。
  只按格号会被重切后的错位坑（格号换了主人）。

不删改任何事件：被撤的名单行原样挪进 retired 文件，可逆。名单一变，各册 seed_admit 会按指纹过期，下次重跑生效。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

#: 名单里这些理由的**人裁**行才可能被后来的字裁撤（同 `consumers._LIFTABLE_REASONS`）
LIFTABLE_REASONS = ("figure", "damaged", "not_a_char", "not_text")
#: 「这格不是字／认不出」类决定的 kind（`text_decision.kind`）；`unrec` 是无法识别字（12-06 拆出），对 cv 同图片格
NEGATIVE_KINDS = ("figure", "unrec", "not_a_char", "damaged")
_NEG_REASON = {"figure": "figure", "unrec": "figure", "not_a_char": "not_a_char", "damaged": "damaged"}
def _anon_own() -> tuple[str, ...]:
    """网站匿名号里用户本人的（名单在仓外，见 owner_ids），`anon:` 白名单取不到 cv 的 U_BIND_ANON_ALLOW 时的兜底"""
    from ..owner_ids import anon_ids
    return ("anon:sheldon", *(f"anon:{a}" for a in sorted(anon_ids())))


def _anon_allow() -> tuple[str, ...]:
    try:
        from .._cv import U_BIND_ANON_ALLOW
        return tuple(U_BIND_ANON_ALLOW)
    except Exception:                                  # noqa: BLE001 —— 旧 cv 没有这个名字：退回本人号
        return _anon_own()


def is_real_char(shape) -> bool:
    """单个汉字（含扩展区、PUA 造字、〇）才算有字；□〓▣○ 等占位符、标点不算。同 `consumers._is_real_char`。"""
    s = str(shape or "").strip()
    if len(s) != 1 or ord(s) < 0x2E80:
        return False
    return not (0x3000 <= ord(s) <= 0x303F and s != "\u3007")


def _extra(row: dict) -> dict:
    x = row.get("extra")
    if isinstance(x, str):
        try:
            x = json.loads(x)
        except ValueError:
            x = {}
    return x if isinstance(x, dict) else {}


def is_human(row: dict) -> bool:
    """这条 text_decision 行算不算**人裁**。

    level=human，或会员读者票被 editor 确认过（level=reader 且 confirmed=1）；且不是机器写的：
    `_ev.actor=model`（史記 SJ-歸一 2,131 条写了 level=human 的误写）、`submitted_by=model` 不算；
    `anon:` 号只认白名单（cv `U_BIND_ANON_ALLOW`，用户本人的号）。口径同 cv `events.is_user_ruling`。"""
    lv = row.get("level")
    if not (lv == "human" or (lv == "reader" and row.get("confirmed") in (1, True))):
        return False
    if (_extra(row).get("_ev") or {}).get("actor") == "model":
        return False
    by = str(row.get("submitted_by") or "")
    if by in ("model", "ai", "machine"):
        return False
    if by.startswith("anon:"):
        base = str(row.get("batch") or "").split("~", 1)[0]
        return any(by.startswith(x) or base.startswith(x) for x in _anon_allow())
    return True


def _target_key(row: dict) -> str:
    ev = _extra(row).get("_ev") or {}
    return str((ev.get("target") or {}).get("key") or row.get("cell_key") or "")


def _order(row: dict) -> tuple:
    return (str(row.get("ts") or ""), str(row.get("id") or ""))


def _id_base(i: str) -> str:
    """`evt_x_004001~u` 这种回填副本与原 id 同一条（只多了 u）。"""
    return str(i or "").split("~", 1)[0]


def plan(rows: list[dict], decisions: list[dict], *, add: bool = False, by_key: bool = False) -> dict:
    """名单行 × 人裁 → 对账计划（纯函数，不碰盘）。

    ``rows``：名单行（`crop_exclusions.jsonl` 的 dict）；``decisions``：`text_decision` 行（至少含 id／book／u／kind／value／level／
    confirmed／ts／submitted_by／cell_key，extra 可有 `_ev`）。给的决定里不相干的格没关系，这里按格归组。
    来源事件没有 u、只能按格号对的，缺省只列进 `review`、不撤（重切后格号可能换了主人）；`by_key=True` 才同 u 一样撤。
    返回 `{"retire": [...], "review": [...], "keep": [...], "missing": [...], "skipped": [...]}`，每项带 `row`（名单行）、`winner`（最新人裁行）等。"""
    by_id: dict[str, dict] = {}
    for d in decisions:
        by_id.setdefault(_id_base(d.get("id")), d)
        by_id[str(d.get("id"))] = d
    cells_u: dict[tuple, list[dict]] = {}
    cells_k: dict[tuple, list[dict]] = {}
    neg_by_key: dict[str, list[dict]] = {}          # 找不到来源事件时的退路：同格号、同一天的「不是字」类决定（含读者票）
    for d in decisions:
        if d.get("kind") in NEGATIVE_KINDS:
            neg_by_key.setdefault(_target_key(d), []).append(d)
        if not is_human(d):
            continue
        kind = d.get("kind")
        if not (kind in NEGATIVE_KINDS or (kind == "confirm" and is_real_char(d.get("value")))):
            continue
        if d.get("u") is not None:
            cells_u.setdefault((str(d.get("book") or ""), int(d["u"])), []).append(d)
        cells_k.setdefault(_target_key(d), []).append(d)

    out = {"retire": [], "review": [], "keep": [], "missing": [], "skipped": []}
    seen_cells: set = set()
    for r in rows:
        if r.get("origin") != "human" or r.get("reason") not in LIFTABLE_REASONS:
            continue
        iid = str(r.get("instance_id") or "")
        src = by_id.get(str(r.get("source_event") or "")) or by_id.get(_id_base(r.get("source_event")))
        fallback = False
        if src is None:
            # 来源事件是网站读者票转的 `evt_H-web-…`，不在决定表里：按名单行的格号＋日期找同天的「不是字」决定当来源（取最晚一条）
            cands = [d for d in neg_by_key.get(iid, []) if str(d.get("ts") or "")[:10] == str(r.get("date") or "")]
            if cands:
                src, fallback = max(cands, key=_order), True
        if src is None:
            out["skipped"].append({"row": r, "why": "来源事件不在给定的决定里（按格号也无从比较时间）"})
            continue
        u = src.get("u")
        ident = (str(src.get("book") or ""), int(u)) if u is not None else None
        hist = cells_u.get(ident, []) if ident else cells_k.get(iid, [])
        seen_cells.add(ident or iid)
        if not hist:
            out["skipped"].append({"row": r, "why": "这格没有可比的人裁"})
            continue
        win = max(hist, key=_order)
        src_ts = str(src.get("ts") or "")
        if win.get("kind") == "confirm" and str(win.get("ts") or "") > src_ts:
            item = {"row": r, "winner": win, "source": src, "by": "u" if ident else "key", "src_fallback": fallback}
            out["retire" if (ident or by_key) else "review"].append(item)
        else:
            out["keep"].append({"row": r, "winner": win})
    if add:
        have_u = {k for k in seen_cells if isinstance(k, tuple)}
        have_k = {str(r.get("instance_id")) for r in rows}
        for ident, hist in cells_u.items():
            win = max(hist, key=_order)
            if win.get("kind") in NEGATIVE_KINDS and ident not in have_u and _target_key(win) not in have_k:
                out["missing"].append({"winner": win})
    return out


def apply(plan_: dict, ex_path: Path, today: str | None = None) -> dict:
    """把 `plan` 的 retire 落到名单：撤的行原样挪进同目录 `crop_exclusions_retired.jsonl`（不删事件）。返回条数。"""
    today = today or time.strftime("%Y-%m-%d")
    ex_path = Path(ex_path)
    gone = {str(p["row"].get("instance_id")): p for p in plan_["retire"]}
    if not gone:
        return {"retired": 0}
    keep, retire = [], []
    for line in ex_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        p = gone.get(str(r.get("instance_id")))
        if p is None or r.get("source_event") != p["row"].get("source_event"):
            keep.append(r)
            continue
        w = p["winner"]
        retire.append({**r, "retired": today, "retired_by": "reconcile:latest_human", "retired_event": w.get("id"),
                       "retired_note": f"同格最新人裁是字「{w.get('value')}」（{w.get('id')}，{w.get('ts')}），晚于排除来源 {p['source'].get('id')}（{p['source'].get('ts')}）"})
    tmp = ex_path.with_suffix(".jsonl.tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in keep), encoding="utf-8")
    tmp.replace(ex_path)
    with open(ex_path.with_name("crop_exclusions_retired.jsonl"), "a", encoding="utf-8") as f:
        for r in retire:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    try:
        from .._cv import load_exclusions
        load_exclusions.cache_clear()
    except Exception:                                   # noqa: BLE001
        pass
    return {"retired": len(retire)}


# ── 读中心库 ────────────────────────────────────────────────────────────────────

def q(db, sql: str, params=()) -> list[dict]:
    cols, rows = db.read(sql, list(params))
    return [dict(zip(cols, r)) for r in rows]


def chunks(xs, n=90):
    xs = list(xs)
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


_COLS = "id, book, u, cell_key, kind, value, level, confirmed, submitted_by, batch, ts, extra"


def fetch_decisions(db, ws: str, rows: list[dict]) -> list[dict]:
    """名单行涉及的那些格的决定：先按 source_event 取来源行得 (册, u)，再按 u 取这些格全部决定。
    u 只在一册内唯一：返回前按册过滤，不把别册同号的串进来（land_web #1896 的坑）。"""
    src_ids = sorted({str(r.get("source_event")) for r in rows
                      if r.get("origin") == "human" and r.get("reason") in LIFTABLE_REASONS and r.get("source_event")})
    srcs: list[dict] = []
    for ch in chunks(src_ids):
        srcs += q(db, f"SELECT {_COLS} FROM text_decision WHERE ws = ? AND id IN ({','.join('?' * len(ch))})", [ws, *ch])
    pairs = {(str(s["book"] or ""), int(s["u"])) for s in srcs if s.get("u") is not None}
    out = {d["id"]: d for d in srcs}
    for ch in chunks(sorted({u for _b, u in pairs})):
        for d in q(db, f"SELECT {_COLS} FROM text_decision WHERE ws = ? AND u IN ({','.join('?' * len(ch))})", [ws, *ch]):
            if (str(d["book"] or ""), int(d["u"])) in pairs:
                out[d["id"]] = d
    # 没有 u 的来源事件、或来源事件不在决定表里（网站读者票转的事件）：按格号把同格的决定也取来（plan 里再按日期认来源）
    found = {s["id"]: s for s in srcs}
    keys = sorted({str(r.get("instance_id")) for r in rows
                   if r.get("origin") == "human" and r.get("reason") in LIFTABLE_REASONS and r.get("source_event")
                   and (found.get(r["source_event"]) or {}).get("u") is None})
    for ch in chunks(keys):
        for d in q(db, f"SELECT {_COLS} FROM text_decision WHERE ws = ? AND cell_key IN ({','.join('?' * len(ch))})", [ws, *ch]):
            out[d["id"]] = d
    more = {(str(d["book"] or ""), int(d["u"])) for d in out.values() if d.get("u") is not None} - pairs
    for ch in chunks(sorted({u for _b, u in more})):          # 按格号取来的行带 u：再按 u 把这些格的全部决定取全
        for d in q(db, f"SELECT {_COLS} FROM text_decision WHERE ws = ? AND u IN ({','.join('?' * len(ch))})", [ws, *ch]):
            if (str(d["book"] or ""), int(d["u"])) in more:
                out[d["id"]] = d
    return list(out.values())


def read_rows(ex_path: Path) -> list[dict]:
    ex_path = Path(ex_path)
    if not ex_path.exists():
        return []
    return [json.loads(x) for x in ex_path.read_text(encoding="utf-8").splitlines() if x.strip()]


def run(ws: str, ex_path: Path, *, db=None, apply_: bool = False, add: bool = False, by_key: bool = False) -> dict:
    """一个工作区：读名单与中心库决定 → 计划（`apply_` 才改名单）。返回计划与条数，retire 项压成可读的一行。"""
    if db is None:
        from ..datastore.d1conn import HttpBackend     # 不经 land_web：它在 import 环里（test_import_cycles）
        db = HttpBackend()
    rows = read_rows(ex_path)
    decs = fetch_decisions(db, ws, rows)
    pl = plan(rows, decs, add=add, by_key=by_key)
    res = {"ws": ws, "rows": len(rows), "retire": len(pl["retire"]), "review": len(pl["review"]), "keep": len(pl["keep"]),
           "skipped": len(pl["skipped"]), "missing": len(pl["missing"]), "plan": pl}
    if apply_:
        res.update(apply(pl, ex_path))
    return res


def brief(p: dict) -> str:
    r, w = p["row"], p["winner"]
    return (f"{r.get('instance_id')}（{r.get('reason')}，{r.get('source_event')}）→ 字「{w.get('value')}」"
            f"{w.get('id')} {w.get('ts')} by {w.get('submitted_by')}（{p.get('by', '')}）")
