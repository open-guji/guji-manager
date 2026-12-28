"""把 cord 里「blank 标记」那一位变成字格（GM2 12-23，全唐文 051:82:1:1「二」）。

场景：换包把有真字的格删了、书文只删没补，cord 留下 ``marks: [{kind: blank, col, slot, box}]`` 一个空位，
char.json 该列写 ``lead_blank``（或夹在列中）；之后看图确认这一位其实有字，要把它补回成格。

这个命令同步改三处，别的一概不动：
- cord.json：该页 ``cells`` 里按格号序插一格 ``{a, box}``（缺省沿用 blank 标记的框，``--box`` 可指定），并删掉这条 blank 标记（marks 空了就删 marks 键）；
- char.json：该列 ``cells`` 里按格号序插一格 ``{a, c, u}``；slot=1 且列有 ``lead_blank`` 时减 1（减到 0 删键）；
- 不动 entity／punct（新格没有锚）；版本号请调用方用 ``bump_original.py`` 升（patch），并把「版本记录」行放进提交信息。

只按 u 认格、有依据才放行：必须给 ``--basis``（出处：事件号／GUJI 号／看图人），``--u`` 不能已出现在本册 char.json、不能在 ``u_retired`` 里（作废号不复活），
且不能大于 ``u_max``（账里要先有这个号）。格号已有格就拒。缺省干跑，``--apply`` 才写。
"""
from __future__ import annotations

import argparse
import os
import json
import sys
from pathlib import Path

from ..formats.guji_char_cord import dumps


def _slot_of(a: str) -> int:
    return int(str(a).split(":")[2].rstrip("ab")) if str(a).count(":") >= 2 else 0


def plan(char: dict, cord: dict, page: int, col: int, slot: int, ch: str, u: int, box=None) -> dict:
    """纯函数：返回新 (char, cord)；不满足条件抛 ValueError。"""
    if len(ch) != 1:
        raise ValueError(f"字要单字，给的是「{ch}」")
    a = f"{page}:{col}:{slot}"
    used = {c.get("u") for p in char["pages"] for cl in p["columns"] for c in cl["cells"]}
    if u in used:
        raise ValueError(f"u{u} 已在本册 char.json 里")
    if any(r.get("u") == u for r in char.get("u_retired") or []):
        raise ValueError(f"u{u} 在 u_retired 里（作废号不复活）")
    if u > int(char.get("u_max") or 0):
        raise ValueError(f"u{u} 大于 u_max {char.get('u_max')}：账里要先有这个号")
    cp = next((p for p in cord["pages"] if p["page"] == page), None)
    hp = next((p for p in char["pages"] if p["page"] == page), None)
    if cp is None or hp is None:
        raise ValueError(f"第 {page} 页在 cord 或 char 里不存在")
    marks = cp.get("marks") or []
    mk = next((m for m in marks if m.get("kind") == "blank" and m.get("col") == col and m.get("slot") == slot), None)
    if mk is None:
        raise ValueError(f"cord 第 {page} 页没有 col={col} slot={slot} 的 blank 标记")
    if any(c["a"] == a for c in cp["cells"]) or any(c["a"] == a for cl in hp["columns"] for c in cl["cells"]):
        raise ValueError(f"格 {a} 已存在")
    hc = next((cl for cl in hp["columns"] if cl.get("col") == col), None)
    if hc is None:
        raise ValueError(f"char 第 {page} 页没有第 {col} 列")
    new_box = list(box) if box else list(mk["box"])
    # cord：按格号序插入，删标记
    cells = cp["cells"]
    idx = next((i for i, c in enumerate(cells) if c["a"].startswith(f"{page}:{col}:") and _slot_of(c["a"]) > slot), None)
    if idx is None:
        last = max((i for i, c in enumerate(cells) if c["a"].startswith(f"{page}:{col}:")), default=len(cells) - 1)
        idx = last + 1
    cells.insert(idx, {"a": a, "box": new_box})
    marks.remove(mk)
    if marks:
        cp["marks"] = marks
    else:
        cp.pop("marks", None)
    # char：按格号序插入，lead_blank 减 1
    hcells = hc["cells"]
    j = next((i for i, c in enumerate(hcells) if _slot_of(c["a"]) > slot), len(hcells))
    hcells.insert(j, {"a": a, "c": ch, "u": u})
    if slot == 1 and hc.get("lead_blank"):
        hc["lead_blank"] -= 1
        if not hc["lead_blank"]:
            hc.pop("lead_blank")
    return {"a": a, "box": new_box, "cord_index": idx, "char_index": j}


def ink_outside(image, box, margin: int = 45, thr: int = 128, frac: float = 0.03, *, page: int | None = None,
                faint: tuple | None = None) -> dict[str, float]:
    """框外紧邻处（上／下／左／右各 ``margin`` 像素的条带）的墨比例；超过 ``frac`` 的方向放进返回值，说明框可能没罩住连着的笔画。
    ``image`` 是 PIL 图或路径；框 [x,y,w,h]（页图像素）。条带越界的部分截掉；条带为空不报。
    ``faint``＝``faint_read.faint_cfg`` 的结果、``page``＝页号：册配置 faint_binarize 点名的淡印灰度页先转黑白再数墨（与 cv 同口径）；不给＝照旧。"""
    import numpy as np
    from PIL import Image
    im = image if hasattr(image, "convert") else Image.open(image)
    g = np.asarray(im.convert("L"))
    if faint is not None and page is not None:
        from .. import faint_read as FR
        g = FR.apply(g, page, faint)
    H, W = g.shape
    x, y, w, h = box
    strips = {"上": (x, max(0, y - margin), x + w, y), "下": (x, y + h, x + w, min(H, y + h + margin)),
              "左": (max(0, x - margin), y, x, y + h), "右": (x + w, y, min(W, x + w + margin), y + h)}
    out = {}
    for k, (x0, y0, x1, y1) in strips.items():
        x0, x1, y0, y1 = max(0, x0), min(W, x1), max(0, y0), min(H, y1)
        if x1 <= x0 or y1 <= y0:
            continue
        r = float((g[y0:y1, x0:x1] < thr).mean())
        if r > frac:
            out[k] = round(r, 3)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="cord blank 标记 → 字格（缺省干跑）")
    ap.add_argument("--dir", required=True, help="版本目录（含 <vol>.char.json、<vol>.cord.json）")
    ap.add_argument("--vol", required=True, help="册文件名主干，如 051")
    ap.add_argument("--page", type=int, required=True)
    ap.add_argument("--col", type=int, required=True)
    ap.add_argument("--slot", type=int, required=True)
    ap.add_argument("--char", required=True)
    ap.add_argument("--u", type=int, required=True)
    ap.add_argument("--box", default=None, help="x,y,w,h；缺省沿用 blank 标记的框")
    ap.add_argument("--basis", required=True, help="依据：看图人／事件号／GUJI 号（必填，写进输出供提交信息用）")
    ap.add_argument("--image", default=None, help="这页原图（PNG）；给了就查框外紧邻处有没有连着的墨迹，有就拒落、要核框")
    ap.add_argument("--book", default=None, help="册名（读册配置的 faint_binarize 用；点名的淡印页数墨前先转黑白，与 cv 同口径）")
    ap.add_argument("--workspace", default=None, help="工作区目录（找册 yaml 用；缺省 GUJI_WORKSPACE）")
    ap.add_argument("--accept-box", action="store_true", help="框外有墨但已核过框（真是相邻字的墨）：放行")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    d = Path(a.dir)
    cf, kf = d / f"{a.vol}.char.json", d / f"{a.vol}.cord.json"
    char, cord = json.loads(cf.read_text(encoding="utf-8")), json.loads(kf.read_text(encoding="utf-8"))
    box = [int(x) for x in a.box.split(",")] if a.box else None
    try:
        r = plan(char, cord, a.page, a.col, a.slot, a.char, a.u, box)
    except ValueError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    if a.image:
        faint = None
        if a.book:
            if a.workspace:
                os.environ["GUJI_WORKSPACE"] = a.workspace
            from .. import faint_read as FR
            from ..round_check import _book_yaml
            faint = FR.faint_cfg(_book_yaml(a.book))
        else:
            print("ⓘ 没给 --book，没查册配置的淡印页点名单（faint_binarize）；淡印灰度页上框外墨迹可能少报", file=sys.stderr)
        ink = ink_outside(a.image, r["box"], page=a.page, faint=faint)
        if ink and not a.accept_box:
            print(f"✗ 框外紧邻处有连着的墨迹（方向：比例）{ink}：框可能没罩住笔画，核框后用 --box 重给，或确认无误加 --accept-box", file=sys.stderr)
            return 3
    else:
        print("ⓘ 没给 --image，没查框外墨迹；落字前请对图核框（上下横是否都在框里）")
    print(f"{'写入' if a.apply else '干跑'}：{a.vol} 格 {r['a']} 「{a.char}」 u{a.u} 框 {r['box']}；依据 {a.basis}")
    if a.apply:
        from ..land_gate import shadow_file_write
        shadow_file_write(cf, dumps(char), "blank_to_cell")
        cf.write_text(dumps(char), encoding="utf-8", newline="\n")
        kf.write_text(dumps(cord), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
