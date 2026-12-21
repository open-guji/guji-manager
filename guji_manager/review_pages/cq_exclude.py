"""出字审页／形近字页取格时，默认排除 cut-gate 分 ≥0.5 的格（P-SEG／P-MISS：切分疑似错的格，点了也白点）。

WYG 12-20 复盘（P0-E）：三国志线判据——cut-gate（cv `scripts/cellq_scan.py`，cellq_v1 网络）对格给 foreign／trunc／merge／split 四项分，
最大项 ≥0.5 的格，待审里叫 P-SEG（待审原因本就是 seg_*）或 P-MISS（待审原因不是 seg_*、旧口径漏的切分疑似）；
放行里 ≥0.8 的格抽看约一二成真错。这些格不该上字形快审页、少见字页、形近字页：卡图本身就是坏切分，用户看到的「几乎都带边框」就是这类。

数据放在工作区 `seg-hardgate/cq/<册>.tsv`（cellq_scan 的输出，列 page／col／slot／sub／foreign／trunc／merge／split／max／manual；
扫描一册约 3–4 分钟 CPU，`--min 0.3` 即可）。manual 非空＝人钉过的格，不排除。
没有某册的 cq 文件：不排除、并在 stderr 大声提示（不静默放过）。`--no-cq-exclude` 明确关；`--cq-min` 改阈值（缺省 0.5）。
"""
from __future__ import annotations

import csv
from pathlib import Path

CQ_MIN = 0.5


def cq_dir(ws) -> Path:
    return Path(ws) / "seg-hardgate" / "cq"


def _vol_files(ws, vol: str) -> list[Path]:
    from .. import volkey
    names = [vol]
    try:
        names += [volkey.r2_key(vol), volkey.r2_key(vol, 3)]
    except ValueError:
        pass
    d = cq_dir(ws)
    return [d / f"{n}.tsv" for n in dict.fromkeys(names) if (d / f"{n}.tsv").exists()]


def load(path, min_cq: float = CQ_MIN) -> dict[str, float]:
    """cellq_scan tsv → {页:列:格[sub]: 最大分}，只留 max≥min_cq 且 manual 为空的格。"""
    out: dict[str, float] = {}
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            try:
                mx = float(r.get("max") or 0)
            except ValueError:
                continue
            if mx >= min_cq and not (r.get("manual") or "").strip():
                out[f"{r['page']}:{r['col']}:{r['slot']}{r.get('sub') or ''}"] = mx
    return out


def exclude_items(items: list[dict], ws, min_cq: float = CQ_MIN, say=print) -> tuple[list[dict], dict]:
    """按格号 `册:页:列:格` 撤掉 cq≥min_cq 的项。→ (留下的项, {excluded, vols_scanned, vols_missing})。ws 空＝不查。"""
    st = {"excluded": 0, "vols_scanned": [], "vols_missing": [], "min_cq": min_cq}
    if not ws or not items:
        return items, st
    hit: dict[str, dict[str, float]] = {}
    for vol in sorted({str(r["id"]).split(":")[0] for r in items if r.get("id") and str(r["id"]).count(":") >= 3}):
        fs = _vol_files(ws, vol)
        if not fs:
            st["vols_missing"].append(vol)
            continue
        hit[vol] = load(fs[0], min_cq)
        st["vols_scanned"].append(vol)
    keep = []
    for r in items:
        cid = str(r.get("id", ""))
        v, _, rest = cid.partition(":")
        if v in hit and rest in hit[v]:
            st["excluded"] += 1
            continue
        keep.append(r)
    if st["vols_missing"]:
        say(f"⚠ 没有 cut-gate 扫描（{cq_dir(ws)}/<册>.tsv）的册：{'、'.join(st['vols_missing'])}——这些册的 P-MISS／P-SEG 格没排除；"
            "先跑 cv scripts/cellq_scan.py（--min 0.3）把结果放到上面路径，或 --no-cq-exclude 明确不排除")
    if st["excluded"]:
        say(f"按 cut-gate≥{min_cq} 排除 {st['excluded']} 格（册 {'、'.join(st['vols_scanned'])}）")
    return keep, st
