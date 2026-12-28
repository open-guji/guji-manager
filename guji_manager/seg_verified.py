"""切分线「看过图、切分没错」的列清单（seg-verified）：书仓里的 `<书仓>/seg-verified/<册>.txt`（GM2 12-28，WYG 提；GM4 复核后定格式）。

文件头（四行必填，缺一项整册作废）：
    # 包标签=<标签>          必须＝本次用的产物包标签
    # 核对人=<线名或角色>      如「晋书线」，不写人名账号
    # 日期=YYYY-MM-DD
    # 依据=人看图|AI看图      AI 看图的在 summary 里单独计数
之后每行：`页:列 # <结论> [自由说明]`（也可 `页:列:行`）。结论是枚举：
    切分无误   → 扣掉该列（格）的 seg_defect
    切分有误／看不清／待复核 → 记录但照拦（不扣）
    其他写法   → 整册作废（不认识的结论不猜）
只影响 seg_defect 的计数，不影响放行，也不影响 seg_page_unaligned／seg_col_unaligned／evict_recheck。
没写头、标签不符、格式错、读不到，一律当没有清单并写明原因，不抛错。没有清单的书结果不变。
产物根目录旧文件 `<册>/seg-verified.txt` 行为不动（另有读法）。
"""
from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from pathlib import Path

_HDR_RE = re.compile(r"^#\s*(包标签|核对人|日期|依据)\s*=\s*(.+?)\s*$")
_KEY_RE = re.compile(r"^\d+:\d+(:\d+[ab]?)?$")
OK_VERDICT = "切分无误"
NOT_OK_VERDICTS = ("切分有误", "看不清", "待复核")
BASES = ("人看图", "AI看图")
_HEADERS = ("包标签", "核对人", "日期", "依据")


@dataclass
class SegVerified:
    cells: set[str] | None = None        # None＝没有书仓清单（回到产物根旧文件的读法）
    notes: list[str] = field(default_factory=list)
    source: str = ""                     # "repo" | "legacy" | ""
    n_lines: int = 0
    meta: dict = field(default_factory=dict)      # 核对人、日期、依据
    kept: list[str] = field(default_factory=list)  # 记录了但不扣的行（切分有误／看不清／待复核）


def _candidates(ws: Path, book: str) -> list[Path]:
    b = str(book).strip()
    names = {b, b.zfill(3), str(int(b)) if b.isdigit() else b}
    return [Path(ws) / "seg-verified" / f"{n}.txt" for n in sorted(names)]


def parse(text: str, label: str | None) -> tuple[set[str] | None, str, dict, list[str]]:
    """解析书仓清单；返回 (扣除的格集合或 None, 原因, 头信息, 不扣的行)。None 时原因写明为什么不用。"""
    lines = [ln.rstrip() for ln in text.splitlines()]
    hdr: dict[str, str] = {}
    body: list[tuple[int, str]] = []
    for i, ln in enumerate(lines, 1):
        if not ln.strip():
            continue
        m = _HDR_RE.match(ln.strip())
        if m and not body and m[1] not in hdr:
            hdr[m[1]] = m[2]
            continue
        body.append((i, ln))
    miss = [h for h in _HEADERS if not hdr.get(h)]
    if miss:
        return None, "文件头缺 " + "、".join(f"「# {h}=…」" for h in miss) + "，整册作废", hdr, []
    if not label:
        return None, f"没拿到当前包标签（清单写的是 {hdr['包标签']}），当没有清单", hdr, []
    if hdr["包标签"] != label:
        return None, f"包标签不符（清单 {hdr['包标签']} ≠ 当前 {label}），整册清单作废", hdr, []
    try:
        _dt.date.fromisoformat(hdr["日期"])
    except ValueError:
        return None, f"日期「{hdr['日期']}」不是 YYYY-MM-DD，整册作废", hdr, []
    if hdr["依据"] not in BASES:
        return None, f"依据「{hdr['依据']}」不在 {'／'.join(BASES)} 里，整册作废", hdr, []
    out: set[str] = set()
    kept: list[str] = []
    for i, ln in body:
        if ln.strip().startswith("#"):
            continue
        key, sep, why = ln.partition("#")
        key, why = key.strip(), why.strip()
        if not _KEY_RE.match(key):
            return None, f"第 {i} 行格式错（「{ln.strip()[:30]}」应为 页:列 # 切分无误 [说明]），整册当没有清单", hdr, []
        if not why:
            return None, f"第 {i} 行（{key}）没有结论，整册当没有清单", hdr, []
        if why.startswith(OK_VERDICT):
            out.add(key)
        elif why.startswith(NOT_OK_VERDICTS):
            kept.append(key)
        else:
            return None, f"第 {i} 行（{key}）结论「{why[:12]}」不认识（只认 {OK_VERDICT}／{'／'.join(NOT_OK_VERDICTS)}），整册作废", hdr, []
    return out, "", hdr, kept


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
        cells, why, meta, kept = parse(txt, label)
        if cells is None:
            r.notes.append(f"seg-verified：{p} 不用：{why}")
            return r
        r.cells, r.source, r.n_lines, r.meta, r.kept = cells, "repo", len(cells), meta, kept
        return r
    return r
