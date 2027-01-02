"""`guji` 命令按「文本化一部书」的步骤分组：`guji <步> <命令> …`（用户 2026-11-22 定）。

五个生产步 GM1–GM5（GM6 用户反馈没有单独的命令组，走 `guji feedback opinions`）。（第五步「排版输出」由 cv 原 Step9 移来：2026-11-22 定，11-23 代码整个搬进本包 `output/`）：

    start     第一步 新书启动    1a 元数据、1b 开仓、1c 原图与书影、1d 整理本与页钉位、1e 版式与参数、1f 先行册试跑与冷启动
    pipeline  第二步 自动化流程  2a 跑一轮、2b 切分验收修复、2c 少见字与生僻字、2d 形近字看图
    text      第三步 文意与知识  3a 文意判形近字、3b 标点、3c 专名、3d 验收出 v0.1 上网
    feedback  第四步 迭代    4a 待审压缩、4b 待审归零、4c 字形库自检、4d 参校本对照、4f 质量检查
    output    第五步 排版输出    5a 导出、5b 对勘报告

`guji start source pull …` 与 `guji source pull …` 完全等价：cv 解析参数之前经 `route` 钩子（`route()`）
核对「这条命令属于这一步」，去掉前缀再解析（`-w` 校验、`--override`、钩子都照常走）。
`pipeline` 本来就是 cv 跑管线的命令：后面跟的是本步的命令名就当前缀，否则照旧是
`guji pipeline <管线> <册>`（管线名与命令名不重）。cv 没有 `route` 时点的旧版，`start`／`text`／`feedback`／`output`
靠同名子命令兜底（`make_step_handler`），`pipeline` 前缀不可用。
不属于哪一步的公共命令（`PUBLIC`：`db`、`version`、`archive`、`snap`、`central-gc`、`datastore`、`console`；
sheldon 12-03 17:35 定，跨步用的 `uid`、`review-pages`、`events`、`bench` 与评测类 `eval`、`exp`、`perf`、`check`、`gold`
也从第二步挪出来归公共；`pending-stats` 读的是上线后的待审条目，改挂第四步）不加前缀。
平的旧写法继续能用（脚本、任务单都这么调），文档一律写带前缀的。

另外把原先只能 `guji-manager <命令>`／`python -m guji_manager.<模块>` 调的几条并进 `guji`（`PASSTHROUGH`）。
"""

from __future__ import annotations

import argparse
import sys

#: 步 → (中文名, 一句话, 成员命令)。成员命令名就是 `guji` 的子命令名（cv 的或本包的）。
STEPS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "start": ("第一步 新书启动", "1a 元数据、1b 开仓、1c 原图与书影、1d 整理本与页钉位、1e 版式与参数、1f 先行册试跑与冷启动", (
        "new", "new-book", "book-check", "book-effective", "page-edges", "pagekinds-detect", "pins-sample", "pins-ingest", "source", "corpus", "code", "pagekinds", "suggest", "glyphlib", "config-group",
    )),
    "pipeline": ("第二步 自动化流程", "2a 跑 pipeline 标 main、2b 切分验收修复、2c 少见字与生僻字、2d 形近字看图", (
        "pipeline", "step", "status", "book", "binarize", "preclean", "split", "locate-gutter", "survey",
        "calibrate", "calibrate-font", "witness-align", "witness-align-stream", "seed-witness",
        "job", "rerun", "cache", "products", "product", "snapshot",
        "seg", "round-check", "close-check", "progress", "iterate", "collate",
        "glyph-db", "recheck", "triage", "rare", "variants", "pua-table",
        "groups", "promote", "pair-attr", "model", "font", "family", "cut-health", "juanti-check",
    )),
    "text": ("第三步 文意与知识", "3a 文意判形近字、3b 标点、3c 专名、3d 验收出 v0.1 上网", (
        "stage-export", "final-review", "rulings-hits", "ctx-ruling", "wenyi-batch", "wenyi-from-events", "near-wenyi", "jiaoji", "crops", "cluster", "punct", "entity", "launch",
    )),
    "feedback": ("第四步 迭代", "4a 待审压缩、4b 网站审阅归零、4c 字形库自检、4d 参校本对照、4f 质量检查；GM6 用户反馈", (
        "pending", "pending-settle", "pending-parity", "pinstate", "online-lists", "swap", "exclusion-lift", "land", "collect", "cellvotes", "pick2", "refvotes", "land-web", "fmt-land", "decision", "basis-supplement", "pair-clf-watch", "closeout", "publish-batch", "live-check", "recut-precheck", "rekey-cells",
        "exit-check", "char-diff", "audit", "freeze", "opinions", "progress-sync", "human-conflicts", "pending-stats", "page-zero-check", "cell", "ref-accuracy",
    )),
    "output": ("第五步 排版输出", "5a 导出（md、lines.md／pages.json、维基文库、重排段落）、5b 对勘报告", (
        "export", "collation-report",
    )),
}

#: 命令 → 所属步（反查）
STEP_OF: dict[str, str] = {c: s for s, (_, _, cs) in STEPS.items() for c in cs}

#: 不属于哪一步的公共命令：直接 `guji <命令>`，不加步前缀。
PUBLIC: tuple[str, ...] = (
    "db", "version", "vol-key", "config", "archive", "snap", "central-gc", "datastore", "console", "env-check", "policy",
    "mirror", "uid", "review-pages", "events", "bench", "eval", "exp", "perf", "check", "gold",     # sheldon 12-03 17:35 从第二步挪出
)

def _main_of(dotted: str):
    def run(argv: list[str]):
        import importlib
        mod, _, fn = dotted.partition(":")
        return importlib.import_module(mod).__dict__[fn or "main"](argv)
    return run


#: 并进 `guji` 的模块入口：命令名 → (模块:函数, 说明)。参数原样交给模块自己的 argparse。
PASSTHROUGH: dict[str, tuple[str, str]] = {
    "pending-stats": ("guji_manager.pending_stats:main", "全部待审格分类统计（查中心库）"),
    "central-gc": ("guji_manager.central_gc:main", "中心库定期清理（产物包按保留规则清）"),
    "triage": ("guji_manager.review_triage.__main__:main", "参校字快审分流（skip/pass/withdraw/review）"),
    "review-pages": ("guji_manager.review_pages.__main__:main", "人审页模板库（预选、一字一卡、版本、台账）"),
    "progress-sync": ("guji_manager.progress_sync:main", "后台看板自动对账（待审数、包口径、迭代轮次）"),
    "iterate": ("guji_manager.iterate.__main__:main", "降人审迭代：轮报告、金标、抽检台账、杠杆排序、冻结日历"),
    "suggest": ("guji_manager.suggest:main", "诊断信号 → 开关建议，点头后写册 yaml"),
    "pair-attr": ("guji_manager.pair_attribution:main", "形近字对归属表（刻形／文意／暂归一）查看与校验"),
    "final-review": ("guji_manager.final_review.__main__:main", "AI 文意终审跨书流水线"),
    "online-lists": ("guji_manager.online_lists:main", "线上待审单：出单、体检（--audit）、同步"),
    "datastore": ("guji_manager.datastore.__main__:main", "中心库底层：schema、导入、核对、备份"),
    "family": ("guji_manager.family_cmd:main", "形近字族流水（cluster→name-page→train→register，薄包装 family_flow.py）"),
    "cluster": ("guji_manager.text_cluster:main", "按字图重聚类＋对库刻例：crops 之后出「每簇一卡」的 char_card 清单（少见字头待审格新流程，QTW 12-21）"),
    "punct": ("guji_manager.text_sample:punct_main", "3b 标点：sample 抽样清单／record 记验收（Wilson 上界写顶层 review）／check 机检"),
    "entity": ("guji_manager.text_sample:entity_main", "3c 专名：按类型抽样、记验收、机检（同 punct）"),
    "crops": ("guji_manager.text_crops:main", "按（册,u）清单出单字图：字框红框、上下各一邻格、外扩4px、1倍＋拼图＋items.tsv"),
    "ref-accuracy": ("guji_manager.ref_accuracy.cli:main", "参校本准确性对照报告（四分类 + Ext-J + 增删共识 + 跳空槽位报警 + 对称 4-gram）"),
}


def _raw_parser(sub, name: str, help_: str):
    # prefix_chars 设成用不到的字符：后面的 `--xx` 一律当普通参数收下，交给下一层自己解析
    p = sub.add_parser(name, help=help_, add_help=False, prefix_chars="\x01")
    p.add_argument("rest", nargs="*")
    return p


def land_argv(rest: list[str]) -> list[str]:
    """``<管线> <册> -w <ws> --text-id <id> --land [cv 参数…]`` → ``land <册> -w <ws> --text-id <id> --apply --run <管线> <册> [cv 参数…]``。
    ``--text-id``、``--book-text`` 只给 land 用，不转给 cv（给了 ``--book-text`` 就连 book-text 一步：``--land`` 出计划、``--land-apply`` 写回）。``--land`` 只出收尾计划，``--land-apply`` 才真写条目、推库、发站。"""
    apply = "--land" not in rest          # 默认就是写回（sheldon 11-25 定）；只有显式 --land 才只出计划
    args = [x for x in rest if x not in ("--land", "--land-apply", "--no-land")]
    ws = tid = bt = None
    cv_args: list[str] = []
    i = 0
    while i < len(args):
        x = args[i]
        if x in ("-w", "--workspace") and i + 1 < len(args):
            ws = args[i + 1]
            cv_args += args[i:i + 2]
            i += 2
        elif x == "--text-id" and i + 1 < len(args):
            tid = args[i + 1]
            i += 2
        elif x == "--book-text" and i + 1 < len(args):         # 给了 book-text 仓：收尾顺带把包放行字写回文本（land_text）
            bt = args[i + 1]
            i += 2
        else:
            cv_args.append(x)
            i += 1
    if len(args) < 2 or not ws or not tid:
        print("✗ guji pipeline <管线> <册> -w <工作区> --text-id <书 ID> --land：缺册、-w 或 --text-id", file=sys.stderr)
        raise SystemExit(2)
    text = ["--book-text", bt, "--text-apply" if apply else "--text"] if bt else []
    return ["land", args[1], "-w", ws, "--text-id", tid, *(["--apply"] if apply else []), *text, "--run", *cv_args]


def route(argv: list[str]) -> list[str] | None:
    """cv `route` 钩子：`guji <步> <命令> …` → `guji <命令> …`；`guji <步>`／`-h`／`commands` 列本步命令。"""
    if not argv or argv[0] not in STEPS:
        return None
    step, rest = argv[0], argv[1:]
    helpish = ("-h", "--help", "help", "commands")
    if step == "pipeline" and (not rest or (rest[0] not in STEP_OF and rest[0] not in PUBLIC
                                             and rest[0] not in ("help", "commands"))):
        # 先调 cv 跑管线，再由 manager 收尾（待审条目对账；sheldon 11-23 定：对外交互都归 manager）。
        # sheldon 11-25 定：默认开启——给了 --text-id（收尾要用）就自动收尾；不要收尾加 --no-land（试验跑、没有书 ID 的册）；--land 只出计划
        if "--no-land" in rest:
            out, skip = [], False
            for x in rest:                                          # --text-id／--book-text 只给收尾用，不转给 cv
                if skip:
                    skip = False
                elif x in ("--text-id", "--book-text"):
                    skip = True
                elif x != "--no-land":
                    out.append(x)
            return ["pipeline", *out]
        if "--land" in rest or "--land-apply" in rest or "--text-id" in rest:
            return land_argv(rest)
        return None                      # 真的跑管线：guji pipeline <管线> <册> …（-h 也给 cv 的帮助）
    if not rest or rest[0] in helpish:
        print_step_help(step)
        raise SystemExit(0)
    _check_member(step, rest[0])
    return rest


def _check_member(step: str, name: str) -> None:
    if STEP_OF.get(name) != step:
        where = f"它在 `guji {STEP_OF[name]} {name}`" if name in STEP_OF else f"它不属于哪一步，直接 `guji {name}`"
        print(f"✗ `{name}` 不是{STEPS[step][0]}的命令；{where}。本步命令见 `guji {step} commands`", file=sys.stderr)
        raise SystemExit(2)


def add_parser(sub) -> None:
    for name, (title, desc, _) in STEPS.items():
        if name in sub.choices:          # pipeline：cv 自己的命令，前缀只经 route 钩子
            continue
        _raw_parser(sub, name, f"{title}：{desc}（guji {name} -h 列出本步命令）")
    for name, (_, help_) in PASSTHROUGH.items():
        if name not in sub.choices:
            _raw_parser(sub, name, help_)


def _guji_cli():
    """`guji` 命令的入口函数（cv 装的 console_scripts）。走公开的命令行入口，不碰 cv 内部模块。"""
    from importlib.metadata import entry_points
    eps = [e for e in entry_points(group="console_scripts") if e.name == "guji"]
    return eps[0].load() if eps else None


def _guji_main(argv: list[str]) -> None:
    main = _guji_cli()
    if main is None:               # 没装 cv（只测本包）：本包自己的命令照样能跑
        from .commands import run as main
    main(argv)


def _known_commands() -> dict[str, str]:
    """当前 `guji` 认得的命令 → 一句话说明（列分组帮助用）。"""
    ap = argparse.ArgumentParser(prog="guji")
    sub = ap.add_subparsers(dest="command")
    main = _guji_cli()
    register = getattr(sys.modules.get(main.__module__), "register_subcommands", None) if main else None
    if register is not None:
        register(sub)
    else:
        from .commands import COMMANDS
        seen = set()
        for ap_, _ in COMMANDS.values():
            if ap_ not in seen:
                ap_(sub)
                seen.add(ap_)
    return {a.dest: (a.help or "") for a in sub._choices_actions}


def print_step_help(step: str, out=None) -> None:
    out = out or sys.stdout
    title, desc, members = STEPS[step]
    known = _known_commands()
    print(f"guji {step} <命令> …　　{title}：{desc}\n", file=out)
    for c in members:
        if c in known:
            print(f"  {c:<22}{known[c].removeprefix('[v2] ')}", file=out)
    missing = [c for c in members if c not in known]
    if missing:
        print(f"\n  （本机没装，不可用：{'、'.join(missing)}）", file=out)
    tail = "（`guji pipeline <管线> <册>` 仍是跑管线）" if step == "pipeline" else ""
    print(f"\n`guji {step} <命令> -h` 看某条命令的参数；与不带 `{step}` 的写法等价{tail}。", file=out)
    print(f"不属于哪一步的公共命令直接 `guji <命令>`：{'、'.join(PUBLIC)}。", file=out)


def make_step_handler(step: str):
    def handler(args) -> None:
        rest = list(args.rest)
        if not rest or rest[0] in ("-h", "--help", "help", "commands"):
            print_step_help(step)
            return
        _check_member(step, rest[0])
        _guji_main(rest)
    return handler


def make_passthrough_handler(name: str):
    run = _main_of(PASSTHROUGH[name][0])

    def handler(args) -> None:
        rc = run(list(args.rest))
        if isinstance(rc, int) and rc:
            raise SystemExit(rc)
    return handler


COMMANDS: dict = {
    **{s: (add_parser, make_step_handler(s)) for s in STEPS if s != "pipeline"},
    **{n: (add_parser, make_passthrough_handler(n)) for n in PASSTHROUGH},
}
