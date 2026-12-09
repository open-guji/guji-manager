"""W2 合批出单：``Trigger`` → 一册一单 ``PlannedJob``，拼 ``guji job submit`` 参数（A 级成品：只出单、不交）。

口径（设计 4.1、4.2）：

- **合批**：同册的页合成一张单，起点取各页最早步；任一触发要 force（切分钉、钉状态）整单 force；
- **静默窗口** ``QUIET_MINUTES``：一册最后一条事件之后没静够就不出（切分线一口气钉十颗只跑一轮），事件留给下一趟；
- **一册一个**：该册有重算在跑（``busy``）就不出；
- 一律写明 ``--pages``（不压区间，方便逐页对账）、铺底＝现行 main 标签、``--from`` 最早步；
  不带任何 ``GUJI_*_DRIFT``／``--no-base-check``／``--allow-*``；
- 出过 v0.1 的册只按页：页集为空或要整册的一律不出（这里只会按页出，整册从不由本模块产生）。

配方找不回、预检不过的册照样出 ``PlannedJob``（``ok()`` 为假，``recipe.problems`` 写原因），由调用方记余项、不交。
"""
from __future__ import annotations

import datetime as dt
import json
import shlex

from .model import PlannedJob, Recipe, Trigger
from .triggers import DEFAULT_ORDER, earliest

QUIET_MINUTES = 30
#: 比对自动单与手交单时逐项比的字段（why、change 是说明文字，不比）
COMPARE_FIELDS = ("book", "cv", "pipeline", "steps.from", "pages", "force", "base", "book_overrides", "params",
                  "book_code", "manager_min")


def page_str(pages) -> str:
    return ",".join(str(p) for p in sorted({int(p) for p in pages}))


def _t(v) -> dt.datetime | None:
    if v is None:
        return None
    if isinstance(v, dt.datetime):
        return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)
    try:
        x = dt.datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return x if x.tzinfo else x.replace(tzinfo=dt.timezone.utc)


def group(triggers: list[Trigger], *, now=None, recipe_of=None, busy=None, rev_at: dict | None = None,
          quiet_minutes: int = QUIET_MINUTES, rev_from: int | None = None, rev_to: int | None = None,
          held: dict | None = None, order=DEFAULT_ORDER) -> list[PlannedJob]:
    """触发 → 一册一单。

    - ``recipe_of(book, vol) -> Recipe``：缺省 ``recipe.for_main``（读库）；
    - ``busy(book, vol) -> 真值``：该册已有重算在跑；缺省不查（调度器传 ``ledger.busy``）；
    - ``now``＋``rev_at``（rev → 入库时刻，``triggers.rev_times``）：按静默窗口挡；不给 ``now`` 不挡；
    - ``held``：传一个 dict 进来，被挡下（busy、静默）的册写 ``{(book, vol): 原因}``；
    - ``rev_from``／``rev_to``：本趟游标区间，记进单子（缺省取触发里的最小／最大 rev）。"""
    if recipe_of is None:
        from .recipe import for_main as recipe_of
    now = _t(now)
    rev_at = rev_at or {}
    by: dict[tuple[str, str], list[Trigger]] = {}
    for t in triggers:
        by.setdefault((t.book, t.vol), []).append(t)
    out = []
    for (book, vol), ts in sorted(by.items()):
        if busy is not None and busy(book, vol):
            if held is not None:
                held[(book, vol)] = "这册已有重算在排队或在跑（一册一个），事件留给下一趟"
            continue
        if now is not None:
            last = max((_t(rev_at.get(t.rev)) for t in ts if _t(rev_at.get(t.rev)) is not None), default=None)
            if last is None and any(t.rev not in rev_at for t in ts):
                if held is not None:
                    held[(book, vol)] = "认不出事件入库时刻，静默窗口没法算，留给下一趟"
                continue
            if last is not None and now - last < dt.timedelta(minutes=quiet_minutes):
                if held is not None:
                    held[(book, vol)] = f"静默窗口未过（最后一条事件 {last.isoformat()}，要静 {quiet_minutes} 分）"
                continue
        pages: dict[int, set] = {}
        for t in ts:
            pages.setdefault(int(t.page), set()).add(t.step)
        step = earliest([s for ss in pages.values() for s in ss], order)
        out.append(PlannedJob(book=book, vol=vol, pages=sorted(pages), step_from=step,
                              force=any(t.force for t in ts),
                              recipe=recipe_of(book, vol), triggers=sorted(ts, key=lambda t: (t.page, t.rev)),
                              rev_from=rev_from if rev_from is not None else min(t.rev for t in ts) - 1,
                              rev_to=rev_to if rev_to is not None else max(t.rev for t in ts)))
    return out


def change_name(job: PlannedJob, tag: str = "rc") -> str:
    """存包改动名：``rc<册>-<游标>``，只用 ASCII（包标签规则）。"""
    vol = "".join(ch for ch in job.vol if ch.isalnum())
    return f"{tag}{vol}-{job.rev_to}"


def why(job: PlannedJob) -> str:
    return (f"自动重算：{job.vol} 第 {page_str(job.pages)} 页从 {job.step_from} 起（中心库 rev {job.rev_from}–{job.rev_to}，"
            f"{len(job.triggers)} 条事件）；配方照抄现行 main {job.recipe.main_label}（产出单 #{job.recipe.source_job}）")


def spec(job: PlannedJob) -> dict:
    """→ 写进任务库的 spec 形状（``jobs.spec.normalize`` 会再规整；比对、记账用）。"""
    r: Recipe = job.recipe
    s = {"kind": "rerun", "book": job.vol, "book_id": job.book, "cv": r.cv, "pipeline": r.pipeline,
         "pages": page_str(job.pages), "steps": {"from": step_for(job.step_from, r), "to": None}, "force": bool(job.force),
         "base": r.main_label, "book_overrides": dict(r.override or {}), "params": dict(r.params or {}),
         "output": {"change": change_name(job), "note": None, "pack": True}, "manager_min": r.manager_min,
         "env": {}, "why": why(job)}
    if r.book_code:
        k, _, rev = r.book_code.lstrip("k").partition("@")
        s["book_code"] = {"k": int(k), "rev": rev or None}
    return s


#: cv 收尾步改名（seed_admit → char_decide）的那一版；配方 cv 早于它的单，``--from`` 要写旧名（12-06 #22483–#22485 写新名在 cv 0.9.4 上全失败）
DECIDE_RENAMED_IN = (0, 9, 16)


def _cv_ver(r: Recipe) -> tuple[int, ...] | None:
    import re
    m = re.match(r"cv(\d+)\.(\d+)\.(\d+)", r.main_label or "")
    return tuple(int(x) for x in m.groups()) if m else None


def step_for(step: str, r: Recipe) -> str:
    """认页用新步名；交单时按配方 cv 换回它认得的名字（只 char_decide 改过名）。认不出版本照新名。"""
    v = _cv_ver(r)
    if step == "char_decide" and v is not None and v < DECIDE_RENAMED_IN:
        return "seed_admit"
    return step


def submit_argv(job: PlannedJob) -> list[str]:
    """→ ``guji job submit`` 参数（A 级只打印、不交）。配方不可交（``ok()`` 假）也照拼，调用方自己挡。"""
    r = job.recipe
    a = ["guji", "job", "submit", "--book-id", job.book, "--book", job.vol, "--cv", str(r.cv)]
    if r.pipeline:
        a += ["--pipeline", r.pipeline]
    a += ["--from", step_for(job.step_from, r), "--pages", page_str(job.pages), "--base", r.main_label]
    if r.override:
        a += ["--override", json.dumps(r.override, ensure_ascii=False, separators=(",", ":"))]
    if r.params:
        a += ["--params", json.dumps(r.params, ensure_ascii=False, separators=(",", ":"))]
    if r.book_code:
        a += ["--book-code", r.book_code]
    if not job.force:
        a += ["--no-force"]
    a += ["--change", change_name(job)]
    if r.manager_min:
        a += ["--manager-min", str(r.manager_min)]
    a += ["--why", why(job)]
    return a


def command(job: PlannedJob) -> str:
    return shlex.join(submit_argv(job))


# ---------------------------------------------------------------- 比对（回放验收用）


def _get(d: dict, path: str):
    cur = d
    for k in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _norm(f: str, v):
    if f == "pages" and isinstance(v, str) and v not in ("all", "dev_set"):
        ps = set()
        for part in v.split(","):
            if "-" in part:
                a, b = part.split("-", 1)
                ps.update(range(int(a), int(b) + 1))
            elif part:
                ps.add(int(part))
        return sorted(ps)
    if f == "book_overrides":
        d = dict(v or {})
        if "cv_version" in d:
            d["cv_version"] = str(d["cv_version"]).lstrip("v")
        return d
    if f == "params":
        return v or {}
    if f == "force":
        return True if v is None else bool(v)
    return v


def compare(auto: dict, hand: dict, fields=COMPARE_FIELDS) -> list[tuple[str, object, object]]:
    """两张单（spec 形状）逐字段比：[(字段, 自动, 手交)]，只列不同的。"""
    out = []
    for f in fields:
        a, h = _norm(f, _get(auto, f)), _norm(f, _get(hand, f))
        if a != h:
            out.append((f, a, h))
    return out
