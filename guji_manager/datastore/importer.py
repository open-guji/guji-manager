"""guji-workspace（某个 git 提交）→ 中心库（2026-11-18 起 Cloudflare D1，经 ``d1conn``），幂等（GUJI-603）。

做法：扫出该提交里每个工作区「应有的行」（scope.py），和库里现有的行按主键比
raw 的 sha256，只写有差别的；每写一行在 ``changes`` 记一条、分配全局递增的 rev。
同一提交重跑：0 写入，rev 不动。

D1 没有交互式事务和锁：先读（库版本、现有行的 row_sha）、在本机算好全部写入，退出事务时一批提交，
带「守卫」核对库版本没被别人动过（动过就整次不写、抛 ``d1conn.Stale``）。一次写得多会分几段提交，
每段自己原子、带守卫；数据行和它的 changes 记录总在同一段里，中途失败重跑即补齐（差分写）。
rev、import_id 不再由库里的序列发：按读到的库版本往上顺延（守卫保证没人插队）。

库里不算 sha256：每行存 ``row_sha``（= scope.fingerprint），差分直接比它。
整文件表 files 一行 raw＋doc 到 1.5 MB 时原文先传 R2（Worker ``/v1/file-bodies``），表里 raw 存空串、``body_r2=1``。

删除：某行在提交里没了 → 库里也删（镜像）。但 ``append_only`` 的台账（events、consumed、
anchors）发现要删行就中止，除非显式 ``allow_delete``——防止拿旧提交把新人裁冲掉。
行号变了但内容没变（字形库导出重排）只更新 src_line，不算变更、不记 rev。
"""

from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from dataclasses import dataclass, field

from . import gitsource
from .d1conn import JSON_COLS, Rollback, change_stmts, insert_stmts
from .changes_tables import REV_HEAD_EXPR
from .d1sql import NOW
from .scope import BLOB_TABLES, EVENT_TABLES, TABLES, Row, ScanResult, fingerprint, scan_files, sha256

SCHEMA_FILE = "schema_d1.sql"
#: files 一行 raw＋doc 到这么大就把原文放 R2（D1 一行上限 2 MB；与 Worker files.ts ROW_BUDGET 同口径）
ROW_BUDGET = 1_500_000
R2_BODY_MIN = 1_000_000
#: 一段（一条 INSERT 的 JSON 参数）里行的大致字节上限
PIECE_BYTES = 1_200_000


from . import close_gate as _close_gate
from . import pending_u_gate as _pending_u
from . import pending_cands_gate as _pending_cands
from . import pending_shrink_gate as _pending_shrink
from . import uid_push_gate as _uid_push
from .uid_push_gate import UidPushUnmainRefused  # noqa: F401  （调用方从 importer 取）
from .pending_u_gate import PendingUidRefused  # noqa: F401  （调用方从 importer 取）
from .close_gate import CloseGateRefused  # noqa: F401


class DeleteRefused(RuntimeError):
    pass


class HumanVoidRefused(RuntimeError):
    """这次推库会把新的「人裁作废标记」推上中心库（红线硬闸，2026-12-01 CV0 要、GM2 做）。"""


class EvictedRepushRefused(DeleteRefused):
    """这次推库把撤过例的实例／范本又推进了库（撤例行的时间晚于它入库的时间；GM2-1223，殿本 913 个事故）。"""


class DanglingExemplarRefused(DeleteRefused):
    """这次推库删实例、却留下同 id 的范本又没有撤例记录（悬空范本闸 a，2026-12-01 CV0 要、GM2 做）。"""


#: 人裁作废标记文件（`feedback.glyph_audit._void_human_event` 追加；cv `lookup.stale_human_marks` 读）
STALE_VERDICTS = "feedback/lists/stale_verdicts.tsv"
#: 实推放行凭据：演练（``--dry-run``）报出的 ``voids.fingerprint``（``guji db push --approve-voids``）
APPROVE_VOIDS_ENV = "GUJI_APPROVE_VOIDS"
#: 悬空范本闸 a 的应急放行（只给知道自己在干什么的人：之后要用 ``datastore.dangling_exemplars`` 清掉）
ALLOW_DANGLING_ENV = "GUJI_ALLOW_DANGLING_EXEMPLARS"
#: 撤例后又推回闸的应急放行（确认撤例记错了、这些实例本就该在，才用）
GS_EXEMPLARS = "output/glyph_store/exemplars.jsonl"
GS_EVICTIONS = "output/glyph_store/evictions.jsonl"


def voids_fingerprint(cells: list[dict]) -> str:
    """演练清单指纹：各工作区新增作废标记整行（排序）的 sha256 前 16 位。清单变一行，指纹就变，旧凭据不认。"""
    h = hashlib.sha256()
    for line in sorted(f"{c['ws']}\t{c['line']}" for c in cells):
        h.update(line.encode("utf-8") + b"\n")
    return h.hexdigest()[:16]


def _new_void_lines(cur, ws: str, rows: list[Row], plan: Plan) -> list[dict]:
    """这次推库让 ``stale_verdicts.tsv`` 多出来的行（库里没有、本地有）：每行一格人裁被作废。
    只在这个文件真有改动时才读库里的原文比。"""
    if not any(r.src_path == STALE_VERDICTS for r in plan.inserts + plan.updates):
        return []
    local = "".join(r.raw for r in sorted((r for r in rows if r.src_path == STALE_VERDICTS),
                                          key=lambda r: r.src_line))
    cur.execute("SELECT raw FROM file_chunks WHERE ws = %s AND src_path = %s ORDER BY src_line", (ws, STALE_VERDICTS))
    central = "".join(str(r[0]) for r in cur.fetchall())
    have = set(central.splitlines())
    out = []
    for ln in local.splitlines():
        if ln.strip() and not ln.startswith("#") and ln not in have:
            f = ln.split("\t")
            out.append({"ws": ws, "cell": f[0], "cut": f[1] if len(f) > 1 else "",
                        "reason": f[2] if len(f) > 2 else "", "line": ln})
            have.add(ln)
    return out


def _dangling_after(cur, ws: str, by_tbl: dict[str, list[Row]], inst_plan: Plan,
                    only_paths: set[str] | None) -> list[str]:
    """推完以后会悬空的范本：这次删了的实例 id，范本还在（推完的样子），又没有撤例记录。
    正常 ``evict_instance`` 同时删范本、记撤例，不会出现在这里。"""
    gone = {k[0] for k in inst_plan.deletes}
    if not gone:
        return []
    if only_paths is None or GS_EXEMPLARS in only_paths:
        ex = {r.key[2] for r in by_tbl["glyph_exemplars"]}
    else:
        ex = {k[2] for k in load_existing(cur, "glyph_exemplars", ws)}
    cand = gone & ex
    if not cand:
        return []
    ev = {k[0] for k in load_existing(cur, "glyph_evictions", ws)}
    if only_paths is None or GS_EVICTIONS in only_paths:
        ev |= {r.key[0] for r in by_tbl["glyph_evictions"]}
    return sorted(cand - ev)


_RULING_KEYS = ("event", "events", "human_event", "decision", "ruling", "decision_id")


def _evidence_events(evidence) -> list[str]:
    """evidence 里指到的裁定事件号（event／human_event 等，可为串或串列表）。读不出 JSON 按没有。"""
    if isinstance(evidence, str):
        try:
            evidence = json.loads(evidence) if evidence.strip() else {}
        except ValueError:
            return []
    if not isinstance(evidence, dict):
        return []
    out: list[str] = []
    for k in _RULING_KEYS:
        v = evidence.get(k)
        out += [str(x) for x in v if x] if isinstance(v, list) else ([str(v)] if v else [])
    return out


def _label_without_ruling(cur, ws: str, plan: Plan) -> list[str]:
    """这次推库里「新增入库、或把已有入库的字改了」、却**找不到裁定**的行（只告警，不拦）：
    evidence 没带事件号，或带了但 text_decision 里没有这个事件（直连写库，如殿本 freemdict-42/54/63-1204、
    ZM-sheldon-pages 共 6 格，CV3 12-23：库标和书文不同，裁定表里没有对应行，按裁定做的普查看不见）。
    改图、改来路这类不改字的更新不在内；借库物化行（provenance 以 borrow 开头）不算。
    返回「实例号（字，来路，缘由）」说明串。"""
    new = [r for r in plan.inserts if (r.cols or {}).get("char")]
    upd = [r for r in plan.updates if (r.cols or {}).get("char")]
    old: dict[str, str] = {}
    ids = [r.key[0] for r in upd]
    for n in range(0, len(ids), 40):
        part = ids[n:n + 40]
        cur.execute('SELECT instance_id, "char" FROM glyph_admissions WHERE ws = %s AND instance_id = ANY(%s)', [ws, part])
        old.update({i: c for i, c in cur.fetchall()})
    cand = [r for r in new + [u for u in upd if old.get(u.key[0]) != u.cols.get("char")]
            if not str(r.cols.get("provenance") or "").startswith("borrow")]
    evs = sorted({e for r in cand for e in _evidence_events(r.cols.get("evidence"))})
    have: set[str] = set()
    for n in range(0, len(evs), 40):
        part = evs[n:n + 40]
        cur.execute("SELECT id FROM text_decision WHERE ws = %s AND id = ANY(%s)", [ws, part])
        have |= {i for (i,) in cur.fetchall()}
    out = []
    for r in cand:
        c, es = r.cols, _evidence_events(r.cols.get("evidence"))
        if es and all(e in have for e in es[:1]):
            continue
        out.append(f"{r.key[0]}（{c.get('char')}，{c.get('provenance') or '?'}，"
                   f"{'事件不在裁定表' if es else '没带事件号'}）")
    return out


def _ts_digits(v) -> str:
    """时间串只留数字、取前 14 位（兼容 2026-12-04T01:02:03Z 与 20261204T010203）；空串表示读不出。"""
    return "".join(c for c in str(v or "") if c.isdigit())[:14]


#: 撤例说明里出现这些词，说明是图本身的问题（切坏、不净、图错字）：人裁也不能让坏图进库，照拦。
IMAGE_EVICT_WORDS = ("图", "圖", "切坏", "切壞", "不净", "不淨", "脏", "髒", "残", "殘", "遮挡", "遮擋")
RELEASED_REPUSH: list[str] = []                 # 本进程里被「新人裁」放行的实例号（留记录，推库后由调用方读）


def _base_event(eid: str) -> str:
    """补记行 ``bf:<原票号>`` 与原票是同一次人裁：比「是不是同一条依据」时去掉前缀，
    不然把当初撤掉的那张票补记一遍就算「新人裁」绕过撤例（c8-own-vote-backfill-1223，CV0 12-23）。"""
    return eid[3:] if eid.startswith("bf:") else eid


def _released_by_new_ruling(cur, ws: str, ids: list[str], by_tbl, ev_at: dict[str, str],
                            ev_reason: dict[str, str]) -> set[str]:
    """撤例只对当时那条入库事件有效：入库行带着一条**不是当初被撤样本所依据**（读不出旧事件时退回「晚于撤例」）、level=human、确认过的裁定事件号来，
    且撤例说明不是图的问题，就算新入库，放行（GM2 12-23，康熙 04 整簇点选 12 格「閒」被撤例再推闸误拦）。
    撤例说明提到图／切坏／不净的照拦。读不出事件时间的不放。"""
    if not ids:
        return set()
    evs_of: dict[str, list[str]] = {}
    for r in by_tbl.get("glyph_admissions", []):
        if r.key[0] in ids:
            evs_of[r.key[0]] = _evidence_events((r.cols or {}).get("evidence"))
    allev = sorted({e for v in evs_of.values() for e in v})
    info: dict[str, tuple[str, bool]] = {}
    for n in range(0, len(allev), 40):
        part = allev[n:n + 40]
        cur.execute("SELECT id, ts, level, confirmed FROM text_decision WHERE ws = %s AND id = ANY(%s)", [ws, part])
        for eid, ts, lv, conf in cur.fetchall():
            info[eid] = (_ts_digits(ts), (lv or "human") == "human" and bool(conf))
    old_evs: dict[str, set[str]] = {}               # 当初被撤那条样本（中心库入库行）依据的事件
    for n in range(0, len(ids), 40):
        part = ids[n:n + 40]
        cur.execute("SELECT instance_id, evidence FROM glyph_admissions WHERE ws = %s AND instance_id = ANY(%s)", [ws, part])
        for iid, evd in cur.fetchall():
            old_evs[iid] = {_base_event(e) for e in _evidence_events(evd)}
    out: set[str] = set()
    for i in ids:
        if any(w in ev_reason.get(i, "") for w in IMAGE_EVICT_WORDS):
            continue
        for e in evs_of.get(i, []):
            ts, ok = info.get(e, ("", False))
            # 按事件比：依据的人裁事件不是当初被撤那条所依据的，就是新入库；读不出旧事件时才退回比时间
            fresh = (_base_event(e) not in old_evs[i]) if old_evs.get(i) else bool(ts and ts > ev_at[i])
            if ok and ts and fresh:
                out.add(i)
                RELEASED_REPUSH.append(f"{ws}/{i}（新人裁 {e}）")
                break
    return out


def _evicted_repush(cur, ws: str, by_tbl: dict[str, list[Row]], plans: dict[str, Plan],
                    only_paths: set[str] | None) -> list[str]:
    """这次新进库的实例／范本里，有撤例记录、撤例时间不早于它入库时间、**且撤例那行的字＝这次要入库的字**的 id；
    返回「id（撤「甲」，现入「乙」）」说明串。

    不看字会误拦（ZM 12-23）：改键把新样本放到被撤过的旧号上（如 v2:vol01:10:9:12 撤「曰」、现「無」）是正常的；
    撤例行或入库行读不出字时不能判断，按拦处理、说明里写「字读不出」。任一时间读不出、没有入库行的比不了，不拦。
    撤例之后又正常入库（入库时间晚于撤例）的不算。只看这次推库新增的行，库里已有的存量不拦（另行清理）。"""
    ins, exs = plans["glyph_instances"].inserts, plans["glyph_exemplars"].inserts
    new = {r.key[0] for r in ins} | {r.key[2] for r in exs}
    if not new:
        return []
    now_chars: dict[str, set[str]] = {}
    for r in exs:
        if r.key[1]:
            now_chars.setdefault(r.key[2], set()).add(r.key[1])
    for r in ins:
        lab = (r.cols or {}).get("label")
        if lab:
            now_chars.setdefault(r.key[0], set()).add(lab)
    ev_at: dict[str, str] = {}
    ev_chars: dict[str, set[str]] = {}          # 在 ev_at 那个时刻及之后的撤例行的字（None 记成 ""）
    rows_ev: list[tuple[str, str, str]] = []    # (instance_id, at, char)
    row_reason: list[tuple[str, str, str]] = []  # (instance_id, at, reason)：每行各自的说明，判「撤例作废」用（ev_reason 是拼起来的）
    ev_reason: dict[str, str] = {}              # 撤例说明（本机撤例行＋中心库撤例行，拼起来只用来判断是不是图的问题）
    for k in load_existing(cur, "glyph_evictions", ws):
        if k[0] in new:
            rows_ev.append((k[0], _ts_digits(k[1]), ""))
    central_ids = sorted({i for i, _, _ in rows_ev})
    central_char: dict[tuple[str, str], str] = {}
    for n in range(0, len(central_ids), 40):
        part = central_ids[n:n + 40]
        cur.execute('SELECT instance_id, at, "char", reason FROM glyph_evictions WHERE ws = %s AND instance_id = ANY(%s)', [ws, part])
        for iid, at, ch, why in cur.fetchall():
            central_char[(iid, _ts_digits(at))] = ch or ""
            ev_reason[iid] = ev_reason.get(iid, "") + " " + (why or "")
            row_reason.append((iid, _ts_digits(at), why or ""))
    rows_ev = [(i, at, central_char.get((i, at), "")) for i, at, _ in rows_ev]
    if only_paths is None or GS_EVICTIONS in only_paths:
        for r in by_tbl["glyph_evictions"]:
            if r.key[0] in new:
                rows_ev.append((r.key[0], _ts_digits(r.key[1]), (r.cols or {}).get("char") or ""))
                ev_reason[r.key[0]] = ev_reason.get(r.key[0], "") + " " + ((r.cols or {}).get("reason") or "")
                row_reason.append((r.key[0], _ts_digits(r.key[1]), (r.cols or {}).get("reason") or ""))
    for iid, at, ch in rows_ev:
        if iid not in ev_at or at > ev_at[iid]:
            ev_at[iid], ev_chars[iid] = at, {ch}        # 取最晚的撤例行
        elif at == ev_at[iid]:
            ev_chars[iid].add(ch)
    from ..ops.evict_void import voided_instances       # 撤例作废（GM2 12-25）：最晚一条撤例行是单上登记的作废记录、且指向的原撤例行在，才放这一个
    voided = voided_instances(row_reason)
    cand = sorted(i for i in new if i in ev_at and i not in voided)
    if not cand:
        return []
    adm: dict[str, str] = {}
    local = {r.key[0]: r.cols.get("admitted_at") for r in by_tbl["glyph_admissions"]}
    for i in cand:
        if i in local:
            adm[i] = _ts_digits(local[i])
    rest = [i for i in cand if i not in adm]
    for n in range(0, len(rest), 40):
        part = rest[n:n + 40]
        cur.execute("SELECT instance_id, admitted_at FROM glyph_admissions WHERE ws = %s AND instance_id = ANY(%s)",
                    [ws, part])
        for iid, at in cur.fetchall():
            adm[iid] = _ts_digits(at)
    out = []
    released = _released_by_new_ruling(cur, ws, [i for i in cand if adm.get(i) and ev_at[i] and adm[i] <= ev_at[i]],
                                       by_tbl, ev_at, ev_reason)
    for i in cand:
        if not (adm.get(i) and ev_at[i] and adm[i] <= ev_at[i]):
            continue
        if i in released:
            continue
        evc, nowc = {c for c in ev_chars[i] if c}, now_chars.get(i, set())
        if evc and nowc and not (evc & nowc):
            continue                                    # 撤的是别的字：改键换样本，正常
        what = ("字读不出" if not (evc and nowc) else "同字")
        out.append(f"{i}（撤「{''.join(sorted(evc)) or '?'}」，现入「{''.join(sorted(nowc)) or '?'}」，{what}）")
    return out


#: 字形库账本表：本地一整张表突然是空的、库里却有一大批，多半是本机 glyph.db／glyph_store 被删后重建成了空壳
#: （2026-11-04 殿本账本被清空，GUJI-事故）。这类删除即使是「整表缺」也不放行，除非 ``allow_delete``。
GLYPH_LEDGER_TABLES = frozenset({"glyphs", "glyph_exemplars", "glyph_admissions", "glyph_instances", "glyph_sources"})
LEDGER_EMPTIED_MIN = 50


def emptied_ledger(tbl: str, n_existing: int, n_local: int, n_deletes: int) -> bool:
    """库里 ``n_existing`` 行、本地只剩 ``n_local`` 行、要删 ``n_deletes`` 行：是不是「账本被清空」。
    改键重写（删得多但插得也多）不算：本地行数比库里少了 5% 以上、且删的行也到 5% 以上才算
    （2026-11-10 史記 6,465→3,554 是 55%，原先「一半」的门槛没拦住）。"""
    return (tbl in GLYPH_LEDGER_TABLES and n_existing >= LEDGER_EMPTIED_MIN
            and n_deletes * 20 >= n_existing and n_local * 20 < n_existing * 19)


def apply_schema(conn) -> None:
    """D1 的表结构由迁移／部署时建（``schema_d1.sql``，由 guji-workspace-data ``d1/gen_schema.py`` 生成），导入时不再建表。"""
    return None


def scan_commit(repo, commit: str, only_ws: set[str] | None = None) -> list[ScanResult]:
    tree = gitsource.list_tree(repo, commit)
    reader = gitsource.BlobReader(repo)
    try:
        out = []
        for d, files in gitsource.workspaces_in_tree(tree).items():
            items = [(rel, (lambda oid=oid: reader.read(oid))) for rel, oid in files]
            res = scan_files(items, d)
            if only_ws and res.ws not in only_ws and d not in only_ws:
                continue
            out.append(res)
        return out
    finally:
        reader.close()


# ─── 差分（纯函数，可单测） ─────────────────────────────────────────────

@dataclass
class Plan:
    inserts: list[Row] = field(default_factory=list)
    updates: list[Row] = field(default_factory=list)       # 内容变了
    moves: list[Row] = field(default_factory=list)         # 只是行号变了
    deletes: list[tuple] = field(default_factory=list)     # 主键（不含 ws）
    old_sha: dict[tuple, str] = field(default_factory=dict)

    @property
    def n_changes(self) -> int:
        return len(self.inserts) + len(self.updates) + len(self.deletes)


def key_sorted_paths(rows: list[Row]) -> set[str]:
    """哪些文件里的行严格按主键升序（没有重复键）。这些文件还原时按主键排就能逐字节还原，行号不用记准。"""
    last: dict[str, tuple] = {}
    bad: set[str] = set()
    for r in rows:
        p = r.src_path
        if p in last and not (last[p] < r.key):
            bad.add(p)
        last[p] = r.key
    return set(last) - bad


def diff(rows: list[Row], existing: dict[tuple, tuple[str, int]], key_ordered: bool = False) -> Plan:
    """``existing``：{主键: (fingerprint, src_line)}。

    ``key_ordered``（表定义 ``key_ordered``）：文件里行严格按主键升序时，只是行号变了的行不推（``moves`` 为空）；
    库里这些行的 ``src_line`` 可能过时，还原按主键排（``materialize``）。"""
    plan = Plan()
    want: dict[tuple, Row] = {}
    for r in rows:
        want[r.key] = r                   # 主键重复：后者覆盖（scope 已记入问题）
    sorted_paths = key_sorted_paths(rows) if key_ordered else set()
    for k, r in want.items():
        old = existing.get(k)
        if old is None:
            plan.inserts.append(r)
        elif old[0] != fingerprint(r):
            plan.updates.append(r)
            plan.old_sha[k] = old[0]
        elif old[1] != r.src_line and r.src_path not in sorted_paths:
            plan.moves.append(r)
    for k, (sha, _) in existing.items():
        if k not in want:
            plan.deletes.append(k)
            plan.old_sha[k] = sha
    return plan


# ─── 读写库 ─────────────────────────────────────────────────────────────

def _columns(cur, tbl: str) -> list[tuple[str, str]]:
    """[(列名, 类型)]，按建表顺序。"""
    cur.execute("SELECT name, type FROM pragma_table_info(%s) ORDER BY cid", (tbl,))
    return [(r[0], "jsonb" if r[0] in JSON_COLS else str(r[1]).lower()) for r in cur.fetchall()]


def _pk_cols(tbl: str) -> list[str]:
    return ["ws", *TABLES[tbl].key]


def load_existing(cur, tbl: str, ws: str, paths: set[str] | None = None) -> dict[tuple, tuple[str, int]]:
    """``paths`` 给了就只取这些文件的行（``import_scans(only_paths=)``）。"""
    keys = TABLES[tbl].key
    sel = ", ".join(keys) + ", " if keys else ""
    where, args = "ws = %s", [ws]
    if paths is not None:
        where += " AND src_path = ANY(%s)"
        args.append(sorted(paths))
    cur.execute(f"SELECT {sel}row_sha, src_line FROM {tbl} WHERE {where}", args)
    n = len(keys)
    return {tuple(r[:n]): (r[n], r[n + 1]) for r in cur.fetchall()}


def _doc_json(doc) -> str | None:
    return None if doc is None else json.dumps(doc, ensure_ascii=False)


def body_in_r2(row: Row) -> bool:
    """files 这一行的原文要不要放 R2（与 Worker files.ts 同口径）。"""
    if row.tbl != "files":
        return False
    n = len(row.raw.encode("utf-8"))
    if n >= R2_BODY_MIN:
        return True
    d = _doc_json(row.doc)
    return n + (len(d.encode("utf-8")) if d and len(d.encode("utf-8")) < ROW_BUDGET else 0) >= ROW_BUDGET


def _record(row: Row, ws: str, rev: int, cols: list[tuple[str, str]]) -> tuple:
    base = {"ws": ws, "src_path": row.src_path, "src_line": row.src_line,
            "raw": row.raw, "rev": rev, "row_sha": fingerprint(row), "body_r2": 0}
    if TABLES[row.tbl].has_doc:
        base["doc"] = row.doc
        if row.tbl == "files" and row.doc is not None and len(_doc_json(row.doc).encode("utf-8")) >= ROW_BUDGET:
            base["doc"] = None
        # 11-24 GM4：files.doc、anchors.doc 与 raw 同内容（共约 35 MB），不再写（读者改读 raw）。anchors.doc 是 NOT NULL 且 D1 删不掉列，写空串
        if row.tbl == "files":
            base["doc"] = None
        elif row.tbl == "anchors":
            base["doc"] = ""
    if body_in_r2(row):
        base["raw"], base["body_r2"] = "", 1
    for k, v in zip(TABLES[row.tbl].key, row.key):
        base[k] = v
    base.update(row.cols)
    out = []
    for c, typ in cols:
        v = base.get(c)
        if v is not None and typ == "jsonb":
            v = json.dumps(v, ensure_ascii=False)
        elif isinstance(v, (dict, list)):
            v = json.dumps(v, ensure_ascii=False, sort_keys=True)
        out.append(v)
    return tuple(out)


def _pieces(rows: list, size=lambda r: len(r.raw.encode("utf-8")) * 2 + 300) -> list[list]:
    """按大致字节切段（一段的行和它们的 changes 一起提交）。"""
    out, part, n = [], [], 0
    for r in rows:
        k = size(r)
        if part and n + k > PIECE_BYTES:
            out.append(part)
            part, n = [], 0
        part.append(r)
        n += k
    if part:
        out.append(part)
    return out


def _upsert_stmts(typed, tbl: str, ws: str, rows: list[Row], revs: list[int]) -> list:
    cols = [c for c, _ in typed]
    pk = _pk_cols(tbl)
    upd = ", ".join(f"{c} = excluded.{c}" for c in cols if c not in pk)
    return insert_stmts(tbl, cols, [_record(r, ws, revs[i], typed) for i, r in enumerate(rows)],
                        conflict=f"ON CONFLICT ({', '.join(pk)}) DO UPDATE SET {upd}, ingested_at = {NOW}")


def _move_stmts(tbl: str, ws: str, rows: list[Row]) -> list:
    """只改行号（内容没变）。"""
    pk = _pk_cols(tbl)
    data = json.dumps([[ws, *r.key, r.src_line] for r in rows], ensure_ascii=False)
    cond = " AND ".join(f"{tbl}.{c} = j.value->>{i}" for i, c in enumerate(pk))
    return [(f"UPDATE {tbl} SET src_line = j.value->>{len(pk)} FROM json_each(?) AS j WHERE {cond}", [data])]


def _delete_stmts(tbl: str, ws: str, keys: list[tuple]) -> list:
    if not keys:
        return []
    pk = TABLES[tbl].key
    if not pk:
        return [(f"DELETE FROM {tbl} WHERE ws = ?", [ws])]
    sel = ", ".join(f"value->>{i}" for i in range(len(pk)))
    out = []
    for i in range(0, len(keys), 5000):
        data = json.dumps([list(k) for k in keys[i:i + 5000]], ensure_ascii=False)
        out.append((f"DELETE FROM {tbl} WHERE ws = ? AND ({', '.join(pk)}) IN (SELECT {sel} FROM json_each(?))",
                    [ws, data]))
    return out


class _Revs:
    """在守卫下顺延的 rev 号（代替 Postgres 序列）。"""

    def __init__(self, last: int):
        self.last = last

    def take(self, n: int) -> list[int]:
        out = list(range(self.last + 1, self.last + 1 + n))
        self.last += n
        return out


def current_rev(cur) -> int:
    cur.execute(f"SELECT {REV_HEAD_EXPR}")
    return cur.fetchone()[0]


@dataclass
class ImportReport:
    commit: str
    import_id: int | None = None
    rev_from: int = 0
    rev_to: int = 0
    per_table: dict = field(default_factory=dict)
    per_ws: dict = field(default_factory=dict)
    problems: dict = field(default_factory=dict)
    skipped: dict = field(default_factory=dict)
    invalid_events: list = field(default_factory=list)   # 应急放行时记下的不合规事件（event_check）
    dry_run: bool = False
    #: 这次推库新增的人裁作废标记（演练时看这里：n、fingerprint、cells、approved）；没有为 None
    voids: dict | None = None
    #: 这次新推的开着的待审条目里 u 不在身份账／格号与 u 错位的（``pending_u_gate``）；演练只报不拦
    pending_u: list | None = None
    #: 过不了关单闸预检的关单行（``close_gate``）；档位 warn 时只提示照推
    close_bad: list | None = None
    #: 这次新开的待审卡里没带候选字 cands/1 的（``pending_cands_gate``）；演练只报不拦
    pending_no_cands: list | None = None
    #: 这次推库里新增或改字的入库行没带裁定事件号的（``_label_without_ruling``）；只告警不拦
    label_no_ruling: list | None = None
    #: 这次推库新增的、不是 main 包入的 advance 账行（``uid_push_gate``）；演练只报不拦
    uid_unmain: list | None = None
    repush_released: list | None = None       # 撤过例、但带晚于撤例的人裁事件而放行的实例（留记录）
    #: 外键父表行（books／workspaces）和所在文件登记并成一组的组数、没配成对（装不下一段）的文件数（演练也报）
    parent_paired: dict | None = None

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def import_commit(conn, repo, commit: str = "HEAD", *, only_ws: set[str] | None = None,
                  allow_delete: bool = False, actor: str | None = None,
                  dry_run: bool = False, source: str = "git:open-guji/guji-workspace"
                  ) -> ImportReport:
    commit = gitsource.resolve(repo, commit)
    scans = scan_commit(repo, commit, only_ws)
    return import_scans(conn, scans, label=commit, allow_delete=allow_delete, actor=actor,
                        dry_run=dry_run, source=source)


def _import_scans(conn, scans: list[ScanResult], *, label: str, allow_delete: bool = False,
                 actor: str | None = None, dry_run: bool = False, source: str = "",
                 guard=None, only_paths: set[str] | None = None) -> ImportReport:
    """把扫描结果写进库（幂等差分）。``guard(cur)`` 在读库版本之后、算写入之前调用，抛错即整次不写
    （``db push`` 用它比版本号）；之后库被别人写过，提交时守卫失败抛 ``d1conn.Stale``。
    ``label`` 记进 ``imports.git_commit``。

    ``only_paths``：只差分这些文件（扫描里别的行不看，库里别的文件不动）。给一次性改几个文件的脚本用
    （如 ``feedback.migrate_v1``），省得为了改几行台账把整个工作区连图带库拉下来再整推。"""
    commit = label
    rep = ImportReport(commit=commit, dry_run=dry_run)
    with conn.transaction(guard=True):
        cur = conn.cursor()
        if guard is not None:
            guard(cur)
        rep.rev_from, last_import = conn.heads()
        rep.import_id = last_import + 1
        revs = _Revs(rep.rev_from)
        per_ws = conn.changes_per_ws()          # 分表模式：变更记进各工作区自己的 ch_ 表
        conn.add_group([("INSERT INTO imports (import_id, source, git_commit, actor, rev_from) VALUES (?, ?, ?, ?, ?)",
                         [rep.import_id, source, commit, actor, rep.rev_from])])
        refused = []
        voids: list[dict] = []
        dangling: list[str] = []
        repush: list[str] = []
        no_ruling: list[str] = []
        pending_u: list[dict] = []
        closing: list[dict] = []
        uid_unmain: list[dict] = []
        pending_nc: list[dict] = []
        pending_lost: list[dict] = []
        log_shrunk: list[str] = []
        plans: list[tuple[str, str, Plan, list[Row]]] = []
        for sc in scans:
            by_tbl: dict[str, list[Row]] = {t: [] for t in TABLES}
            for r in sc.rows:
                if only_paths is None or r.src_path in only_paths:
                    by_tbl[r.tbl].append(r)
            rep.problems[sc.ws] = sc.problems
            rep.skipped[sc.ws] = dict(Counter(_top(p) for p in sc.skipped))
            ws_plans: dict[str, Plan] = {}
            for tbl in TABLES:
                existing = load_existing(cur, tbl, sc.ws, only_paths)
                plan = diff(by_tbl[tbl], existing, key_ordered=TABLES[tbl].key_ordered)
                if (plan.deletes and not allow_delete
                        and emptied_ledger(tbl, len(existing), len(by_tbl[tbl]), len(plan.deletes))):
                    refused.append(f"{sc.ws}/{tbl}: 本地只有 {len(by_tbl[tbl])} 行、库里有 {len(existing)} 行，"
                                   f"要删 {len(plan.deletes)} 行——像是本机字形库被清空后推上来的")
                if plan.deletes and TABLES[tbl].append_only and not allow_delete:
                    refused.append(f"{sc.ws}/{tbl}: 要删 {len(plan.deletes)} 行"
                                   f"（如 {plan.deletes[0]}）")
                plans.append((sc.ws, tbl, plan, by_tbl[tbl]))
                ws_plans[tbl] = plan
                if tbl == "pending_items" and not allow_delete and (plan.deletes or plan.updates):
                    pending_lost += _pending_shrink.check_push(
                        cur, sc.ws, {k[0] for k in plan.deletes} | {r.src_path for r in plan.updates}, by_tbl[tbl])
                if tbl in _pending_shrink.LOG_SHRINK_TABLES and not allow_delete and plan.deletes:
                    _sh = _pending_shrink.shrunk_log_files(existing, plan.deletes)
                    if _sh:
                        log_shrunk.append(_pending_shrink.log_message(tbl, _sh))
                if tbl == "file_chunks":
                    voids += _new_void_lines(cur, sc.ws, by_tbl[tbl], plan)
                elif tbl == "glyph_admissions" and (plan.inserts or plan.updates):
                    no_ruling += [f"{sc.ws}/{i}" for i in _label_without_ruling(cur, sc.ws, plan)]
                elif tbl == "glyph_instances":
                    dangling += [f"{sc.ws}/{i}" for i in _dangling_after(cur, sc.ws, by_tbl, plan, only_paths)]
                elif tbl == "uid_ledger" and plan.inserts:
                    uid_unmain += _uid_push.check_push(sc.ws, by_tbl[tbl], {r.key for r in plan.inserts})
                elif tbl == "pending_items" and (plan.inserts or plan.updates):
                    closing += _close_gate.closing_rows(by_tbl[tbl], plan.inserts + plan.updates, {v[0] for v in existing.values()})
                    pending_u += _pending_u.check_push(cur, sc.ws, by_tbl[tbl],
                                                       {r.key for r in plan.inserts + plan.updates},
                                                       by_tbl.get("uid_ledger", []))
                    pending_nc += _pending_cands.check_push(sc.ws, by_tbl[tbl], {r.key for r in plan.inserts + plan.updates})
                    _tz = _pending_cands.top_zero(sc.ws, by_tbl[tbl], {r.key for r in plan.inserts + plan.updates})
                    if _tz:      # 只告警不拒推（写入口 ItemStore.put 已自动改正；这里兜底看绕过它的写法，QTW 12-23）
                        import sys as _sys
                        print(f"警告：{sc.ws} 有 {len(_tz)} 张开着的卡 cands.list 有候选而 top 缺或 0（网站卡面只剩「还有 N 个」）："
                              f"{', '.join(str(x['cell']) for x in _tz[:8])}；用 guji pending cands-top 改正", file=_sys.stderr)
            if "glyph_instances" in ws_plans and "glyph_exemplars" in ws_plans:
                repush += [f"{sc.ws}/{i}" for i in _evicted_repush(cur, sc.ws, by_tbl, ws_plans, only_paths)]
        from .event_check import ALLOW_INVALID_ENV, InvalidEventRefused, bad_rows, refuse_message
        bad_ev = bad_rows(r for _ws, tbl, plan, _rows in plans if tbl in EVENT_TABLES for r in plan.inserts + plan.updates)
        if bad_ev:
            rep.invalid_events = [b.show() for b in bad_ev]
            if os.environ.get(ALLOW_INVALID_ENV) != "1":
                raise InvalidEventRefused(refuse_message(bad_ev))
        if dangling and os.environ.get(ALLOW_DANGLING_ENV) != "1":
            raise DanglingExemplarRefused(
                f"这次推库删了 {len(dangling)} 个实例，同 id 的范本还在、又没有撤例记录（推上去就是悬空范本），拒推："
                f"{dangling[:10]}。撤例请走 evict_instance（同时删范本、记撤例）；确属要删，先修本地账本再推。")
        from ..retired_env import reject as _reject_env
        _reject_env("GUJI_ALLOW_EVICTED_REPUSH", "ops.evict_void（给撤例行补一条恢复，不放开整次推库）")
        if repush:
            raise EvictedRepushRefused(
                f"这次推库会把 {len(repush)} 个撤过例的实例／范本又推进库（撤例时间不早于入库时间），拒推："
                f"{repush[:10]}。本机字形库还留着撤过例的样本：先在本机撤掉（evict_instance 或删实例／范本行）再推；"
                f"撤例记错了用 ops.evict_void 补一条恢复。")
        if RELEASED_REPUSH:
            import sys
            rep.repush_released = list(RELEASED_REPUSH)
            print(f"放行：{len(RELEASED_REPUSH)} 个撤过例的实例带着晚于撤例的人裁事件，按新入库处理：{RELEASED_REPUSH[:5]}",
                  file=sys.stderr)
            RELEASED_REPUSH.clear()
        if no_ruling:
            rep.label_no_ruling = no_ruling
            import sys
            print(f"警告：这次推库有 {len(no_ruling)} 条字形库入库（新增或改字）没带裁定事件号（evidence.event／human_event），"
                  f"例：{no_ruling[:5]}。直连写库请带事件号，否则按裁定做的普查看不见；暂只告警，之后转拒写。",
                  file=sys.stderr)
        if pending_nc:
            rep.pending_no_cands = pending_nc
            if not dry_run and not _pending_cands.allowed():
                raise _pending_cands.PendingCandsRefused(_pending_cands.message(pending_nc))
        if uid_unmain:
            rep.uid_unmain = uid_unmain
            if not dry_run:
                raise UidPushUnmainRefused(_uid_push.message(uid_unmain))
        if closing:                      # 关单闸预检：在写第一批之前核整次推库（close_gate.py）
            bad_close, close_mode = _close_gate.check(closing)
            if bad_close:
                rep.close_bad = bad_close
                if close_mode == "enforce" and not dry_run:
                    raise _close_gate.CloseGateRefused(_close_gate.message(bad_close))
                import sys
                print(f"警告：{_close_gate.message(bad_close)}\n（现在只提示，照推。）", file=sys.stderr)
        if pending_u:
            rep.pending_u = pending_u
            if not dry_run and not _pending_u.allowed():
                raise _pending_u.PendingUidRefused(_pending_u.message(pending_u))
        if voids:
            fp = voids_fingerprint(voids)
            rep.voids = {"n": len(voids), "fingerprint": fp, "cells": voids,
                         "approved": os.environ.get(APPROVE_VOIDS_ENV, "").strip() == fp}
            if not dry_run and not rep.voids["approved"]:
                shown = "；".join(f"{c['ws']}/{c['cell']}（{c['reason']}）" for c in voids[:20])
                raise HumanVoidRefused(
                    f"这次推库会作废 {len(voids)} 格人裁（{STALE_VERDICTS} 新增行），缺省拒推：{shown}"
                    f"{' …' if len(voids) > 20 else ''}。\n"
                    f"该保留人裁的格改用 guji glyph-db keep-human；确要作废，先 --dry-run 演练、把清单给用户看，"
                    f"用户点头后带 --approve-voids {fp}（或 {APPROVE_VOIDS_ENV}={fp}）实推。清单变了指纹就变，要重新演练。")
        if log_shrunk:
            raise DeleteRefused("\n".join(log_shrunk))
        if pending_lost:
            raise DeleteRefused(_pending_shrink.message(pending_lost))
        if refused:
            raise DeleteRefused("只追加的台账在这个提交里少了行，拒绝导入（确认无误再加 "
                                "--allow-delete）：\n" + "\n".join(refused))
        typed_of: dict[str, list] = {}
        bodies: dict[str, str] = {}
        # 写入顺序：先 workspaces（外键），删除倒序；「文件登记」（source_files、整文件 blob 表）放最后：
        # 大批分段提交时中途断了（Stale 等），文件还没登记，下次 push 照旧认为这些文件有改动、差分补齐（11-25 全唐文账推一半的坑）
        plans.sort(key=lambda x: x[1] in FILE_TABLES)
        # 按文件同批（12-01 CV0 定缺省）：一个文件的数据行和它的文件登记（source_files 等）尽量进同一组，组按文件顺次提交；
        # 文件太大一组装不下时登记放在它最后一段。中途断了，最多一个文件「行改了、登记没跟上」（以前是整次导入里所有文件），
        # 别人 db pull 那一刻也最多碰上这一个文件。殿本 12-01 回填 level 时 D1 过载断在第 1 段，留下两个文件登记没跟上。
        parent_g, consumed = _parent_groups(plans)
        rep.parent_paired = {"groups": sum(len(v) for v in parent_g.values()),
                             "unpaired_paths": sum(len({r.src_path for r in pl.inserts + pl.updates}) for _w, t, pl, _ in plans if t in FK_PARENT_TABLES)
                             - sum(len(v) for v in parent_g.values())}
        if dry_run:
            parent_g, consumed = {}, {}
        plan_by = {(w, t): pl for w, t, pl, _ in plans}
        per_file = _per_file_groups(plans, consumed) if not dry_run else None

        def emit_per_file():
            if per_file is None or per_file.done:
                return
            per_file.done = True
            for group in per_file.groups:
                stmts = []
                for (fws, ftbl), part in group:
                    if ftbl not in typed_of:
                        typed_of[ftbl] = [c for c in _columns(cur, ftbl) if c[0] != "ingested_at"]
                    for r in part:
                        if body_in_r2(r):
                            bodies[sha256(r.raw.encode("utf-8"))] = r.raw
                    prevs = revs.take(len(part))
                    stmts += (_upsert_stmts(typed_of[ftbl], ftbl, fws, part, prevs)
                              + _change_stmts(rep.import_id, ftbl, fws, per_file.plan_of[(fws, ftbl)], list(zip(prevs, part)), [], per_ws))
                conn.add_group(stmts)
        for ws, tbl, plan, rows in plans:
            st = rep.per_table.setdefault(tbl, Counter())
            st["rows"] += len(rows)
            st["insert"] += len(plan.inserts)
            st["update"] += len(plan.updates)
            st["delete"] += len(plan.deletes)
            st["moved"] += len(plan.moves)
            w = rep.per_ws.setdefault(ws, Counter())
            w["changes"] += plan.n_changes
            if dry_run or not (plan.inserts or plan.updates or plan.moves or plan.deletes):
                continue
            for g in parent_g.get((ws, tbl), []):        # 外键父表行＋它所在文件的登记同一组
                stmts = []
                for (fws, ftbl), part in g:
                    if ftbl not in typed_of:
                        typed_of[ftbl] = [c for c in _columns(cur, ftbl) if c[0] != "ingested_at"]
                    for r in part:
                        if body_in_r2(r):
                            bodies[sha256(r.raw.encode("utf-8"))] = r.raw
                    prevs = revs.take(len(part))
                    stmts += (_upsert_stmts(typed_of[ftbl], ftbl, fws, part, prevs)
                              + _change_stmts(rep.import_id, ftbl, fws, plan_by[(fws, ftbl)], list(zip(prevs, part)), [], per_ws))
                conn.add_group(stmts)
            if per_file is not None and (ws, tbl) in per_file.tables:
                if tbl in FILE_TABLES:           # 数据表（含首灌整批的）都写完了，再按文件写「数据＋登记」
                    emit_per_file()
                for part in _pieces(plan.moves, size=lambda r: 200 + len(str(r.key))):
                    conn.add_group(_move_stmts(tbl, ws, part))
                continue
            if tbl not in typed_of:
                typed_of[tbl] = [c for c in _columns(cur, tbl) if c[0] != "ingested_at"]
            typed = typed_of[tbl]
            _done = {r.key for g in parent_g.get((ws, tbl), []) for (kk, part) in g if kk == (ws, tbl) for r in part} | consumed.get((ws, tbl), set())
            ups = [r for r in plan.inserts + plan.updates if r.key not in _done]      # 已随父表行同组写过的不再写
            for r in ups:
                if body_in_r2(r):
                    bodies[sha256(r.raw.encode("utf-8"))] = r.raw
            if _is_bulk(plan, tbl):
                # 首次灌这张表：整批记一条变更、共用一个 rev（逐行记会让 changes 白占约 60 MB）
                rev = revs.take(1)[0]
                pieces = _pieces(ups)
                for i, part in enumerate(pieces):
                    g = _upsert_stmts(typed, tbl, ws, part, [rev] * len(part))
                    if i == len(pieces) - 1:          # 最后一段带上那条整批变更：中途断了没有这条，重跑补齐
                        g += _bulk_change(rep.import_id, tbl, ws, ups, rev, per_ws)
                    conn.add_group(g)
                continue
            for part in _pieces(ups):
                prevs = revs.take(len(part))
                conn.add_group(_upsert_stmts(typed, tbl, ws, part, prevs)
                               + _change_stmts(rep.import_id, tbl, ws, plan, list(zip(prevs, part)), [], per_ws))
            for part in _pieces(plan.moves, size=lambda r: 200 + len(str(r.key))):
                conn.add_group(_move_stmts(tbl, ws, part))
        emit_per_file()                          # 没有登记表要改的情形
        if not dry_run:
            for ws, tbl, plan, _ in sorted(reversed(plans), key=lambda x: x[1] in FILE_TABLES):   # 删也是文件登记最后
                for i in range(0, len(plan.deletes), 5000):
                    part = plan.deletes[i:i + 5000]
                    drevs = revs.take(len(part))
                    conn.add_group(_delete_stmts(tbl, ws, part)
                                   + _change_stmts(rep.import_id, tbl, ws, plan, [], list(zip(drevs, part)), per_ws))
        rep.rev_to = revs.last if not dry_run else rep.rev_from
        rep.per_table = {k: dict(v) for k, v in rep.per_table.items()}
        rep.per_ws = {k: dict(v) for k, v in rep.per_ws.items()}
        conn.add_group([(f"UPDATE imports SET finished_at = {NOW}, rev_to = ?, stats = ? WHERE import_id = ?",
                         [rep.rev_to, json.dumps({"per_table": rep.per_table, "per_ws": rep.per_ws,
                                                  "problems": rep.problems, "mgr": _mgr_report()}, ensure_ascii=False),
                          rep.import_id])])
        if dry_run:
            raise Rollback()
        for h, text in bodies.items():                 # 大文件原文先进 R2（内容寻址，导入失败也无害）
            conn.put_body(h, text)
    if not dry_run:
        verify_landed(conn, rep)
    return rep


class PushNotLanded(RuntimeError):
    """提交后读回中心库，这次导入没落库（imports 行缺／没收尾／rev 对不上）。"""


def verify_landed(conn, rep: ImportReport) -> None:
    """推完读回（Book 12-02 全员规矩：推钉子账或事件后必须读回确认中心库 rev 已变才算推成；全唐文批 8 撞 Stale 没报错）。

    核这次的 ``imports`` 行（import_id＋label）在、已收尾、``rev_to`` 与本次一致；有改动的再核库里 ``max(changes.rev)``
    不小于 ``rev_to``。对不上抛 ``PushNotLanded``（命令非零退出），按 StaleBase 流程 ``guji db sync`` 后重推。"""
    cur = conn.cursor()
    cur.execute("SELECT rev_to, finished_at FROM imports WHERE import_id = %s AND git_commit = %s",
                [rep.import_id, rep.commit])
    row = cur.fetchone()
    if row is None or row[1] is None or int(row[0] or 0) != int(rep.rev_to):
        raise PushNotLanded(
            f"推库读回不符：中心库没有这次的导入 #{rep.import_id}（{rep.commit}）或没收尾／rev_to 对不上"
            f"（库里 {None if row is None else tuple(row)}，本次 rev {rep.rev_from}→{rep.rev_to}）。"
            f"多半撞了库版本守卫（Stale）却没报出来：先 guji db sync 再重推，推完再读回。")
    if rep.rev_to > rep.rev_from:
        cur.execute(f"SELECT {REV_HEAD_EXPR}")
        got = int((cur.fetchone() or [0])[0] or 0)
        if got < rep.rev_to:
            raise PushNotLanded(f"推库读回不符：库里 rev 头={got} < 本次 rev_to={rep.rev_to}（导入 #{rep.import_id}）；"
                                f"先 guji db sync 再重推。")


#: 别的表外键指向的表：按文件同批时照旧在最前面整表写
FK_PARENT_TABLES = frozenset({"workspaces", "books"})


@dataclass
class _PerFile:
    tables: set                                  # 走按文件同批的 (ws, 表)
    plan_of: dict                                # (ws, 表) → Plan
    groups: list                                 # 每组 [((ws, 表), [行…]), …]，按顺序 add_group
    done: bool = False


def _parent_groups(plans) -> tuple[dict, dict]:
    """外键父表（books、workspaces）的行和**它所在文件的登记**（source_files 等）放进同一组：要么全成、要么全不成（GM2 12-28，CV0 登记闸 #338 转硬拦的前提）。
    原先父表行先整批写、登记最后另写，中间断了就留下「行新、登记旧」。返回 ({(ws, 父表): [组…]}, {(ws, 登记表): {已被收进组的行 key}})，
    组＝[((ws, 表), [行…]), …]，父表行在前、登记行在后。这一组装不下一段（PIECE_BYTES）的文件不配对，照旧（父表先写、登记最后，推完再靠 registration_gaps 补齐）。"""
    size = lambda r: len(r.raw.encode("utf-8")) * 2 + 300  # noqa: E731
    reg_rows: dict[tuple, list] = {}
    for ws, tbl, plan, _ in plans:
        if tbl in FILE_TABLES:
            for r in plan.inserts + plan.updates:
                reg_rows.setdefault((ws, r.src_path), []).append((tbl, r))
    from .d1conn import CHUNK_STMTS, PARAM_BYTES

    def n_stmts(rows: list) -> int:
        """一段行写成几条语句（上界）：数据行按参数字节切、变更行（每行约 300 字节）同理，各加一条余量。"""
        b = sum(size(r) for r in rows)
        return 2 + (b // PARAM_BYTES + 1) + (len(rows) * 300 // PARAM_BYTES + 1)

    groups: dict[tuple, list] = {}
    consumed: dict[tuple, set] = {}
    for ws, tbl, plan, _ in plans:
        if tbl not in FK_PARENT_TABLES:
            continue
        by_path: dict[str, list] = {}
        for r in plan.inserts + plan.updates:
            by_path.setdefault(r.src_path, []).append(r)
        for path, rows in by_path.items():
            regs = reg_rows.get((ws, path), [])
            if not regs or sum(size(r) for r in rows) + sum(size(r) for _, r in regs) > PIECE_BYTES:
                continue
            by_tt: dict[str, list] = {}
            for t, r in regs:
                by_tt.setdefault(t, []).append(r)
            if n_stmts(rows) + sum(n_stmts(rr) for rr in by_tt.values()) > CHUNK_STMTS // 2:
                continue                         # 语句数太多：一组超过 d1conn 的单批语句上限会整批报错，不配对（留余量取一半）
            g = [((ws, tbl), rows)]
            by_t: dict[str, list] = {}
            for t, r in regs:
                by_t.setdefault(t, []).append(r)
            for t, rr in by_t.items():
                g.append(((ws, t), rr))
                consumed.setdefault((ws, t), set()).update(r.key for r in rr)
            groups.setdefault((ws, tbl), []).append(g)
    return groups, consumed


def _per_file_groups(plans, consumed: dict | None = None) -> _PerFile | None:
    """把非首灌（不整批）的 upsert 按文件拆组：同一文件的数据行在前、它的文件登记行在后，能装进一段的同组提交。
    首灌整批（``_is_bulk``）的表照旧整表写；没有数据行改动、只有登记要改的文件，登记照旧放最后。"""
    if any(_is_bulk(plan, tbl) for _, tbl, plan, _ in plans):
        return None                              # 首灌整批：照旧整表写、登记最后（顺序要跟外键走）
    plan_of, by_file = {}, {}
    data_tbls, file_tbls = set(), set()
    for ws, tbl, plan, _ in plans:
        ups = plan.inserts + plan.updates
        if not ups or tbl in FK_PARENT_TABLES:  # 外键父表照旧先写
            continue
        plan_of[(ws, tbl)] = plan
        (file_tbls if tbl in FILE_TABLES else data_tbls).add((ws, tbl))
        for r in ups:
            if r.key in (consumed or {}).get((ws, tbl), ()):
                continue                         # 已随外键父表行进了同一组（_parent_groups）
            by_file.setdefault((ws, r.src_path), {}).setdefault((ws, tbl), []).append(r)
    if not data_tbls:
        return None
    groups, tables = [], set(data_tbls)
    size = lambda r: len(r.raw.encode("utf-8")) * 2 + 300  # noqa: E731  同 _pieces
    for (ws, path), parts in by_file.items():
        data = [(k, rows) for k, rows in parts.items() if k in data_tbls]
        if not data:
            continue                             # 只有登记变的文件：留给原来的「登记放最后」
        reg = [(k, rows) for k, rows in parts.items() if k in file_tbls]
        tables |= {k for k, _ in reg}
        cur, n = [], 0
        for k, rows in data + reg:
            for piece in _pieces(rows):
                b = sum(size(r) for r in piece)
                if cur and n + b > PIECE_BYTES and k not in file_tbls:
                    groups.append(cur)
                    cur, n = [], 0
                cur.append((k, piece))       # 登记行不另起组：跟在这个文件最后一段数据后面
                n += b
        if cur:
            groups.append(cur)
    # 走了按文件同批的登记表：剩下那些「只登记变」的文件行也得写——补成最后一组组
    for k in [k for k in file_tbls if k in tables]:
        done_paths = {p for (w, p), parts in by_file.items() if any(kk in data_tbls for kk in parts) and w == k[0]}
        rest = [r for r in plan_of[k].inserts + plan_of[k].updates
                if r.src_path not in done_paths and r.key not in (consumed or {}).get(k, ())]
        for piece in _pieces(rest):
            groups.append([(k, piece)])
    return _PerFile(tables=tables, plan_of=plan_of, groups=groups)


def registration_gaps(conn, scans: list[ScanResult], only_paths: set[str] | None = None) -> list[str]:
    """推完核一次：这些文件在库里登记的整文件 sha（source_files）要和要推的一致。只推 books/<册>.yaml 这类
    「数据行是外键父表、登记另起一组」的改动时，两组分开提交，中间断了（或没跟上）就留下「行新、登记旧」，之后谁拉库都报
    「还原后对不上」（12-27 脉经 6 册 yaml，#32036／#32037 连败）。返回对不上的路径。"""
    gaps: list[str] = []
    for sc in scans:
        want = {r.src_path: r.cols.get("sha256") for r in sc.rows if r.tbl == "source_files"
                and (only_paths is None or r.src_path in only_paths)}
        if not want:
            continue
        have: dict[str, str] = {}
        paths = sorted(want)
        for i in range(0, len(paths), 200):
            cur = conn.cursor()
            cur.execute("SELECT src_path, sha256 FROM source_files WHERE ws = %s AND src_path = ANY(%s)",
                        (sc.ws, paths[i:i + 200]))
            have.update({r[0]: r[1] for r in cur.fetchall()})
        gaps += [p for p in paths if have.get(p) != want[p]]
    return gaps


def _mgr_report() -> dict:
    """真写自报版本（GM4 12-28）：跟着 imports 收尾这次写带走，失败只记日志，不挡写库。"""
    try:
        from .. import ver_report
        return ver_report.safe_info()
    except Exception:  # noqa: BLE001
        return {"src": "未知", "is_tag": False}


def import_scans(conn, scans: list[ScanResult], *, label: str, dry_run: bool = False,
                 only_paths: set[str] | None = None, **kw) -> ImportReport:
    """``_import_scans`` ＋ 推完核登记：文件登记没跟上就再导一次补齐（差分幂等），仍不齐就报错，不留「行新、登记旧」。
    开关 GUJI_PUSH_REGCHECK 12-28 已删（设了报错）。"""
    from ..retired_env import reject as _reject_env
    _reject_env("GUJI_PUSH_REGCHECK", "不用设：推库后核登记恒开")
    rep = _import_scans(conn, scans, label=label, dry_run=dry_run, only_paths=only_paths, **kw)
    if dry_run:
        return rep
    try:
        gaps = registration_gaps(conn, scans, only_paths)
    except Exception:                          # noqa: BLE001 —— 核对本身出问题不挡推库
        return rep
    if gaps:
        kw2 = {k: v for k, v in kw.items() if k != "guard"}
        rep2 = _import_scans(conn, scans, label=label + "+reg", dry_run=False, only_paths=only_paths, **kw2)
        gaps = registration_gaps(conn, scans, only_paths)
        if gaps:
            raise RuntimeError(f"推完后这些文件的登记（source_files）和推上去的不一致（{len(gaps)} 个，如 {gaps[:3]}）："
                               f"再推一次；仍不行别让人拉这个工作区，报 GM2")
        rep.rev_to = rep2.rev_to or rep.rev_to
    return rep


#: 记「库里有这个文件、内容是哪版」的表：``workcopy`` 按它们判断本地文件推没推过，所以导入时最后写
FILE_TABLES = frozenset({"source_files", *BLOB_TABLES})

#: 一张表（某工作区）首次导入超过这么多行就整批记一条变更
BULK_MIN_ROWS = 1000


def _is_bulk(plan: Plan, tbl: str = "") -> bool:
    if tbl == "pending_items":          # 整批一条变更记录里看不出写了哪些行，中心库关单闸会看不见：待审条目一律逐行记
        return False
    return (len(plan.inserts) >= BULK_MIN_ROWS and not plan.updates and not plan.deletes
            and not plan.moves and not plan.old_sha)


def _bulk_change(import_id, tbl, ws, rows: list[Row], rev: int, per_ws: bool = False):
    """整批一条：pk 记行数，new_sha 是全部行 fingerprint 按主键排序后再取 sha256。"""
    fps = "\n".join(fingerprint(r) for r in sorted(rows, key=lambda r: [str(k) for k in r.key]))
    row = (rev, import_id, tbl, "insert", ws, json.dumps({"bulk_rows": len(rows)}), None, sha256(fps.encode()))
    if per_ws:
        return change_stmts([row])
    return [("INSERT INTO changes (rev, import_id, tbl, op, ws, pk, old_sha, new_sha) "
             "VALUES (?, ?, ?, 'insert', ?, ?, NULL, ?)",
             [rev, import_id, tbl, ws, json.dumps({"bulk_rows": len(rows)}), sha256(fps.encode())])]


def _change_stmts(import_id, tbl, ws, plan: Plan, ups: list[tuple[int, Row]], dels: list[tuple[int, tuple]],
                  per_ws: bool = False) -> list:
    rows = []
    for rev, r in ups:
        rows.append((rev, import_id, tbl, "update" if r.key in plan.old_sha else "insert", ws,
                     json.dumps(list(r.key), ensure_ascii=False), plan.old_sha.get(r.key), fingerprint(r)))
    for rev, k in dels:
        rows.append((rev, import_id, tbl, "delete", ws, json.dumps(list(k), ensure_ascii=False),
                     plan.old_sha.get(k), None))
    if not rows:
        return []
    if per_ws:
        return change_stmts(rows)
    return insert_stmts("changes", ["rev", "import_id", "tbl", "op", "ws", "pk", "old_sha", "new_sha"], rows)


def _top(rel: str) -> str:
    parts = rel.split("/")
    return "/".join(parts[:2]) if len(parts) > 2 else rel
