"""「跟随格」标记（CV0 12-25 定）：人裁当时这一格没在页上展示、用户是跟着同簇点的。裁定维持（字、级别、锚点不变、不降级），
只加一个布尔标，以后不当字形库新刻例、不当借库样本、不当考题用。

字段：events 里 ``payload.follow = true``；text_decision 里 ``extra.follow = true``（同时 ``extra._ev.p.follow``，cv 读 Event 时也读得到）。
读口统一用 :func:`is_follow`。

命令：``guji decision follow <ws> --book 04 --u-file 清单.txt [--batch 批名] [--apply]``，缺省干跑；每个 u 取该册这个 u 的
level=human 行（可按批名收窄），只列、不写；``--apply`` 经 Worker ``POST /v1/decision/annotate``（只合并 extra 的白名单键，
不碰 value／level／u／cellKey）加标，写后读回核。"""
from __future__ import annotations

import json

FIELD = "follow"
#: 接口（Worker annotate）上线、标记写进库之前的过渡清单：ws、册、u、批名、备注。上线并写库后撤。不含会员号。
LIST_NAME = "跟随格.tsv"


def _list_path():
    from . import ai_hold as _ah
    return _ah._F.with_name(LIST_NAME)


_LIST_CACHE: dict = {}


def follow_list() -> set[tuple[str, int, int]]:
    """过渡清单 → {(ws, 册数字, u)}。按文件修改时间缓存。"""
    p = _list_path()
    try:
        mt = p.stat().st_mtime
    except OSError:
        return set()
    if _LIST_CACHE.get("mt") != mt:
        out = set()
        for ln in p.read_text(encoding="utf-8").splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 3 and c[1].strip().isdigit() and c[2].strip().isdigit():
                out.add((c[0].strip(), int(c[1]), int(c[2])))
        _LIST_CACHE.update(mt=mt, v=out)
    return _LIST_CACHE["v"]


def in_follow_list(ws, book, u) -> bool:
    try:
        return (str(ws), int(str(book).lstrip("0") or 0), int(u)) in follow_list()
    except (TypeError, ValueError):
        return False


def is_follow(x, ws: str | None = None) -> bool:
    """决定行（text_decision，含 extra）、事件 dict（payload）或 cv Event 对象，带了跟随标、或在过渡清单里，就是 True。
    ``ws`` 缺省取行里的 ws；清单按（ws, 册, u）认。"""
    if x is None:
        return False
    if isinstance(x, dict) and in_follow_list(ws or x.get("ws"), x.get("book"), x.get("u")):
        return True
    if not isinstance(x, dict):
        pl = getattr(x, "payload", None)
        return bool(isinstance(pl, dict) and pl.get(FIELD))
    ex = x.get("extra")
    if isinstance(ex, str):
        try:
            ex = json.loads(ex)
        except ValueError:
            ex = None
    if isinstance(ex, dict):
        if ex.get(FIELD) or ((ex.get("_ev") or {}).get("p") or {}).get(FIELD):
            return True
    pl = x.get("payload") or ((x.get("_ev") or {}).get("p")) or {}
    return bool(isinstance(pl, dict) and pl.get(FIELD))


def read_us(path: str) -> list[int]:
    out = []
    for ln in open(path, encoding="utf-8"):
        t = ln.strip().split("\t")[0].split(",")[0].strip()
        if t and not t.startswith("#"):
            out.append(int(t))
    return sorted(set(out))


def plan(dc, ws: str, book: str, us: list[int], batch: str | None = None) -> dict:
    """按 u 找人裁行：{'rows': [待加标行], 'already': 已带标的数, 'missing': 没有人裁行的 u}。每个 u 一次小查询（带册）。"""
    rows, already, missing = [], 0, []
    for u in us:
        got = [d for d in dc.list_page(ws, book=book, u=u)[0] if d.get("level") == "human" and (not batch or d.get("batch") == batch)]
        if not got:
            missing.append(u)
            continue
        for d in got:
            if is_follow(d):
                already += 1
            else:
                rows.append(d)
    return {"rows": rows, "already": already, "missing": missing}


def run(dc, ws: str, book: str, u_file: str, *, batch: str | None, apply: bool) -> int:
    us = read_us(u_file)
    pl = plan(dc, ws, book, us, batch)
    print(f"{ws} 册{book}：清单 {len(us)} 个 u；人裁行待加标 {len(pl['rows'])}、已带标 {pl['already']}、没有人裁行的 u {len(pl['missing'])}"
          + (f"（{pl['missing'][:10]}）" if pl["missing"] else ""))
    if not apply:
        print("（只是干跑；加 --apply 才写）")
        return 0
    ids = [d["id"] for d in pl["rows"]]
    n = dc.annotate(ws, ids, {FIELD: True}) if ids else 0
    bad = [d["id"] for d in plan(dc, ws, book, us, batch)["rows"]]       # 读回：还有没带标的就报
    print(f"已加标 {n} 条；读回后仍未带标 {len(bad)} 条" + (f"：{bad[:5]}" if bad else ""))
    return 1 if bad else 0
