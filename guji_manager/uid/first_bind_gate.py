"""首次建账闸（GM2 12-23，全上古文 003 标 main 自动建账、002 同理）。

页上有按格号记的旧裁定（没有 u），而这页现行切分与它们对不上（整页换列、改过竖线、多/少一格）时，首次入账把「格号」当成身份发号，
之后补 u、迁移裁定都会把旧裁定绑到隔壁格。这里只在**账里还没有这一页**（首次入账）时查：这页上按格号记的裁定（AI、机器、人、读者都算，
至少 ``MIN_N`` 条）里，裁定字在**移一列或移一格**（同格号的 col±1、slot±1）后现行切分上对得上的条数 ``best``，若比原位对上的条数 ``h0``
多 ``MARGIN`` 条以上、且占这页裁定的 ``FRAC`` 以上，就判错位页，整次不入账（``FirstBindSuspect``），列页号和移位方向。
不看「裁定与机器字不同」——AI 与机器字本来就常不同，只有「隔壁格对得上」才是错位的硬特征。
标定（12-23）：全上古文 003 换列页判出 11/12（p50 页眉墨钉，隔壁也对不上，漏）；002 旧包判出 p4、p105（slot+1 整页错一格），
别的页放行；汉书 15、21 两册 0 误拦。``GUJI_UID_FIRST_BIND_OK=<册>:<页,页>`` ＋ ``GUJI_UID_FIRST_BIND_WHY`` 放行点名页（核过的，记日志）。读不到裁定库（没令牌、网络）不拦，只在提示里说没查。"""
from __future__ import annotations

import os
import sys

MIN_N = 3
FRAC = 0.5
MARGIN = 3
_RE = None


class FirstBindSuspect(SystemExit):
    def __init__(self, book: str, pages: dict):
        self.pages = dict(pages)
        lst = "；".join(f"第 {p} 页 {n} 条裁定里 {b} 条在隔壁格（{d}）对上、原位只对上 {h}" for p, (b, n, d, h) in sorted(pages.items())[:12])
        super().__init__(f"✗ {book}：{len(pages)} 页首次入账前发现按格号记的旧裁定错位（疑似换列、改过竖线、多/少一格）：{lst}。"
                         "账没建（标 main 本身不受影响）。先把这些页的旧裁定按旧包坐标迁移（补 u 副本）再建账；"
                         "核过确实可以按格号建，才设 GUJI_UID_FIRST_BIND_OK=<册>:<页,页>（如 002:4,105）并同时设 GUJI_UID_FIRST_BIND_WHY=<理由>；只放点名页")


def load_rulings(book: str) -> list[tuple[str, str, str]] | None:
    """这册全部裁定（四个级别）的 (cell_key, value, level)；读不到返回 None。"""
    try:
        from ..col_leak import ws_id
        from ..decisions_client import DecisionsClient
        ws = ws_id()
        if not ws:
            return None
        dc = DecisionsClient()
        out: list[tuple] = []
        for level in ("ai", "machine", "human", "reader"):
            cur = 0
            while True:
                rows, cur, more = dc.rows_page(ws, since_seq=cur, level=level, book=str(book))
                out += [(str(r.get("cell_key") or ""), str(r.get("value") or ""), level, str(r.get("batch") or "")) for r in rows
                        if r.get("u") is None and r.get("cell_key") and r.get("value")]
                if not more:
                    break
        return out
    except BaseException:  # noqa: BLE001 —— 没令牌／网络：不拦
        return None


def _shifts(key: str) -> dict[str, str]:
    import re
    parts = key.split(":")
    m = re.fullmatch(r"(\d+)([ab]*)", parts[3]) if len(parts) == 4 and parts[2].lstrip("-").isdigit() else None
    if not m:
        return {}
    b, p, c = parts[0], parts[1], int(parts[2])
    sl, sub = int(m.group(1)), m.group(2)
    return {"列-1": f"{b}:{p}:{c - 1}:{parts[3]}", "列+1": f"{b}:{p}:{c + 1}:{parts[3]}",
            "格-1": f"{b}:{p}:{c}:{sl - 1}{sub}", "格+1": f"{b}:{p}:{c}:{sl + 1}{sub}"}


#: 只有这两级对不上时，首次建账闸不拦（非人裁，新包会重新判）：列清单、不绑、照常建账；有 human／reader／级别不明的仍拦（GM2 12-27）
SOFT_LEVELS = frozenset({"ai", "machine"})


def suspect_pages(cuts: dict[int, dict[str, str | None]], rulings: list[tuple],
                  min_n: int = MIN_N, frac: float = FRAC, margin: int = MARGIN) -> dict[int, tuple[int, int, str, int]]:
    """cuts：{页: {格号: 现行字}}（首次入账的页）；rulings：[(cell_key, 字)]（没有 u 的）。
    返回 {页: (移位后对上数, 裁定总数, 方向, 原位对上数)}。"""
    per: dict[int, set] = {}
    for r in rulings:
        k, v = r[0], r[1]
        parts = k.split(":")
        if len(parts) >= 4 and parts[1].isdigit() and int(parts[1]) in cuts:
            per.setdefault(int(parts[1]), set()).add((k, v))
    out = {}
    for p, rs in per.items():
        n = len(rs)
        if n < min_n:
            continue
        ch = cuts[p]
        h0 = sum(ch.get(k) == v for k, v in rs)
        hits = {d: 0 for d in ("列-1", "列+1", "格-1", "格+1")}
        for k, v in rs:
            for d, kk in _shifts(k).items():
                if ch.get(kk) == v:
                    hits[d] += 1
        d = max(hits, key=hits.get)
        if hits[d] >= h0 + margin and hits[d] >= frac * n:
            out[p] = (hits[d], n, d, h0)
    return out


def _waiver(book: str) -> tuple[bool, set[int]]:
    """放行变量 ``GUJI_UID_FIRST_BIND_OK``：``<册>:<页,页>[;<册>:<页>…]`` 只放行点名册的点名页（如 ``002:4,105``，其余页照拦）；
    ``1`` 是整册整次放行（旧写法，不推荐）。两种都必须同时设 ``GUJI_UID_FIRST_BIND_WHY=<理由>``，没理由不放行。
    返回（整册放行, 本册点名页集）。"""
    v = (os.environ.get("GUJI_UID_FIRST_BIND_OK") or "").strip()
    if not v:
        return False, set()
    if not (os.environ.get("GUJI_UID_FIRST_BIND_WHY") or "").strip():
        print("ⓘ GUJI_UID_FIRST_BIND_OK 要同时设 GUJI_UID_FIRST_BIND_WHY=<理由>，没设，不放行", file=sys.stderr)
        return False, set()
    if v == "1":
        return True, set()
    pages: set[int] = set()
    for part in v.split(";"):
        b, _, ps = part.strip().partition(":")
        if b == str(book):
            pages |= {int(x) for x in ps.replace("，", ",").split(",") if x.strip().isdigit()}
    return False, pages


def _log_waive(book: str, pages) -> None:
    import datetime as dt
    import json
    line = json.dumps({"ts": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "book": str(book), "pages": sorted(pages),
                       "why": os.environ.get("GUJI_UID_FIRST_BIND_WHY", "")}, ensure_ascii=False)
    print(f"ⓘ 首次建账闸放行 {book} 第 {sorted(pages)} 页（理由：{os.environ.get('GUJI_UID_FIRST_BIND_WHY')}）", file=sys.stderr)
    try:
        p = os.path.expanduser("~/.guji/first_bind_waive.log")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def check(book: str, first_pages: dict, rulings=None) -> dict[int, tuple[int, int]]:
    """first_pages：{页: Cut}（账里还没有的页）。返回可疑页；读不到裁定返回空。放行见 ``_waiver``。"""
    if not first_pages:
        return {}
    whole, ok_pages = _waiver(book)
    if whole:
        _log_waive(book, first_pages)
        return {}
    rs = rulings if rulings is not None else load_rulings(book)
    if rs is None:
        print(f"ⓘ {book}：没读到裁定库，首次建账闸没查", file=sys.stderr)
        return {}
    cuts = {int(p): {c.id: c.c for c in (cut.cells or [])} for p, cut in first_pages.items()}
    sus = suspect_pages(cuts, rs)
    waived = {p for p in sus if p in ok_pages}
    if waived:
        _log_waive(book, waived)
    soft = soft_pages(rs, [p for p in sus if p not in waived])
    for p in sorted(soft):
        print(f"ⓘ {book}：第 {p} 页按格号记的旧裁定错位（隔壁格对上 {sus[p][0]}／{sus[p][1]} 条），但这页只有 AI／机器级裁定、没有用户和读者票："
              f"不绑新号、照常建账；这些旧裁定仍按格号读，换列后会落到别的字上，建账前建议作废（留档可恢复，见下）", file=sys.stderr)
    for line in void_hints(book, rs, soft):
        print(line, file=sys.stderr)
    return {p: v for p, v in sus.items() if p not in waived and p not in soft}


def void_hints(book: str, rulings, pages) -> list[str]:
    """软通过页上旧裁定的作废命令（按批次分组，先演练再 --apply；删的行整行记进 u_void，可恢复）。"""
    by_batch: dict[str, list[str]] = {}
    for r in rulings:
        parts = str(r[0]).split(":")
        if len(parts) >= 4 and parts[1].isdigit() and int(parts[1]) in set(int(x) for x in pages):
            by_batch.setdefault(r[3] if len(r) > 3 and r[3] else "<批名>", []).append(str(r[0]))
    out = []
    for b, keys in sorted(by_batch.items()):
        ks = " ".join(f"--key {k}" for k in sorted(set(keys)))
        out.append(f"   作废：python -m guji_manager.datastore.ruling_void --ws <工作区> --kind confirm --batch {b} {ks} "
                   f"--by <谁> --reason \"{book} 首次建账前作废按格号记的旧 AI／机器裁定（换列错位）\"（先演练，核对后加 --apply；机器级若报不是 confirm，改按 ruling_void 提示的 --kind）")
    return out


def soft_pages(rulings, pages) -> set[int]:
    """``pages`` 里整页裁定都只有 ai／machine 级的页（有 human／reader／级别不明（二元组）的一条都不算）。"""
    lv: dict[int, set] = {}
    for r in rulings:
        parts = str(r[0]).split(":")
        if len(parts) >= 4 and parts[1].isdigit():
            lv.setdefault(int(parts[1]), set()).add(r[2] if len(r) > 2 else None)
    return {int(p) for p in pages if lv.get(int(p)) and lv[int(p)] <= SOFT_LEVELS}
