"""刻例图换图守卫（GM2 12-22，CV4/CV0）：给 cv `GlyphDB.refresh_instance_patch` 套一层，**换图一律过这里**。

背景：殿本 12-06 两批刷新按「库标＝现格文本」找格取图，文本对位错一位就把邻格的字换进来，换错 125 个刻例
（ai-team domain/CV/CV4/殿本字形库陈旧刻例-2026-12-21/刻例图被换错-根因-1222.md）。`refresh_instance_patch` 本身无任何校验。

守卫三条：
1. 按 u 取格：每行要带 `u`，且调用方给的 `cell_of_u(u)`（身份账现行格号）与实例号的格号一致；没有 u／对不回 → 不换（``no_u``／``u_mismatch``）。
2. 新图与**同字稳定刻例**（同字、人裁来路、不含本例、不含 12-06 两批刷过的实例；可用 `ref_png` 改取钉住快照里的原图）的最高 NCC 不低于旧图才换；没有可比的稳定刻例 → 不换并列清单（``no_stable``）；
   新图或旧图算不出 → 不换（``no_ncc``）；新图更差 → 不换（``worse``）。
3. 换图前把旧图存档（`<out>/old_png/<旧图sha256>.png`，清单记 sha），便于回退；**缺省只出清单（干跑）**，真换要显式 `apply=True`。
"""
from __future__ import annotations

from ..feedback.levels import HUMAN_PROV_SQL

import csv
import hashlib
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from .glyph_ncc import ncc

MIN_STABLE = 3          # 同字稳定刻例少于这么多个就不比（参照太少不可靠：殿本 130 条验证里 7 条错图都只有 1–2 个参照而漏过）→ no_stable
STABLE_MAX = 30          # 每例最多拿多少个同字稳定刻例比
COLS = ["key", "char", "u", "verdict", "reason", "ncc_old", "ncc_new", "old_sha256", "new_sha256", "n_stable"]
_IID = re.compile(r"^v2:(?P<cell>[^:]+:\d+:\d+:\d+[a-z]*)$")


def sha(b: bytes | None) -> str:
    return hashlib.sha256(b).hexdigest() if b else ""


def _decode(png: bytes):
    import cv2
    import numpy as np
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)


# 殿本 12-06 两批刷图（ZM-切分，instance.updated_at 落在这两小时）刷坏了一批同字刻例，不能再当参照。
REFRESHED_BATCHES = ("2026-12-06T11", "2026-12-06T21")


def stable_pngs(conn, iid: str, char: str, limit: int = STABLE_MAX, *, exclude_prefixes=REFRESHED_BATCHES,
                ref_png=None) -> list[bytes]:
    """同字稳定刻例图：同字头、人裁来路（admissions.provenance 以 human 开头）、不含本例，
    且 updated_at 不在 `exclude_prefixes`（12-06 两批刷过的实例，参照被刷坏会拦住正确恢复、放走错图）。
    `ref_png(instance_id)->bytes|None` 给了就用它取图（如 g24 钉住快照里的原图），取不到的实例跳过。"""
    has_ts = any(r[1] == "updated_at" for r in conn.execute("PRAGMA table_info(instances)"))
    ts = "coalesce(i.updated_at,'')" if has_ts else "''"
    rows = conn.execute(
        f"SELECT i.instance_id, i.patch_png, {ts} FROM exemplars e JOIN glyphs g ON g.glyph_id=e.glyph_id "
        "JOIN instances i ON i.instance_id=e.instance_id "
        "JOIN admissions a ON a.instance_id=e.instance_id "
        "WHERE g.char=? AND e.instance_id<>? AND " + HUMAN_PROV_SQL.format(col="a.provenance") + " AND i.patch_png IS NOT NULL "
        "ORDER BY i.instance_id", (char, iid)).fetchall()
    out: list[bytes] = []
    for r in rows:
        if any(str(r[2]).startswith(x) for x in exclude_prefixes):
            continue
        png = ref_png(r[0]) if ref_png else bytes(r[1])
        if png:
            out.append(bytes(png))
            if len(out) >= limit:
                break
    return out


def judge(conn, row: dict, *, cell_of_u, canon=None, ref_png=None) -> dict:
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
    stable = stable_pngs(conn, iid, char, ref_png=ref_png) if char else []
    out["n_stable"] = len(stable)
    if len(stable) < MIN_STABLE:
        out["reason"] = "no_stable"
        return out
    out["ncc_old"], out["ncc_new"], out["reason"] = compare(old, row["png"], stable, canon)
    if out["reason"] == "ok":
        out["verdict"] = "refresh"
    return out


def compare(old_png: bytes, new_png: bytes, stable: list[bytes], canon=None):
    """旧图、新图各与同字稳定刻例取最高 NCC：返回 (ncc_old, ncc_new, reason)；reason=ok｜worse｜no_ncc。"""
    new_img = _decode(new_png)
    if new_img is None:
        return "", "", "no_ncc"
    if canon is None:                      # 入库口径：refresh_instance_patch 存的就是 to_canonical 之后的图，ncc 的「墨」按它算
        from .._cv import to_canonical as canon
    new_img = canon(new_img)
    old_img = _decode(old_png)
    s_imgs = [_decode(p) for p in stable]

    def best(x):
        v = [ncc(x, s) for s in s_imgs if s is not None]
        v = [t for t in v if t is not None]
        return max(v) if v else None
    o, n = best(old_img), best(new_img)
    r = "no_ncc" if (o is None or n is None) else ("worse" if n < o else "ok")
    return ("" if o is None else o), ("" if n is None else n), r


def run(db_path, rows: list[dict], *, cell_of_u, apply: bool = False, out_dir=None, canon=None, ref_png=None) -> list[dict]:
    """守卫换图。缺省干跑（只出清单）；`apply=True` 才对判定 refresh 的行调 `refresh_instance_patch`，并先存旧图。
    返回判定行；`out_dir` 给了就写 `refresh_plan.tsv`（和旧图存档）。"""
    res = []
    with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as c:
        for r in rows:
            res.append(judge(c, r, cell_of_u=cell_of_u, canon=canon, ref_png=ref_png))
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
