"""每日 AI 放行漏落检查（GM2，12-24 用户同意每天早 8:41 洛杉矶跑）：只读，只报不落。

漏落＝AI 决定行（confirm）所在格的书文现在是空位（□／无字），而且该决定行的批已登进「已复核批」。按现行规矩剔掉：
停落名单（页、u）、暂缓册、暂不落批／已撤放行（compare 的 revoked／held_batch／pos_mismatch）、书文已有别的字（不改书文已有字，diff_*）、
批没登已复核批的（AI 只看图放行等，不能落）。有漏才有输出；没有漏就只打「无漏」一行。
用法：python -m guji_manager.ops.ai_gap_daily [--books ws…] [--out 目录]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
from pathlib import Path

DEFAULT_BOOKS = ["99k3i35yww", "988g3f0wsu", "96mid1ogzk", "995ejelvk0", "988mhdsvsz", "988g25ri0x", "988g89tszv", "988g44mdch", "98y6h42f41", "98y4ks162q"]
_ST = Path(__file__).resolve().parents[2] / "tools" / "dianjiao" / "ai_hold"


def _stop(ws):
    u, p = set(), set()
    for name, dst, key in (("停落名单-u.tsv", u, "u"), ("停落名单-页.tsv", p, "页")):
        f = _ST / name
        if not f.exists():
            continue
        for r in csv.DictReader(open(f, encoding="utf-8"), delimiter="\t"):
            if r.get("ws") == ws:
                dst.add((str(r["册"]).lstrip("0"), r[key]))
    return u, p


def run(books, out_dir=None):
    from ..ai_hold import held_vols, is_reviewed
    from ..decision_ai_gap import compare
    rows, per = [], {}
    for b in books:
        r = compare(b)
        ws = r["ws"]
        stu, stp = _stop(ws)
        hv = held_vols(ws)
        n = 0
        for v, o in r["vols"].items():
            if v in hv:
                continue
            for g in o["gaps"]:
                if not g["why"].startswith("blank_") or g["why"].endswith(("revoked", "held_batch", "pos_mismatch")):
                    continue
                if not is_reviewed(ws, g["batch"]):
                    continue
                page = str(g["cell_key"]).split(":")[1] if str(g["cell_key"]).count(":") >= 3 else ""
                vv = str(v).lstrip("0")
                if (vv, str(g["u"])) in stu or (vv, page) in stp:
                    continue
                rows.append([ws, v, g["cell_key"], g["u"], g["canon"], g["text"], g["batch"], g["why"], g["ts"]])
                n += 1
        per[ws] = n
    return rows, per


def parity_diffs(books) -> list[tuple]:
    """停落旧名单与账校准登记表对不上的项（12-28 起每日一并查：撤停／加停只改一处不生效，land_stop 取并集）。
    → [(ws, 方向, 粒度, 册, 键)]，只含 ``books``（ws）里的；读不出登记表也算一项。方向：只在登记表＝旧名单撤了、登记表还停；只在旧名单＝反过来。"""
    from .. import account_registry as R
    try:
        p = R.parity()
    except Exception as e:  # noqa: BLE001
        return [("*", f"登记表读不出（{type(e).__name__}）", "", "", "")]
    out = []
    for k, d, g in (("页_只在新", "只在登记表", "页"), ("页_只在旧", "只在旧名单", "页"), ("u_只在新", "只在登记表", "u"), ("u_只在旧", "只在旧名单", "u")):
        out += [(ws, d, g, vol, key) for ws, vol, key in p[k] if ws in books]
    return sorted(out)


def _book_text_cells(ws, vol):
    """现行书文（book-text origin/dev）里这册的 {格号: u}；读不到＝None。仓路径取 GUJI_BOOK_TEXT。"""
    import json
    import os
    import subprocess
    root = os.environ.get("GUJI_BOOK_TEXT")
    if not root:
        return None
    for nm in dict.fromkeys([str(vol).zfill(2), str(vol).zfill(3), str(vol), str(vol).lstrip("0")]):
        r = subprocess.run(["git", "-C", root, "show", f"origin/dev:Book/{ws[-3]}/{ws[-2]}/{ws[-1]}/{ws}/default/{nm}.char.json"], capture_output=True)
        if r.returncode == 0:
            d = json.loads(r.stdout)
            return {x["a"]: x.get("u") for p in d["pages"] for c in p["columns"] for x in c["cells"]}
    return None


def stale_no_land(books, cells_of=None) -> list[tuple]:
    """AI不落格.tsv 里格号、u 都对不上现行书文的行（只含 ``books``）。没设 GUJI_BOOK_TEXT 读不到书文时返回空（不报）。"""
    from ..ai_hold import ai_no_land_stale
    return sorted(r for r in ai_no_land_stale(cells_of or _book_text_cells) if r[0] in books)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--books", nargs="+", default=DEFAULT_BOOKS)
    ap.add_argument("--out", default=None, help="有漏时把清单 tsv 写到这个目录")
    a = ap.parse_args(argv)
    from ..datastore import archived
    a.books = archived.keep_live(a.books)
    rows, per = run(a.books)
    diffs = parity_diffs(set(a.books))
    if diffs:
        print(f"{dt.date.today()} 停落名单与登记表对不上 {len(diffs)} 项（各书线自己撤停／加停要用 account_release／account_hold 一次改两处；现状用 python -m guji_manager.account_registry --parity 看）：")
        for d in diffs[:30]:
            print("  ", *d)
    stale = stale_no_land(set(a.books))
    if stale:
        print(f"{dt.date.today()} AI不落格.tsv 有 {len(stale)} 行格号和 u 都对不上现行书文（已挡不住任何格；补 u 或撤行）：")
        for d in stale[:30]:
            print("  ", *d)
        diffs = diffs + stale
    if not rows:
        if not diffs:
            print(f"{dt.date.today()} 无漏（查了 {len(a.books)} 本）")
        return 1 if diffs else 0
    print(f"{dt.date.today()} 有漏 {len(rows)} 格：" + "，".join(f"{w} {n}" for w, n in per.items() if n))
    if a.out:
        d = Path(a.out)
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"漏落-{dt.date.today()}.tsv"
        with open(f, "w", encoding="utf-8") as fh:
            fh.write("ws\t册\t格\tu\tAI字\t书文现字\t批\t类别\t行时间\n")
            for r in rows:
                fh.write("\t".join(map(str, r)) + "\n")
        print("清单", f)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
