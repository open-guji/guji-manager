"""老写法 → `page_kinds` 迁移（页型表第 3 步，2026-11-04）。

册 yaml 里的

    params:
      border_detect_gate: {body_pages: [88], table_pages: ["8-163"]}
      row_segment: {roster_pages: ["89-132"]}

改写成顶层

    page_kinds: {body: [88], table: ["8-163"], roster: ["89-132"]}

用 ruamel 往返读写，注释和排版尽量保留（搬走的行上的行内注释会跟着丢，干跑时看 diff）。
**每册都核**：改写前后各用缺省管线算一遍每步的 `params_hash`，一步不同就不改写那册（报「指纹有变」）。
缺省只干跑；`apply=True` 才写文件。写的是 `books_dir` 下的册 yaml（`guji db sync` 拉下来的那份），
**不推中心库**——推库要用户点头（`guji db push`）。

本模块在 ops，不进任何 Step 的 `code_deps`。
"""
from __future__ import annotations

import difflib
import io
import shutil
import tempfile
from pathlib import Path

from .._cv import KIND_PARAM, load_page_kinds

#: 页型 → 第一个认得它的 cv 版本（没登记＝一直都认；`None`＝只在 dev、还没发版，任何册钉的版本都不认）。
#: 册钉着的 cv 版本（`cv_version`）早于这里的版本，就**不能**把老写法换成 page_kinds 新写法——旧 cv 读到不认识的页型会报错。
#: 页型随版发出后，把这里的 `None` 改成版本号（cv 的 CHANGELOG 里查）。2026-12-24 起。
KIND_SINCE: dict[str, str | None] = {
    "no_ref": "0.7.82",
    "layout_off": "0.11.27",
    "juanshou": "0.11.27",
    "juanti": "0.12.33",
    "guanxian": "0.12.33",
    "column_grid": "0.12.33",
}


def KIND_PARAM_NAMES() -> list[str]:
    """装着的 cv 认得的页型名（测试用）。"""
    return list(KIND_PARAM)


def _ver(v) -> tuple[int, ...] | None:
    import re
    m = re.match(r"^v?(\d+(?:\.\d+)*)", str(v or "").strip())
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def blocked_kinds(moved, cv_version) -> list[str]:
    """册钉着 `cv_version` 时，`moved` 里哪些页型它认不得（没钉＝跟着装的版本，不拦）。"""
    pin = _ver(cv_version)
    if pin is None:
        return []
    out = []
    for kind in moved:
        if kind not in KIND_SINCE:
            continue
        since = KIND_SINCE[kind]
        if since is None or pin < (_ver(since) or ()):
            out.append(kind)
    return out


def _rt():
    from ruamel.yaml import YAML
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    y.allow_unicode = True
    y.indent(mapping=2, sequence=4, offset=2)      # 册 yaml 的写法：`  - file:`（序列缩进 2、短横后 2）
    return y


def migrate_text(text: str) -> tuple[str | None, dict]:
    """一份册 yaml 文本 → (新文本 | None, 信息)。

    信息：`moved` {页型: 页号}，`dropped` [老字段路径]（空值去掉），`conflict`（已有 page_kinds 且值不同）。
    没有老写法 → (None, 信息里 moved 为空)。"""
    y = _rt()
    data = y.load(text)
    info: dict = {"moved": {}, "dropped": [], "conflict": None}
    if not hasattr(data, "get"):
        return None, info
    params = data.get("params")
    if not params:
        return None, info
    found: dict[str, object] = {}
    for kind, (sid, field) in KIND_PARAM.items():
        sub = params.get(sid)
        if sub is not None and field in sub:
            found[kind] = sub[field]
    if not found:
        return None, info
    moved: dict[str, object] = {}
    for kind, v in found.items():
        if not v:
            info["dropped"].append(".".join(KIND_PARAM[kind]))
        else:
            moved[kind] = v
    existing = data.get("page_kinds")
    if existing:
        old = load_page_kinds(dict(existing))
        for k, v in moved.items():
            if k in old and old[k] != list(v):
                info["conflict"] = f"page_kinds.{k} 已有且与老写法不同（{old[k]} / {list(v)}）"
                return None, info
    for kind, (sid, field) in KIND_PARAM.items():
        sub = params.get(sid)
        if sub is not None and field in sub:
            del sub[field]
            if not sub:
                del params[sid]
    if not params:
        del data["params"]
    if moved:
        from ruamel.yaml.comments import CommentedMap
        pk = data.get("page_kinds")
        if pk is None:
            pk = CommentedMap()
            keys = list(data.keys())
            pos = keys.index("params") if "params" in keys else len(keys)
            data.insert(pos, "page_kinds", pk)
        for kind in KIND_PARAM:               # 固定顺序 body／table／roster
            if kind in moved:
                pk[kind] = moved[kind]
    info["moved"] = {k: [p for p in v] for k, v in moved.items()}
    buf = io.StringIO()
    y.dump(data, buf)
    return buf.getvalue(), info


def step_fingerprints(book_id: str, books_dir: Path) -> dict[str, str]:
    """缺省管线逐步的 `params_hash`（册配置里新老写法的唯一差别只能在这里体现）。"""
    import warnings
    from .._cv import load_book
    from .._cv import Engine, params_hash
    from .._cv import default_pipeline_id, load_pipeline
    from .._cv import STEPS
    from .._cv import ImageCache
    from .._cv import ProductStore
    import os
    # 迁移前的册本来就带老写法：cv 读配置遇老写法会报错（或警告），这里明说放行（cv 的 GUJI_ALLOW_OLD_PAGE_SYNTAX）
    old_env = os.environ.get("GUJI_ALLOW_OLD_PAGE_SYNTAX")
    os.environ["GUJI_ALLOW_OLD_PAGE_SYNTAX"] = "1"
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", FutureWarning)
            book = load_book(book_id, books_dir)
    finally:
        if old_env is None:
            os.environ.pop("GUJI_ALLOW_OLD_PAGE_SYNTAX", None)
        else:
            os.environ["GUJI_ALLOW_OLD_PAGE_SYNTAX"] = old_env
    pl = load_pipeline(default_pipeline_id(book))
    with tempfile.TemporaryDirectory() as t:
        eng = Engine(book, pl, store=ProductStore(Path(t) / "p"), cache=ImageCache(Path(t) / "c"), log=lambda s: None)
        out = {}
        for sid in pl.steps:
            st = STEPS[sid]
            out[sid] = params_hash(eng.ctx.params_for(st), st.spec.soft_params, st.spec.path_params)
        return out


def effective_cv_version(book_id: str, books_dir: Path):
    """册的有效 `cv_version` 钉（册层／组层／基础配置合起来读；读不出来返回 None）。"""
    import os
    import warnings
    from .._cv import load_book
    old_env = os.environ.get("GUJI_ALLOW_OLD_PAGE_SYNTAX")
    os.environ["GUJI_ALLOW_OLD_PAGE_SYNTAX"] = "1"
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return load_book(book_id, books_dir).cv_version
    except Exception:  # noqa: BLE001
        try:                                    # 读不全配置（缺组层等）：退回册自己 yaml 里写的钉
            v = _rt().load((Path(books_dir) / f"{book_id}.yaml").read_text(encoding="utf-8")).get("cv_version")
            return None if v is None else str(v)
        except Exception:  # noqa: BLE001
            return None
    finally:
        if old_env is None:
            os.environ.pop("GUJI_ALLOW_OLD_PAGE_SYNTAX", None)
        else:
            os.environ["GUJI_ALLOW_OLD_PAGE_SYNTAX"] = old_env


def run(books_dir: Path, *, apply: bool = False, only: list[str] | None = None, force_old_pin: bool = False) -> list[dict]:
    """扫 `books_dir` 下每份册 yaml。返回每份有老写法的册的结果：
    `{book, status: migrated|dry|pin_old|unchanged_fp_mismatch|conflict|error, moved, dropped, diff, detail, cv_version}`。
    `pin_old`＝册钉的 cv 版本认不得要改成的页型（`KIND_SINCE`），**列进待迁清单、不改**，等册升版时随同改；
    `force_old_pin=True` 才无视钉版本照改（只给没人跑旧版的场合）。"""
    books_dir = Path(books_dir)
    results: list[dict] = []
    for f in sorted(books_dir.glob("*.yaml")):
        if only and f.stem not in only:
            continue
        text = f.read_text(encoding="utf-8")
        try:
            new, info = migrate_text(text)
        except Exception as e:  # noqa: BLE001
            results.append({"book": f.stem, "status": "error", "detail": f"{type(e).__name__}: {e}"})
            continue
        if info["conflict"]:
            results.append({"book": f.stem, "status": "conflict", "detail": info["conflict"], **info})
            continue
        if new is None:
            continue
        pin = effective_cv_version(f.stem, books_dir)
        blocked = blocked_kinds(info["moved"], pin)
        if blocked and not force_old_pin:
            need = ["未发版" if KIND_SINCE[k] is None else f"≥{KIND_SINCE[k]}" for k in blocked]
            results.append({"book": f.stem, "status": "pin_old", "cv_version": pin, "blocked": blocked,
                            "detail": f"钉 cv {pin or '无'}，认不得页型 {'、'.join(f'{k}（{n}）' for k, n in zip(blocked, need))}；不改，待册升版时随同改",
                            **info})
            continue
        diff = "".join(difflib.unified_diff(text.splitlines(True), new.splitlines(True), f"{f.name}", f"{f.name}（改后）", n=1))
        # 指纹核：把改后的文本放进一份临时拷贝（带上同级 config/），改前改后各算一遍
        with tempfile.TemporaryDirectory() as t:
            tb = Path(t) / "books"
            shutil.copytree(books_dir, tb)
            cfg = books_dir.parent / "config"
            if cfg.is_dir():                    # 只拷顶层 yaml（基础配置在这）；语料包、字形包动辄上百 MB，指纹用不着
                (Path(t) / "config").mkdir()
                for y in cfg.glob("*.yaml"):
                    shutil.copy2(y, Path(t) / "config" / y.name)
            try:
                before = step_fingerprints(f.stem, tb)
                (tb / f.name).write_text(new, encoding="utf-8")
                after = step_fingerprints(f.stem, tb)
            except Exception as e:  # noqa: BLE001
                results.append({"book": f.stem, "status": "error", "detail": f"算指纹出错 {type(e).__name__}: {e}", **info})
                continue
        if before != after:
            bad = sorted(s for s in before if before[s] != after.get(s))
            results.append({"book": f.stem, "status": "unchanged_fp_mismatch", "detail": f"这些步的参数指纹会变：{bad}", **info})
            continue
        if apply:
            f.write_text(new, encoding="utf-8")
        results.append({"book": f.stem, "status": "migrated" if apply else "dry", "diff": diff, "cv_version": pin, **info})
    return results
