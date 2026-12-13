"""第三步 3b 标点、3c 专名：抽样验收（`guji text punct|entity`；GM 线 Agent 12-12）。

验收线（用户 12-06 同意，061 波起用；`doc/3-文意与知识/验收标准.md`）：
  - 标点：按段随机抽 200 处，上界（Wilson 95%）≤5% 才入库；
  - 专名：按类型各抽 ≥30 条，每类上界 ≤10%（书名、地名暂可 ≤15%，但每个错要附错因）；
  - 抽样种子、清单、逐条结果写进该线文件（punct.json／entity.json）**顶层 `review`**，按种子可复跑。

三个子命令（punct、entity 同形）：
    guji text punct  sample <book-text 目录> <章> --seed N [-n 200] -o 清单.tsv
    guji text punct  record <book-text 目录> <章> --list 清单.tsv --signed-by 名 [--dry-run]
    guji text punct  check  <book-text 目录> <章>          # 机检（只报不改）
    guji text entity sample … [--per-type 30] [--status matched]
    guji text entity record|check …
`sample` 只读不写；`record` 读人填好的清单（「结果」列：对／错，可写「可接受」当对、「不可接受」当错；
错的要在「错因」列写原因），算错率与 Wilson 上界，写 `review`；清单没判完拒写（`--allow-partial` 放行但标未完成）。

抽样规则（写死，保证按种子可复跑）：
  - 总体＝该线文件里的全部条目（标点只算 kind=point，不含 `#`／`\\n\\n`；专名可用 `--status` 限定），
    按 char.json 里的字格顺序排好，再用 `random.Random(seed)` 抽；同一输入同一种子清单逐行相同。
  - 标点：先**简单随机**抽 n 处（Wilson 只用这 n 处）；句读、引号、书名号、小注四层里不足 `--min-stratum`
    （缺省 15）处的，**补抽**到够，补抽行标「补抽=1」，只进分层数据，不进总体上界（免得把总体估偏）。
  - 专名：每类型简单随机抽 `--per-type`（缺省 30）条，不足就全抽并标「不足」。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import sys
from datetime import date
from pathlib import Path

from .exp.stats import wilson
from .formats.layer_u import entity_cells, punct_cell, u_to_a
from .ops.exit_check import find_chapter

LINE = {"punct": 0.05, "entity": 0.10}
RELAXED = {"book": 0.15, "place": 0.15}      # 书名、地名暂放到 15%，须附错因
DEFAULT_RELAXED_TYPES = ("book", "place")
OK_WORDS = {"对", "可接受", "ok", "OK", "是", "√", "✓"}
ERR_WORDS = {"错", "不可接受", "否", "x", "X", "×", "✗"}
STRATA = ("句读", "引号", "书名号", "小注")
MARKS = {"，": "句读", "。": "句读", "、": "句读", "；": "句读", "：": "句读", "？": "句读", "！": "句读",
         "「": "引号", "」": "引号", "『": "引号", "』": "引号", "《": "书名号", "》": "书名号"}
WIN = 12


def _load(text_dir: Path, chapter: str):
    index = json.loads((text_dir / "index.json").read_text(encoding="utf-8"))
    ch = find_chapter(index, chapter)
    if ch is None:
        raise SystemExit(f"✗ {text_dir}/index.json 里没有章 {chapter}")
    name = ch.get("file", chapter)
    paths = {
        "char": text_dir / ch.get("char_file", f"{name}.char.json"),
        "punct": text_dir / ch.get("punct_file", f"{name}.punct.json"),
        "entity": text_dir / ch.get("entity_file", f"{name}.entity.json"),
    }
    return paths


def _read(p: Path) -> dict:
    if not p.exists():
        raise SystemExit(f"✗ 没有 {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def _cells(char: dict) -> list[dict]:
    return [c for p in char.get("pages") or [] for col in p.get("columns") or []
            for c in col.get("cells") or [] if isinstance(c, dict)]


def _index(cells: list[dict]) -> dict[str, int]:
    return {c.get("a"): i for i, c in enumerate(cells) if c.get("a")}


def punct_pop(char: dict, doc: dict) -> list[dict]:
    """标点总体：[{i（格序）, mark, pos, u, stratum, item}]，按格序、前后位置排好。"""
    cells = _cells(char)
    idx, u2a = _index(cells), u_to_a(char)
    out, miss = [], 0
    for k, p in enumerate(doc.get("punctuations") or []):
        if p.get("kind", "point") != "point":
            continue
        a = punct_cell(p, u2a)
        if a not in idx:
            miss += 1
            continue
        i = idx[a]
        st = "小注" if cells[i].get("lane") else MARKS.get(p.get("mark"), "句读")
        out.append({"i": i, "mark": p.get("mark", ""), "pos": p.get("pos", "after"), "u": p.get("u"), "a": a,
                    "stratum": st, "k": k})
    out.sort(key=lambda r: (r["i"], 0 if r["pos"] == "before" else 1, r["k"]))
    if miss:
        print(f"  （{miss} 条标点找不到格，未进总体；先跑 check）", file=sys.stderr)
    return out


def _render(cells: list[dict], marks_at: dict[int, list[tuple[str, str]]], i: int, target: tuple[str, str] | None,
            span: tuple[int, int] | None = None) -> str:
    """i 附近 ±WIN 格的文字，所有标点按位置插回；target=(pos, mark) 的那一个用 ⟦⟧ 括出；span 的字用【】括出。"""
    lo, hi = max(0, i - WIN), min(len(cells), i + WIN + 1)
    s = []
    for j in range(lo, hi):
        if span and j == span[0]:
            s.append("【")
        for pos, m in marks_at.get(j, []):
            if pos == "before":
                s.append(f"⟦{m}⟧" if (j == i and target == (pos, m)) else m)
        s.append(cells[j].get("c") or "□")
        if span and j == span[1]:
            s.append("】")
        for pos, m in marks_at.get(j, []):
            if pos != "before":
                s.append(f"⟦{m}⟧" if (j == i and target == (pos, m)) else m)
    return ("…" if lo else "") + "".join(s) + ("…" if hi < len(cells) else "")


def _marks_at(char: dict, doc: dict) -> dict[int, list[tuple[str, str]]]:
    cells = _cells(char)
    idx, u2a = _index(cells), u_to_a(char)
    out: dict[int, list[tuple[str, str]]] = {}
    for p in doc.get("punctuations") or []:
        if p.get("kind", "point") != "point":
            continue
        a = punct_cell(p, u2a)
        if a in idx:
            out.setdefault(idx[a], []).append((p.get("pos", "after"), p.get("mark", "")))
    return out


def draw(pop: list, n: int, seed: int) -> list:
    """从 pop（已排序）按种子简单随机抽 n 个，返回按原顺序排的子列表。"""
    if n >= len(pop):
        return list(pop)
    pick = sorted(random.Random(seed).sample(range(len(pop)), n))
    return [pop[i] for i in pick]


def sample_punct(char: dict, doc: dict, seed: int, n: int = 200, min_stratum: int = 15) -> list[dict]:
    pop = punct_pop(char, doc)
    main = draw(pop, n, seed)
    taken = {r["k"] for r in main}
    rows = [dict(r, extra=0) for r in main]
    rng = random.Random(seed + 1)                       # 补抽用另一条种子流，主样本不受影响
    for st in STRATA:
        have = sum(1 for r in rows if r["stratum"] == st)
        rest = [r for r in pop if r["stratum"] == st and r["k"] not in taken]
        need = min(max(0, min_stratum - have), len(rest))
        for r in sorted(rng.sample(rest, need), key=lambda r: (r["i"], r["k"])):
            rows.append(dict(r, extra=1))
            taken.add(r["k"])
    rows.sort(key=lambda r: (r["extra"], r["i"], 0 if r["pos"] == "before" else 1, r["k"]))
    cells, mk = _cells(char), _marks_at(char, doc)
    for j, r in enumerate(rows, 1):
        r["no"] = j
        r["ctx"] = _render(cells, mk, r["i"], (r["pos"], r["mark"]))
    return rows


def entity_pop(char: dict, doc: dict, status: str | None = None) -> list[dict]:
    cells = _cells(char)
    idx, u2a = _index(cells), u_to_a(char)
    out, miss = [], 0
    for x in doc.get("entities") or []:
        st = (x.get("target") or {}).get("status", "")
        if status and st != status:
            continue
        a0, a1 = entity_cells(x, u2a)
        if a0 not in idx or a1 not in idx:
            miss += 1
            continue
        out.append({"i": idx[a0], "j": idx[a1], "id": x.get("id", ""), "type": x.get("type", ""),
                    "text": x.get("text", ""), "status": st, "eid": (x.get("target") or {}).get("entity_id", ""),
                    "u0": x.get("u_start"), "u1": x.get("u_end")})
    out.sort(key=lambda r: (r["i"], r["j"], r["id"]))
    if miss:
        print(f"  （{miss} 条专名找不到格，未进总体；先跑 check）", file=sys.stderr)
    return out


def sample_entity(char: dict, pdoc: dict | None, edoc: dict, seed: int, per_type: int = 30,
                  status: str | None = None) -> list[dict]:
    pop = entity_pop(char, edoc, status)
    cells = _cells(char)
    mk = _marks_at(char, pdoc) if pdoc else {}
    rows = []
    for t in sorted({r["type"] for r in pop}):
        sub = [r for r in pop if r["type"] == t]
        # 每类用「种子＋类型名哈希」的独立流：加减别的类型不改这一类的抽样
        s = seed + int(hashlib.sha1(t.encode()).hexdigest()[:6], 16)
        for r in draw(sub, per_type, s):
            rows.append(dict(r, short=len(sub) < per_type, pop=len(sub)))
    rows.sort(key=lambda r: (r["type"], r["i"], r["j"]))
    for j, r in enumerate(rows, 1):
        r["no"] = j
        r["ctx"] = _render(cells, mk, r["i"], None, span=(r["i"], r["j"]))
    return rows


# ───────────── 清单 TSV ─────────────
PUNCT_HDR = ["序号", "层", "u", "标点", "位置", "补抽", "上下文", "结果", "错因"]
ENTITY_HDR = ["序号", "类型", "专名", "状态", "实体id", "u起", "u止", "不足", "上下文", "结果", "错因"]


def write_list(path: Path, layer: str, rows: list[dict], meta: dict) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        for k, v in meta.items():
            f.write(f"# {k}: {v}\n")
        w = csv.writer(f, delimiter="\t")
        if layer == "punct":
            w.writerow(PUNCT_HDR)
            for r in rows:
                w.writerow([r["no"], r["stratum"], r["u"] or r["a"], r["mark"], r["pos"], r["extra"], r["ctx"], "", ""])
        else:
            w.writerow(ENTITY_HDR)
            for r in rows:
                w.writerow([r["no"], r["type"], r["text"], r["status"], r["eid"], r["u0"], r["u1"],
                            1 if r["short"] else 0, r["ctx"], "", ""])


def read_list(path: Path) -> tuple[dict, list[dict]]:
    meta, lines = {}, []
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        if ln.startswith("#"):
            k, _, v = ln[1:].partition(":")
            meta[k.strip()] = v.strip()
        elif ln.strip():
            lines.append(ln)
    return meta, list(csv.DictReader(lines, delimiter="\t"))


# ───────────── 记录与判定 ─────────────
def _verdict(v: str) -> bool | None:
    v = (v or "").strip()
    if v in OK_WORDS:
        return True
    if v in ERR_WORDS:
        return False
    return None


def _stat(k: int, n: int) -> dict:
    w = wilson(k, n)
    return {"n": n, "err": k, "rate": round(k / n, 4) if n else None,
            "upper95": round(w[1], 4) if w else None}


def judge_punct(rows: list[dict], limit: float = LINE["punct"]) -> dict:
    main = [r for r in rows if str(r.get("补抽", "0")).strip() in ("", "0")]
    done = [r for r in main if _verdict(r.get("结果")) is not None]
    bad = [r for r in done if _verdict(r["结果"]) is False]
    res = _stat(len(bad), len(done))
    strata = {}
    for st in STRATA:
        sub = [r for r in rows if r.get("层") == st and _verdict(r.get("结果")) is not None]
        strata[st] = _stat(sum(1 for r in sub if _verdict(r["结果"]) is False), len(sub))
    res.update(line=limit, strata=strata, pending=len(main) - len(done), total=len(main),
               passed=bool(res["n"]) and res["upper95"] <= limit and len(main) == len(done),
               errors=[{"no": r["序号"], "ctx": r.get("上下文", ""), "cause": r.get("错因", "")} for r in bad])
    return res


def judge_entity(rows: list[dict], limit: float = LINE["entity"], per_type: int = 30) -> dict:
    types = {}
    for t in sorted({r.get("类型", "") for r in rows}):
        sub = [r for r in rows if r.get("类型") == t]
        done = [r for r in sub if _verdict(r.get("结果")) is not None]
        bad = [r for r in done if _verdict(r["结果"]) is False]
        st = _stat(len(bad), len(done))
        lim = RELAXED.get(t, limit) if t in RELAXED else limit
        causes = all((r.get("错因") or "").strip() for r in bad)
        short = any(str(r.get("不足", "0")).strip() == "1" for r in sub)
        ok_strict = bool(st["n"]) and st["upper95"] <= limit
        ok_relaxed = bool(st["n"]) and st["upper95"] <= lim and causes
        st.update(limit=limit, relaxed_limit=lim if lim != limit else None, short=short,
                  enough=len(done) >= per_type or short, pending=len(sub) - len(done),
                  passed=(ok_strict or ok_relaxed) and len(sub) == len(done),
                  note=("" if ok_strict else "放宽线（≤15%）通过，错因已附" if ok_relaxed
                        else "未过" + ("；错因没写全" if bad and not causes else "")),
                  errors=[{"no": r["序号"], "text": r.get("专名", ""), "ctx": r.get("上下文", ""),
                           "cause": r.get("错因", "")} for r in bad])
        types[t] = st
    return {"types": types, "passed": bool(types) and all(v["passed"] for v in types.values())}


def build_review(layer: str, meta: dict, res: dict, list_name: str, list_sha: str, signed_by: str,
                 partial: bool) -> dict:
    return {
        "date": date.today().isoformat(),
        "signed_by": signed_by,
        "sample": {"layer": layer, "seed": meta.get("seed"), "list": list_name, "list_sha256": list_sha,
                   "chapter": meta.get("chapter"), "book_text_sha256": meta.get("source_sha256"),
                   "rule": "验收标准.md 错率线（12-06）；Wilson 95% 上界"},
        "complete": not partial,
        "result": res,
        "passed": bool(res.get("passed")),
    }


# ───────────── 机检（只报不改） ─────────────
def check_punct(char: dict, doc: dict, edoc: dict | None = None) -> list[str]:
    cells = _cells(char)
    idx, u2a = _index(cells), u_to_a(char)
    probs, seen = [], {}
    pairs = {"《": "》", "「": "」", "『": "』"}
    stack_bal = {k: 0 for k in pairs}
    for p in doc.get("punctuations") or []:
        if p.get("kind", "point") != "point":
            continue
        a = punct_cell(p, u2a)
        key = (a, p.get("mark"), p.get("pos"))
        if a not in idx:
            probs.append(f"ANCHOR_MISS 标点 {p.get('mark')} u={p.get('u')} 不在 char 里")
            continue
        if key in seen:
            probs.append(f"2.重复 {key}")
        seen[key] = 1
        m = p.get("mark")
        for o, c in pairs.items():
            if m == o:
                stack_bal[o] += 1
            elif m == c:
                stack_bal[o] -= 1
    for o, c in pairs.items():
        if stack_bal[o]:
            probs.append(f"1.{o}{c} 不平衡（差 {stack_bal[o]:+d}）")
    # 相邻点号异常：同一格后面连着两个点号（，， ，。）
    by_cell: dict[int, list[str]] = {}
    for p in doc.get("punctuations") or []:
        if p.get("kind", "point") == "point" and p.get("pos") == "after":
            a = punct_cell(p, u2a)
            if a in idx:
                by_cell.setdefault(idx[a], []).append(p.get("mark", ""))
    for i, ms in sorted(by_cell.items()):
        sep = [m for m in ms if m in "，。、；：？！"]
        if len(sep) > 1:
            probs.append(f"2.相邻点号 {''.join(sep)} 在 {cells[i].get('a')}")
    return probs


def check_entity(char: dict, edoc: dict) -> list[str]:
    cells = _cells(char)
    idx, u2a = _index(cells), u_to_a(char)
    probs, kinds = [], {}
    for x in edoc.get("entities") or []:
        a0, a1 = entity_cells(x, u2a)
        if a0 not in idx or a1 not in idx:
            probs.append(f"ANCHOR_MISS 专名 {x.get('id')} {x.get('text')} 不在 char 里")
            continue
        i, j = idx[a0], idx[a1]
        txt = "".join((cells[k].get("c") or "") for k in range(i, j + 1))
        if x.get("text") and txt != x["text"]:
            probs.append(f"文字不符 {x.get('id')}：专名 {x['text']}，格上是 {txt}")
        st = (x.get("target") or {}).get("status")
        if st == "matched" and not (x.get("target") or {}).get("entity_id"):
            probs.append(f"4.matched 无 entity_id {x.get('id')} {x.get('text')}")
        kinds.setdefault((x.get("type"), x.get("text")), set()).add(st)
    for (t, tx), ss in kinds.items():
        if {"matched", "new_candidate"} <= ss:
            probs.append(f"4.同 (type,text) 既 matched 又 new_candidate：{t} {tx}")
    return probs


# ───────────── 命令入口 ─────────────
def _sha(p: Path) -> str:
    """文件内容指纹；json 先去掉顶层 review 再算（记验收不改变抽样对象的指纹）。"""
    if p.suffix == ".json":
        d = json.loads(p.read_text(encoding="utf-8"))
        d.pop("review", None)
        return hashlib.sha256(json.dumps(d, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def cmd(layer: str, argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"guji text {layer}", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="op", required=True)
    for op in ("sample", "record", "check"):
        p = sub.add_parser(op)
        p.add_argument("text_dir", type=Path, help="book-text 里该册的目录（有 index.json）")
        p.add_argument("chapter")
        if op == "sample":
            p.add_argument("--seed", type=int, required=True)
            p.add_argument("-o", "--out", type=Path, required=True)
            if layer == "punct":
                p.add_argument("-n", type=int, default=200)
                p.add_argument("--min-stratum", type=int, default=15)
            else:
                p.add_argument("--per-type", type=int, default=30)
                p.add_argument("--status", help="只抽这个状态（matched／new_candidate／ambiguous）")
        if op == "record":
            p.add_argument("--list", type=Path, required=True, help="人填好结果的清单")
            p.add_argument("--signed-by", required=True)
            p.add_argument("--allow-partial", action="store_true")
            p.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    paths = _load(a.text_dir, a.chapter)
    char, doc = _read(paths["char"]), _read(paths[layer])
    if a.op == "check":
        probs = check_punct(char, doc) if layer == "punct" else check_entity(char, doc)
        for s in probs:
            print("✗", s)
        print(f"{'✓ 无问题' if not probs else f'共 {len(probs)} 项'}（机检；汉字未改、stats 等仍跑 book-text 的 local_check.py）")
        return 1 if probs else 0
    if a.op == "sample":
        src = paths[layer]
        meta = {"layer": layer, "chapter": a.chapter, "seed": a.seed, "source": src.name, "source_sha256": _sha(src)}
        if layer == "punct":
            rows = sample_punct(char, doc, a.seed, a.n, a.min_stratum)
            meta.update(n=a.n, min_stratum=a.min_stratum)
            main = sum(1 for r in rows if not r["extra"])
            print(f"总体 {len(punct_pop(char, doc))} 处，主样本 {main}，补抽 {len(rows) - main}")
        else:
            pdoc = json.loads(paths["punct"].read_text(encoding="utf-8")) if paths["punct"].exists() else None
            rows = sample_entity(char, pdoc, doc, a.seed, a.per_type, a.status)
            meta.update(per_type=a.per_type, status=a.status or "all")
            for t in sorted({r["type"] for r in rows}):
                sub_ = [r for r in rows if r["type"] == t]
                print(f"  {t}: 总体 {sub_[0]['pop']}，抽 {len(sub_)}" + ("（不足，全抽）" if sub_[0]["short"] else ""))
        write_list(a.out, layer, rows, meta)
        print(f"清单 {len(rows)} 行 → {a.out}（填「结果」列：对／错；错的写「错因」；然后 record）")
        return 0
    meta, rows = read_list(a.list)
    if meta.get("layer") != layer or str(meta.get("chapter")) != str(a.chapter):
        raise SystemExit(f"✗ 清单是 {meta.get('layer')}／{meta.get('chapter')} 的，不是 {layer}／{a.chapter}")
    if meta.get("source_sha256") != _sha(paths[layer]):
        print("⚠ 清单抽样后 " + paths[layer].name + " 改过（sha 不同）：抽样对的是旧文件，请确认再记", file=sys.stderr)
    res = judge_punct(rows) if layer == "punct" else judge_entity(rows, per_type=int(meta.get("per_type", 30)))
    pend = res.get("pending") if layer == "punct" else sum(v["pending"] for v in res["types"].values())
    if pend and not a.allow_partial:
        raise SystemExit(f"✗ 还有 {pend} 行没判（结果列空）；判完再 record，或 --allow-partial")
    review = build_review(layer, meta, res, a.list.name, _sha(a.list), a.signed_by, bool(pend))
    print(json.dumps(res, ensure_ascii=False, indent=1)[:3000])
    print("验收：", "通过" if review["passed"] else "未通过")
    if a.dry_run:
        print("（--dry-run，没写文件）")
        return 0
    doc["review"] = review
    raw = paths[layer].read_text(encoding="utf-8")
    pretty = raw.lstrip().startswith("{\n")       # 保持原文件的排版，免得 book-text 的 diff 全是空白
    paths[layer].write_text(json.dumps(doc, ensure_ascii=False, indent=2 if pretty else None,
                                       separators=None if pretty else (",", ":")) + ("\n" if raw.endswith("\n") else ""),
                            encoding="utf-8")
    print(f"✓ 已写 {paths[layer].name} 顶层 review")
    return 0


def punct_main(argv: list[str]) -> int:
    return cmd("punct", argv)


def entity_main(argv: list[str]) -> int:
    return cmd("entity", argv)
