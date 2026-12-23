"""书文整列漏字检查（GM2，12-23；总管令：整列漏掉说明入库前缺一道检查，要一个对所有书生效的办法）。

做法：只看页图和书文，不看账。把页图上「有字墨、但不在书文任何格框里」的竖带找出来——字墨的竖带宽度够一列字、墨占比够高、
又没被该页 cord.json 里任何格框盖住（盖住的横向比例 <40%），就是「图上有一列字、书文里没有这一列的格」。
账和包也漏了的整列（汉书 12 册 6、12、14、30、38、46 页）账对账查不出来，这个能查出来。

排除：版框、栏线（先用长竖线的形态学开运算去掉）；页边版心条（紧贴页边、墨占比 <0.15）；稀疏页（题名页、卷末页，墨占比 <0.12）。
**每个命中页都要对图看一眼**：版心里字大的、表页的大块空白旁的字块都可能误报。试过的误报率：后汉书 31 册、史記 03、康熙 03 各 0 页（命中 0／210、0／231、0／…）。

只读：页图走 blob.open-guji.com（按页表里的 sha），书文 cord.json 走 raw.githubusercontent.com；按册分段、页与页之间不并发。
输出 TVQ jsonl：tag ``BOOK.<ws>.<册>.COLINK.MISSING_COL_PAGES``（命中页数，detail 列页号与竖带位置）；明细 tsv 每命中页一行。

用法：
  python -m guji_manager.ops.col_ink_check --ws 988g89tszv --vols 12 --out /tmp/colink
  python -m guji_manager.ops.col_ink_check --ws 988g25ri0x --all-vols --out /tmp/colink --jsonl metrics/2026-12-23.jsonl
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

SRC = "col_ink_check@v1"
MIN_W_FRAC = 0.025       # 竖带宽度至少占页宽的比例
INK_FLOOR = 0.12         # 竖带内字墨占比下限（稀疏页、版心小字都低于它）
EDGE_INK = 0.15          # 紧贴页边的竖带，墨占比要到这个数才算
UNCOVERED = 0.6          # 竖带里没被格框盖住的横向比例超过它才算


def uncovered_stripes(img_bgr, boxes) -> list[tuple[int, int, float]]:
    """页图上有字墨而书文格框没盖住的竖带 [(x0, x1, 墨占比)]；boxes 为 [[x, y, w, h], …]（页内像素，左上角起）。"""
    import cv2
    import numpy as np
    g = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    H, W = g.shape
    ink = (g < 110).astype(np.uint8)
    lines = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(3, int(H * 0.06)))))
    lines = cv2.dilate(lines, np.ones((1, 7), np.uint8))
    ch = ink & (1 - lines)
    if boxes:
        y0 = max(int(min(b[1] for b in boxes) * 0.6), int(H * 0.03))
        y1 = min(int(min(H, max(b[1] + b[3] for b in boxes) * 1.05)), int(H * 0.97))
    else:
        y0, y1 = int(H * 0.03), int(H * 0.97)
    if y1 - y0 < 10:
        return []
    proj = ch[y0:y1].sum(0) / (y1 - y0)
    cols = np.where(lines.sum(0) > H * 0.5)[0]
    xl, xr = (int(cols.min()), int(cols.max())) if len(cols) >= 2 else (0, W)
    cov = np.zeros(W, bool)
    for x, _y, w, _h in boxes:
        cov[max(0, int(x)):min(W, int(x + w))] = True
    on = np.convolve(proj, np.ones(15) / 15, "same") > 0.03
    out, x = [], xl
    while x < xr:
        if on[x]:
            s = x
            while x < xr and on[x]:
                x += 1
            e = x
            if (e - s) >= W * MIN_W_FRAC and (~cov[s:e]).mean() > UNCOVERED:
                d = float(proj[s:e].mean())
                edge = s > 0.85 * W or e < 0.15 * W
                if s > 0.93 * W or e < 0.05 * W or d < INK_FLOOR or (edge and d < EDGE_INK):
                    continue
                out.append((s, e, round(d, 3)))
        x += 1
    return out


def fetch_cord(ws: str, vol: str, branch: str) -> dict | None:
    from ..online_lists import book_text_dir
    from ..uid import booktext as BT
    d = f"{book_text_dir('', ws).lstrip('/')}/default"
    base = f"https://raw.githubusercontent.com/open-guji/book-text/{branch}"
    for c in BT.chapter_names(vol):
        raw = BT._fetch(f"{d}/{c}.cord.json", base=base, strict=True)
        if raw is not None:
            return json.loads(raw)
    return None


def list_vols(ws: str, branch: str) -> list[str]:
    """book-text 该书 default/index.json 的章表（每册一章）。"""
    from ..online_lists import book_text_dir
    from ..uid import booktext as BT
    d = f"{book_text_dir('', ws).lstrip('/')}/default"
    raw = BT._fetch(f"{d}/index.json", base=f"https://raw.githubusercontent.com/open-guji/book-text/{branch}", strict=True)
    return [str(c.get("file") or c["n"]) for c in json.loads(raw).get("chapters", [])] if raw else []


def check_vol(ws: str, vol: str, branch: str, src, fetch=None, sleep: float = 0.0) -> list[dict]:
    """一册里命中的页：[{page, ncell, stripes}]。fetch(sha)→图字节，缺省走 blob（测试可换）。"""
    import cv2
    import numpy as np
    from ..datastore import sources as S
    cord = fetch_cord(ws, vol, branch)
    if cord is None:
        return []
    table = S.read_table(src, ws, vol, None)
    shas = {int(p["page"]): p["sha256"] for p in table["pages"]}
    get = fetch or (lambda sha: S._http(f"https://blob.open-guji.com/sha256/{sha[:2]}/{sha}.png"))
    res = []
    for p in cord["pages"]:
        pg = int(p["page"])
        boxes = [x["box"] for x in p.get("cells", []) if x.get("box")]
        if not boxes or pg not in shas:
            continue
        im = cv2.imdecode(np.frombuffer(get(shas[pg]), np.uint8), 1)
        st = uncovered_stripes(im, boxes)
        if st:
            res.append({"page": pg, "ncell": len(boxes), "stripes": st})
        if sleep:
            time.sleep(sleep)
    return res


def tvq(ws: str, vol: str, hits: list[dict], ts: str, branch: str) -> dict:
    return {"ts": ts, "tag": f"BOOK.{ws}.{vol}.COLINK.MISSING_COL_PAGES", "value": len(hits), "unit": "pages", "window": "all",
            "quality": "GOOD", "src": SRC,
            "detail": {"branch": branch, "pages": [h["page"] for h in hits][:80], "stripes": {str(h["page"]): h["stripes"] for h in hits[:30]}}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ws", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--vols", nargs="+")
    g.add_argument("--all-vols", action="store_true", help="页表里的所有册（取自 book-text 目录下 default/NN.cord.json）")
    ap.add_argument("--branch", default="dev")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jsonl", default=None)
    ap.add_argument("--sleep", type=float, default=0.2, help="页与页之间的间隔秒数")
    a = ap.parse_args(argv)
    from .. import cli_source
    src = cli_source._src()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    vols = a.vols
    if a.all_vols:
        vols = list_vols(a.ws, a.branch)
        if not vols:
            sys.exit("取不到册表：请用 --vols 给册名")
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    recs = []
    for vol in vols:
        try:
            hits = check_vol(a.ws, vol, a.branch, src, sleep=a.sleep)
        except Exception as e:  # noqa: BLE001
            print(f"{vol}：读不到（{type(e).__name__}：{e}）→ MISSING，不写 0", file=sys.stderr)
            recs.append({"ts": ts, "tag": f"BOOK.{a.ws}.{vol}.COLINK.MISSING_COL_PAGES", "value": None, "unit": "pages", "window": "all",
                         "quality": "MISSING", "src": SRC, "detail": {"err": type(e).__name__}})
            continue
        recs.append(tvq(a.ws, vol, hits, ts, a.branch))
        with open(out / f"{a.ws}-{vol}-{a.branch}-colink.tsv", "w", encoding="utf-8") as f:
            f.write("页\t格数\t竖带x0\tx1\t墨占比\n")
            for h in hits:
                for s in h["stripes"]:
                    f.write(f"{h['page']}\t{h['ncell']}\t{s[0]}\t{s[1]}\t{s[2]}\n")
        print(f"{vol}：命中 {len(hits)} 页 {[h['page'] for h in hits][:30]}")
    with open(out / f"{a.ws}-{a.branch}-colink-metrics.jsonl", "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    if a.jsonl:
        with open(a.jsonl, "a", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
