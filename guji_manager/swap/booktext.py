"""换包落 book-text：格号变了（增删格、改号）也一条命令走完，不再报 need-A33。

总纲：guji-manager `doc/00-总览/待审单-人裁事件-book-text格子.md`；格号变动的整体整理见
`wiki/反馈迭代/换包落book-text-增删格.md`。要点：

* **格的身份认图块，不认格号**：新旧两版 cord 在同一张图上，按框 IoU≥0.5 一对一配（配不上的同页按中心距再配一次），
  出「旧格→新格」对照表（与 A31 回放脚本 `bt_celltable.py`、book-text `remap_anchors.py` 同格式）。
  下游（字的取舍、标点专名挪锚）都只认这张表，不按格号比，也不按文字猜对齐。
* **字的取舍按块图逐格判**（`resolve.resolve`）：同一块图上 现行有字而新包是 □ → 保持现行；待审且首选字≠现行 → 保持现行；
  机器改出相邻重复字 → 回退现行；其余机器改字、□ 补字照采纳。新增的格照新包；新增格与邻格同字的只报不改（疑似重复切）。
* **标点专名**：`remap_anchors.remap_data` 按表挪锚（同格改字刷新校验字，改字落进专名的列复核）；挪不了的不改不删，
  留给 closeout 现算成 A01–A03 待审格。
* **守卫**：专名条目 id 集合、类型、挂法（entity_id／status／group）不变；标点按（mark、kind、source、pos）计数不变。
  不过就不写。

库函数：``cell_table``、``table_tsv``、``merge_chars``、``remap_in_repo``。
命令：``guji swap book-text --books vol15 -w <工作区> --book-text <book-text 仓> [--push]``（见 ``cmd_book_text``）。
"""
from __future__ import annotations
from .. import waive as _waive


def _vol(book: str) -> int:
    from . import vol_no
    return vol_no(book)


def _chapter(book: str) -> str:
    from . import chapter_of
    return chapter_of(book)

import collections
import datetime
import json
import os
import random
import difflib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ..human_follow import nonchar_ruled as _nc_ruled
from ..formats.guji_format import effective_source
from ..util import vcs
from ..util.geom import iou_xyxy
from ..codepoint_canon import canon_release
from .resolve import ADOPT, BLANK, detect_flaws, resolve

#: 文本里的占位符（不是字、也不是阙文）：新包落了 □（定阙或图片格）就照新包，不当「现行有字」留着（ZM 11-19 vol20）
PLACEHOLDER = "〓"
PLACEHOLDER_SET = frozenset("□〓▣")

IOU_MIN = 0.5


# ───────────────────────── 对照表 ─────────────────────────

def _chars(char: dict) -> list[tuple[str, dict]]:
    return [(x["a"], x) for pg in char["pages"] for col in pg["columns"] for x in col["cells"]]


def table_cells_lost(old_char: dict, new_char: dict) -> list[str]:
    """旧书文里的表格格（col≥100000）不在新 char 里的格号（已过 carry_char：kind: table 的表带过来了就不算）。"""
    from ..table_cols import cell_col, is_table_col
    have = {a for a, _ in _chars(new_char)}
    return sorted(a for a, _ in _chars(old_char) if (c := cell_col(a)) is not None and is_table_col(c) and a not in have)


def reanchor_by_u(entity_doc: dict | None, new_char: dict) -> list[str]:
    """专名条目的 u_start／u_end 都在新 char 里，而 anchor 没跟过去（原因多半是校验字里有 □ 被新包补了字，anchor 重映射不敢动）：
    取这两个 u 之间连续的格，只有「旧校验字的 □ 变成了字、其余字不变」才把 anchor 改到这两个 u 的格并把 text 改成新格上的字；
    别的情形不动（交 bump entity 的校验去拦）。返回改了的条目说明。**就地改**。"""
    if not entity_doc:
        return []
    flat = _chars(new_char)
    idx = {x["u"]: i for i, (_a, x) in enumerate(flat) if x.get("u") is not None}
    out = []
    for e in entity_doc.get("entities") or []:
        us, ue = e.get("u_start"), e.get("u_end")
        anc = e.get("anchor") or {}
        if us not in idx or ue not in idx or idx[us] > idx[ue]:
            continue
        cells = flat[idx[us]:idx[ue] + 1]
        a0, a1 = cells[0][0], cells[-1][0]
        if (anc.get("start"), anc.get("end")) == (a0, a1):
            continue
        txt = e.get("text") or ""
        new = "".join(x.get("c") or "" for _a, x in cells)
        if len(new) != len(txt) or len(cells) != len(txt):
            continue
        if all(o == n or o in PLACEHOLDER_SET for o, n in zip(txt, new)):
            anc["start"], anc["end"] = a0, a1
            e["anchor"] = anc
            if new != txt:
                e["text"] = new
            out.append(f"{e.get('id')}「{txt}」→「{new}」 {a0}–{a1}")
    return out


def _boxes(cord: dict) -> dict[int, list[tuple[str, tuple]]]:
    out = collections.defaultdict(list)
    for pg in cord["pages"]:
        for x in pg.get("cells") or []:
            b = x["box"]
            out[int(pg["page"])].append((x["a"], (b[0], b[1], b[0] + b[2], b[1] + b[3])))
    return out


_iou = iou_xyxy   # 框是 (x0, y0, x1, y1)；xywh 口径的是下面的 `_iou_xywh`


def cell_table_by_u(old_char: dict, new_char: dict, same=None) -> list[dict] | None:
    """新旧两版 char 每格都带字格永久编号 u（char v0.6）→ 按 u 对上出表（T2，不再跑框 IoU）；任一版有格没 u → None。
    同一个 u＝同一格；旧 u 不在新版：删（新版 `u_retired` 里有就写并进哪个 u／删掉）；新 u 不在旧版：新增。
    并进别格（`into`）但旧字≠新格字（旧格有真字）的，不当同格：旧格删（行带 ``merge_conflict``）、新格新增。``same``：同字判定 ``same(a, b)``（缺省字面相等；别／別这类只差码位的不算不同）。"""
    oc, nc = _chars(old_char), _chars(new_char)
    if not oc or not nc or any("u" not in x for _, x in oc) or any("u" not in x for _, x in nc):
        return None
    new_by_u = {x["u"]: (a, x) for a, x in nc}
    old_us = {x["u"] for _, x in oc}
    ret = {r["u"]: r for r in new_char.get("u_retired") or []}
    rows: list[dict] = []
    taken: set = set()
    for a, x in oc:
        hit = new_by_u.get(x["u"])
        r = ret.get(x["u"]) or {}
        if hit is None and "into" in r and r["into"] in new_by_u and r["into"] not in old_us:
            # 并账（guji uid retire-into）：旧 u 并进新包里的一格＝同一格换了号（标点、专名、人裁跟过去）
            b, y = new_by_u[r["into"]]
            oc_, nc_ = x.get("c", ""), y.get("c", "")
            if oc_ not in _NOT_TEXT and oc_ != nc_ and not (same and same(oc_, nc_)):
                # 并号字不同（12-22 汉书 29 欽定四庫全書、15 26:1:12）：旧格有真字、并进的新格是别的字或空：不当同格，旧格走删（进 problems），
                # 新格走新增；旧字是不是丢了交 lost_chars／书线看图。□／□ 并号、旧□并进有字格照旧。
                rows.append(dict(old=a, new="", oc=oc_, nc="", kind="删", iou=0.0, u=x["u"], merge_conflict=True,
                                 note=f"u{x['u']} 并号字不同（旧「{oc_}」并入 u{r['into']}「{nc_}」）"))
                continue
            taken.add(r["into"])
            rows.append(dict(old=a, new=b, oc=x.get("c", ""), nc=y.get("c", ""), kind="同格" if a == b else "改号", iou=1.0,
                             note=f"u{x['u']} 并入 u{r['into']}" + ("；改字" if x.get("c") != y.get("c") else "")))
            continue
        if hit is None:
            note = f"u{x['u']} " + (f"并入 u{r['into']}" if "into" in r else "删掉" if r.get("gone") else "新版没有")
            rows.append(dict(old=a, new="", oc=x.get("c", ""), nc="", kind="删", iou=0.0, note=note, u=x["u"]))
            continue
        b, y = hit
        rows.append(dict(old=a, new=b, oc=x.get("c", ""), nc=y.get("c", ""), kind="同格" if a == b else "改号",
                         iou=1.0, note="按u" + ("；改字" if x.get("c") != y.get("c") else "")))
    rows += [dict(old="", new=b, oc="", nc=y.get("c", ""), kind="新增", iou=0.0, note=f"u{y['u']}")
             for b, y in nc if y["u"] not in old_us and y["u"] not in taken]
    return _pair_raised(rows)


def _pair_raised(rows: list[dict]) -> list[dict]:
    """抬头格重切（殿本 28 p4:6 聖祖仁皇帝：旧 4:6:1 → 新 4:6:-1，旧 u 删、新 u 新增）：同页同列、同一个字，
    旧格「删」与新格「新增」（新格号是 -1 抬头位）配成一格换号，免得标点／专名锚落到下一格、专名校验字对不上（GM4 12-12）。
    只配同页同列同字且新格是 -1 的；配不上的照旧删／新增。"""
    def pc(k: str):
        p = k.split(":")
        return (p[0], p[1]) if len(p) >= 3 else None

    adds = [r for r in rows if r["kind"] == "新增" and r["new"].endswith(":-1")]
    used: set[int] = set()
    out: list[dict] = []
    drop: set[int] = set()
    for r in rows:
        if r["kind"] != "删":
            continue
        m = next((a for a in adds if id(a) not in used and pc(a["new"]) == pc(r["old"]) and a["nc"] == r["oc"]), None)
        if m is None:
            continue
        used.add(id(m))
        drop.add(id(r))
        out.append((id(r), dict(old=r["old"], new=m["new"], oc=r["oc"], nc=m["nc"], kind="同格" if r["old"] == m["new"] else "改号",
                                iou=1.0, note=f"按u：{r['note']}→{m['note']} 抬头格重切（同页同列同字）")))
    rep = {k: v for k, v in out}
    res: list[dict] = []
    for r in rows:
        if id(r) in used:
            continue
        res.append(rep.get(id(r), r))
    return res


#: 新包整页缺（现行有格、新包这页一格都没有）到这么多页就拦（GM2 12-05，史記 15 册导出只出 7/247 页）；
#: 1–2 页只提示（重切后整页 0 正文是正常的，史記 19/20/21 拆叶修正）。应急放行 ``--waive allow_page_drop=1``。
PAGE_DROP_BLOCK = 3
#: 旧页有真字、新包整页缺或全空，一册最多保旧页放行几页；超过多半是包没跑全，仍整册拦（走 page_drop_block）。
#: 依据：12-15 起 159 个换包提交回放，一册这样的页最多 2 页（汉书 11 的 p38、p52），其余各 1 页（后汉书 32 p110、04 p48，汉书 05 p12、07 p116，全唐文 5 页各在不同册）；
#: 取 2，与「整页缺 ≥3 页就判导出不全」（PAGE_DROP_BLOCK）同一条线。
KEEP_PAGE_MAX = 2


def dropped_pages(old_char: dict, new_char: dict, skip: set[int] | frozenset = frozenset()) -> list[int]:
    """现行（book-text）有格、新包这页一格都没有的页（``skip``＝册配置 text_skip_pages，本就不出正文，不算）。"""
    def pages(ch: dict) -> set[int]:
        out = set()
        for pg in ch.get("pages") or []:
            if any(col.get("cells") for col in pg.get("columns") or []):
                try:
                    out.add(int(pg.get("page")))
                except (TypeError, ValueError):
                    pass
        return out
    return sorted(pages(old_char or {}) - pages(new_char or {}) - set(skip))


def emptied_real_pages(old_char: dict, new_char: dict, skip: set[int] | frozenset = frozenset()) -> dict[int, list[tuple[str, str]]]:
    """现行（book-text）该页有真字（□〓▣ 不算，1 个就算）、换包后写出的正文里这页没有任何真字（页缺或全空）：{页: [(格号, 字)]}。
    以最终写出的正文（新包）为准，不看包里有没有这一页——「整页不换」不是漏口（GM4 12-22，后汉书 32 的 110:8）。"""
    def real(ch: dict) -> dict[int, list[tuple[str, str]]]:
        out: dict[int, list[tuple[str, str]]] = {}
        for a, x in _chars(ch or {"pages": []}):
            c = x.get("c")
            m = _CELL_RE.match(a)
            if m and c and c not in _NOT_TEXT:
                out.setdefault(int(m[1]), []).append((a, c))
        return out
    o, n = real(old_char), real(new_char)
    return {pg: cs for pg, cs in o.items() if pg not in n and pg not in skip}


def _graft_pages(doc: dict, pages_old: list[dict], kept) -> None:
    """doc["pages"] 里 kept 页换成 pages_old 里同页号的页（深拷贝），按页号排序。"""
    import copy
    def _pn(pg):
        try:
            return int(pg.get("page"))
        except (TypeError, ValueError):
            return None
    mine = {_pn(pg): pg for pg in pages_old}
    pgs = [pg for pg in doc.get("pages", []) if _pn(pg) not in kept]
    pgs += [copy.deepcopy(mine[n]) for n in kept if n in mine]
    pgs.sort(key=lambda pg: (_pn(pg) is None, _pn(pg) or 0))
    doc["pages"] = pgs


def graft_kept_pages(old_char: dict, new_char: dict, kept: dict[int, list], old_cord: dict | None = None, new_cord: dict | None = None) -> list[int]:
    """旧页有真字、新包这页不存在或没有任何真字：把**旧页整页**（char 的格与 cord 的框）原样放回新包，这页保旧文、其余页照换
    （总管 12-22：一个真字也不许随整页消失）。就地改 new_char／new_cord（cord 给了才动），返回放回的页号。"""
    if not kept:
        return []
    _graft_pages(new_char, old_char.get("pages", []), kept)
    if old_cord and new_cord is not None:
        _graft_pages(new_cord, old_cord.get("pages", []), kept)
    return sorted(kept)


def page_drop_block(old_char: dict, new_char: dict, book: str | None = None) -> str | None:
    """新包整页缺 ≥ ``PAGE_DROP_BLOCK`` 页 → 拦截原因（导出不全：产物目录读漏、缺页没跑等）；否则 None（缺 1–2 页打提示）。
    不拦就会把这些页的旧 u 全补记 gone（退役不复用）、人裁账对不上。"""
    skip: set[int] = set()
    if book:
        try:
            from ..text_skip import skip_pages
            skip = set(skip_pages(book))
        except SystemExit:
            raise
        except Exception:  # noqa: BLE001 —— 读不到册配置：没有可跳的页
            skip = set()
    real = emptied_real_pages(old_char, new_char, skip)
    if real:
        waive = _waive.reason("swap_page_waive")
        listing = "；".join(f"第 {pg} 页（{len(chars)} 个真字：{''.join(c for _a, c in chars[:8])}{'…' if len(chars) > 8 else ''}，首格 {chars[0][0]}）"
                           for pg, chars in sorted(real.items())[:6])
        if waive:
            print(f"   ⚠ 换包整页真字没了，按理由放行：{waive}｜{listing}", file=sys.stderr)
        else:
            return (f"换包后 {len(real)} 页正文没有真字了（现行该页有真字，新包这页缺或全空）：{listing}——正是 12-22 后汉书 32 的 110:8 题名列"
                    f"（f4edf816e3 补的那列）被切成空页删掉的样子；一字也不许随整页消失。整页确实该删（如表格页横线）要逐页看图，"
                    f"再设 --waive swap_page_waive=<理由> 放行；旧文本不动")
    miss = dropped_pages(old_char, new_char, skip)
    if not miss:
        return None
    waive = _waive.reason("swap_page_waive")
    if _waive.on("allow_page_drop") or (waive and len(miss) < PAGE_DROP_BLOCK):
        print(f"   ⚠ 新包整页没有格、现行有：{len(miss)} 页 {miss[:10]}（这些页的旧 u 补记 gone）"
              + (f"｜按理由放行：{waive}" if waive else ""), file=sys.stderr)
        return None
    if len(miss) < PAGE_DROP_BLOCK:
        # 12-22 总管令：旧页有格而新包该页 0 格就拦，不只看真字（后汉书 12:176、16:168、18:2 这类有占位格、新包 0 格的页）。
        # 页上格都是 □〓▣ 时多半是真表格页／拆叶，也要人看图确认；放行 --waive swap_page_waive=<理由>（0.8.83 起可「该页保留旧文、其余照换」）
        return (f"新包整页 0 格、现行该页有格（含占位格）：{len(miss)} 页 {miss[:10]}——汉书 05 p12/07 p116 就是这样被清成 0 格的；"
                f"逐页看图确认（真字页不许放行），确是空页／拆叶再设 --waive swap_page_waive=<理由>；旧文本不动")
    return (f"新包整页缺 {len(miss)} 页（现行有格、新包这页一格都没有：{miss[:10]}{'…' if len(miss) > 10 else ''}）——"
            f"导出不全，多半是产物读漏（char_decide/ 与 seed_admit/ 并存要 manager ≥ 本版按页并认）或缺页没跑；"
            f"落了会把这些页的旧 u 全补记 gone、人裁账对不上。查清再落；确要删页设 --waive allow_page_drop=1")


def u_handoff(old_char: dict, new_char: dict, book: str | None = None) -> tuple[str | None, list[int]]:
    """换包前核 u 交接（11-26 殿本 vol03／vol05 换包撞车）：
    - 旧版（book-text 现行）带 u、新包有格没 u → 返回拦截原因：新包导出时没找到字格身份账（或用了 --no-uid），
      这时 ``cell_table`` 会退回框配对、标点专名的 u 全对不上 char，bump 才报「u=1 在 char 里没有」；
    - 旧版有、新包没有、新包 ``u_retired`` 也没登记的 u → 记 ``{u, gone: true}`` 补进新包 ``u_retired``（就地改 new_char），
      与导出时给了 ``prev_char`` 的做法相同（不复用、continuity 不报）。返回 (拦截原因或 None, 补登的 u)。"""
    why = page_drop_block(old_char, new_char, book)
    if why:
        return why, []
    oc, nc = _chars(old_char or {"pages": []}), _chars(new_char)
    if not any("u" in x for _, x in oc):
        return None, []
    miss = sum(1 for _, x in nc if "u" not in x)
    if miss:
        return (f"新包 char 有 {miss}/{len(nc)} 格没带字格永久编号 u，而 book-text 现行已带 u：导出时没找到字格身份账"
                f"（feedback/uid/vol*.jsonl，先 guji db pull 取账、切分变了先 guji uid advance）或用了 --no-uid。"
                f"带账重导（导出会打印「字格永久编号：账上 N 格」）再换包，别按格号对照表落"), []
    live = {int(x["u"]) for _, x in nc}
    ret = list(new_char.get("u_retired") or [])
    # 本机补丁（GM4）：作废记录只增不改——book-text 已登记的 u，新包写法不同时以旧记录为准
    _old_ret = {int(r["u"]): r for r in (old_char.get("u_retired") or []) if isinstance(r, dict) and "u" in r}
    ret = [dict(_old_ret[int(r["u"])]) if isinstance(r, dict) and "u" in r and int(r["u"]) in _old_ret else r for r in ret]
    if os.environ.get("GUJI_SWAP_MIXED_LIST", "").strip():
        # 混版整册包：页单外的页保旧书文，那些页的格在包里没有（排除名单／旧包），导出把它们记成「没导出」作废；
        # 它们在最终书文里还活着、book-text 原来也没作废过：不算作废（GM2 12-24 三国志 14 页 7／55／149 卷首题署列）
        ret = [r for r in ret if not (isinstance(r, dict) and "u" in r and int(r["u"]) in live and int(r["u"]) not in _old_ret)]
    have = {int(r["u"]) for r in ret if isinstance(r, dict) and "u" in r}
    for r in old_char.get("u_retired") or []:          # book-text 已作废的照留
        if isinstance(r, dict) and "u" in r and int(r["u"]) not in have and int(r["u"]) not in live:
            ret.append(dict(r))
            have.add(int(r["u"]))
    gone = sorted({int(x["u"]) for _, x in oc} - live - have)
    ret += [{"u": u, "gone": True} for u in gone]
    if ret:
        ret.sort(key=lambda r: int(r["u"]))
        new_char["u_retired"] = ret
    if "u_max" in new_char:
        floor = 0
        if book:                                          # 与发号同一个下限入口：账 u_max 也算进来，书里 u_max 不低于账（12-22 总管令）
            from ..uid.booktext import ledger_u_max
            floor = ledger_u_max(book)
        new_char["u_max"] = max(int(new_char["u_max"]), int(old_char.get("u_max") or 0), max(live | have, default=0), floor)
    return None, gone


def cell_table(old_char: dict, old_cord: dict, new_char: dict, new_cord: dict, thr: float = IOU_MIN, same=None) -> list[dict]:
    """旧格→新格。每行 {old, new, oc, nc, kind, iou, note}；kind ∈ 同格／改号／删／新增；格号不带册前缀。
    新旧两版都带 u（char v0.6）时直接按 u 对（`cell_table_by_u`），不跑框配对。"""
    by_u = cell_table_by_u(old_char, new_char, same)
    if by_u is not None:
        return by_u
    och = {a: x.get("c") for a, x in _chars(old_char)}
    nch = {a: x.get("c") for a, x in _chars(new_char)}
    OB, NB = _boxes(old_cord), _boxes(new_cord)
    rows: list[dict] = []
    for pg in sorted(set(OB) | set(NB)):
        A, B = OB.get(pg, []), NB.get(pg, [])
        pairs = sorted(((_iou(a, b), ka, kb) for ka, a in A for kb, b in B
                        if not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])), reverse=True)
        ua, ub = set(), set()
        for s, ka, kb in pairs:
            if s < thr:
                break
            if ka in ua or kb in ub:
                continue
            ua.add(ka), ub.add(kb)
            rows.append(dict(old=ka, new=kb, oc=och.get(ka, ""), nc=nch.get(kb, ""),
                             kind="同格" if ka == kb else "改号", iou=s, note=""))
        # 第二遍：细字（如「一」）框小、框挪了，IoU 不够：同页按中心距配，要同字或同号、中心距 < 0.6×较大边
        ra = [(ka, a) for ka, a in A if ka not in ua]
        rb = [(kb, b) for kb, b in B if kb not in ub]
        cand = []
        for ka, a in ra:
            for kb, b in rb:
                if och.get(ka) != nch.get(kb) and ka != kb:
                    continue
                d = (((a[0] + a[2]) - (b[0] + b[2])) ** 2 + ((a[1] + a[3]) - (b[1] + b[3])) ** 2) ** .5 / 2
                lim = 0.6 * max(a[2] - a[0], a[3] - a[1], b[2] - b[0], b[3] - b[1])
                if d < lim:
                    cand.append((d, ka, kb, _iou(a, b)))
        for d, ka, kb, s in sorted(cand):
            if ka in ua or kb in ub:
                continue
            ua.add(ka), ub.add(kb)
            rows.append(dict(old=ka, new=kb, oc=och.get(ka, ""), nc=nch.get(kb, ""),
                             kind="同格" if ka == kb else "改号", iou=s, note="低IoU按中心距配"))
        rows += [dict(old=ka, new="", oc=och.get(ka, ""), nc="", kind="删", iou=0.0, note="") for ka, _ in A if ka not in ua]
        rows += [dict(old="", new=kb, oc="", nc=nch.get(kb, ""), kind="新增", iou=0.0, note="") for kb, _ in B if kb not in ub]
    for r in rows:
        if r["kind"] in ("同格", "改号") and r["oc"] != r["nc"]:
            r["note"] = (r["note"] + "；" if r["note"] else "") + "改字"
    return rows


def table_tsv(rows: list[dict], vol: int, punct: dict | None = None, entity: dict | None = None) -> str:
    """写成 remap_anchors／bt_celltable 的 tsv（格号带册前缀 volNN:）。"""
    pu, en = collections.Counter(), collections.Counter()
    for x in (punct or {}).get("punctuations", []):
        pu[x.get("anchor")] += 1
    for x in (entity or {}).get("entities", []):
        a = x.get("anchor") or {}
        for k in {a.get("start"), a.get("end")}:
            en[k] += 1
    pre = f"vol{vol:02d}:"
    out = ["旧格\t新格\t旧字\t新字\t类别\tIoU\t标点锚\t专名锚\t说明"]
    for r in rows:
        o = r["old"]
        out.append("\t".join([pre + o if o else "", pre + r["new"] if r["new"] else "", r["oc"] or "", r["nc"] or "",
                              r["kind"], f"{r['iou']:.2f}" if r["kind"] in ("同格", "改号") else "",
                              str(pu[o] if o else 0), str(en[o] if o else 0), r["note"]]))
    return "\n".join(out) + "\n"


def mixed_outside_changes(rows: list[dict], allowed_pages: set[int]) -> list[str]:
    """对照表里页不在 ``allowed_pages`` 的、有变动的行（改号／删／新增，或字不同）→ ["页:列:序 类别 旧→新", …]。
    混版整册包换包用：名单外的页必须与旧书文逐格一样（GUJI-868）。"""
    out = []
    for r in rows:
        a = r.get("old") or r.get("new") or ""
        try:
            pg = int(a.split(":")[0])
        except ValueError:
            continue
        if pg in allowed_pages:
            continue
        if r["kind"] != "同格" or (r.get("oc") or "") != (r.get("nc") or ""):
            out.append(f"{a} {r['kind']} {r.get('oc') or '空'}→{r.get('nc') or '空'}")
    return out


def mixed_keep_outside(old_char: dict, old_cord: dict | None, new_char: dict, new_cord: dict | None, allowed_pages: set[int]) -> int:
    """混版整册包（GUJI-868）：页单外的页原样保旧书文（char／cord 的整页换回旧的），就地改 new_char／new_cord。
    返回被换回的页数（该页新包与旧书文本来有差异的才算）。页单内的页照新包。账、u 不动：旧页自带 u，新增页 u 不进书文。"""
    import copy as _copy
    n = 0
    for key_new, key_old, top in ((new_char, old_char, "pages"), (new_cord, old_cord, "pages")):
        if not isinstance(key_new, dict) or not isinstance(key_old, dict):
            continue
        olds = {int(x["page"]): x for x in key_old.get(top) or []}
        news = {int(x["page"]): x for x in key_new.get(top) or []}
        out = {}
        for pg in set(olds) | set(news):
            if pg in allowed_pages:
                if pg in news:
                    out[pg] = news[pg]
                continue
            if pg in olds:
                if key_new is new_char and pg in news and news[pg] != olds[pg]:
                    n += 1
                out[pg] = _copy.deepcopy(olds[pg])
            elif key_new is new_char and pg in news:
                n += 1          # 新包多出来的页（旧书文没有）：名单外不加
        key_new[top] = [out[k] for k in sorted(out)]
    return n


def table_counts(rows: list[dict]) -> dict[str, int]:
    c = collections.Counter(r["kind"] for r in rows)
    c["对上但改字"] = sum(1 for r in rows if "改字" in r["note"])
    return dict(c)


# ───────────────────────── 字的取舍 ─────────────────────────

#: 待审疑问码：CV 看格里是空白（参照字只是上下文推的，不是图上的字）
BLANK_SEAT_WHY = "context_blank_cell"


def _why_codes(e: dict) -> set[str]:
    """待审条目 doc 的疑问码（``why`` 列表或逗号串）与 ``pending_reason``。"""
    w = e.get("why")
    codes = set(w) if isinstance(w, (list, tuple)) else {t.strip() for t in str(w or "").replace("，", ",").split(",")}
    if e.get("pending_reason"):
        codes.add(str(e["pending_reason"]))
    return {c for c in codes if isinstance(c, str) and c}


def _iou_xywh(a: list, b: list) -> float:
    """两框 [x, y, w, h] 的交并比（与上面 xyxy 的 `_iou` 分开：原先同名，后定义的覆盖了前者，`cell_table` 框配对误用 xywh 口径）。"""
    ix = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    iy = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if ix <= 0 or iy <= 0:
        return 0.0
    i = ix * iy
    return i / max(1, a[2] * a[3] + b[2] * b[3] - i)


def blank_seat_cells(cord: dict | None, thresh: float = 0.6) -> set[str]:
    """新包 cord 里**落在空位记号（marks kind=blank）上的格**：包把这块位置钉成空位（列首缩进、行尾空格），
    同时又切出了格（全唐文 030 p92 第 2 列 92:2:1–3，12-03）。这种格图上无字，不是阙文 ``[[]]``。
    同列、格框与空位框交并比 ≥ ``thresh`` 才算：只蹭到一角的不算（书里小字格常挨着空位框，交并比多在 0.2–0.5）。
    只是候选，落不落还要新包该格是 □、无人裁、无开着的待审（``merge_chars``）。"""
    out: set[str] = set()
    for p in (cord or {}).get("pages") or []:
        marks = [m for m in p.get("marks") or [] if m.get("kind") == "blank" and m.get("box")]
        if not marks:
            continue
        for c in p.get("cells") or []:
            a, box = c.get("a"), c.get("box")
            if not a or not box:
                continue
            try:
                col = int(str(a).split(":")[1])
            except (IndexError, ValueError):
                continue
            if any(m.get("col") in (None, col) and _iou_xywh(box, m["box"]) >= thresh for m in marks):
                out.add(a)
    return out


def manual_blank_cells(book: str, pages) -> set[str] | None:
    """切分人工钉成空位的格 {页:列:格}：row_segment 里 ``kind == "blank"`` 且 ``flags`` 含 ``manual``（钉子 manual_cells）。
    cv cell_shrink 的 roster 路径（cv #2565 前）不看 kind，把这些格照字裁图认字，导出成字格（全唐文 040:86:9:1 版框认成「卜」）。
    读本机产物（``ProductStore``）；取不到产物库或给的页一页都读不到返回 None（调用方停）。"""
    try:
        from .._cv import ProductStore, page_key
        store = ProductStore()
    except Exception:  # noqa: BLE001
        return None
    out: set[str] = set()
    pgs, seen = sorted({int(x) for x in pages}), 0
    for p in pgs:
        try:
            d = json.loads(store.path(book, "row_segment", page_key(p)).read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        seen += 1
        for col in ((d.get("cells") or {}).get("columns") or []):
            for c in col.get("cells") or []:
                if c.get("kind") == "blank" and "manual" in (c.get("flags") or []) and c.get("slot") is not None:
                    out.add(f"{p}:{col.get('col')}:{c['slot']}{c.get('sub') or ''}")
    if pgs and not seen:            # 一页都读不到：多半没指对工作区／产物根，别当「没有钉空位」静默放过
        return None
    return out


def manual_blank_in_scope(manual: set[str], fill_pages) -> set[str]:
    """页单换包（``--only-pages``）：范围外的页是 restrict_export 从 book-text 现行拼回来的，不是新包的字格，
    人工钉空位只管范围内的页，不然会把范围外页的旧 □ 顺带删掉（12-27 三国志 13 换 92、190 页删了页外 174:2:9）。fill_pages 为空＝整册。"""
    if not fill_pages:
        return manual
    pg = {int(x) for x in fill_pages}
    return {a for a in manual if a.split(":")[0].lstrip("-").isdigit() and int(a.split(":")[0]) in pg}


def drop_manual_blank(new_char: dict, new_cord: dict | None, manual: set[str]) -> list[tuple[str, str | None]]:
    """新包里落在人工钉空位上的字格从 char／cord 里去掉（**就地改**），返回 [(格, 包里的字)]。
    以图代字格、无法识别字格不动。列去空了记 ``kind: blank``、去掉 ``lead_blank``。旧文本该格在对照表里成「删」：
    无人裁就删字、u 记 gone；有人裁／手改的，人裁账在新包里找不到对应格，swap 照旧停下交人看。"""
    if not manual:
        return []
    out = []
    for pg in new_char.get("pages") or []:
        for col in pg.get("columns") or []:
            keep = []
            for x in col.get("cells") or []:
                if x.get("a") in manual and x.get("fig") is None and x.get("unk") is None:
                    out.append((x["a"], x.get("c")))
                else:
                    keep.append(x)
            if len(keep) != len(col.get("cells") or []):
                col["cells"] = keep
                if not keep:
                    col["kind"] = "blank"
                    col.pop("lead_blank", None)
    if out and new_cord:
        drop_cord_cells(new_cord, {a for a, _ in out})
    return out


def drop_new_cells(new_char: dict, new_cord: dict | None, rows: list[dict], prot_new: dict, path: str | None = None) -> tuple[list[tuple[str, str]], list[str]]:
    """保留清单 ``drop_new`` 行（0.8.108）：新包里新出现、书文本来没有的假格不加进书文（康熙 03:37:2:2 书名框上边线）。
    只认逐格列出的格键（第 2 列）和理由（第 3 列），不支持通配；按 u 找格，格键必须对得上；命中 0 格报错（防写错键）；
    有人裁／读者票的格不许 drop；只能 drop 对照表里的「新增」格（旧书文已有的格拒绝）。**就地改** new_char／new_cord／rows。
    返回 ([(格, 理由)], 错误)。"""
    path = path or os.environ.get("GUJI_SWAP_KEEP_LIST", "").strip()
    if not path:
        return [], []
    from ..keep_list import parse_keep_list
    spec = {r.u: r for r in parse_keep_list(path)[0] if r.action == "drop_new"}
    if not spec:
        return [], []
    errs: list[str] = []
    new_rows = {r.get("new"): r for r in rows if r.get("new")}
    hit: dict[int, str] = {}
    for a, x in _chars(new_char):
        r = spec.get(x.get("u"))
        if r is None:
            continue
        if a != r.key:
            errs.append(f"drop_new u{r.u}：清单写的新格键 {r.key} 与新包里这个 u 的格 {a} 不一致，没删")
            continue
        row = new_rows.get(a)
        if not row or row.get("kind") != "新增":
            errs.append(f"drop_new {a}（u{r.u}）：书文里已有这格，不是新增格，不许 drop")
            continue
        if a in prot_new:
            errs.append(f"drop_new {a}（u{r.u}）：有人裁／读者票／手改，不许 drop")
            continue
        hit[r.u] = a
    for u, r in spec.items():
        if u not in hit and not any(f"u{u}" in e for e in errs):
            errs.append(f"drop_new u{u}（{r.key}）：新包里没有这格，命中 0 格，疑似写错键")
    gone = set(hit.values())
    if gone:
        for pg in new_char.get("pages") or []:
            for col in pg.get("columns") or []:
                keep = [x for x in col.get("cells") or [] if x.get("a") not in gone]
                if len(keep) != len(col.get("cells") or []):
                    col["cells"] = keep
                    if not keep:
                        col["kind"] = "blank"
                        col.pop("lead_blank", None)
        if new_cord:
            drop_cord_cells(new_cord, gone)
        rows[:] = [r for r in rows if not (r.get("new") in gone and r.get("kind") == "新增")]
    return [(a, spec[u].reason) for u, a in hit.items()], errs


def blank_new_cells(new_char: dict, rows: list[dict], prot_new: dict, path: str | None = None) -> tuple[list[tuple[str, str, str]], list[str]]:
    """保留清单 ``new_blank`` 行：新包新增格的包字这次不落，格留着、字写 □（待审挂出，字由书线／WYG 定；GM2 12-24 三国志 14 抽样疑错格）。
    只认新增格（对照表 kind=新增）、格键须与新包里该 u 的格一致、命中 0 格报错；有人裁／读者票的格不许。**就地改** new_char 与 rows。
    返回 ([(格, 原包字, 理由)], 错误)。"""
    path = path or os.environ.get("GUJI_SWAP_KEEP_LIST", "").strip()
    if not path:
        return [], []
    from ..keep_list import parse_keep_list
    spec = {r.u: r for r in parse_keep_list(path)[0] if r.action == "new_blank"}
    if not spec:
        return [], []
    errs: list[str] = []
    new_rows = {r.get("new"): r for r in rows if r.get("new")}
    hit: dict[int, tuple[str, str]] = {}
    for a, x in _chars(new_char):
        r = spec.get(x.get("u"))
        if r is None:
            continue
        if a != r.key:
            errs.append(f"new_blank u{r.u}：清单写的新格键 {r.key} 与新包里这个 u 的格 {a} 不一致，没改")
            continue
        row = new_rows.get(a)
        if not row or row.get("kind") != "新增":
            errs.append(f"new_blank {a}（u{r.u}）：书文里已有这格，不是新增格，不改")
            continue
        if a in prot_new:
            errs.append(f"new_blank {a}（u{r.u}）：有人裁／读者票／手改，不改")
            continue
        hit[r.u] = (a, x.get("c", ""))
        x["c"] = r.char or "□"          # new_blank:<字>＝新格先放现书文的字（留现字、挂待审），缺省 □
        row["nc"] = x["c"]
    for u, r in spec.items():
        if u not in hit and not any(f"u{u}" in e for e in errs):
            errs.append(f"new_blank u{u}（{r.key}）：新包里没有这格，命中 0 格，疑似写错键")
    return [(a, c, spec[u].reason) for u, (a, c) in hit.items()], errs


def blank_new_cells_by_page_kind(new_char: dict, rows: list[dict], prot_new: dict, book: str,
                                 cfg: dict | None = None) -> tuple[list[tuple[str, str, str]], list[str]]:
    """页型规则（``page_kind_policy.POLICY``，GM2 12-28，GUJI-872）：册 yaml ``page_kinds`` 点名为卷题页／官衔页的页上，
    新增格的包字这次不落、写 □ 挂待审（有人裁／读者票的格不动）。同 ``blank_new_cells``，但由页型推出、不靠逐格清单。
    就地改 new_char 与 rows。返回 ([(格, 原包字, 页型)], 提示)。册配置读不到＝没有规则，不拦。"""
    from ..page_kind_policy import blank_pages
    from ..text_skip import _effective, page_of
    try:
        pages = blank_pages(cfg if cfg is not None else _effective(book))
    except Exception:  # noqa: BLE001 —— 读不到册配置不拖垮换包
        return [], []
    if not pages:
        return [], []
    new_rows = {r.get("new"): r for r in rows if r.get("new")}
    hit: list[tuple[str, str, str]] = []
    for a, x in _chars(new_char):
        kind = pages.get(page_of(a))
        if not kind:
            continue
        row = new_rows.get(a)
        if not row or row.get("kind") != "新增" or a in prot_new:
            continue
        c = x.get("c", "")
        if c in ("", "□"):
            continue
        hit.append((a, c, kind))
        x["c"] = "□"
        row["nc"] = "□"
    return hit, []


def drop_cord_cells(cord: dict, gone: set[str]) -> None:
    """cord 里去掉这些格的框（就地改）。"""
    for pg in cord.get("pages") or []:
        if pg.get("cells"):
            pg["cells"] = [c for c in pg["cells"] if c.get("a") not in gone]


def _backed_u(old_char: dict, ai_hold: dict | None, unbacked: dict | None) -> dict[int, str]:
    """{u: 字}：ai_hold 里有逐格裁定、且不是「没依据的 AI 字」的格（merge_chars 的 backed_u）。"""
    by_a = {a: x.get("u") for a, x in _chars(old_char) if isinstance(x.get("u"), int)}
    out = {}
    for a, v in (ai_hold or {}).items():
        u = by_a.get(a)
        if u is not None and v and (unbacked or {}).get(u) != v:
            out[u] = v
    return out


def _is_jiazhu_cell(a: str) -> bool:
    """夹注半格：格号末段以 a／b 结尾（46:3:2b）。"""
    return bool(a) and a[-1:] in ("a", "b") and a.rsplit(":", 1)[-1][:-1].isdigit()


def merge_chars(old_char: dict, new_char: dict, rows: list[dict], pending: set[str] | frozenset[str] = frozenset(),
                protected: dict[str, str] | None = None, same=None, blank_seats: set[str] | frozenset[str] = frozenset(),
                norm=None, ai_hold: dict[str, str] | None = None, block_new: dict | None = None, keep_text: bool = True, strict_blank: bool = False,
                hold_auto: set[str] | frozenset[str] = frozenset(), nonchar: set[str] | frozenset[str] = frozenset(),
                recheck_hold: set[str] | frozenset[str] = frozenset(),
                nonuser: set[str] | frozenset[str] | None = None, fix_ok: dict[str, tuple[str, str]] | None = None,
                unbacked_ai: dict[int, str] | None = None, shift_hold: set[str] | frozenset[str] = frozenset(),
                blank_ok: dict[int, str] | None = None, *, backed_u: dict[int, str],   # backed_u 必传（GM4 12-28）：新入口不许漏
                held_ruling: dict[str, str], pair_hold: dict[str, frozenset] | None = None) -> dict:   # held_ruling 必传：漏传就报错，不悄悄当成没有停落（GM4 12-28）
    """按对照表逐块图判字，**就地改 new_char**。pending：新单上待审的格（新格号）。

    keep_text（全书通用，12-22 总管定，取代「先只康熙」）：书文有实字、包是另一字，除非这一格有生效的逐格裁定（``ai_hold`` 里的人裁、读者票、
    AI 确认）且包字＝裁定字，一律保书文（报告 ``keep_text``，进待核清单）；只靠规整或包字不同不改；待审格同样保书文。
    strict_blank（只康熙）：书文是 □ 时，包字（含待审首选字，有图像佐证也不填）不落、留 □，只有该格有生效逐格裁定才把裁定字落下去
    （裁定值是 skip／图形这类不是字的保 □）；包字＝裁定字而书文不是的，照包字落。其他书 □ 的填法不变（无图像佐证留 □，见 ``fill_pending_blanks``）。
    protected：{新格号: 字}，有效人裁与 char-edits 手改经对照表换到新格后的字（人裁最高，`resolve` 的 human）。
    blank_seats：新包钉成空位的格（``blank_seat_cells``）：新包 □、无人裁／手改、没有开着的待审 → 文本回 □
    （报告 ``blank_seat``；不走 return_to_blank 留现字。真阙文格不在空位上，不受影响）。

    norm：本书码位表（``charnorm.CharNorm``）。给了，则**新包原字直接写进 char.json 的格**（新增格、采纳新包字的格、待审首选字）
    过 ``codepoint_canon.canon_release``（level=ai）：表里有的单字映射换成本书码位；人裁保护格、现行字原样保留不动
    （GM3/GM4 12-22：漏改 戶→戸 49 格、侶→侣 10 格、陰→隂 1 格）。

    ai_hold：{旧格号: 字}，该格最新的 AI 级（level=ai）定字裁定（``load_ai_hold``）。现行文本字正是裁定字、新包字不同且非 □、
    没有人裁／手改保护时，文本保持现字（报告 ``ai_hold``），免得比裁定更早的包把已落的 AI 字改回（史記 42 u2874 淨→净，12-21）。
    AI 级不是人裁，只在换包比「包字」与「裁定字」时让裁定字赢；人裁仍最高。

    nonuser（CV0 12-24，所有书）：旧格号集合，这些格最新的逐格裁定不是用户本人的（读者票、AI 级、会员网站票）。书文有实字、包是另一字、包字恰是这类裁定字时，
    **不再把书文改成包字**，保现字（报告 ``keep_text``，另记 ``ruling_not_user``）；只认用户本人的裁定。None＝不限制（旧行为，env GUJI_SWAP_USER_ONLY=0）。

    held_ruling（GM3 12-28，必传，没有停落格传 {}）：{旧格号: 用户人裁字或空}，停落名单上的格（``load_ai_hold`` 报告 stop_held_val）。这些格不按 u 套用裁定、书文 □ 也不填，
    报告单列 ``stop_held_blank``（说清「在停落名单上，另有用户裁定某字，与新包一致／不一致」，不写成无依据）。

    backed_u（GM3 12-28）：{u: 字}，该 u 有依据的逐格裁定（人裁／读者票／合法 basis 的 AI 级，扣掉 unbacked_ai）。没给＝空表（一律没依据），任何书夹注半格 a/b 书文 □ 只在
    u 在表里才填（落裁定字，包字不同也落裁定字），否则留 □（报告 ``blank_no_basis``）；不传也按空表，不再有「不启用」。strict_blank（康熙）同一条规则但范围是所有格、依据取 ai_hold。

    blank_ok（env --waive swap_blank_ok="u号=依据;…"，按 u 点名）：书文有真字、新包落 □ 的这一格，且旧字原样出现在同列相邻（±2 格）的新增格里（字没丢，只是挪到新格）：
    才许这格落 □（报告 ``blank_ok``，挂待审由书线写卡）；不满足则照旧保现字（RETURN_TO_BLANK）。不放宽整道闸。

    fix_ok（书线给的已确认错字清单，例外通道）：{旧格号: (现字, 新字)}，现字、新字都对得上才放行改成新字（报告 ``fix_list``），其余照常。

    block_new：{u: {字}}（``ai_hold.block_new``）：已撤放行的旧字、暂不落名单里的 AI 批次字。新包字落在这里面、与现行字不同、
    没有人裁／手改保护时，文本保持现字（报告 ``ai_held``）；人裁照收。（GM2 12-22，CV0 要）

    返回报告 {kind: [(新格, 现行字, 新包字, 落字)]}，另有 ``dup_new``：新增格与邻格同字（疑似重复切，只报不改）。"""
    old_by_new = {r["new"]: r["old"] for r in rows if r["new"] and r["old"]}
    och = {a: x.get("c") for a, x in _chars(old_char)}
    seq = _chars(new_char)
    cur_seq = [och.get(old_by_new[a]) if a in old_by_new else None for a, _ in seq]
    new_seq = [x.get("c") for _, x in seq]
    flaws = detect_flaws(cur_seq, new_seq)
    rep: dict[str, list] = collections.defaultdict(list)
    prot = protected or {}

    def _canon_new(a: str, x: dict) -> None:
        # 新包原字落地前归一（人裁保护格不动；□／以图代字／无法识别字不动）
        if norm is None or a in prot or x.get("fig") is not None or x.get("unk") is not None:
            return
        c = x.get("c")
        if not c or c == BLANK:
            return
        c2 = canon_release(c, norm, level="ai")
        if c2 and c2 != c:
            x["c"] = c2
            rep["canon_new"].append((a, None, c, c2))

    for i, (a, x) in enumerate(seq):
        if a not in old_by_new:                   # 新增格：照新包；与邻格同字的报出来
            if i in flaws:
                rep["dup_new"].append((a, None, x.get("c"), x.get("c")))
            _canon_new(a, x)
            continue
        cur, new = cur_seq[i], new_seq[i]
        if i in flaws and new and new != BLANK and new != cur and cur is not None:
            rep["dup_matched"].append((a, cur, new, cur))     # 配上的旧格被改成与邻格同字（汉书 15 26:1:12 土/土），只报；落字＝现字（下面 resolve 对 flaw 保现字，text-plan 不再把它列成要落的字：脉经3 47:8:6 □／翕）
        if x.get("fig") is not None and x.get("c") == BLANK:
            # 以图代字格（char 带 fig）：c 必须是 □（校验器 V2 HARD），旧文本的 〓／字（含人裁字）不回填；字的说明在 fig 里
            if cur != BLANK:
                rep["fig_blank"].append((a, cur, new, BLANK))
            continue
        if x.get("unk") is not None:
            from ..real_char import is_real_char as _irc
            from ..formats.guji_char_cord import UNK_DEFAULT as _UD
            _ub = x.get("u") if isinstance(x.get("u"), int) else None
            if (_irc(cur) and str(x.get("unk")).strip() in ("", _UD) and not (blank_ok and _ub in blank_ok)):
                # 书文是真字、新包这格最新一票是「认不出」（用户没写部件描述）：留书文字，不变 □、不被别的字覆盖（GM4 12-28；与导出护字同口径，
                # 认不出≠无字，书文真字只有进允许变空表才可变空）。char schema 带 unk 的格 c 必须是 □，所以只留真字、去 unk，报告 unk_real_kept
                x.pop("unk", None)
                x["c"] = cur
                x.pop("lacuna", None)
                x.pop("guess_c", None)
                rep.setdefault("unk_real_kept", []).append((a, cur, new, cur))
                continue
            # 无法识别字（char v0.5）：新包里是人裁出来的终态（新人裁最高），不过 resolve；现行文本里的字不回填
            rep["unk_keep"].append((a, cur, new, x.get("c")))
            continue
        if (a in blank_seats and new == BLANK and a not in (protected or {}) and a not in pending
                and x.get("fig") is None and x.get("unk") is None):
            # 包把这格钉成空位（图上无字），现行文本里的字是先前按参照首选字填的（全唐文 030 92:2:1–3）：回 □
            if cur != BLANK:
                rep["blank_seat"].append((a, cur, new, BLANK))
            continue
        if new == BLANK and cur == PLACEHOLDER and a not in (protected or {}):
            # 新包落 □（定阙／待审），旧文本只是占位 〓：照新包，不走 RETURN_TO_BLANK 留 〓
            rep["placeholder_to_blank"].append((a, cur, new, BLANK))
            continue
        if (block_new and isinstance(x.get("u"), int) and new and new != cur and new in block_new.get(x["u"], ()) and a not in prot
                and x.get("fig") is None and x.get("unk") is None):
            x["c"] = cur if cur is not None else BLANK
            if x["c"] != BLANK:
                x.pop("lacuna", None)
                x.pop("guess_c", None)
            rep["ai_held"].append((a, cur, new, x["c"]))
            continue
        if (pair_hold and new and cur and new != cur and new in pair_hold.get(cur, ()) and a not in prot
                and x.get("fig") is None and x.get("unk") is None):
            # 分形待点选不换（ai_hold.pair_holds）：现字是旧字、新包字是待点选的另一刻形字，且没有人裁／手改保护：保现字（点选完再按字对撤）
            x["c"] = cur
            rep["pair_held"].append((a, cur, new, cur))
            continue
        if (nonchar and old_by_new[a] in nonchar and cur in (None, BLANK) and a not in prot and x.get("fig") is None
                and x.get("unk") is None and new and new != BLANK and new != PLACEHOLDER):
            # 用户最新裁定「不是字」：包字（含放行成字的）不落，书文 □ 留 □
            rep["nonchar_keep"].append((a, cur, new, BLANK))
            x["c"] = BLANK
            continue
        if (a in recheck_hold and a not in prot and x.get("fig") is None and x.get("unk") is None
                and new and new != BLANK and cur != new and not (same or (lambda p_, q_: p_ == q_))(cur, new)):
            # recheck 复审卡开着、这格的逐格裁定比开卡更早：用户还没答复审，保书文（现字或 □），不按旧裁定落（QTW 12-23：全唐文 004:190:2:5 已／巳）
            x["c"] = cur if cur is not None else BLANK
            if x["c"] != BLANK:
                x.pop("lacuna", None)
                x.pop("guess_c", None)
            rep["recheck_keep"].append((a, cur, new, x["c"]))
            continue
        _bu = x.get("u") if isinstance(x.get("u"), int) else None
        if blank_ok and _bu in blank_ok and (a in prot or new != BLANK or not cur or cur in (BLANK, PLACEHOLDER)):
            rep["blank_ok_skip"].append((a, cur, new, f"u{_bu} 点名了但本格{'有人裁／手改保护' if a in prot else '不是真字→□'}，没放行"))
        if (blank_ok and _bu in blank_ok and new == BLANK and cur and cur not in (BLANK, PLACEHOLDER) and a not in prot
                and x.get("fig") is None and x.get("unk") is None):
            _pre = a.rsplit(":", 1)[0]
            if any(0 <= j < len(seq) and j != i and seq[j][0] not in old_by_new and seq[j][0].rsplit(":", 1)[0] == _pre and seq[j][1].get("c") == cur
                   for j in range(i - 2, i + 3)):
                x["c"] = BLANK
                x.pop("lacuna", None)
                x.pop("guess_c", None)
                rep["blank_ok"].append((a, cur, new, BLANK))
                continue
            rep["blank_ok_skip"].append((a, cur, new, f"u{_bu} 点名了但旧字「{cur}」不在同列相邻新增格，没放行"))
        _fx = (fix_ok or {}).get(old_by_new[a])
        if (_fx and a not in prot and x.get("fig") is None and x.get("unk") is None and new and new != BLANK
                and (same or (lambda p_, q_: p_ == q_))(cur, _fx[0]) and (same or (lambda p_, q_: p_ == q_))(new, _fx[1])):
            # 已确认错字清单（书线逐格写明依据）：这次换包就是来修的，放行成新字
            if x.get("c") != new:
                x["c"] = new
            x.pop("lacuna", None)
            x.pop("guess_c", None)
            rep["fix_list"].append((a, cur, new, new))
            continue
        if (shift_hold and a in shift_hold and cur in (None, BLANK, PLACEHOLDER) and a not in prot and x.get("fig") is None and x.get("unk") is None
                and new and new != BLANK and new != PLACEHOLDER):
            # 圈号错位疑（校记「○」被对成邻格字「宋」、机器也读宋）：书文 □／空，包字不落，留 □ 挂待审（书文已是「○」等实字的走上面的保书文）
            rep["shift_suspect"].append((a, cur, new, BLANK))
            x["c"] = BLANK
            continue
        if (unbacked_ai and cur in (None, BLANK, PLACEHOLDER) and a not in prot and x.get("fig") is None and x.get("unk") is None
                and new and new != BLANK and new != PLACEHOLDER and x.get("u") is not None
                and (same or (lambda p_, q_: p_ == q_))(unbacked_ai.get(int(x["u"])), new)):
            # 书文 □／空、新包这一字就是「没依据的 AI 字」（该 u 最新 AI 事件无合法 basis_class、无人裁／读者票；GM4 launch.v01 同一判断，
            # CV0／GM3 12-25：cv 把 AI 钉直接放行进包，包里 channel=human 看不出）：不落，留 □ 挂待审，单列报数
            rep["ai_unbacked"].append((a, cur, new, BLANK))
            x["c"] = BLANK
            continue
        hold = (ai_hold or {}).get(old_by_new[a])
        if (hold and a not in prot and cur and cur != BLANK and new and new != BLANK and cur != new
                and (same or (lambda p_, q_: p_ == q_))(cur, hold) and not (same or (lambda p_, q_: p_ == q_))(new, cur)):
            x["c"] = cur
            x.pop("lacuna", None)
            x.pop("guess_c", None)
            rep["ai_hold"].append((a, cur, new, cur))
            continue
        rule = (ai_hold or {}).get(old_by_new[a])
        if old_by_new[a] in hold_auto:
            rule = None            # 管线自动放行的 AI 级：不算换字／落字的依据
        eq_ = same or (lambda p_, q_: p_ == q_)
        if (keep_text and rule and len(rule) == 1 and rule not in PLACEHOLDER_SET and a not in prot and x.get("fig") is None and x.get("unk") is None):
            if cur in (None, BLANK, PLACEHOLDER):
                if not strict_blank:
                    rule = None          # 其他书：书文 □ 的填法照旧（走下面的 resolve）
                elif isinstance(x.get("u"), int) and (unbacked_ai or {}).get(x["u"]) is not None and (same or (lambda p_, q_: p_ == q_))(unbacked_ai[x["u"]], rule):
                    rule = None          # 裁定字是没依据的 AI 字：不当依据（GM4 12-28），下面留 □
            if rule is None:
                pass
            elif cur in (None, BLANK, PLACEHOLDER):
                # 书文没字、这格有生效裁定：落裁定字（包字是 □／待审首选字都以裁定为准）
                if x.get("c") != rule:
                    x["c"] = rule
                    x.pop("lacuna", None)
                    x.pop("guess_c", None)
                    rep["ruling_land"].append((a, cur, new, rule))
                continue
            if (rule is not None and nonuser is not None and old_by_new[a] in nonuser and cur not in (None, BLANK, PLACEHOLDER)
                    and not eq_(cur, rule) and new and new != BLANK and eq_(new, rule)):
                # 依据不是用户本人的裁定（读者票／AI／会员票）：书文有实字就不改成包字，保现字留待核（CV0 12-24 换包保字规则）
                rep["ruling_not_user"].append((a, cur, new, cur))
                x["c"] = cur
                x.pop("lacuna", None)
                x.pop("guess_c", None)
                rep["keep_text"].append((a, cur, new, cur))
                continue
            if rule is not None and old_by_new[a] not in hold_auto and not eq_(cur, rule) and new and new != BLANK and eq_(new, rule):
                # 包字就是裁定字、书文不是：照包字落（待审格也落）
                x["c"] = new
                x.pop("lacuna", None)
                x.pop("guess_c", None)
                rep["ruling_land"].append((a, cur, new, new))
                continue
        if (keep_text and cur and cur not in (BLANK, PLACEHOLDER) and new and new != BLANK and not eq_(cur, new)
                and a not in prot and x.get("fig") is None and x.get("unk") is None):
            x["c"] = cur
            x.pop("lacuna", None)
            x.pop("guess_c", None)
            rep["keep_text"].append((a, cur, new, cur))
            continue
        _newreal = bool(new) and new not in (BLANK, PLACEHOLDER)
        _held = old_by_new[a] in held_ruling              # 停落名单上的格（正文、夹注都算）：不按 u 套用裁定，换包也不填（总管 12-28）；报告里单列原因
        _scope = strict_blank or _is_jiazhu_cell(a) or _held   # 夹注半格一律走（backed_u 没给＝没依据，GM4 12-28 复核：新入口不许漏）
        if (_scope and cur in (None, BLANK) and a not in prot and x.get("fig") is None and x.get("unk") is None
                and (_newreal or (strict_blank and a in pending))):
            # 书文 □ 只在这格有依据时才填（GM3 12-28 普查 2099 格；strict_blank 与夹注半格同一条规则，只是范围不同：
            # 康熙＝所有格，其余书＝夹注半格 a/b）。依据＝人裁（prot，上面已排除）或该格有逐格裁定且不是「没依据的 AI 字」（unbacked_ai，
            # 即无合法 basis_class／过不了 §25 的老事件；管线自动放行 hold_auto 里 basis 合法的算，D 档夹注半格照旧该填）。
            # 有依据：落裁定字（待审格也落）；没依据（含读不到）：留 □，不管包字是什么。待审首选字、包字、有图像佐证都不是依据。
            _ub = (unbacked_ai or {}).get(int(x["u"])) if isinstance(x.get("u"), int) else None
            _eq = same or (lambda p_, q_: p_ == q_)
            _r = (ai_hold or {}).get(old_by_new[a]) if strict_blank else (backed_u or {}).get(x.get("u"))
            if _held:
                _r = None
            if _r and len(_r) == 1 and _r not in PLACEHOLDER_SET and not (_ub and _eq(_ub, _r)):
                if x.get("c") != _r:
                    x["c"] = _r
                    x.pop("lacuna", None)
                    x.pop("guess_c", None)
                    rep["ruling_land"].append((a, cur, new, _r))
                continue
            if new and new != BLANK:
                if _held:       # 原因是「在停落名单上」，不是「无依据」：另有用户裁定某字时写明与新包一致／不一致
                    _hv = held_ruling.get(old_by_new[a]) or ""
                    rep["stop_held_blank"].append((a, cur, new, BLANK if not _hv else f"{BLANK}（在停落名单上，另有用户裁定「{_hv}」，与新包字{'一致' if _hv == new else '不一致'}）"))
                else:
                    rep["keep_blank" if strict_blank else "blank_no_basis"].append((a, cur, new, BLANK))
            x["c"] = BLANK
            continue
        d = resolve(cur, new, (protected or {}).get(a), flaw=i in flaws, new_pending=a in pending,
                    new_lacuna=bool(x.get("lacuna")), same=same)
        if d.result != new and d.result is not None:
            x["c"] = d.result
            if d.result != BLANK:
                x.pop("lacuna", None)
                x.pop("guess_c", None)
        if d.result == new and d.action == ADOPT:
            _canon_new(a, x)                      # 采纳新包字（new_admit／machine_change／人裁恢复前的机器字）才归一
        if d.kind != "same":
            rep[d.kind].append((a, cur, new, x.get("c")))
    return dict(rep)


def pack_top_chars(ws, chapter: str) -> dict[str, str] | None:
    """新包每格 char_decide 的首位字 {格号(不带册号): 字}（不论放没放行）；读不到包返回 None。"""
    try:
        pd = pack_dir_of(ws, chapter) if ws is not None else None
    except (TypeError, ValueError):
        pd = None
    if pd is None:
        return None
    out: dict[str, str] = {}
    try:
        from ..products_io import decide_pages, layer as _layer
        for f in decide_pages(pd):
            raw = json.loads(f.read_text(encoding="utf-8"))
            for c in (_layer(raw) or {}).get("columns") or []:
                for ch in c.get("chars") or []:
                    i, v = str(ch.get("id") or ""), ch.get("char")
                    if v and i.count(":") >= 3:
                        out[i.split(":", 1)[1]] = v
    except (OSError, ValueError):
        return None
    return out or None


def fill_pending_blanks(new_char: dict, pending, protected: dict[str, str] | None = None,
                        blank_seats: set[str] | frozenset[str] = frozenset(), norm=None, kept: list | None = None,
                        tops: dict[str, str] | None = None, same=None, ruled: set[str] | frozenset[str] | None = None,
                        detail: list | None = None) -> list:
    """新单上的待审格落完还是 □（现行和新包都没字）：写首选字、去 lacuna（sheldon 11-09／11-18 定：book-text 只录首选字，
    待审格不显示阙文；只有审过定阙的格才是阙文）。``pending`` 是 {格号: 待审条目}（``pending_cells_of``）才做；
    只给格号集合（旧调用方、测试）时无从取首选字，不动。人裁／手改保护的格不动。
    疑问码含 ``context_blank_cell``（CV 看格里空白，候选只是参照／上下文推的）或包钉成空位的格（``blank_seats``）不写：
    格里本来没字，写参照字就是凭空造字（全唐文 030 92:2:1–3「隧前小」，12-03）。返回 [(格, None, □, 首选字)]。

    12-22 起（用户定，MJ 脉经 12-12 换包把 1826 格 □ 填成整理本对位字、其中对位错位填成同列邻字）：首选字只来自整理本对位（``ref``／``refc``）
    或上下文（``ctx``）、字形库／相似字候选里没有这个字（＝没有图像证据）的，不写进书文，留 □ 挂待审；跳过的记进 ``kept``
    [(格, 字, 来源)]。旧人裁字（``stale``）、字形库首位、相似字有图像依据，照旧写。

    12-25 CV0／A20 口径（协调者定，不是用户原话）：**只认机器从字图量出的首选（字形库首位 ``lib_top[0]``）**；只有整理本／上下文、相似字、旧人裁字（stale）、
    〓 的都不填；``ruled``（有人裁／读者票／AI 逐格裁定的新格号）、待审卡曾关闭或撤回过（``_ever_closed``）、卡带 stale 的格不填；卡保持开着。
    填的字不是放行依据、金标、刻例，也不是「书文同字」佐证（本函数结果只进 ``chars["pending_first_choice"]``，不进 ai_hold／签认表）。
    ``detail`` 收 {格,u,字,卡号,来源} 供换包出填字清单。"""
    if not isinstance(pending, dict) or not pending:
        return []
    from ..formats.guji_char_cord import LACUNA_CHAR, PLACEHOLDER_CHARS, first_choice
    out = []
    for _, x in _chars(new_char):
        a = x.get("a")
        e = pending.get(a)
        if not isinstance(e, dict) or x.get("c") != LACUNA_CHAR or a in (protected or {}):
            continue
        if e.get("u") is None or x.get("u") is None or int(e["u"]) != int(x["u"]):
            # 12-25 CV0：卡和字形库首位都按页:列:格取，两边同偏一格就查不出——要求卡的 u＝书文格的 u；不等或缺 u 一律不填（备选切法列／换包改了格号、卡还挂旧号）
            if kept is not None:
                kept.append((a, None, "待审卡的 u 与新格 u 不符或缺 u（换包改了格号、卡还挂在旧格号上，或备选切法列错一格），不写首选字"))
            continue
        if x.get("fig") is not None or x.get("unk") is not None or e.get("src") == "closeout_anchor":
            continue
        if a in blank_seats or BLANK_SEAT_WHY in _why_codes(e):
            continue
        if _is_jiazhu_cell(a):
            # 夹注半格 □ 没有依据不填（0.8.203 起 merge_chars 已按此留 □）：待审首选字（字形库首位）不是依据，这里也不写，卡保持开着（GM3 12-28 总管令查漏口）
            if kept is not None:
                kept.append((a, None, "jiazhu_first_choice_not_basis"))
            continue
        if (ruled and a in ruled) or e.get("_ever_closed") or e.get("stale"):
            if kept is not None:
                kept.append((a, None, "ruled_or_card_closed_before"))
            continue
        ch, _src = first_choice(e)
        if ch is None:
            continue
        _lib1 = next((c["c"] for c in e.get("lib_top") or [] if isinstance(c, dict) and isinstance(c.get("c"), str) and len(c["c"]) == 1
                      and c["c"] not in PLACEHOLDER_CHARS), None)
        if _lib1 is None:
            if kept is not None:
                kept.append((a, ch, f"not_machine_glyph:{_src}"))
            continue               # 只认字形库首位（机器从字图量出的首选）
        ch, _src = _lib1, "lib_top"
        _top = (tops or {}).get(a)
        if _top is not None:
            # 12-25（CV0 要求，三国志 14 6:2:1 u685 卡首选「普」、新包首位「洗」）：首选字与新包该格首位不一致不写，留 □ 挂待审
            # （卡可能是旧框的；异体登记对按 ``same`` 算一致）；放行 GUJI_SWAP_FILL_TOP_DIFF=1
            if not (ch == _top or (same is not None and same(ch, _top))) and not os.environ.get("GUJI_SWAP_FILL_TOP_DIFF"):
                if kept is not None:
                    kept.append((a, ch, f"pack_top_differs:{_top}"))
                continue
        elif str(e.get("pending_reason") or "").startswith("seg_") and not os.environ.get("GUJI_SWAP_FILL_TOP_DIFF"):
            # 包里读不到这格首位时，切分类卡（seg_*）是对旧框出的，保守不写
            if kept is not None:
                kept.append((a, ch, "seg_card_stale"))
            continue
        if e.get("recheck") or e.get("pending_reason") == "recheck":
            # 12-23：换包填字全检标过「原填字不对、待复审」（脉经 3 四格月旁吕被填胎/脂）：首选字不写，保书文 □ 挂待审，
            # land --text／swap 两条路都走这里
            if kept is not None:
                kept.append((a, ch, "recheck"))
            continue
        if _src in ("ref", "ctx") and not any((c or {}).get("c") == ch for k in ("lib_top", "alt") for c in e.get(k) or []):
            if kept is not None:
                kept.append((a, ch, _src))
            continue                 # 只有整理本对位／上下文、没有图像证据：留 □（待审）
        ch = canon_release(ch, norm, level="ai") if norm is not None else ch    # 首选字也是机器字：按本书码位表归一
        x["c"] = ch
        x.pop("lacuna", None)
        x.pop("guess_c", None)
        out.append((a, None, LACUNA_CHAR, ch))
        if detail is not None:
            detail.append({"格": a, "u": x.get("u"), "字": ch, "卡号": e.get("item_id") or e.get("id"), "来源": _src})
    return out


# ───────────────────────── 人裁与手改（受保护的格） ─────────────────────────

def _pair_hold(ws_id, book):
    if not ws_id:
        return None
    from .. import ai_hold
    return ai_hold.pair_holds(ws_id, book) or None


def _block_new(ws_id, book):
    if not ws_id:
        return None
    from .. import ai_hold
    return ai_hold.block_new(ws_id, book) or None


#: 不是「定字」的裁定（无法识别、图形、跳过、判无字）：这一级说了「不是字」，盖过更低级别的字裁定（史記 04 u1862/u1870：用户裁 figure、模型写 垣，结果保 □）
NONCHAR_KINDS = ("figure", "fig", "unrec", "skip", "nochar", "not_a_char", "damaged")   # 12-25 加 not_a_char／damaged（用户在网站点「不是字」「残损」；以前只认前五种，这两种裁定被当成没有裁定）
NONCHAR_UNREC_KINDS = ("figure", "fig", "unrec")                                     # 「认不出」类：保 □ 要单列计数、要有开着的卡
NONCHAR_HOLD_KINDS = tuple(k for k in NONCHAR_KINDS if k not in ("skip",) + NONCHAR_UNREC_KINDS)   # 非字／无字／损坏；「跳过」不是无字（GM4 12-28）
NONCHAR_KEEP_KINDS = NONCHAR_HOLD_KINDS + NONCHAR_UNREC_KINDS


def nonchar_cells_without_card(ws_id: str, vol, old_char: dict, cells, db=None) -> list[str]:
    """保住 □ 的格里没有开着待审卡的（按 u 认，u 为空的卡按格址认）。读不到中心库抛异常，由调用方说明「没核」。"""
    from ..card_state import _cell_norm, _d1, _vnorm, open_cards
    ou = {a: x.get("u") for a, x in _chars(old_char)}
    us = [int(ou[a]) for a in cells if ou.get(a) is not None]
    got = open_cards(db or _d1(), ws_id, us, cells=[(str(vol), a) for a in cells])
    v = _vnorm(str(vol))
    return [a for a in cells if not ((ou.get(a) is not None and (v, int(ou[a])) in got) or (v, _cell_norm(a)) in got)]


def _row_vol(r: dict) -> int | None:
    """一行 text_decision 属于哪一册（数值）：先看 cell_key 首段（网站写 003、cv 读 03；用户人裁的 book 曾误写成书 ID），没有再看 book 字段。"""
    for v in (str(r.get("cell_key") or "").split(":", 1)[0], str(r.get("book") or "")):
        if v.isdigit():
            return int(v)
    return None


def is_variant_pair(a: str | None, b: str | None) -> bool:
    """两字是不是异体对（宫宮、黄黃）：cv 异体关系（经 _cv.are_variants）；读不到 cv 就当不是（只会少拦，不会错换）。"""
    if not a or not b or a == b:
        return False
    try:
        from .._cv import are_variants
        return bool(are_variants(a, b))
    except Exception:  # noqa: BLE001
        return False


class StopListUnreadable(SystemExit):
    """停落名单读不出／格式坏：调用方不许吞成『读不到裁定』，要直接停（GM4 12-28：读不到时失盲）。"""


def load_ai_hold(ws_id: str, book: str, old_char: dict, client=None, report: dict | None = None) -> dict[str, str] | None:
    """本册每格最新的定字裁定 {旧格号: 字}（中心库 text_decision，kind=confirm、cell 单位；级别 人裁（用户本人和来源不明）＞读者票＞AI（含模型写成 human 的批次，见 ``human_source``），同级取最新 ts；
    按 u 对到旧 char 的格）。读者票确认与否都算（12-22 B 项）；册按数值认：book 03／003 都读，另读 book 误写成书 ID（``ws_id``）的行，
    这类行按 cell_key 首段认册（康熙 03 的 36 行用户人裁）。读不到返回 None（调用方在 notes 里说明）。
    换包时现行文本字正是这个字、新包字不同就保持现字（``ai_hold``）。"""
    try:
        from ..decisions_client import DecisionsClient
        dc = client or DecisionsClient()
        names = {book, book.zfill(2), book.zfill(3), str(int(book))} if book.isdigit() else {book}      # 册号混写 2／02／002（GM4 02fa6e1e 同款）
        want = int(book) if book.isdigit() else None

        def pull(level):
            out = []
            for b in list(names) + [ws_id]:
                cur = 0
                while True:
                    rows, cur, more = dc.rows_page(ws_id, since_seq=cur, level=level, book=b)
                    for r in rows:
                        if r.get("unit", "cell") != "cell" or r.get("kind") not in ("confirm",) + NONCHAR_KINDS:
                            continue
                        if b == ws_id and b not in names and (want is None or _row_vol(r) != want):
                            continue        # 书 ID 写错的行只收键首段对得上本册的
                        if r.get("u") is None:      # 没有 u 认不出是哪格：不静默跳过，报出来（report["no_u"]）
                            if report is not None and r.get("cell_key") and r.get("kind") == "confirm":
                                report.setdefault("no_u_keys", set()).add(str(r["cell_key"]).split(":", 1)[-1])     # 首选字填 □ 也要避开（按格号）
                            if report is not None and level in ("human", "reader") and r.get("value"):
                                report.setdefault("no_u", []).append((level, r.get("cell_key"), r.get("value")))
                            continue
                        out.append(r)
                    if not more:
                        break
            return out
        lv = {"ai": pull("ai"), "reader": pull("reader"), "human": pull("human")}
    except Exception:  # noqa: BLE001
        return None
    if report is not None:
        # 没依据的 AI 字（与 v0.1 首发 blank_unbacked_ai 同一判断）：{u: AI 字}，换包 merge_chars 用来拦「□ 被包里的无依据 AI 字填上」
        import importlib   # 晚绑定：swap.booktext 不能直接 import launch.v01（会把 launch.v01 等五个模块拉进落定／反馈主环，test_import_cycles）
        _v01 = importlib.import_module("guji_manager.launch.v01")
        human_ruled_u, is_unbacked_ai_char, latest_ai_confirms = _v01.human_ruled_u, _v01.is_unbacked_ai_char, _v01.latest_ai_confirms
        _hu = human_ruled_u(lv["human"] + lv["reader"])
        report["unbacked_ai"] = {u: r["value"] for u, r in latest_ai_confirms(lv["ai"]).items() if is_unbacked_ai_char(r, r["value"], u, _hu)}
    rank = {"ai": 0, "reader": 1, "human": 2}
    best: dict[int, dict] = {}
    from ..human_source import is_model_row
    from .. import human_source as _HS
    for name0, rows in lv.items():
        for r in rows:
            # level=human 却是模型写的批次（来源三档）：按 AI 级对待，不盖用户本人／来源不明的人裁和读者票
            name = "ai" if (name0 == "human" and is_model_row(r)) else name0
            u = int(r["u"])
            nonchar = r.get("kind") in NONCHAR_KINDS
            if nonchar:
                r = {**r, "value": None}          # 无法识别／图形／跳过：这一级裁定「不是字」，盖过更低级的字裁定，保 □
            elif not r.get("value") or len(r["value"]) != 1 and name != "human":
                continue
            b = best.get(u)
            if b is None or rank[name] > rank[b["level"]] or (rank[name] == rank[b["level"]] and str(r.get("ts")) > str(b.get("ts"))):
                best[u] = {**r, "level": name}
    by_u = {x.get("u"): a for a, x in _chars(old_char) if x.get("u") is not None}
    if report is not None:
        report["levels"] = {by_u[u]: r["level"] for u, r in best.items() if u in by_u}
        report["ts"] = {by_u[u]: str(r.get("ts") or "") for u, r in best.items() if u in by_u}
        # 用户（人裁／读者票）最新裁定「不是字」（切坏／无法识别／图形等）的格：包字不能把它放行成字，书文是 □ 就留 □（所有书，GM2 12-22）
        # 12-28：保护一直开（删了 GUJI_SWAP_NONCHAR_HOLD 开关），只认用户本人（登记账号；非 member:／anon: 写法的内部写入者须是人裁级）答的非字／无字／损坏，
        # 「认不出」类（保 □ 要有开着的卡，单列计数）；「跳过」不算；别人的读者票／会员票不永久挡填（GM3＋GM4 12-28）
        report["nonchar"] = {by_u[u] for u, r in best.items() if u in by_u and r.get("kind") in NONCHAR_KEEP_KINDS and _is_user_own_row(r)}
        report["nonchar_unrec"] = {by_u[u] for u, r in best.items() if u in by_u and r.get("kind") in NONCHAR_UNREC_KINDS and _is_user_own_row(r)}
        # AI 级只有 source=vision（看图确认）才算换字／落字的依据（白名单，总管 12-22）；source=llm（文意放行，如批 R-988mhdsvsz-3a-0304-1221）、
        # 缺失、不认识的一律不算：能护已落字，不能改字。04:112:2:23a、138:8:22b、112:3:23a、115:1:15b 就是这批认错的
        report["auto"] = {by_u[u] for u, r in best.items() if u in by_u and r["value"] and r["level"] == "ai"
                          and str(r.get("source") or "").strip().lower() != "vision"}
        # 非用户本人的依据（CV0 12-24 换包保字规则）：最新裁定是读者票、AI 级、或会员（member:／anon:）在网站上点的 human 行。
        # 书文有实字、包是另一字时，这类依据不能把书文改成包字（只认用户本人的裁定），见 merge_chars 的 nonuser 参数
        report["nonuser"] = {by_u[u] for u, r in best.items() if u in by_u and r["value"]
                             and (r["level"] != "human" or _is_member_row(r))}
        report["member_val"] = {by_u[u]: r["value"] for u, r in best.items() if u in by_u and r["value"] and r["level"] == "human" and _is_member_row(r)}
        # 还没收单的读者票（含用户本人在网站上点的）：换包不替他落，要靠 land-web；字与书文现字不同的单列出来，别看着像没事
        report["reader_val"] = {by_u[u]: r["value"] for u, r in best.items() if u in by_u and r["value"] and r["level"] == "reader"}
    # 停落名单（换图页 u 绑错，CV0 12-25）：名单页上的格不按 u 套用裁定（人裁记录不动，只是换包时不带字）；整页换包本身不拦。
    # 名单读不出／格式坏，登记过的书停下（不当空名单）。
    # 只查登记在 land_stop.BOOKS 里的书；没登记的书不查名单是有意设计（名单只对登记过的册有行，其余书整本没有停落；GM4 12-28 复核要求写明）
    from .. import land_stop as _ls
    if _ls.active() and ws_id in _ls.BOOKS.values():
        _pages, _us, _err = _ls.load()
        if _err:
            raise StopListUnreadable(f"✗ 换包按 u 套用裁定前核停落名单失败：{_err}；一律停下（不当空名单）")
        # 停落判断直接按页和 u 查名单，不从裁定事件里推（GM4 12-28：脉经2 停落格没有裁定事件、包放行，被机器放行填了 16 格）
        _held_all = {u for u in by_u if u is not None and _ls.check(ws_id, book, int(str(by_u[u]).split(":")[0]), u)}
        _held = {u for u in best if u in _held_all}
        if _held_all:
            if report is not None:
                report["stop_held"] = {by_u[u]: u for u in _held_all}
                # 停落名单上的格：裁定不按 u 套用，但「裁定字＝新包字」时两边一致，□ 可以填（GM3 12-28：脉经2 27:10:8b／9b 有人裁却被拦）
                report["stop_held_val"] = {by_u[u]: ((best[u].get("value") or "") if (u in best and best[u]["level"] == "human") else "") for u in _held_all}   # 全部停落格；值＝用户人裁字（没有人裁为空），只用来在报告里说清原因，不放开填字（总管 12-28）
                for k in ("levels", "ts", "member_val", "reader_val"):
                    if isinstance(report.get(k), dict):
                        report[k] = {a: x for a, x in report[k].items() if a not in report["stop_held"]}
                for k in ("nonchar", "auto", "nonuser", ):
                    if isinstance(report.get(k), set):
                        report[k] = {a for a in report[k] if a not in report["stop_held"]}
            best = {u: r for u, r in best.items() if u not in _held}
    return {by_u[u]: r["value"] for u, r in best.items() if u in by_u and r["value"]}


def load_fix_list(path: str | None, book: str, vol: int, old_char: dict, ws_id: str | None = None) -> tuple[dict[str, tuple[str, str]], list[str], list[str]]:
    """书线给的「已确认错字」放行清单（env GUJI_SWAP_FIX_LIST）：TSV，表头 书／册／u／现字／新字／依据，一行一格，不收通配；
    →（{旧格号: (现字, 新字)}, 本册放行说明, 错误）。只取册号对得上本册的行；字段缺、含 * 或＊、现字／新字不是单字、依据空都算错误（整册不换）。
    u 在旧 char 里找不到、或现字与书文现字不符的行报「没对上」（不放行、不拦）。"""
    if not path:
        return {}, [], []
    errs: list[str] = []
    out: dict[str, tuple[str, str]] = {}
    notes: list[str] = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError as e:
        return {}, [], [f"已确认错字清单读不了：{path}（{e}）"]
    rows = [ln.split("\t") for ln in lines if ln.strip() and not ln.startswith("#")]
    if not rows or [c.strip() for c in rows[0][:6]] != ["书", "册", "u", "现字", "新字", "依据"]:
        return {}, [], [f"已确认错字清单表头须是 书／册／u／现字／新字／依据（制表符分隔）：{path}"]
    by_u = {x.get("u"): (a, x.get("c")) for a, x in _chars(old_char) if x.get("u") is not None}
    hit = miss = held = 0
    for i, r in enumerate(rows[1:], 2):
        r = [c.strip() for c in r] + [""] * (6 - len(r))
        b, v, u, cur, new, why = r[:6]
        if not all((b, v, u, cur, new, why)) or any("*" in c or "＊" in c for c in r[:6]):
            errs.append(f"已确认错字清单第 {i} 行字段不全或含通配：{r[:6]}")
            continue
        if not (u.isdigit() and len(cur) == 1 and len(new) == 1):
            errs.append(f"已确认错字清单第 {i} 行 u／现字／新字格式不对：{r[:6]}")
            continue
        if not (v.isdigit() and int(v) == vol):
            continue
        cell = by_u.get(int(u))
        if not cell or cell[1] != cur:
            miss += 1
            continue
        if ws_id:                      # 停落名单（换图页 u 绑错，CV0 12-25）：名单页上的格不按 u 放行改字；名单读不出登记过的书停下
            from .. import land_stop as _ls
            if _ls.active() and ws_id in _ls.BOOKS.values():
                _e = _ls.load()[2]
                if _e:
                    raise SystemExit(f"✗ 已确认错字清单按 u 放行前核停落名单失败：{_e}；一律停下（不当空名单）")
                _w = _ls.check(ws_id, str(vol), int(str(cell[0]).split(":")[0]), int(u))
                if _w:
                    held += 1
                    notes.append(f"已确认错字清单第 {i} 行（u{u}）不放行：{_w}")
                    continue
        out[cell[0]] = (cur, new)
        hit += 1
    if hit or miss or held:
        notes.append(f"已确认错字清单 {Path(path).name}：本册 {hit} 格放行改字" + (f"，{miss} 行没对上书文现字（不放行）" if miss else "") + (f"，{held} 行在停落名单页上（不放行）" if held else ""))
    return out, notes, errs


def _is_member_row(r: dict) -> bool:
    """网站会员／匿名读者点的行（submitted_by 以 member:／anon: 开头，可多人用「、」连写）：不算用户本人裁定。"""
    sb = str(r.get("submitted_by") or "")
    return any(t.strip().startswith(("member:", "anon:")) for t in sb.split("、") if t.strip())


def _is_user_own_row(r: dict) -> bool:
    """换包无字保护要不要认这条裁定：取「本人＋内部写入者」（answerer.is_own_or_internal；GM3＋GM4 12-28）。关卡『两次认不出』只取本人，用 answerer.is_own。"""
    from ..answerer import is_protected
    return is_protected(r)


def load_human(book: str) -> dict[str, str] | None:
    """事件里的定字人裁 {裁时格号: 字}（不过绑定表：云端没有产物算不了绑定）。取不到（没装 cv、没有事件目录）返回 None。

    12-22：网站票（text_decision 里被会员确认的 ``cr:i:`` 行）的格键册段是三位（``001:88:6:6b``），旧事件是两位（``01:…``）；
    只读两位会漏掉 12-13 起确认的网站人裁（殿本 01 册 88:6:6b 務 就读不到）。两边都读，同格不同字取时间新的。"""
    try:
        from .._cv import human_chars
        h = human_chars(book, bind=False)
        alt = book.zfill(3) if book.isdigit() and len(book) < 3 else ""
        h3 = human_chars(alt, bind=False) if alt else {}
    except Exception:  # noqa: BLE001
        return None

    def strip(d: dict, b: str) -> dict[str, str]:
        return {k.split(":", 1)[1] if k.startswith(f"{b}:") else k: c for k, c in d.items() if c}
    out, new = strip(h, book), strip(h3, alt) if alt else {}
    clash = {a for a, c in new.items() if a in out and out[a] != c}
    if clash:
        ts = _latest_pin_ts(book, alt, clash)
        for a in clash:
            if ts.get((alt, a), "") >= ts.get((book, a), ""):
                out[a] = new[a]
    out.update({a: c for a, c in new.items() if a not in out})
    return out


def _latest_pin_ts(book: str, alt: str, cells: set[str]) -> dict[tuple[str, str], str]:
    """两种册段写法的人裁事件各格最新时间 {(册段, 格): ts}，只为 load_human 裁同格不同字用（读不到就空表，同格偏新写法）。"""
    out: dict[tuple[str, str], str] = {}
    try:
        from .._cv import EventLog, counts_as_pin, iter_events_readonly
        for e in iter_events_readonly(EventLog()):
            if e.kind != "confirm" or e.target.unit != "cell" or not counts_as_pin(e):
                continue
            seg, _, a = e.target.key.partition(":")
            if seg in (book, alt) and a in cells:
                k = (seg, a)
                if str(e.ts) > out.get(k, ""):
                    out[k] = str(e.ts)
    except Exception:  # noqa: BLE001
        return {}
    return out


def protected_cells(old_char: dict, human: dict[str, str] | None, edits: list[dict] | None, same=None) -> tuple[dict[str, str], list[tuple]]:
    """旧版里受保护的格 {旧格号: 字}：有效人裁（旧 book-text 该格正是人裁字，才算绑得上）与 char-edits 手改（取改后字）。
    返回 (受保护, 原先就对不上的 [(格, 来源, 人裁或手改字, 旧文本字)])；后者多是异体／归一（删/刪），只报不停。"""
    och = {a: x.get("c") for a, x in _chars(old_char)}
    eq = same or (lambda p, q: p == q)
    prot, pre = {}, []
    for a, c in (human or {}).items():
        if eq(och.get(a), c):
            prot[a] = c
        elif a in och:
            pre.append((a, "人裁", c, och.get(a)))
    for e in edits or []:
        a, c = e.get("anchor"), e.get("new")
        if not a or not c:
            continue
        if eq(och.get(a), c):
            prot[a] = c
        elif a in och:
            pre.append((a, "手改", c, och.get(a)))
    return prot, pre


def _text_skip_gone_pages(book: str, new_char: dict) -> set[int]:
    """本册 ``text_skip_pages`` 里、新 char 已没有的页（导出按配置跳过了，这几页整页离开文本）。"""
    from ..text_skip import page_of, skip_pages
    sp = set(skip_pages(book))
    if not sp:
        return set()
    return sp - {page_of(a) for a, _ in _chars(new_char)}


#: 换包「书文有字就不改」的书：书性质 ``swap.keep_text``（总管 12-22 定，先只康熙）→ 行为 swap.keep_text；册配置 ``swap_keep_text: true／false`` 可按册开关
def swap_keep_text(book: str, ws_id: str | None) -> bool:
    try:
        from ..text_skip import _effective
        v = (_effective(book) or {}).get("swap_keep_text")
        if isinstance(v, bool):
            return v
    except Exception:  # noqa: BLE001
        pass
    if not ws_id:
        return False
    try:
        from ..book_policy import behavior
        return bool(behavior(ws_id).get("swap.keep_text"))
    except (OSError, ValueError):
        return ws_id == "988mhdsvsz"            # 性质表读不到：保持改写前的行为（不是放宽，也不是收紧）


def _text_skip_off_new(book: str, prot_old: dict[str, str], new_char: dict) -> set[str]:
    """受保护旧格里，落在本册 ``text_skip_pages`` 上、且新 char 已没有那一页的格号。"""
    from ..text_skip import page_of
    gone = _text_skip_gone_pages(book, new_char)
    return {a for a in prot_old if page_of(a) in gone} if gone else set()


def drop_on_pages(punct: dict | None, entity: dict | None, old_char: dict, pages: set[int]) -> list[tuple]:
    """不出正文的页（``text_skip_pages``）整页离开文本：挂在这几页上的标点（句读、断段、标题…）与首或尾在这几页上的专名
    连带删掉（就地改 punct／entity）。按 u 认格（旧 char），没 u 的按格位 key。
    返回删掉的清单 [(层, 条目, 锚, 内容)]，给报告用；首尾都不在这几页、却整段跨过它们的专名不删，列为「跨页专名」交人看。"""
    from ..formats.layer_u import entity_cells, punct_cell, u_to_a
    from ..text_skip import page_of
    if not pages:
        return []
    u2a = u_to_a(old_char)
    out: list[tuple] = []
    if punct:
        keep = []
        for i, p in enumerate(punct.get("punctuations") or []):
            a = punct_cell(p, u2a) or p.get("anchor")
            if page_of(a) in pages:
                out.append(("punct", f"#{i}", a, f"{p.get('kind')}:{p.get('mark', '')}"))
            else:
                keep.append(p)
        punct["punctuations"] = keep
    if entity:
        keep = []
        lo, hi = min(pages), max(pages)
        for x in entity.get("entities") or []:
            s, e = entity_cells(x, u2a)
            ps, pe = page_of(s), page_of(e)
            if ps in pages or pe in pages:
                out.append(("entity", str(x.get("id")), f"{s}–{e}", str(x.get("text", ""))))
                continue
            if ps is not None and pe is not None and ps < lo and pe > hi:
                out.append(("entity-跨页专名", str(x.get("id")), f"{s}–{e}", str(x.get("text", ""))))
            keep.append(x)
        entity["entities"] = keep
    return out


_CELL_RE = re.compile(r"^(\d+):(\d+):(\d+)(\D*)$")


def _shifted_into(rows: list[dict], a: str, c: str) -> str | None:
    """受保护的旧格 a（人裁字 c）被对照表判「删」时：同页同列、行号相邻（±1）的旧格 b 若经「改号」落到新格 n，
    且新字正是 c，则认为重切只把这个字的框挪到了 b 的位置（SJ 史記 30:2:7:10「十」：旧框是被截断的碎框，
    新包里 2:7:10 才是完整的「十」，旧 2:7:11 的框＝新 2:7:10），返回 n；认不出返回 None。只认唯一候选。"""
    m = _CELL_RE.match(a)
    if not m:
        return None
    pg, col, row = m[1], m[2], int(m[3])
    hits = []
    for r in rows:
        if not (r["old"] and r["new"]) or r.get("kind") != "改号":
            continue
        mb = _CELL_RE.match(r["old"])
        if mb and mb[1] == pg and mb[2] == col and abs(int(mb[3]) - row) == 1 and r.get("nc") == c:
            hits.append(r["new"])
    return hits[0] if len(hits) == 1 else None


def _readded_same_char(rows: list[dict], a: str, c: str) -> str | None:
    """旧格 a（人裁字 c）被判「删」、也没有相邻改号接住时：同页「新增」格里字同为 c、行号同（列变）或同列相邻行的唯一一个＝重切把这个字
    挪到了别的列／前移一位（全唐文 036:142:3:15a「說」→142:5:15，身份账已记 into）。只认唯一候选。"""
    m = _CELL_RE.match(a)
    if not m:
        return None
    hits = []
    for r in rows:
        if r.get("kind") != "新增" or not r.get("new") or r.get("nc") != c:
            continue
        mb = _CELL_RE.match(r["new"])
        if mb and mb[1] == m[1] and ((int(mb[3]) == int(m[3])) or (mb[2] == m[2] and abs(int(mb[3]) - int(m[3])) == 1)):
            hits.append(r["new"])       # 同页：同行换了列，或同列相邻行（新包在列首多切一格、整列前移一位：汉书 16 页 2「唐」2:4:2→新增 2:4:1）
    return hits[0] if len(hits) == 1 else None


from ..real_char import PLACEHOLDERS as _PH
_NOT_TEXT = set(_PH)        # 占位集中在 real_char（私用区造字是真字，不在其中）


def drop_punct_on_emptied_pages(punct: dict | None, new_char: dict, old_char: dict | None = None) -> list[tuple]:
    """新包这一页已经没有任何格（旧包把空白页／噪点页切出一堆杂格，新包切成空页）：旧杂格上挂的标点随格作废。
    只删锚点所在页在新 char 里存在、但一格也没有、且锚点格不存在的条目；返回 [(条目号, 锚点, 校验字)]。就地改。"""
    if not punct or not punct.get("punctuations"):
        return []
    empty = {str(pg.get("page")) for pg in new_char.get("pages", []) if not any(c.get("cells") for c in pg.get("columns", []))}
    if not empty:
        return []
    slots = _slots_any(new_char)
    out, keep = [], []
    for i, p in enumerate(punct["punctuations"]):
        a = p.get("anchor") or ""
        m = _CELL_RE.match(a)
        if m and m[1] in empty and a not in slots:
            out.append((i, a, p.get("pre_char")))
        else:
            keep.append(p)
    if out:
        punct["punctuations"] = keep
    return out


def refresh_entity_placeholders(entity: dict | None, new_char: dict) -> list[tuple]:
    """专名文字里有占位符 □／〓（旧包没识出字）、新包同一段格上有了真字：文字刷成新字（非占位位置必须逐位相同才动）。
    汉书 25 #735 「宜□□苑」→「宜春芥苑」。part 同步按段长切。就地改，返回 [(id, 旧, 新)]。"""
    if not entity or not entity.get("entities"):
        return []
    order = [(a, x.get("c")) for a, x in _chars(new_char)]
    pos = {a: i for i, (a, _c) in enumerate(order)}
    out = []
    for e in entity["entities"]:
        anc = e.get("anchor") or {}
        s_, t_, txt = anc.get("start"), anc.get("end"), e.get("text")
        if s_ not in pos or t_ not in pos or not isinstance(txt, str) or not any(ch in "□〓▣" for ch in txt):
            continue
        seg = order[pos[s_]:pos[t_] + 1]
        if len(seg) != len(txt):
            continue
        nt = "".join(c for _a, c in seg)
        if any(w not in "□〓▣" and w != c for w, (_a, c) in zip(txt, seg)) or nt == txt or any(c is None for _a, c in seg):
            continue
        ts = (e.get("target") or {}).get("targets")
        if isinstance(ts, list) and ts and all(isinstance(x, dict) and isinstance(x.get("part"), str) for x in ts) \
                and "".join(x["part"] for x in ts) == txt:
            k = 0
            for x in ts:
                x["part"], k = nt[k:k + len(x["part"])], k + len(x["part"])
        e["text"] = nt
        out.append((e.get("id"), txt, nt))
    return out


def follow_u_punct(punct: dict | None, new_char: dict) -> list[tuple]:
    """兜底：标点自带的 u 在新 char 里是另一个格号（同页）时，锚点按 u 跟过去（remap_anchors --by-u 同口径）。
    劈开的 NNa／NNb 合回、框挪位、格号换了的都归这一类（汉书 21 #800：15:1:18a→15:1:17，殿本 94 #65：3:8:1→3:8:-1）。
    只在「锚点现字≠校验字」时动；u 对应的格字不符或不唯一的不动（仍交 bump 拦）。返回 [(条目号, 旧锚, 新锚, 校验字)]。就地改。"""
    if not punct:
        return []
    slots = _slots_any(new_char)
    from ..formats.layer_u import a_to_u
    u2a, a2u_map = {}, a_to_u(new_char)
    for a, u in a2u_map.items():
        u2a.setdefault(u, []).append(a)
    out = []
    for i, p in enumerate(punct.get("punctuations") or []):
        a, pc, u = p.get("anchor"), p.get("pre_char"), p.get("u")
        if not a or not pc or u is None or slots.get(a) == pc:
            continue
        if (u not in u2a or a in u2a.get(u, [])) and pc in ("□", "〓", "▣") and slots.get(a) and slots[a] not in ("□", "〓", "▣"):
            # 旧校验字是占位符、旧格（u）已删、同一格号上新包有了真字（汉书 23/25 页 2 首列「□□□」→「欽定四庫全書」）：标点留在原格号，校验字刷成新字
            p["pre_char"] = slots[a]
            p["u"] = a2u_map.get(a, p.get("u"))
            out.append((i, a, a, slots[a]))
            continue
        cand = [x for x in u2a.get(u, []) if slots.get(x) == pc]
        if not cand:      # u 的格还在、同页，只是新包把这格的字重读成了别的字：标点跟 u（以 u 为准），校验字刷成新字（交书线看图）
            cand = [x for x in u2a.get(u, []) if x.split(":")[0] == a.split(":")[0] and slots.get(x)]
        if len(cand) == 1 and cand[0] != a:
            p["anchor"], p["pre_char"] = cand[0], slots[cand[0]]
            out.append((i, a, cand[0], slots[cand[0]]))
            continue
        if u not in u2a and pc not in ("□", "〓", "▣") and not cand:
            # u 整个没了（新包整列字序平移一格，字还在邻格；后汉书 17 #5938 125:7:3a 爾→2a）：同页同列、行差≤1 且字＝校验字、唯一 → 挂过去
            m = re.match(r"(-?\d+):(-?\d+):(-?\d+)", a)
            if m:
                near = []
                for x, ch in slots.items():
                    mx = re.match(r"(-?\d+):(-?\d+):(-?\d+)", x)
                    if ch == pc and mx and mx.group(1) == m.group(1) and mx.group(2) == m.group(2) \
                            and abs(int(mx.group(3)) - int(m.group(3))) <= 1:
                        near.append(x)
                if len(near) == 1 and near[0] != a:
                    p["anchor"] = near[0]
                    p["u"] = a2u_map.get(near[0], p.get("u"))
                    out.append((i, a, near[0], pc))
    return out


LEFT_SOLO_WHY = "jiazhu_left_solo"   # 身份账 lineage 里 {u, gone:true, why} 的原因码：左行单行小注列退役的假 a（cv 方案 A，12-22）


def emptied_columns(old_char: dict | None, new_char: dict) -> list[str]:
    """旧文本某页某列有 ≥3 个真字（共 ≥5 格），新包这页还在、这列整列没了：多半是版式声明把正文题名列当版心（后汉书 04 p48、06 p172，汉书 27/32/35）。
    返回 ["页:列（旧 N 格含 M 字）"]。新包没有这一页的不算（页缺失另有门）。"""
    if not old_char:
        return []
    def cols(c):
        d = {}
        for pg in c.get("pages", []):
            for col in pg.get("columns", []):
                cs = col.get("cells", [])
                if cs:
                    m = re.match(r"(-?\d+):(-?\d+):", cs[0]["a"])
                    if m:
                        d[(int(m.group(1)), int(m.group(2)))] = [x.get("c") for x in cs]
        return d
    o, n = cols(old_char), cols(new_char)
    pages_new = {pg for pg, _ in n}
    out = []
    for (pg, cn), cs in sorted(o.items()):
        real = [c for c in cs if c and c not in ("□", "〓", "▣")]
        if pg in pages_new and (pg, cn) not in n and len(cs) >= 5 and len(real) >= 3:
            # 整页列号差一列（按页对齐后书文第 7 列＝包第 6 列，后汉书 28:115）：这列的字在同页别的新列里整串还在，不算切没
            _s = "".join(real)
            if any(difflib.SequenceMatcher(None, _s, "".join(c for c in ncs if c and c not in ("□", "〓", "▣")), autojunk=False).ratio() >= 0.8
                   for (npg, _nc), ncs in n.items() if npg == pg):
                continue
            out.append(f"{pg}:{cn}（旧 {len(cs)} 格含 {len(real)} 字）")
    return out


def load_keep_list(old_char: dict, path: str | None = None, with_human: bool = False):
    """保留清单（KX 12-22 康熙两册：只靠 AI 看图确认的夹注半格／第二证据没核过的叠圈，先保站上现字、挂待审，不签不改）。
    ``GUJI_SWAP_KEEP_LIST`` 指向 TSV：每行 ``u<TAB>新格键<TAB>理由[<TAB>keep_human]``（新格键可空，只作核对用，认格靠 u；``#`` 开头和表头行跳过）。
    第 4 列写 ``keep_human`` 的格：即使有人裁／读者票，也保站上现字（人裁记录不动；换包时逐格打印）；没标的格遇人裁／读者票照人裁落。
    返回 ({旧格号: 理由}, {u})。保留的格不进 ai_hold（不算依据、不进「有依据字变字」签认表）；人裁、读者票照旧最高，不受清单影响。"""
    path = path or os.environ.get("GUJI_SWAP_KEEP_LIST", "").strip()
    if not path:
        return ({}, set(), set()) if with_human else ({}, set())
    from ..keep_list import parse_keep_list      # 唯一解析函数（action／依据列在那里；这里只用 u、理由、keep_human，行为同前）
    by_u = {x.get("u"): a for a, x in _chars(old_char) if x.get("u") is not None}
    out: dict[str, str] = {}
    us: set[int] = set()
    kh: set[str] = set()
    for r in parse_keep_list(path)[0]:
        if r.action in ("put_char", "drop_new", "new_blank"):
            continue                 # 落指定字／不加新增格的行不是「保留」，见 keep_actions／drop_new_cells
        us.add(r.u)
        if r.u in by_u:
            out[by_u[r.u]] = r.reason or "保留清单"
            if r.keep_human:
                kh.add(by_u[r.u])
    return (out, us, kh) if with_human else (out, us)


def keep_actions(old_char: dict, path: str | None = None) -> tuple[dict[str, tuple[str, str, bool]], dict[str, str]]:
    """保留清单第 5、6 列的执行表（GM4 land_gate 规格）：返回 ({旧格号: (字, 依据, keep_human)}, {旧格号: 理由})。
    ``put_char:<字>``＋依据（事件／点选）＝换包后这格落这个字（当作有依据的字变字进签认表；人裁字优先，除非该行 keep_human）；
    ``to_pending``＝保站上现字（□ 留 □，不填也不清空有字格），换包记录里单列，待审单由书线／收单线挂。"""
    path = path or os.environ.get("GUJI_SWAP_KEEP_LIST", "").strip()
    if not path:
        return {}, {}
    from ..keep_list import parse_keep_list
    by_u = {x.get("u"): a for a, x in _chars(old_char) if x.get("u") is not None}
    put: dict[str, tuple[str, str, bool]] = {}
    pend: dict[str, str] = {}
    for r in parse_keep_list(path)[0]:
        a = by_u.get(r.u)
        if a is None:
            continue
        if r.action == "put_char":
            put[a] = (r.char, r.evidence, r.keep_human)
        elif r.action == "to_pending":
            pend[a] = r.reason or "to_pending"
    return put, pend


def _och_get(old_char: dict, addr: str):
    for a, x in _chars(old_char):
        if a == addr:
            return x.get("c")
    return None


def pending_empty_note(pending) -> str | None:
    """本册读到的待审条目是 0 条：真没有、还是本机没拉条目文件分不出来；0 条时「待审保持现字」和「待审首选字」两步都等于没做（GM2 12-25：同一册本机 0 条干跑 □→字 187、WYG 全取数据 194，差的 7 格就是待审首选字）。"""
    if isinstance(pending, dict) and pending:
        return None
    return "⚠本册读到的待审条目 0 条：没拉条目文件（db pull）时「待审保持现字」「待审首选字」都没做，□→字等数会和有条目的机器不同；请对过中心库待审数"


def pending_empty_problem() -> str | None:
    """读到 0 条待审条目＝没拉条目文件或册里真没有：缺省拦下（GM2 12-26，三国志01:33 干跑没拉文件 □→字 3、实推填了 11 格待审首选字）。
    真没有待审条目的册，--waive swap_pending_empty_ok=理由（理由必填）放行；没拉文件就先 db pull --only feedback/lists/pending/<ws>/<册>.items.jsonl。"""
    if _waive.reason("swap_pending_empty_ok"):
        return None
    return ("本册读到的待审条目 0 条：没拉条目文件（db pull --only feedback/lists/pending/<ws>/<册>.items.jsonl）时「待审保持现字」「待审首选字」都没做，"
            "干跑数会比实推少；拉了再跑，确认这册真没有待审条目的，--waive swap_pending_empty_ok=理由 放行")


def unread_ok() -> str:
    """换包闸「读不到就不放」的统一放行口：env --waive swap_gate_unread_ok=理由（理由必填）。设了才允许闸读不到时只记一行继续；缺省读不到就拦（GM2 12-25，CV4 指出 pair_clf 闸出错静默失效）。"""
    return _waive.reason("swap_gate_unread_ok")


def pack_label_of(ws, chapter: str) -> str:
    """本册包目录 ``.pack.json`` 的标签（读不到给空串）。"""
    d = pack_dir_of(ws, chapter) if ws else None
    if d is None:
        return ""
    try:
        return str(json.loads((Path(d) / ".pack.json").read_text(encoding="utf-8")).get("label") or "")
    except (OSError, ValueError):
        return ""


def note_land(ws, book: str, chapter: str, *, merge: bool, source: str | None = None, commit: str | None = None) -> None:
    """书文落成后在看板记 ``bt.land``（CV0 12-29，scada ILK-13 用）：整包换 kind=swap，按格补丁 kind=patch。永不抛。"""
    try:
        lab = pack_label_of(ws, chapter)
        if not lab:
            print(f"  （看板没记落盘来源包：{book} 本机包目录没有标签）", file=sys.stderr)
            return
        from ..online_lists import record_land
        record_land(book, lab, kind="swap" if merge else "patch", ws=str(ws) if ws else None, source=source, commit=commit)
    except Exception as e:  # noqa: BLE001
        print(f"  （看板没记落盘来源包：{type(e).__name__}: {e}）", file=sys.stderr)


def pack_dir_of(ws, chapter: str) -> Path | None:
    """本册新包产物目录（含 char_decide）。先看 GUJI_PRODUCTS_DIR（land_text._products 同口径），再看 <ws>/products；都没有给 None。
    以前只看 <ws>/products，设了 GUJI_PRODUCTS_DIR 的机器上 pair_clf／排除名单两道闸都会静默跳过。"""
    roots = []
    env = os.environ.get("GUJI_PRODUCTS_DIR")
    if env:
        roots.append(Path(env).expanduser())
    roots.append(Path(ws) / "products")
    for root in roots:
        for c in dict.fromkeys([chapter, chapter.lstrip("0"), chapter.zfill(2)]):
            from ..products_io import decide_pages
            if decide_pages(root / c):          # 新旧目录名都认
                return root / c
    return None


def hold_all_pack_fills(new_char: dict, rows: list[dict], old_char: dict, prot_new: dict | None) -> list[tuple[str, str | None, str]]:
    """闸读不到包信号时的兜底：没法分辨哪些包字是异体分类器放行的，一律按未验收——凡新字与旧书文字不同、没有人裁手改（``prot_new``）的格，
    改回旧书文字（旧格是 □／没有就留 □）。就地改 new_char，返回 [(新格号, 旧书文字, 被挡的包字)]。"""
    n2o = {r["new"]: r["old"] for r in rows if r.get("new") and r.get("old")}
    out: list[tuple[str, str | None, str]] = []
    for a, x in _chars(new_char):
        if a in (prot_new or {}):
            continue
        c = x.get("c")
        if not c or c in PLACEHOLDER_SET:
            continue
        old_c = _och_get(old_char, n2o[a]) if a in n2o else None
        if old_c == c:
            continue
        x["c"] = old_c if (old_c and old_c not in PLACEHOLDER_SET) else BLANK
        if x["c"] == BLANK:
            x.pop("guess_c", None)
        out.append((a, old_c, c))
    return out


def hold_unaccepted_pair_clf(new_char: dict, rows: list[dict], old_char: dict, prot_new: dict | None, signals: dict[str, dict]) -> list[tuple[str, str | None, str]]:
    """异体分类器（pair_clf）放行、用户未验收的格不落书文（CV4 12-24 pair_clf，协调者 22:33Z）：它放行的包字若已被合并写进 ``new_char``，
    改回旧书文字（旧格是 □／没有就留 □）；该格有人裁／手改（``prot_new``）不动。``signals``＝``machine_audit.pack_signals`` 的结果
    （``pair_clf``＝True 是未验收，没给书 id 时一律按未验收）。**就地改 new_char**，返回 [(新格号, 旧书文字, 被挡的包字)]。"""
    n2o = {r["new"]: r["old"] for r in rows if r.get("new") and r.get("old")}
    out: list[tuple[str, str | None, str]] = []
    for a, x in _chars(new_char):
        sg = signals.get(a) or signals.get(re.sub(r"^\d+:", "", a, count=1) if a.count(":") >= 3 else a)
        if not (sg and sg.get("pair_clf")) or a in (prot_new or {}):
            continue
        c = x.get("c")
        if not c or c in PLACEHOLDER_SET or c != sg.get("char"):
            continue
        old_c = _och_get(old_char, n2o[a]) if a in n2o else None
        if old_c == c:
            continue
        x["c"] = old_c if (old_c and old_c not in PLACEHOLDER_SET) else BLANK
        if x["c"] == BLANK:
            x.pop("guess_c", None)
        out.append((a, old_c, c))
    return out


def delete_allow() -> dict[str, str]:
    """单格放行删有字格：env --waive swap_delete_ok="18:8:23a=KX 看图确认…;格=依据"。依据必填；只放行点名的格，不等于整体放开删字。"""
    out: dict[str, str] = {}
    for part in _waive.reason("swap_delete_ok").split(";"):
        cell, _, why = part.partition("=")
        if cell.strip() and why.strip():
            out[cell.strip()] = why.strip()
    return out


def _drop_allowed(items: list[str], allow: dict[str, str]) -> list[str]:
    return [t for t in items if not any(t.startswith(c) for c in allow)]


_WINDOW_MOVE_AUTO = False   # 窗口内新出现同字的一对一挪位，抽样看图真丢为 0 前不自动放（GM2 12-28）


def orphan_cells(rows: list[dict], exempt_us: set[int] | None = None, new_char: dict | None = None,
                 moved: list[str] | None = None) -> list[str]:
    """孤儿格清单（总管 12-22，汉书01线通则 4）：换包要删、而书文是真字的格（含单画字「一」、邻格有同字的、被并的），一格不删，全部列出。
    只有书文为 □／占位的格才允许删。左行单行小注假 a（账 why=jiazhu_left_solo）退役不算。"""
    out = []
    # 页级核对（GM4 12-28 复核）：同字在新页的个数少于旧页就不自动认；认走的新格记进 used，一个新格只抵一个旧格（两个同字旧格并进同一新格，第二个停）
    _oc_n: dict[tuple[str, str], int] = {}
    _nc_n: dict[tuple[str, str], int] = {}
    _ostr: dict[str, list[tuple[int, int, str]]] = {}
    _nstr: dict[str, list[tuple[int, int, str]]] = {}
    for r in rows:
        mo_ = _CELL_RE.match(r.get("old") or "")
        mn_ = _CELL_RE.match(r.get("new") or "")
        if mo_ and r.get("oc"):
            _oc_n[(mo_[1], r["oc"])] = _oc_n.get((mo_[1], r["oc"]), 0) + 1
            _ostr.setdefault(mo_[1], []).append((int(mo_[2]), int(mo_[3]), r["oc"]))
        if mn_ and r.get("nc"):
            _nc_n[(mn_[1], r["nc"])] = _nc_n.get((mn_[1], r["nc"]), 0) + 1
            _nstr.setdefault(mn_[1], []).append((int(mn_[2]), int(mn_[3]), r["nc"]))
    used: set[tuple[str, int, int]] = set()

    def _page_same(pg: str) -> bool:
        return "".join(t[2] for t in sorted(_ostr.get(pg, []))) == "".join(t[2] for t in sorted(_nstr.get(pg, [])))
    pages = {m[1] for a, _x in _chars(new_char) if (m := _CELL_RE.match(a))} if new_char is not None else None
    # 一对一认挪位（GM2 12-28，协调者令）：同页、列差≤1、行差≤3（同 lost_chars 的窗口）里，新格上「新出现的这个字」（新增格，或旧格是别的字、新格改成它）
    # 一个新格只抵一个被删旧格；个数不够就停。常用字（之、一、人）附近总有同字，不能只看「附近出现过」。
    avail: dict[tuple[str, str], list[tuple[int, int]]] = {}
    for r in rows:
        nm = _CELL_RE.match(r.get("new") or "")
        if nm and r.get("nc") and (r.get("kind") == "新增" or (r.get("oc") != r.get("nc"))):
            avail.setdefault((nm[1], r["nc"]), []).append((int(nm[2]), int(nm[3])))
    for r in rows:
        if r.get("kind") != "删" or not r.get("old"):
            continue
        mo = _CELL_RE.match(r["old"])
        if exempt_us and mo and mo[4] == "a" and r.get("u") in exempt_us:
            continue
        if pages is not None and mo and mo[1] not in pages:
            continue          # 新包没有这一页＝整页不换，不删
        oc = r.get("oc")
        if oc and not all(ch in _NOT_TEXT for ch in oc):
            _cnt_ok = bool(mo) and _nc_n.get((mo[1], oc), 0) >= _oc_n.get((mo[1], oc), 0)
            _tgt_row = next((x for x in rows if x.get("new") == _new_addr(r, new_char) and x.get("kind") in ("同格", "改号")), None) if new_char is not None and mo else None
            if _tgt_row is not None and _tgt_row.get("oc") == oc:
                _cnt_ok = False      # 并入的新格本来就是同字旧格（a/b 两半同字并成一格）：丢了一个，不认挪位（全唐文 070 147:9:9b）
            if new_char is not None and mo and _cnt_ok and _moved_into(r, mo, new_char):
                _ta = _CELL_RE.match(_new_addr(r, new_char))
                _tk = (_ta[1], int(_ta[2]), int(_ta[3])) if _ta else None
                if _tk is None or _tk not in used:
                    if _tk is not None:
                        used.add(_tk)
                    if moved is not None:
                        moved.append(f"{r['old']}「{oc}」→{_new_addr(r, new_char)}")
                    continue
            if mo and _cnt_ok and len(oc) == 1 and (lst := avail.get((mo[1], oc))) and (_WINDOW_MOVE_AUTO or _page_same(mo[1])):
                # 窗口内新出现同字的一对一认挪位：整页字序列前后完全相同才自动认；其余抽样看图真丢为 0 前不放（GM4／协调者 12-28）
                hit = next((c for c in lst if abs(c[0] - int(mo[2])) <= 1 and abs(c[1] - int(mo[3])) <= 3
                            and (mo[1], c[0], c[1]) not in used), None)
                if hit is not None:
                    used.add((mo[1], hit[0], hit[1]))
                    lst.remove(hit)
                    if moved is not None:
                        moved.append(f"{r['old']}「{oc}」→{mo[1]}:{hit[0]}:{hit[1]}（一对一）")
                    continue
            out.append(f"{r['old']}「{oc}」")
    return out


_U_ADDR_CACHE: dict = {}


def _u_addr_index(new_char: dict) -> dict:
    """u → 首个格号（与逐格线性扫描同序同结果）。按 (id, 页数, 列格总数) 缓存：orphan_cells 对每个删行都调 _new_addr，
    原来每次整册重扫 2.8 万格，汉书 22 册 128 页 push 一次要 >15 分钟（容器每 ~19 分钟重启，推不完）。"""
    sig = (id(new_char), len(new_char["pages"]), sum(len(col["cells"]) for pg in new_char["pages"] for col in pg["columns"]))
    if _U_ADDR_CACHE.get("sig") != sig:
        idx: dict = {}
        for a, x in _chars(new_char):
            idx.setdefault(x.get("u"), a)
        _U_ADDR_CACHE["sig"], _U_ADDR_CACHE["idx"] = sig, idx
    return _U_ADDR_CACHE["idx"]


def _new_addr(r: dict, new_char: dict) -> str:
    m = _MERGE_NOTE_RE.search(r.get("note") or "")
    if m:
        a = _u_addr_index(new_char).get(int(m[1]))
        if a is not None:
            return a
    return "?"


def _moved_into(r: dict, mo, new_char: dict) -> bool:
    """挪位（GM2 12-28）：旧格账上并入某新 u，该新格与旧格同页、同列或邻列（|列差|≤1）、字相同＝字没丢只换了号，自动认、只进报告。
    对不上（并入格字不同／不在邻列／没记并入）的不认，照旧进孤儿格清单。"""
    m = _MERGE_NOTE_RE.search(r.get("note") or "")
    if not m:
        return False
    tu = int(m[1])
    for a, x in _chars(new_char):
        if x.get("u") == tu:
            mn = _CELL_RE.match(a)
            return bool(mn and mn[1] == mo[1] and abs(int(mn[2]) - int(mo[2])) <= 1 and x.get("c") == r.get("oc"))
    return False


def char_to_blank(rows: list[dict], old_char: dict, new_char: dict, prot_new: dict[str, str] | None = None) -> list[str]:
    """有字变空（GM2 12-23，归类表 C1）：换包没删这格（同格／改号），但旧书文是真字、新包读成 □／〓／▣／空——字就这样丢了，
    swap_change_gate 只数「真字→别的真字」，这类一格都不进数（脉经 2/4 册 13 格被改成 □，没有任何检查看见）。
    逐格列出「旧格→新格「字」→□」；人裁／手改保护的格（prot_new）不算（人裁格被改另有 human_ledger 拦）。
    放行同孤儿格：``--waive swap_delete_ok="格号=依据"``（旧格号开头匹配）。"""
    och = {a: x.get("c") for a, x in _chars(old_char)}
    nch = {a: x.get("c") for a, x in _chars(new_char)}
    prot = set(prot_new or ())
    out = []
    for r in rows:
        if not (r.get("old") and r.get("new")) or r["new"] in prot:
            continue
        o, n = och.get(r["old"]), nch.get(r["new"])
        if o in (None, "") or o in _NOT_TEXT:
            continue
        if n not in (None, "") and n not in _NOT_TEXT:
            continue
        out.append(f"{r['old']}「{o}」→{r['new']}「{n or ''}」")
    return out


def orphan_blank_label(t: str, user_nonchar) -> str:
    """有字变空清单项的说明；旧格是用户本人判「无字」的加标，不自动豁免（总管 12-28）。"""
    return f"{t}（有字变空{'；用户本人判无字' if t.split('「')[0] in (user_nonchar or ()) else ''}，进孤儿格清单）"


def merge_allow() -> dict[str, str]:
    """并格放行：env --waive swap_merge_ok="57:1:15b=原图一字「知」（矢＋口）;格=图证"。图证必填；只放行点名的被并格。
    --waive swap_delete_ok 里点名的也算（沿用旧写法）。写法同 ``delete_allow``。"""
    out: dict[str, str] = {}
    for part in _waive.reason("swap_merge_ok").split(";"):
        cell, _, why = part.partition("=")
        if cell.strip() and why.strip():
            out[cell.strip()] = why.strip()
    return out


_MERGE_NOTE_RE = re.compile(r"并入 u(\d+)")


def merge_cells(rows: list[dict], new_char: dict) -> list[dict]:
    """并格清单（GM2 12-24，脉经 4 册 57:1:15b 矢＋目→知、67:7:19 令＋卄→苓；全上古文 001 也有 24 处）：旧格被「删」、账里记了
    并入（``into``）新包里的另一格＝两半格并成一个字。每项 {cell, old_c, target, target_u, target_c, halves, status}（对照表 nc＝新包字）：
    status ``merged``＝并后保留格的现字不是任何一半（已是并出来的整字，列出并要图证）；
    ``half``＝保留格现字还是某一半（或空）＝只删不改，书文会留着半边字，照拦（DELETE_OK／MERGE_OK 也不放）。
    ``new_char`` 是合并后（merge_chars 之后）的字。"""
    by_u = {x.get("u"): (a, x) for a, x in _chars(new_char)}
    tgt_rows = {r["new"]: r for r in rows if r.get("new") and r.get("kind") in ("同格", "改号")}
    out = []
    for r in rows:
        if r.get("kind") != "删" or not r.get("old") or not r.get("oc") or all(ch in _NOT_TEXT for ch in r["oc"]):
            continue
        m = _MERGE_NOTE_RE.search(r.get("note") or "")
        if not m:
            continue
        tu = int(m[1])
        if tu not in by_u:
            continue
        ta, tx = by_u[tu]
        tc = tx.get("c", "")
        trow = tgt_rows.get(ta) or {}
        halves = {r["oc"], trow.get("oc", "")} - {""}
        pack_c = trow.get("nc", "")
        # 半边字＝保留格现字不是新包的整字，还停在某一半（或空）：书文有真字保书文时会这样；现字＝包字（含包字本来就是保留格旧字、
        # 被删的只是碎片，如脉经 5 的 46:1:3 謂并回 46:1:2 者）、或是人裁字，都不算半边
        bad = (not tc) or tc in _NOT_TEXT or (tc != pack_c and tc in halves)
        out.append(dict(cell=r["old"], old_c=r["oc"], target=ta, target_u=tu, target_c=tc, halves=sorted(halves),
                        status="half" if bad else "merged"))
    return out


def half_pairs(rows: list[dict], new_char: dict) -> list[dict]:
    """「两半并一字」（GM2 12-26，汉书 18:2「土＋心→志、亡＋吕→言」）：旧书文把一个字切成两格（上半「土」＋下半「心」），
    新包是一格整字「志」。换页删掉有字的「心」，邻格「土」又按「书文有实字不改」保了旧字，书文就只剩半边字。
    判据：旧格被「删」且有真字；同页同列相邻（格序差 1、同 a／b 半格）的旧格被「同格／改号」到新格，而新格书文现字（new_char，合并后）
    与新包字都是真字且不同。→ [{cell, old_c, neighbor, target, target_c, pack_c}]；由书线按整理本／参校本定整字，和换页同批写
    （--waive swap_half_ok="删的格=整字;…" 点名放行＝已定整字或确认不是半边）。已并入账（into）的由 ``merge_cells`` 管，这里不重复列。"""
    live = {a: x.get("c", "") for a, x in _chars(new_char)}
    by_old = {r["old"]: r for r in rows if r.get("old") and r.get("kind") in ("同格", "改号") and r.get("new")}
    out = []
    for r in rows:
        if r.get("kind") != "删" or not r.get("old") or not r.get("oc") or all(ch in _NOT_TEXT for ch in r["oc"]):
            continue
        if _MERGE_NOTE_RE.search(r.get("note") or ""):
            continue
        m = _CELL_RE.match(r["old"])
        if not m:
            continue
        pg, col, n, suf = m[1], m[2], int(m[3]), m[4]
        for dn in (-1, 1):
            nb = f"{pg}:{col}:{n + dn}{suf}"
            nr = by_old.get(nb)
            if not nr:
                continue
            tc, pc = live.get(nr["new"], ""), nr.get("nc", "")
            if tc and pc and tc not in _NOT_TEXT and pc not in _NOT_TEXT and tc != pc:
                out.append(dict(cell=r["old"], old_c=r["oc"], neighbor=nb, target=nr["new"], target_c=tc, pack_c=pc))
    return out


def blank_ok_list(ws_ids=None, vol=None) -> dict[int, str]:
    """--waive swap_blank_ok="ws或书id:册:u=依据;…"：按 书＋册＋u 点名放行「真字→□」，依据必填（读法唯一一份在 ``blank_ok.allowed``，
    换包、导出、排除失效名单共用；只写 u 的旧写法拒绝）。没给 ws_ids／vol＝读不出归属，一律不放行（条件见 ``merge_chars`` 的 blank_ok）。"""
    if not ws_ids or vol is None:
        return {}
    from ..blank_ok import allowed
    return allowed(ws_ids, vol)


def half_allow() -> dict[str, str]:
    """--waive swap_half_ok="2:5:4=书线定整字志，已用 FIX_LIST 改;…"：点名删的格，依据必填。写法同 ``merge_allow``。"""
    out: dict[str, str] = {}
    for part in _waive.reason("swap_half_ok").split(";"):
        cell, _, why = part.partition("=")
        if cell.strip() and why.strip():
            out[cell.strip()] = why.strip()
    return out


def lost_chars(rows: list[dict], new_char: dict, *, split: bool = False, exempt_us: set[int] | None = None,
               ref_chars: dict[str, str] | None = None, col_ref_len: dict[str, dict] | None = None):
    """换包删格里的正文字：旧格被「删」、旧字是真字，且这个字在新包同页相邻格（列差≤1、行差≤3）里找不到（合并格、
    挪位的字都会在邻格里找到）。找不到＝新包少切，这个字会从文本里丢掉（12-21 全唐文／殿本 43 格）。宁可误拦：
    拦下的册记进清单、旧文本不动。``--waive swap_allow_char_delete=1`` 放行。

    分档（12-21 用户线协调者定，旧包噪点格被去掉很常见，全拦推不动）：零星几格（同列＜3、同页＜4）放行，记进清单交书线看图；
    同一列≥3 格、或同一页≥4 格没了（像全唐文 040 第 93 页整列丢）才拦。``split=True`` 返回 (拦下的, 放行的) 两个列表，
    缺省只返回拦下的。人裁格被删由 human_ledger 另拦。
    ``exempt_us``：身份账里 why=jiazhu_left_solo 的退役 u（左行单行小注列的假 a，``uid.ledger.Ledger.retired_why``）；
    对照表「删」行带 u 且旧格是 a 半格的，不是丢正文，不计入列／页档。"""
    cur = {}
    for a, x in _chars(new_char):
        m = _CELL_RE.match(a)
        if m:
            cur.setdefault(m[1], []).append((int(m[2]), int(m[3]), x.get("c")))
    out, cols, pages = [], collections.Counter(), collections.Counter()
    for r in rows:
        if r.get("kind") != "删" or not r.get("old"):
            continue
        mo = _CELL_RE.match(r["old"])
        if exempt_us and mo and mo[4] == "a" and r.get("u") in exempt_us:
            continue      # 左行单行列退役的假 a（账 why=jiazhu_left_solo）：不是丢字，不计入列／页档（方案 A，GM4 12-22）
        oc = r.get("oc")
        if not oc or all(ch in _NOT_TEXT for ch in oc):
            continue
        m = _CELL_RE.match(r["old"])
        if not m:
            continue
        if m[1] not in cur:        # 新包没有这一页：整页不换（旧文本留着，换包按页跳过），不算删字
            continue
        col, row = int(m[2]), int(m[3])
        near = [c for cc, rr, c in cur.get(m[1], []) if abs(cc - col) <= 1 and abs(rr - row) <= 3]
        if oc not in near:
            out.append((m[1], m[2], f"{r['old']}「{oc}」"))
            cols[(m[1], m[2])] += 1
            pages[m[1]] += 1
    # 整页净少 ≥3 格才算真丢：旧列整列被重读成另一行字（汉书 01 页 37 第 8 列「曰敘飼岡考曰奴祖」→「前漢書敘例考證」）格数持平，不拦
    old_n, new_n = collections.Counter(), collections.Counter()
    for r in rows:
        if r.get("old"):
            mo = _CELL_RE.match(r["old"])
            if mo:
                old_n[mo[1]] += 1
    for a, _x in _chars(new_char):
        mn = _CELL_RE.match(a)
        if mn:
            new_n[mn[1]] += 1
    def _is_hard(pg, cl):
        if cols[(pg, cl)] >= 8:      # 一列里一口气没了 8 格以上：整列丢（全唐文 040 第 93 页 21 格），不看页净数（新包可能多出别的列）
            return True
        return (cols[(pg, cl)] >= 3 or pages[pg] >= 4) and old_n[pg] - new_n[pg] >= 3
    # 12-22 后汉书「各一等」→「各等等」：单画字（一、二…）的格被删、同位新增一格复制邻字——零星一两格不够列／页档，
    # 却是新包把整个格位重切错的特征（删一格＋同位新增与邻格同字的格）：不看档，一律算硬拦（修好前宁可误拦）
    added = {}
    for r in rows:
        if r.get("kind") == "新增" and r.get("new"):
            mn = _CELL_RE.match(r["new"])
            if mn and r.get("nc"):
                added[(mn[1], int(mn[2]), int(mn[3]))] = r["nc"]
    def _dup_replaced(pg, cl, rw):
        for (apg, acl, arw), ach in added.items():
            if apg == pg and acl == cl and abs(arw - rw) <= 1:
                if any(c == ach for cc, rr, c in cur.get(pg, []) if cc == cl and abs(rr - arw) == 1):
                    return True
        return False
    # 12-22 v0.8.78「整理本对得上字就一律拦」：被删旧格的字，正是新包同列相邻格（行差≤1）上整理本对位字（ref.c／refc），
    # 而那格现读的字≠它——新包把该字读丢了或补成别的字，整理本却对得上，不看档一律硬拦（新包没有这一页／这一列＝整页不换，不走到这里；
    # 表格页整页删、旧列大半是□的重切不会有同列相邻的整理本字，不误拦）
    refs = {}
    for a, x in _chars(new_char):
        mr = _CELL_RE.match(a)
        rc = (ref_chars or {}).get(a)
        rc = rc or ((x.get("ref") or {}).get("c") if isinstance(x.get("ref"), dict) else None) or x.get("refc")
        if mr and isinstance(rc, str) and len(rc) == 1:
            refs.setdefault((mr[1], int(mr[2])), []).append((int(mr[3]), rc, x.get("c")))
    def _ref_hit(pg, cl, rw, oc):
        return any(abs(rr - rw) <= 1 and rc == oc and cur_c != oc for rr, rc, cur_c in refs.get((pg, cl), []))
    # 列中／列首缺格（v0.8.79）：旧包整格（非 a/b 夹注半格）被删，新包这一列在这个行号上没有格、而后面还有格＝格号按整理本位次给，
    # 缺的号＝整理本在这个位置有字却没切出格（后汉书 05:187:1:1、02:8:8:1 列首「一」被削，CV2 A 类，cv 6acb30c 之前的状态）：
    # 不看零星档、不依赖整理本数据，硬拦。列尾缺格（后面没有格）看不出整理本在不在，判不出就拦（拿到每列整理本字数前的权宜，误拦几格可接受）。
    # 实测（GM4 _land＋CV2 139 条）：汉书 13/23 旧列切乱的 C 类删格都是半格，不命中；汉书 23:5:5:5「而」、31:138:2:1「若」命中，交看图
    rows_by_col = {}
    for a, _x in _chars(new_char):
        mh = _CELL_RE.match(a)
        if mh:
            rows_by_col.setdefault((mh[1], mh[2], mh[4]), set()).add(int(mh[3]))      # 整格 ""、夹注半格 a／b 各自一条序列
    def _hole(pg, cl, t):
        mt = re.match(r"^\d+:\d+:(\d+)([ab]?)「", t)
        rs = rows_by_col.get((pg, cl, mt[2])) if mt else None
        if not (mt and rs and int(mt[1]) not in rs):          # 列尾缺格（后面没有格）也算：判不出整理本在不在，宁可误拦（总管 12-22）
            return False
        return not _col_complete(pg, cl)

    def _col_complete(pg, cl):
        """收窄放行（CV4 align_ref.col_ref_len）：整理本这一列有整数 n，新包该列格数（含 a/b 半格）≥ n，且该列每个带整理本字的格
        读字都等于整理本字（□／〓 占位不算不符）——两条都满足才算「整理本该有的字都在」。只看格数会误放：真丢一字、别处多切一格，
        格数照样够 n。n 为 null、没这页这列的键、没有字段＝判不出，返回 False（仍拦）。"""
        e = (col_ref_len or {}).get(f"{pg}:{cl}")
        n = e.get("n") if isinstance(e, dict) else None
        if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
            return False
        cells = [(a, x.get("c")) for a, x in _chars(new_char) if (mm := _CELL_RE.match(a)) and mm[1] == pg and mm[2] == cl]
        # 新格数为 0 一律不放（CV4 12-22：整列没格的列也写 col_ref_len，src="col_empty"；空列上「每格都对得上字」是空条件恒真，会误放）
        if not cells or e.get("src") == "col_empty" or len(cells) < n:
            return False
        refs_ = ref_chars or {}
        # 每格都要有整理本字可比（没有整理本字＝对不上文字，不放）；占位格 □〓▣ 不算不符
        return all(c in ("□", "〓", "▣") or refs_.get(a) == c for a, c in cells)
    hard, soft = [], []
    for pg, cl, t in out:
        m2 = re.match(r"^(\d+):(\d+):(\d+)", t)
        rw = int(m2[3]) if m2 else -99
        mo2 = re.search(r"「(.)」$", t)
        oc2 = mo2[1] if mo2 else ""
        (hard if (_is_hard(pg, cl) or _dup_replaced(pg, int(cl), rw) or _ref_hit(pg, int(cl), rw, oc2)
                  or _hole(pg, cl, t)) else soft).append(t)
    return (hard, soft) if split else hard


def pack_col_ref_len(export: Path, ws: Path | None, book: str) -> dict[str, dict]:
    """产物包 align_ref 页里的 ``col_ref_len``（整理本每列字数，cv 新版才有）：``{"页:列": {n, ...}}``；没有这个键＝空（仍保守拦）。"""
    out: dict[str, dict] = {}
    try:
        plan = json.loads((Path(export).parent / "plan.json").read_text(encoding="utf-8"))
        d = Path(ws) / "_packs" / plan["pack"] / book / "align_ref"
        for f in sorted(d.glob("p*.json")):
            ar = (json.loads(f.read_text(encoding="utf-8")) or {}).get("align_ref") or {}
            for cl, e in (ar.get("col_ref_len") or {}).items():
                out[f"{int(ar.get('page', f.stem[1:]))}:{cl}"] = e
    except Exception:  # noqa: BLE001
        return {}
    return out


def pack_ref_chars(export: Path, ws: Path | None, book: str) -> dict[str, str]:
    """这次导出对应产物包里每格的整理本对位字 ``{page:col:row: 字}``（导出旁的 plan.json 指明包 ``ws/_packs/<pack>``）；
    读不到＝空（lost_chars 的「整理本对得上字就拦」当没有整理本数据，旧口径照旧）。"""
    try:
        plan = json.loads((Path(export).parent / "plan.json").read_text(encoding="utf-8"))
        pack_dir = Path(ws) / "_packs" / plan["pack"]
        from ..machine_audit import pack_signals
        return {k: v["ref"] for k, v in pack_signals(pack_dir, book).items() if v.get("ref")}
    except Exception:  # noqa: BLE001
        return {}


#: 换包量闸（v0.8.81，CV0 四处保护＋GM4 回放 12-22）：已出 v0.1 的册才拦；人看线／停换线阈值见 swap_change_gate
SINGLE_STROKE = set("一二三十丁乙丨丶丿")
CHANGE_REVIEW_MIN = 10      # 字变字（两边都是真字、不同、非人裁）≥10 要人看；GM4 回放：已知问题 11 册命中 8 册
CHANGE_STOP_MIN = 50        # ≥50 直接停换（回放里已知问题册最大 25，只有全唐文 059 一册约 200 远超）
TOTAL_STOP_MIN = 600        # 单提交总改动格（字变＋□变字＋删；新增格 12-22 起单独算，见 ADD_STOP_MIN）≥600 停换（回放最大约 340）
ADD_STOP_MIN = 600          # 新增格单独计数的停换线（总管 12-22）：超了要有「整页字序＝包、且图上确有这些字」的核对记录（--waive swap_add_waive=<核对记录>）才放行
SINGLE_DEL_MIN = 3          # 无耦合删单画字同册 ≥3 要人看（后汉书 32、05 的 110:8 题名列）
PAIR_SHARE = 0.3            # 同一（旧字→新字）占字变字 30% 以上且字变字≥10：码位归一漏了


def swap_change_gate(rows: list[dict], old_char: dict, new_char: dict, prot_new: dict[str, str] | None,
                     published: bool, human_touched: int = 0, human_cells: list[str] | None = None,
                     backed: dict[str, str] | None = None, zero_unbacked: bool = False) -> dict:
    """``backed``：{旧格号: 依据字}（人裁／读者票／source=vision 的逐格看图确认，同字对得上）——有依据的字变字单列、不进人看线／停换线，
    清单交书线签认（``GUJI_SWAP_BACKED_SIGNOFF=<签认记录>`` 才放行）；无依据的照旧计数，``zero_unbacked=True``（康熙）时 1 格就停（总管 12-22）。
    换包前后量化＋闸：返回 {stats, problems（要人看）, stops（停换线）, listing（字变清单行）}。

    只改字不删格也要量：已出 v0.1 的册，非人裁格换字（旧字、新字）逐个列清单；≥10 人看、≥50 停换；人裁格被改>0、
    无耦合删单画字≥3、总改动≥600 同样拦；人裁格被改>0、同一字对占 30% 以上对所有册生效（不看出没出 v0.1）；未出 v0.1 的册字变字≥10 只列清单。
    放行口：``--waive swap_change_waive=<理由>``（人看线）、``--waive swap_mass_waive=<理由>``（停换线）、``--waive swap_human_waive=<格号,格号=理由>``
    （人裁格被改，必须点名每一格，不被前两个放行口带过）。"""
    och = {a: x.get("c") for a, x in _chars(old_char)}
    nch = {a: x.get("c") for a, x in _chars(new_char)}
    prot = set(prot_new or ())
    changed, blank_to_char, listing = [], 0, []
    pairs = collections.Counter()
    for r in rows:
        if not (r.get("old") and r.get("new")):
            continue
        o, n = och.get(r["old"]), nch.get(r["new"])
        if o == n or r["new"] in prot:
            continue
        if o in (None, "") or o in _NOT_TEXT:
            if n and n not in _NOT_TEXT:
                blank_to_char += 1
            continue
        if n and n not in _NOT_TEXT:
            changed.append((r["old"], o, n))
            pairs[(o, n)] += 1
            listing.append((r["old"], r["new"], o, n))
    backed = backed or {}
    backed_ch = [(a, o, n) for a, o, n in changed if backed.get(a) == n]
    if backed_ch:
        changed = [x for x in changed if x not in backed_ch]
    new_pages = {m[1] for a in nch if (m := _CELL_RE.match(a))}
    # 新包没有这一页＝整页不换／表格页整页删（汉书 05/07/11 一串「一」横线），不是单画字被削，不计
    single_del = [r["old"] for r in rows if r.get("kind") == "删" and r.get("oc") in SINGLE_STROKE
                  and (m := _CELL_RE.match(r["old"])) and m[1] in new_pages]
    n_del = sum(1 for r in rows if r.get("kind") == "删")
    n_add = sum(1 for r in rows if r.get("kind") == "新增")
    total = len(changed) + blank_to_char + n_del       # 新增格不进总改（单独的停换线）
    stats = {"changed": len(changed), "backed_changed": len(backed_ch), "blank_to_char": blank_to_char, "deleted": n_del, "added": n_add, "total": total,
             "human_touched": human_touched, "single_stroke_deleted": len(single_del), "published": published}
    problems, stops, notes, human = [], [], [], []
    # 人裁／手改格被改、同一字对占比（码位归一漏）：所有书都拦（只要 book-text 里有正文），不看有没有出 v0.1
    if human_touched > 0:
        human.append(f"人裁／手改格被改 {human_touched} 格（>0 即拦）：" + "；".join((human_cells or [])[:8]))
    if len(changed) >= 10:
        (op, np_), c = pairs.most_common(1)[0]
        if c / len(changed) >= PAIR_SHARE:
            problems.append(f"同一字对「{op}→{np_}」占字变字 {c}/{len(changed)}（≥{int(PAIR_SHARE * 100)}%）：码位归一漏了？")
    if backed_ch:
        notes.append(f"有依据的字变字 {len(backed_ch)} 格（人裁／读者票／看图确认），不进人看线和停换线，清单见 swap_char_changes.tsv（带「有依据」列）；要书线签认："
                     + "；".join(f"{a}「{o}→{n}」" for a, o, n in backed_ch[:6]))
        human_signoff = True
    else:
        human_signoff = False
    if zero_unbacked and changed:
        stops.append(f"无依据的字变字 {len(changed)} 格（应为 0，1 格就停）：" + "；".join(f"{a}「{o}→{n}」" for a, o, n in changed[:6]))
    if published:
        if len(changed) >= CHANGE_STOP_MIN:
            stops.append(f"字变字 {len(changed)} 格≥{CHANGE_STOP_MIN}：直接停换")
        elif len(changed) >= CHANGE_REVIEW_MIN:
            problems.append(f"字变字 {len(changed)} 格≥{CHANGE_REVIEW_MIN}：要人看（清单见 swap_char_changes.tsv）："
                            + "；".join(f"{a}「{o}→{n}」" for a, o, n in changed[:6]))
        if total >= TOTAL_STOP_MIN:
            stops.append(f"单提交总改动 {total} 格≥{TOTAL_STOP_MIN}（字变＋□变字＋删，新增格另算）：直接停换")
        if n_add >= ADD_STOP_MIN:
            stops.append(f"[新增格] 单提交新增 {n_add} 格≥{ADD_STOP_MIN}：停换（放行要有「整页字序＝包、且图上确有这些字」的核对记录）")
        if len(single_del) >= SINGLE_DEL_MIN:
            problems.append(f"删单画字 {len(single_del)} 格≥{SINGLE_DEL_MIN}（单画字被削的典型）：" + "；".join(single_del[:6]))
    elif len(changed) >= CHANGE_REVIEW_MIN:
        notes.append(f"字变字 {len(changed)} 格≥{CHANGE_REVIEW_MIN}（未出 v0.1 的册不拦，清单见 swap_char_changes.tsv，请人看）："
                     + "；".join(f"{a}「{o}→{n}」" for a, o, n in changed[:6]))
    listing = [x + ("有依据" if backed.get(x[0]) == x[3] else "",) for x in listing]
    return {"stats": stats, "problems": problems, "stops": stops, "human": human, "notes": notes, "listing": listing,
            "backed": backed_ch, "need_signoff": human_signoff}


#: GUJI-804（用户 12-22 12:03 PST）：换包保护只警告不挡；一次换包改到人裁格＋删单画字 ≥100 格（「成百上千」下界）才挡 daily-merge。
#: 现在只做 shadow：算出来写进 _swap_records.jsonl 的 protect／protect_n，不挡任何东西；回放定最终数后再接 daily_merge。
SWAP_PROTECT_BLOCK_MIN = 100


def swap_protect_level(human_touched: int | None, single_stroke_deleted: int | None, *, block_min: int = SWAP_PROTECT_BLOCK_MIN) -> tuple[str, int]:
    """(级别, 数)：数＝人裁／手改格被改＋删单画字；0→ok，1..block_min-1→warn，≥block_min→block_candidate（shadow，不挡）。"""
    n = int(human_touched or 0) + int(single_stroke_deleted or 0)
    return ("ok" if n <= 0 else "warn" if n < block_min else "block_candidate"), n


def write_swap_record(ws: Path | None, text_id: str, book: str, commit: str, gate: dict | None) -> str | None:
    """每次换包写一行结构化记录进 ``<ws>/reports/<book>/_swap_records.jsonl``（给 SCADA 读；字段同 CV0 数据驱动报告 4.4 ⑥
    ``booktext.swap_diff/1``：commit、book_id、vol、changed、deleted、human_touched、single_stroke_deleted、published；另带 added、total、blank_to_char）。
    写不了返回 None（不挡换包）。"""
    if not ws or not gate:
        return None
    try:
        rec = {"schema": "booktext.swap_diff/1", "commit": commit, "book_id": text_id, "vol": book, "changed": gate["changed"],
               "deleted": gate["deleted"], "human_touched": gate["human_touched"], "single_stroke_deleted": gate["single_stroke_deleted"],
               "published": gate["published"], "added": gate["added"], "total": gate["total"], "blank_to_char": gate["blank_to_char"],
               "at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        rec["protect"], rec["protect_n"] = swap_protect_level(gate.get("human_touched"), gate.get("single_stroke_deleted"))
        d = Path(ws) / "reports" / str(book)
        d.mkdir(parents=True, exist_ok=True)
        f = d / "_swap_records.jsonl"
        with f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return str(f)
    except Exception:  # noqa: BLE001
        return None


def _published(vdir: Path, chapter: str) -> bool:
    """这章的 text_version ≥ 0.1（已出 v0.1）；读不到按已出版（宁严）。"""
    try:
        idx = json.loads((Path(vdir) / "index.json").read_text(encoding="utf-8"))
        tv = next((c.get("text_version") for c in idx.get("chapters", [])
                   if f"{c.get('n', 0):03d}" == chapter or str(c.get("file", "")).startswith(chapter)), None) or idx.get("text_version") or "0"
        parts = [int(x) for x in str(tv).split(".")[:2] if x.isdigit()]
        return tuple(parts + [0] * (2 - len(parts))) >= (0, 1)
    except Exception:  # noqa: BLE001
        return True


def human_ledger(rows: list[dict], prot_old: dict[str, str], new_char: dict) -> tuple[dict[str, str], list[str]]:
    """受保护的旧格经对照表换新格号；账不平的列成问题：旧格被「删」（新包里这块图没了）、落字≠人裁／手改字。
    返回 ({新格号: 字}, 问题)。落字在 merge 之后再核一遍（``ledger_check``）。"""
    o2n = {r["old"]: r["new"] for r in rows if r["old"] and r["new"]}
    gone = {r["old"] for r in rows if r["kind"] == "删"}
    seen_old = {r["old"] for r in rows if r["old"]}
    claimed = {r["new"] for r in rows if r["old"] and r["new"]}      # 已被某个旧格认走的新格号
    new_keys = {a for a, _ in _chars(new_char)}
    out, probs = {}, []
    for a, c in prot_old.items():
        # 旧 cord 里这格没有框（旧包排除过），对照表旧侧没有它：新包有同键格、且没被别的旧格认走，按同键认
        # （ZM 11-12：殿本 vol02 125:8:7 於、98:4:17 此）。其余仍只走对照表，不按格号比。
        if a not in seen_old and a in new_keys and a not in claimed:
            out[a] = c
        elif a in gone and (nb := _shifted_into(rows, a, c)):
            out[nb] = c      # 重切把这个字的框换到了相邻旧格的位置（旧格「删」、邻格「改号」并换成人裁字）：人裁跟字走，不停
        elif a in gone and (nb := _readded_same_char(rows, a, c)) and nb not in claimed:
            out[nb] = c      # 重切把这个字挪到同页别列的新增格（同字同行）：人裁跟字走
        elif a in gone or a not in o2n:
            probs.append(f"{a}「{c}」（人裁／手改）在新包里没有对应格")
        else:
            out[o2n[a]] = c
    return out, probs


def ledger_check(new_char: dict, prot_new: dict[str, str], same=None) -> list[str]:
    eq = same or (lambda p, q: p == q)
    cur = {a: x.get("c") for a, x in _chars(new_char)}
    return [f"{a} 落字「{cur.get(a)}」≠人裁／手改「{c}」" for a, c in prot_new.items() if not eq(cur.get(a), c)]


# ───────────────────────── book-text 里落地 ─────────────────────────

_SECRET_RE = re.compile(r"(?<=://)[^/@\s]+@|\b(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"
                        r"|((?:TOKEN|SECRET|PASS)[A-Z_]*=)\S+|(Bearer )\S+", re.I)


def scrub(s: str) -> str:
    """git 报错进异常（再进任务库、日志）前脱敏：远端 URL 里的 `user:令牌@`、GitHub 令牌、`*TOKEN=`、Bearer。"""
    def sub(m):
        if m.group(0).endswith("@"):
            return "***@"
        if m.group(2) or m.group(3):
            return (m.group(2) or m.group(3)) + "***"
        return "***"
    from ..secret_mask import mask
    return mask(_SECRET_RE.sub(sub, s or ""))


def _git(repo: Path, *args: str, check: bool = True) -> str:
    r = vcs.git(repo, *args, check=False, harden=False)
    if check and r.returncode:
        raise RuntimeError(scrub(f"git {' '.join(args)}：{r.stderr.strip()[-300:]}"))
    return r.stdout


def _show(repo: Path, rev: str, rel: str) -> dict | None:
    r = subprocess.run(["git", "-C", str(repo), "show", f"{rev}:{rel}"], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 else None


def _load(p: Path) -> dict | None:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


#: 平移不该动的专名字段（A33 11-10：remap_data 平移时不改，守卫补上防别的路径误改）
_ENTITY_KEEP = ("type", "group", "decomposition", "targets", "level", "coarse", "note")


def _entity_key(x: dict) -> str:
    t = x.get("target") or {}
    return json.dumps([[k, x.get(k)] for k in _ENTITY_KEEP] + [t.get("entity_id"), t.get("status"), t.get("targets")],
                      ensure_ascii=False, sort_keys=True)


def _shortened(A: dict, B: dict, old_char: dict | None, rows: list[dict] | None) -> list[str]:
    """专名被切短：新 text 比旧短，且短的量超过旧锚区间里被删的格数（被删格以外不该少字）。"""
    pos = {a: i for i, (a, _) in enumerate(_chars(old_char))} if old_char else {}
    gone = sorted(pos[r["old"]] for r in rows or [] if r.get("kind") == "删" and r.get("old") in pos)
    out = []
    for i, a in A.items():
        b = B.get(i)
        if b is None:
            continue
        d = len(a.get("text") or "") - len(b.get("text") or "")
        if d <= 0:
            continue
        an = a.get("anchor") or {}
        s, e = pos.get(an.get("start")), pos.get(an.get("end"))
        n_del = sum(1 for g in gone if s is not None and e is not None and s <= g <= e)
        if d > n_del:
            out.append(f"{i}（{a.get('text')}→{b.get('text')}）")
    return out


def guard(old_punct: dict | None, new_punct: dict | None, old_entity: dict | None, new_entity: dict | None,
          old_char: dict | None = None, rows: list[dict] | None = None) -> list[str]:
    """平移不该改的东西改了就返回问题列表（空＝通过）。给了 old_char 与对照表 rows 才查「专名被切短」时扣掉被删格。"""
    bad = []
    if old_entity is not None and new_entity is not None:
        LA, LB = old_entity.get("entities", []), new_entity.get("entities", [])
        A = {x["id"]: x for x in LA}
        B = {x["id"]: x for x in LB}
        if set(A) != set(B):
            bad.append(f"专名条目 id 变了：少 {len(set(A) - set(B))}、多 {len(set(B) - set(A))}")
        if len(LA) != len(LB):
            bad.append(f"专名条数变了：{len(LA)}→{len(LB)}")
        ch = [i for i in A if i in B and _entity_key(A[i]) != _entity_key(B[i])]
        if ch:
            bad.append(f"专名挂法或字段变了 {len(ch)} 条：{', '.join(ch[:8])}")
        short = _shortened(A, B, old_char, rows)
        if short:
            bad.append(f"专名被切短 {len(short)} 条：{'；'.join(short[:8])}")
    if old_punct is not None and new_punct is not None:
        def k(doc):                                     # source 按有效值比：v0.3 条目可省，取文件头 default_source
            return collections.Counter((x.get("mark"), x.get("kind"), effective_source(x, doc), x.get("pos"))
                                       for x in doc.get("punctuations", []))
        if k(old_punct) != k(new_punct):
            bad.append("标点条目（按 mark／kind／source／pos 计）变了")
    return bad


def blanked_cells(rep: dict) -> set[str]:
    """merge_chars 报告里「改成 □」的新格号（以图代字格、占位 〓→□）：标点 pre_char、专名 text 要跟着改。"""
    cells = {a for k in ("fig_blank", "placeholder_to_blank", "blank_seat") for a, *_ in rep.get(k) or ()}
    # 认不出的字格（unk）照新包落 □，旧文本是字／〓的，校验字同样要跟
    return cells | {a for a, cur, _n, c in rep.get("unk_keep") or () if c == BLANK and cur != BLANK}


def _blank_review(txt: str) -> bool:
    """专名文字里 □ 占一半及以上、或首尾字是 □：列进「专名含□待复核」（A33 11-19 约定）。"""
    nb = txt.count(BLANK)
    return bool(txt) and (nb * 2 >= len(txt) or txt[0] == BLANK or txt[-1] == BLANK)


def _edited_cells(old_char: dict, new_char: dict, rows: list[dict]) -> set[str]:
    """收单落字（merge=False）：对照表里「新旧格字不同」的新格号。标点 pre_char／专名 text 要在挪锚前跟着改，
    否则 remap 报 ANCHOR_MISS（校验字变了，非单字替换，如 〓→洶），bump 被 F-OV-02 拦。"""
    och = {a: x.get("c") for a, x in _chars(old_char)}
    nch = {a: x.get("c") for a, x in _chars(new_char)}
    return {r["new"] for r in rows if r.get("old") and r.get("new") and r["old"] in och and r["new"] in nch
            and och[r["old"]] != nch[r["new"]]}


def sync_check_chars(old_slots: list[tuple[str, str]], new_char: dict, rows: list[dict], cells: set[str],
                     punct: dict | None, entity: dict | None) -> dict:
    """格的字被换成 □（``blanked_cells``）后，**挪锚之前**把标点 ``pre_char``、专名 ``text`` 里对应那一个字改成新字，
    挪锚时校验字就对得上（否则 bump_original 拦「校验字应为 〓，文本现为 □」，ZM 11-19 vol20 16 处）。
    口径（A33 11-19）：只改「原来正是旧格旧字」的那一位，别的不动；锚点、span、target 的 entity_id／status／
    canonical_name 一律不动，不因 □ 降级或删实体；标题符等没有 ``pre_char`` 的不补；matched_multi 的
    ``targets[].part`` 全写且按序拼起来等于旧文字时，按各段长度从新文字切回去，保持拼起来等于 span 文字（F-OV-14）。
    就地改，返回 ``{"punct": 标点处数, "entity": 专名处数, "review": [(id, 新文字)]}``；
    review 是改后 □ 占一半及以上、或首尾成 □ 的专名（改前已是这样的不列）。"""
    out = {"punct": 0, "entity": 0, "review": []}
    if not cells:
        return out
    o2n = {r["old"]: r["new"] for r in rows if r["old"] and r["new"]}
    nch = {a: x.get("c") for a, x in _chars(new_char)}
    och = dict(old_slots)
    hit = {o: nch[n] for o, n in o2n.items() if n in cells and n in nch}
    for p in (punct or {}).get("punctuations") or []:
        a = p.get("anchor")
        if a in hit and "pre_char" in p and p["pre_char"] == och.get(a) and p["pre_char"] != hit[a]:
            p["pre_char"] = hit[a]
            out["punct"] += 1
    pos = {a: i for i, (a, _c) in enumerate(old_slots)}
    for e in (entity or {}).get("entities") or []:
        anc = e.get("anchor") or {}
        s_, t_ = anc.get("start"), anc.get("end")
        if s_ not in pos or t_ not in pos or "text" not in e:
            continue
        seg = old_slots[pos[s_]:pos[t_] + 1]
        txt = e["text"]
        if len(seg) != len(txt) or not any(a in hit for a, _ in seg):
            continue
        nt = "".join(hit[a] if a in hit and w == c else w for (a, c), w in zip(seg, txt))
        if nt == txt:
            continue
        e["text"] = nt
        out["entity"] += 1
        ts = (e.get("target") or {}).get("targets")
        if isinstance(ts, list) and ts and all(isinstance(x, dict) and isinstance(x.get("part"), str) for x in ts) \
                and "".join(x["part"] for x in ts) == txt:
            k = 0
            for x in ts:
                x["part"], k = nt[k:k + len(x["part"])], k + len(x["part"])
        if _blank_review(nt) and not _blank_review(txt):
            out["review"].append((e.get("id") or f"{s_}–{t_}", nt))
    return out


def _merge_fig_scope(fp: Path, old_fig, pages: set) -> None:
    """fig.json 已被导出覆盖：范围外页的图换回旧书文的（没有旧文件就去掉），范围内页用导出的。"""
    from ..formats.guji_char_cord import dumps
    new = _load(fp) or {}
    figs = [f for f in new.get("figures") or [] if f.get("page") in pages]
    figs += [f for f in (old_fig or {}).get("figures") or [] if f.get("page") not in pages]
    if not figs:
        fp.unlink()
        return
    new["figures"] = sorted(figs, key=lambda f: (f.get("page") or 0, str(f.get("id"))))
    fp.write_text(dumps(new), encoding="utf-8", newline="\n")


def sync_fig_file(vdir: Path, ch: str) -> int:
    """本章 fig.json 的框对齐 cord（见 guji_char_cord.sync_fig_boxes）；返回改了几张图。"""
    from ..formats.guji_char_cord import dumps, sync_fig_boxes
    fp = Path(vdir) / f"{ch}.fig.json"
    char, cord = _load(Path(vdir) / f"{ch}.char.json"), _load(Path(vdir) / f"{ch}.cord.json")
    if not (fp.exists() and char and cord):
        return 0
    fig = _load(fp)
    n = sync_fig_boxes(char, cord, fig)
    if n:
        fp.write_text(dumps(fig), encoding="utf-8", newline="\n")
    return n


def declare_fig_file(vdir: Path, ch: str) -> bool:
    """本章有 NNN.fig.json 就在 index.json 本章条目补 ``fig_file``（校验器 F-OV-13；与 cv republish.copy_figs 同法）。
    返回是否改了 index。找不到本章条目不改（local_check 会报）。"""
    if not (Path(vdir) / f"{ch}.fig.json").exists():
        return False
    idx = Path(vdir) / "index.json"
    t = idx.read_text(encoding="utf-8")
    decl = f'"fig_file": "{ch}.fig.json"'
    if decl in t:
        return False
    for anc in (f'"norm_file": "{ch}.norm.json"', f'"cord_file": "{ch}.cord.json"'):
        if t.count(anc) == 1:
            idx.write_text(t.replace(anc, f"{anc}, {decl}"), encoding="utf-8", newline="\n")
            return True
    return False


def declare_annotation_file(vdir: Path, ch: str, present: bool) -> bool:
    """index.json 本章条目的 ``annotation_file``：本章有 NNN.annotation.json 就写、没有就删（spec 07 §3.3；校验器 F-OV-21）。
    返回是否改了 index。找不到本章条目不改（local_check 会报）。"""
    idx = Path(vdir) / "index.json"
    doc = _load(idx)
    if not doc:
        return False
    ent = next((c for c in doc.get("chapters") or [] if c.get("file") == ch), None)
    if ent is None:
        return False
    want = f"{ch}.annotation.json" if present else None
    if ent.get("annotation_file") == want:
        return False
    if want:
        ent["annotation_file"] = want
    else:
        ent.pop("annotation_file", None)
    idx.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return True


def sync_annotation(vdir: Path, ch: str, book: str, ws: Path | None = None, *, shrink_ok: bool = True) -> int | None:
    """标注层（圈、书名框）跟着本章**终稿 char**（换包、写回文字之后）从本机产物的框重建：anchor／text 都取终稿，
    人加的条目（source=human:*）保留（``annotation_export.build(old_doc=…)``）。没有框也没有旧文件就什么都不做。
    返回条目数；没有标注返回 0；本机读不到框（产物缺）返回 None，不动现有文件。
    ``shrink_ok=False``（只改字的落定：land-web／收单人裁，不换包）：新标注条数比旧的少就不写、保留旧文件并报一行
    （康熙 03：land-web 12-21 22:47Z 把 100 条清成 1 条，KX 12-22；标注层只能因换包／人裁真去掉格而减少，别的路径不许缩）。"""
    from ..output import annotation_export as ae
    ann_p = Path(vdir) / f"{ch}.annotation.json"
    char = _load(Path(vdir) / f"{ch}.char.json")
    if not char:
        return None
    try:
        from .._cv import ProductStore
        opt = ae.options(ws)          # 按书开关（workspace.yaml annotation:，缺省＝旧口径）
        frames = ae.read_frames(ProductStore(), book, [p["page"] for p in char.get("pages") or []], **({"keep_all": True} if opt["keep_all"] else {}))
    except Exception as e:  # noqa: BLE001 —— 读不到产物不拦落字：标注层留原样
        print(f"   标注层没重建（读不到 {book} 的框：{type(e).__name__}: {e}）", file=sys.stderr)
        return None
    old = _load(ann_p) if ann_p.exists() else None
    if not frames and old is None:
        return 0
    if not frames and old is not None:
        # 新包没有框信息（没开框识别的包换进来）：别把旧标注层清掉——按字格永久编号 u 刷新 anchor／text，u 没了的条目才去掉
        doc = ae.refresh_by_u(old, char)
    else:
        doc = ae.build(char, frames, old_doc=old, keep_all=opt["keep_all"], exclude=opt["exclude"], weak_ok=opt["weak_ok"])
    if not shrink_ok and old is not None and len((doc or {}).get("annotations") or []) < len(old.get("annotations") or []):
        print(f"   ⚠ 标注层没改：只改字的落定不许减条目（旧 {len(old.get('annotations') or [])} → 新 {len((doc or {}).get('annotations') or [])}），保留旧文件", file=sys.stderr)
        return None
    wrote = ae.write(ann_p, doc)
    declare_annotation_file(Path(vdir), ch, wrote)
    return len(doc["annotations"]) if wrote else 0


def remap_in_repo(repo: Path, vdir: Path, chapter: str, *, base: str = "HEAD", pending: set[str] | frozenset[str] = frozenset(),
                  out_dir: Path | None = None, merge: bool = True, human: dict[str, str] | None = None,
                  book: str | None = None, require_human: bool = False, ws: Path | None = None,
                  soft_ledger: bool = False, migrate_rulings: dict | None = None,
                  fill_pages: dict | None = None, ws_id: str | None = None, export: Path | None = None) -> dict:
    """book-text 工作树里，NNN.char/cord 已换成新包的（未提交）；对照 ``base`` 提交里的旧版：
    出对照表 → 逐块图判字（写回 char）→ 按表挪标点专名 → 守卫。通过才写 punct／entity。不升版、不提交。

    受保护的格（有效人裁、char-edits 手改）先经对照表换到新格、按人裁最高判字；**账不平就停**：
    受保护的旧格在新包里没了（删），或落字≠人裁／手改字（新包与人裁冲突，按总纲保留人裁，但要人看）。
    human 缺省从事件读（``load_human(book)``，book 缺省 ``vol<章>``）；读不到就只核手改并在 notes 里说明，
    ``require_human``（1.x 册；换包 merge 一律）时读不到就停。

    返回 {ok, problems, counts, chars, remap, table, left, review, notes, human_pre}。"""
    repo, vdir = Path(repo), Path(vdir)
    from ..closeout import remap_lib
    from ..formats.guji_char_cord import dumps
    rel = vdir.relative_to(repo).as_posix()
    old = {t: _show(repo, base, f"{rel}/{chapter}.{t}.json") for t in ("char", "cord", "punct", "entity")}
    if not old["char"] or not old["cord"]:
        raise SystemExit(f"{base} 上没有 {rel}/{chapter}.char/cord.json")
    cf = vdir / f"{chapter}.char.json"
    new_char, new_cord = _load(cf), _load(vdir / f"{chapter}.cord.json")
    rows = None
    notes, human_missing = [], False
    if human is None:
        human = load_human(book or f"vol{int(chapter):02d}")
        if human is None:
            human_missing = True
            notes.append("人裁账没核：取不到事件（没装 cv 或没有事件目录），只核 char-edits 手改")
    edits = (_show(repo, base, f"{rel}/{chapter}.char-edits.json") or {}).get("edits") or []
    from ..charnorm import load_norm, required_norm
    bk = book or f"vol{int(chapter):02d}"
    extra = {}
    if ws is not None:                                          # 直接读数据目录的码位表，不靠 cv 找册；该有读不到抛 NormMissing（12-28，不退字面比）
        from ..datastore.workcopy import data_dir
        try:
            _dd = data_dir(Path(ws))
        except SystemExit:
            _dd = Path(ws)
        extra = required_norm(_dd, bk).map
    norm = load_norm(bk, extra)
    same = norm.same     # 同字判定（别／別 不算冲突）；只差码位的格文本留现行字
    _ml0 = os.environ.get("GUJI_SWAP_MIXED_LIST", "").strip()
    if merge and _ml0:       # 混版整册包：页单外的页原样保书文，差异逐格登记（交别的线），闸的阈值不动（GM2 12-24，协调者定，53 册通用）
        try:
            from ..ops import pack_purity as _PP0
            _pl0 = _PP0.load_page_list(_ml0, os.environ.get("GUJI_SWAP_MIXED_BOOK", "").strip() or None, chapter)
            _rows0 = cell_table(old["char"], old["cord"], new_char, new_cord, same=same)
            _diff0 = mixed_outside_changes(_rows0, set(_pl0["pages"]))
            _np = mixed_keep_outside(old["char"], old["cord"], new_char, new_cord, set(_pl0["pages"]))
            if _diff0 and out_dir is not None:
                out_dir.mkdir(parents=True, exist_ok=True)
                _of = out_dir / f"mixed_outside_diff_vol{int(chapter):02d}.tsv"
                _of.write_text("页单外差异（包与现书文本来不一致，换包原样保书文，不落；交别的线处理）\n" + "\n".join(_diff0) + "\n", encoding="utf-8")
                notes.append(f"混版页单外 {_np} 页原样保书文（包与书文有 {len(_diff0)} 格差异，已登记 {_of.name}，不落）")
            elif _diff0:
                notes.append(f"混版页单外 {_np} 页原样保书文（包与书文有 {len(_diff0)} 格差异，不落）")
        except (OSError, ValueError):
            pass            # 页单读不了：后面照旧报「GUJI_SWAP_MIXED_LIST 读不了」
    rows = cell_table(old["char"], old["cord"], new_char, new_cord, same=same)
    _declared = ""
    if not norm and ws is not None:      # 书里明写「本书无码位表」（book_defaults／册 yaml 的 no_codepoints: <理由>）才放；读不到、没写一律照拒
        from ..charnorm import no_codepoints_declared
        from ..datastore.workcopy import data_dir as _dd
        try:
            _declared = no_codepoints_declared(_dd(Path(ws)), bk)
        except SystemExit:
            _declared = no_codepoints_declared(Path(ws), bk)
    if not norm:
        _why_ok = _waive.reason("swap_allow_empty_codepoints") or (f"书里写明无码位表：{_declared}" if _declared else "")
        if merge and not _why_ok:
            # 读到空的码位表不当「没有表」继续跑（GM2 12-25，和名单读不到就拒同一做法）：空表会把只差码位的格按字面比、当成机器改字。
            # 本书确实没有码位表：在 config/book_defaults.yaml 或 books/<册>.yaml 写 no_codepoints: <理由>（长期），或这一单设 --waive swap_allow_empty_codepoints=<理由>；否则先 guji db pull 把中心库 config/codepoints.yaml 拉到工作区。
            raise SystemExit(f"{bk} 读到的码位归一表是空的，换包拒跑：只差码位的格会按字面比、当成机器改字。"
                             f"先确认工作区已 guji db pull（码位表在 config/codepoints.yaml 与 books/{bk}.yaml）；本书确实没有码位表：在 config/book_defaults.yaml 或 books/<册>.yaml 写 no_codepoints: <理由>，"
                             f"或这一单设 --waive swap_allow_empty_codepoints=<理由> 再跑。")
        notes.append("码位归一表是空的：只差码位的格会按字面比（当成机器改字）" + (f"（已放行：{_why_ok}）" if _why_ok else ""))
    try:        # 卷题连续性（QTW 12-24，只告警）：新包这一章里卷题读不成数／倒退的，列出待核
        from ..juanti_check import check as _jt_check
        _jt = [f for f in _jt_check([(chapter, new_char)], min_titles=2)["findings"] if f.get("level") == "hard"]
        if _jt:
            notes.append(f"卷题检查：新包这章 {len(_jt)} 个卷题行读不成数或接不上（只告警，请对图）：" + "；".join(
                f"第{f['page']}页「{f['text']}」" for f in _jt[:6]))
    except Exception:  # noqa: BLE001 —— 告警项不拖垮换包
        pass
    prot_old, human_pre = protected_cells(old["char"], human, edits, same)
    skip = _text_skip_off_new(bk, prot_old, new_char)
    if skip:          # 不出正文的页（册配置 text_skip_pages，#1763）：这几页整页离开文本，上面的人裁／手改不算丢（人裁事件不动）
        prot_old = {a: c for a, c in prot_old.items() if a not in skip}
        notes.append(f"不出正文的页上人裁／手改 {len(skip)} 格随页离开文本（人裁事件不动）：{sorted(skip)[:8]}")
    prot_new, ledger_probs = human_ledger(rows, prot_old, new_char)
    _dropped, _drop_errs = drop_new_cells(new_char, new_cord, rows, prot_new) if merge else ([], [])
    if _dropped:
        notes.append(f"保留清单 drop_new {len(_dropped)} 格（新包新增、书文不加）：" + "；".join(f"{a}（{w}）" for a, w in _dropped))
    _blanked, _blank_errs = blank_new_cells(new_char, rows, prot_new) if merge else ([], [])
    if _blanked:
        notes.append(f"保留清单 new_blank {len(_blanked)} 格（新增格包字不落、写 □ 待审）：" + "；".join(f"{a}（包字「{c}」，{w}）" for a, c, w in _blanked))
    _kblanked, _ = blank_new_cells_by_page_kind(new_char, rows, prot_new, bk) if merge else ([], [])
    if _kblanked:
        notes.append(f"页型规则 {len(_kblanked)} 格（卷题页／官衔页新增格包字不落、写 □ 待审）：" + "；".join(f"{a}（{k}页，包字「{c}」）" for a, c, k in _kblanked[:12]) + ("…" if len(_kblanked) > 12 else ""))
    stacked_kept: list[str] = []
    if merge:
        # 叠格（账里 .1/.2 上下叠两字，KX 12-22 康熙 03:35:3:14）：新包在这格丢了叠格、并成一格，包字不落，保书文并列清单（不让整册停）
        try:
            from ..cell_ref import _ledger
            _led = _ledger(bk)
            st_u = {u for lab, u in (_led.current().items() if _led is not None and _led.exists else ())
                    if re.search(r"\.\d+$", lab)}
        except Exception:  # noqa: BLE001
            st_u = set()
        _kl_cells, _kl_us = load_keep_list(old["char"])
        if st_u:
            ochars = {a: x for a, x in _chars(old["char"])}
            for r in rows:
                o, n = r.get("old"), r.get("new")
                if o and n and n not in prot_new and ochars.get(o, {}).get("u") in st_u and (not re.search(r"\.\d+$", n) or ochars.get(o, {}).get("u") in _kl_us):
                    prot_new[n] = ochars[o].get("c")
                    stacked_kept.append(f"{o}「{ochars[o].get('c')}」(u{ochars[o].get('u')})")
        if stacked_kept:
            notes.append(f"叠格（账里 .1/.2）在新包是一格：包字不落，保书文 {len(stacked_kept)} 格，请 CV0／CV2 查切分原因：" + "；".join(stacked_kept[:12]))
    kh_new: set[str] = set()
    if merge:
        _, _, _kh = load_keep_list(old["char"], with_human=True)
        if _kh:
            _och = {a: x.get("c") for a, x in _chars(old["char"])}
            for r in rows:
                o, n = r.get("old"), r.get("new")
                if o in _kh and n:
                    prot_new[n] = _och.get(o)
                    kh_new.add(n)
                    notes.append(f"保留清单 keep_human：{o}→{n} 保站上现字「{_och.get(o)}」（人裁／读者票记录不动）")
    seats = blank_seat_cells(new_cord)
    hold_report: dict = {}
    # 没给书 ID（ws_id）读不了逐格裁定＝没有保护：同「读不到」一样不换（12-22 总管：版本里没有这套保护就不实换）
    ai_hold = (load_ai_hold(ws_id, bk, old["char"], report=hold_report) if ws_id else None) if merge else {}
    if merge and ai_hold:
        _kl_cells, _, _kh2 = load_keep_list(old["char"], with_human=True)
        _lv = hold_report.get("levels") or {}
        _kl_human = [a for a in _kl_cells if _lv.get(a, "ai") != "ai" and a not in _kh2]
        _kl_cells = {a: w for a, w in _kl_cells.items() if a not in _kl_human}      # 人裁／读者票照落，不受清单影响
        _kl_hit = [a for a in _kl_cells if a in ai_hold]
        for a in _kl_cells:
            ai_hold.pop(a, None)          # 保留清单：不算依据、不进签认表；书文有字保书文，□ 留 □（keep_text／strict_blank）
        if _kl_cells:
            notes.append(f"保留清单 {len(_kl_cells)} 格（其中有 AI 依据的 {len(_kl_hit)} 格）：保站上现字、不签不改，挂待审")
            hold_report["keep_list"] = sorted(_kl_cells)
        if _kl_human:
            notes.append(f"保留清单里有人裁／读者票的 {len(_kl_human)} 格不受清单影响（照人裁落）：" + "、".join(sorted(_kl_human)[:8]))
    if hold_report.get("no_u"):
        nu = hold_report["no_u"]
        notes.append(f"人裁／读者票行没有 u、认不出是哪格 {len(nu)} 条（未参与保护，请补 u 或按格核）：" + "；".join(f"{lv}:{k}「{v}」" for lv, k, v in nu[:8]))
    ai_hold_missing = ai_hold is None
    if ai_hold_missing:
        ai_hold = {}
        _why = _waive.reason("swap_no_ai_hold_reason")
        if _why and os.environ.get("GUJI_JOB_ID"):
            notes.append("执行机上不许用 --waive swap_no_ai_hold_reason 强行换包（CV0 12-24）：照拦")
            _why = ""
        if _why:      # 强行换：必须写理由，进 notes 留痕
            notes.append(f"AI 级定字裁定没读到，按理由强行换包（没做「AI 已落字不被旧包改回」的保护）：{_why}")
            ai_hold_missing = False
    _put, _pend = keep_actions(old["char"]) if merge else ({}, {})
    if _put:
        ai_hold = ai_hold if ai_hold is not None else {}
        for a, (ch, ev, _kh) in _put.items():
            ai_hold[a] = ch              # 当作有依据的裁定字：落字规则里同人裁以下的逐格裁定，签认表也会列出
            hold_report.setdefault("auto", set())
            hold_report["auto"] = set(hold_report["auto"]) - {a}
        notes.append(f"保留清单 put_char {len(_put)} 格（依据：" + "；".join(f"{a}「{c}」{e}" for a, (c, e, _k) in list(_put.items())[:6]) + "）")
    if _pend:
        notes.append(f"保留清单 to_pending {len(_pend)} 格：保站上现字不动，待审单由书线挂：" + "、".join(sorted(_pend)[:12]))
        hold_report["to_pending"] = sorted(_pend)
    _moved = [r for r in (rows or []) if r.get("kind") == "改号" and r.get("old") and r.get("new") and r["old"] != r["new"]]
    if _moved:
        notes.append(f"改号 {len(_moved)} 格（含旧半格并成整格）：站上开着的待审卡要跟着走——换完跑 `guji pending remap <册> --apply -w <工作区>`（按 u 撤老开新），"
                     "核每张卡现在挂在新格号上、没留在旧半格；例：" + "、".join(f"{r['old']}→{r['new']}" for r in _moved[:6]))
    keep_text = True
    recheck_hold: set[str] = set()
    if merge and ai_hold and isinstance(pending, dict):
        _n2o = {r["new"]: r["old"] for r in rows if r.get("new") and r.get("old")}
        _rts = hold_report.get("ts") or {}
        for n_, e_ in pending.items():
            o_ = _n2o.get(n_)
            if isinstance(e_, dict) and e_.get("recheck") and o_ in ai_hold and str(_rts.get(o_, "")) <= str(e_.get("recheck_since") or "9999"):
                recheck_hold.add(n_)
        if recheck_hold:
            notes.append(f"recheck 复审卡开着且逐格裁定比开卡早：{len(recheck_hold)} 格保书文不按旧裁定落（裁定比开卡晚的照裁定落）")
    strict = swap_keep_text(bk, ws_id)          # 康熙：书文 □ 也不拿包字／待审首选字填
    notes.append("换包：书文有实字就不改，除非该格有生效逐格裁定（人裁／读者票／AI 确认）且包字＝裁定字"
                 + ("；本书 □ 无裁定也不填（含待审首选字、有图像佐证也不填）" if strict else ""))
    fix_ok: dict = {}
    _fx_errs: list[str] = []
    _waive.refuse_off("GUJI_SWAP_USER_ONLY", off=("0",))      # 「换包保现字」门的关闭口已删（GM3 12-28）：设成 0 就报错
    if merge:
        fix_ok, _fx_notes, _fx_errs = load_fix_list(os.environ.get("GUJI_SWAP_FIX_LIST"), bk, int(chapter) if str(chapter).isdigit() else 0, old["char"], ws_id=ws_id)
        notes.extend(_fx_notes)
    _shift_hold: set[str] = set()
    if merge:
        try:                                    # 圈号错位疑格（12-25）：整册新包按页批量扫，书文 □ 的不让包里的「宋」填进去
            _spd = pack_dir_of(ws, chapter) if ws is not None else None
            if _spd is not None:
                from .. import ai_hold as _AHS
                _shift_hold = _AHS.shift_suspect_cells(_spd)
                if _shift_hold:
                    notes.append(f"圈号错位疑 {len(_shift_hold)} 格（整理本＝机器首选＝宋、邻格整理本无字且机器读宋）：书文是 □ 的不拿包字填")
        except Exception as e_:  # noqa: BLE001
            notes.append(f"圈号错位疑扫描没做成（{type(e_).__name__}: {str(e_)[:80]}），换包不据此拦")
    chars = merge_chars(old["char"], new_char, rows, pending, prot_new, same, seats, norm, ai_hold, _block_new(ws_id, bk), True, strict, hold_report.get("auto") or frozenset(),
                        (hold_report.get("nonchar") or frozenset()),
                        recheck_hold,
                        (hold_report.get("nonuser") or frozenset()),
                        fix_ok, hold_report.get("unbacked_ai") or None, _shift_hold, blank_ok_list({ws_id}, bk) or None, backed_u=_backed_u(old["char"], ai_hold, hold_report.get("unbacked_ai")),
                        held_ruling=hold_report.get("stop_held_val") or {}, pair_hold=_pair_hold(ws_id, bk)) if merge else {}
    if merge and (_bo := blank_ok_list({ws_id}, bk)):
        _seen = {int(x["u"]) for _a, x in _chars(old["char"]) if isinstance(x.get("u"), int)}
        for _u in sorted(_bo):
            if _u not in _seen:
                print(f"  ⚠ --waive swap_blank_ok：u{_u} 在旧文本里找不到格，未放行", file=sys.stderr)
        for _r in chars.get("blank_ok_skip") or []:
            print(f"  ⚠ --waive swap_blank_ok：{_r[0]} {_r[3]}", file=sys.stderr)
    if merge and _put:
        _n2cell = {a: x for a, x in _chars(new_char)}
        for r in rows:
            o, n = r.get("old"), r.get("new")
            if o in _put and n in _n2cell:
                ch, ev, kh_ = _put[o]
                if n in prot_new and not kh_ and prot_new[n] != ch:
                    notes.append(f"保留清单 put_char {o}→{n}「{ch}」与人裁「{prot_new[n]}」不同：人裁优先，没落")
                    continue
                if _n2cell[n].get("c") != ch:
                    _n2cell[n]["c"] = ch
                    _n2cell[n].pop("lacuna", None)
                    _n2cell[n].pop("guess_c", None)
                    chars.setdefault("put_char", []).append((n, _och_get(old["char"], o), ch, ch))
    if merge and ws is not None:      # 异体分类器放行、用户没验收的格不落书文（pair_clf，CV4 12-24；名单 config/pair_clf_accepted.json 缺省空＝全未验收）
        _pc_why = None
        try:
            from ..machine_audit import pack_signals as _psig
            _pdc = pack_dir_of(ws, chapter)
            if _pdc is None:
                _pc_why = "本机没有这册新包产物（products/<册>/char_decide，也没有 GUJI_PRODUCTS_DIR 指到的）"
            else:
                _held_pc = hold_unaccepted_pair_clf(new_char, rows, old["char"], prot_new, _psig(_pdc.parent, _pdc.name, ws_id))
                if _held_pc:
                    chars["pair_clf_unaccepted"] = _held_pc
                    notes.append(f"异体分类器放行、用户未验收，{len(_held_pc)} 格包字不落、保书文现字：" + "、".join(f"{a}「{c}」" for a, _o, c in _held_pc[:8]))
        except Exception as _e:  # noqa: BLE001
            _pc_why = f"读包信号出错（{type(_e).__name__}: {_e}）"
        if _pc_why:       # 读不到就不放（GM2 12-25，CV4）：分不出哪些包字是分类器放行的，包字一律不落、保 □／现字并单列；--waive swap_gate_unread_ok=理由 才放行
            if unread_ok():
                notes.append(f"异体分类器未验收检查没做：{_pc_why}；--waive swap_gate_unread_ok 放行（{unread_ok()}）")
            else:
                _held_all = hold_all_pack_fills(new_char, rows, old["char"], prot_new)
                chars["pair_clf_unread"] = _held_all
                notes.append(f"⚠异体分类器未验收检查读不到（{_pc_why}）→ 按未验收处理：{len(_held_all)} 格包字不落、保书文现字或 □"
                             + ("：" + "、".join(f"{a}「{c}」" for a, _o, c in _held_all[:8]) if _held_all else "")
                             + "。装好包（GUJI_PRODUCTS_DIR）再跑，或 --waive swap_gate_unread_ok=理由 放行")
    _pe_block = None
    if merge and not strict and (_pe := pending_empty_note(pending)):
        notes.append(_pe)
        _pe_block = pending_empty_problem()
    if merge and not strict:
        from ..land_text import pending_in_scope
        ref_only: list = []
        _ol = set((hold_report.get("levels") or {})) | set(ai_hold or {}) | set(hold_report.get("stop_held") or {}) | set(hold_report.get("no_u_keys") or ())
        _ruled = {r["new"] for r in rows if r.get("new") and r.get("old") in _ol}
        fill_detail = []
        filled = fill_pending_blanks(new_char, pending_in_scope(pending, fill_pages) if isinstance(pending, dict) else pending, prot_new, seats, norm, ref_only,
                                     tops=pack_top_chars(ws, chapter), same=same, ruled=_ruled | _nc_ruled(ws, chapter, new_char), detail=fill_detail)
        if filled:
            chars["pending_first_choice"] = filled
        if ref_only:
            notes.append(f"待审首选字只有整理本对位／上下文、没有图像证据，{len(ref_only)} 格留 □ 挂待审：" + "、".join(f"{a}「{c}」" for a, c, _ in ref_only[:8]))
        # 「先核再填」清单（GM2 12-25）：清单里的 □ 格不自动填，包放行字、待审首选字都一样；对位同才填的格看整理本对位字
        from ..verify_fill import apply_verify_fill, read_verify_list
        _vl = read_verify_list(ws_id, chapter) if ws_id else {}
        if _vl:
            _vd: list = []
            _vh = apply_verify_fill(new_char, old["char"], _vl, pack_ref_chars(export, ws, bk) if (export and ws) else {}, prot_new, _vd)
            if _vh:
                chars["verify_before_fill"] = _vh
                _vs = {d["格"] for d in _vd}
                fill_detail[:] = [d for d in fill_detail if d.get("格") not in _vs]
                notes.append(f"先核再填清单：{len(_vh)} 格包字不落、留 □ 挂待审（{len(_vl)} 条清单）：" + "、".join(f"{a}「{n}」" for a, _o, n, _b in _vh[:8]))
    if merge:
        # 整列新包字与书文大面积不同（像整理本对位错位／读字整列跑偏，脉经 5:34:9）：保现字门已把这些格留住，但整列都变要单独报警，交 CV 看原因
        _held: dict[str, list[str]] = {}
        for _k in ("keep_text", "ai_hold", "protected_conflict", "recheck_keep", "ruling_not_user"):
            for _a, _cur, _nw, _out in chars.get(_k) or []:
                _m = re.match(r"^(\d+):(\d+):", _a)
                if _m and _cur not in (None, BLANK) and _nw not in (None, BLANK) and _cur != _nw and _a not in _held.get(f"{_m[1]}:{_m[2]}", []):
                    _held.setdefault(f"{_m[1]}:{_m[2]}", []).append(_a)
        _cols = {k: v for k, v in _held.items() if len(v) >= 4}
        if _cols:
            _msg = "；".join(f"{k} 列 {len(v)} 格" for k, v in sorted(_cols.items()))
            notes.append(f"⚠ 整列新包字与书文现字不同（≥4 格，像对位错位或读字整列跑偏，书文已保住，请 CV 查原因）：{_msg}")
            print(f"!! 整列新包字与书文大面积不同：{_msg}", file=sys.stderr)
            hold_report["col_alert"] = sorted(_cols)
    figs = {a for a, x in _chars(new_char) if x.get("fig") is not None}
    fig_over = {a: c for a, c in prot_new.items() if a in figs}
    if fig_over:      # 人裁过字、新包定为以图代字格（图形票）：格里只能是 □，字的说明在 fig；只报不停
        notes.append(f"以图代字格上原有人裁／手改字 {len(fig_over)} 格改为 □：" + "、".join(f"{a}「{c}」" for a, c in list(fig_over.items())[:8]))
    ledger_probs += ledger_check(new_char, {a: c for a, c in prot_new.items() if a not in figs}, same)
    conflicts = (chars.get("protected_conflict") or []) if merge else []
    # 人裁晚于包（包里还是机器旧字）：落字＝人裁＝book-text 现行字，文本一字不动——不算账不平，只列出来（Book 12-05，
    # SJ 史記 15 册 6 格 sheldon 12-04 ref3 批）。落字或现行字与人裁不同的冲突照旧拦。
    eq_ = same or (lambda p, q: p == q)
    settled = [(a, cur, n, c) for a, cur, n, c in conflicts
               if prot_new.get(a) and eq_(c, prot_new[a]) and eq_(cur, prot_new[a])]
    if settled:
        notes.append(f"新包旧字、人裁已在文本里 {len(settled)} 格（落字＝人裁＝现行，不改字，不算账不平）："
                     + "、".join(f"{a} 包「{n}」→人裁「{c}」" for a, _cur, n, c in settled[:8]))
    sk = {a for a, *_ in settled}
    ledger_probs += [f"{a} 新包「{n}」≠人裁／手改「{c}」（保留人裁，要人看）" for a, _, n, c in conflicts if a not in sk and a not in kh_new]
    if merge and _pend:
        # 保留清单 to_pending：书文是 □ 的格，合并想落的字这次不落、留 □（换包后由书线挂待审）；有字的格本来就保现字
        _oldc = {a: x for a, x in _chars(old["char"])}
        _held = []
        _by_u = {x.get("u"): x for _a, x in _chars(new_char) if x.get("u") is not None}
        for a in sorted(_pend):
            ox = _oldc.get(a)
            nx = _by_u.get(ox.get("u")) if ox else None
            if ox and nx and (ox.get("c") or "□") in PLACEHOLDER_SET and nx.get("c") not in PLACEHOLDER_SET:
                _held.append((a, nx.get("c")))
                nx["c"] = ox.get("c")
                if "lacuna" in ox:
                    nx["lacuna"] = ox["lacuna"]
        if _held:
            notes.append(f"保留清单 to_pending {len(_held)} 格是 □：包字不落、留 □：" + "；".join(f"{a}（包字「{c}」）" for a, c in _held[:10]))
    if merge and os.environ.get("GUJI_SWAP_MIXED_LIST", "").strip():
        # 混版整册包：合并（包字落到 □ 格等）可能又动了页单外的页——再换回旧书文，动了哪些格登记交补落线（页单外一格不变）
        try:
            from ..ops import pack_purity as _PPf
            _pgs = set(_PPf.load_page_list(os.environ["GUJI_SWAP_MIXED_LIST"].strip(), os.environ.get("GUJI_SWAP_MIXED_BOOK", "").strip() or None, chapter)["pages"])
            _before = {a: x.get("c") for a, x in _chars(new_char) if int(a.split(":")[0]) not in _pgs}
            mixed_keep_outside(old["char"], None, new_char, None, _pgs)
            _after = {a: x.get("c") for a, x in _chars(new_char) if int(a.split(":")[0]) not in _pgs}
            _undone = sorted((a, _after.get(a), _before.get(a)) for a in set(_before) | set(_after) if _before.get(a) != _after.get(a))
            if _undone:
                Path(out_dir or tempfile.gettempdir()).mkdir(parents=True, exist_ok=True)
                (Path(out_dir or tempfile.gettempdir()) / f"mixed_outside_landed_vol{int(chapter):02d}.tsv").write_text(
                    "书文格\t书文现字\t合并想落的字\n" + "".join(f"{a}\t{c}\t{n}\n" for a, c, n in _undone), encoding="utf-8")
                notes.append(f"混版页单外 {len(_undone)} 格合并想落字（包里的字，不是人裁），按页单外原样不落，已登记 mixed_outside_landed_vol{int(chapter):02d}.tsv 交补落线")
        except (OSError, ValueError, KeyError):
            pass
    cf.write_text(dumps(new_char), encoding="utf-8", newline="\n")
    try:                                   # 列首缺字（口径 F）：只告警、不拦；没有参校本印「未核」（GM2 12-24）
        from ..ops import head_gap_report as _HG
        if ws_id:
            _hg = _HG.head_gap_check(new_char, ws_id, str(int(chapter)) if str(chapter).isdigit() else str(chapter))
            notes.append(_HG.head_gap_line(_hg))
    except Exception as _e:                # noqa: BLE001
        notes.append(f"列首缺字：未核（{type(_e).__name__}: {_e}）")
    out_dir = Path(out_dir or tempfile.mkdtemp(prefix="swap-bt-"))
    out_dir.mkdir(parents=True, exist_ok=True)
    vol = int(chapter)
    rulings_migrated = None
    if migrate_rulings:       # {"store": RulingStore, "products": 新产物根, "batch": 批次, "write": bool}：按对照表给裁定追加迁移事件
        from .rulings_migrate import migrate
        rulings_migrated = migrate(rows, book or f"vol{int(chapter):02d}", migrate_rulings["store"], migrate_rulings["batch"],
                                   migrate_rulings["products"], write=bool(migrate_rulings.get("write")))
        n_mig = sum(1 for x in rulings_migrated if x["结果"] == "迁")
        if n_mig:
            notes.append(f"裁定迁移 {n_mig} 条（{'已写' if migrate_rulings.get('write') else '干跑'}）；改完要显式 force 重放 seed_admit")
    _fd = locals().get("fill_detail") or []
    if _fd:     # 12-25 CV0／A20：每次换包出填字清单（册、格、u、字、卡号），列头同保留清单，整份交 GUJI_SWAP_KEEP_LIST 重跑就把这些格留回 □（action=drop_new→new_blank）
        _ff = out_dir / f"fill_first_choice_vol{vol:02d}.tsv"
        _ff.write_text("册\t格号\tu\t填的字\t卡号\t来源\n" + "".join(f"{vol:02d}\t{d['格']}\t{d['u']}\t{d['字']}\t{d['卡号']}\t{d['来源']}\n" for d in _fd), encoding="utf-8")
        _fk = out_dir / f"fill_first_choice_vol{vol:02d}.keep.tsv"      # 保留清单格式：整份（或挑行）交 GUJI_SWAP_KEEP_LIST 重跑，这些格就留回 □（单独撤回）
        _fk.write_text("# u\t新格键\t理由\tkeep_human\taction\t依据\n" + "".join(f"{d['u']}\t{d['格']}\t撤回换包填的首选字（卡 {d['卡号']}）\t\tkeep_cur\t\n" for d in _fd), encoding="utf-8")
        notes.append(f"待审首选字填 □ {len(_fd)} 格（只认字形库首位；卡保持开、不当放行依据），清单 {_ff.name}；要单独撤回交 {_fk.name} 的行给 GUJI_SWAP_KEEP_LIST 重跑")
    kt = (chars.get("keep_text") or []) if merge else []
    if kt:      # 书文有字、没有生效逐格裁定、包是另一字：保书文。清单随干跑报告出（GM2 12-23，I2/B6 缺口①：直接改过书文又没写裁定的格，换包前要看得见）
        ktf = out_dir / f"keep_text_vol{vol:02d}.tsv"
        ktf.write_text("格号\t书文现字\t新包字\t结果\n" + "".join(f"{a}\t{cur}\t{n}\t保书文\n" for a, cur, n, _c in kt), encoding="utf-8")
        notes.append(f"书文有字、没有生效逐格裁定、新包是另一字：{len(kt)} 格已保书文，清单 {ktf.name}（直接改过书文又没写裁定的格会在这里；要改的先补带 u 的裁定）")
        _pairs = collections.Counter((cur, n) for _a, cur, n, _c in kt)
        notes.append(f"保书文的 {len(kt)} 格按字对成 {len(_pairs)} 组（待审按组攒，不一格一张）：" + "；".join(f"{c}→{n}×{k}" for (c, n), k in _pairs.most_common(10)))
    _nck = (chars.get("nonchar_keep") or []) if merge else []
    if _nck:    # 用户本人答过无字／非字／认不出、书文 □、新包有字：已保 □，不填（保护一直开，GM2 12-28）；固定单列，GM4 上线前按册看这一栏，不为 0 的册不真换
        _nf = out_dir / f"nonchar_keep_vol{vol:02d}.tsv"
        _unr = hold_report.get("nonchar_unrec") or frozenset()
        _nf.write_text("格号\t书文现字\t新包字\t类\t结果\n" + "".join(f"{a}\t{cur or '□'}\t{n}\t{'认不出' if a in _unr else '无字/非字/损坏'}\t保□（用户本人答过）\n" for a, cur, n, _c in _nck), encoding="utf-8")
        notes.append(f"其中认不出类 {sum(1 for a, *_r in _nck if a in _unr)} 格、无字／非字／损坏类 {sum(1 for a, *_r in _nck if a not in _unr)} 格（认不出的保 □ 也要有开着的卡，没卡的要补卡并按册报数）")
        notes.append(f"人裁无字、新包有字 {len(_nck)} 格：已保 □ 不填，清单 {_nf.name}；这些格要有开着的待审卡，卡上写明用户答过什么")
    _nck_nocard: list[str] = []
    _nck_card_known = False
    if _nck and ws_id:      # 保住 □ 的格要有开着的待审卡（GM4 12-28）：读中心库 pending_live，没卡的单列清单、数进结果字段（nonchar_keep_no_card），读不到就明说
        try:
            _nck_nocard = nonchar_cells_without_card(ws_id, vol, old["char"], [a for a, *_r in _nck])
            _nck_card_known = True
        except Exception as e:  # noqa: BLE001
            notes.append(f"保 □ 的 {len(_nck)} 格有没有开着的待审卡：读不到中心库（{type(e).__name__}），没核")
        if _nck_card_known:
            _cf = out_dir / f"nonchar_keep_no_card_vol{vol:02d}.tsv"
            if _nck_nocard:
                _cf.write_text("格号\n" + "".join(f"{a}\n" for a in _nck_nocard), encoding="utf-8")
            notes.append(f"保 □ 的 {len(_nck)} 格里没有开着待审卡的 {len(_nck_nocard)} 格" + (f"（清单 {_cf.name}，要补卡）" if _nck_nocard else "（都有卡）"))
    _ua = (chars.get("ai_unbacked") or []) if merge else []
    if _ua:     # 书文 □、新包字是没依据的 AI 字：已保 □。包里这些格没有待审卡（cv 把 AI 钉直接放行），要补依据（basis-supplement）或另出待审（GM2 12-25）
        uaf = out_dir / f"ai_unbacked_vol{vol:02d}.tsv"
        uaf.write_text("格号\t书文现字\t新包字(无依据AI字)\t结果\n" + "".join(f"{a}\t{cur or '□'}\t{n}\t保□\n" for a, cur, n, _c in _ua), encoding="utf-8")
        notes.append(f"⚠ 没依据的 AI 字 {len(_ua)} 格（书文 □、新包字来自无 basis_class 的 AI 事件、无人裁／读者票）：已保 □、不落，清单 {uaf.name}；包里无待审卡，补依据或另出待审后下次换包再落")
    for _k, _fn in (("pair_clf_unread", "pair_clf_unread"), ("pair_clf_unaccepted", "pair_clf_unaccepted")):
        _lst = (chars.get(_k) or []) if merge else []
        if _lst:        # 异体分类器未验收／闸读不到包信号而保住的格：单列清单，别丢（GM2 12-25）
            _lf = out_dir / f"{_fn}_vol{vol:02d}.tsv"
            _lf.write_text("格号\t书文现字\t被挡的包字\n" + "".join(f"{a}\t{o or '□'}\t{c}\n" for a, o, c in _lst), encoding="utf-8")
            notes.append(f"{_fn} {len(_lst)} 格清单 {_lf.name}")
    _mv = {**(hold_report.get("reader_val") or {}), **(hold_report.get("member_val") or {})}
    if merge and _mv:
        # 会员（网站）最新点的字与书文现字不同：不算放行依据（CV0 12-24 只认用户本人），单列进待核，别丢
        _oc = {a: x.get("c") for a, x in _chars(old["char"])}
        _diff = [(a, _oc.get(a), v) for a, v in _mv.items() if _oc.get(a) not in (None, v)]
        if _diff:
            mvf = out_dir / f"member_vs_text_vol{vol:02d}.tsv"
            mvf.write_text("旧格号\t书文现字\t会员票字\n" + "".join(f"{a}\t{c}\t{v}\n" for a, c, v in sorted(_diff)), encoding="utf-8")
            notes.append(f"网站票（会员已确认、或读者／用户本人还没收单）的字与书文现字不同 {len(_diff)} 格：换包不替它落、不算换字依据，书文不动，清单 {mvf.name}，要落靠 land-web／待审")
    tsv = out_dir / f"old_new_cells_vol{vol:02d}.tsv"
    tsv.write_text(table_tsv(rows, vol, old["punct"], old["entity"]), encoding="utf-8")
    ra = remap_lib.load_ra(repo)
    pf, ef = vdir / f"{chapter}.punct.json", vdir / f"{chapter}.entity.json"
    punct, entity = _load(pf), _load(ef)
    blanked = blanked_cells(chars) if merge else _edited_cells(old["char"], new_char, rows)   # 收单（merge=False）：改了字的格，校验字都要跟（含 〓→字，GM4 12-01 殿本 41 册 62:2:5）
    if blanked:
        try:
            import original_version as OV  # noqa: E402  load_ra 已把 book-text scripts 放进 sys.path；读序与挪锚同一口径
            old_slots = OV.char_slots(old["char"])
        except (ImportError, AttributeError):
            old_slots = [(a, x.get("c")) for a, x in _chars(old["char"])]
        sync = sync_check_chars(old_slots, new_char, rows, blanked, punct, entity)
        if sync["punct"] or sync["entity"]:
            notes.append(f"改字的格（收单人裁／以图代字／占位 〓／认不出的字）：标点 pre_char 跟改 {sync['punct']} 处，"
                         f"专名 text 跟改 {sync['entity']} 处")
        if sync["review"]:
            notes.append(f"专名含□待复核 {len(sync['review'])} 条：" + "；".join(f"{i} {t}" for i, t in sync["review"]))
    skip_dropped = drop_on_pages(punct, entity, old["char"], _text_skip_gone_pages(bk, new_char))
    if skip_dropped:      # 不出正文的页（#1763）：页上的标点、专名随页删（删前删后同口径比，守卫不报条数变）；清单写 text_skip_dropped_*.tsv
        n_p = sum(1 for r in skip_dropped if r[0] == "punct")
        n_e = sum(1 for r in skip_dropped if r[0] == "entity")
        n_x = len(skip_dropped) - n_p - n_e
        notes.append(f"不出正文的页上标点 {n_p} 处、专名 {n_e} 条随页删" + (f"；跨过这几页的专名 {n_x} 条没删，要人看" if n_x else ""))
        (out_dir / f"text_skip_dropped_vol{vol:02d}.tsv").write_text(
            "层\t条目\t锚\t内容\n" + "".join("\t".join(map(str, r)) + "\n" for r in skip_dropped), encoding="utf-8")
    res = remap_lib.run(ra, chapter, new_char, punct, entity, ra.load_cells(str(tsv)))
    from ..formats.layer_u import a_to_u, restamp_moved
    a2u = a_to_u(new_char)       # 新 char 上了 u：挪了锚点的条目把 u 跟到新格（punct／entity v0.4 以 u 为准，免得 key 与 u 打架）
    restamp_moved(punct, res["punct"], "punct", a2u)
    restamp_moved(entity, res["entity"], "entity", a2u)
    _rean = reanchor_by_u(res["entity"], new_char)
    if _rean:
        notes.append(f"专名按 u 挪到新格（校验字里的 □ 被新包补了字）{len(_rean)} 条：" + "；".join(_rean[:8]))
    problems = guard(punct, res["punct"], entity, res["entity"], old["char"], rows)
    if _pe_block:
        problems.append(_pe_block)
    problems.extend(_fx_errs)
    for _e in _drop_errs:
        problems.append("保留清单 " + _e)
    for _e in _blank_errs:
        problems.append("保留清单 " + _e)
    _ml = os.environ.get("GUJI_SWAP_MIXED_LIST", "").strip()
    if merge and _ml:        # 混版整册包（GUJI-868）：只有页单里的页允许与旧书文不同，名单外的页必须逐格不变
        try:
            from ..ops import pack_purity as _PP
            _pl = _PP.load_page_list(_ml, os.environ.get("GUJI_SWAP_MIXED_BOOK", "").strip() or None, chapter)
            _bad = mixed_outside_changes(rows, set(_pl["pages"]))
            notes.append(f"混版页单 {_pl['file']}（sha256 {_pl['sha256'][:12]}…）本册 {len(_pl['pages'])} 页允许变动")
            if _bad:
                problems.append(f"页单外的页有变动 {len(_bad)} 格（混版整册包只允许页单里的页变，名单外必须与旧书文逐格一样）："
                                + "；".join(_bad[:8]))
        except (OSError, ValueError) as _e:
            problems.append(f"GUJI_SWAP_MIXED_LIST 读不了（{_e}）：不换")
    if merge and ws is not None:      # 排除名单清空旧字（GM2 12-24，三国志 15 col1 欽定四庫全書）：旧书文有字、新包有格却被 pipeline 排除名单排掉
        try:
            from . import excluded_check as _EX
            _pd = pack_dir_of(ws, chapter)
            if _pd is None:
                if unread_ok():
                    notes.append(f"排除名单检查没做：本机没有这册新包产物；--waive swap_gate_unread_ok 放行（{unread_ok()}）")
                else:
                    problems.append("排除名单检查读不到新包产物（products/<册>/char_decide，或 GUJI_PRODUCTS_DIR 指的目录）：不换；装好包再跑，或 --waive swap_gate_unread_ok=理由 放行")
            else:
                _exg = _EX.excluded_lost(rows, _EX.load_excluded(_pd))
                _bad, _ok, _hum = _EX.summarize(_exg)
                if _hum:
                    notes.append(f"人点的排除、旧书文有字 {len(_hum)} 列（重跑后这些格不出字，换包会丢，请书线核）：" + "；".join(_hum[:8]))
                if _ok:
                    notes.append("排除名单清空旧字，已点名放行：" + "；".join(_ok[:8]))
                if _bad:
                    problems.append(f"排除名单清空旧字 {len(_bad)} 列（旧书文有字、新包切分层有格，却被 pipeline 排除名单排成不出字，"
                                    "整列会丢）：" + "；".join(_bad[:8]) + "。先改排除名单（crop_exclusions）重算；"
                                    "确认该列本来就不要，--waive swap_excluded_ok=\"页:列=理由\" 点名放行")
        except Exception as _e:  # noqa: BLE001 —— 检查本身出错：不放（GM2 12-25），要放行写理由
            if unread_ok():
                notes.append(f"排除名单检查出错没做完：{type(_e).__name__}: {_e}；--waive swap_gate_unread_ok 放行（{unread_ok()}）")
            else:
                problems.append(f"排除名单检查出错没做完（{type(_e).__name__}: {_e}）：不换；修好再跑，或 --waive swap_gate_unread_ok=理由 放行")
    mc = [r for r in rows if r.get("merge_conflict")]
    if mc:       # 并号字不同（旧格有真字、并进别字／空格，12-22 汉书 29/15）：旧格按删算；这里列出来，进待核清单，别当同格悄悄换掉
        problems.append(f"并号字不同 {len(mc)} 格（旧格有字、并进的新格是别的字或空，旧字会丢）：" + "；".join(f"{r['old']}{r['oc']}（{r['note']}）" for r in mc[:8]))
    if ai_hold_missing:
        problems.append("AI 级定字裁定读不到（中心库不可达或读失败）：该册不换、旧文本保持，待对账；"
                        "那样换会把已落的 AI 字悄悄改回旧包的字（史記 42 u2874）。恢复后重换；要强行换设 --waive swap_no_ai_hold_reason=<理由>")
    if merge and not norm and not _waive.reason("swap_no_norm_reason") and not _waive.reason("swap_allow_empty_codepoints") and not _declared:
        problems.append("本书码位归一表读不到（config/codepoints.yaml、book_defaults.yaml、books/<册>.yaml 都没有 codepoints）：不换，免得 别／別 这类只差码位的格被当成改字或落成非规范字形（康熙 03:61:4:15b，GM2 12-22）。"
                        "确认本书确实没有码位表再设 --waive swap_no_norm_reason=<理由>")
    if human_missing and require_human:
        problems.append("1.x 册要核人裁账，但取不到人裁事件（没装 cv 或没有事件目录）")
    needs_review: list[str] = []
    if ledger_probs and soft_ledger:
        # 收单（merge=False）只改这次人裁定的格；别的格上本来就有的「落字≠人裁／手改」不拦整册，
        # 列出来交项目看图／看前后文确认（用户 11-23：要看图或前后文的不由总管定，反馈给项目；按规则写程序）
        needs_review, ledger_probs = ledger_probs, []
        notes.append(f"人裁账不平 {len(needs_review)} 格，不拦本次收单，交项目确认")
    exempt_us: set[int] = set()
    try:
        from ..cell_ref import _ledger
        led_ = _ledger(bk)
        if led_ is not None and led_.exists:
            exempt_us = {u for u, w in led_.retired_why().items() if w == LEFT_SOLO_WHY}
    except Exception:  # noqa: BLE001 —— 读不到账＝不豁免（照旧拦）
        pass
    ref_chars = pack_ref_chars(export, ws, bk) if (export and ws and merge) else {}
    col_ref_len = pack_col_ref_len(export, ws, bk) if (export and ws and merge) else {}
    lost, lost_soft = lost_chars(rows, new_char, split=True, exempt_us=exempt_us, ref_chars=ref_chars, col_ref_len=col_ref_len)
    _allow = delete_allow()
    if _allow and merge:
        lost, lost_soft = _drop_allowed(list(lost), _allow), _drop_allowed(list(lost_soft), _allow)
        notes.append("单格放行删有字格（依据）：" + "；".join(f"{c}＝{w}" for c, w in _allow.items()))
    _mc = merge_cells(rows, new_char) if merge else []
    if _mc:
        _mk = {m["cell"] for m in _mc}
        _mo = merge_allow()
        _mo.update(_allow)
        _half = [m for m in _mc if m["status"] == "half"]
        _ok = [m for m in _mc if m["status"] == "merged"]
        _need = [m for m in _ok if not any(m["cell"].startswith(c) for c in _mo)]
        # 并格单列：不再混在「正文字被删」里；已并成整字的凭图证放行，保留格还是半边字的照拦
        _ck = lambda t: (re.match(r"[0-9:ab.\-]+", t) or [t])[0]  # noqa: E731 —— 清单项「格号「字」…」取格号
        lost = [t for t in lost if _ck(t) not in _mk]
        lost_soft = [t for t in lost_soft if _ck(t) not in _mk]
        if _ok:
            notes.append(f"并格 {len(_ok)} 格（两半格并成一个字，保留格现字已是并出的整字）：" + "；".join(
                f"{m['cell']}「{m['old_c']}」并入 {m['target']}「{m['target_c']}」" + (f"＝{next(w for c, w in _mo.items() if m['cell'].startswith(c))}" if m not in _need else "") for m in _ok[:12]))
        if _need:
            problems.append(f"并格 {len(_need)} 格要图证（两半格并成一个字，保留格已是整字；--waive swap_merge_ok=\"格=图证\" 逐格放行）：" + "；".join(
                f"{m['cell']}「{m['old_c']}」并入 {m['target']}「{m['target_c']}」" for m in _need[:8]))
        if _half:
            lost = list(lost) + [f"{m['cell']}（并格但保留格 {m['target']} 现字「{m['target_c']}」还是半边字／空，只删不改，书文会留半边字；先把保留格改成整字）" for m in _half]
    if merge:
        _hp = half_pairs(rows, new_char)
        _hok = half_allow()
        _hneed = [h for h in _hp if not any(h["cell"].startswith(c) for c in _hok)]
        if _hp and len(_hp) > len(_hneed):
            notes.append("两半并一字已点名放行：" + "；".join(f"{h['cell']}＝{w}" for h in _hp for c, w in _hok.items() if h["cell"].startswith(c)))
        if _hneed:
            problems.append(f"两半并一字 {len(_hneed)} 处（删掉有字的半边格，邻格书文还是另一字、新包是整字，换后书文会留半边字；由书线按整理本／参校本定整字，"
                            f"和换页同批写；--waive swap_half_ok=\"格=依据\" 点名放行）：" + "；".join(
                                f"{h['cell']}「{h['old_c']}」删，邻格 {h['neighbor']}→{h['target']} 书文「{h['target_c']}」≠包字「{h['pack_c']}」" for h in _hneed[:8]))
    # 有字格被删／有字变空（孤儿格）：整册放行 swap_allow_char_delete **不管这类**，只认逐格 --waive swap_delete_ok="格号=依据"（GM2 12-28：汉书 12 册
    # 换包删了 5 个有字格没人看见，整册放行把这几条一起带过去了）。整册放行只管下面的「正文字被删（同列≥3／同页≥4）」「整列被切没了」两条。
    _orph_items: list[str] = []
    if merge:
        _seen = {t.split("（")[0] for t in list(lost) + list(lost_soft)}
        _moved: list[str] = []
        _orph = _drop_allowed([t for t in orphan_cells(rows, exempt_us, new_char, _moved) if t not in _seen], _allow)
        notes.extend(f"挪位（并入邻格同字，自动认）：{t}" for t in _moved)
        _orph_items += [f"{t}（有字格不删，进孤儿格清单）" for t in _orph]
        _blank = _drop_allowed(char_to_blank(rows, old["char"], new_char, prot_new), _allow)
        _unc = hold_report.get("nonchar") or frozenset()          # 用户本人判「无字」的旧格：不自动豁免（总管 12-28），只在清单里标出，方便书线逐格放行
        _orph_items += [orphan_blank_label(t, _unc) for t in _blank]
        if lost_soft:
            # 全书（总管 12-22，汉书01线通则 4）：有字的格不删，零星档也拦、进孤儿格清单；只有书文是 □／占位的格才删
            _orph_items += [f"{t}（有字格不删，进孤儿格清单）" for t in lost_soft]
            lost_soft = []
        if _orph_items:
            problems.append(f"有字的旧格被删或变空 {len(_orph_items)} 格（不是丢正文就是挪位：先看图，字挪到别格的也要逐格确认；整册放行 swap_allow_char_delete 不管这类，"
                            f"逐格 --waive swap_delete_ok=\"格号=依据\"；全清单见 {out_dir}/swap_orphan_cells.txt）：" + "；".join(_orph_items[:12]))
            try:
                (out_dir / "swap_orphan_cells.txt").write_text("\n".join(_orph_items) + "\n", encoding="utf-8")
            except OSError:
                pass
    if lost_soft and merge and not ref_chars and not _waive.on("swap_allow_char_delete"):
        # v0.8.78（总管 12-22）：读不到整理本对位数据时，有删格就拦、记待对账（没有整理本的书另记这个原因，交人看）；放行要写 --waive swap_allow_char_delete=1＋理由
        # 0.8.81（GM4 干跑）：并进同一张「正文字被删」清单一次列全，不再另起一条被截成第一条（168:7:1 因此漏列）
        notes.append("读不到整理本对位数据（没有整理本、产物包不可读或没有 plan.json）：零星删格也按硬拦列出，核不了是否丢正文")
        lost = list(lost) + [f"{t}（无整理本对位数据）" for t in lost_soft]
        lost_soft = []
    if lost_soft:
        notes.append(f"换包删了 {len(lost_soft)} 个零星旧格上的字（多为旧包噪点格；交书线看图确认没丢正文）：" + "；".join(lost_soft[:12]))
    emptied = emptied_columns(old["char"], new_char)
    if emptied and not _waive.on("swap_allow_char_delete"):
        problems.append(f"整列被切没了 {len(emptied)} 列（多半是版式把正文题名列当版心；旧文本不动）：" + "；".join(emptied[:8]))
    if lost and not _waive.on("swap_allow_char_delete"):
        problems.append(f"正文字被删 {len(lost)} 格（同列≥3 或同页≥4 格没了，多半新包少切；旧文本不动）：" + "；".join(lost[:8]))
    if ledger_probs:
        problems.append(f"人裁账不平 {len(ledger_probs)} 格：" + "；".join(ledger_probs[:8]))
    gate = None
    if merge:
        _hc = [re.match(r"^[0-9:ab]+", x)[0] for x in ledger_probs if re.match(r"^[0-9:ab]+", x)]
        _backed = {a: r for a, r in (ai_hold or {}).items() if a not in (hold_report.get("auto") or ())}
        gate = swap_change_gate(rows, old["char"], new_char, prot_new, _published(vdir, chapter), human_touched=len(ledger_probs), human_cells=_hc,
                                backed=_backed, zero_unbacked=bool(strict))
        if gate["need_signoff"]:
            _so = os.environ.get("GUJI_SWAP_BACKED_SIGNOFF", "").strip()
            if _so:
                notes.append(f"有依据字变字 {len(gate['backed'])} 格，按签认放行：{_so}")
            else:
                problems.append(f"换包量闸：有依据（人裁／读者票／看图确认）的字变字 {len(gate['backed'])} 格要书线签认整表（swap_char_changes.tsv）；"
                                f"旧文本不动，签认后设 GUJI_SWAP_BACKED_SIGNOFF=<签认记录>")
        (out_dir / "swap_char_changes.tsv").write_text(
            "旧格\t新格\t旧字\t新字\t依据\n" + "".join("\t".join(x) + "\n" for x in gate["listing"]), encoding="utf-8")
        _cw, _mw = _waive.reason("swap_change_waive"), _waive.reason("swap_mass_waive")
        _hw = _waive.reason("swap_human_waive")
        notes.extend(f"换包量闸：{t}" for t in gate["notes"])
        for t in gate["problems"]:
            if _cw:
                notes.append(f"换包量闸（按理由放行：{_cw}）：{t}")
            else:
                problems.append(f"换包量闸：{t}；旧文本不动，逐个看图后设 --waive swap_change_waive=<理由> 再换")
        _aw = _waive.reason("swap_add_waive")
        for t in gate["stops"]:
            if t.startswith("[新增格]"):
                if _aw:
                    notes.append(f"换包量闸新增格停换线（按核对记录放行：{_aw}）：{t}")
                else:
                    problems.append(f"换包量闸停换线：{t}；旧文本不动，放行设 --waive swap_add_waive=<整页字序＝包且图上确有的核对记录>（不被 MASS_WAIVE 带过）")
            elif _mw:
                notes.append(f"换包量闸停换线（按理由放行：{_mw}）：{t}")
            else:
                problems.append(f"换包量闸停换线：{t}；旧文本不动，要强换设 --waive swap_mass_waive=<理由>")
        if gate["human"]:
            _named = {c.strip() for c in _hw.split("=", 1)[0].split(",")} if "=" in _hw else set()
            if _hw and "=" in _hw and set(_hc) <= _named and _hw.split("=", 1)[1].strip():
                notes.append(f"换包量闸（人裁格被改，按点名放行：{_hw}）：{gate['human'][0]}")
            else:
                problems.append(f"换包量闸：{gate['human'][0]}；旧文本不动；要放行须设 --waive swap_human_waive=<格号,格号=理由>，点名每一格")
    review = [r for r in res["report"] if r[0] == "entity-复核"]
    grown = _grow_spans(res["entity"], new_char, rows, res["report"])
    review += grown
    done = {(g[1], g[2]) for g in grown}
    left = [r for r in res["report"] if r[0] in ("punct", "entity") and (r[1], r[2]) not in done]
    dropped_empty = drop_punct_on_emptied_pages(res["punct"], new_char)
    if dropped_empty:
        notes.append(f"新包把这些页切成空页，旧杂格上的标点 {len(dropped_empty)} 处随格作废：" + "；".join(f"{a}「{c}」" for _, a, c in dropped_empty[:8]))
    refreshed = refresh_entity_placeholders(res["entity"], new_char)
    if refreshed:
        notes.append(f"专名里的占位符在新包有了字，文字刷新 {len(refreshed)} 条：" + "；".join(f"{i} {a}→{b}" for i, a, b in refreshed[:8]))
    followed = follow_u_punct(res["punct"], new_char)
    if followed:
        notes.append(f"标点按 u 跟到新格号 {len(followed)} 处（交书线看图确认）：" + "；".join(f"#{i} {a}→{b}「{c}」" for i, a, b, c in followed[:8]))
    left, retargeted = _retarget_left_punct(res["punct"], new_char, left, rows)
    moved_breaks = _breaks_follow_headings(res["punct"], new_char, rows)     # 删格后断段挂前一真格（上一行）之后再跟标题走，否则整页新增格插在中间时挪不到
    if not problems:
        sys.path.insert(0, str(repo / "scripts"))
        import original_version as OV  # noqa: E402  book-text 自己的读写，保持排版
        if res["punct"] is not None:
            OV.dump_json(str(pf), res["punct"])
        if res["entity"] is not None:
            OV.dump_json(str(ef), res["entity"])
    (out_dir / f"left_vol{vol:02d}.tsv").write_text(
        "层\t条目\t旧锚\t新锚\t内容\t原因码｜说明\n" + "".join("\t".join(map(str, r)) + "\n" for r in left), encoding="utf-8")
    return {"fill_detail": list(locals().get("fill_detail") or []), "ok": not problems, "problems": problems, "needs_review": needs_review, "counts": table_counts(rows), "breaks_moved": moved_breaks,
            "notes": notes, "人裁无字_新包有字": len(_nck), "nonchar_keep_no_card": (len(_nck_nocard) if _nck_card_known else None), "nonchar_keep_unrec": len([1 for a, *_r in _nck if a in (hold_report.get("nonchar_unrec") or frozenset())]), "human_pre": human_pre, "protected": len(prot_new),
            "chars": {k: len(v) for k, v in chars.items()}, "char_detail": chars,
            "remap": {"moved": res["moved"], "left": res["left"]}, "table": str(tsv),
            "left": left, "review": review, "retargeted": retargeted, "rulings_migrated": rulings_migrated,
            "text_skip_dropped": skip_dropped, "gate": (gate or {}).get("stats"),
            "drop_new": [a for a, _ in _dropped]}


_PRIVATE_ID_RE = re.compile(r"\bmember:[A-Z0-9]{8}\b|\banon:[0-9a-f]{12,}")


def private_ids_in(vdir, ch: str) -> list[tuple[str, int]]:
    """book-text 是公开仓：这一章的 json 里有会员号（member:XXXXXXXX）、匿名号（anon:十六进制）就报 (文件名, 条数)。
    只报条数、不返回号的值，免得进日志。"""
    out = []
    for f in sorted(Path(vdir).glob(f"{ch}.*.json")):
        try:
            n = len(_PRIVATE_ID_RE.findall(f.read_text(encoding="utf-8")))
        except OSError:
            continue
        if n:
            out.append((f.name, n))
    return out


def reconcile_char_cord(vdir, ch: str, drop_new=(), scope_pages=None) -> tuple[list[str], list[str]]:
    """换包落完后 char 与 cord 的格集必须一致（康熙 03 12-23：drop_new 只去了 char，cord 还留着 37:2:2）。
    cord 里多出来的格只有在 drop_new 名单上才就地去掉（写回 cord）；其余不一致（cord 多格、char 缺框）一律报错。
    返回 (去掉的格, 错误)。"""
    from ..formats.guji_char_cord import dumps
    cf, hf = Path(vdir) / f"{ch}.cord.json", Path(vdir) / f"{ch}.char.json"
    cord, char = _load(cf), _load(hf)
    if not cord or not char:
        return [], []
    ck = {c["a"] for p in char.get("pages", []) for col in p.get("columns", []) for c in col.get("cells", [])}
    ok = [c["a"] for p in cord.get("pages", []) for c in p.get("cells", [])]
    extra = sorted(set(ok) - ck)
    miss = sorted(ck - set(ok))
    dn = set(drop_new)
    gone = [a for a in extra if a in dn]
    if gone:
        drop_cord_cells(cord, set(gone))
        cf.write_text(dumps(cord), encoding="utf-8", newline="\n")
    errs = []
    rest = [a for a in extra if a not in dn]
    if scope_pages:
        def _in(a):
            try:
                return int(str(a).split(":")[0]) in scope_pages
            except ValueError:
                return True
        _out = [a for a in rest + miss if not _in(a)]
        if _out:
            print(f"   ⚠ 范围外页 char/cord 格集不一致 {len(_out)} 个（存量，不拦）：{_out[:10]}", file=sys.stderr)
        rest = [a for a in rest if _in(a)]
        miss = [a for a in miss if _in(a)]
    if rest:
        errs.append(f"cord 有 {len(rest)} 个格 char 里没有：{rest[:10]}")
    if miss:
        errs.append(f"char 有 {len(miss)} 个格 cord 里没有框：{miss[:10]}")
    if len(ok) != len(set(ok)):
        errs.append("cord 里有重复的格键")
    return gone, errs


_LACUNA_RE = re.compile(r"□→(.)")


def _prev_in_column_mapped(rows: list, old: str, slots: dict) -> str | None:
    """⑫ 的判定：old 之前同页同列、行号最大的旧格里，最近一个在新版有对应格的；它与 old 之间的旧格须全是被删的。返回它在新版的格号（新文本里要有）。"""
    ko = _cell_key(old)
    if not ko:
        return None
    cand = []
    for r in rows:
        k = _cell_key(r.get("old") or "")
        if k and k[:2] == ko[:2] and k < ko:
            cand.append((k, r))
    if not cand:
        return None
    cand.sort(key=lambda t: t[0])
    k, r = cand[-1]
    for k2, r2 in reversed(cand):          # 从近到远：全是删的就往前找，遇到有对应格的停
        if r2.get("new"):
            return r2["new"] if r2["new"] in slots else None
        if r2.get("kind") != "删":
            return None
    return None


def _retarget_left_punct(punct: dict | None, new_char: dict, left: list, rows: list | None = None) -> tuple[list, list]:
    """remap 挪不了的标点里，两种情形可以确定地迁到新锚，不必整册卡住（bump punct 要锚点全对得上才升版）：
    ① 旧校验字是 □、新包识出了字（原因码 ANCHOR_MISS｜校验字变了…□→X）：锚点不变（表里有新锚就用新锚），校验字改成 X；
    ② 旧格被劈成 <旧锚>a、<旧锚>b…（原因码 ADD_DEL｜旧格无对应）：挂到最后一个新格；
    ③ 旧锚是 NNb（劈开的后半）、新包把 NNa／NNb 合回了一格 NN：挂到 NN（11-17 全唐文 010 的 92:2:14b）。
    ④ 旧格是整列末尾多出来、被删掉的格（列框钉后少一格，如殿本 82:147:3:9）：标点的校验字 ＝ 同列前一旧格在新版对应的末格的字
       （字序按图改过、整体前移了一格）→ 挂到那个新末格（12-03 82 册 147:3）。
    ⑧ 旧锚是劈开的 NNa／NNb、对照表（按 u）已把它指到合回的新格 NN，只是校验字变了：挂到 NN、刷新校验字。
    ⑤ 被删格后的 after 断段、前一真格后已有断段：重复，去掉；⑦ 前一真格后还没有：挂到前一真格之后（两者间旧格全被删，读序位置不变）。
    ⑨ 被删格上的 after 句读、这格的 u 已并进前一真格（残片并入）且两者间旧格全被删：挂到那格之后。
    ⑩ 被删格与前一旧格在新包合成一格、新格号恰好等于被删格的旧格号（旧 NN 删、旧 NN−1 改号成 NN）：锚点键不变，
       after 标点挂在合并格之后，校验字、u 刷成新格的（断段直接迁；句读要被删格的 u 并入那格；同格已有同类重复的断段去掉）。
    迁之前核新文本里真有这个锚点、且字对得上；核不过的仍留在 left（人工清单）。
    返回 (剩下的 left, 已迁清单[(层, 条目, 旧锚, 新锚, 新校验字, 情形)])。就地改 punct。"""
    if not punct or not left:
        return left, []
    from ..formats.layer_u import a_to_u, restamp_punct
    slots = _slots_any(new_char)
    a2u = a_to_u(new_char)
    ps = punct.get("punctuations") or []
    rest, done, drop_idx = [], [], set()
    for row in left:
        layer, ent, old, new, _content, why = (list(row) + [""] * 6)[:6]
        i = int(ent.lstrip("#")) if layer == "punct" and ent.lstrip("#").isdigit() else None
        p = ps[i] if i is not None and i < len(ps) else None
        if (p is None or p.get("anchor") != old) and i is not None:
            # 报告里的 #序号 是 remap 之前的；remap 删过标点后序号错位（后汉书 04：差 2），按（锚点＋标点）唯一找回
            cand = [j for j, q in enumerate(ps) if q.get("anchor") == old and (q.get("mark") == row[4] or repr(q.get("mark"))[1:-1] == row[4])]
            if len(cand) == 1:
                i = cand[0]
                p = ps[i]
        if p is None or p.get("anchor") != old:
            rest.append(row); continue
        m = _LACUNA_RE.search(why)
        if m and "ANCHOR_MISS" in why and p.get("pre_char") == "□":
            a = new or old
            if slots.get(a) == m.group(1):
                p["anchor"], p["pre_char"] = a, m.group(1)
                restamp_punct(p, a2u)
                done.append((layer, ent, old, a, m.group(1), "□识出字")); continue
        if "ANCHOR_MISS" in why and (not new or new == old) and old in slots and p.get("u") is not None and a2u.get(old) == p.get("u") \
                and slots[old] != p.get("pre_char"):
            # ⑭ 同一格（u 没变、格号没变）新包改读了字（戍→戌，后汉书 04）：标点跟着格走，校验字刷成新字（交书线看图）
            p["pre_char"] = slots[old]
            done.append((layer, ent, old, old, slots[old], "同格改读，校验字刷新")); continue
        if "ANCHOR_MISS" in why and new and new != old and slots.get(old) == p.get("pre_char") and p.get("pos") == "after":
            # ⑪ 重切后这格的框（按 u）挪到了邻格号上（整列框平移一格，末尾多出「新增」格），旧格号上现在的字正是标点的校验字
            #    （文本读序没变，只是框换了号；SJ 史記 30:2:7 第十六：旧 2:7:11 六 的框＝新 2:7:10 十，新 2:7:11 六 是新增格；
            #    42:43:4:10 及 同理）：标点跟字走，锚点不变，u 刷成旧格号上现行格的
            p["anchor"], p["pre_char"] = old, slots[old]
            restamp_punct(p, a2u)
            done.append((layer, ent, old, old, slots[old], "重切后字落在新增格，标点跟字")); continue
        if "ANCHOR_MISS" in why and new and new in slots and old not in slots and old[-1:] in ("a", "b") and old[:-1] == new:
            # ⑧ 旧格是劈开的 NNa／NNb、新包合回一格 NN，对照表（按 u）已给出新锚 NN，只是校验字变了（申→神）：
            #    标点挂到 NN，校验字刷成新格的字（读序不变；12-03 全唐文 039 #704 21:3:14a 申＋才→神）
            p["anchor"], p["pre_char"] = new, slots[new]
            restamp_punct(p, a2u)
            done.append((layer, ent, old, new, slots[new], "劈开的格按u合回一格")); continue
        if "ADD_DEL" in why and not new and old in slots and p.get("pos") == "after" and p.get("kind") in ("break", "point") and rows \
                and _merged_into_same_key(rows, old):
            # ⑩ 旧 old 被删、读序在它前面的旧格（中间旧格全删）改号成了 old：两格并成一格且格号沿用 old，锚点键看着没变、校验字却是前格的
            #    （12-04 全唐文 013 #25 断段：2:5:4 文 u136＋2:5:5 乂 u137 → 2:5:5 文 u136，bump 拦「校验字应为 乂，文本现为 文」）
            into = _into_u(rows, old)
            dup = any(j != i and x.get("kind") == p.get("kind") and x.get("pos") == "after" and x.get("anchor") == old
                      and (p.get("kind") != "point" or x.get("mark") == p.get("mark")) for j, x in enumerate(ps))
            if p.get("kind") == "break" and dup:
                drop_idx.add(i)
                done.append((layer, ent, old, "", "", "并格后断段重复去掉")); continue
            if p.get("kind") == "break" or (into is not None and a2u.get(old) == into and not dup):
                p["anchor"], p["pre_char"] = old, slots[old]
                restamp_punct(p, a2u)
                done.append((layer, ent, old, old, slots[old], "被删格并入前一格、格号沿用")); continue
        if "ADD_DEL" in why and not new and old not in slots:
            cands = sorted((a for a in slots if a.startswith(old) and len(a) == len(old) + 1 and a[-1].isalpha()), key=lambda a: a[-1])
            if cands:
                a = cands[-1]
                p["anchor"], p["pre_char"] = a, slots[a]
                restamp_punct(p, a2u)
                done.append((layer, ent, old, a, slots[a], "旧格劈开")); continue
        if "ADD_DEL" in why and not new and old not in slots and old[-1:] == "b" and old[:-1] in slots:
            a = old[:-1]               # ③ 旧格是劈开的 NNa／NNb、新包又合回一个 NN：挂在 NN 上（标点在后半格之后＝合并格之后）
            p["anchor"], p["pre_char"] = a, slots[a]
            restamp_punct(p, a2u)
            done.append((layer, ent, old, a, slots[a], "劈开的格合回一格")); continue
        if "ADD_DEL" in why and not new and old not in slots and rows:
            a = _tail_after_delete(rows, old, slots, p.get("pre_char"))
            if a:
                p["anchor"], p["pre_char"] = a, slots[a]
                restamp_punct(p, a2u)
                done.append((layer, ent, old, a, slots[a], "列末删格后前移")); continue
        if not new and old not in slots and p.get("kind") == "heading" and p.get("pos") == "before" and rows:
            a = _next_after_delete(rows, old, slots)
            if a:
                p["anchor"] = a
                restamp_punct(p, a2u)
                done.append((layer, ent, old, a, slots[a], "列首删格后标题锚后移")); continue
            if _col_lone_deleted(rows, old):
                drop_idx.add(i)        # 标题锚在孤立的被删格（版框认成字）上：同列没有紧随其后的旧格可挂，去掉（12-03 全唐文 057:90:9:1）
                done.append((layer, ent, old, "", "", "孤立删格上的标题去掉")); continue
        if not new and old not in slots and p.get("kind") == "point" and p.get("pos") == "after" and rows:
            a = _prev_over_deleted(rows, old, slots)
            into = _into_u(rows, old)
            if a and into is not None and a2u.get(a) == into \
                    and not any(x.get("kind") == "point" and x.get("pos") == "after" and x.get("anchor") == a for x in ps):
                # ⑨ 被删格的 u 并进了前一真格（残片并入，guji uid retire-into），两者之间没有活格：句读挂到并入的那格之后
                #    （读序位置不变；前一真格后已有句读的留人工；12-03 全唐文 047 #5029 140:8:11b → 140:8:10 麄）
                p["anchor"], p["pre_char"] = a, slots[a]
                restamp_punct(p, a2u)
                done.append((layer, ent, old, a, slots[a], "残片并入前一格，句读跟过去")); continue
        if not new and old not in slots and p.get("kind") == "point" and p.get("pos") == "after" and rows:
            a = _prev_over_deleted(rows, old, slots)
            if a and not any(x.get("kind") == "point" and x.get("pos") == "after" and x.get("anchor") == a for x in ps):
                # ⑬ 被删格上的句读（新包把这格删了，字另由 lost_chars 把关），前一真格后还没有句读：挂到前一真格之后（汉书 24 #19 2:7:12a 也）
                p["anchor"], p["pre_char"] = a, slots[a]
                restamp_punct(p, a2u)
                done.append((layer, ent, old, a, slots[a], "删格后句读挂前一真格（交书线看图）")); continue
        if not new and old not in slots and p.get("kind") == "break" and p.get("pos") == "after" and _prev_has_break(ps, old, slots):
            drop_idx.add(i)            # ⑤ 被删的格（如版框认成字）后的断段，前一个真格后已有断段：重复，去掉（12-03 全唐文 040:86:9:1）
            done.append((layer, ent, old, "", "", "删格后断段重复去掉")); continue
        if not new and old not in slots and p.get("kind") == "break" and p.get("pos") == "after" and rows:
            a = _prev_over_deleted(rows, old, slots)
            if a:                      # ⑦ 被删格后的断段、前一个真格后还没有断段：挂到前一个真格之后（读序上同一位置；12-03 全唐文 030:92:2:3、153:1:10）
                p["anchor"], p["pre_char"] = a, slots[a]
                restamp_punct(p, a2u)
                done.append((layer, ent, old, a, slots[a], "删格后断段挂前一真格")); continue
        if not new and old not in slots and p.get("kind") == "break" and p.get("pos") == "after" and rows:
            ko = _cell_key(old)
            adds = [r["new"] for r in rows if r.get("kind") == "新增" and r.get("new") in slots and slots[r["new"]] == p.get("pre_char")
                    and (kn := _cell_key(r["new"])) and ko and kn[:2] == ko[:2]]
            a = adds[0] if len(adds) == 1 else _prev_in_column_mapped(rows, old, slots)   # 旧格的字在同页同列以新增格重现（9:6:14b 書→新 9:6:6b 書）：断段跟字
            if a:                      # ⑫ 同列里整列改号（框重切后列内编号全变）：被删格之前同列最近的活格（其间旧格全被删）在新版的格，断段挂它之后
                if any(x.get("kind") == "break" and x.get("pos") == "after" and x.get("anchor") == a for j, x in enumerate(ps) if j != i):
                    drop_idx.add(i)
                    done.append((layer, ent, old, "", "", "删格后断段重复去掉（同列）")); continue
                p["anchor"], p["pre_char"] = a, slots[a]
                restamp_punct(p, a2u)
                done.append((layer, ent, old, a, slots[a], "删格后断段挂同列前一活格")); continue
        rest.append(row)
    if drop_idx:
        punct["punctuations"] = [x for j, x in enumerate(ps) if j not in drop_idx]
    return rest, done


def _col_lone_deleted(rows: list, old: str) -> bool:
    """old 同列的下一格号（n+1）在旧表里根本没有这个格：被删格后面没东西可挂。"""
    m = re.match(r"^(\d+:\d+):(-?\d+)$", old)
    if not m:
        return False
    nxt = f"{m.group(1)}:{int(m.group(2)) + 1}"
    return not any(r.get("old") == nxt for r in rows)


def _next_after_delete(rows: list, old: str, slots: dict) -> str | None:
    """⑥：old（如 91:2:1）是被删的列首格，同列下一旧格（91:2:2）在新版对应的格若是新版该列首格，返回其新锚（标题 before 锚挪过去）。"""
    m = re.match(r"^(\d+:\d+):(-?\d+)$", old)
    if not m:
        return None
    nxt = f"{m.group(1)}:{int(m.group(2)) + 1}"
    for r in rows:
        if r.get("old") == nxt and r.get("new") and r["new"] in slots:
            ncol = r["new"].rsplit(":", 1)[0]
            first = min((k for k in slots if k.rsplit(":", 1)[0] == ncol and k.rsplit(":", 1)[-1].lstrip("-").isdigit()),
                        key=lambda k: int(k.rsplit(":", 1)[-1]), default=None)
            if first == r["new"]:
                return r["new"]
    return None


def _prev_has_break(ps: list, old: str, slots: dict) -> bool:
    """⑤ 的判定：按（页,列,格,劈格后缀）序，新文本里 old 之前最近的格上已有 after 断段。"""
    ko = _cell_key(old)
    if not ko:
        return False
    prev = max((a for a in slots if (k := _cell_key(a)) and k < ko), key=_cell_key, default=None)
    return bool(prev) and any(x.get("kind") == "break" and x.get("pos") == "after" and x.get("anchor") == prev for x in ps)


def _cell_key(a: str):
    """读序键（页, 列, 格, 劈格后缀）：NN < NNa < NNb < NN+1。原先不带后缀，NNa 与 NNb 同键，⑦ 会越过还活着的 NNa（12-03 047:140:8:11a/11b）。"""
    m = re.match(r"^(-?\d+):(-?\d+):(-?\d+)([a-z]*)$", str(a))
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)) if m else None


def _into_u(rows: list, old: str) -> int | None:
    """⑨ 的判定：对照表里 old 这行写着「并入 uN」（身份账 retire-into）就返回 N。"""
    for r in rows:
        if r.get("old") == old:
            m = re.search(r"并入 u(\d+)", r.get("note") or "")
            return int(m.group(1)) if m else None
    return None


def _merged_into_same_key(rows: list, old: str) -> bool:
    """⑩ 的判定：old 在对照表里被删；同页读序在它前面、最近一个没被删的旧格，新格号正好是 old（中间的旧格全删）。"""
    ko = _cell_key(old)
    if not ko or not any(r.get("old") == old and not r.get("new") for r in rows):
        return False
    prev = max((r for r in rows if (k := _cell_key(r.get("old") or "")) and k < ko and k[0] == ko[0] and r.get("new")),
               key=lambda r: _cell_key(r["old"]), default=None)
    return bool(prev) and prev["new"] == old


def _prev_over_deleted(rows: list, old: str, slots: dict) -> str | None:
    """⑦ 的判定：新文本里读序在 old 之前最近的格（同页），且两者之间的旧格在新版全都被删（中间没有活下来的字），返回它。"""
    ko = _cell_key(old)
    if not ko:
        return None
    prev = max((a for a in slots if (k := _cell_key(a)) and k < ko and k[0] == ko[0]), key=_cell_key, default=None)
    if not prev:
        return None
    kp = _cell_key(prev)
    for r in rows:
        k = _cell_key(r.get("old") or "")
        if k and kp < k < ko and r.get("new"):
            return None
    return prev


def _tail_after_delete(rows: list, old: str, slots: dict, pre_char) -> str | None:
    """④ 的判定：old（如 147:3:9）是被删的格；同列前一旧格（147:3:8）在新版对应的格若是新版该列末格、且字＝pre_char，返回其新锚。"""
    m = re.match(r"^(\d+:\d+):(-?\d+)$", old)
    if not m or not pre_char:
        return None
    col, n = m.group(1), int(m.group(2))
    prev = f"{col}:{n - 1}"
    for r in rows:
        o, nw = r.get("old") or "", r.get("new") or ""
        if o == prev and nw:
            ncol = nw.rsplit(":", 1)[0]
            tail = max((k for k in slots if k.rsplit(":", 1)[0] == ncol and k.rsplit(":", 1)[-1].lstrip("-").isdigit()),
                       key=lambda k: int(k.rsplit(":", 1)[-1]), default=None)
            if tail == nw and slots.get(nw) == pre_char:
                return nw
    return None


def _slots_any(new_char: dict) -> dict:
    """递归找 {"a": 锚, "c": 字}：char.json 的格子结构变了也不至于全不迁。"""
    out: dict = {}

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("a"), str) and "c" in o:
                out[o["a"]] = o["c"]
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(new_char)
    return out


def _grow_spans(entity: dict | None, new_char: dict, rows: list[dict], report: list) -> list[tuple]:
    """remap 挪不了的专名里，两端都在表里对上、只是中间多了／少了格（新增格落在专名里，如 語子→語孟子）：
    两端按表换新格，text 取新格上的字，进复核单。返回放进复核单的条目。就地改 entity。"""
    if not entity:
        return []
    from ..formats.layer_u import a_to_u, restamp_entity
    a2u = a_to_u(new_char)
    o2n = {r["old"]: r["new"] for r in rows if r["old"] and r["new"]}
    seq = [(a, x.get("c") or "") for a, x in _chars(new_char)]
    pos = {a: i for i, (a, _) in enumerate(seq)}
    byid = {x["id"]: x for x in entity.get("entities", [])}
    out = []
    for r in report:
        if r[0] != "entity" or "长度变了" not in str(r[-1]) and "不连续" not in str(r[-1]):
            continue
        x = byid.get(str(r[1]).lstrip("#")) or byid.get(str(r[1]))
        if not x:
            continue
        a = x.get("anchor") or {}
        ns, nt = o2n.get(a.get("start")), o2n.get(a.get("end"))
        if not ns or not nt or ns not in pos or nt not in pos:
            continue
        i, j = pos[ns], pos[nt]
        if j < i or (j - i + 1) - len(x.get("text") or "") > 3:
            continue
        txt = "".join(c for _, c in seq[i:j + 1])
        old_txt = x.get("text")
        x["anchor"] = {"start": ns, "end": nt}
        restamp_entity(x, a2u)
        x["text"] = txt
        if "span" in x:
            x["span"] = {"start_offset": i, "end_offset": j + 1}
        out.append(("entity-复核", r[1], r[2], f"{ns}～{nt}", old_txt,
                    f"SPAN_GROW｜两端按表对上，中间格数变了，文字 {old_txt}→{txt}，请复核专名是否仍成立"))
    return out


def _breaks_follow_headings(punct: dict | None, new_char: dict, rows: list[dict]) -> list[tuple[str, str]]:
    """标题前的分段符跟着标题走：新增格整段插在「分段符」和「标题」之间（如整页漏切补回），把分段符挪到标题前一格
    （F-OV-12）。只挪中间全是新增格的；就地改 punct，返回 [(旧锚, 新锚)]。"""
    if not punct:
        return []
    from ..formats.layer_u import a_to_u, restamp_punct
    a2u = a_to_u(new_char)
    seq = [(a, x.get("c") or "") for a, x in _chars(new_char)]
    pos = {a: i for i, (a, _) in enumerate(seq)}
    added = {r["new"] for r in rows if r["kind"] == "新增"}
    pm = punct.get("punctuations", [])
    brk = {m["anchor"]: m for m in pm if m.get("kind") == "break" and m.get("pos") == "after" and m.get("anchor") in pos}
    out = []
    heads_before = {m["anchor"] for m in pm if m.get("kind") == "heading" and m.get("pos") == "before" and m.get("anchor") in pos}
    for h in [m for m in pm if m.get("kind") == "heading" and m.get("pos") == "before" and m.get("anchor") in pos]:
        i = pos[h["anchor"]]
        if i == 0 or seq[i - 1][0] in brk:
            continue
        j = i - 1
        while j >= 0 and seq[j][0] in added and seq[j][0] not in brk:
            j -= 1
        if j < 0 or j == i - 1 or seq[j][0] not in brk:
            continue
        # 这个断段若是上一个标题的「标题结束」（标题符到它之间是标题原文，如页尾「##停迎送使臣勅」＋断段），它后面补进的新格是这篇标题
        # 的正文，不是下一个标题的前缀：不挪，否则标题会吞掉整段正文（032:68，12-25 QTW）
        k = j
        while k >= 0 and (k == j or seq[k][0] not in brk):
            if seq[k][0] in heads_before:
                break
            k -= 1
        else:
            k = -1
        if k >= 0 and seq[k][0] in heads_before:
            continue
        m = brk.pop(seq[j][0])
        a_new, c_new = seq[i - 1]
        out.append((m["anchor"], a_new))
        m["anchor"], m["pre_char"] = a_new, c_new
        restamp_punct(m, a2u)
        if "char_offset" in m:
            m["char_offset"] = i - 1
        brk[a_new] = m
    if out:
        # 按新 char 读序重排（v0.3 起不写 char_offset 下标缓存，不能再按它排：全是 0 会把所有 before 排到 after 前面）；
        # 锚点不在新文本里的条目沿用前一条的位置，保持原相对次序
        keys, last = [], -1
        for m in pm:
            last = pos.get(m.get("anchor"), last)
            keys.append(last + (0.4 if m.get("pos") == "after" else -0.4))
        order = sorted(range(len(pm)), key=lambda i: keys[i])
        pm[:] = [pm[i] for i in order]
    return out


def structure_changed(old_char: dict, new_char: dict) -> bool:
    """格号集合或次序变了（增删格、改号）。只换字不算。"""
    return [a for a, _ in _chars(old_char)] != [a for a, _ in _chars(new_char)]


# ───────────────────────── R1 前置闸：字形库已 rekey ─────────────────────────

def retired_keys(old_char: dict, new_char: dict) -> set[str]:
    """旧包里 u 在新包 ``u_retired``（gone／into）里的格号（不带册前缀）：重切后这格在身份账上已作废。"""
    gone = {int(x["u"]) for x in new_char.get("u_retired") or [] if "u" in x}
    return {a for a, x in _chars(old_char) if x.get("u") is not None and int(x["u"]) in gone} if gone else set()


def rekey_gate(glyph_db: Path | str, rows: list[dict], vol: int | str, retired: set[str] | None = None) -> dict:
    """字形库刻例的键（`册:页:列:格`）是格号坐标，格号变了必须先 rekey（`ops/cell_rekey`），否则人裁刻例会投到别的块图（殿本 99:2:8 出两个「雯」）。
    只读核对：本册字形库实例的格键，不在**新包格集合**里的就是没跟上的（停）；在新包里、但对照表说它改了号的（旧号被别的块图占用）
    无法只靠键判断，只计数报出（``ambiguous``），要用 g 快照对比图字对（字形快速入库.md）。
    ``retired``（旧格号集合，见 ``retired_keys``）：身份账已把这格的 u 作废（gone／into）的，是重切删掉的格，
    库 id 留原键、读时由 cv ``bindings.rebind_library_shapes`` 按裁决事件换到现格，不是「没 rekey」——
    不算 orphan，只计数（``retired``）。W1 重切后换单带了 --glyph-db 也不会被它拦。
    返回 {ok, orphan: [键…], ambiguous: n, n_inst, retired: n}。"""
    import sqlite3
    from ..ops.cell_rekey import _split_instance
    bk = vol if isinstance(vol, str) else f"vol{vol:02d}"     # 册名（全唐文、史記是纯数字册名）；旧调用给整数＝殿本 volNN
    pre = f"{bk}:"
    new_cells = {pre + r["new"] for r in rows if r["new"]}
    renamed_old = {pre + r["old"] for r in rows if r["kind"] == "改号" and r["old"]}
    c = sqlite3.connect(f"file:{glyph_db}?mode=ro", uri=True)
    try:
        ids = [r[0] for r in c.execute("SELECT instance_id FROM instances")]
    finally:
        c.close()
    retired_full = {pre + k for k in retired or ()}
    orphan, amb, n, n_ret = [], 0, 0, 0
    for iid in ids:
        sp = _split_instance(iid, bk)
        if sp is None:
            continue
        n += 1
        key = sp[1]
        if key not in new_cells:
            if key in retired_full:
                n_ret += 1
            else:
                orphan.append(iid)
        elif key in renamed_old:
            amb += 1
    return {"ok": not orphan, "orphan": orphan, "ambiguous": amb, "n_inst": n, "retired": n_ret}


def open_pr(wt: Path, branch: str, title: str, body: str, base: str = "dev") -> str:
    """R7：1.x 推了 ``swap/<册>-1x`` 分支后开 PR（草稿；需 ``gh`` 且已登录）。已有同分支的开 PR 就返回它。失败不抛，返回 ``failed：…``。"""
    gh = shutil.which("gh")
    if not gh:
        return "failed：没有 gh 命令，手动开 PR"
    ex = subprocess.run([gh, "pr", "list", "--head", branch, "--base", base, "--state", "open", "--json", "url", "-q", ".[0].url"],
                        cwd=wt, capture_output=True, text=True)
    if ex.returncode == 0 and ex.stdout.strip():
        return ex.stdout.strip()
    p = subprocess.run([gh, "pr", "create", "--draft", "--base", base, "--head", branch, "--title", title, "--body", body],
                       cwd=wt, capture_output=True, text=True)
    return p.stdout.strip().splitlines()[-1] if p.returncode == 0 and p.stdout.strip() else f"failed：{(p.stderr or p.stdout).strip()[-200:]}"


# ───────────────────────── 命令 ─────────────────────────

def _latest_export(ws: Path, book: str) -> Path | None:
    c = sorted((ws / "reports" / book / "_cycle").glob("*/export"), key=lambda p: p.stat().st_mtime)
    return c[-1] if c else None


def _bt_dir(repo: Path, text_id: str) -> Path:
    from ..online_lists import book_text_dir
    return Path(book_text_dir(str(repo), text_id))


def _run(cmd: list, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True)


#: 显式更新 origin/dev 远端引用：单分支检出、改过 refspec 的仓 ``git fetch origin dev`` 只写 FETCH_HEAD，
#: origin/dev 停在旧处，``local_check.py --dev`` 按它找改动条目，会把别人的提交算进来整册不过（ZM 11-21）
DEV_REFSPEC = "+refs/heads/dev:refs/remotes/origin/dev"


def _worktree(src: Path, wt: Path, branch: str = "swap-booktext", sparse: tuple[str, ...] = (), fetch: bool = True) -> Path:
    """独立 worktree（swap run 会在共享 book-text 目录里 checkout -- .，手工活不能放那里）。每次重置到最新 origin/dev。
    ``fetch=False``：调用方刚取过（collect 并行时父进程取一次，子进程不再同时 fetch 抢引用锁）。"""
    if fetch:
        _git(src, "fetch", "-q", "origin", DEV_REFSPEC)
    if branch == "swap-booktext" and wt.name != f"{src.name}-swap":
        # 12-28：同一 book-text 检出同时干跑多册，各册 --worktree 不同却共用分支名 → 「cannot force update the branch used by worktree」（后汉书 03）
        import re as _re
        branch = "swap-booktext-" + _re.sub(r"[^0-9A-Za-z._-]", "_", wt.name)
    if not (wt / ".git").exists():
        # 稀疏检出：全仓几个 G，只要 scripts 和本书目录（text_id 未知时退回整仓）
        _git(src, "worktree", "add", "-f", "--no-checkout", "-B", branch, str(wt), "refs/remotes/origin/dev")
        if sparse:
            _git(wt, "sparse-checkout", "set", "--cone", "scripts", *sparse)
        _git(wt, "checkout", "-q", branch)
    else:
        if sparse:              # 复用的 worktree 也要把稀疏范围换成这一本书（殿本、全唐文共用一个 worktree，GM4 11-24）
            _git(wt, "sparse-checkout", "set", "--cone", "scripts", *sparse)
        _git(wt, "checkout", "-q", "-f", "-B", branch, "refs/remotes/origin/dev")
        _git(wt, "reset", "-q", "--hard", "refs/remotes/origin/dev")          # 上一册失败留下的改动不能带进来
        _git(wt, "clean", "-fdq", "--", "Book")
    return wt


def _copy_cord(src: Path, dst: Path, cv: Path | None) -> str | None:
    """导出的 cord 写进 book-text。``cv`` 非空（只当开关用）就用 ``cord_site.copy_cord_for_site`` 换到网站页图坐标
    （换过图源的书，与 swap run 的自动路径同一口径）；为空原样拷（殿本页表未换，坐标相同）。返回 None＝成功，否则是停下的原因。"""
    if not src.exists():
        return None
    if cv is None:
        shutil.copyfile(src, dst)
        return None
    from .cord_site import copy_cord_for_site
    try:
        copy_cord_for_site(src, dst)
    except SystemExit as e:
        return f"cord 换不到网站页图坐标：{e}"
    except Exception as e:  # noqa: BLE001 —— 读不了页表：不拿错坐标落库
        return f"cord 换坐标失败：{e}"
    return None


#: 同 book-text scripts/check_cell_provenance.py 的 PROVENANCE：版本记录行要带的出处标记（意见 op_、人裁事件 evt_、精校 r 号、GUJI 卡号）
PROVENANCE_RE = re.compile(r"\bop_[a-z0-9-]+_[0-9a-f]{10}\b|\bevt_[\w-]+\b|(?:vol\d+|\d{3})-r\d+|GUJI-\d+")


def resolve_provenance(explicit: str | None, *texts: str | None) -> str | None:
    """提交信息「版本记录」行要带的出处：显式参数 → 环境变量 GUJI_PROVENANCE → 说明／标题里已有的标记；都没有返回 None（调用方拒落库）。
    显式给的值必须自己带标记（GUJI-n／evt_／op_／r 号），否则当没给——不让「随便写点什么」蒙混过 check_cell_provenance（12-16 全唐文 38 章缺出处，book-text 每日合并卡 2 天）。"""
    for v in (explicit, os.environ.get("GUJI_PROVENANCE")):
        v = (v or "").strip()
        if v and PROVENANCE_RE.search(v):
            return v
    for t in texts:
        m = PROVENANCE_RE.search(t or "")
        if m:
            return m.group(0)
    return None


def stamp_records(records: list[str], prov: str | None) -> list[str]:
    """给没带出处标记的「版本记录:」行补一段 ``| <出处>``（bump_original 打印的行只有 书/章 | 线 | 版本 | 说明）。"""
    if not prov:
        return records
    return [r if PROVENANCE_RE.search(r) else f"{r} | {prov}" for r in records]



def record_punct_pending(wt: Path, vdir: Path, ch: str, old_char: dict) -> list[int]:
    """原本 0 格的页换进新字后还没有标点：记进 book-text ``scripts/punct_pending.tsv``（册路径／页／记于／理由），
    让「整段漏标」检查对这些页不拦（先换字、后补标点；GM2 12-25）。只记换包新进格的页，不整册豁免；返回记入的页。"""
    import datetime as _dt
    pf = Path(vdir) / f"{ch}.punct.json"
    cf = Path(vdir) / f"{ch}.char.json"
    if not (pf.exists() and cf.exists()):
        return []                                  # 册还没有标点层：检查本来就不查
    new = json.loads(cf.read_text(encoding="utf-8"))
    old_pages = {int(g["page"]): sum(len(c["cells"]) for c in g["columns"]) for g in old_char.get("pages") or []}
    puncts = json.loads(pf.read_text(encoding="utf-8")).get("punctuations") or []
    marked = set()
    for m in puncts:
        try:
            marked.add(int(str(m.get("anchor")).split(":")[0]))
        except (ValueError, AttributeError):
            pass
    pages = []
    for g in new.get("pages") or []:
        n = int(g["page"])
        if sum(len(c["cells"]) for c in g["columns"]) > 0 and old_pages.get(n, 0) == 0 and n not in marked:
            pages.append(n)
    if not pages:
        return []
    rel = (Path(vdir) / ch).relative_to(wt).as_posix()
    tsv = Path(wt) / "scripts" / "punct_pending.tsv"
    head = "册路径\t页\t记于\t理由\n"
    cur = tsv.read_text(encoding="utf-8") if tsv.exists() else head
    have = {tuple(ln.split("\t")[:2]) for ln in cur.splitlines()[1:] if ln.strip()}
    today = _dt.date.today().isoformat()
    add = "".join(f"{rel}\t{n}\t{today}\t原本 0 格，换包新进字，标点待补\n" for n in pages if (rel, str(n)) not in have)
    if add:
        tsv.parent.mkdir(parents=True, exist_ok=True)
        tsv.write_text(cur + add, encoding="utf-8", newline="\n")
    return pages


_RUN_RE = None


def punct_cover_check(wt: Path, vdir: Path, ch: str, old_char: dict, old_punct: dict | None = None) -> dict:
    """换包写完书文后、提交前的整段漏标检查（GM2 12-28，汉书 14 换包到合 main 才被 check_punct_coverage 挡下的教训）。
    口径就是 book-text ``scripts/check_punct_coverage.py`` 的 ``check_volume``（不另写）。
    ① 有连续漏标段：先看能不能从旧书文按字对位把标点带过来（旧书文该处有标点、字一样、新格还没有标点）；带得过来就带，写进新 punct.json。
    ② 带不过来的页（段内页号）记进 ``scripts/punct_pending.tsv``（只提醒不拦，补完要删行）。
    → {"runs": [(起页, 止页, 字数)], "carried": 带过来几条, "pending": [页], "note": 一行说明或 ""}；检查脚本不在 book-text 里或读不了 → note 说明、其余为空。"""
    import difflib
    import importlib.util
    import re
    out = {"runs": [], "carried": 0, "pending": [], "note": ""}
    script = Path(wt) / "scripts" / "check_punct_coverage.py"
    stem = Path(vdir) / ch
    if not script.exists() or not (Path(f"{stem}.char.json").exists() and Path(f"{stem}.punct.json").exists()):
        return out
    try:
        spec = importlib.util.spec_from_file_location("_cpc_swap", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fails, _warns = mod.check_volume(str(stem))
    except Exception as e:  # noqa: BLE001
        out["note"] = f"漏标检查没跑成（{type(e).__name__}: {str(e)[:80]}）"
        return out
    run_re = re.compile(r"第 (\d+)–(\d+) 页连续 (\d+) 字没有标点")

    def runs_of(msgs):
        return [tuple(int(x) for x in m.groups()) for f in msgs for m in [run_re.search(f)] if m]

    runs = runs_of(fails)
    if not runs:
        return out
    # ① 按字对位带标点
    try:
        pf = Path(f"{stem}.punct.json")
        pj = json.loads(pf.read_text(encoding="utf-8"))
        new = json.loads(Path(f"{stem}.char.json").read_text(encoding="utf-8"))
        marks = pj.get("punctuations") or []
        have_u = {m.get("u") for m in marks if m.get("u") is not None} | {m.get("anchor") for m in marks if m.get("anchor")}
        carried = 0
        for (p1, p2, _n) in runs:
            oc = [c for g in old_char.get("pages") or [] if p1 <= int(g["page"]) <= p2 for col in g["columns"] for c in col["cells"]]
            nc = [c for g in new.get("pages") or [] if p1 <= int(g["page"]) <= p2 for col in g["columns"] for c in col["cells"]]
            if not oc or not nc:
                continue
            by_u = {m.get("u"): m for m in (old_punct or {}).get("punctuations") or [] if m.get("u") is not None}
            sm = difflib.SequenceMatcher(None, "".join(c["c"] for c in oc), "".join(c["c"] for c in nc), autojunk=False)
            for a, b, size in sm.get_matching_blocks():
                for k in range(size):
                    o, n_ = oc[a + k], nc[b + k]
                    m = by_u.get(o.get("u"))
                    if not m or n_.get("u") in have_u or n_.get("a") in have_u:
                        continue
                    nm = dict(m)
                    nm["anchor"], nm["u"] = n_["a"], n_.get("u")
                    if "pre_char" in nm:
                        nm["pre_char"] = n_["c"]
                    marks.append(nm)
                    have_u.add(n_.get("u"))
                    carried += 1
        if carried:
            pj["punctuations"] = marks
            pf.write_text(json.dumps(pj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            fails, _w = mod.check_volume(str(stem))
            runs = runs_of(fails)
        out["carried"] = carried
    except Exception as e:  # noqa: BLE001
        out["note"] = f"按字带标点没做成（{type(e).__name__}: {str(e)[:80]}）"
    out["runs"] = runs
    if not runs:
        out["note"] = out["note"] or f"原有漏标段已从旧书文按字带过来 {out['carried']} 条标点"
        return out
    # ② 带不过来的页记待补
    import datetime as _dt
    rel = stem.relative_to(wt).as_posix()
    tsv = Path(wt) / "scripts" / "punct_pending.tsv"
    head = "册路径\t页\t记于\t理由\n"
    cur = tsv.read_text(encoding="utf-8") if tsv.exists() else head
    have = {tuple(ln.split("\t")[:2]) for ln in cur.splitlines()[1:] if ln.strip()}
    pages = sorted({int(g["page"]) for g in json.loads(Path(f"{stem}.char.json").read_text(encoding="utf-8")).get("pages") or []
                    for (p1, p2, _n) in runs if p1 <= int(g["page"]) <= p2 and any(col["cells"] for col in g["columns"])})
    today = _dt.date.today().isoformat()
    add = "".join(f"{rel}\t{n}\t{today}\t换包后连续无标点，旧书文也带不过来，标点待补\n" for n in pages if (rel, str(n)) not in have)
    if add:
        tsv.parent.mkdir(parents=True, exist_ok=True)
        tsv.write_text(cur + add, encoding="utf-8", newline="\n")
    out["pending"] = pages
    out["note"] = ("漏标提醒：" + "；".join(f"第 {a}–{b} 页连续 {n} 字没有标点" for a, b, n in runs)
                   + f"（按字从旧书文带过来 {out['carried']} 条后仍没有）；这些页 {pages} 已记入 scripts/punct_pending.tsv，书线要补标点，补完删行")
    return out


def do_book(wt: Path, ws: Path, book: str, text_id: str, export: Path, *, note: str, push: bool,
            pending: set[str] | dict[str, dict], out_dir: Path, glyph_db: Path | None = None, open_pr_: bool = True,
            cv: Path | None = None, merge: bool = True, title: str | None = None, store_lineage: bool = True,
            detail: list[str] | None = None, fill_pages: dict | None = None, provenance: str | None = None,
            source: str | None = None) -> dict:
    """``provenance``：版本记录行的出处（GUJI-n／evt_／op_／r 号；缺省取 GUJI_PROVENANCE 或说明里已有的标记）。
    换包（merge=True）没有出处就拒落库；collect／land-web（merge=False）只告警。
    ``merge=False``／``store_lineage=False``／``title``：给 ``guji collect`` 用——格号没变、只把人裁定字直接写进 char：
    不逐块图判字（导出的 char 就是要落的字），不往 lineage 存恒等对照表，提交标题另给。"""
    if merge:       # 换包（collect／land-web 的 merge=False 只落人裁定字，不受暂缓）
        from . import hold as _hold_mod
        if not push:     # 干跑（不推）不受暂缓限制，只提示，免得大家习惯性带放行口（总管 12-22）；真推才拦、才记「待对账」
            if _hold_mod.is_held(text_id, book):
                print(f"⚠ 换包暂缓中：{text_id}:{book} 只干跑（不推），不受限；真要推仍须 --waive-hold <理由>", file=sys.stderr)
        else:
            _hold = _hold_mod.check(text_id, book, ws, via="do_book")
            if _hold:
                print(f"✗ {_hold}", file=sys.stderr)
                return {"status": "blocked", "why": _hold}
    prov = resolve_provenance(provenance, note, title, *(detail or []))
    if not prov:
        why = (f"{book}：提交信息缺出处——版本记录行要带「GUJI-n／evt_／op_／r 号」，book-text check_cell_provenance 才放行（每日合并会卡）；"
               f"给 --provenance GUJI-n（或设 GUJI_PROVENANCE）再落")
        if merge:
            return {"status": "blocked", "why": why}
        print(f"  ⚠ {why}（collect／land-web 路径只告警）", file=sys.stderr)
    vdir = _bt_dir(wt, text_id) / "default"
    ch = _chapter(book)
    from ..formats.guji_char_cord import dumps
    base = _git(wt, "rev-parse", "HEAD").strip()
    idx = _load(vdir / "index.json") or {}
    tv = next((c.get("text_version") for c in idx.get("chapters", []) if f"{c.get('n', 0):03d}" == ch or c.get("file", "").startswith(ch)), None) \
        or idx.get("text_version") or "0"
    old_char = _load(vdir / f"{ch}.char.json")
    new_char = _load(export / f"{ch}.char.json")
    if not new_char:
        return {"status": "blocked", "why": f"导出里没有 {ch}.char.json：{export}"}
    if ws and not os.environ.get("GUJI_WORKSPACE"):
        # 没设 GUJI_WORKSPACE 时人裁事件（load_human）、产物（ProductStore）都读不到，原先静默跳过（GM4 12-03 040 p86 发现）
        os.environ["GUJI_WORKSPACE"] = str(Path(ws).resolve())
    from .. import tables as _TB
    try:        # 书文已有的表格带进来（导出里没有表格）：不带，整张表会被这份包冲掉、u 全记作废
        table_pages = _TB.carry_char(old_char, new_char)
    except _TB.TableError as e:
        return {"status": "blocked", "why": f"{book}：{e}"}
    _tbl_lost = table_cells_lost(old_char, new_char)
    if _tbl_lost:      # 表格格（col≥100000）：新包里没有不等于书文该删、号该退；carry_char 只带 kind: table 的表（12-28 史記 08–14 表格格）
        return {"status": "blocked", "why": f"{book}：书文有表格格 {len(_tbl_lost)} 个（如 {_tbl_lost[:3]}）不在新包里，也没被 carry_char 带过去：换包会把它们当删格、号记作废。"
                                            "表格只由 ops.table_land 落；先把这些表格按 kind: table 登记或补进新包，再换包（不会静默删、也不会静默放过）"}
    dropped: list[tuple[str, str | None]] = []
    if merge:       # 人工钉空位上导出了字格（cv #2565 前 roster 路径的毛病）：去掉，旧文本该格按对照表删（CV4／GM2 12-03）
        manual = manual_blank_cells(book, {int(a.split(":")[0]) for a, _ in _chars(new_char) if a.split(":")[0].lstrip("-").isdigit()})
        if manual is None:
            return {"status": "blocked", "why": f"{book}：读不到本机产物（ProductStore），核不了人工钉空位；"
                                                f"给 -w 工作区或设 GUJI_WORKSPACE／GUJI_PRODUCTS_DIR 再换包"}
        manual = manual_blank_in_scope(manual, fill_pages)
        dropped = drop_manual_blank(new_char, None, manual)
        if dropped:
            print(f"   人工钉空位上的字格 {len(dropped)} 个去掉（旧文本按对照表删）：{dropped[:10]}", file=sys.stderr)
    kept_pages: list[int] = []
    if merge and not _waive.reason("swap_page_waive") and not _waive.on("allow_page_drop"):
        # 旧页有真字、新包整页没有或全空：保旧页、其余页照换（总管 12-22）；不再因此拦整册。要真删页仍走 --waive swap_page_waive／--waive allow_page_drop
        try:
            from ..text_skip import skip_pages as _sk
            _skip = set(_sk(book))
        except SystemExit:
            raise
        except Exception:  # noqa: BLE001
            _skip = set()
        _kept = emptied_real_pages(old_char, new_char, _skip)
        if len(_kept) > KEEP_PAGE_MAX:
            _kept = {}      # 缺得多＝多半包没跑全：不保页，交 u_handoff 里的 page_drop_block 整册拦
        if _kept:
            kept_pages = graft_kept_pages(old_char, new_char, _kept)
            out_dir.mkdir(parents=True, exist_ok=True)     # 12-25 干跑：out_dir 还没建就写清单会 FileNotFoundError
            (out_dir / "kept_old_pages.tsv").write_text(
                "页\t格号\t字\n" + "".join(f"{pg}\t{a}\t{c}\n" for pg in kept_pages for a, c in _kept[pg]), encoding="utf-8")
            print(f"   ⚠ 新包整页没有真字、现行有：{len(kept_pages)} 页 {kept_pages[:10]} 保旧页（其余页照换），清单 kept_old_pages.tsv，要看图确认", file=sys.stderr)
            # 编号账：新包没有这页时 advance 不动它（账里仍是现行）；新包有这页但 0 格时账会把这页的 u 记作废，书文却保着它们——两边对不上，拦下
            try:
                from ..cell_ref import _ledger
                _led = _ledger(book)
                if _led is not None and _led.exists:
                    _ret = _led.retired()
                    _bad = sorted(int(x["u"]) for a_, x in _chars(new_char) if x.get("u") is not None and int(a_.split(":")[0]) in kept_pages
                                  and int(x["u"]) in _ret)
                    if _bad:
                        return {"status": "blocked", "why": f"{book}：保旧页 {kept_pages} 上有 {len(_bad)} 个 u 账里已作废（新包这页 0 格被记 gone）：{_bad[:10]}——"
                                f"书文保着它们、账说没了；先查包为什么这页 0 格，确是漏切再 guji uid revive 复活这些号，再换包"}
            except SystemExit:
                raise
            except Exception as _e:  # noqa: BLE001
                if not unread_ok():
                    return {"status": "blocked", "why": f"{book}：保旧页后核编号账失败（{type(_e).__name__}: {_e}），读不到就不放；修好再跑，或 --waive swap_gate_unread_ok=理由 放行"}
                print(f"   ⚠ 保旧页后核编号账失败（{type(_e).__name__}: {_e}），--waive swap_gate_unread_ok 放行（{unread_ok()}）", file=sys.stderr)
    _mlh = os.environ.get("GUJI_SWAP_MIXED_LIST", "").strip()
    if merge and _mlh:      # 混版整册包：页单外的页保旧书文（char 在这里先换回，u 交接才不把它们记成「没导出」作废；cord 之后同样处理）
        from ..ops import pack_purity as _PPh
        mixed_keep_outside(old_char, None, new_char, None,
                           set(_PPh.load_page_list(_mlh, os.environ.get("GUJI_SWAP_MIXED_BOOK", "").strip() or None, ch)["pages"]))
    from . import u_loss_gate as _ULG      # 旧号在新包里没有了（账作废／换号）：拦并列清单，不静默改公开号（GM2 12-25 补登线）
    _ul_why, _ul_rows = _ULG.block(old_char, new_char)
    if _ul_rows:
        try:
            (out_dir or Path(tempfile.gettempdir())).mkdir(parents=True, exist_ok=True)
            ((out_dir or Path(tempfile.gettempdir())) / "swap_u_loss.tsv").write_text(_ULG.tsv(_ul_rows), encoding="utf-8")
        except OSError:
            pass
    if _ul_why:
        return {"status": "blocked", "why": f"{book}：{_ul_why}"}
    if _ul_rows:
        print(f"   ⚠ 换包放行：{len(_ul_rows)} 格旧 u 在新包里没有了，--waive swap_u_loss_waive 放行（{_waive.reason('swap_u_loss_waive')}）", file=sys.stderr)
    u_block, u_gone = u_handoff(old_char, new_char, book)
    if u_block:
        return {"status": "blocked", "why": f"{book}：{u_block}"}
    if u_gone:
        print(f"   字格永久编号：新包没出、也没登记作废的旧 u {len(u_gone)} 个补记 gone（挂在上面的标点专名挪邻格进复核）："
              f"{u_gone[:10]}", file=sys.stderr)
    if merge:        # 人裁挂空闸（GM2 12-23）：并入别号／作废号上的用户人裁，新包格上没有对应或字不同、又没先 guji uid rehome-pins 处理 → 拦
        try:
            from . import u_rehome as _RH
            from .. import u_migrate as _M
            from .._cv import EventLog as _EL
            _rows = cell_table_by_u(old_char, new_char)
            if _rows is not None:
                _log = _EL()
                _fb = Path(_log.events_dir).parent
                _evs = list(_log.iter_all(raw=True))
                _pm = _M.prefix_books({str(e.target.key).split(":", 1)[0] for e in _evs if e.kind == "confirm"}, _M.books_table(_fb))
                _vol = str(ch).lstrip("0") or "0"
                _pins = _RH.pins_of(_evs, lambda k: (_pm.get(k.split(":", 1)[0], k.split(":", 1)[0]).lstrip("0") or "0") == _vol)
                _res = _RH.plan(_rows, _pins, {a_: x_ for a_, x_ in _chars(new_char)})
                _stop, _ok = _RH.gate(_res)
                if _res:
                    (out_dir or Path(tempfile.gettempdir())).mkdir(parents=True, exist_ok=True)
                    (Path(out_dir or tempfile.gettempdir()) / f"swap_rehome_{ch}.tsv").write_text(_RH.tsv(_res), encoding="utf-8")
                if _stop:
                    return {"status": "blocked", "why": f"{book}：{_stop}"}
                if _ok:
                    print(f"   {_ok}", file=sys.stderr)
        except SystemExit:
            raise
        except Exception as _e:  # noqa: BLE001 —— 读不到事件：不放（GM2 12-25）；要放行写理由
            if not unread_ok():
                return {"status": "blocked", "why": f"{book}：人裁挂空核对读不到事件（{type(_e).__name__}: {_e}），读不到就不放；修好再跑，或 --waive swap_gate_unread_ok=理由 放行"}
            print(f"   ⚠ 人裁挂空核对跳过（{type(_e).__name__}: {_e}），--waive swap_gate_unread_ok 放行（{unread_ok()}）", file=sys.stderr)
    old_cord = _load(vdir / f"{ch}.cord.json")
    why = _copy_cord(export / f"{ch}.cord.json", vdir / f"{ch}.cord.json", cv)     # 换过图源的书换到网站页图坐标
    if why:
        _git(wt, "checkout", "-q", "--", ".")
        return {"status": "blocked", "why": why}
    if table_pages and old_cord:
        _cf = vdir / f"{ch}.cord.json"
        _nc = _load(_cf)
        if _nc is not None:
            try:
                _TB.carry_cord(old_cord, _nc, new_char, table_pages)
            except _TB.TableError as e:
                _git(wt, "checkout", "-q", "--", ".")
                return {"status": "blocked", "why": f"{book}：{e}"}
            _cf.write_text(dumps(_nc), encoding="utf-8", newline="\n")
    if kept_pages and old_cord:
        _cf = vdir / f"{ch}.cord.json"
        _nc = _load(_cf)
        if _nc is not None:
            _graft_pages(_nc, old_cord.get("pages", []), set(kept_pages))
            _cf.write_text(dumps(_nc), encoding="utf-8", newline="\n")
    _mlc = os.environ.get("GUJI_SWAP_MIXED_LIST", "").strip()
    if merge and _mlc and old_cord:      # 混版整册包：char 已把页单外的页换回旧书文（remap_in_repo），cord 也要换回，不然 char／cord 格集对不上
        from ..ops import pack_purity as _PPc
        _plc = set(_PPc.load_page_list(_mlc, os.environ.get("GUJI_SWAP_MIXED_BOOK", "").strip() or None, ch)["pages"])
        _cf = vdir / f"{ch}.cord.json"
        _nc = _load(_cf)
        if _nc is not None:
            _oldpg = {int(pg["page"]) for pg in old_cord.get("pages", [])}
            _graft_pages(_nc, old_cord.get("pages", []), _oldpg - _plc)
            _nc["pages"] = [pg for pg in _nc.get("pages", []) if int(pg["page"]) in _plc or int(pg["page"]) in _oldpg]
            _cf.write_text(dumps(_nc), encoding="utf-8", newline="\n")
    if dropped:
        cf_ = vdir / f"{ch}.cord.json"
        cord_ = _load(cf_)
        if cord_:
            drop_cord_cells(cord_, {a for a, _ in dropped})
            cf_.write_text(dumps(cord_), encoding="utf-8", newline="\n")
    from . import image_gate as _IG       # 页图上线闸：换进来的新页图网站必须有对得上的整页图（图没变的页不核、不联网）
    _why_img = _IG.block(old_cord, _load(vdir / f"{ch}.cord.json"))
    if _why_img:
        _git(wt, "checkout", "-q", "--", ".")
        _git(wt, "clean", "-fdq", "--", "Book")
        return {"status": "blocked", "why": f"{book}：{_why_img}"}
    gate_note = "R1 未核（没给 --glyph-db）"
    if not glyph_db and merge:
        # R1 没核不算通过（GM2 12-28，协调者令）：换包（merge）没给 --glyph-db 就先试默认字形库，读不到＝停；要放行写 --waive r1_unchecked=<理由>
        try:
            from .._cv import glyph_db_path as _gdp
            _gp = Path(_gdp())
            glyph_db = _gp if _gp.is_file() else None
        except Exception:  # noqa: BLE001
            glyph_db = None
        if not glyph_db:
            _rw = _waive.reason("r1_unchecked")
            if not _rw:
                return {"status": "r1-stop", "why": "R1（字形库刻例格键对账）没核：没给 --glyph-db、也找不到默认字形库；旧文本不动。补 --glyph-db，"
                                                   "或写明原因 --waive r1_unchecked=<理由> --ticket <号> 再换"}
            gate_note = f"R1 未核（按理由放行：{_rw}）"
    if glyph_db:
        new_cord = _load(vdir / f"{ch}.cord.json")
        if old_cord and new_cord:
            g = rekey_gate(glyph_db, cell_table(old_char, old_cord, new_char, new_cord), book,
                           retired=retired_keys(old_char, new_char))
            if not g["ok"]:
                return {"status": "r1-stop", "why": f"字形库有 {len(g['orphan'])} 个刻例的格键不在新包里（没 rekey）：{g['orphan'][:5]}；先 rekey 再落"}
            gate_note = (f"R1 已核（实例 {g['n_inst']}，改号待核 {g['ambiguous']}"
                         + (f"，身份账已作废格的刻例 {g['retired']}（读时按事件换现格，不拦）" if g["retired"] else "") + "）")
    if old_char:                     # 现字冻结（登记表 human_batch_hold，协调者 12-28）：暂缓批的格书文现字不许被任何路改（含换包）；用户在批之后新点的票除外
        from .. import char_freeze as _cf
        _why_fz = _cf.guard_write(text_id, book, old_char, new_char)
        if _why_fz:
            _git(wt, "checkout", "-q", "--", ".")
            return {"status": "blocked", "why": _why_fz}
    if not merge and old_char:       # 停落名单（12-24 总管令）：换包以外写书文的路（collect／land-web／land-text／补□／手工）落盘前最后一道
        from .. import land_stop as _ls
        _why_stop = _ls.guard_write(text_id, book, old_char, new_char)
        if _why_stop:
            _git(wt, "checkout", "-q", "--", ".")
            return {"status": "blocked", "why": _why_stop}
    if old_char and not (_waive.reason("swap_page_waive") or _waive.on("allow_page_drop")):
        from .. import page_zero as _pz       # 整页清零闸（GM2 12-24，CV0 令）：落盘前最后一道，四条写书文的路都过；换包保旧页后这里应已无
        if not _pz.waived():
            try:
                from ..text_skip import skip_pages as _sk2
                _skip2 = set(_sk2(book))
            except SystemExit:
                raise
            except Exception:  # noqa: BLE001
                _skip2 = set()
            _z = _pz.zeroed_pages(old_char, new_char, _skip2)
            if _z:
                _git(wt, "checkout", "-q", "--", ".")
                return {"status": "blocked", "why": _pz.message(book, _z, "旧书文有真字、这次写出后整页没有真字的页")}
    new_char["version"] = old_char.get("version", new_char.get("version"))
    (vdir / f"{ch}.char.json").write_text(dumps(new_char), encoding="utf-8", newline="\n")
    _old_fig = _load(vdir / f"{ch}.fig.json") if fill_pages else None
    for t in ("norm", "fig"):
        p = export / f"{ch}.{t}.json"
        if p.exists():
            shutil.copyfile(p, vdir / f"{ch}.{t}.json")
    if fill_pages and (vdir / f"{ch}.fig.json").exists():
        _merge_fig_scope(vdir / f"{ch}.fig.json", _old_fig, set(fill_pages))     # 页单换包：范围外页的图不动（只留旧的），免得 fig 有图而 char 没改（F-OV-13 孤图）
    sync_fig_file(vdir, ch)                     # 换过图源的书 cord 已换坐标：fig.json 的框跟着 cord（F-OV-13）
    declare_fig_file(vdir, ch)                  # F-OV-13：char 有图须声明 fig_file
    fd = export / "fig" / ch
    if fd.is_dir():
        (vdir / "fig" / ch).mkdir(parents=True, exist_ok=True)
        _keep_fig = None
        if fill_pages:       # 页单换包：只拷最终 fig.json 里还在的图（范围外页的导出图不进）
            _ff = _load(vdir / f"{ch}.fig.json") or {}
            _keep_fig = {Path(x.get("file") or "").name for x in _ff.get("figures") or []}
        for f in fd.iterdir():
            if _keep_fig is not None and f.name not in _keep_fig:
                continue
            t = vdir / "fig" / ch / f.name
            if not t.exists() or t.read_bytes() != f.read_bytes():
                shutil.copyfile(f, t)
    one_x = str(tv).split(".")[0] not in ("0", "")
    r = remap_in_repo(wt, vdir, ch, base=base, pending=pending, out_dir=out_dir, require_human=one_x or merge, book=book, ws=ws, ws_id=text_id, export=export,
                      merge=merge, soft_ledger=not merge, fill_pages=fill_pages)
    try:        # 统一检查入口：shadow 只记不拦（GM4 规格，12-31 前转强制）；import 或调用出任何错都只记一行，不影响落库
        from ..land_gate import land_gate as _land_gate
        _land_gate(book, source or ("swap" if merge else "collect"), old_char, new_char, text_id=text_id,
                   problems=r.get("problems") or [], notes=(r.get("notes") or []) + ([f"保留旧页 {kept_pages}（新包整页缺或没有真字）"] if kept_pages else []), out_dir=out_dir,
                   commit_message="\n".join([note or "", title or "", *(detail or [])]),
                   event_check=(__import__("guji_manager.evidence", fromlist=["x"]).lazy_event_check(ws, book) if ws else None), vol=str(ch))
    except Exception as _e:  # noqa: BLE001
        print(f"  ⚠ land_gate（shadow）跳过：{type(_e).__name__}: {_e}", file=sys.stderr)
    if not r["ok"]:
        # 预告（12-28 SJ：三道闸一次只报一道，要跑好几遍）：真推前还有一道「有字→□ 且没开着的卡」，在这里一并列出，不用等前面都过了才看到
        _hint = ""
        try:
            from ..ops import blank_regress as _BRp
            _nf = vdir / f"{ch}.char.json"
            if ws and _nf.is_file() and old_char:
                _rows = _BRp.preview(ws, str(ch), old_char, json.loads(_nf.read_text(encoding="utf-8")))
                if _rows:
                    _hint = (f"（预告：以上都放行后，推之前还会被「有字→□ 且没开着的卡」拦 {len(_rows)} 格 u："
                             + "、".join(str(x["u"]) for x in _rows[:12]) + "；先在这些 u 开待审卡再换，不用放行）")
        except Exception:  # noqa: BLE001
            pass
        _git(wt, "checkout", "-q", "--", ".")
        _git(wt, "clean", "-fdq", "--", "Book")
        return {"status": "guard-stop", "why": "；".join(r["problems"]) + _hint, **r}
    if merge:
        _rg, _re = reconcile_char_cord(vdir, ch, r.get("drop_new") or [], scope_pages=set(fill_pages) if fill_pages else None)
        if _rg:
            print(f"   cord 去掉 drop_new 的格 {len(_rg)} 个：{_rg}", file=sys.stderr)
        if _re:
            _git(wt, "checkout", "-q", "--", ".")
            _git(wt, "clean", "-fdq", "--", "Book")
            return {"status": "guard-stop", "why": "换包后 char 与 cord 不一致：" + "；".join(_re), **{k: v for k, v in r.items() if k != "why"}}
    _pid = private_ids_in(vdir, ch)
    if _pid:
        _git(wt, "checkout", "-q", "--", ".")
        _git(wt, "clean", "-fdq", "--", "Book")
        return {"status": "guard-stop", "why": "产物里有会员号／匿名号（book-text 是公开仓，不许落）：" + "；".join(f"{f} {n} 处" for f, n in _pid)
                + "；先改掉来源（出处只写 web 或项目名）再换", **{k: v for k, v in r.items() if k != "why"}}
    _ann_p = Path(vdir) / f"{ch}.annotation.json"
    try:
        _ann_old = len((_load(_ann_p) or {}).get("annotations") or []) if _ann_p.exists() else 0
    except Exception:  # noqa: BLE001
        _ann_old = None
    n_ann = sync_annotation(vdir, ch, book, ws, shrink_ok=bool(merge))
    if n_ann:
        print(f"   标注层：{n_ann} 条（按终稿 char 重建）", file=sys.stderr)
    try:        # 标注条数骤减只记不拦（land_gate shadow）；读不到产物（n_ann=None）不查
        from ..land_gate import land_gate_annotation
        _rows = land_gate_annotation(book, source or ("swap" if merge else "collect"), _ann_old, n_ann, out_dir=out_dir)
        if _rows:
            print(f"  ⚠ {_rows[0]['reason']}（{book} {ch}；只记不拦，查旧标注层是否被清）", file=sys.stderr)
    except Exception:  # noqa: BLE001
        pass
    records = []
    lines = [("text", note)] + [(ln, f"{book} 换包格号变动：按格级对照表挪锚（挪 {r['remap']['moved']}，留待重标 {len(r['left'])}，复核 {len(r['review'])}）"
                                 if merge else f"{book} 人裁改字，校验字跟改（复核 {len(r['review'])}）")
                                for ln in ("punct", "entity") if (vdir / f"{ch}.{ln}.json").exists()
                                and (merge or _git(wt, "status", "--porcelain", "--", str((vdir / f"{ch}.{ln}.json").relative_to(wt))).strip())]
    for ln, nt in lines:
        p = _run([sys.executable, "scripts/book-text/bump_original.py", vdir, "--line", ln, "--level", "patch",
                  "--chapter", ch, "--note", nt], wt)
        if p.returncode:
            _git(wt, "checkout", "-q", "--", ".")
            _git(wt, "clean", "-fdq", "--", "Book")
            return {"status": "blocked", "why": f"bump {ln} 失败：{(p.stdout + p.stderr).strip()[-300:]}", **r}
        records += [x.strip() for x in p.stdout.splitlines() if x.startswith("版本记录:")]
    records = stamp_records(records, prov)
    sync_headings_keep_unreadable(wt, vdir)
    ar = Path(wt) / "scripts" / "book-text"
    if str(ar) not in sys.path:
        sys.path.insert(0, str(ar))
    try:
        import auto_remap  # noqa: E402  标题符／分段符位置修正（F-OV-12）
        auto_remap.fix_heading_breaks(str(vdir), ch)
    except Exception as e:  # noqa: BLE001
        print(f"  标题符修正跳过：{e}", file=sys.stderr)
    sync_headings_keep_unreadable(wt, vdir)     # fix_heading_breaks 可能又动了标题符：目录缓存再对一遍（汉书 14 的 F-OV-12）
    stored = None
    try:
        from .finish import store_table
        if store_lineage:
            stored = store_table(vdir, r["table"], book, _git(wt, "rev-parse", "--short", "HEAD").strip())
    except OSError as e:  # noqa: BLE001
        print(f"  对照表入库跳过：{e}", file=sys.stderr)
    stamp = None
    if store_lineage:      # 12-25：记下据以落书文的包切分指纹（审计「书文是否跟着 ★main」用；公开仓，不写标签）
        try:
            from .finish import store_pack_stamp
            import datetime as _dt
            stamp = store_pack_stamp(vdir, book, pack_dir_of(ws, ch), _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"))
        except Exception as e:  # noqa: BLE001
            print(f"  包指纹没记：{e}", file=sys.stderr)
    try:
        _pp = record_punct_pending(wt, vdir, ch, old_char)
        if _pp:
            print(f"   待补标点页 {_pp} 记入 scripts/punct_pending.tsv（原本 0 格、换后还没标点；补完要删行）", file=sys.stderr)
    except Exception as _e:  # noqa: BLE001
        print(f"  待补标点清单没记：{type(_e).__name__}: {_e}", file=sys.stderr)
    punct_note = ""
    try:
        _op = None
        _pj = Path(vdir) / f"{ch}.punct.json"
        if _pj.exists():
            _r = subprocess.run(["git", "show", f"HEAD:{_pj.relative_to(wt).as_posix()}"], cwd=wt, capture_output=True, text=True)
            _op = json.loads(_r.stdout) if _r.returncode == 0 and _r.stdout.strip() else None
        _pc = punct_cover_check(wt, vdir, ch, old_char, _op)
        punct_note = _pc["note"]
        if punct_note:
            print(f"   {punct_note}", file=sys.stderr)
    except Exception as _e:  # noqa: BLE001
        print(f"  漏标检查没做：{type(_e).__name__}: {_e}", file=sys.stderr)
    lc = _run([sys.executable, "scripts/local_check.py", "--dev"], wt)
    if lc.returncode and (stored is not None or stamp is not None):
        if stamp is not None:
            _t0 = Path(stamp).read_text(encoding="utf-8").splitlines()
            Path(stamp).write_text("\n".join(_t0[:-1]) + ("\n" if len(_t0) > 1 else ""), encoding="utf-8", newline="\n") if len(_t0) > 1 else Path(stamp).unlink(missing_ok=True)
        # book-text 校验器还不认 lineage/ 目录时（需 book-text 把 lineage 加进 ORIGINAL_SIDECAR_FILES）：不带对照表再核一遍，别因此整册落不了
        if stored is not None:
            drop_stored_table(stored)
        lc2 = _run([sys.executable, "scripts/local_check.py", "--dev"], wt)
        if lc2.returncode == 0:
            print("  对照表入库跳过：book-text 校验器不认 lineage/ 目录，已不带对照表落文本（对照表仍在 reports/_swap/book-text/）", file=sys.stderr)
        lc = lc2
    if lc.returncode:
        keep = out_dir / f"local_check_{book}.txt"
        keep.write_text(lc.stdout + lc.stderr, encoding="utf-8")
        _git(wt, "checkout", "-q", "--", ".")
        _git(wt, "clean", "-fdq", "--", "Book")
        return {"status": "local-check-fail", "why": f"local_check --dev 不过，见 {keep}", **r}
    ch_ = r["chars"]
    body = [f"{book}：换包，格号变动按格级对照表落 book-text（{', '.join(f'{k} {v}' for k, v in r['counts'].items())}）",
            f"字：{', '.join(f'{k} {v}' for k, v in ch_.items()) or '无变化'}"]
    dup = r["char_detail"].get("dup_new") or []
    if dup:
        body.append("疑似重复切（新增格与邻格同字，未改）：" + "、".join(f"{a}{c}" for a, _, c, _ in dup[:10]))
    body.append(f"人裁／手改受保护 {r.get('protected', 0)} 格，账平" + ("；" + "；".join(r["notes"]) if r.get("notes") else ""))
    if not merge:                               # collect：字由调用方定好了，「字：无变化」「原先就不同」两行不适用
        body = body[:1] + list(detail or [])
    if r.get("human_pre") and merge:
        body.append(f"人裁／手改与旧文本原先就不同 {len(r['human_pre'])} 格（多为异体／归一，未动）：" + "、".join(f"{a}{c}≠{o}" for a, _, c, o in r["human_pre"][:8]))
    if r.get("breaks_moved"):
        body.append("标题前分段符随标题挪（中间插进新增格）：" + "、".join(f"{o}→{n}" for o, n in r["breaks_moved"][:6]))
    if r["review"]:
        body.append(f"专名复核 {len(r['review'])} 条（改字落进专名）：" + "；".join(f"{x[1]} {x[4]}" for x in r["review"][:8]))
    if r["left"]:
        body.append(f"留待重标 {len(r['left'])} 条（closeout 现算为 A01–A03）：" + "；".join(f"{x[1]} {x[2]}" for x in r["left"][:6]))
    if punct_note:
        body.append(punct_note)
    body.append(gate_note)
    if kept_pages:
        body.append(f"⚠ 保留旧页 {kept_pages}：新包这些页整页缺或没有真字，保旧文、其余页照换；书线请查为什么缺（kept_old_pages.tsv）")
    if title:
        body[0] = title
    msg = (title or f"{book}：换包增删格，标点专名按对照表平移（patch）") + "\n\n" + "\n".join(body) + "\n\n" + "\n".join(records) + "\n"
    _git(wt, "add", "-A", "--", str(vdir.relative_to(wt)))
    cp = subprocess.run(["git", "-C", str(wt), "commit", "-q", "-F", "-"], input=msg, text=True, capture_output=True)
    if cp.returncode:            # 原先 check=True 只报「exit 128」，原因（锁／身份／磁盘／空提交…）在 stderr 里被吞（殿本册04，GM4 12-02）
        raise RuntimeError(scrub(f"git commit 失败（exit {cp.returncode}）：{(cp.stderr or cp.stdout).strip()[-600:]}"))
    from ..ops import blank_regress as _BR          # 有字→□ 且没开着的卡：退回／换包都不许留（GM3 12-28 总管令）；先开卡后推，被拦只停本册
    _br_why = _BR.guard_commit(wt, base, out_dir)
    if _br_why:
        return {"status": "blocked", "why": f"{book}：{_br_why}", **r}
    if push:
        from .. import dryguard
        dryguard.guard(f"book-text 推送（{book}）")
        # land-web 落 1.x 册定字（人裁在账、local_check 已过，用户 12-05「落，按小版本升」）：GUJI_LAND_1X_DIRECT=1 时直接推 dev，不走 swap 分支＋PR。
        # 起因：12-25 CI 令牌无 createPullRequest 权限，分支留着未合提交、殿本 01/02 册被整册跳过。换包（merge=True）仍走 PR。
        one_x_direct = bool(one_x and not merge and source == "land-web" and os.environ.get("GUJI_LAND_1X_DIRECT") == "1")
        dest = f"swap/{book}-1x" if (one_x and not one_x_direct) else "dev"
        rb_err = ""
        for i in range(14):                    # collect 多册（及按书并行的多个 job）同时推 dev：被抢先就 rebase 再推；12-05 殿本试跑 6 次仍被抢，加到 14 次
            if i:
                time.sleep(min(2 + 3 * i * random.random(), 25))
            if dest == "dev":
                # 云端 book-text 是 depth-1 检出：只 pull --rebase 取不到共同祖先，会一直 rebase 失败、推送被拒（12-05 殿本试跑 6 次全败的嫌疑）；先把历史加深再 rebase
                _git(wt, "fetch", "-q", "--depth", "200", "origin", "dev", check=False)
                # --autostash：工作区里别的册／别的文件有未提交改动时，裸 pull --rebase 会直接拒绝，之后一直被推送拒（殿本册01 12-05 03:36 又败，嫌疑）
                rb = subprocess.run(["git", "-C", str(wt), "pull", "-q", "--rebase", "--autostash", "origin", "dev"], capture_output=True, text=True)
                if rb.returncode:
                    rb_err = scrub((rb.stderr or rb.stdout).strip()[-200:])
                    print(f"  ⚠ book-text 推送前 rebase 失败（第 {i + 1} 次）：{scrub((rb.stderr or rb.stdout).strip()[-300:])}", flush=True)
                    subprocess.run(["git", "-C", str(wt), "rebase", "--abort"], capture_output=True, text=True)
            p = _run(["git", "push", "-q", "origin", f"HEAD:{'refs/heads/' + dest}"], wt)
            if p.returncode == 0:
                break
        else:
            diag = ""
            try:
                diag = " ｜ 诊断：" + " ".join(_git(wt, "status", "-sb", check=False).split("\n")[0:1]) \
                    + f" 本地 {_git(wt, 'rev-parse', '--short', 'HEAD', check=False).strip()} 远端 {_git(wt, 'ls-remote', '--heads', 'origin', 'dev', check=False).strip()[:12]}" \
                    + f" 浅={_git(wt, 'rev-parse', '--is-shallow-repository', check=False).strip()}" \
                    + f" 跟踪 origin/dev={_git(wt, 'rev-parse', '--short', 'origin/dev', check=False).strip()}" \
                    + f" FETCH_HEAD={_git(wt, 'rev-parse', '--short', 'FETCH_HEAD', check=False).strip()}" \
                    + f" 父={_git(wt, 'rev-parse', '--short', 'HEAD~1', check=False).strip()}" \
                    + f" 推送地址={scrub(_git(wt, 'remote', 'get-url', '--push', 'origin', check=False).strip())[:60]}" \
                    + f" 末次push={scrub(p.stderr.strip()[:200])}"
            except Exception:  # noqa: BLE001
                pass
            return {"status": "push-fail", "why": (f"rebase：{rb_err} ｜ " if rb_err else "") + p.stderr.strip()[-200:] + diag, **r}
        out = {"status": "pr-needed" if (one_x and not one_x_direct) else "pushed", "branch": dest, "commit": _git(wt, "rev-parse", "HEAD").strip(), "kept_pages": kept_pages, **r}
        if merge:
            out["swap_record"] = write_swap_record(ws, text_id, book, out["commit"], r.get("gate"))
        if one_x and not one_x_direct and open_pr_:
            out["pr"] = open_pr(wt, dest, f"{book} 换包（1.x）：格号变动按格级对照表落 book-text（patch）", "\n".join(body) + "\n\n" + "\n".join(records))
            if not out["pr"].startswith("failed"):
                out["status"] = "pr-opened"
        if out["status"] == "pushed":     # 记看板 bt.land（据以落的包标签；补丁记所依的包）。开 PR 的等合了由调用方记
            note_land(ws, book, ch, merge=merge, source=source, commit=out["commit"])
        return out
    return {"status": "committed", "commit": _git(wt, "rev-parse", "HEAD").strip(), "kept_pages": kept_pages, **r}


def _unreadable_headings(vdir: Path) -> dict[int, list]:
    """index.json 里 char／punct 文件不在盘上的章（稀疏检出、只取了本册）已有的 headings，按章序号 → 原值。"""
    try:
        idx = json.loads((Path(vdir) / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    keep = {}
    for i, c in enumerate(idx.get("chapters") or []):
        if not isinstance(c, dict) or "headings" not in c:
            continue
        stem = c.get("file") or (f"{c['n']:03d}" if isinstance(c.get("n"), int) else None)
        if not stem or not (Path(vdir) / f"{stem}.char.json").is_file() or not (Path(vdir) / f"{stem}.punct.json").is_file():
            keep[i] = c["headings"]
    return keep


def sync_headings_keep_unreadable(wt: Path, vdir: Path) -> None:
    """跑 book-text ``OV.sync_headings`` 重算目录缓存 headings，但**别章读不到数据文件时不删它的 headings**。
    ``sync_headings`` 把「char／punct 文件不在」当成「没有标题」而删键；工作树只检出本章时，会把别章（殿本 vol03 的 #437：98 章）
    的 headings 全删光。这里先记下读不到数据的章的 headings，同步后原样放回。"""
    keep = _unreadable_headings(vdir)
    _run([sys.executable, "-c", "import sys; sys.path.insert(0, 'scripts'); import original_version as OV; OV.sync_headings(sys.argv[1])", vdir], wt)
    if not keep:
        return
    ip = Path(vdir) / "index.json"
    idx = json.loads(ip.read_text(encoding="utf-8"))
    changed = False
    for i, h in keep.items():
        chs = idx.get("chapters") or []
        if i < len(chs) and chs[i].get("headings") != h:
            chs[i]["headings"] = h
            changed = True
    if changed:
        ip.write_text(json.dumps(idx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def drop_stored_table(stored: Path) -> None:
    """只删刚放进去的那张对照表；同版本目录早先已提交的 ``lineage/revisions/*.tsv`` 一张都不能动。
    ``lineage/revisions`` 和 ``lineage`` 只有在删完变空时才顺手删（本次新建的目录）。"""
    stored = Path(stored)
    stored.unlink(missing_ok=True)
    for d in (stored.parent, stored.parent.parent):
        try:
            d.rmdir()            # 非空会抛 OSError，留着
        except OSError:
            break


def pending_cells_of(ws: Path, text_id: str, ch: str) -> dict[str, dict]:
    """本册现在开着的待审条目 {格号: 条目 doc}（中心库条目文件本机副本；读不到就当没有，影响「待审保持现字」与「待审 □ 格写首选字」两条）。
    2026-11-27 起不再读 republish 出的整张新单（reports/<册>/_publish/）。"""
    from ..review import pending_items as P
    from ..datastore.workcopy import data_dir
    try:
        store = P.ItemStore.open(data_dir(ws), text_id, ch)
    except (OSError, ValueError):
        return {}
    since: dict[str, str] = {}          # 条目 id → 第一次带 recheck 标记的版本时间（换包填字全检复审卡的开卡时间）
    try:
        for line in store.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                v = json.loads(line)
                if (v.get("doc") or {}).get("recheck") and v.get("id") not in since:
                    since[v["id"]] = str(v.get("at") or "")
    except (OSError, ValueError):
        since = {}
    _ever = {r["cell"] for r in store.items.values() if r["state"] in ("closed", "withdrawn")}     # 曾关闭／撤回过卡的格（首选字不填）
    return {r["cell"]: {**(r.get("doc") or {}), "cell": r["cell"], "src": r.get("src"), "u": r.get("u"), "item_id": r.get("id"),
                        **({"_ever_closed": True} if r["cell"] in _ever else {}),
                        **({"recheck_since": since[r["id"]]} if r.get("id") in since and (r.get("doc") or {}).get("recheck") else {})}
            for r in store.items.values() if r["state"] == "open"}



FILL_LIST_COLS = ("书", "册", "格号", "u", "填的字", "卡号", "卡状态", "换包批或提交号")


def fill_list_path(text_id: str, vol: int | str) -> Path:
    """换包填字清单在 manager 仓里的位置（CV0／GM3 12-25 定）：guji_manager/data/fill_first_choice/<书 id>/fill_first_choice_volNN.tsv。"""
    return Path(__file__).resolve().parent.parent / "data" / "fill_first_choice" / text_id / f"fill_first_choice_vol{int(vol):02d}.tsv"


def read_fill_list(text_id: str, vol: int | str) -> list[dict]:
    """读填字清单（GM3 用）。目录／文件读不到抛错，不当空：这册没填过也要有（空）文件才算读到。"""
    p = fill_list_path(text_id, vol)
    if not p.exists():
        raise FileNotFoundError(f"填字清单不存在：{p}（没填过的册也应有只含表头的文件，或先确认 manager 版本带了 data/fill_first_choice）")
    lines = p.read_text(encoding="utf-8").splitlines()
    head = lines[0].split("\t") if lines else []
    if tuple(head) != FILL_LIST_COLS:
        raise ValueError(f"填字清单表头不对：{p}")
    return [dict(zip(head, ln.split("\t"))) for ln in lines[1:] if ln.strip()]


def _write_fill_list(text_id: str, vol: int | str, detail: list, commit: str) -> None:
    """换包提交后把这次填的格并进清单（同册同格号的旧行换成新行；没填也写出只含表头的文件）。要和换包同一次推 manager 仓。"""
    p = fill_list_path(text_id, vol)
    try:
        old = read_fill_list(text_id, vol) if p.exists() else []
    except ValueError:
        old = []
    new_keys = {d["格"] for d in detail}
    rows = [r for r in old if r["格号"] not in new_keys]
    for d in detail:
        rows.append({"书": text_id, "册": f"{int(vol):02d}", "格号": d["格"], "u": str(d["u"]), "填的字": d["字"], "卡号": str(d["卡号"]),
                     "卡状态": "开着", "换包批或提交号": commit[:10]})
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\t".join(FILL_LIST_COLS) + "\n" + "".join("\t".join(r[c] for c in FILL_LIST_COLS) + "\n" for r in rows), encoding="utf-8")
    print(f"填字清单写到 {p}（{len(detail)} 格新填；要和这次换包一起推 manager 仓）", file=sys.stderr)

def cmd_book_text(a, books: list[str]) -> int:
    ws = Path(a.workspace).resolve()
    src = Path(a.book_text).resolve()
    sp = (Path(_bt_dir(Path("."), a.text_id)).as_posix().lstrip("./"),)
    wt = _worktree(src, Path(a.worktree or (str(src) + "-swap")).resolve(), sparse=sp)
    out_root = ws / "reports" / "_swap" / "book-text"
    res = {}
    for b in books:
        export = Path(a.export) if a.export else _latest_export(ws, b)
        if not export or not export.exists():
            res[b] = {"status": "blocked", "why": "找不到导出目录（reports/<册>/_cycle/*/export），先 swap run 或给 --export"}
            continue
        from .. import land_text as _LT0
        _mk = _LT0.export_mark_problem(export)
        if _mk and _mk[0] == "failed":
            res[b] = {"status": "blocked", "why": f"{_mk[1]}：不拿它写 book-text；重跑 guji land {b} --text（成功会写成功标记）再换"}
            continue
        if _mk:
            print(f"⚠ {b} {_mk[1]}", file=sys.stderr)
        _worktree(src, wt)
        ch = _chapter(b)
        fill_pages = None
        if getattr(a, "only_pages", None):          # 页单换包：范围外的页不动、待审首选字也只填范围内（land --only-pages 同口径）
            if len(books) != 1:
                raise SystemExit("✗ --only-pages 一次只能换一册")
            from .. import land_text as _LT
            fill_pages = _LT.parse_scope(a.only_pages)
            export = _LT.restrict_export(export, book_text=src, text_id=a.text_id, chapter=ch, pages=fill_pages)
        r = do_book(wt, ws, b, a.text_id, export, note=a.note or f"{b} 换包（{export.parent.name}），增删格按格级对照表落 book-text",
                    push=a.push, pending=pending_cells_of(ws, a.text_id, ch), out_dir=out_root / b,
                    glyph_db=Path(a.glyph_db) if getattr(a, "glyph_db", None) else None, open_pr_=not getattr(a, "no_pr", False),
                    cv=Path(a.cv) if getattr(a, "cv", None) else None,
                    provenance=getattr(a, "provenance", None), fill_pages=fill_pages)
        res[b] = {k: v for k, v in r.items() if k not in ("char_detail", "left", "review", "fill_detail")}
        if r["status"] in ("pushed", "committed", "pr-needed", "pr-opened"):
            if a.push:      # 干跑（不 --push）不写 manager 仓里的清单，免得干跑污染
                _write_fill_list(a.text_id, ch, r.get("fill_detail") or [], r.get("commit") or "")
            # 12-25 换包收尾必做：书文里的 □ 都要有开着的待审卡（页单换包新增的 □ 不会自动开卡）；有缺就标「未收尾」，书线跑完命令再复查到 0
            try:
                from ..ops import blank_cards as _BC
                _pd = pack_dir_of(ws, ch)
                _t = _BC.tail_check(ws, a.text_id, ch, _bt_dir(wt, a.text_id) / "default" / f"{ch}.char.json", _pd)
            except Exception as _e:  # noqa: BLE001
                _t = {"n_blank": None, "n_missing": None, "summary": f"□ 卡检查出错：{type(_e).__name__}: {_e}", "cmds": [], "done": False}
            try:      # 12-25：账与书文的号对不上（账发了新 map、书文没跟上等）也报（先只告警；检查本身是 ops/uid_book_diff／page_gate）
                from .. import page_gate as _PG
                _led = _PG.load_local_ledger(ch)
                _cp = _bt_dir(wt, a.text_id) / "default" / f"{ch}.char.json"
                if _led is not None:
                    _bp = _PG.bad_pages(_led, json.loads(_cp.read_text(encoding="utf-8")))
                    res[b]["账书对账"] = {"错位页数": len(_bp), "页": sorted(_bp)[:40]}
                    if _bp:
                        res[b]["账书对账"]["修法"] = _PG.fix_lines(ch, _bp)
                    if _bp:
                        print(f"{b}\t⚠账与书文的号对不上：{len(_bp)} 页（{' '.join(str(x) for x in sorted(_bp)[:20])}），先只告警；明细 python3 -m guji_manager.ops.uid_book_diff", file=sys.stderr)
                else:
                    res[b]["账书对账"] = "没读到本机账，没对"
            except Exception as _e2:  # noqa: BLE001
                res[b]["账书对账"] = f"没对成：{type(_e2).__name__}: {_e2}"
            try:      # 12-25：重影格／空栏切成格（只告警；ops/ghost_cells）
                from ..ops import ghost_cells as _GC
                _pdg = pack_dir_of(ws, ch)
                _gw = _GC.scan(_pdg.parent, _pdg.name) if _pdg else None
                if _gw is not None:
                    res[b]["重影空栏"] = {"页数": len(_gw), "页": sorted(_gw)[:40]}
                    if _gw:
                        print(f"{b}\t⚠包里 {len(_gw)} 页有重影格／空栏切成格（{' '.join(str(x) for x in sorted(_gw)[:20])}），先只告警；明细 python3 -m guji_manager.ops.ghost_cells", file=sys.stderr)
            except Exception as _e3:  # noqa: BLE001
                res[b]["重影空栏"] = f"没查成：{type(_e3).__name__}: {_e3}"
            try:      # 12-25：终包须盖住账现行格（只告警；ops/ledger_vs_pack）
                from ..ops import ledger_vs_pack as _LP
                from .. import page_gate as _PG2
                _led2 = _PG2.load_local_ledger(ch)
                _pd2 = pack_dir_of(ws, ch)
                if _led2 is not None and _pd2 is not None:
                    _u = _LP.uncovered(_led2, _pd2.parent, _pd2.name, json.loads((_bt_dir(wt, a.text_id) / "default" / f"{ch}.char.json").read_text(encoding="utf-8")))
                    res[b]["终包未盖账现行格"] = _u if "error" in _u else {"格数": len(_u["cells"]), "书文在用": len(_u["book_uses"]), "可退": len(_u["free"]), "页": list(_u["pages"])[:40]}
                    if "error" not in _u and _u["cells"]:
                        print(f"{b}\t⚠终包没有、账里仍现行的格 {len(_u['cells'])} 个（书文在用 {len(_u['book_uses'])}、可退 {len(_u['free'])}）：先 uid advance 用终包再入一次退号才算收尾", file=sys.stderr)
            except Exception as _e4:  # noqa: BLE001
                res[b]["终包未盖账现行格"] = f"没查成：{type(_e4).__name__}: {_e4}"
            res[b]["blank_cards"] = _t
            res[b]["收尾"] = "完成" if _t["done"] else "未收尾（□ 卡没补齐或检查没做成）"
            if a.push:      # 换了书文就接着按 u 重挂开着的卡并核中心库（CV0 来信 #187）；干跑不动卡
                from . import card_remap as _CR
                _rm = _CR.after_swap(ws, a.text_id, b, ch, _bt_dir(wt, a.text_id) / "default" / f"{ch}.char.json", pages=fill_pages)
                res[b]["卡重挂"] = _rm
                if not _rm["done"]:
                    res[b]["收尾"] = ("未收尾（卡没重挂到位" + ("" if _t["done"] else "；□ 卡没补齐或检查没做成") + "）")
                print(f"{b}\t卡重挂：{_rm['summary']}" + ("" if _rm["done"] else "\t⚠未收尾：跑 " + "；".join(_rm["cmds"])), file=sys.stderr)
            print(f"{b}\t□卡检查：{_t['summary']}" + ("" if _t["done"] else "\t⚠未收尾：跑 blank_cards 的 cmds 开卡后再复查到 0"), file=sys.stderr)
        print(f"{b}\t{r['status']}\t{r.get('why', '')}", file=sys.stderr)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    if any(v.get("收尾", "完成") != "完成" for v in res.values()):      # □ 卡没补齐／卡没重挂／检查没做成：报错退出，不静默成功（GM2 12-28）
        print("✗ 书文已换，但收尾没完成，退出码 3：按各册「收尾」写的原因办（□ 卡看 blank_cards 的 cmds／ops.open_blank_cards，卡重挂看「卡重挂」的 cmds），办完复查", file=sys.stderr)
        return 3
    return 0 if all(v["status"] in ("pushed", "committed", "pr-needed", "pr-opened") for v in res.values()) else 2


def cmd_finish_merged(a, books: list[str]) -> int:
    """R8：合并后收尾。对照表取 book-text 版本目录 ``lineage/revisions/<册>-*.tsv`` 里最新的一张（含 ``--table`` 指定）。"""
    from . import finish as F
    ws, src = Path(a.workspace).resolve(), Path(a.book_text).resolve()
    vdir = _bt_dir(src, a.text_id) / "default"
    res = {}
    for b in books:
        tabs = sorted((vdir / F.REV_DIR).glob(f"{b}-*.tsv"), key=lambda p: p.stat().st_mtime)
        tp = Path(a.table) if getattr(a, "table", None) else (tabs[-1] if tabs else None)
        if tp is None:      # book-text 校验器还不认 lineage/ 时表没入库：退到本机 reports 里的那张
            loc = ws / "reports" / "_swap" / "book-text" / b / f"old_new_cells_vol{_vol(b):02d}.tsv"
            tp = loc if loc.exists() else None
        if not tp or not tp.exists():
            res[b] = {"status": "blocked", "why": f"book-text 里没有 {F.REV_DIR}/{b}-*.tsv（先 guji swap book-text 落文本并合并）"}
            continue
        raw = F.read_table(tp)
        rows = [dict(old=(r["旧格"].split(":", 1)[1] if r["旧格"] else ""), new=(r["新格"].split(":", 1)[1] if r["新格"] else ""),
                     kind=r["类别"], oc=r["旧字"], nc=r["新字"]) for r in raw]
        res[b] = {"status": "done", **F.finish(ws, b, rows, load_human(b), run=(tp.stem.split("-", 1)[1] if "-" in tp.stem else "local"), commit=getattr(a, "commit", "") or ""),
                  "table": str(tp)}
        allt = [F.read_table(p) for p in sorted((vdir / F.REV_DIR).glob(f"{b}-*.tsv"), key=lambda p: p.stat().st_mtime)]
        red = F.redirect_map(allt)
        rp = ws / "reports" / "_swap" / "finish" / b / "redirects.tsv"
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text("旧格\t现行格\n" + "".join(f"{o}\t{n or ''}\n" for o, n in sorted(red.items())), encoding="utf-8")
        res[b]["redirects"] = {"file": str(rp), "n": len(red)}
        print(f"{b}\tdone\t无锚人裁 {res[b].get('recheck', {}).get('n', '-')}\tredirect {len(red)}", file=sys.stderr)
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    return 0 if all(v["status"] == "done" for v in res.values()) else 2
