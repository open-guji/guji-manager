"""形近字放行查准率：分层抽样与汇总（`guji bench release-sample count|sample|summary`）。

12-06 sheldon 经 Book 定：C（按类放行抽样查准率）作主指标；GM2 P3 方案 A 的放行抽样与 GM4 的 C 合成这一套。
原型：guji-agent plugins/guji/templates/near-groups/release_sample.py（GM4）。分工：GM2 写并维护本模块，
GM4 出类定义/抽样页/回收进 dataset（char-groups/release-audit/）。方案文档：ai-team domain/GM/GM4/形近字组benchmark-A实施清单-1206.md。

框：中心库 events 里 stream=events、kind=confirm、level∈(ai,machine)、带 u、选定字属某形近组、该格没有 level=human 的 confirm。
层＝组类型（wenyi／near／variant，一字多组取 wenyi>near>variant）×放行通道（ref／rare／w3／pclf（异体分类器）／ai／other）。
抽法：固定种子，按 sha1(种子|ws|册|u) 取最小 k 个——同框同种子逐位相同；已抽过的格走 --ledger 不再抽。
汇总：每层累计 n、错数、95% 上界（0 错＝3/n）；门槛＝每层累计 300 格 0 错（证 ≤1%）；任何层错放>0 立刻标红。
金标只收 level=human；AI 预判是银标，不进汇总。只读中心库，不写任何东西。令牌 GUJI_DATA_TOKEN_READ，不打印。
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

SQL_URL = "https://data.open-guji.com/v1/sql?branch=main"
CH = {"match_ref": "ref", "rare_ref": "rare", "witness3": "w3", "pair_clf": "pclf"}
RANK = {"wenyi": 0, "near": 1, "variant": 2}
TARGET_N = 300          # 每层累计格数门槛：0 错证错误率 ≤ 3/300 = 1%
DEFAULT_SEED = "20261207"
SAMPLE_HEAD = ["ws", "book", "u", "key", "shape", "level", "channel", "batch", "type", "chgroup", "seed"]

# 12-12 起读 text_decision（老 events 的 confirm 已回填；payload.shape→value、payload.channel→source）
BASE_WHERE = ("level IN ('ai','machine') AND u IS NOT NULL "
              "AND NOT EXISTS (SELECT 1 FROM text_decision h WHERE h.ws=e.ws AND h.book=e.book AND h.u=e.u "
              "AND (h.level='human' OR (h.level='reader' AND h.confirmed=1)))")
CHCOND = {
    "ai": "level='ai'",
    "ref": "level='machine' AND source='match_ref'",
    "rare": "level='machine' AND source='rare_ref'",
    "w3": "level='machine' AND source='witness3'",
    "pclf": "level='machine' AND source='pair_clf'",      # 异体分类器放行（cv dev 988b3b65）：自成一层抽样，不混进 other
    "other": "level='machine' AND ifnull(source,'') NOT IN ('match_ref','rare_ref','witness3','pair_clf')",
}

Query = Callable[[str, list | None], list[list]]


def sql_query(sql: str, params: list | None = None) -> list[list]:
    toks = [os.environ.get(k) for k in ("GUJI_DATA_TOKEN_READ", "GUJI_DATA_TOKEN") if os.environ.get(k)]
    if not toks:
        raise SystemExit("缺令牌 GUJI_DATA_TOKEN_READ（先 eval gsecrets export）")
    err = None
    for t in toks:
        req = urllib.request.Request(
            SQL_URL, data=json.dumps({"query": {"sql": sql, "params": params or []}}).encode(),
            headers={"authorization": "Bearer " + t, "content-type": "application/json", "user-agent": "guji-manager-d1",
                     "x-guji-src": __import__("guji_manager.datastore.d1conn", fromlist=["query_src"]).query_src()})
        try:
            return json.loads(urllib.request.urlopen(req, timeout=180).read())["rows"]
        except urllib.error.HTTPError as e:
            err = e.read()[:300]
    raise SystemExit(f"中心库读失败：{err!r}")


def chgroup(channel: str | None, level: str) -> str:
    return "ai" if level == "ai" else CH.get(channel or "", "other")


def load_types(cv: Path | str) -> dict[str, str]:
    """字 → 类型（wenyi／near／variant）。读 cv config/near_groups 的 v2.json 与 wenyi.json（分类函数归 GM4，口径同原型）。"""
    d = Path(cv) / "config" / "near_groups"
    t: dict[str, str] = {}
    for g in json.load(open(d / "v2.json", encoding="utf8"))["groups"].values():
        if g.get("type") not in RANK:
            continue
        for c in g["chars"]:
            if RANK[g["type"]] < RANK.get(t.get(c, ""), 9):
                t[c] = g["type"]
    wy = d / "wenyi.json"
    if wy.exists():
        for g in json.load(open(wy, encoding="utf8"))["groups"].values():
            for c in g["chars"]:
                t[c] = "wenyi"
    return t


def frame_counts(types: dict[str, str], q: Query = sql_query) -> collections.Counter:
    rows = q("SELECT ws, level, source ch, value s, "
             f"count(DISTINCT book||':'||u) n FROM text_decision e WHERE {BASE_WHERE} GROUP BY ws,level,ch,s")
    c: collections.Counter = collections.Counter()
    for ws, lv, ch, s, n in rows:
        if s in types:
            c[(ws, types[s], chgroup(ch, lv))] += n
    return c


def strata_of(fc: collections.Counter) -> collections.Counter:
    s: collections.Counter = collections.Counter()
    for (_ws, t, cg), n in fc.items():
        s[(t, cg)] += n
    return s


def key_hash(seed: str, ws: str, book: str, u) -> str:
    return hashlib.sha1(f"{seed}|{ws}|{book}|{u}".encode()).hexdigest()


def allocate(strata: collections.Counter, n: int, min_stratum: int = 5) -> dict[tuple, int]:
    """层等额配额，不够的层让给其余；框小于 min_stratum 的层不抽（报告里另列）。"""
    live = [(k, c) for k, c in strata.items() if c >= min_stratum]
    if not live:
        return {}
    per = max(1, n // len(live))
    quota = {k: min(per, c) for k, c in live}
    left = n - sum(quota.values())
    for k, c in sorted(live, key=lambda x: (-x[1], x[0])):
        if left <= 0:
            break
        add = min(left, c - quota[k])
        quota[k] += add
        left -= add
    return quota


def read_ledger(path: str | Path | None) -> set[tuple[str, str, str]]:
    done: set = set()
    if path and Path(path).exists():
        for line in open(path, encoding="utf8"):
            p = line.rstrip("\n").split("\t")
            if len(p) >= 3 and p[0] != "ws":
                done.add((p[0], p[1], p[2]))
    return done


def pick(fc: collections.Counter, types: dict[str, str], seed: str, n: int, done: set,
         min_stratum: int = 5, q: Query = sql_query) -> tuple[list[tuple], list[str]]:
    strata = strata_of(fc)
    quota = allocate(strata, n, min_stratum)
    picked: list[tuple] = []
    warns: list[str] = []
    for (t, cg), k in sorted(quota.items()):
        lit = ",".join("'" + c.replace("'", "") + "'" for c, tt in sorted(types.items()) if tt == t)
        cand = []
        for ws in sorted({w for (w, tt, cc) in fc if tt == t and cc == cg}):
            mod = max(1, fc[(ws, t, cg)] // (k * 40))     # 先按 u 取模砍到约 k×40 条，再在 Python 里按 sha1 取最小
            rows = q("SELECT book, u, COALESCE(json_extract(extra,'$._ev.target.key'), cell_key), value, level, "
                     f"source, batch FROM text_decision e WHERE {BASE_WHERE} AND ws=? "
                     f"AND {CHCOND[cg]} AND value IN ({lit}) "
                     f"AND ((u*2654435761) % {mod})=0", [ws])
            for book, u, key, s, lv, ch, batch in rows:
                if (ws, str(book), str(u)) not in done:
                    cand.append((key_hash(seed, ws, book, u), ws, book, u, key, s, lv, ch, batch, t, cg))
        seen, out = set(), []
        for r in sorted(cand, key=lambda r: r[:4]):
            if r[1:4] in seen:
                continue
            seen.add(r[1:4])
            out.append(r)
            if len(out) >= k:
                break
        picked += out
        if len(out) < k:
            warns.append(f"层 {t}/{cg} 只抽到 {len(out)}/{k}")
    return picked, warns


def write_sample(picked: list[tuple], seed: str, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "sample.tsv", "w", encoding="utf8") as f:
        f.write("\t".join(SAMPLE_HEAD) + "\n")
        for r in picked:
            f.write("\t".join(str(x) for x in (r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10], seed)) + "\n")
    items = [{"book": r[1], "vol": r[2], "key": r[4], "u": r[3], "shape": r[5], "stratum": f"{r[9]}/{r[10]}"} for r in picked]
    json.dump(items, open(out / "items.json", "w", encoding="utf8"), ensure_ascii=False, indent=1)


def upper95(n: int, wrong: int) -> float | None:
    """错误率 95% 上界：0 错＝3/n（rule of three）；有错用 Clopper–Pearson 的正态近似保守值。"""
    if n <= 0:
        return None
    if wrong == 0:
        return min(1.0, 3.0 / n)
    p = wrong / n
    return min(1.0, p + 1.645 * (p * (1 - p) / n) ** 0.5 + 1.0 / n)


def load_codepoints(files: list[str] | None) -> dict[str, str]:
    """读书的码位表（`codepoints.yaml`：{刻形: 归一后的字}，或带 `codepoints:` 一层）；多份合并，后给的盖前面的。"""
    import yaml
    m: dict[str, str] = {}
    for f in files or []:
        y = yaml.safe_load(Path(f).read_text(encoding="utf-8")) or {}
        if isinstance(y, dict) and isinstance(y.get("codepoints"), dict):
            y = y["codepoints"]
        m.update({str(k): str(v) for k, v in y.items()})
    return m


def is_folded(released: str | None, form: str | None, codepoints: dict[str, str]) -> bool:
    """wrong_form 的字对是否「已登记暂归一」：刻形（原图）经书的码位表归一后等于放行字。"""
    if not released or not form or released == form:
        return False
    from ..charnorm import CharNorm
    return CharNorm(codepoints).same(form, released)


def summarize(audits: list[dict], target: int = TARGET_N, codepoints: dict[str, str] | None = None) -> list[dict]:
    """audits：{stratum, verdict(ok|wrong_char|wrong_form|unclear；老写法 wrong＝wrong_char), level(human), released, form}。

    口径（用户 12-06 15:53/15:55，GM4 12-07 定）：放行抽查按刻形算。
    - wrong_char（错字）：任何层都算错，进红线。
    - wrong_form（同字异形不符）：字对已在书码位表登记暂归一（刻形经归一＝放行字）→ form_folded，不算错、单列待拆候选；
      未登记归一的 wrong_form 算错，进红线。判法要 audit 行带 released（放行字）、form（刻形字）两列，缺列的 wrong_form 按未登记算错（保守）。
    n 含所有人看过的 ok／wrong_char／wrong_form／form_folded；unclear 不计。"""
    cp = codepoints or {}
    keys = ("wrong_char", "wrong_form", "form_folded", "unclear")
    agg: dict = collections.defaultdict(lambda: {"n": 0, **{k: 0 for k in keys}})
    for a in audits:
        if a.get("level", "human") != "human":
            continue                                    # AI 判的是银标，不进汇总
        s = agg[a["stratum"]]
        v = a["verdict"]
        if v == "wrong":
            v = "wrong_char"
        if v == "wrong_form" and is_folded(a.get("released"), a.get("form"), cp):
            v = "form_folded"
        if v == "ok":
            s["n"] += 1
        elif v in ("wrong_char", "wrong_form", "form_folded"):
            s["n"] += 1
            s[v] += 1
        else:
            s["unclear"] += 1
    rows = []
    for st, s in sorted(agg.items()):
        err = s["wrong_char"] + s["wrong_form"]
        ub = upper95(s["n"], err)
        if err:
            status = "RED_wrong_admit"
        elif s["n"] >= target:
            status = "pass_with_folded" if s["form_folded"] else "pass"
        else:
            status = "accumulating"
        rows.append({"stratum": st, "n": s["n"], "wrong_char": s["wrong_char"], "wrong_form": s["wrong_form"],
                     "form_folded": s["form_folded"], "wrong": err, "unclear": s["unclear"], "upper95": ub,
                     "need_more": max(0, target - s["n"]), "status": status})
    return rows


def read_audits(path: str | Path) -> list[dict]:
    """TSV 表头：stratum  verdict  [level]（缺省 human）  [released 放行字，缺省取 shape 列]  [form 刻形字，wrong_form 判归一用]；也认 sample.tsv 的 type、chgroup 两列拼层名。"""
    lines = [l.rstrip("\n").split("\t") for l in open(path, encoding="utf8") if l.strip()]
    head = lines[0]
    out = []
    for p in lines[1:]:
        r = dict(zip(head, p))
        st = r.get("stratum") or f"{r.get('type', '?')}/{r.get('chgroup', '?')}"
        out.append({"stratum": st, "verdict": r.get("verdict", ""), "level": r.get("level", "human"),
                    "released": r.get("released") or r.get("shape"), "form": r.get("form")})
    return out


def cmd(a) -> None:
    mode = (a.bench[0] if a.bench else "")
    if mode not in ("count", "sample", "summary"):
        sys.exit("guji bench release-sample count|sample|summary")
    if mode == "summary":
        if not a.audit:
            sys.exit("summary 要 --audit <人判结果.tsv>（stratum、verdict ok|wrong_char|wrong_form|unclear、level）")
        rows = summarize(read_audits(a.audit), a.target, load_codepoints(a.codepoints))
        print(f"{'层':18s}{'n':>6s}{'错字':>5s}{'形不符':>7s}{'已归一':>7s}{'看不清':>7s}{'95%上界':>9s}{'还差':>6s}  状态")
        for r in rows:
            ub = "-" if r["upper95"] is None else f"{r['upper95']*100:.2f}%"
            print(f"{r['stratum']:18s}{r['n']:6d}{r['wrong_char']:5d}{r['wrong_form']:7d}{r['form_folded']:7d}{r['unclear']:7d}{ub:>9s}{r['need_more']:6d}  {r['status']}")
        if a.out:
            Path(a.out).mkdir(parents=True, exist_ok=True)
            json.dump(rows, open(Path(a.out) / "summary.json", "w", encoding="utf8"), ensure_ascii=False, indent=1)
        if any(r["wrong"] for r in rows):
            print("错放 > 0：护栏红，立刻报 GM2/GM4/Book，不等月底", file=sys.stderr)
            sys.exit(3)
        return
    if not a.cv_root:
        sys.exit("count／sample 要 --cv-root <open-guji-cv 检出>（读 config/near_groups）")
    types = load_types(a.cv_root)
    fc = frame_counts(types)
    strata = strata_of(fc)
    print("层框大小（类型×通道，格）：")
    for k, c in sorted(strata.items(), key=lambda x: (-x[1], x[0])):
        note = "" if c >= a.target else "  ← 框不足累计门槛，只能报「框全查」或并层"
        print(f"  {k[0]:8s} {k[1]:6s} {c:8d}{note}")
    if mode == "count":
        return
    if not a.out:
        sys.exit("sample 要 --out 目录")
    picked, warns = pick(fc, types, a.seed, a.n, read_ledger(a.ledger))
    for w in warns:
        print("  警告：" + w)
    write_sample(picked, a.seed, Path(a.out))
    print(f"抽 {len(picked)} 格 → {a.out}/sample.tsv、items.json（种子 {a.seed}）；人标完后把 sample.tsv 追加进 --ledger")
