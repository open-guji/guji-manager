"""实体朝代审页（页型 `entity_dynasty`）：A12 无朝代人物（GUJI-831 选项 C）抽样审表 → 逐条人判。

AI 推定的朝代只作参考，与依据、把握档一起显示；由人逐条判：采纳（对）／改为（选朝代）／非人物／外国人／无法判。
**不写库**：结果只出判定 tsv，要不要入库由用户另定。
输入 tsv（审表200.tsv 同列）：序 来源类 实体id 名 推定朝代 依据 把握 备注 所系Work及著录 用户审 用户批注。
"""
from __future__ import annotations

import csv
from pathlib import Path

FIELDS = ("序", "来源类", "实体id", "名", "推定朝代", "依据", "把握", "备注", "所系Work及著录")
JUDGE = {"adopt": "对", "edit": "改为", "nonperson": "非人物", "foreign": "外国人", "unknown": "无法判"}
SRC = {"none": "无来源", "wa": "Work作者位", "siku": "殿本总目", "zgjz": "古籍总目", "qtw": "全唐文", "other": "其他"}


def _flag(name: str, note: str, guess: str) -> str:
    t = note + guess
    if "撤档" in t or "非人" in t or "机构／斋号" in t or "机构/斋号" in t:
        return "nonperson"
    if "外国" in t or "非中国朝代" in t:
        return "foreign"
    if "疑并" in t or "疑异写" in t or "去重" in t:
        return "variant"
    return ""


def read_items(path) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8-sig").splitlines()
    rows = list(csv.reader(text, delimiter="\t"))
    if tuple(rows[0][:len(FIELDS)]) != FIELDS:
        raise SystemExit(f"表头不对：要 {'/'.join(FIELDS)}，得到 {'/'.join(rows[0])}")
    items = []
    for r in rows[1:]:
        r = (r + [""] * len(FIELDS))[:len(FIELDS)]
        d = dict(zip(FIELDS, r))
        items.append({"id": d["实体id"], "n": d["序"], "src": SRC.get(d["来源类"], d["来源类"]), "name": d["名"],
                      "guess": d["推定朝代"], "basis": d["依据"], "conf": d["把握"], "note": d["备注"],
                      "work": d["所系Work及著录"], "flag": _flag(d["备注"], d["备注"], d["推定朝代"])})
    return items


def apply_results(docs: list[dict]) -> list[dict]:
    from .results import flatten
    rows = []
    for i, r in sorted(flatten(docs).items()):
        j = JUDGE.get(r.get("v") or "")
        if not j:
            continue
        rows.append({"id": i, "name": r.get("name") or "", "guess": r.get("guess") or "", "j": j,
                     "dyn": (r.get("dyn") or "").strip() if r.get("v") == "edit" else "", "note": r.get("note") or ""})
    return rows


def write_outputs(rows: list[dict], out) -> dict:
    out = Path(out)
    st: dict = {}
    for r in rows:
        if r["j"] == "改为" and not r["dyn"]:
            r["j"] = "无法判"
        st[r["j"]] = st.get(r["j"], 0) + 1
    out.write_text("实体id\t名\tAI推定\t判\t改为朝代\t备注\n" + "".join(
        f"{r['id']}\t{r['name']}\t{r['guess']}\t{r['j']}\t{r['dyn']}\t{r['note']}\n" for r in rows), encoding="utf-8")
    st["total"] = len(rows)
    return st
