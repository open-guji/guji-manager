"""W6／W7 定时一趟（GM2 本线）：认页 → 出单 →（B）交单 →（C）读闸、标 main、land、读回、写账。

按 ``recompute.level()`` 走到哪一级为止：

- ``off``：什么都不做（缺省）；
- ``A``：只出单（``plan``），**不写账、不动游标**，结果打印／存 JSON 供影子对照；
- ``B``：出单后交单、写账（planned→submitted）、游标前移；读执行结果到 gated 为止（W6 后半）；
- ``C``：闸全过标 main、入账、land、读回（W7）。

``dry=True`` 时任何级别都按 A 走（只出单）。各书升到 cv v0.10.32 前不开 B／C（Book 12-03）。
认页（``triggers``）、出单（``plan``）、闸（``gates``）由并行会话实现；本模块只编排，不重复它们的口径。
"""
from __future__ import annotations

import argparse
import contextlib
import dataclasses
import functools
import io
import os
import re
import sys

from . import at_least
from . import recipe as _recipe_mod
from . import ledger as L
from . import level as _level
from .model import PlannedJob
from .. import waive as _waive


_V01_CACHE: dict[str, dict[str, str]] = {}


def _vol_version(vers: dict[str, str], vol: str) -> str | None:
    """book-text index 的章文件名各书位数不同（殿本／史記 '01'，全唐文 '001'，脉经 '1'）：按去前导零的数字比，不猜位数。
    （旧写法只试 zfill(3)，只有全唐文对得上，其余书一律「没出过 v0.1」而被自动重算——12-23 查出。）"""
    from ..volkey import number_key
    key = str(vol).strip()
    if key in vers:
        return vers[key]
    nk = number_key(key)
    return next((v for k, v in vers.items() if number_key(k) == nk), None)


def released_v01(ws: str, vol: str) -> str | None:
    """已出 v0.1 的册自动重算一律跳过并记原因（用户 11-25、11-30「出过 v0.1 的册不重跑」；CV0、QTW 12-22 确认适用所有书）。

    以 book-text main 现行 ``index.json`` 里这一册的 ``text_version`` ≥ 0.1.0 为准，不靠名单。只拦自动重算；用户批准的重跑照旧手动交单。
    读不到 book-text 时**抛 ``BookTextUnreadable``**：这趟不建单、不动游标，等下趟再试（读不到就放行等于已出 v0.1 的册又被自动重跑，用户不许）。恒开（关闭口 12-28 删）。"""
    if not _waive.refuse_off("GUJI_RECOMPUTE_SKIP_V01", off=("0",)):
        return None
    if ws not in _V01_CACHE:
        vers: dict[str, str] = {}
        import json

        from ..online_lists import book_text_dir
        from ..uid.booktext import BookTextUnreadable, _fetch
        try:
            raw = _fetch(f"{book_text_dir('', ws).lstrip('/')}/default/index.json", strict=True)   # 404 → None（这书没有 book-text 章目录）；网络失败 → 抛
            for c in (json.loads(raw).get("chapters") or []) if raw else []:
                if c.get("text_version"):
                    vers[str(c.get("file"))] = str(c["text_version"])
        except BookTextUnreadable:
            raise
        except Exception as e:  # noqa: BLE001
            raise BookTextUnreadable(f"读不到 {ws} 的 book-text index（{type(e).__name__}: {e}）") from e
        _V01_CACHE[ws] = vers
    v = _vol_version(_V01_CACHE[ws], vol)
    if v:
        try:
            if tuple(int(x) for x in v.split(".")[:3]) >= (0, 1, 0):
                return f"已出 v0.1（文本 {v}），自动重算一律跳过；用户批准的重跑手动交单并写明出处"
        except ValueError:
            return None
    return None


def _jobs_for(ws: str, *, conn=None, now=None, upto: int | None = None, ws_path=None) -> tuple[list[PlannedJob], dict]:
    """一个工作区：游标之后到 ``upto``（缺省本书最新 rev）的触发 → 合批出单。

    排除名单在认页时筛（``triggers.scan`` 的 exclude）；进行中的册、静默窗口未过的册在合批时挡下（``plan.group`` 的
    busy／held）；被挡的事件不丢：游标只在 B 级以上、且这一趟所有册都出了单或确认不用出时才前移（W6 后半）。"""
    from . import plan, triggers
    if conn is None:
        from ..datastore.connect import connect
        conn = connect()
    cur = L.cursor_get(ws)
    if cur is None:
        return [], {"ws": ws, "skip": "没有游标：首次启用先 guji recompute cursor-init（取当时中心库 rev），不回捡历史"}

    def excluded(vol):
        r = L.excluded(ws, vol)
        if r:
            return (r or {}).get("reason") or "排除名单"
        return released_v01(ws, vol)
    kinds = kinds_from_env()
    dsince, dseen = None, frozenset()
    if triggers.KIND_RULING in kinds:      # 12-12 起单字人裁在 text_decision（无 rev）：按游标 rev 的入库时刻另读一路
        dsince = _decision_since(conn, ws, cur)
        dseen = L.decision_ids_seen(ws, since=dsince)
    sc = triggers.scan(conn, ws, cur, upto, exclude=excluded, kinds=kinds, decision_since=dsince, decision_seen=dseen)
    trig = sc.triggers
    held: dict = {}
    rev_at = triggers.rev_times(conn, ws, [t.rev for t in trig]) if trig else {}
    kw = {}
    if ws_path:     # 书级代码只有 k 号时要本机书仓（完整历史）定提交（12-04 影子对照：不给就每单报「k13 没定到书仓提交」）
        from .recipe import for_main
        kw["recipe_of"] = lambda b, v: for_main(b, v, ws_path=ws_path)
    jobs = plan.group(trig, now=now, busy=lambda b, v: L.busy(b, v), rev_at=rev_at, held=held,
                      rev_from=sc.rev_from, rev_to=sc.rev_to, **kw)
    jobs, covered = _drop_covered(jobs)
    allow = vols_from_env().get(ws)
    if allow is not None:       # 试点范围外的册：不出单、事件照走（游标越过），记 skipped
        for j in [j for j in jobs if j.vol not in allow]:
            sc.skipped[j.vol] = "不在自动重算试点范围（GUJI_RECOMPUTE_VOLS）"
        jobs = [j for j in jobs if j.vol in allow]
    info = {"ws": ws, "cursor": cur, "upto": sc.rev_to, "triggers": len(trig), "covered": covered,
            "skipped": [{"vol": v, "why": w} for v, w in sorted(sc.skipped.items())],
            "held": [{"vol": v, "why": w} for (_, v), w in sorted(held.items())],
            "leftovers": sc.leftovers, "notes": sc.notes,
            "_trig": trig, "_held": {v for (_, v) in held}}
    return jobs, info


def _decision_since(conn, ws: str, cur: int) -> str:
    """text_decision 时间窗起点：游标 rev 的入库时刻（``changes.at``）；查不到（该行已清）退到游标行的 ``updated_at``。"""
    from . import triggers
    at = triggers.rev_times(conn, ws, [cur]).get(int(cur))
    return at or L.cursor_updated_at(ws) or "1970-01-01T00:00:00Z"


KINDS_ENV = "GUJI_RECOMPUTE_KINDS"
VOLS_ENV = "GUJI_RECOMPUTE_VOLS"


def kinds_from_env():
    """``GUJI_RECOMPUTE_KINDS``：``all``＝连人裁／AI 裁定、上下文裁定也触发（用户 12-05 定 B 级范围含裁定）；
    逗号分隔＝只认这几类；空＝``triggers.DEFAULT_KINDS``（钉子、钉状态、册 yaml、字形库刻例）。"""
    from . import triggers
    v = (os.environ.get(KINDS_ENV) or "").strip()
    if not v:
        return triggers.DEFAULT_KINDS
    if v.lower() == "all":
        return triggers.ALL_KINDS
    return frozenset(x.strip() for x in v.split(",") if x.strip())


def vols_from_env() -> dict[str, set[str]]:
    """``GUJI_RECOMPUTE_VOLS``：试点范围，``工作区:001-060,070;工作区2:01`` → {工作区: {册}}；没写的工作区不限。
    区间按位数补零（001-060 → 001…060）。"""
    out: dict[str, set[str]] = {}
    for part in (os.environ.get(VOLS_ENV) or "").split(";"):
        if ":" not in part:
            continue
        ws, _, spec = part.partition(":")
        vols = out.setdefault(ws.strip(), set())
        for x in spec.split(","):
            x = x.strip()
            if "-" in x:
                a, b = x.split("-", 1)
                w = len(a)
                vols.update(str(i).zfill(w) for i in range(int(a), int(b) + 1))
            elif x:
                vols.add(x)
    return out


def main_db_rev(versions: dict | None) -> int | None:
    """现行 main 包 manifest ``versions.db_rev``（写法 ``<ws>@<分支>:<rev>`` 或整数）→ rev；读不出 None。"""
    v = (versions or {}).get("db_rev")
    if v is None:
        return None
    try:
        return int(str(v).rsplit(":", 1)[-1])
    except ValueError:
        return None


def _drop_covered(jobs: list[PlannedJob]) -> tuple[list[PlannedJob], list[dict]]:
    """现行 main 已经吃进去的事件不再触发（12-04 影子试跑：009:136:2 已由手交 #21950 标 main，游标落后又认出来）。

    事件 rev ≤ main 包记的 ``db_rev`` 就算已含；一单的触发全被含了整单不出，部分被含就只留没含的页。
    main 包没记 db_rev 的不筛（宁可多出一单，闸和人会看到「与 main 一字不差」）。"""
    from .triggers import earliest
    keep, covered = [], []
    for j in jobs:
        br = main_db_rev(getattr(j.recipe, "versions", None))
        if br is None:
            keep.append(j)
            continue
        left = [t for t in j.triggers if t.rev > br]
        gone = [t for t in j.triggers if t.rev <= br]
        if gone:
            covered.append({"vol": j.vol, "main": j.recipe.main_label, "main_db_rev": br,
                            "events": sorted({t.event_id or str(t.rev) for t in gone})})
        if not left:
            continue
        if gone:
            pages = sorted({t.page for t in left})
            j = dataclasses.replace(j, triggers=left, pages=pages, step_from=earliest([t.step for t in left]),
                                    force=any(t.force for t in left))
        keep.append(j)
    return keep, covered


def _job_dict(j: PlannedJob) -> dict:
    from . import plan
    d = dataclasses.asdict(j)
    d["ok"] = j.ok()
    d["command"] = plan.command(j) if j.ok() else None
    return d


# ---------------------------------------------------------------- B 级：交单、跟单、推游标（W6 后半）

#: 环境类失败（执行方会话的毛病，换会话再跑能好）在本模块层面再重交的次数（任务库自己还会重排 max_attempts 次）
ENV_RETRIES = 2
_QUEUED = re.compile(r"已排队 #(\d+)")
_DUP = re.compile(r"= #(\d+) 与 #(\d+)")


def submit(job: PlannedJob, *, again: bool = False, cmd=None, ws_path=None) -> tuple[int | None, str]:
    """照 ``plan.submit_argv`` 真交一单（走 ``guji job submit`` 同一段代码：书仓核对、铺底核对、指纹去重都在）。

    ``ws_path``：本机书仓（要有 workspace.yaml）；交单时设成 ``GUJI_WORKSPACE``，铺底包核对才知道工作区名
    （不给就跳过铺底核对、只提示）。返回 ``(任务号, 输出)``；同配置已有单（duplicate）返回原单号去跟；交不上返回 ``(None, 原因)``。"""
    from . import plan
    argv = plan.submit_argv(job)[2:] + (["--again"] if again else [])     # 去掉 "guji job"
    os.environ.setdefault("GUJI_JOBS_WHO", "GM2-recompute")
    if cmd is None:
        from ..jobs import cli as JC
        p = argparse.ArgumentParser(prog="guji job")
        JC.fill(p)

        def cmd(args):
            JC.cmd_job(p.parse_args(args))
    buf = io.StringIO()
    old = os.environ.get("GUJI_WORKSPACE")
    if ws_path:
        os.environ["GUJI_WORKSPACE"] = str(ws_path)
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            cmd(argv)
    except SystemExit as e:
        return None, (buf.getvalue() + f"\n{e.code}").strip()
    finally:
        if ws_path:
            if old is None:
                os.environ.pop("GUJI_WORKSPACE", None)
            else:
                os.environ["GUJI_WORKSPACE"] = old
    out = buf.getvalue()
    m = _QUEUED.search(out)
    if m:
        return int(m.group(1)), out
    m = _DUP.search(out)
    if m:
        return int(m.group(2)), out
    return None, out.strip() or "交单没有回任务号"


def _env_failure(err: str | None) -> bool:
    return bool(err) and (err.startswith("环境") or "环境（瞬时）" in err[:40])


def _pack_of(jobs_conn, job_id: int) -> str | None:
    rows = jobs_conn.q("SELECT name FROM result WHERE job_id = ? AND kind = 'pack' ORDER BY name", [job_id])
    return rows[-1]["name"] if rows else None


def changed_cells(ws, vol, pages, base, cand):
    """候选包与铺底在重算页上变了哪些格（见 ``nochange``）；测试里替换。"""
    from .nochange import changed_cells as f
    return f(ws, vol, pages, base, cand)


def track(ws: str, *, lv: str, jobs_conn=None, resubmit=None, conn=None) -> list[dict]:
    """跟本工作区 submitted 的单：成功 → ran（记候选包）；B 级到 ran 为止交书线（转 stopped，stop_gate=handoff，
    这册随即空出来；重算页定字与铺底逐格相同则 stop_gate=nochange，不交书线）；环境类失败重交 ≤ ``ENV_RETRIES`` 次；别的失败 → stopped 进余项。返回这趟的变动。"""
    if jobs_conn is None:
        from ..jobs import d1
        jobs_conn = d1.connect()
    out = []
    for r in L.runs_in(ws, ("submitted",), conn=conn):
        jid = r.get("job_id")
        rows = jobs_conn.q("SELECT status, error FROM job WHERE id = ?", [jid]) if jid else []
        st, err = (rows[0]["status"], rows[0].get("error")) if rows else ("missing", "任务库里没有这张单")
        rid = r["run_id"]
        if st in ("queued", "running"):
            continue
        if st == "succeeded":
            cand = _pack_of(jobs_conn, jid)
            L.advance(rid, "ran", conn=conn, candidate_tag=cand)
            ch = None
            if lv == "B":
                pages = [int(x) for x in re.findall(r"\d+", str(r.get("pages") or ""))]     # 存的是 "[5, 7]" 或 "5,7"
                ch = changed_cells(ws, r["vol"], pages, r.get("base_tag"), cand)
                if ch == []:        # 逐格相同：不占书线过闸
                    L.advance(rid, "stopped", conn=conn, stop_gate="nochange",
                              stop_reason=f"候选包 {cand}（#{jid}）在重算页上定字与铺底 {r.get('base_tag')} 逐格相同，不交书线")
                else:
                    what = f"，{len(ch)} 格有变" if ch else "（没核出逐格差异，请照常过闸）"
                    L.advance(rid, "stopped", conn=conn, stop_gate="handoff",
                              stop_reason=f"B 级到此为止：候选包 {cand or '（没记包）'}（#{jid}）交书线过闸、标 main{what}")
            out.append({"vol": r["vol"], "job": jid, "state": "ran", "candidate": cand,
                        "changed": None if ch is None else len(ch)})
            continue
        n = int(r.get("retries") or 0)
        if _env_failure(err) and n < ENV_RETRIES and resubmit is not None:
            new, msg = resubmit(r)
            if new:
                L.advance(rid, "submitted", conn=conn, job_id=new, retries=n + 1)
                out.append({"vol": r["vol"], "job": new, "state": "resubmitted", "was": jid, "why": (err or "")[:200]})
                continue
            err = f"{err}；重交失败：{msg[:200]}"
        L.advance(rid, "stopped", conn=conn, stop_gate="job", stop_reason=f"#{jid} {st}：{(err or '')[:300]}")
        out.append({"vol": r["vol"], "job": jid, "state": "stopped", "why": (err or st)[:300]})
    return out


def next_cursor(cur: int, rev_to: int, trig, keep_vols: set) -> int:
    """游标前移到哪：这趟没处理掉的册（静默未过、在跑、交单失败）最早一条事件之前；都处理了就到 ``rev_to``。只进不退。"""
    revs = [t.rev for t in trig if t.vol in keep_vols]
    to = (min(revs) - 1) if revs else rev_to
    return max(cur, to)


def _recipe_json(j: PlannedJob) -> dict:
    r = j.recipe
    return {"main_label": r.main_label, "source_job": r.source_job, "cv": r.cv, "pipeline": r.pipeline,
            "override": r.override, "params": r.params, "book_code": r.book_code, "manager_min": r.manager_min}


def _go_b(ws: str, jobs: list[PlannedJob], info: dict, *, submit_fn=submit, conn=None) -> None:
    """B 级一趟：可交的单写账→交单→submitted；配方不过的册写账即停（stopped，余项）；推游标。"""
    from .. import __version__
    cur = info["cursor"]
    keep = set(info.get("_held") or ())
    done = []
    for j in jobs:
        evs = sorted({t.event_id or str(t.rev) for t in j.triggers})
        rid = L.new_run(ws=ws, book=j.book, vol=j.vol, pages=j.pages, from_step=j.step_from, level="B",
                        rev_from=j.rev_from, rev_to=j.rev_to, event_ids=evs, recipe_job=j.recipe.source_job,
                        recipe=_recipe_json(j), base_tag=j.recipe.main_label, manager=__version__, cv=j.recipe.cv,
                        conn=conn)
        if not j.ok():
            L.advance(rid, "stopped", conn=conn, stop_gate=_recipe_mod.drift_gate(j.recipe.problems), stop_reason="；".join(j.recipe.problems)[:900])
            done.append({"vol": j.vol, "state": "stopped", "why": j.recipe.problems})
            continue
        jid, msg = submit_fn(j)
        if jid is None:
            L.advance(rid, "stopped", conn=conn, stop_gate="submit", stop_reason=msg[-900:])
            done.append({"vol": j.vol, "state": "stopped", "why": msg[-300:]})
            continue
        L.advance(rid, "submitted", conn=conn, job_id=jid)
        done.append({"vol": j.vol, "state": "submitted", "job": jid})
    new = next_cursor(cur, info["upto"], info.get("_trig") or [], keep)
    if new > cur:
        L.cursor_set(ws, new, conn=conn)
    info["done"] = done
    info["cursor_to"] = new


def _resubmitter(ws_path=None):
    """环境类失败重交：照账里那一行重拼单（配方从现行 main 重取，页、起步照账）再交，带 --again。"""
    def go(r: dict):
        import json

        from .recipe import for_main
        rec = for_main(r["book"], r["vol"], ws_path=ws_path)
        if rec.problems:
            return None, "；".join(rec.problems)
        j = PlannedJob(book=r["book"], vol=r["vol"], pages=json.loads(r["pages"]), step_from=r["from_step"],
                       force=True, recipe=rec, triggers=[], rev_from=r["rev_from"], rev_to=r["rev_to"])
        return submit(j, again=True, ws_path=ws_path)
    return go


def once(*, books: list[str] | None = None, dry: bool = True, conn=None, now=None, repos: dict | None = None,
         jobs_conn=None, submit_fn=submit) -> dict:
    """跑一趟，返回摘要。``books`` 是工作区名列表（不给＝游标表里登记过的全部工作区）；``repos``：工作区 → 本机书仓路径。"""
    lv = _level()
    out: dict = {"level": lv, "dry": dry, "books": []}
    if lv == "off" and not dry:
        out["note"] = "开关关着（GUJI_RECOMPUTE_LEVEL=off），什么都不做"
        return out
    live_b = not dry and at_least("B")
    if live_b and at_least("C"):
        raise NotImplementedError("C 级（闸全过自动标 main，W7）还没做；先用 B")
    if books is None:
        books = [r["ws"] for r in L._rows(L.ensure(None), f'SELECT "ws" FROM {L.CURSOR} ORDER BY "ws"')]
    repos = repos or {}
    for ws in books:
        info0 = {}
        if live_b:       # 先跟上一趟交的单：跑完的册空出来，这趟才能再出
            info0["tracked"] = track(ws, lv=lv, jobs_conn=jobs_conn, conn=conn,
                                     resubmit=_resubmitter(repos.get(ws)))
        jobs, info = _jobs_for(ws, conn=conn, now=now, ws_path=repos.get(ws))
        info.update(info0)
        info["jobs"] = [_job_dict(j) for j in jobs]
        if live_b and "skip" not in info:
            fn = submit_fn
            if fn is submit and repos.get(ws):
                fn = functools.partial(submit, ws_path=repos[ws])
            _go_b(ws, jobs, info, submit_fn=fn)
        info.pop("_trig", None)
        info["held_vols"] = sorted(info.pop("_held", set()) or [])
        out["books"].append(info)
    return out


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json
    p = argparse.ArgumentParser(prog="python -m guji_manager.recompute.loop")
    p.add_argument("--books", nargs="*")
    p.add_argument("--live", action="store_true", help="按开关级别真做（缺省只出单）")
    p.add_argument("--out", default=None, help="摘要另存 JSON")
    p.add_argument("--repo", action="append", default=[], metavar="工作区=路径",
                   help="本机书仓（完整历史），书级代码只有 k 号时用它定提交；可多次")
    a = p.parse_args(argv)
    repos = dict(x.split("=", 1) for x in a.repo)
    res = once(books=a.books, dry=not a.live, repos=repos)
    txt = json.dumps(res, ensure_ascii=False, indent=1, default=str)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
