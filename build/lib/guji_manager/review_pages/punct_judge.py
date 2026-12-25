"""标点判断页（页型 `punct_judge`）：参校本（维基文库）与我方标点不同、机器和线上判不了的差异，逐条人判。

用户 11-15 定：标点不在审字页判，另做标点判断页。ZM 殿本 4d 剩余待判清单（类＝标点的行）是首个用户。
每条一张卡：我方上下文／维基上下文并排，差异处高亮；按钮 照维基改（y）／我方是（n）／手改（x，填目标文本）／看不清（u，放回待判）。
没判的条不算「我方是」，必须逐条点过才能翻页（gate），翻页不会替没点的条认下。

输入 tsv（ZM 清单同列）：类 册 格位 维 子类 我方 维基 我方上下文 维基上下文 状态 依据；只收 类＝标点 的行。
结果 `punct-judge-apply`：写判定 tsv（册 格位 维 子类 我方 维基 判 手改目标 备注），同时按 ZM `apply.py` 的两种判定表
各出一份（`<out>.book.tsv`＝书名号：册 格位 维基跨度 判 备注；`<out>.pt.tsv`＝点号/引号：册 格位 子类 我方→维基 判 备注 手改目标），
x 的手改目标文本写在备注之后（setrange.py 的「目标文本」，从该格位字起、写到下一个不动的字为止）。
"""
from __future__ import annotations

import csv
from pathlib import Path

FIELDS = ("类", "册", "格位", "维", "子类", "我方", "维基", "我方上下文", "维基上下文", "状态", "依据")
JUDGE = {"wiki": "y", "ours": "n", "edit": "x", "unclear": "u"}


def read_items(path, status: str | None = None) -> list[dict]:
    """ZM 待判清单 tsv → items。只收 类＝标点；status 给了就只收该状态（缺省全收）。重复键加 #n 后缀保证 id 唯一。"""
    rows = list(csv.reader(Path(path).read_text(encoding="utf-8").splitlines(), delimiter="\t"))
    if not rows:
        return []
    head = rows[0]
    if tuple(head[:len(FIELDS)]) != FIELDS:
        raise SystemExit(f"表头不对：要 {'/'.join(FIELDS)}，得到 {'/'.join(head)}")
    items, seen = [], {}
    for r in rows[1:]:
        r = (r + [""] * len(FIELDS))[:len(FIELDS)]
        d = dict(zip(FIELDS, r))
        if d["类"] != "标点" or (status and d["状态"] != status):
            continue
        base = f"{d['册']}:{d['格位']}:{d['维']}"
        n = seen[base] = seen.get(base, 0) + 1
        items.append({"id": base if n == 1 else f"{base}#{n}", "vol": d["册"], "cell": d["格位"], "dim": d["维"],
                      "sub": d["子类"], "ours": d["我方"], "wiki": d["维基"], "ctx_ours": d["我方上下文"],
                      "ctx_wiki": d["维基上下文"], "basis": d["依据"]})
    return items


def apply_results(docs: list[dict]) -> list[dict]:
    """结果文档 → 已判的条 [{id, vol, cell, dim, sub, ours, wiki, j(y/n/x/u), text, note}]；没点的条不出。"""
    from .results import flatten
    rows = []
    for i, r in sorted(flatten(docs).items()):
        j = JUDGE.get(r.get("v") or "")
        if not j:
            continue
        rows.append({"id": i, **{k: r.get(k) or "" for k in ("vol", "cell", "dim", "sub", "ours", "wiki")},
                     "j": j, "text": (r.get("text") or "").strip() if j == "x" else "", "note": r.get("note") or ""})
    return rows


def write_outputs(rows: list[dict], out) -> dict:
    """主表＋ZM apply.py 两份判定表。x 没填目标文本的改记 u（不写半截），返回计数。"""
    out = Path(out)
    for r in rows:
        if r["j"] == "x" and not r["text"]:
            r["j"] = "u"
            r["note"] = (r["note"] + " 手改没填目标文本").strip()
    t = lambda s: str(s).replace("\t", " ").replace("\n", " ")
    out.write_text("册\t格位\t维\t子类\t我方\t维基\t判\t手改目标\t备注\n" + "".join(
        "\t".join(t(r[k]) for k in ("vol", "cell", "dim", "sub", "ours", "wiki", "j", "text", "note")) + "\n" for r in rows),
        encoding="utf-8")
    book = [r for r in rows if r["dim"] == "书名号"]
    pt = [r for r in rows if r["dim"] != "书名号"]
    out.with_suffix(".book.tsv").write_text("".join(
        f"{r['vol']}\t{r['cell']}\t{t(r['wiki'])}\t{r['j']}\t{t(r['note'])}\n" for r in book), encoding="utf-8")
    out.with_suffix(".pt.tsv").write_text("".join(
        f"{r['vol']}\t{r['cell']}\t{r['sub']}\t{t(r['ours'])}→{t(r['wiki'])}\t{r['j']}\t{t(r['note'])}\t{t(r['text'])}\n"
        for r in pt), encoding="utf-8")
    cnt = {k: sum(1 for r in rows if r["j"] == k) for k in "ynxu"}
    return {"total": len(rows), **cnt}
