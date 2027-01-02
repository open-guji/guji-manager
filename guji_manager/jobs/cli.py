"""`guji job`：任务库命令行（也可 `python -m guji_manager.jobs …`，云端用 `guji_jobs …`）。

    guji job submit <spec.json|->            # 交一条任务（JSON，字段见 jobs/spec.py 模块头）
    guji job submit --book vol10 --cv v0.5.16 --from seed_admit --corpus 16 --change seed-c16 --why "…"
    guji job submit --kind roundcheck --book 046 --book-id 995ejelvk0 --cv v0.7.80 --rc-pack <候选包> --rc-ledger-book 全唐文
                                             # 收轮检查（只读）；结果收成一份：guji round-check --collect <号段> --out 目录
    guji job ls [--book vol10] [--status queued,running] [--all]   # 谁在跑什么、排了什么
    guji job show <号> [--json] [--log]      # 定义、每次领单、进展流水、结果（包在哪）
    guji job wait <号>                       # 等到它结束（成功退出码 0）
    guji job cancel <号> | bump <号> [--priority 10] | retry <号>
    guji job work [--once] [--idle 分钟]     # 执行方：领单跑单（只在云端执行会话里用）
    guji job guard [--minutes 9.5]          # 执行会话每轮唤醒跑：没执行方就起、前台守着（守着时才领新单）
    guji job init                            # 建表（幂等）

连库：美国机任务库（JOBSDB_TOKEN＋JOBSDB_PASSWORD，guji_jobs 会自动载入）。提交人名字取 GUJI_JOBS_WHO（如 A24）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from .._cv import jobs_spec as SP
from .._cv import jobs_store as S

_ICON = {"queued": "…", "running": "▶", "succeeded": "✓", "failed": "✗", "blocked": "■", "cancelled": "–",
         "duplicate": "="}


#: 云会话、本机默认的主机名：不算「明确的名字」
_DEFAULT_WHO = {"vm", "localhost", "localhost.localdomain", "ubuntu", "root"}


def _require_worker_name() -> None:
    """run-one（含 --detach）领单前要有明确的执行方名：GUJI_JOBS_WHO 没设、或只是 vm／localhost／本机主机名就退出码 4。
    12-22：cc-B-9 起 run-one 没带名字，任务库里 worker 记成「vm」，派单器忙闲判断和同机检查对不上。
    只管 run-one；自领的 `work`／守护起法不受影响。真要用默认名：GUJI_ALLOW_DEFAULT_WHO=1。"""
    import socket
    if os.environ.get("GUJI_ALLOW_DEFAULT_WHO") == "1":
        return
    w = os.environ.get("GUJI_JOBS_WHO", "").strip()
    if not w or w.lower() in _DEFAULT_WHO or w == socket.gethostname():
        print("✗ run-one 没有明确的执行方名（GUJI_JOBS_WHO 没设，或只是 vm／主机名），不领单。"
              "先 export GUJI_JOBS_WHO=<本机名，如 cc-B-9> 再起（派单命令里要带 GUJI_JOBS_WHO 和 GUJI_SESSION_ID）", file=sys.stderr, flush=True)
        sys.exit(4)


def _cancel_actor(why: str, *, running: bool) -> str:
    """取消／停下一张单的署名。没明确名字（GUJI_JOBS_WHO 没设、或只是 vm／localhost／本机主机名这类默认值）就拒绝；
    撤在跑的单还要理由。名字和理由一起记进单子的 cancel 事件（12-22：#30283、#30381 在跑时被「vm」取消，查不出是谁）。"""
    import socket
    w = os.environ.get("GUJI_JOBS_WHO", "").strip()
    if not w or w.lower() in _DEFAULT_WHO or w == socket.gethostname():
        sys.exit("✗ 取消要有明确的名字：先 export GUJI_JOBS_WHO=<你的名字>（如 GM2、QTW），不能留空或用 vm／主机名；"
                 "撤掉的是谁的单、谁撤的要查得到")
    why = (why or "").strip()
    if running and not why:
        sys.exit("✗ 撤在跑的单要写理由：guji job cancel <号> --why \"一句话理由\"")
    by = _actor()
    return f"{by}（理由：{why}）" if why else by


def _actor(strict: bool = False) -> str:
    """写操作（交单、取消、插队、重排）的署名；没设 GUJI_JOBS_WHO 时记成主机名（云会话都是「vm」，事后查不出是谁），提醒一句。"""
    if strict and not os.environ.get("GUJI_JOBS_WHO") and os.environ.get("GUJI_ALLOW_ANON_SUBMIT") != "1":
        # 12-22 近 600 张单里 87 张提交方记成「vm」（云会话主机名），完成通知发不出去、事后也查不出是谁（#30792／#30793／#30818）
        sys.exit(f"✗ 没设 GUJI_JOBS_WHO，交单会记成主机名「{S.who()}」：完成通知发不出去、事后查不出是谁交的。"
                 "请先 export GUJI_JOBS_WHO=<你在花名册里的名字>（如 CV2）再交；确实要匿名交（脚本、测试）设 GUJI_ALLOW_ANON_SUBMIT=1")
    if not os.environ.get("GUJI_JOBS_WHO"):
        print("⚠ 没设 GUJI_JOBS_WHO：这次操作在任务库里记成主机名「%s」，事后看不出是谁；"
              "请先 export GUJI_JOBS_WHO=<你的名字>（如 QTW）" % S.who(), file=sys.stderr)
    import re
    w = S.who()
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,30}", w):
        # 中转站花名册只收英文字母开头、字母数字_-、最长 31 位的名字；中文等名字完成通知会被跳过（12-14 WYG-三国志线）
        print("⚠ GUJI_JOBS_WHO「%s」不是花名册能登记的名字（要英文字母开头，字母数字 _ -，最多 31 位）："
              "单跑完后的完成通知会被中转站跳过。请改用已登记的名字（如 WYG）" % w, file=sys.stderr)
    return w


def add_parser(sub) -> argparse.ArgumentParser:
    p = sub.add_parser("job", help="任务库：交重跑／评测任务、看谁在跑什么、结果在哪（美国机 Postgres 或 D1 guji-jobs，看 databases.toml 的 [jobs]）")
    fill(p)
    return p


def fill(p: argparse.ArgumentParser) -> None:
    js = p.add_subparsers(dest="job_action", required=True)
    s = js.add_parser("submit", help="交一条任务")
    s.add_argument("file", nargs="?", help="spec JSON 文件，- 为标准输入；不给就用下面的参数拼")
    s.add_argument("--kind", default=None, choices=SP.KINDS)
    s.add_argument("--book", default=None, help="册号（vol10），不同书的册号会重名，配 --book-id")
    s.add_argument("--book-id", default=None, help="书 ID（book-index 的 10 位 Book ID，如殿本 96mid1ogzk）。必给（或给 --ws-repo／文件里写 ws_glob）：不再缺省殿本")
    s.add_argument("--cv", default=None, help="tag／分支／提交（必填）")
    s.add_argument("--ws-repo", default=None, help="书仓 owner/repo（仓根即工作区）；缺省按 --book-id 查 jobs/spec.py 的 WS_REPOS")
    s.add_argument("--pipeline", default=None)
    s.add_argument("--from", dest="from_step", default=None)
    s.add_argument("--to", dest="to_step", default=None)
    s.add_argument("--pages", default=None,
                   help="页集（3-6,9／all／auto／auto:<rev>）。不写时：从 context_decide／seed_admit 起的纯重放、cv 同铺底包、没改配置，"
                        "就自动只跑铺底包所记中心库 rev 之后入库了人裁／AI 裁定的页（auto）；其余整册")
    s.add_argument("--no-merge-pages", action="store_true",
                   help="不把这单的页号并进同册已在排队的同配置单（缺省并，同书零碎单页合成一单多页）")
    s.add_argument("--no-force", action="store_true", help="不加 --force（按指纹能跳就跳）")
    s.add_argument("--corpus", type=int, default=None)
    s.add_argument("--glyph-pin", type=int, default=None)
    s.add_argument("--glyph-diff", type=int, default=None,
                   help="改钉字形库后只重算受影响的格：旧钉号（新号用 --glyph-pin）；缺省从 glyph_match 起、不 force")
    s.add_argument("--base", default=None, help="铺底包：main｜标签；从中间某步起跑缺省 main")
    s.add_argument("--fresh", action="store_true",
                   help="整页从头跑、不用旧包铺底（base=null，从流水线第一步起）：配 --pages 只跑这几页，存的包只含这几页；"
                        "不能和 --from／--base 同给。用于铺底包 cv 版本与本单不同、按页补跑被拒时（史記 12-02，CV0 要）")
    s.add_argument("--book-code", default=None,
                   help="钉书仓书级代码旧版：k<N> 或 k<N>@<书仓提交>。执行方准备后把书仓 code/ 换成那个提交里的样子、核与 k<N> 清单一致再跑，"
                        "收尾还原（老 main 包按原 k 号补跑，全唐文 12-02）。只写 k<N> 时在本机书仓里找与清单一致的最新提交（要完整历史）")
    s.add_argument("--book-repo", default=None,
                   help="配 --book-code：本机书仓（工作区）目录；缺省 $GUJI_WORKSPACE，再缺省 ~/<书仓名>")
    s.add_argument("--human-chars", type=int, default=None, help="开跑前人裁格数必须等于它")
    s.add_argument("--env", action="append", default=[], help="K=V，只收 GUJI_ 开头")
    s.add_argument("--params", default=None, help="guji pipeline --params 的 JSON")
    s.add_argument("--override", default=None, help='册配置片段 JSON（写进 book_overrides，运行时叠在册 yaml 上，不改文件不推库），如 \'{"cv_version":"0.5.21","corpus":23}\'')
    s.add_argument("--shift-revs", action="append", default=[], metavar="册=旧rev[:新rev]",
                   help="换图重拆的册：收尾补账按两版页表算平移（写进单子 shift_revs；runner 传 uid advance --shift-revs），如 12=5:6；可重复")
    s.add_argument("--compare-to", default=None, help="main｜包标签｜job:<号>")
    s.add_argument("--change", default=None, help="存包改动名（缺省 job<号>）")
    s.add_argument("--no-main", default=None, metavar="原因", help="试跑／回放：新册首包也不自动标 main（只跑部分页、没跑到定字的单自动如此）")
    s.add_argument("--note", default=None)
    s.add_argument("--no-pack", action="store_true", help="跑完不存包")
    s.add_argument("--run", action="append", default=[], help="command／eval：一条 guji 命令（引号括起，可多次）")
    s.add_argument("--why", default=None, help="为什么跑（谁要、要回答什么问题）")
    s.add_argument("--manager-min", default=None,
                   help="执行方 manager 版本下限 X.Y.Z：低于它的执行方不领（等它自更新）；单子要新版 manager 才认的东西时用")
    s.add_argument("--manager-pin", default=None,
                   help="钉死执行方 manager 版本 X.Y.Z：只有恰好这一版的执行方才领（比 --manager-min 严；评测、重标要可复现时用；没有那一版的执行方单子会一直排队）")
    s.add_argument("--finish", action="store_true", help="跑单收尾自动做收轮检查，通过就标 main 并收尾（只给整册 rerun；检查不过只记结论）")
    s.add_argument("--finish-no-promote", action="store_true", help="配 --finish：只做检查，不自动标 main")
    s.add_argument("--rc-pack", default=None, help="收轮检查（--kind roundcheck）：候选包标签")
    s.add_argument("--rc-main", default=None, help="收轮检查：对照包，main（缺省）或包标签")
    s.add_argument("--rc-ledger-book", default=None, help="收轮检查：根因台账里的书名（殿本／史記／全唐文）；给了就带台账")
    s.add_argument("--rc-ledger", default=None,
                   help="收轮检查：台账来源，缺省 auto＝交单时从 ai-team main 取最新（本机要有 ai-team 克隆或 gh）；也可给本地 TSV；none 不带")
    s.add_argument("--rc-set", action="append", default=None, metavar="KEY=VAL",
                   help="收轮检查：盖过执行机 workspace.yaml 的 round_check 段（可多次）：seg_defect=true、order=seg,group,lib、cov_min=0.9、lib_min=5")
    s.add_argument("--rc-allow", default=None, help="收轮检查：放行清单 TSV（本地文件，随单带上；seg premain 与 seg gate 共用，闸只认册页列写死的行）")
    s.add_argument("--rc-body", action="store_true", default=None,
                   help="收轮检查：另出正文口径（按执行机 cv 册 YAML 的 page_kinds 扣非正文页，summary 多 pending_body）；缺省口径不变")
    s.add_argument("--batch", default=None,
                   help="批次名（缺省取环境变量 GUJI_JOBS_BATCH）：同一提交人同一批次的单全部结束后汇总通知一次；"
                        "任一条失败／拦下，收尾约 5 分钟即单独通知，不等整批。不进指纹")
    s.add_argument("--priority", type=int, default=None,
                   help=f"越小越先；缺省走派单（{DEFAULT_PRIORITY}＝只接派单，排满 10 分钟没派出去放给自领机）；插队给 10；"
                        "要让自领机立刻领给 100（或加 --self-claim）")
    s.add_argument("--self-claim", action="store_true", help="明确只能自领：优先级 100，不等派单（同 --priority 100）")
    s.add_argument("--dispatch-only", action="store_true",
                   help="真的只要派单（你已建 dispatch.TARGET.<单号>）：排再久也不降给自领机")
    s.add_argument("--after", type=int, action="append", default=[], help="等这条任务成功后再跑（可多次）")
    s.add_argument("--again", action="store_true", help="同配置已跑过也再跑一次")
    s.add_argument("--no-base-check", action="store_true", help="不核 base 包在不在（缺省交单前查 R2，查到没有就拒）")
    s.add_argument("--no-book-check", action="store_true",
                   help="不核册名（缺省交单前查中心库：没有这册就拒；是改名前的旧名或按数值相等就换成现名）")
    s.add_argument("--no-precheck", action="store_true",
                   help="不做对版预检（缺省交单前按中心库核：册的语料钉与本单 cv 的语料文件对版、配置引用的模型文件本单 cv 取得到、"
                        "用本单 cv 解析各步参数不报错；不过就拒交，免得整批到执行机 prep 才失败，见 jobs/submit_gate.py）")
    s.add_argument("--waive-seg-fix", action="store_true",
                   help="豁免对版预检里的「切分修复版本下限」（文渊阁组 cv 低于 v0.11.15 也放行，只提示；其余对版项照核。"
                        "用于新修复带来别的回退、整批升不了的书；也可设环境变量 GUJI_SEG_FIX_WAIVE=1）")
    s.add_argument("--waive-old-cv", action="store_true",
                   help="豁免交单预检「已出 v0.1 的册拦 cv < 0.11」（旧 cv 只读 events、会丢 text_decision 里的人裁；确要用旧 cv 重放老册才加）")
    s.add_argument("--waive-old-decisions", nargs="?", const="（没写理由）", default=None, metavar="理由",
                   help="豁免交单预检「cv < 0.10.68 且中心库该册决定表有人裁」（旧 cv 读不到决定表、人判过的格回成机器字；确认这些人裁与本单无关才加；请写理由，记进单子的 waivers）")
    s.add_argument("--waive-layout", default=None, metavar="理由",
                   help="放行交单预检「--pipeline（缺省 keben_body_v2）的版式与册配置 layout 不一致」：确要覆盖册配置版式才用；请写理由，记进单子 waivers")
    s.add_argument("--waive-no-geom", default=None, metavar="理由",
                   help="放行交单预检「起跑步含 row_segment、本册有缺 geom 的整列钉」（row_segment 缺省拒切这些页）：已在册配置写 manual_nogeom: allow 或已补 geom 才用；请写理由，记进单子 waivers")
    s.add_argument("--allow-noforce-replay", default=None, metavar="理由",
                   help="放行交单预检「从 char_decide 起重放、没带 force、而该册在现行 main 后有新裁定」：新裁定不进指纹、"
                        "定字收尾几步会整步跳过、包一字不差；确实不需要吃新裁定才写明理由放行")
    s.add_argument("--dry-run", action="store_true", help="只打印规整后的定义和指纹，不交（对版预检照做）")

    s = js.add_parser("ls", help="列任务")
    s.add_argument("--book", default=None)
    s.add_argument("--book-id", default=None, help="书 ID（book-index 的 10 位 Book ID，如 96mid1ogzk）")
    s.add_argument("--status", default=None, help="逗号分隔，缺省 排队+在跑+最近结束的")
    s.add_argument("--mine", action="store_true")
    s.add_argument("--all", action="store_true")
    s.add_argument("--limit", type=int, default=30)
    s.add_argument("--json", action="store_true")

    s = js.add_parser("show", help="看一条任务")
    s.add_argument("id", type=int)
    s.add_argument("--json", action="store_true")
    s.add_argument("--log", action="store_true", help="带最后一次的日志尾巴")
    s.add_argument("--result", metavar="名字", default=None,
                   help="把名叫这个的结果的 text 原样打出来（如 roundcheck 单的 columns_tsv、human_lost、pending_cells）")
    s.add_argument("--items", metavar="文件", default=None,
                   help="bench 单：把逐条结果（items.jsonl 全量）写到这个文件（- 为标准输出）；多份结果按顺序接在一起")

    s = js.add_parser("wait", help="等一条任务结束")
    s.add_argument("id", type=int)
    s.add_argument("--timeout", type=int, default=0, help="最多等几秒，0 不限")

    for name, h in (("cancel", "取消／停下"), ("retry", "失败、拦下、取消的重新排队")):
        s = js.add_parser(name, help=h)
        s.add_argument("id", type=int)
        if name == "cancel":
            s.add_argument("--why", default="", help="理由（撤在跑的单必填；记进单子记录）")
    s = js.add_parser("set-min", help="改排队单的最低 manager 版本（X.Y.Z；不进指纹，只有排队中的能改）")
    s.add_argument("id", type=int)
    s.add_argument("version")
    s = js.add_parser("bump", help="改优先级（插队）")
    s.add_argument("id", type=int)
    s.add_argument("--priority", type=int, default=10)

    s = js.add_parser("work", help="执行方：领单跑单，缺省跑到队列空；常驻用 --idle")
    s.add_argument("--once", action="store_true", help="只跑一条")
    s.add_argument("--id", type=int, default=None, help="只跑这一条")
    s.add_argument("--idle", type=float, default=0, help="队列空了再等几分钟有没有新单")
    s.add_argument("--kinds", default=None, help="只接这些 kind，逗号分隔")
    s.add_argument("--dry-run", action="store_true", help="只打印要跑的命令（仍会领单、记库，测试分支上用）")

    s = js.add_parser("run-one", help="派单：前台只认领并跑指定一单，跑完写回退出；领不到退出码 3（给中转站派单用）")
    s.add_argument("id", type=int)
    s.add_argument("--token", default=None, help="派单一次性确认码，领到后写进事件与 worker.note")
    s.add_argument("--detach", action="store_true",
                   help="脱离前台：后台起进程（新会话组、不受前台命令时限影响），立刻返回；之后用 run-one-wait 守到结束")
    s = js.add_parser("run-one-wait", help="守 run-one --detach 起的单：最多等 --minutes 分钟；退出码 10＝还在跑（再调一次），0＝单成功，1＝单没成功，3＝没领到，11＝没找到这次 run-one")
    s.add_argument("id", type=int)
    s.add_argument("--minutes", type=float, default=5.0, help="最多等几分钟（缺省 5；超过 8 分钟按 8 算，留在会话前台命令时限内，环境变量 GUJI_RUNONE_WAIT_MAX_MIN 可改上限）")

    s = js.add_parser("guard", help="执行方守护：没执行方就起一个，前台守着（会话每轮唤醒跑一次；守着时才领新单）")
    s.add_argument("--minutes", type=float, default=9.5, help="前台守多久（缺省 9.5，留在单次命令 10 分钟内）")
    s.add_argument("--idle", type=float, default=1440, help="自动起的执行方空闲几分钟退出（缺省 1440）")
    s.add_argument("--ensure-only", action="store_true", help="只确保执行方在跑，立即返回")

    s = js.add_parser("board", help="把任务整理成表写进后台「重跑任务」栏（progress.metric）；--dry-run 只打印")
    s.add_argument("--dry-run", action="store_true")
    js.add_parser("selfcheck", help="本机自检（不领单）：manager 版本、盘余、ML 环境和能力串（L2 编码器能否加载）、字体；退出码 0＝都过，1＝有没过的")
    js.add_parser("update", help="把本机 manager／runner 检出更新到最新（受管检出才动；派单模式没有空闲轮询自更新，靠它或 run-one --detach 起前自动更新）")
    js.add_parser("reap", help="收回租约过期的领单（失联的单回队列、改写 worker 为 stopped）；派单模式下没有自领机器顺带做，由派单服务定时跑")
    s = js.add_parser("workers", help="列执行方：谁在线、空闲还是在跑哪条")
    s.add_argument("--all", action="store_true", help="连已离线的也列")

    s = js.add_parser("machine", help="机器注册表 machine（执行机自己登记：register／report；其余看板与管理）")
    ms = s.add_subparsers(dest="machine_action", required=True)
    ms.add_parser("register", help="登记本机（stdin 读 JSON：id、uuid 与自报配置）；同 id 别的 uuid 退出码 3")
    ms.add_parser("report", help="心跳（stdin 读 JSON：id、uuid 与磁盘、版本）；未登记退出码 4")
    x = ms.add_parser("ls", help="列机器")
    x.add_argument("--online", action="store_true", help="只列在线的")
    x = ms.add_parser("show", help="看一台机器的配置与最近收尾结果")
    x.add_argument("id")
    x.add_argument("--json", action="store_true")
    x = ms.add_parser("set", help="管理员：改分配池／备注")
    x.add_argument("id")
    x.add_argument("--pool", choices=["auto", "heavy", "light", "none"])
    x.add_argument("--note", default=None)
    x = ms.add_parser("drain", help="管理员：排空（不再领新单，跑完手上的）")
    x.add_argument("id")
    x = ms.add_parser("undrain", help="管理员：恢复领单")
    x.add_argument("id")
    x = ms.add_parser("unbackoff", help="管理员：解除自领机失联退避（2 小时内失联 ≥3 次且没跑成会停领 4 小时；此前的失联不再算）")
    x.add_argument("id")
    x = ms.add_parser("retire", help="管理员：退役（置排空并记备注，不删行）")
    x.add_argument("id")
    x.add_argument("--why", default="retired")

    js.add_parser("init", help="建表（幂等）")

    s = js.add_parser("precheck", help="交单前逐册核生效的 cv_version／code／glyph_pin／corpus／model（与来源层）；不连任务库")
    s.add_argument("--books", required=True, help="vol01-vol20｜001-045｜vol03,vol07｜all")
    s.add_argument("--cv", default=None, help="本轮要钉的 cv 版本（如 0.7.58）")
    s.add_argument("--code", default=None, help="本轮要钉的书级代码号（3 或 k3）")
    s.add_argument("--glyph-pin", default=None, help="本轮要钉的字形库号（24 或 g24）")
    s.add_argument("--corpus", default=None, help="本轮要钉的语料号（27 或 b27 写数字）")
    s.add_argument("--book-id", default=None,
                   help="给了就改按中心库做交单同款的对版预检（要 --cv）：不读本机工作区，逐册核语料钉、配置引用文件、用该 cv 解析参数")

    s = js.add_parser("submit-round", help="一轮整册交单一条命令：逐册拼好 job submit（缺省干跑，--go 才交；--pin 钉死 manager 版本）")
    from . import round_submit as _rs
    _rs.add_args(s)

    s = js.add_parser("stats", help="按轮统计一本书的时间账：排队（首领−交单）、真运行、失联次数与耗时、失败三分类")
    s.add_argument("--book-id", default=None, help="书 ID；不给统计全部")
    s.add_argument("--by", choices=["why", "change"], default="why", help="轮次取 why 里的轮号（史記、全唐文）或存包改动名（殿本）")
    s.add_argument("--last", type=int, default=0, help="只列最近几轮")
    s.add_argument("--limit", type=int, default=2000, help="最多取多少单")
    s.add_argument("--from-json", default=None, help="读 `guji_jobs ls --all --json` 的导出（不连库；没有逐次领单，退回任务级时间）")
    s.add_argument("--json", action="store_true")


#: 交单缺省优先级（12-22 起走派单；出问题一处改回 100，或设 GUJI_JOBS_DEFAULT_PRIORITY=100）
DEFAULT_PRIORITY = int(os.environ.get("GUJI_JOBS_DEFAULT_PRIORITY") or 1000)


def submit_priority(a) -> int:
    """--priority 明给就用（插队 10 等保持原样）；--self-claim＝100；否则 DEFAULT_PRIORITY。"""
    p = getattr(a, "priority", None)
    if p is not None:
        return p
    return 100 if getattr(a, "self_claim", False) else DEFAULT_PRIORITY


def _spec_from_args(a) -> dict:
    if a.file:
        raw = json.load(sys.stdin) if a.file == "-" else json.loads(Path(a.file).read_text(encoding="utf-8"))
    else:
        raw = {}
    put = lambda k, v: raw.__setitem__(k, v) if v is not None else None  # noqa: E731
    put("kind", a.kind)
    put("book", a.book)
    if getattr(a, "book_id", None):
        put("ws_glob", f"{a.book_id}-*")
    put("cv", a.cv)
    put("batch", getattr(a, "batch", None) or (None if raw.get("batch") else os.environ.get("GUJI_JOBS_BATCH") or None))
    put("ws_repo", getattr(a, "ws_repo", None))
    if not raw.get("ws_repo"):                   # WS_REPOS 没登记的新书：自动找书仓补进单子（GM1 12-06，原来漏登记＝找不到仓）
        bid = SP.book_id(raw)
        if bid and not SP.ws_repo_of(bid):
            from . import book_repo as BR
            try:
                found = BR.discover(bid)
            except BR.AmbiguousRepo as e:
                print(f"⚠ 书 {bid} 没在 WS_REPOS 登记，找到多个候选：{'、'.join(e.names)}，请加 --ws-repo 指定", file=sys.stderr)
                found = None
                bid = None
            if found:
                raw["ws_repo"] = found
                print(f"书 {bid} 没在 WS_REPOS 登记，已按书仓自动补 ws_repo={found}", file=sys.stderr)
            elif bid:
                print(f"⚠ 书 {bid} 没在 WS_REPOS 登记、也没找到书仓：执行机会找不到工作区仓，请加 --ws-repo guji-workspace/<仓名>", file=sys.stderr)
    put("pipeline", a.pipeline)
    put("pages", a.pages)
    put("base", a.base)
    if getattr(a, "fresh", False):
        if a.base or a.from_step or (raw.get("steps") or {}).get("from"):
            sys.exit("✗ --fresh 是整页从头跑、不铺底：不能再给 --base 或 --from")
        raw["base"] = None                       # 显式 null：normalize 不再补 main；不给 --from＝从第一步起
    put("why", a.why)
    put("glyph_diff", getattr(a, "glyph_diff", None))
    if getattr(a, "book_code", None):
        raw["book_code"] = _book_code_from_args(a, raw)
    if a.from_step or a.to_step:
        raw["steps"] = {**raw.get("steps", {}), **{k: v for k, v in (("from", a.from_step), ("to", a.to_step)) if v}}
    if a.no_force:
        raw["force"] = False
    ov = {k: v for k, v in (("corpus", a.corpus), ("glyph_pin", a.glyph_pin)) if v is not None}
    if ov:
        raw["book_overrides"] = {**raw.get("book_overrides", {}), **ov}
    if getattr(a, "shift_revs", None):
        raw["shift_revs"] = dict(x.split("=", 1) for x in a.shift_revs if "=" in x)
    if getattr(a, "override", None):
        raw["book_overrides"] = {**raw.get("book_overrides", {}), **json.loads(a.override)}
    if a.human_chars is not None:
        raw["checks"] = {**raw.get("checks", {}), "human_chars": a.human_chars}
    if a.env:
        raw["env"] = {**raw.get("env", {}), **dict(e.split("=", 1) for e in a.env)}
    if "GUJI_ALLOW_NO_EVENTS" in (raw.get("env") or {}):
        # 12-10（KX #23479）：执行机不再认单上的这个变量，按拉库后 events 目录有无自己判；交单时就去掉，免得以为它在管事
        raw["env"] = {k: v for k, v in raw["env"].items() if k != "GUJI_ALLOW_NO_EVENTS"}
        print("⚠ GUJI_ALLOW_NO_EVENTS 不再随单带：执行机按拉库后 events 目录有无自己判（新册确实没人裁会自动放行）", file=sys.stderr)
    if a.params:
        raw["params"] = json.loads(a.params)
    if a.compare_to:
        raw["compare_to"] = {"job": int(a.compare_to[4:])} if a.compare_to.startswith("job:") else a.compare_to
    out = dict(raw.get("output") or {})
    if a.change:
        out["change"] = a.change
    if a.note:
        out["note"] = a.note
    if a.no_pack:
        out["pack"] = False
    if getattr(a, "no_main", None):
        out["no_main"] = a.no_main
    if out:
        raw["output"] = out
    if a.run:
        import shlex
        raw["run"] = [shlex.split(r) for r in a.run]
        raw.setdefault("kind", "command")
    if getattr(a, "finish", False):
        raw["finish"] = {"main": a.rc_main or "main", "ledger_book": a.rc_ledger_book, "promote": not a.finish_no_promote}
    fin = getattr(a, "finish", False)      # --finish 时 --rc-main／--rc-ledger-book 归 finish，不当收轮检查单
    rc_args = (a.rc_pack, None if fin else a.rc_main, None if fin else a.rc_ledger_book, a.rc_ledger, a.rc_allow, a.rc_set, a.rc_body)
    if any(v is not None for v in rc_args) or raw.get("kind") == "roundcheck":
        raw.setdefault("kind", "roundcheck")
        raw["roundcheck"] = _roundcheck_from_args(a, dict(raw.get("roundcheck") or {}))
    return raw


def _book_code_from_args(a, raw: dict) -> dict:
    """`--book-code k11[@提交]` → {"k": 11, "rev": 40 位}。没给提交（或给了短号）要本机书仓：--book-repo ＞ $GUJI_WORKSPACE ＞ ~/<书仓名>。"""
    import os
    from . import book_code_pin as BCP
    try:
        n, rev = BCP.parse(a.book_code)
        if rev and len(rev) == 40:
            return {"k": n, "rev": rev}
        d = getattr(a, "book_repo", None) or os.environ.get("GUJI_WORKSPACE")
        if not d:
            from .runner import resolve_ws_repo
            from . import book_repo as BR
            repo = resolve_ws_repo({"ws_repo": raw.get("ws_repo"), "ws_glob": raw.get("ws_glob") or SP.DEFAULT_WS_GLOB})
            d = str(BR.home_dir(repo)) if repo else None
        if not d or not (Path(d) / BCP.CODE_DIR).is_dir():
            sys.exit(f"✗ --book-code 要在本机书仓里找提交，没找到书仓（{d or '没给'}）：加 --book-repo <书仓目录>，或写 k{n}@<40 位提交>")
        rev = BCP.full_rev(Path(d), rev) if rev else BCP.resolve_rev(Path(d), n)
        print(f"书级代码钉 k{n}：书仓提交 {rev}", file=sys.stderr)
        return {"k": n, "rev": rev}
    except BCP.PinError as e:
        sys.exit(f"✗ {e}")


def _roundcheck_from_args(a, rc: dict) -> dict:
    """收轮检查单：台账、放行清单在交单这台机器上读好，全文随单带给执行方（执行机不连 ai-team）。"""
    from ..round_check import fetch_ledger, filter_ledger
    for k, v in (("pack", a.rc_pack), ("main", a.rc_main), ("ledger_book", a.rc_ledger_book)):
        if v is not None:
            rc[k] = v
    src = a.rc_ledger or ("auto" if rc.get("ledger_book") and not rc.get("ledger") else None)
    if src == "none":
        rc.pop("ledger", None)
        rc.pop("ledger_src", None)
    elif src:
        if not rc.get("ledger_book"):
            raise SP.SpecError("带台账要给 --rc-ledger-book（台账里的书名）")
        if src == "auto":
            try:
                text, rc["ledger_src"] = fetch_ledger()
            except RuntimeError as e:
                raise SP.SpecError(str(e)) from None
        else:
            text, rc["ledger_src"] = Path(src).read_text(encoding="utf-8"), f"file:{Path(src).name}"
        rc["ledger"] = filter_ledger(text, rc["ledger_book"])
    if a.rc_body:
        rc["body"] = True
    if a.rc_allow:
        rc["allow"] = Path(a.rc_allow).read_text(encoding="utf-8")
    if a.rc_set:
        from ..round_check import parse_sets
        try:
            rc["config"] = {**(rc.get("config") or {}), **parse_sets(a.rc_set)}
        except ValueError as e:
            raise SP.SpecError(str(e)) from None
    return rc


def _fmt_time(t) -> str:
    """洛杉矶时间（团队规矩）。"""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    if isinstance(t, str):  # 兜底：个别列别名没转成 datetime
        t = datetime.fromisoformat(t.replace("Z", "+00:00"))
    if t is not None and t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(ZoneInfo("America/Los_Angeles")).strftime("%m-%d %H:%M") if t else "-"


_FAILED = ("failed", "blocked", "cancelled")
_REASON_MAX = 160
_TAG = {"failed": "失败原因", "blocked": "拦下原因", "cancelled": "取消", "queued": "上次失败"}


def _reason(j: dict) -> str | None:
    """失败／拦下的一行原因（库里 error 列，执行方收尾时写的）。排队中的单是上次失败留下的原因。"""
    err = " ".join((j.get("error") or "").split())
    if not err or j["status"] not in _FAILED + ("queued",):
        return None
    return err if len(err) <= _REASON_MAX else err[:_REASON_MAX - 1] + "…"


_KEY = re.compile(r"✗|⚠|^[\w.]*(Error|Exception|Drift)[:：]|退出码|\b404\b|not found")


def _log_key_lines(tail: str, n: int = 8) -> list[str]:
    """失败单日志尾巴里的要点行（✗、⚠、报错、Drift…），去重保序取最后 n 行。
    殿本 #5834–5836 只显示「glyph_match 返回码 1」，真原因（语料 variants.tsv 漂移）埋在 --log 里（11-20 痛点 D14）。"""
    seen, out = set(), []
    for ln in tail.splitlines():
        t = ln.strip()
        if t and _KEY.search(t) and t not in seen:
            seen.add(t)
            out.append(t[:300])
    return out[-n:]


def _line(j: dict) -> str:
    sp = j["spec"]
    st = j["status"] + (f"→#{j['duplicate_of']}" if j.get("duplicate_of") else "")
    where = f" @{j.get('worker')}" if j["status"] == "running" and j.get("worker") else ""
    stage = f" [{j['stage']}]" if j["status"] == "running" and j.get("stage") else ""
    pri = f" p{j['priority']}" if j["status"] == "queued" and j["priority"] != 100 else ""
    if j["status"] == "queued" and j.get("run_after"):
        pri += f" 冷却到 {_fmt_time(j['run_after'])}（第 {j['attempts']} 次环境失败后）"
    head = (f"{_ICON.get(j['status'], '?')} #{j['id']:<4} {st:<10} {j['kind']:<7} {(j.get('book_id') or '-'):<10} {(j['book'] or '-'):<6} "
            f"{SP.summary(sp)}{pri}{stage}{where}  {j['submitted_by']} {_fmt_time(j['created_at'])}")
    why = _reason(j)
    return head if why is None else f"{head}\n      ↳ {_TAG[j['status']]}：{why}"


def _spec_ws(spec: dict) -> str | None:
    """单上写的书仓（ws_repo／ws_glob）名的首段（书 id）＝R2 产物包键里的工作区名（R2 里是 products/<书id>/<册>/…）；交单机没配工作区时靠它查包（#31095：交单机没有工作区，
    预检只提示「没核」就放过，到执行机才「R2 里没有产物包」）。"""
    repo = str(spec.get("ws_repo") or "").rstrip("/")
    for bid, r in SP.WS_REPOS.items():          # 书仓名不一定带书 id（脉经 guji-workspace/mai-jing，01-01 被截成「mai」、误报没有 main 包）
        if r == repo:
            return bid
    name, glob = repo.rsplit("/", 1)[-1], str(spec.get("ws_glob") or "")
    for n in (name, glob.rstrip("/*-")):        # 老的短名工作区（beixing-guben、siku-zongmu）整名查表，别按连字符截
        if n in SP.WS_SHORT_IDS:
            return SP.WS_SHORT_IDS[n]
    head = name.split("-", 1)[0]
    if re.fullmatch(r"[0-9a-z]{10}", head):
        return head
    return glob.split("-", 1)[0].rstrip("*") or head or None


def _base_missing(spec: dict) -> str | None:
    """base 写了具体包标签的，交单前查 R2 有没有这个包；没有就拒（殿本 #5278 base 写成 c35、实为 c36，
    到执行机才 404 一直冷却重试，11-20 痛点 D13）。main／没给 base、查不了（本机没工作区、连不上）都放过，只提示。"""
    base, book = spec.get("base"), spec.get("book")
    ws = _spec_ws(spec)
    if base == "main" and book and (spec.get("steps") or {}).get("from"):
        # main 没标过（新册首跑探测、从没出过包）：从中间步起要铺底却无底可铺，到执行机 prep 才 FileNotFoundError「R2 里没有产物包」
        # 然后被取消（12-19 汉书 43–51 首跑探测 #28964–#28975）。交单时就拦；首跑要从头跑（--from 留空）或 base 写具体包标签
        try:
            from ..datastore.packs import main_label, pack_labels
            if main_label(book, ws=ws) is None:
                near = ""
                try:
                    near = "；这个书仓下 R2 里有包的册：" + (" ".join(sorted(_vols_with_packs(ws))) or "无") if ws else ""
                except BaseException:  # noqa: BLE001
                    pass
                return (f"这册 {book} 的 R2 里还没有 main 包，--from {spec['steps']['from']} 没有底可铺：首跑请从头跑"
                        f"（不给 --from，也不给 base），或 --base 写已存在的包标签；册名写法也核一下（vol02／02／2）{near}")
        except BaseException as e:  # noqa: BLE001 —— 没配工作区（SystemExit）、连不上都放过
            print(f"提示：没核 {book} 有没有 main 包（{str(e)[:120]}）", file=sys.stderr)
        return None
    if not base or base == "main" or not book:
        return None
    try:
        from ..datastore.packs import pack_labels
        names = set(pack_labels(book, ws=ws))
    except BaseException as e:  # noqa: BLE001 —— 没配工作区（SystemExit）也接住
        print(f"提示：没核 base 包 {book}/{base} 在不在（{str(e)[:120]}）", file=sys.stderr)
        return None
    if names and base not in names:
        near = sorted(n for n in names if n[:1] == base[:1])[-5:]
        return f"base 包 {book}/{base} 在 R2 里没有；这册最近的同类包：{' '.join(near) or '无'}"
    return None


def _pack_name_taken(spec: dict) -> str | None:
    """交单时查：这张单要存的包名（…-<output.change>，同 cv）R2 里是不是已经有了（12-22 后汉书 #31127／#31140 等：同名包已由别的单存过，
    存包 409 后被当环境失败反复重派）。包名里带 cv 提交前 12 位和 `-<change>` 结尾；查不了（没配置、连不上）放过。"""
    out = spec.get("output") or {}
    change, book, cv = out.get("change"), spec.get("book"), str(spec.get("cv") or "")
    if not (out.get("pack") and change and book) or spec.get("kind") not in ("rerun", "ab"):
        return None
    try:
        from ..datastore.packs import pack_labels
        labels = pack_labels(book, ws=_spec_ws(spec))
    except BaseException:  # noqa: BLE001
        return None
    cv12 = cv[:12]
    from . import submit_light as SL
    tag = SL.exact_tag(cv)                                  # cv 正好在版本标签上：包名是 cv<版本>-c…，不带提交号（12-24 三国志 05 #31841 漏查）
    tagp = f"cv{tag.lstrip('v')}-" if tag else None
    hit = [l for l in labels if l.endswith("-" + str(change))
           and ((not cv12 or f"pg{cv12}" in l or cv12 in l) or (tagp and l.startswith(tagp)))]
    if hit:
        return (f"同名包已存在：{book}/{hit[0]}（output.change={change}，同 cv）。多半是同参数的重复单；"
                f"要重出请换 --change 名（包只增不改，重名存包会 409）")
    return _pack_name_queued(spec, change, book, cv)


def _pack_name_queued(spec: dict, change: str, book: str, cv: str) -> str | None:
    """已有同册、同 cv、同 output.change 的单在排队或在跑：交了也会在存包时 409，一并拒（查不了放过）。"""
    try:
        rows = S.DB()(S.list_jobs, status=list(SP.ACTIVE), book_id=spec.get("book_id"), book=None if spec.get("book_id") else book, limit=200)
    except BaseException:  # noqa: BLE001
        return None
    for r in rows or []:
        sp = r.get("spec") or {}
        if isinstance(sp, str):
            try:
                sp = json.loads(sp)
            except ValueError:
                continue
        o = sp.get("output") or {}
        if o.get("pack") and o.get("change") == change and str(sp.get("cv") or "") == cv and sp.get("book") == book:
            return (f"已有同名单在{'跑' if r.get('status') == 'running' else '排队'}：#{r.get('id')}（{book}，output.change={change}，同 cv），"
                    f"两张都存包会有一张 409；换一个 --change 名再交")
    return None


def _vols_with_packs(ws: str) -> set[str]:
    """这个工作区在 R2 里有产物包的册名（只列键，一次请求）；给拒单提示用。"""
    from ..datastore import packs as P
    src = P._client()
    pre = f"products/{P.R2_WS.get(ws, ws)}/"
    rows = src._call("GET", "/v1/packs", query={"bucket": P._bucket(src), "prefix": pre})["packs"]
    return {r["key"][len(pre):].split("/", 1)[0] for r in rows if r["key"].endswith("/manifest.json")}


_EARLY_STEPS = ("layout", "page_split", "border_detect")


def _reuse_warn(spec: dict) -> str | None:
    """只提醒不拦：单子显式写了 force:false／no_reuse:false 时，cv 的格级复用（glyph_match、rare_candidates 两步）
    会照搬旧识字结果；图变框不变（清边）或只换了字形库就会中（CV0 12-24：9 月下旬起各版有，
    dev bb9b87ea3 随 v0.12.21 加图摘要闸、旧条目补丁在做）。缺省单（force 缺省 true）不复用，不提示。
    修复版发出后在这里加版本比较，修复版起不提示。"""
    if spec.get("force") is not False and spec.get("no_reuse") is not False:
        return None
    return ("⚠ 本单 force/no_reuse 为 false：glyph_match、rare_candidates 两步会复用底包的旧识字结果；"
            "若本次切分或图变了（清边、补页、换字形库），识字会照旧。要重算请去掉 --no-force／写 force:true。")


def _pin_empty_warn(spec: dict) -> str | None:
    """只提醒不拦：本单跑 row_segment 时，底包里套了人钉的列有多少空格（钉的格数多于实际字数，12-23 全上古文 001 25:5／7／9）。
    读不到底包（没配工作区、R2 取不到、册没有 main 包）一律静默放过，不拦单。"""
    try:
        from .submit_light import replay_hits_row_segment
        book = spec.get("book")
        if not book or not replay_hits_row_segment(spec):
            return None
        import json, tempfile
        from pathlib import Path
        from ..datastore import packs as P
        from ..seg_pin import empty_cell_pin_columns
        ws = _spec_ws(spec)
        base = spec.get("base") or "main"
        label = P.main_label(book, ws=ws) if base == "main" else base
        if not label:
            print(f"未核：读不到底包（{book} 没有 main 包），人钉空格没查", file=sys.stderr)
            return None
        bad = []
        with tempfile.TemporaryDirectory(prefix="guji-pinwarn-") as td:
            P.fetch_products(book, Path(td), label=label, force=True, steps=["row_segment"])
            for f in sorted((Path(td) / book / "row_segment").glob("p*.json")):
                try:
                    cols = json.loads(f.read_text())["cells"]["columns"]
                except (OSError, ValueError, KeyError):
                    continue
                pg = int(f.stem[1:])
                bad += [f"{pg}:{c}（{n} 格里 {e} 个空）" for c, n, e in empty_cell_pin_columns(cols)]
        if not bad:
            return None
        return (f"提示：底包 {book}/{label} 里有 {len(bad)} 条人钉列空格多（钉的格数可能多于实际字数）：{'、'.join(bad[:8])}{'…' if len(bad) > 8 else ''}；"
                "重切会照钉出空格，先请钉作者对图核（不拦单）")
    except BaseException as e:  # noqa: BLE001 —— 读不到底包只告警，不拦
        print(f"未核：读不到底包，人钉空格没查（{str(e)[:100]}）", file=sys.stderr)
        return None


def _base_cv_warn(spec: dict) -> str | None:
    """只提醒不拦：起步不是最早的几步、底包的 cv 提交和本单 cv 不同——底包的上游产物可能被本单 cv 的代码改过，
    到执行机 basecheck 才报「底包过期」（12-22 98y6h42f41 #31175／#31176／#31183／#31184 同一路径连失败四单）。
    精确判断要下底包跑 cv（执行机预检做），交单这边只比提交号；查不了放过。"""
    st = spec.get("steps") or {}
    frm, book, cv = st.get("from"), spec.get("book"), str(spec.get("cv") or "")
    if spec.get("kind") not in ("rerun", "ab") or not frm or frm in _EARLY_STEPS or not book or not re.fullmatch(r"[0-9a-f]{7,40}", cv):
        return None
    base = spec.get("base") or "main"
    try:
        from ..datastore import packs as P
        ws = _spec_ws(spec)
        label = P.main_label(book, ws=ws) if base == "main" else base
        if not label:
            return None
        have = str(P.pack_manifest(book, label, ws=ws).get("cv_commit") or "")
    except BaseException:  # noqa: BLE001 —— 没配工作区（SystemExit）、连不上都放过
        return None
    if have and not (have.startswith(cv) or cv.startswith(have)):
        return (f"⚠底包可能过期：铺底包 {book}/{label} 是 cv {have[:12]} 出的，本单 cv {cv[:12]}，起步是 {frm}。"
                f"两个 cv 若改过上游步（border_detect 等），执行机 basecheck 会停单（单子会被拦下，要重交）。"
                f"建议起步改成 border_detect：把 --from {frm} 改成 --from border_detect；或改用本单 cv 出的底包。只提醒，不拦")
    return None


def _base_cv_mismatch(spec: dict) -> str | None:
    """按页补跑（--from 某步、--pages 是部分页）时，铺底包的 cv 版本必须与本单 cv 一致，否则拒。
    不按页的整册单、cv 不是正式版号（提交／分支）、查不了包都放过。
    汉书 symb3（#20838，12-01）：本单 cv v0.10.12，base 缺省取 main（cv 0.10.7），出来的包 192 页是 0.10.7 原样、
    只有补跑的 9 页是 0.10.12，标签却写 cv0.10.12；没重跑的 01:61 钉按新列号迁过，套在旧产物上就「钉没生效」。"""
    if spec.get("kind") != "rerun" or not (spec.get("steps") or {}).get("from"):
        return None
    pages = str(spec.get("pages") or "all")
    if pages == "all" or pages.startswith("auto"):
        return None
    want = str(spec.get("cv_ref") or "").lstrip("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", want):
        return None
    book, base = spec.get("book"), spec.get("base") or "main"
    if not book:
        return None
    try:
        from ..datastore import packs as P
        label = P.main_label(book) if base == "main" else base
        if not label:
            return None
        man = P.pack_manifest(book, label)
        have = str(man.get("cv_version") or "")
    except BaseException as e:  # noqa: BLE001 —— 没配工作区（SystemExit）、连不上都放过
        print(f"提示：没核铺底包 {book}/{base} 的 cv 版本（{str(e)[:120]}）", file=sys.stderr)
        return None
    shown = f"{base}（{label}）" if base == "main" else label
    if have and have != want:
        return (f"按页补跑的铺底包 {book}/{shown} 是 cv {have} 出的，本单 cv {want}："
                f"没重跑的页会原样留着 {have} 的产物、包名却写 {want}；请用 --base 指定同版本的整册包")
    # 包标签版本对得上，但包本身是并页存的混版本包（存包时纯净性记了 code_mixed）：标签管不住没重跑的页（CV0 12-02，
    # 殿本 91／99 铺 0.7.116 main 只从头重跑几页、存成 cv0.10.21 包）。出路是 --fresh（这几页整页从头跑、不铺底）或整册重跑。
    mixed = (man.get("purity") or {}).get("code_mixed") or {}
    if mixed:
        bits = "、".join(f"{s} {n} 页" for s, n in list(mixed.items())[:6])
        return (f"按页补跑的铺底包 {book}/{shown} 标签是 cv {have or '?'}，但存包时记了混版本（{bits} 的产物不是这版代码出的）："
                f"从 {spec['steps']['from']} 起只补几页，其余页仍是别的版本；请改用 --fresh（这几页整页从头跑、不铺底）或整册重跑")
    return None


def _central_rev() -> int | None:
    """中心库当前 rev（进指纹，册配置改了的单不被判重复）；连不上返回 None 并提示（退回旧指纹，要重跑就加 --again）。"""
    try:
        from ..datastore.connect import connect
        from ..datastore.importer import current_rev
        with connect() as conn, conn.cursor() as cur:
            return int(current_rev(cur))
    except BaseException as e:  # noqa: BLE001 —— SystemExit（没配连库）也接住
        print(f"⚠ 取不到中心库 rev（{type(e).__name__}），指纹不含册配置版本；只改了册配置的单请加 --again", file=sys.stderr)
        return None


def _cmd_machine(a, db) -> None:
    """机器注册表：register／report 从 stdin 读 JSON（执行机 guji-register 调用），其余看板与管理。"""
    from . import store as MS
    from .store_d1 import MachineConflict, MachineTableMissing, MachineUnknown
    try:
        _cmd_machine_inner(a, db, MS, MachineConflict, MachineUnknown)
    except MachineTableMissing as e:
        sys.exit(f"✗ {e}")


def _cmd_machine_inner(a, db, MS, MachineConflict, MachineUnknown) -> None:
    ma = a.machine_action
    if ma in ("register", "report"):
        m = json.load(sys.stdin)
        try:
            if ma == "register":
                db(MS.machine_register, m)
                print(f"已登记 {m.get('id')}")
            else:
                db(MS.machine_report, m)
                print(f"已上报 {m.get('id')}")
        except MachineConflict as e:
            print(f"✗ {e} 已被别的机器（别的 uuid）登记，本机拒起", file=sys.stderr)
            sys.exit(3)
        except MachineUnknown as e:
            print(f"✗ {e} 未登记，或 uuid 不符：先 register", file=sys.stderr)
            sys.exit(4)
        except ValueError as e:
            sys.exit(f"✗ {e}")
    elif ma == "ls":
        rows = db(MS.machine_ls)
        for m in rows:
            if a.online and not m["online"]:
                continue
            pol = m["pool"] + ("" if m["enabled"] else "·排空")
            print(f"{'●' if m['online'] else '○'} {m['id']:<16} {pol:<10} {m['provider'] or '-':<10} "
                  f"{m['cpu_cores'] or '?'}核/{m['mem_gb'] or '?'}G  盘余 {m['disk_free_gb'] or '?'}G  "
                  f"cv {m['cv_version'] or '?'}  gm {m['manager_version'] or '?'}"
                  + (f"/准备段 {m['prep_manager_version']}" if m.get("prep_manager_version") and m["prep_manager_version"] != m["manager_version"] else "")
                  + f"  "
                  f"最近 {_fmt_time(m['seen_at'])}" + (f"  备注 {m['note']}" if m.get("note") else ""))
        if not rows:
            print("（machine 表是空的：还没有机器登记）")
    elif ma == "show":
        m = db(MS.machine_show, a.id)
        if m is None:
            sys.exit(f"✗ 没有机器 {a.id}")
        if a.json:
            print(json.dumps(m, ensure_ascii=False, default=str, indent=2))
        else:
            for k in ("id", "env_kind", "provider", "pool", "enabled", "cpu_cores", "mem_gb", "disk_gb", "disk_free_gb",
                      "gpu", "os", "python_ver", "torch_ver", "sklearn_ver", "ml_deps", "cv_version", "manager_version", "bootstrap_ver", "caps",
                      "registered_at", "seen_at", "note"):
                print(f"{k:<16} {m.get(k)}")
            print(f"{'收尾结果':<16} {m.get('attempts') or '（无）'}")
    elif ma == "unbackoff":
        print("已解除退避" if db(MS.machine_unbackoff, a.id) else f"✗ 没有机器 {a.id}")
    elif ma in ("set", "drain", "undrain", "retire"):
        kw = {}
        if ma == "set":
            kw = {"pool": a.pool, "note": a.note}
        elif ma == "drain":
            kw = {"enabled": 0}
        elif ma == "undrain":
            kw = {"enabled": 1}
        else:
            from datetime import datetime, timezone
            kw = {"enabled": 0, "note": f"[retired {datetime.now(timezone.utc):%Y-%m-%dT%H:%MZ}] {a.why}"}
        if all(v is None for v in kw.values()):
            sys.exit("✗ 没有要改的（--pool／--note）")
        print("已改" if db(MS.machine_set, a.id, **kw) else f"✗ 没有机器 {a.id}")


def cmd_job(a) -> None:
    act = a.job_action
    if act == "submit":
        try:
            raw = _spec_from_args(a)
            if not (raw.get("ws_glob") or raw.get("ws_repo") or (raw.get("bench") or {}).get("book")):
                sys.exit("✗ 没说是哪本书：请给 --book-id <书 ID>（或 --ws-repo、spec 里写 ws_glob）。"
                         "缺省不再指向殿本，漏给会把别的书的单子跑到殿本上（殿本写 --book-id 96mid1ogzk）")
            if getattr(a, "manager_min", None):
                raw["manager_min"] = a.manager_min
            if getattr(a, "manager_pin", None):
                raw["manager_pin"] = a.manager_pin
            if not getattr(a, "no_book_check", False):
                from .book_check import check as _book_check
                bad = _book_check(raw, default_glob=SP.DEFAULT_WS_GLOB)
                if bad:
                    sys.exit(f"✗ {bad}（确定要交加 --no-book-check）")
            from .pin_min import raise_manager_min as _pin_min
            _pin_min(raw)               # 钉的字形库清单带排除名单（min_manager）→ 抬 manager_min，旧执行机不领（GM2 12-22）
            from .cv_manager_min import raise_for_cv as _cv_min
            _cv_min(raw)                # 钉的 cv 版本要求更高的 manager（如 cv≥0.12.13 要 manager≥0.8.80，表在 cv_manager_min.py）
            if getattr(a, "dispatch_only", False):
                raw["dispatch_only"] = True    # 只要派单：领单侧不把它降给自领机（不进指纹）
            from .auto_pages import resolve as _auto_pages
            _auto_pages(raw)            # 缺省只重放受影响的页（用户 11-20 定）；--pages all 整册
            if raw.get("db_rev") is None:
                rev = _central_rev()
                if rev is not None:
                    raw["db_rev"] = rev
            spec = SP.normalize(raw)
        except SP.SpecError as e:
            sys.exit(f"✗ {e}")
        if not getattr(a, "no_base_check", False):
            bad = _base_missing(spec) or _base_cv_mismatch(spec) or _pack_name_taken(spec)
            if bad:
                sys.exit(f"✗ {bad}（确定要交加 --no-base-check）")
        if not getattr(a, "no_base_check", False):
            warn = _base_cv_warn(spec)
            if warn:
                print(warn, file=sys.stderr)
            warn = _pin_empty_warn(spec)
            if warn:
                print(warn, file=sys.stderr)
            warn = _reuse_warn(spec)
            if warn:
                print(warn, file=sys.stderr)
        if not getattr(a, "no_precheck", False):
            from . import submit_gate as SG
            if getattr(a, "waive_seg_fix", False):
                os.environ["GUJI_SEG_FIX_WAIVE"] = "1"
            if getattr(a, "waive_layout", None):
                spec.setdefault("waivers", {})["layout"] = {"by": _actor(), "why": str(a.waive_layout)}
            g = SG.check(spec)
            if spec.get("kind") == "bench":
                for gb in (SG.bench_params_check(spec), SG.bench_gold_check(spec)):
                    g.warnings += gb.warnings
                    g.problems += gb.problems
            text = SG.render(g, str(spec.get("book") or ""))
            if g.problems:          # 细节随退出信息走（submit-round 逐册收的是退出信息）
                sys.exit(f"{text}\n✗ 对版预检不过，没交（修好再交；确定要交加 --no-precheck）")
            if text:
                print(text, file=sys.stderr)
            from . import submit_light as SL
            from .. import __version__ as _mv
            spec["submitted_with"] = {"manager": _mv, "by": _actor(),     # 查「谁用哪版交的」（12-22 #30517 查不出）；不进指纹
                                      "session": os.environ.get("GUJI_SESSION_ID") or os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID") or None}
            if getattr(a, "waive_old_decisions", None):      # 谁、什么理由豁免，记进单子（协调者 12-22：以后查得到）
                spec.setdefault("waivers", {})["old_decisions"] = {"by": _actor(), "why": str(a.waive_old_decisions)}
            if getattr(a, "waive_no_geom", None):
                spec.setdefault("waivers", {})["no_geom"] = {"by": _actor(), "why": str(a.waive_no_geom)}
            _lp, _ln = SL.check(spec, waive_old_cv=getattr(a, "waive_old_cv", False),
                                      waive_no_geom=getattr(a, "waive_no_geom", None),
                                      waive_old_decisions=getattr(a, "waive_old_decisions", False),
                                      allow_noforce_replay=getattr(a, "allow_noforce_replay", None))
            for _n in _ln:
                print(f"⚠ {_n}", file=sys.stderr)
            if _lp:
                sys.exit("✗ 交单预检不过，没交：\n" + "\n".join(f"  - {x}" for x in _lp)
                         + "\n（确定要交加 --no-precheck）")
        if spec.get("params") and spec.get("book"):
            # 单子 params 覆盖了书层没写的键：交单时提示（不拦，CV0 12-01）；交单机读不到书层就不提示，执行方会再核、记进结果
            from . import params_note as PN
            ls = PN.local_layers(spec["book"])
            if ls is not None:
                miss = PN.not_in_book(spec["params"], ls)
                if miss:
                    print(PN.message(spec["book"], miss), file=sys.stderr)
        merged, db0 = None, None
        if not (getattr(a, "again", False) or getattr(a, "after", None) or getattr(a, "dry_run", False)
                or getattr(a, "no_merge_pages", False)):
            from . import merge_pages as MP
            if MP.eligible(spec):
                spec, merged = MP.merge_into_queued(db0 := S.DB(), S, spec, by=_actor(strict=True))
        h = SP.spec_hash(spec)
        if a.dry_run:
            print(json.dumps(spec, ensure_ascii=False, indent=1))
            print("指纹", h)
            return
        db = db0 if merged is not None else S.DB()
        row = db(S.submit, spec, h, by=_actor(strict=True), why=spec.get("why"), priority=submit_priority(a),
                 depends_on=a.after, again=a.again)
        if merged:
            print(f"⇢ 并入排队中的 #{merged['id']}：页号 {merged['old_pages']} → {merged['new_pages']}"
                  f"（同书零碎单页合并成一单；不想合加 --no-merge-pages）")
        if row["status"] == "duplicate":
            print(f"= #{row['id']} 与 #{row['duplicate_of']}（{row['dup_status']}）同一配置，不另跑；"
                  f"看结果：guji job show {row['duplicate_of']}（确要再跑加 --again）")
        else:
            print(f"已排队 #{row['id']}：{SP.summary(spec)}；看进展：guji job show {row['id']}")
            if row.get("superseded"):
                print(f"（同册同类同起步步骤的 {row['superseded']} 张旧「拦下」单已标成「已被新单取代」）")
            try:        # 空闲执行方不再刷新看板，交单时补一次，新单才会出现在后台表里
                from . import board
                board.publish(db, force=True)
            except Exception:       # noqa: BLE001 —— 看板写不上不影响交单
                pass
        return
    if act == "submit-round":
        from . import round_submit as _rs
        def _one(argv):
            p = argparse.ArgumentParser()
            fill(p)
            cmd_job(p.parse_args(["submit", *argv]))
        sys.exit(_rs.main(a, run_one=_one))
    if act == "precheck" and getattr(a, "book_id", None):     # 按中心库做交单同款对版预检（不读本机工作区）
        from .submit_gate import main_central
        sys.exit(main_central(a))
    if act == "precheck":
        from .precheck import main as _precheck
        sys.exit(_precheck(a))
    if act == "stats":
        from .stats import main as _stats
        sys.exit(_stats(a))
    db = S.DB()
    if act == "init":
        db(S.init)
        print("jobs schema 已就绪")
    elif act == "ls":
        status = a.status.split(",") if a.status else (None if a.all else None)
        rows = db(S.list_jobs, status=status, book=a.book, book_id=a.book_id, limit=a.limit, mine=S.who() if a.mine else None)
        if not a.all and not a.status:
            rows = [r for r in rows if r["status"] in SP.ACTIVE] + \
                   [r for r in rows if r["status"] not in SP.ACTIVE][:10]
        if a.json:
            print(json.dumps(rows, ensure_ascii=False, default=str, indent=1))
            return
        live = db(S.live_workers)
        ws = [w for w in db(S.workers) if w["online"]]
        idle = sum(1 for w in ws if w["state"] == "idle")
        print(f"排队 {db(S.queue_depth)} 条，在跑 {len(live)} 条" +
              (f"（{'、'.join(sorted({w['worker'] for w in live}))}）" if live else "") +
              f"；执行方在线 {len(ws)} 个（空闲 {idle}）")
        for r in rows:
            print(_line(r))
    elif act == "show":
        j = db(S.detail, a.id)
        if j is None:
            sys.exit(f"✗ 没有 #{a.id}")
        if getattr(a, "result", None):
            hit = [r for r in j["results"] if r["name"] == a.result and (r.get("data") or {}).get("text") is not None]
            if not hit:
                sys.exit(f"✗ #{a.id} 没有带 text 的结果「{a.result}」（有：{'、'.join(sorted({r['name'] for r in j['results']}))}）")
            sys.stdout.write(hit[-1]["data"]["text"])
            return
        if a.items:
            from . import items as bench_items
            parts, partial = [], []
            for r in j["results"]:
                d = r.get("data") or {}
                if "items_head" not in d:
                    continue
                txt, full = bench_items.unpack(d)
                parts.append(txt)
                if not full:
                    partial.append(f"{r['name']}（{d.get('items_total')} 行只存了前 {txt.count(chr(10))} 行）")
            out = "".join(parts)
            if a.items == "-":
                sys.stdout.write(out)
            else:
                Path(a.items).write_text(out, encoding="utf-8")
            if partial:
                print("⚠ 不全：" + "；".join(partial) + "（v0.7.78 前的单超 200 KB 只存了开头）", file=sys.stderr)
            return
        if a.json:
            print(json.dumps(j, ensure_ascii=False, default=str, indent=1))
            return
        print(_line(j))
        if j.get("why"):
            print("为什么：", j["why"])
        if j.get("progress") and j["status"] == "running":
            print("进展：", j["progress"])
        if j.get("error"):
            print("错误：", j["error"])
        if j["status"] in _FAILED and j["attempts_rows"]:
            last = j["attempts_rows"][-1]
            keys = _log_key_lines(last.get("log_tail") or "")
            if keys:
                print("日志要点：\n  " + "\n  ".join(keys))
            print(f"看日志：guji_jobs show {j['id']} --log（第 {last['n']} 次领单的尾巴，执行方 {last['worker']}；"
                  f"完整日志只在执行方机器上）")
        print("定义：", json.dumps(j["spec"], ensure_ascii=False))
        for t in j["attempts_rows"]:
            print(f"  第{t['n']}次 {t['worker']} {t.get('session') or ''} {_fmt_time(t['started_at'])}"
                  f"→{_fmt_time(t['finished_at'])} {t['outcome'] or '在跑'} 心跳 {_fmt_time(t['heartbeat_at'])}")
        for e in j["events"]:
            secs = f" {e['secs']:.0f}s" if e.get("secs") else ""
            print(f"  {_fmt_time(e['at'])} {e['level']:<5} {e['stage'] or '':<8} {e['msg']}{secs}")
        for r in j["results"]:
            d = r.get("data") or {}
            brief = {k: v for k, v in d.items() if k not in ("items_head", "items_gz", "report")}
            extra = (d.get("report_head", "")[:600] or d.get("tail", "")[-600:]
                     or json.dumps(brief, ensure_ascii=False)[:4000])
            print(f"  结果 {r['kind']} {r['name']} {r.get('location') or ''}\n    " + extra.replace("\n", "\n    "))
        if a.log and j["attempts_rows"]:
            print("── 日志尾巴 ──\n" + (j["attempts_rows"][-1].get("log_tail") or ""))
    elif act == "wait":
        t0 = time.time()
        while True:
            j = db(S.get, a.id)
            if j is None:
                sys.exit(f"✗ 没有 #{a.id}")
            if j["status"] == "duplicate":
                a.id = j["duplicate_of"]
                continue
            if j["status"] not in SP.ACTIVE:
                print(_line(j))
                sys.exit(0 if j["status"] == "succeeded" else 1)
            if a.timeout and time.time() - t0 > a.timeout:
                print(_line(j))
                sys.exit(2)
            time.sleep(60)
    elif act == "board":
        from . import board
        t = board.publish(db, force=True, dry=a.dry_run, min_age=0)
        if t is None:
            sys.exit("✗ 看板没写成（连库失败或中心库还没有 progress schema）")
        if a.dry_run:
            for r in t["rows"]:
                print(f"#{r['id']:<4} {r['status']:<4} {r['bookid']:<10} {r['book']:<6} {r['elapsed']:<8} {r['eta']:<14} {r['config']}")
        print(f"{'（只看，没写）' if a.dry_run else '已写入 progress.metric jobs/board'}：共 {len(t['rows'])} 行")
    elif act == "selfcheck":
        sys.exit(_selfcheck())
    elif act == "update":
        rc = _update_self()
        _secrets_line(force=True)
        sys.exit(rc)
    elif act == "reap":
        done = db(S.reap)
        for jid, st in done:
            print(f"收回 #{jid} → {st}")
        print(f"共收回 {len(done)} 条")
    elif act == "workers":
        rows = db(S.workers)
        for w in rows:
            if not (w["online"] or a.all):
                continue
            st = {"idle": "空闲", "busy": f"在跑 #{w['job_id']}", "stopped": "已停"}[w["state"]] if w["online"] or \
                w["state"] == "stopped" else "离线"
            print(f"{'●' if w['online'] else '○'} {w['name']:<14} {st:<10} 领过 {w['done']} 条  "
                  f"上线 {_fmt_time(w['started_at'])}  最近 {_fmt_time(w['seen_at'])}  runner {w.get('runner') or '?'}"
                  f"  {w.get('session') or ''}" + (f"\n    ⚠ {w['note']}" if w["online"] and w.get("note") else ""))
        if not any(w["online"] for w in rows):
            print("（没有在线的执行方）")
    elif act == "machine":
        _cmd_machine(a, db)
    elif act == "cancel":
        j = db(S.get, a.id)
        by = _cancel_actor(a.why, running=bool(j and j.get("status") == "running"))
        print(db(S.cancel, a.id, by))
    elif act == "set-min":
        from . import spec as _spec_mod
        n = _spec_mod.version_n(a.version)
        print("已改" if db(S.set_manager_min, a.id, a.version, n, _actor()) else "✗ 只有排队中的能改最低版本")
    elif act == "bump":
        print("已改" if db(S.bump, a.id, a.priority, _actor()) else "✗ 只有排队中的能改优先级")
    elif act == "retry":
        j = db(S.get, a.id)
        sp = (j or {}).get("spec")
        if isinstance(sp, str):
            try:
                sp = json.loads(sp)
            except ValueError:
                sp = None
        ds = ((sp or {}).get("bench") or {}).get("dataset") if isinstance(sp, dict) else None
        if isinstance(ds, str) and SP.is_short_sha(ds):
            sys.exit(f"✗ #{a.id} 的 bench.dataset 是缩写 sha {ds!r}，执行方取不到，重排也会再 blocked："
                     "git rev-parse 展开成 40 位后重新 submit")
        print("已重新排队" if db(S.retry, a.id, _actor()) else "✗ 只有失败、拦下、取消的能重排")
    elif act == "guard":
        from . import guard as GD
        say = lambda m: print(m, flush=True)  # noqa: E731
        if a.ensure_only:
            print("执行方" + ("已在跑" if GD.ensure(a.idle, say) == "running" else "已起"))
        else:
            GD.guard(a.minutes, a.idle, say)
    elif act == "run-one-wait":
        _secrets_line()
        sys.exit(_run_one_wait(a.id, a.minutes))
    elif act == "run-one" and a.detach:
        _require_worker_name()
        _secrets_line(a.id)                   # 子进程继承本进程环境，先取最新密钥
        sys.exit(_run_one_detach(a.id, a.token))
    elif act == "run-one":
        _require_worker_name()
        _secrets_line(a.id)
        from .runner import work
        n = work(once=True, only=a.id, token=a.token, say=lambda m: print(m, flush=True))
        if not n:
            why = []
            try:
                why = S.DB()(S.why_unclaimable, a.id)
            except (Exception, SystemExit) as e:  # noqa: BLE001 —— 查不到原因（含连不上库）也要退出码 3
                why = [f"（查原因失败：{type(e).__name__}）"]
            why = why or ["库里条件都满足但没领到：多半是本机自检没过（缺 ML 依赖／字体／磁盘），见上面的『不领 #…』一行"]
            print(f"#{a.id} 没领到：" + "；".join(why), flush=True)
            try:
                S.DB()(S.event, a.id, None, "dispatch", f"派单 run-one 没领到（{S.who()}）：" + "；".join(why), level="warn")
            except (Exception, SystemExit):  # noqa: BLE001
                pass
            sys.exit(3)
    elif act == "work":
        from .runner import work
        work(once=a.once, only=a.id, idle_minutes=a.idle, kinds=a.kinds.split(",") if a.kinds else None,
             dry=a.dry_run, say=lambda m: print(m, flush=True))


def _secrets_line(jid: int | None = None, force: bool = False) -> None:
    """派单模式的取密钥：每个命令是新进程，领单前取一次（10 分钟内取过就只用本地已有的 origin/main 重导），打一行有/无，
    给了单号就写进该单的事件记录（派单机也能统计）。取不到只告警，不拦单、不打印值。"""
    try:
        from .secrets_age import refresh_throttled
        _res, note = refresh_throttled(force=force)
        print(f"密钥仓：{note}", flush=True)
        if jid is not None:
            try:
                S.DB()(S.event, jid, None, "secrets", f"密钥仓（{S.who()}）：{note}", level="info" if _res.get("owner") else "warn")
            except (Exception, SystemExit):  # noqa: BLE001
                pass
    except Exception as e:  # noqa: BLE001
        print(f"密钥仓刷新没跑成（{type(e).__name__}）", flush=True)


def _rebuild_tools_missing() -> list[str]:
    """页图从源件现做要的外部工具（datastore/sources.py）：ddjvu、djvused（djvulibre-bin）、pdfimages（poppler-utils）。"""
    import shutil
    return [t for t in ("ddjvu", "djvused", "pdfimages") if shutil.which(t) is None]


def _try_install_rebuild_tools() -> bool:
    """root 且有 apt-get 才自动装（限时 300 秒，先 apt-get update），否则不动，由调用方报「装不上」。"""
    import os
    import shutil
    import subprocess
    if os.geteuid() != 0 or not shutil.which("apt-get"):
        return False
    try:
        r = subprocess.run("apt-get update -qq && apt-get install -y -qq djvulibre-bin poppler-utils", shell=True, capture_output=True, text=True, timeout=300)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _selfcheck() -> int:
    """给「重新启用的机器」核现状用，不清盘、不补装依赖；只有文意编码器分片缺时跑一次 `guji model fetch`（只下模型文件，与领单前的闸同）。
    查：manager 版本、管线 venv 的依赖版本（缺什么）、文意 L2 编码器能否加载、盘余对 MIN_FREE_GB、可用内存。"""
    from . import runner as R
    from .. import __version__ as ver
    bad = []
    print(f"manager {ver}  python {sys.executable}", flush=True)
    py = str(R.VENV / "bin" / "python")
    rc, out = R._run_bounded([py, "-c", R._ml_probe_src()], 60)
    if rc:
        print(f"管线 venv 的 python 跑不了（{R.VENV}）：{out[-200:]}", flush=True)
        bad.append("venv")
    else:
        vers = dict(t.split("=", 1) for t in out.split() if "=" in t)
        miss = [t for t in out.split() if "=" not in t]
        print(f"依赖：{' '.join(f'{k}={v}' for k, v in vers.items()) or '（无）'}；缺：{' '.join(miss) or '无'}", flush=True)
        if miss:
            bad.append("缺依赖")
        name, rev = R.CTX_ENCODER
        rc, out = R._run_bounded([py, "-c", R._encoder_probe_src(name, rev, True)], R.ML_INSTALL_TIMEOUT_S)
        last = (out.strip().splitlines() or [""])[-1]
        if rc == 0 and last.startswith("FAIL ") and "无分片" in last:
            # 新容器没有 ctx_siku 分片：领单前的闸会 `guji model fetch`，自检也补一次（只下模型文件，不清盘不装依赖），免得首次自检必红
            guji = R.VENV / "bin" / "guji"
            if guji.exists():
                rc2, out2 = R._run_bounded([str(guji), "model", "fetch"], R.ML_INSTALL_TIMEOUT_S)
                print(f"本机无 ctx_siku 分片，已跑 guji model fetch：rc {rc2} {out2[-120:]}", flush=True)
                rc, out = R._run_bounded([py, "-c", R._encoder_probe_src(name, rev, True)], R.ML_INSTALL_TIMEOUT_S)
                last = (out.strip().splitlines() or [""])[-1]
        ok = rc == 0 and (last in ("OK", "SKIP") or last.startswith("OK_DIR "))
        print(f"文意 L2 编码器 {name}：{last or f'rc {rc}'}（{'可加载' if ok else '加载不了'}）", flush=True)
        if not ok:
            bad.append("L2")
    try:
        same = R._seed().resolve() == R.SEED.resolve()
    except OSError:
        same = False
    print(f"cv 检出：管线 venv 实际 import 的是 {R._seed()}，种子目录 {R.SEED}（{'同一份' if same else '不是同一份：装机装错目录，按重建处理'}）", flush=True)
    if not same and not os.environ.get("GUJI_JOBS_SEED"):
        bad.append("cv目录")        # 12-28 cc-C-9：装机时 -e 装了 /home/user/open-guji-cv，自动合并 dev 后跑单用了 dev 版 cv（#32215、#32297）
    miss_tools = _rebuild_tools_missing()
    if miss_tools:
        print(f"页图现做要的工具缺：{' '.join(miss_tools)}（djvulibre-bin 给 ddjvu／djvused，poppler-utils 给 pdfimages）", flush=True)
        if _try_install_rebuild_tools():
            miss_tools = _rebuild_tools_missing()
        print("  已自动装上" if not miss_tools else f"  装不上，仍缺 {' '.join(miss_tools)}：这台机器不能从源件现做页图（guji source restore／页图被删的册会报缺图），请 apt 装 djvulibre-bin poppler-utils", flush=True)
        if miss_tools:
            bad.append("页图现做工具")
    else:
        print("页图现做工具：ddjvu、djvused、pdfimages 都在", flush=True)
    try:
        import zlib
        import PIL
        print(f"编码库：Pillow {PIL.__version__}  zlib {zlib.ZLIB_VERSION}（现做页图要与登记的 sha 逐字节一致，版本须与 cc-B／cc-C 验过的一致）", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"编码库版本读不到（{type(e).__name__}）", flush=True)
    free = R._free_gb()
    print(f"盘余 {free:.1f} GB（下限 {R.MIN_FREE_GB:g}）", flush=True)
    if free < R.MIN_FREE_GB:
        bad.append("盘")
    print(f"可用内存 {R._resources().get('mem_avail_mb')} MB", flush=True)
    from .secrets_age import warning as _sec_warn
    w = _sec_warn()
    print(f"密钥仓：{w or '不落后（≤1 天）'}", flush=True)          # 只告警，不算没过
    print("自检：" + ("全部通过" if not bad else "没过：" + "、".join(bad)), flush=True)
    return 1 if bad else 0


def _managed_version() -> str:
    """磁盘上那份 manager 现在是哪个版本（新起一个进程读，当前进程载入的是旧代码）。"""
    import subprocess
    try:
        r = subprocess.run([sys.executable, "-c", "import guji_manager;print(guji_manager.__version__)"],
                           capture_output=True, text=True, timeout=60)
        return r.stdout.strip() or "?"
    except (OSError, subprocess.SubprocessError):
        return "?"


def _update_self(quiet: bool = False) -> int:
    """派单模式的执行机不跑空闲轮询，没人自更新：这里补上。受管检出（ensure_manager 那份）落后 origin/main 或 runner 落后
    origin/dev 才动；已是最新就什么都不做。返回 0＝已最新或更新成功，1＝想更新但拉不动。"""
    from . import runner as R
    from .. import __version__ as cur
    try:
        outdated = R._runner_outdated() if R.RUNNER_ROOT.joinpath(".git").exists() else R._manager_outdated()
        if not outdated and R.RUNNER_ROOT.joinpath(".git").exists():
            outdated = R._manager_outdated()
    except Exception as e:  # noqa: BLE001 —— 判不了就不更新，不拦派单
        print(f"判过期失败（{type(e).__name__}），不更新", flush=True)
        return 0
    if not outdated:
        if not quiet:
            print(f"已是最新（本进程 manager {cur}）", flush=True)
        return 0
    busy = _busy_run_ones()
    if busy:           # 本机还有单在跑：别把它用着的 cv 检出快进走（#32027／#32028 的成因之一），等它收尾下一轮再更新
        print(f"本机 {', '.join('#' + str(x) for x in busy)} 还在跑，这轮不更新 cv／manager 检出，等收尾后再更新", flush=True)
        return 0
    ok = R._refresh_runner()
    new = _managed_version()
    print(f"更新{'成功' if ok else '失败（拉不动，保持原样）'}：manager {cur} → 磁盘上现在是 {new}", flush=True)
    return 0 if ok else 1


def _wait_note(jid: int, what: str, t: float) -> None:
    """每次 run-one-wait 的开始／返回时刻追加写 HOME/wait-log.jsonl（并带距上一次返回的间隔）：整机重启后与资源采样一起读，
    看断机是不是落在两次 wait 之间（会话空档，12-22 #30966／#30978 的线索）。写不下就算了。"""
    try:
        from .runner import HOME
        from . import res_log as RL
        f = HOME / "wait-log.jsonl"
        rec = {"t": round(t, 1), "job": jid, "what": what, "boot": RL.boot_id()}
        if what == "start":
            try:
                last = [json.loads(x) for x in f.read_text().splitlines()[-40:] if x.strip()]
                prev = [r for r in last if r.get("what") == "end" and r.get("job") == jid and r.get("boot") == rec["boot"]]
                if prev:
                    rec["gap_s"] = round(t - prev[-1]["t"], 1)
            except (OSError, ValueError):
                pass
        RL.append(f, rec)
    except Exception:  # noqa: BLE001 —— 只是观测
        pass


def _run_one_files(jid: int):
    from .runner import HOME
    HOME.mkdir(parents=True, exist_ok=True)
    return HOME / f"run-one-{jid}.log", HOME / f"run-one-{jid}.pid"


def _busy_run_ones() -> list[int]:
    """本机上还活着的 `guji job run-one` 的单号（HOME/run-one-<号>.pid 里的进程还在）。"""
    from .runner import HOME
    out: list[int] = []
    for f in sorted(HOME.glob("run-one-*.pid")):
        try:
            jid = int(f.stem.split("-")[-1])
            pid = int(f.read_text().strip())
        except (OSError, ValueError):
            continue
        if _is_run_one(pid, jid, f):
            out.append(jid)
        else:                  # 残留：进程已没了，或 pid 被别的进程占了（容器里 pid 会复用）。清掉并记一行，别再拦更新（cc-B-33 #30678）
            try:
                f.unlink()
                print(f"清掉残留 {f.name}（pid {pid} 已不是 #{jid} 的 run-one）", flush=True)
            except OSError:
                pass
    return out


def _proc_start_ts(pid: int) -> float | None:
    """进程起始时间（epoch 秒）：/proc/<pid>/stat 的 starttime（第 22 项）＋开机时刻；读不到返回 None。"""
    try:
        tail = Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[-1].split()
        ticks = int(tail[19])
        btime = next(int(l.split()[1]) for l in Path("/proc/stat").read_text().splitlines() if l.startswith("btime "))
        return btime + ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, StopIteration):
        return None


def _is_run_one(pid: int, jid: int, pidfile: Path | None = None) -> bool:
    """pid 活着，命令行里确实是 `run-one <jid>`，且进程不是在 pid 文件写好之后才起的（pid 被别的进程复用不算）。
    读不到命令行／起始时间就只看前者（cc-B-33：12-22 的 run-one-30678.pid 里的 3722 被开机后的 bash 循环占了）。"""
    if not _alive(pid):
        return False
    if pidfile is not None:
        st, t0 = _proc_start_ts(pid), None
        try:
            t0 = pidfile.stat().st_mtime
        except OSError:
            pass
        if st is not None and t0 is not None and st > t0 + 5:
            return False
    try:
        argv = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except OSError:
        return True
    return b"run-one" in argv and str(jid).encode() in argv


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:                                   # 僵尸进程（已退出未被收）不算活
        return Path(f"/proc/{pid}/stat").read_text().split(") ")[-1][0] != "Z"
    except OSError:
        return True


def _run_one_detach(jid: int, token: str | None) -> int:
    """后台起 `guji job run-one`（新会话组、输出进日志），立刻返回；前台命令超时被杀也不会带走它。"""
    import subprocess
    log, pidf = _run_one_files(jid)
    _update_self(quiet=True)                 # 起前先更新到最新：派单模式没有空闲轮询自更新（子进程是更新后才起的，载入新代码）
    if pidf.exists():
        try:
            if _is_run_one(int(pidf.read_text().strip()), jid):
                print(f"#{jid} 的 run-one 已在后台跑（pid {pidf.read_text().strip()}），用 run-one-wait 守", flush=True)
                return 0
        except ValueError:
            pass
    from shutil import which
    import shlex
    import time
    # 不依赖 PATH 里的 guji（cc-B-53 等机没有这个命令，只能 python -m）：一律用当前解释器起 guji_manager.jobs
    argv = [sys.executable, "-m", "guji_manager.jobs", "run-one", str(jid)] + (["--token", token] if token else [])
    wait_s = float(os.environ.get("GUJI_RUNONE_START_WAIT_S") or 25)

    def started() -> bool:
        """进程活着且日志里已有执行方上线（或已打出领不到的结论）才算起来了。"""
        t_end = time.time() + wait_s
        while time.time() < t_end:
            txt = log.read_text(errors="replace") if log.exists() else ""
            if pidf.exists():
                try:
                    alive = _alive(int(pidf.read_text().strip()))
                except ValueError:
                    alive = False
            else:
                alive = False
            if alive and ("上线" in txt or "领到" in txt):
                return True
            if "没领到" in txt:                      # 已经有结论（领不到）：进程退出也算起来过，交给 wait 报 3
                return True
            if pidf.exists() and not alive and txt:
                return False
            if pidf.exists() and not alive and time.time() > t_end - wait_s + 3:
                return False                         # 进程已死（3 秒后还没写出一个字也算死了）
            time.sleep(0.5)
        # 到时进程还活着：算起来了。启动检查（升级、查中心库、磁盘下限、补装依赖）可能比窗口慢，日志里暂时没「上线」很正常；
        # 把活着的进程当失败再起一个，会让同一张单有两个进程（0.8.69/70 在 cc-B-53 #30311 的隐患）
        try:
            return pidf.exists() and _alive(int(pidf.read_text().strip()))
        except ValueError:
            return False
    # 第一招：Popen 新会话组；第二招：setsid -f ＋ nohup（脱离更彻底，防会话收尾时按进程树清理）
    with log.open("w") as f:
        p = subprocess.Popen(argv, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    pidf.write_text(str(p.pid))
    ok = started()
    how = "Popen 新会话组"
    if not ok and which("setsid"):
        try:                                         # 第二招前先确认第一招的进程已不在：不留两个进程同时跑一张单
            old_pid = int(pidf.read_text().strip()) if pidf.exists() else 0
        except ValueError:
            old_pid = 0
        if old_pid and _alive(old_pid):
            os.kill(old_pid, 15)
            time.sleep(1)
        how = "setsid -f ＋ nohup"
        pidf.unlink(missing_ok=True)
        cmd = f"echo $$ > {shlex.quote(str(pidf))}; exec nohup {shlex.join(argv)} >> {shlex.quote(str(log))} 2>&1 < /dev/null"
        with log.open("a") as f:
            f.write("\n--- 第一招起不来，改 setsid -f ＋ nohup 重起 ---\n")
        subprocess.run(["setsid", "-f", "sh", "-c", cmd], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=20)
        ok = started()
    if not ok:
        txt = log.read_text(errors="replace")[-800:] if log.exists() else ""
        print(f"#{jid} run-one 后台起不来（两种方式都试了）。日志 {log} 末尾：\n{txt or '（空）'}\n"
              f"→ 请改用前台：guji job run-one {jid} --token …（会占前台，注意 400 秒时限），并把本条原样报给 GM2", flush=True)
        return 1
    pid = pidf.read_text().strip() if pidf.exists() else "?"
    txt = log.read_text(errors="replace") if log.exists() else ""
    if "没领到" in txt and pid.isdigit():
        # 日志里刚出现「没领到」时子进程常还差几毫秒才退出（echo 之后、exit 之前）：等它退出再判，别在这几毫秒里报成「已在后台起」
        # （12-23 两次在 main 合并后的 CI 上偶发 assert 0 == 3：慢机器上这几毫秒被拉长）
        for _ in range(50):
            if not _alive(int(pid)):
                break
            time.sleep(0.1)
        txt = log.read_text(errors="replace") if log.exists() else txt
    if "没领到" in txt and not _alive(int(pid) if pid.isdigit() else -1):
        # 子进程很快以 3 退出＝这单领不到（别的机器占着、同册互斥、条件不符）：把原因原样带回、退出码 3，不报「起不来」
        print("\n".join(txt.strip().splitlines()[-4:]), flush=True)
        return 3
    print(f"#{jid} run-one 已在后台起（{how}，pid {pid}，日志 {log}）。接着循环调 guji job run-one-wait {jid}，退出码 10 就再调，其余退出码才是结果", flush=True)
    return 0


def _run_one_wait(jid: int, minutes: float) -> int:
    """守到 run-one 退出或到时。10＝还在跑（再调一次）；0／1＝单成功／没成功；3＝没领到；11＝没找到这次 run-one。"""
    import time
    log, pidf = _run_one_files(jid)
    if not pidf.exists():
        print(f"没找到 #{jid} 的 run-one（先 guji job run-one {jid} --detach）", flush=True)
        return 11
    try:
        pid = int(pidf.read_text().strip())
    except ValueError:
        return 11
    cap = float(os.environ.get("GUJI_RUNONE_WAIT_MAX_MIN") or 8)       # 云会话前台命令有时限（实测 ~400 s 被杀、600 s 转后台），单次等待不许顶到
    if minutes > cap:
        print(f"--minutes {minutes:g} 超过上限 {cap:g}，按 {cap:g} 分钟算（单次不顶会话前台时限；到时返回 10 再调即可）", flush=True)
        minutes = cap
    t_start = time.time()
    t_end = t_start + max(1.0, minutes * 60)
    _wait_note(jid, "start", t_start)
    try:
        while _alive(pid) and time.time() < t_end:
            time.sleep(max(0.05, min(2.0, t_end - time.time())))
    finally:
        _wait_note(jid, "end", time.time())
    tail = ""
    if log.exists():
        lines = log.read_text(errors="replace").splitlines()
        tail = "\n".join(lines[-4:])
    if _alive(pid):
        print(f"#{jid} 还在跑（run-one pid {pid}）。最近日志：\n{tail}\n→ 再调一次 guji job run-one-wait {jid}", flush=True)
        return 10
    print(f"#{jid} run-one 已退出。最近日志：\n{tail}", flush=True)
    if "没领到" in tail:
        return 3
    from . import store as S
    try:
        j = S.DB()(S.get, jid)
    except (Exception, SystemExit):  # noqa: BLE001
        return 1
    st = (j or {}).get("status")
    print(f"#{jid} 状态：{st}", flush=True)
    return 0 if st == "succeeded" else 1


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="guji_jobs", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    fill(p)
    cmd_job(p.parse_args(argv))


#: 并进 `guji` 的子命令（同插件接口 `guji.commands`；cv 侧由 `cli_v2.MANAGER_CLI_MODULES` 登记，拆分 P1）
COMMANDS = {"job": (add_parser, cmd_job)}
