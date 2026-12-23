"""中心库副本的 glyph.db 三件事：指纹、导出、重建（``datastore.workcopy.GlyphHooks`` 的实现）。

datastore 在第 1 层，不 import 聚类；这里（第 4 层）把聚类层的函数装进去，供 ``guji db``、
``close-check`` 共用（原先的 ``guji store`` 0.6.0 已删）。"""
from __future__ import annotations

import os
from pathlib import Path


def _db_path(ws_dir: Path) -> Path:
    from .._cv import glyph_db_path, reset_workspace_override, set_workspace_override
    tok = set_workspace_override(str(ws_dir))
    try:
        return Path(glyph_db_path())
    finally:
        reset_workspace_override(tok)


def rebuild_db(ws_dir: Path, store: Path, db_path: Path, extras: list[Path] | None = None) -> dict:
    """同 ``guji glyph-db rebuild --no-replay --store <store>``；``extras`` 是借来的字形库（``datastore.workcopy.borrow_stores``）。

    ``extras`` 为 None（调用方没解析借库）而 workspace.yaml 配了借库时报错，免得静默重建成不带借库的库。"""
    import yaml
    from .._cv import assert_db_not_silently_empty, rebuild_from_store
    wcfg = yaml.safe_load((Path(ws_dir) / "workspace.yaml").read_text(encoding="utf-8")) or {}
    if extras is None and ((wcfg.get("glyph_lib") or {}).get("borrow")):
        raise SystemExit("workspace.yaml 配了 glyph_lib.borrow（借库），这条路径没解析借库；请用 guji db pull")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # 派生表示按 CPU 数多进程算，同 `glyph-db rebuild` 缺省（库内容与单进程逐行相同；新机器 `db pull`
    # 里这一步原是单进程，殿本约 160 s）
    jobs = os.cpu_count() or 1
    # 先建到旁边的临时文件，自检过了再换上（GM2 12-04 脉经）：cv 重建是先删旧库、再新建空库往里装，
    # 半途被打断（带 timeout 的 db sync 超时杀进程）就留下只有表结构的空库，状态里的指纹还是旧的；
    # 之后每次 sync／pull 都把这个空库导出、撞缩水闸。现在断了旧库原样还在。
    # 被 SIGKILL（timeout -9、关机）时 except 跑不到，会留下 .glyph.db.rebuild<旧 pid>（殿本上 GB 级）；
    # 每次重建先把这些旧临时库清掉（CV0 审 #1846）。
    for old in db_path.parent.glob(f".{db_path.name}.rebuild*"):
        old.unlink(missing_ok=True)
    part = db_path.with_name(f".{db_path.name}.rebuild{os.getpid()}")
    try:
        summary = (rebuild_from_store(store, part, extra_stores=list(extras), jobs=jobs) if extras
                   else rebuild_from_store(store, part, jobs=jobs))
        assert_db_not_silently_empty(part, store)
    except BaseException:
        _drop_sqlite_files(part)
        raise
    _drop_sqlite_files(db_path, main=False)   # 旧库留下的回滚日志不能挂到新库上（会被当热日志回滚进去）
    replace_with_retry(part, db_path)
    _drop_sqlite_files(part, main=False)
    return summary


def _is_busy_error(e: OSError) -> bool:
    """Windows 上文件被占用：WinError 32（共享冲突）、33（锁冲突）、5（拒绝访问，常是杀毒/索引刚扫过）。"""
    return isinstance(e, PermissionError) or getattr(e, "winerror", None) in (5, 32, 33)


def replace_with_retry(src, dst, *, tries: int = 8, delay: float = 0.5, sleep=None) -> None:
    """``os.replace``，遇 Windows 文件被占用（WinError 32 等）时先回收遗留 sqlite 连接、再有限重试。

    史記 743MB 库在 Windows 上 db pull 末步换名报 WinError 32（12-15 CV3）：自检连接对象还没被回收、
    或杀毒/索引正扫新文件。换名前 gc 一次让没关的 sqlite3 连接析构，之后按 0.5s 起指数退避最多试 ``tries`` 次
    （总等待约 1 分钟）；其他错误、或重试用尽，原样抛出。"""
    import gc
    import time
    sleep = sleep or time.sleep
    gc.collect()
    for i in range(tries):
        try:
            os.replace(src, dst)
            return
        except OSError as e:
            if not _is_busy_error(e) or i == tries - 1:
                raise
            gc.collect()
            sleep(min(delay * (2 ** i), 10.0))


def _drop_sqlite_files(db_path: Path, *, main: bool = True) -> None:
    """删掉一个 SQLite 库的旁文件（-journal、-wal、-shm）；``main`` 时连库文件本身一起删。"""
    for suf in ("-journal", "-wal", "-shm"):
        Path(f"{db_path}{suf}").unlink(missing_ok=True)
    if main:
        Path(db_path).unlink(missing_ok=True)


def export_db(db_path: Path, store: Path) -> dict:
    """同 ``guji glyph-db export``（``guji db push --with-glyph`` 导出账本用的同一个函数）。"""
    from .._cv import GlyphDB, export_store
    db = GlyphDB(db_path)
    try:
        return export_store(db, store)
    finally:
        db.close()


def export_signature(db: Path) -> str:
    """``<v1 哈希>:<evidence／撤例哈希>``。v1 部分是旧指纹（兼容状态里已记的旧值，见 workcopy ``fp_same``）；
    后一半把 admissions.evidence（含 level）和 evictions 算进去——只补 level 时 v1 不变，db push 判「没变」不导出，
    推库显示成功实际 0 变更（GM2 12-23 CV3 level 回写踩到）。"""
    v1 = _export_signature_v1(db)
    if not v1:
        return ""
    import hashlib
    import sqlite3
    h = hashlib.sha256()
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        for q in ("SELECT instance_id, provenance, evidence FROM admissions ORDER BY instance_id",
                  "SELECT instance_id, char, reason, at FROM evictions ORDER BY instance_id, at"):
            try:
                for row in c.execute(q):
                    h.update(repr(row).encode("utf-8"))
            except sqlite3.OperationalError:
                pass
    finally:
        c.close()
    return f"{v1}:{h.hexdigest()[:16]}"


def _export_signature_v1(db: Path) -> str:
    """glyph.db 里会导出成字形库账本的那部分内容的哈希（字体域不导出，也不算）；库不存在 → ""。

    「要不要先导出再比」靠它。不能用匹配器的库指纹（``glyph_match.db_fingerprint``）：只标了／撤了近似字、
    改了实例的 label／ids 时匹配器指纹不变，账本却要变，用它就会漏推。原是 ``scripts/glyph_store_sync.py``
    的 ``db_signature``（该脚本随 GUJI-611 退役）。"""
    import hashlib
    import sqlite3
    if not Path(db).exists():
        return ""
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    h = hashlib.sha256()
    try:
        fe = {r[0] for r in c.execute("SELECT edition_tag FROM sources WHERE kind='font'")}
        for q in ("SELECT e.instance_id, g.edition_tag, g.char FROM exemplars e "
                  "JOIN glyphs g USING(glyph_id) ORDER BY e.instance_id",
                  "SELECT instance_id, label, semantic, unicode_cp, ids, updated_at, "
                  "length(patch_png) FROM instances ORDER BY instance_id",
                  "SELECT instance_id, char, provenance, admitted_at FROM admissions ORDER BY instance_id",
                  "SELECT edition_tag, char, semantic, unicode_cp, ids, status, n_confirmed FROM glyphs "
                  "ORDER BY edition_tag, char",
                  "SELECT * FROM sources ORDER BY source_id"):
            for row in c.execute(q):
                if any(isinstance(v, str) and v in fe for v in row[:2]):
                    continue
                h.update(repr(row).encode("utf-8"))
        for q in ("SELECT key, value FROM meta WHERE key NOT LIKE 'font_manifest:%' ORDER BY key",
                  "SELECT instance_id, label, ids, note, created_at FROM approx_labels ORDER BY instance_id",
                  "SELECT instance_id, at FROM approx_clears ORDER BY instance_id, at"):
            try:
                for row in c.execute(q):
                    h.update(repr(row).encode("utf-8"))
            except sqlite3.OperationalError:
                pass                                # 旧库没有这张表
    finally:
        c.close()
    return h.hexdigest()


def foreign_glyph_db(ws_dir: Path) -> str | None:
    """设了 ``GUJI_GLYPH_DB`` 且指的不是本工作区自己的 glyph.db（如全唐文借四庫库跑批）时返回说明，否则 None。

    这时 ``db pull/sync`` 的重建、导出、回库都会落到那个库上：拿别的书的库重建、或把它导出成本书账本推上中心库
    （2026-11-18 全唐文开放行格回库前查出）。中心库读写一律用本书库。"""
    import os
    env = os.environ.get("GUJI_GLYPH_DB")
    if not env:
        return None
    os.environ.pop("GUJI_GLYPH_DB")
    try:
        own = _db_path(ws_dir)
    finally:
        os.environ["GUJI_GLYPH_DB"] = env
    if Path(env).expanduser().resolve() == Path(own).resolve():
        return None
    return (f"GUJI_GLYPH_DB={env} 不是本工作区的字形库（{own}）：中心库同步、回库只能用本书库，"
            f"先 unset GUJI_GLYPH_DB 再跑")


def glyph_hooks(ws_dir: Path):
    from .._cv import GlyphHooks
    bad = foreign_glyph_db(ws_dir)
    if bad:
        raise SystemExit("✗ " + bad)
    return GlyphHooks(fingerprint=export_signature, export=export_db, rebuild=rebuild_db,
                      db_path=_db_path(ws_dir))


