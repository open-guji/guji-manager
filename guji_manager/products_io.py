"""第四步定字产物的读口：`seed_admit`（旧名）与 `char_decide`（新名，cv P3）两名并认。

规则（CV4 通知 11-28 第四、六节）：
- 目录／页顶层键／事件 `target.step`：先新后旧；新旧目录并存时以 `char_decide/` 为准。
- 旧事件 `target.step=seed_admit` 永不改写，读端永久并认；写端先写旧名（`RULING_STEP`），
  读端全认新名后再切（切前通知）。
- manager 里不再写 `"seed_admit"` 字面，一律经这里。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

def _cv_attr(name: str):
    """cv 的兼容读口（`manager_api`：read_final_store／final_page_dict／final_dir／invalidate_final／is_admit_step）。
    有就转给 cv，规则只在 cv 一处；旧 cv 没有时返回 None，退回下面的本地实现（行为相同）。"""
    try:
        from . import _cv
        return getattr(_cv, name)
    except Exception:  # noqa: BLE001 —— 旧 cv／没装 cv／没登记
        return None


DECIDE_NEW = "char_decide"
DECIDE_OLD = "seed_admit"
DECIDE_STEPS = (DECIDE_NEW, DECIDE_OLD)
#: 人裁／AI 裁定事件 target.step 的写名（cv 兼容读口上线、各读端全认新名前继续写旧名）
RULING_STEP = DECIDE_NEW


def active_step() -> str:
    """本机 cv 现在用的收尾步名：cv 改名版（open-guji-cv#2033，v0.9.16）起是 char_decide，之前是 seed_admit。

    问 cv `decide_names.ADMIT_STEP_ACTIVE`（v0.9.14 起有）。不查 `STEPS`：那是步模块导入前的空注册表，
    裸查恒判旧名（11-28 CV4：exp 的 `use_human_verdicts: false` 因此挂在旧键、被引擎忽略；同类见 runner #1272）。"""
    try:
        from ._cv import ADMIT_STEP_ACTIVE
    except Exception:  # noqa: BLE001 —— 更老的 cv 没有 decide_names：收尾就叫 seed_admit
        return DECIDE_OLD
    return DECIDE_NEW if ADMIT_STEP_ACTIVE == DECIDE_NEW else DECIDE_OLD


def fold_params(params: dict | None) -> dict | None:
    """一层参数 `{step_id: {…}}` 里收尾两个键并成本机 cv 生效的那个（cv `fold_admit_params` 的同口径；
    两个键同时写 → ValueError，不猜谁生效）。没写收尾键原样返回。"""
    if not isinstance(params, dict):
        return params
    present = [k for k in DECIDE_STEPS if k in params]
    act = active_step()
    if not present or present == [act]:
        return params
    if len(present) == 2:
        raise ValueError(f"参数里 {DECIDE_NEW}: 与 {DECIDE_OLD}: 同时写了：同一层只留一处")
    out = {k: v for k, v in params.items() if k not in DECIDE_STEPS}
    out[act] = params[present[0]]
    return out


def pipeline_step(name: str, steps) -> str:
    """`--from/--to` 之类写的步名 → 管线里真有的那个（收尾新旧名互认）；别的步名原样。"""
    if name in DECIDE_STEPS:
        for s in DECIDE_STEPS:
            if s in steps:
                return s
    return name


def is_decide_step(step: Any) -> bool:
    f = _cv_attr("is_admit_step")
    return bool(f(step)) if f else step in DECIDE_STEPS


def decide_dir(root: Path | str, book: str | None = None) -> Path:
    """`<root>[/<book>]/char_decide`；没有新目录时退回旧名目录（都没有也返回新名路径，调用方自行判存在）。"""
    base = Path(root) / book if book else Path(root)
    f = _cv_attr("final_dir")
    if f and book:
        d = f(root, book)
        return d if d is not None else base / DECIDE_NEW
    new = base / DECIDE_NEW
    if new.is_dir() or not (base / DECIDE_OLD).is_dir():
        return new
    return base / DECIDE_OLD


def decide_pages(root: Path | str, book: str | None = None) -> list[Path]:
    """本册收尾产物的页文件。**新旧目录并存时按页并认**：同一页 `char_decide/` 优先，`char_decide/` 没有的页取
    `seed_admit/`（同 cv `read_final_store` 逐页先新后旧的口径）。

    并存的来历：老册没 `migrate-name` 就在改名版 cv 上局部重跑几页，新页落 `char_decide/`、其余仍在 `seed_admit/`，
    `migrate-name` 见并存拒迁。以前这里只认 `decide_dir` 选中的一个目录——史記 15 册（12-05 SJ）`char_decide/` 只有重跑的
    7 页、`seed_admit/` 有 240 页，导出只出 7 页，`land --text` 把其余页的 48120 个 u 补记 gone，被 guard-stop 拦下。
    只有一个目录时与以前逐字相同。返回按页名排序。"""
    base = Path(root) / book if book else Path(root)
    new, old = base / DECIDE_NEW, base / DECIDE_OLD
    if not (new.is_dir() and old.is_dir()):
        return sorted(decide_dir(root, book).glob("p*.json"))
    seen: dict[str, Path] = {f.name: f for f in new.glob("p*.json")}
    for f in old.glob("p*.json"):
        seen.setdefault(f.name, f)
    return [seen[k] for k in sorted(seen)]


def mixed_dirs(root: Path | str, book: str | None = None) -> tuple[int, int] | None:
    """新旧目录并存且旧目录补了新目录没有的页 → (新目录页数, 旧目录补上的页数)；否则 None。导出等处据此提示。"""
    base = Path(root) / book if book else Path(root)
    new, old = base / DECIDE_NEW, base / DECIDE_OLD
    if not (new.is_dir() and old.is_dir()):
        return None
    n_new = {f.name for f in new.glob("p*.json")}
    extra = {f.name for f in old.glob("p*.json")} - n_new
    return (len(n_new), len(extra)) if n_new and extra else None


def decide_page_dir(root: Path | str, book: str | None, key: str) -> Path:
    """这一页（`key`＝pNNNN）收尾产物所在的目录：同 `decide_pages` 逐页先新后旧；都没有返回 `decide_dir`。
    读这页的 `_manifest.jsonl` 行、按页名直接开页文件用（新旧目录并存时，旧目录补上的页只在旧目录里）。
    `book` 为 None 时 `root` 就是一册的产物目录（同 `decide_dir`）。"""
    base = Path(root) / book if book else Path(root)
    for s in DECIDE_STEPS:
        if (base / s / f"{key}.json").exists():
            return base / s
    return decide_dir(root, book)


def layer(doc: dict) -> dict:
    """页 json 的定字层：顶层键 char_decide／seed_admit 都认；都没有当整页就是层（同旧 `doc.get("seed_admit", doc)`）。"""
    if not isinstance(doc, dict):
        return doc
    f = _cv_attr("final_page_dict")
    if f:
        return f(doc, strict=False)
    for k in DECIDE_STEPS:
        if k in doc:
            return doc[k]
    return doc


def layer_strict(doc: dict) -> dict:
    """同 `layer`，但缺键时 KeyError（旧 `doc["seed_admit"]` 的语义）。"""
    f = _cv_attr("final_page_dict")
    if f:
        return f(doc)
    for k in DECIDE_STEPS:
        if k in doc:
            return doc[k]
    raise KeyError(DECIDE_NEW)


def resolve_step_dir(root: Path | str, book: str, step: str) -> Path:
    """通用：step 属于定字两名时按并认选目录，其余原样。"""
    return decide_dir(root, book) if is_decide_step(step) else Path(root) / book / step


def read_decide(store: Any, book: str, pk: str) -> dict | None:
    """`ProductStore.read` 的两名版；返回定字层（没有该页返回 None）。"""
    f = _cv_attr("read_final_store")
    if f and hasattr(store, "read_raw"):          # 假 store／旧 store 没有 read_raw 的走本地实现
        return f(store, book, pk)
    for s in DECIDE_STEPS:
        try:
            a = store.read(book, s, pk, s)
        except (KeyError, ValueError, LookupError):     # 旧 cv 不认新步名／新 cv 撤了旧名
            continue
        if a is not None:
            return a
    return None


def exists_decide(store: Any, book: str, pk: str) -> bool:
    for s in DECIDE_STEPS:
        try:
            if store.exists(book, s, pk):
                return True
        except (KeyError, ValueError, LookupError):
            continue
    return False


def invalidate_decide(store: Any, book: str, pk: str, reason: str, cells: list[str] | None = None) -> bool:
    """这一页的定字产物显式失效（两名目录都标，只标有条目的）；有任一名被标返回 True。"""
    f = _cv_attr("invalidate_final")
    if f:
        return bool(f(store, book, pk, reason, cells))
    hit = False
    for s in DECIDE_STEPS:
        if store.manifest(book, s).invalidate(pk, reason, cells):
            hit = True
    return hit
