"""`guji uid align-page`：换过页图、书文还是旧格号的页，账和书文按页一起对齐（12-25，GM2；CV0 后汉书 28:115 试验）。

**格号变、每个字的 u 不变；书文上已公开的号一个不能少、不能换。**
按列内顺序加认字对位，给账和书文生成同一份映射（旧格→新格）。缺省干跑，只出方案、对照表、□补字清单、要移的卡；
``--write`` 先备份再把账行追加进本地账（推库另跑 ``db push --only``）；书文一侧按同一张对照表走
``guji swap book-text --only-pages <页> --table``（见 swap/booktext.py），本命令不碰书文文件。

算法：
1. 书文每一列和包里每一列按字序列比（□／空当通配）打分，每个书文列配一个包列；偏移（包列号－书文列号）整体一致就报「列号整体平移」，
   不靠 --waive swap_allow_char_delete。一列没有任何实字相同的，按整页最常见的偏移配（标「仅位置对应」，单列）。
2. 每对列内用带通配的全局比对（实字相同 +3、□对任何 +1、空位 -1），不同的两个实字不配（各自成未配对，由闸拒）。
3. 书文有 u 的格逐个落到包里的格（账里该 u 的新址）；包里没配上的格是新增格，发新号；账里不在书文的号（空位格）
   落在被占的新址上就退役，没被占就原样保留。

硬闸（任一不过整页拒写，不硬配）：映射一对一；书文每个带 u 的格都配到包里的格（没配上＝公开号会丢，列出，不写）；
书文的 u 都是本册发过的（账里 gone 的号书文在用就复活回新址，into 的拒）；实字变 0（配上的一对里书文实字与包字必须相同，书文实字不能配到空格；□→字单列）；
人裁丢 0（有裁定的 u 一个也不能退役）；页外不动（只追加本页一行）。
"""
from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher  # noqa: F401  （保留给后续用）
from typing import Callable

from .ledger import Ledger, make_line

SRC = "align-page"
_BLANK = ("", "□", "〓", None)
_K = re.compile(r"^(-?\d+):(\d+):(-?\d+)([ab]?)$")


def _parse(a: str):
    m = _K.match(a)
    return (int(m[1]), int(m[2]), int(m[3]), m[4]) if m else None


def _real(c) -> bool:
    return c not in _BLANK


def nw_align(A: list[tuple[str, str]], B: list[tuple[str, str]]) -> tuple[list[tuple[int, int]], int]:
    """带通配的全局比对。A、B：[(格号, 字)]。→ ([(i, j) 配上的下标], 实字相同的个数)。实字不同的两格不配。"""
    n, m = len(A), len(B)
    NEG = -10 ** 9
    S = [[0] * (m + 1) for _ in range(n + 1)]
    T = [[0] * (m + 1) for _ in range(n + 1)]       # 0 对角 1 上 2 左
    for i in range(1, n + 1):
        S[i][0] = -i; T[i][0] = 1
    for j in range(1, m + 1):
        S[0][j] = -j; T[0][j] = 2
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            a, b = A[i - 1][1], B[j - 1][1]
            if _real(a) and _real(b):
                sc = 3 if a == b else NEG
            else:
                sc = 1
            best, t = S[i - 1][j - 1] + sc if sc > NEG // 2 else NEG, 0
            if S[i - 1][j] - 1 > best:
                best, t = S[i - 1][j] - 1, 1
            if S[i][j - 1] - 1 > best:
                best, t = S[i][j - 1] - 1, 2
            S[i][j], T[i][j] = best, t
    pairs = []
    i, j = n, m
    while i > 0 or j > 0:
        t = T[i][j]
        if i > 0 and j > 0 and t == 0:
            pairs.append((i - 1, j - 1)); i -= 1; j -= 1
        elif i > 0 and (j == 0 or t == 1):
            i -= 1
        else:
            j -= 1
    pairs.reverse()
    same = sum(1 for x, y in pairs if _real(A[x][1]) and A[x][1] == B[y][1])
    return pairs, same


def _cols(cells: dict[str, str]) -> dict[int, list[tuple[str, str]]]:
    out: dict[int, list] = {}
    for a, c in cells.items():
        k = _parse(a)
        if k:
            out.setdefault(k[1], []).append((k, a, c))
    return {col: [(a, c) for _, a, c in sorted(v, key=lambda x: (x[0][2], x[0][3]))] for col, v in out.items()}


SHIFT_TOL = 4.0      # 整页平移后配对格中心偏差中位数上限（像素）；后汉书 28:115 实测 0.5，CV0 量 24 页 <2；可用 shift_tol 调
IOU_MIN = 0.5
COL_TOL = 12.0       # 列平移量与「整页平移」或「0」的最大差（像素，横纵绝对差之和）


def _iou(a, b) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    i = max(0, x1 - x0) * max(0, y1 - y0)
    u = a[2] * a[3] + b[2] * b[3] - i
    return i / u if u > 0 else 0.0


def _ctr(b):
    return (b[0] + b[2] / 2, b[1] + b[3] / 2)


def _median(v):
    v = sorted(v)
    n = len(v)
    return 0.0 if not n else (v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2)


def pos_pairs(bt_boxes: dict, new_boxes: dict, anchors: list[tuple[str, str]], skip: set | frozenset = frozenset()):
    """按整页平移后的书文框位置配对。anchors：格序＋认字配出的 (书文格, 新格)，只用来估平移（取中心差中位数）。
    → (pairs, (dx, dy), 配对格中心偏差中位数, 盖住表 {书文格: 盖住它中心的新格}）。一对一，IoU 大的先配，IoU<IOU_MIN 不配。"""
    ds = [(_ctr(new_boxes[k])[0] - _ctr(bt_boxes[a])[0], _ctr(new_boxes[k])[1] - _ctr(bt_boxes[a])[1])
          for a, k in anchors if a in bt_boxes and k in new_boxes]
    dx, dy = (_median([d[0] for d in ds]), _median([d[1] for d in ds])) if ds else (0.0, 0.0)
    # 平移按列算（CV0 12-25）：每列的平移量只能接近整页平移量，或接近 0（这列书文框本来就是新图坐标）；两样都不像整页拒。
    # 一列里配得上的锚格太少（<3）算不稳：整页平移量、0 两个候选各试一次，只有一个配得上才用，否则整页拒。
    percol: dict[str, list] = {}
    for a, k in anchors:
        if a in bt_boxes and k in new_boxes:
            percol.setdefault(a.split(":")[1], []).append((_ctr(new_boxes[k])[0] - _ctr(bt_boxes[a])[0], _ctr(new_boxes[k])[1] - _ctr(bt_boxes[a])[1]))
    probs: list[str] = []
    cols: dict[str, list[str]] = {}
    for a in bt_boxes:
        cols.setdefault(a.split(":")[1], []).append(a)

    def _fit(cs, off) -> int:
        n = 0
        for a in cs:
            b = bt_boxes[a]
            m = [b[0] + off[0], b[1] + off[1], b[2], b[3]]
            n += any(_iou(m, nb) >= IOU_MIN for nb in new_boxes.values())
        return n

    off: dict[str, tuple] = {}
    for c, cs in cols.items():
        v = percol.get(c, [])
        if len(v) >= 3:
            o = (_median([d[0] for d in v]), _median([d[1] for d in v]))
            if min(abs(o[0] - dx) + abs(o[1] - dy), abs(o[0]) + abs(o[1])) > COL_TOL:
                probs.append(f"第 {c} 列平移量 ({o[0]:.0f},{o[1]:.0f}) 既不接近整页平移 ({dx:.0f},{dy:.0f}) 也不接近 0：整页拒")
            off[c] = o
        else:
            ok = [o for o in ((dx, dy), (0.0, 0.0)) if _fit(cs, o) * 2 >= len(cs)]
            if len(ok) == 2 and abs(dx) + abs(dy) <= COL_TOL:
                ok = ok[:1]                       # 整页平移本来就≈0，两个候选是同一个
            if len(ok) != 1:
                probs.append(f"第 {c} 列锚格太少算不稳，整页平移量与 0 两个候选{'都' if ok else '都不'}配得上：整页拒")
                off[c] = (dx, dy)
            else:
                off[c] = ok[0]
    moved = {a: [b[0] + off[a.split(":")[1]][0], b[1] + off[a.split(":")[1]][1], b[2], b[3]] for a, b in bt_boxes.items()}
    cand = sorted(((_iou(moved[a], nb), a, k) for a in moved if a not in skip for k, nb in new_boxes.items()), reverse=True)
    pairs, ua, uk = [], set(), set()
    for io, a, k in cand:
        if io < IOU_MIN:
            break
        if a in ua or k in uk:
            continue
        pairs.append((a, k)); ua.add(a); uk.add(k)
    res = [max(abs(_ctr(new_boxes[k])[0] - _ctr(moved[a])[0]), abs(_ctr(new_boxes[k])[1] - _ctr(moved[a])[1])) for a, k in pairs]
    cover = {}
    for a, b in moved.items():
        cx, cy = _ctr(b)
        for k, nb in new_boxes.items():
            if nb[0] <= cx <= nb[0] + nb[2] and nb[1] <= cy <= nb[1] + nb[3]:
                cover[a] = k
                break
    return pairs, (dx, dy), _median(res), cover, probs


def _nb_paired(a: str, A: dict, p_of_a: dict) -> bool:
    """书文格 a 在本列前后两个邻格（有的话）都配上了。"""
    for col in A.values():
        ks = [x[0] for x in col]
        if a in ks:
            i = ks.index(a)
            return all(ks[j] in p_of_a for j in (i - 1, i + 1) if 0 <= j < len(ks))
    return False


def _center_in(b, boxes) -> bool:
    cx, cy = b[0] + b[2] / 2, b[1] + b[3] / 2
    return any(x[0] <= cx <= x[0] + x[2] and x[1] <= cy <= x[1] + x[3] for x in boxes)


def plan(led: Ledger, page: int, bt_cells: dict[str, tuple[int | None, str | None]], pack_chars: dict[str, str | None],
         *, cut_boxes: dict | None = None, decided_u: set[int] | None = None, carded_u: set[int] | None = None,
         card_cells: dict[int, list[str]] | None = None, bt_boxes: dict | None = None, shift_tol: float = SHIFT_TOL, by: str = "GM2", issue_floor: int = 0,
         blank_seen: dict[int, str] | None = None, by_order: bool = False,
         forced_pairs: dict[str, str] | None = None) -> dict:
    """纯函数。``blank_seen``：书线看图清单 {u: 出处}，看过确实无字的空格。用户 12-28 定「满足四条就自己退」：
    看图无字（在清单里）、无人裁无读者票（``decided_u``）、没有开着的卡（``carded_u``，卡先处理）、留记录（写进账行 why）；缺一条保留。
    清单只对书文是 □／空的格起作用，不管它有没有被新框盖住。``bt_cells``：书文本页 {页:列:格 → (u 或 None, 字)}；``pack_chars``：包里本页 {页:列:格 → 字}（含空格）；
    ``by_order``（WYG 12-30，用户「文渊阁的问题都由你来修复」）：旧书文框位不可信（盖章列旧切分框乱）时不看框、只按列内字序配——调用方不给 bt_boxes／cut_boxes，
    这里再加一条硬闸：配上的实字对必须 ≥3 个，且书文每个实字格都配上同字（实字丢／实字变照旧整页拒），人裁丢 0、卡压着、□ 无看图清单退役等闸一条不松。
    ``forced_pairs``（只在 by_order 下用）：书线看图定的 {书文格: 新格}（□ 格没有字序可对时，按页图指定落点），不参与字序对位，直接成对；
    指定格不存在拒；书文实字与包字不同照旧按「实字变」拒。
    ``decided_u``：有人裁／读者票的 u（人裁丢 0 用）。``card_cells``：开着的卡 {u: [卡格…]}（给并号闸认「卡已在最终号、同一格」；
    None＝不知道卡在哪格，并号闸照旧见卡就拒）。→ {"lines", "probs", "pairs", "adds", "fills", "gone", "shift", ...}"""
    book = led.book
    blank_seen = blank_seen or {}
    blank_used: dict[int, str] = {}
    probs: list[str] = []
    row = led.page(page)
    if row is None:
        return {"lines": [], "probs": [f"第 {page} 页账上没有行"], "pairs": [], "adds": [], "fills": [], "gone": [], "shift": {}}
    old = {k.split(":", 1)[1]: int(u) for k, u in row["map"].items()}
    ret, umax, cur = led.retired(), led.u_max(), led.current()
    bt_chars = {a: c for a, (u, c) in bt_cells.items()}
    bt_u = {a: u for a, (u, c) in bt_cells.items() if isinstance(u, int)}
    revive: set[int] = set()
    into_used: dict[str, int] = {}
    for a, u in bt_u.items():
        if u in ret:
            if "into" in ret[u]:
                into_used[a] = u            # 并入别号的号：不复活，下面顺并入记录找最终号（□ 看是否被新框盖住）
            else:
                revive.add(u)          # gone 的号：书文在用，复活回新址（公开号一个不能少）
        elif u > umax:
            probs.append(f"书文 {a} 的 u{u} 超过本册 u_max={umax}，账没发过")
    for u in {u for u in bt_u.values()}:
        k = next((kk for kk, uu in cur.items() if uu == u), None)
        if k is not None and int(k.split(":")[1]) != page:
            probs.append(f"u{u} 账里现行在别页的格 {k}，书文在本页，不处理")
    # 按字序配时，书线看图确认「无字」的 □（无人裁、无读者票、无开着的卡）先不参与字序对位——它们本来就要退号，留着会把多出来的 □ 配到别的字位上
    _skip_blank = ({a for a, u in bt_u.items() if u in blank_seen and u not in (decided_u or set()) and u not in (carded_u or set()) and not _real(bt_chars.get(a))}
                   if by_order and blank_seen else set())
    _fp = dict(forced_pairs or {}) if by_order else {}
    for fa, fk in list(_fp.items()):
        if fa not in bt_chars or fk not in pack_chars:
            probs.append(f"指定配对 {fa}→{fk}：{'书文' if fa not in bt_chars else '包里'}没有这一格，拒")
            _fp.pop(fa)
    # 普通模式（看框位配）下的指定配对：框位配完后，这几对按书线看图结果覆盖（如旧框同时盖住夹注两字，框位把 a 配给了 b）
    _fp_over = dict(forced_pairs or {}) if not by_order else {}
    for fa, fk in list(_fp_over.items()):
        if fa not in bt_chars or fk not in pack_chars:
            probs.append(f"指定配对 {fa}→{fk}：{'书文' if fa not in bt_chars else '包里'}没有这一格，拒")
            _fp_over.pop(fa)
    if len(set(_fp.values())) != len(_fp) or len(set(_fp_over.values())) != len(_fp_over):
        probs.append("指定配对里有两个书文格指向同一个新格，拒")
    A = _cols({a: c for a, c in bt_chars.items() if a not in _skip_blank and a not in _fp})
    B = _cols({k: c for k, c in pack_chars.items() if k not in set(_fp.values())})
    # 1. 列配对
    score: dict[tuple[int, int], tuple[int, list]] = {}
    for ca, la in A.items():
        for cb, lb in B.items():
            if abs(cb - ca) <= 3:
                pr, same = nw_align(la, lb)
                score[(ca, cb)] = (same, pr)
    colmap: dict[int, int] = {}
    used: set[int] = set()
    for (ca, cb), (same, _) in sorted(score.items(), key=lambda kv: (-kv[1][0], abs(kv[0][1] - kv[0][0]))):
        if ca in colmap or cb in used or same == 0:
            continue
        colmap[ca] = cb; used.add(cb)
    shift = Counter(cb - ca for ca, cb in colmap.items())
    mode = shift.most_common(1)[0][0] if shift else 0
    positional = []
    for ca in A:
        if ca not in colmap and (ca + mode) in B and (ca + mode) not in used:
            colmap[ca] = ca + mode; used.add(ca + mode); positional.append(ca)
    shift = Counter(cb - ca for ca, cb in colmap.items())
    # 2. 列内配对
    pairs: list[tuple[str, str]] = []
    for ca, cb in sorted(colmap.items()):
        la, lb = A[ca], B[cb]
        pr, _ = nw_align(la, lb)
        pairs += [(la[i][0], lb[j][0]) for i, j in pr]
    pairs += sorted(_fp.items())
    pos_mode = bool(bt_boxes) and bool(cut_boxes)
    cover: dict[str, str] = {}
    mism: list[tuple[str, str]] = []
    if pos_mode:
        anchors = [(a, k) for a, k in pairs if _real(bt_chars.get(a)) and bt_chars.get(a) == pack_chars.get(k)] or pairs
        bb = {a: b for a, b in bt_boxes.items() if a in bt_cells}
        npairs, sh, med, cover, cprobs = pos_pairs(bb, {k: v for k, v in cut_boxes.items() if k in pack_chars}, anchors,
                                                         skip={a for a in into_used if not _real(bt_chars.get(a))})
        if not npairs or med > shift_tol:
            probs.append(f"整页平移后配对格中心偏差中位数 {med:.1f}px > {shift_tol}px（平移 {sh[0]:.0f},{sh[1]:.0f}）：框对不上，整页拒")
        probs += cprobs
        # 字相同、格序配上、书文框中心落在这个新框里，只是框高／宽变了使 IoU<IOU_MIN：算配上（05 页 2 题列首格「異」、末格「一」，框高 124→150，IoU 0.5 以下）。
        # 只救实字、一对一、且新格没被别的书文格配走；位置差异大的（中心不在新框内）仍不配。
        _ua, _uk = {a for a, _ in npairs}, {k for _, k in npairs}
        def _inside(a, k):
            """小框几乎整个落在大框里（交集/小框面积≥0.8）：尾格墨少、重新收框后框变小（汉书 21 页 59 列 3 末双行「曰」「一」）。"""
            b1, b2 = bb.get(a), cut_boxes.get(k)
            if not b1 or not b2:
                return False
            x0, y0 = max(b1[0], b2[0]), max(b1[1], b2[1])
            x1, y1 = min(b1[0] + b1[2], b2[0] + b2[2]), min(b1[1] + b1[3], b2[1] + b2[3])
            i = max(0, x1 - x0) * max(0, y1 - y0)
            m = min(b1[2] * b1[3], b2[2] * b2[3])
            return m > 0 and i / m >= 0.8
        rescued = [(a, k) for a, k in pairs if a not in _ua and k not in _uk and _real(bt_chars.get(a))
                   and bt_chars.get(a) == pack_chars.get(k) and (cover.get(a) == k or _inside(a, k))]
        npairs = list(npairs) + rescued
        pairs = npairs
        shift_info = {"dx": sh[0], "dy": sh[1], "median_dev": med}
    if _fp_over:
        _da, _dk = set(_fp_over), set(_fp_over.values())
        pairs = [(a, k) for a, k in pairs if a not in _da and k not in _dk] + sorted(_fp_over.items())
    p_of_a = {}
    for a, k in pairs:
        if a in p_of_a:
            probs.append(f"书文 {a} 配了两个新格")
        p_of_a[a] = k
    seen_k = Counter(k for _, k in pairs)
    for k, n in seen_k.items():
        if n > 1:
            probs.append(f"新格 {k} 被配了 {n} 次（不一对一）")
    # 2b. 书文用了账里已并入别号的 u（CV0／总管 12-25 定的次序）：
    #   □：被新框盖住就退役（公开号和旧号一起列清单，账里并入记录不动）；没盖住拒。
    #   实字：顺并入记录找最终号，五样都满足才改用最终号并列清单——最终号仍有效、在同一页、书文没有别的格在用、框对得上（位置配对）、
    #   书文字与配上的新框的包字相同；一样不满足整页拒。旧号或最终号上有人裁／读者票／开卡一律拒。
    into_final: list[tuple[str, int, int]] = []       # (书文格, 旧 u, 最终 u)：实字改用最终号
    into_retired: list[tuple[str, int, int | None]] = []   # (书文格, 旧 u, 最终 u)：□ 退役
    card_ok: list[tuple[str, int, int, str]] = []    # (书文格, 旧 u, 最终 u, 卡格)：最终号上的卡已在新格，不算压着
    for a, u in sorted(into_used.items()):
        f, seen = u, {u}
        while f in ret and "into" in ret[f] and ret[f]["into"] not in seen:
            f = int(ret[f]["into"]); seen.add(f)
        bad_u = [x for x in (u, f) if x in (decided_u or set()) or x in (carded_u or set())]
        # 卡随号走（12-29 定）：只有最终号上有开着的卡，且两个号都没有人裁／读者票 → 不算压着；卡不在新格的跟着最终号挪过去（pending remap）。
        # 旧号上有开着的卡、卡在哪格查不到照旧拒；后面五样核对一样不少。
        k_new = p_of_a.get(a)
        if (bad_u == [f] and f != u and _real(bt_chars.get(a)) and not {u, f} & (decided_u or set())
                and k_new is not None and (card_cells or {}).get(f)):
            card_ok.append((a, u, f, k_new))
            bad_u = []
        # □ 走退役那条路的同样认（WYG 12-28 第二次）：旧格被新框盖住、最终号在书文里只有一个 □ 格。
        # 两个 □ 并成一框时最终号那格按 IoU 可能配不上：同一个新框也盖住它、且没配给别的书文格，就配给它（否则报空位）。
        elif (bad_u == [f] and f != u and pos_mode and a in cover and not _real(bt_chars.get(a))
                and not {u, f} & (decided_u or set())):
            afs = [x for x, v in bt_u.items() if v == f]
            if len(afs) == 1 and not _real(bt_chars.get(afs[0])):
                af = afs[0]
                kf = p_of_a.get(af)
                merged = kf is None and cover.get(af) == cover[a] and cover[a] not in {kk for x, kk in pairs if x != a}
                if merged:
                    kf = cover[a]
                if kf is not None and (card_cells or {}).get(f):
                    if merged:
                        p_of_a[af] = kf
                        pairs.append((af, kf))
                    card_ok.append((a, u, f, kf))
                    bad_u = []
        if bad_u:
            probs.append(f"书文 {a} 的号 u{u}（并入最终 u{f}）：u{bad_u} 上有人裁／读者票／开着的卡，拒，交书线核")
            continue
        c = bt_chars.get(a)
        if not _real(c):
            p_of_a.pop(a, None)
            pairs = [(x, k) for x, k in pairs if x != a]
            if u in blank_seen and not (pos_mode and a in cover):
                blank_used[u] = blank_seen[u]
                into_retired.append((a, u, f if f != u else None))
            elif pos_mode and a in cover:
                into_retired.append((a, u, f if f != u else None))
            elif not pos_mode:
                probs.append(f"书文 {a}（□，u{u} 已并入别号）：没有书文框位置，判不了新框是否盖住，拒")
            else:
                probs.append(f"书文 {a}（□，u{u} 已并入别号）没被新框盖住，拒")
            continue
        k = p_of_a.get(a)
        fcell = next((kk for kk, uu in cur.items() if uu == f), None)
        why = None
        if f in ret or fcell is None:
            why = f"最终号 u{f} 已无效"
        elif int(fcell.split(":")[1]) != page:
            why = f"最终号 u{f} 在别页 {fcell}"
        elif any(x != a and v == f for x, v in bt_u.items()):
            why = f"书文别的格也在用最终号 u{f}"
        elif k is None or not pos_mode:
            why = "没有位置配上的新框"
        elif bt_chars.get(a) != pack_chars.get(k):
            why = f"书文字「{bt_chars.get(a)}」≠包字「{pack_chars.get(k)}」"
        if why:
            probs.append(f"书文 {a}（「{c}」，u{u} 已并入 u{f}）：{why}，拒，交书线核")
        else:
            into_final.append((a, u, f))
    # 3. 闸
    miss = [a for a in bt_u if a not in p_of_a and a not in {x for x, _, _ in into_retired}]
    # □ 尾格（无字、无裁定、无卡）新包没有对应格：旧位置中心被已配上的新格盖住 → 号退役（记录进清单）；
    # 其余（有没有字墨要看图、位置算不出）一律照旧拒，不硬判（CV0/协调者 12-25 口径，保守）
    tail_retired: list[tuple[str, int]] = []
    tail_moved: list[tuple[str, int]] = []
    old_cell = {u: a for a, u in old.items()}
    new_boxes = [v for k, v in (cut_boxes or {}).items() if k in {kk for _, kk in pairs}]
    paired_cells = {kk for _, kk in pairs}

    def _retire_tail(a, u):
        oc = old_cell.get(u)
        if oc is not None and oc != a and _real(pack_chars.get(oc)) and oc not in paired_cells:
            tail_moved.append((a, u))        # 号在账里属于包里一个有实字的格（真字不丢号）：书文这个 □ 格只是让位，号留给那个格
        else:
            tail_retired.append((a, u))
        miss.remove(a)

    for a in list(miss):
        u, c = bt_u[a], bt_chars.get(a)
        if _real(c) or u in (decided_u or set()) or u in (carded_u or set()):
            continue
        if u in blank_seen:              # 看图清单：无字（四条里另三条上面已核）
            _retire_tail(a, u)
            if (a, u) in tail_retired:
                blank_used[u] = blank_seen[u]
            continue
        if pos_mode:
            if a in cover:               # 书文框（旧号账里没框也用书文框）整页平移后被新框盖住
                _retire_tail(a, u)
            continue
        ob = (row.get("boxes") or {}).get(f"{book}:{old_cell.get(u)}") if u in old_cell else None
        if ob and new_boxes and _center_in(ob, new_boxes):
            _retire_tail(a, u)
    if pos_mode:                          # 一个新框盖住两个以上书文实字格＝两字并一框：整页拒（不当□退役）
        by_k: dict[str, list[str]] = {}
        for a, k in cover.items():
            if _real(bt_chars.get(a)):
                by_k.setdefault(k, []).append(a)
        for k, As in by_k.items():
            if len(As) > 1:
                probs.append(f"两字并一框：新格 {k} 盖住书文实字格 {sorted(As)}，整页拒（等切分修好）")
    for a in miss:
        c = bt_chars.get(a)
        probs.append(f"{'实字丢' if _real(c) else '空位'}：书文 {a}（u{bt_u[a]}，字 {c}）没配上包里的格：公开号会丢，不写")
    fills, changes = [], []
    for a, k in pairs:
        bc, pc = bt_chars.get(a), pack_chars.get(k)
        if _real(bc) and not _real(pc):
            probs.append(f"实字变：书文 {a} 的「{bc}」配到包里的空格 {k}")
        elif _real(bc) and _real(pc) and bc != pc:
            if pos_mode and _nb_paired(a, A, p_of_a):
                mism.append((a, k))      # 框对得上且同列前后格也配上：书文字不变，进清单给书线抽看
            else:
                probs.append(f"实字变：书文 {a}「{bc}」≠ 包 {k}「{pc}」")
        elif not _real(bc) and _real(pc):
            fills.append((a, k, bt_u.get(a), pc))
    un_real = [a for a, c in bt_chars.items() if _real(c) and a not in p_of_a]
    for a in un_real:
        if a not in miss:
            probs.append(f"实字丢：书文 {a}「{bt_chars[a]}」没有对应格")
    if by_order:                          # 按字序配：配上的实字对 ≥3；实字丢／变上面已拒，这里只补「配得太少」
        n_real = sum(1 for a, k in pairs if _real(bt_chars.get(a)) and bt_chars.get(a) == pack_chars.get(k))
        if n_real < 3:
            probs.append(f"按字序配：配上同字的实字只有 {n_real} 个（<3），不够认这页，整页拒")
    # 新账行
    new = {}
    fin = {a: f for a, _, f in into_final}
    for a, k in pairs:
        if a in fin:
            new[f"{book}:{k}"] = fin[a]
        elif a in bt_u:
            new[f"{book}:{k}"] = bt_u[a]
    paired_k = {k for _, k in pairs}
    # 账里不在书文的号：原址没被占就保留，被占就退役
    revive -= {u for _, u in tail_retired}
    gone: list[int] = [u for _, u in tail_retired if u not in ret]
    bt_us = (set(bt_u.values()) - {u for _, u in tail_retired} - {u for _, u in tail_moved}) | set(fin.values())
    keep_extra: dict[str, int] = {}
    tail_us = {u for _, u in tail_retired}
    for a, u in old.items():
        if u in bt_us or u in tail_us:      # □尾格退役的号：账里原址也不再留（否则写出「既退役又在用」，GM2 12-26 后汉书 25:25、28:115）
            continue
        key = f"{book}:{a}"
        if key in new or a in paired_k or a not in pack_chars:
            if key in new or a in paired_k:
                gone.append(u)
            else:
                pass          # 原址已不在包里：这个号随旧格消失，退役
                gone.append(u)
        else:
            keep_extra[key] = u
    new.update(keep_extra)
    decided_u = decided_u or set()
    for u in gone:
        if u in decided_u:
            probs.append(f"u{u} 有裁定，要退役：人裁不能丢")
    adds = [k for k in pack_chars if k not in paired_k and f"{book}:{k}" not in new]
    nxt = max(umax, int(issue_floor or 0))     # 新格发号下限：账、book-text（含已作废、表格格的号）取大，不发书文已用过的号（12-28 SJ 问）
    add_u: dict[str, int] = {}
    for k in sorted(adds, key=lambda s: [int(x) if x.lstrip('-').isdigit() else 0 for x in re.findall(r"-?\d+", s)] + [s]):
        if k in old and (old[k] not in bt_us) and old[k] not in tail_us:      # 原址号被 □尾格退役的，实字格要发新号（后汉书 28:115:5:2 六）
            continue
        nxt += 1; add_u[k] = nxt; new[f"{book}:{k}"] = nxt
    vals = list(new.values())
    for u in sorted({x for x in vals if vals.count(x) > 1}):
        probs.append(f"写后 u{u} 占了两格")
    for u in sorted(set(gone) & set(vals)):
        probs.append(f"u{u} 既要退役又留在新账里，拒")
    lines: list[dict] = []
    if not probs:
        from .adopt import _read_key
        m = dict(sorted(new.items(), key=lambda kv: _read_key(kv[0])))
        boxes = {f"{book}:{k}": v for k, v in (cut_boxes or {}).items() if f"{book}:{k}" in m} or None
        chars = {f"{book}:{k}": c for k, c in pack_chars.items() if _real(c) and f"{book}:{k}" in m}
        for a, k, u, c in fills:
            chars[f"{book}:{k}"] = c
        for a, k in mism:
            chars[f"{book}:{k}"] = bt_chars[a]
        jump = [{"u": u, "into": f, "was": f"into:{ret[u]['into']}"} for _, u, f in into_final if int(ret[u]["into"]) != f]   # 旧号留跳转：直接指向最终号（旧号不删、不再分给别的格）
        lin = jump + [{"u": u, "revived": True} for u in sorted(revive)] + [{"u": u, "gone": True} for u in sorted(set(gone))] + [{"u": u, "new": True, "src": SRC} for u in add_u.values()]
        d = make_line(book, page, row.get("cells_sha"), m, boxes=boxes, chars=chars or None, lineage=lin, src=SRC,
                      via={"align_page": len(pairs), "by": by}, by=by)
        d["why"] = f"换页图后账与书文按页对齐：列偏移 {dict(shift)}" + ("；按字序配（旧框位不可信，实字一一同字）" if by_order else "")
        if blank_used:                   # 四条之「留记录」：按看图清单退的号与出处写进账行
            d["why"] += "；看图无字退号 " + "、".join(f"u{u}（{blank_used[u]}）" for u in sorted(blank_used))
        lines.append(d)
    return {"lines": lines, "probs": probs, "pairs": pairs, "adds": add_u, "fills": fills, "gone": sorted(set(gone)), "revived": sorted(revive), "tail_retired": tail_retired, "into_final": into_final, "jump": [(x["u"], x["into"]) for x in (locals().get("jump") or [])], "into_retired": into_retired, "blank_used": blank_used, "card_ok": [x for x in card_ok if (x[0], x[1], x[2]) in into_final + into_retired], "mism": mism, "pos": locals().get("shift_info"),
            "shift": dict(shift), "positional_cols": positional, "map_before": old, "map_after": {k.split(':', 1)[1]: u for k, u in new.items()}}


def table_rows(res: dict, bt_cells: dict, pack_chars: dict) -> list[list[str]]:
    """对照表（swap book-text --table 同格式）：旧格 新格 旧字 新字 类别 IoU 标点锚 专名锚 说明。"""
    rows = []
    for a, k in res["pairs"]:
        oc, nc = bt_cells.get(a, (None, ""))[1], pack_chars.get(k)
        kind = "改号" if a != k else "不变"
        note = "按u" + ("；改字（□补字）" if not _real(oc) and _real(nc) else "")
        rows.append([a, k, oc or "", nc or "", kind, "", "", "", note])
    for k, u in res["adds"].items():
        rows.append(["", k, "", pack_chars.get(k) or "", "增", "", "", "", f"新号 u{u}"])
    return rows
