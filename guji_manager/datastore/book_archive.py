"""整本归档：把一个工作区（一本书）在中心库里的行按表导出成 jsonl.gz＋manifest，读回核对；以及从归档恢复（12-30）。

只做导出、核对、恢复，**不删中心库**。删除是单独一步，要用户定（见 doc/数据库/整本归档.md）。
派生表（触发器维护，恢复时自动重建）和版本账 changes 不导出：SKIP。
连接只要有 `execute(sql, params).fetchall()`（sqlite3 或 d1conn 都行）；存放处只要 `put(key, bytes)`／`get(key)`。
行哈希：每行按固定 JSON 排版（整数值的浮点写成整数，避免 D1 回 121.0 与本地 121 之差）取 sha256，各行相加模 2^256，与行序无关。
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import time

SKIP = {
    "changes": "版本账，不导出（另有分表／汇总方案）",
    "pending_live": "触发器维护，恢复时自动重建",
    "pending_vol_at": "触发器维护，恢复时自动重建",
    "text_decision_change": "触发器维护的变更账",
}
# 按书号（不按 ws）存的表：读者讨论回帖等。归档时按 book 取，跟 ws 表一起导出、核对、恢复
BOOK_TABLES = ("web_inbox", "discuss_reply")
_M = 1 << 256


def borrowers_of(conn, ws: str) -> list[dict]:
    """中心库里哪些工作区的 ``workspace.yaml`` 里 ``glyph_lib.borrow`` 借了 ``ws``（只读）。

    归档一本书会把它的字形库行一起删掉，借它的书 db-pull 会在重建 glyph.db 时报「借到 0 行」
    （12-31 殿本归档后 98y4ks162q #33200）。归档前先用它查；返回 ``[{"ws", "scope", "pin"}]``。"""
    import yaml
    from ..textid import WS_ALIAS          # 旧名折成新名（siku-zongmu→96mid1ogzk），借旧名的也算
    want = WS_ALIAS.get(ws, ws)
    out: list[dict] = []
    for w, raw in _q(conn, "SELECT ws, raw FROM workspaces"):
        if w == ws:
            continue
        try:
            items = ((yaml.safe_load(raw) or {}).get("glyph_lib") or {}).get("borrow") or []
        except yaml.YAMLError:
            continue
        for it in items:
            name = it.get("from") if isinstance(it, dict) else it
            if WS_ALIAS.get(str(name), str(name)) == want:
                d = it if isinstance(it, dict) else {}
                out.append({"ws": w, "scope": d.get("scope") or "all", "pin": d.get("pin")})
    return out


def _k(prefix: str, name: str) -> str:
    return f"{prefix.rstrip('/')}/{name}" if prefix else name


class DirStore:
    """本地目录存放（演练、本机节点用）。"""
    def __init__(self, root: str):
        self.root = root

    def put(self, key: str, data: bytes) -> None:
        p = os.path.join(self.root, key)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)

    def get(self, key: str) -> bytes:
        with open(os.path.join(self.root, key), "rb") as f:
            return f.read()


class S3Store:
    """R2／S3 存放；client 是 boto3 的 s3 client。"""
    def __init__(self, client, bucket: str):
        self.c, self.bucket = client, bucket

    def put(self, key: str, data: bytes) -> None:
        self.c.put_object(Bucket=self.bucket, Key=key, Body=data)

    def get(self, key: str) -> bytes:
        return self.c.get_object(Bucket=self.bucket, Key=key)["Body"].read()


def _norm(v):
    return int(v) if isinstance(v, float) and v.is_integer() and abs(v) < 1 << 53 else v


def _line(row) -> bytes:
    return json.dumps([_norm(v) for v in row], ensure_ascii=False, separators=(",", ":")).encode()


def _q(conn, sql, params=()):
    cur = conn.execute(sql, list(params))
    return cur.fetchall()


def ws_tables(conn) -> list[str]:
    """带 ws 列的真表（不含视图、虚表、SKIP），按名字排。"""
    names = [r[0] for r in _q(conn, "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    out = []
    for t in names:
        if t in SKIP or t == "archived_book":
            continue
        cols = [r[1] for r in _q(conn, f'PRAGMA table_xinfo("{t}")') if r[6] == 0]
        if "ws" in cols:
            out.append(t)
    return out


def _cols(conn, t: str) -> list[str]:
    return [r[1] for r in _q(conn, f'PRAGMA table_xinfo("{t}")') if r[6] == 0]


def book_tables(conn) -> list[str]:
    have = {r[0] for r in _q(conn, "SELECT name FROM sqlite_master WHERE type='table'")}
    return [t for t in BOOK_TABLES if t in have]


def _rows(conn, t: str, cols: list[str], ws: str, page: int = 2000, books: list[str] | None = None):
    sel = ", ".join(f'"{c}"' for c in cols)
    last = -1
    if t in BOOK_TABLES:
        cond, args = f'book IN ({",".join("?" * len(books or [ws]))})', list(books or [ws])
    else:
        cond, args = "ws = ?", [ws]
    while True:
        # 别名不能省：表有 INTEGER PRIMARY KEY（decision_void_log.seq）时裸 rowid 的列名就是那一列的名字，经 Worker 按列名收成
        # 字典会和它撞成一列，导出的行少一格（2026-12-31 殿本归档的 decision_void_log 就少了 seq）
        rs = _q(conn, f'SELECT rowid AS "__rowid", {sel} FROM "{t}" WHERE {cond} AND rowid > ? ORDER BY rowid LIMIT {page}', [*args, last])
        if not rs:
            return
        for r in rs:
            yield r[1:]
        last = rs[-1][0]


def _pack(lines) -> tuple[bytes, int, int]:
    buf = io.BytesIO()
    h = n = 0
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        for line in lines:
            gz.write(line + b"\n")
            h = (h + int.from_bytes(hashlib.sha256(line).digest(), "big")) % _M
            n += 1
    return buf.getvalue(), n, h


def export_book(conn, ws: str, store, prefix: str, tables: list[str] | None = None, books: list[str] | None = None) -> dict:
    """按表导出，写 <prefix>/<表>.jsonl.gz 和 manifest.json，返回 manifest。表为空也记（rows=0，不写文件）。"""
    man: dict = {}
    books = books or [ws]
    for t in tables or [*ws_tables(conn), *book_tables(conn)]:
        cols = _cols(conn, t)
        data, n, h = _pack(_line(r) for r in _rows(conn, t, cols, ws, books=books))
        if n:
            store.put(_k(prefix, f"{t}.jsonl.gz"), data)
        man[t] = {"cols": cols, "rows": n, "sum_sha256": format(h, "064x"), "gz_bytes": len(data) if n else 0,
                  "sha256_gz": hashlib.sha256(data).hexdigest() if n else ""}
    man["_meta"] = {"ws": ws, "books": books, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "skipped": SKIP}
    store.put(_k(prefix, "manifest.json"), json.dumps(man, ensure_ascii=False, indent=1).encode())
    return man


def _read_gz(store, key: str):
    data = store.get(key)
    return data, [ln for ln in gzip.decompress(data).split(b"\n") if ln]


def verify_archive(store, prefix: str) -> dict:
    """只读归档本身：gz 哈希、行数、行哈希和都与 manifest 对上。返回 {表: 'ok'|原因}。"""
    man = json.loads(store.get(_k(prefix, "manifest.json")))
    res = {}
    for t, m in man.items():
        if t == "_meta":
            continue
        if not m["rows"]:
            res[t] = "ok"
            continue
        data = store.get(_k(prefix, f"{t}.jsonl.gz"))
        if hashlib.sha256(data).hexdigest() != m["sha256_gz"]:
            res[t] = "gz 哈希不符"
            continue
        lines = [ln for ln in gzip.decompress(data).split(b"\n") if ln]
        h = sum(int.from_bytes(hashlib.sha256(ln).digest(), "big") for ln in lines) % _M
        if len(lines) != m["rows"]:
            res[t] = f"行数 {len(lines)}≠{m['rows']}"
        elif format(h, "064x") != m["sum_sha256"]:
            res[t] = "行哈希和不符"
        else:
            res[t] = "ok"
    return res


def _stored_cols(conn, store, prefix: str, t: str, m: dict) -> list[str]:
    """归档行里实际有的列。一般就是 manifest 的 ``cols``；旧导出在有 INTEGER PRIMARY KEY 的表上少了那一列（见 ``_rows``），
    这时去掉它：恢复时由库重新编号（行按原次序存，次序不变）。对不上又不是这种情形就报错，不猜。"""
    cols = list(m["cols"])
    if not m["rows"]:
        return cols
    _, lines = _read_gz(store, _k(prefix, f"{t}.jsonl.gz"))
    n = len(json.loads(lines[0]))
    if n == len(cols):
        return cols
    pk = [r[1] for r in _q(conn, f'PRAGMA table_xinfo("{t}")') if r[5] and str(r[2]).upper() == "INTEGER"]
    if len(pk) == 1 and pk[0] in cols and n == len(cols) - 1:
        return [c for c in cols if c != pk[0]]
    raise ValueError(f"{t}：归档每行 {n} 列，manifest 写 {len(cols)} 列，对不上，不恢复")


def restore_book(conn, store, prefix: str, *, commit=None) -> dict:
    """把归档灌回 conn（INSERT OR REPLACE，可重复跑），再按库里现状重算行数与哈希核对 manifest。返回 {表: 'ok'|原因}。"""
    bad = {t: r for t, r in verify_archive(store, prefix).items() if r != "ok"}
    if bad:
        raise ValueError(f"归档本身没通过核对，不恢复：{bad}")
    man = json.loads(store.get(_k(prefix, "manifest.json")))
    ws, books = man["_meta"]["ws"], man["_meta"].get("books") or [man["_meta"]["ws"]]
    # 先灌 workspaces 等被外键指的表：manifest 里 workspaces 排在字母序后面，所以单独提前
    order = sorted((t for t in man if t != "_meta"), key=lambda t: (t != "workspaces", t))
    for t in order:
        m = man[t]
        if not m["rows"]:
            continue
        cols = _stored_cols(conn, store, prefix, t, m)
        if len(cols) < len(m["cols"]):                # 没有主键列可认重：已灌过就跳过，半截的停下，不重复插
            have = sum(1 for _ in _rows(conn, t, cols, ws, books=books))
            if have == m["rows"]:
                continue
            if have:
                raise ValueError(f"{t}：库里已有 {have} 行、归档 {m['rows']} 行，归档缺主键列分不清哪些灌过，不恢复")
        sql = f'INSERT OR REPLACE INTO "{t}" ({", ".join(chr(34) + c + chr(34) for c in cols)}) VALUES ({", ".join("?" * len(cols))})'
        _, lines = _read_gz(store, _k(prefix, f"{t}.jsonl.gz"))
        for i in range(0, len(lines), 500):
            for ln in lines[i:i + 500]:
                conn.execute(sql, json.loads(ln))
    if commit:
        commit()
    res = {}
    for t in order:
        m = man[t]
        h = n = 0
        for r in _rows(conn, t, _stored_cols(conn, store, prefix, t, m), ws, books=books):
            h = (h + int.from_bytes(hashlib.sha256(_line(r)).digest(), "big")) % _M
            n += 1
        res[t] = "ok" if (n == m["rows"] and format(h, "064x") == m["sum_sha256"]) else f"行数 {n}/{m['rows']}，哈希{'对' if format(h, '064x') == m['sum_sha256'] else '不对'}"
    # 全部核对通过才撤归档登记：定时任务按这张表跳过归档书，撤了就自动恢复处理
    if all(v == "ok" for v in res.values()) and _q(conn, "SELECT 1 FROM sqlite_master WHERE type='table' AND name='archived_book'"):
        for b in books:
            conn.execute("DELETE FROM archived_book WHERE ws = ? AND book = ?", [ws, b])
        if commit:
            commit()
    return res


def keep_items(conn, ws: str, books: list[str] | None = None) -> set[str]:
    """要留的待审条目 id：读者投过票／提过意见的、条目下有讨论回帖的（Sheldon 12-30：有价值的读者反馈、讨论保留）。"""
    import re
    keep = {r[0] for r in _q(conn, "SELECT DISTINCT item FROM text_decision WHERE ws = ? AND level = 'reader' AND item IS NOT NULL", [ws])}
    have = {r[0] for r in _q(conn, "SELECT name FROM sqlite_master WHERE type='table'")}
    bs = books or [ws]
    ph = ",".join("?" * len(bs))
    if "web_inbox" in have:
        for (k,) in _q(conn, f"SELECT key FROM web_inbox WHERE kind = 'thread' AND book IN ({ph})", bs):
            m = re.search(r"item~(pi_[0-9a-f]{12})", k)
            if m:
                keep.add(m.group(1))
    if "feedback" in have:      # 01-01 Worker v0.2.14：tv 表态等搬到 feedback（原键在 extra.key，原样整条在 extra.value），含 item~pi_ 的键在 extra 文本里
        for (ex,) in _q(conn, "SELECT extra FROM feedback WHERE subtype LIKE 'fix:%' AND extra LIKE '%item~pi\\_%' ESCAPE '\\'"):
            if ex is not None and not isinstance(ex, str):      # 真库连接把 JSON 列读回 dict／list（sqlite 测试库读回 str）
                import json
                ex = json.dumps(ex, ensure_ascii=False)
            for m in re.finditer(r"item~(pi_[0-9a-f]{12})", ex or ""):
                keep.add(m.group(1))
    if "discuss_reply" in have:
        # tm 回帖搬家后 ref_id 写成 item~pi_…（也有老的裸 pi_…）：都留
        for (rid,) in _q(conn, f"SELECT DISTINCT ref_id FROM discuss_reply WHERE book IN ({ph}) AND ref_id LIKE '%item~pi\\_%' ESCAPE '\\'", bs):
            for m in re.finditer(r"item~(pi_[0-9a-f]{12})", rid or ""):
                keep.add(m.group(1))
        keep |= {r[0] for r in _q(conn, f"SELECT DISTINCT ref_id FROM discuss_reply WHERE book IN ({ph}) AND ref_id LIKE 'pi\\_%' ESCAPE '\\'", bs)}
    return keep


def delete_book(conn, ws: str, books: list[str] | None = None, *, keep_feedback: bool = True) -> dict[str, int]:
    """删本库里这本书的行。keep_feedback（缺省）：读者回帖（web_inbox、discuss_reply）整表留；text_decision 只留读者提交的行、有留存条目的行、已确认但还没落地（consumed=0）的行；
    待审条目只留 keep_items；workspaces 行留（留存行外键指它）。只给本机节点／测试库用；线上删要用户定。
    线上删前先登记 archived_book（触发器据此不写删除账）。"""
    n: dict[str, int] = {}
    keep = keep_items(conn, ws, books) if keep_feedback else set()
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS _keep_items (id TEXT PRIMARY KEY)")
    conn.execute("DELETE FROM _keep_items")
    conn.executemany("INSERT OR IGNORE INTO _keep_items VALUES (?)", [(k,) for k in keep])
    for t in sorted(ws_tables(conn), key=lambda x: x == "workspaces"):
        if t == "workspaces" and keep_feedback:
            continue
        if keep_feedback and t == "pending_items":
            cur = conn.execute('DELETE FROM pending_items WHERE ws = ? AND item_id NOT IN (SELECT id FROM _keep_items)', [ws])
        elif keep_feedback and t == "text_decision":
            cur = conn.execute("DELETE FROM text_decision WHERE ws = ? AND level <> 'reader' AND NOT COALESCE(confirmed = 1 AND consumed = 0, 0) AND (item IS NULL OR item NOT IN (SELECT id FROM _keep_items))", [ws])
        else:
            cur = conn.execute(f'DELETE FROM "{t}" WHERE ws = ?', [ws])
        n[t] = cur.rowcount
    if not keep_feedback:
        bs = books or [ws]
        for t in book_tables(conn):
            n[t] = conn.execute(f'DELETE FROM "{t}" WHERE book IN ({",".join("?" * len(bs))})', bs).rowcount
    return n


#: 备份进书仓的表（待审、决定、裁定类；用户 2026-12-31 定）。其余表只留在导出目录／私有备份
REPO_TABLES = ("pending_items", "text_decision", "ctx_ruling", "decision_void_log", "events")


def backup_to_repo(export_dir: str, repo_dir: str, *, date: str | None = None, push: bool = False) -> dict:
    """把导出目录里 REPO_TABLES 的文件复制进书仓 `archive/central-db-<日期>/`，附 manifest 子集和 README，核对哈希后 commit（push=True 再推并核对远端提交）。
    返回 {dir, tables, commit, pushed}。书仓必须已克隆、在 main 上、工作区干净（只 add 这个目录）。"""
    import shutil
    import subprocess
    date = date or time.strftime("%Y%m%d", time.gmtime())
    store = DirStore(export_dir)
    bad = {t: v for t, v in verify_archive(store, "").items() if v != "ok"}
    if bad:
        raise ValueError(f"导出目录自身没通过核对，不备份：{bad}")
    man = json.loads(store.get("manifest.json"))
    dest = os.path.join(repo_dir, "archive", f"central-db-{date}")
    os.makedirs(dest, exist_ok=True)
    sub, lines = {}, []
    for t in REPO_TABLES:
        if t not in man:
            continue
        sub[t] = man[t]
        if man[t]["rows"]:
            shutil.copy(os.path.join(export_dir, f"{t}.jsonl.gz"), os.path.join(dest, f"{t}.jsonl.gz"))
            with open(os.path.join(dest, f"{t}.jsonl.gz"), "rb") as f:
                if hashlib.sha256(f.read()).hexdigest() != man[t]["sha256_gz"]:
                    raise ValueError(f"{t} 复制后哈希不符")
        lines.append(f"| {t}.jsonl.gz | {t} | {man[t]['rows']:,} |")
    sub["_meta"] = man["_meta"]
    with open(os.path.join(dest, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(sub, f, ensure_ascii=False, indent=1)
    with open(os.path.join(dest, "README.md"), "w", encoding="utf-8") as f:
        f.write(f"# 中心库归档（{date}）\n\n整本归档时从中心库导出的待审、决定、裁定类表。恢复、核对见 guji-manager `guji db restore-book`。\n\n"
                "| 文件 | 表 | 行数 |\n|---|---|---|\n" + "\n".join(lines) + "\n\n"
                "- 格式：每行一个 JSON 数组，列顺序见 manifest.json 的 `cols`；manifest 记行数、行哈希和、gz 哈希。导出时刻见 `_meta.at`。\n"
                "- 完整各表另存私有备份。\n")
    rel = os.path.relpath(dest, repo_dir)
    run = lambda *a: subprocess.run(["git", "-C", repo_dir, *a], check=True, capture_output=True, text=True).stdout.strip()
    run("add", rel)
    out = {"dir": rel, "tables": sorted(sub.keys() - {"_meta"}), "commit": None, "pushed": False}
    if run("status", "--porcelain", "--", rel):
        run("commit", "-m", f"archive: 中心库待审、决定、裁定表整本归档（{date}）")
        out["commit"] = run("rev-parse", "HEAD")
        if push:
            run("push", "origin", "HEAD")
            remote = run("ls-remote", "origin", "HEAD").split()[0]
            if remote != out["commit"]:
                raise RuntimeError(f"推送后远端提交 {remote[:8]} 与本地 {out['commit'][:8]} 不一致")
            out["pushed"] = True
    return out
