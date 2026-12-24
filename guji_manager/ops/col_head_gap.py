# -*- coding: utf-8 -*-
"""列首缺字检查：拿参校本（整理本）比对，找「参校本在上一列末与本列首之间多出 1–3 字」的位置（ZM 12-24；只报不改、不动切分算法）。

起因：殿本抬头字、列首单字（聖、御、一、天、俯…）漏切，13 处、全靠一次性文本对齐扫描才找到；cv layout_raise_gate 对已发布的册不重跑也看不见。
做法：对每一列（册内顺序，上一列＝上一列或上一页末列），取上一列末 ``ctx`` 字 L 与本列首 ``ctx`` 字 R；在参校全文里找 L，
若 L 之后隔 g（1–3）个字正好是 R、而 L 与 R 直接相连（g＝0）不在这个位置，就报「列首缺 g 字：参校本是…」。
误报来源：参校本与殿本本来有异文（重复的句式、夹注读序不同）；只报，由人看图。纯文本比对，不碰图、不碰切分。

用法：python -m guji_manager.ops.col_head_gap <book-text 检出根> <书ID> [--vols 14,24] [--ctx 6] [-o 清单.tsv]
参校本取 ``Book/…/<书ID>/wyg-cd/*.md``（行首全角空格、``#`` 标题、``<甲|乙>`` 夹注符号去掉后连成一串）。退出码恒 0（报告用）。"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PLACEHOLDER = set("□〓▣")


def ref_text(files: list[Path]) -> str:
    out = []
    for f in files:
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.startswith("#"):
                continue
            out.append(re.sub(r"[<|>\s]", "", line))
    return "".join(out)


def vol_columns(char: dict) -> list[tuple[str, str]]:
    """[(列标 页:列, 列内各格字连成的串)]，册内页序、列序。"""
    cols = []
    for pg in char.get("pages", []):
        for col in pg.get("columns", []):
            s = "".join((x.get("c") or "") for x in col.get("cells", []))
            cols.append((f"{pg.get('page')}:{col.get('col')}", s))
    return cols


def find_head_gaps(cols: list[tuple[str, str]], ref: str, ctx: int = 6, max_gap: int = 3) -> list[dict]:
    out = []
    for i in range(1, len(cols)):
        cur = cols[i][1]
        prev, j = "", i - 1
        while j >= 0 and len(prev) < ctx:               # 上一列太短（夹注列、空列）就接着往前取，凑够 ctx 字
            prev = cols[j][1] + prev
            j -= 1
        L, R = prev[-ctx:], cur[:ctx]
        if len(L) < ctx or len(R) < ctx or set(L) & PLACEHOLDER or set(R) & PLACEHOLDER:
            continue
        p = ref.find(L)
        while p >= 0:
            q = p + ctx
            if ref[q:q + ctx] != R:                       # 直接相连已吻合的不算
                for g in range(1, max_gap + 1):
                    if ref[q + g:q + g + ctx] == R:
                        out.append({"列": cols[i][0], "缺字": ref[q:q + g], "上列末": L, "本列首": R})
                        break
            p = ref.find(L, p + 1)
    seen, uniq = set(), []
    for r in out:                                          # 同一列同一缺字只留一条
        k = (r["列"], r["缺字"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return uniq


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("text_root")
    ap.add_argument("book_id")
    ap.add_argument("--vols")
    ap.add_argument("--ctx", type=int, default=6)
    ap.add_argument("--chars-dir", help="char.json 所在目录（缺省 Book/…/<书ID>/default；回放旧版本时指别处）")
    ap.add_argument("-o", dest="out")
    a = ap.parse_args(argv)
    root = Path(a.text_root)
    base = next(iter(root.glob(f"Book/*/*/*/{a.book_id}")), None)
    if base is None:
        print("找不到书目录", file=sys.stderr)
        return 0
    ref = ref_text(sorted((base / "wyg-cd").glob("*.md")))
    cdir = Path(a.chars_dir) if a.chars_dir else base / "default"
    want = {v.strip() for v in (a.vols or "").split(",") if v.strip()}
    rows = []
    for f in sorted(cdir.glob("*.char.json")):
        vol = f.name.split(".")[0]
        if want and vol not in want:
            continue
        for r in find_head_gaps(vol_columns(json.loads(f.read_text(encoding="utf-8"))), ref, a.ctx):
            rows.append({"册": vol, **r})
    print(f"参校本 {len(ref)} 字；列首缺字候选 {len(rows)} 处")
    for r in rows[:40]:
        print(f"  {r['册']}:{r['列']} 缺「{r['缺字']}」 上列末「{r['上列末']}」本列首「{r['本列首']}」")
    if a.out:
        Path(a.out).write_text("册\t列\t缺字\t上列末\t本列首\n" + "".join(f"{r['册']}\t{r['列']}\t{r['缺字']}\t{r['上列末']}\t{r['本列首']}\n" for r in rows), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
