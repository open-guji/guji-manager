"""「跟随格」标记（CV0 12-25 定）：人裁当时这一格没在页上展示、用户是跟着同簇点的。裁定维持（字、级别、锚点不变、不降级），
只加一个布尔标，以后不当字形库新刻例、不当借库样本、不当考题用。

字段：events 里 ``payload.follow = true``；text_decision 里 ``extra.follow = true``（同时 ``extra._ev.p.follow``，cv 读 Event 时也读得到）。
读口统一用 :func:`is_follow`。

**现在只用名单**：tools/dianjiao/ai_hold/跟随格.tsv（ws、册、u、批名、备注；唯一真源，读 dev 最新）。只用于「不当字形库刻例、
借库样本、考题」，不改级别、不改裁定。Worker 的 annotate 接口暂不加（CV0 12-25 07:31Z），``decision follow --apply`` 暂未启用。
命令：``guji decision follow <ws> --book 04 --u-file 清单.txt [--batch 批名]``：干跑，列出该册这些 u 的人裁行、已在名单的数、没有人裁行的 u。"""
from __future__ import annotations

import json

FIELD = "follow"
#: 接口（Worker annotate）上线、标记写进库之前的过渡清单：ws、册、u、批名、备注。上线并写库后撤。不含会员号。
LIST_NAME = "跟随格.tsv"


def _list_text() -> str:
    """名单真源：manager 的 tools/dianjiao/ai_hold/跟随格.tsv，读法同停落名单（读 dev 最新，读不到用本机文件）。"""
    from . import ai_hold as _ah
    try:
        return _ah._ahd.read_text(_ah._F.with_name(LIST_NAME))
    except OSError:
        return ""


def follow_list() -> set[tuple[str, int, int]]:
    """名单 → {(ws, 册数字, u)}。"""
    out = set()
    for ln in _list_text().splitlines():
        c = ln.split("\t")
        if ln.strip() and not ln.startswith("#") and len(c) >= 3 and c[1].strip().isdigit() and c[2].strip().isdigit():
            out.add((c[0].strip(), int(c[1]), int(c[2])))
    return out


def in_follow_list(ws, book, u) -> bool:
    """按 ws＋册＋u 认（u 每册各自编号）；行里没有册的（book 为空）退回只按 ws＋u。"""
    try:
        L = follow_list()
        if book in (None, ""):
            return any(w == str(ws) and uu == int(u) for w, _, uu in L)
        return (str(ws), int(str(book).lstrip("0") or 0), int(u)) in L
    except (TypeError, ValueError):
        return False


def is_follow(x, ws: str | None = None) -> bool:
    """以名单为准（CV0 12-25：中心库不动，只用名单）；名单没有时也认行里已带的 follow 字段（将来若写库）。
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
            if in_follow_list(ws, book, u) or is_follow(d, ws=ws):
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
        print("（只是干跑；写入走名单：把 ws、册、u、批名追加进 tools/dianjiao/ai_hold/跟随格.tsv）")
        return 0
    raise SystemExit("decision follow --apply 暂未启用：中心库不加标记接口（CV0 12-25），跟随格只用名单 tools/dianjiao/ai_hold/跟随格.tsv")
    ids = [d["id"] for d in pl["rows"]]
    n = dc.annotate(ws, ids, {FIELD: True}) if ids else 0
    bad = [d["id"] for d in plan(dc, ws, book, us, batch)["rows"]]       # 读回：还有没带标的就报
    print(f"已加标 {n} 条；读回后仍未带标 {len(bad)} 条" + (f"：{bad[:5]}" if bad else ""))
    return 1 if bad else 0
