"""中心库备份与恢复演练（GUJI-611，设计第八节；2026-11-18 改为 D1 口径）。

    python -m guji_manager.datastore backup  [--keep-days 30]           # 每周：导全部表 → R2 backup/<日期>/
    python -m guji_manager.datastore restore-check --endpoint <实验分支名> [--date YYYY-MM-DD]
                                                                         # 恢复到一个实验分支（独立 D1 库）并逐表核对

D1 自带 Time Travel（30 天内任意时刻可回滚，第一道保险）；这里是第二道：库外的整库导出。

**导出**：对每张表按 rowid 分页 ``SELECT``（经 Worker ``/v1/sql``），每行一个 JSON 数组（按列序）写成 JSONL，
gzip 后各存一个文件；``manifest.json`` 记每张表的列、行数、哈希（各行 JSON 排序后的 sha256，与行的物理顺序无关）、
库版本 rev。D1 读没有快照：导出前后各读一次库版本，变了就只重导 changes 记到被改的表（changes、imports 只补新行），
最多 ``MAX_ROUNDS`` 轮；仍在被写就照样收尾，清单记 ``consistent: false`` 与起止 rev（D1 Time Travel 兜底）。

**流式**（2026-12-14，GM2 报 12-14 周备份 OOM：导出期间库一直在写，多轮补导把 changes／files／source_files／consumed／imports
整表留在内存里撑爆）：每张表边读边写进本机临时文件（不留整表在内存），哈希逐行累加，收尾时逐表流式 gzip；上传按片从文件读。
内存峰值与表大小无关。哈希口径（格式 3）：各行 JSON 的 sha256 当 256 位整数求和取模（与行序无关，不用排序、不用存行）；
格式 2 的旧备份（各行排序后整体 sha256）照样能 fetch／restore／check。
大文件原文（files.body_r2=1）不在表里，在正式桶 ``files/<sha256>``（内容寻址，只增不删），不另备份。

**恢复**：只许恢复到 main 以外的分支（``--endpoint`` 必给，是 main 就拒绝）。清掉目标库清单上的表，逐表分批插回，
再按同样口径重算行数与哈希，与清单逐表对。
"""

from __future__ import annotations

from .changes_tables import is_changes_table
import bisect
import gzip
import hashlib
import json
import shutil
import sys
import tempfile
import time
from array import array
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

MANIFEST = "manifest.json"
FORMAT = "guji-data-backup/3"
#: 还认得的旧格式（哈希口径不同：各行排序后整体 sha256）
FORMAT_V2 = "guji-data-backup/2"
FORMATS = (FORMAT, FORMAT_V2)
#: 导出期间库一直在写时最多导几轮（第一轮整导＋补导）；超过就收尾、清单记 consistent: false
MAX_ROUNDS = 4
_MOD = 1 << 256
#: 一页起步行数；一页回包超过 PAGE_BYTES 就减半
PAGE_ROWS = 2000
PAGE_BYTES = 16_000_000


def _tables(cur) -> list[str]:
    """要导出的表。`pending_live`（12-20）、`pending_vol_at`（12-21）是 pending_items 触发器维护的派生表（WITHOUT ROWID，没法按 rowid 分页），
    不导出：恢复时写回 pending_items，触发器自动重建。"""
    cur.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%%' "
                "AND name NOT LIKE '_cf_%%' AND name <> '_guard' AND name NOT IN ('pending_live', 'pending_vol_at') ORDER BY name")
    return [r[0] for r in cur.fetchall()]


def _columns(cur, t: str) -> list[str]:
    cur.execute("SELECT name FROM pragma_table_info(%s) ORDER BY cid", (t,))
    return [r[0] for r in cur.fetchall()]


def _line(row) -> bytes:
    from .d1sql import bindable
    return json.dumps([bindable(v) for v in row], ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _iter_rows(cur, t: str, cols: list[str], after: int = -1):
    """逐页读 ``rowid > after`` 的行，逐行给 (rowid, JSON 行)。一页回包太大就减半（不在内存里攒整表）。"""
    sel = ", ".join(f'"{c}"' for c in cols)
    from .d1conn import OperationalError
    last, n = after, (20 if t in ("files", "imports") else PAGE_ROWS)    # 这两张表单行可上 MB
    while True:
        try:
            cur.execute(f'SELECT rowid, {sel} FROM "{t}" WHERE rowid > %s ORDER BY rowid LIMIT %s', (last, n))
        except OperationalError:            # 回包太大 Worker 回 500：页减半再来
            if n == 1:
                raise
            n = max(1, n // 2)
            continue
        rows = cur.fetchall()
        if not rows:
            break
        size = 0
        for r in rows:
            b = _line(r[1:])
            size += len(b)
            yield r[0], b
        last = rows[-1][0]
        if size > PAGE_BYTES and n > 1:
            n = max(1, n // 2)
        if len(rows) < n:
            break


def _dump_rows(cur, t: str, cols: list[str], after: int = -1) -> list[tuple[int, bytes]]:
    """``rowid > after`` 的行：[(rowid, JSON 行)]（整表进内存，只给小表和测试用；导出走 ``_TableFile``）。"""
    return list(_iter_rows(cur, t, cols, after))


def _h(line: bytes) -> int:
    return int.from_bytes(hashlib.sha256(line).digest(), "big")


class _TableFile:
    """一张表的导出：行写进临时文件，行数与哈希（格式 3）逐行累加。``track``（只追加的表）另记每行的 rowid 与文件偏移，
    补导时从某 rowid 起截掉尾巴（减掉那几行的哈希）再接着写。"""

    def __init__(self, path: Path, track: bool):
        self.path, self.track = path, track
        self.f = open(path, "w+b")  # noqa: SIM115  跨多轮补导一直开着，drop／finish 里关
        self.n, self.acc = 0, 0
        self.rowids, self.offs = array("q"), array("q")

    def add(self, rowid: int, line: bytes) -> None:
        if self.track:
            self.rowids.append(rowid)
            self.offs.append(self.f.tell())
        self.f.write(line + b"\n")
        self.n += 1
        self.acc = (self.acc + _h(line)) % _MOD

    def last_rowid(self) -> int:
        return self.rowids[-1] if self.rowids else -1

    def truncate_after(self, keep: int) -> None:
        """只留 rowid ≤ keep 的行。"""
        i = bisect.bisect_right(self.rowids, keep)
        if i >= len(self.rowids):
            return
        off = self.offs[i]
        self.f.flush()
        self.f.seek(off)
        for line in self.f:
            self.n -= 1
            self.acc = (self.acc - _h(line.rstrip(b"\n"))) % _MOD
        self.f.truncate(off)
        self.f.seek(0, 2)
        del self.rowids[i:]
        del self.offs[i:]

    def fill(self, cur, t: str, cols: list[str], after: int = -1) -> None:
        for rowid, b in _iter_rows(cur, t, cols, after):
            self.add(rowid, b)

    def drop(self) -> None:
        self.f.close()
        self.path.unlink(missing_ok=True)

    def finish(self, gz_path: Path) -> int:
        """流式压成 gz，删掉明文；回明文字节数。"""
        self.f.flush()
        size = self.f.tell()
        self.f.seek(0)
        with gzip.GzipFile(gz_path, "wb", compresslevel=6, mtime=0) as gz:
            shutil.copyfileobj(self.f, gz, 1 << 20)
        self.drop()
        return size

    def digest(self) -> str:
        return f"{self.acc:064x}"


def _join(rows: list[tuple[int, bytes]]) -> bytes:
    return b"\n".join(b for _, b in rows) + (b"\n" if rows else b"")


def _dump_table(cur, t: str, cols: list[str]) -> bytes:
    return _join(_dump_rows(cur, t, cols))


def _digest(data: bytes) -> tuple[int, str]:
    """格式 2 的口径（各行排序后整体 sha256），只给旧备份核对用。"""
    lines = data.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    lines.sort()
    return len(lines), hashlib.sha256(b"\n".join(lines)).hexdigest()


def _digest_rows(lines) -> tuple[int, str]:
    """格式 3 的口径：行数、各行 sha256 之和（模 2^256）。``lines`` 可以是生成器，不进内存。"""
    n, acc = 0, 0
    for b in lines:
        n += 1
        acc = (acc + _h(b)) % _MOD
    return n, f"{acc:064x}"


#: 只追加的表（主键即 rowid）：重导时只补新行。imports 里还没收尾的那条会被 UPDATE，从上一轮库版本的 import_id 起重读
APPEND_ONLY = {"changes", "imports"}


def _append_only(t: str) -> bool:
    """changes 分表（ch_*）同 changes：只追加、主键 rev 即 rowid。"""
    return t in APPEND_ONLY or is_changes_table(t)


def _first_open(cur, rows) -> int:
    """imports 里第一条还没收尾（finished_at 空）的 import_id；都收尾了给个大数。"""
    cur.execute("SELECT MIN(import_id) FROM imports WHERE finished_at IS NULL")
    r = cur.fetchone()
    return r[0] if r and r[0] is not None else 1 << 62


def dump(conn, workdir: Path | None = None) -> tuple[dict[str, Path], dict]:
    """{文件名: 本机 gz 文件路径}, 清单。文件在 ``workdir``（缺省新建临时目录），上传完由调用方删（``cleanup``）。"""
    cur = conn.cursor()
    work = Path(workdir or tempfile.mkdtemp(prefix="guji-backup-"))
    work.mkdir(parents=True, exist_ok=True)
    todo = _tables(cur)
    rev = start = conn.heads()
    got: dict[str, _TableFile] = {}
    cols: dict[str, list[str]] = {}
    consistent, rounds = False, 0
    while rounds < MAX_ROUNDS:
        rounds += 1
        for t in todo:
            cols[t] = _columns(cur, t)
            tf = got.get(t)
            if tf is not None and _append_only(t):
                keep = rev[0] if (t == "changes" or is_changes_table(t)) else min(rev[1], _first_open(cur, None)) - 1
                tf.truncate_after(keep)
                tf.fill(cur, t, cols[t], tf.last_rowid())
            else:
                if tf is not None:
                    tf.drop()
                tf = got[t] = _TableFile(work / f"{t}.jsonl", track=_append_only(t))
                tf.fill(cur, t, cols[t])
            print(f"  {t}: {tf.n} 行", file=sys.stderr, flush=True)
        now = conn.heads()
        if now == rev:
            consistent = True
            break
        # 导的过程中有人写了（D1 没有快照读）：只重导这段时间 changes 记到的表；changes、imports 只补新行
        cur.execute("SELECT DISTINCT tbl FROM changes WHERE rev > %s", (rev[0],))
        touched = {r[0] for r in cur.fetchall()} | APPEND_ONLY
        alltabs = _tables(cur)
        for ct in (t for t in alltabs if is_changes_table(t)):      # 分表模式：各工作区自己的账
            cur.execute(f"SELECT DISTINCT tbl FROM {ct} WHERE rev > %s", (rev[0],))
            touched |= {r[0] for r in cur.fetchall()}
        todo = [t for t in alltabs if t in touched or is_changes_table(t)]
        rev = now
    if not consistent:
        print(f"  ⚠ 导了 {MAX_ROUNDS} 轮库还在被写，照样收尾：各表是 rev {start[0]}–{rev[0]} 之间不同时刻的样子"
              "（清单记 consistent: false；要逐时刻一致靠 D1 Time Travel）", file=sys.stderr, flush=True)
    files: dict[str, Path] = {}
    tables = {}
    for t, tf in got.items():
        name = f"{t}.jsonl.gz"
        n, h = tf.n, tf.digest()
        size = tf.finish(work / name)
        files[name] = work / name
        tables[t] = {"file": name, "columns": cols[t], "rows": n, "sha256": h, "bytes": size}
    man = {"format": FORMAT, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "rev": rev[0], "import_id": rev[1], "rev_start": start[0], "rounds": rounds,
           "consistent": consistent, "tables": tables}
    return files, man


def cleanup(files: dict) -> None:
    """删掉 ``dump`` 留在本机的临时文件（与它们所在的临时目录，若已空）。"""
    dirs = set()
    for v in files.values():
        if isinstance(v, Path):
            dirs.add(v.parent)
            v.unlink(missing_ok=True)
    for d in dirs:
        try:
            d.rmdir()
        except OSError:
            pass


def _gz_lines(data):
    """gz 字节或文件 → 逐行（不含换行、跳过空行），流式解压。"""
    import io
    src = open(data, "rb") if isinstance(data, Path) else io.BytesIO(data)  # noqa: SIM115  下面 with 关
    with src, gzip.GzipFile(fileobj=src) as gz:
        for x in gz:
            x = x.rstrip(b"\n")
            if x:
                yield x


def restore(conn, files: dict[str, bytes], man: dict) -> None:
    """清掉目标库里清单上的表，逐表分批灌回。清单外的表不碰。目标库须已建表（实验分支开出来就有）。"""
    from .d1conn import insert_rows
    if man.get("format") not in FORMATS:
        raise SystemExit(f"不认识的备份格式 {man.get('format')}（认得 {FORMATS}）")
    cur = conn.cursor()
    have = set(_tables(cur))
    from .changes_tables import create_stmt
    for t in sorted(set(man["tables"]) - have):          # changes 分表（ch_*）按名字现建，不在 schema_d1.sql 里
        if is_changes_table(t):
            conn.execute(create_stmt(t))
            have.add(t)
    missing = sorted(set(man["tables"]) - have)
    if missing:
        raise SystemExit(f"目标库缺表 {missing[:5]}：先用同版本 schema_d1.sql 建表")
    # 外键：被引用的后删、先灌
    first = ("db_meta", "workspaces", "imports")
    order = sorted(man["tables"], key=lambda t: (t not in first, first.index(t) if t in first else 0, t))
    with conn.transaction(guard=False):
        for t in reversed(order):
            conn.execute(f'DELETE FROM "{t}"')
    for t in order:
        spec = man["tables"][t]
        cols = [f'"{c}"' for c in spec["columns"]]
        batch = []
        for x in _gz_lines(files[spec["file"]]):
            batch.append(json.loads(x))
            if len(batch) >= 2000:
                with conn.transaction(guard=False):
                    insert_rows(conn, f'"{t}"', cols, batch)
                batch = []
        if batch:
            with conn.transaction(guard=False):
                insert_rows(conn, f'"{t}"', cols, batch)


def check(conn, man: dict) -> dict:
    """按清单口径重算目标库各表的行数与哈希，逐表对。"""
    out = {"ok": True, "tables": {}}
    cur = conn.cursor()
    for t, spec in sorted(man["tables"].items()):
        if man.get("format") == FORMAT_V2:
            n, h = _digest(_dump_table(cur, t, spec["columns"]))
        else:
            n, h = _digest_rows(b for _, b in _iter_rows(cur, t, spec["columns"]))
        same = n == spec["rows"] and h == spec["sha256"]
        out["tables"][t] = {"rows": n, "ok": same}
        out["ok"] &= same
    return out


# ---- 经 Worker 存取 ----

PART_BYTES = 64 * 1024 * 1024     # 单次 PUT 超过约 100 MB 会被 Worker/边缘掐断（11-08 files 表 220 MB 上传被重置），大文件切片传
_TRIES = 4


def _put(src, day: str, name: str, data: bytes, ct: str, sleep=None) -> None:
    """单个文件上传，失败重试几次（网络抖动）；最后一次仍失败就抛出。"""
    for a in range(1, _TRIES + 1):
        try:
            src.put_backup(day, name, data, ct)
            return
        except Exception:  # noqa: BLE001
            if a == _TRIES:
                raise
            (sleep or time.sleep)(5 * a)   # 用时再取：默认参数定义时绑定，测试打 time.sleep 补丁会打不到


def _chunks(data, size: int):
    """字节或本机文件，按 ``size`` 切片（文件按片读，不整个进内存）。"""
    if isinstance(data, Path):
        with open(data, "rb") as f:
            while True:
                b = f.read(size)
                if not b:
                    return
                yield b
    else:
        for i in range(0, len(data), size):
            yield data[i:i + size]


def upload(src, day: str, files: dict, man: dict, *, part_bytes: int = PART_BYTES) -> dict:
    """上传各表文件（值是字节或 ``dump`` 给的本机文件路径）；超过 ``part_bytes`` 的切成 ``<文件名>.partNNN`` 多片，
    清单里该表记 ``parts``（按序）。"""
    man = json.loads(json.dumps(man))                     # 不改调用方的清单
    n_files, total = 1, 0
    for name, data in sorted(files.items()):
        size = data.stat().st_size if isinstance(data, Path) else len(data)
        total += size
        if size <= part_bytes:
            _put(src, day, name, data.read_bytes() if isinstance(data, Path) else data, "application/gzip")
            n_files += 1
            continue
        parts = []
        for i, chunk in enumerate(_chunks(data, part_bytes)):
            pn = f"{name}.part{i:03d}"
            _put(src, day, pn, chunk, "application/octet-stream")
            parts.append(pn)
        n_files += len(parts)
        for spec in man["tables"].values():
            if spec["file"] == name:
                spec["parts"] = parts
    body = json.dumps(man, ensure_ascii=False, indent=1).encode("utf-8")
    _put(src, day, MANIFEST, body, "application/json")    # 清单最后传：有清单才算完整
    return {"date": day, "files": n_files, "bytes": total + len(body)}


def complete_dates(src) -> list[str]:
    """有清单的日期（升序）。"""
    out = []
    for d in src.list_backups():
        try:
            src.get_backup(d["date"], MANIFEST)
        except Exception:  # noqa: BLE001  没有清单＝不完整
            continue
        out.append(d["date"])
    return out


def fetch(src, day: str) -> tuple[dict[str, bytes], dict]:
    man = json.loads(src.get_backup(day, MANIFEST))
    def _get(spec):
        if spec.get("parts"):                              # 切片存的：按序拼回整个 gz
            return b"".join(src.get_backup(day, p) for p in spec["parts"])
        return src.get_backup(day, spec["file"])

    files = {spec["file"]: _get(spec) for spec in man["tables"].values()}
    return files, man


def prune(src, keep_days: int, today: date | None = None) -> list[str]:
    today = today or datetime.now(timezone.utc).date()
    cut = (today - timedelta(days=keep_days)).isoformat()
    gone = [d["date"] for d in src.list_backups() if d["date"] < cut]
    for d in gone:
        src.delete_backup(d)
    return gone
