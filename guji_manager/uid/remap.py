"""`guji uid remap-page`：按明列的映射单改一页账（12-25，GM2；汉书 33 p2、后汉书 04 p19 这类「u 对、格址错位」）。

adopt-book-text 不挪号、rewrite-from-book-text 被「包多切分格」闸拒、advance 按旧框 IoU 会绑错邻格时，
由人（书线）给一张**明列的映射单**，整页先算好再一次写，所以占位的号可以互换。

单子（文本，``#`` 开头是注释）::

    # 依据: 汉书01线 domain/CV/WYG/汉书33改回老包-账与卡-1225/README.md
    # 经手人: GM2
    2:3:3=45          # 格号（页:列:格）= u
    2:3:6=48
    作废 32912        # 作废 u（记 gone）

闸（任何一条不过整页拒，什么都不写）：
- 依据、经手人必须写；单子里的格都在 ``--page`` 页；
- u 必须是本册发过的（≤ u_max），分配的 u 不能是已作废号，且不能现行在别页；
- 写后每个号只占一格；本页被顶掉的旧号不能凭空丢：要么在单子里挪到别格，要么列入作废；
- 书文在用的号一个不能少：book-text 本页每个带 u 的格，写后账里必须同格同号（单子给的格还要与书文一致）；
- 作废的 u：书文里（任何页）没在用、没有人裁、没有开着的待审卡（``blockers`` 按书＋册＋u 查，CLI 读中心库）；
- 三方字一致：书文字、账里这个 u 记的旧字、包里这格的字（``pack_chars``）三者都是真字时必须相同。
- 明列例外（逐格在单子行尾写 ``!框同格 图=<叠图路径> 看图人=<名>``，12-25 协调者定）：书文是 □（或空）、这个 u 没有任何裁定、
  **看图确认**旧框与新格框圈的是同一个字的墨迹（图路径、看图人必写；只看重合数不可靠：0.53 的一格新框圈了两个字），
  且新格附近别的格与旧框的重合为 0 或不到它的一半——才免核该格的三方字；重合数只作参考，和看图依据一起写进账行依据；任何一条不过整页拒。
- 账跟书文走（行尾写 ``!书文号``，12-28 汉书 07／09 表格册：书文已上线、号已被账作废／并走，不能改书文）：只收点名的格；该号账里已作废、现行没有别的格在用；
  书文本格用的正是这个号、现行 main 包里有这一格；这格现行占着的号要在单子里写「作废」（并过人裁／待审卡查，不丢不串）；挂在这个号上的裁定字与书文字一致。
  写进账行记 ``revived``＋``follow_book_text``。
只追加一行账（本页新行）；缺省干跑，``--write`` 先备份、写后 verify、读回；推库另跑 ``db push --only``。
"""
from __future__ import annotations

import os
import re
from typing import Callable

from .adopt import bt_cells
from .ledger import _CELL, Ledger, make_line

SRC = "remap-page"
_BLANK = ("", "□", "〓", None)
_CELL_RE = re.compile(r"^(-?\d+):(\d+):(-?\d+[ab]?)$")


def parse_sheet(text: str) -> dict:
    """→ {"assign": {格号: u}, "retire": [u], "why": 依据, "by": 经手人, "probs": [...]}"""
    out = {"assign": {}, "retire": [], "why": "", "by": "", "probs": [], "same_box": set(), "follow_bt": set()}
    for raw in text.splitlines():
        s = raw.strip()
        m = re.match(r"^#\s*(依据|经手人)\s*[:：]\s*(.+)$", s)
        if m:
            out["why" if m[1] == "依据" else "by"] = m[2].strip()
            continue
        s = s.split("#", 1)[0].strip()
        if not s:
            continue
        m = re.match(r"^作废\s+(\d+)$", s)
        if m:
            out["retire"].append(int(m[1]))
            continue
        m = re.match(r"^(\S+?)\s*=\s*(\d+)\s*(?:(!框同格|!书文号)(?:\s+图=(\S+))?(?:\s+看图人=(\S+))?)?$", s)
        if m and _CELL_RE.match(m[1]):
            if m[1] in out["assign"]:
                out["probs"].append(f"格 {m[1]} 写了两次")
            out["assign"][m[1]] = int(m[2])
            if m[3] == "!书文号":
                out["follow_bt"].add(m[1])
            elif m[3]:
                out["same_box"].add(m[1])
                out.setdefault("evidence", {})[m[1]] = (m[4] or "", m[5] or "")
            continue
        out["probs"].append(f"看不懂这一行：{raw.strip()}")
    return out


def _iou(a, b) -> float:
    ax1, ay1, bx1, by1 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw, ih = min(ax1, bx1) - max(a[0], b[0]), min(ay1, by1) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    i = iw * ih
    return i / (a[2] * a[3] + b[2] * b[3] - i)


def plan(led: Ledger, page: int, sheet: dict, char: dict, *, pack_chars: dict | None = None,
         blockers: Callable[[list[int]], list[str]] | None = None,
         cut_boxes: dict | None = None, decisions: Callable[[list[int]], list[str]] | None = None,
         img_exists: Callable[[str], bool] | None = None, rulings: Callable[[list[int]], dict | None] | None = None) -> dict:
    """试算。→ {"lines": [账行], "probs": [...], "map_before": {...}, "map_after": {...}}。pack_chars：{页:列:格 → 字}，None＝没比（拒绝）。"""
    book = led.book
    probs: list[str] = list(sheet.get("probs") or [])
    if not (sheet.get("why") or "").strip():
        probs.append("单子缺「# 依据:」")
    if not (sheet.get("by") or "").strip():
        probs.append("单子缺「# 经手人:」")
    assign: dict[str, int] = dict(sheet.get("assign") or {})
    retire = list(dict.fromkeys(sheet.get("retire") or []))
    row = led.page(page)
    if row is None:
        return {"lines": [], "probs": probs + [f"第 {page} 页账上没有行"], "map_before": {}, "map_after": {}}
    cells, bt_ret, _ = bt_cells(char)
    bt_page = cells.get(page, {})
    bt_u_all = {u for d in cells.values() for u, _ in d.values()}
    cur, ret, umax = led.current(), led.retired(), led.u_max()
    old = {k: int(v) for k, v in row["map"].items()}
    chars = dict(row.get("chars") or {})

    for a in assign:
        if not a.startswith(f"{page}:"):
            probs.append(f"格 {a} 不在第 {page} 页")
    for u in list(assign.values()) + retire:
        if u > umax or u < 1:
            probs.append(f"u{u} 不是本册发过的（u_max={umax}）")
    follow = set(sheet.get("follow_bt") or ())
    for a in sorted(follow & set(assign)):     # 账跟书文走（!书文号，12-28 汉书 07／09）：点名格才可把已作废的号放回，条件全满足才收
        u = assign[a]
        if u not in ret:
            probs.append(f"{a} u{u} 没作废，不用 !书文号")
        if u in cur.values():
            probs.append(f"{a} u{u} 现在还有别的格在用（{[k for k, v in cur.items() if v == u][0]}），不能放回")
        if bt_page.get(a, (None, None))[0] != u:
            probs.append(f"{a} 书文用的不是 u{u}（书文是 {bt_page.get(a, (None, None))[0]}），!书文号 只收书文正在用的号")
        if pack_chars is None or a not in pack_chars:
            probs.append(f"{a} 现行 main 包里没有这一格（--products），!书文号 要书文和 main 都指着这一格")
        occ = old.get(f"{book}:{a}")
        if occ is None or occ == u:
            probs.append(f"{a} 账里这格现行没有别的号，用不着 !书文号" if occ == u else f"{a} 账里没有这一格，没法顶换")
        elif occ not in retire:
            probs.append(f"{a} 现行占着的 u{occ} 要在单子里写「作废 {occ}」（并查它有没有人裁／待审卡，不丢不串）")
        if rulings is None:
            probs.append(f"{a} 没查挂在 u{u} 上的裁定（rulings 没给）")
        else:
            rr = rulings([u])
            if rr is None:
                probs.append(f"{a} 查 u{u} 的裁定失败")
            else:
                bc = bt_page.get(a, (None, None))[1]
                for lv, kd, val in rr.get(u, []):
                    if val and val not in _BLANK and bc not in _BLANK and val != bc:
                        probs.append(f"{a} u{u} 挂着 {lv} 裁定「{val}」，与书文字「{bc}」不一致，不能放回")
    for u in assign.values():
        if u in ret and u not in {assign[a] for a in follow if a in assign}:
            probs.append(f"u{u} 已作废（{ret[u]}），不能分配")
    vals = list(assign.values())
    for u in sorted({x for x in vals if vals.count(x) > 1}):
        probs.append(f"u{u} 在单子里指给了不止一格")
    for u in retire:
        if u in ret:
            probs.append(f"u{u} 已经作废，不用再作废")
        if u in vals:
            probs.append(f"u{u} 既分配又作废")
    # 别页现行的号不许搬到本页
    for a, u in assign.items():
        k = f"{book}:{a}"
        where = {kk: uu for kk, uu in cur.items() if uu == u}
        for kk in where:
            if kk not in old:
                probs.append(f"u{u} 现行在别页的格 {kk}，不能挪到 {a}")
    # 新 map
    new = dict(old)
    for a, u in assign.items():
        new[f"{book}:{a}"] = u
    assigned_keys = {f"{book}:{a}" for a in assign}
    for u in retire:
        for k in [k for k, v in new.items() if v == u and k not in assigned_keys]:
            del new[k]
    # 被挪走的号：旧格若没被单子重新给号，就空出来（删）
    moved_off = set()
    for k, u in list(new.items()):
        if k in assigned_keys:
            continue
        if u in vals:                # 这个号在单子里去了别格
            moved_off.add(k)
            del new[k]
    # 每个号只占一格
    seen: dict[int, str] = {}
    for k, u in new.items():
        if u in seen:
            probs.append(f"写后 u{u} 占了两格：{seen[u]} 和 {k}")
        seen[u] = k
    # 本页旧号不许凭空丢
    lost = sorted({u for u in old.values() if u not in new.values() and u not in retire})
    for u in lost:
        probs.append(f"本页旧号 u{u}（{[k for k, v in old.items() if v == u][0]}）被顶掉后没有去处：挪到别格或列入「作废」")
    # 书文在用的号一个不能少
    for a, (u, c) in bt_page.items():
        k = f"{book}:{a}"
        if new.get(k) != u:
            probs.append(f"书文 {a} 用 u{u}，写后账里是 {new.get(k)}")
    for a in assign:
        got = bt_page.get(a)
        if got is None:
            probs.append(f"格 {a} 书文里没有（或没带 u）")
    # 作废的 u
    for u in retire:
        if u in bt_u_all:
            probs.append(f"u{u} 书文里还在用，不能作废")
    if blockers is not None and retire:
        probs += list(blockers(retire))
    elif retire:
        probs.append("作废 u 没查人裁／待审卡（blockers 没给）")
    # 三方字
    if pack_chars is None:
        probs.append("没给包里的字（--products），三方字没比，拒绝")
    else:
        for a, u in assign.items():
            if a in (sheet.get("same_box") or ()):
                continue                      # 明列例外：下面按框同格另核
            bc = (bt_page.get(a) or (None, None))[1]
            lc = next((chars[k] for k, v in old.items() if v == u and k in chars), None)   # 这个号在账里旧格记的字
            pc = pack_chars.get(a)
            reals = {x for x in (bc, lc, pc) if x not in _BLANK}
            if len(reals) > 1:
                probs.append(f"{a} u{u} 三方字不一致：书文 {bc}、账旧字 {lc}、包 {pc}")
    overlaps: list[str] = []
    sb = sorted(sheet.get("same_box") or ())
    if sb:
        rows_boxes = row.get("boxes") or {}
        for a in sb:
            u = assign.get(a)
            if u is None:
                probs.append(f"{a} 标了 !框同格 但没有分配 u")
                continue
            bc = (bt_page.get(a) or (None, None))[1]
            if bc not in _BLANK:
                probs.append(f"{a} !框同格：书文是「{bc}」不是 □，不能免核三方字")
            oldk = next((k for k, v in old.items() if v == u), None)
            ob = rows_boxes.get(oldk) if oldk else None
            nb = (cut_boxes or {}).get(a)
            if ob is None or nb is None:
                probs.append(f"{a} !框同格：缺框（旧格 {oldk} 框 {ob}，新格框 {nb}），没法核重合")
                continue
            ov = _iou(ob, nb)
            others = max((_iou(ob, b) for k, b in (cut_boxes or {}).items() if k != a), default=0.0)
            img, who = (sheet.get("evidence") or {}).get(a, ("", ""))
            overlaps.append(f"{a} u{u}：旧格 {oldk} 与新格框重合 {ov:.2f}（仅参考）、邻格最高 {others:.2f}；看图确认：图 {img}，看图人 {who}")
            if not img or not who:
                probs.append(f"{a} !框同格 必须写「图=<叠图路径> 看图人=<名>」（看图确认旧框与新框圈的是同一个字的墨迹）")
            elif not (img_exists or os.path.exists)(img):
                probs.append(f"{a} !框同格：图路径不存在（{img}），看图依据要能打开")
            if ov <= 0 or not (others == 0 or others < ov / 2):
                probs.append(f"{a} u{u} !框同格：重合 {ov:.2f}、邻格最高 {others:.2f}（邻格要为 0 或不到它的一半）")
        if decisions is not None:
            probs += list(decisions([assign[a] for a in sb if a in assign]))
        else:
            probs.append("!框同格 没查裁定（decisions 没给）")
    after = dict(sorted(new.items(), key=lambda kv: _read_key(kv[0])))
    lines: list[dict] = []
    if not probs:
        keep_boxes = {k: v for k, v in (row.get("boxes") or {}).items() if k in after and k not in assigned_keys}
        ch = {k: v for k, v in chars.items() if k in after and k not in assigned_keys}
        for a, u in assign.items():
            c = bt_page[a][1]
            if c:
                ch[f"{book}:{a}"] = c
        lin = [{"u": u, "gone": True} for u in sorted(retire)] + [{"u": assign[x], "revived": True, "follow_book_text": True} for x in sorted(follow & set(assign))]
        d = make_line(book, page, row.get("cells_sha"), after, boxes=keep_boxes or None, chars=ch or None,
                      lineage=lin, src=SRC, via={"remap_page": len(assign), "by": sheet["by"]}, by=sheet["by"])
        d["why"] = "按明列映射单改账：" + sheet["why"] + ("；框同格例外：" + "；".join(overlaps) if overlaps else "")
        lines.append(d)
    return {"lines": lines, "probs": probs, "map_before": old, "map_after": after, "overlaps": overlaps}


def _read_key(k: str):
    x = _CELL.match(k)
    return (int(x["col"]), int(x["slot"]), x["sub"])
