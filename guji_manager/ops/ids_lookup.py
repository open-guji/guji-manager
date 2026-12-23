"""认不出的字落 unk 之前，先按部件拆法查 Unicode 有没有这个字（GM2 12-23；殿本 56:8:5:13 ⿰鼠勺 其实就是「䶂」U+4D82）。

    python -m guji_manager.ops.ids_lookup "⿰鼠勺" "左石右阝" "⿱艹日"      # 每个描述列出码位、字
    python -m guji_manager.ops.ids_lookup --ids <ids.txt> ...              # 指定 IDS 表（缺省 ~/.cache/guji/cjkvi-ids.txt，没有就从 GitHub cjkvi/cjkvi-ids 取一次）

描述写法：IDS（⿰A B／⿱…）原样查；「左A右B」「上A下B」自动转成 ⿰AB／⿱AB。查不到完全相同的，再列部件都含的近似拆法（CJK 各扩展区都在表里）。
有码位＝普通候选字：补进卡里让用户点，**不落 unk**；真没有才写 unk。结果要和字形图核一眼再发。"""
from __future__ import annotations

import argparse
import re
import sys
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/cjkvi/cjkvi-ids/master/ids.txt"
CACHE = Path.home() / ".cache" / "guji" / "cjkvi-ids.txt"


def load(path: Path | None = None) -> list[tuple[str, str, str]]:
    p = Path(path) if path else CACHE
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(URL, timeout=120) as r:
            p.write_bytes(r.read())
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        f = line.split("\t")
        if len(f) >= 3:
            for ids in f[2:]:
                out.append((f[1], f[0], re.sub(r"\[[A-Z]+\]", "", ids)))
    return out


def norm(desc: str) -> str:
    m = re.fullmatch(r"左(.+)右(.+)", desc)
    if m:
        return "⿰" + m.group(1) + m.group(2)
    m = re.fullmatch(r"上(.+)下(.+)", desc)
    if m:
        return "⿱" + m.group(1) + m.group(2)
    return desc


def lookup(desc: str, table) -> dict:
    d = norm(desc)
    exact = [(c, u) for c, u, ids in table if ids == d]
    parts = [ch for ch in d if not ("⿰" <= ch <= "⿻")]
    near = [(c, u, ids) for c, u, ids in table if ids and ids[0] == d[0] and all(p in ids for p in parts) and ids != d][:12] if parts else []
    return {"desc": desc, "ids": d, "exact": exact, "near": near}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("desc", nargs="+")
    ap.add_argument("--ids", default=None)
    a = ap.parse_args(argv)
    table = load(Path(a.ids) if a.ids else None)
    for d in a.desc:
        r = lookup(d, table)
        ex = "、".join(f"{c}（{u}）" for c, u in r["exact"]) or "没有完全相同的拆法"
        print(f"{d} → {r['ids']}：{ex}")
        for c, u, ids in r["near"]:
            print(f"    近似 {c}（{u}）{ids}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
