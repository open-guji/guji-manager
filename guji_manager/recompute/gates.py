"""W3 七道闸（设计 4.3）。任何一道不过，这一册停、不标 main。

1 纯净 purity：重跑页＝要求的页；未重跑页与 main 逐字节同；cv／corpus／字形库／书级代码与 main 同。
2 钉子生效 pins：要求页上的有效钉子 pins-stale 无 stale、全部生效（``unknown`` 放行：v0.4.74 前的钉子没记上游底）。
3 切分不回退 seg：roundcheck 单的 seg gate 不挡、不是空跑；premain 与底包比**新增命中＝0**（底包原有的老命中照报不挡）。
4 改动范围 scope：格号或字变的列 ⊆ 钉子所在列（夹注顺移在同一列里，不另算）。
5 身份账 uid：advance 演练无 stale_shrink；roundcheck 报的人裁掉格＝0；有人裁的 u 不许变 gone。
6 作废 voids：推库 dry-run ``voids.cells`` 必须为 0；不为 0 停、同批一张卡交用户。**永不自带指纹**。
7 待审增量 pending：每页新开待审 ≤ max(5, 该页格数 5%)，每册合计 ≤ 30。

过闸前准备（``prepare``）：``guji db pull --force``（过闸用一次性副本）、删 ``cache/<册>/column_*`` 受影响页的列缓存。

重的（seg check、seg gate、products diff、人裁掉格）在执行机上跑一张 ``roundcheck`` 单（``roundcheck_argv``），
对照包写现行 main 的**标签**（不写 ``main``：过闸期间 main 指针可能被别人挪）；其余在定时作业本机算：
取两个包（``fetch``）只读产物文件，算 1、2、3 的 premain 部分、4、7；5、6 要工作区（演练，不写库）。

各闸函数都是「给齐输入 → 一个 ``GateResult``」，不连网、不交单，测试直接喂目录；``run_all`` 负责取输入。
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

from .model import GateResult, PlannedJob

GATES = ("purity", "pins", "seg", "scope", "uid", "voids", "pending")
PENDING_PER_PAGE_MIN = 5
PENDING_PER_PAGE_FRAC = 0.05
PENDING_PER_VOL = 30
#: 纯净闸比版本时看的键（包 manifest ``versions``）：内容口径，不比 ``code`` 号（同一份书级代码换号不算变）。
VERSION_KEYS = ("cv_commit", "corpus", "glyph_pin", "model", "code_digest")
_PAGE_RE = re.compile(r"^p(\d{4})")
MANIFEST = "_manifest.jsonl"


def passed(results: list[GateResult]) -> bool:
    """七道都在、都过才算过（少一道也不算过）。"""
    have = {r.name: r for r in results}
    return all(g in have and have[g].ok for g in GATES)


def first_stop(results: list[GateResult]) -> GateResult | None:
    """按 ``GATES`` 顺序第一道没过（或缺）的闸；全过 → None。缺的闸记成 ``ok=False``、原因「没跑」。"""
    have = {r.name: r for r in results}
    for g in GATES:
        if g not in have:
            return GateResult(g, False, "没跑")
        if not have[g].ok:
            return have[g]
    return None


def summary(results: list[GateResult]) -> str:
    """一行：``ok`` 或 ``stop:<闸>（原因）``，写重算账 / 摘要用。"""
    s = first_stop(results)
    return "ok" if s is None else f"stop:{s.name}（{s.reason}）"


# ── 产物目录小工具 ──

def _page_of(name: str) -> int | None:
    m = _PAGE_RE.match(name)
    return int(m.group(1)) if m else None


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _drop_mtime(d: dict) -> dict:
    return {k: ({kk: vv for kk, vv in v.items() if kk != "mtime"} if isinstance(v, dict) else v) for k, v in d.items()}


#: 整册索引文件：补跑任何一页都会重写，比之前先去掉不算内容的字段（全唐文批 9 回放：原图索引只有 mtime 变、
#: row_segment 页表只有输入摘要 ``key`` 变）。
WHOLE_NORMALIZE = {
    "_raw_index.json": _drop_mtime,
    "row_segment/_page_map.json": lambda d: {k: v for k, v in d.items() if k != "key"},
}


def _same(a: Path, b: Path, rel: str) -> bool:
    if not (a.is_file() and b.is_file()):
        return False
    if _sha(a) == _sha(b):
        return True
    norm = WHOLE_NORMALIZE.get(rel)
    if norm is None:
        return False
    try:
        return norm(json.loads(a.read_text(encoding="utf-8"))) == norm(json.loads(b.read_text(encoding="utf-8")))
    except (ValueError, AttributeError):
        return False


def _manifest_keys(path: Path) -> list[str]:
    if not path.is_file():
        return []
    return [json.loads(ln).get("key", "") for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _step_dirs(vol_dir: Path) -> dict[str, Path]:
    # `_` 开头是留档不是步（cv #2669 `_seed_admit_pre_merge/`）：只一边有不算「不纯」
    return {d.name: d for d in sorted(vol_dir.iterdir()) if d.is_dir() and not d.name.startswith("_")} if vol_dir.is_dir() else {}


# ── 1 纯净 ──

def gate_purity(vol: str, pages: list[int], main_root: Path, cand_root: Path, *,
                main_versions: dict | None = None, cand_versions: dict | None = None,
                expect_versions: dict | None = None) -> GateResult:
    """包里重跑过的页（各步 manifest 在 main 之后追加的键）＝要求的页；产物有变的页 ⊆ 要求的页；
    版本（``VERSION_KEYS``）与 ``expect_versions``（缺省＝main 的）相同。

    manifest 只追加：候选包铺底是 main 时，main 的 manifest 必是候选的前缀；不是前缀＝铺底不是这个 main（混版本，汉书 symb3）。"""
    want = set(pages)
    m_dir, c_dir = Path(main_root) / vol, Path(cand_root) / vol
    problems: list[str] = []
    rerun: set[int] = set()
    changed: set[int] = set()
    whole: list[str] = []
    ms, cs = _step_dirs(m_dir), _step_dirs(c_dir)
    for step in sorted(set(ms) | set(cs)):
        if step not in ms or step not in cs:
            problems.append(f"{step} 只在{'候选' if step in cs else 'main'}里有")
            continue
        mk, ck = _manifest_keys(ms[step] / MANIFEST), _manifest_keys(cs[step] / MANIFEST)
        if ck[:len(mk)] != mk:
            problems.append(f"{step} 的 manifest 不以 main 的为前缀（铺底不是这个 main）")
        for k in ck[len(mk):]:
            p = _page_of(k)
            if p is not None:
                rerun.add(p)
        names = {f.name for f in ms[step].iterdir() if f.is_file()} | {f.name for f in cs[step].iterdir() if f.is_file()}
        for n in sorted(names - {MANIFEST}):
            if _same(ms[step] / n, cs[step] / n, f"{step}/{n}"):
                continue
            p = _page_of(n)
            if p is None:
                whole.append(f"{step}/{n}")
            else:
                changed.add(p)
    for n in sorted({f.name for f in m_dir.glob("*") if f.is_file()} | {f.name for f in c_dir.glob("*") if f.is_file()}):
        if n.startswith(".") or n in ("_source.json",):     # .pack.json 是取包标记；_source.json 记来源路径，不算产物
            continue
        if not _same(m_dir / n, c_dir / n, n):
            whole.append(n)
    extra_rerun, missing = sorted(rerun - want), sorted(want - rerun)
    extra_changed = sorted(changed - want)
    if extra_rerun:
        problems.append(f"多跑了页 {extra_rerun[:20]}")
    if missing:
        problems.append(f"要求的页没重跑 {missing}")
    if extra_changed:
        problems.append(f"要求以外的页产物变了 {extra_changed[:20]}")
    if whole:
        problems.append(f"整册文件变了 {whole[:10]}")
    ver_diff = {}
    if cand_versions is not None:
        ref = expect_versions if expect_versions is not None else (main_versions or {})
        ver_diff = {k: [ref.get(k), cand_versions.get(k)] for k in VERSION_KEYS if ref.get(k) != cand_versions.get(k)}
        if ver_diff:
            problems.append("版本与配方不同：" + "、".join(f"{k} {a}→{b}" for k, (a, b) in ver_diff.items()))
    return GateResult("purity", not problems, "；".join(problems),
                      {"rerun": sorted(rerun), "changed": sorted(changed), "want": sorted(want),
                       "whole_files": whole, "versions": ver_diff})


# ── 2 钉子生效 ──

def active_pins(items: list[dict], vol: str, pages: list[int]) -> list[dict]:
    """manual-cells 里这一册、要求页上的有效钉子。"""
    want = set(pages)
    out = []
    for r in items:
        a = r.get("anchor") or {}
        if r.get("status") == "active" and str(a.get("book")) == str(vol) and int(a.get("page", -1)) in want:
            out.append(r)
    return out


def pin_cols(items: list[dict], vol: str, pages: list[int]) -> set[tuple[int, int]]:
    return {(int(r["anchor"]["page"]), int(r["anchor"]["col"])) for r in active_pins(items, vol, pages)}


def gate_pins(vol: str, pages: list[int], items: list[dict], store) -> GateResult:
    """``store``：候选包的 ProductStore。每颗钉子 ``basis_status``（stale 挡，unknown／maybe 放行记提示）＋
    ``effective``（候选包 row_segment 这一列按钉子切了）。"""
    from .. import seg_pin as sp
    from .._cv import page_key
    from ..seg_pin_recheck import effective
    pins = active_pins(items, vol, pages)
    bad, hints = [], []
    rows: dict = {}
    for r in pins:
        a = r["anchor"]
        st, why = sp.basis_status(r, store)
        if st == "stale":
            bad.append(f"{r.get('id')} stale：{why}")
        elif st != "ok":
            hints.append(f"{r.get('id')} {st}：{why}")
        k = int(a["page"])
        if k not in rows:
            try:
                rows[k] = store.read(vol, "row_segment", page_key(k), "cells")
            except Exception:  # noqa: BLE001 —— 没产物按「没生效」报
                rows[k] = None
        pc = rows[k]
        col = None if pc is None else next((c for c in pc.columns if c.col == int(a["col"])), None)
        ok, ewhy = effective((r.get("expected") or {}).get("cells") or [], col)
        if not ok:
            bad.append(f"{r.get('id')} 未生效：{ewhy}")
    return GateResult("pins", not bad, "；".join(bad[:10]),
                      {"n": len(pins), "bad": bad, "hints": hints})


# ── 3 切分不回退 ──

def premain_hits(vol: str, root: Path, pages: list[int]) -> set[tuple[int, int, str]]:
    """``seg premain`` 的三条绝对检查在这些页上的命中（页, 列, 类）；不读放行清单（比的是新旧之差）。"""
    from ..seg_premain import run
    return {(pg, col, kind) for _b, pg, col, kind, _why in run([vol], Path(root), set(), set(pages))}


def gate_seg(vol: str, pages: list[int], main_root: Path, cand_root: Path, rc: dict | None) -> GateResult:
    """``rc``：roundcheck 单的 summary（``round_check.run`` 的返回）；None＝单还没跑完或没交，算不过。
    premain 在本机对两个包各扫一遍，候选比底包**新增**的命中＝挡（029:133:1 FEWER，12-02 批 9）。"""
    new_hits = sorted(premain_hits(vol, cand_root, pages) - premain_hits(vol, main_root, pages))
    old_hits = sorted(premain_hits(vol, main_root, pages))
    problems = []
    if new_hits:
        problems.append("premain 新增命中 " + "、".join(f"{vol}:{p}:{c} {k}" for p, c, k in new_hits[:10]))
    g = (rc or {}).get("gate") or {}
    if rc is None:
        problems.append("缺 roundcheck 结果（单没交或没跑完）")
    else:
        if g.get("blocked"):
            problems.append(f"seg gate 挡（回退 {g.get('n_regress')} 列、新页级错 {g.get('n_bad_pages')} 页）")
        if rc.get("unchanged"):
            problems.append(f"空跑：{rc['unchanged']}")
    return GateResult("seg", not problems, "；".join(problems),
                      {"premain_new": [list(x) for x in new_hits], "premain_old": [list(x) for x in old_hits],
                       "gate": g or None})


# ── 4 改动范围 ──

def _col_docs(vol_dir: Path, step: str, page: int) -> dict[int, str]:
    f = vol_dir / step / f"p{page:04d}.json"
    if not f.is_file():
        return {}
    d = json.loads(f.read_text(encoding="utf-8"))
    cols = (d.get("char_index") or d).get("columns") or []
    return {int(c["col"]): json.dumps(c, ensure_ascii=False, sort_keys=True) for c in cols if "col" in c}


def _decide_cols(vol_dir: Path, page: int) -> dict[int, str]:
    from ..products_io import DECIDE_STEPS, layer
    for step in DECIDE_STEPS:
        f = vol_dir / step / f"p{page:04d}.json"
        if f.is_file():
            d = layer(json.loads(f.read_text(encoding="utf-8")))
            out: dict[int, list] = collections.defaultdict(list)
            for col in d.get("columns") or []:
                for c in col.get("chars") or []:
                    cid = str(c.get("id") or "")
                    try:
                        k = int(cid.split(":")[2])
                    except (IndexError, ValueError):
                        k = int(col.get("col", -1))
                    out[k].append((cid, c.get("char")))
            return {k: json.dumps(v, ensure_ascii=False) for k, v in out.items()}
    return {}


def changed_cols(vol: str, pages: list[int], main_root: Path, cand_root: Path) -> set[tuple[int, int]]:
    """格号或字有变的列：cell_shrink 这一列（格号、格框）或定字步这一列（格号→字）新旧不同。"""
    out: set[tuple[int, int]] = set()
    m, c = Path(main_root) / vol, Path(cand_root) / vol
    for pg in pages:
        for get in (lambda d, p: _col_docs(d, "cell_shrink", p), _decide_cols):
            a, b = get(m, pg), get(c, pg)
            out |= {(pg, k) for k in set(a) | set(b) if a.get(k) != b.get(k)}
    return out


def gate_scope(vol: str, pages: list[int], main_root: Path, cand_root: Path, allowed: set[tuple[int, int]]) -> GateResult:
    ch = changed_cols(vol, pages, main_root, cand_root)
    extra = sorted(ch - set(allowed))
    return GateResult("scope", not extra,
                      ("钉子以外的列也变了 " + "、".join(f"{vol}:{p}:{c}" for p, c in extra[:20])) if extra else "",
                      {"changed": sorted(ch), "allowed": sorted(allowed), "extra": extra})


# ── 5 身份账 ──

def uid_drill(vol: str, store, pages: list[int]) -> dict:
    """对候选包做 uid advance 演练（只算不写）：advance 的统计＋各页 gone 的 u（照现行账逐页配一遍）。"""
    from ..uid import Ledger, _Counter, advance, enter_page, source
    rep = advance(vol, store, pages, dry_run=True)
    led = Ledger.load(vol)
    nxt = _Counter(led.u_max())
    gone: dict[int, list[int]] = {}
    for pg in pages:
        cut = source.from_products(store, vol, pg)
        if cut is None or cut.stale or not cut.cells_sha:
            continue
        d = enter_page(led, cut, nxt)
        if d is None:
            continue
        g = sorted(int(x["u"]) for x in d.get("lineage") or [] if "gone" in x)
        if g:
            gone[pg] = g
    rep["gone"] = gone
    return rep


def gate_uid(drill: dict | None, rc: dict | None, ruled_u: set[int] | None = None) -> GateResult:
    """``drill``：``uid_drill`` 的结果；``rc``：roundcheck summary（看 ``human_lost``）；``ruled_u``：有人裁的 u（给了才比）。"""
    problems = []
    if drill is None:
        problems.append("没做 uid 演练")
    else:
        if drill.get("stale_shrink"):
            problems.append(f"stale_shrink 页 {drill['stale_shrink']}（字块没在现行切分上重跑）")
        if ruled_u:
            hit = sorted({u for us in (drill.get("gone") or {}).values() for u in us} & set(ruled_u))
            if hit:
                problems.append(f"有人裁的 u 变 gone {hit[:20]}")
    if rc is None:
        problems.append("缺 roundcheck 结果（人裁掉格没核）")
    elif rc.get("human_lost") is None:
        problems.append("roundcheck 没算出人裁掉格：" + str(rc.get("human_check_error") or ""))
    elif rc["human_lost"]:
        problems.append(f"人裁掉格 {rc['human_lost']}")
    return GateResult("uid", not problems, "；".join(problems),
                      {k: (drill or {}).get(k) for k in ("entered", "unchanged", "stale_shrink", "alt_views", "gone")}
                      | {"human_lost": (rc or {}).get("human_lost")})


# ── 6 作废人裁 ──

def voids_drill(ws: Path) -> dict:
    """推库演练（``db push --dry-run``）：演练不实推，作废清单照算；闸只看清单条数，不看演练报的「已放行」，
    所以环境里有没有放行凭据都不影响结论（自动流程任何级别都不带指纹，CV0 12-02）。"""
    from ..cli_db import push_workspace
    return push_workspace(Path(ws), dry_run=True)


def gate_voids(report: dict | None) -> GateResult:
    """``report``：推库演练结果；``voids`` 没有或 n＝0 才过。不为 0 → 停，清单＋指纹放进 data 给出卡用。"""
    if report is None:
        return GateResult("voids", False, "没做推库演练")
    v = report.get("voids") or {}
    n = int(v.get("n") or len(v.get("cells") or []))
    if n:
        return GateResult("voids", False, f"会作废人裁 {n} 格（要用户点卡）",
                          {"n": n, "fingerprint": v.get("fingerprint"), "cells": v.get("cells") or []})
    return GateResult("voids", True, "", {"n": 0})


# ── 7 待审增量 ──

def _pending_by_page(vol_dir: Path, pages: list[int]) -> dict[int, tuple[int, int]]:
    """{页: (非 excluded 格数, 待审格数)}；待审口径同 round_check.pending_facts（admit 假且不是 excluded）。
    页 json 顶层键 char_decide／seed_admit 都认（``products_io.layer``）；没有定字产物的页不在结果里。"""
    from ..products_io import DECIDE_STEPS, layer
    out = {}
    for pg in pages:
        for step in DECIDE_STEPS:
            f = vol_dir / step / f"p{pg:04d}.json"
            if f.is_file():
                d = layer(json.loads(f.read_text(encoding="utf-8")))
                n = p = 0
                for col in d.get("columns") or []:
                    for c in col.get("chars") or []:
                        if c.get("channel") == "excluded":
                            continue
                        n += 1
                        p += not c.get("admit")
                out[pg] = (n, p)
                break
    return out


def gate_pending(vol: str, pages: list[int], main_root: Path, cand_root: Path, *,
                 per_page_min: int = PENDING_PER_PAGE_MIN, per_page_frac: float = PENDING_PER_PAGE_FRAC,
                 per_vol: int = PENDING_PER_VOL) -> GateResult:
    """每页「新开待审」＝候选待审格数 − main 待审格数（按数比，不按格号：重切后格号会顺移）。"""
    m = _pending_by_page(Path(main_root) / vol, pages)
    c = _pending_by_page(Path(cand_root) / vol, pages)
    rows, over, total = [], [], 0
    for pg in pages:
        _nm, pm = m.get(pg, (0, 0))
        nc, pc = c.get(pg, (0, 0))
        d = pc - pm
        lim = max(per_page_min, math.ceil(per_page_frac * nc))
        rows.append({"page": pg, "cells": nc, "main": pm, "new": pc, "delta": d, "limit": lim})
        total += max(d, 0)
        if d > lim:
            over.append(f"p{pg} +{d}（限 {lim}）")
    problems = list(over)
    lack = [pg for pg in pages if pg not in c]
    if lack:
        problems.append(f"候选包这些页没有定字产物 {lack}")
    if total > per_vol:
        problems.append(f"全册新开 {total}（限 {per_vol}）")
    return GateResult("pending", not problems, "；".join(problems), {"pages": rows, "total": total})


# ── 准备、取输入、跑全套 ──

def prepare(ws: Path, vol: str, pages: list[int], *, run=subprocess.run) -> None:
    """过闸前：``guji db pull --force``（一次性副本，丢本机改动无妨）；删受影响页的列缓存，免得 seg check 拿旧列图误报。"""
    run(["guji", "db", "pull", "-w", str(ws), "--force"], check=True)
    cache = Path(ws) / "cache" / vol
    want = {f"p{p:04d}" for p in pages}
    for d in cache.glob("column_*"):
        for f in list(d.iterdir()) if d.is_dir() else []:
            if any(f.name.startswith(k) for k in want):
                shutil.rmtree(f) if f.is_dir() else f.unlink()


def fetch(vol: str, main_label: str, cand_label: str, work: Path) -> tuple[Path, Path, dict, dict]:
    """两个包各取到 ``work/main``、``work/cand``（不动工作区产物）；返回 (main 根, 候选根, main versions, 候选 versions)。"""
    from ..datastore import packs as P
    work = Path(work)
    out = []
    for name, label in (("main", main_label), ("cand", cand_label)):
        root = work / name
        P.fetch_products(vol, root, label, force=True)
        out.append(root)
    mv = (P.pack_manifest(vol, main_label) or {}).get("versions") or {}
    cv = (P.pack_manifest(vol, cand_label) or {}).get("versions") or {}
    return out[0], out[1], mv, cv


def roundcheck_argv(job: PlannedJob, candidate_label: str, *, ledger_book: str | None = None) -> list[str]:
    """交 roundcheck 单的 ``guji job submit`` 参数：只查这些页，对照包写现行 main 的标签（不写 main）。"""
    r = job.recipe
    argv = ["job", "submit", "--kind", "roundcheck", "--book", job.vol, "--book-id", job.book,
            "--pages", ",".join(map(str, sorted(job.pages))), "--rc-pack", candidate_label, "--rc-main", r.main_label]
    if r.cv:
        argv += ["--cv", r.cv]
    if ledger_book:
        argv += ["--rc-ledger-book", ledger_book]
    if r.manager_min:
        argv += ["--manager-min", r.manager_min]
    return argv + ["--why", f"自动重算过闸：{job.vol} 第 {','.join(map(str, sorted(job.pages)))} 页 候选 {candidate_label}"]


def roundcheck_summary(rc_job: int, conn=None) -> dict | None:
    """任务库里 roundcheck 单的 summary（``output/roundcheck`` 结果）；没跑完、没这条 → None。"""
    from ..jobs import store as S
    c = conn or S.connect()
    for r in S.results(c, rc_job, "output"):
        if r.get("name") == "roundcheck":
            d = r.get("data")
            d = json.loads(d) if isinstance(d, str) else d
            return (d or {}).get("summary")
    return None


def run_all(job: PlannedJob, candidate_label: str, job_id: int, *, rc_job: int | None = None, rc: dict | None = None,
            work: Path | None = None, ws: Path | None = None, expect_versions: dict | None = None,
            voids_report: dict | None = None, ruled_u: set[int] | None = None) -> list[GateResult]:
    """七道闸全跑一遍，返回各闸结果（不管前面过没过都跑完，账里看得全）。

    ``job_id``：产出候选包的补跑单号（记账用）；``rc_job``／``rc``：roundcheck 单号或已取到的 summary；
    ``work``：取包的临时目录；``ws``：过闸用的一次性工作区（已 ``prepare``，uid／作废演练要它；不给这两道记「没做」）；
    ``expect_versions``：配方要的版本（缺省＝main 包的）；``voids_report``：调用方已做的推库演练（W7 先在副本上走完
    标 main 后的本机步骤再演练），不给且有 ``ws`` 就在 ``ws`` 上演练。"""
    import tempfile

    from .. import seg_pin as sp
    from .._cv import ProductStore
    vol, pages = job.vol, sorted(job.pages)
    if ws is not None:     # 钉子账、身份账、推库演练都按工作区读（同 round_check.run）
        os.environ["GUJI_WORKSPACE"] = str(Path(ws).resolve())
    if rc is None and rc_job is not None:
        rc = roundcheck_summary(rc_job)
    tmp = None
    if work is None:
        tmp = tempfile.TemporaryDirectory(prefix=f"gates-{vol}-")
        work = Path(tmp.name)
    try:
        mroot, croot, mv, cv = fetch(vol, job.recipe.main_label, candidate_label, Path(work))
        store = ProductStore(croot)
        items = sp.read_items(sp.items_path()) if ws is not None else []
        out = [gate_purity(vol, pages, mroot, croot, main_versions=mv, cand_versions=cv, expect_versions=expect_versions)]
        out.append(gate_pins(vol, pages, items, store) if ws is not None
                   else GateResult("pins", False, "没给工作区，钉子没核"))
        out.append(gate_seg(vol, pages, mroot, croot, rc))
        out.append(gate_scope(vol, pages, mroot, croot, pin_cols(items, vol, pages)) if ws is not None
                   else GateResult("scope", False, "没给工作区，钉子列不知道"))
        try:
            drill = uid_drill(vol, store, pages) if ws is not None else None
        except (Exception, SystemExit) as e:  # noqa: BLE001 —— 演练出错＝这道不过，原因记账
            drill, err = None, f"{type(e).__name__}: {e}"[:300]
            out.append(GateResult("uid", False, f"uid 演练出错：{err}"))
        if not any(r.name == "uid" for r in out):
            out.append(gate_uid(drill, rc, ruled_u))
        if voids_report is None and ws is not None:
            try:
                voids_report = voids_drill(ws)
            except (Exception, SystemExit) as e:  # noqa: BLE001
                out.append(GateResult("voids", False, f"推库演练出错：{type(e).__name__}: {e}"[:300]))
        if not any(r.name == "voids" for r in out):
            out.append(gate_voids(voids_report))
        out.append(gate_pending(vol, pages, mroot, croot))
        for r in out:
            r.data.setdefault("job_id", job_id)
        return out
    finally:
        if tmp is not None:
            tmp.cleanup()
