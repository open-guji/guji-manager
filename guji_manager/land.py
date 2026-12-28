"""`guji land`：出包后的收尾——新待审格对着中心库条目对账，没变不动、变了就地覆盖（GM4 11-24，sheldon 定）。

边界（sheldon 11-23 定）：cv pipeline 只出产物；之后所有对外交互（对账、推库、传图、发站、book-text）归 guji-manager。
`guji pipeline <管线> <册> --land`：先调 cv 跑管线，再做本命令的收尾（见 ``steps.route``）。

一册的收尾：
1. 取新待审格（cv 的 ``pending-cells`` 入口，从本机现成 products 算，不取包；也可 ``--pending-json`` 直接给）；
2. 对该册条目 ``pending_items.reconcile``（先指纹后格号，没变不动，变了 ver+1，没有的新开、开着而新单没有的 closed）；
3. 条目一格没变：不写、不推、不发站；
4. 有变：条目带上单格图→传 R2→存条目→``guji db sync --only`` 只推条目文件（11-28 起不再导出整张单；
   推不成留 ``_land/needs_sync.json``，下次先补推）→只发有变的册（串行、等空闲、被取消重发）→核线上格数。

缺省只出计划（dry-run），``--apply`` 才真写（``guji pipeline … --land`` 只计划，``--land-apply`` 才 apply）。
卡片字段并入次序（CV4 11-24）：pending_cells（带复审格、自检放上单的格）→卡片→复审→自检→待审原因→锚点原因→相似字字形图（见 ``prepare``）。
**真产物没验过**（云端无 torch/cv2），先在有环境的容器上跑只读计划，计数合理再 ``--apply``。
"""
from __future__ import annotations
from . import waive as _waive
from guji_manager import resources as _res

import argparse
import copy
import json
import os
import subprocess
import sys
from pathlib import Path

from .review import pending_items as P
from .swap import current_main
from .util import jsonio as _jsonio

ORIGIN_PIPELINE = "pipeline"                    # 条目来源（origin）：机器出的格一律写这个，不带批号、不带哪个包（包信息不进条目来源）
HAND_SRC = ("human:", "script:")          # 人工加的格、手加格（swap-hand-cells）不被机器对账关掉
CHANGE_KEYS = ("开", "改", "挪格", "图变", "重开", "关")


def frames_of(book: str, us: dict[str, int] | None) -> dict[str, dict]:
    """{格号: 框}：本次各格按 u 取现行切分的框（条目顶层 `box`，CV0 12-23）。取不到的格不给（不猜）；册没账、取框出错＝不给，不挡 land。
    `GUJI_ITEM_BOX=0` 关。"""
    if not _waive.refuse_off("GUJI_ITEM_BOX") or not us:
        return {}
    try:
        from .review.item_frame import frame_of_u
        memo: dict = {}
        out = {}
        for cell, u in us.items():
            b = frame_of_u(book, int(u), memo)
            if b:
                out[P.norm_cell(cell)] = b
        return out
    except Exception:                                   # noqa: BLE001 —— 取框是附带的，不挡对账
        return {}


def _skip_page_basis(base_hb, book: str):
    """登记为不出书文的页（册配置 text_skip_pages）：卡没有地方落字，「页已登记不出书文」本身就是合格的关卡理由，照旧关并写明；
    格上有人裁／读者票的不关（单列「登记不出书文页·有人裁」）；有 u 却读不到库（base_hb 为 None）判不了有没有人裁，也不关。
    其余页走 base_hb（读不到库＝都不关）。"""
    from .text_skip import skip_pages
    try:
        skip = set(skip_pages(book))
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001
        skip = set()
    why: dict = dict(getattr(base_hb, "why", {}) or {})

    def _pg(cell):
        try:
            return int(str(cell).split(":")[-3])
        except (ValueError, IndexError):
            return None

    def hb(r):
        if _pg(r.get("cell")) in skip:
            if r.get("u") is None:
                why[r["id"]] = "页已登记不出书文"
                return True
            if base_hb is None or getattr(base_hb, "human", None) is None:
                return False
            if base_hb.human(r):
                return False
            why[r["id"]] = "页已登记不出书文"
            return True
        return bool(base_hb(r)) if base_hb else False

    def cat(r):
        if _pg(r.get("cell")) in skip:
            return "登记不出书文页·有人裁／未检"
        c = getattr(base_hb, "cat", None)
        return c(r) if c else "其他"
    hb.cat = cat
    hb.why = why
    return hb


def plan_book(store: P.ItemStore, cells: list[dict], *, src: str, fps: dict[str, str] | None = None, by: str = "",
              us: dict[str, int] | None = None, stamps: dict[str, str] | None = None, boxes: dict[str, dict] | None = None,
              keep_blank=frozenset(), close_missing: bool = True, has_basis=None) -> dict:
    """对账（只在内存里算，不写文件）：返回 reconcile 的计数明细与 ``changed``。
    ``keep_blank``：书文仍是 □ 的格，卡不因新单没列而关；``close_missing=False``：书文读不到时整步跳过关卡（宁可少关）。"""
    work = P.ItemStore(store.path, store.text_id, store.chapter)
    work.items = copy.deepcopy(store.items)
    work.pending = list(store.pending)             # 对账前已追加的行（如还原误重开）一并写出
    res = P.reconcile(work, cells, src=src, fps=fps or {}, by=by, keep_src=HAND_SRC, fp_reopen=False, us=us, stamps=stamps, boxes=boxes,
                      keep_blank=keep_blank, close_missing=close_missing, has_basis=has_basis)
    res["changed"] = any(res[k] for k in CHANGE_KEYS)
    res["_store"] = work
    return res


def detail_rows(old: P.ItemStore, new: P.ItemStore) -> list[dict]:
    """对账前后逐条目比：动作、doc 里哪些键变了、新旧 fp。给 ``_land/land-detail.tsv``（QTW 11-24：要能看出是口径还是新裁定）。"""
    rows = []
    for iid, r in new.items.items():
        o = old.items.get(iid)
        if o is not None and o.get("ver") == r.get("ver"):
            continue
        od, nd = (o or {}).get("doc") or {}, r.get("doc") or {}
        keys = sorted(k for k in set(od) | set(nd) if od.get(k) != nd.get(k))
        rows.append({"cell": r["cell"], "action": ("开" if o is None else str(r.get("op") or "")), "id": iid,
                     "old_state": (o or {}).get("state", ""), "new_state": r.get("state", ""),
                     "old_fp": (o or {}).get("fp", ""), "new_fp": r.get("fp", ""),
                     "old_cell": (o or {}).get("cell", ""), "src": r.get("src", ""), "doc_keys": ",".join(keys)})
    return sorted(rows, key=lambda x: P.cell_sort_key(x["cell"]))


def atomic_write(path: Path, text: str) -> None:
    """先写临时文件再 rename：盘满写一半时不留 0 字节的状态文件（QTW 11-25 alt-tried.json）。"""
    _jsonio.write_text_atomic(path, text)


def read_json(path: Path, default=None):
    """状态文件读不出来、是 0 字节或写坏了，就当没有（调用方重新生成），不报 JSONDecodeError 退出。"""
    return _jsonio.read_json(path, default)


def write_detail(ws: Path, book: str, rows: list[dict]) -> Path:
    f = ws / "reports" / book / "_land" / "land-detail.tsv"
    f.parent.mkdir(parents=True, exist_ok=True)
    cols = ["cell", "action", "id", "old_state", "new_state", "old_fp", "new_fp", "old_cell", "src", "doc_keys"]
    f.write_text("\t".join(cols) + "\n" + "".join("\t".join(str(r[c]) for c in cols) + "\n" for r in rows), encoding="utf-8")
    return f


def write_no_u(ws: Path, book: str, text_id: str, rows: list[dict]) -> Path:
    """册有身份账而没 u、被拦下没开条目的格的清单（书、册、格、候选、原因）。每趟 land 重写：这些格只要还在单上就会再列，不会丢；
    给「补登撤回换包后的字格编号」线补 u 后再开单。"""
    f = ws / "reports" / book / "_land" / "no_u.tsv"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("书\t册\t格\t候选\t待审原因\t拦下原因\n" + "".join(
        f"{text_id}\t{book}\t{r['cell']}\t{r['cands']}\t{r['why']}\t{r['reason']}\n" for r in rows), encoding="utf-8")
    return f


def human_deduct(store: P.ItemStore, cells: list[dict], human: set[str],
                 human_us: set[int] | None = None, us_of: dict[str, int] | None = None) -> tuple[list[dict], list[str]]:
    """旧做法里 pending_route 把「已有人裁」的格从新单扣掉；对账后这件事归条目：条目里没有这一格、而事件里已有人裁的，
    不新开待审条目（否则「已定的格」被当新判开出来，QTW 11-24 的 61:1:7 就是这类嫌疑）。复审格（recheck）不扣。
    ``human`` 是有人裁的格号集合（裸 id，不带册号，cv ``human_chars`` 过绑定表后的现格号）。返回 (留下的 cells, 被扣的格号)。

    **并集口径**（A1，用户 2026-11-30 定「先走并集，后续要修复」）：认格同时用两把键，任一命中就算——
    - 「有人裁」：格号在 ``human`` 里，**或**这一格的 u（``us_of[格号]``）在 ``human_us``（人裁格的 u 集合）里；
    - 「已有条目」：格号在条目里，**或**这一格的 u 在条目的 u 里（条目停在旧格号、同 u：格号漂了也算有，别当「没条目」扣掉，
      否则 reconcile 会把那个条目当「机器不再判待审」关掉）。
    不传 ``human_us``／``us_of`` 时与旧口径逐位相同；册没有字格身份账时 ``us_of`` 为空，也退化成旧口径。
    **只按 u 不行**：库里落定事件 60% 没有 u（11-25 前约 80%），条目也有没 u 的，只按 u 会漏扣约 90%（见审计报告 A1）。
    **后续要修复**：等事件和条目的 u 补齐后，把「按格号」那把键退成兜底（审计报告第九节 A1）。"""
    have = {r["cell"] for r in store.items.values()}
    have_u = {r["u"] for r in store.items.values() if r.get("u") is not None}
    hu = human_us or set()
    uo = us_of or {}
    keep, drop = [], []
    for c in cells:
        cell = P.norm_cell(c.get("cell") or "")
        u = uo.get(cell)
        hit = cell in human or (u is not None and u in hu)
        had = cell in have or (u is not None and u in have_u)
        if hit and not had and not c.get("recheck"):
            drop.append(cell)
        else:
            keep.append(c)
    return keep, drop


#: 这些键有变要写（网站看得见的候选字、AI 摘要）；doc 里别的键只是噪声，不单独触发写
VISIBLE_KEYS = ("alt", "cands", "ai", "dnote", "dout", "refs", "pending_reason")   # pending_reason：重标待审原因（GUJI-788）只改它，不算结构变也要写（脉经 12-11）


def alt_changed(old: P.ItemStore, new: P.ItemStore, cells: list[str]) -> list[str]:
    """doc 级改动里网站看得见的键有变的格：相似字（``alt``）空→有或变了（出单时 audit alt 没跑，网站显示「机器没定出字」），
    点校 AI 摘要（``ai``／``dnote``／``dout``／``refs``，以及 src=punct_llm 的 ``ctx``）新增或变了（QTW 11-27：031 的 8 格摘要算进「改」却没写）。"""
    out = []
    for cell in cells:
        o, n = old.find(cell), new.find(cell)
        if not (o and n):
            continue
        od, nd = o[0].get("doc") or {}, n[0].get("doc") or {}
        # alt（旧候选）按列表比；cands（cands/1，网站优先读它）与摘要类键按值比。只有 cands 变了也要写（清理审计 3.1）
        if any((od.get(k) or []) != (nd.get(k) or []) for k in ("alt",)) \
                or any(od.get(k) != nd.get(k) for k in VISIBLE_KEYS[1:]) \
                or ((nd.get("ctx") if isinstance(nd.get("ctx"), dict) else {}).get("src") == "punct_llm" and od.get("ctx") != nd.get("ctx")):
            out.append(cell)
    return out


def repair_reopened(store: P.ItemStore, by: str = "") -> list[str]:
    """上一版 land 把「已裁复审格＋补 alt」误重开了（op=machine:doc+reopen、人工来源、doc.review=human）：还原成 resolved。
    人裁事件不动，只把条目状态改回（QTW 11-25 004:92:4:14、019:120:6:19）。"""
    out = []
    for r in list(store.items.values()):
        if (r["state"] == "open" and str(r.get("src") or "").startswith(HAND_SRC) and r.get("op") == "machine:doc+reopen"
                and (r.get("doc") or {}).get("review") == "human"):
            store.put(r, op="machine:restore-resolved", by=by, why="land: 误重开还原（人裁格补 alt 不改状态）", state="resolved")
            out.append(r["cell"])
    return out


def warm_incomplete(ws: Path, book: str) -> bool:
    """上次 cache warm 没跑完（被杀、超时）：``cache/<册>/_warm_progress.json`` 里已完成页数少于总数。"""
    try:
        d = json.loads((Path(ws) / "cache" / book / "_warm_progress.json").read_text(encoding="utf-8"))
        return bool(d.get("total")) and len(d.get("done") or {}) < d["total"]
    except (OSError, ValueError, AttributeError):
        return False


class WarmIncomplete(SystemExit):
    """缓存预热没完成：land 明确退出（码 3），不去起另一轮单进程逐页渲染。"""


def cache_is_cold(ws: Path, book: str, enough: int = 20) -> bool:
    """这册的字块缓存（``<ws>/cache/<册>``）空或几乎空：human_cells 要进程内逐页渲 cell_shrink／column_warp，
    全唐文 004（204 页）单进程 30 多分钟，先并行 warm 只要 4 分钟（QTW 11-27）。"""
    d = Path(ws) / "cache" / book
    if not d.is_dir():
        return True
    n = 0
    for _root, _dirs, files in os.walk(d):
        n += len(files)
        if n >= enough:
            return False
    return True


WARM_GB_PER_JOB = 2.0     # 每个 cache warm worker 按 2G 内存估（读页图＋切框）；内存不够就少开


def warm_jobs(jobs: int | None = None) -> int:
    """cache warm 的并行数：显式给的照用；否则取核数，再按可用内存（每 worker 约 2G）压低，至少 1（GM2 12-28：康熙 04 子进程没传 --jobs，单进程逐页 108 分钟）。"""
    if jobs:
        return max(1, int(jobs))
    n = os.cpu_count() or 1
    try:
        for ln in open("/proc/meminfo", encoding="utf-8"):
            if ln.startswith("MemAvailable:"):
                n = min(n, int(int(ln.split()[1]) / 1024 / 1024 / WARM_GB_PER_JOB))
                break
    except (OSError, ValueError, IndexError):
        pass
    return max(1, n)


def warm_if_cold(ws: Path, book: str, jobs: int | None = None) -> bool:
    """缓存空就先 ``cache warm --book <册> --jobs <核数>``（进度由 warm 自己打）；返回是否真跑了。
    盘不够、超时、出错只告警：human_cells 照样能算，只是慢。"""
    if not cache_is_cold(ws, book) and not warm_incomplete(ws, book):
        return False
    import shutil
    free = shutil.disk_usage(ws).free / 2 ** 30
    if free < MIN_FREE_GB:
        print(f"⚠ {book} 字块缓存是空的，但盘只剩 {free:.1f}G（<{MIN_FREE_GB:g}G）：不预热，算人裁会慢（先 land --disk-report 清盘）", file=sys.stderr)
        return False
    jobs = warm_jobs(jobs)
    print(f"⚠ {book} 字块缓存是空的：先并行 cache warm（--jobs {jobs}），免得算人裁时单进程逐页渲染", file=sys.stderr)
    env = {**os.environ, "GUJI_WORKSPACE": str(ws)}
    cmd = [sys.executable, "-m", "open_guji_cv.cli_v2", "cache", "warm", "--book", book, "-w", str(ws), "--jobs", str(jobs)]
    ok = run_killing(cmd, env, WARM_TIMEOUT)
    if not ok or warm_incomplete(ws, book):
        try:
            fl = json.loads((Path(ws) / "cache" / book / "_warm_progress.json").read_text(encoding="utf-8")).get("failed") or {}
        except (OSError, ValueError):
            fl = {}
        if fl:
            print(f"  失败的页（共 {len(fl)} 页，前 10）：" + "；".join(f"p{k}：{v[:80]}" for k, v in list(fl.items())[:10]), file=sys.stderr)
            print(f"  某页一直失败、看过决定先放着：把页号写进 cache/{book}/_warm_skip.txt（逗号分隔），再重跑；跳过的页字块之后现切，会慢。", file=sys.stderr)
        print(f"✗ {book} 缓存未齐：cache warm {'超过 %d 分钟没完，已终止' % (WARM_TIMEOUT // 60) if not ok else '没跑完'}。"
              f"已热的页已落盘，重跑同一条命令会接着热，不会从头来；land 在这里退出（码 3），不再另起一轮逐页渲染。", file=sys.stderr)
        raise WarmIncomplete(3)
    return True


def human_cells(ws: Path, book: str) -> set[str]:
    """事件日志里这一册有人裁的格号（cv ``human_chars``：后到覆盖、过绑定表）；读不了就抛，不当「没有」。"""
    from ._cv import human_chars
    os.environ["GUJI_WORKSPACE"] = str(ws)
    return {P.norm_cell(k) for k in human_chars(book)}


def summarize(res: dict) -> str:
    parts = [f"{k}{len(res[k])}" for k in CHANGE_KEYS if res[k]]
    blocked = res.get(P.BLOCKED_KEY) or []
    tail = f"；被拦（已有人答过、没写重问理由）{len(blocked)} 格" if blocked else ""
    return ("没变（%d 格不动）" % res["不变"] if not res["changed"] else "，".join(parts) + f"，不动 {res['不变']}") + tail


def products_of(ws: Path) -> Path:
    """cv 的 ``products_root()`` 不收参数、按 ``GUJI_WORKSPACE`` 找（旧签名；新版也兼容无参）：先设环境变量再无参调用。"""
    from ._cv import products_root
    os.environ["GUJI_WORKSPACE"] = str(ws)
    return Path(products_root())


def cv_pending_cells(ws: Path, book: str, out_dir: Path, extra: list[str] | None = None) -> dict:
    """cv 的纯函数入口（cv #1835，经门面）：本机现成 products → 新待审格。只读，不碰中心库／R2／网站／book-text。
    返回 ``{cells, fps, digest, …}``；不再出单格图（2026-12-04：网站用整页图＋坐标截取）。"""
    from .feedback.pending_cells import pending_cells
    out_dir.mkdir(parents=True, exist_ok=True)
    return pending_cells(products_of(ws), book, extra=extra or (), images=False, out_dir=out_dir)


def db_only(ws: Path, verb: str, paths: list[str], force: bool = False) -> int:
    """``guji db pull|sync -w <ws> --only <路径>…``（CV0，manager #901）：只拉／推这些路径，范围外不动、不碰字形库、不重建 glyph.db。
    要先整体 pull 过一次（状态文件）；推时范围内文件被别人改报 StaleBase，用 sync（合并）不用 push；事件撞号需整体 sync。"""
    cmd = [sys.executable, "-m", "open_guji_cv.cli_v2", "db", verb, "-w", str(ws)]
    for p in paths:
        cmd += ["--only", p]
    if verb != "pull":
        cmd += ["--no-glyph"]
    elif force:
        cmd += ["--force"]
    return subprocess.run(cmd, env={**os.environ, "GUJI_DB_NO_GLYPH": "1", "GUJI_WORKSPACE": str(ws)}).returncode


def apply_changes(ws: Path, book: str, *, data: Path, text_id: str, chapter: str, work: P.ItemStore, sync: bool = True) -> dict:
    """有变的册落地：存条目 → 只推条目文件（``db sync --only``）。

    不再导出整张单：网站由 Worker 直接读库里的条目现拼（``/v1/web/pending-doc``）；不再传单格图（2026-12-04）。"""
    out: dict = {}
    out["written"] = work.save()
    out["cells"] = len(work.by_state(*P.SHOWN))
    if sync:
        rels = [str(P.items_path(data, text_id, chapter).relative_to(data))]
        marker = ws / "reports" / book / "_land" / "needs_sync.json"
        atomic_write(marker, json.dumps({"rels": rels}))      # 推成才删；没推成下次先补推（对账本身已落本机，重算会是「没变」）
        out["synced"] = db_only(ws, "sync", rels) == 0
        if not out["synced"]:
            raise SystemExit(f"✗ {book} db sync --only 没成：条目已写本机，修好后重跑同一条命令（对账是幂等的）")
        marker.unlink(missing_ok=True)
    return out


def uid_gate(data: Path, text_id: str, chapter: str, work: P.ItemStore, *, central: bool = True) -> list[dict]:
    """落地前核这次要追加的条目行：开着且带 u 的，u 要在**中心库**身份账里、且该格号现指这个 u（ZM 12-03；判法见
    ``datastore.pending_u_gate``）。连不上中心库时退回本机账核（推库时 import_scans 还会按中心账再核一遍）。
    没带 u 的条目（殿本无 u 四格等）不核。→ 问题清单，空＝过。"""
    from .datastore import pending_u_gate as G
    rows = [r for r in G.latest_rows(work.pending).values()
            if r.get("state") == "open" and isinstance(r.get("u"), int) and not isinstance(r.get("u"), bool)]
    if not rows:
        return []
    where = f"{text_id}/{chapter}"
    if central:
        try:
            from .datastore.connect import connect
            ws_name = str(json.loads((Path(data) / ".central-state.json").read_text(encoding="utf-8"))["ws"])   # workcopy.STATE
            conn = connect()
            try:
                cur = conn.cursor()
                lrel = G.ledger_rel_for(str(chapter), G.central_ledger_rels(cur, ws_name))
                if lrel is None:
                    return []                              # 中心库没有这册的账：推库闸同样不核
                return G.audit(rows, G.central_ledger(cur, ws_name, lrel), where=where)
            finally:
                conn.close()
        except (Exception, SystemExit) as e:               # noqa: BLE001  连不上库／没令牌／没状态文件：退回本机账
            print(f"⚠ {where} 连中心库取身份账没成（{type(e).__name__}: {e}），按本机账核格号", file=sys.stderr)
    uid_dir = Path(data) / "feedback" / "uid"
    rels = [f"{G.UID_DIR}{f.name}" for f in uid_dir.glob("*.jsonl")] if uid_dir.is_dir() else []
    lrel = G.ledger_rel_for(str(chapter), rels)
    if lrel is None:
        return []
    return G.audit(rows, G.parse_ledger((Path(data) / lrel).read_text(encoding="utf-8").splitlines()), where=where)


def landed_path(ws: Path, book: str) -> Path:
    return ws / "reports" / book / "_land" / "landed.json"


def last_digest(ws: Path, book: str) -> str | None:
    f = landed_path(ws, book)
    try:
        return json.loads(f.read_text(encoding="utf-8")).get("digest")
    except (OSError, ValueError):
        return None


STRUCTURAL = ("开", "挪格", "图变", "重开", "关")        # 条目增减、挪格、图变：一定要动
from . import land_enrich as _E
APPLY_READY = not _E.PENDING_STEPS   # 卡片字段还有没并进 doc 的步（见 land_enrich.PENDING_STEPS）前，doc 级的「改」不可信，不开 --apply


def land(ws: Path, book: str, *, text_id: str, chapter: str, res: dict | None, apply: bool, by: str,
         digest: str | None = None, pull: bool = False, sync: bool = True,
         human: set[str] | None = None, scope_pages: set[int] | None = None) -> dict:
    """一册收尾。``res`` 是 cv ``pending_cells`` 的返回（或 ``{"cells": [...], "fps": {...}}``）。
    ``digest`` 与上次落定相同 → 整册跳过（不用对账）。"""
    from .datastore.workcopy import data_dir
    data = data_dir(ws)
    items_rel = str(P.items_path(data, text_id, chapter).relative_to(data))
    if digest and digest == last_digest(ws, book) and not alt_pending(ws, book, text_id, chapter, res):
        return {"book": book, "changed": False, "skipped": "digest", "summary": "digest 同上次，整册跳过", "items_path": items_rel}
    marker = ws / "reports" / book / "_land" / "needs_sync.json"
    if apply and sync and marker.exists():                       # 上次本机写好了但没推成：先补推
        rels = (read_json(marker, {}) or {}).get("rels") or [items_rel]      # 标记坏了：重推本章条目文件
        if db_only(ws, "sync", rels):
            raise SystemExit(f"✗ {book} 上次没推成的条目文件这次还是推不上（--only {rels}）")
        marker.unlink(missing_ok=True)
    if pull and db_only(ws, "pull", [items_rel, "feedback/events/"] if human is not None else [items_rel]):
        print(f"⚠ {book} 条目文件没拉成（--only {items_rel}）：按本机现有的对账", file=sys.stderr)
    store = P.ItemStore.open(data, text_id, chapter)
    skipped: list[str] = []
    if res and res.get("cells"):        # 册配置 text_skip_pages（重装重复页等）：这几页不出待审（GM2 12-04，#1763）
        from .text_skip import drop_cells, skip_pages
        kept, skipped = drop_cells(res["cells"], skip_pages(book))
        if skipped:
            res = {**res, "cells": kept}
    table_held: list[str] = []
    if res and res.get("cells"):        # 表格格（col≥100000）整类挂起：不出待审、不进网站队列，挂起格数单列报（CV4/CV0 12-22）
        from .table_cols import drop_table_cells
        kept_t, table_held = drop_table_cells(res["cells"])
        if table_held:
            res = {**res, "cells": kept_t}
    deducted: list[str] = []
    if human is not None and res and res.get("cells"):
        from .u_stamp import u_map_lenient
        # 并集口径要的 u：人裁格的 u 集合、本次每格的 u。宽松取（账里没这格不抛、不挡 land）；册没账两边都空，退化成按格号
        us_h, _ = u_map_lenient(book, sorted(human))
        us_c, _ = u_map_lenient(book, [c.get("cell") or c.get("a") or "" for c in res["cells"]])
        kept, deducted = human_deduct(store, res["cells"], human, human_us=set(us_h.values()),
                                      us_of={P.norm_cell(k): v for k, v in us_c.items()})
        res = {**res, "cells": kept}
    from .u_stamp import u_map
    us = u_map(book, [c.get("cell") or c.get("a") or "" for c in res["cells"]], scope_pages=scope_pages)   # 册有字格身份账才有（T2），没账空
    boxes = frames_of(book, us)
    base = P.ItemStore(store.path, store.text_id, store.chapter)
    base.items = copy.deepcopy(store.items)
    restored = repair_reopened(base, by)
    from .review.blank_guard import blank_cells_in_book_text
    _kb = blank_cells_in_book_text(None, text_id, store.chapter) if _waive.refuse_off("GUJI_LAND_BLANK_GUARD") else frozenset()
    _hb = None
    if _kb is not None:                  # 没有合格裁定的卡不因「新单没列」自动关（GM2 12-28）；读不到库＝一张也不关
        from .review.settle_sync import close_basis_checker as basis_checker
        _hb0 = basis_checker(ws, data, text_id, store.chapter, base)
        _hb = _skip_page_basis(_hb0, book)
    plan = plan_book(base, _E.strip_images(keep_old_alt(store, res["cells"])), src=ORIGIN_PIPELINE, fps=res.get("fps") or {}, by=by, us=us,
                     stamps=res.get("stamps") or None, boxes=boxes, keep_blank=_kb or frozenset(), close_missing=_kb is not None,
                     has_basis=_hb)
    if _kb is None:
        print(f"ⓘ {book}：书文 □ 核不了，本次 land 没关任何「新单没列」的卡（配好 GUJI_BOOK_TEXT 后下次 land 会补关）", file=sys.stderr)
    if plan.get("无u"):                       # 册有账而这些格没有 u：不开条目、大声报出（用户 12-23：u 一定要全，不许静默写入）
        nu_file = write_no_u(ws, book, text_id, plan.get("无u明细") or [])
        print(f"   无 u 清单：{nu_file}", file=sys.stderr)
        print(f"⚠ {book} 有 {len(plan['无u'])} 格没有 u，没开条目：{' '.join(plan['无u'][:12])}{' …' if len(plan['无u']) > 12 else ''}"
              f"（先 guji uid advance {book} 入账；明知如此才设 --waive allow_pending_no_u=1）", file=sys.stderr)
    structural = [k for k in STRUCTURAL if plan[k]]
    alt_chg = alt_changed(store, plan["_store"], plan["改"])      # 相似字（alt）空→有、或变了：要写，别当「只是 doc 噪声」
    if alt_chg:
        structural.append("alt")
    if restored:
        structural.append("restore")
    if apply:                                   # 被拦（已有人答过）指标：真对账跑完才写 progress_metric（含 0），干跑不写
        from .review import reopen_metrics as _RM
        _RM.write(book, chapter, plan)
        _RM.write_no_basis(book, chapter, plan)
    detail = write_detail(ws, book, detail_rows(store, plan["_store"]))
    out = {"book": book, "changed": bool(structural), "alt_changed": alt_chg, "restored": restored, "no_u": plan.get("无u") or [], "no_u_file": str(ws / "reports" / book / "_land" / "no_u.tsv") if plan.get("无u") else None,
           "summary": summarize(plan) + (f"，alt 更新 {len(alt_chg)} 格" if alt_chg else ""), "items_path": items_rel, "detail": str(detail), "deducted": deducted,
           "doc_only": [] if structural else plan["改"], "text_skipped": skipped, "table_held": len(table_held)}
    if apply:
        if not APPLY_READY:
            raise SystemExit("✗ --apply 暂不开放：卡片字段还有没并进条目 doc 的步（见 land_enrich.PENDING_STEPS）")
        if out["changed"]:
            from .datastore import pending_u_gate as G
            bad = uid_gate(data, text_id, chapter, plan["_store"])
            if bad:
                out["uid_gate"] = bad
                if not G.allowed():
                    raise SystemExit(f"✗ {book} " + G.message(bad))
            out.update(apply_changes(ws, book, data=data, text_id=text_id, chapter=chapter, work=plan["_store"],
                                     sync=sync))
        f = landed_path(ws, book)
        atomic_write(f, json.dumps({"digest": digest, "pack": current_main(ws, book), "at": P.now()}))
    return out


def verify_live(text_id: str, n: int, want_cells: int | None = None, minutes: float = 6.0) -> bool:
    """发站后从读者侧看：网站 ``/api/pending`` 取得到这一章（由条目现拼，只含开着、没落定的格，数目不必等于本地条目数，所以不比格数）。"""
    import time
    from .pending_doc import PendingDocError, fetch_pending_doc_n
    end = time.time() + minutes * 60
    while True:
        try:
            if isinstance(fetch_pending_doc_n(text_id, n, timeout=30).get("cells"), list):
                return True
        except PendingDocError:
            pass
        if time.time() > end:
            return False
        print(f"  核线上 {text_id} 册 {n}：还没读到，{int(end - time.time())} 秒内每 20 秒再试", file=sys.stderr, flush=True)
        time.sleep(20)


MIN_FREE_GB = _res.get("LAND_MIN_FREE_GB")   # 补拉原图＋字块缓存前至少要有这么多空盘
WARM_TIMEOUT = 3600      # source pull／cache warm 每步最多等这么久，超时清楚报错、不整趟退出
HEARTBEAT = 120          # run_killing 等子进程时每隔这么久打一行进度
ALT_TIMEOUT = 900        # 每册 audit alt 最多等这么久，出不来快速告警，别拖整趟


def run_killing(cmd: list, env: dict, timeout: float) -> bool:
    """跑子进程，超时连同它的孙进程（cache warm 的 worker）一起杀掉；返回 True＝在时限内结束（不论退出码）。"""
    import signal
    import time
    p = subprocess.Popen(cmd, env=env, start_new_session=True)
    t0 = time.monotonic()
    try:
        while True:             # 每 HEARTBEAT 秒说一句还在跑（12-28：康熙 04 等了 108 分钟没有一行输出）
            left = timeout - (time.monotonic() - t0)
            if left <= 0:
                raise subprocess.TimeoutExpired(cmd, timeout)
            try:
                p.wait(timeout=min(HEARTBEAT, left))
                return True
            except subprocess.TimeoutExpired:
                if time.monotonic() - t0 >= timeout:
                    raise
                print(f"  … {' '.join(map(str, cmd[3:6]))} 还在跑，已 {int((time.monotonic() - t0) // 60)} 分钟（上限 {int(timeout // 60)} 分钟）", file=sys.stderr, flush=True)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, AttributeError):
            p.kill()
        p.wait()
        return False


def _norm_id(book: str, c: str) -> str:
    return c if c.startswith(f"{book}:") else f"{book}:{c}"


def ensure_alt_cards(ws: Path, book: str, cells: list[str], recheck: str | None = None, need_alt: list[str] | None = None) -> None:
    """卡片文件（``reports/<册>/<册>.cards.alt.json``，``guji audit alt`` 的输出）缺待审格就先补出：
    不补的话 land 出来的条目没有相似字，网站显示「机器没定出字」（QTW 11-24：全唐文 36 格）。出不来只告警，不拦（报缺几格）。
    ``need_alt``＝手加／已有条目但没 alt 的格：它们在旧卡片文件里常常有卡（放行的卡、没 alt），光「有卡」不算，要卡上真有 alt
    （QTW 11-25：002/004/019 那几格卡片文件早就有、没 alt，所以一直没补跑）。
    取不到字块图（清盘后 cache／原图没了）→ 自动 source pull＋cache warm 再算一遍（001:35:8:22a、001:66:2:15）。"""
    need_alt = need_alt or []

    def lacking() -> tuple[set[str], set[str]]:
        cards = _E.load_cards(ws, book)
        have = {_norm_id(book, h) for h in cards}
        miss = {_norm_id(book, c) for c in cells} - have
        noalt = {_norm_id(book, c) for c in need_alt if not (cards.get(c) or cards.get(_norm_id(book, c)) or {}).get("alt")}
        return miss, noalt

    miss, noalt = lacking()
    tried_f = ws / "reports" / book / "_land" / "alt-tried.json"
    tried = set(read_json(tried_f, []) or [])
    stuck = noalt & tried
    noalt -= tried                                    # 试过一次仍没 alt 的格不反复跑 15 分钟
    if stuck:                                         # 但每次都要说：别让「试过没出」变成静默（QTW 11-26：007 的 16 格、012 的 8 格）
        print(f"⚠ {book} 有 {len(stuck)} 格试过仍算不出相似字（见 _land/alt-tried.json，删了它才会重试）：{sorted(stuck)[:8]}", file=sys.stderr)
    if not (miss or noalt):
        return
    # 总入口是 cv 的 cli_v2（manager 命令经入口点并进来；`guji-manager` 自己没有 audit）
    base = [sys.executable, "-m", "open_guji_cv.cli_v2"]
    env = {**os.environ, "GUJI_WORKSPACE": str(ws)}
    cmd = [*base, "audit", "alt", book, "-w", str(ws)]
    if recheck:
        cmd += ["--extra", str(recheck)]

    def run_once() -> int | None:
        print(f"⚠ {book} 卡片缺 {len(miss)} 格、{len(noalt)} 格卡上没相似字，先跑 guji audit alt（最多 {ALT_TIMEOUT // 60} 分钟）", file=sys.stderr)
        try:
            return subprocess.run(cmd, env=env, timeout=ALT_TIMEOUT).returncode
        except subprocess.TimeoutExpired:
            print(f"⚠ {book} audit alt 超时（{ALT_TIMEOUT} 秒），不再等：缺相似字的格上线会没有候选字", file=sys.stderr)
            return None

    rc = run_once()
    if rc is None:
        return
    miss2, noalt2 = lacking()
    if (rc or miss2 or (noalt2 - tried)):
        # 清盘后原图／字块缓存没了：补拉再算一遍
        import shutil
        free = shutil.disk_usage(ws).free / 2 ** 30
        if free < MIN_FREE_GB:
            print(f"✗ {book} 仍缺相似字，但盘只剩 {free:.1f}G（补拉原图＋字块缓存要 ≥{MIN_FREE_GB:g}G）：不补拉，这册相似字缺的格先放着。"
                  f"先清盘（land --disk-report），再单跑这册", file=sys.stderr)
            return
        print(f"⚠ {book} 仍缺相似字：自动 source pull＋cache warm 后重算", file=sys.stderr)
        pages = sorted({int(c.split(":")[1]) for c in (miss2 | noalt2) if c.split(":")[1:2] and c.split(":")[1].isdigit()})
        warm = ["cache", "warm", "--book", book, "-w", str(ws), "--jobs", str(warm_jobs()), *(["--pages", ",".join(map(str, pages))] if pages else [])]   # 只 warm 缺图的页，不整册
        for sub in (["source", "pull", book, "-w", str(ws)], warm):
            if not run_killing([*base, *sub], env, WARM_TIMEOUT):
                print(f"✗ {book} {' '.join(sub[:2])} 超过 {WARM_TIMEOUT // 60} 分钟没完（盘慢或盘快满？）：已终止，放弃补拉，这册缺相似字的格先放着，修好后单跑这册", file=sys.stderr)
                return
        miss, noalt = miss2, noalt2
        rc = run_once()
        if rc is None:
            return
        miss2, noalt2 = lacking()
    # 试过仍没 alt 的格记下来，下次不再为它们空跑
    try:
        atomic_write(tried_f, json.dumps(sorted(tried | noalt2), ensure_ascii=False))
    except OSError as e:        # 盘满：不拦，下次重新试
        print(f"⚠ {book} 写不了 {tried_f.name}（{e}）", file=sys.stderr)
    if rc or miss2 or noalt2:
        print(f"⚠ {book} audit alt 退出 {rc}，仍有 {len(miss2)} 格没卡片、{len(noalt2)} 格卡上没相似字（环境缺 torch／权重／原图？）：这些格上线会没有候选字：{sorted(miss2 | noalt2)[:8]}", file=sys.stderr)


def alt_pending(ws: Path, book: str, text_id: str, chapter: str, res: dict | None) -> bool:
    """册里有开着、doc 没有 alt 的条目，而这次新判里它已带 alt（要写）：不能按 digest 整册跳过（QTW 11-25：004、019、001）。"""
    have = {c.get("cell"): c for c in (res or {}).get("cells") or [] if c.get("alt")}
    if not have:
        return False
    return any(cell in have for cell in hand_without_alt(ws, book, text_id, chapter))


CANDS_TIMEOUT = 40 * 60


def cands_prereqs_missing(ws: Path, book: str) -> str | None:
    """候选字线现算（`audit cands`）要的东西齐不齐；缺了返回一句原因，齐了返回 None。
    要：①这册的字块缓存（`<ws>/cache/<册>`，空就取不到字块图）；②cv 能 import 候选字模块（装了 torch）；③CNN 权重与全字表向量索引
    （`guji model fetch`、`guji cache pull-rare-index`）。缺了不去跑：`audit cands` 最长 40 分钟，缺环境的机器白等一次又出不来
    （清理审计 11-29：缺省开 cands 但不拖慢缺环境的机器）。"""
    if cache_is_cold(ws, book):
        return f"{book} 字块缓存是空的（先 cache warm）"
    try:
        from ._cv import cands_prereq_missing
        return cands_prereq_missing()          # cv：CNN 权重、全字表向量索引
    except Exception as e:           # noqa: BLE001  没装 torch／cv 太旧没有这个名字：当缺环境，不拦 land
        return f"候选字模块不可用（{type(e).__name__}: {str(e)[:60]}）"


def ensure_cands(ws: Path, book: str) -> bool:
    """候选字线：给这册待审卡现算 cands/1（``guji audit cands``：3c 按图候选＋4b 上下文排序，不重跑整册），
    读 ``cards.alt.json`` 的卡、写 ``cards.cands.json``，``load_cards`` 再并进条目 doc。缺字块图、缺 r5／全字表向量包、
    超时都只告警、不拦 land（卡上没有 cands，网站退回旧候选；条目里原有的 cands 由 keep_old_alt 保留）。"""
    rep = ws / "reports" / book
    alt_f = rep / f"{book}.cards.alt.json"
    cmd = [sys.executable, "-m", "open_guji_cv.cli_v2", "audit", "cands", book, "-w", str(ws), "--cards-out", str(rep / f"{book}.cards.cands.json")]
    if alt_f.exists():
        cmd += ["--cards", str(alt_f)]
    try:
        rc = subprocess.run(cmd, env={**os.environ, "GUJI_WORKSPACE": str(ws)}, timeout=CANDS_TIMEOUT).returncode
    except subprocess.TimeoutExpired:
        print(f"⚠ {book} audit cands 超时（{CANDS_TIMEOUT // 60} 分钟），这次不带 cands", file=sys.stderr)
        return False
    if rc:
        print(f"⚠ {book} audit cands 没出（退出码 {rc}；缺字块图或向量包？guji cache pull-rare-index），这次不带 cands", file=sys.stderr)
    return not rc


def maybe_ensure_cands(ws: Path, book: str, a) -> str:
    """按旗决定要不要现算候选字：`--audit-cands` 强制跑；`--no-audit-cands` 不跑；都没给＝自动，前置条件齐了才跑、缺了跳过并说一句。
    → "forced"／"off"／"auto"／"skipped"（给测试和日志看）。"""
    if getattr(a, "audit_cands", False):
        ensure_cands(ws, book)
        return "forced"
    if getattr(a, "no_audit_cands", False):
        return "off"
    why = cands_prereqs_missing(ws, book)
    if why:
        print(f"ⓘ {book} 不现算候选字 cands/1：{why}；条目里原有的 cands 保留（keep_old_alt），要强制跑加 --audit-cands", file=sys.stderr)
        return "skipped"
    ensure_cands(ws, book)
    return "auto"


def keep_old_alt(store: P.ItemStore, cells: list[dict]) -> list[dict]:
    """新判里这格没算出 alt（卡片对不上、audit alt 没出）：宁可保留条目里原有的 alt，也不要冲掉（QTW 11-25：019/027 册 22 格候选字没了）。"""
    out = []
    for c in cells:
        if not c.get("alt") or not c.get("cands"):
            live = store.find(c.get("cell") or "")
            odoc = (live[0].get("doc") or {}) if live else {}
            if not c.get("alt") and odoc.get("alt"):
                c = {**c, "alt": odoc["alt"]}
            # 候选字线 cands/1 同理：这次没现算（cards.cands.json 缺、换了台机器 land）就留条目里原有的，别让卡上的候选当天消失
            if not c.get("cands") and odoc.get("cands"):
                c = {**c, "cands": odoc["cands"]}
        out.append(c)
    return out


def hand_without_alt(ws: Path, book: str, text_id: str, chapter: str) -> list[str]:
    """条目里来源是人工／脚本（手加格）、还开着、doc 里没有候选字（alt）的格号：要补 alt。"""
    from .datastore.workcopy import data_dir
    try:
        store = P.ItemStore.open(data_dir(ws), text_id, chapter)
    except (OSError, SystemExit):
        return []
    # 不再只认来源前缀：老单导入的手加格来源是 import:<rev>（QTW 11-25：6 个手加格没补上）；凡开着、没有候选字的条目都并进 extra
    # 已裁（resolved）但仍是复审格（doc.recheck）：照旧显示在单上，网站也要有候选字（QTW 11-25 004:92:4:14）
    return sorted(r["cell"] for r in store.items.values()
                  if (r["state"] == "open" or (r["state"] == "resolved" and (r.get("doc") or {}).get("recheck")))
                  and (not (r.get("doc") or {}).get("alt") or not ((r.get("doc") or {}).get("cands") or {}).get("list")))   # 12-21 CV3：缺 cands 的手加／复审格也并进 extra，由 ensure_cands 现算


def prepare(ws: Path, book: str, a) -> tuple[dict, Path]:
    """取新待审格并按 CV4 的次序并成完整条目 doc：pending_cells（带复审格、自检要放上单的格）→ 卡片字段 → 复审 → 自检
    → 待审原因 → 锚点原因。返回 (res, 输出目录)。"""
    from .swap import chapter_of
    out_dir = ws / "reports" / book / "_land"
    products = products_of(ws)
    rc = _E.read_recheck(Path(a.recheck), book) if a.recheck else {}
    if rc:                                                     # 开卡意图必填（GM4 12-23）：verify_landed＝只为核对落没落；ask_again＝请人再看
        if getattr(a, "recheck_intent", None) not in ("verify_landed", "ask_again"):
            raise SystemExit("✗ --recheck 要写 --recheck-intent verify_landed（只为核对裁定落没落，票字＝书文时对账可自动关）或 ask_again（请人再看，对账不自动关）")
        rc = {c: {**info, "recheck_intent": a.recheck_intent} for c, info in rc.items()}
    rows, kinds = _E.read_seg_flags(Path(a.seg_flags), products, book) if a.seg_flags else ([], [])
    hand = hand_without_alt(ws, book, a.text_id, chapter_of(book))          # 手加格没有候选字：补 alt（只补这一个键）
    res = cv_pending_cells(ws, book, out_dir, extra=list(rc) + hand)
    added = _E.seg_added_cells(rows, kinds, {c["cell"] for c in res["cells"]})
    if added:
        res = cv_pending_cells(ws, book, out_dir, extra=list(rc) + hand + added)
    cv_reasons = _E.cv_reason_snapshot(res["cells"])      # cv 收尾直写的送审原因（merge_cards 之前取）
    gone = [h for h in hand if h not in {c["cell"] for c in res["cells"]}]
    if gone:           # cv 没给这些格（取不到格图／不在册）：条目不会对账，也补不上 alt
        print(f"⚠ {book} 有 {len(gone)} 个开着没相似字的条目，cv 没给出它们的格（取不到格图？先 source pull＋cache warm）：{gone[:8]}", file=sys.stderr)
    if a.no_enrich:
        return res, out_dir
    if not getattr(a, "no_audit_alt", False):
        extra_f = None
        if a.recheck or hand:
            extra_f = out_dir / "alt-extra.tsv"
            lines = Path(a.recheck).read_text(encoding="utf-8").splitlines() if a.recheck else []
            extra_f.write_text("\n".join(lines + hand) + "\n", encoding="utf-8")
        ensure_alt_cards(ws, book, [c["cell"] for c in res["cells"]], str(extra_f) if extra_f else None, need_alt=hand)
    maybe_ensure_cands(ws, book, a)
    from .u_stamp import u_map
    _sp = None
    if getattr(a, "only_pages", None):
        from . import land_text as _T
        _sp = set(_T.parse_scope(a.only_pages))
    us0 = u_map(book, [c["cell"] for c in res["cells"]], scope_pages=_sp)
    cells = _E.merge_cards(res["cells"], _E.load_cards(ws, book), _E.load_dian(ws, book), us0, book)    # 点校 AI 摘要按（册，u）挂
    if rc:
        cells = _E.merge_recheck(cells, rc)
    if rows:
        cells, _ = _E.apply_seg(cells, rows, kinds, set(added))
    _gdb = ws / "output" / "glyph.db"
    _gdb = _gdb if _gdb.is_file() and _gdb.stat().st_size > 0 else None   # 待审原因也要库刻例数：只给 cause_db 时 lib_own=None，P01 被误标 C01 stage_missing（脉经 12-11 41 格）
    if _gdb is None and getattr(a, "apply", False) and not _waive.on("land_allow_no_glyphdb"):
        # 没有本机字形库就 land：lib_own=None，所有 P01 等字类格会被默默标成 C01 stage_missing（脉经 12-11 41 格；全唐文 12-16 16→29 格）。
        # 写条目前拒落；只出计划（不加 --apply）照旧。真要无库 land（册本无字形库）加 --waive land_allow_no_glyphdb=<理由> --ticket <号>。
        raise SystemExit(f"✗ {book}：{ws / 'output' / 'glyph.db'} 不存在或为空，land --apply 会把字类待审误标成 C01 stage_missing。"
                         f"先 `guji db pull -w <书仓>`（带 glyph.db）再 land；确无字形库才加 --waive land_allow_no_glyphdb=<理由> --ticket <号>。")
    cells = _E.add_causes(cells, products, book, glyph_db=_gdb, cv_reasons=cv_reasons, cause_db=ws / "output" / "glyph.db", cfg_dirs=[ws])
    if cv_reasons:                      # 过渡期对账：cv 直写的原因与 manager 反推的差异表（一两轮后切读产物）
        stat = _E.write_reason_diff(out_dir / "pending-reason-diff.tsv", book, cells, cv_reasons)
        print(f"  {book} 送审原因对账：cv 直写 {stat['cv_written']} 格，与 manager 反推不同 {stat['differ']} 格（{out_dir / 'pending-reason-diff.tsv'}）", file=sys.stderr)
    if a.export_char and a.text_vdir:
        cells, _ = _E.anchor_reasons(cells, Path(a.export_char), Path(a.text_vdir), chapter_of(book))
    cells = _E.strip_images(cells)
    # digest 纳入并好的 doc（卡片、相似字、成因…）：只看 cv 的格号＋图指纹，audit alt 补跑后会被误判「同上次」整册跳过
    import hashlib
    digest = hashlib.sha1((str(res.get("digest")) + json.dumps(cells, ensure_ascii=False, sort_keys=True)).encode()).hexdigest()
    return {**res, "cells": cells, "digest": digest}, out_dir


def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("land", help="出包后收尾：新待审格对账中心库条目（没变不动，变了就地覆盖）")
    p.add_argument("books", nargs="*", help="册名；经 guji pipeline … --land 来时由 cv 的册参数带入")
    p.add_argument("-w", "--workspace", required=True)
    p.add_argument("--text-id", default=None, help="book-text 条目 id（缺省按工作区取）；（全唐文 995ejelvk0、史記 988g3f0wsu、殿本 96mid1ogzk）")
    p.add_argument("--pending-json", help="直接给新待审格 json（{cells:[…]} 或数组）；只对一册用。缺省调 cv pending-cells")
    p.add_argument("--recheck", help="复审格清单 tsv（格号<TAB>说明<TAB>旧人裁 id<TAB>旧字<TAB>时间），并进条目 doc")
    p.add_argument("--recheck-intent", choices=["verify_landed", "ask_again"], default=None, help="配 --recheck 必填：这批复审卡的开卡意图（verify_landed＝只核对落没落；ask_again＝请人再看）")
    p.add_argument("--no-pull", action="store_true", help="不先 db pull --only 拉这一册的条目文件")
    p.add_argument("--seg-flags", help="同字对照自检旗表 tsv（seg_defect --gate 出的，旁边要有 .meta.json）")
    p.add_argument("--export-char", help="本次导出的 <章>.char.json（算锚点类待审原因 A01–A03 用）")
    p.add_argument("--text-vdir", help="book-text 版本目录（<章>.punct.json／entity.json；算锚点类待审原因用）")
    p.add_argument("--no-publish", action="store_true", help="--apply 后不发站（缺省只发有变的册，一次一批）")
    p.add_argument("--no-human-deduct", action="store_true", help="不按事件日志里的人裁扣掉「条目里没有、但已有人裁」的新判格")
    p.add_argument("--text", action="store_true", help="对账后算 book-text 计划：包放行字与 book-text dev 逐格比（只读，出 reports/<册>/_land/text-plan.tsv）")
    p.add_argument("--text-apply", action="store_true", help="计划里有字要改的册写回 book-text（独立 worktree、local_check、推 dev；1.x 开 PR）；隐含 --text")
    p.add_argument("--book-text", help="book-text 仓目录（--text 用）")
    p.add_argument("--provenance", default=None, help="--text-apply 落 book-text 的提交信息出处（GUJI 卡号／evt_／op_／r 号，缺省取 GUJI_PROVENANCE；换包没有就拒落库）")
    p.add_argument("--only-pages", help="--text／--text-apply 只看这几页或这几列（如 176、47,80、10-12；页:列 如 12:12,54:6、12:3-5；一次一册）：范围外的页和列按 book-text 现行，包与文本的其余差异不落")
    p.add_argument("--clean-products", action="store_true", help="每册收完连 products/<册>（取来的包产物）也清；只在确认包已存 R2（★main）时用")
    p.add_argument("--disk-report", action="store_true", help="只列工作区／数据目录／book-text 各项占多大、哪些能删，不动任何东西")
    p.add_argument("--keep-files", action="store_true", help="每册收完不清 _packs／导出／单格图（缺省清，盘紧的执行机用）")
    p.add_argument("--no-audit-alt", action="store_true", help="卡片缺格时不自动先跑 guji audit alt")
    p.add_argument("--audit-cands", action="store_true", help="强制先给待审卡现算候选字 cands/1（guji audit cands），不管前置条件齐不齐（最长 40 分钟）；缺省是自动：字块图、CNN 权重、全字表向量索引都在才算，缺了跳过并说明")
    p.add_argument("--no-audit-cands", action="store_true", help="不现算候选字 cands/1（条目里原有的保留）")
    p.add_argument("--no-enrich", action="store_true", help="不并卡片字段（只比结构：增减、挪格、图变）")
    p.add_argument("--apply", action="store_true", help="真写条目文件（缺省只出计划）")
    p.add_argument("--run", nargs=argparse.REMAINDER, default=None,
                   help="先跑 cv：其后的参数原样交 `guji-cv pipeline …`，跑完再收尾")


def clean_book(ws: Path, book: str, products: bool = False) -> float:
    """这册收完就清（执行机盘紧，QTW 11-25 只剩 1.5G）：``_packs/*/<册>``（再取就有）、本册导出目录、本册单格图缓存。
    不碰 reports 其余、book-text、数据目录；返回释放的 GB。"""
    import shutil
    from .swap import _du
    freed = 0.0
    # cache/<册>/ 是派生图像 LRU 缓存、products/<册>/ 可由包重取（products 默认不动：本机算出而没存包的产物是唯一一份）
    extra = [ws / "cache" / book] + ([ws / "products" / book] if products else [])
    for p in [*(ws / "_packs").glob(f"*/{book}"), ws / "reports" / book / "_land" / "export", *extra]:
        if p.exists():
            freed += _du(p)
            shutil.rmtree(p, ignore_errors=True)
    for f in (ws / "reports" / book / "_land").glob("*.webp"):      # 单格图已传 R2、条目已落库
        freed += f.stat().st_size / 2 ** 30
        f.unlink(missing_ok=True)
    return freed


def text_step(ws: Path, a, books: list[str], results: list[dict]) -> None:
    """book-text 一步：导出 → 计划（只读）→（--text-apply）有改的册落文本。人裁最高、新覆盖旧的规则同 swap。"""
    from . import land_text as T
    from .datastore.workcopy import data_dir
    from .swap import chapter_of
    if not a.book_text:
        raise SystemExit("✗ --text 要 --book-text <book-text 仓>")
    by = {r["book"]: r for r in results}
    pages = T.parse_scope(a.only_pages) if getattr(a, "only_pages", None) else None
    if pages and len(books) != 1:
        raise SystemExit("✗ --only-pages 一次只对一册")
    for b in books:
        ch = chapter_of(b)
        store = P.ItemStore.open(data_dir(ws), a.text_id, ch)
        exp = T.refresh_export(ws, b, chapter=ch, book_text=Path(a.book_text), text_id=a.text_id)
        if pages:
            exp = T.restrict_export(exp, book_text=Path(a.book_text), text_id=a.text_id, chapter=ch, pages=pages)
            desc = "、".join(f"{p}" if c is None else f"{p}:{','.join(map(str, sorted(c)))}" for p, c in sorted(pages.items()))
            print(f"{b}\ttext\t只看 {desc}（页或页:列）：范围外按 book-text 现行（--only-pages）")
        plan = T.text_plan(ws, b, text_id=a.text_id, book_text=Path(a.book_text), pending=T.open_pending(store), export=exp, fill_pages=pages)
        if plan.get("status") == "planned" and not (plan.get("n") or plan.get("structure")):
            nbox = T.cord_box_changes(exp, book_text=Path(a.book_text), text_id=a.text_id, chapter=ch)
            if nbox:
                plan["box_changed"] = nbox
                print(f"{b}\ttext\t字没变，格框变了 {nbox} 格（钉子修切分）：照样落 cord")
        r = by.get(b) or {}
        r["text"] = {k: v for k, v in plan.items() if k != "changes"}
        if plan.get("status") == "blocked":
            print(f"⚠ {b} book-text 文本一步被拦、没落字：{plan.get('why')}", file=sys.stderr)
        print(f"{b}\ttext\t{plan.get('status')}\t改 {plan.get('n', '-')} 格 {plan.get('counts', '')}"
              + (f"\t格号与 book-text 不同 {plan['structure']} 格（计划按{plan.get('pair', '格号')}配格，落时按格级对照表换包）" if plan.get("structure") else "")
              + f"\t{plan.get('table', plan.get('why', ''))}")
        if plan.get("conflicts"):
            print(f"  ⚠ {b} 新包与人裁冲突（保人裁，交书线确认）{len(plan['conflicts'])} 格：{plan['conflicts'][:5]}", file=sys.stderr)
        if plan.get("rulings_unread"):
            print("!" * 60 + f"\n!! {b} 没读到逐格裁定（中心库不可达／读失败／无令牌）：这份计划不能拿去落书文 !!\n" + "!" * 60, file=sys.stderr)
            r["text"]["rulings_unread"] = True
            if a.text_apply:
                print(f"✗ {b} 读不到逐格裁定，不落书文（只看计划可以）；恢复后重跑", file=sys.stderr)
                continue
        if a.text_apply and (plan.get("n") or plan.get("structure") or plan.get("box_changed")):
            res = T.text_apply(ws, b, text_id=a.text_id, book_text=Path(a.book_text), pending=T.open_pending(store), export=exp, fill_pages=pages, provenance=getattr(a, "provenance", None),
                               note=f"{b} land：包放行字写回文本（{plan['counts']}）")
            r["text"]["apply"] = res
            print(f"  {b} book-text 落文本：{res.get('status')} {res.get('why', '')} {res.get('commit', '')}")


def text_left_status(text: dict | None) -> str | None:
    """land 的文本一步：包和 book-text 不一致（有字要改或格号不同）却没落成，返回原因；一致或已落返回 None。"""
    t = text or {}
    if t.get("status") == "blocked":          # 计划被拦（找不到章、单边夹注等）：以前 n/structure 缺省被当「一致」静默过（汉书 12-07）
        return "blocked：" + str(t.get("why") or "")[:200]
    if not (t.get("n") or t.get("structure")):
        return None
    st = (t.get("apply") or {}).get("status")
    return None if st in ("pushed", "committed", "pr-needed", "pr-opened") else (st or "未落")


def disk_report(ws: Path, book_text: str | None) -> None:
    """盘满时先看再清（只读）：各项占多大、能不能删。**绝不删**的单列：glyph.db／glyph_store、数据目录里的 feedback／events（中心库副本，没推的改动会丢）。"""
    import shutil
    from .swap import _du
    from .datastore.workcopy import data_dir
    free = shutil.disk_usage(ws).free / 2 ** 30
    print(f"盘剩 {free:.1f} GB")
    rows = [("可删·再生", ws / "_packs", "取来的产物包解压目录，收完就能删（land 自动清）"),
            ("可删·再生", ws / "cache", "派生图像 LRU 缓存，按需重切（含 cache/sha256）"),
            ("可删·再取", ws / "products", "产物；确认包已存 R2（★main）才删，本机算出而没存包的是唯一一份"),
            ("可删·再生", ws / "reports" / "_swap", "换单报告／对照表（对照表已入库的册）"),
            ("别删", ws / "output", "含 glyph.db／glyph_store（不可再生，账本缩水保护）"),
            ("别删", data_dir(ws), "数据目录：中心库本机副本，含 feedback／events 和没推的条目（要清先 db sync 推干净，再让它重新 pull）")]
    if book_text:
        rows += [("可删·再生", Path(str(book_text) + "-swap"), "swap／land 用的独立 worktree，下次自动重建（git worktree remove 后 git worktree prune）"),
                 ("可整理", Path(book_text), "book-text 主仓：`git gc --prune=now`；不要删仓本身")]
    for tag, p, why in rows:
        print(f"{tag}\t{_du(p) if p.exists() else 0:7.2f} GB\t{p}\t{why}")


def cmd_land(a) -> int:
    from .swap import chapter_of, parse_books
    ws = Path(a.workspace).resolve()
    if getattr(a, "book_text", None) and not os.environ.get("GUJI_BOOK_TEXT"):
        os.environ["GUJI_BOOK_TEXT"] = str(a.book_text)      # land 自己拿着书文仓路径（--text 带的），对账关卡前核书文 □ 用它，不用每台机器另设
    if a.disk_report:
        disk_report(ws, a.book_text)
        return 0
    if not a.text_id:
        from .collect import default_text_id
        a.text_id = default_text_id(ws)
    from .textid import require_text_id
    a.text_id = require_text_id(a.text_id, what="--text-id")
    os.environ["GUJI_WORKSPACE"] = str(ws)             # cv 的 products_root／缓存按它找，不让用户另外 export（QTW 11-24）
    if a.run:
        from .pipeline import run as cv_run
        if cv_run(["pipeline", *a.run]).returncode:
            print("✗ cv 管线没跑成，不收尾", file=sys.stderr)
            return 1
    books = parse_books(",".join(a.books)) if a.books else []
    if not books:
        raise SystemExit("land 要给册名")
    if a.pending_json and len(books) != 1:
        raise SystemExit("--pending-json 只能配一册")
    if a.apply or a.text_apply:
        from .replay_main import nonformal_main_block
        nonformal_main_block(books, what="land 落库")
        from .replay_main import stale_main_block
        stale_main_block(books, "land 落库")
    by = os.environ.get("GUJI_ACTOR", "")
    results = []
    for b in books:
        if a.pending_json:
            doc = json.loads(Path(a.pending_json).read_text(encoding="utf-8"))
            res = doc if isinstance(doc, dict) else {"cells": doc}
        else:
            res, _ = prepare(ws, b, a)
        if not (a.pending_json or a.no_human_deduct):
            warm_if_cold(ws, b)                   # 算人裁（human_cells）要字块图：缓存空先并行预热
        r = land(ws, b, text_id=a.text_id, chapter=chapter_of(b), res=res, apply=a.apply, by=by, digest=res.get("digest"),
                 pull=not a.no_pull and not a.pending_json,
                 human=None if (a.pending_json or a.no_human_deduct) else human_cells(ws, b),
                 scope_pages=(set(__import__("guji_manager.land_text", fromlist=["x"]).parse_scope(a.only_pages)) if getattr(a, "only_pages", None) else None))
        results.append(r)
        if not a.keep_files and (a.apply or not r["changed"]) and not (a.text or a.text_apply):
            freed = clean_book(ws, b, a.clean_products)         # 写文本那步还要用导出，开了 --text 的整趟结束后再清
            if freed > 0.01:
                print(f"  {b} 清理释放 {freed:.2f} GB", file=sys.stderr)
        print(f"{b}\t{'有变' if r['changed'] else '没变'}\t{r['summary']}\t明细 {r.get('detail', '')}" + (f"\t按人裁扣掉 {len(r['deducted'])} 格 {r['deducted'][:5]}" if r.get("deducted") else "") + (f"\t不出正文的页上 {len(r['text_skipped'])} 格不出待审 {r['text_skipped'][:5]}" if r.get("text_skipped") else "") + (f"\t表格格挂起 {r['table_held']} 格（不出待审，单列）" if r.get("table_held") else "") + (f"\t已写 {r.get('written', 0)} 行" if a.apply else ""))
    if (a.text or a.text_apply) and not a.pending_json:
        text_step(ws, a, books, results)
        if not a.keep_files and a.apply:
            for b in books:
                clean_book(ws, b, a.clean_products)
    changed = [r["book"] for r in results if r["changed"]]
    # 文本没跟上包的册（格号不同或有字要改，却没落成／没开 --text-apply）：swap 不能把它记成 fresh
    text_left = {r["book"]: text_left_status(r.get("text")) for r in results if text_left_status(r.get("text"))}
    print(json.dumps({"changed": changed, "unchanged": [r["book"] for r in results if not r["changed"]],
                      **({"text_left": text_left} if text_left else {})}, ensure_ascii=False))
    if a.apply and changed and not a.no_publish:
        from .swap import publish_batch, vol_no
        print(f"发站：{len(changed)} 册（{','.join(changed)}）排队等发站空闲、发完还要核线上，可能要几十分钟，期间没有输出是正常的；每册发完会打结论",
              file=sys.stderr, flush=True)
        concl = publish_batch(changed, a.text_id)              # 串行、等空闲、被取消重发；只发有变的册，一次一批
        print(f"发站 {','.join(changed)}：{concl}", file=sys.stderr)
        purge_only = False
        if concl != "success":
            # 发站 run 红不一定没发成：腾讯云 CDN purge 日配额用完时 run 失败，但数据已上传、带 ?x= 读得到新格。
            # 以线上数据为准：新的就算发成（只提示缓存），读不到才算失败。
            if concl in ("failure", "timeout") and all(
                    verify_live(a.text_id, vol_no(r["book"]), r.get("cells"), minutes=1.0) for r in results if r["book"] in changed):
                purge_only = True
                print(f"⚠ 发站 run 是 {concl}，但线上数据已是新的（多半只是 CDN purge 配额）：不判失败；普通读者要等缓存过期或配额重置",
                      file=sys.stderr)
            else:
                print("⚠ 发站没成功且线上没读到新数据：条目已在中心库，修好后手动触发 proofing-sync（only=…）或重跑；不记已发", file=sys.stderr)
                return 3
        if not purge_only:
            bad = [r["book"] for r in results if r["book"] in changed and not verify_live(a.text_id, vol_no(r["book"]), r.get("cells"))]
            if bad:
                print(f"⚠ 线上格数与本地不符：{' '.join(bad)}（CDN 缓存？几分钟后再核）", file=sys.stderr)
                return 3
    return 0


COMMANDS = {"land": (add_parser, cmd_land)}
