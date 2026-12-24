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
