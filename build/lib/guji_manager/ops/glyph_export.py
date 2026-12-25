"""导出字形库账本时保住「悬空范本」行（GM2 12-04）。

cv 重建 glyph.db 时，真源 ``exemplars.jsonl`` 里实例没装进来的范本行（悬空范本）不装（cv 2026-12-01，闸 b：
免得旧库把已删的范本行推回去）。可这样一来，拉库后在本机做任何要导出的事（回库、撤例、补备注……），
``export_store`` 写出的 exemplars.jsonl 就少了这些行，``db push --with-glyph`` 会把中心库里它们删掉——
没人决定过要删。全唐文 12-04：中心库 5,693 条 004 等册 role=seed 的悬空范本，补 6 条撤例备注时被缩水闸拦下。

这里包一层：导出前记下数据目录里原有的 exemplars.jsonl，导出后把其中「实例不在本库、导出里也没有」的行原样
并回（按 cv 导出的排序插好）。这些行本来就在真源里、本机库也碰不到它们，所以只是原样过路，不会复活已删的行；
真要删悬空范本走 ``datastore.dangling_exemplars``（定点删库）。

``guji_manager._cv`` 的 ``_LOCAL`` 把 ``export_store`` 指到这里，manager 里所有 ``from .._cv import export_store``
都走这一层。"""
from __future__ import annotations

import json
from pathlib import Path

EXEMPLARS = "exemplars.jsonl"


def _cv_export_store():
    """cv 原版 ``export_store``（同 ``u_stamp._cv_cls``：``_LOCAL`` 盖过了门面名，这里按名字直取 cv 的）。"""
    import importlib
    try:
        api = importlib.import_module("open_guji_cv.manager_api")
        if "export_store" in getattr(api, "__all__", ()):
            return getattr(api, "export_store")
    except ImportError:
        pass
    return getattr(importlib.import_module("open_guji_cv.clustering.glyph_db"), "export_store")


def _key(d: dict) -> tuple[str, str, str]:
    return (str(d.get("edition_tag")), str(d.get("char")), str(d.get("instance_id")))


def dangling_rows(old: bytes, instance_ids: set[str], exported_keys: set[tuple],
                  evicted_at: dict[str, str] | None = None) -> list[dict]:
    """原 exemplars.jsonl 里实例不在本库、导出里也没有的行。

    本机在这行范本之后撤过（``evictions.at`` 晚于 ``added_at``，同一秒的不算：evict_instance、改键挪走）的不算悬空，是本机删的，
    不并回（12-04 殿本 rekey：不然改键挪走的旧键范本会被原样并回）。"""
    evicted_at = evicted_at or {}
    out: list[dict] = []
    for line in old.decode("utf-8").splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        iid = d.get("instance_id")
        if iid in instance_ids or _key(d) in exported_keys:
            continue
        if iid in evicted_at and str(evicted_at[iid])[:19] > str(d.get("added_at") or "")[:19]:
            continue
        out.append(d)
    return out


def ensure_instance_sources(db) -> int:
    """给「实例有、sources 表里没有对应行」的 source_id 补一行（返回补了几行）。

    cv 的 ``export_store`` 按 sources 表逐来源导实例，admissions 也 JOIN sources；真源 sources.jsonl 是空的时
    （汉书 988g89tszv：实例都挂在 ``v2``，库里没有 v2 的 sources 行），重建出的库里这些实例没有来源行，导出就
    把 admissions、instances 写成 0 行——``text-check --apply`` 撤例后 admissions.jsonl 被清空，db sync 缩水闸拦下
    （2026-12-06）。导出前补行即可；edition 取库声明的 book_edition，没有就用 source_id。"""
    cur = db.conn.cursor()
    try:
        miss = [r[0] for r in cur.execute(
            "SELECT DISTINCT i.source_id FROM instances i LEFT JOIN sources s ON s.source_id = i.source_id "
            "WHERE s.source_id IS NULL")]
    except Exception:                    # 极简库（测试桩）没有 sources／source_id 列
        return 0
    if not miss:
        return 0
    try:
        own = db.book_edition()
    except Exception:
        own = None
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for sid in miss:
        if sid.startswith(("font:", "modern:")):
            continue
        cur.execute("INSERT OR IGNORE INTO sources (source_id, edition_tag, created_at) VALUES (?,?,?)",
                    (sid, own or sid, now))
    db.conn.commit()
    return len(miss)


def export_store(db, out_dir) -> dict:
    """同 cv ``export_store``，另把原 exemplars.jsonl 里的悬空范本行原样并回；并回条数记在 ``kept_dangling``。"""
    ensure_instance_sources(db)
    path = Path(out_dir) / EXEMPLARS
    old = path.read_bytes() if path.is_file() else b""
    counts = _cv_export_store()(db, out_dir)
    if not old or not path.is_file():
        return counts
    ids = {r[0] for r in db.conn.execute("SELECT instance_id FROM instances")}
    new = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    ev: dict[str, str] = {}
    try:
        for iid, at in db.conn.execute("SELECT instance_id, MAX(at) FROM evictions GROUP BY instance_id"):
            ev[iid] = at
    except Exception:                    # 老库没有 evictions 表
        pass
    keep = dangling_rows(old, ids, {_key(d) for d in new}, ev)
    if not keep:
        return counts
    rows = sorted(new + keep, key=_key)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    out = dict(counts) if isinstance(counts, dict) else {}
    out["exemplars"] = len(rows)
    out["kept_dangling"] = len(keep)
    return out
