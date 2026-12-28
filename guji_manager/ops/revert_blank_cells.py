"""书文里撤掉空位占位格（补格工具误把包里的空位／退化框当字格补进去时用）。12-25 GM2。

只撤 □（lacuna）格；先查这些格有没有挂着东西，**有就整页不动并报出来**（挂的是标点／分段，要先挪到前后真字上；
实体、其他引用也一样）。改的是该页 char／cord 两个文件；改完**全量校验**（scripts/validate_text_format.py，书目录按工作区 id 在
Book/*/*/*/<ws>/ 下找，不写死），有 HARD 就把改动还原、报错，不留半截。提交推送由调用方做。

    python -m guji_manager.ops.revert_blank_cells <书文仓> <ws> <册> <页> <格号,格号…> [--no-validate] [--char-ok=丨]

``--char-ok=字``：版框线被当字补进来的格（对图确认是框线），书文现字就是这个字（如「丨」）时放行，只认写出的字；挂着标点／实体照样整页不动。
"""
from __future__ import annotations

import glob
import json
import os
import subprocess
import sys
from pathlib import Path


class Blocked(SystemExit):
    pass


def book_dir(root: str | Path, ws: str) -> Path:
    hits = glob.glob(f"{root}/Book/*/*/*/{ws}/default")
    if len(hits) != 1:
        raise Blocked(f"在 {root}/Book 下按工作区 {ws} 找书目录，找到 {len(hits)} 个（要刚好 1 个）")
    return Path(hits[0])


def _file(d: Path, vol: str, ext: str) -> Path:
    for n in (vol, vol.lstrip("0")):
        f = d / f"{n}.{ext}.json"
        if f.exists():
            return f
    raise Blocked(f"{d} 里没有册 {vol} 的 {ext}.json")


def hangers(d: Path, vol: str, cells: list[str], us: set[int]) -> list[str]:
    """挂在这些格上的东西：punct／entity 里锚点或 u 指到它们的行。返回说明列表。"""
    out = []
    for ext in ("punct", "entity", "norm"):
        try:
            f = _file(d, vol, ext)
        except Blocked:
            continue
        txt = f.read_text(encoding="utf-8")
        try:
            doc = json.loads(txt)
        except ValueError:
            continue
        def walk(o, path=""):
            if isinstance(o, dict):
                a = o.get("anchor")
                keys = set()
                if isinstance(a, str):
                    keys.add(a)
                elif isinstance(a, dict):
                    keys |= {str(v) for v in a.values()}
                for k in ("u", "u_start", "u_end"):
                    if o.get(k) in us:
                        keys.add(f"u{o[k]}")
                if keys & (set(cells) | {f"u{u}" for u in us}):
                    out.append(f"{ext}：{json.dumps(o, ensure_ascii=False)[:140]}")
                    return
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(doc)
    return out


def revert(root: str | Path, ws: str, vol: str, page: int, cells: list[str], *, validate: bool = True, char_ok: str = "") -> dict:
    from ..formats import guji_char_cord as cc
    d = book_dir(root, ws)
    cf, kf = _file(d, vol, "char"), _file(d, vol, "cord")
    char = json.loads(cf.read_text(encoding="utf-8"))
    want = set(cells)
    hit = {}
    for pg in char["pages"]:
        if pg["page"] == page:
            for col in pg["columns"]:
                for c in col["cells"]:
                    if c["a"] in want:
                        hit[c["a"]] = c
    miss = sorted(want - set(hit))
    if miss:
        raise Blocked(f"页 {page} 里没有这些格：{miss}")
    notblank = [a for a, c in hit.items() if c.get("c") != "□" and c.get("c") not in set(char_ok)]
    if notblank:
        raise Blocked(f"这些格不是 □，不撤：{notblank}")
    hang = hangers(d, vol, cells, {c["u"] for c in hit.values()})
    if hang:
        raise Blocked("这些格上挂着标点／实体／分段，整页不动；先把它们挪到前后真字上再撤：\n  " + "\n  ".join(hang))
    old_c, old_k = cf.read_text(encoding="utf-8"), kf.read_text(encoding="utf-8")
    for pg in char["pages"]:
        if pg["page"] == page:
            for col in pg["columns"]:
                col["cells"] = [c for c in col["cells"] if c["a"] not in want]
    from ..land_gate import shadow_file_write
    shadow_file_write(cf, cc.dumps(char), "revert_blank_cells")
    cf.write_text(cc.dumps(char), encoding="utf-8")
    cord = json.loads(old_k)
    n_cord = 0
    for pg in cord["pages"]:
        if pg["page"] == page:
            k = len(pg["cells"]); pg["cells"] = [c for c in pg["cells"] if c["a"] not in want]; n_cord = k - len(pg["cells"])
    kf.write_text(cc.dumps(cord), encoding="utf-8")
    if validate:
        v = _validate(root, d)
        if v:
            cf.write_text(old_c, encoding="utf-8"); kf.write_text(old_k, encoding="utf-8")
            raise Blocked("全量校验有 HARD，已还原：\n  " + "\n  ".join(v))
    return {"removed": sorted(want), "cord_removed": n_cord, "file": str(cf)}


def _validate(root, d: Path) -> list[str]:
    script = Path(root) / "scripts" / "validate_text_format.py"
    if not script.exists():
        raise Blocked(f"没有 {script}，没法全量校验（--no-validate 才可跳过）")
    book = d.parent                                   # Book/x/y/z/<ws>
    rel = os.path.relpath(book, root)
    r = subprocess.run([sys.executable, str(script), str(root), "--path", rel], capture_output=True, text=True, timeout=900)
    bad = []
    for ln in r.stdout.splitlines():
        p = [x.strip() for x in ln.split("|")]
        if len(p) > 5 and p[2] == "HARD" and p[4].isdigit() and int(p[4]) > 0:
            bad.append(ln.strip())
    return bad


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    nov = "--no-validate" in a
    a = [x for x in a if x != "--no-validate"]
    char_ok = ""
    for x in list(a):
        if x.startswith("--char-ok="):
            char_ok += x.split("=", 1)[1]
            a.remove(x)
    if len(a) != 5:
        raise SystemExit(__doc__)
    res = revert(a[0], a[1], a[2], int(a[3]), a[4].split(","), validate=not nov, char_ok=char_ok)
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
