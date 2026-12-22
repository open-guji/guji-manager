"""刻例图换图守卫（GM2 12-22，CV4/CV0）：给 cv `GlyphDB.refresh_instance_patch` 套一层，**换图一律过这里**。

背景：殿本 12-06 两批刷新按「库标＝现格文本」找格取图，文本对位错一位就把邻格的字换进来，换错 125 个刻例
（ai-team domain/CV/CV4/殿本字形库陈旧刻例-2026-12-21/刻例图被换错-根因-1222.md）。`refresh_instance_patch` 本身无任何校验。

守卫三条：
1. 按 u 取格：每行要带 `u`，且调用方给的 `cell_of_u(u)`（身份账现行格号）与实例号的格号一致；没有 u／对不回 → 不换（``no_u``／``u_mismatch``）。
2. 新图与**同字稳定刻例**（同字、人裁来路、不含本例）的最高 NCC 不低于旧图才换；没有可比的稳定刻例 → 不换并列清单（``no_stable``）；
   新图或旧图算不出 → 不换（``no_ncc``）；新图更差 → 不换（``worse``）。
3. 换图前把旧图存档（`<out>/old_png/<旧图sha256>.png`，清单记 sha），便于回退；**缺省只出清单（干跑）**，真换要显式 `apply=True`。
"""
from __future__ import annotations

import csv
import hashlib
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from .glyph_ncc import ncc

STABLE_MAX = 30          # 每例最多拿多少个同字稳定刻例比
COLS = ["key", "char", "u", "verdict", "reason", "ncc_old", "ncc_new", "old_sha256", "new_sha256", "n_stable"]
_IID = re.compile(r"^v2:(?P<cell>[^:]+:\d+:\d+:\d+[a-z]*)$")


def sha(b: bytes | None) -> str:
    return hashlib.sha256(b).hexdigest() if b else ""


def _decode(png: bytes):
    import cv2
    import numpy as np
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)


def stable_pngs(conn, iid: str, char: str, limit: int = STABLE_MAX) -> list[bytes]:
    """同字稳定刻例图：同字头、人裁来路（admissions.provenance 以 human 开头）、不含本例。"""
    rows = conn.execute(
        "SELECT i.patch_png FROM exemplars e JOIN glyphs g ON g.glyph_id=e.glyph_id "
        "JOIN instances i ON i.instance_id=e.instance_id "
        "JOIN admissions a ON a.instance_id=e.instance_id "
        "WHERE g.char=? AND e.instance_id<>? AND a.provenance LIKE 'human%' AND i.patch_png IS NOT NULL LIMIT ?",
        (char, iid, limit)).fetchall()
    return [bytes(r[0]) for r in rows]


def judge(conn, row: dict, *, cell_of_u, canon=None) -> dict:
    """一行 `{key（实例号）, char, u, png（新图）, bbox}` → 判定行（verdict=refresh|block）。不改库。"""
    iid = row["key"]
    out = {"key": iid, "char": row.get("char", ""), "u": row.get("u") or "", "verdict": "block", "reason": "",
           "ncc_old": "", "ncc_new": "", "old_sha256": "", "new_sha256": sha(row.get("png")), "n_stable": 0}
    m = _IID.match(iid)
    u = row.get("u")
    if not u or not m:
        out["reason"] = "no_u"
        return out
    cur = cell_of_u(u)
    if not cur or cur != m["cell"]:
        out["reason"] = "u_mismatch"
        return out
    r = conn.execute("SELECT patch_png FROM instances WHERE instance_id=?", (iid,)).fetchone()
    if r is None or not r[0]:
        out["reason"] = "no_instance"
        return out
    old = bytes(r[0])
    out["old_sha256"] = sha(old)
    char = row.get("char") or ""
    stable = stable_pngs(conn, iid, char) if char else []
    out["n_stable"] = len(stable)
    if not stable:
        out["reason"] = "no_stable"
        return out
    new_img = _decode(row["png"])
    if new_img is None:
        out["reason"] = "no_ncc"
        return out
    if canon is None:                      # 入库口径：refresh_instance_patch 存的就是 to_canonical 之后的图，ncc 的「墨」按它算
        from .._cv import to_canonical as canon
    new_img = canon(new_img)
    old_img = _decode(old)
    s_imgs = [_decode(p) for p in stable]

    def best(x):
        v = [ncc(x, s) for s in s_imgs if s is not None]
        v = [t for t in v if t is not None]
        return max(v) if v else None
    o, n = best(old_img), best(new_img)
    out["ncc_old"], out["ncc_new"] = "" if o is None else o, "" if n is None else n
    if o is None or n is None:
        out["reason"] = "no_ncc"
    elif n < o:
        out["reason"] = "worse"
    else:
        out["verdict"], out["reason"] = "refresh", "ok"
    return out


def run(db_path, rows: list[dict], *, cell_of_u, apply: bool = False, out_dir=None, canon=None) -> list[dict]:
    """守卫换图。缺省干跑（只出清单）；`apply=True` 才对判定 refresh 的行调 `refresh_instance_patch`，并先存旧图。
    返回判定行；`out_dir` 给了就写 `refresh_plan.tsv`（和旧图存档）。"""
    res = []
    with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as c:
        for r in rows:
            res.append(judge(c, r, cell_of_u=cell_of_u, canon=canon))
    if apply:
        from .._cv import GlyphDB
        od = Path(out_dir) if out_dir else None
        if od is None:
            raise ValueError("apply 要给 out_dir：旧图要存档才能回退")
        (od / "old_png").mkdir(parents=True, exist_ok=True)
        db = GlyphDB(db_path)
        try:
            by = {r["key"]: r for r in rows}
            for j in res:
                if j["verdict"] != "refresh":
                    continue
                old = db.conn.execute("SELECT patch_png FROM instances WHERE instance_id=?", (j["key"],)).fetchone()[0]
                (od / "old_png" / f"{sha(bytes(old))}.png").write_bytes(bytes(old))
                db.refresh_instance_patch(j["key"], by[j["key"]]["png"], bbox=by[j["key"]].get("bbox"))
                j["verdict"] = "refreshed"
        finally:
            db.close()
    if out_dir:
        od = Path(out_dir)
        od.mkdir(parents=True, exist_ok=True)
        with open(od / "refresh_plan.tsv", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, COLS, delimiter="\t")
            w.writeheader()
            w.writerows({k: j.get(k, "") for k in COLS} for j in res)
    return res
