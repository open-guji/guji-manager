"""guji-manager 给 pipeline 的 `guji` 命令登记的钩子（拆分 P4，2026-11-04；cv `open_guji_cv/core/hooks.py`）。

入口点 `guji.hooks` → `register(hooks)`。原先夹在 cv `cli_v2` 里的 manager 行为都在这里：

- route：`guji <步> <命令> …` 去掉步骤前缀（`steps.route`，2026-11-22；cv 没有这个时点的旧版靠分组子命令兜底，`pipeline` 前缀除外）。
- startup：注册去 R2 取派生缓存的取件器；跑批耗时推任务库；`step`／`pipeline` 装步内分段计时。
- prepare：开跑前把册钉的字形库快照、模型、语料备好，跑 Step5-b 时预建生僻字模板索引（`ops/prep.py`）。
- finished：整册跑完没有失败页就自动存包、放行格回库（`ops/lib_backfill.py`，书级开关）、库文一致核对（`ops/lib_text_check.py`）、
  启用了 u 的册切分入字格身份账（`uid.advance`）；提醒本机没存包的产物。产物目录不是工作区 products 的试跑（code_equiv 等，
  `_scratch_run`）只做提醒，存包、回库、入账都跳过。
- status：收尾闸、裁放不一致、看图待审、语料号过旧（钉的语料清单与所钉 cv 仓内语料文件不符）、没存包的产物五个报告项。
"""
from __future__ import annotations

import os
import sys

from .ops import prep


def register(hooks) -> None:
    from . import dbconfig
    dbconfig.apply_env()     # databases.toml 的中心库地址给 cv 的 datastore 客户端（它只认 GUJI_DATA_URL）
    from .steps import route
    if "route" in getattr(hooks, "POINTS", ()):
        hooks.add("route", route)
    hooks.add("startup", startup)
    hooks.add("prepare", prepare)
    hooks.add("finished", finished)
    hooks.add("status", status)


def startup(command: str | None) -> None:
    try:        # 排除失效名单现算入口：多步 pipeline 每步起子进程 `python -m open_guji_cv step …`，子进程不加载插件命令，provider 只在 commands 里注册就读不到名单（CV0 12-28 真重放①）
        from .cli_exclusion_lift import _provider
        from ._cv import register_exclusion_lift_provider
        register_exclusion_lift_provider(_provider)
    except Exception:  # noqa: BLE001  没装 cv 或 cv 没有这个入口：略过
        pass
    from .steps import STEPS
    if command in STEPS:     # `guji <步> <命令>`：里层再进一次 guji，钩子到那时按真命令跑（免得耗时记录登记两遍）
        return
    prep.install_derived_fetcher()
    try:                     # 跑批耗时记录写完就推美国机任务库（只在设了 JOBSDB_TOKEN 时）。见 cv doc/性能统计.md
        from .jobs import perf_push
        if perf_push.enabled():
            from ._cv import core_perf as perf
            perf.add_sink(perf_push.sink)
    except Exception:  # noqa: BLE001 —— 统计是附带的，装不上不影响命令
        pass
    if command in ("step", "pipeline"):   # 步内分段计时（不改 Step 源码、不动指纹，见 cli_perf.PERF_HOOKS）
        try:
            from .cli_perf import install_hooks
            install_hooks()
        except Exception:  # noqa: BLE001
            pass


def prepare(book, steps: list[str], jobs: int = 1) -> None:
    prep.ensure_glyph_pin(book)
    prep.ensure_model_pin(book)
    prep.ensure_corpus_files(book)
    from .ops import index_gate
    try:                      # 字体齐＋罕见字索引版本对上发布版；否则停单，不拿残缺字体现建索引（CV0 12-25）
        index_gate.check(steps)
    except index_gate.IndexGateError as e:
        print(f"✗ 出包前检查不过：{e}", file=sys.stderr)
        sys.exit(2)
    if "glyph_candidate" in steps or "glyph_candidate_late" in steps:      # 按需 3c（glyph_candidate_late）同样要全字表向量包
        prep.ensure_emb_pack()
    if "rare_candidates" in steps:
        prep.ensure_rare_index(book.id, jobs=max(1, jobs or 1))
        try:                  # 索引备好后核内容（条数、行向量对发布包），残缺的不往下跑
            index_gate.check_book(book.id)
        except index_gate.IndexGateError as e:
            print(f"✗ 出包前检查不过：{e}", file=sys.stderr)
            sys.exit(2)


def finished(args, eng, steps: list[str], ok: bool) -> None:
    scratch = _scratch_run(eng)
    if scratch:                # 临时产物目录（code_equiv、A/B 比对、试跑）：不存包、不回库、不入字格身份账，免得把试跑结果写进本机账／字形库
        print(f"  ⓘ {scratch}：不自动存包、不回库、不入字格身份账（要入账手跑 guji uid advance；确是正式产物设 GUJI_SCRATCH_RUN=0）",
              file=sys.stderr)
        prep.print_unpacked(eng.book.id, eng.store)
        return
    if ok:
        from ._cv import cli_steps
        from .cli_products import book_versions
        prep.auto_pack(args, eng, steps, lambda e: cli_steps(e, None, None), book_versions)
        from .ops import lib_backfill
        lib_backfill.auto_backfill(args, eng, steps)     # 存包之后：回库只改字形库，不动这一册的产物
        from .ops import lib_text_check
        lib_text_check.auto_check(args, eng, steps)      # 回库之后：库里每个刻例的字对这一册文本，缺省只报告
    _uid_advance(eng)          # 启用了 u 的册：切分变了的页入字格身份账（有失败页也入：切出来的格下游照样要用）
    prep.print_unpacked(eng.book.id, eng.store)


def _scratch_run(eng) -> str | None:
    """这次是不是往临时产物目录跑（返回一句原因；正式跑返回 None）。

    ``GUJI_SCRATCH_RUN=1`` 明说是试跑；``=0`` 明说是正式产物（产物目录常年指别处的机器用）。没设时看产物目录：
    本次引擎写的目录不是工作区缺省的 products（``GUJI_PRODUCTS_DIR`` 指到了别处，如 cv ``scripts/code_equiv.py``
    给每臂设的临时目录）就算试跑。12-01 CV0 在全唐文 001 上跑 code_equiv，临时产物被入进本机字格身份账 195 行。"""
    flag = os.environ.get("GUJI_SCRATCH_RUN", "").strip()
    if flag in ("1", "true", "yes"):
        return "GUJI_SCRATCH_RUN=1（试跑）"
    if flag in ("0", "false", "no"):
        return None
    if not os.environ.get("GUJI_PRODUCTS_DIR"):
        return None
    root = getattr(getattr(eng, "store", None), "root", None)
    if root is None:
        return None
    try:
        from ._cv import products_root
        saved = os.environ.pop("GUJI_PRODUCTS_DIR")
        try:
            canon = products_root()
        finally:
            os.environ["GUJI_PRODUCTS_DIR"] = saved
        from pathlib import Path
        if Path(root).resolve() == Path(canon).resolve():
            return None
    except Exception:  # noqa: BLE001 —— 算不出缺省目录（没工作区等）：按旧行为当正式跑
        return None
    return f"产物目录 {root} 不是工作区的 products（{canon}），按试跑处理"


def _uid_advance(eng) -> None:
    """该册有字格身份账（启用了 u）就把现行切分入账（`guji uid advance`，同一份切分不动）。没账的册不碰。
    执行机（任务库单里，有 ``GUJI_JOB_ID``）不入：包标 main 时由 ``uid/promote.py`` 入账并推中心库。入账失败只报不拦：之后 `cell_ref()` 查不到会报错，`guji uid verify --check-products` 也会列出来。"""
    if os.environ.get("GUJI_JOB_ID"):   # 执行机：跑出的包不推数据回中心库，本机账白入还会弄脏下张单的 db pull；改在标 main 时入（uid/promote.py）
        return
    if os.environ.get("GUJI_NO_UID_ADVANCE", "").strip() in ("1", "true", "yes"):
        print(f"  ⓘ GUJI_NO_UID_ADVANCE=1：不入字格身份账（{eng.book.id}）", file=sys.stderr)   # 本机试跑不推进账（反馈清单 A10）
        return
    try:
        from . import uid
        if not uid.enabled(eng.book.id):
            return
        r = uid.advance(eng.book.id, eng.store)
        if r["entered"]:
            print(f"字格身份账：{eng.book.id} 入账 {r['entered']} 页（u_max={r['u_max']}，{r['via']}）"
                  "；只是试跑不想入账就设 GUJI_NO_UID_ADVANCE=1", file=sys.stderr)
        if r.get("blank_pages"):
            bp = r["blank_pages"]
            print(f"⚠ 字格身份账：{eng.book.id} 有 {len(bp)} 页整页没字，没发号（{bp[:12]}）；真空白页不用管，"
                  "有字却没认出来的页（卷末短页被判 label、竖线跑偏）要报 GM2／CV2", file=sys.stderr)
        if r.get("stale_shrink"):
            pp = r["stale_shrink"]
            print(f"ⓘ 字格身份账：{eng.book.id} 有 {len(pp)} 页字块（cell_shrink）不是在现行切分上跑的，先不入账"
                  f"（如 {pp[:5]}）；重跑到 cell_shrink 后再 guji uid advance {eng.book.id}", file=sys.stderr)
    except (Exception, SystemExit) as e:  # noqa: BLE001 —— 找不到 book-text 等报错不挡管线
        print(f"⚠ 字格身份账入账失败（{eng.book.id}）：{e}；手跑 guji uid advance {eng.book.id}", file=sys.stderr)


def status(book: str, pages: list[int], store) -> list[tuple]:
    gaps, mism = _closure_gaps(book, pages, store)
    return [("closure_gaps", gaps, _print_closure_gaps),
            ("closure_mismatches", mism, _print_closure_mismatches),
            ("vision_pending", _vision_pending(book, pages, store), _print_vision_pending),
            ("corpus_repo_drift", _corpus_repo_drift(book), _print_corpus_repo_drift),
            (None, None, lambda _v: prep.print_unpacked(book, store))]


def _corpus_repo_drift(book: str) -> dict | None:
    """报告项：钉的语料号早于所钉 cv 的仓内语料文件（开跑会撞 CorpusDrift）。算不出来 → None。"""
    try:
        from .ops.corpus_repo_drift import for_status
        return for_status(book)
    except Exception as e:  # noqa: BLE001
        print(f"  （语料号与 cv 仓内文件没核成：{type(e).__name__}: {e}）", file=sys.stderr)
        return None


def _print_corpus_repo_drift(d: dict | None) -> None:
    from .ops.corpus_repo_drift import print_status
    print_status(d)


def _vision_pending(book: str, pages: list[int], store) -> list[dict] | None:
    """报告项（overview#428）：看图判错、人还没裁的格。不要求为 0；算不出来 → None。"""
    try:
        from .feedback.vision import vision_pending
        return vision_pending(book, pages, store)
    except Exception as e:  # noqa: BLE001
        print(f"  （看图待审没算出来：{type(e).__name__}: {e}）", file=sys.stderr)
        return None


def _print_vision_pending(rows: list[dict] | None) -> None:
    if not rows:
        return
    print(f"  看图判错待人审 {len(rows)} 格（报告项，不挡收尾；控制台 doubt=vision_flag 筛出来裁）：")
    for r in rows[:10]:
        print(f"      {r['id']:20s} 放行「{r['char'] or ''}」 看图「{r.get('vision') or '?'}」 {r.get('judge') or ''}")
    if len(rows) > 10:
        print(f"      …另 {len(rows) - 10} 格")


def _closure_gaps(book: str, pages: list[int], store) -> tuple[list[dict] | None, list[dict] | None]:
    """收尾不变量（overview#403 缺口 C，`verdict_view.closure_gaps`）与报告项（`closure_mismatches`）；
    算不出来 → None，不拖垮 status。"""
    from .review.verdict_view import closure_gaps, closure_mismatches
    out = []
    for name, fn in (("收尾闸", closure_gaps), ("裁放不一致", closure_mismatches)):
        try:
            out.append(fn(book, pages, store))
        except Exception as e:  # noqa: BLE001
            print(f"  （{name}没算出来：{type(e).__name__}: {e}）", file=sys.stderr)
            out.append(None)
    return out[0], out[1]


def _print_closure_mismatches(mism: list[dict] | None, show: int = 30) -> None:
    """报告项，不要求为 0：人裁的字 ≠ 现行放行的字，人扫一眼（己已巳族单列）。"""
    if mism is None:
        return
    main = [m for m in mism if m["kind"] == "main"]
    jys = [m for m in mism if m["kind"] == "jys"]
    canon = [m for m in mism if m["kind"] == "canon"]
    print(f"  报告 · 人裁字≠放行字 {len(main)} 格（不要求为 0，扫一眼：多为老裁决钉在移位格上被正确丢掉）"
          + (f"；己已巳族 {len(jys)} 格另列" if jys else "")
          + (f"；字形↔规范字等价 {len(canon)} 格另列" if canon else ""))
    for m in main[:show]:
        print(f"      {m['id']}  人裁 {m['shape']} → 放行 {m['char']}")
    if len(main) > show:
        print(f"      …另 {len(main) - show} 格（--json 看全部）")
    if jys:
        print("      己已巳：" + "  ".join(f"{m['id']} {m['shape']}→{m['char']}" for m in jys[:show])
              + (" …" if len(jys) > show else ""))


def _print_closure_gaps(gaps: list[dict] | None, show: int = 30) -> None:
    if gaps is None:
        return
    if not gaps:
        print("  收尾闸 ✓ 已定字却没出字 0 格")
        return
    print(f"  收尾闸 ✗ 已定字却没出字 {len(gaps)} 格（收尾前必须为 0；"
          "Step7 过期先重跑，仍在的去控制台审查页补确认——失效老裁决会带预勾出卡）")
    for g in gaps[:show]:
        print(f"      {g['id']}  {g['shape']}{'  [排除名单]' if g['excluded'] else ''}")
    if len(gaps) > show:
        print(f"      …另 {len(gaps) - show} 格（--json 看全部）")
