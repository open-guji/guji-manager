"""中心库工作区 id 改名（2026-12-18：殿本 siku-zongmu → 96mid1ogzk，GM/ZM）。

可重跑：每张表按 rowid 分块 UPDATE，新名行已有就继续往下；最后删旧 workspaces 行。
先在 workspaces 里放一行新名（复制旧行，raw/doc 里的 id 换新名，row_sha 重算），所以子表外键全程成立。
用法： python rename_ws.py OLD NEW            # 只数行
       python rename_ws.py OLD NEW --apply    # 真改（要写 main 的令牌）
       总行数超过 MAX_ROWS（100 万）时 --apply 会拒绝，须再加 --yes-cost（D1 每写 1 行计费：943 万行≈$9.4，且 changes 表占一半以上）。
不改：edition_tag（早就是书 id）、changes.pk（里面的 siku-zongmu 是 pk 的 edition 位，不是 ws）、R2 键。
"""
from __future__ import annotations

import hashlib
import json
import sys

from guji_manager.datastore.connect import connect

TABLES = """progress_volume anchor_patches_meta anchors books changes consumed corpus_files events files
glyph_admissions glyph_approx_clears glyph_approx_labels glyph_evictions glyph_exemplars glyph_instances
glyph_meta glyph_sources glyphs source_files pending_items list_rows ai_notes uid_ledger ctx_ruling
file_chunks verdicts text_decision""".split()
CHUNK = 20000
MAX_ROWS = 1_000_000  # 12-18 殿本改名一次写了 943 万行；超过这个数要显式确认
SKIP_TABLES = {"changes"} if "--skip-changes" in sys.argv else set()  # changes.ws 只是历史记录，可不改


def main() -> int:
    old, new = sys.argv[1], sys.argv[2]
    apply = "--apply" in sys.argv
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT ws, dir, src_path, src_line, raw, doc, rev, ingested_at FROM workspaces WHERE ws IN (?, ?)", (old, new))
    rows = {r[0]: r for r in cur.fetchall()}
    if old not in rows and new not in rows:
        raise SystemExit("两个名字都不在 workspaces")
    if new not in rows:
        _, d, sp, sl, raw, doc, rev, ing = rows[old]
        raw2 = raw.replace(f"id: {old}", f"id: {new}")
        doc2 = json.loads(doc) if isinstance(doc, str) else dict(doc or {})
        doc2["id"] = new
        sha = hashlib.sha256(raw2.encode("utf-8")).hexdigest()
        print(f"新建 workspaces 行 {new}")
        if apply:
            cur.execute("INSERT INTO workspaces (ws, dir, src_path, src_line, raw, doc, rev, ingested_at, row_sha) VALUES (?,?,?,?,?,?,?,?,?)",
                        (new, d, sp, sl, raw2, json.dumps(doc2, ensure_ascii=False), rev, ing, sha))
            conn.commit()
    tables = [t for t in TABLES if t not in SKIP_TABLES]
    counts = {}
    for t in tables:
        cur.execute(f"SELECT count(*) FROM {t} WHERE ws = ?", (old,))
        counts[t] = cur.fetchone()[0]
        print(f"{t}: {counts[t]}", flush=True)
    total = sum(counts.values())
    print(f"合计 {total} 行（D1 写入约 {total / 1e6:.1f} 百万行 ≈ ${total / 1e6:.1f}，索引多的表实际更多）")
    if apply and total > MAX_ROWS and "--yes-cost" not in sys.argv:
        raise SystemExit(f"超过 {MAX_ROWS} 行，拒绝执行；确认要花这笔写入费就加 --yes-cost（changes 可用 --skip-changes 跳过）")
    for t in tables:
        n = counts[t]
        if not apply:
            continue
        while n > 0:
            cur.execute(f"UPDATE {t} SET ws = ? WHERE rowid IN (SELECT rowid FROM {t} WHERE ws = ? LIMIT {CHUNK})", (new, old))
            conn.commit()
            cur.execute(f"SELECT count(*) FROM {t} WHERE ws = ?", (old,))
            n = cur.fetchone()[0]
            print(f"  剩 {n}", flush=True)
    if apply:
        cur.execute("SELECT count(*) FROM workspaces WHERE ws = ?", (old,))
        if cur.fetchone()[0]:
            cur.execute("DELETE FROM workspaces WHERE ws = ?", (old,))
            conn.commit()
            print(f"删 workspaces 旧行 {old}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
