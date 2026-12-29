#!/usr/bin/env python3
"""``guji text crops``：按（册, u）清单出单字图（红框画字框、上下各带一邻格、外扩 4px、1 倍）＋拼图＋items.tsv。

用法：
    guji text crops 清单.tsv -o 输出目录 --ws <库名，如 siku-zongmu> [--pad 48] [--ext 4] [--cols 8] [--per-sheet 18]

清单 tsv：表头须有 ``册`` 与 ``u`` 两列（别名：vol／book、U），其余列原样带进 items.tsv。
  - 册：cv 的册 id（殿本 ``vol31``、全唐文 ``001``、史記 ``18``）；u：册内字格永久编号（册内号，别按 (库,u)）。
  - 取格按 册＋u＋同格 key：先用中心库字格身份账（uid_ledger 表）把 u 换成现行同格 key（``册:页:列:格``），
    再在该册 main 产物包的 cell_shrink 切分里按同一个 key 取字框 ``bbox_page``。账里已退役（into／gone）的 u 剔出，
    不出图，items.tsv 备注写明；账里没有、或产物包切分里没有同 key 的，也不出图并写备注。

输出（-o 目录）：
  crops/<册>-u<u>.png   单字图：目标字框 +ext 画红框，同列上下各一邻格框（有则带），页图原图 1 倍
  拼图.png              全部单字图按清单顺序铺成网格（--cols 列），序号对 items.tsv 的「拼图序」；--per-sheet N 则分成 拼图-01.png…（items.tsv「拼图页」列）
  clean/<册>-u<u>.png   干净单字图：只裁字框内（不外扩、不画框、不带邻格），给 `guji text cluster` 嵌 r5 向量用
  items.tsv             清单各列＋ key、页、机器首选（glyph_match 首选）、ref（align_ref 的 align_char）、页图sha、
                        bbox、裁图、净图、拼图序、字框外墨、自检、备注

需要：/opt/guji-venv（guji_manager、open_guji_cv、cv2）、GUJI 数据令牌与 NEON_DATABASE_URL（gsecrets 导出）、
-w／GUJI_WORKSPACE 指向含 workspace.yaml 的目录（取产物包用；都不给就按 --ws 临时造一个）。产物包缓存在 GM3_CACHE（缺省 /tmp/gm3_cache）下按 --ws 分目录。
入口：包内模块 guji_manager.text_crops（原 tools/dianjiao/crops.py，12-06 移入，装包可用）。
取框逻辑出自 ai-team domain/GM/GM3/千干与ref_gap分析-1206/出图.py（GM3 12-04）。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

ALIAS = {"册": ("册", "vol", "book", "book_id"), "u": ("u", "U")}


def _col(hdr: list[str], name: str) -> int:
    for a in ALIAS[name]:
        if a in hdr:
            return hdr.index(a)
    raise SystemExit(f"✗ 清单缺「{name}」列（表头：{hdr}）")


def read_list(path: Path) -> tuple[list[str], list[dict]]:
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f, delimiter="\t"))
    if not rows:
        raise SystemExit(f"✗ 清单是空的：{path}")
    hdr = rows[0]
    ci, ui = _col(hdr, "册"), _col(hdr, "u")
    out = []
    for r in rows[1:]:
        if not any(x.strip() for x in r):
            continue
        d = dict(zip(hdr, r + [""] * (len(hdr) - len(r))))
        d["_vol"], d["_u"] = d[hdr[ci]].strip(), int(d[hdr[ui]].strip())
        out.append(d)
    return hdr, out


def resolve_u(items: list[dict], ws: str, conn=None, ledgers: dict | None = None) -> None:
    """给每条填 ``_key``（现行同格 key）或 ``_note``（退役／不在账）。ledgers：{册: Ledger}，给了就不连库（测试用）。"""
    from guji_manager.u_web_backfill import load_ledger
    ledgers = ledgers if ledgers is not None else {}
    cur: dict[str, tuple[dict, dict]] = {}
    for it in items:
        v = it["_vol"]
        if v not in ledgers:
            if conn is None:
                from guji_manager.datastore.connect import connect
                conn = connect()
            try:
                ledgers[v] = load_ledger(conn, ws, v)
            except LookupError as e:                  # 查不到账（已试各种册号写法）：报错写进备注，不当「无账」混过去
                ledgers[v] = e
        led = ledgers[v]
        if isinstance(led, LookupError):
            it['_note'] = f"读账失败：{led}"
            continue
        if v not in cur:
            cur[v] = ({u: k for k, u in led.current().items()} if led.exists else {}, led.retired())
        rev, ret = cur[v]
        if not led.exists:
            it["_note"] = f"中心库无 {ws}/{v} 的字格身份账"
        elif it["_u"] in rev:
            it["_key"] = rev[it["_u"]]
        elif it["_u"] in ret:
            r = ret[it["_u"]]
            it["_note"] = "u 已退役：" + (f"并进 u{r['into']}" if "into" in r else "格已没了(gone)") + "，剔出不出图"
        else:
            it["_note"] = "u 不在现行账里"


def _env():
    import cv2
    import numpy as np
    from guji_manager import cli_source
    from guji_manager._cv import sources as S
    from guji_manager.datastore import packs
    from guji_manager._cv import crop_cell, to_tl_box
    return cv2, np, cli_source, S, packs, crop_cell, to_tl_box


def run(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="guji text crops", description="按（册, u）清单出单字图（字框红框、上下各一邻格）")
    ap.add_argument("list", help="清单 tsv（表头含 册、u 两列）")
    ap.add_argument("-o", "--out", required=True, help="输出目录")
    ap.add_argument("--ws", required=True, help="中心库里这些册所在的库名（取字格身份账用），如 siku-zongmu")
    ap.add_argument("-w", "--workspace", help="工作区目录（含 workspace.yaml）；缺省用 GUJI_WORKSPACE，都没有就按 --ws 临时造一个只含 id 的")
    ap.add_argument("--pad", type=int, default=48, help="裁图四周留白 px（缺省 48）")
    ap.add_argument("--ext", type=int, default=4, help="字框外扩 px（缺省 4）")
    ap.add_argument("--cols", type=int, default=8, help="拼图每行几张（缺省 8）")
    ap.add_argument("--per-sheet", type=int, default=0, help="每张拼图最多几格（3b 看图包常用 18）；缺省 0＝全放一张「拼图.png」，>0 则出 拼图-01.png、拼图-02.png…，items.tsv 加「拼图页」列")
    ap.add_argument("--dry-run", action="store_true", help="只对账（u→key、退役剔出），不取产物包、不出图")
    a = ap.parse_args(argv)

    hdr, items = read_list(Path(a.list))
    outd = Path(a.out)
    resolve_u(items, a.ws)
    ok = [x for x in items if "_key" in x]
    print(f"清单 {len(items)} 条：现行账有 {len(ok)}，剔出 {len(items) - len(ok)}（退役／不在账／无账）")
    if a.dry_run:
        for x in items:
            print(f"  {x['_vol']} u{x['_u']} → {x.get('_key') or x.get('_note')}")
        return 0

    if a.workspace:
        os.environ["GUJI_WORKSPACE"] = a.workspace
    elif not os.environ.get("GUJI_WORKSPACE"):
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="crops-ws-"))
        (tmp / "workspace.yaml").write_text(f"id: {a.ws}\n", encoding="utf-8")
        os.environ["GUJI_WORKSPACE"] = str(tmp)
    cv2, np, cli_source, S, packs, crop_cell, to_tl_box = _env()
    (outd / "crops").mkdir(parents=True, exist_ok=True)
    (outd / "clean").mkdir(parents=True, exist_ok=True)
    from . import gm3_cache
    cache = gm3_cache.cache_root()
    (cache / "pages").mkdir(parents=True, exist_ok=True)
    _in_use: set = set()          # 手上这一册的包目录：清缓存时不删（只留一册，整书一趟才不会越涨越大）
    src = cli_source._src()
    P = a.ext

    prod_root = cache / "prod" / a.ws   # 缓存键带库名：不同书同册号（朱楓林／脈經册1、史記／殿本册04）不再串包

    def prod(vol):
        for b in (vol, "vol" + vol):
            d = prod_root / b
            if not d.exists():
                gm3_cache.require_room(cache, keep=_in_use, need_gb=0.5)
                try:
                    packs.fetch_products(b, prod_root, src=src)
                except Exception:
                    continue
            if d.exists():
                return d
        return None

    def load(d, step, pg):
        f = d / step / f"p{pg:04d}.json"
        return json.load(open(f, encoding="utf-8")) if f.exists() else None

    prods: dict[str, Path | None] = {}
    tables: dict = {}
    made: list[tuple[dict, "np.ndarray"]] = []
    for x in items:
        note = [x["_note"]] if x.get("_note") else []
        x.update({"key": x.get("_key", ""), "页": "", "机器首选": "", "ref": "", "页图sha": "", "bbox": "",
                  "裁图": "", "净图": "", "拼图序": "", "拼图页": "", "字框外墨(上下左右)": "", "自检": ""})
        key = x.get("_key")
        if not key:
            x["备注"] = "；".join(note)
            continue
        vol, pg_s, col_s, _ = key.split(":", 3)
        pg, _col = int(pg_s), int(col_s)
        x["页"] = pg
        d = prods.get(x["_vol"])
        if x["_vol"] not in prods or (d and not d.exists()):     # 前面的册可能已被清掉，要用就重拉
            d = prods[x["_vol"]] = prod(x["_vol"])
        if d:
            _in_use.clear()
            _in_use.add(d)
            gm3_cache.touch(d)
        if not d:
            x["备注"] = "；".join(note + ["无产物包"])
            continue
        from .ai_hold import alt_key_ok
        if not alt_key_ok(d, vol, ":".join(key.split(":")[1:4])):
            # 备选切法列：key 取自账现行行，只有账这页现行行是备选切法（@alt）时才和包里的备选号同格；否则不取（CV0 12-25，同 pack_cell_id_of_u）
            x["备注"] = "；".join(note + ["备选切法列但账这页现行行不是备选切法：账与包的格号可能差一格，不取图"])
            continue
        cs = load(d, "cell_shrink", pg)
        chars = None
        from .alt_cut import page_alt_cols, pick_columns
        # 备选切法的列（char_decide.alt_cols）框要读 alt_columns，不能读 columns（CV0／CV4 12-25：框落邻格的根因）
        for c in pick_columns((cs or {}).get("char_index", {}), page_alt_cols(d, pg), want=[key]):
            if any(ch["id"] == key for ch in c["chars"]):
                chars = c["chars"]
        i = next((k for k, ch in enumerate(chars or []) if ch["id"] == key), None)
        if i is None or not chars[i].get("bbox_page"):
            x["备注"] = "；".join(note + ["产物包切分里无同 key 字框（账与包切分不同步？）"])
            continue
        bb = chars[i]["bbox_page"]
        nb = [chars[k]["bbox_page"] for k in (i - 1, i + 1) if 0 <= k < len(chars) and chars[k].get("bbox_page")]
        gm, al = load(d, "glyph_match", pg), load(d, "align_ref", pg)
        from .alt_cut import glyph_match_columns
        for c in glyph_match_columns(gm, d, pg) if gm else []:
            for ch in c["chars"]:
                if ch["id"] == key and ch["candidates"]:
                    x["机器首选"] = f"{ch['candidates'][0][0]}({ch['candidates'][0][1]})"
        from .alt_cut import align_ref_alt
        from .ref_read import ref_chars
        x["ref"] = ref_chars((align_ref_alt(d, f"p{pg:04d}.json", (al or {}).get("align_ref", {})) if al else {}), [key]).get(key) or x.get("ref", "")
        sj = json.load(open(d / "_source.json", encoding="utf-8"))
        if d not in tables:
            tables[d] = S.read_table(src, sj["book_id"], S.norm_vol(x["_vol"]), sj["rev"])
        pgrec = [p for p in tables[d]["pages"] if int(p["page"]) == pg][0]
        sha = pgrec["sha256"]
        f = cache / "pages" / f"{sha[:16]}.png"
        if f.exists():
            gm3_cache.touch(f)
            im = cv2.imread(str(f))
        else:
            raw_png = S.page_bytes(src, tables[d], sha)
            if gm3_cache.room(cache, keep=_in_use | {f}, need_gb=0.1):
                f.write_bytes(raw_png)
            im = cv2.imdecode(np.frombuffer(raw_png, np.uint8), cv2.IMREAD_COLOR)     # 盘太满时不落缓存，只在内存里用
        W = im.shape[1]
        fr = [bb[0] - P, bb[1] - P, bb[2] + P, bb[3] + P]
        ctx = [[b[0] - P, b[1] - P, b[2] + P, b[3] + P] for b in nb]
        cr = crop_cell(im, fr, pad=a.pad, ctx_boxes=ctx, mark=True)
        cr = cr[0] if isinstance(cr, tuple) else cr
        fn = f"crops/{x['_vol']}-u{x['_u']}.png"
        cv2.imwrite(str(outd / fn), cr)
        # 自检：字框外一圈 3px 带里的墨比例（高＝字被框切）
        g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        a0, b0, a1, b1 = to_tl_box(bb, W)
        ink = g < 110
        ring = [ink[max(0, b0 - 3):b0, a0:a1].mean() if b0 > 0 else 0, ink[b1:b1 + 3, a0:a1].mean(),
                ink[b0:b1, max(0, a0 - 3):a0].mean() if a0 > 0 else 0, ink[b0:b1, a1:a1 + 3].mean()]
        fc = f"clean/{x['_vol']}-u{x['_u']}.png"
        cv2.imwrite(str(outd / fc), im[max(0, b0):b1, max(0, a0):a1])
        x.update({"页图sha": sha, "bbox": str(bb), "裁图": fn, "净图": fc,
                  "字框外墨(上下左右)": str([round(float(v), 2) for v in ring]),
                  "自检": "疑被框切" if max(ring) > 0.15 else "待目视"})
        x["备注"] = "；".join(note)
        made.append((x, cr))
        x["拼图序"] = len(made)

    # 拼图：每格缩放进同一尺寸的格子里，按清单顺序铺；序号见 items.tsv「拼图序」
    npage = 0
    if made:
        # 每格缩进 TILE×TILE（保持比例，只缩不放）：否则一张超大裁图（印章列、整页条带）会把全部格撑到几千像素，拼图大片空白
        TILE = 280
        scaled = []
        for x, c in made:
            sc = min(1.0, TILE / max(c.shape[0], c.shape[1]))
            if sc < 1.0:
                c = cv2.resize(c, (max(1, int(c.shape[1] * sc)), max(1, int(c.shape[0] * sc))), interpolation=cv2.INTER_AREA)
            scaled.append((x, c))
        made = scaled
        th = max(c.shape[0] for _, c in made)
        tw = max(c.shape[1] for _, c in made)
        cols = max(1, a.cols)
        per = a.per_sheet if a.per_sheet > 0 else len(made)
        npage = (len(made) + per - 1) // per
        for pi in range(npage):
            chunk = made[pi * per:(pi + 1) * per]
            rows = (len(chunk) + cols - 1) // cols
            sheet = np.full((rows * (th + 18), cols * tw, 3), 255, np.uint8)
            for n, (x, c) in enumerate(chunk):
                r, k = divmod(n, cols)
                y0, x0 = r * (th + 18), k * tw
                sheet[y0 + 18:y0 + 18 + c.shape[0], x0:x0 + c.shape[1]] = c if c.ndim == 3 else cv2.cvtColor(c, cv2.COLOR_GRAY2BGR)
                cv2.putText(sheet, str(x["拼图序"]), (x0 + 2, y0 + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
                x["拼图页"] = "拼图.png" if a.per_sheet <= 0 else f"拼图-{pi + 1:02d}.png"
            cv2.imwrite(str(outd / (chunk[0][0]["拼图页"])), sheet)

    base = [h for h in hdr]
    extra = ["key", "页", "机器首选", "ref", "页图sha", "bbox", "裁图", "净图", "拼图序", "拼图页", "字框外墨(上下左右)", "自检", "备注"]
    cols_ = list(dict.fromkeys(base + extra))
    with open(outd / "items.tsv", "w", encoding="utf-8") as fo:
        fo.write("\t".join(cols_) + "\n")
        for x in items:
            fo.write("\t".join(str(x.get(k, "")).replace("\t", " ").replace("\n", " ") for k in cols_) + "\n")
    print(f"出图 {len(made)} 张 → {outd}/crops/，拼图 {npage if made else 0} 张，清单 items.tsv")
    return 0


def main(argv: list[str] | None = None) -> int:
    return run(list(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    sys.exit(main())
