"""`guji job submit-round`：一轮整册交单的一条命令（12-12 GM2 痛点「交单靠手拼」）。

    guji job submit-round --book-id <书ID> --vols 01,02,05 --cv v0.10.63 --pin 0.7.146 --why "…" [--go]

对每一册拼好 `job submit` 的参数（--kind rerun --book <册> --book-id … --cv … --pages all，钉死或下限的 manager 版本、
批次名、优先级、why），逐册走和手交一样的路径（册名核对、base 核对、指纹判重）。缺省**干跑**（每册打印规整后的单子和指纹），
加 ``--go`` 才真交。单册失败不停整批，末尾汇总；``--ledger`` 给路径则把「册\\t种类\\t单号\\t时间」追加进去。
需要特殊选项（--from、--override、--params 等）时用 ``--extra "…"`` 原样追加给每册的 `job submit`。
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import re
import shlex
import sys

_VOL = re.compile(r"^[0-9A-Za-z_.-]{1,40}$")


def add_args(s: argparse.ArgumentParser) -> None:
    s.add_argument("--book-id", required=True, help="书 ID（必给，不缺省殿本）")
    s.add_argument("--vols", required=True, help="册号，逗号分隔（01,02,05），或每行一册的文件")
    s.add_argument("--cv", required=True, help="cv tag／分支／提交")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--pin", default=None, help="钉死执行方 manager 版本 X.Y.Z（只有恰好这一版才领；评测、重标要可复现时用）")
    g.add_argument("--manager-min", default=None, help="执行方 manager 版本下限 X.Y.Z")
    s.add_argument("--why", required=True, help="为什么跑、要回答什么问题（写进每张单）")
    s.add_argument("--ws-repo", default=None, help="书仓 owner/repo；缺省按 --book-id 查")
    s.add_argument("--pages", default="all", help="页集，缺省 all 整册")
    s.add_argument("--priority", type=int, default=None, help="越小越先；缺省走 jobs submit 的缺省（派单）")
    s.add_argument("--batch", default=None, help="批次名：整批跑完汇总通知一次")
    s.add_argument("--max", type=int, default=16, help="本次最多交几册（缺省 16，余下的下一批）")
    s.add_argument("--ledger", default=None, help="把「册\\t种类\\t单号\\t时间」追加进这个 TSV")
    s.add_argument("--extra", default="", help="原样追加给每册 `job submit` 的参数串，如 '--override {\"cv_version\":\"0.10.63\"} --again'")
    s.add_argument("--no-finish", action="store_true", help="不要跑单收尾自动检查并标 main（缺省整册单都带 --finish：对 main 做收轮检查，通过就自动标 main 并收尾）")
    s.add_argument("--go", action="store_true", help="真交；缺省干跑")


def read_vols(spec: str) -> list[str]:
    from pathlib import Path
    p = Path(spec)
    items = (l.split()[0] for l in p.read_text(encoding="utf-8").splitlines() if l.strip() and not l.lstrip().startswith("#")) \
        if p.is_file() else (x.strip() for x in spec.split(","))
    out = []
    for v in items:
        if not v:
            continue
        if not _VOL.match(v):
            raise SystemExit(f"✗ 册号不合规：{v!r}")
        if v not in out:
            out.append(v)
    if not out:
        raise SystemExit("✗ 册清单是空的")
    return out


def vol_argv(a, vol: str) -> list[str]:
    """某一册的 `job submit` 参数（不含 `job submit` 本身）。"""
    argv = ["--kind", "rerun", "--book", vol, "--book-id", a.book_id, "--cv", a.cv, "--pages", a.pages,
            *(["--priority", str(a.priority)] if a.priority is not None else []), "--why", a.why]
    if a.pin:
        argv += ["--manager-pin", a.pin]
    elif a.manager_min:
        argv += ["--manager-min", a.manager_min]
    if a.ws_repo:
        argv += ["--ws-repo", a.ws_repo]
    if a.batch:
        argv += ["--batch", a.batch]
    if a.pages == "all" and not getattr(a, "no_finish", False):
        argv += ["--finish"]            # 6、7 在跑单收尾自动做（用户 12-13）；局部页的包不能标 main，不带
    if not a.go:
        argv += ["--dry-run"]
    return argv + shlex.split(a.extra or "")


def main(a, run_one=None) -> int:
    """``run_one(argv)`` 由 jobs.cli 注入（走真的 `guji job submit`）、测试里替换。返回退出码（有册失败＝1）。"""
    vols = read_vols(a.vols)
    if len(vols) > a.max:
        print(f"· 共 {len(vols)} 册，本次只交前 {a.max} 册（--max），余下：{','.join(vols[a.max:])}")
        vols = vols[:a.max]
    if run_one is None:
        raise SystemExit("✗ 内部错误：没给 run_one（由 jobs.cli 注入，避免两个模块互相导入）")
    failed, rows = [], []
    for v in vols:
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                run_one(vol_argv(a, v))
            out, ok = buf.getvalue(), True
        except SystemExit as e:
            out, ok = buf.getvalue() + (str(e.code) if isinstance(e.code, str) else ""), e.code in (None, 0)
        print(f"── 册 {v} {'✓' if ok else '✗'}")
        print(out.rstrip())
        if not ok:
            failed.append(v)
            continue
        m = re.search(r"已排队 #(\d+)|并入排队中的 #(\d+)|= #(\d+) ", out)
        if a.go and m:
            rows.append((v, "rerun", next(g for g in m.groups() if g), dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")))
    if a.ledger and rows:
        from pathlib import Path
        p = Path(a.ledger)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.writelines("\t".join(r) + "\n" for r in rows)
    print(f"== {'已交' if a.go else '干跑'} {len(vols) - len(failed)}/{len(vols)} 册" + (f"；失败：{','.join(failed)}" if failed else "")
          + ("" if a.go else "；加 --go 才真交"))
    return 1 if failed else 0

