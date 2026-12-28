"""`guji ctx-ruling write`：按「格号＋字」直接写终审文意裁定（group O、prompt_ver ctx-m1）。

没有待裁问（seed_admit 没记 ask）的格，人或对话看图定了字，要写成管线 5c `_vis_ruling_pass` 认的裁定：
键＝前后各 20 字窗口的哈希，窗口按 5c 当时的状态算（`final_review.pack.key_windows`：产物带 `evidence.vis_ctx`
就直接用，否则从终态回推）。原先是 ZM 的会话脚本 `write_ctx_ruling_by_cell.py`（11-20），11-21 收进 manager，
各书同一个口径写键。

输入 tsv（有表头也行，`#` 开头的行跳过）：`格号<TAB>字[<TAB>把握[<TAB>依据[<TAB>看图字[<TAB>看图把握[<TAB>页图sha]]]]]`，把握缺省 high。

第二路（GM3 12-06）：放行要两次独立判断一致且都高把握（AI放行规则第 3 节），ref_ocr_diff 与「推翻机器首选」须看图。
第 5、6 列给**独立看图路**（不看 AI 字的盲看）读出的字与把握：写成 ``ab=[文意字, 看图字]``、``conf_ab``、``ev=["vision"]``，
放行闸按两路核；两路不同字或看图不是 high，``admit_ok=false``。不给第二路的行照旧写，但提示「只有一路」；
加 ``--require-second`` 则没有第二路的行一律 ``admit_ok=false``（gate 记「缺第二路」）。
管线放行还要：子类在 Z/N＋书级 `vis_ruling_ctx_subclasses` 里、裁定字＝整理本字或同属 `ruling_override_groups` 白名单字组。
本命令只写、不替管线判；字≠整理本字的行会提示「越过整理本」。
"""
from __future__ import annotations
from .products_io import RULING_STEP

import argparse
import sys
import time
from pathlib import Path

PROMPT_VER = "ctx-m1"
GROUP = "O"
CONF = ("high", "mid", "low")



def check_events(evs, log) -> list[str]:
    """写前预检（cv #1837 `rulings.validate`，同 `RulingLog.append` 的拒写口径）→ 错误行；旧 cv 没有校验就返回空。"""
    from . import _cv
    try:
        validate = _cv.ruling_validate
        equiv = _cv.load_ver_equiv(Path(log.events_dir) / "ver_equiv.yaml")
    except (AttributeError, ImportError):
        return []
    return [f"{e.payload.get('cell') or e.id}: {m}" for e in evs for m in validate(e.payload or {}, equiv)[0]]


def append_or_exit(log, evs) -> int:
    """`RulingLog.append`，cv 拒写（版本 seed_admit 不认）时不抛栈，打清楚原因并以退出码 2 结束；一条都没写。"""
    from ._cv import BadRequest
    from .u_stamp import stamp_strict
    stamp_strict(evs)  # 盖 u 并核：册有账写不出 u 整批报错（log 不一定是 manager 的守卫子类）
    try:
        return log.append(evs)
    except BadRequest as e:
        print(f"✗ {e}\n  一条都没写。核对 --model／提示词版本；换了版本要先在 <feedback>/rulings/ver_equiv.yaml 登记（cv #1830）。",
              file=sys.stderr)
        raise SystemExit(2) from None

def read_cells(path: Path) -> list[dict]:
    rows = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        f = [x.strip() for x in line.split("\t")]
        if f[0] in ("格号", "cell", "id"):
            continue
        if len(f) < 2 or f[0].count(":") != 3 or not f[1]:
            raise SystemExit(f"第 {n} 行要「格号<TAB>字」：{line!r}")
        conf = f[2] if len(f) > 2 and f[2] else "high"
        if conf not in CONF:
            raise SystemExit(f"第 {n} 行把握 {conf!r} 不在 {CONF}")
        row = {"id": f[0], "char": f[1], "conf": conf, "why": f[3] if len(f) > 3 else ""}
        if len(f) > 4 and f[4]:
            vconf = f[5] if len(f) > 5 and f[5] else "high"
            if vconf not in CONF:
                raise SystemExit(f"第 {n} 行看图把握 {vconf!r} 不在 {CONF}")
            row["vis"], row["vis_conf"] = f[4], vconf
            if len(f) > 6 and f[6]:
                row["vis_sha"] = f[6]      # 第 7 列：看图用的页图 sha（`guji text crops` items.tsv 的「页图sha」）
        rows.append(row)
    return rows


def _has_pack_sigs(book_id: str | None) -> bool:
    """这本书在 ref_coverage.json 里登记了包指纹 packs（0.8.200）；读不出按有（严）。"""
    import json
    try:
        d = json.loads((Path(__file__).parent / "config" / "ref_coverage.json").read_text(encoding="utf-8"))
        return bool(((d.get("books") or {}).get(book_id or "") or {}).get("packs"))
    except (OSError, ValueError, AttributeError):
        return True


def build_events(rows: list[dict], win: dict, *, products=None, skip_pack_check: bool = False, batch: str, subclass: str, model: str, seq0: int = 0,
                 ts: str | None = None, anchors: dict[str, dict] | None = None,
                 human_by: str | None = None, require_second: bool = False, wenyi_2lu: bool = False, policy: dict | None = None) -> tuple[list, list[str]]:
    """→ (事件, 提示)。取不到窗口的格不写。

    ``human_by``（2026-12-01，CV0／GM2 定，同 cv #2412 `RulingStore.put(human_by=)`）：这批字其实是**人**判的
    （快审页点选、人看图核）时给判的人名——事件记 `actor="user"`、`reviewer=<人名>`，payload 记 `level="human"`、
    `by=<人名>`；`model` 照旧填来路。不给＝模型判的：payload 记 `level="ai"`、`by=<model>`（12-01 起，同 cv #2461）。"""
    if human_by:
        from .feedback.levels import is_ai_by
        if is_ai_by(human_by):
            raise SystemExit(f"--human-by 要写点按钮的人的账号，不能是 AI 名：{human_by!r}")
    from ._cv import RULING_KIND, RULING_OTHER, RULING_SOURCE, EventTarget, make_event, ruling_ctx_hash
    evs, notes = [], []
    book_id = None      # 工作区（书）id，用到时才取；取不到按严
    ts = ts or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for r in rows:
        w = win.get(r["id"])
        if w is None:
            notes.append(f"{r['id']} 取不到窗口（产物里没有这格／这页，或格被 excluded），不写")
            continue
        left, right, ref = w
        other = r["char"] == RULING_OTHER
        if ref and r["char"] != ref and not other:
            notes.append(f"{r['id']} 越过整理本（{ref}→{r['char']}）：管线只在两字同属 ruling_override_groups 白名单字组时放")
        why_gate = None
        second = {}
        if wenyi_2lu and not other:
            # 12-13 新口径（AI 不看图）：两路都是文意判断。tsv 第 5、6 列＝第二路文意字与把握（缺省同第一路，表示已由 gate 汇总过两路一致）
            c2, k2 = r.get("vis") or r["char"], r.get("vis_conf") or r["conf"]
            second = {"ab": [r["char"], c2], "conf_ab": [r["conf"], k2], "ev": ["wenyi"]}
        elif r.get("vis"):       # 独立看图路（第二路）：两路都记进裁定，放行闸按两路核
            second = {"ab": [r["char"], r["vis"]], "conf_ab": [r["conf"], r["vis_conf"]], "ev": ["vision"],
                      # 看图结果统一字段（GM3 12-13）：reads＝各路看图读出的字与把握，c／conf＝首路，img_sha＝所看页图；
                      # `collect.vision_dissent` 读它，与 crops 出的图（items.tsv 页图sha）对得上
                      "vis": {"reads": [{"c": r["vis"], "conf": r["vis_conf"]}], "c": r["vis"], "conf": r["vis_conf"],
                              **({"img_sha": r["vis_sha"]} if r.get("vis_sha") else {})}}
        elif not other and not human_by:
            notes.append(f"{r['id']} 只有一路判断（没给看图字）：放行要两次独立判断一致且都高把握")
        if r["conf"] == "high" and not other:
            from .collect import admit_gate, no_ref_seg_cell
            if book_id is None:
                try:
                    from .datastore.packs import _ws_name
                    book_id = _ws_name()
                except BaseException:  # noqa: BLE001 —— 取不到书 id＝不知道有没有参校本，按严
                    book_id = ""
            if products is None and not skip_pack_check and not ref and _has_pack_sigs(book_id):
                raise SystemExit("✗ build_events 没给 products（本机产物根），而这本书的参校覆盖登记带包指纹：没法核指纹。"
                                 "给 products，或明确 skip_pack_check=True（只在不跑放行闸的单元调用里用）")
            why_gate = admit_gate(r["char"], r.get("machine") or "", ref or "", {"conf": r["conf"], "prompt_ver": PROMPT_VER, **second},
                                  ref_coord=r.get("ref_coord") or "", coord_agree=r.get("coord_agree"),
                                  no_ref_seg=bool(r.get("no_ref_seg")) or (not ref and no_ref_seg_cell(book_id, r["id"], products=products)))     # 无参校段（第 24 节）：参校覆盖审计登记 config/ref_coverage.json 给；行里的列只能加严；K 档：coord 数据由 --coord 给
            if why_gate is None and require_second and not second and not human_by:
                why_gate = "缺第二路（没有独立看图路），留人审"
        payload = {"source": RULING_SOURCE, "group": GROUP, "char": None if other else r["char"], "other": other,
                   "conf": r["conf"], "why": (r.get("why") or "")[:60], "model": model, "prompt_ver": PROMPT_VER,
                   "cell": r["id"], "tok": {}, "ctx": {"left": left, "right": right, "hash": ruling_ctx_hash(left, right),
                                                         **({"src": w.src} if getattr(w, "src", None) else {})},
                   "subclass": subclass, "ref": ref or "", "admit_ok": r["conf"] == "high" and not other and why_gate is None,
                   "gate": why_gate or "by_cell",
                   **({"gate_code": "no_ref_seg"} if why_gate and why_gate.startswith("[no_ref_seg]") else {}), **({"machine": r["machine"]} if r.get("machine") else {}), **second}
        from . import prov as _prov      # 12-27 GM3：依据来源、复核状态、当时候选（prov/1，只加不改）
        if human_by:
            _srcs, _by, _blind, _view = [_prov.src("human", None if other else r["char"], indep=True)], "human", False, "image"
        elif wenyi_2lu:
            _srcs, _by, _blind, _view = [_prov.src("wenyi", None if other else r["char"], indep=True, conf=r["conf"])], "model", True, "text"
        elif r.get("vis"):
            _srcs = [_prov.src("wenyi", r["char"], indep=True, conf=r["conf"]), _prov.src("vision", r["vis"], indep=False, conf=r["vis_conf"])]
            _by, _blind, _view = "model", True, "both"
        else:
            _srcs, _by, _blind, _view = [_prov.src("wenyi", None if other else r["char"], indep=True, conf=r["conf"])], "model", None, "text"
        if ref and ref == r["char"]:
            _srcs.append(_prov.src("ref_same", ref, indep=False))
        if r.get("machine") and r.get("machine") == r["char"]:
            _srcs.append(_prov.src("machine_top", r["char"], indep=False))
        payload["prov"] = _prov.build_prov(_srcs, by=_by, blind=_blind, view=_view, paths=len(payload.get("ab") or []) or 1,
                                           cands=[r.get("cand"), r.get("machine"), ref], reviewer=str(human_by) if human_by else None, policy=policy)
        payload.update((anchors or {}).get(r["id"]) or {})      # 格锚点：cells_sha（写裁定这一刻的产物戳）＋ref（裁定键长期方案③）
        if human_by:
            payload["level"], payload["by"] = "human", str(human_by)
        else:       # 模型判的明写 ai（同 cv #2461 `RulingStore.put`：评测口径只读 level=ai／machine，不写就被当来源不明跳过）
            payload["level"], payload["by"] = "ai", str(model)
        seq0 += 1
        evs.append(make_event(batch, seq0, RULING_KIND, EventTarget(step=RULING_STEP, unit="cell", key=r["id"], book=r["id"].split(":")[0]),
                              payload, ts=ts,
                              **({"actor": "user", "reviewer": str(human_by)} if human_by else {"actor": "model"})))
    return evs, notes


NOCHAR_BASIS = "ai_nochar"


def read_nochar_cells(path: Path) -> list[dict]:
    """`--nochar` 的输入：`格号<TAB>依据`（依据可空；有表头、`#` 行跳过）。"""
    rows = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        f = [x.strip() for x in line.split("\t")]
        if f[0] in ("格号", "cell", "id"):
            continue
        if f[0].count(":") != 3:
            raise SystemExit(f"第 {n} 行要「格号<TAB>依据」，格号是 册:页:列:格：{line!r}")
        rows.append({"id": f[0], "why": f[1] if len(f) > 1 else ""})
    return rows


def plan_nochar(rows: list[dict], held: dict, notes_idx: dict[str, dict | None]) -> tuple[list[dict], list[tuple[dict, str]]]:
    """→ (可写, 跳过 [(行, 原因)])。条件（接口定义 3a「判无字」）：这格 ai_notes 已写且 `nochar:true`；格上没有人裁／AI 钉（人裁高于 AI，不盖）；同格不重复。
    ``held``：格号（册:页:列:格，按 u 现格号）→ 现有落定钉事件；``notes_idx``：册 → `collect._notes_index` 结果（None＝读不到，不写）。"""
    from .collect import _has_note
    from .feedback.levels import event_level
    ok, skipped, seen = [], [], set()
    for r in rows:
        cid, book = r["id"], r["id"].split(":")[0]
        if cid in seen:
            skipped.append((r, "同一格重复"))
            continue
        seen.add(cid)
        e = held.get(cid)
        if e is not None:
            skipped.append((r, "已有人裁，不盖" if event_level(e) == "human" else "已有 AI 钉，不盖"))
            continue
        idx = notes_idx.get(book)
        if idx is None:
            skipped.append((r, "读不到这册的 ai_notes（feedback/notes/），不写"))
            continue
        row = idx.get(("cell", cid)) or idx.get(("cell", cid.split(":", 1)[-1]))
        if row is None and not _has_note(idx, book, cid, None):
            skipped.append((r, "缺 ai_notes 行"))
            continue
        if row is not None and row.get("nochar") is not True:
            skipped.append((r, "ai_notes 里这格不是 nochar:true（两次独立判断都判无字才写）"))
            continue
        ok.append({**r, "note_s": (row or {}).get("s") or ""})
    return ok, skipped


def build_nochar_events(rows: list[dict], *, batch: str, model: str, source_rev=None, seq0: int = 0, ts: str | None = None,
                        page_sha=None) -> list:
    """AI 判无字结案事件：`confirm`／`v=nochar_ack`／`level=ai`／`channel=llm`／`basis=ai_nochar`；只结案，不写 □、不删格、不进排除名单（Sheldon 12-06）。"""
    from ._cv import EventTarget, make_event
    from .feedback.majority import STEP
    ts = ts or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    evs = []
    for i, r in enumerate(rows, 1):
        book = r["id"].split(":")[0]
        payload = {"v": "nochar_ack", "level": "ai", "by": str(model), "channel": "llm", "basis": NOCHAR_BASIS,
                   "note": (r.get("why") or r.get("note_s") or "AI 两次独立判断都认为这格没有字")[:80]}
        anchor = {"v": 1, **({"source_rev": source_rev(book)} if source_rev and source_rev(book) is not None else {})}
        ps = page_sha(r["id"]) if page_sha else None          # 本页产物戳串（page_cells_sha）；取不到不带
        if ps:
            anchor["page_sha"] = ps
        evs.append(make_event(batch, seq0 + i, "confirm", EventTarget(step=STEP, unit="cell", key=r["id"], book=book, anchor=anchor),
                              payload, actor="model", ts=ts))
    return evs


def cmd_nochar(a) -> int:
    """`guji ctx-ruling write --nochar`：AI 判无字直接写库标 ai 级（不进网站待审）。默认只写通过检查的格；`--dry-run` 只列。"""
    import os
    if a.workspace:
        os.environ["GUJI_WORKSPACE"] = str(Path(a.workspace).resolve())
    if "nochar" not in a.batch:
        raise SystemExit(f"✗ --nochar 的批次名要带 nochar（如 llm-ctx-20261206-QTW-nochar），好用 ruling_void --batch 批量撤：{a.batch!r}")
    rows = read_nochar_cells(Path(a.cells))
    if not rows:
        print("没有要写的行", file=sys.stderr)
        return 1
    from ._cv import EventLog, feedback_root
    from .collect import _notes_index
    from .feedback.web_votes import latest_human
    log = EventLog(Path(a.ruling_dir).parent if a.ruling_dir and Path(a.ruling_dir).name == "rulings" else (Path(a.ruling_dir) if a.ruling_dir else feedback_root()))
    held = latest_human(log.iter_all(), include_seed=False)
    store = type("S", (), {"log": log})()
    notes_idx = {b: _notes_index(store, b) for b in {r["id"].split(":")[0] for r in rows}}
    ok, skipped = plan_nochar(rows, held, notes_idx)
    print(f"输入 {len(rows)} 格：可写 {len(ok)}，跳过 {len(skipped)}", file=sys.stderr)
    for why, n in __import__("collections").Counter(w for _, w in skipped).most_common():
        print(f"  跳过 {n}：{why}", file=sys.stderr)
    if a.dry_run:
        for r in ok:
            print(f"{r['id']}\tnochar_ack\tai_nochar\t{r.get('why') or r.get('note_s')}")
        print(f"（试跑）批次 {a.batch}；不写 □、不进排除名单；写完每书每波抽 ≥30 格看原图 0 错，出错用 ruling_void --kind confirm --batch {a.batch} 撤", file=sys.stderr)
        return 0
    if not ok:
        return 1
    gate = log._rev_gate()
    _ps = None
    if getattr(a, "products", None):          # 给了产物根才带页状态戳（--nochar 缺省不用产物根：照旧不带）
        from .ruling_anchor import page_sha_of
        _psc: dict = {}
        _ps = lambda cell: page_sha_of(a.products, cell, _psc)  # noqa: E731
    evs = build_nochar_events(ok, batch=a.batch, model=a.model, source_rev=gate.rev, page_sha=_ps)
    from .u_stamp import stamp_strict
    stamp_strict(evs)
    n = log.append(evs)
    print(f"写 {n} 条 → {log.batch_path(a.batch)}；推库：guji db pull、设 GUJI_ACTOR，guji db sync --only feedback/events/{a.batch}.jsonl", file=sys.stderr)
    return 0


def cmd(a) -> int:
    if getattr(a, "nochar", False):
        return cmd_nochar(a)
    if not a.products:
        raise SystemExit("✗ 缺 --products（只有 --nochar 不用产物根）")
    import os
    from .cand_gate import no_env_override
    no_env_override("GUJI_NO_REF_SEG")      # 已取消（12-27）：无参校段由行里的 no_ref_seg 列／参校覆盖审计给
    if a.workspace:
        os.environ["GUJI_WORKSPACE"] = str(Path(a.workspace).resolve())
    if not getattr(a, "human_by", None) and not getattr(a, "dry_run", False):       # 模型判的真写必须有真实模型名；缺 model 不再写出 model=None（GM4 12-27 余项）
        from .release_write_guard import real_model_problem
        _bad = real_model_problem(getattr(a, "model", None), alias_ok=bool(getattr(a, "model_alias", False)))
        if _bad:
            raise SystemExit("✗ ctx-ruling 真写：" + _bad + "（人判的给 --human-by）")
    rows = read_cells(Path(a.cells))
    if not rows:
        print("没有要写的行", file=sys.stderr)
        return 1
    if getattr(a, "coord", None):       # K 档：格号<TAB>coord整理本字<TAB>邻格佐证k<TAB>邻格数n（n 须 4、k≥3，见规则文档第 17 节）
        cm = {}
        for ln in Path(a.coord).read_text(encoding="utf-8").splitlines():
            f = ln.split("\t")
            if len(f) >= 4 and f[0].count(":") == 3 and f[2].isdigit() and f[3].isdigit():
                cm[f[0]] = (f[1], (int(f[2]), int(f[3])))
        for r in rows:
            if r["id"] in cm:
                r["ref_coord"], r["coord_agree"] = cm[r["id"]]
    books = sorted({r["id"].split(":")[0] for r in rows})
    if a.fetch:
        from .ruling_hits import fetch_books
        fetch_books(books, Path(a.products), a.label, a.jobs)
    from .final_review import pack
    sort_fn, _, _, width = pack.default_cv()
    if not getattr(a, "no_auto_coord", False):     # K 档自算（12-13）：--coord 没给的格，由产物里 align_ref 坐标对位与前后各 2 格算 coord 字与 (k, n)
        auto = pack.coord_context(Path(a.products), [r["id"] for r in rows if "coord_agree" not in r], sort_fn)
        for r in rows:
            if r["id"] in auto and "coord_agree" not in r:
                r["ref_coord"], r["coord_agree"] = auto[r["id"]]
    win = pack.key_windows(Path(a.products), [r["id"] for r in rows], sort_fn, width)
    from ._cv import RulingLog
    rd = Path(a.ruling_dir) if a.ruling_dir else None
    log = RulingLog(rd.parent if rd is not None and rd.name == "rulings" else rd) if rd else RulingLog()
    seq0 = max((e.seq for e in log.read(a.batch, raw=True)), default=0)
    anchors: dict[str, dict] = {}
    try:
        from .ruling_anchor import anchor_fields
        for r in rows:
            w = win.get(r["id"])
            parts = r["id"].split(":")
            if w is not None and len(parts) >= 3 and parts[1].isdigit():
                anchors[r["id"]] = anchor_fields(Path(a.products), parts[0], int(parts[1]), w[2])
    except BaseException as e:  # noqa: BLE001 —— 老 cv／取不到切分戳：照旧写，只是没有锚点
        print(f"（没带格锚点：{type(e).__name__}: {str(e)[:100]}）", file=sys.stderr)
        anchors = {}
    evs, notes = build_events(rows, win, products=Path(a.products), batch=a.batch, subclass=a.subclass, model=a.model, seq0=seq0, anchors=anchors,
                             human_by=getattr(a, "human_by", None), require_second=getattr(a, "require_second", False),
                             wenyi_2lu=getattr(a, "wenyi_2lu", False))
    for n in notes:
        print("  " + n, file=sys.stderr)
    bad = check_events(evs, log)
    for m in bad[:20]:
        print(f"  ✗ 拒写（seed_admit 不认）{m}", file=sys.stderr)
    if a.dry_run:
        for e in evs:
            p = e.payload
            print(f"{p['cell']}\t{p['char'] or '其他'}\t{p['conf']}\t{p['ref']}\t{p['ctx']['left']}｜{p['ctx']['right']}")
        print(f"（试跑）可写 {len(evs)}/{len(rows)} 条，批次 {a.batch}"
              + (f"；但有 {len(bad)} 条会被 cv 拒写，真写时整批不落" if bad else ""), file=sys.stderr)
        return 2 if bad else 0
    append_or_exit(log, evs)
    print(f"写 {len(evs)}/{len(rows)} 条 → {log.batch_path(a.batch)}；推库前 guji db pull、设 GUJI_ACTOR，再 guji db sync；"
          "重放 seed_admit 后用 guji rulings-hits 核命中", file=sys.stderr)
    return 0


def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("ctx-ruling", help="按格号＋字写终审文意裁定（ctx-m1，键按 seed_admit 5c 窗口）")
    p.add_argument("action", choices=["write"])
    p.add_argument("--cells", required=True,
                   help="tsv：格号<TAB>字[<TAB>把握[<TAB>依据[<TAB>看图字[<TAB>看图把握]]]]，把握缺省 high；看图字＝独立看图路（盲看）读出的字")
    p.add_argument("--require-second", action="store_true",
                   help="没有第二路（看图字）的行一律 admit_ok=false（gate 记「缺第二路」）；ref_ocr_diff、推翻机器首选的批次建议都加")
    p.add_argument("--wenyi-2lu", action="store_true",
                   help="两路都是文意盲判（3a 新口径，AI 不看图）：第 5、6 列＝第二路文意字与把握（缺省同第一路）；不再提示「只有一路」，裁定记 ev=[wenyi]")
    p.add_argument("--coord", default=None, metavar="TSV",
                   help="K 档（规则文档第 17 节）：格号<TAB>coord整理本字<TAB>邻格佐证k<TAB>邻格数n；不给则写入器自算（产物里 align_ref 坐标对位＋前后各 2 格）；n=4 且 k≥3 才放")
    p.add_argument("--no-auto-coord", action="store_true", help="不自算 K 档 coord_agree（缺省由写入器按 align_ref 坐标对位与前后各 2 格自算；--coord 给的行优先）")
    p.add_argument("--products", default=None, help="产物根（下有 <册>/seed_admit/、<册>/align_ref/）；--nochar 不用")
    p.add_argument("--batch", required=True, help="裁定批次名，如 llm-ctx-20261121-ZM-bycell")
    p.add_argument("--subclass", required=True, help="子类（管线只收 Z、N 与书级 vis_ruling_ctx_subclasses，如殿本 P,D、全唐文 A）")
    p.add_argument("--model-alias", dest="model_alias", action="store_true", help="--model 写的是别名 sonnet／opus／haiku（完整型号未核实）")
    p.add_argument("--model", default=None, help="写进裁定的模型名（模型判的必须真实模型名，如 claude-sonnet-5-5，claude-session 等占位不认；人判的照填来路，如 user-quick-page）")
    p.add_argument("--human-by", default=None, metavar="人名",
                   help="这批字是人判的（快审页点选、人看图核）：记 actor=user、reviewer＝此人、payload.level=human、by＝此人。"
                        "人判的一律带它，别只靠 --model 认人")
    p.add_argument("-w", "--workspace", default=None, help="工作区（定裁定库位置；缺省 GUJI_WORKSPACE）")
    p.add_argument("--ruling-dir", default=None, help="feedback 目录（下有 rulings/；给到 rulings 也行），缺省按工作区")
    p.add_argument("--fetch", action="store_true", help="先取各册产物包，只解 seed_admit、align_ref 到 --products（覆盖）")
    p.add_argument("--label", default=None, help="--fetch 取哪个包标签（缺省各册 main）")
    p.add_argument("--jobs", type=int, default=4, help="--fetch 同时取几册")
    p.add_argument("--nochar", action="store_true",
                   help="AI 判无字模式（12-06）：--cells 改为「格号<TAB>依据」，写 confirm／nochar_ack／level=ai／basis=ai_nochar（结案，不写 □、不进排除名单）；"
                        "要求 ai_notes 已写且 nochar:true、格上无人裁／AI 钉、批次名带 nochar")
    p.add_argument("--dry-run", action="store_true", help="只列窗口与提示，不写")


def _cmd(a) -> None:
    sys.exit(cmd(a))


COMMANDS = {"ctx-ruling": (add_parser, _cmd)}
