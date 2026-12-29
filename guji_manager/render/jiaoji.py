# -*- coding: utf-8 -*-
"""校记侧表：异义形近字按文意改正、原刻字另记（用户 12-29 01:58 PST 定）。

放行事件（confirm）的载荷带 ``carved``（原刻字）与 ``carved_src``（看图读法／机器首选／库首位）时，这格书文按 ``shape``（文意字）出，
原刻字记进侧表；正文不加记号，做法同近似字侧表（``render.approx``）。同一格按时间后到覆盖：后来的放行没带 ``carved``＝撤掉校记。
只异义字对才有：异体字对照刻形录（12-28 用户定 撃擊、户戸、徳德 不统一），不出校记。
"""
from __future__ import annotations

import sys


def jiaoji_marks(book: str, log=None) -> dict[str, dict]:
    """`{格号: {"shape", "carved", "src", "basis", "batch"}}`：这本书现在仍带校记的格（后到覆盖）。``book``＝册号前缀（格号 `册:页:列:格` 的册）或空＝全部。"""
    from .._cv import EventLog
    out: dict[str, dict] = {}
    pre = f"{book}:" if book else ""
    try:
        evs = sorted((log or EventLog()).iter_all(), key=lambda e: (e.ts, e.batch, e.seq))
    except FileNotFoundError:
        return out
    for e in evs:
        if e.kind != "confirm" or e.target.unit != "cell" or not e.target.key.startswith(pre):
            continue
        p = e.payload or {}
        if p.get("v") != "confirm" or not p.get("shape"):
            continue
        c = p.get("carved")
        if isinstance(c, str) and len(c) == 1 and c != p["shape"]:
            out[e.target.key] = {"shape": str(p["shape"]), "carved": c, "src": str(p.get("carved_src") or ""),
                                 "basis": str(p.get("basis") or ""), "batch": str(e.batch or "")}
        else:
            out.pop(e.target.key, None)
    return out


def jiaoji_tsv(marks: dict[str, dict]) -> str:
    """侧表 TSV（带表头）：格号、正文字、原刻字、原刻字来源、依据、批次。"""
    def k(key):
        try:
            return tuple(int("".join(ch for ch in p if ch.isdigit()) or 0) for p in key.split(":")) + (key,)
        except ValueError:
            return (key,)
    lines = ["cell\tshape\tcarved\tcarved_src\tbasis\tbatch"]
    lines += [f"{key}\t{m['shape']}\t{m['carved']}\t{m['src']}\t{m['basis']}\t{m['batch']}" for key, m in sorted(marks.items(), key=lambda t: k(t[0]))]
    return "\n".join(lines) + "\n"


def add_parser(sub) -> None:
    p = sub.add_parser("jiaoji", help="校记侧表：按文意改正的异义形近字，列出原刻字（读事件，只读）")
    p.add_argument("--vol", default="", help="只出这一册（缺省全部）")
    p.add_argument("--out", help="写到文件（缺省打到标准输出）")


def _cmd(a) -> None:
    from pathlib import Path
    m = jiaoji_marks(a.vol)
    t = jiaoji_tsv(m)
    if a.out:
        Path(a.out).write_text(t, encoding="utf-8")
        print(f"校记侧表 {a.out}（{len(m)} 处）")
    else:
        sys.stdout.write(t)


COMMANDS = {"jiaoji": (add_parser, _cmd)}
