# -*- coding: utf-8 -*-
"""book-text 新形态：`NNN.char.json`（字）＋ `NNN.cord.json`（框）＋ `NNN.norm.json`（按格位的例外）。F4 道，overview#419。

规范：guji-format `spec/01-guji-cord.md`、`spec/02-guji-char.md`，schema 在仓根 `formats/guji_{char,cord}_v0.1.schema.json`
（从 guji-format 7ad86dc 照抄，测试只读本仓）；char v0.2（`guess_c`）的 `formats/guji_char_v0.2.schema.json` 从 guji-format
0370a39（GUJI-717，guji-format#21）照抄。book-text 一侧见 `docs/ORIGINAL.md`。

入口只吃 F3 的 `guji-pages/0.1`（`NNN.pages.json`，格里带字）——**不读产物**：

- `from_pages_json(pj, zi=…, norm=…)` → `{NNN.char.json, NNN.cord.json, NNN.norm.json}`；
- `char_to_lines_md(char)` → 分行稿（spec 03 §三）；`guess_c_as_qz=True` 时与 `guji_page.to_guji_markdown`（Step9 9.1）
  逐字相同（只差阙文带推测字一处写法，见下）；
- `check(char, cord)` 核两边格位、页号、列号；`validate(obj, "char"|"cord")` 过 schema。

导出器（`output/guji_format_export.py --format char-cord`）先照旧出 pages.json，再走这里；纯转换入口是
`output/char_cord_report.py`，旧 pages.json 直接转。

**格位口径**（`keys=`）：
- `"cv"`（缺省，照 spec 02 §二）：= pages.json 的锚点 = CV 格 id 去册前缀。列是 Step3 物理列号，**空列也占号**；
  格是 Step3 slot，抬头为负、没有 0，行首排除格、列中留白格也占号。
- `"lines"`（兼容）：照 book-text `original_version.lines_slots` 数分行稿：列 = 本页第几个非空行，格从 `.`/`^`
  起数，排除格、留白、空列都不占号。wip/siku 上 T68 转出的 char 与现有 punct/entity 锚点用的是这一套。
  两套在四庫 vol02 差 841 格、vol03 差 4,000 格（主要是行首排除格与空列），选哪套待拍板（见 overview#419）。

**字段对应**（pages.json → char）：
- `c` = 格里的字；未收字取 zi.json 的近似字（没有近似字是「〓」），`zi` = IDS 或描述；
- `lacuna` = 字框 `lacuna: "unreadable"` 或页上 `lacuna_extra`；`c` 照规范写「□」。`lacuna: "defect"`（字在、
  图块切坏）不算阙文，char 里不标；
- 阙文带推测字（char v0.2 `guess_c`，GUJI-717，用户 10-20 定「录文以图为准」）= 字框 `guess` 且字是「□」——这只有
  人裁 `confirm v=damaged` 带 `guess=X` 一条来路（排除名单 evidence `guess=X` → Step7 `□` 占位 → 9.1 `□{guess=X}`）：
  `{"c": "□", "lacuna": true, "guess_c": X}`。原先写成残字 `guess: true`、`c` 写 X（阅读器出灰字 X），与「图上无字录 □」
  相反，改掉；char 里因此不再出 `guess: true`。有 `guess_c` 的册 `$schema` 写 char v0.2，没有的照旧 v0.1，逐字节不变。
  分行稿（spec 03 §三）里这格照阙文写 `[[]]`；9.1 的 lines.md 写的是 `□{guess=X}`，核往返时用 `guess_c_as_qz=True`；
- `lane` 只在推不出来时写：`solo` 总写；夹注只在格位后缀与左右不符时写（lines 口径下单边夹注一律记 `a`）；
- 列：`raised`、`lead_blank` 非 0 才写；`kind` 版心记 `banxin`、没有字的列记 `blank`，正文不写。

cord 去掉字和 CV 内部字段（`by`、`cv_id`、`o`、`runs`、`lacuna`…）；`box` 为空的版框、列、格、记号不写（cord
允许 char 里的格暂时没有框）。norm 每条 `{a, c, t, by?, why?}`，按格位 key、不带字偏移。

**图（GUJI-740，char v0.3／cord v0.2／fig v0.1，guji-format spec 09）**：

- 图片格：pages.json 的格带 `fig: {"alt": …}`（人裁 `confirm v=figure` → 排除名单理由 `figure` → `report/slots`
  → guji-page 字框 `fig`）→ char `{"a", "c": "□", "fig": <图 id>}`，不带 `lacuna`；cord 照旧在 `cells[]`；
- 插图块：`from_pages_json(figure_regions=…)`（控制台 `figure_region`，`feedback/figures.resolved_figure_regions`）→ char 在读序位置
  插一项图列 `{"col", "kind": "figure", "span", "fig", "cells": []}`，被占的列（含其上切出来的格、norm）去掉；cord 去掉
  这几列的列框、格、记号，`marks[]` 加 `{"kind": "figure", "fig", "col", "span", "box"}`；
- 两种都在 `NNN.fig.json` 记一条（`kind` inline／block，`box` 与 cord 一致）。文件字段（`sha256`、`width`、`height`）
  由 `crop_figures` 从页图裁出后填；**已有 fig.json（`prev_fig`，取 book-text 现行那份）里同页、框重叠的图沿用它的 id**
  （id 不跟格位变，spec 09 §3.2），`source: redraw` 的条目原样保留、不用裁图覆盖（只跟着改 `page`／`box`）；
- 用到图的册 char `$schema` 写 v0.3、有插图块的 cord 写 v0.2；没用到图的册逐字节不变（照旧 v0.1／v0.2，不出 fig.json）。
"""
from __future__ import annotations

from .. import _cv  # cv_repo()：本文件原在 cv 包里，按 __file__ 找 cv 仓
import copy
import json
import re
from pathlib import Path
from typing import Any

from ..util.geom import iou_xywh

CHAR_SCHEMA_URL = "https://open-guji.org/schema/char/v0.1.json"
CHAR_SCHEMA_URL_V02 = "https://open-guji.org/schema/char/v0.2.json"     # 有 guess_c（阙文带推测字）才写这一版
CHAR_SCHEMA_URL_V03 = "https://open-guji.org/schema/char/v0.3.json"     # 有图片格或图列才写这一版
CHAR_SCHEMA_URL_V04 = "https://open-guji.org/schema/char/v0.4.json"     # 有待审格（pending_reason）才写这一版（已停用）
CHAR_SCHEMA_URL_V05 = "https://open-guji.org/schema/char/v0.5.json"     # 有无法识别字（unk）才写这一版
CHAR_SCHEMA_URL_V06 = "https://open-guji.org/schema/char/v0.6.json"
CHAR_SCHEMA_URL_V07 = "https://open-guji.org/schema/char/v0.7.json"     # 有两字母子列（夹注里再夹双行小注，6ba）才写这一版     # 带字格永久编号 u（u_max、u_retired）才写这一版
NORM_SCHEMA_URL_V03 = "https://open-guji.org/schema/norm/v0.3.json"     # 带 u 的 norm（顶层改 $schema）
CHAR_SCHEMA_URL_V08 = "https://open-guji.org/schema/char/v0.8.json"     # 有叠格（一格里上下叠写两字，key 带 .1/.2）才写这一版
CHAR_SCHEMA_URL_V09 = "https://open-guji.org/schema/char/v0.9.json"     # 有表格（kind: table 短行，guji-format 12）才写这一版；由 tables.py 写
CORD_SCHEMA_URL_V05 = "https://open-guji.org/schema/cord/v0.5.json"     # 有表格单元格框才写这一版（同 char v0.9）
ANNOTATION_SCHEMA_URL = "https://open-guji.org/schema/annotation/v0.1.json"
CORD_SCHEMA_URL = "https://open-guji.org/schema/cord/v0.1.json"
CORD_SCHEMA_URL_V02 = "https://open-guji.org/schema/cord/v0.2.json"
CORD_SCHEMA_URL_V04 = "https://open-guji.org/schema/cord/v0.4.json"     # 有叠格才写这一版（同 char v0.8）
CORD_SCHEMA_URL_V03 = "https://open-guji.org/schema/cord/v0.3.json"     # 有两字母子列才写这一版（同 char v0.7）     # 有插图块（marks.figure）才写这一版
FIG_SCHEMA_URL = "https://open-guji.org/schema/fig/v0.1.json"
FIG_DEFAULT_ALT = "图形符号"           # 人定是图时没写说明（spec 09 §3.2）
UNK_DEFAULT = "无法识别"               # 人定无法识别字时没写描述
NORM_SCHEMA = "guji-norm/0.2"          # guji-format 还没有 norm 的 schema；0.1 是 F3 带字偏移 `o` 的那版
LACUNA_CHAR = "□"
PLACEHOLDER_CHARS = frozenset("□〓▣")   # 首选字不取的占位字
ZI_NO_NEAR = "〓"
_FORMATS = _cv.cv_repo() / "formats"
SCHEMA_PATHS = {"char": _FORMATS / "guji_char_v0.1.schema.json",
                "cord": _FORMATS / "guji_cord_v0.1.schema.json",
                "fig": _FORMATS / "guji_fig_v0.1.schema.json"}
CHAR_SCHEMA_FILES = {CHAR_SCHEMA_URL: SCHEMA_PATHS["char"], CHAR_SCHEMA_URL_V02: _FORMATS / "guji_char_v0.2.schema.json",
                     CHAR_SCHEMA_URL_V03: _FORMATS / "guji_char_v0.3.schema.json",
                     CHAR_SCHEMA_URL_V04: _FORMATS / "guji_char_v0.4.schema.json",
                     # v0.5 随 manager 带一份（guji-format#31 的副本），cv 的 formats/ 还没有它
                     CHAR_SCHEMA_URL_V05: Path(__file__).with_name("guji_char_v0.5.schema.json"),
                     # v0.6 与 norm v0.3 也随 manager 带（guji-format#34 的副本，字格永久编号 u）
                     CHAR_SCHEMA_URL_V06: Path(__file__).with_name("guji_char_v0.6.schema.json"),
                     # v0.7、cord v0.3 随 manager 带（guji-format 215281fb 的副本，两字母子列）
                     CHAR_SCHEMA_URL_V07: Path(__file__).with_name("guji_char_v0.7.schema.json"),
                     CHAR_SCHEMA_URL_V08: Path(__file__).with_name("guji_char_v0.8.schema.json"),
                     CHAR_SCHEMA_URL_V09: Path(__file__).with_name("guji_char_v0.9.schema.json")}
ANNOTATION_SCHEMA_FILES = {ANNOTATION_SCHEMA_URL: Path(__file__).with_name("guji_annotation_v0.1.schema.json")}
NORM_SCHEMA_FILES = {NORM_SCHEMA_URL_V03: Path(__file__).with_name("guji_norm_v0.3.schema.json")}
CORD_SCHEMA_FILES = {CORD_SCHEMA_URL: SCHEMA_PATHS["cord"], CORD_SCHEMA_URL_V02: _FORMATS / "guji_cord_v0.2.schema.json",
                     CORD_SCHEMA_URL_V03: Path(__file__).with_name("guji_cord_v0.3.schema.json"),
                     CORD_SCHEMA_URL_V04: Path(__file__).with_name("guji_cord_v0.4.schema.json"),
                     CORD_SCHEMA_URL_V05: Path(__file__).with_name("guji_cord_v0.5.schema.json")}
KEYS = ("cv", "lines")

_REGION_KINDS = ("body", "banxin", "margin")
_MARK_KINDS = ("blank", "seal", "excluded")      # pages.json 里认的；`figure` 由 regions 另加
_JZ_SUFFIX = {"jz_r": "a", "jz_l": "b"}
_KEY_RE = re.compile(r"^(\d+):(\d+):(-?[1-9]\d*)([ab]{0,2})(?:\.([1-9]))?$")


def parse_key(a: str) -> tuple[int, int, int, str]:
    m = _KEY_RE.match(a or "")
    if not m:
        raise ValueError(f"格位 key 不对：{a!r}")
    return int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)


def stack_of(a: str) -> int | None:
    """格位 key 末尾的叠格序号（`27:7:5.2` → 2；没有叠格后缀 → None）。"""
    m = _KEY_RE.match(a or "")
    return int(m.group(5)) if m and m.group(5) else None


def _col_no(col: Any) -> int | None:
    """pages.json 里列号有 `n`（整数）和 `col: "c3"`（列 id）两种写法。"""
    if col is None:
        return None
    if isinstance(col, int):
        return col
    m = re.fullmatch(r"c?(\d+)", str(col))
    return int(m.group(1)) if m else None


def _lane_of(cell: dict) -> str:
    if cell.get("lane"):
        return cell["lane"]
    suf = cell["a"][-1]
    return {"a": "jz_r", "b": "jz_l"}.get(suf, "main")


# ───────────────────────── 分行稿 ─────────────────────────

def _tok(cell: dict, *, in_solo: bool = False, guess_c_as_qz: bool = False, alts: dict | None = None) -> str:
    if cell.get("fig") is not None:
        # 图片格（spec 03 §三·5）：`:tu[说明]{id=…}`；核 9.1 往返（`guess_c_as_qz`）或不给 fig.json 时写 `c`（□），
        # 9.1 的 lines.md 里这格就是一个 □（`lines_slots` 也按一格数）
        if guess_c_as_qz or alts is None:
            return cell["c"]
        return f":tu[{alts.get(cell['fig']) or FIG_DEFAULT_ALT}]{{id={cell['fig']}}}"
    if cell.get("lacuna") or (cell.get("pending_reason") is not None and cell.get("c") == LACUNA_CHAR):
        # 待审 □（char v0.4 §4.8：机器没给字、带 pending_reason、不带 lacuna）与阙文同写，分行稿逐字节不变
        if guess_c_as_qz and cell.get("guess_c"):
            return f"□{{guess={cell['guess_c']}}}"   # 9.1 的写法（原刻残＋人给的最像字），只用于核往返
        return LACUNA_CHAR if in_solo else "[[]]"   # Step9 在 :jz[…] 里把阙文写成「□」（guji_page_v0.2 §10.1 已知例外）
    if cell.get("zi") is not None:
        return f":zi[{cell['zi']}]"
    # 无法识别字（char v0.5 `unk`）落到最后一行：写 `c`＝□（与 Step9 9.1 的 lines.md 逐字节一致，描述不进分行稿，spec 02 §4.9）
    if cell.get("guess"):
        return f"□{{guess={cell['c']}}}"
    return cell["c"]


def _runs(cells: list[dict]) -> list[tuple[str, list[dict]]]:
    out: list[tuple[str, list[dict]]] = []
    for c in cells:
        ln = _lane_of(c)
        if out and out[-1][0] == ln:
            out[-1][1].append(c)
        else:
            out.append((ln, [c]))
    return out


def column_line(col: dict, *, guess_c_as_qz: bool = False, alts: dict | None = None) -> str | None:
    """一列 → 分行稿的一行；没有字的列返回 None（分行稿不出空行）。`guess_c_as_qz`、`alts` 见 `char_to_lines_md`。"""
    if col.get("kind") == "figure":
        # 图列（spec 03 §三·5）：单独一行 `::tu[说明]{id=…}`；核 9.1 往返时不出（9.1 不知道插图块）
        if guess_c_as_qz or alts is None:
            return None
        return f"::tu[{alts.get(col['fig']) or FIG_DEFAULT_ALT}]{{id={col['fig']}}}"
    if not col.get("cells"):
        return None

    def tok(cell: dict, *, in_solo: bool = False) -> str:
        return _tok(cell, in_solo=in_solo, guess_c_as_qz=guess_c_as_qz, alts=alts)

    out = ["^" * int(col.get("raised") or 0) + "." * int(col.get("lead_blank") or 0)]
    if any(_path(c) and len(_path(c)) > 1 for c in col["cells"]):
        # 有两字母子列（夹注里再夹双行小注，char v0.7）：逐层递归出嵌套 <…|…>；没有的列照旧走下面，逐字节不变。
        # 核 9.1 往返（guess_c_as_qz=True）也写嵌套：9.1 的 lines.md（guji_page.to_guji_markdown）12-12 起按字框 cv_id 的子列路径写嵌套
        return out[0] + _nested_line(col["cells"], 0, tok)
    runs = _runs(col["cells"])
    k = 0
    while k < len(runs):
        ln, cs = runs[k]
        if ln in ("jz_r", "jz_l"):
            right = "".join(map(tok, cs)) if ln == "jz_r" else ""
            left = "".join(map(tok, cs)) if ln == "jz_l" else ""
            if ln == "jz_r" and k + 1 < len(runs) and runs[k + 1][0] == "jz_l":
                left = "".join(map(tok, runs[k + 1][1]))
                k += 1
            # 只有左行写 <|字>（读回是 jz_l、锚点 b；<字> 读回记右行 a，锚点对不上格。CV0 12-22）；只有右行仍写 <字>。
            # 核 9.1 往返（guess_c_as_qz）要与 cv 的 lines.md 逐字相同，cv 那边还写 <字>，所以这个模式不改
            out.append(f"<{right}|{left}>" if right and left else (f"<|{left}>" if left and not guess_c_as_qz else f"<{right}{left}>"))
        elif ln == "solo":
            out.append(":jz[" + "".join(tok(c, in_solo=True) for c in cs) + "]{type=单行}")
        else:
            out.append("".join(map(tok, cs)))
        k += 1
    return "".join(out)


def _path(cell: dict) -> str:
    """格的子列路径（key 末尾的 a／b 字母，0–2 个）；單行小注没有。"""
    if cell.get("lane") == "solo":
        return ""
    return parse_key(cell["a"])[3]


def _nested_line(cells: list[dict], depth: int, tok) -> str:
    """一串格（读序）在第 `depth` 层的分行稿：本层的格直接写，更深一层的连续段写 `<右|左>`，段内两列各自递归。
    第 0 层的單行小注照旧写 `:jz[…]{type=单行}`。同一层里 b 之后又见 a 就是下一段（同 `_runs` 把相邻两段分开写）。"""
    out: list[str] = []
    i = 0
    while i < len(cells):
        c = cells[i]
        p = _path(c)
        if len(p) <= depth:
            if depth == 0 and c.get("lane") == "solo":
                j = i
                while j < len(cells) and cells[j].get("lane") == "solo":
                    j += 1
                out.append(":jz[" + "".join(tok(x, in_solo=True) for x in cells[i:j]) + "]{type=单行}")
                i = j
                continue
            out.append(tok(c))
            i += 1
            continue
        j, seen_b = i, False
        while j < len(cells) and len(_path(cells[j])) > depth:
            ln = _path(cells[j])[depth]
            if ln == "a" and seen_b:
                break
            seen_b = seen_b or ln == "b"
            j += 1
        seg = cells[i:j]
        right = _nested_line([x for x in seg if _path(x)[depth] == "a"], depth + 1, tok)
        left = _nested_line([x for x in seg if _path(x)[depth] == "b"], depth + 1, tok)
        out.append(f"<{right}|{left}>" if right and left else f"<{right}{left}>")
        i = j
    return "".join(out)


def page_lines(page: dict, *, guess_c_as_qz: bool = False, alts: dict | None = None) -> list[str]:
    lines = [f"<!-- p{page['page']} -->"]
    lines += [ln for ln in (column_line(c, guess_c_as_qz=guess_c_as_qz, alts=alts) for c in page["columns"])
              if ln is not None]
    return lines


def char_to_lines_md(char: dict, *, guess_c_as_qz: bool = False, fig: dict | None = None) -> str:
    """char → 一列一行的分行稿（每页先 `<!-- pN -->`，末尾一个换行），记法照 guji-format spec 03 §三。

    `guess_c_as_qz=True`：阙文带推测字写成 9.1 的 `□{guess=X}`、图片格写 □、图列不出，此时与 F3 导出的
    `NNN.lines.md` 逐字节相同，导出器核往返用它；缺省照 spec 03 写 `[[]]`（`□{guess=X}` 在分行稿里是残字
    `guess: true` 的写法）。`fig`（同章 fig.json）给了，图片格写 `:tu[说明]{id=…}`、图列写一行 `::tu[说明]{id=…}`。"""
    alts = {f["id"]: f.get("alt") for f in fig["figures"]} if fig else None
    return "\n".join("\n".join(page_lines(p, guess_c_as_qz=guess_c_as_qz, alts=alts)) for p in char["pages"]) + "\n"


# ── 分行稿 → 格位（book-text `original_version.lines_slots` 的口径；`:zi[…]` 算一格）──

_PAGE_RE = re.compile(r"^<!--\s*p(\d+)\s*-->$")
_PREFIX = re.compile(r"^(\^*)(\.*)")
_UNIT = re.compile(
    r"<(?P<jz>[^<>]*)>"
    r"|:jz\[(?P<dj>[^\]]*)\](?:\{[^}]*\})?"
    r"|(?P<zi>:zi\[[^\]]*\](?:\{[^}]*\})?)"
    r"|(?P<gap>\[\[[^\]]*\]\])"
    r"|(?P<box>□(?:\{[^}]*\})?)"
    r"|(?P<ch>.)", re.S)
_INNER = re.compile(r"(?P<zi>:zi\[[^\]]*\](?:\{[^}]*\})?)|(?P<gap>\[\[[^\]]*\]\])|(?P<box>□(?:\{[^}]*\})?)|(?P<ch>.)",
                    re.S)


def _inner_n(s: str) -> int:
    return sum(1 for m in _INNER.finditer(s) if m.group("ch") is None or not m.group("ch").isspace())


def _next(g: int) -> int:
    return 1 if g == -1 else g + 1


def lines_slots(md: str) -> list[str]:
    """分行稿 → 逐字格位 key（字流顺序）。与 book-text `lines_slots` 同口径，只多认 `:zi[…]` 为一格。"""
    keys: list[str] = []
    page, col = 0, 0
    for raw in md.splitlines():
        line = raw.strip()
        pm = _PAGE_RE.match(line)
        if pm:
            page, col = int(pm.group(1)), 0
            continue
        if not line:
            continue
        col += 1
        mp = _PREFIX.match(line)
        raised, dots = len(mp.group(1)), len(mp.group(2))
        g = (dots + 1) if dots else (-raised if raised else 1)
        if _has_nested_jz(line[mp.end():]):
            # 夹注里再夹双行小注（`<…|…<…|…>…>`，char v0.7）：按 `<`／`>` 计数配对逐层数；没有嵌套的行照旧走下面
            keys += _nested_slots(line[mp.end():], page, col, g)
            continue
        for u in _UNIT.finditer(line[mp.end():]):
            if u.group("jz") is not None:
                first, _, second = u.group("jz").partition("|")
                na, nb = _inner_n(first), _inner_n(second)
                ga = gb = g
                for _ in range(na):
                    keys.append(f"{page}:{col}:{ga}a")
                    ga = _next(ga)
                for _ in range(nb):
                    keys.append(f"{page}:{col}:{gb}b")
                    gb = _next(gb)
                for _ in range(max(na, nb)):
                    g = _next(g)
            elif u.group("dj") is not None:
                for _ in range(_inner_n(u.group("dj"))):
                    keys.append(f"{page}:{col}:{g}")
                    g = _next(g)
            elif u.group("ch") is not None and u.group("ch").isspace():
                continue
            else:
                keys.append(f"{page}:{col}:{g}")
                g = _next(g)
    return keys


def _has_nested_jz(s: str) -> bool:
    d = 0
    for ch in s:
        if ch == "<":
            d += 1
            if d > 1:
                return True
        elif ch == ">":
            d = max(0, d - 1)
    return False


def _match_gt(s: str, i: int) -> int:
    """`s[i] == "<"` 的配对 `>` 的下标。"""
    d = 0
    for j in range(i, len(s)):
        if s[j] == "<":
            d += 1
        elif s[j] == ">":
            d -= 1
            if d == 0:
                return j
    raise ValueError(f"分行稿夹注 < > 不配对：{s!r}")


def _split_top_bar(s: str) -> tuple[str, str | None]:
    """按本层（不在任何内层 <…> 里）的第一个 `|` 切成右、左两列；没有 `|` 返回 (s, None)。"""
    d = 0
    for j, ch in enumerate(s):
        if ch == "<":
            d += 1
        elif ch == ">":
            d -= 1
        elif ch == "|" and d == 0:
            return s[:j], s[j + 1:]
    return s, None


def _lane_keys(s: str, page: int, col: int, g: int, sub: str, keys: list[str]) -> int:
    """夹注某一列（子列路径 `sub`）的内容 → 往 `keys` 里续格位，返回这一列占了几个号。"""
    start, i = g, 0
    while i < len(s):
        if s[i] == "<":
            j = _match_gt(s, i)
            g += _jz_keys(s[i + 1:j], page, col, g, sub, keys)
            i = j + 1
            continue
        m = _INNER.match(s, i)
        i = m.end()
        if m.group("ch") is not None and m.group("ch").isspace():
            continue
        keys.append(f"{page}:{col}:{g}{sub}")
        g = _next(g)
    n, x = 0, start
    while x != g:
        x, n = _next(x), n + 1
    return n


def _jz_keys(body: str, page: int, col: int, g: int, prefix: str, keys: list[str]) -> int:
    """一段双行夹注（`<` `>` 之间）→ 右列全部、再左列全部的格位；返回这段占几个号（两列较长的）。"""
    right, left = _split_top_bar(body)
    if left is None:                  # 只有一列（`<字>`）：按右列记，同 lines_slots 一层时的口径
        return _lane_keys(right, page, col, g, prefix + "a", keys)
    na = _lane_keys(right, page, col, g, prefix + "a", keys)
    nb = _lane_keys(left, page, col, g, prefix + "b", keys)
    return max(na, nb)


def _nested_slots(s: str, page: int, col: int, g: int) -> list[str]:
    """有嵌套夹注的一行（去掉行首 ^ 和 .）→ 格位。正文、`:jz[…]`（單行小注）、`:zi[…]` 同 `lines_slots`。"""
    keys: list[str] = []
    i = 0
    while i < len(s):
        if s[i] == "<":
            j = _match_gt(s, i)
            n = _jz_keys(s[i + 1:j], page, col, g, "", keys)
            for _ in range(n):
                g = _next(g)
            i = j + 1
            continue
        u = _UNIT.match(s, i)
        i = u.end()
        if u.group("dj") is not None:
            for _ in range(_inner_n(u.group("dj"))):
                keys.append(f"{page}:{col}:{g}")
                g = _next(g)
        elif u.group("ch") is not None and u.group("ch").isspace():
            continue
        else:
            keys.append(f"{page}:{col}:{g}")
            g = _next(g)
    return keys


# ───────────────────────── pages.json → char / cord / norm ─────────────────────────

def _cells_by_col(pjp: dict) -> list[tuple[dict, list[dict]]]:
    """页上每列配上它的格（按列条带 runs 的字偏移归列，读序 = 偏移序）。"""
    owner: dict[int, int] = {}
    for ci, col in enumerate(pjp.get("columns", [])):
        for r in col.get("runs", []):
            for o in range(*r["o"]):
                owner.setdefault(o, ci)
    per = [[] for _ in pjp.get("columns", [])]
    for c in sorted(pjp.get("cells", []), key=lambda c: c["o"] if isinstance(c["o"], int) else c["o"][0]):
        o = c["o"] if isinstance(c["o"], int) else c["o"][0]
        ci = owner.get(o)
        if ci is None:
            raise ValueError(f"{pjp.get('page_id')} 格 {c.get('a')}：偏移 {o} 不在任何列条带里")
        per[ci].append(c)
    return list(zip(pjp.get("columns", []), per))


def _char_cell(c: dict, lane: str, *, lac_extra: set[int], zi_by_o: dict[int, dict]) -> dict:
    o = c["o"] if isinstance(c["o"], int) else c["o"][0]
    if not c.get("a"):
        raise ValueError(f"字偏移 {o}「{c.get('c')}」没有锚点，排不出格位 key")
    out: dict[str, Any] = {"a": c["a"], "c": c["c"]}
    if c.get("fig") is not None:
        # 图片格（char v0.3）：`c` 写 □，不带 lacuna／guess／zi；图 id 由 from_pages_json 定好后填进 `fig`
        out["c"] = LACUNA_CHAR
        _set_lane(out, lane)
        out["fig"] = ""
        return out
    if c.get("unk") is not None:
        # 无法识别字（char v0.5 `unk`，spec 02 §4.9）：图上有字、人认不出且 Unicode 没有；`c` 写 □，不带 lacuna／guess／zi／fig
        out["c"] = LACUNA_CHAR
        _set_lane(out, lane)
        out["unk"] = str(c["unk"]).strip() or UNK_DEFAULT
        return out
    z = zi_by_o.get(o)
    if z is not None:
        out["c"] = z.get("near") or ZI_NO_NEAR
        out["zi"] = z.get("ids") if z.get("ids") is not None else z.get("desc")
    _set_lane(out, lane)
    if c.get("lacuna") == "unreadable" or o in lac_extra:
        out["c"], out["lacuna"] = LACUNA_CHAR, True
    elif c.get("guess") and c["c"] == "□" and z is None:
        # 原刻残、人给了最像的字（confirm v=damaged guess=X）：录 □，推测字记 guess_c（char v0.2，GUJI-717）
        out["c"], out["lacuna"], out["guess_c"] = LACUNA_CHAR, True, c["guess"]
    return out


def _set_lane(cell: dict, lane: str) -> None:
    """`lane` 只在推不出来时写：solo 总写，夹注与 key 后缀不符才写，main 不写。"""
    cell.pop("lane", None)
    if lane == "solo" or (lane in _JZ_SUFFIX and not cell["a"].endswith(_JZ_SUFFIX[lane])):
        cell["lane"] = lane


def _box_ok(b) -> bool:
    return isinstance(b, list) and len(b) == 4 and all(isinstance(x, (int, float)) for x in b)


def from_pages_json(pj: dict, *, zi: dict | None = None, norm: dict | None = None, version: str = "0.1.0",
                    keys: str = "cv", chapter: str | None = None, figure_regions: dict[int, list[dict]] | None = None,
                    prev_fig: dict | None = None, uids: dict | None = None,
                    prev_char: dict | None = None, cells_sha: dict[int, str] | None = None) -> tuple[dict[str, dict], dict]:
    """`guji-pages/0.1` → (`{NNN.char.json, NNN.cord.json, NNN.norm.json[, NNN.fig.json]}`, 报告)。

    `zi`/`norm` 是 F3 同章的 `zi.json`（`guji-zi/0.1`）/`norm.json`（`guji-norm/0.1`），没有就当空。
    `figure_regions`：插图块 `{页: [{box, col, span, alt, fig?}]}`（`feedback/figures.resolved_figure_regions`）；
    `prev_fig`：book-text 现行的同章 fig.json（沿用图 id、保留重绘图），见模块头「图」。用到图才出 `NNN.fig.json`，
    其中文件字段待 `crop_figures` 填。
    `uids`：字格永久编号（T2，册有字格身份账才给）`{"map": {CV 格号(页:列:格[ab]): u}, "u_max": int, "u_retired": [...]}`。
    给了就每格写 `u`、顶层写 `u_max`（`u_retired` 非空才写）、`$schema` 升 char v0.6，norm 条目带 `u`、升 norm v0.3；
    有格查不到 u 就报错（不写半截）。
    `cells_sha`（GM2 12-23，CV0 定）：`{页: 现行切分的页状态戳}`。给了就每个 cord 页写 `cells_sha`（网页判待审条目的框是否过期用，
    写法同 `review.item_frame.web_sha`）；戳里带「@alt」＝该页有两套切分，只这些页的 cord 格再加 `u`（册有账才有；全书不加）。
    不给＝与以前逐字节相同。插图块占掉的格连 u 一起去掉，记进报告 `u_dropped`。不给＝与以前逐字节相同。
    `prev_char`：book-text 现行的同章 char.json（有 `uids` 才看）。保 u 连续：旧版格里有、本次没导出、作废表里也没有的 u
    一律补 `{u, gone}`（报告 `u_unexported`；不复用）；旧版 `u_retired` 有、本次没有的照抄（into 目标不在本次的降 gone）；
    本次格里出现了旧版已作废的 u 记报告 `u_revived`（史記 18，11-26：空格占了旧 u，字格另发新号）。
    报告 `{pages, cells, boxed, dropped: {regions, columns, cells, marks}, rekeyed, figures: {inline, block, kept, dropped_cells}}`。
    pages.json 的格没盖满 `n_chars`（有字没框，字只在 lines.md 里）就报错——纯转换补不出那些字。
    """
    if keys not in KEYS:
        raise ValueError(f"keys 只能是 {KEYS}")
    chapter = chapter or pj.get("chapter") or "001"
    book_id = (pj.get("book") or {}).get("id") if isinstance(pj.get("book"), dict) else pj.get("book")
    vol = pj.get("volume")
    volume = vol.get("index") if isinstance(vol, dict) else vol
    zi_by_o = {z["o"]: z for z in (zi or {}).get("items", []) if z.get("o") is not None}
    umap = {_strip_book(k): v for k, v in ((uids or {}).get("map") or {}).items()}
    # 账里登记过「重复格，已作废」的格（u_stamp／Ledger.dup_cells，同一份判断）：导出时不收（换包 drop_new 同口径：书文不收），报告 dup_skipped 列明
    dupset = {_strip_book(k) for k in ((uids or {}).get("dup_cells") or [])}
    dup_skipped: list[str] = []
    n_cov = sum(1 if isinstance(c["o"], int) else c["o"][1] - c["o"][0] for p in pj["pages"] for c in p["cells"])      # 含被跳过的重复格：n_chars 按 pages.json 全量核
    if "n_chars" in pj and n_cov != pj["n_chars"]:
        raise ValueError(f"pages.json 的格只盖住 {n_cov} 字元，n_chars 是 {pj['n_chars']}——有字没框，要用 lines.md 补，纯转换做不了")

    allmap: dict[str, str] = {}                               # CV 锚点 → 输出 key（lines 口径下 norm 用）
    fig_alt: dict[tuple[int, str], str] = {}                   # (页, 输出 key) → 图片格说明
    rep = {"pages": 0, "cells": 0, "boxed": 0, "rekeyed": 0,
           "dropped": {"regions": 0, "columns": 0, "cells": 0, "marks": 0}}
    char_pages, cord_pages = [], []
    for pjp in pj["pages"]:
        pn = pjp["page"]["index"] if isinstance(pjp.get("page"), dict) else pjp["page"]
        lac_extra = set(pjp.get("lacuna_extra", []))
        ccols, cv_cells, lanes = [], [], []                   # cv_cells、lanes 与 char 格一一对应，读序
        for col, cells in _cells_by_col(pjp):
            cc: dict[str, Any] = {"col": _col_no(col.get("n", col.get("id")))}
            if col.get("raised"):
                cc["raised"] = int(col["raised"])
            if col.get("lead_blank"):
                cc["lead_blank"] = int(col["lead_blank"])
            if not cells:
                cc["kind"] = "blank"
            elif col.get("kind") == "banxin":
                cc["kind"] = "banxin"
            lane_of_o = {o: r["lane"] for r in col.get("runs", []) for o in range(*r["o"])}
            cc["cells"] = []
            for c in cells:
                if dupset and _strip_book(c.get("a") or "") in dupset:
                    dup_skipped.append(c.get("a") or "")
                    continue
                o = c["o"] if isinstance(c["o"], int) else c["o"][0]
                lane = c.get("lane") or lane_of_o.get(o) or "main"
                cc["cells"].append(_char_cell(c, lane, lac_extra=lac_extra, zi_by_o=zi_by_o))
                cv_cells.append(c)
                lanes.append(lane)
            ccols.append(cc)
        cpage: dict[str, Any] = {"page": pn}
        label = pjp.get("label") or (pjp["page"].get("label") if isinstance(pjp.get("page"), dict) else None)
        if label:
            cpage["label"] = str(label)
        cpage["columns"] = ccols

        # 格位 key：cv 口径就是锚点；lines 口径按分行稿重数，再把列号也换过去
        colmap: dict[int, int] = {}
        if keys == "lines":
            flat = [c for col in ccols for c in col["cells"]]
            if any(len(c["c"]) != 1 for c in flat):
                raise ValueError(f"p{pn}：有一格多字的格，lines 口径数不出格位")
            new = lines_slots("\n".join(page_lines(cpage)))
            if len(new) != len(flat):
                raise ValueError(f"p{pn}：分行稿数出 {len(new)} 格，char 有 {len(flat)} 格")
            for c, k, ln in zip(flat, new, lanes):
                rep["rekeyed"] += c["a"] != k
                c["a"] = k
                _set_lane(c, ln)
            li = 0
            kept = []
            for col in ccols:
                if not col["cells"]:
                    continue                                   # 分行稿里没有空列，lines 口径不给空列编号
                li += 1
                colmap[col["col"]] = li
                col["col"] = li
                kept.append(col)
            cpage["columns"] = ccols = kept
        char_pages.append(cpage)
        out_cells = [c for col in ccols for c in col["cells"]]
        if uids is not None:
            for cv, c in zip(cv_cells, out_cells):
                u = umap.get(_strip_book(cv.get("a") or ""))
                if u is None:
                    a_ = _strip_book(cv.get("a") or "")
                    if f"{a_}.1" in umap:
                        raise ValueError(f"p{pn} 格 {cv.get('a')}「{c.get('c')}」：账里是叠格 {a_}.1／.2，产物里这格没拆"
                                         f"（cell_shrink 的 in_frame.ring 缺或没判叠写，圈内读字没开／没读出）——不并号、不另发号，"
                                         f"先查 CV 圈内读字（ring_read）为什么没拆这格，再导出")
                    raise ValueError(f"p{pn} 格 {cv.get('a')}「{c.get('c')}」在字格身份账里没有 u——先 guji uid advance")
                kv = list(c.items())
                c.clear()
                c.update(kv[:2])
                c["u"] = int(u)
                c.update(kv[2:])
        keymap = {cv.get("a"): c["a"] for cv, c in zip(cv_cells, out_cells)}
        idmap = {cv["id"]: c["a"] for cv, c in zip(cv_cells, out_cells) if cv.get("id")}
        allmap.update(keymap)
        for cv, c in zip(cv_cells, out_cells):
            if c.get("fig") is not None:
                fig_alt[(pn, c["a"])] = str((cv.get("fig") or {}).get("alt") or "")

        # cord
        if not (pjp.get("canvas") or {}).get("id"):
            raise ValueError(f"p{pn}：没有 canvas.id")
        kp: dict[str, Any] = {"page": pn}
        page_alt = False
        if cells_sha and cells_sha.get(pn):
            from ..review.item_frame import has_alt, web_sha
            page_alt = has_alt(cells_sha[pn])
        for k in ("image", "canvas", "producers"):
            if pjp.get(k) is not None:
                kp[k] = copy.deepcopy(pjp[k])
        regions = []
        for r in pjp.get("regions", []):
            if r.get("kind") not in _REGION_KINDS or not _box_ok(r.get("box")):
                rep["dropped"]["regions"] += 1
                continue
            regions.append({k: copy.deepcopy(r[k]) for k in ("id", "kind", "box", "rules") if r.get(k) is not None})
        columns = []
        for col in pjp.get("columns", []):
            n = _col_no(col.get("n", col.get("id")))
            if keys == "lines":
                if n not in colmap:
                    continue
                n = colmap[n]
            if not _box_ok(col.get("box")):
                rep["dropped"]["columns"] += 1
                continue
            columns.append({"col": n, **({"kind": col["kind"]} if col.get("kind") else {}), "box": col["box"]})
        cells = []
        frames: list[dict] = []                      # 本页框几何表：同一个框内的格共用一项（cells[].fr 写下标），不在每格重复
        frame_ix: dict[str, int] = {}
        for c in cv_cells:
            rep["cells"] += 1
            if not _box_ok(c.get("box")):
                rep["dropped"]["cells"] += 1
                continue
            fr_ix = None
            if c.get("fr"):
                fk = json.dumps(c["fr"], sort_keys=True, separators=(",", ":"))
                if fk not in frame_ix:
                    frame_ix[fk] = len(frames)
                    frames.append(c["fr"])
                fr_ix = frame_ix[fk]
            # 有字格身份账（char 带 u）时 cord 不再写 CV 格 id：格的身份是 char 的 u（book-text fa159dfb 起 cord 已删 cells[].id）
            cells.append({"a": keymap[c.get("a")], "box": c["box"],
                          **({"u": int(umap[_strip_book(c.get("a") or "")])}
                             if page_alt and umap.get(_strip_book(c.get("a") or "")) is not None else {}),
                          **({"id": c["id"]} if c.get("id") and uids is None else {}),
                          **({"fr": fr_ix} if fr_ix is not None else {}),      # 框几何下标（见本页 frames，cv frame_detect）：校对页裁图时据此抹框线
                          **({"cut": copy.deepcopy(c["cut"])} if c.get("cut") else {})})   # 上下切缝折线（cv 切行的 seam，左上原点页坐标）：审阅卡画切缝、调整切分的起点
            rep["boxed"] += 1
        marks = []
        for m in pjp.get("marks", []):
            if m.get("kind") not in _MARK_KINDS or not _box_ok(m.get("box")):
                rep["dropped"]["marks"] += 1
                continue
            mm: dict[str, Any] = {"kind": m["kind"]}
            if m.get("id"):
                mm["id"] = m["id"]
            n = _col_no(m.get("col"))
            if keys == "lines":
                n = colmap.get(n)                              # lines 口径下留白、排除格不占格号：只留列，不留 slot
            elif m.get("slot") is not None:
                mm["slot"] = m["slot"]
            if n is not None:
                mm["col"] = n
            mm["box"] = m["box"]
            if m.get("occludes"):
                mm["occludes"] = [idmap.get(x) or keymap.get(_strip_book(x), _strip_book(x))   # 字框 id 或 CV 格 id
                                  for x in m["occludes"]]
            if m.get("note"):
                mm["note"] = m["note"]
            marks.append(mm)
        if cells_sha and cells_sha.get(pn):
            kp["cells_sha"] = web_sha(cells_sha[pn])
        if regions:
            kp["regions"] = regions
        if columns:
            kp["columns"] = columns
        kp["cells"] = cells
        if frames:
            kp["frames"] = frames                            # 页内框几何表：[{k:"s",p:[16数]}｜{k:"c",p:[cx,cy,r]}]，canvas 左上原点
        if marks:
            kp["marks"] = marks
        cord_pages.append(kp)
        rep["pages"] += 1

    head = {"book_id": book_id, "volume": volume}
    norm_items = [_norm_item(n, allmap) for n in (norm or {}).get("items", [])]
    if uids is not None:
        for raw, n in zip((norm or {}).get("items", []), norm_items):
            u = umap.get(_strip_book(raw.get("a") or ""))
            if u is None:
                raise ValueError(f"norm {raw.get('a')} 在字格身份账里没有 u")
            n["u"] = int(u)
    pre_fig = [[c for col in p["columns"] for c in col["cells"] if "u" in c] for p in char_pages] if uids is not None else []
    figures, frep = _apply_figures(char_pages, cord_pages, fig_alt, figure_regions or {}, prev_fig, chapter)
    rep["figures"] = frep
    if dup_skipped:
        rep["dup_skipped"] = dup_skipped
        import sys
        print(f"提示：导出跳过 {len(dup_skipped)} 格账里登记过「重复格，已作废」：{', '.join(dup_skipped[:20])}", file=sys.stderr)
    if uids is not None:
        rep["u_dropped"] = sorted(c["u"] for p in pre_fig for c in p if c["a"] in set(frep["dropped_cells"]))
    if frep["dropped_cells"]:
        gone = set(frep["dropped_cells"])
        norm_items = [n for n in norm_items if n["a"] not in gone]  # 插图块占掉的格上的规范层一并去掉
    has_fig = bool(figures)
    has_guess_c = any("guess_c" in c for p in char_pages for col in p["columns"] for c in col["cells"])
    has_unk = any("unk" in c for p in char_pages for col in p["columns"] for c in col["cells"])
    has_nest = any(len(parse_key(c["a"])[3]) > 1 for p in char_pages for col in p["columns"] for c in col["cells"])
    has_stack = any(stack_of(c["a"]) for p in char_pages for col in p["columns"] for c in col["cells"])
    if has_stack and uids is None:
        raise ValueError("有叠格（key 带 .1/.2）：char v0.8 要字格身份账 u——册先 guji uid advance，别带 --no-uid")
    char = {"$schema": (CHAR_SCHEMA_URL_V08 if has_stack else CHAR_SCHEMA_URL_V07 if has_nest else CHAR_SCHEMA_URL_V06 if uids is not None else CHAR_SCHEMA_URL_V05 if has_unk
                        else CHAR_SCHEMA_URL_V03 if has_fig else CHAR_SCHEMA_URL_V02 if has_guess_c else CHAR_SCHEMA_URL),
            "version": version, **head}
    if uids is not None:
        char["u_max"] = int(uids.get("u_max") or max(umap.values(), default=0))
        # into 的目标 u 不在本次 char 里（身份账有、产物没出这格：空列、插图块占掉、目标又作废…）→ 降成 {u, gone}，
        # char 对外不留悬空引用；u 照样退役、不复用。降了几条记进报告 `u_retired_dangling`（史記 01，11-25）。
        live = {c["u"] for p in char_pages for col in p["columns"] for c in col["cells"] if "u" in c}
        src = [dict(x) for x in uids.get("u_retired") or []]
        unexported, revived = [], []
        if prev_char is not None:
            have = {int(x["u"]) for x in src}
            old_ret = [dict(x) for x in prev_char.get("u_retired") or [] if isinstance(x, dict) and "u" in x]
            revived = sorted({int(x["u"]) for x in old_ret} & live)
            src += [x for x in old_ret if int(x["u"]) not in have and int(x["u"]) not in live]
            have |= {int(x["u"]) for x in src}
            pages_out = {int(p["page"]) for p in char_pages}      # 只导了几页时，别的页的旧 u 不算没导出
            old_live = {int(c["u"]) for p in prev_char.get("pages") or [] if int(p.get("page") or 0) in pages_out
                        for col in p.get("columns") or [] for c in col.get("cells") or [] if isinstance(c.get("u"), int)}
            unexported = sorted(old_live - live - have)
            src += [{"u": u, "gone": True} for u in unexported]
            src.sort(key=lambda x: int(x["u"]))
        ret, dangling = [], []
        for x in src:
            if "into" in x and x["into"] not in live:
                dangling.append(dict(x))
                x = {"u": x["u"], "gone": True}
            ret.append(x)
        if ret:
            char["u_retired"] = ret
        rep["u_retired_dangling"] = dangling
        rep["u_unexported"] = unexported
        rep["u_revived"] = revived
    char["pages"] = char_pages
    has_block = any(m["kind"] == "figure" for p in cord_pages for m in p.get("marks", []))
    cord = {"$schema": CORD_SCHEMA_URL_V04 if has_stack else CORD_SCHEMA_URL_V03 if has_nest else CORD_SCHEMA_URL_V02 if has_block else CORD_SCHEMA_URL, **head, "pages": cord_pages}
    norm_out = ({"$schema": NORM_SCHEMA_URL_V03} if uids is not None else {"schema": NORM_SCHEMA}) | {
        **head, "table": (norm or {}).get("table"), "items": norm_items}
    out = {f"{chapter}.char.json": char, f"{chapter}.cord.json": cord, f"{chapter}.norm.json": norm_out}
    if figures:
        out[f"{chapter}.fig.json"] = {"$schema": FIG_SCHEMA_URL, **head, "figures": figures}
    return out, rep


# ───────────────────────── 图（char v0.3 / cord v0.2 / fig v0.1） ─────────────────────────

_FIG_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def inline_fig_id(a: str) -> str:
    """图片格的缺省图 id：`148:2:14` → `f148-2-14`，`3:4:-1` → `f3-4-m1`，`9:2:5a` → `f9-2-5a`（spec 09 §3.2 建议写法）。"""
    pg, col, slot, sub = parse_key(a)
    return f"f{pg}-{col}-{'m' + str(-slot) if slot < 0 else slot}{sub}"


_iou = iou_xywh   # 框是 [x, y, w, h]


def _apply_figures(char_pages: list[dict], cord_pages: list[dict], fig_alt: dict[tuple[int, str], str],
                   regions: dict[int, list[dict]], prev_fig: dict | None, chapter: str) -> tuple[list[dict], dict]:
    """就地改 char／cord：插图块换掉被占的列、图片格填图 id；返回 (fig.json 的 figures, 报告)。"""
    rep: dict[str, Any] = {"inline": 0, "block": 0, "kept": 0, "dropped_cells": []}
    prev = [f for f in (prev_fig or {}).get("figures") or []]
    taken: set[str] = set()
    figures: list[dict] = []

    def pick_id(kind: str, page: int, box: list | None, want: str) -> tuple[str, dict | None]:
        """同类、同页、框重叠（IoU ≥ 0.5）的旧图沿用它的 id；否则用 `want`（撞了加 -2、-3…）。"""
        if box is not None:
            best = max((f for f in prev if f.get("kind") == kind and f.get("page") == page and f["id"] not in taken),
                       key=lambda f: _iou(f["box"], box), default=None)
            if best is not None and _iou(best["box"], box) >= 0.5:
                taken.add(best["id"])
                return best["id"], best
        if not _FIG_ID_RE.match(want):
            raise ValueError(f"图 id 不合 [a-z0-9][a-z0-9-]*：{want!r}")
        fid, k = want, 1
        used = taken | {f["id"] for f in prev}
        while fid in used:
            k += 1
            fid = f"{want}-{k}"
        taken.add(fid)
        return fid, None

    def entry(fid: str, kind: str, page: int, box: list, alt: str, old: dict | None) -> dict:
        if old is not None and old.get("source") == "redraw":
            rep["kept"] += 1                   # 重绘图：文件、来源原样保留，只跟着改位置
            return {**old, "page": page, "box": box}
        ext = "png" if kind == "inline" else "webp"
        return {"id": fid, "kind": kind, "page": page, "box": box, "alt": alt or (old or {}).get("alt") or FIG_DEFAULT_ALT,
                "file": f"fig/{chapter}/{fid}.{ext}", "sha256": None,
                "mime": "image/png" if ext == "png" else "image/webp", "width": None, "height": None,
                "source": "crop", "by": "cv:export"}

    cord_by_page = {p["page"]: p for p in cord_pages}
    for cp in char_pages:
        pn = cp["page"]
        kp = cord_by_page.get(pn) or {}
        # 插图块：被占的列（含格）从 char、cord 去掉，读序位置插图列
        for k, r in enumerate(regions.get(pn) or [], 1):
            lo, span = int(r["col"]), int(r.get("span") or 1)
            covered = set(range(lo, lo + span))
            gone = [c["a"] for col in cp["columns"] if col["col"] in covered for c in col["cells"]]
            rep["dropped_cells"] += gone
            if any(col.get("kind") == "figure" and col["col"] in covered for col in cp["columns"]):
                raise ValueError(f"p{pn}：插图块 {r} 与本页另一个插图块重叠")
            fid, old = pick_id("block", pn, r["box"], r.get("fig") or f"p{pn}-fig{k}")
            fcol = {"col": lo, "kind": "figure", **({"span": span} if span != 1 else {}), "fig": fid, "cells": []}
            keep = [col for col in cp["columns"] if col["col"] not in covered]
            at = next((i for i, col in enumerate(keep) if col["col"] > lo), len(keep))
            cp["columns"] = keep[:at] + [fcol] + keep[at:]
            gone_set = set(gone)
            if kp.get("columns"):
                kp["columns"] = [c for c in kp["columns"] if c["col"] not in covered]
            kp["cells"] = [c for c in kp.get("cells", []) if c["a"] not in gone_set]
            marks = []
            for m in kp.get("marks", []):
                if m.get("col") in covered:
                    continue
                if m.get("occludes"):                  # 印章压着的格被插图块占掉了：引用跟着去掉
                    m["occludes"] = [x for x in m["occludes"] if x not in gone_set]
                    if not m["occludes"]:
                        del m["occludes"]
                marks.append(m)
            marks.append({"kind": "figure", "id": f"mfig-{fid}", "fig": fid, "col": lo,
                          **({"span": span} if span != 1 else {}), "box": list(r["box"])})
            kp["marks"] = marks
            figures.append(entry(fid, "block", pn, list(r["box"]), str(r.get("alt") or ""), old))
            rep["block"] += 1
        # 图片格
        box_of = {c["a"]: c["box"] for c in kp.get("cells", [])}
        for col in cp["columns"]:
            for c in col["cells"]:
                if c.get("fig") is None:
                    continue
                box = box_of.get(c["a"])
                if box is None:
                    raise ValueError(f"图片格 {c['a']} 在 cord 里没有框，裁不出图")
                fid, old = pick_id("inline", pn, box, inline_fig_id(c["a"]))
                c["fig"] = fid
                figures.append(entry(fid, "inline", pn, box, fig_alt.get((pn, c["a"]), ""), old))
                rep["inline"] += 1
    return figures, rep


def check_fig(char: dict, cord: dict, fig: dict | None) -> list[str]:
    """图的一致性（book-text F-OV-13 第 2、3、5 条在 cv 一侧先核）：引用的图都在 fig.json、不留孤图、类别对得上；
    图片格 `c` 是 □、不带阙文等标记；图列 `cells` 为空；fig 的 `page`／`box` 与 cord 一致；文件字段已填。"""
    errs: list[str] = []
    figs = {f["id"]: f for f in (fig or {}).get("figures") or []}
    used: dict[str, str] = {}
    for p in char["pages"]:
        for col in p["columns"]:
            if col.get("kind") == "figure":
                used[col["fig"]] = "block"
                if col["cells"]:
                    errs.append(f"char p{p['page']} 图列 {col['col']} 带了格")
            for c in col["cells"]:
                if c.get("fig") is None:
                    continue
                used[c["fig"]] = "inline"
                if c["c"] != LACUNA_CHAR or any(k in c for k in ("lacuna", "guess", "guess_c", "zi")):
                    errs.append(f"char 图片格 {c['a']} 的 c 不是 □ 或带了阙文／残字／组字标记")
    for fid, kind in used.items():
        f = figs.get(fid)
        if f is None:
            errs.append(f"char 引用的图 {fid} 在 fig.json 里没有")
        elif f["kind"] != kind:
            errs.append(f"图 {fid}：char 里是 {kind}，fig.json 记 {f['kind']}")
    for fid in figs:
        if fid not in used:
            errs.append(f"fig.json 的图 {fid} 没有被 char 引用（孤图）")
    box_of = {(p["page"], c["a"]): c["box"] for p in cord["pages"] for c in p["cells"]}
    mark_of = {m["fig"]: (p["page"], m["box"]) for p in cord["pages"] for m in p.get("marks", [])
               if m["kind"] == "figure"}
    for p in char["pages"]:
        for col in p["columns"]:
            for c in col["cells"]:
                f = figs.get(c.get("fig") or "")
                if f and (f["page"] != p["page"] or list(f["box"]) != list(box_of.get((p["page"], c["a"])) or [])):
                    errs.append(f"图 {f['id']} 的页／框与 cord 格 {c['a']} 不一致")
            if col.get("kind") == "figure":
                f = figs.get(col["fig"])
                m = mark_of.get(col["fig"])
                if f and (m is None or m[0] != f["page"] or list(m[1]) != list(f["box"])):
                    errs.append(f"图 {col['fig']} 的页／框与 cord marks.figure 不一致")
    for f in figs.values():
        if not f.get("sha256") or not f.get("width") or not f.get("height"):
            errs.append(f"图 {f['id']} 还没裁（sha256／width／height 空）")
    return errs


def sync_fig_boxes(char: dict, cord: dict, fig: dict) -> int:
    """fig.json 里每张图的 `page`／`box` 对齐 cord 现在的坐标（原地改，返回改了几张）。
    换过图源的书，cord 拷进 book-text 前已换到网站页图坐标（republish.rebase_cord），fig.json 若是从导出原样拷的，
    框还在旧页图坐标上，F-OV-13 报「图的页／框与 cord 不一致」（ZM 11-26 殿本 vol19：f158-4-19、f158-6-9）。
    图的裁图文件（sha256／width／height）是旧页图上裁的，不动。"""
    box_of = {(p["page"], c["a"]): c["box"] for p in cord["pages"] for c in p["cells"]}
    mark_of = {m["fig"]: (p["page"], m["box"]) for p in cord["pages"] for m in p.get("marks", []) if m["kind"] == "figure"}
    cell_of: dict[str, tuple[int, str]] = {}
    for p in char["pages"]:
        for col in p["columns"]:
            for c in col["cells"]:
                if c.get("fig") is not None:
                    cell_of[c["fig"]] = (p["page"], c["a"])
    n = 0
    for f in fig.get("figures") or []:
        if f["id"] in mark_of:
            pg, box = mark_of[f["id"]]
        elif f["id"] in cell_of and cell_of[f["id"]] in box_of:
            pg, box = cell_of[f["id"]][0], box_of[cell_of[f["id"]]]
        else:
            continue
        if f.get("page") != pg or list(f.get("box") or []) != list(box):
            f["page"], f["box"] = pg, list(box)
            n += 1
    return n


def _strip_book(x: str) -> str:
    parts = str(x).split(":")
    return ":".join(parts[1:]) if len(parts) == 4 else str(x)


def _norm_item(n: dict, keymap: dict | None) -> dict:
    a = n.get("a")
    if a is None:
        raise ValueError(f"norm 条目没有格位：{n}")
    out = {"a": keymap.get(a, a), "c": n.get("c"), "t": n["t"]}
    for k in ("by", "why"):
        if n.get(k) is not None:
            out[k] = n[k]
    return out


# ───────────────────────── 读写 ─────────────────────────

def _flat(o: Any) -> bool:
    if isinstance(o, dict):
        return all(not isinstance(v, dict) and not (isinstance(v, list) and any(isinstance(x, dict) for x in v))
                   for v in o.values())
    if isinstance(o, list):
        return not any(isinstance(x, dict) for x in o)
    return True


def dumps(obj: Any) -> str:
    """缩进两格；不再含对象的对象（一格、一个框、`image`）写在一行——git 按格比对。与 wip/siku 上 T68 的排版一致。"""
    def enc(o, ind):
        if _flat(o) or (isinstance(o, dict) and not o):
            return json.dumps(o, ensure_ascii=False)
        pad, sub = " " * ind, " " * (ind + 2)
        if isinstance(o, dict):
            body = ",\n".join(f"{sub}{json.dumps(k, ensure_ascii=False)}: {enc(v, ind + 2)}" for k, v in o.items())
            return "{\n" + body + "\n" + pad + "}"
        return "[\n" + ",\n".join(sub + enc(x, ind + 2) for x in o) + "\n" + pad + "]"
    return enc(obj, 0) + "\n"


def first_choice(cell: dict) -> tuple[str | None, str]:
    """待审单上一格的首选字（sheldon 2026-11-09 定：book-text 只录首选字）。返回 (字, 来源)，没有任何候选给 (None, "none")。

    次序：旧人裁失效前的字 `stale.c`（网站预选它）→ 参校本 `ref.c`／`refc`（网站候选排第一，用户 09-06 定）
    → 字形库 `lib_top[0]` → 相似字 `alt[0]` → 上下文 `ctx.c`。只认单字，□〓▣ 占位字都不算（12-02 QTW 全唐文 30 格裸〓）：遇到就往下取，都没有就 (None, "none")，保持 □。"""
    def one(x):
        return x if isinstance(x, str) and len(x) == 1 and x not in PLACEHOLDER_CHARS else None
    from ..charnorm import simplified_to_trad
    lib1 = next((x["c"] for x in cell.get("lib_top") or [] if one((x or {}).get("c"))), None)
    for src, v in (("stale", (cell.get("stale") or {}).get("c")), ("ref", (cell.get("ref") or {}).get("c")),
                   ("ref", cell.get("refc"))):
        if one(v):
            if src == "ref" and lib1 and simplified_to_trad(v, lib1):
                return lib1, "lib_top"          # R05（CV4 12-17）：参校本是强简体字、库首位是它的繁体：不抄简体，取繁体（还待审，人看图定）
            return v, src
    for src in ("lib_top", "alt"):
        for x in cell.get(src) or []:
            if one((x or {}).get("c")):
                return x["c"], src
    if one((cell.get("ctx") or {}).get("c")):
        return cell["ctx"]["c"], "ctx"
    return None, "none"


def char_schema_for(char: dict) -> str:
    """按 char 里实际用到的写法取最低的 `$schema`：带 u v0.6，无法识别字 v0.5，图片格／图列 v0.3，阙文推测字 v0.2，否则 v0.1（不再写 v0.4）。"""
    cells = [c for p in char.get("pages") or [] for col in p.get("columns") or [] for c in col.get("cells") or []]
    if char.get("tables") or any(p.get("tables") for p in char.get("pages") or []):
        return CHAR_SCHEMA_URL_V09                          # 表格只有 v0.9 认
    if any(stack_of(c.get("a") or "") for c in cells):
        return CHAR_SCHEMA_URL_V08                          # 叠格（key 带 .1/.2）只有 v0.8 认
    if any(len(parse_key(c.get("a") or "")[3]) > 1 for c in cells if _KEY_RE.match(c.get("a") or "")):
        return CHAR_SCHEMA_URL_V07                          # 两字母子列（嵌套小注）只有 v0.7 认
    if "u_max" in char or any("u" in c for c in cells):     # 带 u 的 char 只能是 v0.6（以前降成 v0.1，book-text 升版拦）
        return CHAR_SCHEMA_URL_V06
    if any(c.get("unk") is not None for c in cells):
        return CHAR_SCHEMA_URL_V05
    has_fig = any(c.get("fig") is not None for c in cells) or any(
        col.get("kind") == "figure" for p in char.get("pages") or [] for col in p.get("columns") or [])
    if has_fig:
        return CHAR_SCHEMA_URL_V03
    if any("guess_c" in c for c in cells):
        return CHAR_SCHEMA_URL_V02
    return CHAR_SCHEMA_URL


def apply_pending(char: dict, pending: dict, current: dict[str, str] | None = None, same=None) -> dict:
    """按同版待审单把待审格写成首选字，原地改，返回计数（sheldon 2026-11-09 定，取代 11-03 的 char v0.4 `pending_reason`）。

    book-text 只录首选字，待审格与其他格看起来一样；待审原因、候选、人裁都只在中心库待审单／网站 KV 里。
    - char 里所有格的 `pending_reason` 一律去掉（不再写进 book-text）；
    - 单上的格、现字是 □：写首选字（`first_choice`），去 `lacuna`／`guess_c`（`lacuna` 只给审过定阙的格）；
      一个候选都没有的保持 □（计 `no_choice`）；现字已是字的不动（计 `kept`）；图片格不动。
    - `$schema` 按实际用到的写法取最低版（`char_schema_for`），原是 v0.4 的降下来。
    - 例外（R05，CV4 12-17）：现字是强简体字（参校本抄来）、首选字是它的繁体时改成繁体（计 `simp_fixed`），不受下面「文本不动」约束。
    - `current`（可选，{格位: book-text 现行字}）：单上的格（review≠human）现行已是字、而导出里的字不同（含 □）时，**文本不动**，
      写回现行字（计 `held_current`），等人裁定了确是另一字再改（sheldon 11-10 定，少改 book-text 提交）；现行是 □／缺格才写首选字。
    分行稿随字变（待审格不再写 `[[]]`）。计数里 `stamped` 等于 `filled`，留给旧调用方打印。"""
    # 只因标点／专名要重挂而挂着的格（字没问题，11-13 ZM）不是待审字：不钉现字、不填首选字（新单它们在 anchor_cells[]，老单混在 cells[] 里）
    want = {x["cell"]: x for x in pending.get("cells", [])
            if x.get("src") != "closeout_anchor"}
    from ..charnorm import simplified_to_trad
    n = {"filled": 0, "no_choice": 0, "kept": 0, "lacuna_dropped": 0, "fig_skipped": 0, "unk_skipped": 0, "missing": 0,
         "reason_dropped": 0, "held_current": 0, "by_src": {}}
    seen = set()
    for p in char["pages"]:
        for col in p["columns"]:
            for c in col["cells"]:
                if c.pop("pending_reason", None) is not None:
                    n["reason_dropped"] += 1
                x = want.get(c["a"])
                if x is None:
                    continue
                seen.add(c["a"])
                if c.get("fig") is not None:
                    n["fig_skipped"] += 1
                    continue
                if c.get("unk") is not None:         # 人已审定的无法识别字：不填首选字
                    n["unk_skipped"] += 1
                    continue
                cur = (current or {}).get(c["a"])
                if cur and cur != LACUNA_CHAR and x.get("review") != "human":
                    fc = first_choice(x)[0]
                    if fc and fc != cur and c["c"] == cur and simplified_to_trad(cur, fc):
                        c["c"] = fc                      # R05（CV4 12-17）：现字是参校本抄来的强简体字、首选字是它的繁体：改成繁体（脉经 实→實）
                        c.pop("lacuna", None)
                        c.pop("guess_c", None)
                        n["simp_fixed"] = n.get("simp_fixed", 0) + 1
                        continue
                    if not (same or (lambda p, q: p == q))(c["c"], cur):
                        c["c"] = cur
                        c.pop("lacuna", None)
                        c.pop("guess_c", None)
                        n["held_current"] += 1
                    else:
                        n["kept"] += 1
                    continue
                if c["c"] != LACUNA_CHAR:
                    n["kept"] += 1
                    continue
                ch, src = first_choice(x)
                if ch is None:
                    n["no_choice"] += 1
                    continue
                if c.pop("lacuna", None):
                    n["lacuna_dropped"] += 1
                c.pop("guess_c", None)
                c["c"] = ch
                n["filled"] += 1
                n["by_src"][src] = n["by_src"].get(src, 0) + 1
    n["missing"] = len(set(want) - seen)
    n["stamped"] = n["filled"]
    if char.get("$schema") == CHAR_SCHEMA_URL_V04 or n["filled"] or n["reason_dropped"] or n["held_current"]:
        char["$schema"] = char_schema_for(char)
    return n


def write_files(files: dict[str, Any], out_dir: Path | str) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, content in files.items():
        p = out / name
        p.write_text(content if isinstance(content, str) else dumps(content), encoding="utf-8", newline="\n")
        paths.append(p)
    return paths


# ───────────────────────── 校验 ─────────────────────────

def check(char: dict, cord: dict | None = None, norm: dict | None = None) -> list[str]:
    """两边一致：char 格位不重、key 的页/列与所在页/列相同；cord 的每个 `a` 在 char 里、页/列也对、marks 的 id 不重复；
    两边页号集合相同、每页列号集合相同（cord 没有某列的框不算错）；norm 的格位在 char 里、`c` 等于该格的字。"""
    errs: list[str] = []
    where: dict[str, dict] = {}
    table_cols = {(p["page"], c["col"]) for p in char["pages"] for c in p["columns"] if c.get("kind") == "table"}     # 表格短行没有列框
    cols_of: dict[int, set[int]] = {}
    for p in char["pages"]:
        cols_of[p["page"]] = set()
        for col in p["columns"]:
            if col["col"] in cols_of[p["page"]]:
                errs.append(f"char p{p['page']} 列号 {col['col']} 重复")
            cols_of[p["page"]].add(col["col"])
            for c in col["cells"]:
                pg, cn, _, _ = parse_key(c["a"])
                if (pg, cn) != (p["page"], col["col"]):
                    errs.append(f"char {c['a']} 放在 p{p['page']} 列 {col['col']}")
                if c["a"] in where:
                    errs.append(f"char 格位 {c['a']} 重复")
                where[c["a"]] = c
    if cord is not None:
        mark_ids: set[str] = set()
        for p in cord["pages"]:
            for m in p.get("marks", []):
                if m.get("id") is None:
                    continue
                if m["id"] in mark_ids:
                    errs.append(f"cord p{p['page']} mark id {m['id']} 重复")
                mark_ids.add(m["id"])
        cpages = {p["page"] for p in cord["pages"]}
        if cpages != set(cols_of):
            errs.append(f"页号两边不同：只在 char {sorted(set(cols_of) - cpages)[:5]}，只在 cord {sorted(cpages - set(cols_of))[:5]}")
        for p in cord["pages"]:
            ccols = {c["col"] for c in p.get("columns", [])}
            extra = ccols - cols_of.get(p["page"], set())
            if extra:
                errs.append(f"cord p{p['page']} 列 {sorted(extra)} 在 char 里没有")
            for c in p["cells"]:
                if c["a"] not in where:
                    errs.append(f"cord 格位 {c['a']} 在 char 里没有")
                    continue
                pg, cn, _, _ = parse_key(c["a"])
                if pg != p["page"]:
                    errs.append(f"cord {c['a']} 放在 p{p['page']}")
                if ccols and cn not in ccols and (pg, cn) not in table_cols:
                    errs.append(f"cord {c['a']} 的列 {cn} 没有列框")
            for m in p.get("marks", []):
                for a in m.get("occludes", []):
                    if a not in where:
                        errs.append(f"cord 印章压住的格 {a} 在 char 里没有")
    if norm is not None:
        for n in norm.get("items", []):
            c = where.get(n["a"])
            if c is None:
                errs.append(f"norm 格位 {n['a']} 在 char 里没有")
            elif n.get("c") is not None and n["c"] != c["c"]:
                errs.append(f"norm {n['a']} 记「{n['c']}」，char 是「{c['c']}」")
    return errs


def validate(obj: dict, kind: str) -> list[str]:
    """按 guji-format 的 JSON Schema 校验（`kind` = char / cord / fig）。char、cord 按它自己的 `$schema` 取版本
    （char v0.1–v0.4，cord v0.1／v0.2），认不出的按 v0.1。"""
    import jsonschema
    files = {"char": CHAR_SCHEMA_FILES, "cord": CORD_SCHEMA_FILES, "norm": NORM_SCHEMA_FILES,
             "annotation": ANNOTATION_SCHEMA_FILES}.get(kind, {})
    path = files.get(obj.get("$schema"), SCHEMA_PATHS.get(kind) or NORM_SCHEMA_FILES.get(obj.get("$schema")) or NORM_SCHEMA_FILES[NORM_SCHEMA_URL_V03])
    schema = json.loads(path.read_text(encoding="utf-8"))
    v = jsonschema.Draft202012Validator(schema)
    return [f"{'/'.join(map(str, e.path))}: {e.message}" for e in v.iter_errors(obj)]


def half_jz_lacuna_runs(char: dict) -> list[tuple[str, list[str]]]:
    """只有一边、而且整段都是阙文（□）的夹注段 → [(说明, [格位…])]；没有返回空表。分行稿里写成 `<[[]]>`。

    单边夹注本身是常见的正当版式（奇数字小注末一行只有右边、跨列接续），book-text 12-03 现有 205 章里单边段约 2,160
    段、全是有字的，所以有字的单边段一律不管。整段阙文的单边段有两种来路，char 里分不出来：
    - 切分把整格留白／阙文切成了半格（全唐文 030 p92 列 2：b9 包把整格空白切成 `2a`、丢了 3 号格，原稿是 `[[]][[]]`）；
    - 切分没错、半格里有字但没认出（全唐文 039:66:6:1a，上一列小注延到列首的孤字，seed_admit 没出字）。
    所以导出器只报出来、不判失败（GM4 12-03：降级成待审，别让整册导出失败）；`guji land` 落文本时要求这些格都在
    待审条目里（人会在网站上看图），不在的拦下（`land_text.text_plan`）。"""
    out: list[tuple[str, list[str]]] = []
    for p in char["pages"]:
        for col in p["columns"]:
            runs = _runs(col.get("cells") or [])
            k = 0
            while k < len(runs):
                ln, cs = runs[k]
                if ln == "jz_r" and k + 1 < len(runs) and runs[k + 1][0] == "jz_l":
                    k += 2
                    continue
                if ln in ("jz_r", "jz_l") and all(
                        c.get("fig") is None and (c.get("lacuna") or c.get("c") == LACUNA_CHAR) for c in cs):
                    side = "右（sub=a）" if ln == "jz_r" else "左（sub=b）"
                    keys = [c["a"] for c in cs]
                    out.append((f"p{p['page']} 列 {col.get('col')} {'、'.join(keys)}：只有{side}半边、整段阙文", keys))
                k += 1
    return out


def half_jz_lacuna(char: dict) -> list[str]:
    """`half_jz_lacuna_runs` 的说明部分。"""
    return [d for d, _ in half_jz_lacuna_runs(char)]


def stats(char: dict, cord: dict) -> dict:
    cells = [c for p in char["pages"] for col in p["columns"] for c in col["cells"]]
    return {"pages": len(char["pages"]), "columns": sum(len(p["columns"]) for p in char["pages"]),
            "cells": len(cells), "lacuna": sum(1 for c in cells if c.get("lacuna")),
            "guess": sum(1 for c in cells if c.get("guess")), "guess_c": sum(1 for c in cells if c.get("guess_c")),
            "zi": sum(1 for c in cells if "zi" in c), "fig": sum(1 for c in cells if c.get("fig")),
            "fig_cols": sum(1 for p in char["pages"] for col in p["columns"] if col.get("kind") == "figure"),
            "boxed": sum(len(p["cells"]) for p in cord["pages"])}


# ───────────────────────── 裁图 ─────────────────────────

FIG_PAD = 2                     # 按框外扩 2 像素裁（spec 09 §四）
FIG_MAX_BYTES = 1 << 20         # 单个文件 ≤ 1 MB
FIG_MAX_SIDE = 2000             # 超了的插图块先降到长边 2000


def _encode(im, mime: str) -> bytes:
    import io
    buf = io.BytesIO()
    if mime == "image/png":
        im.save(buf, format="PNG", optimize=True)
    else:
        im.save(buf, format="WEBP", quality=90, method=6)
    return buf.getvalue()


def crop_figures(fig: dict, cord: dict, load_image, out_dir: Path | str) -> list[str]:
    """按 fig.json 里 `source: crop` 的每张图，从页图裁出、写到 `<out_dir>/<file>`，填 `sha256`／`width`／`height`。
    就地改 `fig`；返回问题清单（裁不了的图留空，交 `check_fig` 报）。

    `load_image(page, sha256)` → PIL 图（或 None）：取 **cord 该页 `image.sha256` 那张页图**（坐标就是在它上面量的）——
    导出脚本先找工作区原图（sha 对得上才用），再取 R2 页图（`blob.open-guji.com/sha256/…`）。
    canvas 与这张图尺寸不同（拆页、换图）时框不在同一坐标里，不裁、报出来。
    不去底、不二值化，保持书影原貌（读者端按主题调色）。`source: redraw` 不碰。"""
    import hashlib

    from PIL import Image
    out = Path(out_dir)
    pages = {p["page"]: p for p in cord["pages"]}
    errs: list[str] = []
    cache: dict[int, Any] = {}
    for f in fig["figures"]:
        if f.get("source") != "crop":
            continue
        kp = pages.get(f["page"]) or {}
        img_meta, canvas = kp.get("image") or {}, kp.get("canvas") or {}
        if canvas.get("width") and img_meta.get("width") and (canvas["width"], canvas.get("height")) != \
                (img_meta["width"], img_meta.get("height")):
            errs.append(f"图 {f['id']}：p{f['page']} 的 canvas 与跑批页图尺寸不同，框不在页图坐标里，没裁（需人核）")
            continue
        if f["page"] not in cache:
            cache[f["page"]] = load_image(f["page"], img_meta.get("sha256"))
        im = cache[f["page"]]
        if im is None:
            errs.append(f"图 {f['id']}：取不到 p{f['page']} 的页图（sha256 {str(img_meta.get('sha256'))[:12]}）")
            continue
        x, y, w, h = f["box"]
        box = (max(0, int(x) - FIG_PAD), max(0, int(y) - FIG_PAD),
               min(im.width, int(round(x + w)) + FIG_PAD), min(im.height, int(round(y + h)) + FIG_PAD))
        crop = im.crop(box)
        if crop.mode not in ("L", "RGB", "1"):
            crop = crop.convert("RGB")
        if crop.mode == "1":
            crop = crop.convert("L")
        data = _encode(crop, f["mime"])
        if len(data) > FIG_MAX_BYTES and max(crop.size) > FIG_MAX_SIDE:
            r = FIG_MAX_SIDE / max(crop.size)
            crop = crop.resize((max(1, round(crop.width * r)), max(1, round(crop.height * r))), Image.LANCZOS)
            data = _encode(crop, f["mime"])
        if len(data) > FIG_MAX_BYTES:
            errs.append(f"图 {f['id']}：裁出来 {len(data)} 字节，超过 1 MB")
            continue
        dst = out / f["file"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        f.update(sha256=hashlib.sha256(data).hexdigest(), width=crop.width, height=crop.height)
    return errs
