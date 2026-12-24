"""`guji seg pin`：把一列切分整列写定（manual-cells），不用手写 JSON（A22，2026-11-12，Sheldon 定）。

总表与什么时候该用整列写定见 cv `doc/2-切字/切分覆盖.md` 第四节。流程：

1. 起稿：这一列已有 active 的 manual-cells 就从它起，否则从现行 row_segment 产物抽出本列的格表（列图坐标）；
2. 按命令行的编辑一条条改（拆、并、挪、插、删、整列按格线重排），格号按位置从 1 重排；
3. 出草稿：整行 JSON、改前改后格号对照（给 `guji swap`）、叠框图（有列图缓存时），并用 cv 的 `check_manual_cells` 查格式；
4. `--write` 才写进本机数据目录的 `feedback/verdicts/char-segmentation/manual-cells/items.jsonl`（同 id 原地替换、加一条 history），
   之后照打印出来的下一步做：`seg_pins_check` 沙箱核 → `guji db sync` → 交单 `--from row_segment`。

存储格式不变（每格 slot、sub、kind、x0、x1、y0、y1 都写全）：编辑时省掉的 x 一律取本列内容宽，写进去的是全的。

编辑写法（格号＝改之前那一刻的格号，按命令行顺序依次生效）：

    --split 5@412          第 5 格在列图 y=412 处拆成两格
    --merge 7-8            第 7、8 格并成一格（框取并集）
    --move 3.y1=455        第 3 格下沿挪到 455（y0／y1／x0／x1 都行）
    --insert-after 4@380:455   第 4 格后插一格，y 从 380 到 455（--insert-after 0@… 插在最前）
    --delete 9             删掉第 9 格
    --ys 12,140,268,…      整列按这些格线重排成 len-1 个正文格（覆盖起稿）
    --whole 10-21          第 10 到 21 槽的夹注 a/b 半格对并回整格（正文大字被误切成夹注半格，格数不变；汉书 23 p5–7）
    --ys-half 7-21a=y0,y1,…   只重排夹注一半：第 7 到 21 格的 a 半（右行）按这些格线重定 y（格数不变，要 n+1 条线），
                           b 半、x、格号、格种类都不动（夹注半列整体错位，如汉书 02 p180:8 a 半并格＋列尾劈开；
                           split／merge 只认整槽，半边改不了）

夹注格（同格号 a/b 两半）只能挪、删、整体插；拆／并碰到夹注格就报错，请改用 --ys 或手写。

`--move` 的格号可带范围和半边（ZM 12-03，殿本 35:165:8 夹注右行被列窗截半）：

    --move 7a.x1=455       只挪第 7 格夹注右行（a）的右沿，左行（b）不动
    --move 7-11a.x1=455    第 7 到 11 格的 a 半一起挪（范围里的正文格跳过，一格 a 都没有才报错）
    --move 7-11.y1=…       范围不带半边＝整组都挪（同单格）

改格的种类用 `--kind`（CV0 12-04 转总管：以后不再手改分片）：

    --kind 5=blank         第 5 格改成空位钉（blank）；改回正文用 --kind 5=char
    --kind 7-9=blank       第 7 到 9 格一起改
    --kind 7a=blank        只改夹注右行（a）那半；改回用 --kind 7a=jiazhu（按半边写成 jiazhu_a／jiazhu_b）
    --kind 7=jiazhu        整格（含被切成整格的夹注行）按列宽对半拆成 a／b 两半（格数不变，y 照旧；半宽可再 --move 7a.x0=… 微调）
    --kind 8=solo          第 8 格改成單行小注（jiazhu_solo，sub 空；框宽照旧，要收窄另用 --move 8.x1=…）；改回正文用 --kind 8=char

正文格（不带 a／b，含單行小注）只认 char、blank、solo；夹注半边只认 jiazhu、blank。夹注整组（不写半边）改 blank 两半一起改。
solo 要 cv 的 manual-cells 认 jiazhu_solo（cv #2664 起）；cv 太旧时出草稿的格式检查会报「kind='jiazhu_solo' 不认识」、不写。
起稿自 row_segment 时算法切出的單行小注照原样带 jiazhu_solo（以前一律写成 char，MJ 12-04 脉经 2:6:1 第 8 格）。

手改 items.jsonl 后先跑 `guji seg pins-lint`（`lint_item`）：格式（cv `check_manual_cells`）之外，查 a 在 b 右、
格号自上而下、格框叠上（提示），写钉子时也照查（只提示，不挡）。
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

MANUAL_CELLS_SHARD = "char-segmentation/manual-cells"


class PinError(ValueError):
    pass


@dataclass
class Draft:
    book: str
    page: int
    col: int
    cells: list[dict]
    content_x: tuple[float, float]
    source: str                          # "manual-cells" | "row_segment"
    old_slots: list[int] = field(default_factory=list)   # 起稿时每个位置的格号（给对照表）

    @property
    def item_id(self) -> str:
        return f"{self.book}:{self.page}:{self.col}"


# ── 纯函数：编辑 ──────────────────────────────────────────────────────────

def _groups(cells: list[dict]) -> list[list[dict]]:
    """按格号分组（夹注 a/b 同一组），保持出现顺序。"""
    out: list[list[dict]] = []
    idx: dict[int, int] = {}
    for c in cells:
        s = int(c["slot"])
        if s not in idx:
            idx[s] = len(out)
            out.append([])
        out[idx[s]].append(c)
    return out


def _renumber(groups: list[list[dict]]) -> list[dict]:
    out = []
    for i, g in enumerate(groups, 1):
        for c in g:
            c["slot"] = i
            out.append(c)
    return out


def _find(groups: list[list[dict]], slot: int) -> int:
    for i, g in enumerate(groups):
        if int(g[0]["slot"]) == slot:
            return i
    raise PinError(f"没有第 {slot} 格（现有 {[int(g[0]['slot']) for g in groups]}）")


def _char(y0: float, y1: float, cx: tuple[float, float]) -> dict:
    return {"slot": 0, "sub": None, "kind": "char", "x0": float(cx[0]), "x1": float(cx[1]),
            "y0": float(y0), "y1": float(y1)}


def apply_edit(cells: list[dict], edit: tuple[str, str], content_x: tuple[float, float]) -> list[dict]:
    """一条编辑 → 新格表（格号从 1 重排）。不改输入。"""
    op, arg = edit
    groups = [[dict(c) for c in g] for g in _groups(copy.deepcopy(cells))]
    if op == "ys":
        ys = [float(v) for v in arg.split(",") if v.strip()]
        if len(ys) < 2 or any(b <= a for a, b in zip(ys, ys[1:])):
            raise PinError(f"--ys 要至少两条、严格自上而下的格线：{arg}")
        return _renumber([[_char(a, b, content_x)] for a, b in zip(ys, ys[1:])])
    if op == "split":
        s, _, y = arg.partition("@")
        i = _find(groups, int(s))
        g = groups[i]
        if len(g) != 1:
            raise PinError(f"第 {s} 格是夹注（a/b 两半），不能拆；改用 --ys 或手写")
        c, y = g[0], float(y)
        if not (c["y0"] < y < c["y1"]):
            raise PinError(f"拆点 y={y} 不在第 {s} 格里（{c['y0']}–{c['y1']}）")
        top, bot = dict(c, y1=y), dict(c, y0=y, kind="char", sub=None)
        groups[i:i + 1] = [[top], [bot]]
    elif op == "merge":
        a, _, b = arg.partition("-")
        i, j = _find(groups, int(a)), _find(groups, int(b))
        if j <= i:
            raise PinError(f"--merge 要前小后大：{arg}")
        span = groups[i:j + 1]
        if any(len(g) != 1 for g in span):
            raise PinError(f"--merge {arg} 里有夹注格，不能并；改用 --ys 或手写")
        cs = [g[0] for g in span]
        m = dict(cs[0], y0=min(c["y0"] for c in cs), y1=max(c["y1"] for c in cs),
                 x0=min(c["x0"] for c in cs), x1=max(c["x1"] for c in cs), kind="char", sub=None)
        groups[i:j + 1] = [[m]]
    elif op == "move":
        s, _, rest = arg.partition(".")
        k, _, v = rest.partition("=")
        if k not in ("y0", "y1", "x0", "x1"):
            raise PinError(f"--move 只认 y0／y1／x0／x1：{arg}")
        lo, hi, sub = parse_slot_ref(s)
        try:
            val = float(v)
        except ValueError:
            raise PinError(f"--move 的值不是数：{arg}") from None
        idx = [_find(groups, n) for n in range(lo, hi + 1)]
        hit = 0
        for i in idx:
            for c in groups[i]:
                if sub is None or (c.get("sub") or "") == sub:
                    c[k] = val
                    hit += 1
        if sub is not None and not hit:
            raise PinError(f"--move {arg}：第 {s[:-1]} 格里没有夹注 {sub} 半（正文格不分 a／b）")
    elif op == "whole":
        # 夹注 a/b 半格对并回整格：格数不变，每个夹注槽的 a、b 合成一个正文格（x、y 取并集）。
        # 起因：汉书 23 p5–7 正文大字被格位表按夹注拆成 a/b 半格（原先 --kind 只能改回 jiazhu、--merge 只认整槽）。
        lo, hi, sub = parse_slot_ref(arg)
        if sub is not None:
            raise PinError(f"--whole {arg}：只写格范围（如 10-21），不带半边")
        hit = 0
        for i in [_find(groups, n) for n in range(lo, hi + 1)]:
            g = groups[i]
            if len(g) == 1:
                continue
            if len(g) != 2 or any((c.get("sub") or "") not in ("a", "b") for c in g):
                raise PinError(f"--whole {arg}：第 {g[0]['slot']} 格不是 a／b 一对夹注半格")
            groups[i] = [dict(g[0], y0=min(c["y0"] for c in g), y1=max(c["y1"] for c in g),
                              x0=min(c["x0"] for c in g), x1=max(c["x1"] for c in g), kind="char", sub=None)]
            hit += 1
        if not hit:
            raise PinError(f"--whole {arg}：范围内没有夹注 a／b 半格对（已经都是正文格）")
    elif op == "ys-half":
        s, eq, ys_s = arg.partition("=")
        if not eq:
            raise PinError(f"--ys-half 写成 格范围半边=y0,y1,…，如 7-21a=1228,1320,…（收到 {arg!r}）")
        lo, hi, sub = parse_slot_ref(s)
        if sub is None:
            raise PinError(f"--ys-half {arg}：要写半边（7-21a 或 7-21b）；整列重排用 --ys")
        try:
            ys = [float(v) for v in ys_s.split(",") if v.strip()]
        except ValueError:
            raise PinError(f"--ys-half 的格线不是数：{arg}") from None
        if any(b <= a for a, b in zip(ys, ys[1:])):
            raise PinError(f"--ys-half 的格线要严格自上而下：{ys_s}")
        halves = []
        for n in range(lo, hi + 1):
            hs = [c for c in groups[_find(groups, n)] if (c.get("sub") or "") == sub]
            if len(hs) != 1:
                raise PinError(f"--ys-half {arg}：第 {n} 格没有夹注 {sub} 半（要范围内每格都有这半边）")
            halves.append(hs[0])
        if len(ys) != len(halves) + 1:
            raise PinError(f"--ys-half {arg}：{len(halves)} 个格要 {len(halves) + 1} 条格线（收到 {len(ys)} 条）；"
                           "要改格数请整列 --ys 重写")
        for c, a, b in zip(halves, ys, ys[1:]):
            c["y0"], c["y1"] = a, b
    elif op == "kind":
        s, eq, want = arg.partition("=")
        want = want.strip()
        if not eq or want not in ("char", "blank", "jiazhu", "solo"):
            raise PinError(f"--kind 写成 格=char|blank|jiazhu|solo，如 5=blank、7a=blank、8=solo（收到 {arg!r}）")
        lo, hi, sub = parse_slot_ref(s)
        hit = 0
        for i in [_find(groups, n) for n in range(lo, hi + 1)]:
            g = groups[i]
            if want == "jiazhu" and sub is None and len(g) == 1 and not g[0].get("sub"):
                # 整格改夹注：正文格（含被切成整格的夹注行）按列宽对半拆成 a（右，x 大）、b（左，x 小）两半，
                # 格数不变、y 照旧；半边宽之后可用 --move 7a.x0=… 微调。起因：汉书 12:4:8、15:121:1 夹注行被切成整格。
                c = g[0]
                xm = (c["x0"] + c["x1"]) / 2.0
                groups[i] = [dict(c, sub="a", kind="jiazhu_a", x0=xm),
                             dict(c, sub="b", kind="jiazhu_b", x1=xm)]
                hit += 1
                continue
            for c in g:
                half = c.get("sub") or None
                if sub is not None and half != sub:
                    continue
                if half is None and want == "jiazhu":
                    raise PinError(f"--kind {arg}：第 {c['slot']} 格不是单一正文格，不能改成夹注")
                if half is not None and want == "char":
                    raise PinError(f"--kind {arg}：第 {c['slot']}{half} 是夹注半边，改回写 jiazhu（不是 char）")
                if half is not None and want == "solo":
                    raise PinError(f"--kind {arg}：第 {c['slot']}{half} 是夹注半边，單行小注是不分 a／b 的整格"
                                   "（先 --delete 另一半、再把这格改回正文格，或用 --ys 重写）")
                c["kind"] = (f"jiazhu_{half}" if want == "jiazhu" else
                             "jiazhu_solo" if want == "solo" else want)
                hit += 1
        if sub is not None and not hit:
            raise PinError(f"--kind {arg}：第 {s[:-1]} 格里没有夹注 {sub} 半（正文格不分 a／b）")
    elif op == "insert-after":
        s, _, span = arg.partition("@")
        y0, _, y1 = span.partition(":")
        new = [_char(float(y0), float(y1), content_x)]
        i = -1 if int(s) == 0 else _find(groups, int(s))
        groups.insert(i + 1, new)
    elif op == "delete":
        del groups[_find(groups, int(arg))]
    else:
        raise PinError(f"不认识的编辑 {op}")
    out = _renumber(groups)
    for c in out:
        if not (c["y0"] < c["y1"] and c["x0"] < c["x1"]):
            raise PinError(f"编辑 {op} {arg} 后第 {c['slot']} 格框不对：{c}")
    return out


def parse_slot_ref(s: str) -> tuple[int, int, str | None]:
    """`7`／`7a`／`7-11`／`7-11b` → (起, 止, 半边或 None)。"""
    import re
    m = re.fullmatch(r"\s*(\d+)(?:-(\d+))?([ab]{1,2})?\s*", s)
    if not m:
        raise PinError(f"格号写成 7、7a、7-11 或 7-11a（收到 {s!r}）")
    lo = int(m.group(1))
    hi = int(m.group(2)) if m.group(2) else lo
    if hi < lo:
        raise PinError(f"格号范围要前小后大：{s}")
    return lo, hi, m.group(3)


#: 格号与 y 顺序相反超过这么多 px 才算排反（斜字、抬头会有小幅错位）。
LINT_ORDER_PX = 40.0


def lint_cells(cells: list[dict]) -> tuple[list[str], list[str]]:
    """格表的结构检查（cv `check_manual_cells` 只查单格格式，这里查格与格之间）→ (错, 提示)。

    口径按中心库现有钉子定（12-03 四书 926 条）：格号可以不从 1 起、可以跳号（只钉了一段）；夹注可以只有一半
    （单行小注）；kind 可以是 char 带 sub；坐标可以略为负（列窗外）。这些都**不报**。报错的只有确定写坏了的：
    坐标不是有限数；同一格 a、b 都在却 a 在左（a 是右行，列图 x 大）；格号顺序与 y 顺序相反超过 `LINT_ORDER_PX`
    （两字母子列的嵌套小注格除外：只查嵌套每行各自自上而下，口径见 cv doc/design/夹注嵌套小注坐标.md）。不同格的框叠上只提示（现有钉子里有有意叠的，如全唐文 027:1:5）。"""
    import math
    errs: list[str] = []
    hints: list[str] = []
    for c in cells:
        for k in ("x0", "x1", "y0", "y1"):
            v = c.get(k)
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v):
                errs.append(f"第 {c.get('slot')}{c.get('sub') or ''} 格 {k}={v!r} 不是数")
    if errs:
        return errs, hints
    groups = sorted(_groups(cells), key=lambda g: int(g[0]["slot"]))
    # 嵌套小注（夹注半行里再夹双行小注，子列两个字母 ba／bb，cv doc/design/夹注嵌套小注坐标.md，12-11 定）：嵌套格号从嵌套起始格
    # 逻辑地数，与外层另一行同号不同高，整列自上而下只看外层（子列 0–1 个字母）的格，嵌套每一行另查各自自上而下
    def sub(c):
        return c.get("sub") or ""
    for c in cells:
        if "nested" in c:
            errs.append(f"第 {c.get('slot')}{sub(c)} 格带临时字段 nested：改写成两字母 sub（ba／bb），见 cv doc/design/夹注嵌套小注坐标.md 第五节")
        if len(sub(c)) > 2 or any(ch not in "ab" for ch in sub(c)):
            errs.append(f"第 {c.get('slot')}{sub(c)} 格 sub={c.get('sub')!r}（只许 0–2 个 a／b 字母）")
    plain = [[c for c in g if len(sub(c)) < 2] for g in groups]
    plain = [g for g in plain if g]
    tops = [min(c["y0"] for c in g) for g in plain]
    for g, t0, t1 in zip(plain[1:], tops, tops[1:]):
        if t1 < t0 - LINT_ORDER_PX:
            errs.append(f"第 {g[0]['slot']} 格在上一格上面（格号要自上而下）")
    for lane in sorted({sub(c) for c in cells if len(sub(c)) == 2}):
        ns = sorted((c for c in cells if sub(c) == lane), key=lambda c: int(c["slot"]))
        for p, q in zip(ns, ns[1:]):
            if q["y0"] < p["y0"] - LINT_ORDER_PX:
                errs.append(f"嵌套小注 {lane} 行第 {q['slot']}{lane} 格在上一格上面（嵌套每行格号要自上而下）")
    for g in groups:
        s = g[0]["slot"]
        for par in sorted({sub(c)[:-1] for c in g if sub(c)}):
            a = [c for c in g if sub(c) == par + "a"]
            b = [c for c in g if sub(c) == par + "b"]
            if len(a) == 1 and len(b) == 1 and (a[0]["x0"] + a[0]["x1"]) / 2 <= (b[0]["x0"] + b[0]["x1"]) / 2:
                errs.append(f"第 {s} 格 {par}a 在 {par}b 左边（a 是右行，列图 x 要大）" if par else
                            f"第 {s} 格 a 在 b 左边（a 是夹注右行，列图 x 要大）")
    # 不同格号的两框真叠上（x、y 都交）才算交叠：职名页一列里人名、官衔左右错开，y 交而 x 不交是常态
    for i, p in enumerate(cells):
        for q in cells[i + 1:]:
            if int(p["slot"]) == int(q["slot"]):
                continue
            ov_y = min(p["y1"], q["y1"]) - max(p["y0"], q["y0"])
            ov_x = min(p["x1"], q["x1"]) - max(p["x0"], q["x0"])
            if ov_y > 1.0 and ov_x > 1.0:
                hints.append(f"第 {p['slot']}{p.get('sub') or ''} 格与第 {q['slot']}{q.get('sub') or ''} 格框叠上 "
                             f"{ov_y:.0f}px 高")
    return list(dict.fromkeys(errs)), list(dict.fromkeys(hints))


def lint_item(item: dict) -> tuple[list[str], list[str]]:
    """一条钉子 → (错, 提示)。错＝格表写坏了（`lint_cells`）；提示＝小交叠、没记上游底（`seg pins-stale` 判不了）
    之类不挡用但该知道的。手改 items.jsonl 后用 `guji seg pins-lint` 跑。"""
    cells = (item.get("expected") or {}).get("cells")
    if not isinstance(cells, list) or not cells:
        return ["expected.cells 为空"], []
    try:
        ok = all(isinstance(c, dict) and int(c["slot"]) == c["slot"] for c in cells)
    except (KeyError, TypeError, ValueError):
        ok = False
    if not ok:
        return ["cells 里有不是对象、缺 slot 或 slot 不是整数的格"], []
    errs, hints = lint_cells(cells)
    basis = (item.get("input") or {}).get("column_basis") or {}
    if not basis:
        hints.append("没记上游底 column_basis（seg pins-stale 判不了；有产物时用 guji seg pin <列> --write 重写一次会补上）")
    elif not basis.get("geom"):
        hints.append("上游底没有 geom（老钉子，seg pins-backfill-geom 补）")
    return errs, hints


def _span(cs: list[dict], slot: int) -> tuple[float, float]:
    g = [c for c in cs if int(c["slot"]) == slot]
    return round(min(c["y0"] for c in g)), round(max(c["y1"] for c in g))


def slot_map(before: list[dict], after: list[dict]) -> list[tuple[int | None, int | None, str]]:
    """改前改后格号对照：按格心 y 就近配（一格配一格），配不上的记增删；同号但上下边挪了记「改框」（字可能变，人裁要看）。给 `guji swap` 的格号对照表参考。"""
    def centers(cs):
        return [(int(g[0]["slot"]), (min(c["y0"] for c in g) + max(c["y1"] for c in g)) / 2) for g in _groups(cs)]
    b, a = centers(before), centers(after)
    used: set[int] = set()
    rows: list[tuple[int | None, int | None, str]] = []
    for sb, yb in b:
        best = None
        for sa, ya in a:
            if sa in used:
                continue
            g = next(g for g in _groups(after) if int(g[0]["slot"]) == sa)
            y0, y1 = min(c["y0"] for c in g), max(c["y1"] for c in g)
            if y0 <= yb <= y1 and (best is None or abs(ya - yb) < abs(best[1] - yb)):
                best = (sa, ya)
        if best is None:
            rows.append((sb, None, "删／并"))
        else:
            used.add(best[0])
            moved = _span(before, sb) != _span(after, best[0])
            rows.append((sb, best[0], ("改框" if moved else "同") if sb == best[0] else "改号"))
    for sa, _ya in a:
        if sa not in used:
            rows.append((None, sa, "新增"))
    return rows


def make_item(d: Draft, why: str, prev: dict | None = None) -> dict:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    hist = list((prev or {}).get("history") or [])
    hist.append({"ts": ts, "change": "updated" if prev else "created", "why": why})
    item = dict(prev or {})
    item.update({"id": d.item_id, "anchor": {"book": d.book, "page": d.page, "col": d.col},
                 # seg pin 写的一律是列图坐标的格网钉：原条目若是 layout=free（页面坐标），这个标记不能带过来，否则写完仍被格网链跳过
                 "expected": {**{k: v for k, v in ((prev or {}).get("expected") or {}).items() if k != "layout"}, "cells": d.cells},
                 "status": "active", "label_origin": "human", "history": hist})
    item.setdefault("input", {})
    try:
        basis = column_basis(d.book, d.page, d.col)
    except Exception:  # noqa: BLE001 —— 记底是附带的，取不到不挡写钉子
        basis = None
    if basis:
        item["input"] = {**item["input"], "column_basis": basis}
    item.setdefault("source_events", [])
    return item


# ── 钉子的上游底（11-20 痛点 K3：脉经 4 条钉子在书口去除改了列图后照套，静默切错） ──

def column_basis(book: str, page: int, col: int, store=None) -> dict | None:
    """这一列钉子坐标所依的上游：column_warp 这列窗口记录的 sha（框、文字带、剥边，变了坐标一定不对）＋
    column_warp 这页的指纹（代码、参数、上游任一变了就变，可能只是无关改动）。没有产物 → None。"""
    import hashlib
    from ._cv import ProductStore, page_key
    from ._cv import steps as _s  # noqa: F401
    from .colview import merged_windows
    st = store or ProductStore()
    try:
        # 切字五小步（cv #1869）后 band／trim 等在 2b／2c，拼回整份再算 sha，否则全部钉子误报 stale
        pw = merged_windows(st, book, page_key(page))
    except Exception:  # noqa: BLE001
        pw = None
    rec = None if pw is None else pw.column(col)
    if rec is None:
        return None
    ent = st.manifest(book, "column_warp").get(page_key(page))
    js = json.dumps(rec.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)
    out = {"col_sha": hashlib.sha256(js.encode("utf-8")).hexdigest()[:16],
           "cw_fp": getattr(ent, "fingerprint", None)}
    geom = column_geom(rec, (getattr(pw, "page_size", None) or (None,))[0])
    if geom is not None:
        out["geom"] = geom
    return out


#: 几何底的版本号（字段口径变了才加一）。
GEOM_V = 1


def _line(ln) -> list | None:
    d = ln.model_dump(mode="json") if hasattr(ln, "model_dump") else dict(ln)
    try:
        return [round(float(d["x_at_top"]), 3), round(float(d["slope"]), 6),
                None if d.get("k2") is None else round(float(d["k2"]), 6),
                None if d.get("k3") is None else round(float(d["k3"]), 6),
                None if d.get("y1") is None else round(float(d["y1"]), 3),
                None if d.get("y2") is None else round(float(d["y2"]), 3)]
    except (KeyError, TypeError, ValueError):
        return None


def column_geom(rec, page_w) -> dict | None:
    """钉子坐标的几何底：列图坐标只由这几项决定（cv `steps/_warpmap.ColumnMapper.of`）——页宽、左右边线
    （`x_at_top, slope, k2, k3, y1, y2`，三段折线 k2 非空）、矫正窗口上下界、是否逐行插值矫正（`ruled`）。
    cv `row_segment` 套钉子前拿它重建当时的列图映射，跟现在的不同就把钉子换算到新列图（11-26 CV0 批）。
    取不全 → None（不记，不挡写钉子）。"""
    if rec is None or page_w is None:
        return None
    left, right = _line(getattr(rec, "left_line", None) or {}), _line(getattr(rec, "right_line", None) or {})
    if left is None or right is None:
        return None
    try:
        return {"v": GEOM_V, "page_w": int(page_w), "left": left, "right": right,
                "top_y": round(float(rec.top_y), 3), "bottom_y": round(float(rec.bottom_y), 3),
                "ruled": bool(getattr(rec, "ruled", False))}
    except (AttributeError, TypeError, ValueError):
        return None


def basis_status(item: dict, store=None) -> tuple[str, str]:
    """→ (状态, 说明)。状态：ok／stale（列图几何变了，坐标必须重核）／maybe（只是 column_warp 指纹变了）／
    unknown（钉子没记底，或本机没有 column_warp 产物）。

    记了几何底 `geom`（v0.6.35 起写钉子都记）的**只比 geom**：列图坐标只由它决定，列窗记录里别的字段
    （文字带、剥边、判型）改了不影响钉子坐标，不再误报。没有 geom 的老钉子退回比整条列窗记录的 sha。"""
    old = (item.get("input") or {}).get("column_basis")
    a = item.get("anchor") or {}
    if not old:
        return "unknown", "钉子没记上游底（v0.4.74 前写的）"
    now = column_basis(a.get("book"), int(a.get("page")), int(a.get("col")), store)
    if now is None:
        return "unknown", "本机没有 column_warp 产物（先 products pack fetch）"
    if old.get("geom"):
        if not now.get("geom"):
            return "unknown", "本机 column_warp 产物取不出几何底"
        if now["geom"] != old["geom"]:
            diff = [k for k in ("page_w", "left", "right", "top_y", "bottom_y", "ruled")
                    if now["geom"].get(k) != old["geom"].get(k)]
            d = pin_shift((item.get("expected") or {}).get("cells") or [], old["geom"], now["geom"])
            if d is not None and d <= SHIFT_OK_PX:
                return "ok", ""
            how = "" if d is None else f"，钉子框最大位移 {d:.1f}px"
            return "stale", ("列图几何变了（" + "、".join(diff) + how
                             + "），cv 重跑时会把钉子换算到新列图，位移大的送人核")
        return "ok", ""
    if now["col_sha"] != old.get("col_sha"):
        return "stale", "列窗口（框／文字带／剥边）变了，坐标对不上新列图（老钉子没记几何底，比的是整条记录）"
    if old.get("cw_fp") and now["cw_fp"] != old["cw_fp"]:
        return "maybe", "column_warp 指纹变了（代码或参数），列窗口没变；看叠框图核一下"
    return "ok", ""


#: 几何字段变了、但钉子框在新旧列图间最大位移不超过这么多 px 的，pins-stale 记 ok（同 cv row_segment 换算送人核的门槛
#: `MANUAL_REMAP_FLAG_PX`）。outer_bar 开↔关只动外侧线，内侧列几乎不动，原先逐项比字段会误报（QTW 11-27，4 列）。
SHIFT_OK_PX = 3.0


def pin_shift(cells: list[dict], old_geom: dict, new_geom: dict) -> float | None:
    """钉子格框从旧几何的列图换到新几何的列图，角点最大位移（px）。cv 太旧（没有换算函数）或几何不全 → None。"""
    if not cells:
        return None
    try:
        from ._cv import ColumnMapper, geom_vline, remap_manual_spec

        def mapper(g):
            return ColumnMapper(int(g["page_w"]), geom_vline(g["left"]), geom_vline(g["right"]),
                                float(g["top_y"]), float(g["bottom_y"]), ruled=bool(g.get("ruled")))
        _, worst = remap_manual_spec(cells, mapper(old_geom), mapper(new_geom))
        return float(worst)
    except Exception:  # noqa: BLE001 —— 算不了就照旧报 stale
        return None


def backfill_geom(item: dict, store=None) -> tuple[dict | None, str]:
    """一次性回填（11-26 CV0）：没有 geom 的老钉子，**现行列窗记录与钉子当时的底一致**（col_sha 相同）才补 geom
    ——这时现行几何就是当时的几何。→ (补好的新条目或 None, 说明)。不一致的不补（补了就把错坐标认成对的）。"""
    if (item.get("expected") or {}).get("layout") == "free":
        return None, "layout=free 钉（页面坐标），不需要 geom，跳过"
    old = (item.get("input") or {}).get("column_basis")
    if not old:
        return None, "没记上游底"
    if old.get("geom"):
        return None, "已有 geom"
    a = item.get("anchor") or {}
    now = column_basis(a.get("book"), int(a.get("page")), int(a.get("col")), store)
    if now is None or not now.get("geom"):
        return None, "本机没有 column_warp 产物"
    if now["col_sha"] != old.get("col_sha"):
        return None, "列窗口跟钉子当时的底不一致，不补（先 guji seg pin 重核）"
    new = copy.deepcopy(item)
    new["input"]["column_basis"] = {**old, "geom": now["geom"]}
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    new["history"] = [*(item.get("history") or []),
                      {"ts": ts, "change": "updated", "why": "回填几何底 geom（列窗与当时的底一致）"}]
    return new, ""


# ── 读写本机数据 ──────────────────────────────────────────────────────────

def parse_target(s: str) -> tuple[str, int, int]:
    parts = s.split(":")
    if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
        raise PinError(f"列写成 册:页:列，如 vol01:88:4（收到 {s!r}）")
    return parts[0], int(parts[1]), int(parts[2])


def items_path() -> Path:
    from ._cv import verdicts_root
    return Path(verdicts_root()) / MANUAL_CELLS_SHARD / "items.jsonl"


def read_items(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def write_item(path: Path, item: dict) -> None:
    """同 id 原地替换，没有就追加。"""
    rows = read_items(path)
    for i, r in enumerate(rows):
        if r.get("id") == item["id"]:
            rows[i] = item
            break
    else:
        rows.append(item)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), encoding="utf-8")


def _used_alt_id(st, book: str, page: int, col: int) -> str | None:
    """收尾（seed_admit／char_decide，退 align_ref）给这一页这一列挑了哪份备选切法；没挑或读不到 None。"""
    from ._cv import page_key
    from .alt_cut import alt_cols_map, page_alt_cols
    try:
        root = Path(st.path(book, "row_segment", page_key(page))).parent.parent
    except Exception:            # noqa: BLE001 —— 老 cv 的 store 没有 path：当没挑
        return None
    return alt_cols_map(page_alt_cols(root, page)).get(int(col))


def draft_from_data(book: str, page: int, col: int, store=None) -> tuple[Draft, dict | None]:
    """起稿：active 的 manual-cells 优先，否则现行 row_segment 产物。返回 (草稿, 已有条目或 None)。"""
    from ._cv import ProductStore, page_key
    from ._cv import steps as _s  # noqa: F401 —— 先注册 Step，否则 store.read 的 kind_of() 查不到产物种类
    st = store or ProductStore()
    pc = st.read(book, "row_segment", page_key(page), "cells")
    cc = None if pc is None else next((c for c in pc.columns if c.col == col), None)
    alt_note = ""
    alt_id = _used_alt_id(st, book, page, col)
    if alt_id is not None and pc is not None:
        # 收尾挑了备选切法的列，下游读的是备选那份；照主切法起稿，钉上后备选列不再出、下游退回主切法格线
        # （脉经 1:18:12 两半字并读「輕」，GM2 12-04）。从备选那份起稿。
        ac = next((c for c in (getattr(pc, "alt_columns", None) or [])
                   if c.col == col and (getattr(c, "alt_id", None) or "a1") == alt_id), None)
        if ac is not None:
            cc, alt_note = ac, f"（收尾用备选切法 {alt_id}，从备选那份起稿）"
    content_x = tuple(cc.content_x) if cc is not None and cc.content_x else None
    prev = next((r for r in read_items(items_path())
                 if r.get("id") == f"{book}:{page}:{col}" and r.get("status") == "active"), None)
    free_prev = prev is not None and (prev.get("expected") or {}).get("layout") == "free"
    if prev is not None and not free_prev:
        cells = [dict(c) for c in prev["expected"]["cells"]]
        if content_x is None:
            content_x = (min(c["x0"] for c in cells), max(c["x1"] for c in cells))
        src = "manual-cells"
    else:
        if cc is None:
            raise PinError(f"{book} p{page} 没有 row_segment 产物或没有第 {col} 列：先 products pack fetch，或用 --ys 从零写")
        cells = [{"slot": int(c.slot), "sub": c.sub,
                  "kind": c.kind if c.kind in ("char", "jiazhu_a", "jiazhu_b", "jiazhu_solo", "blank") else "char",
                  "x0": round(float(c.x0), 1), "x1": round(float(c.x1), 1),
                  "y0": round(float(c.y0), 1), "y1": round(float(c.y1), 1)}
                 for c in cc.cells]          # 含 blank：整列钉列全这一列的格，cv 照钉子的格表切、钉里没有的格就没了
        # （12-23 全上古文：草稿只列非 blank 格被照抄成整列钉，列从 25 格截成 15 格丢字，CV2／SGW）
        cells = _renumber(_groups(cells)) if cells else []
        src = "row_segment" + alt_note
        if free_prev:
            src += "（现有钉是 layout=free 页面坐标，不能拿来起稿；写下去会换成列图坐标钉）"
    if content_x is None:
        raise PinError("拿不到本列内容宽：没有产物也没有已写的钉子")
    d = Draft(book, page, col, cells, content_x, src, [int(c["slot"]) for c in cells])
    return d, prev


def product_cells(book: str, page: int, col: int, store=None) -> tuple[list[dict], bool] | None:
    """现行 row_segment 产物里这一列的格 → (格表, 这一列产物本身是不是照钉子切的)；没有产物返回 None。给 `extent_problem` 用。"""
    from ._cv import ProductStore, page_key
    from ._cv import steps as _s  # noqa: F401
    try:
        st = store or ProductStore()
        pc = st.read(book, "row_segment", page_key(page), "cells")
        cc = None if pc is None else next((c for c in pc.columns if c.col == col), None)
    except Exception:  # noqa: BLE001
        return None
    if cc is None:
        return None
    cells = [{"slot": int(c.slot), "kind": c.kind, "y0": float(c.y0), "y1": float(c.y1)} for c in cc.cells]
    return cells, "manual_cells" in (getattr(cc, "flags", None) or [])


MIDDLE_GAP_MIN = 3             # 钉格表中间没盖住的产物格 ≥ 这个数就当缺格（删一两个多切格不算）


def extent_problem(pin_cells: list[dict], prod_cells: list[dict]) -> str | None:
    """钉子的格表没盖住产物里这一列的范围：整列钉是「这一列就这些格」，cv 只出钉里有的格，钉外的格（含 blank）整个丢掉
    （12-23 全上古文 001:121:11 只钉第 25 格 blank，列从 25 格截成 1 格，CV2／SGW）。
    产物里格心落在钉子范围（最上沿到最下沿）之外的格，就返回「缺哪些格」；合并、删中间的格不改范围，不报。"""
    if not pin_cells or not prod_cells:
        return None
    top, bot = min(c["y0"] for c in pin_cells), max(c["y1"] for c in pin_cells)
    out = [c for c in prod_cells if not (top <= (c["y0"] + c["y1"]) / 2 <= bot)]
    if not out:
        # 范围盖住了，但中间整段格没写（头几格＋末格 blank，中间 slot5–24 的 blank 丢了：12-24 全上古文 023:145:4 手写稿的老毛病）：
        # 产物格心不落在任何钉格的 y 范围里、且这样的格 ≥3 个才报（删一两个多切的格、合并格不报）
        gap = [c for c in prod_cells if not any(p["y0"] - 1.0 <= (c["y0"] + c["y1"]) / 2 <= p["y1"] + 1.0 for p in pin_cells)]
        if len(gap) < MIDDLE_GAP_MIN:
            return None
        desc = "、".join(f"第 {c['slot']} 格（{c['kind']}）" for c in sorted(gap, key=lambda c: c["y0"])[:8]) + ("…" if len(gap) > 8 else "")
        return (f"钉子的格表中间缺一整段：产物这一列有 {len(gap)} 格的位置没被钉里任何一格盖住：{desc}。整列钉要把这一列的格都写全"
                f"（含 blank；--kind N=blank 标空格），cv 只出钉里有的格；确属有意加 --allow-partial \"理由\"")
    desc = "、".join(f"第 {c['slot']} 格（{c['kind']}）" for c in sorted(out, key=lambda c: c["y0"]))
    return (f"钉子只盖 y={round(top)}–{round(bot)}，产物这一列在范围外还有 {len(out)} 格：{desc}。整列钉要把这一列的格都写全"
            f"（含 blank；--kind N=blank 标空格）；cv 只出钉里有的格，漏写的会丢。确属有意（如删掉列尾多切的格）加 --allow-partial \"理由\"")


def overlay(d: Draft, before: list[dict], out: Path) -> Path | None:
    """列图上画框：灰＝起稿、红＝新格表，格号标在右边。缓存里没有列图就现算；算不出（缺原图等）返回 None。"""
    try:
        import cv2
        from ._cv import column_key
    except Exception:  # noqa: BLE001
        return None
    try:   # 缺图就现算（同 `guji cache get`：ctx.materialize）
        from ._cv import ImageCache, ProductStore, RunContext, load_book
        from ._cv import steps as _s  # noqa: F401
        ctx = RunContext(load_book(d.book), ProductStore(), ImageCache(), log=lambda _: None)
        p = Path(ctx.materialize("column_image", column_key(d.page, d.col)))
    except Exception:  # noqa: BLE001
        return None
    if not p.exists():
        return None
    img = cv2.cvtColor(cv2.imread(str(p), cv2.IMREAD_GRAYSCALE), cv2.COLOR_GRAY2BGR)
    img = cv2.copyMakeBorder(img, 0, 0, 0, 30, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    for cs, color, dx in ((before, (160, 160, 160), 0), (d.cells, (0, 0, 220), 2)):
        for c in cs:
            cv2.rectangle(img, (int(c["x0"]) + dx, int(c["y0"]) + dx), (int(c["x1"]) - dx, int(c["y1"]) - dx), color, 1)
    for c in d.cells:
        cv2.putText(img, f"{c['slot']}{c.get('sub') or ''}", (int(c["x1"]) + 2, int(c["y0"]) + 14),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 220), 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), img)
    return out


# ── 钉的格数多于真实字数（12-23 全上古文 001 25:5/7/9「按坐标换号」模型钉，空白处放了空格） ──
INK_EMPTY = 0.03            # 格内墨占比低于它算空
EMPTY_MIN = 4               # 空格至少这么多才提
EMPTY_FRAC = 0.3            # 且占非 blank 格的这个比例以上
INKED_MIN = 4               # 且至少有这么多有墨格（整列全空多半是白页／印章页，那是钉成 blank 的事）


def empty_cell_pin_columns(columns: list[dict]) -> list[tuple[int, int, int]]:
    """row_segment 产物里套了人钉（flags 含 manual_cells）的列，非 blank 格里墨占比<INK_EMPTY 的格太多：返回 [(列, 格数, 空格数)]。
    产物里没有「不带钉」的格数（cv 整列替换，n_body_slots 取自钉），用格内墨比近似「钉比实际多放了格」；两本书回放（全上古文 001、全唐文 054／115）
    阈值下：001 恰好抓出 25:5／7／9 三条已知坏钉，全唐文 054 0 条、115 2 条（待看图），所以只告警不拦。"""
    out = []
    for c in columns:
        if "manual_cells" not in (c.get("flags") or []):
            continue
        cs = [x for x in c.get("cells") or [] if x.get("kind") != "blank"]
        if not cs:
            continue
        lo = sum(1 for x in cs if (x.get("ink_ratio") or 0) < INK_EMPTY)
        if lo >= EMPTY_MIN and lo / len(cs) >= EMPTY_FRAC and len(cs) - lo >= INKED_MIN:
            out.append((c.get("col"), len(cs), lo))
    return out
