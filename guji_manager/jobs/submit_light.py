# -*- coding: utf-8 -*-
"""交单轻量预检（SCADA 12-20 复盘，GM2 做）：三条不连 cv 工作树、只看单子本身的拦截／提示。

1. **已出 v0.1 的册拦 cv < 0.11**（拦）：v0.11 前的 cv 只读 events、不读 text_decision（12-12 起单字人裁搬进该表），
   重放会把已落的人裁丢掉。册在进度表里 ``stage`` 已是 rough／fine／released＝出过 v0.1。
   适用 rerun／ab；``--waive-old-cv`` 豁免（确要用旧 cv 重放老册，例如全书钉在旧线上的患者）。
2. **同一层同时写 char_decide 和 seed_admit**（拦；实现在 submit_gate.check，调这里的 dual_decide）：两个名字是同一个收尾步（cv #2033 改名），
   同层并写 cv 折叠时以哪个为准取决于版本，交单侧直接拦。层＝册 yaml／单子 params／单子 override 各自一层。
3. **整册 rerun／roundcheck 超约 120 页**（只提示）：单页 ~7 秒、整册超 15 分钟租约容易失联循环（12-11 白跑 171h），
   提示改按 ``--pages`` 拆几单。页数取自 ``--pages`` 显式范围；``all`` 时取 main 包清单的页数（取不到就不提示）。
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

PAGE_LIMIT = 120
_V01_STAGES = ("rough", "fine", "released")
_DECIDE_NAMES = ("char_decide", "seed_admit")
LIGHT_KINDS = ("rerun", "ab")


def cv_tuple(ref: str | None) -> tuple[int, int, int] | None:
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:[-+.\w]*)?", str(ref or "").strip())
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def old_cv_on_v01(spec: dict, stage: str | None, cv_tag: str | None) -> str | None:
    """已出 v0.1 的册交 < 0.11 的 cv：返回拒绝理由，否则 None。``cv_tag`` 是本单 cv 解出的版本号（标签，或提交往前最近的 tag）。"""
    if spec.get("kind") not in LIGHT_KINDS or stage not in _V01_STAGES:
        return None
    t = cv_tuple(cv_tag)
    if t is None or t >= (0, 11, 0):
        return None
    return (f"册 {spec.get('book')} 已出 v0.1（进度表 stage={stage}），本单 cv {cv_tag} < 0.11：v0.11 前的 cv 只读 events、"
            f"不读 text_decision，重放会丢掉已落的人裁。换 cv ≥ 0.11（最好 ≥ 0.11.29）；确要用旧 cv 交加 --waive-old-cv")


_FLOOR_F = Path(__file__).resolve().parent.parent.parent / "tools" / "dianjiao" / "cv_floor_by_ws.json"


def _spec_cv(spec: dict, cv_tag: str | None) -> str | None:
    """本单实际会用的 cv：单子 book_overrides.cv_version（有就看它）＞ --cv／提交往前最近的 tag（``cv_tag`` 已解好的）。
    册 yaml 钉的 cv_version 不在单子里：它与 --cv 不一致时 cv 侧 CorpusDrift 直接拒跑，所以以单子带的为准（12-24，QTW 问）。"""
    ov = (spec.get("book_overrides") or {}).get("cv_version")
    if ov:
        s = str(ov).strip()
        return s if s.startswith("v") else "v" + s
    return cv_tag


def cv_floor_by_ws(spec: dict, cv_tag: str | None) -> str | None:
    """来路改正过的书：本单 cv 低于 ``tools/dianjiao/cv_floor_by_ws.json`` 里该书（或该册）的下限，返回拒绝理由，否则 None。
    下限可写成字符串（整书）或 ``{"vols": {"册": "vX.Y.Z"}}``（只这几册）。书取 ``spec.ws_glob`` 或 ``ws_repo`` 的第一段（书 ID）。
    单子里认不出书（没 --book-id／ws_glob／ws_repo）时不静默放过：返回提示由调用方放进 notes（见 check）。"""
    import json
    if spec.get("kind") not in LIGHT_KINDS:
        return None
    bid = str(spec.get("ws_glob") or spec.get("ws_repo") or "").split("-", 1)[0]
    try:
        from .. import ai_hold_dir as _ahd
        floors = json.loads(_ahd.read_text(_FLOOR_F))
    except _ahd.TablesUnavailable as e:        # 读不到＝不知道有没有 cv 下限，不放过
        return f"读不到 cv 下限表 cv_floor_by_ws.json：{e}"
    except (OSError, ValueError):
        return None
    floor = floors.get(bid)
    if isinstance(floor, dict):
        vols = floor.get("vols") or {}
        v = str(spec.get("book") or "")
        floor = vols.get(v) or vols.get(v.lstrip("0")) or next((x for k, x in vols.items() if k.lstrip("0") == v.lstrip("0")), None)
    if not floor:
        return None
    tag = _spec_cv(spec, cv_tag)
    t, f = cv_tuple(tag), cv_tuple(floor)
    if t is None:
        return (f"书 {bid} 册 {spec.get('book')}：解不出本单 cv 版本，而该书有 cv 下限 {floor}（来路改正后局部重算一律用 ≥{floor}）。"
                f"请用 --cv vX.Y.Z（≥{floor}）交；确要用旧 cv 加 --waive-old-cv")
    if t < f:
        return (f"书 {bid} 册 {spec.get('book')}：本单 cv {tag} < {floor}。该书来路改正后以后局部重算一律用 cv ≥ {floor}（书线书面答应）；"
                f"确要用旧 cv 加 --waive-old-cv")
    return None

_JACKET_BAD = ((0, 12, 17), (0, 12, 21))        # 夹注缺陷版区间（含两端）；0.12.16 及更早、0.12.22 起不拦
_STATIC_STEPS = ("page_survey", "invert_detect", "border_detect", "seal_detect", "column_warp", "column_band", "column_end",
                 "column_geometry", "row_segment")
_COARSE_FROM = ("layout", "cut")                # 大步名：覆盖 row_segment 之前的全部步


def _steps_up_to_row_segment() -> tuple[str, ...]:
    """row_segment 及更早的步骤名，从 load_pipeline('guji_default@grid').steps 现算；cv 取不到时用静态表兜底。"""
    try:
        from .._cv import load_pipeline
        names = [getattr(x, "name", str(x)) for x in load_pipeline("guji_default@grid").steps]
        return tuple(names[: names.index("row_segment") + 1])
    except Exception:
        return _STATIC_STEPS


def cv_jacket_floor(spec: dict, cv_tag: str | None) -> str | None:
    """夹注缺陷版（cv v0.12.17–v0.12.21）：单子会重跑到 row_segment 或更早的步（steps.from 为空、大步名 layout／cut、
    或 row_segment 及之前的步）就拦，改用 v0.12.22（CV0 12-24 定，不列书单）。from 在 row_segment 之后的不拦。--waive-old-cv 放行。"""
    if spec.get("kind") not in LIGHT_KINDS:
        return None
    tag = _spec_cv(spec, cv_tag)
    t = cv_tuple(tag)
    if t is None or not (_JACKET_BAD[0] <= t <= _JACKET_BAD[1]):
        return None
    frm = (spec.get("steps") or {}).get("from")
    if frm and frm not in _COARSE_FROM and frm not in _steps_up_to_row_segment():
        return None
    return (f"册 {spec.get('book')}：本单 cv {tag} 在 v0.12.17–v0.12.21 之间，而单子从 {frm or '头'} 起重跑到 row_segment 或更早的步；"
            f"该区间夹注切分有缺陷，请改用 cv v0.12.22；确要用旧版加 --waive-old-cv")


def cv_floor_unknown_book(spec: dict) -> str | None:
    """单子认不出是哪本书（没 ws_glob／ws_repo）而 rerun／ab：提示一句（不拦），免得以为预检查过了。"""
    if spec.get("kind") not in LIGHT_KINDS or spec.get("ws_glob") or spec.get("ws_repo"):
        return None
    return f"册 {spec.get('book')}：单子没带 --book-id／ws_glob／ws_repo，认不出是哪本书，cv 下限预检（cv_floor_by_ws）没能判；请带 --book-id"


DECISIONS_CV = (0, 10, 68)      # 12-13 起 cv 读 feedback/decisions/（text_decision）；更早的只读 events/（CV0 12-22）


def old_cv_decisions(spec: dict, cv_tag: str | None, n_human: int | None) -> str | None:
    """本单 cv < 0.10.68（读不到决定表）而中心库这一册决定表里有人裁：返回拒绝理由，否则 None。
    ``n_human`` 是中心库该册 level=human 的行数（取不到为 None＝不判）。起因：12-22 QTW 全唐文 040/037/051 钉 cv v0.10.57，
    单字人裁 12-12 起搬进 text_decision，人判过的格回成机器字、单子还 succeeded（#30306）。"""
    if spec.get("kind") not in LIGHT_KINDS or not n_human:
        return None
    t = cv_tuple(cv_tag)
    if t is None or t >= DECISIONS_CV:
        return None
    return (f"册 {spec.get('book')} 中心库决定表里有人裁，本单 cv {cv_tag} < 0.10.68 读不到 feedback/decisions/（只读 events/），"
            f"会把人判过的格当没人裁、结果回成机器字。换 cv ≥ 0.10.68（以 CV0 定的版本为准）；确认这些人裁与本单无关再加 --waive-old-decisions")


#: 起步在这些步（含）之后的重放：新裁定不进前面各步的指纹，不带 force 时下面这几步全报「新鲜，跳过」、包一字不差
_REPLAY_STEPS = ("context_decide", "char_decide", "seed_admit", "cell_state", "group_decision", "decide_gate")


def replays_decide(spec: dict) -> bool:
    """单子从定字收尾那几步起重放（steps.from 是 char_decide／seed_admit／context_decide／cell_state／group_decision／decide_gate）。"""
    return (spec.get("steps") or {}).get("from") in _REPLAY_STEPS


def replay_no_force(spec: dict, n_new: int | None, waive: str | None = None) -> str | None:
    """从 char_decide 起重放、没带 force，而该册在现行 main 包之后有新裁定（``n_new``＝条数，取不到 None＝不判）→ 拦下理由。
    12-22 CV2：#29125（康熙 03）没带 force，新裁定不进指纹，cell_state／group_decision／char_decide／decide_gate 四步全「新鲜，跳过」，
    包与上一版一字不差、单子却显示成功；带 force 的 #29983 才吃进去。``waive``＝写明的理由（--allow-noforce-replay），给了就放行（改成提示）。"""
    if spec.get("kind") not in LIGHT_KINDS + ("roundcheck",) or spec.get("force") or not replays_decide(spec) or not n_new:
        return None
    if waive and waive.strip():
        return None
    return (f"册 {spec.get('book')} 在现行 main 包之后有新裁定（至少 {n_new} 条），而本单从 {spec['steps']['from']} 起重放、没带 force："
            f"新裁定不进指纹，定字收尾几步会全部「新鲜，跳过」，包与上一版一字不差、单子还显示成功。去掉 --no-force（默认就是 force）；"
            f"确实不需要吃新裁定的写明理由放行：--allow-noforce-replay \"理由\"")


def _decision_page(r) -> int | None:
    """一条裁定落在哪一页：格键「册:页:列:格」第二段（取不出返回 None，调用方按「算」处理，宁可多报）。"""
    try:
        g = (lambda k: r.get(k)) if hasattr(r, "get") else (lambda k: getattr(r, k, None))
        key = str(g("cell_key") or g("key") or "")
        parts = key.split(":")
        return int(parts[1]) if len(parts) > 2 else None
    except (TypeError, ValueError):
        return None


def _new_decisions_since_main(spec: dict) -> int | None:
    """中心库该册晚于现行 main 指针时刻入库的裁定条数（只数到 1 页内、最多取 200；取不到 None）。按册、限量，不扫全表。
    单子只跑部分页（spec.pages）时只数这些页上的裁定（12-23 CV0：部分页单按整册算会误报「没吃进新裁定」）。"""
    try:
        import datetime as dt
        from ..datastore.connect import connect
        from ..decisions_client import DecisionsClient
        from ..recompute import recipe as RC
        from .book_check import find_ws
        glob = spec.get("ws_glob") or ""
        with connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT ws, dir FROM workspaces")
            ws = find_ws([(r[0], r[1]) for r in cur.fetchall()], glob) if glob else None
        if ws is None:
            return None
        hist = RC.main_history(str(spec.get("book") or ""), ws=str(ws))
        m = RC.main_at(hist)
        if m is None:
            return None
        t = dt.datetime.strptime(m[0], "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc)
        since = t.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        n = 0
        pg = str(spec.get("pages") or "all")
        ran = None
        if pg != "all":
            from ..ops.pack_pages import parse_allow
            ran = parse_allow(pg) or None
        for _r in DecisionsClient().iter_since_ingested(str(ws), since, limit=200, book=str(spec.get("book") or "")):
            if ran is not None:
                p_ = _decision_page(_r)
                if p_ is not None and p_ not in ran:
                    continue
            n += 1
            break                                  # 只问有没有：见到 1 条就够，不翻页
        return n
    except BaseException:  # noqa: BLE001
        return None


def _central_human_n(spec: dict) -> int | None:
    """中心库决定表里该册 level=human 的行数（只问有没有：取 1 行）；解不出工作区或问不到 → None。"""
    try:
        from ..datastore.connect import connect
        from ..decisions_client import DecisionsClient
        from .book_check import find_ws
        glob = spec.get("ws_glob") or ""
        with connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT ws, dir FROM workspaces")
            ws = find_ws([(r[0], r[1]) for r in cur.fetchall()], glob) if glob else None
        if ws is None:
            return None
        rows, _n, _m = DecisionsClient().rows_page(str(ws), level="human", book=str(spec.get("book") or ""), limit=1)
        return len(rows)
    except BaseException:  # noqa: BLE001
        return None


# ── 无 geom 的整列钉（12-22 #30596／#30605：row_segment 拒切、24 页失败，后面九步全报「上游缺失」）──────────
MANUAL_CELLS_PATH = "feedback/verdicts/char-segmentation/manual-cells/items.jsonl"
NOGEOM_CV = (0, 11, 0)          # cv #2696（manual_nogeom 缺省 refuse）之后的版本；解不出版本也按「有」处理


def replay_hits_row_segment(spec: dict) -> bool:
    """rerun／ab 的步骤范围（from..to，缺省首／尾）包含 row_segment。认不出的步名当不包含。"""
    if spec.get("kind") not in LIGHT_KINDS:
        return False
    try:
        from ..recompute.triggers import DEFAULT_ORDER as O
    except Exception:  # noqa: BLE001
        return False
    st = spec.get("steps") or {}
    a, b = st.get("from"), st.get("to")
    if "row_segment" not in O or (a and a not in O) or (b and b not in O):
        return False
    return (O.index(a) if a else 0) <= O.index("row_segment") <= (O.index(b) if b else len(O) - 1)


def allows_nogeom(spec: dict) -> bool:
    """单子 params／book_overrides 里写了 row_segment.manual_nogeom: allow（册 yaml 里的读不到，用 --waive-no-geom 写明理由放行）。"""
    for k in ("params", "book_overrides"):
        rs = (spec.get(k) or {}).get("row_segment") if isinstance(spec.get(k), dict) else None
        if isinstance(rs, dict) and str(rs.get("manual_nogeom")) == "allow":
            return True
    return False


def _vol_eq(a, b) -> bool:
    a, b = str(a), str(b)
    return a == b or (a.isdigit() and b.isdigit() and int(a) == int(b))


def nogeom_pins_for(spec: dict, rows: list[dict]) -> list[str]:
    """rows＝manual-cells 钉；返回本单册（和 --pages 范围）里 active、没 geom 的整列钉 ``册:页:列``。"""
    pages = None
    pg = str(spec.get("pages") or "all")
    if re.fullmatch(r"[0-9][0-9,\-]*", pg):
        pages = set()
        for part in pg.split(","):
            a, _, b = part.partition("-")
            pages.update(range(int(a), int(b or a) + 1))
    out = []
    for r in rows:
        an = r.get("anchor") or {}
        if r.get("status") != "active" or an.get("col") is None or not _vol_eq(an.get("book"), spec.get("book")):
            continue
        g = ((r.get("input") or {}).get("column_basis") or {}).get("geom")
        if isinstance(g, dict):
            continue
        try:
            pgn = int(an.get("page"))
        except (TypeError, ValueError):
            pgn = None
        if pages is not None and pgn not in pages:
            continue
        out.append(f"{an.get('book')}:{an.get('page')}:{an.get('col')}")
    return out


def nogeom_check(spec: dict, cv_tag: str | None, rows: list[dict] | None, waive: str | None = None) -> str | None:
    """起跑步含 row_segment、cv 含 #2696、本册有无 geom 的整列钉 → 拦下理由。rows None＝问不到（不拦，提示由调用方给）。"""
    if not replay_hits_row_segment(spec) or allows_nogeom(spec) or (waive and waive.strip()):
        return None
    t = cv_tuple(cv_tag)
    if t is not None and t < NOGEOM_CV:
        return None
    bad = nogeom_pins_for(spec, rows or [])
    if not bad:
        return None
    return (f"册 {spec.get('book')} 有 {len(bad)} 条整列钉没记 geom（{'、'.join(bad[:6])}{'…' if len(bad) > 6 else ''}），"
            f"本单跑 row_segment、cv {cv_tag or '（解不出版本）'} 缺省 manual_nogeom: refuse 会拒切这些页（#30596 24 页、#30605 5 页），后面各步全报「上游缺失」。"
            "补 geom：cv scripts/pins_geom_backfill.py；确认列窗没变、照原坐标套：params 写 row_segment.manual_nogeom: allow，"
            "或册配置写好后 --waive-no-geom \"理由\"")


def _central_manual_cells(spec: dict) -> list[dict] | None:
    """中心库 verdicts 表里该工作区 manual-cells 分片的钉（按 ws＋src_path 主键前缀取，不扫全表）；问不到 None。"""
    try:
        import json as _j
        from ..datastore.connect import connect
        from .book_check import find_ws
        glob = spec.get("ws_glob") or ""
        with connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT ws, dir FROM workspaces")
            ws = find_ws([(r[0], r[1]) for r in cur.fetchall()], glob) if glob else None
            if ws is None:
                return None
            cur.execute("SELECT raw FROM verdicts WHERE ws = ? AND src_path = ?", (ws, MANUAL_CELLS_PATH))
            return [_j.loads(r[0]) for r in cur.fetchall()]
    except BaseException:  # noqa: BLE001
        return None


def dual_decide(layers: list[tuple[str, dict]]) -> list[str]:
    """每层 params 里 char_decide 与 seed_admit 同时出现的层名。layers: [(层名, params 字典)]。"""
    out = []
    for name, p in layers:
        if isinstance(p, dict) and all(k in p for k in _DECIDE_NAMES):
            out.append(name)
    return out


def page_span(pages: str | None) -> int | None:
    """``3-6,9`` → 5；``all``／auto／dev_set → None。"""
    if not pages or not re.fullmatch(r"[0-9][0-9,\-]*", str(pages)):
        return None
    n = 0
    for part in str(pages).split(","):
        a, _, b = part.partition("-")
        n += (int(b) - int(a) + 1) if b else 1
    return n


def big_run_hint(spec: dict, n_all: int | None) -> str | None:
    """整册（或页数很多）的 rerun／roundcheck：超 PAGE_LIMIT 页时提示拆单。``n_all``＝整册页数（取不到为 None）。"""
    if spec.get("kind") not in ("rerun", "roundcheck"):
        return None
    pages = str(spec.get("pages") or "all")
    n = page_span(pages) if pages != "all" else n_all
    if n is None or n <= PAGE_LIMIT:
        return None
    return (f"册 {spec.get('book')} 本单约 {n} 页（> {PAGE_LIMIT}）：整册一单超过 15 分钟租约时容易失联后循环重领（白跑）；"
            f"建议按 --pages 拆成几单（每单 ≤ {PAGE_LIMIT} 页），或确认执行机续约正常再交")


def _stage_of(spec: dict) -> str | None:
    """进度表里这册的 stage；查不到（连不上、没登记）→ None。"""
    try:
        from ..datastore.connect import connect
        from .book_check import find_ws
    except Exception:  # noqa: BLE001
        return None
    try:
        with connect() as conn:
            cur = conn.cursor()
            vol = str(spec.get("book") or "")
            glob = spec.get("ws_glob") or ""
            cur.execute("SELECT ws, dir FROM workspaces")
            ws = find_ws([(r[0], r[1]) for r in cur.fetchall()], glob) if glob else None
            if ws is None:
                return None
            cur.execute("SELECT stage FROM progress_volume WHERE ws = ? AND (vol = ? OR cv_book = ?)", (ws, vol, vol))
            row = cur.fetchone()
            return row[0] if row else None
    except BaseException:  # noqa: BLE001
        return None


def _cv_tag(ref: str | None, commit: str | None) -> str | None:
    if cv_tuple(ref):
        return str(ref)
    if not commit:
        return None
    try:
        from pathlib import Path
        from .._cv import core_corpus_pin_REPO_ROOT as root
        from ..util import vcs
        repo = Path(root)
        if not (repo / ".git").exists():
            return None
        r = vcs.git(repo, "describe", "--tags", "--abbrev=0", commit, check=False, timeout=60)
        return r.stdout.strip() if r.returncode == 0 else None
    except Exception:  # noqa: BLE001
        return None


def exact_tag(commit: str | None) -> str | None:
    """提交正好是某个版本标签（v0.12.24）才返回它；标签之后的提交、查不了都返回 None。
    产物包名里：正好在标签上叫 ``cv0.12.24-c…``，标签之后的提交叫 ``cv0.12.24.dev…pg<sha>-c…``。"""
    if not commit:
        return None
    try:
        from pathlib import Path
        from .._cv import core_corpus_pin_REPO_ROOT as root
        from ..util import vcs
        repo = Path(root)
        if not (repo / ".git").exists():
            return None
        r = vcs.git(repo, "describe", "--tags", "--exact-match", commit, check=False, timeout=60)
        if r.returncode != 0 and vcs.git(repo, "cat-file", "-e", f"{commit}^{{commit}}", check=False, timeout=30).returncode != 0:
            vcs.git(repo, "fetch", "-q", "origin", "refs/tags/*:refs/tags/*", check=False, timeout=120)   # 本机 cv 仓还没有这个提交／标签
            r = vcs.git(repo, "describe", "--tags", "--exact-match", commit, check=False, timeout=60)
        t = r.stdout.strip() if r.returncode == 0 else None
        return t if t and cv_tuple(t) else None
    except Exception:  # noqa: BLE001
        return None


def _n_pages_all(spec: dict) -> int | None:
    try:
        from ..datastore import packs as P
        label = P.main_label(spec["book"])
        man = P.pack_manifest(spec["book"], label) if label else {}
        n = man.get("n_pages") or (len(man["pages"]) if isinstance(man.get("pages"), list) else None)
        return int(n) if n else None
    except BaseException:  # noqa: BLE001
        return None


# ── 铺底包缺上游产物／上游步代码已变（SGW 12-20 提、12-22 #30572 用 --from seal_detect 跳过了 border_detect 修复）──────────
def base_steps_check(spec: dict, man: dict | None, main_man: dict | None = None) -> list[str]:
    """从某步起跑要铺底包：包里得有该步之前各步的产物。要求＝本书 main 包里有产物的上游步（没产物目录的步不算），base 包都得有；
    base 就是 main、两份清单拿不到、认不出步名都不判。返回问题（拒）。"""
    if spec.get("kind") not in LIGHT_KINDS or not man:
        return []
    frm = (spec.get("steps") or {}).get("from")
    try:
        from ..recompute.triggers import DEFAULT_ORDER as O
    except Exception:  # noqa: BLE001
        return []
    if not frm or frm not in O:
        return []
    prior = list(O[:O.index(frm)])
    have = set((man.get("steps") or {}).keys())
    ref = set(((main_man or {}).get("steps") or {}).keys())
    if not have or not ref or main_man is man:
        return []
    miss = [s for s in prior if s in ref and s not in have]
    if not miss:
        return []
    return [f"铺底包 {man.get('book') or spec.get('book')}/{man.get('label') or spec.get('base')} 缺 --from {frm} 之前这些步的产物：{'、'.join(miss)}"
            f"（本书 main 包里有）。跳过它们跑出来的包上游是空的或会自动补跑旧产物：请换含这些步的整册包（--base main 或同类整册包），或把 --from 提前到 {miss[0]}"]


def stale_upstream_steps(spec: dict, man: dict | None, repo=None, ensure=None) -> list[str]:
    """铺底包里 --from 之前的步，自包的 cv 提交到本单 cv 之间代码改过的，给提示（只提示不拒：有意只补局部也常见）。
    用本机 cv 仓比 ``open_guji_cv/steps/<步>.py``；仓、提交取不到就不判。"""
    if spec.get("kind") not in LIGHT_KINDS or not man:
        return []
    frm = (spec.get("steps") or {}).get("from")
    a, b = str(man.get("cv_commit") or ""), str(spec.get("cv") or "")
    if not frm or not re.fullmatch(r"[0-9a-f]{40}", a) or not re.fullmatch(r"[0-9a-f]{40}", b) or a == b:
        return []
    try:
        from ..recompute.triggers import DEFAULT_ORDER as O
        if frm not in O:
            return []
        if repo is None:
            from .._cv import core_corpus_pin_REPO_ROOT as root      # 不 import submit_gate（它已 import 本模块，会成环）
            repo = Path(root) if (Path(root) / ".git").exists() else None

            def ensure(r, c):                                       # 只看本机有没有，不去远端取
                return subprocess.run(["git", "-C", r, "cat-file", "-e", f"{c}^{{commit}}"], capture_output=True, timeout=60).returncode == 0
        if repo is None or (ensure and not (ensure(str(repo), a) and ensure(str(repo), b))):
            return []
        out = []
        for s in O[:O.index(frm)]:
            if s not in (man.get("steps") or {}):
                continue
            r = subprocess.run(["git", "-C", str(repo), "log", "--oneline", f"{a}..{b}", "--", f"open_guji_cv/steps/{s}.py", f"open_guji_cv/steps/{s}"],
                               capture_output=True, text=True, timeout=60)
            n = len([x for x in r.stdout.splitlines() if x.strip()]) if r.returncode == 0 else 0
            if n:
                out.append(f"{s}（{n} 个提交）")
        if out:
            return [f"铺底包 {man.get('label')} 是 cv {str(man.get('cv_version') or a[:10])} 出的，--from {frm} 之前这些步的代码自那以后改过：{'、'.join(out)}。"
                    f"这些步的产物会原样沿用旧代码的结果；若这些修复要生效，请把 --from 提前到最早改过的步"]
    except BaseException:  # noqa: BLE001 —— 比不了就不提示
        return []
    return []


def _base_manifests(spec: dict) -> tuple[dict | None, dict | None]:
    """（base 包清单，本书 main 包清单）；拿不到回 None。"""
    book = spec.get("book")
    if not book or spec.get("kind") not in LIGHT_KINDS or not (spec.get("steps") or {}).get("from") or not spec.get("base"):
        return None, None
    try:
        from ..datastore import packs as P
        mainl = P.main_label(book)
        base = spec.get("base")
        label = mainl if base == "main" else base
        man = P.pack_manifest(book, label) if label else None
        main_man = man if base == "main" else (P.pack_manifest(book, mainl) if mainl else None)
        return man, main_man
    except BaseException:  # noqa: BLE001 —— 没配工作区（SystemExit）、连不上都放过
        return None, None


def stale_human_note(spec: dict, base_man: dict | None, rows: list[dict] | None = None) -> list[str]:
    """部分页重跑单（pages 不是 all）：用底包存包时的快照对**当下**决定表再核，本单没选中的页里有没有用户人裁晚于定字产物且没体现。
    只提示不拦（0.8.118）：这些页沿用旧产物，人裁不会生效，标 main／换包会被拦；要生效把页加进 --pages。
    ``rows`` 不给就现取中心库该册的用户人裁；读不到、旧包没快照都明说「没查」，不当通过。"""
    pg = str(spec.get("pages") or "all")
    if pg == "all" or not base_man:
        return []
    from ..ops import stale_human as SH
    from ..ops.pack_pages import parse_allow
    if rows is None:
        try:
            from ..datastore import packs as P
            rows = SH.central_rows(P._ws_name(), str(spec.get("book")))
        except BaseException:  # noqa: BLE001
            rows = None
    lv = SH.live(base_man.get("page_check"), rows)
    if lv["status"] == "unchecked":
        return [f"人裁新旧没查（{lv['msg']}）：部分页重跑只重放选中的页，其余页的用户人裁是否已体现请另核（python3 -m guji_manager.ops.stale_human）"]
    sel = parse_allow(pg)
    miss = sorted(set(lv["pages"]) - sel) if sel else []
    if not miss:
        return []
    return [f"底包里有 {len(miss)} 页的用户人裁晚于定字产物、没体现在包里，本单 --pages 没选中（{'、'.join(map(str, miss[:12]))}{'…' if len(miss) > 12 else ''}）："
            f"这些页沿用旧产物，人裁不会生效，之后标 main／换包会被拦；要生效把这些页加进 --pages（--from char_decide）"]


def check(spec: dict, *, waive_old_cv: bool = False, stage: str | None = None,
          cv_tag: str | None = None, n_all: int | None = None, waive_old_decisions: bool = False,
          n_human: int | None = None, allow_noforce_replay: str | None = None,
          n_new_decisions: int | None = None, waive_no_geom: str | None = None,
          manual_cells: list[dict] | None = None, base_man: dict | None = None,
          main_man: dict | None = None) -> tuple[list[str], list[str]]:
    """返回 (拦, 提示)。``stage``／``cv_tag``／``n_all`` 不给就现取（取不到＝不判）。"""
    problems, notes = [], []
    if spec.get("kind") in LIGHT_KINDS and not waive_old_cv:
        st = stage if stage is not None else _stage_of(spec)
        if st in _V01_STAGES:
            p = old_cv_on_v01(spec, st, cv_tag or _cv_tag(spec.get("cv_ref"), spec.get("cv")))
            if p:
                problems.append(p)
    if spec.get("kind") in LIGHT_KINDS and not waive_old_cv:
        p = cv_floor_by_ws(spec, cv_tag or _cv_tag(spec.get("cv_ref"), spec.get("cv")))
        if p:
            problems.append(p)
        p = cv_jacket_floor(spec, cv_tag or _cv_tag(spec.get("cv_ref"), spec.get("cv")))
        if p:
            problems.append(p)
    if spec.get("kind") in LIGHT_KINDS and not waive_old_decisions:
        tag = cv_tag or _cv_tag(spec.get("cv_ref"), spec.get("cv"))
        t = cv_tuple(tag)
        if t is None or t < DECISIONS_CV:                # 旧 cv、或解不出版本：去问中心库有没有人裁
            n = n_human if n_human is not None else _central_human_n(spec)
            if t is None:
                # 12-22 #30517：本机没有 cv 仓／解不出钉的 cv 是哪一版，原来当「不判」放行，旧 cv 单就这么交进来了。
                # 现在：解不出版本时，该册有人裁或问不到都拦（写 --cv vX.Y.Z 能解出版本；确认无关再 --waive-old-decisions）
                if n is None or n > 0:
                    problems.append(
                        f"册 {spec.get('book')} 解不出本单钉的 cv 是哪一版（本机没有 cv 仓或提交不在其中），"
                        f"{'问不到中心库决定表有没有人裁' if n is None else '而决定表里有人裁'}：不能确认 cv ≥ 0.10.68。"
                        "请用 --cv vX.Y.Z（≥0.10.68）交；确认这些人裁与本单无关再加 --waive-old-decisions \"理由\"")
            elif n is None and spec.get("kind") in LIGHT_KINDS:
                problems.append(f"册 {spec.get('book')} 钉的 cv {tag} < 0.10.68 读不到决定表，又问不到中心库有没有人裁（网络或 D1 报错）：不放行，稍后再交")
            else:
                p = old_cv_decisions(spec, tag, n)
                if p:
                    problems.append(p)
    if spec.get("kind") in LIGHT_KINDS + ("roundcheck",) and not spec.get("force") and replays_decide(spec):
        nn = n_new_decisions if n_new_decisions is not None else _new_decisions_since_main(spec)
        p = replay_no_force(spec, nn, allow_noforce_replay)
        if p:
            problems.append(p)
        elif nn and allow_noforce_replay:
            notes.append(f"册 {spec.get('book')} 在现行 main 后有新裁定，本单没带 force、按理由「{allow_noforce_replay}」放行")
    if replay_hits_row_segment(spec) and not allows_nogeom(spec) and not (waive_no_geom and waive_no_geom.strip()):
        tag = cv_tag or _cv_tag(spec.get("cv_ref"), spec.get("cv"))
        t = cv_tuple(tag)
        if t is None or t >= NOGEOM_CV:                  # 旧 cv 不拒切，不必去问库
            mc = manual_cells if manual_cells is not None else _central_manual_cells(spec)
            if mc is not None:                           # 问不到中心库就不判（同别的预检；执行机 row_segment 仍会拒切并报清楚）
                p = nogeom_check(spec, tag, mc, waive_no_geom)
                if p:
                    problems.append(p)
    if spec.get("kind") in LIGHT_KINDS and (spec.get("steps") or {}).get("from") and spec.get("base"):
        bm, mm = (base_man, main_man) if base_man is not None else _base_manifests(spec)
        problems.extend(base_steps_check(spec, bm, mm))
        notes.extend(stale_upstream_steps(spec, bm))
        notes.extend(stale_human_note(spec, bm))
    pg = str(spec.get("pages") or "all")
    if spec.get("kind") in ("rerun", "roundcheck"):
        n = n_all if n_all is not None else (_n_pages_all(spec) if pg == "all" else None)
        h = big_run_hint(spec, n)
        if h:
            notes.append(h)
    if not waive_old_cv:
        q = cv_floor_unknown_book(spec)
        if q:
            notes.append(q)
    return problems, notes
