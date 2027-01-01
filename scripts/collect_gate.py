# -*- coding: utf-8 -*-
"""收单前的票号闸（CV0 12-07，止住 blob.open-guji.com 重复下载）。

事故：12-06 17Z–12-07 10Z collect-all 每 30 分钟一轮、每本书一台 runner，跨轮缓存（每本 4–8 GB，五本合计远超
仓库 10 GB 缓存上限）互相挤掉，加上 17Z–02:38Z 每轮失败不存缓存，多数 job 恢复不到缓存，就从空目录 ``guji db pull``
整拉一遍（每次约 8.9 万张刻例图），约 770 万次 GET、130 GB 打到 R2。而这些轮大多根本没有新票。

做法（同 land-web 的「票号没变整本跳过」）：缓存之外另存一份很小的闸状态（``COLLECT_GATE_DIR``，缺省 ~/.collect-gate，
actions/cache 单独接力，不会被大缓存挤掉）：上一轮跑通后的读票游标（``reports/_collect/inbox_cursor/<书ID>.json``）＋整跑时间。
闸状态 12-07 下午改用 artifact 接力（``fetch`` 取本仓最近一份 ``collect-gate-<书ID>``）：实测小缓存也被大缓存挤掉（GitHub 按最久未用先删）。
本轮开工前只读一次中心库收件箱该书最大票号：游标没有欠收的册、最大票号不超过游标、距上次整跑不到 ``COLLECT_GATE_HOURS``
（缺省 6）小时，就整本跳过——不恢复大缓存、不拉库、不对账。手动 only／full／collect_dry 不走闸。

用法：
  python scripts/collect_gate.py fetch <书ID>     # 取本仓最近一份闸状态 artifact 解到闸目录（取不到就算没有）
  中心库 archived_book 登记过的书（整本归档）check 一律 skip=true，--bypass（手动／全量／演练）也一样。
  python scripts/collect_gate.py check <书ID>     # 往 $GITHUB_OUTPUT 写 skip=true/false，并打印原因
  python scripts/collect_gate.py mark  <书ID> --ws-root ~/ws   # 跑通后把游标抄进闸状态
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path


def gate_dir() -> Path:
    return Path(os.environ.get("COLLECT_GATE_DIR") or Path.home() / ".collect-gate")


def max_seq(book: str) -> int | None:
    """中心库网站收件箱该书精校票的最大 seq（一次小查询）；读不到返回 None＝不跳过。"""
    try:
        from guji_manager.datastore.d1conn import connect
        c = connect("main")
        row = c.execute("select max(seq) from web_inbox where kind='cellreview' and book = ?", (book,)).fetchone()
        top = int(row[0] or 0) if row else 0
        # 12-13 起网站精校票存 text_decision（seq 加了 BALLOT_SEQ_BASE，与 fetch 同口径）
        from guji_manager.feedback.web_inbox import BALLOT_TOPS_SQL, ballot_tops
        return max(top, ballot_tops(c.execute(BALLOT_TOPS_SQL).fetchall()).get(book, 0))
    except Exception as e:  # noqa: BLE001 —— 闸只是省流量，读不到就照跑
        print(f"[collect-gate] 读不到 {book} 最大票号（{type(e).__name__}: {str(e)[:200]}），照跑", flush=True)
        return None


def decide(state: dict | None, top: int | None, now: dt.datetime, hours: float) -> str:
    """非空＝跳过（原因）；空＝照跑。"""
    if top is None or not isinstance(state, dict):
        return ""
    cur = state.get("cursor") or {}
    seq = cur.get("seq")
    if not isinstance(seq, int) or cur.get("pending"):
        return ""
    try:
        last = dt.datetime.fromisoformat(str(state.get("full")))
    except ValueError:
        return ""
    if (now - last).total_seconds() >= hours * 3600:
        return ""
    if top > seq:
        return ""
    return f"没有新票（最大票号 {top} ≤ 游标 {seq}，没有欠收的册，上次整跑 {last:%m-%d %H:%MZ}）"


def stale(state: dict | None, top: int | None, now: dt.datetime, hours: float) -> str:
    """收单停摆告警（12-24 殿本收单连败 6 小时没人发现）：有票等着收（最大票号＞游标，或有欠收的册），而上次跑通（state.full）已超 ``hours`` 小时。
    非空＝告警文字；空＝正常。没有闸状态（取不到、第一轮）不告警——那种情形无从比较。"""
    if top is None or not isinstance(state, dict):
        return ""
    cur = state.get("cursor") or {}
    seq = cur.get("seq")
    try:
        last = dt.datetime.fromisoformat(str(state.get("full")))
    except ValueError:
        return ""
    waiting = cur.get("pending") or (isinstance(seq, int) and top > seq)
    age = (now - last).total_seconds() / 3600
    if waiting and age >= hours:
        return f"上次跑通 {last:%m-%d %H:%MZ}（{age:.1f} 小时前），期间有票没收完（最大票号 {top}，游标 {seq}，欠收 {cur.get('pending') or '无'}）"
    return ""


def load(book: str) -> dict | None:
    try:
        d = json.loads((gate_dir() / f"{book}.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def archived_why(book: str) -> str:
    """非空＝这本书已整本归档（中心库 archived_book 有登记），整本跳过；手动、全量、演练也跳过。"""
    try:
        from guji_manager.datastore import archived
        from guji_manager.datastore.d1conn import connect
        c = connect("main")
        rec = archived.load(c).get(book)
        return archived.skip_reason(rec, archived.new_tickets(rec, c)) if rec else ""
    except (Exception, SystemExit) as e:  # noqa: BLE001 —— 读不到照跑
        print(f"[collect-gate] 读不到归档登记（{type(e).__name__}: {str(e)[:200]}），照跑", flush=True)
        return ""


def git_why(book: str) -> str:
    """非空＝这本书以书仓为真源（中心库 db_meta 有 git_ws:<书>）：Actions 里没有它的书仓，读不到账，整本跳过；手动、全量、演练也跳过。"""
    from guji_manager.datastore import archived, gitmode
    if gitmode.actions_ready():        # 配了书仓令牌：克隆书仓带着跑（collect_all.ensure_workspace），不跳
        return ""
    return archived.GIT_SKIP_WHY if book in archived.git_books() else ""


def _emit(lines: str) -> None:
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(lines)


def cmd_check(book: str, bypass: bool = False) -> int:
    why = archived_why(book) or git_why(book)
    if why:
        print(f"[collect-gate] {book}：{why}", flush=True)
        _emit("skip=true\n")
        return 0
    if bypass:
        print("手动／全量／演练：不走票号闸", flush=True)
        _emit("skip=false\n")
        return 0
    hours = float(os.environ.get("COLLECT_GATE_HOURS") or 6)
    top = max_seq(book)
    why = decide(load(book), top, dt.datetime.now(dt.timezone.utc), hours)
    print(f"[collect-gate] {book}：" + (f"跳过，{why}" if why else f"照跑（最大票号 {top}）"), flush=True)
    alarm = stale(load(book), top, dt.datetime.now(dt.timezone.utc), float(os.environ.get("COLLECT_STALE_HOURS") or 4))
    if alarm:
        print(f"::error title=收单停摆 {book}::{alarm}", flush=True)
    _emit(f"skip={'true' if why else 'false'}\n" + (f"stale=true\nstale_msg={alarm}\n" if alarm else ""))
    return 0


def cmd_mark(book: str, ws_root: Path) -> int:
    curs = sorted(ws_root.glob(f"*/reports/_collect/inbox_cursor/{book}.json"))
    if not curs:
        print(f"[collect-gate] {book}：工作区里没有读票游标，不记闸状态（下轮照跑）", flush=True)
        return 0
    try:
        cur = json.loads(curs[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print(f"[collect-gate] {book}：游标读坏，不记", flush=True)
        return 0
    d = gate_dir()
    d.mkdir(parents=True, exist_ok=True)
    st = {"cursor": cur, "full": dt.datetime.now(dt.timezone.utc).isoformat()}
    (d / f"{book}.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    print(f"[collect-gate] {book}：记下游标 seq {cur.get('seq')}、欠收 {cur.get('pending') or '无'}", flush=True)
    return 0


def cmd_fetch(book: str) -> int:
    """取本仓最近一份 ``collect-gate-<书ID>`` artifact 解到闸目录；任何失败都只打印、返回 0（没有状态＝照跑）。"""
    import io
    import subprocess
    import zipfile
    repo = os.environ.get("GITHUB_REPOSITORY") or "open-guji/guji-manager"
    try:
        r = subprocess.run(["gh", "api", f"repos/{repo}/actions/artifacts?name=collect-gate-{book}&per_page=10",
                            "--jq", "[.artifacts[]|select(.expired|not)]|sort_by(.created_at)|last|.id // empty"],
                           capture_output=True, text=True, timeout=60)
        aid = r.stdout.strip()
        if r.returncode or not aid:
            print(f"[collect-gate] {book}：没有闸状态 artifact（{(r.stderr or '').strip()[:150]}）", flush=True)
            return 0
        z = subprocess.run(["gh", "api", f"repos/{repo}/actions/artifacts/{aid}/zip"], capture_output=True, timeout=120)
        if z.returncode:
            print(f"[collect-gate] {book}：取 artifact {aid} 失败（{z.stderr[:150]!r}）", flush=True)
            return 0
        d = gate_dir()
        d.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(z.stdout)) as zf:
            data = zf.read(f"{book}.json")
        json.loads(data)
        (d / f"{book}.json").write_bytes(data)
        print(f"[collect-gate] {book}：取到闸状态 artifact {aid}", flush=True)
    except Exception as e:  # noqa: BLE001 —— 闸只是省流量，取不到就照跑
        print(f"[collect-gate] {book}：取闸状态失败（{type(e).__name__}: {str(e)[:150]}）", flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["fetch", "check", "mark"])
    ap.add_argument("book")
    ap.add_argument("--ws-root", default=str(Path.home() / "ws"))
    ap.add_argument("--bypass", action="store_true", help="check：不走票号闸（手动／全量／演练）；归档书照样跳过")
    a = ap.parse_args(argv)
    if a.action == "fetch":
        return cmd_fetch(a.book)
    if a.action == "check":
        return cmd_check(a.book, a.bypass)
    return cmd_mark(a.book, Path(a.ws_root).expanduser())


if __name__ == "__main__":
    sys.exit(main())
