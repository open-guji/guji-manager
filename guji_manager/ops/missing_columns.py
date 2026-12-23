"""书文缺整列检查·参校本口径 E（GM1 写、GM2 审口径；12-23；先只报警，不拦截）。

与同目录两套并列的口径合成一套「缺列检查」：
  A–D  pack_vs_booktext：包 char_decide 放行格 对 书文（按页）；
  墨带 col_ink_check：页图字墨竖带 对 cord 框；
  E    本模块：书文整册连成字串 对 整书参校本（``<ws>/corpus/*_wyg_daizhige.txt``），参校多出 ≥12 字、书文同处没有的记一处；
  （第五条，书文 cord 图 sha 不等于现页表，在 ai-team domain/GM/GM2/补整列-图sha口径-1223/。）
E 的特点：不需要包、不需要页图，只要书文 char.json 和参校本，整册一次算完；定位只到「前后两格所在页列」（缺在 prev 与 next 之间）。
没有参校本、或锚点 <5 的册报 quality=MISSING（value null，**未查，不能当通过**）。
误报来源（人看图归因，机器只给位置）：参校本异文、书衣／目录／题署页项目口径不出字、缺页、卷次划分不同。
实测（三国志 18 册、后汉书 32 册，GM1 12-23）：真缺比例 三国志 23/24、后汉书 16/20（抽样看图）；金标 22 页（GM2 样本）命中 21。

输出 TVQ：``BOOK.<ws>.<册>.MISSCOL.GAPS`` ／ ``MISSCOL.CHARS``（dry_run，quality GOOD／UNCERTAIN／MISSING）；--detail 写每处位置 json。
用法：
  python -m guji_manager.ops.missing_columns --bt <book-text 根> --data ~/.guji-data/main --out x.jsonl --detail x.json 988g25ri0x:30 988g44mdch:13
"""
from __future__ import annotations

import argparse
import bisect
import datetime
import difflib
import glob
import json
import re
import sys

SRC = "missing_columns@v1"

KEEP = re.compile(r'[\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003ffff\U000f0000-\U000fffff□○]')
MIN_DEFICIT = 12

def load_ref(data, ws):
    fs = sorted(glob.glob(f'{data}/{ws}/corpus/*_wyg_daizhige.txt'))
    if not fs: return None
    t = []
    for l in open(fs[0], encoding='utf-8'):
        if not l.startswith('#'): t += KEEP.findall(l)
    return ''.join(t)

def load_book(path):
    d = json.load(open(path, encoding='utf-8')); s = []; where = []
    for p in d['pages']:
        for c in p['columns']:
            for x in c['cells']:
                for k in (x.get('c') or ''):
                    s.append(k); where.append((p['page'], c['col']))
    return ''.join(s), where, d.get('version')

def anchors(s, R):
    pos = []
    for i in range(0, len(s) - 10, 40):
        g = s[i:i + 10]
        if '□' in g: continue
        j = R.find(g)
        if j >= 0 and R.find(g, j + 1) < 0: pos.append((i, j))
    return pos

def scan_vol(s, where, R):
    """返回 (gaps, 锚点数)；锚点<5 → None。"""
    A = anchors(s, R)
    if len(A) < 5: return None, len(A)
    tails = []; ti = []; prev = [-1] * len(A)
    for k, (i, j) in enumerate(A):
        m = bisect.bisect_left(tails, j)
        if m == len(tails): tails.append(j); ti.append(k)
        else: tails[m] = j; ti[m] = k
        prev[k] = ti[m - 1] if m else -1
    k = ti[-1]; C = []
    while k >= 0: C.append(A[k]); k = prev[k]
    C = C[::-1]
    pts = [(0, max(0, C[0][1] - C[0][0]))] + C + [(len(s), min(len(R), C[-1][1] + len(s) - C[-1][0]))]
    ops = []
    for (i0, j0), (i1, j1) in zip(pts, pts[1:]):
        if i1 <= i0 or j1 < j0 or (j1 - j0) > 20000: continue
        sm = difflib.SequenceMatcher(None, s[i0:i1], R[j0:j1], autojunk=False)
        for t, a1, a2, b1, b2 in sm.get_opcodes():
            ops.append((t, i0 + a1, i0 + a2, j0 + b1, j0 + b2))
    G = []
    for t, a1, a2, b1, b2 in ops:
        if t == 'equal' and a2 - a1 >= 3: continue
        if G and a1 - G[-1][1] <= 3 and b1 - G[-1][3] <= 3: G[-1] = [G[-1][0], a2, G[-1][2], b2]
        else: G.append([a1, a2, b1, b2])
    gaps = []
    for a1, a2, b1, b2 in G:
        d = (b2 - b1) - (a2 - a1)
        if d >= MIN_DEFICIT and a1 > 0 and a2 < len(s):
            gaps.append(dict(prev=where[a1 - 1], next=where[min(a2, len(s) - 1)], deficit=d, ref=R[b1:b2][:120], before=s[max(0, a1 - 12):a1], after=s[a2:a2 + 12]))
    return gaps, len(A)


def check_vol(ws: str, vol: str, bt: str, data: str, refs: dict, ts: str):
    """一册：返回 (TVQ 行, 明细)。"""
    vol = vol.zfill(2)
    if ws not in refs:
        refs[ws] = load_ref(data, ws)
    R = refs[ws]
    fs = glob.glob(f"{bt}/Book/*/*/*/{ws}/default/{vol}.char.json")
    base = f"BOOK.{ws}.{vol}.MISSCOL"
    rows, det = [], []

    def row(m, v, n, q, d):
        return dict(ts=ts, tag=f"{base}.{m}", value=v, n=n, window="latest", unit="count", quality=q, src=SRC, dry_run=True, detail=d)

    if R is None or not fs:
        why = "无参校本" if R is None else "无书文 char.json"
        return [row(m, None, None, "MISSING", {"why": why}) for m in ("GAPS", "CHARS")], det
    s, where, ver = load_book(fs[0])
    gaps, na = scan_vol(s, where, R)
    if gaps is None:
        return [row(m, None, len(s), "MISSING", {"why": f"锚点不足 {na}"}) for m in ("GAPS", "CHARS")], det
    q = "GOOD" if len(s) >= 20 else "UNCERTAIN"
    rows = [row("GAPS", len(gaps), len(s), q, {"book_text_version": ver, "min_deficit": MIN_DEFICIT}),
            row("CHARS", sum(g["deficit"] for g in gaps), len(s), q, {"book_text_version": ver})]
    det = [dict(ws=ws, vol=vol, **g) for g in gaps]
    return rows, det


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bt", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--out")
    ap.add_argument("--detail")
    ap.add_argument("specs", nargs="+", help="<ws>:<册>")
    a = ap.parse_args(argv)
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows, det, refs = [], [], {}
    for sp in a.specs:
        ws, vol = sp.split(":")
        r, d = check_vol(ws, vol, a.bt, a.data, refs, ts)
        rows += r
        det += d
        print(ws, vol, r[0]["value"], r[0]["quality"], flush=True)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    if a.detail:
        with open(a.detail, "w", encoding="utf-8") as f:
            json.dump(det, f, ensure_ascii=False, indent=0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
