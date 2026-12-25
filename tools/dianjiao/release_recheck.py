#!/usr/bin/env python3
"""已写的 AI 放行回头过一遍现行一致闸（只读，不写库、不撤；GM3 12-22）。

输入
  --list   放行清单 TSV，表头含：册(或 vol)、u、放行字(或 ch)；可有 格号、批次、ws（原样带出）。
  --cards  这本书待审条目卡片 JSON（含机器首选 lib_top／整理本 ref／候选 cands.list 的那种卡）。接受三种形状：
           [卡…]、{"cells":[卡…]}、{册号:{"cells":[卡…]}}。卡里要有 u（对不上的格单列「对不上」，不算被拦）。
           取法（只读，现成命令）：``python3 -c "from guji_manager.pending_stats import load_items; import json,sys;
           json.dump(load_items(WS, 书名, None, settled=False), open('cards.json','w'), ensure_ascii=False)"``；
           或从产物包／待审单存档里按册＋u 整理成同形状。
输出（TSV，stdout 或 --out）：册 u 格号 放行字 机器首选 整理本 候选 结论 类别 原因 正文现字(--text 给 book-text 目录才有)
  结论：被拦／过／无候选(卡里三项全缺，核不了)／对不上(卡里没有这个 u)／卡已换(不在候选，但同页同列的旧卡候选里有放行字：重切／u 迁移，现卡不是放行当时的卡)
  类别：刻形字对或异体／须看图字对／不在候选／其他
汇总打到 stderr。

最低版本：guji-manager ≥ c6416b0b 之后的 dev（旧版没有 ``final_hold``，会报 ImportError）；刺㓨 类长候选误拦、finish 的 hold_flag 在更晚的提交里。
--items-dir：待审条目文件目录（<目录>/**/<册>.items.jsonl，中心库 feedback/lists/pending/<书id>/ 拉到本机的）；每行 {id,ver,vol,cell,u,doc} 或直接是卡片，
              同一 u 多个版本取各字段最全的那份拼卡。已裁的格 load_items(settled=False) 取不到（只给 open），所以走这个。
--ws：只核清单里这个 ws 的行（清单是各书混合的；--vol 只按册号筛，不按 ws）。
候选：cands.list 与 doc.alt 的 c 序列取并集（脉经的卡没有 cands.list，只有 alt）。
"""
from __future__ import annotations

import argparse, csv, json, re, sys
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def _vol(v) -> str:
    m = re.findall(r"\d+", str(v))
    return f"{int(m[-1]):03d}" if m else str(v)


def cards_of(doc) -> list[dict]:
    if isinstance(doc, list):
        return doc
    if isinstance(doc, dict) and "cells" in doc:
        return list(doc["cells"])
    out = []
    if isinstance(doc, dict):
        for v, d in doc.items():
            for c in (d.get("cells") if isinstance(d, dict) else d) or []:
                out.append({**c, "_vol": c.get("_vol") or v})
    return out


def fields_of(c: dict) -> tuple[str, str, str]:
    from guji_manager.taxonomy import _c, _ref
    machine = next((_c(x) for x in c.get("lib_top") or []), "") or c.get("machine") or ""
    ref = _ref(c) or c.get("ref") or ""
    cl = list((c.get("cands") or {}).get("list") or [])
    alt = c.get("alt") or []
    cl += [x for x in alt] if isinstance(alt, list) else []
    seq = [str(_c(x) or "") if not isinstance(x, str) else x for x in cl]
    cand = "".join(dict.fromkeys(ch for t in seq for ch in t)) or c.get("cand") or ""      # 并集，保序去重
    return machine, ref, cand


def category(why: str) -> str:
    if "不在本格候选" in why:
        return "不在候选"
    if "刻形" in why or "异体" in why or "互为" in why:
        return "刻形字对或异体"
    if "看图" in why:
        return "须看图字对"
    return "其他"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", required=True); ap.add_argument("--cards", nargs="*", default=[])
    ap.add_argument("--out"); ap.add_argument("--vol", help="只核这一册（缺省全清单）"); ap.add_argument("--ws", help="只核清单里这个 ws 的行"); ap.add_argument("--book", help="书名（全唐文／脉经…）：纯文意字组按本书加减，缺省只按全书通用组")
    ap.add_argument("--items-dir", nargs="*", default=[], help="待审条目文件目录（<册>.items.jsonl），见头注释")
    a = ap.parse_args(argv)
    from guji_manager.charnorm import CharNorm
    from guji_manager.feedback.majority import final_hold, registry_variant_pairs
    from guji_manager.collect import carve_pairs_env
    from guji_manager.release_write_guard import check_event

    cards: dict[tuple[str, str], dict] = {}
    for p in a.cards:
        for c in cards_of(json.load(open(p, encoding="utf8"))):
            u = c.get("u")
            v = _vol(c.get("_vol") or c.get("vol") or str(c.get("cell", "")).split(":")[0])
            if u is not None:
                cards[(v, str(u))] = c
    for d in a.items_dir:
        for f in sorted(Path(d).rglob("*.items.jsonl")):
            vol = _vol(f.name.split(".")[0]); by: dict = {}
            for ln in f.read_text(encoding="utf8").splitlines():
                if not ln.strip():
                    continue
                it = json.loads(ln); doc = it.get("doc") if isinstance(it.get("doc"), dict) else it
                u = it.get("u", doc.get("u"))
                if u is None:
                    continue
                cur = by.setdefault(str(u), {"u": u, "cell": it.get("cell") or doc.get("cell")})
                for k, v in doc.items():                      # 各版里取最全的：非空且更长的覆盖
                    if v not in (None, "", [], {}) and len(json.dumps(v)) >= len(json.dumps(cur.get(k))):
                        cur[k] = v
            for u, c in by.items():
                cards.setdefault((vol, u), c)
    cc: dict = {}
    hold = final_hold(lambda v: cc.setdefault(v, carve_pairs_env(book=None, vol=v)), registry_variant_pairs(), book=a.book)
    rows = list(csv.DictReader(open(a.list, encoding="utf8"), delimiter="\t"))
    out = []
    n = {"被拦": 0, "过": 0, "无候选": 0, "对不上": 0}
    cat: dict = {}
    for r in rows:
        vol = _vol(r.get("册") or r.get("vol")); u = str(r.get("u"))
        ch = r.get("放行字") or r.get("ch") or ""
        if a.vol and _vol(a.vol) != vol:
            continue
        if a.ws and r.get("ws") != a.ws:
            continue
        c = cards.get((vol, u))
        base = [vol, u, r.get("格号") or r.get("cell") or "", ch]
        if c is None:
            n["对不上"] += 1; out.append(base + ["", "", "", "对不上", "", "卡里没有这个 u"]); continue
        m, rf, cd = fields_of(c)
        if not (m or rf or cd):
            n["无候选"] += 1; out.append(base + [m, rf, cd, "无候选", "", "卡里机器首选／整理本／候选全缺"]); continue
        ev = NS(target=NS(key=base[2], book=vol, anchor={"u": r.get("u")}),
                payload={"v": "confirm", "level": "ai", "shape": ch, "machine": m, "ref": rf, "cand": cd,
                         "pending_reason": str(c.get("pending_reason") or "")})
        why = check_event(ev, norm=CharNorm({}), hold=hold, exempt=lambda x, y: True)
        if why:
            k = category(why)
            if k == "不在候选":       # 重切／u 迁移过的格，现卡不是放行当时的卡：同页同列别的卡（旧 u）里有放行字就列「卡已换」，不算被拦
                pc = ":".join(str(base[2]).split(":")[1:3])
                alt = [o for (v2, _u), o in cards.items() if v2 == vol and str(o.get("cell", "")).startswith(pc.split(":")[0] + ":" + pc.split(":")[-1] + ":")
                       and ch in "".join(fields_of(o))]
                if alt:
                    n["卡已换"] = n.get("卡已换", 0) + 1; out.append(base + [m, rf, cd, "卡已换", "", f"{why}；同页同列旧卡 u={alt[0].get('u')} 的候选含放行字（重切／u 迁移），不算被拦"]); continue
            n["被拦"] += 1; cat[k] = cat.get(k, 0) + 1
            out.append(base + [m, rf, cd, "被拦", k, why])
        else:
            n["过"] += 1; out.append(base + [m, rf, cd, "过", "", ""])
    w = csv.writer(open(a.out, "w", encoding="utf8", newline="") if a.out else sys.stdout, delimiter="\t")
    w.writerow(["册", "u", "格号", "放行字", "机器首选", "整理本", "候选", "结论", "类别", "原因"]); w.writerows(out)
    print(f"共 {len(out)} 行：{n}；被拦分类 {cat}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
