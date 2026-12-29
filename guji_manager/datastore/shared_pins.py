"""书在数据目录里钉的共享层版本：PUA 码表（``pua_table_pin``）与配置组（``groups.config: <组>@<版>``）。

只读这两个钉、算版本在哪个共享层工作区，不碰网络、不碰库。原在 ``ops/pua_table.py``、``ops/group_config.py``，
12-07 挪到 datastore：``workcopy.refresh_pua_table``／``refresh_group_configs``（``guji db pull／sync`` 顺带拉共享层）
要用，底层不该 import ``ops``（拆 ``datastore.workcopy``↔``ops`` 的 import 环）。``ops`` 里旧名照旧可用（同一对象）。
"""
from __future__ import annotations

import re
from pathlib import Path

# ---------------------------------------------------------------- PUA 码表（原 ops/pua_table.py）

PUA_WS = "pua-wyg"                 # v1 的工作区（旧名，冻结）
PUA_WS_V2 = "pua-wenyuange"        # v2 起的工作区
ALL_WS = (PUA_WS, PUA_WS_V2)
PIN_KEY = "pua_table_pin"
_PIN_RE = re.compile(r"^v?(\d+)$", re.IGNORECASE)


def parse_pin(v) -> int | None:
    """``3`` / ``"3"`` / ``"v3"`` → 3；空 → None；别的报错（不猜）。"""
    if v is None or v == "" or v is False:
        return None
    m = _PIN_RE.match(str(v).strip())
    if not m or int(m.group(1)) < 1:
        raise ValueError(f"{PIN_KEY} 要写版本号（如 1 或 v1），收到 {v!r}")
    return int(m.group(1))


def pua_ws(n: int) -> str:
    """版本 ``v<n>`` 在哪个共享层工作区：v1 → ``pua-wyg``，v2 起 → ``pua-wenyuange``。
    与 cv ``core/pua_table_pin.pua_ws``（cv #2150）同一规则；不经门面取 cv 的，免得老 cv 上门面对不齐，
    两边一致由 ``tests/test_pua_table_shared.py`` 核。"""
    if int(n) < 1:
        raise ValueError(f"{PIN_KEY} 要 ≥1，收到 {n!r}")
    return PUA_WS if int(n) == 1 else PUA_WS_V2


def pins_in(data: Path | str) -> set[int]:
    """数据目录里 ``config/book_defaults.yaml`` 与 ``books/*.yaml`` 写的 ``pua_table_pin``（顶层键）。"""
    import yaml
    data = Path(data)
    out: set[int] = set()
    for f in [data / "config" / "book_defaults.yaml", *sorted((data / "books").glob("*.yaml"))]:
        try:
            d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError, yaml.YAMLError):
            continue
        if isinstance(d, dict):
            n = parse_pin(d.get(PIN_KEY))
            if n:
                out.add(n)
    return out


# ---------------------------------------------------------------- 配置组（原 ops/group_config.py）

#: 组层工作区里的版本目录（``workcopy.GROUP_DIR`` 是带尾斜杠的前缀写法，同一目录）
GROUP_DIR = "config/group"
_REF = re.compile(r"^([a-z][a-z0-9_]*)@v?(\d+)$")
#: 配置组改名表 {旧名: 新名}（2026-11-29；新名 v1 与旧名 v1 键值逐字相同）
RENAMED = {"wyg": "wenyuange", "wyd": "wuyingdian"}


def rename_warning(name: str, ver: int | None = None) -> str | None:
    """书引了已改名的旧组名 → 警告文字（按 ``RENAMED`` 填新名）；没改名返回 None。只是提示，不拦跑。"""
    new = RENAMED.get(name)
    if not new:
        return None
    old = f"{name}@{ver}" if ver else name
    want = f"{new}@{ver}" if ver else new
    return f"配置组 {name} 已改名 {new}，请改 groups.config（{old} → {want}）；旧名冻结只读，照样能读"


def parse_ref(v) -> tuple[str, int]:
    """``"wyg@1"`` → ("wyg", 1)；别的写法报错（与 cv ``book_config.parse_group_ref`` 同口径）。"""
    m = _REF.match(str(v or "").strip())
    if not m or int(m.group(2)) < 1:
        raise SystemExit(f"groups.config 要写成 <组名>@<版本>（如 wyg@1），收到 {v!r}")
    return m.group(1), int(m.group(2))


def config_refs(data: Path | str) -> list[tuple[str, int]]:
    """数据目录里 ``config/book_defaults.yaml`` 的 ``groups.config``；没写返回空。"""
    v = _groups(data).get("config")
    return [] if v in (None, "") else [parse_ref(v)]


def version_file(root: Path | str, n: int) -> Path:
    return Path(root) / GROUP_DIR / f"v{n}.yaml"


def _groups(data: Path | str) -> dict:
    import yaml
    try:
        d = yaml.safe_load((Path(data) / "config" / "book_defaults.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError, yaml.YAMLError):
        return {}
    g = d.get("groups") if isinstance(d, dict) else None
    return g if isinstance(g, dict) else {}


def model_refs(data: Path | str) -> list[tuple[str, int]]:
    """``groups.model`` 里点了名的组共用模型 ``<组>@<版>``（cv ``book_config.group_model_refs``，12-28）；不带版本的只是登记，不列。
    所钉组配置自己写的 ``shared_models`` 另见 ``group_shared_models``（要先有那份组配置）。"""
    v = _groups(data).get("model") or []
    return [parse_ref(x) for x in ([v] if isinstance(v, str) else v) if "@" in str(x)]


def group_shared_models(group_yaml: Path | str) -> int | None:
    """组配置 ``v<N>.yaml`` 顶层的 ``shared_models: <M>``：这版组配置配第几套组共用模型（cv ≥0.12.53）；没写返回 None。"""
    import yaml
    d = yaml.safe_load(Path(group_yaml).read_text(encoding="utf-8")) or {}
    n = d.get("shared_models") if isinstance(d, dict) else None
    return int(n) if n is not None else None


def models_dir(root: Path | str, n: int) -> Path:
    """组共用模型一套的根；下面照数据目录摆 ``config/groups/…``。与组配置同在 ``GROUP_DIR`` 下，一起拉、同样只增不改。"""
    return Path(root) / GROUP_DIR / "models" / f"v{n}"
