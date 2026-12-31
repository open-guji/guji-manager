"""直连中心库写入口必须登记：新增一个「连库＋INSERT/UPDATE/DELETE」的模块，要么过写库锁（引用 write_lock／_write_lock_guard），要么写明为什么不用锁（GM2 12-28，协调者令）。
漏登记就红，以后新增的漏不掉。"""
import re
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent / "guji_manager"
WRITE = re.compile(r"\b(INSERT\s+(OR\s+\w+\s+)?INTO|DELETE\s+FROM|UPDATE\s+\w+\s+SET)\b", re.I)
CONNECT = re.compile(r"datastore(\.connect)? import[^\n]*\b(connect|branch_conn|d1conn)|from \.+d1conn|import d1conn|from \.+jobs\.d1|_cv import[^\n]*connect|\bconnect\(\)")

# 必须过写库锁（改这批文件时要保持引用；锁判法在 write_lock.py／cli_db._write_lock_guard）
GUARDED = {"ops/renumber.py", "u_web_backfill.py"}      # u_web_backfill 的写入口是 uid/cli.py cmd_web_backfill（--write 过 _write_lock_guard）
# 不过写库锁，理由写明（锁只管全唐文、殿本的书文／裁定／待审；下列写的是别的表）
EXEMPT = {
    "datastore/importer.py": "db push/sync 的写入内核；锁在入口 cli_db._write_lock_guard",
    "cli_db.py": "git-register 只写 db_meta 的 git_ws 登记行，且先过 _write_lock_guard",
    "datastore/backup.py": "备份只读源库、写 R2",
    "datastore/branchcopy.py": "写实验分支，不写正式库",
    "bench/publish.py": "写 bench 结果表",
    "eval/group_progress.py": "写 progress_metric（看板）",
    "eval/read_progress.py": "写 progress_metric（看板）",
    "iterate/progress_rounds.py": "写 progress_*（看板）",
    "ops/progress_versions.py": "写 progress_*（看板）",
    "recompute/ledger.py": "写 recompute_* 表",
    "heartbeat.py": "写执行机心跳（任务库）",
    "jobs/perf_push.py": "写任务库性能表",
    "jobs/store.py": "写任务库（guji-jobs）",
}


def test_direct_db_writers_are_registered():
    found = set()
    for p in PKG.rglob("*.py"):
        s = p.read_text(encoding="utf-8")
        if WRITE.search(s) and CONNECT.search(s):
            found.add(p.relative_to(PKG).as_posix())
    unknown = sorted(found - GUARDED - set(EXEMPT))
    assert not unknown, ("新的直连库写入口没登记：" + "、".join(unknown)
                         + "。要么调 cli_db._write_lock_guard(<书 id 或工作区目录>, 'ops', dry_run)，要么写进本测试的 EXEMPT 并写明理由")
    assert "_write_lock_guard" in (PKG / "uid/cli.py").read_text(encoding="utf-8").split("def cmd_web_backfill")[1].split("\ndef ")[0], "u_web_backfill 的写入口 cmd_web_backfill 要过写库锁"
    for f in GUARDED - {"u_web_backfill.py"}:
        assert "write_lock" in (PKG / f).read_text(encoding="utf-8") or "_write_lock_guard" in (PKG / f).read_text(encoding="utf-8"), f"{f} 要过写库锁"
    stale = sorted((GUARDED | set(EXEMPT)) - found)
    assert not stale, "登记过但已不直连写库（删掉登记）：" + "、".join(stale)
