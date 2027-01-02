"""读取 book-text `default/*.char.json`（保留精确格号）与参校本（目录或单文件）。"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .classify import CJK_RE


def parse_vol_filter(vols: list[str] | None) -> set[int] | None:
    if not vols:
        return None
    out: set[int] = set()
    for spec in vols:
        for tok in spec.split(","):
            tok = tok.strip()
            if not tok:
                continue
            out.add(int(tok))
    return out or None


def load_book_default(
    book_dir: Path,
    *,
    vol_filter: set[int] | None = None,
) -> tuple[dict[str, str], dict[str, list[str]]]:
    """返回 `(def_vols, def_addrs)`，两者逐字一一对应。"""
    vols: dict[str, str] = {}
    addrs: dict[str, list[str]] = {}
    for p in sorted(book_dir.glob("*.char.json")):
        vol_raw = p.stem.split(".")[0]
        if vol_filter is not None and int(vol_raw) not in vol_filter:
            continue
        vol = vol_raw.zfill(2)
        d = json.loads(p.read_text(encoding="utf-8"))
        chars: list[str] = []
        vol_addrs: list[str] = []
        for pg in d.get("pages") or []:
            for col in pg.get("columns") or []:
                for c in col.get("cells") or []:
                    ch = c.get("c") or c.get("char") or ""
                    if ch and CJK_RE.fullmatch(ch[0]):
                        chars.append(ch[0])
                        vol_addrs.append(f"{vol}:{c.get('a', '')}")
        vols[vol] = "".join(chars)
        addrs[vol] = vol_addrs
    return vols, addrs


def load_ref_dir(ref_dir: Path, vol_keys: list[str]) -> dict[str, str]:
    """读取分册 `*.md` 目录（跳过 `## ` 标题行）。"""
    md_files = sorted(ref_dir.glob("*.md"))
    by_num: dict[int, Path] = {}
    for p in md_files:
        m = re.search(r"(\d+)", p.stem)
        if m:
            by_num[int(m.group(1))] = p
    vols: dict[str, str] = {}
    for vk in vol_keys:
        p = by_num.get(int(vk))
        if not p:
            continue
        lines = [ln for ln in p.read_text(encoding="utf-8").splitlines() if not ln.startswith("## ")]
        vols[vk] = "".join(CJK_RE.findall("\n".join(lines)))
    return vols


def load_ref_txt(ref_file: Path, def_vols: dict[str, str]) -> dict[str, str]:
    """按各册开头锚点切分单文件纯文本参校本。"""
    txt = ref_file.read_text(encoding="utf-8")
    clean = "".join(CJK_RE.findall(txt))
    keys = sorted(def_vols.keys(), key=lambda x: int(x))
    vols: dict[str, str] = {}
    pos = 0
    for idx, vk in enumerate(keys):
        dv = def_vols[vk]
        if not dv:
            continue
        anchor = dv[: min(24, len(dv))]
        found = clean.find(anchor, pos)
        if found < 0:
            anchor = dv[min(10, len(dv)) : min(34, len(dv))]
            found = clean.find(anchor, pos)
            if found >= 0:
                found = max(pos, found - 10)
        if found < 0:
            found = pos
        if idx + 1 < len(keys):
            ndv = def_vols[keys[idx + 1]]
            nfound = clean.find(ndv[: min(24, len(ndv))], found + int(len(dv) * 0.90))
            if nfound < 0:
                nfound = found + len(dv)
        else:
            nfound = len(clean)
        vols[vk] = clean[found:nfound]
        pos = nfound
    return vols
