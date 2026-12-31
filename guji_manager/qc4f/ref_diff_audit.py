"""4f-4（4d）：独立参校本（如 `wyg-cd` / Wikisource）逐卷对齐，专查 `□` 缺字恢复与罕见孤立替换。"""

from __future__ import annotations

import difflib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

LACUNA_CHARS = {"□", "〓", "▣"}
_CJK_RE = re.compile(r"[\u3400-\u9fff\u20000-\u323af□〓▣]")


def _extract_stream_from_char_json(char_data: dict[str, Any]) -> tuple[list[str], list[tuple[str, str | None]]]:
    """从 `book-text` `*.char.json` 提取纯字符流与对应的 `(cell_key, u)`（兼容 dict 与 v0.6 list）。"""
    chars: list[str] = []
    meta: list[tuple[str, str | None]] = []
    pages = char_data.get("pages") or {}
    if isinstance(pages, dict):
        page_iter = list(pages.items())
    elif isinstance(pages, list):
        page_iter = [
            (str(p.get("page") if p.get("page") is not None else p.get("id") or i), p)
            for i, p in enumerate(pages, 1)
            if isinstance(p, dict)
        ]
    else:
        return chars, meta
    for page_id, page_obj in page_iter:
        cols = page_obj.get("cols") or page_obj.get("columns") or {}
        if isinstance(cols, dict):
            for col_id, col_obj in cols.items():
                cells = col_obj.get("cells") if isinstance(col_obj, dict) else col_obj
                if isinstance(cells, dict):
                    for idx, c in cells.items():
                        ch = (c.get("c") or c.get("char") or c.get("text") or "") if isinstance(c, dict) else str(c)
                        u = str(c["u"]) if isinstance(c, dict) and c.get("u") not in (None, "") else None
                        key = str(c.get("a") or f"{page_id}:{col_id}:{idx}") if isinstance(c, dict) else f"{page_id}:{col_id}:{idx}"
                        if ch and _CJK_RE.fullmatch(ch[0]):
                            chars.append(ch[0])
                            meta.append((key, u))
        elif isinstance(cols, list):
            for col_obj in cols:
                col_id = col_obj.get("col") if col_obj.get("col") is not None else col_obj.get("id")
                for pos, c in enumerate(col_obj.get("cells") or [], 1):
                    if not isinstance(c, dict):
                        continue
                    ch = c.get("c") or c.get("char") or c.get("text") or ""
                    u = str(c["u"]) if c.get("u") not in (None, "") else None
                    idx = c.get("idx") if c.get("idx") is not None else (c.get("id") or pos)
                    key = str(c.get("a") or f"{page_id}:{col_id}:{idx}")
                    if ch and _CJK_RE.fullmatch(ch[0]):
                        chars.append(ch[0])
                        meta.append((key, u))
    return chars, meta


def _extract_ref_chars(text: str) -> str:
    """从参校本 Markdown/纯文本提取汉字流（去除空白、标点、标题符号）。"""
    return "".join(m.group(0) for m in _CJK_RE.finditer(text))


def diff_volume_streams(
    vol: str,
    bt_chars: str,
    ref_chars: str,
    bt_meta: list[tuple[str, str | None]] | None = None,
    *,
    ctx: int = 2,
) -> tuple[list[dict[str, Any]], int, int]:
    """纯函数：对齐单册书文流与参校本流，提取单字替换候选（含 `LACUNA_RECOVER`）。

    返回 `(candidates, matched_chars, total_bt_chars)`。
    """
    sm = difflib.SequenceMatcher(a=bt_chars, b=ref_chars, autojunk=False)
    matched = 0
    cands: list[dict[str, Any]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            matched += i2 - i1
            continue
        if tag == "replace" and (i2 - i1) == 1 and (j2 - j1) == 1:
            left_ok = i1 >= ctx and j1 >= ctx and bt_chars[i1 - ctx : i1] == ref_chars[j1 - ctx : j1]
            right_ok = (
                i2 + ctx <= len(bt_chars)
                and j2 + ctx <= len(ref_chars)
                and bt_chars[i2 : i2 + ctx] == ref_chars[j2 : j2 + ctx]
            )
            if not (left_ok and right_ok):
                continue
            src_ch = bt_chars[i1]
            ref_ch = ref_chars[j1]
            if ref_ch in LACUNA_CHARS:
                continue
            kind = "LACUNA_RECOVER" if src_ch in LACUNA_CHARS else "ISOLATED_SUB"
            key, u = (bt_meta[i1] if bt_meta and i1 < len(bt_meta) else (f"{vol}:pos{i1}", None))
            cands.append(
                {
                    "vol": vol,
                    "cell_key": key,
                    "u": u or "",
                    "kind": kind,
                    "bt_char": src_ch,
                    "ref_char": ref_ch,
                    "context": bt_chars[max(0, i1 - 3) : min(len(bt_chars), i2 + 3)],
                }
            )
    return cands, matched, len(bt_chars)


def classify_ref_candidates(
    all_cands: list[dict[str, Any]],
    *,
    rare_max_freq: int = 3,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """按全书字对频次过滤出 `LACUNA_RECOVER` 与罕见孤立替换（`pair_freq <= rare_max_freq`）。"""
    pair_freq: Counter[tuple[str, str]] = Counter(
        (c["bt_char"], c["ref_char"]) for c in all_cands if c["kind"] == "ISOLATED_SUB"
    )
    selected: list[dict[str, Any]] = []
    lacuna_cnt = 0
    rare_cnt = 0
    all_sub_cnt = 0
    for c in all_cands:
        if c["kind"] == "LACUNA_RECOVER":
            lacuna_cnt += 1
            selected.append({**c, "pair_freq": 0})
        else:
            all_sub_cnt += 1
            freq = pair_freq[(c["bt_char"], c["ref_char"])]
            if freq <= rare_max_freq:
                rare_cnt += 1
                selected.append({**c, "pair_freq": freq})
    return selected, {
        "lacuna_recover_cnt": lacuna_cnt,
        "isolated_sub_all_cnt": all_sub_cnt,
        "isolated_sub_rare_cnt": rare_cnt,
        "top_pairs": [
            {"pair": f"{a}/{b}", "count": n}
            for (a, b), n in pair_freq.most_common(15)
        ],
    }


def run_ref_diff_audit(
    bt_default_dir: Path,
    ref_dir: Path,
    *,
    rare_max_freq: int = 3,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """对目录内所有匹配的册执行 4d 参校本对照。"""
    char_files = sorted(bt_default_dir.glob("*.char.json"))
    all_cands: list[dict[str, Any]] = []
    total_matched = 0
    total_chars = 0
    vols_compared = 0

    for cf in char_files:
        vol = cf.name.removesuffix(".char.json")
        cands_names = [vol]
        if vol.isdigit():
            cands_names.extend([f"{int(vol):03d}", f"{int(vol):02d}"])
        ref_path = None
        for stem in dict.fromkeys(cands_names):
            for ext in (".md", ".txt"):
                p = ref_dir / f"{stem}{ext}"
                if p.exists():
                    ref_path = p
                    break
            if ref_path is not None:
                break
        if ref_path is None:
            continue
        char_data = json.loads(cf.read_text(encoding="utf-8"))
        chars, meta = _extract_stream_from_char_json(char_data)
        ref_text = ref_path.read_text(encoding="utf-8")
        cands, matched, n_bt = diff_volume_streams(vol, "".join(chars), _extract_ref_chars(ref_text), meta)
        all_cands.extend(cands)
        total_matched += matched
        total_chars += n_bt
        vols_compared += 1

    selected, summary = classify_ref_candidates(all_cands, rare_max_freq=rare_max_freq)
    metrics = {
        "step": "4d-ref-diff",
        "vols_compared": vols_compared,
        "total_bt_chars": total_chars,
        "matched_chars": total_matched,
        "align_coverage_rate": round(total_matched / total_chars, 6) if total_chars else 0.0,
        **summary,
    }
    return selected, metrics
