"""书文对主包检查（GM2，12-23；CV4 口径 A／B／C ＋ CV2 口径 D；总管令放收尾检查、整页真字闸旁边，先只报）。

后汉书 30 册 8 页等「书文缺整列／每列缺首字」说明入库那一步没有校验书文是否跟得上包。本检查按页对一遍：
  取包 char_decide 里放行且有字的格，经身份账（该页最新一行 map，id→u）取 u，到书文 ``<册>.char.json`` 里找。
  A  放行格的 u 在书文里找不到，一页 ≥10 报（书文缺格；整列漏、列整体错一位都是这类）；
  B  书文有字的列数 < 包里有字的列数，**要和 A 同时成立**才报（卷末短页、題名页书文本来就少列）；
  C  同 u 字不符 ≥10 格且 ≥ 该页放行格的 10%（123 页这类列数相同、每列错一字只有它报得出；人裁改字让页上有少量字不符，干净页最高 9 格／6%）；
  E  （12-24 加，只列明细、不计入命中）放行格的 u 在书文里找不到的**单格**，一页不到 10 格也列（列首缺字 15 处都是 1 格，A 报不出）；账无号／书文无此 u 分开写，退役号（书文 u_retired）不列；
  E2 同上，但包里读出了字、未放行（待审格）：书文该留 □ 格，连格都没有的也列（全唐文 106:78「如」「故」这类）；
  E3 同上，但包里没读出字（char 空）、账里有号：漏认的真字（106:78「如」「故」「三」等列尾）；整册 106 只 8 格、全在 78 页；
  D  包里有列判为非正文、0 格（``ok:false``、拒因 non_body_column、且不是版心／banxin，汉书 12 册 6 页，后汉书 30:106），主包自己就少列，A／B 抓不到，单独报；
     版心列判非正文是对的，页级未过 L1 的整页也不算（那是别的闸管的）。
页命中＝A∧B、C、D 任一成立；输出里写明命中口径。**命中页对图看一眼再动**。

只读：包走 ``packs.fetch_products(steps=['char_decide'])`` 缓存到本机（缺省 /tmp/gm3_cache/prod/<ws>/），账用 ``guji db pull --only`` 拉到临时目录，
书文走 raw.githubusercontent.com；按册分段、册与册之间错峰（缺省 3 秒），不压中心库。

输出 TVQ jsonl：``BOOK.<ws>.<册>.PACKBT.PAGES_FLAGGED``（命中页数，detail 按口径列页号）、``PACKBT.PAGES_A``／``_C``／``_D``；明细 tsv 每命中页一行。
用法：
  python -m guji_manager.ops.pack_vs_booktext --ws 988g25ri0x --vols 28 29 30 --out /tmp/packbt
需要本机装 open-guji-cv（有 ``guji`` 命令）和令牌环境（GUJI_DATA_TOKEN）。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import tempfile
import time
from pathlib import Path

SRC = "pack_vs_booktext@v1"
A_MIN = 10
C_MIN = 10
C_FRAC = 0.10


def _non_body_gap(c: dict) -> bool:
    """0 格且因 non_body_column 被拒，但**不是**版心（书口、banxin）、也不是整页未过 L1：版心判非正文是对的，不报。"""
    e = str(c.get("error") or "")
    return c.get("ok") is False and "non_body_column" in e and "版心" not in e and "banxin" not in e


from ..pair_clf_gate import unaccepted as unaccepted_pair_clf


def _stack_aligned(cols: list[dict], id2u: dict, u2cell: dict, retired) -> dict:
    """圈内数字等叠格：包里一整格 N、账／书文拆成 N.1、N.2（或反过来）时，包的格号 N 按子格对上
    （子格里有没落书文的就取那一个，让它照常报；都在就取第一个）。康熙 03 十一～十九的圈码 13 格曾因此全误报（KX 12-24 核）。"""
    out = dict(id2u)
    stk: dict[str, list] = {}
    for k, v in id2u.items():
        base, dot, sub = k.rpartition(".")
        if dot and sub.isdigit():
            stk.setdefault(base, []).append(v)
    for c in cols:
        for x in c.get("chars") or []:
            i = x["id"]
            if i in out:
                continue
            if i in stk:
                gone = [u for u in stk[i] if u not in u2cell and u not in retired]
                out[i] = gone[0] if gone else stk[i][0]
            else:
                base, dot, sub = i.rpartition(".")
                if dot and sub.isdigit() and base in id2u:
                    out[i] = id2u[base]
    return out


E3_BENIGN = frozenset({"blank_ink", "excluded"})      # lane_seal（印章区放行空字）不排：多数真空，但盖在字上的会漏（全唐文 106:78 八格实有字），单列「E3印章」


def page_report(cols: list[dict], id2u: dict, u2cell: dict, book_cols: int, retired=frozenset(),
                book: str | None = None) -> dict:
    """一页的对包结果。cols＝包 char_decide['columns']；id2u＝账该页最新行的 map（包格 id→u）；
    u2cell＝书文全册 {u: 字}；book_cols＝书文该页有字的列数；book＝工作区 id（传给 `pair_clf_gate.unaccepted`）。"""
    id2u = _stack_aligned(cols, id2u, u2cell, retired)
    n = miss = diff = 0
    pack_cols = 0
    bad_cols = []
    e_cells = []
    e2_cells = []
    e3_cells = []
    for c in cols:
        got = 0
        for x in c.get("chars") or []:
            ch = x.get("char")
            if not ch and not (set(x.get("doubts") or ()) & E3_BENIGN):   # 印章区放行空字／空墨／排除名单＝设计上的空格，书文不留（殿本 206、全唐文 1,213 格抽 20 看图全是印章或列末空）
                u3 = id2u.get(x["id"])
                if u3 is not None and u3 not in u2cell and u3 not in retired:   # E3：包有格、账有号、没读出字，书文连格都没有（漏认，全唐文 106:78 列尾 8 格）
                    e3_cells.append({"id": x["id"], "u": u3, "char": "", "why": "印章区放行空字，书文无此u" if "lane_seal" in (x.get("doubts") or ()) else "包未读出字，书文无此u"})
            if ch and not x.get("admit"):
                u0 = id2u.get(x["id"])
                if (u0 is None or u0 not in u2cell) and (u0 is None or u0 not in retired):    # E2：包里读出字但未放行，书文也没留 □ 格
                    e2_cells.append({"id": x["id"], "u": u0, "char": ch, "why": "账无号" if u0 is None else "书文无此u"})
            if not ch or not x.get("admit"):
                continue
            if unaccepted_pair_clf(x, book):       # 分类器放行、用户未验收：按待审，书文不该有（CV4 12-24 pair_clf）
                continue
            got += 1
            n += 1
            u = id2u.get(x["id"])
            if u is None or u not in u2cell:
                miss += 1
                if u is None or u not in retired:      # E：单格明细（12-24；一页不到 10 格也列），退役号不算
                    e_cells.append({"id": x["id"], "u": u, "char": ch, "why": "账无号" if u is None else "书文无此u"})
            elif u2cell[u] != ch:
                diff += 1
        if got:
            pack_cols += 1
        elif _non_body_gap(c):
            bad_cols.append(c.get("col"))
    a = miss >= A_MIN
    b = book_cols < pack_cols
    flags = []
    if a and b:
        flags.append("A+B")
    if diff >= C_MIN and diff >= C_FRAC * n:
        flags.append("C")
    if bad_cols:
        flags.append("D")
    return {"n": n, "A_miss": miss, "C_diff": diff, "pack_cols": pack_cols, "book_cols": book_cols, "D_cols": bad_cols,
            "flags": flags, "A_only": a and not b, "E_cells": e_cells, "E2_cells": e2_cells, "E3_cells": e3_cells}


def check_vol(char: dict, ledger_lines: list[dict], pack_dir: Path, skip_pages: frozenset | set = frozenset()) -> list[dict]:
    """逐页对；返回每页结果（含未命中的页，调用方按 flags 筛）。"""
    u2cell = {x["u"]: x["c"] for p in char["pages"] for c in p["columns"] for x in c["cells"] if "u" in x}
    bt_cols = {int(p["page"]): sum(1 for c in p["columns"] if any((x.get("c") or "") not in ("", "□") for x in c["cells"])) for p in char["pages"]}
    from ..uid.ledger import is_view
    last: dict[int, dict] = {}
    for d in ledger_lines:
        if d.get("page") is not None and not is_view(d):     # alt-view 备选切法行不算（它的 map 只有部分格，会把整页多报成账无号）
            last[int(d["page"])] = d
    retired = {int(u) for u in (char.get("u_retired") or []) if str(u).lstrip("-").isdigit()}
    out = []
    # 旧管线包（殿本、史記一部分册）没有 char_decide，字在 seed_admit（同样的 columns／chars／admit 形状）；两个都没有＝0 页＝调用方印「未核」
    src, key = ("char_decide", "char_decide") if (pack_dir / "char_decide").exists() else ("seed_admit", "seed_admit")
    for f in sorted((pack_dir / src).glob("p*.json")):
        pg = int(f.stem[1:])
        if pg in skip_pages:          # 册配置 text_skip_pages（重复半叶等，按设计不出正文）：书文没有这几页是对的，不报
            continue
        cols = json.loads(f.read_text(encoding="utf-8"))[key]["columns"]
        r = page_report(cols, (last.get(pg) or {}).get("map") or {}, u2cell, bt_cols.get(pg, 0), retired)
        r["page"] = pg
        out.append(r)
    return out


_IN_USE: set = set()


def ensure_pack(ws: str, vol: str, root: Path) -> Path:
    from .. import cli_source
    from ..datastore import packs
    d = root / vol
    if not (d / "char_decide").exists() and not (d / "seed_admit").exists():
        from .. import gm3_cache
        if not gm3_cache.room(root.parent.parent if root.parent.name == "prod" else root, keep={root / v for v in _IN_USE}, need_gb=0.5):
            raise SystemExit("磁盘剩余太少，不拉包（见上面 [gm3_cache] 提示）")
        _IN_USE.add(vol)
        os.environ.setdefault("GUJI_WORKSPACE", str(_tmp_ws(ws)))
        packs.fetch_products(vol, root, src=cli_source._src(), steps=["char_decide", "seed_admit"])
    return d


def _tmp_ws(ws: str) -> Path:
    d = Path(tempfile.gettempdir()) / f"packbt_ws_{ws}"
    d.mkdir(exist_ok=True)
    (d / "workspace.yaml").write_text(f"id: {ws}\n", encoding="utf-8")
    (d / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
    return d


def tvq(ws: str, vol: str, pages: list[dict], ts: str, branch: str) -> list[dict]:
    def one(name, sel):
        ps = [p["page"] for p in pages if sel(p)]
        return {"ts": ts, "tag": f"BOOK.{ws}.{vol}.PACKBT.{name}", "value": len(ps), "unit": "pages", "window": "all", "quality": "GOOD",
                "src": SRC, "detail": {"branch": branch, "pages": ps[:80]}}
    return [one("PAGES_FLAGGED", lambda p: bool(p["flags"])), one("PAGES_A", lambda p: "A+B" in p["flags"]),
            one("PAGES_C", lambda p: "C" in p["flags"]), one("PAGES_D", lambda p: "D" in p["flags"]),
            {"ts": ts, "tag": f"BOOK.{ws}.{vol}.PACKBT.CELLS_E", "value": sum(len(p.get("E_cells") or []) for p in pages), "unit": "cells",
             "window": "all", "quality": "GOOD", "src": SRC,
             "detail": {"branch": branch, "cells": [f"{p['page']}:{e['id']}" for p in pages for e in p.get("E_cells") or []][:80]}}]


def _skip_pages(vol: str, manual: list[str]) -> set[int]:
    out: set[int] = set()
    for t in manual:
        v, _, rng = t.partition(":")
        if v.lstrip("0") != str(vol).lstrip("0") or not rng:
            continue
        for part in rng.split(","):
            lo, _, hi = part.partition("-")
            out.update(range(int(lo), int(hi or lo) + 1))
    try:
        from ..text_skip import skip_pages
        out |= set(skip_pages(vol))
    except (Exception, SystemExit):  # noqa: BLE001  取不到册配置就只认手给的
        pass
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ws", required=True)
    ap.add_argument("--vols", nargs="+", required=True)
    ap.add_argument("--branch", default="dev")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jsonl", default=None)
    ap.add_argument("--pack-root", default=None, help="包缓存根（缺省 /tmp/gm3_cache/prod/<ws>）")
    ap.add_argument("--sleep", type=float, default=3.0)
    ap.add_argument("--skip", nargs="*", default=[], help="册:页范围，按设计不出正文的页（如 058:76-99 059:86-87），另自动取册配置 text_skip_pages（取得到时）")
    ap.add_argument("--work", default=None)
    a = ap.parse_args(argv)
    from ..uid.ledger import Ledger
    from . import uid_book_diff as UBD
    work = Path(a.work or tempfile.mkdtemp(prefix="packbt_"))
    proot = Path(a.pack_root or f"/tmp/gm3_cache/prod/{a.ws}")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    recs = []
    for i, vol in enumerate(a.vols):
        if i:
            time.sleep(a.sleep)
        try:
            led_root = UBD.pull_ledger(a.ws, vol, work)
            led = Ledger.load(vol, led_root / "feedback" / "uid")
            char = UBD.fetch_char(a.ws, vol, a.branch)
            if char is None:
                print(f"{vol}：book-text {a.branch} 没有这册，跳过", file=sys.stderr)
                continue
            skip = _skip_pages(vol, a.skip)
            pages = check_vol(char, led.lines, ensure_pack(a.ws, vol, proot), skip)
            if skip:
                print(f"{vol}：按设计不出正文的 {len(skip)} 页不核（text_skip_pages／--skip）")
        except Exception as e:  # noqa: BLE001
            print(f"{vol}：读不到（{type(e).__name__}：{e}）→ MISSING，不写 0", file=sys.stderr)
            recs.append({"ts": ts, "tag": f"BOOK.{a.ws}.{vol}.PACKBT.PAGES_FLAGGED", "value": None, "unit": "pages", "window": "all",
                         "quality": "MISSING", "src": SRC, "detail": {"err": type(e).__name__}})
            continue
        recs += tvq(a.ws, vol, pages, ts, a.branch)
        with open(out / f"{a.ws}-{vol}-{a.branch}-packbt.tsv", "w", encoding="utf-8") as f:
            f.write("页\t命中口径\t放行格\tA书文无此u\tC同u字不符\t包有字列\t书文有字列\tD非正文0格列\n")
            for p in pages:
                if p["flags"]:
                    f.write(f"{p['page']}\t{'+'.join(p['flags'])}\t{p['n']}\t{p['A_miss']}\t{p['C_diff']}\t{p['pack_cols']}\t{p['book_cols']}\t{p['D_cols']}\n")
        ecs = [(p["page"], e) for p in pages for e in p.get("E_cells") or []]
        n23 = sum(len(p.get("E2_cells") or []) + len(p.get("E3_cells") or []) for p in pages)
        with open(out / f"{a.ws}-{vol}-{a.branch}-packbt-E.tsv", "w", encoding="utf-8") as f:
            f.write("页\t格号\tu\t包里的字\t原因\t类\n")
            for pg, e in ecs:
                f.write(f"{pg}\t{e['id']}\t{e['u'] if e['u'] is not None else ''}\t{e['char']}\t{e['why']}\tE放行\n")
            for p in pages:
                for e in p.get("E2_cells") or []:
                    f.write(f"{p['page']}\t{e['id']}\t{e['u'] if e['u'] is not None else ''}\t{e['char']}\t{e['why']}\tE2未放行\n")
                for e in p.get("E3_cells") or []:
                    f.write(f"{p['page']}\t{e['id']}\t{e['u']}\t\t{e['why']}\t{'E3印章' if e['why'].startswith('印章') else 'E3无字'}\n")
        print(f"{vol}：E 单格 {len(ecs)}（账无号 {sum(1 for _, e in ecs if e['u'] is None)}），E2／E3 {n23}")
        if not pages:
            print(f"{vol}：未核（主包没有页，不是 0）")
        print(f"{vol}：{len(pages)} 页，命中 {sum(1 for p in pages if p['flags'])}：{[(p['page'], '+'.join(p['flags'])) for p in pages if p['flags']][:40]}")
    with open(out / f"{a.ws}-{a.branch}-packbt-metrics.jsonl", "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    if a.jsonl:
        with open(a.jsonl, "a", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
