"""一页两份切分之间的 u 继承（纯函数，不碰文件、不碰 cv）。

规则（CV0 设计「字格永久编号 u」方案·拆并，guji-format spec 02 §4.10）按下面的顺序走，前一档配上的格后一档不再看：

0. **有字旧格不配给空格**（11-26）：旧格有字、新格是空格（``c == ""``，字块里没墨）的一对在第 1、2 档不配，拆时也不让空格沿用；
   空格只接空格或发新号。只影响以后的入账，已发出的 u 不改。
1. **框 IoU**：同页格框 IoU ≥ ``IOU_MIN``（0.5）一对一，按 IoU 从大到小贪心配（口径同 ``swap/booktext.cell_table``）。
2. **中心距**：剩下的细字（如「一」）框小、IoU 不够：中心距 < 0.6×较大边、且同字（两边都有字时；有一边没字则要同格号）的，
   按中心距从近到远配。比 ``swap/booktext.cell_table`` 严一点：两边有字时不认「同号异字」，补字后整列顺移会骗过它。
3. **拆**：一个旧格的框里落着两个以上新格（新格面积 ≥ ``CONTAIN`` 落在旧格里）——半格、夹注拆 a/b、一格重切成两格。
   读序在前的那格沿用旧 u，其余发新号、记 ``split_from``；例外：拆出的不是夹注半格、且几格里**恰有一格**与旧格同字，就由它沿用（漏切补字的
   典型：旧格「玄」其实压着「地玄」两字，重切成两格后「玄」该留原 u，「地」是新补的）。旧格已经和某新格 IoU ≥ ``IOU_SAME`` 配上的（框几乎没动，
   只是里面多切出一小块），那一对不动，多出来的格照样记 ``split_from``。
4. **并**：一个新格的框里落着两个以上旧格（旧格面积 ≥ ``CONTAIN`` 落在新格里）。留较小的 u，别的记 ``into``，不复用。
   （12-22 起）并进去的旧格有字（书文或裁定）、新格是空格或另一个字的，**不记 ``into``**，记 ``gone`` 并放进 ``PageMatch.merge_conflicts`` 报出来。
   （12-24 起）被并旧格有字、而新格的高或宽 ≥ ``MERGE_SIZE_RATIO``（1.8）× 旧格的，同样不记 ``into``、记 ``gone`` 并报出（新格盖住了不止一个字）。
   新格已经和某旧格 IoU ≥ ``IOU_SAME`` 配上的，留那一格的 u。
5. **字序列兜底**：两边剩下的格按读序取字，``difflib`` 对齐，相同的字一对一配（□、〓、空字不参与）。两边都要有字，
   且位置对得上（框重叠，或同号，或同列格序差 ≤1），只凭字相同不挂。
6. 还剩的新格发新号（``new``）；还剩的旧格记消失（``gone``）。

输出的 ``lineage`` 只记 **不是一对一继承** 的事：``{u, new: true}``、``{u, split_from: U}``、``{u, into: U}``、``{u, gone: true}``。
"""
from __future__ import annotations

import difflib
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

IOU_MIN = 0.5        # 同 swap/booktext.IOU_MIN
IOU_SAME = 0.85      # 框几乎没动（同 cv feedback/bindings.IOU_SAME）
MERGE_SIZE_RATIO = 1.8   # 并号：新格的高或宽比被并旧格大这么多倍，且旧格有字 → 不并（12-24 汉书 28:2:1：两个字的旧格被并进 2 倍高的新格）
HALF_DOM_MIN = 0.3      # 拆成夹注半格：旧框重叠最大的那格至少要有这么多
HALF_DOM_RATIO = 3.0    # 且比其余各格大这么多倍，才不按先读沿用
CONTAIN = 0.6        # 拆并：小格面积有这么多落在大格里才算「在里面」
NO_TEXT = frozenset({"", "□", "〓"})


@dataclass(frozen=True)
class Cell:
    """一格：完整格号、框（左上原点 ``[x0, y0, x1, y1]``，可无）、字（可无）。列表顺序＝读序。"""
    id: str
    box: tuple[float, float, float, float] | None = None
    c: str | None = None          # None＝不知道；""＝空格（切出了格、没有墨）
    r: str | None = None          # 这格 u 已有的裁定字（人裁／AI 裁定都算；书文是 □ 但裁定有字的并格靠它认出来）


@dataclass
class PageMatch:
    map: dict[str, int]                         # 新格号 → u（按新格读序）
    lineage: list[dict] = field(default_factory=list)
    via: Counter = field(default_factory=Counter)   # 各档配上的格数：iou／center／split／merge／text／new／gone
    # 并号字不同、没记 into 而记了 gone 的旧格：{old, u, char（旧字或裁定字）, into（新格号）, new_char}，调用方要报出来、进待核清单
    merge_conflicts: list[dict] = field(default_factory=list)
    # 只报不拦（12-24 闸 B）：并号时幸存号上有裁定、新格字与裁定字不同：{u, ruling, new_char, into（新格号）, absorbed（被并的 u 们）}
    merge_notes: list[dict] = field(default_factory=list)
    split_unmatched: list[dict] = field(default_factory=list)       # 夹注拆半、旧号裁定字与两半都对不上：两半发新号、旧号 gone


def xywh_to_box(b) -> tuple[float, float, float, float] | None:
    if not b:
        return None
    x, y, w, h = b
    return (x, y, x + w, y + h)


def _area(a) -> float:
    return max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])


def _inter(a, b) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def iou(a, b) -> float:
    i = _inter(a, b)
    u = _area(a) + _area(b) - i
    return i / u if u > 0 else 0.0


def _inside(small, big) -> float:
    """small 有多大比例落在 big 里。"""
    s = _area(small)
    return _inter(small, big) / s if s > 0 else 0.0


def fresh(new: Sequence[Cell], next_u: Callable[[], int]) -> PageMatch:
    """一页头一次入账：按读序发新号。"""
    m = PageMatch(map={})
    for n in new:
        m.map[n.id] = next_u()
        m.lineage.append({"u": m.map[n.id], "new": True})
        m.via["new"] += 1
    return m


def _real(c: str | None) -> bool:
    return bool(c) and c not in NO_TEXT


def merge_conflict(p: Cell, n: Cell, norm: Callable[[str], str] | None = None) -> str | None:
    """旧格 ``p`` 并进新格 ``n`` 会不会把字弄丢：旧格有字（书文或裁定）、而新格是空格或另一个字 → 返回旧格的那个字；否则 None。
    新格字未知（``None``）不判。书文 □ 但有裁定字的也算有字（汉书 15 26:1:12：旧 11a/11b 书文 □，裁定「土」「加」）。"""
    f = norm or (lambda x: x)
    if n.c is None:
        return None
    mine = [x for x in (p.r, p.c) if _real(x)]
    if not mine:
        return None
    if _real(n.c) and any(f(x) == f(n.c) for x in mine):
        return None
    return mine[0]


def _too_big(p: Cell, n: Cell, ratio: float = MERGE_SIZE_RATIO) -> bool:
    """被并旧格有字（书文或裁定），新格的高或宽 ≥ ratio × 旧格 → 这不是「同一个字被多切了」，是新格盖住了不止一个字（CV0 12-24）。
    旧格没字（空白格）照并；新格字＝旧格字（同一个字被多切了）也照并。"""
    if not (_real(p.c) or _real(p.r)) or not p.box or not n.box:
        return False
    ph, pw = p.box[3] - p.box[1], p.box[2] - p.box[0]
    nh, nw = n.box[3] - n.box[1], n.box[2] - n.box[0]
    return (ph > 0 and nh / ph >= ratio) or (pw > 0 and nw / pw >= ratio)


def _col_slot(cid: str) -> tuple[str, int] | None:
    """格号 ``册:页:列:格[ab]`` → (列, 格序)；认不出返回 None。"""
    import re
    m = re.match(r"^[^:]*:\d+:([^:]+):(\d+)", cid or "")
    return (m.group(1), int(m.group(2))) if m else None


def _text_ok(p: Cell, n: Cell) -> bool:
    """字兜底只认「位置也对得上」的一对：框有重叠，或同号，或在同一列且格序差 ≤1。
    只凭字相同不挂（12-24 三国志 14：版心 u19873 被挂到正文 85:1:19b「全」，两框不重叠）。"""
    if p.id == n.id:
        return True
    if p.box and n.box and _inter(p.box, n.box) > 0:
        return True
    a, b = _col_slot(p.id), _col_slot(n.id)
    return bool(a and b and a[0] == b[0] and abs(a[1] - b[1]) <= 1)


def match_page(prev: Sequence[Cell], prev_u: dict[str, int], new: Sequence[Cell],
               next_u: Callable[[], int], norm: Callable[[str], str] | None = None,
               same_char: Callable[[str | None, str | None], bool] | None = None) -> PageMatch:
    """上一份切分 ``prev``（格号 → u 见 ``prev_u``）→ 这一份 ``new``。``next_u()`` 每调一次发一个新号。"""
    P = {p.id: p for p in prev}
    N = {n.id: n for n in new}
    order = {n.id: i for i, n in enumerate(new)}
    pair: dict[str, str] = {}           # new → prev（一对一继承）
    rev: dict[str, str] = {}            # prev → new
    via: dict[str, str] = {}
    pair_iou: dict[str, float] = {}

    def link(n: str, p: str, how: str, s: float = 0.0) -> None:
        pair[n], rev[p], via[n], pair_iou[n] = p, n, how, s

    def unlink(n: str) -> None:
        p = pair.pop(n)
        rev.pop(p, None)
        via.pop(n, None)
        pair_iou.pop(n, None)

    boxed_p = [p for p in prev if p.box]
    boxed_n = [n for n in new if n.box]
    # 有字旧格不配给空格（CV0 主线程 11-26，史記 18 p2：列首新切出空格，旧「唐」u33 按框配给了空格，挂在 u33 上的人裁跟到空格上）。
    # 「空格」＝新格 ``c == ""``：切出了格、字块里没有墨（cell_shrink 无这格或 cell_type empty，见 ``source.from_products``）。
    # ``c is None`` 是「不知道字」（识字不新鲜、待审没出字），照旧按框配——那些格有墨，是同一个字格。
    def text_to_blank(p: Cell, n: Cell) -> bool:
        return bool(p.c) and n.c == ""

    # 1. 框 IoU
    cand = sorted(((iou(p.box, n.box), p.id, n.id) for p in boxed_p for n in boxed_n
                   if _inter(p.box, n.box) > 0), reverse=True)
    for s, pid, nid in cand:
        if s < IOU_MIN:
            break
        if pid in rev or nid in pair or text_to_blank(P[pid], N[nid]):
            continue
        link(nid, pid, "iou", s)

    # 2. 中心距（细字）
    cand2 = []
    for p in boxed_p:
        if p.id in rev:
            continue
        for n in boxed_n:
            if n.id in pair or text_to_blank(p, n):
                continue
            if p.c and n.c:              # 两边都有字：要同字（同号不算——补字后整列顺移，同号的常常不是同一个字）
                if p.c != n.c:
                    continue
            elif p.id != n.id:           # 有一边没字：退回 booktext 的口径，要同号
                continue
            a, b = p.box, n.box
            d = (((a[0] + a[2]) - (b[0] + b[2])) ** 2 + ((a[1] + a[3]) - (b[1] + b[3])) ** 2) ** .5 / 2
            lim = 0.6 * max(a[2] - a[0], a[3] - a[1], b[2] - b[0], b[3] - b[1])
            if d < lim:
                cand2.append((d, p.id, n.id, iou(a, b)))
    for d, pid, nid, s in sorted(cand2):
        if pid in rev or nid in pair:
            continue
        link(nid, pid, "center", s)

    lineage: list[dict] = []
    split_unmatched: list[dict] = []
    split_gone: set[str] = set()
    split_kids: dict[str, str] = {}     # 新格 → 它是从哪个旧格拆出来的（发新号时记 split_from）
    merged: dict[str, str] = {}         # 旧格 → 并进了哪个新格
    notes: list[dict] = []
    conflicts: dict[str, dict] = {}     # 旧格 → 并号字不同（不记 into，记 gone 并报出来）

    # 3. 拆
    for p in boxed_p:
        kids = [n.id for n in boxed_n if _inside(n.box, p.box) >= CONTAIN
                and (n.id not in pair or pair[n.id] == p.id) and n.id not in split_kids]
        if len(kids) < 2:
            continue
        kids.sort(key=order.__getitem__)
        keep = rev.get(p.id)
        if keep is None or pair_iou.get(keep, 0.0) < IOU_SAME:
            if keep is not None:
                unlink(keep)
            halves = all(k[-1:].isalpha() for k in kids)     # 拆成夹注 a/b 半格：照规范，先读的一半沿用
            if halves:        # 夹注半格：旧号上有人裁字的，号跟着字走（裁定字与哪半的字相同就归哪半，只有一半相同才认）
                _sm = same_char or (lambda x, y: x == y)       # 码位归一表的「同字」（advance 传 charnorm.same）；不传就按字面
                same_k = [k for k in kids if _real(p.r) and _real(N[k].c) and _sm(N[k].c, p.r)]
                same = same_k
            else:
                same = [k for k in kids if p.c and N[k].c == p.c and p.c not in NO_TEXT]
            inked = [k for k in kids if not text_to_blank(p, N[k])]    # 有字旧格拆开：沿用给有字的那半
            if halves and _real(p.r) and len(same_k) >= 1:
                keep = same_k[0]      # 一半或两半都等于裁定字（过归一表比）：旧号留在先读的那一半，裁定不丢（kids 已按阅读次序）
            elif halves and _real(p.r):
                # 拆半裁定不符（GM4 12-28）：旧号有人裁字，两半里没有一半是这个字 → 旧号不挂任何一半，两半都发新号、旧号记 gone，
                # 裁定退回待审由人看图定归哪半（先读的一半是 □ 或空的也照此办）
                keep = None
                split_gone.add(p.id)
                split_unmatched.append({"u": prev_u[p.id], "ruling": p.r, "halves": {k: N[k].c for k in kids},
                                        "action": "两半都发新号，旧号记 gone（拆半裁定不符），裁定退回待审，由人看图定归哪半"})
            elif len(same) == 1:
                keep = same[0]
            elif halves:
                keep = (inked or kids)[0]
                # 旧格拆出一个细小的单画字（「一」）和一个大格：旧号给与旧框重叠明显最大的那格，不给先读的细格（脉经 6 册 11:9、23:5、25:9
                # 加「一」，旧字「云／候」的号被新「一」拿走，换出来书文成「云云」）。两半大小相当（寻常夹注 a/b）仍照先读沿用。
                _bi = sorted(((iou(p.box, N[k].box), k) for k in (inked or kids)), reverse=True)
                if len(_bi) >= 2 and _bi[0][0] >= HALF_DOM_MIN and _bi[0][0] >= HALF_DOM_RATIO * _bi[1][0]:
                    keep = _bi[0][1]
            else:       # 整格拆成几个新格：沿用给与旧框重叠最大的那个（真字），不按读序给最先的（脉经 4:62:3 补出细「一」，旧号被它占走）
                _c = inked or kids
                _best = max(_c, key=lambda k: (iou(p.box, N[k].box), -order[k]))
                keep = _best if iou(p.box, N[_best].box) >= IOU_MIN else _c[0]
            if keep is not None:
                link(keep, p.id, "split")
        for k in kids:
            if k != keep:
                split_kids[k] = p.id

    # 4. 并
    for n in boxed_n:
        if n.id in split_kids:
            continue
        parents = [p.id for p in boxed_p if _inside(p.box, n.box) >= CONTAIN
                   and (p.id not in rev or rev[p.id] == n.id) and p.id not in merged]
        if len(parents) < 2:
            continue
        cur = pair.get(n.id)
        if cur is not None and pair_iou.get(n.id, 0.0) >= IOU_SAME:
            keep = cur
        else:
            keep = min(parents, key=lambda x: prev_u[x])
            if cur is not None:
                unlink(n.id)
            link(n.id, keep, "merge")
        kp = P[keep]
        if _real(kp.r) and _real(n.c) and (norm or (lambda y: y))(kp.r) != (norm or (lambda y: y))(n.c):
            notes.append({"u": prev_u[keep], "ruling": kp.r, "new_char": n.c, "into": n.id,
                          "absorbed": [prev_u[x] for x in parents if x != keep]})
        for x in parents:
            if x != keep:
                ch = merge_conflict(P[x], n, norm)
                if ch is None and n.c is not None and _too_big(P[x], n) and not (_real(n.c) and any((norm or (lambda y: y))(c) == (norm or (lambda y: y))(n.c) for c in (P[x].r, P[x].c) if _real(c))):
                    ch = next(c for c in (P[x].r, P[x].c) if _real(c))     # 旧格有字（_too_big 保证）：按「并号字不同」同口径报出，记 gone
                if ch is not None:
                    conflicts[x] = {"old": x, "char": ch, "into": n.id, "new_char": n.c}
                else:
                    merged[x] = n.id

    # 5. 字序列兜底
    left_p = [p for p in prev if p.id not in rev and p.id not in merged and p.id not in conflicts
              and p.c not in NO_TEXT and p.c is not None]
    left_n = [n for n in new if n.id not in pair and n.id not in split_kids and n.c not in NO_TEXT and n.c is not None]
    if left_p and left_n:
        sm = difflib.SequenceMatcher(None, [p.c for p in left_p], [n.c for n in left_n], autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    if _text_ok(left_p[i1 + k], left_n[j1 + k]):
                        link(left_n[j1 + k].id, left_p[i1 + k].id, "text")

    # 6. 发号、记谱系（按新格读序发新号）
    out: dict[str, int] = {}
    cnt: Counter = Counter()
    for n in new:
        if n.id in pair:
            out[n.id] = prev_u[pair[n.id]]
            cnt[via[n.id]] += 1
        else:
            out[n.id] = next_u()
            if n.id in split_kids:
                lineage.append({"u": out[n.id], "split_from": prev_u[split_kids[n.id]]})
                cnt["split"] += 1
            else:
                lineage.append({"u": out[n.id], "new": True})
                cnt["new"] += 1
    for p in prev:
        if p.id in rev:
            continue
        if p.id in merged:
            lineage.append({"u": prev_u[p.id], "into": out[merged[p.id]]})
            cnt["merge"] += 1
        else:
            lineage.append({"u": prev_u[p.id], "gone": True, **({"why": "拆半裁定不符"} if p.id in split_gone else {})})
            cnt["gone"] += 1
    mc = [dict(v, u=prev_u[k]) for k, v in conflicts.items()]
    cnt["merge_conflict"] = len(mc)
    return PageMatch(map=out, lineage=lineage, via=cnt, merge_conflicts=mc, merge_notes=notes, split_unmatched=split_unmatched)
