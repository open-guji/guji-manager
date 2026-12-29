"""库文一致：字形库每个刻例的字，对它那一格文本里的字，不一样的找出来并处理（2026-11-18，Sheldon 定）。

## 为什么

字形库和文本是同一格的两份记录：库里记「这块图是什么字」，文本（`seed_admit` 产物，换包后进 book-text）记
「这一格显示什么字」。两边各改各的：体检撤库、改标只动库（`glyph_audit`），人裁、重跑只动文本。库改了以后文本要等
那一册下次重跑第 7 步、换包才跟着变，中间没有任何一步核对两边。全唐文 11-17 夜改标 138 例后实测：b2 产物 001–045 册
3.6 万刻例里 158 格两边不一样，其中 83 格是早就不一致、一直没人发现的。

## 比什么

一册一册比：库里 `v2:<册>:…` 的每个刻例，对 `seed_admit` 产物里同一格。两边的字先按书级码位归一
（`BookSpec.canonical_char`，陝／陜、寛／寬 这类不算不一致）再比。不一样的分八类，各有去处：

| 类 | 判据 | 处理（`--apply`） |
|---|---|---|
| `text_stale` 文本过期 | 库例入库时刻晚于这一页产物的写出时刻 | 这一页 `seed_admit` 标失效，`guji rerun --stale` 重算后文本跟上 |
| `shifted` 库图错位 | 库标正是同一列上下邻格的字 | 库图是旧切分的字块、格号整体挪过：机器来路的撤库例（文本不动），人裁来路的只报 |
| `follow_human` 文本是人裁 | 文本通道是人裁，库例是机器来路或更早的人裁 | 库图过字体模板：认成文本的字 → 库例改成文本的字（`glyph_audit relabel`）；不是 → 库例多半挂着旧格号，机器来路的撤、人裁来路的只报 |
| `machine` 两边都是机器 | 文本机器放行，库例机器来路 | 库图过字体模板重新识别：认成文本的字 → 库例改标（仍是机器来路）；认成库标 → 文本可疑，这一格加进待审单复审；都不是 → 也进待审单复审，库例不撤（史記 11-18：这类 13 格库图其实都对，撤了丢好刻例） |
| `human_unapplied` 库是人裁、文本没采信 | 库例人裁来路，文本机器放行了别的字 | 多半是切分变过、人裁落在了别的格上：这一格加进待审单复审，库不动 |
| `orphan` 格没了 | 库例的格在产物里不存在 | 机器来路的撤库例；人裁来路的只报 |
| `pending` 格在待审 | 文本这一格没放行 | 不处理（人裁定了自然一致） |
| `key_drift` 键漂 | 库图与现格字块（同一把归一）墨点交并比 < `DRIFT_IOU`（只对 `follow_human`／`machine`／`human_unapplied` 三类查） | **只报**，不改库不撤例不进待审：图已不是这一格的字，拿文本或字体模板去判它都不成立（12-05 Book B5：46 格里 37 格原标是对的，键漂是根因） |
| `ok` | 归一后同字 | — |

「文本可疑」不直接改文本：改字要么靠人裁、要么靠重跑，这里只把它送到人眼前。

## 怎么触发

- 手动：`guji glyph-db text-check --books 001,002 [--apply] [--report x.json]`（不加 `--apply` 只报告）。
- 自动：`guji pipeline` 整册跑完（`hooks.finished`，在放行格回库之后）对这一册跑一遍。缺省只报告；
  `workspace.yaml` 写 `glyph_lib.text_check: apply` 才动库，写 `false` 关掉；`GUJI_LIB_TEXT_CHECK=0` 临时关。

用法、数字与边界见 `wiki/自动化流程/库文一致.md`。
"""
from __future__ import annotations
import sys

import collections
import datetime
import json
import re
from contextlib import closing
import sqlite3
from pathlib import Path

CATS = ("ok", "pending", "text_stale", "shifted", "follow_human", "machine", "human_unapplied", "orphan", "key_drift")
HUMAN = ("human",)
SAME_GROUP = frozenset("己已巳")     # 同 cv `utils/ji_yi_si.FAMILY`
DRIFT_IOU = 0.25      # 库图与现格字块（同一把归一）墨点交并比低于这个＝键漂；待用 Book 46 格校（12-05，B5）
MARGIN_MIN = 0.03     # 字体模板首位领先次位不到这么多，不凭它改库标（史記 11-18：黄 被认成 簧）


def config(ws_dir: Path | str | None) -> str | None:
    """`workspace.yaml` 的 `glyph_lib.text_check`：`false` → None（关）；`report` → "report"（只报告）；
    没写或 `apply`/`true` → "apply"（缺省，Sheldon 2026-11-18 定：能确定的自动处理，其余进待审）。"""
    import yaml
    y = Path(ws_dir or ".") / "workspace.yaml"
    cfg = (yaml.safe_load(y.read_text(encoding="utf-8")) or {}) if y.exists() else {}
    v = (cfg.get("glyph_lib") or {}).get("text_check", "apply")
    if v is False:
        return None
    if v == "report":
        return "report"
    if v in (None, True, "apply"):
        return "apply"
    raise SystemExit(f"glyph_lib.text_check 只认 false／report／apply，不认 {v!r}")


def lib_rows(db_path: Path | str, book: str) -> dict[str, dict]:
    """库里这一册的刻例：格键（不带 `v2:`，册段是现名）→ {label, provenance, at, via, iid}。

    册改过名（册 yaml `aliases`，殿本 `vol01`→`01`）的库里实例号还挂旧名：现名、旧名都查，格键统一成现名，
    真实实例号记在 `iid`（12-01，同 #1485）。同一格现名、旧名都有时现名那份为准。"""
    from ..feedback.glyph_audit import book_names
    out: dict[str, dict] = {}
    with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as c:
        q = ("SELECT i.instance_id, i.label, a.provenance, a.evidence, a.admitted_at FROM instances i "
             "LEFT JOIN admissions a ON a.instance_id = i.instance_id WHERE i.instance_id LIKE ?")
        for name in reversed(book_names(book)):          # 现名最后查，同格覆盖旧名那份
            for iid, label, prov, ev, at in c.execute(q, (f"v2:{name}:%",)):
                try:
                    e = json.loads(ev) if ev else {}
                except ValueError:
                    e = {}
                key = f"{book}:{iid[len(name) + 4:]}"
                out[key] = {"label": label or "", "provenance": prov or "", "at": at or "",
                            "via": str(e.get("via") or e.get("channel") or e.get("batch") or ""), "iid": iid}
    return out


from ..pair_clf_gate import unaccepted as unaccepted_pair_clf


def _is_human(cell: dict) -> bool:
    return cell.get("channel") == "human" or cell.get("provenance") == "human"


def _lv(cell: dict):
    from ..pin_level import known_level
    return known_level((cell.get("evidence") or {}).get("pin_level"))


def _is_ai_pin(cell: dict, key: str, ai_pins) -> bool:
    from ..pin_level import known_level
    lv = known_level((cell.get("evidence") or {}).get("pin_level"))      # 产物自带 human／ai 优先；没有（含 library）才查名单
    return lv == "ai" or (lv is None and ai_pins is not None and key in ai_pins)


def classify(lib: dict[str, dict], cells: dict[str, dict], canon=None,
             page_at: dict[int, str] | None = None, ai_pins: frozenset[str] | None = None,
             book: str | None = None) -> list[dict]:
    """逐例分类。纯函数。`cells`：格键 → `seed_admit` 格记录；`page_at`：页 → 这一页产物写出时刻（UTC ISO）。
    `ai_pins`（``pin_level.ai_pin_keys``）：产物标 human 的格里属于 AI 钉的不算人裁（按机器格分类）；没给＝分不出，
    标 human 的格照旧归 follow_human，但行里加 ``human_unsplit=True``（可能含 AI 钉）。
    `book`：工作区 id，传给 `pair_clf_gate.unaccepted`（不传＝保守按未验收）。"""
    canon = canon or (lambda c: c)
    page_at = page_at or {}
    rows = []
    for k, r in sorted(lib.items()):
        cell = cells.get(k)
        row = {"key": k, "lib": r["label"], "lib_prov": r["provenance"], "lib_at": r["at"], "lib_via": r["via"]}
        if cell is None:
            row["cat"] = "orphan"
            rows.append(row)
            continue
        ch = cell.get("char") or ""
        row.update(text=ch, channel=cell.get("channel") or "", admit=bool(cell.get("admit")))
        try:
            page = int(k.split(":")[1])
        except (IndexError, ValueError):
            page = -1
        if ch and (canon(ch) == canon(r["label"]) or (ch in SAME_GROUP and r["label"] in SAME_GROUP)):
            row["cat"] = "ok"           # 己／已／巳 字形本就不分，库记刻形、文本记读法，不算不一致
        elif r["at"] and page_at.get(page) and r["at"][:19] > page_at[page][:19]:
            row["cat"] = "text_stale"
        elif not cell.get("admit") or unaccepted_pair_clf(cell, book):
            row["cat"] = "pending"
        elif any(canon((cells.get(n) or {}).get("char") or "") == canon(r["label"]) for n in _neighbors(k)):
            row["cat"] = "shifted"      # 库标正是上下邻格的字：库图是旧切分的字块，格号整体挪过
        elif _is_human(cell) and not _is_ai_pin(cell, k, ai_pins):
            row["cat"] = "follow_human"
            if ai_pins is None and _lv(cell) is None:
                row["human_unsplit"] = True
        elif r["provenance"] in HUMAN:
            row["cat"] = "human_unapplied"
        else:
            row["cat"] = "machine"
        rows.append(row)
    return rows


def decide(row: dict, canon=None, top1: str | None = None, margin: float | None = None) -> str:
    """一例该怎么办 → 动作名。纯函数。`top1`：库图过字体模板的首位字（`machine`、`follow_human` 两类要）。

    `invalidate` 标这一页失效；`relabel` 库例改成文本的字（人裁来路）；`relabel_auto` 改标但保持机器来路；
    `review` 这一格进待审单复审；`evict_review` 撤库例并让这一格回人审；`evict` 只撤库例；`report` 只报；`none` 不动。"""
    canon = canon or (lambda c: c)
    cat = row["cat"]
    if cat in ("ok", "pending"):
        return "none"
    if cat == "key_drift":
        return "report"
    if cat == "text_stale":
        return "invalidate"
    if cat == "shifted":
        return "report" if row["lib_prov"] in HUMAN else "evict"
    if cat == "follow_human":
        if not _single_han(row.get("text")):
            return "report"
        if top1 is not None and canon(top1) != canon(row["text"]):
            # 库图不像人裁的那个字：多半是重切后库例还挂着旧格号（殿本 vol01 15 例），不能拿文本去改它的标
            return "report" if row["lib_prov"] in HUMAN else "evict"
        return "relabel"
    if cat == "human_unapplied":
        return "review"
    if cat == "orphan":
        return "report" if row["lib_prov"] in HUMAN else "evict"
    if top1 is None:
        return "report"
    if canon(top1) == canon(row.get("text") or ""):
        if margin is not None and margin < MARGIN_MIN:
            return "review"             # 模板首位领先太少，不够当改库的证据：送人看
        return "relabel_auto" if _single_han(row.get("text")) else "report"
    return "review"         # 认成库标（文本可疑）或两边都不是（都没佐证）：都送人看，库例不撤


def _single_han(ch: str | None) -> bool:
    return bool(ch) and len(ch) == 1 and ord(ch) >= 0x2E80


def _seed(root: Path, book: str) -> tuple[dict[str, dict], dict[int, str]]:
    cells: dict[str, dict] = {}
    page_at: dict[int, str] = {}
    from ..products_io import decide_dir
    d = decide_dir(root, book)                         # 收尾新旧名并认（cv #2033 改名 char_decide）
    made = _manifest_ts(d / "_manifest.jsonl")
    for f in sorted(d.glob("p*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        pm = d[next(iter(d))]
        try:
            page = int(pm.get("page") or f.stem.lstrip("p"))
        except ValueError:
            continue
        # 这一页是什么时候算的：认 manifest 的 `ts`（没重算的页存包、取包都不变）；没有才退回文件时刻
        # （取包会把文件时刻刷成取包那一刻，史記 11-18 两格因此没判成文本过期）。
        ts = made.get(f.stem) or f.stat().st_mtime
        page_at[page] = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).isoformat()
        for col in pm.get("columns") or []:
            for r in col.get("chars") or []:
                cells[r["id"]] = r
    return cells, page_at


def _manifest_ts(path: Path) -> dict[str, float]:
    out: dict[str, float] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("key") and isinstance(e.get("ts"), (int, float)):
            out[str(e["key"])] = float(e["ts"])       # 后到覆盖
    return out


def _neighbors(key: str) -> list[str]:
    """同一列上下各一格的格键（半格 a／b 保持同侧）。"""
    head, _, slot = key.rpartition(":")
    num = slot.rstrip("ab")
    if not num.lstrip("-").isdigit():
        return []
    return [f"{head}:{int(num) + d}{slot[len(num):]}" for d in (-1, 1)]


class _Top1:
    """库里存的图（已是入库口径）过字体模板，取首位字。"""

    def __init__(self, db_path):
        from .lib_backfill import Verifier
        self.v = Verifier()
        self.db_path = db_path

    def __call__(self, key: str) -> tuple[str, float] | None:
        import cv2
        from .._cv import normalize_patch
        np = self.v.np
        from ..feedback.glyph_audit import db_id_for
        with closing(sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)) as c:
            r = c.execute("SELECT patch_png FROM instances WHERE instance_id=?", (db_id_for(c, key),)).fetchone()
        if not r or not r[0]:
            return None
        img = cv2.imdecode(np.frombuffer(r[0], np.uint8), cv2.IMREAD_GRAYSCALE)
        if img is None:
            return None
        q = np.asarray(self.v.cnn.embed([normalize_patch(img)]), dtype=np.float32)[0]
        sc = self.v.mat @ (q / (np.linalg.norm(q) + 1e-9))
        o = np.argsort(-sc)[:2]
        return self.v.names[int(o[0])], round(float(sc[o[0]] - sc[o[1]]), 4)


def _probe_key_map(probe_keys, books: list[str]) -> dict[str, list[str]]:
    """探针键 → 本次 run 的册现名写法：册段（首段）复用 jobs.book_check.resolve_name 映射
    （数字按数值并，不唯一或没有就原样）。返回 {映射后键: [调用方原写法…]}；
    01:x 与 1:x 同时给时映射后是同一格，报告里两个原写法都记同一个值。"""
    from ..jobs.book_check import resolve_name
    out: dict[str, list[str]] = {}
    for k in sorted(probe_keys or ()):
        seg, sep, rest = re.sub(r"^v\d+:", "", k).partition(":")
        name, _ = resolve_name(seg, [(b, []) for b in books])
        out.setdefault((name or seg) + sep + rest, []).append(k)
    return out


def drift_iou(lib_png: bytes | None, cell_img) -> float | None:
    """库里存的图（canonical）与现格字块各过 `normalize_patch`，墨点交并比；任一边读不出返回 None（当没漂，不凭空判漂）。"""
    if not lib_png or cell_img is None:
        return None
    import cv2
    import numpy as np
    from .._cv import normalize_patch, to_canonical
    a = cv2.imdecode(np.frombuffer(lib_png, np.uint8), cv2.IMREAD_GRAYSCALE)
    if a is None:
        return None
    x = normalize_patch(a) > 0
    y = normalize_patch(to_canonical(cell_img)) > 0      # cell_img：binarize_page 后的现格字块，与入库同口径
    u = int((x | y).sum())
    return None if u == 0 else round(int((x & y).sum()) / u, 4)


def _cell_img_provider(root: Path, book: str):
    """现格字块（`cell_shrink` 的 `patch_key` → `char_patch` 图 → `binarize_page`，同入库口径）：格记录 → 图｜None。
    取不到（缺原图、缺缓存、没这格）都返回 None，调用方当没漂。"""
    from .._cv import ImageCache, ProductStore, RunContext, binarize_page, load_book
    from .lib_backfill import _seed_cells
    cs = _seed_cells(root, book, "cell_shrink")
    ctx = RunContext(load_book(book), ProductStore(), ImageCache(), log=lambda *_: None)

    def get(cell: dict):
        pk = (cs.get(cell.get("id")) or {}).get("patch_key")
        try:
            img = ctx.image("char_patch", pk) if pk else None
            return None if img is None else binarize_page(img, edge_margin=0)
        except Exception:      # noqa: BLE001
            return None
    return get


def _lib_png(dbp, key: str) -> bytes | None:
    from ..feedback.glyph_audit import db_id_for
    with closing(sqlite3.connect(f"file:{dbp}?mode=ro", uri=True)) as c:
        r = c.execute("SELECT patch_png FROM instances WHERE instance_id=?", (db_id_for(c, key),)).fetchone()
    return r[0] if r else None


def run(books: list[str], *, apply: bool = False, batch: str | None = None, top1=None, log=None,
        report: str | None = None, products: Path | str | None = None, cell_img="auto",
        probe_keys: set[str] | None = None) -> dict:
    """对 `books` 各册比一遍，（`apply` 时）按 `decide` 处理。返回报告。"""
    from .._cv import glyph_db_path, load_book, products_root
    say = log or (lambda *_: None)
    if probe_keys and apply:
        raise SystemExit("✗ --probe-keys 只用来量 drift_iou 校阈值，不能和 --apply 一起给（校阈值阶段不写库）")
    if apply:
        from .lib_backfill import apply_problem
        bad = apply_problem()
        if bad:
            raise SystemExit("✗ 库文一致没处理：" + bad)
    dbp = glyph_db_path()
    root = Path(products) if products else products_root()
    stat: collections.Counter = collections.Counter()
    acts: collections.Counter = collections.Counter()
    todo: list[dict] = []
    skipped: list[str] = []
    pk_map = _probe_key_map(probe_keys, books)
    probe: dict[str, float | None] = {}      # probe_keys 里的格：不管哪一类，都量一下库图与现格字块的 drift_iou（只量不改类，校阈值用）
    from ..pin_level import workspace_ai_pins
    ai_pins = workspace_ai_pins()           # 产物标 human 的格里哪些是 AI 钉；取不到＝None＝分不出（行里标 human_unsplit）
    for b in books:
        cells, page_at = _seed(root, b)
        if not cells:
            skipped.append(b)
            continue
        canon = load_book(b).canonical_char
        try:
            get_img = _cell_img_provider(root, b) if cell_img == "auto" else cell_img
        except Exception as e:      # noqa: BLE001 —— 取不到现格图就不查键漂（和旧行为一样），报在日志里
            say(f"  {b}: 现格字块取不到，不查键漂（{type(e).__name__}: {e}）")
            get_img = None
        rows = classify(lib_rows(dbp, b), cells, canon, page_at, ai_pins)
        for r in rows:
            stat[r["cat"]] += 1
            if pk_map and r["key"] in pk_map:
                try:
                    val = (drift_iou(_lib_png(dbp, r["key"]), get_img(cells[r["key"]]))
                           if get_img is not None and r["key"] in cells else None)
                    for ok in pk_map[r["key"]]:
                        probe[ok] = val
                except Exception as e:      # noqa: BLE001 —— 一格量不出不拖垮整批，记 None
                    say(f"  {r['key']}: drift 探针失败（{type(e).__name__}: {e}）")
                    for ok in pk_map[r["key"]]:
                        probe[ok] = None
            if r["cat"] in ("ok", "pending"):
                continue
            t = mg = None
            if r["cat"] in ("machine", "follow_human", "human_unapplied") and get_img is not None:
                iou = drift_iou(_lib_png(dbp, r["key"]), get_img(cells[r["key"]]))
                r["drift_iou"] = iou
                if iou is not None and iou < DRIFT_IOU:
                    stat[r["cat"]] -= 1
                    r["cat"] = "key_drift"
                    stat["key_drift"] += 1
            if r["cat"] in ("machine", "follow_human"):
                top1 = top1 or _Top1(dbp)
                got = top1(r["key"])
                t, mg = got if isinstance(got, tuple) else (got, None)
                r["tpl_top1"], r["tpl_margin"] = t, mg
            r["action"] = decide(r, canon, t, mg if r["cat"] == "machine" else None)
            acts[r["action"]] += 1
            todo.append(r)
        say(f"  {b}: 刻例 {len(rows)}，不一致 {sum(1 for r in rows if r['cat'] not in ('ok', 'pending'))}")
    batch = batch or f"lib-text-check-{datetime.date.today():%Y%m%d}"
    rep = {"db": str(dbp), "books": books, "skipped_no_product": skipped, "batch": batch, "apply": apply,
           "stat": dict(stat), "actions": dict(acts), "rows": todo}
    if probe_keys:
        rep["drift_probe"] = {k: probe.get(k) for k in sorted(probe_keys)}
        rep["drift_probe_note"] = "只量不改类：库图与现格字块的墨点交并比；None＝取不到现格字块、或这格不在库／产物里"
    if apply and todo:
        rep["applied"] = _apply(todo, batch, dbp)
    if report:
        Path(report).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep


def _apply(todo: list[dict], batch: str, dbp) -> dict:
    from .._cv import EventLog, EventTarget, ProductStore, export_store, glyph_store_path, make_event, page_key
    from .._cv import GlyphDB
    from ..feedback.glyph_audit import glyph_audit
    done: collections.Counter = collections.Counter()
    from ..feedback.glyph_audit import db_id_for
    elog = EventLog()
    base = elog.latest_seq(batch)
    evs = []
    src = "库文一致"
    ro = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True)
    for r in todo:
        a, k = r["action"], r["key"]
        bk = k.split(":")[0]
        iid = db_id_for(ro, k) if a in ("relabel", "relabel_auto", "evict", "evict_review") else f"v2:{k}"
        tgt = EventTarget(step="glyph_audit", unit="cell", key=iid, book=bk)
        if a == "relabel":
            p = {"v": "relabel", "char": r["text"], "instance_id": iid, "char_self": r["lib"],
                 "source": f"{src}:文本是人裁"}
        elif a == "relabel_auto":
            p = {"v": "relabel", "char": r["text"], "instance_id": iid, "char_self": r["lib"],
                 "provenance": "auto", "tpl_top1": r.get("tpl_top1"), "source": f"{src}:字体模板认成文本的字"}
        elif a in ("evict", "evict_review"):
            p = {"v": "evict", "instance_id": iid, "char_self": r["lib"],
                 "source": f"{src}:" + ({"shifted": "库图错位（旧切分）", "follow_human": "库图不像人裁的字（疑似旧格号）"}.get(r["cat"], "格已不在") if a == "evict" else "库标与文本都不被字体模板支持")}
            if a == "evict_review":
                p["review"] = True
        else:
            continue
        evs.append(make_event(batch, base + len(evs) + 1, "glyph_audit", tgt, p, actor="model"))
    ro.close()
    if evs:
        elog.append(evs)
        res = glyph_audit([(e, None) for e in evs], db_path=str(dbp))
        elog.mark_consumed("glyph_audit", evs, note="库文一致：已直接处理")
        done["lib_events"] = len(evs)
        done["lib_errors"] = len(res.errors)
        db = GlyphDB(str(dbp))
        try:
            export_store(db, glyph_store_path())
        finally:
            db.close()
    st = ProductStore()
    pages = {(r["key"].split(":")[0], int(r["key"].split(":")[1])) for r in todo if r["action"] == "invalidate"}
    for bk, pg in sorted(pages):
        from ..products_io import DECIDE_STEPS
        hit = [st.manifest(bk, s).invalidate(page_key(pg), "库文一致：库例晚于产物") for s in DECIDE_STEPS]   # 两名都失效
        done["invalidated_pages"] += bool(any(hit))
    done["review_added"] = _to_review([r for r in todo if r["action"] == "review"])
    return dict(done)


def _to_review(rows: list[dict]) -> int:
    """把格加进待审单当复审格（库不动、文本不动，等人看）。待审单真源在数据目录，随 `guji db sync` 推。"""
    if not rows:
        return 0
    import os
    from .._cv import chapter_of, data_root, workspace_root
    from ..review import pending_items as P
    ws = Path(workspace_root())
    data = Path(data_root(ws) or ws)
    from ..online_lists import ident
    by = os.environ.get("GUJI_ACTOR", "") or "lib_text_check"
    n = 0
    by_book: dict[str, list[dict]] = collections.defaultdict(list)
    for r in rows:
        by_book[r["key"].split(":")[0]].append(r)
    for bk, rs in by_book.items():
        chapter = chapter_of(bk, None)
        text_id = ident(bk, str(ws))[0] or P.text_id_of_ws(ws)
        if not chapter or not text_id:          # 推不出 10 位书 id 就不写（免得落到 pending//… 或错目录）
            continue
        store = P.ItemStore.open(data, text_id, chapter)
        for r in rs:
            cell = r["key"].split(":", 1)[1]
            note = (f"字形库这一格记的是「{r['lib']}」（{'人裁' if r['lib_prov'] in HUMAN else '机器'}），"
                    f"文本是「{r.get('text', '')}」，请看图定")
            try:
                store.add(cell, {"recheck": True, "recheck_origin": "special_ask", "recheck_intent": "ask_again", "note": note},
                          by=by, why="库文一致", src="script:lib_text_check", u=r.get("u"))
                n += 1
            except P.ReopenRefused as e:       # 这格已有人答过又没重开理由：只跳过这张，报数（0.8.199，条目写入层默认检查）
                print(f"  跳过（已有人答过）：{e}", file=sys.stderr)
                continue
            except (KeyError, ValueError):
                continue
        store.save()
    return n


def summary(rep: dict) -> str:
    s, a = rep["stat"], rep["actions"]
    total = sum(s.values())
    bad = total - s.get("ok", 0) - s.get("pending", 0)
    names = {"invalidate": "标失效待重算", "relabel": "库跟人裁改标", "relabel_auto": "库按重新识别改标",
             "review": "进待审复审", "evict_review": "撤库例并回人审", "evict": "撤无格库例", "report": "只报"}
    parts = "、".join(f"{names[k]} {v}" for k, v in a.items() if v and k in names)
    return f"刻例 {total}，库文不一致 {bad}" + (f"（{parts}）" if parts else "")


def auto_check(args, eng, steps: list[str]) -> None:
    """`hooks.finished`：整册跑完，对这一册比一遍。缺省自动处理（`glyph_lib.text_check: report` 只报告）；
    这台机器不该改库时（借库跑批、部分副本、本机库比账本旧，同放行格回库的护栏）退回只报告。"""
    import os
    if os.environ.get("GUJI_LIB_TEXT_CHECK", "1") == "0":
        return
    from ..products_io import is_decide_step
    if str(getattr(args, "pages", "")) != "all" or not any(is_decide_step(s) for s in steps):
        return
    book = eng.book.id
    try:
        from .._cv import workspace_root
        mode = config(workspace_root())
        if mode is None:
            return
        if mode == "apply":
            from .lib_backfill import apply_problem
            why = apply_problem()
            if why:
                print(f"  ⚠ 库文一致 {book}：这台机器不处理、只报告（{why}）")
                mode = "report"
        rep = run([book], apply=(mode == "apply"))
        bad = sum(v for k, v in rep["stat"].items() if k not in ("ok", "pending"))
        if bad:
            print(f"  {'✓' if mode == 'apply' else '⚠'} 库文一致 {book}：{summary(rep)}"
                  + ("" if mode == "apply" else f"；处理：guji glyph-db text-check --books {book} --apply"))
    except BaseException as e:     # noqa: BLE001 —— 核对失败不算跑批失败
        if isinstance(e, KeyboardInterrupt):
            raise
        print(f"  ⚠ 库文一致没跑成（{e}）：手动 guji glyph-db text-check --books {book}")
