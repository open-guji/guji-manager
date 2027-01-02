"""中心库：按格号（key）或字格永久编号（册:u）单条作废文意裁定（2026-12-01 CV0 要，给 CV4 标废史記两条「已」裁定）。

文意裁定（`kind=ctx_ruling`，`feedback/rulings/<批>.jsonl`）按窗口键、格锚点、u 被 seed_admit 采信，cv 的读口没有「作废」
标记，撤一条就是从文件里删掉这行（cv `feedback/rulings` 模块头：「要重问请换提示词版本或删事件」）。本入口定点做这件事：

- 选行：`--key 04:121:1:7b`（`target.key` 或 `payload.cell` 等于它）、`--u 04:25860`（`payload.u` 等于它、且格号册段＝04）；
  可多给。命中的行连同它的同源件一起删（`<id>` 与 `<id>~u` 互为同源：u 迁移抄的副本），否则另一份照样被采信。
  `--char 已`：只删裁定字是它的（防选错格）。
- **撤 confirm 落定钉（2026-12-03 起，`--kind confirm --batch <批>`）**：命中 `feedback/events/<批>.jsonl` 里 kind=confirm 的行
  （裁定字在 `payload.shape`；`--u` 也认 `target.anchor.u`；建议必给 `--batch`，防误伤别批）。**这是撤 confirm 的两种方式之一**：
  ① 本入口：删库里原事件行＋整行留档进 `u_void`（`stream=events`，带 `event`，可恢复）；
  ② 往 `u_void` 追加一条作废行、不动原事件（GM2 的写法，由读口按 void 行忽略）。
  本入口用法：`python -m guji_manager.datastore.ruling_void --ws <工作区> --kind confirm --batch <批> --key <册:页:列:格> --by <谁> --reason "…"`（先演练，再加 `--apply`）；
  注意：追加一条 `payload.v=skip` 的事件**不能**让旧 confirm 失效（`pending-settle` 仍按旧 confirm 结案）。
- **红线**：缺省只作废模型裁定。命中人判的裁定（`glyph_audit.is_human_ctx_ruling`：actor=user／level=human／旧来路）时，
  演练给出这几行的指纹，实删要带 `--approve-voids <指纹>`（用户点头后），否则整次拒做，口径同推库人裁作废硬闸。
- 留档：删掉的每一行原样记进 `feedback/lists/u_void/<册>.jsonl`（`kind=u_void`、`stream=rulings`、带 `id`／`key`／`u`、
  `reason`、`by`、`event`＝原事件），可据此恢复；u 迁移重跑也就不会把作废的裁定抄回来（`u_migrate.void_ids`）。

按 ``only_paths`` 差分写库；写库前核：events 只有删除、条数等于要删的行数；list_rows 只有新增、条数等于留档行数；
文件登记 source_files 只许动这几个文件；别的表一行不动。

    python -m guji_manager.datastore.ruling_void --ws 988g3f0wsu --u 04:25860 --u 06:479 --char 已 --by CV4 --reason "…"          # 演练
    python -m guji_manager.datastore.ruling_void --ws 988g3f0wsu --u 04:25860 --u 06:479 --char 已 --by CV4 --reason "…" --apply  # 实删
"""
from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

RULINGS = "feedback/rulings/"
EVENTS = "feedback/events/"
#: 可作废的事件类：ctx_ruling（读 feedback/rulings/）；confirm（读 feedback/events/，2026-12-03 加，只限 level=ai 的落定钉及 actor=model 的规则／自动回填（machine），
#: 全唐文千/干 5 个 AI confirm 按 GM3 新口径要撤，没有「撤销标记」读口，只能删行；人裁照例走 --approve-voids）。
KINDS = {"ctx_ruling": (RULINGS, "rulings"), "confirm": (EVENTS, "events")}
U_VOID = "feedback/lists/u_void/"
#: 单次作废超过这么多格（去重格号）：须先演练，再带演练给的 `--confirm-bulk <令牌>` 才实删（CV0 12-04）
BULK_CELLS = 100


def decision_files(ws: str, vols, branch: str = "main", dc=None) -> dict[str, bytes]:
    """撤 confirm 用：把 text_decision 里这些册的行还原成旧事件形状，按批次装成 ``feedback/events/<批>.jsonl``（只在内存里，供 plan 用）。
    还原规则在 cv ``core.decision_rows.row_to_event_dict``（12-12 起单字决定不在 events 里）。"""
    from .._cv import decision_rows
    from ..decisions_client import DecisionsClient
    dc = dc or DecisionsClient(branch=branch)
    by_file: dict[str, list[str]] = {}
    for vol in sorted(vols):
        since = 0
        while True:
            rows, nxt, more = dc.rows_page(ws, since_seq=since, book=vol)
            if more and nxt <= since:
                raise SystemExit(f"{ws} 册 {vol}：text_decision 翻页没前进（since_seq={since}），停下免得死循环")
            since = nxt
            for r in rows:
                ev = decision_rows.row_to_event_dict(r)
                name = decision_rows.safe_batch_name(str(ev.get("batch") or "web-decision"))
                by_file.setdefault(f"{EVENTS}{name}.jsonl", []).append(json.dumps(ev, ensure_ascii=False))
            if not more:
                break
    return {k: ("\n".join(v) + "\n").encode("utf-8") for k, v in by_file.items()}


def bulk_token(ws: str, rows: list[dict]) -> str:
    """大批作废的确认令牌：`<格数>-<全部要删事件的指纹>`；清单变一行令牌就变。"""
    return f"{len({r.get('key') for r in rows})}-{fingerprint(ws, rows)}"


def bulk_refusal(ws: str, rows: list[dict], given: str | None) -> str | None:
    """超过 BULK_CELLS 格又没带对令牌：返回拒绝原因；否则 None。"""
    n = len({r.get("key") for r in rows})
    if n <= BULK_CELLS:
        return None
    tok = bulk_token(ws, rows)
    if (given or "").strip() == tok:
        return None
    return f"这次要作废 {n} 格，超过 {BULK_CELLS} 格：先演练看清单，确认后带 --confirm-bulk {tok} 再跑"
SIB = "~u"


def _vol_variants(book: str) -> list[str]:
    b = str(book)
    out = {b, b.zfill(2), b.zfill(3)}
    if b.isdigit():
        out.add(str(int(b)))
    return sorted(out)


def orphan_cells(cur, ws: str, rows: list[dict]) -> list[dict]:
    """撤裁定后『没人管』的格（GM4 12-23）：被撤行指向的格，在**本册**（册＋格号＋u 三者都对）里既没有开着的待审卡，
    决定表里撤掉这些行之后也没有别的有效（human／ai）confirm。u 每册自己编号，所以一律按册查，不能只按 u。
    ``rows`` 取 plan 的 drop 行（要有 key、u、id）。返回 [{book, cell, u, key, ids}]。"""
    cells: dict[tuple[str, str, int], dict] = {}
    for r in rows:
        key, u = r.get("key"), r.get("u")
        if not key or u is None or ":" not in str(key):
            continue
        book, cell = str(key).split(":", 1)
        c = cells.setdefault((book, cell, int(u)), {"book": book, "cell": cell, "u": int(u), "key": key, "ids": set()})
        c["ids"].add(str(r.get("id") or "").removesuffix("~u"))
    out = []
    by_book: dict[str, list[dict]] = {}
    for c in cells.values():
        by_book.setdefault(c["book"], []).append(c)
    for book, cs in by_book.items():
        vols = _vol_variants(book)
        pv = ", ".join(["%s"] * len(vols))
        cl = sorted({c["cell"] for c in cs})
        open_cards: set[tuple[str, int]] = set()
        for i in range(0, len(cl), 100):
            part = cl[i:i + 100]
            cur.execute(f"SELECT cell, u FROM pending_live WHERE ws = %s AND vol IN ({pv}) AND state = 'open' AND cell IN ({', '.join(['%s'] * len(part))})",
                        [ws, *vols, *part])
            open_cards |= {(a, int(b)) for a, b in cur.fetchall() if b is not None}
        us = sorted({c["u"] for c in cs})
        valid: dict[int, set[str]] = {}
        for i in range(0, len(us), 100):
            part = us[i:i + 100]
            from ..volkey import spellings          # 册名写法不一（01／001）的旧行也算这册（12-28）
            _bk = spellings(book)
            cur.execute(f"SELECT u, id FROM text_decision WHERE ws = %s AND book IN ({', '.join(['%s'] * len(_bk))}) AND kind = 'confirm' "
                        f"AND level IN ('human', 'ai') AND u IN ({', '.join(['%s'] * len(part))})", [ws, *_bk, *part])
            for u, i_ in cur.fetchall():
                valid.setdefault(int(u), set()).add(str(i_).removesuffix("~u"))
        for c in cs:
            if (c["cell"], c["u"]) in open_cards:
                continue
            if valid.get(c["u"], set()) - c["ids"]:
                continue
            out.append({**c, "ids": sorted(c["ids"])})
    return out


def _vol(cell: str | None) -> str | None:
    return cell.split(":", 1)[0] if cell and ":" in cell else None


def _cell(d: dict) -> str | None:
    return (d.get("payload") or {}).get("cell") or (d.get("target") or {}).get("key")


def _base(i: str) -> str:
    return i[:-len(SIB)] if i.endswith(SIB) else i


def parse_u(s: str) -> tuple[str, int]:
    vol, _, n = s.partition(":")
    if not vol or not n.isdigit():
        raise SystemExit(f"--u 要写 册:u（如 04:25860）：{s!r}")
    return vol, int(n)


def is_human(d: dict) -> bool:
    if d.get("kind") == "confirm":                       # 落定钉：以 event_level 为准，human 才要用户点头；level=ai 的可直接撤
        from ..feedback.levels import MODEL_JUDGMENT_SOURCES, event_level
        lv = event_level(d)
        if lv is None and d.get("actor") == "model":
            p = d.get("payload") or {}
            if p.get("source") in MODEL_JUDGMENT_SOURCES or p.get("level") == "machine":
                return False                             # 模型写的规则／自动回填（库里 level=machine）：不是人裁（12-04 史記 SJ-backfill-r79 等）
        return lv != "ai"                                # 其余非 ai（human／来路不明）一律按红线处理，宁严勿松
    from ..feedback.glyph_audit import is_human_ctx_ruling
    return is_human_ctx_ruling(SimpleNamespace(kind=d.get("kind"), actor=d.get("actor"), payload=d.get("payload"),
                                               batch=d.get("batch")))


def _hit(d: dict, keys: set, us: set) -> bool:
    p = d.get("payload") or {}
    if (d.get("target") or {}).get("key") in keys or p.get("cell") in keys:
        return True
    u = _u(d)
    return isinstance(u, int) and not isinstance(u, bool) and (_vol(_cell(d)) or p.get("book"), u) in us


def _u(d: dict):
    """格的 u：payload.u，没有就看 target.anchor.u（text_decision 还原的行只有后者，12-15 史記 --u 撤不中）。"""
    p = d.get("payload") or {}
    u = p.get("u")
    if u is None:
        u = ((d.get("target") or {}).get("anchor") or {}).get("u")
    return u


def fingerprint(ws: str, rows: list[dict]) -> str:
    """要作废的人判裁定的指纹：`ws\\t事件 id` 排序后 sha256 前 16 位（清单变一行指纹就变）。"""
    h = hashlib.sha256()
    for x in sorted(f"{ws}\t{r['id']}" for r in rows):
        h.update(x.encode("utf-8") + b"\n")
    return h.hexdigest()[:16]


def _ch(d: dict) -> str | None:
    """事件上的「裁定字」：ctx_ruling 在 payload.char；confirm 在 payload.shape（无则退 char）。"""
    p = d.get("payload") or {}
    return p.get("shape") or p.get("char") if d.get("kind") == "confirm" else p.get("char")


def batch_match(row_batch, batch: str | None) -> bool:
    """批名筛选：没给＝全收；给了不带 ``~`` ＝按根批次（``~`` 前）比，老批名连带 ``老批名~basis``（补依据补写）、``~u`` 同源件；
    给了带 ``~`` ＝整串精确比（直接撤 ``老批名~basis`` 只撤补写，不动老事件，GM4 12-24 GM3 令）。"""
    if batch is None:
        return True
    rb = str(row_batch or "")
    return rb == batch if "~" in batch else rb.split("~", 1)[0] == batch


def _linked_supplements(all_rows, take) -> list:
    """补依据补写事件（``payload.supplement_of`` 指向被撤事件，递归）一并撤：撤老事件而留着补写，补写就成了「没有老事件的 AI 钉」。"""
    taken = {id(x) for x in take}
    ids = {x[2]["id"] for x in take}
    out = []
    grew = True
    while grew:
        grew = False
        for x in all_rows:
            if id(x) in taken:
                continue
            if ((x[2].get("payload") or {}).get("supplement_of")) in ids:
                taken.add(id(x)); ids.add(x[2]["id"]); out.append(x); grew = True
    return out


def plan(files: dict[str, bytes], keys=(), us=(), char: str | None = None, kind: str = "ctx_ruling",
         batch: str | None = None, ids=None) -> dict:
    """``files``：{工作区相对路径: 字节}（rulings/*.jsonl，可带 u_void/*.jsonl）。
    → {drop: [{path, id, key, u, char, model, human, event}], changed: {路径: 新字节}, unmatched: [...], wrong_char: [...]}。"""
    keys, us = set(keys), set(us)
    prefix = KINDS[kind][0]
    parsed = []                                            # (path, 行号, dict)
    all_rows = []                                          # 同类全部行（不看批名）：找补依据补写事件用
    for path, b in sorted(files.items()):
        if path.startswith(prefix) and path.endswith(".jsonl"):
            for i, ln in enumerate(b.decode("utf-8").split("\n")):
                if ln.strip():
                    d = json.loads(ln)
                    if d.get("kind") == kind:
                        all_rows.append((path, i, d))
                        if batch_match(d.get("batch"), batch):
                            parsed.append((path, i, d))
    if ids is not None:                                    # 按 id 精确删：不看格号、不连 ~u 同源件、不按字筛（用户点名的那几条，同格更晚的人裁留下）
        ids = set(ids)
        take = [x for x in parsed if x[2]["id"] in ids]
        got = {x[2]["id"] for x in take}
        lk = _linked_supplements(all_rows, take) if kind == "confirm" else []
        return _plan_rows(files, take, sorted(ids - got), [], lk)
    hit = [x for x in parsed if _hit(x[2], keys, us)]
    wrong = [x for x in hit if char is not None and _ch(x[2]) != char]
    hit = [x for x in hit if x not in wrong]
    bases = {_base(x[2]["id"]) for x in hit}
    take = [x for x in parsed if _base(x[2]["id"]) in bases
            and (char is None or _ch(x[2]) == char)]
    found_k = {k for _, _, d in take for k in keys if k in ((d.get("target") or {}).get("key"), (d.get("payload") or {}).get("cell"))}
    found_u = {(_vol(_cell(d)) or (d.get("payload") or {}).get("book"), _u(d)) for _, _, d in take}
    unmatched = sorted(k for k in keys if k not in found_k) + sorted(f"{v}:{n}" for v, n in us if (v, n) not in found_u)
    lk = _linked_supplements(all_rows, take) if kind == "confirm" else []
    return _plan_rows(files, take, unmatched,
                      [{"id": d["id"], "key": _cell(d), "char": _ch(d)} for _, _, d in wrong], lk)


def _plan_rows(files, take, unmatched, wrong_char, linked=()) -> dict:
    drop_at: dict[str, set] = {}
    rows = []
    _lk = {id(x) for x in linked}
    for path, i, d in [*take, *linked]:
        drop_at.setdefault(path, set()).add(i)
        p = d.get("payload") or {}
        rows.append({"path": path, "id": d["id"], "key": _cell(d), "u": p.get("u") if p.get("u") is not None else (d.get("target", {}).get("anchor") or {}).get("u"), "char": _ch(d),
                     "model": p.get("model"), "batch": d.get("batch"), "human": is_human(d), "event": d,
                     **({"linked": True} if any(d is x[2] for x in linked) else {})})
    changed = {}
    for path, idx in drop_at.items():
        lines = files[path].decode("utf-8").split("\n")
        changed[path] = "\n".join(x for i, x in enumerate(lines) if i not in idx).encode("utf-8")
    return {"drop": rows, "changed": changed, "unmatched": unmatched, "wrong_char": wrong_char}


def audit_files(files: dict[str, bytes], rows: list[dict], *, by: str, reason: str, at: str,
                stream: str = "rulings") -> dict[str, bytes]:
    """留档：按册追加到 `feedback/lists/u_void/<册>.jsonl`（文件原有内容不动）。"""
    add: dict[str, list[str]] = {}
    for r in rows:
        vol = _vol(r["key"]) or (r["event"].get("payload") or {}).get("book")
        if not vol:
            raise SystemExit(f"{r['id']}：认不出册号，不知道留档记到哪个文件")
        add.setdefault(f"{U_VOID}{vol}.jsonl", []).append(json.dumps(
            {"kind": "u_void", "book": vol, "stream": stream, "id": r["id"], "key": r["key"], "u": r["u"],
             "reason": reason, "at": at, "by": by, "via": "ruling_void", "event": r["event"]}, ensure_ascii=False))
    out = {}
    for path, lines in add.items():
        old = files.get(path, b"").decode("utf-8")
        if old and not old.endswith("\n"):
            old += "\n"
        out[path] = (old + "\n".join(lines) + "\n").encode("utf-8")
    return out


def kind_table(kind: str) -> str:
    """作废的事件行在哪张表：ctx_ruling 12-15 起在 ctx_ruling 表，confirm 在 events。"""
    return "ctx_ruling" if kind == "ctx_ruling" else "events"


def check_import(ir: dict, n_drop: int, n_files: int, n_audit: int | None = None, table: str = "events") -> None:
    """差分只许：table（events 或 ctx_ruling）删 n_drop 行（加行号挪动），list_rows 增 n_drop 行，source_files 只动这几个文件；别的表不动。"""
    bad = []
    pt = ir.get("per_table") or {}
    n_audit = n_drop if n_audit is None else n_audit        # 留档行数可以多于 events 删行数（text_decision 里的行不在 events）
    for tbl, c in pt.items():
        ins, upd, dele = c.get("insert", 0), c.get("update", 0), c.get("delete", 0)
        if tbl == table:
            if ins or upd or dele != n_drop:
                bad.append(f"{tbl} {c}（应只删 {n_drop} 行）")
        elif tbl == "list_rows":
            if upd or dele or ins != n_audit:
                bad.append(f"{tbl} {c}（应只增 {n_audit} 行留档）")
        elif tbl == "source_files":
            if dele or ins + upd > n_files:
                bad.append(f"{tbl} {c}")
        elif ins or upd or dele:
            bad.append(f"{tbl} {c}")
    for tbl in ((table, "list_rows") if n_drop else ("list_rows",)):
        if tbl not in pt:
            bad.append(f"差分里没有 {tbl}")
    if bad:
        raise SystemExit("差分超出预期，不写：" + "；".join(bad))


def _paths_with_hits(cur, ws: str, keys: list[str], us: list[tuple[str, int]], kind: str = "ctx_ruling",
                     batch: str | None = None) -> list[str]:
    conds, args = [], [ws]
    if keys:
        ph = ", ".join(["%s"] * len(keys))
        conds.append(f"json_extract(raw, '$.target.key') IN ({ph}) OR json_extract(raw, '$.payload.cell') IN ({ph})")
        args += keys + keys
    if us:
        conds.append("json_extract(raw, '$.payload.u') IN (" + ", ".join(["%s"] * len(us)) + ")")
        args += [n for _, n in us]
    tbl = kind_table(kind)
    # ctx_ruling 表没有 kind、batch 列（整张表都是 ctx_ruling）：批名取 raw 里的 batch
    bcol = "batch" if tbl == "events" else "json_extract(raw, '$.batch')"
    ksql = " AND kind = %s" if tbl == "events" else ""
    bsql = ""
    if batch is not None:
        if "~" in batch:                                   # 带 ~ ＝整串精确（直接撤 老批名~basis 只撤补写）
            bsql = f" AND {bcol} = %s"
            args = [ws] + ([kind] if ksql else []) + args[1:] + [batch]
        else:
            bsql = f" AND ({bcol} = %s OR {bcol} LIKE %s)"
            args = [ws] + ([kind] if ksql else []) + args[1:] + [batch, batch + "~%"]
    else:
        args = [ws] + ([kind] if ksql else []) + args[1:]
    cur.execute(f"SELECT DISTINCT src_path FROM {tbl} WHERE ws = %s{ksql} AND (" + " OR ".join(conds) + ")"
                + bsql + " ORDER BY src_path", args)
    paths = [r[0] for r in cur.fetchall()]
    # 同源件（<批>.jsonl 与 <批>~u.jsonl）一起取，删的时候成对删
    more = set()
    for p in paths:
        stem = p[:-len(".jsonl")]
        more.add((stem[:-len(SIB)] if stem.endswith(SIB) else stem + SIB) + ".jsonl")
    return sorted(set(paths) | more)


def _human_exemplars_on(cur, ws: str, ids: list[str], reason: str = "", by: str = "") -> dict:
    """被撤事件挂着的 provenance=human 准入数（借库会把它们当人裁借出去）。evidence.level 明确是 ai 的不数（旧入库口把 AI 事件也标 provenance=human，CV3 12-23 已写回 level=ai、cv 当不独立，GM3 12-28）；没记 level 的照数。有就提示用 `ops.void_retire` 退样本／改挂（上限 20 只列单）。"""
    bases = sorted({str(i).split("~", 1)[0] for i in ids} | set(ids))
    n, samples = 0, []
    for k in range(0, len(bases), 40):
        part = bases[k:k + 40]
        cur.execute("SELECT instance_id FROM glyph_admissions WHERE ws = %s AND (provenance = 'human' OR json_extract(evidence, '$.prov_fix') IS NOT NULL) AND json_extract(evidence, '$.stale') IS NULL AND (json_extract(evidence, '$.level') IS NULL OR json_extract(evidence, '$.level') <> 'ai') AND json_extract(evidence, '$.event') IN ("
                    + ",".join(["%s"] * len(part)) + ")", [ws, *part])
        rows = cur.fetchall()
        n += len(rows)
        samples += [r[0] for r in rows[:5]]
    out = {"n": n, "例": samples[:5]}
    from ..ops.void_retire import classify_reason
    cls = classify_reason(reason, by)
    out["撤因类"] = cls
    if n and cls == "stale":
        out["提示"] = "撤因是切分/页表变了（旧事件对不上现格），不是真撤：不要退样本，按 u／框位换挂到现格新事件"
    elif n:
        out["下一步"] = ("本机 pull 该工作区后：python -m guji_manager.ops.void_retire --ids <被撤事件号,…> --batch <撤销批号> [--apply]"
                      "（同格同字另有有效人裁就改挂，没有才退样本；超过 20 个只列单），再 guji db push --with-glyph")
    return out


def repo_files(repo, kind: str, vols=()) -> dict[str, bytes]:
    """书仓里这类事件的全部 jsonl（``feedback/rulings/`` 或 ``feedback/events/``）、要写留档的册的 u_void 文件、workspace.yaml。"""
    from pathlib import Path
    repo = Path(repo)
    out: dict[str, bytes] = {}
    base = repo / KINDS[kind][0]
    if base.is_dir():
        for f in sorted(base.glob("*.jsonl")):
            out[f.relative_to(repo).as_posix()] = f.read_bytes()
    for v in sorted(vols):
        f = repo / f"{U_VOID}{v}.jsonl"
        if f.is_file():
            out[f.relative_to(repo).as_posix()] = f.read_bytes()
    out["workspace.yaml"] = (repo / "workspace.yaml").read_bytes()
    return out


def _main_git(args, ws: str, repo, id_set, us) -> None:
    """书仓为真源的书：读书仓里的 rulings／events 文件算清单，实删＝改这些文件＋追加 u_void 留档、提交推送。
    text_decision（读者网站的单字决定）按设计留在 D1，撤 confirm 时仍连带撤那一侧。"""
    import os
    import sys
    import time
    from pathlib import Path

    from . import gitmode
    from .importer import APPROVE_VOIDS_ENV

    repo = Path(repo)
    vols = {k.split(":", 1)[0] for k in args.key if ":" in k} | {v for v, _ in us}
    files = repo_files(repo, args.kind, vols)
    p = plan(files, args.key, us, args.char, args.kind, args.batch, ids=id_set)
    if id_set is not None:                                   # 按 id 撤：册从命中的事件里取
        vols = {(r["event"].get("payload") or {}).get("book") or (_vol(r["key"]) or "") for r in p["drop"]} - {""}
        files.update(repo_files(repo, args.kind, vols))
        p = plan(files, args.key, us, args.char, args.kind, args.batch, ids=id_set)
    dec_only: list[dict] = []
    if args.kind == "confirm" and id_set is None:
        pd = plan(decision_files(ws, vols), args.key, us, args.char, "confirm", args.batch)
        have = {r["id"] for r in p["drop"]}
        dec_only = [r for r in pd["drop"] if r["id"] not in have]
        p["unmatched"] = [k for k in p["unmatched"] if k in pd["unmatched"]]
        p["wrong_char"] = p["wrong_char"] + [w for w in pd["wrong_char"] if w not in p["wrong_char"]]
    all_drop = p["drop"] + dec_only
    human = [r for r in all_drop if r["human"]]
    fp = fingerprint(ws, human) if human else None
    approved = bool(human) and (args.approve_voids or os.environ.get(APPROVE_VOIDS_ENV, "")).strip() == fp
    rep = {"ws": ws, "mode": "git", "repo": str(repo), "drop": len(all_drop), "drop_in_events": len(p["drop"]),
           "drop_in_text_decision": len(dec_only), "drop_linked_supplements": sum(1 for r in all_drop if r.get("linked")),
           "unmatched": p["unmatched"], "wrong_char": p["wrong_char"],
           "human": {"n": len(human), "fingerprint": fp, "approved": approved} if human else None,
           "rows": [{k: r.get(k) for k in ("path", "id", "key", "u", "char", "model", "batch", "human", "linked")} for r in all_drop]}
    if human and not approved:
        rep["refused"] = (f"命中 {len(human)} 条人判裁定：缺省只作废模型裁定。清单给用户看、点头后带 --approve-voids {fp} 再跑")
    if all_drop and args.kind == "confirm":
        from .._cv import connect
        orph = orphan_cells(connect().cursor(), ws, all_drop)          # 待审卡／text_decision 按设计留 D1
        if orph:
            rep["无卡孤格"] = {"n": len(orph), "cells": [f"{o['key']}(u{o['u']})" for o in orph[:50]]}
            if args.apply and not args.allow_orphan and not rep.get("refused"):
                rep["refused"] = (f"撤完有 {len(orph)} 格没有开着的待审卡、也没有别的有效裁定（会没人管）：先给它们开卡，或确认另有人管后加 --allow-orphan")
    bulk = bulk_refusal(ws, all_drop, args.confirm_bulk)
    if bulk:
        rep["bulk"] = {"cells": len({r.get("key") for r in all_drop}), "token": bulk_token(ws, all_drop)}
        if args.apply and not rep.get("refused"):
            rep["refused"] = bulk
    dcl = None
    void_ids = sorted(id_set) if id_set is not None else [r["id"] for r in all_drop]
    if args.kind == "confirm" and void_ids and not rep.get("refused"):
        from ..decisions_client import DecisionsClient
        dcl = DecisionsClient()
        rep["decision_void"] = {"matched": dcl.void(ws, ids=void_ids[:5000], dry_run=True).get("matched"), "dry_run": True}
    if all_drop and not rep.get("refused"):
        aud = audit_files(files, all_drop, by=args.by, reason=args.audit_reason,
                          at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), stream=KINDS[args.kind][1])
        changed = {**p["changed"], **aud}
        rep["files"] = sorted(changed)
        if args.apply:
            for path, b in changed.items():
                f = repo / path
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b)
            rep["push"] = gitmode.push(repo, only=sorted(changed), message=f"ruling_void：撤 {len(all_drop)} 条 {args.kind}（{args.by}）：{args.reason[:60]}")
    if dcl is not None and args.apply:
        done = {"matched": 0, "deleted": 0}
        for i in range(0, len(void_ids), 5000):
            j = dcl.void(ws, ids=void_ids[i:i + 5000], dry_run=False, by=args.by, reason=args.reason, ticket=args.ticket, approval=args.approval)
            done["matched"] += j.get("matched", 0)
            done["deleted"] += j.get("deleted", 0)
            if j.get("void_batch"):
                done.setdefault("void_batch", []).append(j["void_batch"])
        rep["decision_void"] = done
        rep["提醒"] = "text_decision 已撤；各机本地 decisions/ 缓存要跑 `guji decision pull <ws> --full` 才会剔掉旧行"
    rep["applied"] = bool(args.apply and (all_drop or void_ids) and not rep.get("refused"))
    json.dump(rep, sys.stdout, ensure_ascii=False, indent=1, default=str)
    print()
    if args.apply and rep.get("refused"):
        raise SystemExit(2)


def main(argv=None) -> None:
    import argparse
    import os
    import sys
    import tempfile
    import time
    from pathlib import Path

    from .._cv import connect, import_scans, scan_files
    from .._cv import materialize_materialize as materialize
    from ..datastore.sqlsource import SqlSource
    from .importer import APPROVE_VOIDS_ENV

    ap = argparse.ArgumentParser(prog="python -m guji_manager.datastore.ruling_void", description=__doc__.splitlines()[0])
    ap.add_argument("--ws", required=True, help="工作区 id（史記 988g3f0wsu）")
    ap.add_argument("--key", action="append", default=[], help="格号（target.key／payload.cell），可多给")
    ap.add_argument("--u", action="append", default=[], help="册:u（如 04:25860），可多给")
    ap.add_argument("--kind", choices=sorted(KINDS), default="ctx_ruling",
                    help="作废哪类事件：ctx_ruling（缺省，文意裁定）｜confirm（落定钉，只限 level=ai；人裁走 --approve-voids）")
    ap.add_argument("--batch", default=None, help="只作废这个批次（`~` 前的根批次名；confirm 类建议必给，防误伤）")
    ap.add_argument("--ids-file", default=None, help="按事件 id 精确撤（仅 --kind confirm）：文件每行一个 id，或 tsv 取 id 列（列 ws 与 --ws 不符的行跳过）；"
                                                      "只撤 events 一侧（text_decision 里已无），不连 ~u 同源件、不按格号连带，同格更晚的人裁留下")
    ap.add_argument("--char", default=None, help="只删裁定字是它的（防选错格）")
    ap.add_argument("--by", required=True, help="谁作废（记进留档）")
    ap.add_argument("--reason", required=True, help="作废原因（记进留档）")
    ap.add_argument("--ticket", default=None, help="删单号（Jira 卡号／批名；实删必给，记进留档，不写会员号）")
    ap.add_argument("--approval", default=None, help="批准出处（谁在哪里同意删，如卡号／消息号；实删必给，不写会员号）")
    ap.add_argument("--approve-voids", default=None, metavar="指纹",
                    help="命中人判裁定时，用户点头后带演练给的指纹才实删（也认环境变量 GUJI_APPROVE_VOIDS）")
    ap.add_argument("--confirm-bulk", default=None, metavar="令牌",
                    help=f"单次超过 {BULK_CELLS} 格时，带演练给的令牌才实删")
    ap.add_argument("--allow-orphan", action="store_true",
                    help="撤完有格没有开着的待审卡、也没有别的有效裁定时，缺省拒做（GM4 12-23）；确认那些格另有人管（或已开卡）才加")
    ap.add_argument("--no-retire-check", action="store_true", help="不查来源库里挂在这些裁定上的人裁刻例（缺省会查并提示怎么退，借库方才不会把已撤的当人裁）")
    ap.add_argument("--apply", action="store_true", help="实删（不加只演练）")
    args = ap.parse_args(argv)
    args.audit_reason = args.reason
    if args.apply:                      # 实删前先核：没有删单号／批准出处不动任何一边（events 留档与 text_decision 都用同一条记录原因，CV0 12-25）
        from ..hard_delete import HardDeleteRefused, record_text
        try:
            args.audit_reason = record_text(args.reason, args.ticket, args.approval)
        except HardDeleteRefused as e:
            raise SystemExit(f"✗ {e}（--ticket 删单号、--approval 批准出处）")
    id_set = None
    if args.ids_file:
        if args.kind != "confirm":
            raise SystemExit("--ids-file 只用于 --kind confirm")
        id_set = set()
        for ln in open(args.ids_file, encoding="utf-8"):
            f = ln.rstrip("\n").split("\t")
            if len(f) >= 3 and f[1] != args.ws:        # 类别 ws id
                continue
            if len(f) == 2 and f[0] != args.ws:        # ws id
                continue
            i = f[-1].strip()
            if i and i not in ("id",):
                id_set.add(i)
        if not id_set:
            raise SystemExit(f"{args.ids_file} 里没有 {args.ws} 的 id")
    elif not args.key and not args.u:
        raise SystemExit("至少给一个 --key 或 --u（或 --ids-file）")
    us = [parse_u(s) for s in args.u]
    ws = args.ws
    from . import gitmode
    repo = gitmode.local_repo(ws)
    if repo is not None:                       # 书仓为真源：作废＝改书仓文件＋留档，提交推送（01-02）
        return _main_git(args, ws, repo, id_set, us)
    conn = connect()
    src = SqlSource(conn)
    if id_set is not None:
        cur = conn.cursor()
        paths, vols = set(), set()
        lst = sorted(id_set)
        for i in range(0, len(lst), 90):
            ph = ", ".join(["%s"] * len(lst[i:i + 90]))
            cur.execute(f"SELECT DISTINCT src_path, book FROM events WHERE ws = %s AND stream = 'events' AND kind = 'confirm' AND id IN ({ph})",
                        [ws, *lst[i:i + 90]])
            for sp, bk in cur.fetchall():
                paths.add(sp)
                if bk:
                    vols.add(bk)
            cur.execute(f"SELECT DISTINCT src_path, book FROM events WHERE ws = %s AND stream = 'events' AND kind = 'confirm' "
                        f"AND json_extract(raw, '$.payload.supplement_of') IN ({ph})", [ws, *lst[i:i + 90]])      # 补依据补写事件所在文件一并取（连带撤）
            for sp, bk in cur.fetchall():
                paths.add(sp)
                if bk:
                    vols.add(bk)
        paths = sorted(paths)
    else:
        paths = _paths_with_hits(conn.cursor(), ws, args.key, us, args.kind, args.batch)
    conn.commit()
    rev = src.status()
    if id_set is None:
        vols = {k.split(":", 1)[0] for k in args.key if ":" in k} | {v for v, _ in us}
    with tempfile.TemporaryDirectory() as tmp:
        if paths or (args.kind == "confirm" and id_set is None):   # 只命中 text_decision 时也要 workspace.yaml 与 u_void 留档（12-15 KeyError）
            materialize(src, ws, tmp, prefixes=("workspace.yaml", *paths, *(f"{U_VOID}{v}.jsonl" for v in sorted(vols))),
                        with_images=False)
        root = Path(tmp)
        files = {f.relative_to(root).as_posix(): f.read_bytes() for f in root.rglob("*") if f.is_file()}
    p = plan(files, args.key, us, args.char, args.kind, args.batch, ids=id_set)
    dec_only: list[dict] = []        # 只在 text_decision 里的（events 里没有同 id 行）：撤 confirm 才有
    if args.kind == "confirm" and id_set is None:
        pd = plan(decision_files(ws, vols), args.key, us, args.char, "confirm", args.batch)
        have = {r["id"] for r in p["drop"]}
        dec_only = [r for r in pd["drop"] if r["id"] not in have]
        p["unmatched"] = [k for k in p["unmatched"] if k in pd["unmatched"]]
        p["wrong_char"] = p["wrong_char"] + [w for w in pd["wrong_char"] if w not in p["wrong_char"]]
    all_drop = p["drop"] + dec_only
    human = [r for r in all_drop if r["human"]]
    fp = fingerprint(ws, human) if human else None
    approved = bool(human) and (args.approve_voids or os.environ.get(APPROVE_VOIDS_ENV, "")).strip() == fp
    rep = {"ws": ws, "rev": rev, "drop": len(all_drop), "drop_in_events": len(p["drop"]), "drop_in_text_decision": len(dec_only),
           "drop_linked_supplements": sum(1 for r in all_drop if r.get("linked")), "unmatched": p["unmatched"], "wrong_char": p["wrong_char"],
           "human": {"n": len(human), "fingerprint": fp, "approved": approved} if human else None,
           "rows": [{k: r.get(k) for k in ("path", "id", "key", "u", "char", "model", "batch", "human", "linked")} for r in all_drop]}
    if human and not approved:
        rep["refused"] = (f"命中 {len(human)} 条人判裁定：缺省只作废模型裁定。清单给用户看、点头后带 --approve-voids {fp} 再跑")
    if all_drop and args.kind == "confirm":
        orph = orphan_cells(conn.cursor(), ws, all_drop)
        if orph:
            rep["无卡孤格"] = {"n": len(orph), "cells": [f"{o['key']}(u{o['u']})" for o in orph[:50]]}
            if args.apply and not args.allow_orphan and not rep.get("refused"):
                rep["refused"] = (f"撤完有 {len(orph)} 格没有开着的待审卡、也没有别的有效裁定（会没人管）：先给它们开卡"
                                  "（guji pending add <册> <格号> --recheck --from-void --expect-u <格号>=<u> --text-id …），"
                                  "或确认另有人管后加 --allow-orphan")
    bulk = bulk_refusal(ws, all_drop, args.confirm_bulk)
    if bulk:
        rep["bulk"] = {"cells": len({r.get("key") for r in all_drop}), "token": bulk_token(ws, all_drop)}
        if args.apply and not rep.get("refused"):
            rep["refused"] = bulk
    dcl = None
    void_ids = sorted(id_set) if id_set is not None else [r["id"] for r in all_drop]
    if args.kind == "confirm" and void_ids and not rep.get("refused"):
        # text_decision 的撤销先演练：演练失败就整体不动（真删仍在 events import 之后）。
        # --ids-file 按给的 id 直接撤新表（events 一侧已先撤掉也行：events 没有的 id 只在新表里找）
        from ..decisions_client import DecisionsClient
        dcl = DecisionsClient()
        dry = dcl.void(ws, ids=void_ids[:5000], dry_run=True)
        rep["decision_void"] = {"matched": dry.get("matched"), "dry_run": True}
    if all_drop and not rep.get("refused"):
        aud = audit_files(files, all_drop, by=args.by, reason=args.audit_reason,
                          at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), stream=KINDS[args.kind][1])
        changed = {**p["changed"], **aud}
        mine = set(changed)
        sc = scan_files([*((k, (lambda b=v: b)) for k, v in changed.items()),
                         ("workspace.yaml", (lambda b=files["workspace.yaml"]: b))], ws)
        sc.ws = ws

        def guard(cur, ws=ws, rev=rev):
            if cur.conn.changes_since(ws, rev):
                raise SystemExit(f"{ws} 在 rev {rev} 之后有新写入；重跑")

        conn.commit()
        dry = import_scans(conn, [sc], label=f"ruling_void:{ws}@{rev}", actor="ruling_void", dry_run=True,
                           source="migrate", guard=guard, allow_delete=True, only_paths=mine)
        rep["import_plan"] = {k: dry.as_dict().get(k) for k in ("per_table", "voids")}
        check_import(rep["import_plan"], len(p["drop"]), len(mine), len(all_drop), kind_table(args.kind))
        if args.apply:
            conn.commit()
            ir = import_scans(conn, [sc], label=f"ruling_void:{ws}@{rev}", actor="ruling_void", dry_run=False,
                              source="migrate", guard=guard, allow_delete=True, only_paths=mine)
            rep["import"] = {k: ir.as_dict()[k] for k in ("import_id", "rev_from", "rev_to", "per_table")}
            if not _wc_changes_since(src, ws, rev, limit=1):
                raise SystemExit(f"{ws}：写完库里没有新变更，写入没生效")
    if dcl is not None and args.apply:
        # events 里同 id 的行上面已随 import 删了（免得补填又搬回来）；这里撤 text_decision 里的行（Worker 硬删）
        done = {"matched": 0, "deleted": 0}
        for i in range(0, len(void_ids), 5000):
            j = dcl.void(ws, ids=void_ids[i:i + 5000], dry_run=False, by=args.by, reason=args.reason, ticket=args.ticket, approval=args.approval)
            done["matched"] += j.get("matched", 0); done["deleted"] += j.get("deleted", 0)
            if j.get("void_batch"):          # Worker 撤销留档的批号（decision_void_log）：--ids-file 只在 text_decision 里的行只有这里有底
                done.setdefault("void_batch", []).append(j["void_batch"])
        rep["decision_void"] = done
        rep["提醒"] = "text_decision 已撤；各机本地 decisions/ 缓存要跑 `guji decision pull <ws> --full` 才会剔掉旧行（增量 pull 剔不掉）"
    rep["applied"] = bool(args.apply and (all_drop or void_ids) and not rep.get("refused"))
    if args.kind == "confirm" and void_ids and not args.no_retire_check and not rep.get("refused"):
        try:
            rep["来源库人裁刻例"] = _human_exemplars_on(conn.cursor(), ws, void_ids[:2000], args.reason, args.by)
        except Exception as exc:      # noqa: BLE001 —— 只是提示，查不出不挡撤销
            rep["来源库人裁刻例"] = {"error": str(exc)[:120]}
    json.dump(rep, sys.stdout, ensure_ascii=False, indent=1, default=str)
    print()
    if args.apply and rep.get("refused"):
        raise SystemExit(2)


if __name__ == "__main__":
    main()


def _wc_changes_since(src, ws, rev, limit=None):
    from guji_manager.datastore.workcopy import changes_since  # 分表兼容（见 workcopy.changes_since）
    return changes_since(src, ws, rev, limit=limit)
