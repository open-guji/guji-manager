"""`guji bench list|fetch|run|ab|guard|show`（CV0 2026-11-28）。"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

from .publish import PUBLISHABLE

from . import legacy
from . import resources as R

STATUS_MARK = {"ok": "✓", "regressed": "⚠", "skipped": "–", "no_gold": "∅", "failed": "✗"}


def _B():
    from .._cv import bench_mod
    return bench_mod


def _versions() -> dict:
    """cv、manager 版本。cv 用 cv 自己的口径（`core.cv_version.describe`：git 检出按 tag 算，同 run 记录、产物包的
    cv_version），不用 `importlib.metadata`——可编辑安装的元数据只在重装时更新，升了版本号还报旧的（CV0 11-28 实测
    dev 0.9.16+ 报成 0.9.13）。manager 用包里的 `__version__`。"""
    out = {}
    try:
        from .._cv import core_cv_version as CVV
        out["cv"], commit = CVV.describe()
    except Exception:                                      # noqa: BLE001
        out["cv"], commit = None, None
    try:
        from .. import __version__ as mv
        out["manager"] = mv
    except Exception:                                      # noqa: BLE001
        out["manager"] = None
    try:
        import importlib.util
        out["cv_git"] = R.git_head(Path(importlib.util.find_spec("open_guji_cv").origin).resolve().parents[1]) or commit
    except Exception:                                      # noqa: BLE001
        out["cv_git"] = commit
    return out


def _vols_arg(a) -> list[str]:
    return [v for x in (a.vol or []) for v in str(x).split(",") if v]


def _results_root(a) -> Path:
    return Path(a.out).expanduser() if a.out else Path.cwd() / "bench-results"


# ------------------------------------------------------------------ 备资源
STRICT_UID_BENCHES = ("decide", "decide-gate", "decide-groups")
#: 缺省带不带 strict_uid：CV0 12-03 定这版先关、显式开（`--arg strict_uid=1`）；bench 副本 advance 与 cv #2575（strict 不中断打分）
#: 落地后改回 True。冻结快照的切分不在中心账，不先在副本里 advance 就带 strict，殿本／脉经 decide 三项缺口满屏。
STRICT_UID_DEFAULT = False
_OFF = ("0", "false", "no", "off", "")


def cv_has_strict_uid() -> bool:
    """装着的 cv 的 decide bench 认不认 `strict_uid`（cv #2558 起）：看 spec.args 有没有登记，没登记再看 run 的源码。"""
    try:
        spec = _B().get("decide")
    except Exception:                                      # noqa: BLE001
        return False
    if "strict_uid" in (getattr(spec, "args", None) or {}):
        return True
    try:
        import inspect
        return "strict_uid" in inspect.getsource(spec.run)
    except (OSError, TypeError):
        return False


def strict_uid_default(spec, args: dict) -> None:
    """decide 三项缺省带 strict_uid（CV0／CV4 12-03；`STRICT_UID_DEFAULT` 关着时只处理显式值）：身份账没覆盖现行切分的页 cv 判 failed，不让带 u 的人裁悄悄丢。
    cv 不认（#2558 之前）就不带；`--arg strict_uid=0` 显式关（cv 只看真假，"0" 也算真，所以这里摘掉）。原地改 args。"""
    v = args.get("strict_uid")
    if v is not None:
        if str(v).strip().lower() in _OFF:
            args.pop("strict_uid")
        return
    if STRICT_UID_DEFAULT and spec.id in STRICT_UID_BENCHES and cv_has_strict_uid():
        args["strict_uid"] = "1"


def bench_uid_advance_env(spec, a) -> dict:
    """decide 三项在 bench 一次性副本上跑时，让 cv decide-bench 先把冻结快照的切分补进副本身份账（CV0 12-03 方案 A，cv #2576）：
    冻结快照的切分多半早于身份账、不在中心账里，不补的话带 u 的人裁在收尾全丢、覆盖检查满屏缺口。只写副本账（下次 db pull --force 丢弃），
    不 db sync；`--ws` 用本机常用副本时不设（那是真账）。旧 cv 不认这个变量，行为不变。"""
    if spec.id in STRICT_UID_BENCHES and not getattr(a, "ws", None):
        return {"GUJI_BENCH_UID_ADVANCE": "1"}
    return {}


def prepare(spec, book: str, a, work: Path, params: str | None = None):
    """按 spec.needs 备齐资源。返回 BenchCtx；没金标返回 ("no_gold", 理由)；缺资源抛 R.Missing。"""
    B = _B()
    vols = _vols_arg(a)
    cache = R.cache_root(a.cache)
    res, env = {}, {**_versions(), "book": book}
    prep: dict = {}                                    # 取资源分段耗时（秒），进结果 env.prep_s：冷执行机的固定开销花在哪

    def _tick(name, t0):
        prep[name] = round(prep.get(name, 0.0) + time.time() - t0, 1)
        env["prep_s"] = prep
    miss = R.check_env(spec.needs)
    if miss:
        raise miss[0]
    rels = [r for r in ([spec.gold_rel(book, v) for v in vols] if vols else [spec.gold_rel(book)]) if r]
    if isinstance(spec.gold, dict) and isinstance(spec.gold.get(book), dict) and not vols:
        rels = list(spec.gold[book].values())             # 册一级显式表、没点名册：整本书的分片都取
    rels += [r for r in getattr(spec, "gold_extra", ()) if r]   # bench 另要的兄弟分片（cv 11-28 起，旧 cv 没这个字段）
    _t0 = time.time()
    ds = R.dataset_root(a.dataset, cache=cache, rels=rels, ref=getattr(a, "dataset_ref", None))
    _tick("dataset", _t0)
    res["dataset"] = str(ds)
    env["dataset"] = R.git_head(ds)
    from . import baseline as BL
    env["gold_tree"] = BL.gold_tree(ds, rels)                # 金标按分片比基线（dataset 是整仓 HEAD，CV0 11-30）
    loose = R.dataset_loose(ds, rels)
    if loose:                                              # 金标不是测试集仓里冻结（已提交）的那份：能跑，不能发中心库
        env["dataset_loose"] = loose[:20]
        print(f"    ⚠ 金标有 {len(loose)} 处不是 open-guji-dataset 已提交版本（如 {loose[0]}）；"
              "结果只留本机，不写中心库", file=sys.stderr)
    gold = R.gold_dir(spec, book, vols, ds)
    if gold is None:
        if not spec.nogold:
            return ("no_gold", f"{spec.id} 在 {book} 上没有金标（{spec.gold_rel(book) or '登记表没这本书'}）")
    else:
        res["gold"] = str(gold)
    plan = spec.plan(gold, book, vols) if (spec.plan and gold is not None) else {v: None for v in vols}
    if gold is not None and spec.plan and not plan and vols:
        # 点的册号写法和金标不同（殿本 --vol vol01、金标 01；脉经 --vol 1、金标 01）：按册序数值认（11-30 #18517、#18518 记成 no_gold）
        whole = spec.plan(gold, book, [])
        plan = {k: p for k, p in whole.items() if any(R.same_vol(k, v) for v in vols)}
        if plan:
            env["vol_pick"] = {"asked": list(vols), "gold": list(plan)}
    if gold is not None and spec.plan and not plan:
        return ("no_gold", f"{spec.id} 在 {book} 的金标里没有册 {vols}")
    args = dict(x.split("=", 1) for x in (a.arg or []))
    cpin = args.pop("corpus_global", None)                 # 副本改钉（manager 自己的参数，不传给 cv bench、不进结果 args）
    if cpin is not None:
        if not str(cpin).isdigit():
            raise R.Missing("corpus", f"--arg corpus_global 要是底库号（整数）：{cpin!r}")
        cpin = int(cpin)
    cauto = args.pop("corpus_auto", "1") != "0"            # 老册钉底库与本机 cv 不符时自动副本改钉（缺省开）
    cbook = args.pop("corpus_book", None)                  # 副本同时换书层（Book 12-05：全唐文 004–008 书库 v89 的语料文件也变了）
    if cbook is not None:
        if not str(cbook).isdigit():
            raise R.Missing("corpus", f"--arg corpus_book 要是书库号（整数）：{cbook!r}")
        cbook = int(cbook)
    strict_uid_default(spec, args)
    st = R.frozen_stage(spec, args)
    if st:
        # 按步冻结包（cv #2379）：测试集仓有这本书 after-<st> 的索引就取包、解开；ctx.res["frozen"]＝索引目录
        # （cv 框架 preflight 核缺页、页图 sha），res["frozen_root"]＝解开的根（products/<册>/<step>/），
        # res["frozen_skip"]＝partial_steps 里缺产物的页（bench 记 skipped：不计分、不记 0、不记通过）
        _t0 = time.time()
        got = R.frozen(ds, book, st, cache, offline=a.offline)
        if got:
            res["frozen"], res["frozen_root"] = str(got[0]), str(got[1])
            env["frozen"] = got[2]
            skip = R.frozen_skip(got[0])
            if skip:
                res["frozen_skip"] = skip
                env["frozen"]["partial_pages"] = sum(len(v) for v in skip.values())
        _tick("frozen", _t0)
    need = set(spec.needs)
    if need & {"config", "code", "raw", "products", "glyph_lib", "corpus", "models"}:   # corpus 要册配置里的钉子
        if not a.ws:
            R.copy_pin_restore(cache, book)                # 上张单副本改钉后崩了没放回的先放回，否则 db pull 当本地改动拒拉
            R.evict(cache, book)                           # 先腾地方：执行机盘小，各书缓存不设上限会塞满（#18391）
        _t0 = time.time()
        ws = R.book_ws(book, cache, a.ws, update=not a.offline)
        _tick("book_ws", _t0)
        if not a.ws:
            R.touch(cache, book)
        dh = R.data_home_for(ws, cache, a.ws)
        res["ws"], res["data_home"] = str(ws), str(dh)
        env["book_repo"] = R.git_head(ws)
        if not a.offline:
            _t0 = time.time()
            res["data"] = str(R.central(ws, dh, glyph="glyph_lib" in need, info=env.setdefault("central_pull", {})))
            _tick("central", _t0)
        else:
            from .._cv import central_marker
            m = central_marker(ws)
            res["data"] = str(R.branch_data_dir(dh, m)) if m else str(ws)
        env["central"] = R.central_rev(dh, ws, Path(res["data"]))
        if plan:
            plan, ren = R.canon_vols(Path(res["data"]), plan)   # 金标册号写法与中心库不同（01／1）：按中心库的叫
            if ren:
                env["vol_alias"] = ren
        pv = R.pins(ws, dh, list(plan)) if plan else {}
        if pv and cpin is None and cbook is None and not a.ws and cauto:
            # 老册钉的底库与本机 cv 引擎文件不符时自动副本改钉（CV0 12-14；`--arg corpus_auto=0` 关）
            cpin, why = R.auto_corpus_global(ws, dh, list(plan), pv)
            if cpin is not None:
                env["corpus_global_auto"] = {"global": cpin, "why": why}
        if pv and (cpin is not None or cbook is not None):
            if a.ws:
                raise R.Missing("corpus", "副本改钉只在 bench 缓存副本上做；给了 --ws（本机工作区）不改它的钉")
            # 老册钉的语料与新 cv 的引擎文件对不上时，在缓存副本里改钉底库（CV0 12-02；中心库不动、跑完放回）
            env["corpus_copy_pin"] = R.copy_pin(ws, dh, cache, book, list(plan), cpin, pv, book_ver=cbook)
            res["copy_pin"] = book
            env["pins_before_copy_pin"] = pv
            pv = R.pins(ws, dh, list(plan))
        if pv:
            env["pins"] = pv                               # 整份钉子与来源层（同 guji job precheck），可原样复现
        if pv and spec.mode == "run":
            bad, warn = R.drift(ws, dh, pv, env.get("cv"))
            if bad:
                raise R.Missing("code", "；".join(bad), "书仓 git pull 到含该 k 的提交，或先出新 k")
            if warn:
                env["pin_warnings"] = warn
                for w in warn:
                    print(f"    ⚠ {w}", file=sys.stderr)
        if "corpus" in need:
            if not pv:
                raise R.Missing("corpus", f"{spec.id} 没给册清单（plan 或 --vol），不知道取哪版语料")
            _t0 = time.time()
            res["corpus"], env["corpus"] = R.corpus(ws, dh, list(plan), pv)
            _tick("corpus", _t0)
        if "glyph_lib" not in need and spec.mode == "run" and "code" in need and not a.offline and \
                any(isinstance(((pv.get(v) or {}).get("glyph_pin") or [None])[0], int) for v in plan):
            # bench 现跑管线、册又钉了字形库（殿本 g24）：row_segment 读 output/glyph-g<N>.db，登记没写 glyph_lib 也得建，
            # 否则 GlyphPinMissing（11-30 #18734 cut-2e-frame；原来靠缓存里上次留下的库，低盘淘汰后就断）。先整拉再建。
            _t0 = time.time()
            res["data"] = str(R.central(ws, dh, glyph=True, info=env.setdefault("central_pull_glyph", {})))
            env["glyph_pin"] = R.glyph_pins(ws, dh, list(plan), pv)
            env["glyph_pin_auto"] = True
            res["glyph_lib"], env["glyph_lib_files"] = R.glyph_lib(ws, env["glyph_pin"], plan)
            _tick("glyph_pins", _t0)
        if "glyph_lib" in need:
            if not plan:
                raise R.Missing("glyph_lib", f"{spec.id} 没给册清单（plan 或 --vol），不知道建哪版字形库")
            _t0 = time.time()
            env["glyph_pin"] = R.glyph_pins(ws, dh, list(plan), pv)
            res["glyph_lib"], env["glyph_lib_files"] = R.glyph_lib(ws, env["glyph_pin"], plan)
            _tick("glyph_pins", _t0)
        if "raw" in need:
            n = 0
            if not plan:
                raise R.Missing("raw", f"{spec.id} 没给册清单（plan 或 --vol），不知道取哪册原图")
            _t0 = time.time()
            for v, pages in plan.items():
                n += R.raw(ws, dh, v, pages)              # pages 为 None＝整册
            _tick("raw", _t0)
            env["raw_pulled"] = n
        if "products" in need:
            link = cache / "products" / book / f"_run-{work.name}"
            link.mkdir(parents=True, exist_ok=True)
            labels = {}
            _t0 = time.time()
            for v in plan:
                root, lab = R.products(ws, book, v, cache, label=(a.label or None))
                (link / v).unlink(missing_ok=True) if (link / v).is_symlink() else None
                (link / v).symlink_to(root / v, target_is_directory=True)
                labels[v] = lab
            res["products"] = str(link)
            env["products"] = labels
            _tick("products", _t0)
    if not a.offline and models_wanted(need):
        _t0 = time.time()
        fetch_models(need, env)
        _tick("models", _t0)
    if "bench5b" in need:
        res["bench5b"] = str(R.bench5b())
        env["bench5b"] = "train_bundle " + __import__("guji_manager.eval.bench_bundle", fromlist=["x"]).BUNDLE_SHA256[:12]
    if params:
        env["params"] = params
    return B.BenchCtx(book, list(plan) if plan else vols, work, res, pages=None,
                      params=json.loads(params) if params else None, args=args, env={**env, "args": args})


def run_one(spec, book: str, a, params: str | None = None, against: Path | None = None, tag: str = ""):
    """跑一个 bench 在一本书上，写结果目录并返回（结果, 目录）。`params`＝运行覆盖 JSON（ab 的 B 组），None＝现行。"""
    _B()
    stamp = time.strftime("%Y%m%d-%H%M%S") + (f"-{tag}" if tag else "")
    out = _results_root(a) / spec.id / book / stamp
    work = R.cache_root(a.cache) / "work" / spec.id / book / stamp
    if getattr(a, "drop_work", False):                     # 任务库单／guard：这本书别的 bench 留下的旧中间文件也清（12-20 脉经磁盘满）
        R.prune_stale_work(R.cache_root(a.cache), book)
    R.prune_work(work.parent)                              # 同 bench 同书只留最近几次的中间文件（原来不设上限，#18391）
    work.mkdir(parents=True, exist_ok=True)
    with R.in_use(R.cache_root(a.cache), book):           # 跑完之前同机别的单淘汰缓存时不动这本书
        r, out = _run_one(spec, book, a, work, out, params=params, against=against)
    if getattr(a, "drop_work", False) and r.status in ("ok", "no_gold", "skipped"):
        _drop_work(work, R.cache_root(a.cache), book)
    return r, out


def _drop_work(work: Path, cache: Path, book: str) -> None:
    """有结论（或没跑）的这次中间文件不留：guard／任务库单只要结果目录，`work/` 留着就是一书一份塞满小盘（GM2 11-30）。
    regressed／failed 的留着（prune_work 只保最近几次）供查。"""
    shutil.rmtree(work, ignore_errors=True)
    link = cache / "products" / book / f"_run-{work.name}"
    shutil.rmtree(link, ignore_errors=True)


def _run_one(spec, book, a, work: Path, out: Path, params=None, against=None):
    B = _B()
    try:
        with R.lock(R.cache_root(a.cache), book):         # 同机同书备资源串行（书仓、db pull、钉版库都写同一缓存）
            ctx = prepare(spec, book, a, work, params=params)
    except BaseException as e:
        R.copy_pin_restore(R.cache_root(a.cache), book)    # 备资源半路断了：副本改钉不留
        if not isinstance(e, R.Missing):
            raise
        ctx0 = B.BenchCtx(book, _vols_arg(a), work, {}, env=_versions())
        r = B.skipped(spec, ctx0, str(e))
        return r, B.write_result(out, r)
    if isinstance(ctx, tuple):
        r = B.skipped(spec, B.BenchCtx(book, _vols_arg(a), work, {}, env=_versions()), ctx[1], status=ctx[0])
        return r, B.write_result(out, r)
    with R.env(GUJI_DATA_HOME=ctx.res.get("data_home", ""), GUJI_WORKSPACE=ctx.res.get("ws", ""),
               **bench_uid_advance_env(spec, a)) \
            if ctx.res.get("ws") else R.env():
        try:
            try:
                r = B.execute(spec, ctx, against=against)
            finally:
                if ctx.res.get("copy_pin"):                # 副本改钉跑完原样放回，不留给下一张单、不挡 db pull
                    R.copy_pin_restore(R.cache_root(a.cache), ctx.res["copy_pin"])
        except LookupError as e:
            if str(e) != "no_gold":
                raise
            r = B.skipped(spec, ctx, f"{spec.id} 在 {book} 的金标里没有点名的册", status="no_gold")
        except Exception as e:                             # noqa: BLE001  跑崩：记 failed，护栏按不过算
            import traceback
            (work / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
            r = B.skipped(spec, ctx, f"{type(e).__name__}: {str(e)[-400:]}", status="failed")
    out = B.write_result(out, r)
    (out / "ctx.json").write_text(json.dumps({"res": ctx.res, "args": ctx.args, "params": ctx.params, "work": str(work)},
                                             ensure_ascii=False, indent=1), encoding="utf-8")
    return r, out


def skipped_pages(d: dict | None) -> int:
    """bench 报的跳过页数（`metrics.skipped_pages`，冻结包缺上游产物的页）；没报为 0。"""
    n = ((d or {}).get("metrics") or {}).get("skipped_pages")
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 0


def skip_note(d: dict | None) -> str:
    """一份结果里「冻结包缺步、记 skipped 的页」。以 bench 报的 `metrics.skipped_pages` 为准（这些页不计分、不记 0、
    不记通过）；bench 没报、而取资源层看到冻结包有缺步页（`env.frozen.partial_pages`）时也点出来，让人知道可能少测了。
    都没有返回空串。"""
    if not d:
        return ""
    m = d.get("metrics") or {}
    n = m.get("skipped_pages")
    if isinstance(n, int) and not isinstance(n, bool) and n > 0:
        ls = m.get("skipped_pages_list")                  # cv #2395：「册:页」列表（最多 50 个）
        if isinstance(ls, list) and ls:
            return f"跳过页 {n}（{'、'.join(str(x) for x in ls[:8])}{' 等' if n > 8 else ''}）"
        return f"跳过页 {n}"
    p = ((d.get("env") or {}).get("frozen") or {}).get("partial_pages")
    return f"冻结包缺步页 {p}（bench 未报 skipped_pages）" if p else ""


def _print(r, out: Path) -> None:
    mark = STATUS_MARK.get(r.status, "?")
    pv = r.metrics.get(r.primary)
    print(f"{mark} {r.bench} · {r.book}（{'、'.join(r.vols) or '—'}）{r.status}"
          f"{('：' + r.reason) if r.reason else ''}  {r.primary}={pv}  n={r.n}  {r.seconds:.0f}s")
    for g in r.guards:
        if g["status"] not in ("ok", "n/a"):
            print(f"    护栏 {g['metric']} {g['dir']} {g['limit']}：{g['value']} → {g['status']}")
    if r.against:
        print(f"    对照：好转 {r.against['better']}、变坏 {r.against['worse']}、其他 {r.against['other']}")
    sk = skip_note({"metrics": r.metrics, "env": r.env})
    if sk:
        print(f"    {sk}（skipped 页不计分、不记 0、不算通过）")
    print(f"    结果 {out}")


def _maybe_publish(a, r, out: Path) -> None:
    if not getattr(a, "publish", False):
        return
    loose = (r.env or {}).get("dataset_loose")
    if loose:
        print(f"    不写中心库：金标不是 open-guji-dataset 里冻结的版本（{loose[0]} 等 {len(loose)} 处）；"
              "先把金标提交合进测试集仓再跑（用户 11-29：bench 读 dataset 冻结版，不读本机临时文件）")
        return
    if r.status not in PUBLISHABLE:
        print(f"    不写中心库：{r.status} 没有结论（只发 {'／'.join(PUBLISHABLE)}；CV0 11-29）")
        return
    from . import publish as P
    base = a.baseline
    if base and skipped_pages({"metrics": r.metrics}) and not getattr(a, "allow_skipped", False):
        print(f"    ⚠ {skip_note({'metrics': r.metrics})}：不标基线，只当普通结果写（确认可当基线加 --allow-skipped）")
        base = False
    try:
        rid = P.publish(out, baseline=base, note=a.note or "")
        print(f"    已写中心库 bench_runs：{rid}")
    except Exception as e:                                 # noqa: BLE001  结果已在本机，发布失败不算跑失败
        print(f"    ✗ 写中心库失败（{type(e).__name__}: {e}）；结果仍在本机，可再 guji bench show … 后重发")


# ------------------------------------------------------------------ 命令
def cmd_list(a) -> None:
    B = _B()
    specs = B.all_specs()
    if a.step:
        specs = [s for s in specs if a.step in s.steps]
    ds = None
    try:
        ds = R.dataset_root(a.dataset)
    except R.Missing:
        pass
    print(f"{'bench':16s} {'负责':5s} {'主指标':14s} {'代价':6s} 说明")
    for s in specs:
        flag = ""
        if a.books:
            has = ds is not None and R.gold_dir(s, a.books[0], [], ds) is not None
            miss = [m.kind for m in R.check_env(s.needs)]
            flag = ("有金标" if has else "无金标") + (f"，缺 {','.join(miss)}" if miss else "")
        dep = f" [deprecated：{s.deprecated}]" if s.deprecated else ""
        print(f"  {s.id:14s} {s.owner:5s} {s.primary:14s} {_cost(s):6s} {s.title}{dep}" + (f"  〔{flag}〕" if flag else ""))
    legacy.print_list(a)


def cmd_fetch(a) -> None:
    B = _B()
    spec = B.get(a.bench)
    work = R.cache_root(a.cache) / "work" / spec.id / a.book / "fetch"
    work.mkdir(parents=True, exist_ok=True)
    try:
        with R.lock(R.cache_root(a.cache), a.book):
            ctx = prepare(spec, a.book, a, work)
    except R.Missing as e:
        print(f"– {e}")
        sys.exit(2)
    if isinstance(ctx, tuple):
        print(f"∅ {ctx[1]}")
        sys.exit(2)
    if ctx.res.get("copy_pin"):
        R.copy_pin_restore(R.cache_root(a.cache), ctx.res["copy_pin"])   # fetch 只看资源，副本改钉看完就放回
    print(f"✓ {spec.id} · {a.book}：册 {'、'.join(ctx.vols) or '—'}")
    for k, v in ctx.res.items():
        print(f"    {k:10s} {v}")
    for k, v in ctx.env.items():
        print(f"    env.{k:6s} {v}")


def job_specs(a) -> list[dict]:
    """`--job`：每个 bench × 书一张 kind=bench 的单（字段见 jobs/spec.py 模块头）。cv 缺省＝本机 cv 的提交（有没提交的改动就拒，
    执行机拿不到）。"""
    cv = a.cv
    if getattr(a, "baseline", False):
        from . import baseline as BL
        if not (cv and str(cv).startswith("v") and BL.is_formal(str(cv)[1:])):
            sys.exit("--baseline 只能配 --cv vX.Y.Z（已发正式版 tag）：重标基线不用 rc／dev（CV0 11-30）；"
                     "rc 护栏结果发版后用 guji bench baseline --promote 升")
    if not cv:
        g = _versions().get("cv_git") or ""
        if not g or g.endswith("+dirty"):
            sys.exit("--job 要 --cv（tag／分支／提交）：本机 cv " + ("有没提交的改动，执行机拿不到" if g else "读不出提交"))
        cv = g
    out = []
    for name in a.bench:
        for book in a.books:
            b = {"id": name, "book": book, "vols": _vols_arg(a),
                 "params": json.loads(a.params) if a.params else None,
                 "args": dict(x.split("=", 1) for x in (a.arg or [])), "label": a.label,
                 "dataset": getattr(a, "dataset_ref", None), "publish": bool(a.publish), "baseline": bool(a.baseline),
                 "note": a.note}
            out.append({"kind": "bench", "cv": cv, "bench": b, "why": a.why})
    return out


#: 整册切分类 bench 在这些书上已让 ≥3 台 16 GB 无 swap 的执行机整机重启／失联（脉经 99k3i35yww：#30810 等；后汉书 988g25ri0x：#30863，
#: 12-22，约跑 27 分钟时停在「冻结」行之后＝进了 cut 跑段）。原因没量出来（疑内存），先拒整册、要求按页段拆；量出每页内存、改成流式后撤。
#: 2026-12-28 起不再写书 id：由账校准登记表 机制=whole_vol_bench_hold（EX-112，带到期日、到期续停）给出 ws 集合；读不出登记表按「全部整册都拒」处理（不放开）。
def whole_vol_heavy_books() -> frozenset | None:
    """None＝登记表读不出（调用方按全拒处理）。"""
    try:
        from .. import account_registry as AR
        return frozenset(AR.holds("whole_vol_bench_hold"))
    except Exception:      # noqa: BLE001  RegistryUnreadable 等
        return None


def whole_vol_check(raws: list[dict], allow: bool = False) -> list[str]:
    """cut- 系 bench 在大书上不带 `--arg pages=` 就是整册：→ 拒收理由（空＝放行）。`--allow-whole` 放行。"""
    if allow:
        return []
    bad = []
    heavy = whole_vol_heavy_books()
    for r in raws:
        b = r.get("bench") or {}
        if str(b.get("id", "")).startswith("cut-") and (heavy is None or str(b.get("book")) in heavy) and not (b.get("args") or {}).get("pages"):
            bad.append(f"{b['id']} {b['book']}" + (f" 册{','.join(map(str, b['vols']))}" if b.get("vols") else ""))
    return bad


def submit_jobs(a) -> None:
    if a.against or a.ws or a.dataset or a.cache or a.out or a.offline:
        sys.exit("--job 不收 --against、--ws、--dataset、--cache、--out、--offline（执行机自己备资源；对照用 guji bench ab 或事后比结果）")
    raws = job_specs(a)
    bad = whole_vol_check(raws, getattr(a, "allow_whole", False))
    if bad:
        sys.exit("✗ 整册切分 bench 在这几本大书上已让多台执行机整机重启／失联：" + "；".join(bad)
                 + "。请按页段拆交：guji bench run cut-2d --book <书> --vol <册> --arg pages=1-65 --job …（页段结果不发布、不标基线，之后 guji bench merge 合并）。"
                 "确要整册加 --allow-whole（风险自担）")
    if a.dry_run:
        from .._cv import jobs_spec as SP
        from .. import __version__ as mver
        for raw in raws:
            raw["manager_min"] = getattr(a, "manager_min", None) or mver
            try:
                spec = SP.normalize(raw)
            except SP.SpecError as e:
                sys.exit(f"✗ {e}")
            print(json.dumps(spec, ensure_ascii=False, indent=1))
            print("指纹", SP.spec_hash(spec))
        return
    for i in _submit_raw(a, raws):
        print(f"看结果：guji job show {i}")


_SHA40 = re.compile(r"[0-9a-f]{40}")


def rebaseline_plan(a, raws: list[dict]) -> list[dict]:
    """重标的交单清单：与 raws 同序，每张 {bench, book, gold}。gold＝金标钉的测试集仓完整提交号。"""
    return [{"bench": r["bench"]["id"], "book": r["bench"]["book"], "gold": r["bench"]["dataset"]} for r in raws]


def cmd_rebaseline(a) -> None:
    """`guji bench rebaseline <bench…> --book … --cv vX.Y.Z --dataset-ref <40 位提交> --manager-min X.Y.Z [--control-ref <40 位>]`：
    按 bench×书 交 kind=bench 的单（走 `--job` 同一条路），写出手拼 promote 清单用的 manifest（{jobs:[{id,bench,book,gold}]}），
    可选再交一臂旧金标对照（分清金标变与 cv 变）。**只交单与清单：不带 --publish／--baseline、不 promote，
    换现行基线仍要用户点卡后 `guji bench baseline --promote … --from <manifest>`**（GM2 12-06，cut-bench 1.9.0 重标 45 张手拼的教训）。"""
    if not a.bench or not a.books:
        sys.exit("guji bench rebaseline 要 bench id（可多个）和 --book（可多个）")
    for flag, val in (("--cv", a.cv), ("--dataset-ref", getattr(a, "dataset_ref", None)), ("--manager-min", getattr(a, "manager_min", None))):
        if not val:
            sys.exit(f"rebaseline 必给 {flag}（缺省值取本机会没人领／取不到资源，12-05 #22309–22353 整批作废的教训）")
    if not str(a.cv).startswith("v"):
        sys.exit("rebaseline 的 --cv 要已发版 tag（vX.Y.Z）：重标基线不用 rc／dev")
    for flag, val in (("--dataset-ref", a.dataset_ref), ("--control-ref", getattr(a, "control_ref", None))):
        if val and not _SHA40.fullmatch(str(val)):
            sys.exit(f"{flag} 必须是 40 位完整提交号（短 sha 执行机取不到，#22309–22353 作废）：{val}")
    if a.publish or a.baseline:
        sys.exit("rebaseline 不带 --publish／--baseline：换现行基线要用户点卡，之后 guji bench baseline --promote --from <manifest>")
    a.job = True
    arms = [("new", a.dataset_ref)] + ([("control", a.control_ref)] if getattr(a, "control_ref", None) else [])
    man = {"cv": a.cv, "manager_min": a.manager_min, "arms": {}}
    for arm, ref in arms:
        a.dataset_ref = ref
        raws = job_specs(a)
        plan = rebaseline_plan(a, raws)
        if a.dry_run:
            print(f"[{arm}] 将交 {len(raws)} 张（bench×书序）：" + "、".join(f"{x['bench']}@{x['book']}" for x in plan))
            continue
        ids = _submit_raw(a, raws)
        man["arms"][arm] = {"gold": ref, "jobs": [{"id": i, **x} for i, x in zip(ids, plan)]}
    if a.dry_run:
        return
    man["jobs"] = man["arms"]["new"]["jobs"]
    out = Path(a.promote_out) if a.promote_out else _results_root(a) / "rebaseline" / (time.strftime("%Y%m%d-%H%M%S") + ".json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"清单写到 {out}（{len(man['jobs'])} 张；promote 用 jobs 段，对照臂在 arms.control）")


def label_frozen_clash(spec, a) -> str | None:
    """给了 --label（要量这份产物包的上游）、又没写 `--arg frozen=…`，而这个 bench 缺省从冻结包起跑：冻结包会静默顶掉
    --label 的上游，两臂输入一样（12-01 vline_track 六书 A/B #19990–20031 汉书 02 两臂 0 列变）。返回报错文字，不冲突返回 None。"""
    if not getattr(a, "label", None):
        return None
    args = dict(x.split("=", 1) for x in (a.arg or []))
    if "frozen" in args:
        return None
    st = R.frozen_stage(spec, args)
    if not st:
        return None
    return (f"{spec.id}：给了 --label {a.label}，但这个 bench 缺省从测试集冻结包 after-{st} 起跑，冻结包会顶掉 --label 的上游产物。"
            f"要量这份包的上游加 --arg frozen=none；要用冻结包就别给 --label（CV0 12-01）")


def cmd_run(a) -> None:
    B = _B()
    if any(x.split("=", 1)[0] == "update" for x in (a.arg or [])):
        sys.exit("guji bench 不写正式数据：不收 --arg update（要改金标走各 bench 原来的建数据集工具）")
    for name in a.bench:
        if legacy.is_legacy(name):
            continue
        for spec in B.expand([name]):
            why = label_frozen_clash(spec, a)
            if why:
                sys.exit("✗ " + why)
    if getattr(a, "job", False):
        return submit_jobs(a)
    bad = 0
    for name in a.bench:
        if legacy.is_legacy(name):
            bad |= legacy.run(name, a)
            continue
        for spec in B.expand([name]):
            for book in a.books:
                r, out = run_one(spec, book, a, params=a.params, against=Path(a.against) if a.against else None)
                _print(r, out)
                _maybe_publish(a, r, out)
                bad |= r.status in ("regressed", "failed")
    sys.exit(1 if bad else 0)


def cmd_ab(a) -> None:
    B = _B()
    spec = B.get(a.bench)
    if not a.params:
        sys.exit("guji bench ab 要 --params（B 组的运行覆盖）")
    ra, oa = run_one(spec, a.book, a, params=None, tag="A")
    _print(ra, oa)
    if ra.status not in ("ok", "regressed"):
        sys.exit(2)
    rb, ob = run_one(spec, a.book, a, params=a.params, against=oa, tag="B")
    _print(rb, ob)
    _maybe_publish(a, rb, ob)
    sys.exit(1 if (rb.against or {}).get("worse") else 0)


def _gold_books(spec, a) -> list[str] | None:
    """有金标的书。显式表直接读；约定式分片（gold 是字符串 `<分片>/<书id>/`）看测试集仓里该分片下有哪些书目录
    （以前返回 None，guard 不给 --book 就一本都不跑、给了 --book 跑成 skipped 也不算不过：GM2 11-28 补）。"""
    g = spec.gold_books()
    if g is not None or not isinstance(spec.gold, str):
        return g
    try:
        ds = R.dataset_root(a.dataset, cache=R.cache_root(a.cache), rels=[spec.gold.rstrip("/")])
    except R.Missing:
        return None
    d = ds / spec.gold.rstrip("/")
    return sorted(p.name for p in d.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))) if d.is_dir() else []


def _cost(spec, book=None) -> str:
    """cv ≥ 11-28 的 `cost_of(书)`（cost 可按书写）；旧 cv 只有字符串 `cost`。"""
    f = getattr(spec, "cost_of", None)
    return f(book) if f else spec.cost


def _dataset_guards(B, spec, book, a) -> list:
    """dataset guards/*.yaml 里登记给这个 bench＋书的护栏（cv 11-28 起框架统一判；旧 cv 没有这个函数就当没有）。"""
    f = getattr(B, "dataset_guards", None)
    if not f:
        return []
    try:
        ds = R.dataset_root(a.dataset, cache=R.cache_root(a.cache), rels=[])
    except R.Missing:
        return []
    if not (Path(ds) / "guards").is_dir():
        # 本机测试集仓是没检出的克隆（或缺 guards/）时读不到登记，静默跳过会让只在 dataset 登记护栏的 bench
        # 从护栏清单里消失（v0.10.14 漏了 read-3a-nearform·全唐文）。读不到就停，不出半截清单
        raise SystemExit(f"✗ 测试集仓 {ds} 没有 guards/（没检出？）：读不到 dataset 登记的护栏，护栏清单会漏单。"
                         f"先 git -C {ds} checkout <提交>，或用 --dataset 指一个完整检出的测试集仓")
    return f(spec.id, book, ds)


#: 页面类 bench：殿本用工作区 id `siku-zongmu` 跑；其余（识字类等）殿本只跑书 id `96mid1ogzk`，两份数字相同（CV0 11-30 第四节）
#: page-type-special：写本特殊版式页（表页／目录职名页）探测，CV1 cv #2616，12-04 登记
PAGE_BENCHES = frozenset({"bottom-border", "page-type", "page-type-special", "seal-box", "unsupported-layout",
                          "page-survey", "layout"})
#: 已知项、移出护栏清单（CV0《bench与护栏可信度》第五节；改了要同步规范）
GUARD_SKIP = {
    ("seal-box", "99k3i35yww"): "脉经 seal-box 召回 0/26，用户 11-29 定不追",
    ("cut-2e-denoise", "99k3i35yww"): "脉经未收 denoise 金标（n=0），有金标前不进护栏",
}


#: 只当 A/B 工具手动跑、不进发版护栏整轮的 bench（要基线／变体两份产物当参数，护栏交单没有这些参数必失败）。CV0 12-20，MJ 报
AB_ONLY = {"context-guard": "A/B 工具（要 base／variant 两份产物），不进发版护栏整轮"}


def guard_skip(bench: str, book: str) -> str | None:
    """护栏清单里不跑这张的原因；None＝要跑。"""
    if (bench, book) in GUARD_SKIP:
        return GUARD_SKIP[(bench, book)]
    if bench in AB_ONLY:
        return AB_ONLY[bench]
    if book == "siku-zongmu" and bench not in PAGE_BENCHES:
        return "与 96mid1ogzk 重复（殿本非页面类 bench 只跑书 id）"
    return None


def _guard_plan(a) -> tuple[list[tuple], bool]:
    """发版护栏要跑的（spec, 书, 登记了金标）清单；读不到测试集仓又没给 --book 的、有护栏的 bench 直接记不过。"""
    B = _B()
    plan, bad = [], False
    for spec in B.all_specs():
        if spec.deprecated:
            continue
        gb = _gold_books(spec, a)
        if gb is None and not a.books:
            if spec.guards:
                print(f"✗ {spec.id}：读不到测试集仓，不知道哪些书有金标——发版护栏按不过算")
                bad = True
            continue
        for book in a.books or gb or []:
            if _cost(spec, book) == "heavy" and not a.heavy:
                continue
            if not spec.guards and not _dataset_guards(B, spec, book, a):
                continue                                 # 没登记护栏（框架里、dataset guards/ 里都没有）
            why = None if a.books else guard_skip(spec.id, book)   # 点名 --book 的照跑
            if why:
                print(f"- 不跑 {spec.id} · {book}：{why}")
                continue
            plan.append((spec, book, bool(gb and book in gb)))
    return plan, bad


def strict_holdout_bad(d: dict | None) -> list[str]:
    """严格口径（`--arg lib=heldout`，cv #2706 起 metrics.lib＝heldout）的起跑后断言（GM2 12-06，形近字 bench A）：
    ①字形库副本里确实删了本书刻例（`metrics.lib_holdout.removed`>0）；②金标格上被评产物走人裁来源的格数 `human_leak` 为 0。
    旧 cv 不报这些键、或不是 heldout 口径时不判（返回空）。"""
    m = (d or {}).get("metrics") or {}
    if m.get("lib") != "heldout":
        return []
    why = []
    lh = m.get("lib_holdout")
    rm = lh.get("removed") if isinstance(lh, dict) else None
    if not isinstance(rm, (int, float)) or isinstance(rm, bool) or rm <= 0:
        why.append(f"严格口径 lib=heldout 但没删到本书刻例（lib_holdout.removed={rm!r}），留出没生效")
    hl = m.get("human_leak")
    if isinstance(hl, (int, float)) and not isinstance(hl, bool) and hl > 0:
        why.append(f"严格口径下被评产物有人裁来源格 human_leak={hl}")
    return why


def _guard_bad(d: dict, gold: bool) -> list[str]:
    """一份结果（result.json 的 dict）按发版护栏口径不过的原因；空＝过。本机跑和任务库收单共用。"""
    why = []
    from . import baseline as BL
    st = BL.effective_status(d)
    vb = BL.vol_regressed(d)
    if st in ("regressed", "failed"):
        why.append(f"{st}" + (f"：按册 {'；'.join(vb)}" if vb else f"：{str(d.get('reason') or '')[:200]}" if d.get("reason") else ""))
    unv = [g["metric"] for g in d.get("guards") or [] if g.get("status") == "unverified"]
    if unv and st not in ("skipped", "no_gold"):
        why.append(f"护栏没验到（指标没出数）：{'、'.join(unv)}")
    if st in ("skipped", "no_gold") and gold:
        why.append("登记了金标却没跑成")
    if st not in ("skipped", "no_gold"):
        why.extend(strict_holdout_bad(d))
    ug = (d.get("metrics") or {}).get("uid_gap_pages")
    if isinstance(ug, (int, float)) and ug > 0 and st != "failed":     # strict 时 cv 已判 failed，原因在 reason 里
        why.append(f"身份账缺口 {ug} 页（不带 strict_uid 只记不判，但不能升基线；{BL.UID_GAP_FIX}）")
    return why


class _Baselines:
    """护栏判单时取基线、比金标（连不上中心库就只提示一次，照旧按护栏判）。"""

    def __init__(self, a):
        self.a, self.conn, self.ds, self.err = a, None, None, None

    def _ds(self):
        if self.ds is None:
            try:
                self.ds = R.dataset_root(self.a.dataset, cache=R.cache_root(self.a.cache), rels=[])
            except Exception:                              # noqa: BLE001
                self.ds = False
        return self.ds or None

    def compare(self, d: dict) -> dict | None:
        from . import baseline as BL
        if self.err:
            return None
        try:
            if self.conn is None:
                from ..datastore import d1conn
                self.conn = d1conn.connect()
            base = BL.find(d.get("bench"), d.get("book"), (d.get("env") or {}).get("cv"), conn=self.conn)
        except (Exception, SystemExit) as e:               # noqa: BLE001  没令牌 d1conn 走 sys.exit
            self.err = f"{type(e).__name__}: {e}"
            print(f"  ⚠ 取不到中心库基线（{self.err[:200]}）：只按护栏阈值判，不比基线", file=sys.stderr)
            return None
        if base is None:
            return BL.compare(d, None)
        old_gt = base.get("gold_tree")
        return BL.compare(d, base, None if old_gt else self._ds())


DRIFT_CLS = "书层换钉·需重冻"
JOBLAYER_CLS = "单子层开关未入书层"


def models_wanted(need: set) -> bool:
    """要不要补模型：声明了 models，或要读册配置／跑步骤（cv 校验步骤参数时就会读模型文件：glyph_match 开了
    sim_model 时算权重 sha，史記／汉书组配置 12-01 起钉 glyph_sim_wyg；执行机没这份文件整张跑崩，v0.10.12 #20468）。"""
    return bool(need & {"models", "config", "code"})


def fetch_models(need: set, env: dict) -> None:
    """cv 模型表里缺的文件从 R2 补齐（`python -m open_guji_cv` 不自取）。声明了 models 的取不到就拦；
    只是读配置／跑步骤顺带补的，取不到不拦，记 env["models_error"] 由 cv 自己报。"""
    try:
        env["models"] = R.models()
    except R.Missing as e:
        if "models" in need:
            raise
        env["models_error"] = str(e)[:300]


def _judge(d: dict | None, gold: bool, bl: _Baselines, job_status: str | None = None) -> dict:
    """一张护栏单的判定：{why（护栏口径不过的原因）, bad（拦发版）, cls（五类）, reason, cmp}。
    金标变化不拦（交 GM2 重标），其余照旧 `_guard_bad`。"""
    from . import baseline as BL
    if d is None:
        return {"why": [f"单 {job_status}，没有 bench 结果"], "bad": True, "cls": BL.CRASHED,
                "reason": f"单 {job_status}，没有 bench 结果", "cmp": None}
    cmp = bl.compare(d) if d.get("status") in ("ok", "regressed") else None
    cls, reason = BL.classify(d, cmp)
    why = _guard_bad(d, gold)
    bad = bool(why)
    if cls in (BL.NOGOLD, BL.INCOMPARABLE) and d.get("status") in ("ok", "regressed"):
        bad = False                                       # 金标变化·待重标：不算 ok 也不算 regressed，不拦（CV0 11-30）
    drift = frozen_drift(d)
    if drift and d.get("status") in ("ok", "regressed"):
        # 冻结包上游参数指纹与现行书层不符（cv #2424 env.frozen_config_drift）：量的是旧钉的上游，归「书层换钉·需重冻」，
        # 不算 rc 变化、不拦（CV0 12-01）；分数照记，重冻后重跑再判
        bad = False
    return {"why": why, "bad": bad, "cls": cls, "reason": reason, "cmp": cmp, "drift": drift, "joblayer": ""}


def joblayer_cause(d: dict | None, pack_note=None, job_params=None) -> str:
    """冻结包漂移的步若出自「单子 params 开了、书层没写」（CV0 12-01）：→「册:步.键、…」，否则空串。

    认法：结果 env.frozen.sources 给出各册冻结包的来源产物包 → 包说明（`pack_note(book_id, 册, 包名)`）。
    新执行方存包时在说明里写了「单子层参数未入书层：步.键」就直接用；老单子没写的，按说明末尾「（任务 #N）」
    取那张单的 params（`job_params(N)`），漂移的步在它 params 里就算（老单子当时不核书层，有可能书层其实写了，
    这里宁可单列让人看一眼）。查不到的册不算。"""
    from ..jobs import params_note as PN
    env = (d or {}).get("env") or {}
    dr = env.get("frozen_config_drift") or {}
    src = ((env.get("frozen") or {}).get("sources") or {})
    if not isinstance(dr, dict) or not dr or not src or pack_note is None:
        return ""
    out = []
    for v, steps in sorted(dr.items()):
        x = src.get(str(v)) or {}
        if not steps or not x.get("pack"):
            continue
        try:
            note = pack_note(x.get("book_id"), str(v), x["pack"]) or ""
        except Exception:  # noqa: BLE001 — 查不到就不认
            continue
        keys = PN.note_keys(note)
        if not keys and job_params is not None and PN.note_job(note) is not None:
            try:
                ps = job_params(PN.note_job(note)) or {}
            except Exception:  # noqa: BLE001
                ps = {}
            keys = {s: sorted(kv) for s, kv in ps.items() if isinstance(kv, dict) and kv}
        alias = {"seed_admit": "char_decide", "char_decide": "seed_admit"}
        hit = [f"{s}.{k}" for s in steps for k in (keys.get(s) or keys.get(alias.get(s, "")) or [])]
        if hit:
            out.append(f"{v}:{'、'.join(hit)}")
    return "；".join(out)


def _pack_note_fn():
    """→ pack_note(book_id, 册, 包名)：读中心 R2 上产物包 manifest 的说明；取不到客户端回 None。"""
    try:
        from ..datastore import packs as P
        src = P._client()
    except Exception:  # noqa: BLE001
        return None
    cache: dict = {}

    def note(book_id, vol, pack):
        k = (book_id, vol, pack)
        if k not in cache:
            m = json.loads(P._call(src, "GET", f"{P._prefix(book_id, vol)}/{pack}/manifest.json", raw=True))
            cache[k] = m.get("note") or ""
        return cache[k]
    return note


def upstream_src(d: dict | None) -> str:
    """上游从哪来（总表一列，CV0 12-01）：cv 记的 env.layout_from（frozen＝测试集冻结包）；没记就看取资源层的
    env.frozen（冻结包）／env.products（产物包标签）。"""
    env = (d or {}).get("env") or {}
    lf = env.get("layout_from")
    if lf:
        return f"layout_from={lf}"
    if env.get("frozen"):
        fr = env["frozen"]
        return f"冻结包 {fr.get('stage', '')}".strip() if isinstance(fr, dict) else "冻结包"
    pk = env.get("products")
    if isinstance(pk, dict) and pk:
        return "包 " + "、".join(f"{v}:{l}" for v, l in sorted(pk.items()))[:120]
    return "—"


def frozen_drift(d: dict | None) -> str:
    """结果 env.frozen_config_drift＝{册: [步]}（cv #2424）→「册:步、步；册:步」，没有回空串。"""
    dr = ((d or {}).get("env") or {}).get("frozen_config_drift") or {}
    if not isinstance(dr, dict):
        return str(dr) if dr else ""
    return "；".join(f"{v}:{'、'.join(map(str, s)) if isinstance(s, (list, tuple)) else s}" for v, s in sorted(dr.items()) if s)


def _base_note(cmp: dict | None) -> str:
    from . import baseline as BL
    if not cmp:
        return ""
    b = cmp.get("baseline")
    if not b:
        return "  基线：无"
    tag = "" if b.get("kind") == "formal" else f"（{BL.TRANSITION}）"
    dl = cmp.get("delta")
    s = f"  基线 cv={b.get('cv')}{tag} {b.get('run_id')} 值={b.get('primary_value')}"
    if dl is not None:
        s += f" 差={dl:.1%}"
    if cmp.get("gold_changed") is None:
        s += " 金标核不了"
    if cmp.get("score_rev"):
        s += f" 计分口径 score_rev {cmp['score_rev'][0]}→{cmp['score_rev'][1]}（口径变化，不可与基线直比）"
    return s


def _write_table(path: Path, rows: list[dict], head: str) -> None:
    """按 CV0 规范第四节五类＋原因类出护栏总表初稿（原因类留给 GM2 填；「数值变了但 ok」只列差 >1% 或主指标 0／None）。"""
    from . import baseline as BL
    L = [f"# {head}", "", "> guji bench guard 自动出的初稿：五类分开计数；非 ok 的每张归一个原因类"
         "（rc 变化｜书层换钉｜金标变化｜bench 缺陷｜已知项），只有 rc 变化要 PR 作者解释。", ""]
    cnt = {c: sum(1 for r in rows if r["cls"] == c) for c in BL.CLASSES}
    L.append("**计数**：" + "、".join(f"{c} {n}" for c, n in cnt.items()))
    L.append("")
    for c in BL.CLASSES[1:]:
        sel = [r for r in rows if r["cls"] == c]
        if not sel:
            continue
        L += [f"## {c}（{len(sel)}）", "", "| 单 | bench · 书 | 主指标 | 上游 | 基线 | 原因 | 原因类 |", "|---|---|---|---|---|---|---|"]
        for r in sel:
            L.append(f"| {r['id']} | {r['bench']} · {r['book']} | {r['pv']} | {r.get('src') or '—'} | {_base_note(r['cmp']).strip()} | "
                     f"{str(r['reason']).replace('|', '／')[:200]} | {JOBLAYER_CLS if r.get('joblayer') else DRIFT_CLS if r.get('drift') else ('口径变化' if r['cmp'] and r['cmp'].get('score_rev') else '金标变化' if c == BL.NOGOLD and r['cmp'] and r['cmp'].get('gold_changed') else '')} |")
        L.append("")
    moved = [r for r in rows if r["cls"] == BL.OK and r["cmp"] and r["cmp"].get("value_changed")]
    if moved:
        L += [f"## 数值变了但 ok（{len(moved)}）", "", "| 单 | bench · 书 | 主指标 | 上游 | 基线 |", "|---|---|---|---|---|"]
        L += [f"| {r['id']} | {r['bench']} · {r['book']} | {r['pv']} | {r.get('src') or '—'} | {_base_note(r['cmp']).strip()} |" for r in moved]
        L.append("")
    joblay = [r for r in rows if r.get("joblayer")]
    if joblay:
        L += [f"## {JOBLAYER_CLS}（{len(joblay)}）", "", ("> 冻结包漂移的步出自单子 params 开了、书层没写的键（来源产物包的单子）："
                                                       "产物按单子参数出、书层复现不出，重冻消不掉；把键写进书层后再判。不拦。"), "",
              "| 单 | bench · 书 | 判定 | 主指标 | 单子层键（册:步.键） |", "|---|---|---|---|---|"]
        L += [f"| {r['id']} | {r['bench']} · {r['book']} | {r['cls']} | {r['pv']} | {r['joblayer']} |" for r in joblay]
        L.append("")
    drifted = [r for r in rows if r.get("drift") and not r.get("joblayer")]
    if drifted:
        L += [f"## {DRIFT_CLS}（{len(drifted)}）", "", ("> 结果 env.frozen_config_drift 非空（cv #2424）：冻结包上游的参数指纹与现行书层不符，"
                                                    "量的是旧钉的上游，不算 rc 变化、不拦；按书重冻冻结包后重跑再判。"), "",
              "| 单 | bench · 书 | 判定 | 主指标 | 冻结包不符（册:步） |", "|---|---|---|---|---|"]
        L += [f"| {r['id']} | {r['bench']} · {r['book']} | {r['cls']} | {r['pv']} | {r['drift']} |" for r in drifted]
        L.append("")
    skipped = [r for r in rows if r.get("skip")]
    if skipped:
        # 冻结包 partial_steps 缺步的页（cv #2379）：不计分、不记 0、也不算通过；单子照五类判，这里单列让人看见少测了哪些
        L += [f"## 有跳过页（{len(skipped)}）", "", ("> 冻结包里该步没有产物的页记 skipped：不计分、不记 0、不算通过"
                                                  "（bench 报 `skipped_pages`；没报而冻结包有缺步页的也列出）。"), "",
              "| 单 | bench · 书 | 判定 | 跳过页 |", "|---|---|---|---|"]
        L += [f"| {r['id']} | {r['bench']} · {r['book']} | {r['cls']} | {r['skip']} |" for r in skipped]
        L.append("")
    na = [r for r in rows if r.get("no_against") and not r.get("bad")]
    if na:
        L += [f"## 未对照（{len(na)}）", "", "> 主指标有方向（min/max）但护栏没带 --against 上一份基线结果：主指标退步护栏 primary_drop／flip_worse 没判，"
              "上面「过」只表示没越绝对下限，不代表没退步；升基线前要补对照。", ""]
        L += [f"- {r['id']} {r['bench']} · {r['book']}：{r['pv']}" for r in na]
        L.append("")
    trans = [r for r in rows if r["cmp"] and (r["cmp"].get("baseline") or {}).get("kind") == "transition"]
    if trans:
        L += [f"比的是{BL.TRANSITION}的 {len(trans)} 张：" + "、".join(f"{r['bench']}·{r['book']}" for r in trans), ""]
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


def _write_judged(path: Path, rows: list[dict]) -> None:
    """逐单判定写成 JSON（自动化编排读：判新回归、下一轮认「同前已知」）。"""
    from . import autoguard as AG
    keep = ("id", "bench", "book", "status", "cls", "bad", "why", "reason", "pv", "skip", "drift", "joblayer", "src", "no_against")
    out = []
    for r in rows:
        x = {k: r.get(k) for k in keep}
        x["rcls"] = AG.reason_class(r)
        c = r.get("cmp") or {}
        x["base"] = {"run_id": (c.get("baseline") or {}).get("run_id"), "cv": (c.get("baseline") or {}).get("cv"),
                     "kind": (c.get("baseline") or {}).get("kind"), "delta": c.get("delta"),
                     "gold_changed": c.get("gold_changed")} if c else None
        out.append(x)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def cmd_guard(a) -> None:
    """发版护栏：每个有护栏的 bench × 有金标的书；heavy 的要 --heavy。有金标却没跑成（skipped／no_gold）按不过算。
    `--job`：每个 bench×书 拆成一张任务库单，各执行机并行跑；`--collect 清单` 收结果判过不过（`--wait` 等跑完）。"""
    if getattr(a, "collect", None):
        sys.exit(collect_guard(a))
    plan, bad = _guard_plan(a)
    if getattr(a, "job", False):
        if bad:
            sys.exit(1)
        return submit_guard(a, plan)
    a.drop_work = True                                    # 一书一份中间文件不留，免得串行跑完各书塞满小盘
    bl = _Baselines(a)
    for spec, book, gold in plan:
        r, out = run_one(spec, book, a, against=None)
        _print(r, out)
        _maybe_publish(a, r, out)
        d = r.to_json() if hasattr(r, "to_json") else {"status": r.status, "guards": r.guards}
        j = _judge(d, gold, bl)
        print(f"    【{j['cls']}】{_base_note(j['cmp'])}")
        for w in j["why"]:
            if not w.startswith(("regressed", "failed")):
                print(f"    ✗ {w}——发版护栏按不过算")
        bad |= j["bad"]
    if a.legacy:
        bad |= legacy.guard(a)
    sys.exit(1 if bad else 0)


def _guard_manifest_dir(a) -> Path:
    return _results_root(a) / "guard-jobs"


def submit_guard(a, plan) -> None:
    """按 bench×书 交单（同一 cv、同一 manager 下限），写清单 `bench-results/guard-jobs/<时间>.json` 给 --collect 用。"""
    if a.legacy:
        sys.exit("--job 不收 --legacy：老框架护栏在本机另跑 `guji bench guard --legacy`")
    if not plan:
        print("没有要跑的护栏（没有登记了护栏又有金标的 bench×书）")
        return
    a.bench = []
    stamp = time.strftime("%Y%m%d-%H%M%S")
    a.why = a.why or f"bench guard {stamp}"
    if not getattr(a, "dataset_ref", None):
        # rc 期间冻结金标（CV0 12-01，规范三·附第 5 条）：每张单钉交单这一刻的测试集仓提交，
        # rc 期间合进 dataset 的金标只进下一版；要别的版本用 --dataset-ref
        try:
            a.dataset_ref = R.dataset_head()
        except R.Missing as e:
            sys.exit(f"✗ guard --job 要把测试集仓版本钉进单：{e}；网络不通时用 --dataset-ref <提交> 指定")
        print(f"金标钉测试集仓 {a.dataset_ref[:12]}（交单时 HEAD；--dataset-ref 可改）")
    saved, rows = a.books, []
    for spec, book, gold in plan:
        a.bench, a.books = [spec.id], [book]
        rows.append({"bench": spec.id, "book": book, "gold": gold, "raw": job_specs(a)[0]})
    a.books = saved
    if a.dry_run:
        for x in rows:
            print(f"{x['bench']} · {x['book']}{'（有金标）' if x['gold'] else ''}")
        print(f"共 {len(rows)} 张（只看，没交）")
        return
    ids = _submit_raw(a, [x["raw"] for x in rows])
    man = {"stamp": stamp, "why": a.why, "cv": rows[0]["raw"]["cv"], "dataset": a.dataset_ref,
           "jobs": [{"id": i, "bench": x["bench"], "book": x["book"], "gold": x["gold"]} for i, x in zip(ids, rows)]}
    d = _guard_manifest_dir(a)
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{stamp}.json"
    f.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"已交 {len(ids)} 张 bench 单（{'、'.join(f'#{i}' for i in ids)}）；清单 {f}")
    print(f"收结果：guji bench guard --collect {f} --wait")
    if a.wait:
        a.collect = str(f)
        sys.exit(collect_guard(a))


def _submit_raw(a, raws: list[dict]) -> list[int]:
    """交单，返回各单号（同配置已有的指向原单号）。"""
    from .._cv import jobs_spec as SP
    from .._cv import jobs_store as S
    from ..jobs.cli import _actor
    from .. import __version__ as mver
    db, ids = None, []
    for raw in raws:
        raw["manager_min"] = getattr(a, "manager_min", None) or mver
        try:
            spec = SP.normalize(raw)
        except SP.SpecError as e:
            sys.exit(f"✗ {e}")
        db = db or S.DB()
        row = db(S.submit, spec, SP.spec_hash(spec), by=_actor(strict=True), why=spec.get("why"), priority=a.priority, again=a.again)
        if row["status"] == "duplicate":
            print(f"= #{row['id']} 与 #{row['duplicate_of']}（{row['dup_status']}）同一配置，不另跑，用原单结果")
            ids.append(int(row["duplicate_of"]))
        else:
            print(f"已排队 #{row['id']}：{SP.summary(spec)}")
            ids.append(int(row["id"]))
    return ids


def _gold_change_map(db, S, man: dict, old_path) -> dict[int, dict]:
    """`--gold-change-old <旧臂清单>`：金标变更重基线时，每张新臂单 → 旧 cv 臂同 bench＋书那张单在同一金标下的样本数。
    旧臂清单与本清单的金标（arms.*.gold）不一致、旧臂单不是 ok／没有 n，都不给（该单仍按不可比拒升）。"""
    if not old_path:
        return {}
    from . import baseline as BL
    old = json.loads(Path(old_path).read_text(encoding="utf-8"))
    golds = {str(v.get("gold")) for v in (man.get("arms") or {}).values()} | {str(v.get("gold")) for v in (old.get("arms") or {}).values()}
    if len(golds) != 1 or "None" in golds:
        sys.exit(f"--gold-change-old：新旧两个清单的金标不一致或没记金标：{sorted(golds)}")
    oldmap = {(x["bench"], x["book"]): int(x["id"]) for x in old["jobs"]}
    out: dict[int, dict] = {}
    for x in man["jobs"]:
        oid = oldmap.get((x["bench"], x["book"]))
        if oid is None:
            continue
        _st, od, _jid = _job_result(db, S, oid)
        if od is not None and BL.effective_status(od) == "ok" and isinstance(od.get("n"), int):
            out[int(x["id"])] = {"n_old_arm": od["n"], "old_job": oid}
    return out


def _job_result(db, S, jid: int) -> tuple[str, dict | None, int]:
    """单的（状态, result.json, 实际单号）；duplicate 顺着指向走。"""
    for _ in range(10):
        j = db(S.get, jid)
        if j is None:
            return "missing", None, jid
        if j["status"] == "duplicate" and j.get("duplicate_of"):
            jid = int(j["duplicate_of"])
            continue
        break
    d = None
    for r in db(S.results, jid, "output"):
        if str(r.get("name") or "").startswith("bench "):
            data = r.get("data") or {}
            if isinstance(data, str):
                data = json.loads(data)
            d = data.get("result") or d
    return j["status"], d, jid


def _job_params(db, S, jid: int) -> dict:
    """单子 spec 里的 params（{步: {键: 值}}）；查不到回空字典。"""
    j = db(S.get, int(jid)) or {}
    sp = j.get("spec") or {}
    if isinstance(sp, str):
        sp = json.loads(sp)
    return sp.get("params") or {}


def no_against(d: dict | None) -> bool:
    """主指标登记了方向（cv primary.dir＝min/max，主指标退步护栏 primary_drop 要靠它判）、结果却没带 --against 对照：
    primary_drop／flip_worse 没判，总表标「未对照」，不当作过（CV2 12-20）。护栏单目前不带 --against，所以这类单都会标。"""
    pv = (d or {}).get("primary") or {}
    ag = (d or {}).get("against")
    return bool(pv.get("name")) and pv.get("dir") in ("min", "max") and (not ag or (isinstance(ag, dict) and not ag))


def collect_guard(a, poll: int = 60) -> int:
    """读 --collect 清单，逐单取结果按护栏口径判；退出码 0 过、1 不过、2 还有没跑完的（没给 --wait）。"""
    from . import baseline as BL
    from .._cv import jobs_spec as SP
    from .._cv import jobs_store as S
    man = json.loads(Path(a.collect).expanduser().read_text(encoding="utf-8"))
    db = S.DB()
    t0 = time.time()
    while True:
        rows = [(x, *_job_result(db, S, int(x["id"]))) for x in man["jobs"]]
        pending = [x for x, st, _, _ in rows if st in SP.ACTIVE]
        if not pending or not a.wait or (a.timeout_wait and time.time() - t0 > a.timeout_wait):
            break
        ids = "、".join("#" + str(x["id"]) for x in pending[:10])
        print(f"  还有 {len(pending)}/{len(rows)} 张没跑完（{ids}）；{poll}s 后再看", flush=True)
        time.sleep(poll)
    bad = pend = 0
    bl, table = _Baselines(a), []
    pnote = None
    for x, st, d, jid in rows:
        head = f"#{jid} {x['bench']} · {x['book']}"
        if st in SP.ACTIVE:
            print(f"… {head}：{st}，还没跑完")
            pend += 1
            continue
        j = _judge(d, x["gold"], bl, job_status=st)
        if j.get("drift"):
            if pnote is None:
                pnote = _pack_note_fn() or False
            j["joblayer"] = joblayer_cause(d, pnote or None, lambda n: _job_params(db, S, n))
        if d is None:
            print(f"✗ {head}：单 {st}，没有 bench 结果——发版护栏按不过算（guji job show {jid}）")
            pvs = "—"
        else:
            pv = d.get("primary") or {}
            pvs = f"{pv.get('name')}={pv.get('value')}  n={d.get('n')}"
            vols = BL.by_vol(d)
            if vols:
                pvs += "  按册 " + "，".join(f"{v}:{m.get(pv.get('name'))}" for v, m in sorted(vols.items()))
            sk = skip_note(d)
            if sk:
                pvs += f"  {sk}"
            if j.get("joblayer"):
                pvs += f"  【{JOBLAYER_CLS}：{j['joblayer']}】"
            elif j.get("drift"):
                pvs += f"  【{DRIFT_CLS}：{j['drift']}】"
            mark = "✗" if j["bad"] else ("△" if j["why"] or j["cls"] != "ok" else STATUS_MARK.get(d.get("status"), "?"))
            print(f"{mark} {head}：{d.get('status')}【{j['cls']}】  {pvs}" + (f"——{'；'.join(j['why'])}" if j["why"] else "")
                  + _base_note(j["cmp"]))
        bad += j["bad"]
        table.append({"id": f"#{jid}", "bench": x["bench"], "book": x["book"], "pv": pvs, "skip": skip_note(d),
                      "src": upstream_src(d), "status": (d or {}).get("status") or st,
                      "no_against": no_against(d), **j})
    print(f"共 {len(rows)} 张：不过 {bad}、没跑完 {pend}、过 {len(rows) - bad - pend}")
    if not pend and table:
        f = Path(a.collect).expanduser()
        out = f.with_name(f.stem + "-总表初稿.md")
        _write_table(out, table, f"cv {man.get('cv')} 发版护栏总表（初稿，{man.get('stamp')}）")
        print(f"总表初稿：{out}")
        _write_judged(f.with_name(f.stem + "-判定.json"), table)
    return 1 if bad else (2 if pend else 0)


def cmd_show(a) -> None:
    if a.central:
        from . import publish as P
        for x in P.history(a.bench, a.book, all_status=a.all_status):
            print(f"  {x['ran_at']}  {x['status']:9s} {x['primary_name']}={x['primary_value']}  n={x['n']}  "
                  f"cv={x['cv']}{'  [基线]' if x['baseline'] else ''}"
                  f"{'  【' + x['comparable'] + '】' if x.get('comparable') in ('不可比', '无基线') else ''}  {x['by'] or ''}")
        return
    root = _results_root(a) / a.bench / a.book
    runs = sorted(p for p in root.glob("*") if (p / "result.json").exists()) if root.exists() else []
    if not runs:
        sys.exit(f"没有 {a.bench} · {a.book} 的结果（{root}）")
    if a.history:
        for p in runs:
            d = json.loads((p / "result.json").read_text(encoding="utf-8"))
            print(f"  {p.name}  {d['status']:9s} {d['primary']['name']}={d['primary']['value']}  n={d['n']}  "
                  f"cv={d['env'].get('cv')}")
        return
    print((runs[-1] / "report.md").read_text(encoding="utf-8"))


def cmd_merge(a) -> None:
    """页段分开跑的 bench 单（如 cut-2d `--arg pages=…`）合成一条整册结果：取各段单的 result 与逐条明细，
    调 cv 的 `cut.merge_results`；`--publish` 写进 bench_runs（`--baseline` 另要正式版 cv）。要求各段 cv 带合并入口（cv 5884d81b 起）。"""
    from ..jobs import items as bench_items
    from .._cv import jobs_store as JS
    try:
        from .._cv import cut_merge_results as merge_results
    except (ImportError, AttributeError):
        sys.exit("✗ 本机 cv 没有 cut.merge_results（v0.11.41 起才有）：换新 cv 再合")
    db = JS.DB()
    root = Path(a.out or "bench-results") / "merge" / time.strftime("%Y%m%dT%H%M%S")
    dirs = []
    for sid in a.bench:
        jid = int(sid)
        j = db(JS.detail, jid)
        if not j:
            sys.exit(f"✗ 没有 #{jid}")
        if j["status"] != "succeeded":
            sys.exit(f"✗ #{jid} 状态 {j['status']}，要都成功才能合")
        res = next((r for r in j["results"] if str(r.get("name") or "").startswith("bench ")), None)
        data = (res or {}).get("data") or {}
        if isinstance(data, str):
            data = json.loads(data)
        if not data.get("result"):
            sys.exit(f"✗ #{jid} 没有 bench 结果")
        txt, full = bench_items.unpack(data)
        if not full:
            sys.exit(f"✗ #{jid} 的逐条明细不全（只存了开头），没法合")
        d = root / f"job{jid}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "result.json").write_text(json.dumps(data["result"], ensure_ascii=False, indent=1), encoding="utf-8")
        (d / "items.jsonl").write_text(txt, encoding="utf-8")
        dirs.append(d)
    out = root / "merged"
    merge_results(dirs, out)
    d = json.loads((out / "result.json").read_text(encoding="utf-8"))
    first = json.loads((dirs[0] / "result.json").read_text(encoding="utf-8")).get("env") or {}
    env = d.setdefault("env", {})
    for k in ("cv", "cv_git", "manager", "dataset", "central", "gold_tree", "params"):    # cv 的合并只留来源与评分版本，版本信息取首段
        if env.get(k) is None and first.get(k) is not None:
            env[k] = first[k]
    env["merged_from"] = [f"job{x}" for x in a.bench]
    (out / "result.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"合并 {len(dirs)} 段 → {out}：{d['bench']} {d['book']} status={d['status']} "
          f"{d['primary']['name']}={d['primary']['value']} n={d.get('n')}")
    if a.publish:
        from . import publish as P
        note = (a.note or "") + f" [合并自任务单 {','.join(str(x) for x in a.bench)}]"
        rid = P.publish(out, baseline=bool(a.baseline), note=note.strip())
        print(f"已发布 {rid}" + ("（基线）" if a.baseline else ""))


def cmd_void(a) -> None:
    """作废中心库 bench_runs 里的结果（不删行，status 改 void、去基线）。"""
    from . import publish as P
    n = P.void(a.bench, a.note or "")
    print(f"作废 {n} 行（共点了 {len(a.bench)} 个 run_id）")
    if n < len(a.bench):
        sys.exit(1)


def _cv_repo(a) -> Path:
    if getattr(a, "cv_repo", None):
        return Path(a.cv_repo).expanduser()
    import importlib.util
    return Path(importlib.util.find_spec("open_guji_cv").origin).resolve().parents[1]


def _tree(repo: Path, ref: str, fetch: list[str]) -> str | None:
    """`ref` 的 tree sha；本地没有先浅取 `fetch`（tag 或提交）。"""
    import subprocess as sp

    def rp():
        o = sp.run(["git", "rev-parse", f"{ref}^{{tree}}"], cwd=repo, capture_output=True, text=True)
        return o.stdout.strip() if o.returncode == 0 else None
    t = rp()
    if t is None:
        sp.run(["git", "fetch", "-q", "--depth", "1", "origin", *fetch], cwd=repo, capture_output=True, text=True, timeout=300)
        t = rp()
    return t


def cmd_baseline(a) -> None:
    """`guji bench baseline <bench> --book <书> [--for vX.Y.Z]`：列基线、指出护栏会取哪条；
    `guji bench baseline --promote vX.Y.Z --from <guard 清单>`：发版后把同树 rc 护栏单的 ok 结果升为该版基线。"""
    from . import baseline as BL
    if a.promote:
        return _promote(a)
    if not a.bench or not a.books:
        sys.exit("guji bench baseline <bench> --book <书> [--for vX.Y.Z]；或 --promote vX.Y.Z --from <guard 清单>")
    bad = 0
    for name in a.bench:
        for book in a.books:
            rows = BL.rows(name, book)
            got = BL.pick(rows, a.for_ver)
            print(f"{name} · {book}（护栏{'跑 ' + a.for_ver + ' 时' if a.for_ver else ''}取："
                  f"{(got['run_id'] + ('' if got['kind'] == 'formal' else '，' + BL.TRANSITION)) if got else '无基线'}）")
            for r in rows:
                mark = "→" if got and r["run_id"] == got["run_id"] else " "
                gt = "gold_tree" if r.get("gold_tree") else "无 gold_tree"
                print(f"  {mark} cv={r['cv']}  {r['primary_name']}={r['primary_value']}  n={r['n']}  {r['ran_at']}  "
                      f"{r['run_id']}  dataset={str(r['dataset'] or '')[:12]}（{gt}）")
            bad |= got is None
    sys.exit(1 if bad else 0)


def _promote(a) -> None:
    from . import baseline as BL
    from . import publish as P
    from .._cv import jobs_store as S
    ver = a.promote.lstrip("v")
    if not BL.is_formal(ver):
        sys.exit(f"--promote 要正式版号 vX.Y.Z，不是 {a.promote}")
    if not a.from_manifest:
        sys.exit("--promote 要 --from <guard 清单>（bench-results/guard-jobs/<时间>.json）")
    man = json.loads(Path(a.from_manifest).expanduser().read_text(encoding="utf-8"))
    repo = _cv_repo(a)
    tag_tree = _tree(repo, f"v{ver}", ["tag", f"v{ver}"])
    if not tag_tree:
        sys.exit(f"cv 仓 {repo} 取不到 tag v{ver}（还没发？或用 --cv-repo 指 cv 检出）")
    auto = bool(getattr(a, "auto", False))
    only = {int(str(i).lstrip("#")) for i in (getattr(a, "only_jobs", None) or [])}
    no_promote = _no_promote_list(getattr(a, "hold_list", None)) if auto else {}
    db, trees, n_ok, skipped, held, done, todo = S.DB(), {}, 0, [], [], [], []
    bl = _Baselines(a) if auto else None
    acc = bool(getattr(a, "accept_regressed", False))
    if acc and (auto or not only):
        sys.exit("--accept-regressed 只配 --only-jobs 点名的单（用户点卡认可变差的那几张），不配 --auto")
    for x in man["jobs"]:
        st, d, jid = _job_result(db, S, int(x["id"]))
        if only and jid not in only and int(x["id"]) not in only:
            continue
        head = f"#{jid} {x['bench']} · {x['book']}"
        est = BL.effective_status(d)
        if d is not None and est == "regressed" and acc:
            print(f"⚠ {head}：regressed，按 --accept-regressed 照升（用户认可变差）")
        elif d is None or est != "ok":
            skipped.append(f"{head}：{est or st}，不升")
            continue
        bad = BL.untrusted_reason(d)
        if bad:
            # 可信门兜底（CV0 12-02）：cv trust_check 已把不可信判 failed；老单／别处改过状态的也不放过，--accept-regressed 不豁免；
            # uid_gap_pages>0 不论带没带 strict_uid 都拒升（CV0 12-03）
            skipped.append(f"{head}：不可信（{bad}），不升")
            continue
        e = d.get("env") or {}
        if e.get("dataset_loose"):
            skipped.append(f"{head}：金标不是测试集仓冻结版，不升")
            continue
        if skipped_pages(d):
            # 冻结包缺页的结果少测了页，升成基线会把缺页当常态（CV2 12-01：朱楓林集缓存旧包跳过 7 页）
            if not getattr(a, "allow_skipped", False):
                skipped.append(f"{head}：⚠ {skip_note(d)}，不升（确认少测这些页也可当基线再加 --allow-skipped）")
                continue
            print(f"⚠ {head}：{skip_note(d)}，按 --allow-skipped 照升")
        g = str(e.get("cv_git") or "").replace("+dirty", "")
        if g not in trees:
            trees[g] = _tree(repo, g, [g]) if g and "dirty" not in str(e.get("cv_git")) else None
        if trees[g] != tag_tree:
            skipped.append(f"{head}：cv {g[:12] or '?'} 的树{'取不到' if trees[g] is None else '与 tag 不同'}，不升")
            continue
        if auto:
            why = _auto_hold(d, x, bl, no_promote)
            if why:
                held.append({"id": jid, "bench": x["bench"], "book": x["book"], "why": why,
                             "pv": (d.get("primary") or {}).get("value"), "pname": (d.get("primary") or {}).get("name")})
                print(f"△ {head}：{why}——留给用户点卡")
                continue
        if a.dry_run:
            print(f"会升 {head}（cv {e.get('cv')}）")
            n_ok += 1
            continue
        todo.append((d, jid, x))
        n_ok += 1
    if todo and not a.dry_run:
        # 分批写、单批失败只重试该批、全部写完才落完成标记（CV0 12-01：D1 overloaded 两次让整批回滚）
        got = P.promote_many([(d, jid) for d, jid, _ in todo], ver, tag_tree=tag_tree,
                             batch=getattr(a, "promote_batch", None), accept_regressed=acc,
                             gold_change=_gold_change_map(db, S, man, getattr(a, "gold_change_old", None)))
        by = {jid: x for _, jid, x in todo}
        by_d = {jid: d for d, jid, _ in todo}
        for jid, rid, how in got:
            x = by[jid]
            print(f"✓ #{jid} {x['bench']} · {x['book']} → v{ver} 基线（{how} {rid}）")
            pv = by_d[jid].get("primary") or {}
            done.append({"id": jid, "bench": x["bench"], "book": x["book"], "run_id": rid,
                         "primary": {"name": pv.get("name"), "value": pv.get("value"), "dir": pv.get("dir")}})
    for w in skipped:
        print(f"- {w}")
    print(f"{'（只看）' if a.dry_run else ''}升 {n_ok} 张、不升 {len(skipped)} 张"
          + (f"、留卡 {len(held)} 张" if auto else "") + f"；tag v{ver} 树 {tag_tree[:12]}")
    if getattr(a, "promote_out", None):
        Path(a.promote_out).expanduser().write_text(json.dumps(
            {"version": ver, "tag_tree": tag_tree, "dry_run": bool(a.dry_run), "promoted": done, "held": held,
             "skipped": skipped}, ensure_ascii=False, indent=1), encoding="utf-8")


def _no_promote_list(path) -> dict[tuple[str, str], str]:
    """已知不升清单（CV0 12-01）：JSON 列表，每项 {bench, book[, why]}；返回 {(bench, book): why}。"""
    if not path:
        return {}
    rows = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    return {(r["bench"], r["book"]): str(r.get("why") or "") for r in rows if r.get("bench") and r.get("book")}


def _auto_hold(d: dict, x: dict, bl: "_Baselines", no_promote: set) -> str | None:
    """`--auto`：这张 ok 结果为什么要留给用户点卡（见 autoguard.hold_reason）；None＝自动升。"""
    from . import autoguard as AG
    from . import baseline as BL
    if (x["bench"], x["book"]) in no_promote:
        w = no_promote[(x["bench"], x["book"])] if isinstance(no_promote, dict) else ""
        return "在已知不升清单里" + (f"（{w}）" if w else "")
    try:
        if bl.conn is None:
            from ..datastore import d1conn
            bl.conn = d1conn.connect()
        base = BL.find(d.get("bench"), d.get("book"), (d.get("env") or {}).get("cv"), conn=bl.conn)
    except (Exception, SystemExit) as e:                  # noqa: BLE001
        return f"取不到基线（{type(e).__name__}）"
    cmp = BL.compare(d, base, None if (base or {}).get("gold_tree") else bl._ds()) if base else None
    return AG.hold_reason(d, base, cmp, frozen_drift(d))


def cmd_release_sample(a) -> None:
    from . import release_sample
    release_sample.cmd(a)


def cmd_bench(a) -> None:
    {"merge": cmd_merge, "release-sample": cmd_release_sample, "baseline": cmd_baseline, "void": cmd_void, "list": cmd_list, "fetch": cmd_fetch, "run": cmd_run, "ab": cmd_ab, "guard": cmd_guard, "show": cmd_show, "rebaseline": cmd_rebaseline}[a.action](a)


def add_parser(sub) -> None:
    p = sub.add_parser("bench", help="benchmark 统一入口：list | fetch | run | ab | guard | show | baseline | void | rebaseline | release-sample count|sample|summary（形近字放行抽样查准率）")
    p.add_argument("action", choices=["list", "fetch", "run", "ab", "guard", "show", "baseline", "void", "rebaseline", "release-sample", "merge"])
    p.add_argument("bench", nargs="*", help="bench id 或 @套名（list、guard 不用）；void：要作废的 run_id；merge：各段任务单号")
    p.add_argument("--book", dest="books", action="append", default=None, help="书 id（工作区 id），可多给")
    p.add_argument("--vol", action="append", default=None, help="只跑这几册（逗号分隔或多给）")
    p.add_argument("--params", default=None, help="运行覆盖 JSON（ab：B 组参数）")
    p.add_argument("--arg", action="append", default=None, metavar="k=v", help="bench 自己的参数，如 set=large")
    p.add_argument("--against", default=None, help="对照的上次结果目录（出好转／变坏清单）")
    p.add_argument("--label", default=None, help="产物包标签（缺省各册 main 指针）")
    p.add_argument("--ws", default=None, help="用本机现成的书仓／工作区，不克隆（不改它）")
    p.add_argument("--dataset", default=None, help="测试集仓（缺省 GUJI_DATASET_DIR 或 cv 旁边的 open-guji-dataset）")
    p.add_argument("--dataset-ref", default=None, help="钉测试集仓版本（提交／分支）；自动取的缓存检出到那一版")
    p.add_argument("--cache", default=None, help="资源缓存根（缺省 $GUJI_DATA_HOME/bench-cache）")
    p.add_argument("--out", default=None, help="结果根（缺省 ./bench-results）")
    p.add_argument("--offline", action="store_true", help="不拉中心库、不更新书仓，只用缓存")
    p.add_argument("--step", default=None, help="list：只列量这个 Step 的")
    p.add_argument("--heavy", action="store_true", help="guard：连 heavy 级一起跑")
    p.add_argument("--legacy", action="store_true", help="guard：连老框架 guards/*.yaml 一起验（P2 前发版要带）")
    p.add_argument("--history", action="store_true", help="show：列历次（本机结果目录）")
    p.add_argument("--central", action="store_true", help="show：列中心库 bench_runs 里的历次（缺省只列 ok／regressed）")
    p.add_argument("--all-status", action="store_true", help="show --central：连 skipped／no_gold 一起列")
    p.add_argument("--publish", action="store_true", help="run／ab／guard：结果写进中心库 bench_runs（不带就只在本机）")
    p.add_argument("--baseline", action="store_true",
                   help="配 --publish：标为基线（只收正式版 cv，同 bench＋书的旧基线不清；护栏取比 rc 低的最新正式版）")
    p.add_argument("--for", dest="for_ver", default=None, metavar="vX.Y.Z",
                   help="baseline：护栏跑这一版（rc）时会取哪条基线（缺省＝最新正式版）")
    p.add_argument("--promote", default=None, metavar="vX.Y.Z",
                   help="baseline：发版后把 --from 清单里与 tag 同树的 rc 护栏单 ok 结果升为该版基线")
    p.add_argument("--from", dest="from_manifest", default=None, metavar="清单", help="baseline --promote：guard 清单")
    p.add_argument("--allow-skipped", action="store_true",
                   help="--baseline／baseline --promote：结果有跳过页（metrics.skipped_pages>0）也照标基线（缺省不标）")
    p.add_argument("--auto", action="store_true",
                   help="baseline --promote：只自动升持平或变好的（autoguard 条件），其余列「留卡」不升")
    p.add_argument("--accept-regressed", action="store_true",
                   help="baseline --promote --only-jobs：点名的 regressed 单也升（用户点卡认可变差后用；错格另登 known）")
    p.add_argument("--gold-change-old", default=None, metavar="旧臂清单",
                   help="baseline --promote：金标变更的重基线——给旧 cv 臂的清单；只在「不可比」仅因 n 不同、本次金标与基线不同、"
                        "新旧两臂同金标样本数一致时才放行，note 记样本数前后各多少（CV2 12-25）")
    p.add_argument("--only-jobs", nargs="+", default=None, metavar="单号", help="baseline --promote：只升清单里这几张单")
    p.add_argument("--hold-list", default=None, metavar="JSON", help="baseline --promote --auto：已知不升清单")
    p.add_argument("--promote-batch", type=int, default=None, metavar="N",
                   help="baseline --promote：每批写几张（缺省 GUJI_PROMOTE_BATCH 或 40）")
    p.add_argument("--promote-out", default=None, metavar="JSON", help="baseline --promote：升／留卡／不升写成 JSON")
    p.add_argument("--cv-repo", default=None, help="baseline --promote：核树用的 cv 检出（缺省本机装的 cv）")
    p.add_argument("--note", default=None, help="配 --publish：一句说明；void：作废原因（必填）")
    p.add_argument("--timeout", type=int, default=900, help="老评测器超时秒数")
    p.add_argument("--job", action="store_true", help="run／guard：不在本机跑（guard 每个 bench×书一张单、各执行机并行），交任务库由执行机跑（kind=bench，结果写回任务库，"
                   "`guji job show <号>` 看）；heavy 级建议这样")
    p.add_argument("--allow-whole", action="store_true", help="--job：脉经、后汉书的 cut- 系 bench 默认拒整册（多台执行机整机重启），确要整册才加")
    p.add_argument("--cv", default=None, help="--job：执行机用哪版 cv（tag／分支／提交；缺省本机 cv 的提交）")
    p.add_argument("--why", default=None, help="--job：交单说明")
    p.add_argument("--manager-min", default=None,
                   help="--job：执行方 manager 版本下限，缺省＝本机 manager 版本（取资源层常改，旧执行方领了白跑，#18365）")
    p.add_argument("--priority", type=int, default=100, help="--job：优先级（小的先跑）")
    p.add_argument("--control-ref", default=None, help="rebaseline：再交一臂旧金标对照（40 位提交号），分清金标变与 cv 变")
    p.add_argument("--again", action="store_true", help="--job：同配置已跑过也再交一张")
    p.add_argument("--dry-run", action="store_true", help="--job：只打印要交的单，不交")
    p.add_argument("--collect", default=None, metavar="清单",
                   help="guard：收 `guard --job` 交的那批单（清单 bench-results/guard-jobs/<时间>.json），按护栏口径判过不过")
    p.add_argument("--wait", action="store_true", help="guard --job／--collect：等这批单都跑完再判（每分钟看一次）")
    p.add_argument("--wait-timeout", dest="timeout_wait", type=int, default=0, help="配 --wait：最多等几秒，0 不限")
    p.add_argument("--cv-root", default=None, help="release-sample：open-guji-cv 检出（读 config/near_groups）")
    p.add_argument("--seed", default="20261207", help="release-sample：抽样种子（同框同种子逐位相同）")
    p.add_argument("--n", type=int, default=80, help="release-sample sample：每批总格数")
    p.add_argument("--ledger", default=None, help="release-sample sample：已抽过的格清单（sample.tsv 追加）")
    p.add_argument("--audit", default=None, help="release-sample summary：人判结果 TSV（stratum、verdict ok|wrong_char|wrong_form|unclear、level）")
    p.add_argument("--codepoints", action="append", default=None, metavar="codepoints.yaml",
                   help="release-sample summary：书的码位表（可多给，后盖前）；wrong_form 的字对（刻形→放行字）命中＝form_folded（暂归一，不算错）")
    p.add_argument("--target", type=int, default=300, help="release-sample：每层累计格数门槛（0 错证 ≤3/n）")
    p.add_argument("--drop-work", action="store_true",
                   help="run：ok／no_gold／skipped 的这次中间文件（bench-cache/work/…）跑完就删（任务库单、guard 缺省带）")


def _fix(a):
    if a.action in ("baseline", "release-sample"):
        return a
    if a.action == "merge":
        if len(a.bench or []) < 2:
            sys.exit("guji bench merge <单号> <单号>… [--out 目录] [--publish [--baseline]]：至少两段")
        return a
    if a.action == "void":
        if not a.bench or not a.note:
            sys.exit("guji bench void <run_id>… --note 原因")
        return a
    if a.action in ("fetch", "show", "ab") and len(a.bench) != 1:
        sys.exit(f"guji bench {a.action} 要且只要一个 bench")
    if a.action in ("fetch", "show", "ab", "run") and not a.books and not (a.action == "run" and all(legacy.is_legacy(b) for b in a.bench)):
        sys.exit(f"guji bench {a.action} 要 --book")
    if a.action in ("fetch", "show", "ab"):
        a.bench = a.bench[0]
        a.book = a.books[0]
    return a


def main(a) -> None:
    cmd_bench(_fix(a))


COMMANDS = {"bench": (add_parser, main)}
