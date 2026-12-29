"""标 main 后自动入字格身份账（入口点组 ``guji.post_promote``，签名 ``(book, label, ws)``）。

为什么挂在标 main 上：执行机跑完的包不推数据回中心库，``hooks.finished`` 在执行机上入的账会丢；而 cv ``seed_admit``
按 ``(page, cells_sha)`` 认的是 **main 包** 的切分。所以由「哪份切分成了 main」来定入账，在标 main 的那台机器上：

1. 中心库先拉这一册的账（``guji db pull --only feedback/uid/<册>.jsonl``），免得拿旧账追加、推回去盖掉别人的行；
2. 取回刚标 main 的包到临时目录，``advance``（同一份切分的页跳过）；
3. 有新行就推回中心库（``guji db push --only``）。

没账的册：这部书已启用 u（账目录里已有别册的账，见 ``uid.book_enabled``）就按 main 包**首次入账**（读序发号，
book-text 有这册时照样参考它已发的号）；整部书都没账（没启用 u）什么都不做。永远不抛：失败只打一行提示和手跑命令，不挡标 main。
同一套入账（``sync``）另有两处兜底（11-25，标 main 的人用的 manager 版本管不住，钩子会漏）：执行机开跑前铺 main 底后
（``jobs/runner.py`` 的 ``uid`` 步）、定时自检（``uid/audit.py``，空闲执行方几小时一次，缺的交 ``uidsync`` 单）。
``GUJI_UID_ON_PROMOTE=0`` 整个关掉；``GUJI_UID_AUTO_PUSH=0`` 只入本机账、不推。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path


def _rel(book: str) -> str:
    return f"feedback/uid/{book}.jsonl"


def _env() -> dict:
    e = dict(os.environ)
    if e.get("GUJI_DATA_TOKEN_PROD"):            # 推中心库要写令牌（同 online_lists 口径）
        e["GUJI_DATA_TOKEN"] = e["GUJI_DATA_TOKEN_PROD"]
    e.setdefault("GUJI_ACTOR", e.get("GUJI_JOBS_WHO") or "uid-on-promote")
    return e


def _db(op: str, book: str, ws: str, env: dict) -> tuple[bool, str]:
    from ..online_lists import _guji_cmd
    r = subprocess.run([*_guji_cmd(), "db", op, "-w", ws, "--only", _rel(book), *(["--no-rebuild"] if op == "pull" else [])],
                       capture_output=True, text=True, env=env)
    return r.returncode == 0, (r.stderr or r.stdout).strip()[-300:]


def _u_of(x) -> int | None:
    if isinstance(x, dict):
        x = x.get("u")
    elif isinstance(x, (list, tuple)):
        x = x[0] if x else None
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def retire_remaining(dry: dict, allowed: set[int]) -> dict:
    """只认清单的退号闸（GM2 12-22）：干跑结果里要作废／并走的 u（gone_u、into_u）不在 ``allowed`` 清单里的，连同按页的退切分
    （reverted_pages）、叠格并回（stack_pages），一律算「清单外」；清单外有一条就照旧停。返回清单外的 {gone_u, into_u, reverted_pages, stack_pages}（全空＝可放行）。"""
    out = {"gone_u": [x for x in (dry.get("gone_u") or []) if _u_of(x) not in allowed],
           "into_u": [x for x in (dry.get("into_u") or []) if _u_of(x) not in allowed],
           "reverted_pages": list(dry.get("reverted_pages") or []), "stack_pages": list(dry.get("stack_pages") or [])}
    return out


def load_retire_list(path: str | Path) -> set[int]:
    """退号清单：每行第一列是 u（TSV／空白分隔均可），``#`` 开头和非数字开头的行（表头）跳过。"""
    out: set[int] = set()
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        t = ln.strip().split("\t")[0].split()[0] if ln.strip() and not ln.startswith("#") else ""
        if t.isdigit():
            out.add(int(t))
    return out


def _retire_plan_report(book: str, st, label: str | None) -> None:
    """标 main 后自检（0.8.109）：入账前按这份包干跑 retire-plan，只出数字和清单（<数据目录>/…/feedback/uid/retire-plan/），不写账；失败不挡入账。"""
    try:
        from . import retire_plan as RP
        from .ledger import Ledger
        led = Ledger.load(book)
        if not led.exists:
            return
        ws_root = led.path.parent.parent.parent
        r = RP.plan(book, st, ws_root, label)
        r.pop("_dry", None)
        if not (r["gone_u"] or r["into_u"] or r["reverted_pages"] or r["stack_pages"]):
            return
        out = led.path.parent / "retire-plan"
        out.mkdir(parents=True, exist_ok=True)
        tag = f"{book}.{label or 'main'}"
        (out / f"{tag}.可退.tsv").write_text("u\n" + "".join(f"{u}\n" for u in r["可退"]), encoding="utf-8")
        (out / f"{tag}.保留.tsv").write_text("u\t理由\n" + "".join(f"{u}\t{'、'.join(w)}\n" for u, w in sorted(r["保留"].items())), encoding="utf-8")
        print(f"ⓘ retire-plan {book}：这份包会让 {r['gone_u']} 个号作废（可退 {len(r['可退'])}、保留 {len(r['保留'])}）、并号 {r['into_u']}、退页 {len(r['reverted_pages'])}、"
              f"叠格并回 {len(r['stack_pages'])}；清单 {out}/{tag}.*.tsv（只干跑，没写）", file=sys.stderr)
    except (Exception, SystemExit) as e:  # noqa: BLE001 —— 只报，不挡入账
        print(f"⚠ retire-plan 没跑成（{book}）：{type(e).__name__}: {e}", file=sys.stderr)


def sync(book: str, label: str | None = None, ws: str | None = None, *, products: str | Path | None = None,
         src: str = "sync", push: bool = True, reconfirm: bool = False, allow_retire: bool = False,
         retire_list: str | Path | None = None, allow_non_main: bool = False, retire_plan: bool = False) -> dict:
    """把这册 main 包（``label``，缺省现行 main）的切分入账并推中心库；标 main 钩子、执行机开跑前、定时自检共用。

    ``products`` 给了就用那份产物（执行机刚铺的底），否则取回 ``label`` 包到临时目录。返回
    ``{"status": disabled|pull_failed|entered|synced|unchanged|push_failed, "entered": 页数, "label": …}``；出错照抛。
    ``reconfirm``：包已对过账也再记一笔带时间的「已对过」（见 ``mark_synced``）。

    **旧包不许盖新账（12-22 康熙 03）**：入账前先干跑一遍，这份包要让账里**已有的号**合并（into）或消失（gone），、把某页退回账里早入过的旧切分（cells_sha 早有行）、或把账里现行的叠格（格号 .n）并回整格（叠格保护），就一律停下
    （``status=blocked_retire``，什么都不写不推），带 ``gone_u``／``into_u``／``reverted_pages``／``stack_pages``。多半是拿旧 main 包去盖了较新的切分（康熙 03 的
    27、35、57、58、61、72、80、81 叠圈页被 nei-pin-1220 包并回单格，u24313 并进 16269）。确实要这样改的，人工核过后
    ``allow_retire=True``（命令行 ``--allow-retire``；更稳的是 ``--retire-list``）放行。"""
    if ws:
        os.environ["GUJI_WORKSPACE"] = str(Path(ws).resolve())
    from . import advance, book_enabled, canon_book, enabled, mark_synced
    book = canon_book(book)             # 旧册名按册 yaml 规整成现名（账路径、拉推的文件名都用现名）
    env = _env()
    push = push and bool(ws) and os.environ.get("GUJI_UID_AUTO_PUSH", "1") != "0"
    if not (enabled(book) or book_enabled()):
        return {"status": "disabled", "entered": 0, "label": label}
    if push:
        ok, msg = _db("pull", book, ws, env)
        if not ok:
            return {"status": "pull_failed", "entered": 0, "label": label, "msg": msg}
    from .._cv import ProductStore
    from ..datastore.packs import fetch_products, main_label
    allow_nm = allow_non_main or os.environ.get("GUJI_UID_SYNC_ALLOW_NON_MAIN") == "1"
    main = None
    if label is None or (push and not allow_nm):        # 钩子（allow_non_main）且给了标签：不必再查 main 指针
        try:
            main = main_label(book)
        except (Exception, SystemExit) as e:
            if label is None or push:                    # 要推中心库（或没给标签）：读不到 main 指针就停，库一抖动闸不能失效
                if label is None:
                    raise
                return {"status": "blocked_main_unreadable", "entered": 0, "label": label,
                        "msg": f"读不到现行 main 包（{type(e).__name__}），没法核 {label} 是不是 main，没写没推；稍后重试，或核过后显式加 --allow-non-main"}
    non_main = bool(label) and bool(main) and label != main
    if non_main and push and not allow_nm:
        # 12-22 汉书 07：备选包（a5）按 src=promote 进了账，书还是旧切分，第 2 页账书各一套格位、5643–5655 撞号。
        # 账只跟现行 main 包走；确要用别的包（备选方案入账）人工核过再加 --allow-non-main，行的 src 会带 +non-main 留记录。
        return {"status": "blocked_non_main", "entered": 0, "label": label, "main": main,
                "msg": f"要入账的包 {label} 不是现行 main 包 {main}，没写没推；账只跟 main 包走。确要这样入账（备选包／对照）核过再加 --allow-non-main"}
    label = label or main
    if not label:
        return {"status": "disabled", "entered": 0, "label": None, "msg": "这册没有 main 包"}
    if non_main and push:
        src = f"{src}+non-main"
    from ..retired_env import reject as _reject_env
    _reject_env("GUJI_UID_SYNC_ALLOW_RETIRE", "命令行 --allow-retire，或更稳的 --retire-list <名单>")
    allow = allow_retire
    allowed = load_retire_list(retire_list) if retire_list else None

    def _run(st):
        if retire_plan:
            _retire_plan_report(book, st, label)
        if not allow and allowed is not None:       # 只认清单：清单里的 u 才放行退，清单外还有要退的就照旧停
            dry = advance(book, st, src=src, label=label, dry_run=True)
            rest = retire_remaining(dry, allowed)
            held = {"restore_blocked": dry["restore_blocked"]} if dry.get("restore_blocked") else {}
            if any(rest.values()):
                return {"blocked": {"status": "blocked_retire", "entered": 0, "label": label, **{f"outside_{k}": v for k, v in rest.items()}, **held,
                                    "msg": f"清单（{len(allowed)} 个 u）之外还有要退的号／页，没写没推；清单只放行清单里的 u，页级退切分和叠格并回不在清单范围"}}
        elif not allow:
            dry = advance(book, st, src=src, label=label, dry_run=True)
            if dry.get("gone_u") or dry.get("into_u") or dry.get("reverted_pages") or dry.get("stack_pages"):
                return {"blocked": {"status": "blocked_retire", "entered": 0, "label": label,
                                    "gone_u": dry.get("gone_u") or [], "into_u": dry.get("into_u") or [], "reverted_pages": dry.get("reverted_pages") or [], "stack_pages": dry.get("stack_pages") or [],
                                    **({"restore_blocked": dry["restore_blocked"]} if dry.get("restore_blocked") else {}),
                                    "msg": "这份包会让账里已有的号合并或消失、把某页退回账里早入过的旧切分、或把叠格（.1/.2）并回整格（叠格保护）（旧包盖新账？），没写没推；核过要这样改再加 --allow-retire"}}
        return advance(book, st, src=src, label=label)

    from .first_bind_gate import FirstBindSuspect
    try:
        if products:                        # "local"：本机现行产物根（执行机刚铺的底）
            st = ProductStore() if str(products) == "local" else ProductStore(Path(products))
            r = _run(st)
        else:
            with tempfile.TemporaryDirectory(prefix="uid-sync-") as tmp:
                fetch_products(book, Path(tmp), label=label)
                r = _run(ProductStore(Path(tmp)))
    except FirstBindSuspect as e:       # 首次建账闸（12-23 全上古文 003）：什么都没写，标 main 本身照常；列页号
        return {"status": "blocked_first_bind", "entered": 0, "label": label, "pages": sorted(e.pages), "msg": str(e)}
    if "blocked" in r:
        return r["blocked"]
    # reconfirm（标 main 钩子、自检交的 uidsync 单）：同一个包重标 main 也记一笔，自检才不会一直报缺
    # 有页字块没在现行切分上重跑（stale_shrink）：那几页没入账，不记「已对过」，自检下回还会交单
    # 有页退回旧切分、还原被挡（整页没入账）：不算对过账、不记「已对过」，别的页照常入账照推（CV0 12-28）
    blocked = r.get("restore_blocked") or []
    wrote = bool(r["entered"] or r.get("alt_views"))
    status = "blocked_restore" if blocked else "entered" if wrote else ("stale_shrink" if r.get("stale_shrink") else
                                             "synced" if mark_synced(book, label, src=src, reconfirm=reconfirm)
                                             else "unchanged")
    from .ledger import fix_dup_ids
    renamed = fix_dup_ids(book)         # 旧版本入账写出的重复 id（切回旧切分的页）先改名，不然推库闸拦（QTW 11-26）
    out = {"status": status, "entered": r["entered"], "label": label, "u_max": r["u_max"], "via": r["via"]}
    if r.get("stale_shrink"):
        out["stale_shrink"] = r["stale_shrink"]
    if r.get("blank_pages"):
        out["blank_pages"] = r["blank_pages"]      # 整页没字、没发号的页：真空白页是对的，没认出字的页要有人看（12-23 总管令：进摘要）
    if renamed:
        out["renamed_ids"] = len(renamed)
    if blocked:
        out["restore_blocked"] = blocked
    if push and (status not in ("unchanged", "stale_shrink") and (status != "blocked_restore" or wrote) or renamed):
        from .. import dryguard
        dryguard.guard("uid promote → db push")
        ok, msg = _db("push", book, ws, env)
        if not ok:
            out.update(status="push_failed", msg=msg)
    return out


def on_promote(book: str, label: str, ws: str | None = None) -> None:
    manual = f"guji uid sync {book} -w <工作区> --label {label}"
    try:
        if os.environ.get("GUJI_UID_ON_PROMOTE", "1") == "0":
            return
        r = sync(book, label, ws, src="promote", reconfirm=True, allow_non_main=True, retire_plan=True)
        if r.get("restore_blocked"):
            print(f"⚠ 字格身份账：{book} 有页退回旧切分、照当初号还原被挡，整页没入账（标 main 本身已成功；书线定怎么处理）："
                  + "；".join(f"第 {x['page']} 页 " + "、".join(x["why"]) for x in r["restore_blocked"][:10]), file=sys.stderr)
        if r["status"] == "pull_failed":
            print(f"⚠ 字格身份账：拉中心库 {book} 的账失败，没入账（{r.get('msg')}）；手跑：{manual}", file=sys.stderr)
        elif r["status"] == "push_failed":
            print(f"⚠ 字格身份账：{book} 入账 {r['entered']} 页，推中心库失败（{r.get('msg')}）；"
                  f"手跑 guji db push -w <工作区> --only {_rel(book)}", file=sys.stderr)
        elif r["status"] in ("blocked_retire", "blocked_non_main", "blocked_main_unreadable"):
            print(f"⚠ 字格身份账：{book} 没入账（标 main 本身已成功）：{r.get('msg')}；手跑：{manual}", file=sys.stderr)
        elif r["status"] == "blocked_first_bind":
            print(f"⚠ 字格身份账：{book} 没建（标 main 本身已成功）：{r['msg']}", file=sys.stderr)
        elif r["entered"]:
            print(f"字格身份账：{book} 按新 main 包入账 {r['entered']} 页（u_max={r['u_max']}，{r['via']}）", file=sys.stderr)
        if r["status"] in ("entered", "synced", "unchanged", "push_failed"):     # 账对上这份包了，看书文缺不缺字
            from ..ops import book_lack
            book_lack.after_promote(book, ws or os.environ.get("GUJI_WORKSPACE"))
    except (Exception, SystemExit) as e:  # noqa: BLE001 —— 不挡标 main
        print(f"⚠ 字格身份账：标 main 后入账失败（{book} {label}）：{e}；手跑：{manual}", file=sys.stderr)
