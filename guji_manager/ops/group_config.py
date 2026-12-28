"""配置组共享层 ``group-<组>``（cv 组层，CV0 2026-11-28；cv `core/book_config.py`、`doc/design/配置组层.md`）。

- **布局**：中心库只读工作区 ``group-<组>``，版本文件 ``config/group/v<N>.yaml``（形状同 ``book_defaults.yaml``，顶层
  ``meta:`` 是说明），只增不改（``workcopy.versioned_prefix``）。普通 push／sync 拒写，只有 ``guji config-group publish``（升级脚本身份）能写。
- **钉**：书在 ``config/book_defaults.yaml`` 写 ``groups: {config: <组>@<版>}``；``guji db pull／sync`` 顺带把引用的组拉成
  ``borrowed_root('group-<组>')`` 只读副本，拉不到报错。
- **组版本与字形库共享库版本是两套号**：``wyg@1`` 与 ``glyphlib-wyg-v1`` 各自升，互不相关。
- **组改名（2026-11-29 用户定，CV0 转）**：组名改拼音全拼，旧名见 ``RENAMED``。旧名 ``group-<旧>`` 冻结只读、不删、不做别名：
  书还引旧名照样能拉能跑，pull／precheck 只警告「组已改名」；``config-group publish`` 旧名直接拒。
  只管**配置组**；字形共享库 ``glyphlib-wyg-v1`` 已推只能写一次、名字参与字形匹配，照旧在用，不报警（下一版起叫
  ``glyphlib-wenyuange-v2``，GM2 定）。
"""
from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

# 钉的解析与改名表挪到了 datastore/shared_pins.py（12-07 拆 workcopy↔ops 环）；旧名照旧从这里可用
from ..datastore.shared_pins import (  # noqa: F401
    _REF, GROUP_DIR, RENAMED, config_refs, model_refs, models_dir, parse_ref, rename_warning, version_file,
)

GROUP_PREFIX = "group-"


def versions(root: Path | str) -> list[int]:
    d = Path(root) / GROUP_DIR
    out = []
    for f in d.glob("v*.yaml") if d.is_dir() else []:
        m = re.fullmatch(r"v(\d+)\.yaml", f.name)
        if m:
            out.append(int(m.group(1)))
    return sorted(out)


def workdir(name: str, branch: str = "main") -> Path:
    """升级脚本用的 ``group-<组>`` 工作区目录（只有 ``workspace.yaml`` 和标记；数据在数据目录）。"""
    from .._cv import data_home
    ws = GROUP_PREFIX + name
    d = data_home() / branch.replace("/", "__") / ".shared" / ws
    d.mkdir(parents=True, exist_ok=True)
    (d / "workspace.yaml").write_text(f"id: {ws}\n", encoding="utf-8")
    (d / ".central.json").write_text(json.dumps({"ws": ws, "branch": branch}) + "\n", encoding="utf-8")
    return d


def check(doc: dict, where: str) -> None:
    """组配置的禁写检查：有新 cv 用 cv 的（唯一口径）；cv 太旧没有组层就拒绝出版。"""
    from .. import _cv
    try:
        fn = _cv.check_group_layer
    except (AttributeError, ImportError) as e:
        raise SystemExit("本机 cv 没有组层（要含 cv #2064 的版本）：装新 cv 再出组配置") from e
    try:
        fn({k: v for k, v in doc.items() if k != "meta"}, where)
    except ValueError as e:                       # cv BookConfigError 是 ValueError
        raise SystemExit(str(e)) from e


def _refuse_renamed(name: str) -> None:
    if name in RENAMED:
        raise SystemExit(f"配置组 {name} 已改名 {RENAMED[name]}，旧名冻结只读，不再出新版：改用 "
                         f"guji config-group publish {RENAMED[name]} …")


def build(name: str, src_yaml: Path | str, base_ws: Path | str, *, note: str = "") -> Path:
    """出新版 ``v<N>``（N＝已有最大号 + 1）写进 ``group-<组>`` 的数据目录；``meta`` 补上版本、日期、备注。"""
    import yaml

    from .._cv import central_data_dir, central_marker
    src_yaml, base_ws = Path(src_yaml), Path(base_ws)
    _refuse_renamed(name)
    ws = GROUP_PREFIX + name
    m = central_marker(base_ws) or {}
    if m.get("ws") != ws:
        raise SystemExit(f"{base_ws} 不是 {ws} 工作区")
    doc = yaml.safe_load(src_yaml.read_text(encoding="utf-8")) or {}
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        raise SystemExit(f"组名 {name!r} 不合规（小写字母开头，字母数字下划线）")
    if not isinstance(doc, dict) or not doc:
        raise SystemExit(f"{src_yaml} 要是非空映射")
    if "meta" in doc:
        raise SystemExit(f"{src_yaml} 里别写 meta:，说明用 --note（meta 由出版脚本生成）")
    check(doc, f"组配置 {name}（{src_yaml}）")
    data = central_data_dir(ws, str(m.get("branch") or "main"))
    have = versions(data)
    n = have[-1] + 1 if have else 1
    f = version_file(data, n)
    if f.exists():
        raise FileExistsError(f"{ws} v{n} 已存在（{f}）")
    f.parent.mkdir(parents=True, exist_ok=True)
    meta = {"group": name, "version": n, "created": datetime.date.today().isoformat(), "note": note,
            "source": src_yaml.name}
    text = src_yaml.read_text(encoding="utf-8")       # 原文照抄（保留注释），前面加生成的 meta 段
    f.write_text(yaml.safe_dump({"meta": meta}, allow_unicode=True, sort_keys=False) + text, encoding="utf-8")
    return f


def publish(src, conn, name: str, src_yaml: Path | str, *, note: str = "", actor: str | None = None,
            branch: str = "main", dry_run: bool = False) -> dict:
    """``guji config-group publish``：拉 ``group-<组>``（库里还没有就新开）→ 出 ``v<N>`` → 推（升级脚本身份）。"""
    from .._cv import _db_manifest, workcopy_pull as pull, workcopy_push as push
    _refuse_renamed(name)                            # 先拒，别为旧名开工作区、拉库
    ws = workdir(name, branch)
    if _db_manifest(src, GROUP_PREFIX + name):
        pull(src, ws, force=True)
    f = build(name, src_yaml, ws, note=note)
    n = int(f.stem[1:])
    try:
        rep = push(conn, ws, actor=actor, shared_writer=True, dry_run=dry_run)
    except BaseException:
        f.unlink(missing_ok=True)                    # 没推上去：别留一份本地独有的版本
        raise
    if dry_run:
        f.unlink(missing_ok=True)
    return {"group": name, "version": n, "ref": f"{name}@{n}", "file": str(f), "push": rep}


#: 组共用模型里许放的目录：与书无关的那些；``book_prompt.json``、``pair_clf.json`` 是各书自己的，放进来会被别的书误用
MODEL_PREFIXES = ("config/groups/l2model/", "config/groups/ids/", "config/groups/family/")


def model_versions(root: Path | str) -> list[int]:
    d = Path(root) / GROUP_DIR / "models"
    return sorted(int(m.group(1)) for f in (d.iterdir() if d.is_dir() else ()) if (m := re.fullmatch(r"v(\d+)", f.name)) and f.is_dir())


def build_models(name: str, src_dir: Path | str, base_ws: Path | str, files: list[str]) -> Path:
    """出一套组共用模型 ``config/group/models/v<N>``：从 ``src_dir``（一本书的数据目录）照原路径逐字节拷 ``files``。
    版本号与组配置 ``v<N>.yaml`` 各走各的；书要在 ``groups.model`` 写 ``<组>@<N>`` 才用上，出新版不牵连任何书。"""
    from .._cv import central_data_dir, central_marker
    _refuse_renamed(name)
    ws, src_dir = GROUP_PREFIX + name, Path(src_dir)
    m = central_marker(Path(base_ws)) or {}
    if m.get("ws") != ws:
        raise SystemExit(f"{base_ws} 不是 {ws} 工作区")
    if not files:
        raise SystemExit("没给要放的文件")
    for rel in files:
        if ".." in Path(rel).parts or not rel.startswith(MODEL_PREFIXES):
            raise SystemExit(f"组共用模型只收 {'、'.join(MODEL_PREFIXES)} 下的文件，收到 {rel}（各书自己的配置留在书里）")
        if not (src_dir / rel).is_file():
            raise SystemExit(f"{src_dir} 里没有 {rel}")
    data = central_data_dir(ws, str(m.get("branch") or "main"))
    have = model_versions(data)
    dst = models_dir(data, have[-1] + 1 if have else 1)
    for rel in dict.fromkeys(files):
        f = dst / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes((src_dir / rel).read_bytes())
    return dst


def publish_models(src, conn, name: str, src_dir: Path | str, files: list[str], *, actor: str | None = None,
                   branch: str = "main", dry_run: bool = False) -> dict:
    """``guji config-group publish-models``：拉 ``group-<组>`` → 出新一套 → 推（升级脚本身份，已有版本不可改）。"""
    import shutil

    from .._cv import _db_manifest, workcopy_pull as pull, workcopy_push as push
    _refuse_renamed(name)
    ws = workdir(name, branch)
    if _db_manifest(src, GROUP_PREFIX + name):
        pull(src, ws, force=True)
    d = build_models(name, src_dir, ws, files)
    try:
        rep = push(conn, ws, actor=actor, shared_writer=True, dry_run=dry_run)
    except BaseException:
        shutil.rmtree(d, ignore_errors=True)
        raise
    if dry_run:
        shutil.rmtree(d, ignore_errors=True)
    n = int(d.name[1:])
    return {"group": name, "version": n, "ref": f"{name}@{n}", "dir": str(d), "files": len(files), "push": rep}
