"""待审条目：待审单从「一册一张、整张换 rev」拆成「一格一条」（设计 doc/4-反馈迭代/设计-待审条目化.md，sheldon 11-10 定）。

## 存放

数据目录 `feedback/lists/pending/<书 id>/<章>.items.jsonl`，随 `guji db sync` 进中心库。文件**只追加**：每改一次条目
追加一行这条的完整新版本（`ver` +1，带 `op`／`by`／`at`／`why`），当前状态＝每个 `id` 的最后一行。两台机器同时改，
sync 按追加合并（`datastore.workcopy`），不会冲突。

## 条目

| 键 | 含义 |
|---|---|
| `id` | 条目 id（`pi_` + 12 位十六进制），开条目时定，之后不变 |
| `cell` | 当前格号 `页:列:格[a|b]`（重切后可变） |
| `u` | 字格永久编号（册有字格身份账才有，T2 11-24）：重切、补删字后不变，reconcile 最先按它认 |
| `fp` | 图块指纹：字块图（Step4 `char_patch`）的 sha1，同人裁锚的 `content_sha`；没有产物时为空 |
| `state` | `open` 待审、`withdrawn` 人工撤下、`resolved` 已有人裁（留着显示结果）、`closed` 机器不再判待审 |
| `doc` | 网站卡片要的全部字段（与 `pending.json` 的一格相同：`why`、候选、`note`、`prior`、`recheck`…） |
| `src` | 谁开的（origin，不带批号）：`pipeline`／`human:<谁>`／`script:<名>`；历史行还有 `land:<书>`／`pack:<包>`／`rev:<批>`／`import:<rev>`，不改，读的时候都当机器出的 |
| `ver`／`op`／`by`／`at`／`why` | 版本号与这次改动 |

格号与指纹**两个都记**（sheldon 11-10）：reconcile 先按 u 认（有账的册），再按指纹认，认不出再按格号认；按格号认上但指纹变了的，条目照旧、
记 `fp_prev` 并标 `fp_changed`，以后怎么处理再定。人工撤下的条目，机器下一轮仍判待审也**不放回**（只更新字段）。

整张 `pending.json` 已不再导出（11-28，land 停导）：网站读 Worker `/v1/web/pending-doc`，条目是唯一真源。`export_sheet` 还在用：`ops/release_gates.sheet_from_items`（放行闸、close_check 读待审单时由条目现拼）与测试夹具；线上网站没有读者。
"""

from __future__ import annotations
from .. import waive as _waive

import datetime as _dt
import re
import hashlib
import json
from pathlib import Path
from typing import Iterable

STATES = ("open", "withdrawn", "resolved", "closed")
#: 导出时进 `cells[]` 的状态（resolved＝已人审、留在单上显示结果，`review: human`）
SHOWN = ("open", "resolved")
_CELL = re.compile(r"^-?\d+:-?\d+:-?\d+[ab]{0,2}$")
#: 单头里不归条目管的键（导出时由条目重算）
_ITEM_KEYS = ("cells", "withdrawn", "edits")


#: 只改卡片内容、不该改状态的操作（候选、框、戳、备注、u、机器刷新）。它们写出的行带着写入方手里的旧状态；
#: 本地副本没拉到别处已写的 resolved／closed／withdrawn 时，这类行会把已结的卡悄悄写回 open（殿本 13 张，12-24 20:4xZ，补候选字脚本）。
#: 明确的状态动作（add／reopen／restore／resolve／close／withdraw、带 reopen 的 machine:*）不在此列。
STATE_KEEP_OPS = frozenset({"edit", "cands", "frame", "reframe", "stamp", "restamp", "note", "ai_notes", "u", "u-fill"})


def keeps_state(op) -> bool:
    op = str(op or "")
    if op in STATE_KEEP_OPS:
        return True
    return op.startswith("machine:") and "reopen" not in op


def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _numeric_twin(p: Path, chapter: str, suffix: str) -> Path:
    """册号按数值认（用户 11-27 册号位数统一）：字面路径不在、章号是数字时，找同一目录里数值相同的那份
    （改号后旧单 rev `001-r3` 仍指向 `1.items.jsonl`）。都不在就给字面路径（新建按调用方给的写）。"""
    if p.exists() or not chapter.isdigit() or not p.parent.is_dir():
        return p
    n = int(chapter)
    for q in sorted(p.parent.glob(f"*{suffix}")):
        stem = q.name[: -len(suffix)]
        if stem.isdigit() and int(stem) == n:
            return q
    return p


def has_table(conn, name: str) -> bool:
    """库里有没有这张表（各后端「没有这张表」的报错类型不同，一律当没有）。"""
    try:
        cur = conn.cursor() if hasattr(conn, "cursor") else conn
        cur.execute(f'SELECT 1 FROM {name} LIMIT 1')
        cur.fetchall()
        return True
    except Exception:  # noqa: BLE001
        return False


def live_table(conn) -> str:
    """读「开着的条目」用哪张表：中心库 12-20 起有 `pending_live`（每条一行，只放最后一版是 open／resolved 的，触发器维护，
    guji-workspace-data d1/migrations/2026-12-20-pending-live.sql）；老的实验分支库、本机旧库没有它，退回视图 `pending_current`
    （每次扫全部历史）。两者在 state ∈ {open, resolved} 上逐行一致。"""
    return "pending_live" if has_table(conn, "pending_live") else "pending_current"


def text_id_of_ws(ws: Path | str) -> str:
    """工作区对应的 book-text 书 id（待审条目文件目录名）：先认 workspace.yaml 的 id，没有再取目录名 `<id>-<书名>` 的 id。

    只取目录名第一段会把 `mai-jing` 当成书 `mai`（12-04 脉经 22 行条目写进 pending/mai/01，书号不合规、册号也错）。"""
    import re
    ok = re.compile(r"[0-9a-z]{10}").fullmatch      # book-text 书 id 是 10 位小写字母数字（同 online_lists._BOOK_ID_RE）
    ws = Path(ws)
    y = ws / "workspace.yaml"
    try:
        import yaml
        d = yaml.safe_load(y.read_text(encoding="utf-8")) or {}
        for k in ("book_id", "id"):
            # workspace.yaml 的 id 是中心库工作区名，不一定是书 id：殿本是 `siku-zongmu`（书 id 96mid1ogzk），
            # 12-04 #1798 之后殿本条目被写进 pending/siku-zongmu/（GM2 01:56:8:-1、ZM 38:126:1:10a），网站读不到
            bid = str(d.get(k) or "").strip()
            if bid and ok(bid):
                return bid
    except Exception:  # noqa: BLE001 —— 没有或读不了 workspace.yaml，照旧按目录名
        pass
    head = ws.name.split("-", 1)[0]
    return head if ok(head) else ""


def items_path(data: Path, text_id: str, chapter: str) -> Path:
    p = Path(data) / "feedback" / "lists" / "pending" / text_id / f"{chapter}.items.jsonl"
    return _numeric_twin(p, str(chapter), ".items.jsonl")


def sheet_path(data: Path, text_id: str, chapter: str) -> Path:
    p = Path(data) / "feedback" / "lists" / "proofing" / text_id / f"{chapter}.pending.json"
    return _numeric_twin(p, str(chapter), ".pending.json")


def norm_cell(x: str) -> str:
    """`vol02:100:4:17b` → `100:4:17b`（带册号前缀的去掉）。"""
    x = str(x).strip()
    return x.split(":", 1)[1] if x.count(":") == 3 else x


def cell_sort_key(cell: str):
    out = []
    for p in str(cell).split(":"):
        m = re.fullmatch(r"(-?\d+)([ab]{0,2})", p)
        out.append((int(m[1]), m[2]) if m else (0, p))
    return out


def new_id(text_id: str, chapter: str, cell: str, at: str, salt: str = "") -> str:
    return "pi_" + hashlib.sha1(f"{text_id}|{chapter}|{cell}|{at}|{salt}".encode()).hexdigest()[:12]


def _canon(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False, sort_keys=True)


def _cell_doc(c: dict) -> dict:
    """单上一格 → 条目 doc：去掉条目自己的键（id、ver、撤下记录），格号另存。"""
    return {k: v for k, v in c.items() if k not in ("id", "ver", "withdrawn", "cell", "a", "u")}


class NoUError(ValueError):
    """册有字格身份账，开条目却没有 u（用户 12-23：u 一定要全，不许静默写入）。"""


def need_u(chapter: str) -> bool:
    """这一章（册）要不要求新条目必带 u：本机能找到这册的字格身份账就要求（找不到账＝没开账的册，不拦）。
    `GUJI_ITEM_NEED_U=0` 或 `--waive allow_pending_no_u=1`（明知故犯，应急用）关；放行开的无 u 条目带记号 `no_u_override`。"""
    import os
    if os.environ.get("GUJI_ITEM_NEED_U", "1") == "0" or not os.environ.get("GUJI_WORKSPACE"):
        return False
    if _waive.reason("allow_pending_no_u") not in ("", "0"):
        return False
    return has_ledger(chapter)


def has_ledger(chapter: str) -> bool:
    try:
        from ..cell_ref import _ledger
        led = _ledger(str(chapter))
        if led is not None and led.exists:
            return True
    except Exception:                                   # noqa: BLE001 —— 查不到账就不拦（不因探测挡写）
        return False
    return _central_has_ledger(chapter)


_CENTRAL_LEDGER: dict = {}


def _central_has_ledger(chapter: str) -> bool:
    """本机没拉这册的账（没 ``db pull --only feedback/uid/``）时，问中心库有没有：有就当「册有账」，开无 u 的卡要拦
    （QTW 12-25 全唐文 049 22:9:4 的卡没盖上 u：本机没账 → 原来静默放过）。连不上、没设中心库工作区＝False（不因探测挡写）。"""
    import os
    w = os.environ.get("GUJI_WORKSPACE")
    if not w:
        return False
    try:
        from .._cv import central_marker
        ws = str((central_marker(Path(w)) or {}).get("ws") or "")
        if not ws:
            return False
        from ..datastore.d1conn import HttpBackend
        ch = str(chapter)
        if (ws, ch) in _CENTRAL_LEDGER:
            return _CENTRAL_LEDGER[(ws, ch)]
        names = {f"feedback/uid/{ch}.jsonl", f"feedback/uid/{ch.lstrip('0') or '0'}.jsonl", f"feedback/uid/{ch.zfill(2)}.jsonl", f"feedback/uid/{ch.zfill(3)}.jsonl"}
        cols, rows = HttpBackend().read("SELECT 1 FROM uid_ledger WHERE ws = ? AND src_path IN (SELECT value FROM json_each(?)) LIMIT 1",
                                        [ws, json.dumps(sorted(names))])
        _CENTRAL_LEDGER[(ws, ch)] = bool(rows)
        return bool(rows)
    except Exception:                                   # noqa: BLE001
        return False


#: 压缩时为 ``char_track`` 多留的版本：它按待审原因读「同格最后一个带 lib_top 的版本」（缺省这两个原因）。
COMPACT_TOP_REASONS = ("ref_gap", "ref_lacuna")


def compact_lines(lines: list[str], keep_ids: set[str] | frozenset = frozenset()) -> list[str]:
    """条目文件压缩（12-24，Sheldon「主库压缩：都可以做」）：每个条目只留现行版（文件里最后一行），顺序不变。

    另外整条历史保留的：``keep_ids``（讨论过的条目）、任何一版是复审（``doc.recheck``）的条目——复审开出时刻
    要按全部版本算。``COMPACT_TOP_REASONS`` 各自最后一个带 ``lib_top`` 的版本也留着。压掉的版本要先另存。"""
    rows = [(x, json.loads(x)) for x in lines if x.strip()]
    keep: set[int] = set()
    last: dict[str, int] = {}
    top: dict[tuple[str, str], int] = {}
    full = set(keep_ids)
    for i, (_, r) in enumerate(rows):
        last[r["id"]] = i
        doc = r.get("doc") or {}
        if doc.get("recheck"):
            full.add(r["id"])
        if doc.get("lib_top") and doc.get("pending_reason") in COMPACT_TOP_REASONS:
            top[(r["id"], doc["pending_reason"])] = i
    keep.update(last.values())
    keep.update(top.values())
    return [x for i, (x, r) in enumerate(rows) if i in keep or r["id"] in full]


def compact_data(data: Path, keep_ids: set[str] | frozenset = frozenset(), *, apply: bool = False) -> dict:
    """数据目录里全部条目文件过一遍 ``compact_lines``；``apply`` 才改文件。返回行数、字节数与改到的文件。"""
    out = {"files": 0, "changed": [], "rows_before": 0, "rows_after": 0, "bytes_before": 0, "bytes_after": 0}
    root = Path(data) / "feedback" / "lists" / "pending"
    for f in sorted(root.glob("*/*.items.jsonl")) if root.is_dir() else []:
        raw = f.read_bytes()
        lines = [x for x in raw.decode("utf-8").split("\n") if x.strip()]     # 不用 splitlines：正文里可能有 U+2028
        new = compact_lines(lines, keep_ids)
        b = "".join(x + "\n" for x in new).encode("utf-8")
        out["files"] += 1
        out["rows_before"] += len(lines)
        out["rows_after"] += len(new)
        out["bytes_before"] += len(raw)
        out["bytes_after"] += len(b)
        if len(new) < len(lines):
            out["changed"].append(f.relative_to(data).as_posix())
            if apply:
                f.write_bytes(b)
    return out


REASON_KEYS = ("reopen_reason", "reopen_prior", "reopen_cause")       # 重问理由；写入时盖 reopen_at，只管「晚于该格最新作答」的重开，关卡时清掉
BLOCKED_KEY = "被拦（已有人答过）"
REOPEN_CAUSES = ("image_changed", "u_migrate_voided")      # reopen_cause 只许这两种，由 reconcile／u_migrate 自己写，调用方别填

#: U1：`recheck_origin` 标准词表（对齐 guji-agent#175 七类 + 既有 REOPEN_CAUSES）。
#: 允许写入任意符合 `RECHECK_ORIGIN_RE` 的历史/扩展词条以保持可追溯、不崩溃。
RECHECK_ORIGIN_TAXONOMY = (
    "blind_retracted",
    "human_unsure",
    "replace_align_veto",
    "group_flow_abstain",
    "ai_low_conf",
    "evidence_missing",
    "special_ask",
    "image_changed",
    "u_migrate_voided",
    "owner_conflict",
    "legacy_bad_human_tag",
    "anon_vote_conflict",
    "codepoint_norm",
    "first_blank",      # 首发留□／补开的卡，没人答过（GM 12-29）；不在放行名单里
)
RECHECK_ORIGIN_RE = re.compile(r"^[a-z0-9_]{1,64}$")

_ORIGIN_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    # 安全优先：冲突／缺陷／换图排在可自动放行原因前面，避免备注同时提及两类词时误判为安全类
    ("owner_conflict", ("owner_conflict", "本人已投", "本人点", "seg_defect", "切坏", "认不出", "figure")),
    ("image_changed", ("image_changed", "换图", "格图变", "图变", "重切前旧框", "重切后格已换")),
    ("u_migrate_voided", ("u_migrate_voided", "u 作废", "u作废", "u 迁移", "u-closeout")),
    ("blind_retracted", ("blind_retracted", "blind", "盲读", "撤回", "retract")),
    ("human_unsure", ("human_unsure", "cl-1208", "人点存疑", "存疑", "unsure", "拿不准", "看不准", "看不清")),
    ("replace_align_veto", ("replace_align_veto", "replace_align", "否决", "veto")),
    ("group_flow_abstain", ("group_flow_abstain", "group_flow", "abstain", "disagree")),
    ("ai_low_conf", ("ai_low_conf", "low_conf", "低把握")),
    ("evidence_missing", ("evidence_missing", "补依据", "缺依据", "无依据", "basis_missing")),
    ("legacy_bad_human_tag", ("legacy_bad_human_tag", "误记为人裁", "误标为人裁", "误记成人裁", "误标成人裁", "误记人裁")),
    ("anon_vote_conflict", ("anon_vote_conflict", "非本人匿名票", "匿名票")),
    ("codepoint_norm", ("codepoint_norm", "码位归一", "codepoints.yaml", "codepoints.json")),
    ("special_ask", ("special_ask", "剌/刺", "专项", "库文一致", "lib_text_check")),
)


def _match_origin_text(text: str) -> str | None:
    s = str(text or "").strip()
    if not s:
        return None
    low = s.lower()
    if low in RECHECK_ORIGIN_TAXONOMY:
        return low
    for token, kws in _ORIGIN_KEYWORDS:
        if any(k in low or k in s for k in kws):
            return token
    return None


def infer_recheck_origin(doc: dict | None, *, prev_doc: dict | None = None,
                         reopen_cause: str | None = None, reopen_reason: str | None = None) -> str | None:
    """推断/归一化 `recheck_origin`：显式值 → reopen_cause → reopen_reason/note/detail 关键词 → 上一版非 recheck 的 pending_reason。
    合法的 `^[a-z0-9_]{1,64}$` 旧/自定义词条原样保留（可追溯、不崩溃）；无法推断时返回 None。"""
    d = doc if isinstance(doc, dict) else {}
    raw = str(d.get("recheck_origin") or "").strip()
    if raw:
        if RECHECK_ORIGIN_RE.fullmatch(raw):
            return raw
        hit = _match_origin_text(raw)
        if hit:
            return hit
    for cand in (reopen_cause, d.get("reopen_cause")):
        c = str(cand or "").strip()
        if c and RECHECK_ORIGIN_RE.fullmatch(c):
            return c
    for txt in (reopen_reason, d.get("reopen_reason"), d.get("detail"), d.get("note")):
        hit = _match_origin_text(txt)
        if hit:
            return hit
    for src_d in (prev_doc, d):
        if not isinstance(src_d, dict):
            continue
        pr = str(src_d.get("pending_reason") or "").strip()
        if pr and pr not in ("recheck", "unknown") and RECHECK_ORIGIN_RE.fullmatch(pr):
            return pr
    return None


def preserve_pending_reason(doc: dict, prev_doc: dict | None = None) -> dict:
    """U1（根治）：禁止把 `"recheck"` 写进 `doc.pending_reason`（即便没有 `prev_doc`）。
    - `doc.recheck` 保持布尔旗标，真实原因留在 `pending_reason`，复审来源留在 `recheck_origin`。
    - 若传入 `pending_reason == "recheck"`（或 `recheck=True` 且未填原因），优先回填 `prev_doc` 的非 `"recheck"` 原因；
      无 `prev_doc` 可回填时统一落为 `"unknown"`（绝不写 `"recheck"`）。"""
    cur_pr = doc.get("pending_reason")
    prev_pr = prev_doc.get("pending_reason") if isinstance(prev_doc, dict) else None
    is_rc = bool(doc.get("recheck")) or cur_pr == "recheck"
    if not is_rc:
        return doc
    out = dict(doc)
    if cur_pr == "recheck":
        out["recheck"] = True
        if not out.get("recheck_origin"):
            inferred = infer_recheck_origin(out, prev_doc=prev_doc)
            if inferred:
                out["recheck_origin"] = inferred
    if cur_pr in (None, "", "recheck"):
        if prev_pr not in (None, "", "recheck"):
            out["pending_reason"] = prev_pr
        elif cur_pr == "recheck":
            out["pending_reason"] = "unknown"
    return out


class ReopenRefused(ValueError):
    """这格已有用户本人／编辑作答，又要开「请人再问」的复审卡却没写重开理由（GM2 12-27 0.8.199：检查下沉到条目写入层，
    所有开卡入口都管；批量开卡的调用方捕获它、跳过该张并报数，不让整批失败）。"""


#: 取「这些 u 有没有人答过」的函数；缺省走中心库（review.answers）。**只有测试能换**（set_answer_source），
#: 新脚本忘了传检查也照样被查——所以不做成开卡函数的可选参数。签名：(data_dir, text_id, chapter, us) -> {u: 作答行}；读不到抛错＝拒开。
_answer_source = None


def set_answer_source(fn) -> None:
    """测试专用：换掉查「有没有人答过」的函数；传 None 恢复缺省（查中心库）。"""
    global _answer_source
    _answer_source = fn


def _central_answers(data_dir: Path, text_id: str, chapter: str, us: list[int]) -> dict:
    from .._cv import central_marker, workspace_root
    from ..char_track import _http_query
    from .answers import answers_by_u, answered, central_wsid
    wsid = central_wsid(data_dir, marker=central_marker, root_fn=workspace_root)
    if not wsid:
        raise RuntimeError("认不出中心库工作区")
    got = answers_by_u(wsid, chapter, us, lambda sql: _http_query(sql, []))
    return {u: answered(d) for u, d in got.items() if answered(d)}


class ItemStore:
    """一章的条目：读日志、追加新版本。"""

    def __init__(self, path: Path, text_id: str = "", chapter: str = ""):
        self.path = Path(path)
        self.text_id = text_id or self.path.parent.name
        self.chapter = chapter or self.path.name.split(".", 1)[0]
        self.items: dict[str, dict] = {}
        self.pending: list[dict] = []          # 本次要追加的行
        self._answered: dict[int, dict | None] = {}   # u → 最新作答（prefetch_answers／_guard_reopen 填）
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    r = json.loads(line)
                    self.items[r["id"]] = r

    @classmethod
    def open(cls, data: Path, text_id: str, chapter: str) -> "ItemStore":
        from ..textid import check_text_id
        check_text_id(text_id)                  # 条目文件目录名必须是书 id，不是工作区 id／册名（#1839 后补全）
        return cls(items_path(data, text_id, chapter), text_id, chapter)

    # ---- 查 ----
    def by_state(self, *states: str) -> list[dict]:
        return sorted((r for r in self.items.values() if r["state"] in states), key=lambda r: cell_sort_key(r["cell"]))

    def find(self, ref: str) -> list[dict]:
        """条目 id 或格号 → 条目（格号可能对应已关的旧条目，先给活的）。"""
        ref = ref.strip()
        if ref in self.items:
            return [self.items[ref]]
        if re.fullmatch(r"u\d+", ref):          # u<号>：重切后格号变了，按字格永久编号找（12-06 派单 2）
            hit = [r for r in self.items.values() if r.get("u") == int(ref[1:])]
            live = [r for r in hit if r["state"] in ("open", "withdrawn", "resolved")]
            return live or hit
        cell = norm_cell(ref)
        hit = [r for r in self.items.values() if r["cell"] == cell]
        live = [r for r in hit if r["state"] in ("open", "withdrawn", "resolved")]
        return live or hit

    def counts(self) -> dict[str, int]:
        out = {s: 0 for s in STATES}
        for r in self.items.values():
            out[r["state"]] = out.get(r["state"], 0) + 1
        return out

    # ---- 写 ----
    def put(self, prev: dict | None, *, op: str, by: str = "", why: str = "", at: str | None = None, _move: bool = False, _cause: str | None = None, **fields) -> dict:
        """追加一版：prev 的字段＋改动；prev 为 None 是开新条目（fields 要有 id、cell、state、doc）。

        0.8.199 起所有「把卡开起来／重新打开」的写入都经这里查「这格有没有人答过」（reconcile、restore、u_migrate、add 都管到）：
        新卡或非 open 卡变 open，带 recheck（recheck_intent≠verify_landed），又没有 reopen_reason／reopen_prior／reopen_cause（只认这三个；prior 是复审清单会自动带的，不算理由）
        时，该格已有用户本人／编辑作答就抛 ReopenRefused（批量调用方捕获，只跳过这一张）。op=machine:doc+reopen、
        machine:restore-resolved（land.repair_reopened 还原已裁用）放行；``_move=True``＝重切后把同一张卡挪到新格（remap），不是新问，放行。"""
        at = at or now()
        if prev is None and fields.get("u") is None and need_u(self.chapter):
            raise NoUError(f"{self.text_id}/{self.chapter} {fields.get('cell')}：册有字格身份账，开条目没有 u（先 guji db pull --only feedback/uid/ 取账再开（本机没账、中心库有账也拦）／guji uid advance／补 u，不许无 u 写入）")
        if prev is None and fields.get("u") is None and has_ledger(self.chapter) and not need_u(self.chapter):
            import os
            if _waive.reason("allow_pending_no_u") not in ("", "0"):
                fields = {**fields, "no_u_override": True}   # 应急放行开的无 u 条目留记号，之后好清
        base = dict(prev) if prev else {"ver": 0}
        for k in ("op", "by", "why", "at", "fp_changed", "fp_prev"):
            base.pop(k, None)
        rec = {**base, **fields, "ver": int(base.get("ver") or 0) + 1, "op": op, "by": by, "at": at}
        if isinstance(rec.get("doc"), dict) and isinstance(rec["doc"].get("cands"), dict):
            from .cands_field import fix_top      # 写入口统一：list 非空而 top 缺／0 → min(3, 候选数)（QTW 12-23）
            c2, ch = fix_top(rec["doc"]["cands"])
            if ch:
                rec["doc"] = {**rec["doc"], "cands": c2}
        if (rec.get("state") == "open" and isinstance(rec.get("doc"), dict) and rec["doc"].get("review") == "human"
                and op != "machine:doc+reopen"):       # 这一种由 land.repair_reopened 认记号还原成已裁，别抹掉
            # 写入口统一：开着的条目不许留着 review=human（关卡 resolve 写的）——重开卡（pending add --recheck、对账重开、补候选）会被网页当成已裁藏起来
            # （Web 12-24：17 张重开卡被藏）。清回待审，并去掉 resolved_level。
            rec["doc"] = {k: v for k, v in rec["doc"].items() if k != "resolved_level"} | {"review": "pending"}
        if isinstance(rec.get("doc"), dict):
            prev_doc = (prev.get("doc") or {}) if prev else None
            d0 = {k: v for k, v in rec["doc"].items() if k != "reopen_cause"}        # reopen_cause 只有内部操作（_cause）能写，调用方、cv 产物、merge_recheck 带进来的一律剥掉
            if _cause in REOPEN_CAUSES:
                d0["reopen_cause"] = _cause
            if d0.get("recheck") or d0.get("pending_reason") == "recheck":
                d0 = preserve_pending_reason(d0, prev_doc)
                origin = infer_recheck_origin(
                    d0, prev_doc=prev_doc,
                    reopen_cause=_cause if _cause in REOPEN_CAUSES else d0.get("reopen_cause"),
                    reopen_reason=d0.get("reopen_reason"),
                )
                if origin:
                    d0["recheck_origin"] = origin
            if rec.get("state") == "resolved":                                         # 关卡：一次理由不管终身
                for k in (*REASON_KEYS, "reopen_at"):
                    d0.pop(k, None)
            else:
                sig = lambda d: tuple(d.get(k) for k in REASON_KEYS)        # noqa: E731
                if any(sig(d0)) and (prev is None or sig(d0) != sig(prev.get("doc") or {})):
                    d0["reopen_at"] = at                                                 # 新写的理由盖时间戳；沿用旧卡上的理由不重盖
            rec["doc"] = d0
        if (rec.get("state") == "open" and not _move and (prev is None or prev.get("state") != "open")
                and op not in ("machine:doc+reopen", "machine:restore-resolved") and isinstance(rec.get("doc"), dict)):
            d = rec["doc"]
            if d.get("recheck") and d.get("recheck_intent") != "verify_landed":
                self._guard_reopen(str(rec.get("cell") or ""), d, rec.get("u"), None, at=at)
        if why:
            rec["why"] = why
        assert rec.get("state") in STATES, rec.get("state")
        self.items[rec["id"]] = rec
        self.pending.append(rec)
        return rec

    def save(self) -> int:
        """把本次的新版本追加进文件。返回追加了几行。"""
        if not self.pending:
            return 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            for r in self.pending:
                f.write(_canon(r) + "\n")
        n = len(self.pending)
        self.pending = []
        return n

    # ---- 人工操作 ----
    def _one(self, ref: str) -> dict:
        hit = self.find(ref)
        if not hit:
            raise KeyError(f"找不到条目：{ref}")
        if len(hit) > 1:
            raise KeyError(f"{ref} 对应 {len(hit)} 条条目（{' '.join(r['id'] for r in hit)}），请给条目 id")
        return hit[0]

    def withdraw(self, ref: str, *, by: str, why: str = "", withdraw_reason: str | None = None,
                 pack_sha: str | None = None) -> dict:
        r = self._one(ref)
        if r["state"] == "withdrawn":
            return r
        extra: dict = {}
        if withdraw_reason:
            extra["withdraw_reason"] = withdraw_reason
        if pack_sha:
            extra["pack_sha"] = pack_sha
        return self.put(r, op="withdraw", by=by, why=why, state="withdrawn", **extra)

    def restore(self, ref: str, *, by: str, why: str = "") -> dict:
        r = self._one(ref)
        if r["state"] != "withdrawn":
            raise ValueError(f"{r['id']}（{r['cell']}）不是撤下状态（{r['state']}）")
        return self.put(r, op="restore", by=by, why=why, state="open")

    def note(self, ref: str, text: str, *, by: str, why: str = "") -> dict:
        r = self._one(ref)
        doc = dict(r.get("doc") or {})
        if text:
            doc["note"] = text
        else:
            doc.pop("note", None)
        return self.put(r, op="note", by=by, why=why, doc=doc)

    def set_fields(self, ref: str, fields: dict, *, by: str, why: str = "", op: str = "edit") -> dict:
        """改卡片字段（候选、首选字提示等）；值为 None 的键删掉。"""
        r = self._one(ref)
        doc = dict(r.get("doc") or {})
        for k, v in fields.items():
            if v is None:
                doc.pop(k, None)
            else:
                doc[k] = v
        return self.put(r, op=op, by=by, why=why, doc=doc)

    def prefetch_answers(self, us) -> None:
        """批量开卡前按册一次取好这些 u 的作答（缓存在本 store 上），免得 add 逐张查库。读不到抛错。"""
        need = sorted({int(u) for u in us if u is not None} - set(self._answered))
        if not need:
            return
        src = _answer_source or _central_answers
        got = src(self.path.parents[4], self.text_id, self.chapter, need)
        for u in need:
            self._answered[u] = got.get(u)

    def _guard_reopen(self, cell: str, doc: dict, u, reopen_reason, at: str | None = None) -> None:
        """要开「请人再问」的复审卡（recheck 且 recheck_intent≠verify_landed）：这格已有用户本人／编辑作答，又没有「晚于该次作答」的重开理由 → 拒。
        理由＝reopen_reason／reopen_prior／reopen_cause，写入时盖 reopen_at；作答时间不早于 reopen_at 的旧理由不算（一次理由不管终身，GM4 12-28）。
        按 书＋册＋u 查；没有 u 的格（册没有身份账）没法查，放行；读不到裁定＝拒（宁缺勿盖）。只核对落没落（verify_landed）不拦。"""
        if not doc.get("recheck") or doc.get("recheck_intent") == "verify_landed":
            return
        if u is None:
            old = [r.get("u") for r in self.find(cell) if r.get("u") is not None]
            u = old[0] if old else None
        if u is None:
            return      # 没有字格编号（册没有身份账）：人裁本来就按 u 认，这格没法查，与 guji pending add 一致放行
        try:
            self.prefetch_answers([u])
        except Exception as e:  # noqa: BLE001
            raise ReopenRefused(f"{cell}：读不到这格有没有人答过（{type(e).__name__}: {e}），不开复审卡") from e
        a = self._answered.get(int(u))
        if not a:
            return
        has = bool(reopen_reason) or any(doc.get(k) for k in REASON_KEYS)
        if has:
            when = "" if reopen_reason else str(doc.get("reopen_at") or "")
            # 同一秒内作答又按理由重开不误拦（>=）；作答缺时间（ts 空串）时有理由就放行
            if reopen_reason or (when and when >= str(a.get("ts") or "")):
                return
        raise ReopenRefused(f"{cell}（u{u}）已有人答过（{a.get('kind')}「{a.get('value')}」{str(a.get('ts') or '')[:16]}），"
                            + ("旧的重开理由早于这次作答，不算；" if has else "")
                            + "重开复审卡要写 reopen_reason；只想核对落没落用 recheck_intent=verify_landed")

    def add(self, cell: str, doc: dict, *, by: str, src: str, why: str = "", fp: str = "", state: str = "open",
            u: int | None = None, reopen: bool = False, reopen_reason: str | None = None, _cause: str | None = None) -> dict:
        """加一条（人工复审格、撤库重审、点校等）。这格已有活条目就并进去（改字段、重新打开），不重复开。
        已撤下的条目缺省保持撤下（机器加格不翻人撤的）；``reopen=True``（人手 ``pending add``）一并重开，op 记 restore。"""
        extra: dict = {}
        if u is not None:
            extra["u"] = u
        cell = norm_cell(cell)
        if not _CELL.match(cell):
            raise ValueError(f"格号不对：{cell}")
        doc = {k: v for k, v in doc.items() if k != "reopen_cause"}      # reopen_cause 调用方不能自填，只有内部入口（_cause）能写
        if _cause in REOPEN_CAUSES:
            doc["reopen_cause"] = _cause                                    # 先放进去给下面的守卫看；put 里再认一次 _cause
        doc = {k: v for k, v in doc.items() if k != "reopen_at"}         # 时间戳只由写入口盖，不收调用方的
        if any(doc.get(k) for k in REASON_KEYS) or reopen_reason:
            doc["reopen_at"] = now()                                         # 这次调用新给的重问理由＝现在写的
        live = [r for r in self.find(cell) if r["state"] in ("open", "withdrawn", "resolved") and r["cell"] == cell]
        if not (live and live[0]["state"] == "open"):      # 只管「新开」和「把关着／撤下的卡重新打开」；更新已开着的卡不拦（同步作业会整批报错）
            self._guard_reopen(cell, doc, u, reopen_reason)
        if reopen_reason and doc.get("recheck"):
            doc = {**doc, "reopen_reason": str(reopen_reason).strip()}      # 随卡存下来，方便审计
        doc = {"review": "pending", **_cell_doc(doc)}
        if live:
            r = live[0]
            prev_doc = r.get("doc") or {}
            merged = {**prev_doc, **doc}
            merged = preserve_pending_reason(merged, prev_doc)
            was_out = r["state"] == "withdrawn"
            st = state if (reopen or not was_out) else "withdrawn"
            return self.put(r, op="restore" if (was_out and st != "withdrawn") else "add", by=by, why=why, doc=merged, state=st, _cause=_cause, **({"fp": fp} if fp else {}), **extra)
        at = now()
        return self.put(None, op="open", by=by, why=why, at=at, id=new_id(self.text_id, self.chapter, cell, at, src),
                        cell=cell, fp=fp, state=state, doc=doc, src=src, _cause=_cause, **extra)

    def resolve(self, ref: str, *, by: str, event: str = "", why: str = "", level: str = "") -> dict:
        """关卡。`level="ai"`（AI 放行后关卡，GM2 12-24 口径 B）：在 doc 里另记 ``resolved_level="ai"``，网站／筛选能和人裁区分；
        其余照旧（review 仍写 human，导出、放行闸按已裁处理）。不给 level＝人裁关卡，不带 resolved_level。"""
        r = self._one(ref)
        doc = {**(r.get("doc") or {}), "review": "human"}
        if level:
            doc["resolved_level"] = level
        return self.put(r, op="resolve", by=by, why=why, state="resolved", doc=doc, **({"event": event} if event else {}))


# ---- 重切后老条目 → 新格（pending remap） ----


def _gone_shell(x: dict, cell_of_u) -> bool:
    """格已不存在而非裁定关掉的空壳卡：resolved、doc.close_kind=cell_gone、有 u 且账里这个 u 查无现行格。三条缺一仍算占位。"""
    doc = x.get("doc") or {}
    return (x.get("state") == "resolved" and doc.get("review") == "nonruling" and doc.get("close_kind") == "cell_gone"
            and x.get("u") is not None and cell_of_u(x["u"]) is None)


#: 待审卡重挂的写开关。CV0 签字前一律关着：只许干跑，不写卡（来信 #194）。不设环境变量口子；签了之后改这里另发一次提交。
REMAP_WRITE = False
REMAP_OFF_MSG = "待审卡重挂还没过 CV0 签，只能干跑，一张卡都不写（来信 #194）"


def remap_direction(card: str, led: str | None, book: str | None) -> str:
    """一张待审卡挪不挪，账和书文两头都看（CV0／GM 12-29：账走在书文前头的页按账挪、账落后的页按书文挪，都会挪到别的字上）。

    ``card`` 卡的格号；``led``／``book`` 是账、书文里这个 u 的现格号（None＝那头没有）。返回：
    ``move`` 账和书文一致、卡停在旧格 → 挪；``same`` 卡已在账书一致的格上，或卡跟着书文（网页现在是对的）→ 不动；
    ``lag`` 卡跟着账、书文还落后 → 不动，等换书文；``gone`` 账和书文都没有这个 u；``unknown`` 判不出（停）。
    """
    if led is not None and led == book:
        return "same" if card == led else "move"
    if book is not None and card == book:
        return "same"
    if led is not None and card == led:
        return "lag"
    if led is None and book is None:
        return "gone"
    return "unknown"


def plan_remap(store: ItemStore, cell_of_u, book_of_u) -> dict:
    """开着／撤下的带 u 条目按 u 找新格：只有账和书文一致、卡在旧格时才挪（``remap_direction``）。

    ``cell_of_u(u)``（账）／``book_of_u(u)``（书文）-> 格号(不带册前缀) | None。
    返回 {"move": [(条目, 新格)], "same": n, "no_u": [条目], "retired": [条目], "conflict": [(条目, 新格, 占位条目)],
    "done": [...], "lag": [(条目, 账格, 书文格)], "unknown": [(条目, 账格, 书文格)]}。``unknown`` 非空时调用方一张都不写。
    resolved／closed 不动（人裁按 u 认，不靠条目的格号）。按「格已不存在」非裁定关掉、且它的 u 在账里确已没有现行格的旧卡不占位
    （它不代表任何裁定，也没有格了；来信 #158／#159）。"""
    out: dict = {"move": [], "same": 0, "no_u": [], "retired": [], "conflict": [], "done": [], "lag": [], "unknown": []}
    moving = {}
    for r in store.by_state("open", "withdrawn"):
        u = r.get("u")
        if u is None:
            out["no_u"].append(r)
            continue
        led, book = cell_of_u(u), book_of_u(u)
        led = None if led is None else norm_cell(led)
        book = None if book is None else norm_cell(book)
        d = remap_direction(r["cell"], led, book)
        if d == "same":
            out["same"] += 1
        elif d == "move":
            moving[r["id"]] = (r, led)
        elif d == "gone":
            out["retired"].append(r)
        else:
            out[d].append((r, led, book))
    for r, new in moving.values():
        holders = [x for x in store.items.values() if x["cell"] == new and x["state"] in ("open", "withdrawn", "resolved")
                   and x["id"] != r["id"] and x["id"] not in moving and not _gone_shell(x, cell_of_u)]
        if any(h.get("u") == r["u"] for h in holders):
            out["done"].append((r, new))              # 新格上已有同 u 的条目：只需撤掉老的
        elif holders:
            out["conflict"].append((r, new, holders[0]))
        else:
            out["move"].append((r, new))
    return out


REF_BY_CELL_KEYS = ("refc", "ref", "refh")      # 条目 doc 里按「格号」对位取的整理本字／参校字


def apply_remap(store: ItemStore, plan: dict, *, by: str = "", why: str = "重切后格号变了，按 u 撤老开新") -> list[tuple[str, str, str]]:
    """撤老开新：老条目关成 closed（格号已不是它），新格开同 u 的条目，doc／fp 之外原样带过去，状态沿用（撤下的仍撤下，
    机器下一轮不会把人撤的放回）。返回 [(老 id, 新 id, 新格)]。不碰已有占位的格（conflict 只报）。"""
    at = now()
    res = []
    for r, new in plan["move"]:
        nid = new_id(store.text_id, store.chapter, new, at, "remap:" + r["id"])
        doc = dict(r.get("doc") or {})
        for k in REF_BY_CELL_KEYS:      # 整理本字是按旧格号对位取的，格号变了会成邻格的字（汉书 2:1:4 候选排错，12-24）：不带过去，等下一轮按新格重取
            doc.pop(k, None)
        store.put(None, op="open", by=by, why=f"{why}（自 {r['cell']}／{r['id']}）", at=at, id=nid, cell=new, fp="",
                  state=r["state"], doc=doc, src=f"remap:{r['id']}", u=r["u"], _move=True)
        store.put(r, op="close", by=by, why=f"{why}（→ {new}／{nid}）", at=at, state="closed")
        res.append((r["id"], nid, new))
    for r, new in plan["done"]:
        store.put(r, op="close", by=by, why=f"{why}（新格 {new} 已有同 u 条目）", at=at, state="closed")
    return res


# ---- 机器一轮：按新单逐格比 ----


BACKFILL_KEYS = ("alt", "ai", "dnote", "dout", "refs")      # 人工条目缺这些键时可补（候选字、点校 AI 摘要）；ctx 不补（人工条目可能已有机器 ctx）


AI_REFRESH_KEYS = ("ai", "dnote", "dout", "refs")    # 纯由 ai_notes 摘出来的键：新单上有新值就换（不止补缺）


def _backfill(old_doc: dict, c: dict, new_doc: dict) -> dict:
    """old_doc 缺的 BACKFILL_KEYS 从新单这格补上；AI 摘要键（``AI_REFRESH_KEYS``）新单有值且不同也换成新的
    （GM3 后一批分析覆盖前一批，人工条目原来会一直挂着旧一批的 ai，GM4 12-03）。没有可补可换的原样返回（同一对象）。"""
    add = {}
    for k in BACKFILL_KEYS:
        v = c.get(k) or new_doc.get(k)
        if not v:
            continue
        old = old_doc.get(k)
        if k == "cands" and isinstance(old, dict) and not old.get("list"):
            old = None                  # 只有 why 没有候选的空表（none／no_patch）不算「已有」，真候选来了要补上
        if old in (None, [], (), "", {}) or (k in AI_REFRESH_KEYS and old_doc.get(k) != v):
            add[k] = v
    return {**old_doc, **add} if add else old_doc


def _keep_resolved(r: dict, doc: dict, fp: str, fp_reopen: bool = True) -> bool:
    """已裁条目（resolved）在新单上又被判待审，要不要重开。人裁不该被「同一块图又判待审」推翻：
    - 新单这格是复审格（`recheck`，人明确要重看）→ 重开；
    - 图块指纹两边都有且不同（图真变了）→ 重开；
    - 其余（图没变或认不出变，机器只是又判了待审，如锚点类 A01／A02 的收尾标记）→ 保持已裁。"""
    if doc.get("recheck"):
        return False
    old = r.get("fp") or ""
    if fp_reopen and fp and old and fp != old:
        return False
    return True


def reconcile(store: ItemStore, cells: Iterable[dict], *, src: str, fps: dict[str, str] | None = None,
              by: str = "", at: str | None = None, close_missing: bool = True,
              keep_src: tuple[str, ...] = (), fp_reopen: bool = True, us: dict[str, int] | None = None,
              stamps: dict[str, str] | None = None, boxes: dict[str, dict] | None = None,
              keep_blank: frozenset[str] | set[str] = frozenset(), has_basis=None) -> dict:
    """机器跑完一轮（或导入旧单）：新单上的每一格对到条目，只动有变化的。

    - `us`：{格号: u}（`u_stamp.u_map`，册有字格身份账才给）。给了就**最先按 u 认**（重切、补删字后格号变了也认得上），
      条目没 u 的补上；
    - 再按图块指纹认（同一块图＝同一条目，格号挪了就改 `cell`），认不出再按格号认（指纹变了记 `fp_prev`、标 `fp_changed`）；
    - 都认不出的开新条目（`src`）；
    - 字段（`doc`）、状态没变的不动，变了的 ver+1；
    - 人工撤下的保持撤下（只更新字段）；已关、已裁的条目机器又判待审就重新打开（`reopen`）；
    - `close_missing`：开着的条目在新单上没有了 → `closed`（机器放行或不再要人看）。撤下、已裁的不动。
    - `fp_reopen`：False 时已裁条目只因指纹变不重开（指纹只记，换包收尾用：判定信息变不算图变）。
    - `keep_src`：来源以这些前缀开头的条目（如 `human:`、`script:`，人工加的格、手加格）不被机器关掉。
    - `stamps`：{格号: 出卡时的页状态戳}（`pending_cells` 的 `stamps`，2026-12-22）。写成条目**顶层**键 `page_sha`（同 `u`／`fp`，
      **不进 doc**、不影响键、去重、指纹）：开新条目时带上；已有条目只在这次本来就要动（挪格、图变、重开）时换成新戳，
      单为补戳不重写任何条目（已有卡没戳＝投票不带戳，走无戳的老路）。没给戳的格什么都不写。
    - `boxes`：{格号: 框}（`review.item_frame.frame_of_u`，按 u 取现行切分的框，CV0 12-23）。写成条目**顶层**键 `box`
      （同 `u`／`fp`，不进 doc、不影响键、去重、指纹）：开新条目时带上；已有条目只在**已经带框**（重切后换成新框）或这次本来就要
      挪格／图变／重开时才写，单为补框不重写任何条目（旧条目补框走 `ops/item_reframe`）。没给框的格什么都不写。
    - `keep_blank`：书文里仍是 □ 的格号集合（12-25 GM2，三国志 14 有 240 格「卡被按新单关了、书文仍 □」没卡没字）：这些格的开着条目不因
      「新单没有了」而关，计入「留（书文仍□）」。
    - `has_basis`：``item -> bool``（`review.close_basis.basis_checker`，GM2 12-28）。给了就只关「该格有够格裁定」的卡，没有的保持开着、计入
      「留（无合格依据）」并按类别计到「无依据分类」；**没给＝默认不关**（12-28 起）。
    返回各项计数与明细。"""
    at = at or now()
    fps = fps or {}
    us = us or {}
    by_fp: dict[str, dict] = {}
    by_u: dict[int, list[dict]] = {}
    by_cell: dict[str, list[dict]] = {}
    for r in store.items.values():
        if r.get("u") is not None:
            by_u.setdefault(r["u"], []).append(r)
        if r.get("fp"):
            by_fp.setdefault(r["fp"], r)
        by_cell.setdefault(r["cell"], []).append(r)
    rank = {"open": 0, "withdrawn": 1, "resolved": 2, "closed": 3}
    out = {"开": [], "改": [], "挪格": [], "图变": [], "重开": [], "关": [], "不变": 0, "撤下仍判待审": [], "保持已裁": [], "无u": [], "无u明细": [], BLOCKED_KEY: []}
    strict_u = need_u(store.chapter)                      # 册有账：新条目必须有 u，没有的不开、列在「无u」里报出（12-23）
    seen: set[str] = set()
    for c in cells:
        cell = norm_cell(c.get("cell") or c.get("a") or "")
        if not cell:
            continue
        fp = fps.get(cell) or ""
        u = us.get(cell) if us else c.get("u")      # 没给 us 时认单上自带的 u（export_sheet 导出的单）
        u = u if isinstance(u, int) and not isinstance(u, bool) else None
        doc = _cell_doc(c)
        new_recheck = bool(doc.get("recheck"))        # 新单自己要不要复审（不看条目旧 doc 里留着的 recheck：那是上次复审的痕迹）
        want = "resolved" if doc.get("review") == "human" else "open"
        r = None
        if u is not None:
            cands = [x for x in by_u.get(u, []) if x["id"] not in seen]
            cands.sort(key=lambda x: (rank.get(x["state"], 9), -int(x.get("ver") or 0)))
            r = cands[0] if cands else None
        if r is None and fp:
            r = by_fp.get(fp)
            if r is not None and (r["id"] in seen or (u is not None and r.get("u") not in (None, u))):
                r = None                         # 指纹撞上了别的 u 的条目：不认（u 是身份）
        if r is None:
            cands = [x for x in by_cell.get(cell, []) if x["id"] not in seen
                     and (u is None or x.get("u") in (None, u))]
            cands.sort(key=lambda x: (rank.get(x["state"], 9), -int(x.get("ver") or 0)))
            # 按格号认：指纹都有且不同 → 还是认（两个都记，sheldon 11-10），只标图变
            r = cands[0] if cands else None
        _stamp = (stamps or {}).get(c.get("cell") or "") or None
        if _stamp and (r is None or (r.get("doc") or {}).get("page_sha")):
            doc = {**doc, "page_sha": _stamp}      # 页状态戳也写一份进 doc 顶层（网站票带卡 id＋ver，回卡里取；Web 12-24）。旧卡原来没有的不补（免得下一轮整册判「改」）
        if r is None and u is None and strict_u:
            out["无u"].append(cell)
            cd = doc.get("cands")
            lst = (cd.get("list") if isinstance(cd, dict) else cd) or []
            out["无u明细"].append({"cell": cell, "cands": "".join(str(x.get("c") if isinstance(x, dict) else (x[0] if isinstance(x, (list, tuple)) else x)) for x in lst[:6]),
                                 "why": str(doc.get("why") or doc.get("pending_reason") or "")[:80], "reason": "册有字格身份账，这一格没有 u"})
            continue
        if r is None:
            try:
                new = store.put(None, op="open", by=by, at=at, id=new_id(store.text_id, store.chapter, cell, at, src),
                                cell=cell, fp=fp, state=want, doc=doc, src=src, **({"u": u} if u is not None else {}),
                                **({"page_sha": stamps[c.get("cell") or ""]} if stamps and stamps.get(c.get("cell") or "") else {}),
                                **({"box": boxes[cell]} if boxes and boxes.get(cell) else {}))
            except ReopenRefused as e:        # 已有人答过又没写重开理由：只跳过这一张并计数
                out.setdefault(BLOCKED_KEY, []).append(cell)
                continue
            seen.add(new["id"])
            out["开"].append(cell)
            continue
        seen.add(r["id"])
        if keep_src and str(r.get("src") or "").startswith(keep_src):
            # 人工加的格（手加、点坏格等）：字段一律以人为准，机器不碰（补缺的键也算「改」，会让没变的册被判有变）
            old_doc = r.get("doc") or {}
            doc = _backfill(old_doc, c, doc)          # 唯一的例外：手加格缺候选字／AI 摘要时只补缺的键（别的键一律不碰）
        upd: dict = {}
        ops = []
        if u is not None and r.get("u") is None:
            upd["u"] = u
            ops.append("u")
        if r["cell"] != cell:
            upd["cell"] = cell
            ops.append("move")
            out["挪格"].append(f"{r['cell']}→{cell}")
        if fp and r.get("fp") and r["fp"] != fp:
            upd.update(fp=fp, fp_prev=r["fp"], fp_changed=True)
            ops.append("fp")
            if fp_reopen or r["state"] != "resolved":
                out["图变"].append(cell)
        elif fp and not r.get("fp"):
            upd["fp"] = fp
        if _canon(r.get("doc") or {}) != _canon(doc):
            upd["doc"] = doc
            ops.append("doc")
        st = r["state"]
        if st == "withdrawn":
            if want == "open":
                out["撤下仍判待审"].append(cell)
            else:
                upd["state"] = want
                ops.append("state")
        elif st == "resolved" and want == "open" and _keep_resolved(r, {"recheck": new_recheck}, fp, fp_reopen):
            out["保持已裁"].append(cell)         # 已有人裁、图没变、机器没要求复审：不重开（r18 出单把刚落的人裁放回单上）
            if upd:                              # 格号挪了、指纹补上等照记，字段不动
                upd.pop("doc", None)
            old_doc = r.get("doc") or {}
            if old_doc.get("recheck"):
                nd = _backfill(old_doc, c, doc)       # 复审格已裁但仍挂在单上、缺候选字／AI 摘要：只补缺的键（QTW 11-25 004:92:4:14）
                if nd is not old_doc:
                    upd["doc"] = nd
                    ops.append("doc")
        elif st != want:
            upd["state"] = want
            ops.append("reopen" if want == "open" else "state")
            if want == "open":
                out["重开"].append(cell)
                if st == "resolved" and "fp" in ops:
                    upd["_cause"] = "image_changed"      # 已裁的格图真变了：这就是重问理由
                if st == "resolved" and not (r.get("doc") or {}).get("recheck") and not doc.get("recheck"):
                    # 已裁的格因图真变重开：标复审、带上原人裁（不覆盖人裁，网站提示「这次提交会替代它」）
                    d2 = dict(upd.get("doc") or doc)
                    d2["recheck"] = True
                    upd["_cause"] = "image_changed"        # 内部写 reopen_cause（put 里盖 reopen_at）
                    d2.setdefault("note", "格图变了，请复审（原人裁见 prior）")
                    if r.get("event"):
                        d2.setdefault("prior", {"id": r["event"]})
                    upd["doc"] = d2
        nb = (boxes or {}).get(cell)
        if nb and nb != r.get("box") and (r["state"] == "open" or "reopen" in ops) and (
                r.get("box") or any(o in ops for o in ("move", "fp", "reopen"))):
            upd["box"] = nb
            ops.append("box")
        if upd and (r["state"] != "resolved" or "reopen" in ops):
            new_sha = (stamps or {}).get(c.get("cell") or "") or None
            card_moved = any(o in ops for o in ("move", "fp", "reopen"))      # 卡重新摆出来了（挪格／图变／重开）：有戳没戳都按这次的
            if card_moved or (r.get("page_sha") and "doc" in ops):             # 只改字段：原来没戳的不补（旧卡不补戳），有戳的换新或清掉
                if new_sha != r.get("page_sha") and (new_sha or r.get("page_sha")):
                    upd["page_sha"] = new_sha                                   # 给不出新戳＝清掉旧戳（旧戳配新卡，票会按旧页状态找 u）
        if not upd:
            out["不变"] += 1
            continue
        try:
            store.put(r, op="machine:" + "+".join(ops or ["fp"]), by=by, at=at, src=r.get("src") or src,
                      why=src, **upd)
        except ReopenRefused:                  # 已裁的卡要重开，该格已有人答过又没写重开理由：不重开，只计数
            out.setdefault(BLOCKED_KEY, []).append(cell)
            continue
        if "doc" in upd:
            out["改"].append(cell)
    if close_missing:
        for r in list(store.items.values()):
            if (r["id"] not in seen and r["state"] == "open" and not (keep_src and str(r.get("src") or "").startswith(keep_src))
                    and not ((r.get("doc") or {}).get("recheck") or (r.get("doc") or {}).get("pending_reason") == "recheck")):   # 复审单程序不替人关
                if r["cell"] in keep_blank:
                    out.setdefault("留（书文仍□）", []).append(r["cell"])
                    continue
                if has_basis is None or not has_basis(r):         # 没传 has_basis＝默认不关；没有合格依据的卡不自动关（GM3／GM4 12-28：305 张 pipeline 关卡）
                    out.setdefault("留（无合格依据）", []).append(r["cell"])
                    c = getattr(has_basis, "cat", None)
                    cats = out.setdefault("无依据分类", {})
                    k = c(r) if c else "其他"
                    cats[k] = cats.get(k, 0) + 1
                    continue
                if getattr(has_basis, "why", None) and has_basis.why.get(r["id"]):
                    out.setdefault(f"关（{has_basis.why[r['id']].split('，')[0]}）", []).append(r["cell"])
                store.put(r, op="close", by=by, at=at, why=src, state="closed")
                out["关"].append(r["cell"])
    return out


def import_sheet(store: ItemStore, doc: dict, *, by: str = "", fps: dict[str, str] | None = None,
                 us: dict[str, int] | None = None) -> dict:
    """从现行整张单导入（迁移第 1 步）：`cells[]` 逐格对条目，`withdrawn[]` 记成撤下。`src=import:<rev>`。
    已经导入过的再导一遍只动有变化的（可重复执行）。"""
    rev = doc.get("rev") or "?"
    src = f"import:{rev}"
    res = reconcile(store, doc.get("cells") or [], src=src, fps=fps, by=by, close_missing=False, us=us)
    for c in doc.get("withdrawn") or []:
        cell = norm_cell(c.get("cell") or "")
        live = [r for r in store.find(cell) if r["cell"] == cell and r["state"] != "closed"]
        w = c.get("withdrawn") or {}
        if live:
            if live[0]["state"] != "withdrawn":
                store.put(live[0], op="withdraw", by=w.get("by") or by, why=w.get("why") or "", state="withdrawn")
            continue
        at = w.get("at") or now()
        store.put(None, op="open", by=w.get("by") or by, at=at, id=new_id(store.text_id, store.chapter, cell, at, src),
                  cell=cell, fp=(fps or {}).get(cell, ""), state="withdrawn", doc=_cell_doc(c), src=src,
                  why=w.get("why") or "")
        res.setdefault("撤下", []).append(cell)
    return res


def rev_cell_map(store: ItemStore, rev: str) -> dict[str, str]:
    """某个旧 rev 上的格号 → 条目 id（条目化之前投在整张单上的旧票迁移用）：导入那一版（`import:<rev>`）时的格号；
    认不出的按现行格号兜底。条目化之后出的单每格都带 `id`，网站按条目投票，不用这张表。"""
    out: dict[str, str] = {}
    if not store.path.exists():
        return out
    tag = f"import:{rev}"
    for line in store.path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("src") == tag or r.get("why") == tag:
            out.setdefault(r["cell"], r["id"])
    for r in store.items.values():
        out.setdefault(r["cell"], r["id"])
    return out


def export_sheet(store: ItemStore, head: dict | None = None) -> dict:
    """条目 → 整张单形状的 dict（放行闸 `release_gates.sheet_from_items` 与测试用；网站已不读整张单）。单头（rev、cv_version、sent…）取 `head`，
    `cells[]` 由条目现算（open 与 resolved），撤下的进 `withdrawn[]`。每格带 `id`、`ver`。"""
    doc = {k: v for k, v in (head or {}).items() if k not in _ITEM_KEYS}
    cells = []
    for r in store.by_state(*SHOWN):
        c = {"cell": r["cell"], **(r.get("doc") or {}), "id": r["id"], "ver": r["ver"]}
        if r.get("u") is not None:
            c["u"] = r["u"]
        if r.get("page_sha"):
            c["page_sha"] = r["page_sha"]
        c.setdefault("review", "human" if r["state"] == "resolved" else "pending")
        cells.append(c)
    doc["cells"] = cells
    gone = [{"cell": r["cell"], **(r.get("doc") or {}), "id": r["id"], "ver": r["ver"],
             **({"u": r["u"]} if r.get("u") is not None else {}),
             "withdrawn": {"by": r.get("by", ""), "at": r.get("at", ""), "why": r.get("why", "")}}
            for r in store.by_state("withdrawn")]
    if gone:
        doc["withdrawn"] = gone
    doc["items"] = {"file": f"feedback/lists/pending/{store.text_id}/{store.chapter}.items.jsonl",
                    "n": store.counts()}
    return doc
