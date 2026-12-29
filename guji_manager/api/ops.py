"""操作白名单。调用方只能选这里登记的操作、给登记过的参数；不接受 SQL、表名或 R2 key。

取数尽量用现有读函数：``datastore.packs``（产物包与 main 指针）、``pending_stats.load_items``（待审条目，
扣已落定的口径同网站）、``jobs.store``（任务库）。看板 ``progress_volume`` 现有代码里没有带这些列的读函数，这里写一句查询。
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Callable

from .access import CENTRAL_TOKEN_ENV, JOBS_TOKEN_ENV, Access
from .errors import CODES, ApiError

# ---------------------------------------------------------------- 参数定义与校验

#: 工作区名、cv 册名、包标签：进 R2 路径的段，只许 ASCII 字母数字和 ``_.-``，不能以点开头
NAME = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}"
BOOK_ID = r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}"
VOL = r"[0-9]{1,6}"


@dataclass(frozen=True)
class P:
    type: str                         # "str" | "int"
    help: str
    required: bool = False
    default: object = None
    pattern: str | None = None
    choices: tuple[str, ...] | None = None
    min: int | None = None
    max: int | None = None

    def describe(self) -> dict:
        out = {"type": self.type, "required": self.required, "help": self.help}
        for k in ("default", "pattern", "choices", "min", "max"):
            v = getattr(self, k)
            if v is not None:
                out[k] = list(v) if isinstance(v, tuple) else v
        return out

    def check(self, name: str, v):
        def bad(why: str):
            raise ApiError("invalid_params", f"参数 {name} {why}", param=name)
        if self.type == "int":
            if not isinstance(v, int) or isinstance(v, bool):
                bad("须是整数")
            if self.min is not None and v < self.min:
                bad(f"不能小于 {self.min}")
            if self.max is not None and v > self.max:
                bad(f"不能大于 {self.max}")
            return v
        if not isinstance(v, str):
            bad("须是字符串")
        if self.choices is not None and v not in self.choices:
            bad(f"须是 {'、'.join(self.choices)} 之一")
        if self.pattern is not None and not re.fullmatch(self.pattern, v):
            bad("格式不对（见 describe 里的 pattern）")
        return v


def paging(default: int = 50, max_limit: int = 200, max_offset: int = 100_000) -> dict[str, P]:
    return {"limit": P("int", "本页最多几条", default=default, min=1, max=max_limit),
            "offset": P("int", "跳过前几条（翻页用返回的 page.next_offset）", default=0, min=0, max=max_offset)}


@dataclass(frozen=True)
class Op:
    name: str
    help: str
    params: dict[str, P]
    run: Callable[[Access, dict], tuple[object, dict | None]]
    returns: dict
    credential: str | None = None      # 要哪个只读令牌变量
    requires: tuple[str, ...] = ()     # 额外依赖
    mode: str = "read"                 # 以后加写操作时用 "write"


def validate(op: Op, params: dict) -> dict:
    unknown = sorted(k for k in params if k not in op.params)
    if unknown:
        raise ApiError("invalid_params", "有这个操作不认识的参数",
                       unknown=[k for k in unknown if re.fullmatch(r"[A-Za-z0-9_]{1,40}", k)],
                       allowed=sorted(op.params))
    out = {}
    for name, spec in op.params.items():
        v = params.get(name)
        if v is None:                  # 没给和给 null 一样
            if spec.required:
                raise ApiError("invalid_params", f"缺参数 {name}", param=name)
            out[name] = spec.default
        else:
            out[name] = spec.check(name, v)
    return out


def _page(rows: list, limit: int, offset: int, max_offset: int, total: int | None = None) -> tuple[list, dict]:
    """``rows`` 从 offset 起、比 limit 多取一条（用来判有没有下一页）。"""
    items = rows[:limit]
    more = len(rows) > limit
    nxt = offset + len(items) if more else None
    page = {"limit": limit, "offset": offset, "returned": len(items), "has_more": more,
            "next_offset": nxt if nxt is not None and nxt <= max_offset else None}
    if total is not None:
        page["total"] = total
    return items, page


def _pick(d: dict, keys) -> dict:
    return {k: d.get(k) for k in keys}


_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s\"'<>）]+", re.I)
_IP = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?(?![\w.])")


def _scrub(v):
    """任务和包里的自由文字（报错、进展、备注）：地址、IP 抹掉。"""
    if isinstance(v, str):
        return _IP.sub("<ip>", _URL.sub("<url>", v))
    if isinstance(v, dict):
        return {k: _scrub(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_scrub(x) for x in v]
    return v


# ---------------------------------------------------------------- describe

def op_describe(access: Access, p: dict):
    names = [p["name"]] if p["name"] else list(OPS)
    if p["name"] and p["name"] not in OPS:
        raise ApiError("unknown_operation")
    ops = [{"name": o.name, "mode": o.mode, "help": o.help, "credential_env": o.credential,
            "requires": list(o.requires), "paginated": "offset" in o.params,
            "params": {k: v.describe() for k, v in o.params.items()}, "returns": o.returns}
           for o in (OPS[n] for n in names)]
    errors = [{"code": c, "exit_code": e, "message": m} for c, (e, m) in CODES.items()]
    return {"operations": ops, "errors": errors}, None


# ---------------------------------------------------------------- 看板：册状态

VOLUME_COLS = ("book_id", "vol", "book_title", "vol_title", "ws", "cv_book", "stage", "text_version",
               "punct_version", "entity_version", "proofing", "frozen_version", "cv_version", "corpus",
               "glyph_pin", "cells_total", "pending_review", "human_judged", "pending_at", "punct_status",
               "updated_at")
STAGES = ("todo", "pipeline", "rough", "fine", "released")


def _label_of(extra: dict, key: str) -> str | None:
    v = extra.get(key)
    return v.get("label") if isinstance(v, dict) else None


def op_volume_status(access: Access, p: dict):
    conds, args = [], []
    for col in ("book_id", "ws", "stage"):
        if p[col] is not None:
            conds.append(f"{col} = ?")
            args.append(p[col])
    if p["vol"] is not None:                       # 01／001 是同一册
        conds.append("ltrim(vol, '0') = ltrim(?, '0')")
        args.append(p["vol"])
    where = (" WHERE " + " AND ".join(conds)) if conds else ""
    sql = (f"SELECT {', '.join(VOLUME_COLS)}, extra FROM progress_volume{where}"
           " ORDER BY book_id, vol_order, vol LIMIT ? OFFSET ?")
    rows = access.central().execute(sql, [*args, p["limit"] + 1, p["offset"]]).fetchall()
    out = []
    for r in rows:
        d = dict(zip(VOLUME_COLS, r))
        extra = r[len(VOLUME_COLS)]
        extra = extra if isinstance(extra, dict) else {}
        d["proofing"] = None if d["proofing"] is None else bool(d["proofing"])
        d["board_main_label"] = _label_of(extra, "a31.main")
        d["board_pack_label"] = _label_of(extra, "cv.pack")
        out.append(d)
    items, page = _page(out, p["limit"], p["offset"], OPS["volume_status"].params["offset"].max)
    return {"volumes": items}, page


# ---------------------------------------------------------------- 产物包

PACK_KEYS = ("label", "cv_version", "cv_commit", "versions", "created", "note", "files", "steps", "bytes",
             "pack_sha256", "digest", "unchanged_from")


def _pack_meta(label: str, man: dict) -> dict:
    out = _pick(man, PACK_KEYS)
    out["label"] = label
    out["n_parts"] = len(man.get("parts") or [])
    pur = man.get("purity")
    out["pure"] = pur.get("pure") if isinstance(pur, dict) else None
    return _scrub(out)


def _manifest(PK, book: str, label: str, src, ws: str) -> dict:
    try:
        man = PK.pack_manifest(book, label, src, ws=ws)
    except ValueError:
        raise ApiError("upstream_error", "产物包的 manifest 不是合法 JSON") from None
    if not isinstance(man, dict):
        raise ApiError("upstream_error", "产物包的 manifest 格式不对")
    return man


def _main(PK, book: str, src, ws: str) -> dict | None:
    ptr = PK.main_pointer(book, src, ws=ws)
    return None if ptr is None else {"at": ptr[0], "label": ptr[1]}


def op_pack_list(access: Access, p: dict):
    from ..datastore import packs as PK
    src, ws, book = access.packs(), p["ws"], p["book"]
    labels = PK.pack_labels(book, src, ws=ws)
    main = _main(PK, book, src, ws)
    chosen, page = _page(labels[p["offset"]: p["offset"] + p["limit"] + 1], p["limit"], p["offset"],
                         OPS["pack_list"].params["offset"].max, total=len(labels))
    packs = []
    for label in chosen:
        try:
            item = _pack_meta(label, _manifest(PK, book, label, src, ws))
            item["manifest_ok"] = True
        except ApiError as e:
            if e.code not in ("not_found", "upstream_error"):
                raise
            item = {"label": label, "manifest_ok": False}
        item["is_main"] = bool(main) and main["label"] == label
        packs.append(item)
    return {"ws": ws, "book": book, "main": main, "packs": packs}, page


def op_pack_get(access: Access, p: dict):
    from ..datastore import packs as PK
    src, ws, book = access.packs(), p["ws"], p["book"]
    main = _main(PK, book, src, ws)
    label = p["label"] or (main or {}).get("label")
    if not label:
        raise ApiError("not_found", "这册还没有 main 指针（用 pack_list 看有哪些包，或给 label）", has_main=False)
    if not re.fullmatch(NAME, label):
        raise ApiError("upstream_error", "main 指针里的标签格式不对")
    pack = _pack_meta(label, _manifest(PK, book, label, src, ws))
    pack["is_main"] = bool(main) and main["label"] == label
    return {"ws": ws, "book": book, "main": main, "pack": pack}, None


# ---------------------------------------------------------------- 待审条目

CARD_KEYS = ("why", "note", "detail", "pending_reason", "pending_reason_detail", "pending_reason_cause",
             "pending_reason_cause_detail", "conf", "margin", "ctx", "grp", "prior", "recheck", "recheck_origin", "audience",
             "cands", "alt", "lib_top", "ref", "refc")      # 不带 img（单格图，体积大）


def _pending(access: Access, p: dict) -> list[dict]:
    """开着、且没有落定裁定的条目（``pending_stats.load_items``，口径同网站），按册、格位排序。"""
    conn = access.central()
    try:
        from ..pending_stats import load_items
        vols = None if p["vol"] is None else {int(p["vol"])}
        lists = load_items(p["ws"], p["book_id"], vols, conn=conn)
    except (ImportError, OSError):      # 扣落定要 cv；没装、或只装了 wheel 缺配置文件（连库错误已在只读后端换成 ApiError）
        raise ApiError("dependency_missing") from None
    cards = [(vol, c) for vol, doc in lists.items() for c in doc["cells"]]

    def key(x):
        vol, c = x
        return vol, [int(n) for n in re.findall(r"-?\d+", str(c.get("cell")))], str(c.get("cell")), str(c.get("id"))

    return [dict(c, _vol=vol) for vol, c in sorted(cards, key=key)]


def op_pending_stats(access: Access, p: dict):
    cards = _pending(access, p)
    by_vol: dict[str, Counter] = {}
    total: Counter = Counter()
    for c in cards:
        reason = str(c.get("pending_reason") or "unknown")
        total[reason] += 1
        by_vol.setdefault(c["_vol"], Counter())[reason] += 1
    return {"ws": p["ws"], "book_id": p["book_id"], "total": len(cards),
            "recheck": sum(1 for c in cards if c.get("recheck")),
            "by_reason": dict(total.most_common()),
            "by_vol": [{"vol": v, "total": sum(n.values()), "by_reason": dict(n.most_common())}
                       for v, n in sorted(by_vol.items())]}, None


def op_pending_list(access: Access, p: dict):
    cards = _pending(access, p)
    if p["reason"] is not None:
        cards = [c for c in cards if str(c.get("pending_reason") or "unknown") == p["reason"]]
    window = cards[p["offset"]: p["offset"] + p["limit"] + 1]
    chosen, page = _page(window, p["limit"], p["offset"], OPS["pending_list"].params["offset"].max,
                         total=len(cards))
    items = [{"id": c.get("id"), "ver": c.get("ver"), "vol": c["_vol"], "cell": c.get("cell"), "u": c.get("u"),
              "card": {k: c[k] for k in CARD_KEYS if k in c}} for c in chosen]
    return {"ws": p["ws"], "book_id": p["book_id"], "items": items}, page


# ---------------------------------------------------------------- 任务库

JOB_KEYS = ("id", "kind", "book", "book_id", "status", "priority", "depends_on", "duplicate_of", "submitted_by",
            "why", "stage", "progress", "attempts", "max_attempts", "cancel_requested", "error", "run_after",
            "created_at", "started_at", "finished_at")
#: 任务定义里可以给出去的键（不含 env、run、params 等命令内容）
SPEC_KEYS = ("pipeline", "cv", "cv_ref", "steps", "pages", "base", "ws_glob", "ws_repo", "manager_min")
ATTEMPT_KEYS = ("n", "worker", "cv_commit", "started_at", "heartbeat_at", "finished_at", "outcome", "exit_code")
EVENT_KEYS = ("id", "at", "stage", "level", "msg", "secs")
RESULT_KEYS = ("id", "kind", "name", "at")
MAX_ROWS = 100
JOB_STATUSES = ("queued", "running", "succeeded", "failed", "blocked", "cancelled", "duplicate")


def op_job_list(access: Access, p: dict):
    from ..jobs import store as S
    rows = S.list_jobs(access.jobs(), status=[p["status"]] if p["status"] else None, book=p["book"],
                       book_id=p["book_id"], limit=p["offset"] + p["limit"] + 1)
    chosen, page = _page(rows[p["offset"]:], p["limit"], p["offset"], OPS["job_list"].params["offset"].max)
    return {"jobs": [_scrub(_pick(r, (*JOB_KEYS, "worker"))) for r in chosen]}, page


def op_job_get(access: Access, p: dict):
    from ..jobs import store as S
    j = S.detail(access.jobs(), p["id"])
    if j is None:
        raise ApiError("not_found", "没有这条任务")
    job = _pick(j, JOB_KEYS)
    spec = j.get("spec") if isinstance(j.get("spec"), dict) else {}
    job["spec"] = {k: spec[k] for k in SPEC_KEYS if k in spec}
    newest = list(reversed(j["events"]))
    off, lim = p["events_offset"], p["events_limit"]
    events, page = _page(newest[off: off + lim + 1], lim, off, OPS["job_get"].params["events_offset"].max,
                         total=len(newest))
    attempts, results = j["attempts_rows"], j["results"]
    return _scrub({"job": job,
                   "attempts": [_pick(a, ATTEMPT_KEYS) for a in attempts[-MAX_ROWS:]],
                   "attempts_total": len(attempts),
                   "events": [_pick(e, EVENT_KEYS) for e in events],
                   "events_page": page,
                   "results": [_pick(r, RESULT_KEYS) for r in results[-MAX_ROWS:]],
                   "results_total": len(results)}), None


# ---------------------------------------------------------------- 白名单

_WS = P("str", "工作区名（volume_status 返回的 ws）", required=True, pattern=NAME)
_BOOK = P("str", "cv 册名（volume_status 返回的 cv_book，如 vol01）", required=True, pattern=NAME)
_BOOK_ID = P("str", "书 ID（book-index 的 Book ID）", required=True, pattern=BOOK_ID)
_VOL = P("str", "册号，纯数字字符串（01 与 001 同一册）", pattern=VOL)

_PENDING_PARAMS = {"ws": _WS, "book_id": _BOOK_ID, "vol": _VOL}

OPS: dict[str, Op] = {o.name: o for o in (
    Op("describe", "列出全部操作、参数、返回字段和错误码（不连库）",
       {"name": P("str", "只看这一个操作", pattern=r"[a-z_]{1,40}")}, op_describe,
       {"operations": "每个操作的说明与参数", "errors": "错误码、退出码、缺省说明"}),
    Op("volume_status", "看板上各册的阶段、版本、待审数和记录的 main 标签",
       {"book_id": P("str", "只看这部书", pattern=BOOK_ID), "ws": P("str", "只看这个工作区", pattern=NAME),
        "vol": _VOL, "stage": P("str", "只看这个阶段", choices=STAGES), **paging()},
       op_volume_status, {"volumes": [*VOLUME_COLS, "board_main_label", "board_pack_label"]},
       credential=CENTRAL_TOKEN_ENV),
    Op("pack_list", "一册的产物包（按标签名排序）和现在的 main 指针",
       {"ws": _WS, "book": _BOOK, **paging(default=20, max_limit=40, max_offset=10_000)},
       op_pack_list, {"main": ["label", "at"], "packs": [*PACK_KEYS, "n_parts", "pure", "is_main", "manifest_ok"]},
       credential=CENTRAL_TOKEN_ENV),
    Op("pack_get", "一个产物包的元数据；不给 label 就取 main",
       {"ws": _WS, "book": _BOOK, "label": P("str", "包标签；缺省 main", pattern=NAME)},
       op_pack_get, {"main": ["label", "at"], "pack": [*PACK_KEYS, "n_parts", "pure", "is_main"]},
       credential=CENTRAL_TOKEN_ENV),
    Op("pending_stats", "一部书待审格按原因、按册计数（开着且未落定的条目）",
       dict(_PENDING_PARAMS), op_pending_stats,
       {"total": "int", "recheck": "int", "by_reason": "{原因码: 数}", "by_vol": ["vol", "total", "by_reason"]},
       credential=CENTRAL_TOKEN_ENV, requires=("open-guji-cv",)),
    Op("pending_list", "一部书的待审条目（开着且未落定），按册、格位排序",
       {**_PENDING_PARAMS, "reason": P("str", "只看这个原因码", pattern=r"[A-Za-z0-9_.-]{1,64}"), **paging()},
       op_pending_list, {"items": ["id", "ver", "vol", "cell", "u", "card"], "card": list(CARD_KEYS)},
       credential=CENTRAL_TOKEN_ENV, requires=("open-guji-cv",)),
    Op("job_list", "任务列表：在跑、排队的在前，其余新的在前",
       {"status": P("str", "只看这个状态", choices=JOB_STATUSES), "book": P("str", "cv 册名", pattern=NAME),
        "book_id": P("str", "书 ID", pattern=BOOK_ID), **paging(default=30, max_limit=100, max_offset=1000)},
       op_job_list, {"jobs": [*JOB_KEYS, "worker"]}, credential=JOBS_TOKEN_ENV),
    Op("job_get", "一条任务的状态、领单记录、进展事件（新的在前）和产出清单",
       {"id": P("int", "任务号", required=True, min=1, max=2 ** 53),
        "events_limit": P("int", "事件本页几条", default=30, min=1, max=200),
        "events_offset": P("int", "跳过最新的几条事件", default=0, min=0, max=10_000)},
       op_job_get, {"job": [*JOB_KEYS, "spec"], "attempts": list(ATTEMPT_KEYS), "events": list(EVENT_KEYS),
                    "results": list(RESULT_KEYS), "events_page": "同 page"},
       credential=JOBS_TOKEN_ENV),
)}
