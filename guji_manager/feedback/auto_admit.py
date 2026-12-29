"""`guji db sync` 顺带把还没落库的人裁落进字形库（2026-10-24，A23）。

## 为什么

人裁要经消费者 `glyphdb_admit`（确认 → 字形库）、`glyph_audit`（体检撤库／改字）才进字形库。控制台裁完当场
`route_and_consume`，可别的路径写的事件——批量补标、网站审校收割、各线程用脚本写的事件文件——推进中心库就停在那里，
没人跑消费者。2026-10-24 盘点：10-22 起 967 条人裁确认一直没进库，g1 快照里一条都没有（`cv doc/参考/受控重跑.md` 第六节）。

## 做什么

`sync` 拉完、合完之后，对**这两个消费者**未记账的事件跑一遍（不跑 `gold_add`、`crop_exclude` 等：那些改金标、
排除名单，牵动各册产物，仍由控制台和各自的命令管），库变了就再推一次。逐条记账：

- 消费者报错的那条（字块取不到、乱码字形、库里没有要改的条目……）**不记账**，留着下次、或有产物的机器再落；
- 绑定判不该采信、印章遮挡、`no_glyph_lib` 的照消费者的口径算处理过，记账；
- 本机没有那一页的产物与字块缓存、库里也没有这格时就是「取不到字块」，留着——落库最好在有产物的机器上跑。

`GUJI_AUTO_ADMIT=0` 关掉（排查用）；`--dry-run` 只数待落库的条数。
"""

from __future__ import annotations

import os

from .._cv import EventLog, replay_key
from .. import waive as _waive

CONSUMER_IDS = ("glyphdb_admit", "glyph_audit")
NOTE = "db sync 自动落库"

#: 消费者说「这条不进库」且属于终局的原因：照旧记已消费。其余原因（备选切法闸、借库同号、框重、框对不上、待改绑…）是「现在进不去、
#: 条件变了还能进」，不记已消费，记跳过账（12-25 GM2：史記 13 格人裁记「已入库」而刻例仍是旧字，10-31 起到 12-23 都有）。
FINAL_REASONS = frozenset({
    "no_glyph_lib", "no_lib_batch", "叠格不入库", "印章遮挡", "表格格暂缓", "已有更晚人裁", "已撤样本", "已撤（撤例行）",
    "AI不覆盖人裁", "同义异体AI看图待核池", "AI只看图无其他依据不入刻例",
})


def retry_reasons(reasons: dict[str, str]) -> dict[str, str]:
    """消费者给的不进库原因里，不属终局的（要重试的）。"""
    return {i: w for i, w in (reasons or {}).items() if w not in FINAL_REASONS}


def _lib_char(db_path, event) -> str | None:
    """库里这格实例现在的字（读回用）；没有实例或读不到 → None（不判）。"""
    from .._cv import GlyphDB, glyph_db_path
    from .consumers import db_id_for
    db = GlyphDB(str(glyph_db_path(db_path)))
    try:
        row = db.conn.execute("SELECT char FROM admissions WHERE instance_id=?", (db_id_for(db, event.target.key),)).fetchone()
        return (row[0] if row else None) or None
    finally:
        db.close()


def readback_mismatch(pairs, skip: set[str], db_path=None, lib_char=None) -> dict[str, str]:
    """入库后读回：每格取最晚一条要入库的人裁，库里该格实例的字（有实例才判）≠ 事件的字 → {事件号: 原因}。
    这类事件不记已消费（改标没成功就不许记账）。"""
    from .._cv import fold_compat
    from .consumers import _unmojibake
    from .levels import counts_as_pin
    lib_char = lib_char or _lib_char
    last: dict[str, object] = {}
    for e, _d in pairs:
        if e.id in skip or e.kind != "confirm" or (e.payload or {}).get("v", "confirm") != "confirm" or not counts_as_pin(e):
            continue
        last[e.target.key] = e                      # pairs 已按时间序：后写的覆盖前面的
    bad: dict[str, str] = {}
    for key, e in last.items():
        shape = fold_compat(_unmojibake((e.payload or {}).get("shape") or (e.payload or {}).get("char")))
        if not shape:
            continue
        try:
            cur = lib_char(db_path, e)
        except Exception:      # noqa: BLE001 —— 读不到库不判
            continue
        if cur and cur != shape:
            bad[e.id] = f"读回字不符：库里{cur}、人裁{shape}"
    return bad


def enabled() -> bool:
    return os.environ.get("GUJI_AUTO_ADMIT", "1") != "0"


def _event_key(consumer: str, e) -> str:
    if consumer == "glyph_audit":
        return (e.payload or {}).get("instance_id") or e.target.key
    return e.target.key


def _failed_ids(consumer: str, pairs, errors: list[str]) -> set[str]:
    """消费者的错误行（`<格键或事件 id>: …`）对回事件；同一格键的几条一起留着（宁可多留，不错记账）。"""
    bad: set[str] = set()
    for msg in errors:
        head = msg.split(": ", 1)[0]
        for e, _ in pairs:
            if head in (e.id, _event_key(consumer, e), e.target.key):
                bad.add(e.id)
    return bad


def stale_guard_enabled() -> bool:
    return _waive.refuse_off("GUJI_AUTO_ADMIT_STALE_GUARD", off=("0",))


def split_stale(pairs, db_path: str | None = None) -> tuple[list, list]:
    """glyph_audit 待落库对里，拆出「事件早于现行库状态、重放会作废人裁」的（旧账重放）：返回 (照落, 跳过)。

    跳过的不落、不记账、只告警（撤库当时没记 consumed 账的老事件，12-09 史記 743 条）；真要作废人裁走显式事件，
    不靠 sync 顺带重放。库打不开就照落（闸还在推库那一步）。恒开（关闭口 12-28 删）。"""
    if not pairs or not stale_guard_enabled():
        return list(pairs), []
    try:
        from .._cv import GlyphDB, glyph_db_path
        from pathlib import Path
        dbp = Path(glyph_db_path(db_path))
        if not dbp.exists():
            return list(pairs), []
        from .glyph_audit import replay_voids_human
        db = GlyphDB(str(dbp))
    except Exception:       # noqa: BLE001
        return list(pairs), []
    keep, skip = [], []
    try:
        for e, d in pairs:
            (skip if replay_voids_human(db, e) else keep).append((e, d))
    finally:
        db.close()
    return keep, skip


SKIP_LEDGER = "glyphdb_admit_skipped.jsonl"


def _ledger_sig(log: EventLog, book: str, page: str) -> str:
    """该册该页身份账最后一版的时间（跳过后账变了才值得再试）；读不到给空串。"""
    import json
    from pathlib import Path
    p = Path(log.root) / "uid" / f"{book}.jsonl"
    last = ""
    try:
        if p.exists():
            for ln in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                try:
                    r = json.loads(ln)
                except ValueError:
                    continue
                if str(r.get("page")) == str(page):
                    last = str(r.get("ts") or "")
    except OSError:
        pass
    return last


def _cell_of(e) -> tuple[str, str]:
    parts = (e.target.key or "").split(":")
    if parts and parts[0] == "v2":
        parts = parts[1:]
    return (e.target.book or (parts[0] if parts else "")), (parts[1] if len(parts) > 1 else "")


def read_skips(log: EventLog) -> dict[str, dict]:
    import json
    from pathlib import Path
    p = Path(log.root) / "consumed" / SKIP_LEDGER
    out: dict[str, dict] = {}
    if p.exists():
        for ln in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            out[r["event"]] = r
    return out


def record_skips(log: EventLog, events: dict[str, object], reasons: dict[str, str]) -> int:
    """没绑上、没入库的事件：不记已消费，记进跳过账（原因＋当时的账版本），账没变就不每趟重试（GM2 12-23）。"""
    import json
    from datetime import datetime, timezone
    from pathlib import Path
    p = Path(log.root) / "consumed" / SKIP_LEDGER
    p.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with p.open("a", encoding="utf-8") as f:
        for eid, e in events.items():
            b, pg = _cell_of(e)
            f.write(json.dumps({"event": eid, "reason": reasons.get(eid, ""), "sig": _ledger_sig(log, b, pg), "ts": now},
                               ensure_ascii=False) + "\n")
    return len(events)


def pending_pairs(log: EventLog, table) -> dict[str, list]:
    """两个字形库消费者各自未记账的 (事件, 去向)，按时间序。跳过账里记过、且那页身份账没变的不再重试。"""
    evs = sorted(log.iter_all(), key=replay_key)
    skips = read_skips(log)
    out: dict[str, list] = {}
    for consumer in CONSUMER_IDS:
        done = log.consumed_ids(consumer)
        pend = [e for e in evs if e.id not in done]
        if consumer == "glyphdb_admit" and skips:
            from .admit_gates import RECHECK_REASONS
            pend = [e for e in pend if e.id not in skips or skips[e.id].get("sig") != _ledger_sig(log, *_cell_of(e))
                    or str(skips[e.id].get("reason") or "").split("（")[0] in RECHECK_REASONS]
        out[consumer] = [(e, d) for e in pend for d in table.destinations(e) if d.consumer == consumer]
    return out


def admit_pending(log: EventLog | None = None, *, dry_run: bool = False, consumers=None, **consumer_kw) -> dict:
    """跑两个字形库消费者、逐条记账。返回 `{消费者: {events, added, updated, …, marked, left: [事件 id]}}`。

    `consumers` 只给测试替换消费者用；`consumer_kw` 透传（如 `db_path`）。"""
    from .._cv import CONSUMERS
    from .._cv import feedback_write_lock
    from .._cv import RouteTable
    log = log or EventLog()
    fns = consumers or CONSUMERS
    out: dict = {}
    with feedback_write_lock(log.root):
        table = RouteTable.load(log.root / "routes.yaml")
        for consumer, pairs in pending_pairs(log, table).items():
            if not pairs:
                continue
            stale: list = []
            if consumer == "glyph_audit":
                pairs, stale = split_stale(pairs, consumer_kw.get("db_path"))
            stale_ids = sorted({e.id for e, _ in stale})
            if stale_ids:
                print(f"⚠ 跳过 {len(stale_ids)} 条旧撤库事件（早于现行库状态，重放会作废人裁；撤库当时没记 consumed 账？）："
                      f"{', '.join(stale_ids[:3])}…；补账：guji db sync --only feedback/consumed/glyph_audit.jsonl --no-admit --no-glyph")
            if dry_run:
                out[consumer] = {"events": len({e.id for e, _ in pairs}), "dry_run": True,
                                 **({"skipped_stale": len(stale_ids)} if stale_ids else {})}
                continue
            if not pairs:
                out[consumer] = {"marked": 0, "left": [], "skipped_stale": len(stale_ids), "skipped_stale_ids": stale_ids}
                continue
            gate_why: dict[str, str] = {}
            if consumer == "glyphdb_admit" and consumers is None:     # 测试替换消费者时不过闸
                from .admit_gates import gate
                all_pairs = pairs
                pairs, gate_why = gate(pairs, consumer_kw.get("db_path"))
                if gate_why:
                    record_skips(log, {e.id: e for e, _ in all_pairs if e.id in gate_why}, gate_why)
                if not pairs:
                    out[consumer] = {"marked": 0, "left": [], "gated": gate_why}
                    continue
            res = fns[consumer](pairs, **consumer_kw)
            bad = _failed_ids(consumer, pairs, res.errors)
            skip_why = {i: w for i, w in (getattr(res, "skip_ids", None) or [])}
            if consumer == "glyphdb_admit":
                skip_why.update(retry_reasons(getattr(res, "reasons", None)))
                skip_why.update(readback_mismatch(pairs, set(skip_why) | bad, consumer_kw.get("db_path")))
            if skip_why:
                record_skips(log, {e.id: e for e, _ in pairs if e.id in skip_why}, skip_why)
            seen: dict = {}
            for e, _ in pairs:
                if e.id not in bad and e.id not in skip_why:
                    seen.setdefault(e.id, e)
            n = log.mark_consumed(consumer, seen.values(), note=NOTE) if seen else 0
            out[consumer] = {**res.to_dict(), "marked": n, "left": sorted(bad),
                             **({"skipped_stale": len(stale_ids), "skipped_stale_ids": stale_ids} if stale_ids else {})}
    return out


def touched(res: dict) -> bool:
    """这一轮记了账（库或消费记账变了）：要再推一次。"""
    return any(isinstance(r, dict) and r.get("marked") for r in res.values())
