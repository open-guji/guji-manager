"""字符正则、异体关系图与单字替换四分类（严格互斥）。"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

# BMP + Ext A–J（含 Unicode 17.0 Ext-J U+323B0–U+33479）+ 兼容字 + PUA + 占位符
CJK_RE = re.compile(r"[\u3400-\u9fff\uF900-\uFAFF\U00020000-\U0003347f\ue000-\uf8ff□〓▣]")

# 2026-12-31 统一占位符：□ 阙字(lacuna)、▣ 图片字(fig)、〓 Unicode 未收字(unk)
PLACEHOLDERS: frozenset[str] = frozenset({"□", "〓", "▣"})
JI_YI_SI: frozenset[str] = frozenset({"己", "已", "巳"})

# 经核实的语义易混字对：严禁混作异体字
DEFAULT_NON_VARIANTS: frozenset[frozenset[str]] = frozenset(
    frozenset((a, b))
    for a, b in (
        ("傳", "傅"),
        ("曰", "日"),
        ("入", "人"),
        ("土", "士"),
        ("末", "未"),
        ("宮", "官"),
        ("宫", "官"),
        ("間", "問"),
        ("剌", "刺"),
        ("予", "子"),
        ("已", "己"),
        ("已", "巳"),
        ("己", "巳"),
    )
)

# 常见刻本旧字形 / 兼容字异体对（部分未被 Unihan 收录）
WOODBLOCK_VARIANTS: tuple[tuple[str, str], ...] = (
    ("卷", "巻"), ("徴", "徵"), ("㝷", "尋"), ("𡬶", "尋"), ("𡬶", "㝷"),
    ("每", "毎"), ("渉", "涉"), ("會", "㑹"), ("䇿", "策"), ("歩", "步"),
    ("增", "増"), ("鳳", "鳯"), ("濂", "濓"), ("廉", "亷"), ("寇", "冦"),
    ("靑", "青"), ("淸", "清"), ("㕘", "叅"), ("微", "㣲"), ("祖", "袓"),
    ("搜", "捜"), ("䧟", "陷"), ("鄕", "鄉"), ("黃", "黄"), ("寶", "寳"),
    ("別", "别"), ("刊", "刋"), ("晚", "晩"), ("緒", "緖"), ("刪", "删"),
    ("出", "岀"), ("宮", "宫"), ("虛", "虚"), ("橫", "横"), ("類", "𩔖"),
    ("𠮓", "變"), ("𥨥", "竄"), ("𨽾", "𨽻"), ("𨽾", "隷"), ("𢑱", "彛"),
    ("𡚱", "妃"), ("𤰞", "卑"), ("𤼵", "發"), ("𫎇", "䝉"), ("獲", "𫉬"),
)


def is_pua(ch: str) -> bool:
    cp = ord(ch)
    return 0xE000 <= cp <= 0xF8FF or cp >= 0xF0000


def is_ext(ch: str) -> bool:
    return ord(ch) >= 0x20000


def load_opencc() -> list[Any]:
    try:
        from opencc import OpenCC  # type: ignore
    except Exception:
        return []
    out = []
    for cfg in ("t2s", "s2t", "t2tw", "t2hk"):
        try:
            out.append(OpenCC(cfg))
        except Exception:
            pass
    return out


def _iter_pairs_from_json(path: Path) -> list[tuple[str, str]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw if isinstance(raw, list) else raw.get("pairs", [])
    out: list[tuple[str, str]] = []
    for entry in items:
        if isinstance(entry, dict):
            pair = entry.get("pair")
        else:
            pair = entry
        if isinstance(pair, (list, tuple)) and len(pair) == 2 and all(isinstance(x, str) and len(x) == 1 for x in pair):
            out.append((pair[0], pair[1]))
        elif isinstance(pair, str) and len(pair) == 2:
            out.append((pair[0], pair[1]))
    return out


def build_variant_graph(
    unihan_path: Path | None = None,
    ledger_path: Path | None = None,
    non_var_path: Path | None = None,
    extra_var_path: Path | None = None,
    *,
    use_gm_dicts: bool = True,
) -> tuple[dict[str, set[str]], set[frozenset[str]]]:
    """构建无向异体关系邻接表与禁用语义字对集合。"""
    non_vars: set[frozenset[str]] = set(DEFAULT_NON_VARIANTS)

    gm_extra_pairs: list[tuple[str, str]] = []
    if use_gm_dicts:
        try:
            from .. import near_pairs

            non_vars |= set(near_pairs.non_variant_pairs())
            for pr in near_pairs.extra_variant_pairs():
                if len(pr) == 2:
                    a, b = tuple(pr)
                    gm_extra_pairs.append((a, b))
        except Exception:
            # 脱离 manager 配置或环境缺省时仍可独立运行
            pass

    if non_var_path and non_var_path.exists():
        for a, b in _iter_pairs_from_json(non_var_path):
            non_vars.add(frozenset((a, b)))

    adj: dict[str, set[str]] = defaultdict(set)

    def add_edge(a: str, b: str) -> None:
        if not a or not b or a == b:
            return
        if frozenset((a, b)) in non_vars:
            return
        adj[a].add(b)
        adj[b].add(a)

    for a, b in WOODBLOCK_VARIANTS:
        add_edge(a, b)
    for a, b in gm_extra_pairs:
        add_edge(a, b)

    if unihan_path and unihan_path.exists():
        for line in unihan_path.read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 3 or not parts[0].startswith("U+"):
                continue
            try:
                a = chr(int(parts[0][2:], 16))
            except ValueError:
                continue
            for tok in parts[2].split():
                cp_s = tok.split("<")[0]
                if cp_s.startswith("U+"):
                    try:
                        b = chr(int(cp_s[2:], 16))
                        add_edge(a, b)
                    except ValueError:
                        pass

    if ledger_path and ledger_path.exists():
        data = json.loads(ledger_path.read_text(encoding="utf-8"))
        groups = data.get("groups", data) if isinstance(data, dict) else data
        if isinstance(groups, dict):
            for k, v in groups.items():
                chars = list(k) if len(k) > 1 else []
                if isinstance(v, dict):
                    for key in ("members", "variants", "forms", "chars"):
                        vals = v.get(key)
                        if isinstance(vals, list):
                            chars.extend(x for x in vals if isinstance(x, str) and len(x) == 1)
                for i in range(len(chars)):
                    for j in range(i + 1, len(chars)):
                        add_edge(chars[i], chars[j])

    if extra_var_path and extra_var_path.exists():
        for a, b in _iter_pairs_from_json(extra_var_path):
            add_edge(a, b)

    return adj, non_vars


def are_variants(
    a: str,
    b: str,
    adj: dict[str, set[str]],
    non_vars: set[frozenset[str]],
    ccs: list[Any],
) -> bool:
    if frozenset((a, b)) in non_vars:
        return False
    if b in adj.get(a, ()):
        return True
    if adj.get(a, set()) & adj.get(b, set()):
        return True
    for cc in ccs:
        ca, cb = cc.convert(a), cc.convert(b)
        if ca == b or cb == a or (ca and ca == cb):
            return True
    return False


def classify_substitution(
    ca: str,
    cb: str,
    adj: dict[str, set[str]],
    non_vars: set[frozenset[str]],
    ccs: list[Any],
) -> str:
    """将单字替换归入严格互斥的四类之一。"""
    if ca in JI_YI_SI and cb in JI_YI_SI:
        return "JI_YI_SI"
    if ca in PLACEHOLDERS or cb in PLACEHOLDERS or is_pua(ca) or is_pua(cb):
        return "UNICODE_MISSING"
    if are_variants(ca, cb, adj, non_vars, ccs):
        return "VARIANT"
    if is_ext(ca) or is_ext(cb):
        return "UNICODE_MISSING"
    return "TYPO_OR_TEXT_DIFF"
