# -*- coding: utf-8 -*-
"""「AI 不改书文现字」挡下的格 → 待审卡（GM2，总管 12-27；取代 GM4 提的 ai_overwrite_held 窄表）。

land-web 里 ``ai_overwrite_hold`` 挡下的格（AI 想把书文已有的真字改成别的字），原先只记在收单机的临时清单里，跑完就没了。
现在挡下处收集，跑完统一处理：
- 要新开卡：书文有真字、AI 字不同（码位归一后不同）、没有用户／人裁作答、这格没有开着的卡、同一 AI 字没被关过／驳回过；
  卡标复审（ask_again；这种格已有 AI 级旧落定，普通卡网站会藏），候选＝书文现字＋AI 字，备注写批名和被挡原因，来源 ``script:ai-ow-held``（每日指标：
  pending_live 里 src 是它、state=open 的卡数）；
- 同格已有开着的卡：只把缺的候选字补上（不改状态、不改备注）；
- 已有用户／人裁作答的格不开；同格同一 AI 字的旧卡已关／撤／结了的不再开；
- 每书每轮最多 ``CAP_PER_BOOK`` 张，超了报警（数量本来就少，涨过上限多半是出了问题），超出的不开。
殿本有写库锁（ZM 约定，手工取放），不自动开：只出计划。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

SRC = "script:ai-ow-held"
CAP_PER_BOOK = 30
_NOTE_RE = re.compile(r"→「(.)」")


def manual_lock(ws: str) -> bool:
    """这本书有人工写库锁（书性质 write.lock → 行为 cards.manual_lock）：只出计划不自动开。读不到性质表按有锁（宁缺勿盖）。"""
    try:
        from .book_policy import behavior
        return bool(behavior(ws).get("cards.manual_lock"))
    except (OSError, ValueError):
        return True


def _note(h: dict) -> str:
    return (f"AI（批 {h.get('batch') or '?'}）想把书文现字「{h['cur']}」改成「{h['new']}」，被「AI 不改书文现字」挡下，书文没动：{str(h.get('why') or '')[:120]}。"
            f"请对图定字（候选：{h['cur']}、{h['new']}）")


def _prior_ai_char(item: dict) -> str | None:
    """这条旧卡是不是本脚本开的、针对哪个 AI 字（备注里「改成「X」」）。"""
    if not str(item.get("src") or "").startswith(SRC):
        return None
    m = re.search(r"改成「(.)」", str((item.get("doc") or {}).get("note") or ""))
    return m.group(1) if m else None


def _has_cand(doc: dict, ch: str) -> bool:
    c = (doc or {}).get("cands")
    lst = c.get("list") if isinstance(c, dict) else None
    return bool(lst) and any((x or {}).get("c") == ch for x in lst)


def merge_cand(doc: dict, ch: str, by: str) -> dict | None:
    """卡的 cands 里补一个候选字（排在最后），已有返回 None。结构同 cands/1：{by, list:[{c,fam,p,src}], top}。"""
    if _has_cand(doc, ch):
        return None
    c = (doc or {}).get("cands")
    c = dict(c) if isinstance(c, dict) else {"by": by, "list": [], "top": 3}
    lst = list(c.get("list") or [])
    lst.append({"c": ch, "fam": ch, "p": None, "src": {"ai_ow": 1}})
    c["list"] = lst
    c.setdefault("top", min(3, len(lst)))
    return c


def plan(held: list[dict], items: dict[str, list[dict]], answered: set, *, cap: int = CAP_PER_BOOK, ws: str = "") -> dict:
    """纯函数：挡下的格 → 动作。held 每项 {vol, a, u, cur, new, batch, why}；items {vol: 该册全部条目（任何状态）}；
    answered {(vol, u)}：有用户／人裁作答的格。返回 {open:[], cand:[], skip:{原因: n}, over_cap: n, alarm: bool}。"""
    out = {"open": [], "cand": [], "skip": {}, "over_cap": 0, "alarm": False}

    def skip(why):
        out["skip"][why] = out["skip"].get(why, 0) + 1
    seen = set()
    for h in held:
        vol, u, new = str(h["vol"]).lstrip("0") or "0", h.get("u"), h["new"]
        key = (vol, u if u is not None else h["a"], new)
        if key in seen:
            continue
        seen.add(key)
        if not h.get("cur") or h["cur"] == new or len(new) != 1:
            skip("不是改现字")
            continue
        if u is not None and (vol, int(u)) in answered:
            skip("已有用户／人裁作答")
            continue
        mine = [r for r in (items.get(h["vol"]) or items.get(vol) or []) if (r.get("u") == u if u is not None else r.get("cell") == h["a"])]
        live = [r for r in mine if r.get("state") == "open"]
        if live:
            if _has_cand(live[0].get("doc"), new):
                skip("已有开着的卡，候选里已有")
            else:
                out["cand"].append({**h, "item": live[0]["id"]})
            continue
        if any(_prior_ai_char(r) == new for r in mine):
            skip("同格同一 AI 字的旧卡已关／撤／结了")
            continue
        out["open"].append(h)
    if len(out["open"]) > cap:
        out["alarm"] = True
        out["over_cap"] = len(out["open"]) - cap
        out["open"] = out["open"][:cap]
    return out


def run(ws: str, text_id: str, held: list[dict], root: Path, *, apply: bool = False, answers_run: Callable | None = None,
        cap: int = CAP_PER_BOOK) -> dict:
    """收集到的挡下格 → 干跑出计划；--apply 且不是有写库锁的书时真开卡（逐册拉待审清单、开、补候选、db sync）。"""
    res = {"held": len(held), "plan": None, "applied": [], "alarm": False}
    if not held:
        return res
    from .review.answers import answers_by_u, answered as _answered
    from .pending_doc import vol_candidates
    from .char_track import _http_query
    run_q = answers_run or (lambda sql: _http_query(sql, []))
    home = Path(root) / "pend-home"
    wsd = Path(root) / "pend-ws" / ws
    items: dict[str, list[dict]] = {}
    answered: set = set()
    problems: list[str] = []
    for vol in sorted({str(h["vol"]) for h in held}):
        try:
            us = [int(h["u"]) for h in held if str(h["vol"]) == vol and h.get("u") is not None]
            got = answers_by_u(ws, vol, us, run_q) if us else {}
            answered |= {(vol.lstrip("0") or "0", u) for u, d in got.items() if _answered(d)}
        except Exception as e:  # noqa: BLE001 —— 读不到作答＝不开（宁缺勿盖）
            problems.append(f"册{vol} 读作答失败：{type(e).__name__}: {str(e)[:80]}")
            answered |= {(vol.lstrip("0") or "0", int(h["u"])) for h in held if str(h["vol"]) == vol and h.get("u") is not None}
        try:
            items[vol] = _pull_items(ws, wsd, home, vol, vol_candidates(ws, int(vol)) if str(vol).isdigit() else [vol])[1]
        except Exception as e:  # noqa: BLE001
            problems.append(f"册{vol} 拉待审清单失败：{type(e).__name__}: {str(e)[:80]}")
            items[vol] = None
    ok_held = [h for h in held if items.get(str(h["vol"])) is not None]
    res["plan"] = plan(ok_held, {k: v for k, v in items.items() if v is not None}, answered, cap=cap, ws=ws)
    res["problems"] = problems
    res["alarm"] = bool(res["plan"]["alarm"])
    if res["alarm"]:
        print(f"⚠⚠ AI 不改现字挂待审：{ws} 本轮要新开 {len(res['plan']['open']) + res['plan']['over_cap']} 张，超过每轮上限 {cap}，"
              f"多半是出了问题（先查为什么一下涌来这么多），超出的 {res['plan']['over_cap']} 张不开", file=sys.stderr)
    if not apply or manual_lock(ws):
        res["manual"] = manual_lock(ws) and apply
        return res
    res["applied"] = _apply(ws, text_id, res["plan"], wsd, home, items)
    return res


def _pull_items(ws: str, wsd: Path, home: Path, vol: str, names: list[str]):
    """拉该册待审清单（试几种册号写法），→ (实际册号, 条目列表)。没有清单的全新册：空表（身份账、books 照样备好）。"""
    wsd.mkdir(parents=True, exist_ok=True)
    (wsd / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
    (wsd / "workspace.yaml").write_text(f"id: {ws}\n", encoding="utf-8")
    env = {**os.environ, "GUJI_DATA_HOME": str(home), "GUJI_WORKSPACE": str(wsd), "GUJI_DATA_SNAPSHOT": "0"}
    last, pulled = None, False

    def ready(nm: str) -> None:
        # 复审卡开前要查中心库作答：ItemStore 从数据目录（<home>/main/<ws>）找 .central.json，不写就报「认不出中心库工作区」（12-28 试开踩到）
        (home / "main" / ws).mkdir(parents=True, exist_ok=True)
        (home / "main" / ws / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
        # 开卡的 --expect-u 要读现行身份账（feedback/uid/<册>.jsonl）：不拉就报「这格的 u 是 None」不开卡（12-28 试开汉书 12 册踩到）
        for un in dict.fromkeys([nm, vol, vol.zfill(2), vol.zfill(3)]):
            ur = subprocess.run(["guji", "db", "pull", "-w", str(wsd), "--only", f"feedback/uid/{un}.jsonl", "--force"], capture_output=True, text=True, env=env)
            if ur.returncode == 0 and (home / "main" / ws / "feedback" / "uid" / f"{un}.jsonl").exists():
                break
        link = wsd / "books"
        if not link.exists() and not link.is_symlink():
            link.symlink_to(home / "main" / ws / "books")

    tried = list(dict.fromkeys([vol, *names]))
    for nm in tried:
        rel = f"feedback/lists/pending/{ws}/{nm}.items.jsonl"
        r = subprocess.run(["guji", "db", "pull", "-w", str(wsd), "--only", f"books/{nm}.yaml", rel, "--force"], capture_output=True, text=True, env=env)
        f = home / "main" / ws / rel
        if r.returncode == 0 and f.exists():
            ready(nm)
            cur: dict[str, dict] = {}
            for ln in f.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    d = json.loads(ln)
                    cur[d["id"]] = d
            return nm, list(cur.values())
        pulled = pulled or r.returncode == 0
        last = (r.stderr or r.stdout)[-100:]
    # 该册没有待审清单（全新册）：命令成功而文件没有＝中心库里没有（12-28 宋书 04、16–20 册整册开不出卡）；空表，pending add 自己建
    if not pulled and last and "not found" not in last.lower() and "不存在" not in last and "没有" not in last:
        raise RuntimeError(last)
    nm = next((n for n in tried if (home / "main" / ws / "books" / f"{n}.yaml").exists()), vol)
    ready(nm)
    return nm, []


def _apply(ws: str, text_id: str, pl: dict, wsd: Path, home: Path, items: dict) -> list[dict]:
    env = {**os.environ, "GUJI_DATA_HOME": str(home), "GUJI_WORKSPACE": str(wsd), "GUJI_DATA_SNAPSHOT": "0", "GUJI_ACTOR": "GM2-ai-ow"}

    def sh(*a):
        return subprocess.run(["guji", *a], capture_output=True, text=True, env=env)
    out: list[dict] = []
    touched: dict[str, str] = {}
    for h in pl["open"]:
        vol = str(h["vol"])
        nm = vol
        r = sh("pending", "add", nm, h["a"], "-w", str(wsd), "--text-id", text_id, "--chapter", nm.zfill(3), "--recheck", "--recheck-intent", "ask_again", "--reason", "vision_flagged",
               "--note", _note(h), "--src", SRC, *([f"--expect-u", f"{h['a']}={h['u']}"] if h.get("u") is not None else []),
               "--cand", h["cur"], "--cand", h["new"], "--cand-by", f"AI 不改书文现字：书文现字＋AI 字（批 {h.get('batch') or '?'}）")
        out.append({"vol": vol, "cell": h["a"], "act": "open", "ok": r.returncode == 0, "why": (r.stderr or r.stdout)[-100:] if r.returncode else ""})
        if r.returncode == 0:
            touched[nm] = f"feedback/lists/pending/{ws}/{nm}.items.jsonl"
    from .review.pending_items import ItemStore
    for h in pl["cand"]:
        vol = str(h["vol"])
        f = None
        for nm in dict.fromkeys([vol, vol.zfill(2), vol.zfill(3)]):
            p = home / "main" / ws / f"feedback/lists/pending/{ws}/{nm}.items.jsonl"
            if p.exists():
                f, rel = p, f"feedback/lists/pending/{ws}/{nm}.items.jsonl"
                break
        if f is None:
            out.append({"vol": vol, "cell": h["a"], "act": "cand", "ok": False, "why": "找不到该册待审清单"})
            continue
        st = ItemStore(f, ws, f.name.split(".", 1)[0])
        it = st.items.get(h["item"])
        newc = merge_cand((it or {}).get("doc") or {}, h["new"], "GM2-ai-ow") if it and it.get("state") == "open" else None
        if newc is None:
            out.append({"vol": vol, "cell": h["a"], "act": "cand", "ok": True, "why": "卡已不是开着的或候选已有，跳过"})
            continue
        st.set_fields(h["item"], {"cands": newc}, by="GM2-ai-ow", why=f"AI（批 {h.get('batch') or '?'}）字「{h['new']}」被挡下，补进候选", op="cands")
        st.save()
        out.append({"vol": vol, "cell": h["a"], "act": "cand", "ok": True, "why": ""})
        touched[f.name.split(".", 1)[0]] = rel
    for nm, rel in touched.items():
        r = sh("db", "sync", "-w", str(wsd), "--only", rel)
        if r.returncode:
            out.append({"vol": nm, "cell": "*", "act": "sync", "ok": False, "why": (r.stderr or r.stdout)[-100:]})
    return out
