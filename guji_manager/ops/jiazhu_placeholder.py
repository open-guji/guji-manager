"""夹注 □ 占位扫描（GM2，12-24）：书文里是 □（lacuna）占位、而该册现行 main 包 char_decide 在同地址已有字的格。

对照只看地址：书文 lacuna 格「列:行」，包里同地址（行、行a、行b）有非空 char 就算「包有字」。
这类格是首次入库或换包时没把夹注占位换成包里 a/b 字留下的；与 ledger／图墨量无关。
admit 标记照实报：admit=True（包已放行）才能补；其余挂待审。
用法：python -m guji_manager.ops.jiazhu_placeholder --book-root <book-text 里 Book/x/y/z/<ws>/default> --products <产物根>/<ws> [--out 清单.tsv]
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def scan_vol(char_json: str | Path, pack_vol_dir: str | Path):
    """返回 (lacuna总数, [(页, 列, 行, 包字, admit)...])；没有 char_decide 的页记入第三个返回值（页号列表）。"""
    d = json.load(open(char_json, encoding="utf-8"))
    from ..products_io import decide_page_dir, layer as _layer
    total, hits, nopack = 0, [], []
    for p in d["pages"]:
        pg = p["page"]
        lacs = [(c["col"], x) for c in p["columns"] for x in c["cells"] if x.get("lacuna") or x.get("c") == "□"]
        if not lacs:
            continue
        total += len(lacs)
        f = decide_page_dir(pack_vol_dir, None, f"p{pg:04d}") / f"p{pg:04d}.json"
        if not f.exists():
            nopack.append(pg)
            continue
        cells = {}
        for c in (_layer(json.load(open(f, encoding="utf-8"))) or {}).get("columns") or []:
            for x in c.get("chars") or []:
                cells[x["id"].split(":", 2)[2]] = x
        for col, x in lacs:
            row = x["a"].split(":", 2)[2]
            base = re.sub(r"[ab]$", "", row)
            # 书文该格自己是 a/b 半格：只认包里同一半格的键。本格包字是空／待审时不能退到对半格取字
            # （12-24 四本试落 63 格里 16 格放行字是对半格的字；CV4 查出，GM4 三方核账、书文、框一致，错在这里）。
            # 书文是单格 □、包是 a/b 夹注半格才试 a、b 两个键（后面按 JIAZHU_REGION 整区重排，不点名落字）。
            keys = (row,) if re.search(r"[ab]$", row) else (row, base + "a", base + "b")
            for k in keys:
                y = cells.get(f"{col}:{k}")
                if y and y.get("char") and y["char"] != "□":
                    hits.append((pg, col, row, k, y["char"], bool(y.get("admit")), x.get("u")))
    return total, hits, nopack


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--book-root", required=True)
    ap.add_argument("--products", required=True)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    out = open(a.out, "w", encoding="utf-8") if a.out else None
    if out:
        out.write("册\t页\t列\t书文行\t包行\t包字\t包放行\tu\n")
    for f in sorted(Path(a.book_root).glob("*.char.json")):
        vol = f.name.split(".")[0]
        from ..products_io import decide_pages
        if not decide_pages(a.products, vol):
            print(f"{vol}：无包产物，跳过")
            continue
        total, hits, nopack = scan_vol(f, Path(a.products) / vol)
        pages = sorted({h[0] for h in hits})
        print(f"{vol}：□ {total} 格；包有字 {len(hits)}（放行 {sum(h[5] for h in hits)}），涉及 {len(pages)} 页；无包页 {len(nopack)}")
        if out:
            for h in hits:
                out.write(f"{vol}\t{h[0]}\t{h[1]}\t{h[2]}\t{h[3]}\t{h[4]}\t{int(h[5])}\t{h[6]}\n")


if __name__ == "__main__":
    main()
