"""无依据 AI 事件到期后会新挂多少格：干跑（只读，不写任何东西）。GM3 12-25（ZM／协调者问：现字有整理本同字、机器首选同字的，能不能程序核到就算有依据）。

对一本书（ws＝中心库书 id，如 96mid1ogzk；-w 是本机工作区目录，须有 products/<册> 的现行 main 包），取中心库 level=ai 的 confirm 事件，
各 u 取最新一条；没有合法 basis_class、该 u 没有人裁／读者票的，就是「到期后没依据」的格。再逐格核包（ai_hold.pack_ref_char／pack_machine_char，
与落字闸同一读法，包必须是中心 main 原样）分四类：
  可补整理本同字   整理本字＝AI 字，且 AI 字与现字／整理本／机器首选里任何不同的字都不是登记的同义异体 → 交 guji basis-supplement 批量补（清单写到 --out）
  可补机器首选同字 机器首选＝AI 字，同上
  同义异体         AI 字和现字（或整理本、机器首选）里不同的那个是登记的同义异体对：这两类依据不适用，只按字形判，才会真挂待审
  没有任何依据     包读到了，整理本字、机器首选都不是 AI 字，也不是同义异体
  缺包核不了       读不到现行包（先不挂，要补依据先取包）
用法：python -m tools.dianjiao.auto_basis_dryrun <ws> -w <工作区目录> [--out 清单.tsv]"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import sys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ws")
    ap.add_argument("-w", "--workspace", default=None)
    ap.add_argument("--out", default=None, help="可补依据的格写成 guji basis-supplement 的输入清单（TSV）")
    a = ap.parse_args(argv)
    if a.workspace:
        os.environ["GUJI_WORKSPACE"] = a.workspace
    from guji_manager import ai_hold as H
    from guji_manager.basis_class import valid_class
    from guji_manager.decisions_client import DecisionsClient
    from guji_manager.launch.v01 import _row_basis_class, human_ruled_u
    dc = DecisionsClient()
    ai = dc._ws_level_rows(a.ws, "ai")
    hum = dc._ws_level_rows(a.ws, "human") + dc._ws_level_rows(a.ws, "reader")
    by_book: dict[str, list] = collections.defaultdict(list)
    for r in ai:
        by_book[str(r.get("book"))].append(r)
    hb: dict[str, set] = collections.defaultdict(set)
    for r in hum:
        hb[str(r.get("book"))] |= human_ruled_u([r])
    from guji_manager.launch.v01 import latest_ai_confirms
    tot = collections.Counter()
    per: dict[str, collections.Counter] = {}
    lst = []
    for book, rows in sorted(by_book.items()):
        c = per[book] = collections.Counter()
        with H.pack_session():
            for u, r in sorted(latest_ai_confirms(rows).items()):
                if u in hb[book] or valid_class(_row_basis_class(r)):
                    continue
                new, key = r["value"], r.get("cell_key")
                ref, mach = H.pack_ref_char(a.ws, book, key, u), H.pack_machine_char(a.ws, book, key, u)
                if ref is None and mach is None:
                    c["缺包核不了"] += 1
                    continue
                cands = H.pack_candidates(a.ws, book, key, u)
                got = H._cur_addr(a.ws, book, u)
                cur = None
                try:
                    from guji_manager.cell_at import Vol, book_id
                    cur = Vol(book_id(a.ws), str(book)).by_u.get(int(u), (None, None))[1]
                except Exception:  # noqa: BLE001
                    pass
                cls = "整理本同字" if ref == new else ("机器首选同字" if mach == new else None)
                if cls is None:
                    others = {x for x in (ref, mach) if x and x != new}
                    c["同义异体（整理本/机器首选里有登记异体，同字依据不适用）" if any(H.registered_variant(new, x) for x in others) else "没有任何依据"] += 1
                    continue
                vd = H.backing_verdict(cls, new, cur, ref, mach, cands)
                if vd["ok"] and vd["landed_only"]:
                    c["只保留不新放（已落＝AI字＝机器首选）"] += 1
                elif vd["ok"]:
                    c["可补" + cls] += 1
                    lst.append((a.ws, book, u, new, cls))
                else:
                    loose = H.backing_verdict(cls, new, cur, ref, mach, [], variant=lambda *_: False, tongjia_chars=frozenset(), tongjia_pair=lambda *_: False)
                    c["②多出来的不收（候选前4/现字/整理本里有异体或通假伴字，或通假表字）"] += 1 if loose["ok"] else 0
                    c["同义异体／通假伴字不收（本来就不收）"] += 0 if loose["ok"] else 1
        tot += c
    keys = sorted({k for c in per.values() for k in c})
    print("册\t" + "\t".join(keys))
    for b, c in per.items():
        print(b + "\t" + "\t".join(str(c[k]) for k in keys))
    print("合计\t" + "\t".join(str(tot[k]) for k in keys))
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t")
            w.writerow(["书", "册", "u", "AI字", "basis_class", "说明", "出处"])
            for ws, book, u, new, bc in lst:
                w.writerow([ws, book, u, new, bc, f"现行包里{'整理本字' if bc == '整理本同字' else '机器首选'}＝AI 字「{new}」（程序按包核到）", "tools/dianjiao/auto_basis_dryrun.py 按现行包核（GM3 12-25）"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
