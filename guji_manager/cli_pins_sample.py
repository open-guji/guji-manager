# -*- coding: utf-8 -*-
"""guji start pins-sample / pins-ingest：页钉位抽样出卡与读回核对（GM1 12-06，由 ai-team 的 make_page_pins_sample.py 收入）。

pins-sample：从页表（中心库）、``corpus/page_pins.jsonl``、整理本 ``#@ <head>`` 分块里，按固定种子抽 N 页（缺省 30），
  出 ``gm1-page-pins-sample/1`` 样本 json。键＝page_sha256＋pin.head。同种子同结果。
pins-ingest：读回人标结果目录（每页一个 ``p<页>.json``，``verdict`` ∈ ok/bad/unclear 或 对/错/看不清），逐条核对与样本一致
  （页号、sha、head、遗漏、多出、判读值），再按《边界字问题的量级估计与全量复核口径》给判读：
  x=0 只说「错页率 <10%（95%）」；x≥1 整册全量复核，并估折口数 k≈x·N／(2n)。
退出码：0 读回一致且 x=0；1 读回与样本不一致（先改一致再谈判读）；2 读回一致但有错页（x≥1），要全量复核。
"""
from __future__ import annotations

import datetime
import json
import random
import re
import sys
from pathlib import Path

SCHEMA = "gm1-page-pins-sample/1"
VERDICTS = {"ok": "ok", "对": "ok", "bad": "bad", "错": "bad", "unclear": "unclear", "看不清": "unclear"}


def default_seed(book: str, vol: str, today: datetime.date | None = None) -> str:
    return f"gm1-pagepins-{book}-{vol}-{(today or datetime.date.today()):%Y%m%d}"


def load_pins(path: Path, vol: str) -> dict[int, str]:
    pins: dict[int, str] = {}
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        d = json.loads(ln)
        if str(d["book"]).zfill(len(vol)) == vol or str(d["book"]) == vol:
            pins[int(d["page"])] = d["head"]
    return pins


def load_blocks(path: Path) -> dict[str, list[str]]:
    """整理本按 ``#@ <head>`` 分块；块内去掉空行。"""
    blocks: dict[str, list[str]] = {}
    cur = None
    for ln in path.read_text(encoding="utf-8").splitlines():
        if ln.startswith("#@ "):
            cur = ln[3:].split()[0]
            blocks[cur] = []
        elif cur is not None and ln:
            blocks[cur].append(ln)
    return blocks


def build_sample(book: str, vol: str, table: dict, pins: dict[int, str], blocks: dict[str, list[str]],
                 n: int = 30, seed: str | None = None) -> dict:
    """纯函数。``table`` 要有 pages[{page,sha256}]、n_pages、rev。"""
    seed = seed or default_seed(book, vol)
    sha = {int(p["page"]): p["sha256"] for p in table["pages"]}
    pages = sorted(p for p in pins if p in sha)
    missing = [p for p in range(1, int(table["n_pages"]) + 1) if p not in pins]
    pick = sorted(random.Random(seed).sample(pages, min(n, len(pages))))
    cards = []
    for p in pick:
        txt = blocks.get(pins[p])
        cards.append({"page": p, "page_sha256": sha[p],
                      "image_url": f"https://blob.open-guji.com/sha256/{sha[p][:2]}/{sha[p]}.png",
                      "pin": {"head": pins[p]}, "ref_text": txt, "ref_text_found": txt is not None})
    return {"schema": SCHEMA, "book_id": book, "vol": vol, "page_table_rev": table["rev"],
            "seed": seed, "n_sample": len(cards), "n_pinned_pages": len(pages), "pages_without_pin": missing,
            "key": "page_sha256 + pin.head（整理本半叶标记）", "options": ["对", "错", "看不清"],
            "question": "左图的页和右侧整理本半叶文字是同一个半叶吗？", "cards": cards}


def judge(n_sample: int, n_pinned: int, x: int) -> dict:
    """判读口径：x=0 → 上界 3/n；x≥1 → 整册全量复核，k≈x·N／(2n)。"""
    if n_sample <= 0:
        return {"x": x, "action": "无样本"}
    if x == 0:
        return {"x": 0, "action": "通过", "upper95": round(3 / n_sample, 3),
                "text": f"0／{n_sample}：错页率 <{3 / n_sample:.0%}（95%），不是「没问题」"}
    k = x * n_pinned / (2 * n_sample)
    return {"x": x, "action": "整册全量复核", "k_estimate": round(k, 1),
            "text": f"{x}／{n_sample} 页有问题：整册全量复核；折口数估 k≈{k:.0f}（只是量级，不确定度大）"}


def ingest(sample: dict, results: dict[int, dict]) -> dict:
    """纯函数：核对读回结果与样本，返回 {problems, counts, bad_pages, judge}。"""
    problems: list[str] = []
    if sample.get("schema") != SCHEMA:
        problems.append(f"样本格式不是 {SCHEMA}：{sample.get('schema')}")
    cards = {c["page"]: c for c in sample.get("cards", [])}
    counts = {"ok": 0, "bad": 0, "unclear": 0}
    bad_pages: list[int] = []
    for p in sorted(cards):
        r = results.get(p)
        if r is None:
            problems.append(f"p{p}：样本有、读回缺")
            continue
        c = cards[p]
        if r.get("sha") != c["page_sha256"]:
            problems.append(f"p{p}：sha 不一致（样本 {c['page_sha256'][:12]}…／读回 {str(r.get('sha'))[:12]}…）")
        if r.get("head") != c["pin"]["head"]:
            problems.append(f"p{p}：head 不一致（样本 {c['pin']['head']}／读回 {r.get('head')}）")
        if r.get("page") not in (None, p):
            problems.append(f"p{p}：读回里的页号是 {r.get('page')}")
        v = VERDICTS.get(str(r.get("verdict")))
        if v is None:
            problems.append(f"p{p}：verdict 取值不认识：{r.get('verdict')!r}")
            continue
        counts[v] += 1
        if v == "bad":
            bad_pages.append(p)
    for p in sorted(set(results) - set(cards)):
        problems.append(f"p{p}：读回有、样本没有（多出）")
    n = len(cards)
    return {"book_id": sample.get("book_id"), "vol": sample.get("vol"), "seed": sample.get("seed"),
            "n_sample": n, "counts": counts, "bad_pages": bad_pages, "problems": problems,
            "judge": judge(n, int(sample.get("n_pinned_pages") or 0), len(bad_pages))}


def load_results(d: Path) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for f in sorted(d.glob("p*.json")):
        m = re.fullmatch(r"p(\d+)\.json", f.name)
        if m:
            r = json.loads(f.read_text(encoding="utf-8"))
            out[int(r.get("page", m.group(1)))] = r
    return out


def cmd_pins_sample(args) -> int:
    from . import _cv
    from .cli_source import _src
    S = _cv.sources
    vol = args.vol
    table = S.read_table(_src(), args.book_id, S.norm_vol(vol), None)
    corp = Path(args.corpus).expanduser()
    pins = load_pins(corp / "page_pins.jsonl", vol)
    blocks = load_blocks(corp / args.ref_file)
    sample = build_sample(args.book_id, vol, table, pins, blocks, args.n, args.seed)
    # 页图平时不另存：卡片要给人看，抽到的这几页缺了就从源件现做传上去
    cards_sha = {c["page_sha256"] for c in sample["cards"]}
    src = _src()
    from ._cv import BlobCache
    cache = BlobCache()
    gone = cache.ensure(src, sorted(cards_sha), bucket="main")["missing"]
    if gone:
        made = S.rebuild_pages(src, table, set(gone))
        try:
            if made:
                S._upload_main(made)
        except Exception as e:  # noqa: BLE001 — 只有读令牌时传不上去，样本照出
            print(f"！抽到的页图没能传上 R2（{type(e).__name__}），卡片图链接会打不开")
    out = Path(args.out)
    out.write_text(json.dumps(sample, ensure_ascii=False, indent=1), encoding="utf-8")
    found = sum(c["ref_text_found"] for c in sample["cards"])
    print(f"{out}  带钉 {sample['n_pinned_pages']} 页，无钉 {len(sample['pages_without_pin'])} 页，"
          f"抽 {sample['n_sample']} 页（整理本文字找到 {found}），种子 {sample['seed']}")
    return 0


def cmd_pins_ingest(args) -> int:
    sample = json.loads(Path(args.sample).read_text(encoding="utf-8"))
    rep = ingest(sample, load_results(Path(args.results)))
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        c = rep["counts"]
        print(f"{rep['book_id']} 册{rep['vol']} 种子 {rep['seed']}：{rep['n_sample']} 页，对 {c['ok']}／错 {c['bad']}／看不清 {c['unclear']}")
        for p in rep["problems"]:
            print(f"  ✗ {p}")
        if rep["bad_pages"]:
            print(f"  错页：{rep['bad_pages']}")
        if rep["problems"]:
            print("读回与样本不一致，先对齐再判读。")
        else:
            print("读回与样本一致。判读：" + rep["judge"]["text"])
    if rep["problems"]:
        return 1
    return 2 if rep["bad_pages"] else 0


def add_sample_parser(sub) -> None:
    p = sub.add_parser("pins-sample", help="[v2] 页钉位抽样出卡：固定种子抽 30 页，键 page_sha256＋pin.head（样本格式 gm1-page-pins-sample/1）")
    p.add_argument("book_id")
    p.add_argument("vol", help="册名（如 009）")
    p.add_argument("corpus", help="数据根/main/<ws>/corpus 目录（含 page_pins.jsonl 与整理本）")
    p.add_argument("ref_file", help="整理本文件名（corpus 下，按 #@ <head> 分块）")
    p.add_argument("out", help="输出样本 json")
    p.add_argument("-n", type=int, default=30, help="抽样页数（缺省 30）")
    p.add_argument("--seed", default=None, help="随机种子（缺省 gm1-pagepins-<书id>-<册>-<日期>）")


def add_ingest_parser(sub) -> None:
    p = sub.add_parser("pins-ingest", help="[v2] 页钉位人标读回：核对结果目录与样本一致并给判读（退出码 0 通过／1 不一致／2 有错页）")
    p.add_argument("sample", help="pins-sample 出的样本 json")
    p.add_argument("results", help="结果目录（每页 p<页>.json）")
    p.add_argument("--json", action="store_true", help="输出 json")


def _sample(args) -> None:
    sys.exit(cmd_pins_sample(args))


def _ingest(args) -> None:
    sys.exit(cmd_pins_ingest(args))


COMMANDS = {"pins-sample": (add_sample_parser, _sample), "pins-ingest": (add_ingest_parser, _ingest)}
