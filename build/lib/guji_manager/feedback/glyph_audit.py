# -*- coding: utf-8 -*-
"""字形库体检裁决的消费者：`glyph_audit` 事件 → 撤库 / 改字 / 白名单。

卡从 `clustering/glyph_selfcheck.py` 来（控制台字形库页「体检」tab），问的是
「库里这个刻例定的字对不对」。四种裁决（`payload.v`）：

| v | 做什么 |
|---|---|
| `ok` | 没问题，只记账——下轮体检同一张卡（同实例、同旗、同对手）不再出 |
| `near_form` | 两个都没错，只是形近 / 异体——记账，并记进 `near_forms.jsonl`（形近字对的本书人裁证据） |
| `evict` | 撤库：`payload.target` 那个实例（本例或本书里的对手）删出库，下次跑到那一格重新出卡 |
| `relabel` | 本例其实是 `payload.char`：撤掉旧的、以人裁身份按新字重进库（同 id、同图块）；`payload.provenance: "auto"` 时保持机器来路（只对机器来路的刻例有效，`ops/lib_text_check.py` 用） |
| `fidelity` | 标一致程度（字形库 04）：`payload.fidelity` ∈ exact / nearest / unencoded / 空（撤销），`nearest`/`unencoded` 必带 `payload.ids`（刻例的实际结构），且这条 IDS 在 Unicode 里反查不到同结构字（`ids_lookup`），查到了要人确认后带 `force`；`payload.targets` 可一次标多例 |

`relabel` 也可以顺带 `fidelity`/`ids`（「改成 X，但只是最近似」）。

`relabel`／`evict` 带 `keep_human: true` 时不作废人裁（改标前人裁已改成新字、撤的是纯重复的一份，或
`keep_text: true` 的「撤库保留字」：只撤刻例、格里的字不动，见 `_keep_text_error`），
闸见 `_keep_human_error`；只有 `guji glyph-db keep-human`（`ops/keep_human.py`，显式清单＋依据＋定的人）写这种事件。
`payload.level: "ai"` 的 relabel／evict 是 AI 定的（`guji glyph-db ai-audit --level ai`，`ops/glyph_audit_ai.py`，12-04）：
不作废人裁、人裁刻例只许撤库保留字、改标只许改机器来路且过放行闸，改完仍是机器来路，闸见 `_ai_level_error`。
实例号先过 `cell_key` 归一（`v2:`／`<来源>:` 前缀、停放号、撤下号）；旧切分留档的号不写作废标记。

所有裁决都写 `<库目录>/glyph_selfcheck/decisions.jsonl`（后到覆盖）。撤库与改字
改的是工作区的 glyph.db（索引）；字形真源在中心库，本机副本在数据目录
`$GUJI_DATA_HOME/<分支>/<工作区 id>/output/glyph_store/`。裁完 `guji db sync -w <工作区>`：
push 前见 glyph.db 指纹变了会先导出成字形库账本再推（`datastore/workcopy.py`），不用手工 export，
也不再进 git（2026-10-19 写入切换，`cv doc/参考/datastore.md` 第六节）。
对手在**别的工作区**的，这里不动它的库——去那本书的字形库页处理。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .consumers import ConsumeResult


#: 记成模型、其实是人判的文意裁定（`payload.model`）。2026-12-01 CV0／CV3 查出：快审页点选、形近字线人看图核两类
#: 写入时 `actor` 写死 model。新写的由 `guji ctx-ruling write --human-by`、cv `RulingStore.put(human_by=)` 记成
#: `actor="user"`、`payload.level="human"`；旧记录 GM2 回填。回填前后都把这两个来路当人裁（撤例、改标作废判定、keep-human）。
HUMAN_CTX_MODELS = frozenset({"人看图核(形近字线)", "user-quick-page"})
#: 同上，按批名（`~` 前的部分）认的人判裁定：model 写的是会话名，依据里写明是人看图定的（T1 对账查出，CV0 12-01 同意按人判回填）。
HUMAN_CTX_BATCHES = frozenset({"wang-sheldon-20261127"})   # 全唐文 54 条「Sheldon 11-27 看图定：朢都是望」


def is_human_ctx_ruling(e) -> bool:
    """这条文意裁定（`kind=ctx_ruling`）是不是人判的：`actor=user`、`payload.level=human`，或旧来路 `HUMAN_CTX_MODELS`／`HUMAN_CTX_BATCHES`。

    只给「会不会作废人裁」的保护判定用（本模块、`ops/keep_human`、推库红线闸经 `stale_verdicts.tsv` 生效）；
    `levels.event_level` 对 ctx_ruling 照旧给 None（文意裁定走裁定库，不当钉），见 CHANGELOG 0.7.64。"""
    if getattr(e, "kind", None) != "ctx_ruling":
        return False
    p = getattr(e, "payload", None) or {}
    return (getattr(e, "actor", None) == "user" or p.get("level") == "human"
            or str(p.get("model") or "") in HUMAN_CTX_MODELS
            or str(getattr(e, "batch", "") or "").split("~", 1)[0] in HUMAN_CTX_BATCHES)


def _human_ctx_best(keys, amap: dict[str, str] | None = None) -> dict[str, tuple]:
    """这些格（事件 key）**最后一条**人判文意裁定定的字：`{字位 id: 字}`（`char` 空的「其他」裁定不算定字，跳过）。
    裁定库读不了打一行警告、返回空（不当没人裁的证据用，只是这一层保护缺席）。"""
    want = {norm_cell(k): k for k in keys}
    if not want:
        return {}
    try:
        from .._cv import RulingLog, feedback_root, replay_key
        best: dict[str, tuple] = {}
        for ev in RulingLog(feedback_root()).iter_all_cached():
            if not is_human_ctx_ruling(ev):
                continue
            ch = (ev.payload or {}).get("char")
            k = want.get(norm_cell(event_key(ev.target.key, amap)))
            if ch and k is not None and (k not in best or replay_key(ev) > best[k][0]):
                best[k] = (replay_key(ev), ch)
    except Exception as ex:      # noqa: BLE001
        import sys
        print(f"⚠️ 读不了文意裁定库（{type(ex).__name__}: {str(ex)[:80]}），人判文意裁定这层保护本次缺席", file=sys.stderr)
        return {}
    return best


def _human_ctx_chars(keys, amap: dict[str, str] | None = None) -> dict[str, str]:
    return {k: v[1] for k, v in _human_ctx_best(keys, amap).items()}


def _parse_ts(ts) -> "datetime.datetime | None":
    import datetime
    try:
        d = datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)


def replay_voids_human(db, e) -> bool:
    """这条 glyph_audit 事件现在重放，会不会把**晚于事件**才入库的人裁刻例撤掉／改掉（旧账重放）。

    撤库当时没记 consumed 账的旧事件（史記 11-27 rebind-audit 743 条，12-09）被 `db sync` 自动落库重放，
    会把后来按人裁回库的 370 例再撤一次。判法：事件会撤／改的实例现在是人裁来路、入库时间晚于事件时间。
    keep_human／level=ai／keep_text 的事件本来就不作废人裁，不算。"""
    p = e.payload or {}
    if p.get("v") not in ("evict", "relabel") or p.get("keep_human") or p.get("keep_text") or p.get("level") == "ai":
        return False
    iid = (p.get("target") if p.get("v") == "evict" else None) or p.get("instance_id") or e.target.key
    row = db.conn.execute("SELECT provenance, admitted_at FROM admissions WHERE instance_id=?", (iid,)).fetchone()
    if not row or str(row[0]) != "human":
        return False
    at, ev = _parse_ts(row[1]), _parse_ts(getattr(e, "ts", None))
    return bool(at and ev and at > ev)


#: 本次 glyph_audit 里有人判文意裁定的格（事件 key），`_was_human` 认它们为人裁来路
_HUMAN_CTX: set[str] = set()


def _was_human(db, instance_id: str) -> bool:
    """实例算不算人裁来路：入库来路 human，或这格有人判的文意裁定（`is_human_ctx_ruling`，2026-12-01 CV0 要）。"""
    row = db.conn.execute("SELECT provenance FROM admissions WHERE instance_id=?", (instance_id,)).fetchone()
    if row and str(row[0]) == "human":
        return True
    return bool(_HUMAN_CTX) and cell_key(instance_id)[1] != OLD_CUT and event_key(instance_id) in _HUMAN_CTX


#: 旧切分留档的实例号（停放号 `v2~r2~vol02~9~9~10b`、撤下号 `qiefen-boundfix-evicted:v2:…`）：坐标是**旧切分**的，
#: 和现行格号同形不代表同一格，不能按它作废现行格的人裁（2026-12-01 GM2，殿本「别」改标）。
OLD_CUT = "old_cut"


def cell_key(instance_id: str) -> tuple[str, str]:
    """库实例号 → (事件里的字位 id, 写法)。写法：`src`（`v2:vol01:7:6:18`、`<来源>:册:页:列:格`）、
    `bare`（`vol01:7:6:18`）、`old_cut`（停放号 `x~rN~册~页~列~格`、`*-evicted:` 撤下号）。

    以前只去 `v2:`，停放号原样拿去查 confirm、写作废标记，两头都对不上（殿本 562 份停放号），这里统一归一。"""
    iid = str(instance_id or "")
    head = iid.split(":", 1)[0]
    if head.endswith("-evicted"):
        return cell_key(iid.split(":", 1)[1])[0], OLD_CUT
    if "~" in iid and ":" not in iid:
        parts = iid.split("~")
        if len(parts) >= 6 and parts[1].startswith("r"):
            return ":".join(parts[2:6]), OLD_CUT
        return iid, OLD_CUT
    parts = iid.split(":")
    if len(parts) == 5:
        return ":".join(parts[1:]), "src"
    return iid, "bare"


_AMAP_MEMO: list = [0.0, None, None]


def book_aliases() -> dict[str, str]:
    """册旧名 → 新名，和事件日志读出来时用的是同一张表（`EventLog` 读事件时把 `target.key` 的册段换成新名，
    `core.volume_alias`；册 yaml 的 `aliases`）。cv 没有这张表、或读不到册 yaml 时给空表。"""
    now = time.monotonic()
    try:
        from .._cv import feedback_root
        root = str(feedback_root())
    except Exception:          # noqa: BLE001
        return {}
    if _AMAP_MEMO[1] is not None and _AMAP_MEMO[2] == root and now - _AMAP_MEMO[0] < 2.0:   # 消费器逐条调，2 秒内不重扫
        return _AMAP_MEMO[1]
    try:
        from .._cv import alias_map, sibling_books_dir
        out = alias_map(sibling_books_dir(Path(root) / "events"))
    except Exception:          # noqa: BLE001 —— 老 cv 没有 volume_alias：不换名，口径同以前
        out = {}
    _AMAP_MEMO[:] = [now, out, root]
    return out


def event_key(instance_id: str, amap: dict[str, str] | None = None) -> str:
    """库实例号 → 事件里这一格的 `target.key`（读出来以后的样子）：先 `cell_key` 去前缀，再把册段换成新名。

    12-01 CV3 演练 keep-human 查出：殿本库里是 `v2:vol01:193:3:4`，事件读出来已是 `01:193:3:4`（册 yaml
    `aliases: [vol01]`），只去 `v2:` 去比永远对不上——查不到人裁，普通撤库就一律作废。"""
    key = cell_key(instance_id)[0]
    amap = book_aliases() if amap is None else amap
    if not amap:
        return key
    from .._cv import rename_key
    return rename_key(key, amap) or key


def db_id_for(db, key: str, amap: dict[str, str] | None = None) -> str:
    """事件 key（册段可能已换成新名）→ 库里这一格的实例号。库里同一格挂在旧册名下（`v2:vol01:…`）就用那个，
    都没有才用新名 `v2:<新名>:…`。以前直接拼 `v2:{key}`，换名之后会在旧号旁边再进一份（朱楓林集 9 格 `v2:01`／`v2:1` 重复）。"""
    key = key[3:] if key.startswith("v2:") else key
    new = f"v2:{key}"
    amap = book_aliases() if amap is None else amap
    head, sep, rest = key.partition(":")
    if not amap or not sep:
        return new
    olds = [o for o, n in amap.items() if n == head]
    conn = getattr(db, "conn", db)          # GlyphDB 或 sqlite3 连接都行
    for cand in [new, *(f"v2:{o}:{rest}" for o in olds)]:
        if conn.execute("SELECT 1 FROM instances WHERE instance_id=?", (cand,)).fetchone():
            return cand
    return new


def book_names(book: str, amap: dict[str, str] | None = None) -> list[str]:
    """本册现名＋册 yaml 里的旧名（现名在前）。按 `v2:<册>:%` 查库时每个名都查（殿本库里还是 `vol01`）。"""
    amap = book_aliases() if amap is None else amap
    return [book, *sorted(o for o, n in amap.items() if n == book and o != book)]


def renamed_iid(instance_id: str, amap: dict[str, str] | None = None) -> str:
    """库实例号的册段换成新名（`v2:vol01:1:2:3` → `v2:01:1:2:3`），只做「在不在库」这类比对用，不当真实 id 写回。"""
    head, sep, rest = str(instance_id).partition(":")
    if head != "v2" or not sep:
        return instance_id
    amap = book_aliases() if amap is None else amap
    if not amap:
        return instance_id
    from .._cv import rename_key
    return "v2:" + (rename_key(rest, amap) or rest)


def _book_norm(b: str) -> str:
    b = str(b or "")
    b = b[3:] if b.startswith("vol") else b
    return b.lstrip("0") or b


def norm_cell(key: str) -> str:
    """事件 key 的册段归一（`vol01`／`01`／`1` 视为同册），只拿来比「是不是同一格」，不当真实 key 写回。

    12-04 CV0 查出：殿本 u9384（01:56:8:-1）12-02 的人裁写在新名 `01:` 下，旧事件在 `vol01:` 下，册换名表读不到时
    只按字面比会漏掉新名下的那条、把更早的 AI 钉当成「最后人裁」。"""
    parts = str(key or "").split(":")
    if len(parts) == 4:
        return ":".join([_book_norm(parts[0]), *parts[1:]])
    return str(key or "")


def is_human_shape_event(ev) -> bool:
    """带字的**人裁** confirm：`kind=confirm`、有 `shape`、`levels.event_level` 判 human。

    AI 钉（`level=ai`、`actor=model`、`LEVEL_BATCH_OVERRIDES` 里的批，如 `ZM-cmpqc-*`）不算人裁，
    `source` 属模型判断的（auto／knn／vision／llm）也不算（12-04 CV0：u9384 读成 ZM-cmpqc 的「天」）。"""
    from .levels import event_level
    return (getattr(ev, "kind", None) == "confirm" and bool((getattr(ev, "payload", None) or {}).get("shape"))
            and event_level(ev) == "human")


def voided_event_ids() -> frozenset[str]:
    """`<feedback>/lists/u_void/*.jsonl` 里现在有效的作废事件 id（`kind=u_void`、`stream=events`，被后面同 id 的
    `u_unvoid` 撤销的不算；同 cv `bindings.voided_event_ids` 口径）。作废有两种写法：删原事件＋留档，或只追加作废行、
    原事件不动（读口按这张表跳过）。取「最后人裁」要跳过后一种，否则作废了的人裁仍算数（12-05 QTW 059:153:4:20 核查时补）。
    读不了返回空。"""
    import json as _json
    try:
        from .._cv import feedback_root
        files = sorted((Path(feedback_root()) / "lists" / "u_void").glob("*.jsonl"))
    except Exception:          # noqa: BLE001
        return frozenset()
    live: set[str] = set()
    for fp in files:
        try:
            lines = fp.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            if not line.strip():
                continue
            try:
                row = _json.loads(line)
            except ValueError:
                continue
            eid = row.get("id")
            if not eid or row.get("stream", "events") != "events":
                continue
            if row.get("kind") == "u_void":
                live.add(eid)
            elif row.get("kind") == "u_unvoid":
                live.discard(eid)
    return frozenset(live)


def same_cell(a: str, b: str) -> bool:
    """两份实例是不是同一格（册名 `vol01`／`01`／`1` 视为同册；旧切分留档的不算）。"""
    (_ka, wa), (_kb, wb) = cell_key(a), cell_key(b)
    if OLD_CUT in (wa, wb):
        return False
    amap = book_aliases()
    ka, kb = event_key(a, amap), event_key(b, amap)
    pa, pb = ka.split(":"), kb.split(":")
    return len(pa) == len(pb) == 4 and _book_norm(pa[0]) == _book_norm(pb[0]) and pa[1:] == pb[1:]


def _void_human_event(instance_id: str, reason: str) -> str | None:
    """体检判某个人裁刻例标错（evict／relabel）时，把该格此刻以前的人裁事件一并作废（GUJI-719 第 4 项，2026-10-24 用户定）。

    `evict_instance` 删的是库里四表，不会留 `human_stale_*`；事件侧的 `lookup.human_chars` 只认
    `stale_human_marks`（库里的标记，或 `<feedback>/lists/stale_verdicts.tsv`），不记就会继续按旧字放行。
    这里往后者追加一行 `字位id<TAB>撤下时刻(UTC YYYYMMDDTHHMM)<TAB>原因`；撤下之后再裁的事件照常生效。
    返回写入的字位 id；写不进去返回 None（调用方要报出来，不能静默）。"""
    from datetime import datetime, timezone

    from .._cv import feedback_root
    key = event_key(instance_id)          # 事件读出来的样子（册新名），cv stale_human_rules 按它比
    try:
        path = feedback_root() / "lists" / "stale_verdicts.tsv"
        path.parent.mkdir(parents=True, exist_ok=True)
        cut = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{key}\t{cut}\t{reason}\n")
    except OSError:
        return None
    return key


def _latest_human_shapes(instance_ids) -> dict[str, str] | None:
    """这些格各自**最后一条**人裁定字（confirm 事件的 `shape`，只认 `is_human_shape_event`；册名 vol01／01／1 视同）：`{字位 id: 字}`。

    读不了事件日志返回 None（以前返回空 dict，和「查过、没有人裁」分不开）：普通撤库照旧一律作废，
    `keep_human` 改标见 None 就拒做。"""
    amap = book_aliases()
    want = {event_key(i, amap) for i in instance_ids if i}
    if not want:
        return {}
    wn = {norm_cell(k): k for k in want}
    voided = voided_event_ids()
    try:
        from .._cv import EventLog, feedback_root, replay_key
        best: dict[str, tuple] = {}
        for ev in EventLog(feedback_root()).iter_all_cached():
            if ev.kind != "confirm" or getattr(ev, "id", None) in voided:
                continue
            k = wn.get(norm_cell(ev.target.key))
            if k is None or not is_human_shape_event(ev):
                continue
            shape = (ev.payload or {}).get("shape")
            if k not in best or replay_key(ev) > best[k][0]:
                best[k] = (replay_key(ev), shape)
    except Exception:          # noqa: BLE001 —— 读不了：普通撤库照旧（一律作废），keep_human 拒做
        return None
    # 人判的文意裁定也是人裁（2026-12-01）：同格 confirm 与它按同一个时序键谁后到算谁
    for k, v in _human_ctx_best(want, amap).items():
        if k not in best or v[0] > best[k][0]:
            best[k] = v
    return {k: v[1] for k, v in best.items()}


def _void_or_report(res, rec: dict, e, instance_id: str, why: str, latest: dict | None = None) -> None:
    """作废这一格的人裁事件——只在「这格最后一条人裁定的就是被撤／被改的那个旧字」时作废。

    作废标记按格号记、作废此刻以前的全部人裁（2026-11-18，殿本 vol01）：库例挂着旧格号、或文本的人裁本来就对
    （库文一致按文本的人裁改库标、撤错位库例）时，这格现行的人裁定的是**另一个字**，判错的只是库里这份刻例，
    一并作废会让对的人裁失效、下一轮掉回机器字（vol01 26 条里 21 格）。那种不作废，记 `kept_human_event`。"""
    how = cell_key(instance_id)[1]
    key = event_key(instance_id)
    if how == OLD_CUT:
        # 旧切分的格号写作废标记，会落到现行同号格上（或谁也不中）——不写，记下来。以前写的是原样停放号，实际谁也不中。
        rec["old_cut_no_void"] = key
        return
    cur = (latest or {}).get(key)
    if cur and rec.get("old_char") and cur != rec["old_char"]:
        rec["kept_human_event"] = cur
        return
    key = _void_human_event(instance_id, f"{why} {e.id}")
    if key:
        rec["voided_human_event"] = key
    else:
        res.errors.append(f"{e.id}: 撤库已做，但人裁事件作废标记没写进 stale_verdicts.tsv（{instance_id}）")


def _keep_human_error(db, p: dict, v: str, iid: str, latest: dict | None) -> str | None:
    """`payload.keep_human: true`（人裁刻例改标／撤重复、不作废人裁；2026-12-01 CV0 要、GM2 做）的闸。

    只给 `guji glyph-db keep-human` 写的事件用：它只吃显式格号清单，每条带依据、定的人、清单 sha。
    不是通用绕过——下面任一条不满足就整条不做（不改库、不作废），报错：
    - `basis`、`decided_by`、`list_sha` 都要有；
    - 实例此刻是人裁来路（机器来路的本来就不作废，用不着这个口子）；
    - relabel：这格最后一条人裁已经是新字（工具先写同格的人裁 confirm，依据和定的人记在上面）；
      旧切分留档的号（停放号、撤下号）不查这条，也不作废；
    - evict：`twin` 是库里同一格（册名 01／1 视同）、同字、同图块、也是人裁来路的另一份实例，撤的只是重复的那份。"""
    for k in ("basis", "decided_by", "list_sha"):
        if not str(p.get(k) or "").strip():
            return f"keep_human 缺 {k}"
    if v == "evict" and p.get("keep_text") is True and not p.get("twin"):
        return _keep_text_error(db, iid, latest)
    if not _was_human(db, iid):
        return f"keep_human 只给人裁刻例用，{iid} 不是人裁来路"
    if v == "relabel":
        how = cell_key(iid)[1]
        key = event_key(iid)
        if how == OLD_CUT:
            return None
        if latest is None:
            return "keep_human：读不了事件日志，核不了这格的人裁，不做"
        if latest.get(key) != p.get("char"):
            return (f"keep_human：{key} 最后一条人裁是 {latest.get(key)!r}，不是新字 {p.get('char')!r}"
                    "（先由 guji glyph-db keep-human 写同格人裁）")
        return None
    if v == "evict":
        twin = str(p.get("twin") or "")
        if not twin or twin == iid or not same_cell(iid, twin):
            return f"keep_human 撤重复：twin {twin!r} 不是 {iid} 同一格的另一份实例"
        a = db.conn.execute("SELECT i.patch_png, a.char FROM instances i JOIN admissions a USING(instance_id) "
                            "WHERE i.instance_id=?", (iid,)).fetchone()
        b = db.conn.execute("SELECT i.patch_png, a.char FROM instances i JOIN admissions a USING(instance_id) "
                            "WHERE i.instance_id=?", (twin,)).fetchone()
        if not a or not b:
            return f"keep_human 撤重复：库里找不到 {iid} 或 {twin}"
        if a[1] != b[1] or bytes(a[0] or b"") != bytes(b[0] or b""):
            return f"keep_human 撤重复：{iid} 与 {twin} 字或图块不同，不是纯重复"
        if not _was_human(db, twin):
            return f"keep_human 撤重复：留下的 {twin} 不是人裁来路，撤了会丢人裁"
        return None
    return f"keep_human 只用于 relabel／evict，不认 {v!r}"


def _ai_level_error(db, e, p: dict, v: str, iid: str, latest: dict | None) -> str | None:
    """`payload.level: "ai"` 的 relabel／evict（AI 定的字形库审改，`guji glyph-db ai-audit`，2026-12-04 总管定）的闸。

    AI 定的不能记人裁级、不能作废人裁，所以下面任一条不满足就整条不做（不改库、不作废），报错：
    - `actor=model`、`by`／`decided_by` 是 AI 名（`levels.is_ai_by`），`basis`、`list_sha` 都要有，不能带 `keep_human`；
    - evict：机器来路照撤；人裁来路只许「撤库保留字」（`keep_text: true`、不带 twin，这格最后一条人裁正是这份的字）；
    - relabel：只改机器来路、非旧切分留档号的刻例；`gate` 里记的机器首选要等于库里现在的字，按事件记的
      整理本字与裁定重算 `collect.release_gate` 要放行。"""
    from .levels import is_ai_by
    if getattr(e, "actor", None) != "model":
        return f"AI 级审改要 actor=model，拿到 {getattr(e, 'actor', None)!r}"
    if p.get("keep_human"):
        return "AI 级审改不能带 keep_human（AI 定的不记人裁级）"
    for k in ("basis", "decided_by", "list_sha", "by"):
        if not str(p.get(k) or "").strip():
            return f"AI 级审改缺 {k}"
    if not is_ai_by(p.get("by")) or not is_ai_by(p.get("decided_by")):
        return f"AI 级审改的 by／decided_by 要是 AI 名，拿到 {p.get('by')!r}／{p.get('decided_by')!r}"
    if p.get("twin"):
        return "AI 级审改不认 twin（撤重复走 keep-human）"
    human = _was_human(db, iid)
    if v == "evict":
        if not human:
            return None
        if p.get("keep_text") is not True:
            return f"AI 级撤库：{iid} 是人裁来路，只许撤库保留字（keep_text），普通撤库会作废人裁"
        return _keep_text_error(db, iid, latest)
    if v == "relabel":
        if human:
            return f"AI 级改标：{iid} 是人裁来路，AI 不能改人裁刻例"
        if cell_key(iid)[1] == OLD_CUT:
            return f"AI 级改标：{iid} 是旧切分留档的号，不改标"
        g = p.get("gate") or {}
        row = db.conn.execute("SELECT char FROM admissions WHERE instance_id=?", (iid,)).fetchone()
        cur = row[0] if row else None
        if not g or g.get("machine") != cur:
            return f"AI 级改标：事件里记的机器首选 {g.get('machine')!r} 不是库里现在的字 {cur!r}，不做"
        try:
            from ..ops.glyph_audit_ai import gate_check
            why, tier = gate_check(p.get("char") or "", cur, g.get("ref") or "", g.get("ruling"),
                                   event_key(iid).split(":")[0])
        except Exception as ex:      # noqa: BLE001
            return f"AI 级改标：放行闸算不了（{type(ex).__name__}: {str(ex)[:80]}），不做"
        if why:
            return f"AI 级改标不过放行闸（{tier} 档）：{why}"
        return None
    return f"AI 级审改只用于 relabel／evict，不认 {v!r}"


def _keep_text_error(db, iid: str, latest: dict | None) -> str | None:
    """「撤库保留字」（审阅页 evict_keep，2026-12-02 史記自检批 1）：只撤这份刻例，格里的字不动、人裁不作废。

    口子只开给 `keep_text: true` 且不带 twin 的 evict，另要 basis／decided_by／list_sha（上面已核）：
    - 机器来路的刻例：普通撤库本来就不作废，照撤；
    - 人裁来路：这格最后一条人裁定的要正是这份刻例的字（字不动才谈得上「保留」）；是别的字、或读不了事件日志，不做。
      旧切分留档的号不查（也不作废）。"""
    row = db.conn.execute("SELECT char FROM admissions WHERE instance_id=?", (iid,)).fetchone()
    if row is None:
        return f"keep_text 撤库：库里没有 {iid}"
    if not _was_human(db, iid) or cell_key(iid)[1] == OLD_CUT:
        return None
    if latest is None:
        return "keep_text 撤库：读不了事件日志，核不了这格的人裁，不做"
    cur = latest.get(event_key(iid))
    if cur != row[0]:
        return (f"keep_text 撤库：{event_key(iid)} 最后一条人裁是 {cur!r}，不是库里这份的字 {row[0]!r}，"
                "「保留字」对不上，要人看")
    return None


def glyph_audit(events, db_path: str | None = None, dry_run: bool = False, **kw) -> ConsumeResult:
    from .._cv import evict_instance
    from .._cv import GlyphDB
    from .._cv import glyph_db_path

    res = ConsumeResult("glyph_audit", n_events=len(events))
    if dry_run:
        res.added = len(events)
        return res
    dbp = Path(glyph_db_path(db_path))
    out = dbp.parent / "glyph_selfcheck"
    out.mkdir(parents=True, exist_ok=True)
    db = GlyphDB(str(dbp))
    touched = [(e.payload or {}).get("target") or (e.payload or {}).get("instance_id") or e.target.key
               for e, _d in events if (e.payload or {}).get("v") in ("evict", "relabel")]
    latest = _latest_human_shapes(touched)
    _HUMAN_CTX.clear()
    _HUMAN_CTX.update(_human_ctx_chars({event_key(i) for i in touched if i}))
    try:
        for e, _d in events:
            p = e.payload
            v = p.get("v")
            iid = p.get("instance_id") or e.target.key
            rec = {"key": p.get("key") or iid, "instance_id": iid, "v": v, "event": e.id,
                   "ts": e.ts, "flags": p.get("flags"), "peer": p.get("peer"),
                   "peer_char": p.get("peer_char"),
                   "char_self": p.get("char_self")}      # 裁决当时库里这份的字（CV3 cv #2504 lib_selfcheck 判「标签变了就重新标出」）
            if v in ("ok", "near_form"):
                pass
            elif v == "fidelity":
                fid = p.get("fidelity") or None
                err = _check_fidelity(fid, p.get("ids"), p.get("force"))
                if err:
                    res.errors.append(f"{e.id}: {err}")
                    res.skipped += 1
                    continue
                targets = p.get("targets") or [iid]
                n = _set_fidelity(db, targets, fid, p.get("ids"), e.id)
                rec.update(fidelity=fid, ids=p.get("ids"), targets=targets, n=n)
            elif v == "evict":
                target = p.get("target") or iid
                if not db.conn.execute("SELECT 1 FROM instances WHERE instance_id=?",
                                       (target,)).fetchone():
                    res.errors.append(f"{e.id}: 库里没有 {target}（已撤？或在别的工作区）")
                    res.skipped += 1
                    continue
                rec["target"] = target
                if p.get("level") == "ai":
                    err = _ai_level_error(db, e, p, v, target, latest)
                    if err:
                        res.errors.append(f"{e.id}: {err}")
                        res.skipped += 1
                        continue
                    rec.update(level="ai", keep_text=bool(p.get("keep_text")), basis=p["basis"],
                               decided_by=p["decided_by"], list_sha=p["list_sha"])
                    rec["old_char"] = evict_instance(db, target)       # AI 级：不作废人裁
                elif p.get("keep_human"):
                    err = _keep_human_error(db, p, v, target, latest)
                    if err:
                        res.errors.append(f"{e.id}: {err}")
                        res.skipped += 1
                        continue
                    rec.update(kept_human=True, twin=p.get("twin"), keep_text=bool(p.get("keep_text")),
                               basis=p["basis"], decided_by=p["decided_by"], list_sha=p["list_sha"])
                    rec["old_char"] = evict_instance(db, target)
                else:
                    was_human = _was_human(db, target)
                    rec["old_char"] = evict_instance(db, target)
                    if was_human:
                        _void_or_report(res, rec, e, target, "glyph_audit evict", latest)
            elif v == "relabel":
                ch = p.get("char") or ""
                if len(ch) != 1 or ord(ch) < 0x2E80:
                    res.errors.append(f"{e.id}: 改字要给一个汉字，拿到 {ch!r}")
                    res.skipped += 1
                    continue
                row = db.conn.execute(
                    "SELECT patch_png, page, col, idx, bbox FROM instances WHERE instance_id=?",
                    (iid,)).fetchone()
                if row is None:
                    res.errors.append(f"{e.id}: 库里没有 {iid}")
                    res.skipped += 1
                    continue
                png, page, col, idx, bbox = row
                ai = p.get("level") == "ai"
                if ai:
                    err = _ai_level_error(db, e, p, v, iid, latest)
                    if err:
                        res.errors.append(f"{e.id}: {err}")
                        res.skipped += 1
                        continue
                    rec.update(level="ai", basis=p["basis"], decided_by=p["decided_by"], list_sha=p["list_sha"],
                               gate=p.get("gate"))
                keep = bool(p.get("keep_human")) and not ai
                if keep:
                    err = _keep_human_error(db, p, v, iid, latest)
                    if err:
                        res.errors.append(f"{e.id}: {err}")
                        res.skipped += 1
                        continue
                    rec.update(kept_human=True, basis=p["basis"], decided_by=p["decided_by"],
                               list_sha=p["list_sha"])
                was_human = _was_human(db, iid)
                # `payload.provenance: "auto"`（库文一致 2026-11-18）：机器重新识别后改标，不是人看过，
                # 改完仍是机器来路；只许用在本来就是机器来路的刻例上，人裁刻例照旧只能按人裁改。
                # AI 级（level=ai，上面已核过不是人裁来路）：改完仍是机器来路，不升成人裁
                prov = "auto" if ((ai or p.get("provenance") == "auto") and not was_human) else "human"
                rec["old_char"] = evict_instance(db, iid)
                if was_human and not keep:
                    _void_or_report(res, rec, e, iid, "glyph_audit relabel", latest)
                rec["char"] = ch
                rec["provenance"] = prov
                db.admit_instance(iid, ch, bytes(png), provenance=prov, shape=ch,
                                  evidence={"event": e.id, "batch": e.batch, "via": "glyph_audit",
                                            "old_char": rec["old_char"],
                                            **({"level": "ai", "decided_by": p["decided_by"], "basis": p["basis"],
                                                "list_sha": p["list_sha"], "gate": p.get("gate")} if ai else {}),
                                            **({"kept_human": True, "basis": p["basis"],
                                                "decided_by": p["decided_by"], "list_sha": p["list_sha"]}
                                               if keep else {})},
                                  page=page, col=col, idx=idx,
                                  bbox=json.loads(bbox) if bbox else None)
                if p.get("fidelity"):
                    err = _check_fidelity(p["fidelity"], p.get("ids"), p.get("force"))
                    if err:
                        res.errors.append(f"{e.id}: 字已改，一致程度没标：{err}")
                    else:
                        _set_fidelity(db, [iid], p["fidelity"], p.get("ids"), e.id)
                        rec.update(fidelity=p["fidelity"], ids=p.get("ids"))
            else:
                res.errors.append(f"{e.id}: 不认识的裁决 {v!r}")
                res.skipped += 1
                continue
            with open(out / "decisions.jsonl", "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if v == "near_form" and p.get("peer_char"):
                with open(out / "near_forms.jsonl", "a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"pair": sorted([p.get("char_self") or "", p["peer_char"]]),
                                         "instance_id": iid, "peer": p.get("peer"),
                                         "event": e.id, "ts": time.strftime("%Y-%m-%d")},
                                        ensure_ascii=False) + "\n")
            res.added += 1
    finally:
        db.close()
        _HUMAN_CTX.clear()
    return res


FIDELITY_SET = ("exact", "nearest", "unencoded")


def _check_fidelity(fid: str | None, ids: str | None, force: bool = False) -> str | None:
    if fid is None:
        return None                       # 撤销
    if fid not in FIDELITY_SET:
        return f"一致程度只认 {FIDELITY_SET}，拿到 {fid!r}"
    if fid in ("nearest", "unencoded"):
        if not (ids or "").strip():
            return f"{fid} 要给 IDS（刻例实际怎么写）"
        # 「Unicode 里没有」之前先反查：同结构的字已有编码就该改字，不是标最近似
        # （人看过候选、确认都不是时带 force）
        if not force:
            from .._cv import encoded_match
            got = encoded_match(ids)
            if got:
                return f"IDS {ids.strip()} 在 Unicode 里已有同结构的字：{'、'.join(got[:5])}——该改字；确认都不是再带 force"
    return None


def _set_fidelity(db, targets: list[str], fid: str | None, ids: str | None, event_id: str) -> int:
    by = json.dumps({"event": event_id, "at": time.strftime("%Y-%m-%d")}, ensure_ascii=False)
    n = 0
    for t in targets:
        if fid in ("nearest", "unencoded"):
            cur = db.conn.execute("UPDATE instances SET fidelity=?, fidelity_by=?, ids=? "
                                  "WHERE instance_id=?", (fid, by, ids.strip(), t))
        else:
            cur = db.conn.execute("UPDATE instances SET fidelity=?, fidelity_by=? "
                                  "WHERE instance_id=?", (fid, by if fid else None, t))
        n += cur.rowcount
    db.conn.commit()
    return n


GLYPH_AUDIT_CONSUMERS = {"glyph_audit": glyph_audit}
