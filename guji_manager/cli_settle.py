"""`guji pending-settle`：待审条目对账——格已落定就把还开着的条目标 resolved，记裁定事件 id（清理计划 v2 步骤 2.2）。

    guji pending-settle -w <工作区> [--pull] [--apply] [--sync] [--json] [--rows <文件.tsv>]
    guji pending-settle --roots <目录> [--pull] [--apply] [--sync]      # 目录下各个中心库工作区都对一遍（执行方定时用）

缺省只算不写（列出要标的条目）。``--pull`` 先 ``guji db pull --only feedback/lists/pending/`` 拿到最新条目文件；
``--apply`` 才追加 resolved 版本到数据目录的 ``*.items.jsonl``；``--sync`` 再 ``db sync --only`` 推回中心库。
口径与细节见 ``review/settle_sync.py``：按 `(书, 册, u)` 配、复审格要「裁定晚于复审开出」才关、落定口径只认 `feedback/levels.py`。
定时跑：只在 GM4 收单侧 collect-all.yml 的『待审对账』步跑（12-27 起；原执行方环境变量 GUJI_PENDING_SETTLE_S 已撤，不再读）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

PEND = "feedback/lists/pending/"
UID = "feedback/uid/"          # 身份账：text_pack_gate 要核书文格的 u 与账现行 u，读不到账真跑按「u 未检」停


def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("pending-settle", help="待审条目对账：格已落定的开着条目标 resolved（按 书/册/u 配，复审格晚于复审开出才关）")
    p.add_argument("-w", "--workspace", default=None, help="工作区（含 workspace.yaml）；不给读 GUJI_WORKSPACE")
    p.add_argument("--roots", default=None, help="目录：其下各层一级子目录里的中心库工作区都对一遍（和 -w 二选一）")
    p.add_argument("--pull", action="store_true", help="先 db pull --only 条目目录")
    p.add_argument("--apply", action="store_true", help="真写（缺省只算不写）")
    p.add_argument("--sync", action="store_true", help="写完 db sync --only 条目目录（要 --apply）")
    p.add_argument("--json", action="store_true")
    p.add_argument("--rows", default=None, help="把明细写成 TSV")
    p.add_argument("--force-window", action="store_true", dest="force_window",
                   help="已删除（固定分钟写库窗口 12-28 取消，由写库锁取代）；带上会报错")
    p.add_argument("--cells", default=None, help="只对账这些格（空格/逗号分隔的『页:列:格』，不带册前缀；或 @文件 每行一个）")
    p.add_argument("--vol", default=None, help="只对账这一册（如 04；可逗号分隔）")
    p.add_argument("--batch", default=None, help="只收落定事件 id 含这个批次名的（如 kx-cong85-1223）")
    p.add_argument("--by", default=None, help="记在条目上的操作者（缺省 settle-sync）")
    p.add_argument("--report-no-live-cell", action="store_true",
                   help="U3：报告格号已不在 live book-text 里的 open 条目（只读干跑，默认安全）")
    p.add_argument("--withdraw-no-live-cell", action="store_true",
                   help="U3：撤下格号已不在 live book-text 里的 open 条目（写 withdraw_reason=no_live_cell 与 pack_sha；缺失/空册跳过）")


def _cells_arg(v: str | None) -> set[str] | None:
    if not v:
        return None
    txt = Path(v[1:]).read_text(encoding="utf-8") if v.startswith("@") else v
    return {c.strip().split(":", 1)[-1] if c.count(":") >= 3 else c.strip() for c in txt.replace(",", " ").split()} - {""}


def _vols_arg(v: str | None) -> set[str] | None:
    return {x.strip() for x in v.split(",") if x.strip()} if v else None


def uid_paths_for_open_vols(data: Path, only_vols: set[str] | None = None) -> list[str]:
    """有开着待审卡的册 → 要拉的身份账文件（册名各写法都列；不存在的前缀拉不到东西）。没开着卡的册不拉，大书省时间。"""
    from .review import pending_items as P
    from .review.settle_sync import pending_files
    from .text_pack_gate import _vol_names
    want = {v.lstrip("0") for v in only_vols} if only_vols is not None else None
    vols: set[str] = set()
    for f in pending_files(data):
        ch = f.name.split(".", 1)[0]
        if want is not None and ch.lstrip("0") not in want:
            continue
        try:
            s = P.ItemStore.open(data, f.parent.name, ch)
            if any(r.get("state") == "open" for r in s.items.values()):
                vols.add(ch)
        except Exception:  # noqa: BLE001 —— 条目读不了就当有开着卡，宁多拉
            vols.add(ch)
    return sorted({f"{UID}{n}.jsonl" for v in vols for n in _vol_names(v)})


def _one(ws_dir: Path, a, conn) -> dict:
    from .datastore.workcopy import data_dir
    from .land import db_only
    from .review import settle_sync as S
    from ._cv import central_marker
    ws = str((central_marker(ws_dir) or {}).get("ws") or "")
    if not ws:
        raise SystemExit(f"✗ {ws_dir} 不是中心库工作区（没有中心库标记）")
    if a.pull and db_only(ws_dir, "pull", [PEND]):
        raise SystemExit(f"✗ {ws_dir}：db pull --only {PEND} 失败")
    if a.pull:      # 身份账只拉有开着卡的册（text_pack_gate 用）；拉不到不在这里停，对应册真跑时按「u 未检」停
        paths = uid_paths_for_open_vols(data_dir(ws_dir), _vols_arg(a.vol))
        if paths and db_only(ws_dir, "pull", paths):
            print(f"⚠ {ws_dir}：身份账拉取失败，有开着卡的册按「u 未检」停", file=sys.stderr)
    if a.apply and not S.CLOSE_RULE_LIVE:
        print(S.CLOSE_RULE_REFUSAL, file=sys.stderr)
        sys.exit(S.REFUSED_EXIT)            # 77：「已拒绝」单独的退出码，settle_step 不当跳过
    if a.apply or getattr(a, "withdraw_no_live_cell", False):
        from .cli_db import _write_lock_guard      # 直连库写必须过写库锁（和 db push/sync、收单、land-web 同一套；12-28 补，原来只有已删的固定窗口）
        _write_lock_guard(ws_dir, "settle", False)
    if a.apply and getattr(a, "force_window", False):
        raise SystemExit("✗ --force-window 已删除（固定分钟写库窗口 12-28 取消，早已缺省关闭、由写库锁取代）：去掉这个参数再跑")
    res = S.sync_workspace(
        conn, ws, data_dir(ws_dir), apply=a.apply, by=a.by or S.BY,
        only_cells=_cells_arg(a.cells), only_vols=_vols_arg(a.vol), only_batch=a.batch,
        report_no_live_cell=bool(getattr(a, "report_no_live_cell", False)),
        withdraw_no_live_cell=bool(getattr(a, "withdraw_no_live_cell", False)),
    )
    res["ws"] = ws
    given = _cells_arg(a.cells)
    if given is not None:        # 命不中不能静悄悄：给了几格、命中几格、没命中的为什么（GM4 12-23 殿本 9 张复审卡）
        closed = {str(r["cell"]) for r in res["rows"]}
        kept = {str(r["cell"]): r for r in res.get("not_closed", [])}
        res["cells_report"] = {"given": len(given), "closed": len(closed & given),
                               "open_not_closed": len(set(kept) & given),
                               "no_open_card": sorted(given - closed - set(kept)),
                               "why": {c: kept[c]["why"] for c in sorted(set(kept) & given)}}
    if res.get("pack_held"):      # 书文没跟上现行 main 包的册（text_pack_gate）：卡留着，对上了下一趟自动补结；列在运行记录里
        print(f"⏸ {ws}: 书文与现行 main 包对不上或未检，本轮跳过 {len(res['pack_held'])} 册（{'、'.join(x['vol'] for x in res['pack_held'])}），共 {sum(x['n'] for x in res['pack_held'])} 张卡未结案", file=sys.stderr)
    if res.get("u_held"):         # 整册放行后 u 对不上的格逐格不结案（text_pack_gate），等 u 对上再补
        print(f"⏸ {ws}: 书文 u 与身份账不同的格本轮不结案：" + "；".join(f"册{x['vol']} {x['n']} 张{('（已停 %d 天%s）' % (x['days'], '，超 7 天' if x['days'] >= 7 else '')) if x.get('days') is not None else '（天数不明）'}" for x in res["u_held"]), file=sys.stderr)
    if res.get("basis_held"):     # 关卡依据不够（settle_sync._hold_no_basis）
        by_why: dict = {}
        for x in res["basis_held"]:
            by_why[x["why"]] = by_why.get(x["why"], 0) + 1
        print(f"⏸ {ws}: 关卡依据不够、不结案 {len(res['basis_held'])} 张（" + "；".join(f"{k} {n}" for k, n in sorted(by_why.items())) + "）", file=sys.stderr)
    if res.get("skipped_dirs"):
        print(f"::warning title=待审条目目录名不是书 id::{ws}: pending/{'、'.join(res['skipped_dirs'])}/ 已跳过（旧 bug 留下，应迁到书 id 目录或删掉）", file=sys.stderr, flush=True)
    if (a.apply or getattr(a, "withdraw_no_live_cell", False)) and a.sync and db_only(ws_dir, "sync", [PEND]):
        raise SystemExit(f"✗ {ws_dir}：db sync --only {PEND} 失败（条目已写到本机，重跑 --sync 即可）")
    return res


def cmd_pending_settle(a) -> int:
    from .datastore.connect import connect
    from . import dbconfig
    if a.sync and not (a.apply or getattr(a, "withdraw_no_live_cell", False)):
        sys.exit("✗ --sync 要和 --apply 或 --withdraw-no-live-cell 一起")
    dbconfig.apply_env()
    os.environ.setdefault("GUJI_ACTOR", "pending-settle")      # db sync 要有操作人（imports.actor）
    os.environ.setdefault("GUJI_ACTOR", "pending-settle")      # db sync 要有操作人（imports.actor）
    if a.roots:
        from .uid.checku_report import find_workspaces
        dirs = list(sorted(find_workspaces([a.roots]).items()))
    else:
        w = a.workspace or os.environ.get("GUJI_WORKSPACE")
        if not w:
            sys.exit("✗ 要 -w <工作区> 或 --roots <目录>")
        dirs = [("", Path(w).expanduser().resolve())]
    conn = connect()
    allrows, out = [], []
    locked: list[str] = []
    for _, d in dirs:
        try:
            r = _one(d, a, conn)
        except SystemExit as e:
            if e.code != 75:                      # 只有写库锁的「临时失败」只跳这一本；别的错照旧整轮停
                raise
            locked.append(str(d))                 # 别人持锁：只跳这本书、其余照跑，下一轮再来，写进运行记录（12-28，协调者定：不整轮失败也不静默）
            print(f"⏭ 写库锁：{d} 本轮跳过（别人持锁），下一轮再对账", file=sys.stderr)
            continue
        out.append(r)
        allrows += r["rows"]
        if not a.json:
            nlc = r.get("no_live_cell")
            nlc_msg = ""
            if nlc is not None:
                n_stale = len(nlc.get("stale_cell_addr") or [])
                nlc_msg = (
                    f"；no_live_cell 发现 {nlc['found']}、已撤下 {nlc['withdrawn']}"
                    + (f"、stale_cell_addr（活 u/a/b 后缀，未撤）{n_stale}" if n_stale else "")
                    + (f"（缺失/空册跳过 {len(nlc['skipped_vols'])} 册：{'、'.join(nlc['skipped_vols'][:10])}）" if nlc["skipped_vols"] else "")
                )
            print(f"{r['ws']}：条目文件 {r['files']}，开着 {r['open']}，"
                  f"{'已标' if a.apply else '待标'} resolved {r['resolved']}（其中复审格 {r['recheck_resolved']}），"
                  f"复审格有裁定、但裁定不晚于复审开出，保持开着 {r['recheck_kept']}"
                  + (f"，复审 AI 未放行保持开着 {r['recheck_ai_held']}" if r.get("recheck_ai_held") else "")
                  + (f"；不关卡：非字票 {r.get('kept_nochar_no_text', 0)}、新旧人裁不一致 {r.get('conflict_kept', 0)}、点名保护 {r.get('skip_list_kept', 0)}" if (r.get('kept_nochar_no_text') or r.get('conflict_kept') or r.get('skip_list_kept')) else "")
                  + (f"；请选定卡不关（旧裁定早于开卡）{r['ask_kept']}" if r.get("ask_kept") else "")
                  + nlc_msg
                  + (f"；{r['owner_ids_legacy']}" if r.get("owner_ids_legacy") else ""))
    for r in out:
        cr = r.get("cells_report")
        if cr and not a.json:
            print(f"  给了 {cr['given']} 格：关 {cr['closed']}、开着没关 {cr['open_not_closed']}、没有开着的卡 {len(cr['no_open_card'])}"
                  + ("".join(f"\n    {c}：{w}" for c, w in cr["why"].items())) + (f"\n    没有开着的卡：{'、'.join(cr['no_open_card'])}" if cr["no_open_card"] else ""))
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    if a.rows:
        cols = ["book", "vol", "cell", "u", "item", "event", "recheck"]
        Path(a.rows).write_text("\t".join(cols) + "\n" + "".join(
            "\t".join(str(r[c]) for c in cols) + "\n" for r in allrows), encoding="utf-8")
    if locked:
        print(f"写库锁跳过 {len(locked)} 本：{'、'.join(locked)}（其余 {len(out)} 本已对账）", file=sys.stderr)
        if not out:
            return 75                             # 一本都没跑成＝整轮临时失败，调用方（settle_step）当本轮跳过
    if not a.apply and not a.json and allrows:
        print("（只算不写；--apply 才标）")
    return 0


COMMANDS = {"pending-settle": (add_parser, cmd_pending_settle)}
