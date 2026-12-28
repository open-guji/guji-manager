"""切分线「看过图、切分没错」的列清单（seg-verified）：书仓里的 `<书仓>/seg-verified/<册>.txt`（GM2 12-28，WYG 提）。

格式：首行 `# 包标签=<标签>`（必须＝本次用的产物包标签，否则整册清单作废）；以后每行 `页:列 # 看图结论`
（或 `页:列:行 # 看图结论`），看图结论不能空。只影响 seg_defect 等「切坏」类算法再处理的计数，不改放行。
产物根目录的旧文件 `<册>/seg-verified.txt` 照读（不要求标签）；两处都有时以书仓的为准并提示。
没写标签、标签不符、格式错、读不到，一律当没有清单并写明原因，不抛错。所有书通用，没有清单的书结果不变。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_LABEL_RE = re.compile(r"^#\s*包标签\s*=\s*(\S+)\s*$")
_KEY_RE = re.compile(r"^\d+:\d+(:\d+[ab]?)?$")


@dataclass
class SegVerified:
    cells: set[str] | None = None        # None＝没有书仓清单（回到产物根旧文件的读法）
    notes: list[str] = field(default_factory=list)
    source: str = ""                     # "repo" | "legacy" | ""
    n_lines: int = 0


def _candidates(ws: Path, book: str) -> list[Path]:
    b = str(book).strip()
    names = {b, b.zfill(3), str(int(b)) if b.isdigit() else b}
    return [Path(ws) / "seg-verified" / f"{n}.txt" for n in sorted(names)]


def parse(text: str, label: str | None) -> tuple[set[str] | None, str]:
    """解析书仓清单；返回 (格集合或 None, 原因)。None 时原因写明为什么不用。"""
    lines = [ln.rstrip() for ln in text.splitlines()]
    first = next((ln for ln in lines if ln.strip()), "")
    m = _LABEL_RE.match(first.strip())
    if not m:
        return None, "首行不是「# 包标签=<标签>」，当没有清单"
    if not label:
        return None, f"没拿到当前包标签（清单写的是 {m[1]}），当没有清单"
    if m[1] != label:
        return None, f"包标签不符（清单 {m[1]} ≠ 当前 {label}），整册清单作废"
    out: set[str] = set()
    started = False
    for i, ln in enumerate(lines, 1):
        if not ln.strip():
            continue
        if not started:
            started = True
            continue                      # 首行标签
        if ln.strip().startswith("#"):
            continue
        key, sep, why = ln.partition("#")
        key, why = key.strip(), why.strip()
        if not _KEY_RE.match(key):
            return None, f"第 {i} 行格式错（「{ln.strip()[:30]}」应为 页:列 # 看图结论），整册当没有清单"
        if not why:
            return None, f"第 {i} 行（{key}）没有看图结论，整册当没有清单"
        out.add(key)
    return out, ""


def load(ws: Path | None, book: str, label: str | None) -> SegVerified:
    """读书仓清单；读不到/无效都不抛错，原因进 notes。ws 缺省＝不查书仓。"""
    r = SegVerified()
    if ws is None:
        return r
    for p in _candidates(ws, book):
        if not p.is_file():
            continue
        try:
            txt = p.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as e:
            r.notes.append(f"seg-verified：{p.name} 读不到（{e}），当没有清单")
            return r
        cells, why = parse(txt, label)
        if cells is None:
            r.notes.append(f"seg-verified：{p} 不用：{why}")
            return r
        r.cells, r.source, r.n_lines = cells, "repo", len(cells)
        return r
    return r
