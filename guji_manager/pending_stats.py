#!/usr/bin/env python3
"""全部待审格分类统计（A31，2026-10-28，sheldon「把统计待审并分类规范化、脚本化、直接查库」）。

只查中心库，不下产物包、不拉原图，全套 99 册约 5 秒：
  - 待审条目（11-28 起）：`pending_current` 表 open 条目，卡片字段在 `raw.doc`（成因码、ref、lib_top…），扣掉已有落定事件的格；`--legacy-files` 才读已撤的整张单 `files` 表 `feedback/lists/proofing/<文本号>/<册号>.pending.json`；`--from-dir` 离线读 `<册号>.pending.json`（可存网站 /api/pending 返回）
  - 全册格数：`progress.volume.cells_total`（算人审率）
  - 码位表：`files` 表 `config/codepoints.yaml`（判「码位已定」）
分类规则见 `guji_manager/taxonomy.py`，跟进方与口径见 `doc/参考/待审原因/待审分类规范.md`。

  guji-manager pending-stats --out /tmp/ps                 # 全套，写 report.md／cells.tsv／summary.json
  guji-manager pending-stats --vols 20-50 --out /tmp/ps
  guji-manager pending-stats --out /tmp/ps --prev old/summary.json   # 括号里写与上一份的增减
  guji-manager pending-stats --from-dir lists/ --out /tmp/ps        # 离线：目录里放 <册号>.pending.json

非正文页（册配置 `page_kinds` 的 roster 职名页、table 表格页、cover 书衣，及老写法 `row_segment.roster_pages`、
`border_detect_gate.table_pages`）的待审格单列「非正文」，不进待审数和人审率（cv 只优化正文，指标正文与非正文分开报；11-04 SJ 史記职名页）。
全册格数分母仍是 `progress.volume.cells_total`（含非正文页，库里没有分页格数），所以正文人审率略偏低。

混用字组（12-04，混用字组规则 v3 第 5.6／10.3 节，Book 派 GM2）单列两栏，都**不**算字形线欠账：
  - 「文意待审」：还开着、字落在本书不出看图页的文意字组（cv `wenyi_groups_for(book, series)` 里 `human_page` 为 false，
    如己已巳、日曰、未末，文渊阁系列加戍戌）的格。已含在待审数里，只是单列出来。给 `--book`／`--series` 按书取组（全唐文日曰覆盖等），
    不给只用全书通用组；cv 早于 #2613 时退回旧读口 `wenyi_groups()`。
  - 「文意多数票（低置信）」：GM4 按 v3 写的多数票落定事件（confirm，`payload.release=majority`）落定的格，按 u（无 u 按格号）去重；
    这些格已不在待审里，只计数，不进待审数、人审率、放行数和金标。
    **算 4b 门槛净降幅（Book 12-05）**：多数票落定的格不算待审下降——比 `n_net`（＝待审数＋多数票落定数），前后两轮同口径；
    带 `--prev` 时报告里直接写出这一行。GM4 事件没落库前这一栏是 0。`--from-dir` 离线时不读事件，记「—」。

「ai 级无字」（12-06，manager doc/3-文意与知识/AI放行规则.md「AI 判无字」，#1959）：AI 两次独立判断都认不出字、直接写的
`kind=confirm`、`payload.v=nochar_ack`、`payload.level=ai`、`payload.basis=ai_nochar` 事件结案的格，按 u（无 u 按格号）去重单列。
这些格已不在待审里，**不算人审欠账、不进待审数、人审率、放行数和覆盖率**，也不进 `n_net`；只计数，供 GM2 每周补空位钉对数。
人在网站点的无字（level=human 的 nochar_ack）不在这一栏；AI 判无字之后同格最新人裁给了字的，也剔除（GM2 12-06）。`--from-dir` 离线时记「—」。

统计的是「线上单」，不是 ★main 包：单子落后于 main 包时数字也落后（报告里列了每册单子的版本和时间，落后的先重出单）。
连库：中心库（D1）经 Worker，要 GUJI_DATA_TOKEN（2026-11-18 起）。
过渡期直接 import open_guji_cv 的 datastore.connect、groups.registry（用户 10-27 允许），装了 cv 才能跑；离线 `--from-dir` 且待审单自带 `grp` 时不需要。
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Iterable

from . import book_prompt, diagnose
from . import volkey
from .volkey import label_key
from .taxonomy import BIG, FIX, SUBS, _c, _grp_id, _ref, _tok, cause_of, cell_pos, classify, conc_tag

DEFAULT_WS, DEFAULT_TEXT = "96mid1ogzk", "96mid1ogzk"


def parse_vols(spec: str | None) -> set[int] | None:
    """`--vols 20-50,56`：认 `vol08`、`08`、`8`、`01-09`、全角逗号（走 `volkey`，不再 `int()` 直转）。"""
    if not spec:
        return None
    out: set[int] = set()
    for key in volkey.parse_vol_spec(spec):
        out.add(int(volkey.label_key(key)))
    return out


#: 非正文页型 → 老写法 (Step, 参数)
NONBODY_KINDS = {"roster": ("row_segment", "roster_pages"), "table": ("border_detect_gate", "table_pages"),
                 "cover": ("border_detect_gate", "cover_pages")}


def _expand_pages(spec) -> set[str]:
    out: set[str] = set()
    for x in spec if isinstance(spec, (list, tuple)) else [spec]:
        if isinstance(x, bool) or x is None:
            continue
        for part in str(x).split(","):
            part = part.strip()
            if not part:
                continue
            a, _, b = part.partition("-")
            out |= {str(i) for i in range(int(a), int(b or a) + 1)}
    return out


def vol_key(s: str | int) -> str:
    """册号按数值作键（1、01、001、vol01 同一册；用户 11-27 册号位数统一，迁移前后新旧位数并存）。
    宽比较口径（`volkey.label_key`）；以前是 `str(int(s))`，遇 `vol01` 这类带前缀的会抛 ValueError。"""
    return label_key(s)


def _nonbody_for(nonbody: dict | None, vol: str, digits: str | None) -> dict:
    """册的非正文页表：先认字面，再按数值（键可能是 001、01、1）。"""
    nonbody = nonbody or {}
    if vol in nonbody:
        return nonbody[vol] or {}
    if digits is None:
        return {}
    n = int(digits)
    return next((v for k, v in nonbody.items() if str(k).isdigit() and int(k) == n), None) or {}


def nonbody_of_yaml(raw: str) -> dict[str, str]:
    """册 yaml 原文 → {页号: 页型}（只收非正文页型 roster／table／cover；page_layout 与旧写法都认）。"""
    import yaml
    from .page_kinds_of import kinds_of
    d = yaml.safe_load(raw) or {}
    pk, params = kinds_of(d), d.get("params") or {}
    out: dict[str, str] = {}
    for kind, (step, key) in NONBODY_KINDS.items():
        for spec in (pk.get(kind), (params.get(step) or {}).get(key)):
            if spec:
                out.update({pg: kind for pg in _expand_pages(spec)})
    return out


def load_nonbody(ws: str) -> dict[str, dict[str, str]]:
    """中心库 `books` 表的册 yaml 原文 → {册号(去前导零，`vol_key`): {页号: 页型}}。"""
    from ._cv import connect
    with connect() as con:
        cur = con.cursor()
        cur.execute("select src_path, raw from books where ws=%s", (ws,))
        rows = cur.fetchall()
    out = {}
    for path, raw in rows:
        m = re.findall(r"\d+", Path(path).stem)
        if m and raw:
            nb = nonbody_of_yaml(raw)
            if nb:
                out[vol_key(m[-1])] = nb
    return out


L3_MISSING = f"文意 L3 未运行：{book_prompt.MISSING}（char_decide 会静默跳过所有文意组，待审偏高）"


def has_book_prompt(ws: str) -> bool:
    """中心库里本书的提示词有没有书名可填（文件，或每一册钉的 cv 都会自动取书名）；没有则文意 L3 一格都不问。"""
    from ._cv import connect
    with connect() as con:
        cur = con.cursor()
        cur.execute("select src_path, raw from files where ws=%s and src_path in (%s, 'config/book_defaults.yaml')", (ws, book_prompt.FILE))
        files = dict(cur.fetchall())
        if book_prompt.FILE in files or not book_prompt.has_title(files.get("config/book_defaults.yaml") or ""):
            return book_prompt.FILE in files
        cur.execute("select raw from books where ws=%s", (ws,))
        pins = [book_prompt.cv_pin(str(r[0] or "")) for r in cur.fetchall()]
        return bool(pins) and all(book_prompt.ok(False, files["config/book_defaults.yaml"], v) for v in pins)


def _recheck_histories(conn, ws: str, ids: list) -> dict[str, list[dict]]:
    """复审条目的全部版本（`pending_items` 每个版本一行，按 src_line 升序）→ {条目 id: [{state, at, doc:{recheck}}…]}，
    给 `settle_sync.plan(histories=)` 算复审开出时刻；没传时会拿当前版本的 `at`（更晚），和网站现算不一致。"""
    out: dict[str, list[dict]] = {}
    ids = [i for i in dict.fromkeys(ids) if i]
    for k in range(0, len(ids), 300):
        rows = conn.execute("SELECT item_id, state, at, json_extract(raw, '$.doc.recheck') FROM pending_items "
                            "WHERE ws = ? AND item_id IN (SELECT value FROM json_each(?)) ORDER BY item_id, src_line",
                            (ws, json.dumps(ids[k:k + 300]))).fetchall()
        for iid, state, at, rc in rows:
            out.setdefault(iid, []).append({"id": iid, "state": state, "at": at, "doc": {"recheck": bool(rc)}})
    return out


def load_items(ws: str, text: str, vols: set[int] | None, settled: bool = True, conn=None) -> dict:
    """待审条目表（`pending_live`，没有时退回视图 `pending_current`；state=open）→ {册号三位: {"cells": [卡片…]}}。11-28 整张单撤后的现行取数口。

    卡片＝条目 `raw.doc`（网站卡片字段：pending_reason、ref、lib_top、ctx…）＋ `cell`、`u`、`id`；
    `settled`（缺省开）按 `guji pending-settle` 同口径扣掉已有落定事件的格——＝网站 `/api/pending` 的 `cells`。关掉＝库里全部 open 条目。
    `conn` 给了就用它（`guji-manager api` 传只读连接），不给就照连库配置自己连。"""
    if conn is None:
        from . import dbconfig
        from .datastore.connect import connect
        dbconfig.apply_env()
        conn = connect()
    from .review.pending_items import live_table
    rows = conn.execute(f"SELECT item_id, ver, vol, cell, state, at, raw FROM {live_table(conn)} "
                        "WHERE ws = ? AND book = ? AND state = 'open'", (ws, text)).fetchall()
    items = []
    for iid, ver, vol, cell, state, at, raw in rows:
        m = re.findall(r"\d+", str(vol))
        if not m or not cell or (vols is not None and int(m[-1]) not in vols):
            continue
        r = json.loads(raw) if isinstance(raw, str) else (raw or {})
        items.append({"id": iid, "ver": ver, "_vol": f"{int(m[-1]):03d}", "vol": vol, "cell": cell, "state": state, "at": at,
                      "u": r.get("u"), "doc": r.get("doc") or {}})
    if settled and items:
        from .review import settle_sync as S
        evs = S.load_events(conn, ws, [it["u"] for it in items if it["u"] is not None])
        hist = _recheck_histories(conn, ws, [it["id"] for it in items if (it["doc"] or {}).get("recheck")])
        gone = {x["item"]["id"] for x in S.plan(items, evs, hist)}      # 复审条目要全部版本才知道「复审开出时刻」（网站 pendingdoc 同口径，GM4 12-05）
        items = [it for it in items if it["id"] not in gone]
    lists: dict = {}
    for it in items:
        lists.setdefault(it["_vol"], {"cells": []})["cells"].append({**it["doc"], "cell": it["cell"], "u": it["u"], "id": it["id"], "ver": it["ver"]})
    return lists


def load_db(ws: str, text: str, vols: set[int] | None, legacy_files: bool = False, settled: bool = True):
    """→ (lists {册号: doc}, cells_total {册号: n}, codepoints {另一码位: 本书码位})。
    待审单默认读条目表（`load_items`）；`legacy_files` 读已撤的整张单 files 表（11-28 起新出的单没有，只剩历史快照）。"""
    from ._cv import connect
    lists = {} if legacy_files else load_items(ws, text, vols, settled)
    with connect() as con:
        cur = con.cursor()
        if legacy_files:
            cur.execute("select src_path, doc, raw from files where ws=%s and src_path like %s", (ws, f"feedback/lists/proofing/{text}/%.pending.json"))
            for p, d, raw in cur.fetchall():
                d = d if d is not None else raw   # 11-26：新写入的文件只有 raw，doc 为空
                n = _vol_of_name(Path(p).name)
                if n is not None and (vols is None or int(n) in vols):
                    lists[n] = d if isinstance(d, dict) else json.loads(d)
        cur.execute("select vol, cells_total from progress.volume where book_id=%s", (text,))
        total = {v: int(t) for v, t in cur.fetchall() if t}
        cur.execute("select raw from files where ws=%s and src_path='config/codepoints.yaml'", (ws,))
        row = cur.fetchone()
    cp: dict = {}
    if row:
        import yaml
        cp = (yaml.safe_load(row[0]) or {}).get("codepoints") or {}
    return lists, total, cp


def _vol_of_name(name: str) -> str | None:
    """``<册号>.pending.json`` → 3 位册号键（同 ``load_items``）。册号位数各书不同（朱楓林集 ``1``、殿本 ``01``、全唐文 ``001``），
    不能取前 3 个字符（11-30：``1.pending.json`` 报 ValueError）。"""
    m = re.findall(r"\d+", name[:-len(".pending.json")] if name.endswith(".pending.json") else name)
    return f"{int(m[-1]):03d}" if m else None


def load_dir(path: Path, vols: set[int] | None):
    lists = {}
    for f in sorted(path.glob("*.pending.json")):
        n = _vol_of_name(f.name)
        if n is not None and (vols is None or int(n) in vols):
            lists[n] = json.loads(f.read_text(encoding="utf-8"))
    return lists, {}, {}


#: 文意多数票事件的认法（混用字组 v3 第 10 节；GM4 写，字段名与 GM4 对过再改这里）
MAJORITY_KEY, MAJORITY_VAL = "release", "majority"

# 12-22 GM4：加 level='ai' 走 text_decision_ws_level 索引（原来只用 ws，每次读该 ws 的整张表；全唐文／汉书的多数票行都在 ai 级，
# 汉书 994／全唐文 198 行改前改后集合逐行一致，其余书 0 行）。多数票是 AI 级放行，不会出现在别的级别。
# 12-12 起读 text_decision（老 events 的 confirm 已回填）：payload 里没搬进专列的键（release、group、basis…）在 extra 顶层
_MAJ_SQL = f"""SELECT e.u, COALESCE(json_extract(e.extra, '$._ev.target.key'), e.cell_key) AS k, json_extract(e.extra, '$.group') AS g
  FROM text_decision e
 WHERE e.ws = ? AND e.unit = 'cell'
   AND e.level = 'ai'
   AND json_extract(e.extra, '$.{MAJORITY_KEY}') = ?"""


#: AI 判无字事件的认法（AI放行规则「AI 判无字」，#1959）
AI_NOCHAR_BASIS = "ai_nochar"

# 同格（同册同 u，或同格号）在 AI 判无字之后最新的一条人裁（events.level=human）给了字（shape 非空）的，从这一栏剔除（GM2 12-06）
_AI_NOCHAR_SQL = """SELECT e.u, COALESCE(json_extract(e.extra, '$._ev.target.key'), e.cell_key) AS k,
       (SELECT NULLIF(h.value, '') FROM text_decision h
         WHERE h.ws = e.ws AND (h.level = 'human' OR (h.level = 'reader' AND h.confirmed = 1))
           AND h.unit = 'cell' AND h.ts > e.ts
           AND CASE WHEN e.u IS NOT NULL THEN (h.u = e.u AND h.book = e.book)          -- 有 u 只按（册,u）配：格号平移后同号可能是另一格
                    ELSE COALESCE(json_extract(h.extra, '$._ev.target.key'), h.cell_key) = COALESCE(json_extract(e.extra, '$._ev.target.key'), e.cell_key) END
         ORDER BY h.ts DESC LIMIT 1) AS later_shape
  FROM text_decision e
 WHERE e.ws = ? AND e.unit = 'cell'
   AND e.kind = 'nochar_ack'
   AND e.level = 'ai'
   AND json_extract(e.extra, '$.basis') = ?"""


def _connect(conn):
    if conn is None:
        from . import dbconfig
        from .datastore.connect import connect
        dbconfig.apply_env()
        conn = connect()
    return conn


def load_ai_nochar(ws: str, vols: set[int] | None, conn=None) -> dict[str, int]:
    """AI 判无字结案的格 → {册号三位: 格数}；按 u（无 u 按格号）去重。作废走删行（`ruling_void`），删掉的自然不计。
    之后同格最新一条人裁给了字的剔除（人裁高于 AI；人后来点的无字、图片格不剔）。"""
    conn = _connect(conn)
    seen: set[tuple] = set()
    dropped: set[tuple] = set()
    for u, key, later in conn.execute(_AI_NOCHAR_SQL, (ws, AI_NOCHAR_BASIS)).fetchall():
        m = re.match(r"\s*(\d+)", str(key or ""))
        if not m or (vols is not None and int(m.group(1)) not in vols):
            continue
        vol = f"{int(m.group(1)):03d}"
        k = (vol, u) if u is not None else (vol, "k", key)
        (dropped if later else seen).add(k)
    return dict(Counter(k[0] for k in seen - dropped))


def load_majority(ws: str, vols: set[int] | None, conn=None) -> dict[str, Counter]:
    """文意多数票落定的格 → {册号三位: Counter(组 id)}；按 u（无 u 按格号）去重。作废走删行（`ruling_void`），删掉的自然不计。"""
    if conn is None:
        from . import dbconfig
        from .datastore.connect import connect
        dbconfig.apply_env()
        conn = connect()
    seen: dict[tuple, tuple[str, str]] = {}
    for u, key, g in conn.execute(_MAJ_SQL, (ws, MAJORITY_VAL)).fetchall():
        m = re.match(r"\s*(\d+)", str(key or ""))
        if not m or (vols is not None and int(m.group(1)) not in vols):
            continue
        vol = f"{int(m.group(1)):03d}"
        seen[(vol, u) if u is not None else (vol, "k", key)] = (vol, str(g or "?"))
    out: dict[str, Counter] = defaultdict(Counter)
    for vol, g in seen.values():
        out[vol][g] += 1
    return dict(out)


def wenyi_groups(book: str | None = None, series: str | None = None) -> dict[str, frozenset[str]]:
    """本书不出看图页的文意字组 {组 id: 成员字}（同 review-pages 的取法，cv 读不到时空）。"""
    from .review_pages import wenyi as W
    return {g: frozenset(cs) for g, cs in W.groups(book, series).items()}


def wenyi_of(cell: dict, wgroups: dict[str, frozenset[str]]) -> str:
    """格落在哪个文意字组（没有记空串）：单上的字组 id（`grp`）是登记组就认；否则看现字／库首选字——
    两个字都在同一组里，或只有一个字可看且在组里，才算（日 vs 口 这类不算日曰）。"""
    if not wgroups:
        return ""
    gid = _grp_id(cell.get("grp"))
    if gid in wgroups:
        return gid
    chars = {x for x in (_ref(cell), next((_c(x) for x in cell.get("lib_top") or []), None)) if x}
    for g, cs in wgroups.items():
        if chars and chars <= cs:
            return g
    return ""


@lru_cache(maxsize=None)
def _group_of(ch: str) -> str | None:
    try:
        from ._cv import groups_of
    except (ImportError, AttributeError):    # 没装 cv（如只在轻量环境离线统计）：按字查字组不可用，字组类退化成粗类，单上自带 grp 的照用
        return None
    gs = groups_of(ch)
    return gs[0].id if gs else None


def _reason(v) -> str:
    """单上的原因值按 yaml `renamed` 换成新名（如 11-07 `group_form_open`→`variant_form_open`）；空记 unknown。
    认不出的值原样留着（不吞成 unknown），方便看出单子用了哪个版本的判法。"""
    if not v:
        return "unknown"
    try:
        from .review.pending_reason import renamed
        r = renamed()
        return r[str(v)].value if str(v) in r else str(v)
    except Exception:  # noqa: BLE001
        return str(v)


#: 单独计数的标记：单上 `src`，或 pending_reason_detail 前缀。（待收字 11-05 定加取值 glyph_pending，按原因计数，不在这里）
DETAIL_TAGS = (("同字对照自检：", "seg_selfcheck"),)
#: 切分质量拦截（cv cut_gate quality_hold）：原因归 seg_defect，detail 写 `cut_quality:<head>`（foreign／merge／trunc），不新增原因取值。
CUT_QUALITY_PREFIX = "cut_quality:"


def seg_residue(pending_reason: str, detail: str, cause: str) -> str:
    """seg_defect 残留（QTW 12-10 随机看图，guji-agent 2b6b866／8cfc19f）：evict_review 闸降下来的（人已核过图）记 `evict_review`；
    机器字＝参校字（成因 H）的格（多是 bleed 闸降级，字框都对）记 `ref_agree`；
    成因 G（对齐改字层，整理本这位是 replace 段）的格记 `ref_replace`：成因判据里几何类（A1／A6 字形像框线／墨点等）排在 G 前面，走到 G
    说明几何上没有问题，这格是整理本改字、不是切分（GUJI-792 第 4 项，汉书 32:1:7 lane_witness3 框是对的，Agent 12-15）；
    其余真待切分线看的记空串。先判 evict_review。"""
    if pending_reason != "seg_defect":
        return ""
    if str(detail or "").split(" | ")[0].strip().startswith("evict_review"):
        return "evict_review"
    if cause == "G":
        return "ref_replace"
    return "ref_agree" if cause == "H" else ""


CQ_MISS = 0.5   # P-MISS 门槛：cut-gate（cellq）最大分 ≥0.5 且待审原因不是 seg_*（切分坏格没被标成切分类、混在别的原因里）


def load_cq(cq_dir: Path, vols: Iterable[str]) -> dict[str, dict[str, float]]:
    """读 `seg audit` 的 cellq-<册>.tsv（或 <册>.tsv，cv scripts/cellq_scan.py 的输出）→ {册键: {页:列:格: 最大分}}。
    没有这个 tsv 的册不在返回里（＝「没扫」，和「扫了零命中」分开）。manual（人钉）格记 0。"""
    out: dict[str, dict[str, float]] = {}
    for v in vols:
        k = vol_key(v)
        for name in (f"cellq-{v}.tsv", f"{v}.tsv", f"cellq-{k.zfill(2)}.tsv", f"{k.zfill(2)}.tsv", f"cellq-{k.zfill(3)}.tsv", f"{k.zfill(3)}.tsv"):
            f = Path(cq_dir) / name
            if f.exists():
                d: dict[str, float] = {}
                with f.open(encoding="utf-8", newline="") as fh:
                    for r in csv.DictReader(fh, delimiter="\t"):
                        mx = 0.0 if str(r.get("manual") or "0") == "1" else float(r["max"])
                        d[f"{r['page']}:{r['col']}:{r['slot']}{r.get('sub') or ''}"] = mx
                out[k] = d
                break
    return out


def attach_cq(rows: list[dict], cq: dict[str, dict[str, float]]) -> None:
    """每行加 `cq`：该格 cut-gate 最大分（扫了但没进 tsv＝低于扫描下限，记 0；整册没扫＝空串）。"""
    for r in rows:
        d = cq.get(vol_key(r["vol"]))
        r["cq"] = "" if d is None else d.get(str(r["cell"]).split(":", 1)[-1] if str(r["cell"]).count(":") == 3 else str(r["cell"]), 0.0)


def seg_split(rows: list[dict]) -> dict:
    """待审里的切分类占比（用户 12-20：阶段 A 口径不能只数 seg_defect）。
    P-SEG＝待审原因 seg_*；P-MISS＝cut-gate≥0.5 且原因非 seg_*（切分坏格混在别的原因里，看板原本数不到）。只算正文格。
    `cq_missing_vols`＝没有 cellq 扫描结果的册（这些册的 P-MISS 数不可信，不能当 0）。"""
    body = [r for r in rows if r.get("kind", "body") == "body"]
    p_seg = [r for r in body if str(r["pending_reason"]).startswith("seg_")]
    p_miss = [r for r in body if not str(r["pending_reason"]).startswith("seg_") and r.get("cq") not in ("", None) and float(r["cq"]) >= CQ_MISS]
    missing = sorted({r["vol"] for r in body if r.get("cq") in ("", None)}, key=lambda v: vol_key(v).zfill(4))
    n = len(body)
    return {"n": n, "p_seg": len(p_seg), "p_miss": len(p_miss), "share": (len(p_seg) + len(p_miss)) / n if n else 0.0,
            "cq_missing_vols": missing}


def _tag_of(c: dict) -> str:
    if c.get("src"):
        return str(c["src"])
    d = str(c.get("pending_reason_detail") or "")
    t = next((t for pre, t in DETAIL_TAGS if d.startswith(pre)), "")
    if t:
        return t
    if d.startswith(CUT_QUALITY_PREFIX):   # cv cut_gate 质量拦截：detail＝cut_quality:<head>，按 head 分开计数（SGW 放行率）
        return d.split(" | ")[0].strip()
    return ""


def analyse(lists: dict, codepoints: dict, extra_cp: dict | None = None, lib_n=None,
            nonbody: dict | None = None, wgroups: dict | None = None) -> list[dict]:
    """→ 每格一行 {vol, cell, big, sub, key, owner, fix, conc, cause, kind, wenyi}；kind＝body 或非正文页型（见 `load_nonbody`）；
    wenyi＝文意字组 id（`wenyi_of`，`wgroups` 不给就全空）。"""
    cp = {**codepoints, **(extra_cp or {})}
    decided = lambda a, b: cp.get(a) == b or cp.get(b) == a   # noqa: E731
    rows = []
    for vol, doc in sorted(lists.items()):
        cells = list(doc.get("cells") or [])   # 12-05：不再按 review==human 筛——review 只表示走人审路径，待审＝条目 open 且最新有效裁定不是人裁或放行（同网站 cells）
        occ_page, page_n, col_n = Counter(), Counter(), Counter()
        for c in cells:
            pos = cell_pos(c["cell"])
            if pos:
                page_n[pos[0]] += 1
                col_n[pos[1]] += 1
                if cause_of(c) == "D":
                    occ_page[pos[0]] += 1
        m = re.findall(r"\d+", str(vol))
        nb = _nonbody_for(nonbody, vol, m[0] if m else None)
        for c in cells:
            pos = cell_pos(c["cell"]) or ("?", "?")
            v = classify(c, occ_page_n=occ_page[pos[0]], decided=decided, group_of=_group_of, lib_n=lib_n)
            rows.append({"vol": vol, "cell": c["cell"], "u": c.get("u") if c.get("u") is not None else "", "big": v.big, "sub": v.sub, "key": v.key, "owner": v.owner,
                         "fix": v.fix, "conc": conc_tag(page_n[pos[0]], col_n[pos[1]]), "cause": cause_of(c) or "",
                         "pending_reason": _reason(c.get("pending_reason")),
                         "recheck": bool(c.get("recheck")),
                         "recheck_origin": str(c.get("recheck_origin") or ""),
                         "detail": str(c.get("pending_reason_detail") or ""),
                         "reason_kind": str(c.get("pending_reason_kind") or ""),      # 细分型（P01 near/shift/codepoint/no_top/other，R02 ref_unaligned/ref_absent，R01 box/dropped/pua）；旧标签没有就空
                         "src": _tag_of(c),
                         "seg_resid": seg_residue(_reason(c.get("pending_reason")),
                                                  str(c.get("pending_reason_detail") or ""), cause_of(c) or ""),
                         "kind": nb.get(str(pos[0]).lstrip("0") or "0", "body"),
                         "ref": _ref(c) or "", "top": next((_c(x) for x in c.get("lib_top") or []), "") or "",
                         "tok": ",".join(sorted(_tok(c))),
                         "wenyi": wenyi_of(c, wgroups or {}),
                         "hold": str(c.get("settle_hold") or ""),       # 结案口径（GM4 12-22）：seg_defect／unrec／damaged＝用户已判、书文仍有字、不结案；不再摆给用户
                         "slim": not any(k in c for k in ("ref", "ctx", "lib", "lib_top"))})   # 瘦单只有成因码（cls 11-04 起不出单，不能再拿它判）
    return rows


def summarize(rows: list[dict], lists: dict, total: dict, majority: dict | None = None,
              ai_nochar: dict | None = None) -> dict:
    """待审数、人审率只算正文格（kind=body）；非正文格数记在 n_nonbody。
    文意待审（正文格里 wenyi 非空）含在 n 里另记 n_wenyi／by_wenyi；文意多数票（`load_majority`）不在待审里，另记 n_majority／by_majority，
    `majority` 为 None（离线）时这两项记 None。ai 级无字（`load_ai_nochar`）同理另记 n_ai_nochar，不进 n、n_net。"""
    nonbody = Counter(r["vol"] for r in rows if r.get("kind", "body") != "body")
    rows = [r for r in rows if r.get("kind", "body") == "body"]
    held = Counter(r["hold"] for r in rows if r.get("hold"))      # 用户已判但书文仍有字、保持 open 的卡：单列，不算「等用户看」（旧数据没有 settle_hold 字段＝空，结果不变）
    rows = [r for r in rows if not r.get("hold")]
    by_sub, by_vol, keys, conc = Counter(), defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    by_reason = Counter(r["pending_reason"] for r in rows)
    gaps = Counter((r.get("detail") or "").split(":")[0] or "?" for r in rows if r["pending_reason"] == "stage_missing")   # 缺什么（detail 冒号前）
    by_src = Counter(r["src"] for r in rows if r.get("src"))   # 单上来源标记，如 seg_selfcheck（出单同字对照自检）
    for r in rows:
        by_sub[r["sub"]] += 1
        by_vol[r["vol"]][r["big"]] += 1
        by_vol[r["vol"]]["n"] += 1
        keys[r["sub"]][r["key"] or "—"] += 1
        conc[r["big"]][r["conc"]] += 1
    seg_resid = Counter(r["seg_resid"] for r in rows if r.get("seg_resid"))
    n_seg = by_reason.get("seg_defect", 0)
    by_wenyi = Counter(r["wenyi"] for r in rows if r.get("wenyi"))
    wv = Counter(r["vol"] for r in rows if r.get("wenyi"))
    by_maj = Counter()
    for c in (majority or {}).values():
        by_maj.update(c)
    vols = {}
    for v, doc in lists.items():
        t = total.get(v) or total.get(str(int(v)))
        vols[v] = {"n": by_vol[v]["n"], "cells": t, "rate": (by_vol[v]["n"] / t) if t else None,
                   "by_big": {b: by_vol[v][b] for b in BIG if by_vol[v][b]},
                   "rev": doc.get("rev"), "cv": doc.get("cv_version"), "at": doc.get("routed_as_of"),
                   "slim": sum(1 for r in rows if r["vol"] == v and r["slim"]), "n_nonbody": nonbody[v],
                   "n_wenyi": wv[v], "n_majority": None if majority is None else sum((majority.get(v) or {}).values()),
                   "n_ai_nochar": None if ai_nochar is None else int(ai_nochar.get(v) or 0)}
    return {"n": len(rows), "n_nonbody": sum(nonbody.values()), "n_hold": sum(held.values()), "by_hold": dict(held),
            "n_wenyi": sum(by_wenyi.values()), "by_wenyi": dict(by_wenyi),
            "n_ai_nochar": None if ai_nochar is None else sum(ai_nochar.values()),
            "n_majority": None if majority is None else sum(by_maj.values()), "n_net": None if majority is None else len(rows) + sum(by_maj.values()), "by_majority": None if majority is None else dict(by_maj), "by_reason": dict(by_reason), "stage_missing_by": dict(gaps), "seg_defect_gross": n_seg, "seg_defect_resid": dict(seg_resid),
            "seg_defect_net": n_seg - sum(seg_resid.values()), "by_src": dict(by_src), "by_sub": dict(by_sub), "keys": {k: dict(v) for k, v in keys.items()},
            "conc": {k: dict(v) for k, v in conc.items()}, "vols": vols}


def _d(now: int, prev) -> str:
    if prev is None:
        return ""
    d = now - prev
    return f"（{'+' if d > 0 else ''}{d}）" if d else "（0）"


def reason_specs() -> dict:
    """{pending_reason: (码, 名, 去向)}；真源本仓 `review/pending_reason.py`，取不到就只列英文名。"""
    try:
        from ._cv import pending_reason_specs as specs
    except (ImportError, AttributeError):
        return {}
    return {r.value: (sp.code, sp.label, sp.route.value) for r, sp in specs().items()}


def render_reasons(s: dict, prev: dict | None) -> list[str]:
    """按待审原因 pending_reason（sheldon 11-03 定，旧单没有的记 unknown）。"""
    n = s["n"] or 1
    pr = (prev or {}).get("by_reason", {})
    sp = reason_specs()
    out = ["## 零、按待审原因（pending_reason）", "",
           "原因码表真源 guji-manager `guji_manager/review/pending_reasons.yaml`；单上没有这个字段的格记 `unknown`。", "",
           "| 原因 | 码 | 名 | 去向 | 格数 | 占比 | 下一步 |", "|---|---|---|---|---|---|---|"]
    route_n = Counter()
    from .review.pending_reason import specs as _specs
    nxt = {r.value: sp_.next for r, sp_ in _specs().items()}
    for r, k in sorted(s.get("by_reason", {}).items(), key=lambda kv: -kv[1]):
        code, label, route = sp.get(r, ("", "", ""))
        route_n[route or "?"] += k
        out.append(f"| `{r}` | {code} | {label} | {route} | {k}{_d(k, pr.get(r, 0) if prev else None)} | {k / n:.1%} | {nxt.get(r, "")} |")
    br = s.get("by_reason", {})
    if br.get("stage_missing") or br.get("unknown"):
        out += ["", f"> **先补件、补规则再看别的数字**：管线缺件（stage_missing）{br.get('stage_missing', 0)} 格——补件重跑后这些格会改标，"
                    f"其余原因的格数暂不当基线；原因不明（unknown）{br.get('unknown', 0)} 格——是规则漏了，报 GM2 补规则。"]
    g = s.get("seg_defect_gross")
    if g:
        rs = s.get("seg_defect_resid") or {}
        out += ["", f"切分工作量口径：seg_defect {g} 格，扣掉残留 evict_review {rs.get('evict_review', 0)}（人已核图）、"
                    f"机器字＝参校字 {rs.get('ref_agree', 0)}（多为 bleed 闸降级、字框无误）、整理本改字段 {rs.get('ref_replace', 0)}（成因 G，几何无问题），"
                    f"净 **{s.get('seg_defect_net', g)}** 格才是切分线要看的。"]
    if sp:
        out += ["", "按去向：" + "；".join(f"{r} {k}（{k / n:.0%}）" for r, k in route_n.most_common())]
    return out + [""]


#: 单上 `src` 的中文名（review/reasons.py）
SRC_NAMES = {"seg_selfcheck": "同字对照自检（seg_selfcheck）"}


def render_wenyi(s: dict, prev: dict | None) -> list[str]:
    """文意字组两栏（混用字组 v3）；两栏都空且没读事件时不出这一节。"""
    nw, nm = s.get("n_wenyi") or 0, s.get("n_majority")
    if not nw and not nm:
        return []
    p = prev or {}
    net = []
    if prev is not None and nm is not None and p.get("n_majority") is not None:
        dn, dm = s["n"] - p.get("n", 0), nm - p["n_majority"]
        net = [f"**净降幅口径（Book 12-05）**：待审数变化 {dn:+d}，其中多数票新落定 {dm:+d} 格不算待审下降；"
               f"扣掉后待审净变化 {dn + dm:+d}（＝待审数＋多数票落定数，前后两轮同口径比）。", ""]
    elif prev is not None and nm is not None:
        net = ["净降幅口径：上一份没有多数票栏（旧版 pending-stats 或离线），这一轮与它比不同口径，净降幅要等下一轮。", ""]
    fmt = lambda d: "、".join(f"{g} {k}" for g, k in sorted(d.items(), key=lambda kv: -kv[1])) or "—"
    return ["## 文意字组（混用字组 v3，不算字形线欠账）", "",
            "| 栏 | 格数 | 按组 | 说明 |", "|---|---|---|---|",
            f"| 文意待审 | {nw}{_d(nw, p.get('n_wenyi', 0) if prev else None)} | {fmt(s.get('by_wenyi') or {})} | 已含在待审数里；不出看图页，等文意判或网站文意待审 |",
            f"| 文意多数票（低置信） | {'—' if nm is None else nm}{'' if nm is None else _d(nm, p.get('n_majority') or 0 if prev else None)} | "
            f"{'—' if nm is None else fmt(s.get('by_majority') or {})} | 已落定、不在待审里；不进放行数、人审率和金标"
            + ("；离线未读事件" if nm is None else "") + " |", "", *net]


def render_calibers(s: dict) -> list[str]:
    """三种待审数并列（Book 派单 5，12-06）：网站口径＝上面的待审数（扣已落定）；条目表 open 数（`guji pending ls` 的 open，含已有裁定
    但条目还没关的格）；包口径本命令不算（那是 ★main 包 pending.total，用 `guji round-check`）。离线或没算时不出。"""
    o, st = s.get("n_open_all"), s.get("n_site_cells")
    if o is None or st is None:
        return []
    return ["**三种待审数（别混着报）**：", "",
            "| 口径 | 格数 | 说明 |", "|---|---|---|",
            f"| 网站口径 | {st} | 条目表 open 扣掉已有落定事件的格（＝网站 /api/pending cells，含非正文页；上面的待审数是它去掉非正文页）。**报数只认这个** |",
            f"| 条目表 open | {o} | `guji pending ls` 的 open 数，多出 {o - st} 格是已有裁定、条目还没关（`guji pending-settle` 会标 resolved） |",
            "| 包口径 | — | ★main 包 pending.total，本命令不算，用 `guji round-check`；单子落后于 main 包时与前两个不同 |", ""]


def render_ai_nochar(s: dict, prev: dict | None) -> list[str]:
    """ai 级无字一行（AI 判无字，#1959）；0 格或离线未读事件时不出。"""
    k = s.get("n_ai_nochar")
    if not k:
        return []
    pk = (prev or {}).get("n_ai_nochar") if prev else None
    return [f"ai 级无字：{k}{_d(k, pk or 0) if prev else ''} 格（AI 两次独立判断认不出字、`basis=ai_nochar` 结案；"
            "已不在待审里，不算人审欠账，不进待审数、人审率、放行数和净降幅）。", ""]


GAP_NAMES = {"glyph_db": "字形库刻例数读不到（升执行机 glyph.db）", "group_model": "字组模型文件缺（config/groups/l2model/…）",
             "group_prompt": "文意提示词缺（config/groups/book_prompt.json）", "ref_corpus": "整理本配了却读不到（修参校本路径）",
             "alt_cols": "备选切分列键对不上（修 alt 键）", "?": "未写缺什么"}


def render_gaps(s: dict) -> list[str]:
    """报告头一行：缺件 N 格＋缺什么（用户 12-12：pending-stats 报告头行要列出缺件）。非 0 就先补件，其余数字暂不当基线；0 也写一行，免得看漏。"""
    by = s.get("stage_missing_by") or {}
    n = sum(by.values())
    if not n:
        return ["**缺件：0 格**（管线件齐，下面数字可当基线；原因不明 unknown "
                f"{(s.get('by_reason') or {}).get('unknown', 0)} 格，非 0 是规则漏了）", ""]
    return [f"**缺件 {n} 格，先补件重跑，其余数字暂不当基线**：" + "；".join(
        f"{k} {v}（{GAP_NAMES.get(k, k)}）" for k, v in sorted(by.items(), key=lambda kv: -kv[1])), ""]


def render_seg_split(s: dict) -> list[str]:
    """阶段 A 报告里写死的两个数：切分类占比、「全册已跑」覆盖行（没扫的册要点名，不能当 0）。"""
    sp = s.get("seg_split")
    if not sp:
        return ["## 切分类占比", "", "没给 `--cq-dir`（cellq 扫描结果）：**P-SEG／P-MISS 没算**，阶段 A 报告不能用这份当切分口径。", ""]
    nv = len(s["vols"])
    miss = sp["cq_missing_vols"]
    return ["## 切分类占比（阶段 A 口径，不能只数 seg_defect）", "",
            f"- P-SEG（待审原因 seg_*）**{sp['p_seg']}**；P-MISS（cut-gate≥{CQ_MISS} 且原因非 seg_*）**{sp['p_miss']}**；"
            f"待审正文 {sp['n']} 格，**切分类占比 {sp['share']:.1%}**。",
            f"- 全册已跑覆盖：cellq 扫描结果覆盖 **{nv - len(miss)}/{nv} 册**" + (f"，**没扫：{'、'.join(miss)}**（这些册的 P-MISS 不可信，补扫后再报数）" if miss else "（全册已跑）"), ""]


HOLD_NAMES = {"seg_defect": "切坏·待切分修", "unrec": "认不出·待识字补候选", "damaged": "残坏·书文未改"}


def render(s: dict, prev: dict | None, top: int, diag: list[str] | None = None) -> str:
    n = s["n"]
    ps = (prev or {}).get("by_sub", {})
    tot_cells = sum(v["cells"] or 0 for v in s["vols"].values())
    out = ["# 待审格分类统计", "",
           *render_gaps(s),
           *([f"> **注意：{L3_MISSING}**", ""] if s.get("l3_missing") else []),
           f"口径：待审条目（中心库 `pending_items`，已扣落定事件）或离线单，{len(s['vols'])} 册，待审 **{n}** 格"
           + (f"，占全册 {tot_cells} 格的 {n / tot_cells:.2%}" if tot_cells else "")
           + (f"；另有非正文页（职名、表格）待审 {s['n_nonbody']} 格，单列、不计入" if s.get("n_nonbody") else "")
           + "。分类规则 `guji_manager/taxonomy.py`；跟进方见 guji-manager `doc/参考/待审原因/待审分类规范.md`。"
           + ("括号里是比上一份的增减。" if prev else ""), "",
           *([f"另有用户已判、书文仍有字而保持开着的卡 {s['n_hold']} 格（" + "；".join(f"{HOLD_NAMES.get(k, k)} {v}" for k, v in sorted(s["by_hold"].items())) + "），单列、不计入待审", ""] if s.get("n_hold") else []),
           *render_calibers(s),
           *render_seg_split(s),
           *render_reasons(s, prev),
           *render_wenyi(s, prev),
           *render_ai_nochar(s, prev),
           *([f"单独计数（已含在上面的原因里）：" + "；".join(f"{SRC_NAMES.get(k, k)} {v}{_d(v, ((prev or {}).get('by_src') or {}).get(k, 0) if prev else None)}"
                                                       for k, v in sorted(s["by_src"].items())), ""] if s.get("by_src") else []),
           *(diag or []),
           "## 一、大类／小类总账（旧分类，过渡期保留）", "",
           "| 小类 | 名 | 格数 | 占比 | 跟进方 | 处理方式 | 集中度（整页／整列／零散） |", "|---|---|---|---|---|---|---|"]
    by_big = Counter()
    for sub, k in s["by_sub"].items():
        by_big[SUBS[sub][0]] += k
    pb = Counter()
    for sub, k in ps.items():
        pb[SUBS[sub][0]] += k
    for big, (bname, _) in BIG.items():
        if not by_big[big]:
            continue
        cc = s["conc"].get(big, {})
        out.append(f"| **{big}** | **{bname}** | **{by_big[big]}**{_d(by_big[big], pb[big] if prev else None)} | {by_big[big] / n:.1%} | | | "
                   f"{cc.get('整页', 0)}／{cc.get('整列', 0)}／{cc.get('零散', 0)} |")
        for sub in sorted(k for k, v in SUBS.items() if v[0] == big and s["by_sub"].get(k)):
            _, name, owner, fix, _ = SUBS[sub]
            k = s["by_sub"][sub]
            out.append(f"| {sub} | {name} | {k}{_d(k, ps.get(sub, 0) if prev else None)} | {k / n:.1%} | {owner} | {FIX[fix]} | |")
    fixc = Counter()
    for sub, k in s["by_sub"].items():
        fixc[SUBS[sub][3]] += k
    out += ["", "按处理方式：" + "；".join(f"{FIX[f]} {fixc[f]}（{fixc[f] / n:.0%}）" for f in FIX if fixc[f]), "",
            "## 二、各小类的键（前 %d）" % top, "",
            "Z＝字组 id；M＝字对；L1＝缺字；L2／L3＝原因。", ""]
    for sub in sorted(s["keys"]):
        if sub[0] not in "ZMLR" or not s["by_sub"].get(sub):
            continue
        ks = sorted(s["keys"][sub].items(), key=lambda kv: -kv[1])
        out.append(f"- **{sub} {SUBS[sub][1]}**（{s['by_sub'][sub]} 格，{len(ks)} 个键）：" + "、".join(f"{k} {v}" for k, v in ks[:top]))
    out += ["", "## 三、分册", "",
            "| 册 | 待审 | 全册格 | 人审率 | " + " | ".join(BIG[b][0] for b in BIG if by_big[b]) + " | 文意待审 | 文意多数票 | ai 级无字 | 单子 | cv | 出单时间 | 瘦单格 |",
            "|---|---|---|---|" + "---|" * (sum(1 for b in BIG if by_big[b]) + 7)]
    pv = (prev or {}).get("vols", {})
    for v, d in sorted(s["vols"].items()):
        out.append(f"| {v} | {d['n']}{_d(d['n'], pv.get(v, {}).get('n') if prev else None)} | {d['cells'] or '—'} | "
                   f"{'%.2f%%' % (d['rate'] * 100) if d['rate'] is not None else '—'} | "
                   + " | ".join(str(d["by_big"].get(b, 0)) for b in BIG if by_big[b])
                   + f" | {d.get('n_wenyi', 0)} | {'—' if d.get('n_majority') is None else d['n_majority']}"
                   + f" | {'—' if d.get('n_ai_nochar') is None else d['n_ai_nochar']}"
                   + f" | {d['rev']} | {d['cv']} | {(d['at'] or '')[:16]} | {d['slim']} |")
    cvs = Counter(d["cv"] for d in s["vols"].values())
    slim = sum(d["slim"] for d in s["vols"].values())
    out += ["", "## 四、数据说明", "",
            f"- 单子 cv 版本不齐：" + "、".join(f"{k}×{v}" for k, v in sorted(cvs.items(), key=lambda kv: str(kv[0]))) + "。比较各册时带着这个前提。",
            f"- 瘦单格（单子里只有成因码、没有 ref／ctx／库候选）{slim} 格：O 类落 O0、Z 类字组 id 记 `?`，是因为该册单子发布时没带细节；重出单后自动变细。",
            "- 统计的是线上单，落后于 ★main 包时数字也落后；重出单见 `粗校进度填数/sync_online_lists.py`。"]
    return "\n".join(out) + "\n"


def relabel_matrix(old_rows: list[dict], new_rows: list[dict]) -> dict:
    """新旧两份 cells.tsv 对照：同一格（册＋u，无 u 用册＋格号）按待审原因码旧→新数矩阵。
    改标＝两边都在、码变；未变＝两边都在、码同；真减少＝旧有新无（放行／落定）；新增＝新有旧无（对账：新出的待审格）。
    行和＝旧总数，列和＝新总数，净变化＝新增−真减少（改标和未变不改总数）。"""
    def key(r):
        u = str(r.get("u") or "").strip()
        return (r["vol"], "u" + u) if u not in ("", "None") else (r["vol"], "c" + str(r["cell"]))
    old = {key(r): r["pending_reason"] for r in old_rows if r.get("kind", "body") == "body"}
    new = {key(r): r["pending_reason"] for r in new_rows if r.get("kind", "body") == "body"}
    mat: Counter = Counter()
    for k, o in old.items():
        mat[(o, new.get(k, "(已无)"))] += 1
    for k, n in new.items():
        if k not in old:
            mat[("(新增)", n)] += 1
    kept = sum(c for (o, n), c in mat.items() if o not in ("(新增)",) and n != "(已无)")
    changed = sum(c for (o, n), c in mat.items() if o != "(新增)" and n != "(已无)" and o != n)
    gone = sum(c for (o, n), c in mat.items() if n == "(已无)")
    added = sum(c for (o, n), c in mat.items() if o == "(新增)")
    return {"n_old": len(old), "n_new": len(new), "relabeled": changed, "unchanged": kept - changed,
            "gone": gone, "added": added, "net": len(new) - len(old),
            "matrix": {f"{o}→{n}": c for (o, n), c in sorted(mat.items(), key=lambda x: -x[1])}}


def render_relabel(m: dict) -> str:
    L = [f"# 改标矩阵（旧 {m['n_old']} 格 → 新 {m['n_new']} 格，净变化 {m['net']:+d}）", "",
         f"- 改标（同格码变）{m['relabeled']}；未变 {m['unchanged']}；真减少（旧有新无）{m['gone']}；新增（新有旧无）{m['added']}",
         f"- 核对：改标＋未变＋真减少＝旧总数 {m['relabeled'] + m['unchanged'] + m['gone']}；净变化＝新增−真减少＝{m['added'] - m['gone']:+d}", "",
         "| 旧码→新码 | 格数 |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in m["matrix"].items()]
    return "\n".join(L) + "\n"


def read_cells_tsv(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    cols = lines[0].split("\t")
    return [dict(zip(cols, ln.split("\t"))) for ln in lines[1:] if ln.strip()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ws", default=None, help="中心库工作区 id（书 ID；殿本 96mid1ogzk，12-18 起不再叫 siku-zongmu）。连库时必给：缺省不再默认殿本")
    ap.add_argument("--text", default=None, help="文本号（线上单目录名；殿本 96mid1ogzk）。连库时必给")
    ap.add_argument("--vols", help="册号范围，如 20-50,56；缺省全部")
    ap.add_argument("--from-dir", type=Path, help="离线：读目录里的 <册号>.pending.json（`{\"cells\":[…]}`，可直接存网站 /api/pending?book=&vol= 的返回），不连库")
    ap.add_argument("--legacy-files", action="store_true", help="读已撤的整张单（files 表 pending.json，历史快照）；缺省读待审条目表")
    ap.add_argument("--all-open", action="store_true", help="条目表口径下不扣已落定的格（缺省扣，＝网站 cells）")
    ap.add_argument("--extra-codepoints", type=Path, help="再叠一份 {另一码位: 本书码位} 的 yaml（还没推库的码位）")
    ap.add_argument("--prev", type=Path, help="上一份 summary.json，报告里写增减")
    ap.add_argument("--glyph-db", type=Path, help="字形库 db（<工作区>/output/glyph-gN.db）：给了就把「整理本字库样本≤2」的成因 I 单列成 L4 库样本过少")
    ap.add_argument("--relabel-from", type=Path, help="旧的 cells.tsv：本次与它按格（册＋u）对照，另写 relabel-matrix.md／.json（改标／未变／真减少／新增）")
    ap.add_argument("--cq-dir", type=Path, help="cellq 扫描结果目录（`guji pipeline seg audit` 写的 cellq-<册>.tsv，或 cv scripts/cellq_scan.py 的 <册>.tsv）："
                    "给了就在 cells.tsv 加 cq 列（该格 cut-gate 最大分），报告加「切分类占比」（P-SEG＋P-MISS）；没有 tsv 的册单列为「没扫」，不当 0")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--no-block", action="store_true", help="「文意 L3 未运行」「书层字对不一致」只警告不阻断（缺省退出码 2，书线跑 3a 前必须先清掉）")
    ap.add_argument("--nonbody-dir", type=Path, help="离线：册 yaml 所在目录（判非正文页）；连库时缺省读中心库 books 表")
    ap.add_argument("--book", help="书名（混用字组登记的 book 键，如 全唐文）：按书取文意字组，套书级覆盖；缺省只用全书通用组")
    ap.add_argument("--series", help="书所属本子系列（书配置 series，如 wenyuange）：文渊阁多出戍戌")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    vols = parse_vols(a.vols)
    if not a.from_dir and not (a.ws and a.text):
        ap.error("连库统计必须给 --ws 和 --text（缺省不再默认指向殿本，漏给会把殿本数当成本书的）；"
                 f"殿本写 --ws {DEFAULT_WS} --text {DEFAULT_TEXT}；离线用 --from-dir")
    lists, total, cp = load_dir(a.from_dir, vols) if a.from_dir else load_db(a.ws, a.text, vols, a.legacy_files, not a.all_open)
    where = (f"目录 {a.from_dir}（<册号>.pending.json）" if a.from_dir
             else f"中心库 ws={a.ws} text={a.text}（{'files 表整张单' if a.legacy_files else '待审条目表'}）")
    print(f"pending-stats：读了 {where}：{len(lists)} 册" + (f"（册范围 {a.vols}）" if a.vols else ""))
    if not lists:       # 读空不能出一份「0 格待审」的报告当通过（读错目录／书 id／册范围，GM2 12-12）
        print(f"❌ pending-stats：{where} 一册都没读到——读错目录、--ws/--text 对不上这本书或 --vols 筛空了；不出报告", file=sys.stderr)
        return 2
    extra = {}
    if a.extra_codepoints:
        import yaml
        raw = yaml.safe_load(a.extra_codepoints.read_text(encoding="utf-8")) or {}
        extra = raw.get("codepoints", raw)
    lib_n = None
    if a.glyph_db:
        import sqlite3
        from collections import defaultdict
        cnt = defaultdict(int)
        for ch, k in sqlite3.connect(a.glyph_db).execute("select char,sum(n_confirmed) from glyphs group by char"):
            cnt[ch] += k or 0
        lib_n = lambda ch: cnt.get(ch, 0)   # noqa: E731
    nonbody = None
    if a.nonbody_dir:
        nonbody = {}
        for f in sorted(a.nonbody_dir.glob("*.yaml")):
            m = re.findall(r"\d+", f.stem)
            nb = nonbody_of_yaml(f.read_text(encoding="utf-8")) if m else {}
            if nb:
                nonbody[vol_key(m[-1])] = nb
    elif not a.from_dir:
        nonbody = load_nonbody(a.ws)
    rows = analyse(lists, cp, extra, lib_n, nonbody, wenyi_groups(a.book, a.series))
    attach_cq(rows, load_cq(a.cq_dir, lists) if a.cq_dir else {})
    s = summarize(rows, lists, total, None if a.from_dir else load_majority(a.ws, vols),
                  None if a.from_dir else load_ai_nochar(a.ws, vols))
    s["seg_split"] = seg_split(rows) if a.cq_dir else None
    if not a.from_dir and not a.legacy_files and not a.all_open:
        lists_all, _t, _c = load_db(a.ws, a.text, vols, False, False)       # 同一批条目不扣落定：并列第二种口径
        cnt = lambda ls: sum(len((d or {}).get("cells") or []) for d in ls.values())   # noqa: E731
        s["n_site_cells"], s["n_open_all"] = cnt(lists), cnt(lists_all)
    if not a.from_dir and not has_book_prompt(a.ws):
        s["l3_missing"] = True
        print(f"警告：{L3_MISSING}", file=sys.stderr)
    pair_errs: list[str] = []
    if not a.from_dir:
        from . import book_pairs_check as BPC
        pair_errs, _notes = BPC.check(None, a.book)          # 在书的工作区里跑才读得到书配置；读不到只提示不算错
        for e in pair_errs:
            print(f"警告：书层字对与放行闸不一致：{e}", file=sys.stderr)
        s["book_pairs_errors"] = pair_errs
    body_rows = [r for r in rows if r["kind"] == "body"]
    prev = json.loads(a.prev.read_text(encoding="utf-8")) if a.prev else None
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "report.md").write_text(render(s, prev, a.top, diagnose.render(body_rows, lib_n)), encoding="utf-8")
    s["signals"] = diagnose.signals(body_rows, lib_n)
    (a.out / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    cols = ["vol", "cell", "u", "pending_reason", "big", "sub", "key", "owner", "fix", "conc", "cause", "kind", "ref", "top", "tok", "detail", "reason_kind", "wenyi", "cq"]
    (a.out / "cells.tsv").write_text("\n".join(["\t".join(cols)] + ["\t".join(str(r[c]) for c in cols) for r in rows]) + "\n", encoding="utf-8")
    if a.relabel_from:
        m = relabel_matrix(read_cells_tsv(a.relabel_from), rows)
        (a.out / "relabel-matrix.md").write_text(render_relabel(m), encoding="utf-8")
        (a.out / "relabel-matrix.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"改标矩阵：改标 {m['relabeled']}、真减少 {m['gone']}、新增 {m['added']} → {a.out}/relabel-matrix.md")
    print(f"待审 {s['n']} 格（其中文意待审 {s['n_wenyi']}；另非正文 {s['n_nonbody']} 格；文意多数票已落定 "
          f"{'—' if s['n_majority'] is None else s['n_majority']} 格；ai 级无字已结案 "
          f"{'—' if s.get('n_ai_nochar') is None else s['n_ai_nochar']} 格），{len(lists)} 册 → {a.out}/report.md、cells.tsv、summary.json")
    if (s.get("l3_missing") or pair_errs) and not a.no_block:
        print("✗ 阻断：文意 L3 未运行或书层字对不一致，上面的数字不可信；先升 cv（或补 book_prompt.json）／改字对再统计（--no-block 可只警告）", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
