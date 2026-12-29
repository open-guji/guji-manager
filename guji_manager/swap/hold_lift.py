"""换包暂缓解除前提自查（GM2 12-28，总管同意；设计 ai-team domain/GM/GM2/性质模型-P3-1228/换包暂缓解除条件检查-设计.md）。

``lift_preconditions(text_id, vol, ws)`` → 缺的条件（空表＝齐）。读不到证据一律当缺（fail-closed）。
1 真跑过 guji exclusion-lift --write：记录文件在、生成不过 MAX_AGE_H 小时、名单 sha 与现名单相同、带事件日志位置；
  名单为空而排除表有 figure 行＝没读到事件日志，算缺（不拿空名单放行）。
2 cv 含 exclusion-lift：能 import 出 register_provider，且 cv 版本不低于 config/hold_lift.json 的 min_cv。
3 对拍误放 0（不许绕）：tools/dianjiao/换包解除对拍.tsv 该书最新一行误放=0，且绑定的 cv／manager 版本等于当前版本。
  这张表运行时从 manager dev 读（同停落名单，协调者 12-28：补一行对拍不用等发版）；取不到、表头不对＝按缺处理，不回落到包内旧文件。
4 排除名单里没有 u 的项（本册）：登记表机制 exclusion_nou_checked 有该书该册的行（书线带逐格理由；可按册放行）。
5 manager 版本不低于 config/hold_lift.json 的 min_manager（gm3-fill-pending-jiazhu 随发版上线时填）。
"""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "config" / "hold_lift.json"
PAIRS = Path(__file__).resolve().parent.parent.parent / "tools" / "dianjiao" / "换包解除对拍.tsv"
MAX_AGE_H = 24
PAIRS_REPO, PAIRS_REF, PAIRS_TTL = "open-guji/guji-manager", "dev", 300
PAIRS_HEADER = "书\t册\t误放\tcv版本\tmanager版本"
PAIRS_CACHE: Path | None = None          # 缓存目录；缺省系统临时目录


def _latest_pairs() -> tuple[Path | None, str | None]:
    """取 dev 上最新的对拍表到临时目录（5 分钟内复用）→ (文件, 错误)。用 gh（带令牌）取。"""
    import os
    import subprocess
    import tempfile
    import time
    f = (PAIRS_CACHE or Path(tempfile.gettempdir()) / "guji-swap-pairs-cache") / PAIRS.name
    try:
        if f.exists() and time.time() - f.stat().st_mtime < PAIRS_TTL:
            return f, None
        r = subprocess.run(["gh", "api", f"repos/{PAIRS_REPO}/contents/tools/dianjiao/{PAIRS.name}?ref={PAIRS_REF}",
                            "-H", "Accept: application/vnd.github.raw"], capture_output=True, timeout=60)
        if r.returncode or not r.stdout.decode("utf-8", "replace").startswith(PAIRS_HEADER):
            return None, f"gh api 失败或表头不对：{r.stderr.decode('utf-8', 'replace')[:100].strip() or '内容不对'}"
        f.parent.mkdir(parents=True, exist_ok=True)
        part = f.with_name(f"{f.name}.{os.getpid()}.part")
        part.write_bytes(r.stdout)
        part.replace(f)
        return f, None
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {str(e)[:80]}"


def _cfg() -> dict:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _ver(v) -> tuple:
    m = re.match(r"v?(\d+)\.(\d+)\.(\d+)", str(v or ""))
    return tuple(int(x) for x in m.groups()) if m else ()


def _manager_ver() -> str:
    try:
        from .. import __version__
        return str(__version__).split("-")[0]
    except Exception:  # noqa: BLE001
        return ""


def _cv_ver() -> str:
    try:
        from importlib.metadata import version      # 不直接 import cv（走门面的守卫）；包名 open-guji-cv
        return str(version("open-guji-cv") or "")
    except Exception:  # noqa: BLE001
        return ""


def _vol_of(cell_id: str) -> int | None:
    m = re.match(r"(?:v2:)?(?:vol)?(\d+):", str(cell_id))
    return int(m.group(1)) if m else None


def _c1_c4(vol: str, ws: str, now: datetime) -> tuple[list[str], list[str]]:
    miss1, miss4 = [], []
    try:
        from .._cv import default_path
        import hashlib
        ex = Path(default_path())
        lf = ex.with_name("exclusion_lift.json")          # 同 feedback.exclusion_lift.lift_path；不 import 它（免新 import 环）
        doc = json.loads(lf.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        return [f"①没有排除失效名单记录（{type(e).__name__}）：换包前先跑 guji exclusion-lift --write"], []
    try:
        made = datetime.strptime(doc.get("made_at", ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if (now - made).total_seconds() > MAX_AGE_H * 3600:
            miss1.append(f"①排除失效名单生成于 {doc.get('made_at')}，已超 {MAX_AGE_H} 小时：重跑 guji exclusion-lift --write")
    except ValueError:
        miss1.append("①排除失效名单没有生成时间：重跑 guji exclusion-lift --write")
    cur = hashlib.sha256(ex.read_bytes()).hexdigest() if ex.exists() else ""
    if doc.get("exclusions_sha256") != cur:
        miss1.append("①排除名单在生成失效名单后又变了（sha 不同）：重跑 guji exclusion-lift --write")
    if not doc.get("events_root"):
        miss1.append("①失效名单没记事件日志位置（旧格式）：重跑 guji exclusion-lift --write")
    if not doc.get("cells") and int(doc.get("figure_rows") or 0) > 0:
        miss1.append("①失效名单为空而排除表有 figure 行：多半没读到事件日志，不拿空名单放行；查事件目录后重跑")
    try:
        want = int(vol)
        nou = [c["id"] for c in doc.get("cells") or [] if c.get("u") is None and _vol_of(c.get("id")) == want]
    except ValueError:
        nou = []
    if nou:
        try:
            from .. import account_registry as AR
            ok = any(d.get("机制") == "exclusion_nou_checked" and ws in {x for x in d.get("ws", "").split(",") if x}
                     and want in {int(x) for x in re.findall(r"\d+", d.get("覆盖对象", ""))} and d.get("原因", "").strip()
                     for d in AR.mechanisms())
        except Exception:  # noqa: BLE001
            ok = False
        if not ok:
            miss4.append(f"④本册排除名单有 {len(nou)} 项没有 u（例 {nou[:3]}）：书线逐格核过后在账校准登记表登记机制 exclusion_nou_checked（ws、册、原因写逐格理由）")
    return miss1, miss4


def _real_text_cells(text_id: str, vol: str) -> set[str] | None:
    """现行书文（GUJI_BOOK_TEXT 检出）本册里是真字的格 {页:列:格}；读不到 → None（不当没有）。"""
    import os
    root = os.environ.get("GUJI_BOOK_TEXT")
    if not root or len(text_id) < 3:
        return None
    for nm in dict.fromkeys([vol, str(vol).zfill(2), str(vol).zfill(3), str(int(vol)) if str(vol).isdigit() else vol]):
        f = Path(root) / "Book" / text_id[-3] / text_id[-2] / text_id[-1] / text_id / "default" / f"{nm}.char.json"
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        from ..real_char import is_real_char
        return {str(x.get("a")) for pg in d.get("pages", []) for c in pg.get("columns", []) for x in c.get("cells", [])
                if is_real_char(x.get("c")) and x.get("fig") is None}
    return None


def _na_123(text_id: str, vol: str) -> str | None:
    """第 1–3 条不适用的判定（总管 12-28）：排除名单文件、排除表、本册书文都读到了，且排除表里**任何原因**的行都没有落在书文现字是真字的格上
    （后汉书 142 格版心列原因是 not_text、书文却是真字，照排除名单换会全变 □，所以不能只看 figure 行）→ 返回说明；读不到不算没有 → None。"""
    try:
        from .._cv import default_path, load_exclusions
        ex = Path(default_path())
        if not ex.exists():
            return None
        rows = load_exclusions(str(ex))
        want = int(vol)
        if not isinstance(rows, dict):
            return None
        real = _real_text_cells(text_id, vol)
        if real is None:
            return None
        n = 0
        for k in rows:
            ks = str(k).removeprefix("v2:")
            if _vol_of(ks) != want:
                continue
            if ks.split(":", 1)[-1] in real:        # 键 vol05:148:2:14 → 148:2:14
                n += 1
    except Exception:  # noqa: BLE001
        return None
    return f"排除表（{ex.name}）和本册书文都已读到，没有任何原因的排除行落在书文真字上" if n == 0 else None


def _same(recorded: str, current: str, cfg: dict) -> bool:
    """对拍记录的版本串＝当前，或 cfg["same_code"] 里声明「记录的提交／版本与当前代码相同」（合并出版本后号会变；声明前须核过两边代码相同，如 git diff 为空）。"""
    return bool(recorded) and (recorded == current or (cfg.get("same_code") or {}).get(recorded) == current)


def lift_preconditions(text_id: str, vol: str, ws: Path | str | None = None, *, now: datetime | None = None,
                       pairs: Path | None = None, cfg: dict | None = None) -> list[str]:
    now = now or datetime.now(timezone.utc)
    cfg = cfg if cfg is not None else _cfg()
    miss: list[str] = []
    na = _na_123(text_id, vol)
    if na:
        import sys
        print(f"ⓘ 换包暂缓解除前提：第 1–3 条不适用（{na}）", file=sys.stderr)
    m1, m4 = _c1_c4(vol, text_id, now)
    if not na:
        miss += m1
    else:
        m1 = []
    # 2
    if not na:
        try:
            from .. import _cv
            _cv.register_exclusion_lift_provider        # 门面登记的名字：cv 里没有该模块时取不到，抛 ImportError／AttributeError
            need = _ver(cfg.get("min_cv"))
            if not need:
                miss.append("②min_cv 还没定（等 gm3/exclusion-lift 合进 cv 并出版本后填进 config/hold_lift.json）：按缺处理，不当不限")
            elif _ver(_cv_ver()) < need:
                miss.append(f"②cv 版本 {_cv_ver() or '未知'} 低于 {cfg.get('min_cv')}（含 gm3/exclusion-lift 的版本）")
        except Exception as e:  # noqa: BLE001
            miss.append(f"②换包用的 cv 里没有 exclusion-lift（{type(e).__name__}）：换用含 gm3/exclusion-lift 的 cv")
    # 3
    mv, cv = _manager_ver(), _cv_ver()
    last = None
    fetch_err = None
    if pairs is None and not na:
        pairs, fetch_err = _latest_pairs()
    try:
        if pairs is None:
            raise OSError("取不到最新对拍表")
        with open(pairs, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r.get("书") == text_id and (not r.get("册") or r["册"] in ("*", vol, str(vol).lstrip("0"))):
                    last = r
    except OSError:
        last = None
    if na:
        pass
    elif fetch_err:
        miss.append(f"③取不到 manager dev 最新对拍表（{fetch_err}）：换到 gh 能读 open-guji/guji-manager 的环境重跑；不许绕")
    elif last is None:
        miss.append("③没有本书的对拍记录（tools/dianjiao/换包解除对拍.tsv）：「补执行机心跳」线跑对拍后登记；不许绕")
    elif str(last.get("误放", "")).strip() != "0":
        miss.append(f"③对拍误放 {last.get('误放')!r} 不是 0：不许绕")
    elif not (_same(last.get("cv版本", ""), cv, cfg) and _same(last.get("manager版本", ""), mv, cfg)):
        miss.append(f"③对拍绑定的版本（cv {last.get('cv版本')}／manager {last.get('manager版本')}）不是当前（cv {cv or '未知'}／manager {mv or '未知'}）：版本换了要重跑对拍；不许绕")
    miss += m4
    # 5
    need5 = _ver(cfg.get("min_manager"))
    if need5 and _ver(mv) < need5:
        miss.append(f"⑤manager {mv or '未知'} 低于 {cfg.get('min_manager')}（gm3-fill-pending-jiazhu 随发版上线的版本）")
    return miss
