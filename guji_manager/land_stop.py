"""按「页／u」停落名单拦落字（GM4 12-24，GM2 提、协调者定）。

背景：uid 账有的列挪了号，汉书、后汉书、三国志、脉经按 u 落字会落到隔壁格，CV0 令这四本整本暂停往书文落新字。
GM2 要把整本停改成只停名单里的格：``tools/dianjiao/ai_hold/停落名单-页.tsv``（书、ws、册、页、原因）和 ``停落名单-u.tsv``（书、ws、册、书文格、u、…）。
页或 u 任一命中就拦；任何来源（用户票、--from-batch、--cell-file、定时收单、对账补落）、任何级别（含人裁）都拦；名单外照常落。

**默认不生效**：环境变量 ``GUJI_LAND_STOP=list`` 才启用（等 CV0 点头；在那之前四本继续整本停，开关不在这里）。
启用后，名单文件缺失或读不出时，这四本一律不落（不能默认放行）。
页按「现行书文里该格所在页」判，调用方传 book-text 现格的页和 u，不用票上的旧格号。
被拦的票不写事件、不标已消费，名单行撤掉后下一趟自然补落（land-web 另记入「待换包后落」清单）。
"""
from __future__ import annotations

import os
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "ai_hold"
PAGES_F = _DIR / "停落名单-页.tsv"
US_F = _DIR / "停落名单-u.tsv"

#: 受名单约束的四本：书名 → ws（书 ID）。名单里每行的书名和 ws 必须对得上，对不上（含不认识的书名）＝名单坏，四本一律不落
#: （12-24 v1 名单把三国志写成了康熙字典的 ws，v2 起改对，这里加校验防再发生）。
BOOKS = {"汉书": "988g89tszv", "后汉书": "988g25ri0x", "三国志": "988g44mdch", "脉经": "99k3i35yww"}
COVERED = frozenset(BOOKS.values())

_cache: dict = {}


def active() -> bool:
    return os.environ.get("GUJI_LAND_STOP", "").strip().lower() == "list"


def _vol(v) -> str:
    s = str(v).strip()
    return str(int(s)) if s.isdigit() else s


def _read(path: Path, need: int) -> list[list[str]]:
    rows = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        c = ln.split("\t")
        if c[0] == "书":            # 表头
            continue
        if len(c) < need:
            raise ValueError(f"{path.name} 有列数不够的行：{ln[:60]}")
        rows.append(c)
    return rows


def load() -> tuple[set, set, str | None]:
    """(页集合 {(ws,册,页)}, u 集合 {(ws,册,u)}, 错误)。错误非空＝名单读不出，调用方要整本不落。按文件修改时间缓存。"""
    try:
        key = (PAGES_F.stat().st_mtime_ns, US_F.stat().st_mtime_ns, str(PAGES_F), str(US_F))
    except OSError as e:
        return set(), set(), f"停落名单文件缺失（{type(e).__name__}: {e}）"
    if _cache.get("key") == key:
        return _cache["v"]
    try:
        prow, urow = _read(PAGES_F, 4), _read(US_F, 5)
        for c in prow + urow:
            if BOOKS.get(c[0]) != c[1]:
                raise ValueError(f"书名与 ws 对不上：{c[0]}／{c[1]}")
        pages = {(c[1], _vol(c[2]), int(c[3])) for c in prow}
        us = {(c[1], _vol(c[2]), int(c[4])) for c in urow}
        v = (pages, us, None)
    except Exception as e:  # noqa: BLE001
        v = (set(), set(), f"停落名单读不出（{type(e).__name__}: {str(e)[:100]}）")
    _cache["key"], _cache["v"] = key, v
    return v


def check(ws: str, vol, page, u=None) -> str | None:
    """这格该不该拦：返回原因（要拦）或 None。page／u 取 book-text 现行格的页和 u。未启用、或不是这四本：None。"""
    if not active() or ws not in COVERED:
        return None
    pages, us, err = load()
    if err:
        return f"{err}，这四本一律不落"
    vol = _vol(vol)
    if page is not None and (ws, vol, int(page)) in pages:
        return f"在停落名单-页.tsv（册{vol} 页{page}）"
    if u is not None and (ws, vol, int(u)) in us:
        return f"在停落名单-u.tsv（册{vol} u{u}）"
    return None


def filter_cells(ws: str, vol, cells: dict, u_of: dict) -> tuple[dict, dict[str, str]]:
    """cells：{格号「页:列:格」: 任意值}；u_of：{格号: u}（book-text 现行）。返回 (放行的, {被拦格号: 原因})。"""
    if not active() or ws not in COVERED:
        return cells, {}
    keep, held = {}, {}
    for k, v in cells.items():
        try:
            pg = int(str(k).split(":")[0])
        except ValueError:
            pg = None
        why = check(ws, vol, pg, u_of.get(k))
        if why:
            held[k] = why
        else:
            keep[k] = v
    return keep, held


# ── 第二道：每票落字前逐格比「投票时看到的字和框」与「这个 u 现在的字和框」（CV0 12-24 点头的条件）─────────────────────────────
#: 只放用户本人和会员票；AI 级（--from-batch 的 AI 批、--cell-file 的 ai 级）另用开关 GUJI_LAND_STOP_AI=1 才放
def ai_allowed() -> bool:
    return os.environ.get("GUJI_LAND_STOP_AI", "").strip() == "1"


def _iou(a, b) -> float:
    ax, ay, aw, ah = (float(x) for x in a)
    bx, by, bw, bh = (float(x) for x in b)
    ix = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0.0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def _row_cell(row: dict, u: int):
    """账行里 u 对应的 (格号, 框, 字)；u 不在这一行返回 None。"""
    for k, uu in (row.get("map") or {}).items():
        if int(uu) == int(u):
            return k, (row.get("boxes") or {}).get(k), (row.get("chars") or {}).get(k)
    return None


def frame_check(v: dict, ledger_lines: list[dict] | None, iou_min: float = 0.5, text_char: str | None = None) -> tuple[str | None, dict]:
    """逐格比框：返回 (不落原因｜None＝对得上, 明细 {then_box, then_char, now_box, now_char, iou})。

    「投票时看到的」＝账里 (页, cells_sha=票的 page_sha) 那一行里这个 u 的框和字；「现在的」＝同页账里最后一行（现行）这个 u 的框，和 book-text 现行这个 u 的书文字（``text_char``）。
    框每票都比，不论格号变没变（账挪号时格号可能看着一样）。字比的是「投票时页面上显示的现字」和「现在这个 u 的书文字」，**不是票字**（票字是用户选的新字，改字票本来就和书文不同）；
    投票时那一行账没记字、或书文现在是 □／空，字这一项不比。
    票没记 page_sha（老票、点名表、事件里没有）＝记不到投票时的框，**比不了就当对不上**，不落、单列；账读不到、账里没有那一行、
    两边任一边账没记框也同样。框 IoU < ``iou_min``，或两边都有字却不同＝对不上。"""
    det: dict = {}
    u, ps = v.get("u"), v.get("page_sha")
    if u is None:
        return "票没有 u，框比不了", det
    if not (isinstance(ps, str) and ps.strip()):
        return "票没记页状态戳（page_sha），投票时的框比不了", det
    if not ledger_lines:
        return "身份账没读到，框比不了", det
    try:
        pg = int(str(v.get("a") or "").split(":")[0])
    except ValueError:
        return "票上格号读不出页，框比不了", det
    rows = [d for d in ledger_lines if isinstance(d, dict) and d.get("kind") == "uid_ledger" and d.get("page") is not None and int(d["page"]) == pg]
    old = next((d for d in reversed(rows) if d.get("cells_sha") == ps), None)
    cur = next((d for d in reversed(rows) if not d.get("view") and d.get("cells_sha")), None)
    if old is None:
        return f"页状态账里没有投票时那一行（page_sha={ps[:16]}）", det
    if cur is None:
        return "账里这一页没有现行行，框比不了", det
    o, c = _row_cell(old, u), _row_cell(cur, u)
    if o is None:
        return f"投票时那一行里没有 u={u}", det
    if c is None:
        return f"现行账里没有 u={u}（已并号或作废）", det
    det = {"then_cell": o[0], "then_box": o[1], "then_char": o[2], "now_cell": c[0], "now_box": c[1], "now_char": c[2]}
    if not o[1] or not c[1]:
        return "账里没记框，比不了", det
    det["iou"] = round(_iou(o[1], c[1]), 3)
    if det["iou"] < iou_min:
        return f"框对不上（IoU {det['iou']}＜{iou_min}）", det
    det["text_char"] = text_char
    if o[2] and text_char and text_char not in "□〓▣○" and o[2] not in "□〓▣○" and o[2] != text_char:
        return f"投票时所见字≠书文现字（{o[2]}→{text_char}）", det
    return None, det
