#!/usr/bin/env python3
"""按页核身份账：账现行行 ↔ book-text（同格号同 u）↔ 现行 main 包字框（同格号、框对得上）。两条都过的页算修好。

只读中心库与产物包，不写库。用法见同目录「按页核.md」。
"""
import argparse, json, os, re, shutil, statistics, subprocess, sys, urllib.request
from pathlib import Path

from guji_manager.alt_cut import cell_shrink_columns  # 改用备选切法的列要读 alt_columns（不读会报一批假问题）

API = "https://data.open-guji.com"
HERE = Path(__file__).resolve().parent
WHY = "按页核：现行 main 包切分／账与书文对不上"


def q(sql, params):
    req = urllib.request.Request(
        f"{API}/v1/sql?branch=main", data=json.dumps({"query": {"sql": sql, "params": params}}).encode(), method="POST",
        headers={"Authorization": f"Bearer {os.environ['GUJI_DATA_TOKEN_READ']}", "Content-Type": "application/json",
                 "x-guji-src": "page-check", "User-Agent": "guji-page-check"})
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.load(r)
    if d.get("results") and isinstance(d["results"][0], dict) and "results" in d["results"][0]:
        d = d["results"][0]
    rows, cols = d.get("results", d.get("rows", [])), d.get("columns")
    return [dict(zip(cols, x)) if isinstance(x, list) else x for x in rows]


def num(s) -> int:
    return int(re.sub(r"\D", "", str(s)) or -1)


def book_text(repo, rev, ws):
    """册号 → (char, cord)，从 book-text 的 rev 读。"""
    git = lambda *a: subprocess.run(["git", "-C", repo, "-c", "core.quotepath=off", *a], capture_output=True, text=True, check=True).stdout
    files = [f for f in git("ls-tree", "-r", "--name-only", rev).split("\n") if f"/{ws}/default/" in f and f.endswith(".char.json")]
    def load(vol):
        for f in files:
            if num(f.rsplit("/", 1)[1].split(".")[0]) == vol:
                return json.loads(git("show", f"{rev}:{f}")), json.loads(git("show", f"{rev}:{f[:-10]}.cord.json"))
        return None
    return load, sorted(num(f.rsplit("/", 1)[1].split(".")[0]) for f in files)


def fetch_main(guji, wsdir, vol, out, listing):
    best = None
    for line in listing.splitlines():
        m = re.match(r"★ products/[^/]+/([^/]+)/(\S+)\s+\d+\s+(\S+Z)", line)
        if m and num(m[1]) == vol and (not best or m[3] > best[2]):
            best = m.groups()
    if not best:
        return None, None
    shutil.rmtree(out / best[0], ignore_errors=True)  # 目录里有旧的部分步骤时取包会报错
    subprocess.run([guji, "products", "pack", "fetch", best[0], "--label", best[1], "--steps", "cell_shrink,align_ref,char_decide",
                    "--to", str(out), "-w", wsdir], check=True, capture_output=True, text=True)
    return out / best[0], best[1]


def ledger(ws, vol):
    """页 → 现行账行（不含 alt-view 行）。"""
    names = [str(vol), f"{vol:02d}", f"{vol:03d}", f"vol{vol:02d}"]
    cur, last = {}, ""
    while True:
        rows = q(f"select id, raw from uid_ledger where ws=? and book in ({','.join('?' * len(names))}) and id>? order by id limit 1500",
                 [ws, *names, last])
        for y in rows:
            r = json.loads(y["raw"])
            pg = r.get("page")
            if not pg or not r.get("map") or r.get("src") == "alt-view" or r.get("for_sha") or r.get("view"):
                continue
            if pg not in cur or r["ts"] >= cur[pg]["ts"]:
                cur[pg] = r
        if len(rows) < 1500:
            return cur
        last = rows[-1]["id"]


def iou(a, b):
    ix = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    i = ix * iy
    return i / (a[2] * a[3] + b[2] * b[3] - i or 1)


def check_page(cells, box, led, root, pg):
    """→ (账对书文不一致格, 书文对现包不一致格, 首例)"""
    short = lambda k: k.split(":", 1)[1]
    lm = {short(k): u for k, u in (led or {}).get("map", {}).items()}
    lb = {short(k): b for k, b in (led or {}).get("boxes", {}).items()}
    bad_led, bad_pack = [], []
    for c in cells:
        a, u = c["a"], c.get("u")
        if u is None or lm.get(a) != u:
            bad_led.append((a, "账上这格不是这个 u"))
        elif box.get(a) and lb.get(a) and iou(box[a], lb[a]) < 0.5:
            bad_led.append((a, "账框对不上书文框"))
    pack_file = root / "cell_shrink" / f"p{pg:04d}.json"
    if not pack_file.exists():
        return bad_led, [("page", "现包无此页")]
    cols = cell_shrink_columns(json.loads(pack_file.read_text(encoding="utf-8")), root, pg)
    ids = {c["id"].split(":", 1)[1] for col in cols for c in col["chars"]}
    pk = {c["id"].split(":", 1)[1]: c["bbox_page"] for col in cols for c in col["chars"]
          if c.get("bbox_page") and c.get("cell_type") != "empty"}
    ws_ = [box[c["a"]][0] + pk[c["a"]][2] for c in cells if c["a"] in pk and box.get(c["a"])]
    width = statistics.median(ws_) if ws_ else 0          # bbox_page 从右边量，书文 cord 从左边量
    subs = {}                                       # 带「.」的子格（圈内数字 5.1／5.2 等）：包里只有父格，按父格核
    for c in cells:
        a = c["a"]
        if "." in a:
            subs.setdefault(a.rsplit(".", 1)[0], []).append(c)
            continue
        if a not in ids:
            bad_pack.append((a, "现包无此格号"))
        elif a in pk and box.get(a):
            x0, y0, x1, y1 = pk[a]
            v = iou(box[a], [width - x1, y0, x1 - x0, y1 - y0])
            if v < 0.5:
                bad_pack.append((a, f"现包框对不上 iou={v:.2f}"))
    for parent, cs in subs.items():
        bx = [box[c["a"]] for c in cs if box.get(c["a"])]
        if parent not in ids:
            bad_pack.append((cs[0]["a"], "现包无父格号"))
        elif parent not in pk:
            bad_pack.append((cs[0]["a"], "现包父格是空格"))
        elif bx and len(bx) == len(cs):             # 子格拼起来的框要和父格在包里的框对得上；对不上仍算没过
            x0 = min(b[0] for b in bx); y0 = min(b[1] for b in bx)
            x1 = max(b[0] + b[2] for b in bx); y1 = max(b[1] + b[3] for b in bx)
            px0, py0, px1, py1 = pk[parent]
            v = iou([x0, y0, x1 - x0, y1 - y0], [width - px1, py0, px1 - px0, py1 - py0])
            if v < 0.5:
                bad_pack.append((cs[0]["a"], f"子格合框对不上父格 iou={v:.2f}"))
    return bad_led, bad_pack


def read_rows(f):
    return [l.split("\t") for l in f.read_text(encoding="utf-8").splitlines() if l and not l.startswith(("#", "书\t"))]


def append(f, lines):
    s = f.read_text(encoding="utf-8")
    f.write_text(s + ("" if s.endswith("\n") else "\n") + "".join(x + "\n" for x in lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ws", required=True)
    ap.add_argument("--name", required=True, help="名单里的书名，如 汉书")
    ap.add_argument("-w", "--workspace", required=True, help="工作区目录（取包用）")
    ap.add_argument("--book-text", required=True, help="book-text 仓目录（先 git fetch）")
    ap.add_argument("--rev", default="origin/dev")
    ap.add_argument("--vols", help="册号，逗号分隔；缺省 book-text 里全部")
    ap.add_argument("--packs", default="page_check_packs", help="现包下载目录")
    ap.add_argument("--guji", default="guji")
    ap.add_argument("-o", "--out", default="按页核结果")
    ap.add_argument("--write", action="store_true", help="把未过页追加进停落名单-页.tsv、册追加进已按页核过册.tsv（自己再提交推送）")
    a = ap.parse_args()
    load, all_vols = book_text(a.book_text, a.rev, a.ws)
    vols = [int(v) for v in a.vols.split(",")] if a.vols else all_vols
    listing = subprocess.run([a.guji, "products", "pack", "list", "-w", a.workspace], capture_output=True, text=True, check=True).stdout
    held = {(num(r[2]), num(r[3])) for r in read_rows(HERE / "停落名单-页.tsv") if r[1] == a.ws}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    ok, bad, done = [], [], []
    for vol in vols:
        bt = load(vol)
        d, label = fetch_main(a.guji, a.workspace, vol, Path(a.packs).resolve(), listing)
        if not bt or d is None:
            print(f"册{vol}：{'book-text 没有' if not bt else '没有 main 包'}，跳过（不算核过）", file=sys.stderr)
            continue
        ch, cd = bt
        box = {x["a"]: x.get("box") for p in cd["pages"] for x in p.get("cells") or []}
        led = ledger(a.ws, vol)
        n0 = len(ok), len(bad)
        for p in ch["pages"]:
            pg = p["page"]
            cells = [c for col in p["columns"] for c in col["cells"]]
            if not cells or (vol, pg) in held:
                continue
            bl, bp = check_page(cells, box, led.get(pg), d, pg)
            if bl or bp:
                bad.append((vol, pg, len(bl), len(bp), *(bl + bp)[0]))
            else:
                ok.append((vol, pg, len(cells)))
        done.append((vol, label))
        print(f"册{vol}（{label}）：过 {len(ok) - n0[0]} 页，未过 {len(bad) - n0[1]} 页")
    tsv = lambda name, head, rows: (out / name).write_text(head + "\n" + "".join("\t".join(map(str, r)) + "\n" for r in rows), encoding="utf-8")
    tsv("修好页单.tsv", "册\t页\t格数", ok)
    tsv("未过页单.tsv", "册\t页\t账对书文不一致格\t书文对现包不一致格\t首例格\t首例情况", bad)
    stop = [f"{a.name}\t{a.ws}\t{b[0]}\t{b[1]}\t{WHY}" for b in bad]
    had = {num(r[2]) for r in read_rows(HERE / "已按页核过册.tsv") if r[1] == a.ws}
    rev = [f"{a.name}\t{a.ws}\t{v}\t按页核（包 {lab}）" for v, lab in done if v not in had]
    if a.write:
        append(HERE / "停落名单-页.tsv", stop)        # 先停页、后放册
        append(HERE / "已按页核过册.tsv", rev)
    print(f"合计：过 {len(ok)} 页，未过 {len(bad)} 页；停落名单 +{len(stop)}，核过册 +{len(rev)}{'（已写入）' if a.write else '（试跑，没写）'} → {out}")


if __name__ == "__main__":
    main()
