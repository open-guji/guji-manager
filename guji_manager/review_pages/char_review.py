"""冷启动快审页（char_grid）的生成与落库：原 ai-team 冷启动快审流程/模板 的
char_review_sheet.py（只留 --grid 全对点错模式）、pull_char_review.py、ingest_char_review.py。

  sheet   <工作区> <册> <out.html> [--grid 30] [--per-char 3] [--unadmitted] [--cov-min .90] [--cov-max .95]
          [--col-len N] [--with-jiazhu]
          借来的字形库首位字 ＝ 整理本字的格，按字归并，每字取像素匹配度最高的格（缺省 3 个代表格），出 char_grid 页。
          按快审第一层规则筛：不要双行小注格（a/b）、列首格、（给了 --col-len 时）列尾格，不要形近难辨组（一二三、己已巳、日曰），
          cov 限在 [cov-min, cov-max]（≥.95 框线碎片混入，对率反降；0 关上限／下限）。
          只读产物（glyph_match/align_ref/seed_admit）和 cache/<册>/char_patch，不写库。
  pull    rows.json out.json    把后台 review 集合导出的文档合成 ingest 吃的 JSON
  pull-card dump --cards X.cards.json --book 45 --out result.json   char_card 难认字页：c_/k_/fin_ 文档合成 result.json，没按「完成」的页单列
  ingest  result.json --reviewer 账号 [--batch NAME] [--dry-run]
          ok 格写 confirm(v=confirm, shape=字) 事件（actor=user、source=char_review）并跑 glyphdb_admit；
          需要 GUJI_WORKSPACE；只写本机 feedback/events 和 glyph.db，不推中心库。
"""
from __future__ import annotations
from ..products_io import decide_pages, layer_strict
from ..products_io import RULING_STEP

import argparse
import base64
import collections
import glob
import io
import json
import os
import re
import sys
from pathlib import Path


def load(prod: Path):
    gm, ar, sa = {}, {}, {}
    for f in glob.glob(str(prod / "glyph_match/p*.json")):
        from ..alt_cut import glyph_match_columns
        for c in glyph_match_columns(json.load(open(f, encoding="utf-8")), prod, int(os.path.basename(f)[1:5])):
            for r in c["chars"]:
                gm[r["id"]] = r
    for f in glob.glob(str(prod / "align_ref/p*.json")):
        from ..alt_cut import align_ref_alt
        d = align_ref_alt(prod, os.path.basename(f))
        for c in d["chars"]:
            if c["align_op"] in ("equal", "replace"):
                ar[c["id"]] = c["align_char"]
        for c in d.get("coord", []):
            if c.get("ref_char"):
                ar.setdefault(c["id"], c["ref_char"])
    for f in decide_pages(prod):                  # char_decide／seed_admit 新旧目录并认（cv P3）
        for c in layer_strict(json.load(open(f, encoding="utf-8")))["columns"]:
            for x in c["chars"]:
                sa[x["id"]] = x
    return gm, ar, sa


def patch_name(cid: str) -> str:
    _b, page, col, slot = cid.split(":")
    m = re.fullmatch(r"(-?\d+)([ab]{0,2})", slot)
    return f"p{int(page):04d}c{int(col):02d}s{m.group(1)}{m.group(2)}.png"


def thumb(path: Path, h: int = 72) -> str:
    from PIL import Image          # 可选依赖
    im = Image.open(path).convert("L")
    w = max(8, round(im.width * h / im.height))
    im = im.resize((min(w, 90), h), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=55)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _key(i: str):
    return tuple(int(x) for x in re.findall(r"\d+", i))


#: 快审第一层永远不上的字（形近难辨，靠文意或看上下文；见 wiki/自动化流程/字形快速入库.md 分层规则）
NEVER_QUICK = frozenset("一二三己已巳日曰戍戌千干")   # 12-13 起戍戌、千干也是混用字组（按文意，归 3a），不上快审页


def quick_ok(cid: str, ch: str, cov: float, a) -> bool:
    """快审第一层筛选：小注 a/b、列首、列尾、难辨字、cov 越界的格不进快审页。"""
    if ch in NEVER_QUICK:
        return False
    if (a.cov_min and cov < a.cov_min) or (a.cov_max and cov > a.cov_max):
        return False
    m = re.fullmatch(r"(-?\d+)([ab]{0,2})", cid.split(":")[-1])
    if not m:
        return False
    if m.group(2) and not a.with_jiazhu:
        return False
    slot = int(m.group(1))
    if slot == 1 or (a.col_len and slot >= a.col_len):
        return False
    return True


def cmd_sheet(a) -> None:
    from .build import build
    gm, ar, sa = load(Path(a.ws) / "products" / a.book)
    groups: dict[str, list[str]] = collections.defaultdict(list)
    for i, r in gm.items():
        if not quick_ok(i, ar.get(i) or "", float(r.get("cov") or 0), a):
            continue
        top = (r.get("candidates") or [[None]])[0][0]
        if a.unadmitted:
            if ar.get(i) and not sa.get(i, {}).get("admit"):
                groups[ar[i]].append(i)
        elif top and ar.get(i) == top:
            groups[top].append(i)
    patches = Path(a.ws) / "cache" / a.book / "char_patch"
    from ..alt_cut import PatchNamer
    namer = PatchNamer(Path(a.ws) / "products")          # 备选切法列的字块图名带 alt 后缀（MJ 12-24）；读不到产物抛 AltUnknown，不出图
    items = []
    for ch, ids in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        best = sorted(ids, key=lambda i: -float(gm[i].get("cov") or 0))[:a.per_char]
        for i in sorted(best, key=_key):
            p = patches / namer.name(i)
            if p.exists():
                items.append({"id": i, "pre": ch, "cov": round(float(gm[i].get("cov") or 0), 3),
                              "img": thumb(p), "n": len(ids)})
    st = build("char_grid", items, a.book, a.out, per_page=a.grid)
    print(f"{len(items)} 格（{len(groups)} 字）→ {a.out}（{st['bytes'] / 1e6:.1f} MB，{st['pages']} 页，模板 v{st['tpl_version']}）")


def cmd_pull(a) -> None:
    """合并后台 review 集合文档。逐项文档（模板 1.2+，how=click/page_ok，bad 标不对）与旧按页文档（ok/bad）都认；
    没有文档的格＝未确认，写进 unconfirmed 不放。"""
    from . import results
    rows = json.load(open(a.rows, encoding="utf-8"))
    rows = rows.get("docs", rows.get("items", rows)) if isinstance(rows, dict) else rows
    rows = [r.get("data", r) for r in rows]
    book = rows[0]["book"]
    ok, bad, pages = {}, set(), set()
    for r in sorted((r for r in rows if "how" not in r and ("ok" in r or "bad" in r)), key=lambda r: r["page"]):   # 旧按页文档
        pages.add(r["page"])
        for cid, ch in r["ok"]:
            ok[cid] = ch
        bad |= set(r["bad"])
    for cid, d in results.flatten(rows).items():        # 逐项文档（含 s_ 文档 page_items 补齐的）
        pages.add(d.get("page"))
        if d.get("bad"):
            bad.add(cid)
            ok.pop(cid, None)
        else:
            ok[cid] = d.get("pre") or d.get("pick")
            bad.discard(cid)
    out = {"book": book, "pages_seen": len(pages), "ok": [[k, v] for k, v in ok.items()], "bad": sorted(bad)}
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"册{book}: {len(pages)} 页, ok {len(ok)}, bad {len(bad)}")



def _review_boxes(book: str, cids: list[str]) -> tuple[dict[str, dict], list[str]]:
    """审阅格 → 锚框（出页那一版产物里这一格的框，同 cv 绑定口径 ``bindings._cells_versions``＋``_cell_index``）。

    人裁 confirm 只带格号与 source_rev 时，执行机全新重切后按框找不到格，整批判 ``unanchored`` 不采信
    （KX 第 3 册 12-09：479 条全丢）。所以写事件时就把当时的框写进 ``target.anchor``：
    ``{"bbox", "space", "source": "char_review", "cells_sha"}``；册有字格身份账时 EventLog 另盖 ``u``。
    → (``{格号: 锚片段}``, 找不到框的格号)。"""
    from .._cv import ProductStore, _cell_index, _cells_versions
    from ..uid.source import page_cells_sha
    store = ProductStore()
    memo: dict[int, tuple] = {}
    out, miss = {}, []
    for cid in cids:
        _b, page, col, slot = cid.split(":")
        slot = slot.split(".")[0]                   # 叠格 `…:14.1` 的框取整格的（两半共用，叠写在同一个大格里）
        p = int(page)
        if p not in memo:
            try:
                vs = _cells_versions(book, p, store)
                cur = vs[-1] if vs and vs[-1][0] == "current" else None
                memo[p] = (_cell_index(cur[3]) if cur else {}, page_cells_sha(book, p, store) if cur else None)
            except Exception:                       # 本机没这页产物
                memo[p] = ({}, None)
        idx, sha = memo[p]
        m = re.fullmatch(r"(-?\d+)([ab]{0,2})", slot)
        hit = idx.get((int(col), int(m.group(1)), m.group(2))) if m else None
        if not hit:
            miss.append(cid)
            continue
        out[cid] = {"space": "raw_page_px@top-right", "bbox": [round(float(x), 2) for x in hit[0]],
                    "source": "char_review", **({"cells_sha": sha} if sha else {})}
    return out, miss

def check_human_refs(raw) -> list[str]:
    """``--human-ref`` 的凭据串：逗号／空格分隔，每项要是用户原话消息号 ``cmsg_…``、Jira 票 ``GUJI-n`` 或原始点选事件号 ``evt_…``
    （同 ``decisions_client`` 的 ``extra.human_ref`` 口径，只验格式、不核真伪）。格式不对直接 SystemExit，不悄悄丢。"""
    import re as _re
    from .. import decisions_client as dc
    refs = [x for x in _re.split(r"[,\s]+", str(raw or "")) if x]
    bad = [x for x in refs if not (dc._HUMAN_REF.match(x) or dc._EVT_REF.match(x))]
    if bad:
        sys.exit(f"--human-ref 只认用户原话消息号（cmsg_…）、Jira 票（GUJI-n）或原始点选事件号（evt_…）：{bad[:3]} 不合格")
    return refs


def cmd_ingest(a) -> None:
    res = json.load(open(a.result, encoding="utf-8"))
    if not os.environ.get("GUJI_WORKSPACE"):
        sys.exit("先设 GUJI_WORKSPACE")
    from guji_manager.feedback.consumers import route_and_consume
    from .._cv import EventLog, EventTarget, make_event
    from ..feedback.levels import provenance
    if not a.reviewer:
        sys.exit("ingest 要 --reviewer <审查人账号>：裁定事件的 payload.by 必填（人在页上点确认，算人裁）")
    book = res["book"]
    bad = set(res.get("bad", []))
    refs = check_human_refs(getattr(a, "human_ref", None))
    extra_prov = {"human_ref": refs[0] if len(refs) == 1 else refs} if refs else {}     # 落到 text_decision 行的 extra.human_ref（人裁级凭据）
    if a.level == "human" and not refs:
        print("⚠ 没带 --human-ref：人裁级写入会缺凭据（extra.human_ref＝用户原话消息号 cmsg_… 或 Jira 票 GUJI-n）。"
              "本人显示名只告警；非本人账号 2027-01-11 起中心库拒写。建议补上 --human-ref", file=sys.stderr)
    log = EventLog()
    base = log.latest_seq(a.batch) + 1
    evs = []
    rev = log._rev_gate().rev(book)       # 换过图源的册：锚带现行页表 rev（RevGate），否则整批被拒
    anchor = {"v": 1, **({"source_rev": rev} if rev is not None else {})}
    todo = [x for x in res["ok"] if x[0] not in bad]
    from ..book_key import check_books
    check_books([c for c, _ in todo] + sorted(bad), book, what="result.book")
    boxes, nobox = _review_boxes(book, [c for c, _ in todo])
    if nobox and not a.allow_no_box:
        sys.exit(f"{len(nobox)} 格在本机产物里找不到框（{nobox[:5]}）：人裁要带锚框，否则重切后判 unanchored 不采信。"
                 "先设 GUJI_PRODUCTS_DIR 指向出审阅页那一版产物（guji products pack fetch …）；确要无框写加 --allow-no-box")
    for k, (cid, ch) in enumerate(todo):
        _b, page, col, slot = cid.split(":")
        m = re.fullmatch(r"(-?\d+)([ab]{0,2})(?:\.[1-9])?", slot)       # 末尾 .n＝叠格（char v0.8）
        evs.append(make_event(a.batch, base + k, "confirm",
                              EventTarget(step=RULING_STEP, unit="cell", key=cid, book=book,
                                          page=int(page), col=int(col), slot=int(m.group(1)),
                                          anchor={**anchor, **boxes.get(cid, {})}),
                              {"v": "confirm", "shape": ch, "source": "char_review",
                               **provenance(a.level, a.reviewer, "console" if a.level == "human" else "vision"),
                               **(extra_prov if a.level == "human" else {})},
                              reviewer=a.reviewer,
                              actor="user" if a.level == "human" else "model"))     # AI 级写 actor=model，不再冒充 user（CV0 12-22：字貫 5.7 万条）
    if a.level == "ai":
        # AI 预判点「不对」：出一条 not_a_char 否决事件（CV2 12-21：不新增 kind，用 confirm＋payload.v=not_a_char；
        # actor=model、level=ai、channel=llm，shape＝被否的字）。放行闸读到 level=ai 的 not_a_char 就退回待审，不当人裁（CV4 读法）
        ch = {c: x for c, x in res["ok"]}
        nb = [c for c in sorted(bad) if c in ch]
        k0 = len(evs)
        bboxes, _nb = _review_boxes(book, nb) if nb else ({}, [])
        for j, cid in enumerate(nb):
            _b, page, col, slot = cid.split(":")
            m = re.fullmatch(r"(-?\d+)([ab]{0,2})(?:\.[1-9])?", slot)
            evs.append(make_event(a.batch, base + k0 + j, "confirm",
                                  EventTarget(step=RULING_STEP, unit="cell", key=cid, book=book,
                                              page=int(page), col=int(col), slot=int(m.group(1)),
                                              anchor={**anchor, **bboxes.get(cid, {})}),
                                  {"v": "not_a_char", "shape": ch[cid], "source": "char_review",
                                   **provenance("ai", a.reviewer, "llm")},
                                  actor="model", reviewer=a.reviewer))
        if nb:
            print(f"AI 级不对 {len(nb)} 格：各出一条 not_a_char（level=ai，不当人裁）")
    print(f"确认 {len(evs)} 格，剔除 {len(bad & {x[0] for x in res['ok']})} 格，不对 {len(bad)} 格")
    if a.dry_run:
        print("dry-run：不写事件、不落库")
        return
    log.append(evs)
    print(json.dumps(route_and_consume(log, batch=a.batch), ensure_ascii=False)[:1500])


def read_dump(path) -> list[dict]:
    """db_list 的结果文件（每行一份文档，行首可带提示语，JSON 里 `data`＋`id`）或 `{docs:[…]}` JSON → 文档列表
    （data 展开，文档 id 记在 `_doc`）。"""
    txt = Path(path).read_text(encoding="utf-8")
    try:
        j = json.loads(txt)
        raw = j.get("docs", j) if isinstance(j, dict) else j
    except ValueError:
        raw = []
        for ln in txt.splitlines():
            i = ln.find("{")
            if i < 0:
                continue
            try:
                raw.append(json.loads(ln[i:]))
            except ValueError:
                continue
    out = []
    for r in raw:
        d = dict(r.get("data", r))
        d["_doc"] = r.get("id")
        out.append(d)
    return out


def pull_card(docs: list[dict], cards: list[dict], per_page: int = 24) -> dict:
    """char_card（难认字页，--no-rest-ok --next-ok）后台文档 → ingest 吃的 result.json（P0-E，12-21）。

    - `c_` 逐格文档：`v` 以 `pick:` 开头＝字（点候选／改字／没点而按了「下一页／完成」），记 ok；`unknown*`、`seg`、`notchar`、
      `unclear`、`other` 等记 other/bad，不入库。
    - 页完成文档 `fin_`（模板 1.6.11 起，kind=fin）：本页按过「下一页／完成」＝本页没点的格按预选字（卡头改字 `k_` 优先）记 ok。
      旧模板没有 fin 文档：本页只要有任何逐格文档就当本页已翻过（旧习惯），都没有则判未完成。
    - 返回里 `unfinished_pages`＝没有 fin 文档、也没有任何逐格文档的页（页下标从 0 起）：**不要当「全对」**，叫用户按页底「完成」。"""
    cell: dict[str, dict] = {}
    pickk: dict[str, str] = {}
    fin: set[int] = set()
    for d in docs:
        doc = str(d.get("_doc") or "")
        if d.get("kind") == "fin" and "page" in d:
            fin.add(int(d["page"]))
        elif doc.startswith("k_") or ("pick" in d and "card" in d and "id" not in d):
            if d.get("pick"):
                pickk[d["card"]] = d["pick"]
        elif d.get("id") and "v" in d and d.get("v") is not None:
            if d["id"] not in cell or (d.get("t") or 0) >= (cell[d["id"]].get("t") or 0):
                cell[d["id"]] = d
    page_of, card_of = {}, {}
    for ci, c in enumerate(cards):
        for s_ in c["samples"]:
            page_of[s_["id"]] = ci // per_page
            card_of[s_["id"]] = c["char"]
    touched = {page_of[i] for i in cell if i in page_of}
    n_pages = -(-len(cards) // per_page)
    # 模板 ≥1.6.11 才写 fin 文档：那时「点过但没按完成」的页不算翻过（没点的格不记对）；旧模板按旧习惯，点过就算
    vers = [tuple(int(x) for x in str(d["tpl_version"]).split(".") if x.isdigit()) for d in docs if d.get("tpl_version")]
    strict = bool(vers) and min(vers) >= (1, 6, 11)
    done = fin if strict else (fin | touched)
    unfinished = [pg for pg in range(n_pages) if pg not in done]
    ok, other, seg = {}, {}, []
    for cid, d in cell.items():
        v = str(d["v"])
        if v.startswith("pick:"):
            ok[cid] = v[5:]
        elif v == "seg":
            seg.append(cid)
        else:
            other[cid] = v
    for cid, pg in page_of.items():
        if cid in cell or pg not in done:
            continue
        ok[cid] = pickk.get(card_of[cid]) or card_of[cid]
    book = next((d.get("book") for d in docs if d.get("book")), "")
    return {"ok": [[k, v] for k, v in sorted(ok.items())], "bad": sorted(seg), "other": other,
            "unfinished_pages": unfinished, "pages_seen": n_pages - len(unfinished), "n_pages": n_pages, "db_book": book}


def cmd_pull_card(a) -> None:
    docs = read_dump(a.dump)
    cards = json.loads(Path(a.cards).read_text(encoding="utf-8"))
    res = pull_card(docs, cards, a.per_page)
    res["book"] = a.book
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    msg = f"册{a.book}: {res['pages_seen']}/{res['n_pages']} 页已翻，ok {len(res['ok'])}，切分有问题 {len(res['bad'])}，其它 {len(res['other'])} → {a.out}"
    if res["unfinished_pages"]:
        msg += f"\n⚠ 第 {[p + 1 for p in res['unfinished_pages']]} 页没有任何点击也没有「完成」记录：别当全对；请用户翻到页底按「下一页／完成」再读（最后一页必须按完成）"
    print(msg)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="guji-manager review-pages char", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sheet"); p.add_argument("ws"); p.add_argument("book"); p.add_argument("out")
    p.add_argument("--grid", type=int, default=30); p.add_argument("--per-char", type=int, default=3, help="每字取几个代表格（缺省 3）")
    p.add_argument("--cov-min", type=float, default=0.90, help="cov 下限（缺省 .90；0＝不限）")
    p.add_argument("--cov-max", type=float, default=0.95, help="cov 上限（缺省 .95；0＝不限）")
    p.add_argument("--col-len", type=int, default=0, help="每列字数；给了才去列尾格（0＝只去列首）")
    p.add_argument("--with-jiazhu", action="store_true", help="含双行小注格（缺省不含）")
    p.add_argument("--unadmitted", action="store_true", help="只出还没放行、但整理本有对应字的格（第二轮）")
    p = sub.add_parser("pull"); p.add_argument("rows"); p.add_argument("out")
    p = sub.add_parser("pull-card", help="char_card 难认字页：后台文档（db_list 导出）＋ .cards.json → result.json（含未完成页提示）")
    p.add_argument("dump"); p.add_argument("--cards", required=True, help="build 同名的 <out>.cards.json"); p.add_argument("--book", required=True, help="册号（如 45，不是书 ID）")
    p.add_argument("--per-page", type=int, default=24); p.add_argument("--out", required=True)
    p = sub.add_parser("ingest"); p.add_argument("result"); p.add_argument("--batch", default="char-review-grid")
    p.add_argument("--reviewer", help="审查人账号（写 payload.by；必填）")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--level", choices=["human", "ai"], default="human", help="ai＝AI 按 1 倍图＋上下文预判（--reviewer 写 AI 名，如 claude-KX）；12-04 规矩：人标页前先 AI 预判")
    p.add_argument("--allow-no-box", action="store_true", help="本机产物里找不到格框也照写（不推荐：重切后判 unanchored）")
    p.add_argument("--human-ref", default=None, help="人裁凭据：用户原话消息号 cmsg_…、Jira 票 GUJI-n 或原始点选事件号 evt_…（逗号分隔可多个）；"
                   "写进每条人裁的 payload.human_ref → text_decision 行 extra.human_ref。level=human 不带会提示缺凭据")
    a = ap.parse_args(argv)
    {"sheet": cmd_sheet, "pull": cmd_pull, "pull-card": cmd_pull_card, "ingest": cmd_ingest}[a.cmd](a)
