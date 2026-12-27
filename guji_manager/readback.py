"""落字读回的纯函数（land-web 与 collect 共用；放底层模块、不引本包任何模块，免得 collect 反指 land_web 成环）。"""
from __future__ import annotations

import json
from pathlib import Path


def readback_text(wt: Path, vdir_rel: str, stem: str, edits: list, same) -> dict:
    """落字读回之二：落完后重读 book-text 的 char.json，逐格核「现字＝要落的字」（canon 同字也算）。返回 {n, ok, bad:[(格, 现字, 应为)]}。"""
    try:
        char = json.loads((wt / vdir_rel / f"{stem}.char.json").read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        return {"n": len(edits), "ok": 0, "bad": [("读不到文件", str(e)[:80], "")]}
    by_a = {c.get("a"): c for p_ in char.get("pages") or [] for col in p_.get("columns") or [] for c in col.get("cells") or []}
    bad = []
    for a, _o, to, _src in edits:
        if to is None:
            continue
        c = by_a.get(a)
        now = None if c is None else c.get("c")
        good = c is not None and ((c.get("c") == "□" and bool(c.get("lacuna"))) if to == "□" else (now is not None and (now == to or same(now, to))))
        if not good:
            bad.append((a, now, to))
    return {"n": len(edits), "ok": len(edits) - len(bad), "bad": bad}
