"""形近字对回放（2026-12-05，CV3「全唐文形近字组放行」线）：人裁表 × 一轮产物 → 每对「机器倾向」与人裁字一致吗。

    guji groups replay --prod <产物根>[,…] --rulings <人裁表.tsv> --pairs 望朢,遙遥 --out <目录> [--tag main-v0.9.4]

用途：要把某一对的 `handling.action` 由 evidence 改 admit（或加 final_pairs）之前，先证明 0 反例（Sheldon 12-03「放宽要证明错率为 0」）。
只读，不跑管线。产物根下是 `<册>/glyph_match/p*.json` 与 `<册>/char_decide（或旧名 seed_admit）/p*.json`
（`guji products pack fetch <册> --to <根>` 的布局）。

- **人裁表**：TSV，表头要有「册」「格(页:列:格)」「人裁字」；其余列不读（Book 的 人裁格归类 表直接可用）。
  某行属于某对，当且仅当人裁字在这对的两个字里。格号 id＝`<册>:<页>:<列>:<格>`（列、格原样，如 `2a`）。
- **每对**：`n` 人裁格数；`lean_ok` 3a 对分类器（`stage.pair[].lean`）与人裁字相同的格数；`lean_bad` 不同（**反例**，逐格列出）；
  `lean_none` 这格没有该对的分类器记录（没被覆盖，不算反例也不算通过）；`gm_ok` 3a 终字（glyph_match.char）已经等于人裁字的格数。
- **全册扫**（`scan`）：产物里所有出现这对分类器记录的格，分类器倾向与**终字**（放行字，仅限终字在这对里）不同的，逐格列出。
  这是人裁表看不到的盲区——人没裁过的格里分类器与放行字打架（口径已定的对如 望/朢「全作望」，这类格是口径的结果，不是错）。
- **局限**：当前 main 包是人裁并库之后跑的，库里已吃进答案；这是证据级回放，不是盲跑。盲跑要在撤掉人裁影响的库上重跑 3a。
"""
from __future__ import annotations

import csv
import datetime as _dt
import json
from collections import defaultdict
from pathlib import Path

FINAL_STEPS = ("char_decide", "seed_admit")


def _read_page(root: Path, vol: str, step: str, page: int):
    p = root / vol / step / f"p{int(page):04d}.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8")).get(step)
    except (OSError, ValueError):
        return None


def _cells(doc) -> dict:
    out = {}
    for c in (doc or {}).get("columns") or ():
        for r in c.get("chars") or ():
            if r.get("id"):
                out[r["id"]] = r
    return out


def _final_page(root: Path, vol: str, page: int) -> dict:
    for st in FINAL_STEPS:
        doc = _read_page(root, vol, st, page)
        if doc is not None:
            return _cells(doc)
    return {}


def _pair_rec(rec: dict | None, pair: str):
    for pr in ((rec or {}).get("stage") or {}).get("pair") or ():
        if pr.get("pair") == pair:
            return pr
    return None


def read_rulings(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f, delimiter="\t"))
    head = rows[0]
    try:
        i_v, i_c, i_h = head.index("册"), next(i for i, h in enumerate(head) if h.startswith("格")), head.index("人裁字")
    except (ValueError, StopIteration):
        raise SystemExit(f"{path}：表头要有「册」「格(页:列:格)」「人裁字」，实际 {head}")
    out = []
    for r in rows[1:]:
        if len(r) <= max(i_v, i_c, i_h) or not r[i_h]:
            continue
        p, c, s = r[i_c].split(":")
        out.append({"vol": r[i_v], "page": int(p), "id": f"{r[i_v]}:{int(p)}:{c}:{s}", "human": r[i_h]})
    return out


def replay(prods: list[Path], rulings: list[dict], pairs: list[str]) -> dict:
    res = {}
    for pair in pairs:
        row = {"n": 0, "lean_ok": 0, "lean_bad": [], "lean_none": 0, "gm_ok": 0, "missing": 0, "scan_conflicts": []}
        for r in rulings:
            if r["human"] not in pair:
                continue
            row["n"] += 1
            gm = None
            for root in prods:
                gm = _cells(_read_page(root, r["vol"], "glyph_match", r["page"])).get(r["id"])
                if gm is not None:
                    break
            if gm is None:
                row["missing"] += 1
                continue
            row["gm_ok"] += gm.get("char") == r["human"]
            pr = _pair_rec(gm, pair)
            lean = (pr or {}).get("lean")
            if lean is None:
                row["lean_none"] += 1
            elif lean == r["human"]:
                row["lean_ok"] += 1
            else:
                row["lean_bad"].append({"id": r["id"], "lean": lean, "p": pr.get("p"), "human": r["human"]})
        res[pair] = row
    return res


def scan(prods: list[Path], pairs: list[str]) -> dict:
    want = set(pairs)
    hits = defaultdict(list)
    for root in prods:
        for vol_dir in sorted(p for p in root.iterdir() if p.is_dir()):
            for f in sorted((vol_dir / "glyph_match").glob("p*.json")):
                try:
                    page = int(f.stem[1:])
                    doc = json.loads(f.read_text(encoding="utf-8")).get("glyph_match")
                    from ..alt_cut import glyph_match_columns      # 备选切法列取 alt_columns 那份（CV3 12-22）
                    doc = {**doc, "columns": glyph_match_columns(doc, vol_dir, page)}
                except (OSError, ValueError):
                    continue
                fin = None
                for rid, rec in _cells(doc).items():
                    for pr in ((rec.get("stage") or {}).get("pair") or ()):
                        pair = pr.get("pair")
                        lean = pr.get("lean")
                        if pair not in want or lean is None:
                            continue
                        if fin is None:
                            fin = _final_page(root, vol_dir.name, page)
                        a = fin.get(rid) or {}
                        ch = a.get("char")
                        if ch and ch in pair and ch != lean:
                            hits[pair].append({"id": rid, "lean": lean, "p": pr.get("p"), "final": ch,
                                               "channel": a.get("channel"), "provenance": a.get("provenance")})
    return hits


def run(prods: list[Path], rulings_path: Path, pairs: list[str], out: Path, tag: str = "") -> tuple[Path, Path]:
    pairs = ["".join(sorted(p)) for p in pairs]
    rs = read_rulings(rulings_path)
    res = replay(prods, rs, pairs)
    hits = scan(prods, pairs)
    for p in pairs:
        res[p]["scan_conflicts"] = hits.get(p, [])
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{_dt.date.today().isoformat()}-replay" + (f"-{tag}" if tag else "")
    pj, pm = out / f"{stem}.json", out / f"{stem}.md"
    pj.write_text(json.dumps({"rulings": str(rulings_path), "prod": [str(p) for p in prods], "pairs": res},
                             ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [f"# 形近字对回放 {stem}", "", "| 对 | 人裁格 | 倾向=人裁 | 倾向≠人裁（反例） | 无记录 | 终字=人裁 | 全册倾向≠终字 |", "|---|---|---|---|---|---|---|"]
    for p, r in res.items():
        lines.append(f"| {p} | {r['n']} | {r['lean_ok']} | {len(r['lean_bad'])} | {r['lean_none']} | {r['gm_ok']} | {len(r['scan_conflicts'])} |")
    for p, r in res.items():
        for title, key in (("人裁反例", "lean_bad"), ("全册倾向≠终字", "scan_conflicts")):
            if r[key]:
                lines += ["", f"## {p} {title}（{len(r[key])}）"] + [f"- {json.dumps(x, ensure_ascii=False)}" for x in r[key][:50]]
    pm.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return pj, pm
