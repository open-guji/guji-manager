"""产物包：一册的 products 打包存进 R2（经 guji-data Worker `/v1/packs`），新会话直接取，不再整册现算。

为什么：products 不进中心库，每个新会话要拿到「重跑前」的那份，只能从 Step1 整册重算
（殿本一册 1.5–2.5 小时）。打包后一册约十几 MB，取回是几秒到几十秒。取回的产物可以：

- 当 `guji products diff --a` 的「前」，看这次改动的前后对比；
- 当 `guji exp run --snapshot` 的上游；
- 直接放进本机 `products/` 接着增量重跑（指纹照常判：代码、参数、库变了的步照样过期，只重跑那些）。

布局（正式桶 `pack/` 之下，按名字只增不改）::

    products/<ws>/<册>/<标签>/manifest.json
    products/<ws>/<册>/<标签>/part-000.tgz …   每段 ≤ 64 MB

    products/<ws>/<册>/main-ptr/<UTC 时刻>-<标签>.json   每册的 main 指针，只增不改，最新一条为准

每份包按「册 + 标签」各存一份，不覆盖，任意两份都能取回比（不同 cv 版本、不同开关的结果并存）。
**main** 是这册当前的正式结果：`pack promote` 或 `pack push --main` 追加一条指针；`fetch` 不给标签时取 main，
没标过 main 才退回最新存的那份。标签缺省 `cv<版本>-c<语料库号>-g<字形库号>-<改动名或 UTC 时刻>`（三样版本共同决定结果，见 `version_label`）。存要正式令牌（`GUJI_DATA_TOKEN_PROD`；实验分支上存进实验桶要实验令牌），
取、列读令牌就够。包里不带 `_prev/`（上一代，只给格级复用用）和 `*.tmp`。

只当缓存用：取回时逐段核 sha256，对不上就报错，不解。产物新不新鲜照旧由引擎按指纹判，包本身不保证新鲜。
"""
from __future__ import annotations

from .. import _cv  # cv_repo()：本文件原在 cv 包里，按 __file__ 找 cv 仓
import hashlib
import re
import io
import json
import sys
import shutil
import tarfile
import time
from pathlib import Path

PART_BYTES = 64 * 1024 * 1024
SKIP_DIRS = {"_prev"}


def _client():
    from .._cv import WorkerSource
    return WorkerSource()


def _bucket(src) -> str:
    if src.branch == "main":      # 不用问 cv（`guji-manager api` 读 main 时可以没装 cv）
        return "main"
    from .._cv import is_exp_branch
    return "exp" if is_exp_branch(src.branch) else "main"


def _ws_name() -> str:
    """产物包键里的工作区名：标记 ``.central.json`` 的 ws，其次 ``workspace.yaml`` 的 id。

    两样都没有就报错，不猜：以前回退成目录名首段或 ``ws``，包落在别的前缀下，
    用 ``-w <工作区>`` 再也取不到（GUJI-671，vol01–03 的包曾落进 ``products/ws/``）。"""
    from .._cv import central_marker, workspace_root
    m = central_marker() or {}
    if m.get("ws"):
        return str(m["ws"])
    root = workspace_root()
    if root is not None and (root / "workspace.yaml").is_file():
        import yaml
        wid = (yaml.safe_load((root / "workspace.yaml").read_text(encoding="utf-8")) or {}).get("id")
        if wid:
            return str(wid)
    raise SystemExit(f"产物包要知道工作区名：{root or '没设工作区（-w／GUJI_WORKSPACE）'} 下既没有 .central.json 的 ws，"
                     "也没有 workspace.yaml 的 id")


#: 产物包键 12-18 已随中心库工作区改名搬到 products/96mid1ogzk/（旧键已删），不再折回旧名
R2_WS: dict[str, str] = {}


def _prefix(ws: str, book: str) -> str:
    return f"products/{R2_WS.get(ws, ws)}/{book}"


def _call(src, method: str, key: str, bucket: str | None = None, **kw):
    import urllib.parse
    if method not in ("GET", "HEAD"):
        from .. import dryguard
        dryguard.guard(f"包 {method} {key[:60]}")
    return src._call(method, "/v1/packs/" + urllib.parse.quote(key), query={"bucket": bucket or _bucket(src)}, **kw)


def _read_manifest(src, key: str) -> tuple[dict, str | None]:
    """读包清单 → (清单, 回落时为 "main"，否则 None＝本分支的桶)。实验分支在实验桶找不到时回落读 main 桶（只读；main 桶的包只增不改），
    打一行「读自 main 桶」。写仍只写实验桶，回落读到的不回写（GUJI-780，CV0 12-01：实验分支单用 main 包铺底）。"""
    try:
        return json.loads(_call(src, "GET", f"{key}/manifest.json", raw=True)), None
    except Exception as e:
        if "404" not in str(e) or _bucket(src) != "exp":
            raise
        man = json.loads(_call(src, "GET", f"{key}/manifest.json", bucket="main", raw=True))
        print(f"ⓘ 实验桶没有 {key}，读自 main 桶（只读，不回写实验桶）", file=sys.stderr)
        return man, "main"


def _tar_book(root: Path, book: str, steps: list[str] | None) -> tuple[bytes, int, dict[str, int]]:
    base = Path(root) / book
    if not base.is_dir():
        raise FileNotFoundError(f"没有产物目录 {base}")
    # `<步>.bak-*` 是手工备份，不是一步的产物：不进包，免得随铺底带到别的机器（11-26 史記 03）；
    # `_` 开头的册级目录是留档不是步（cv #2669 migrate-name 合并后的 `_seed_admit_pre_merge/`，GM2 12-05），同 snap/pack 口径
    avail = sorted(p.name for p in base.iterdir() if p.is_dir() and not p.name.startswith((".", "_")) and ".bak-" not in p.name)
    use = steps or avail
    missing = [s for s in use if s not in avail]
    if missing:
        raise FileNotFoundError(f"{base} 下没有这些步：{', '.join(missing)}")
    buf = io.BytesIO()
    n, per = 0, {}
    with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=6) as tf:
        for f in sorted(base.glob("*")):                         # 册级文件（_raw_index.json 等）
            if f.is_file() and not f.name.endswith(".tmp") and not f.name.startswith("."):
                tf.add(f, arcname=f"{book}/{f.name}")
                n += 1
        for s in use:
            k = 0
            for f in sorted((base / s).rglob("*")):
                rel = f.relative_to(base / s)
                if not f.is_file() or f.name.endswith(".tmp") or (rel.parts and rel.parts[0] in SKIP_DIRS):
                    continue
                tf.add(f, arcname=f"{book}/{s}/{rel.as_posix()}")
                k += 1
            per[s], n = k, n + k
    return buf.getvalue(), n, per


LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")   # 与 Worker /v1/packs 的路径段规则一致
MAIN_DIR = "main-ptr"
LABEL_MAX_MAIN = 96 - len("20261020T004800Z-") - len(".json")


def version_label(v: dict) -> str:
    """`cv0.4.7-c1-g2[-m2][-k3]`：cv 版本、语料库号、字形库号（、模型号、书级代码号）。没钉的写 `c-`；
    字形库没钉写 `g-` 加人裁指纹前 6 位。"""
    cv = re.sub(r"[^A-Za-z0-9.]", "p", str(v.get("cv") or "unknown"))     # 0.4.7+3 → 0.4.7p3
    c = f"c{v['corpus']}" if v.get("corpus") is not None else "c-"
    if v.get("glyph_pin") is not None:
        g = f"g{v['glyph_pin']}"
    else:
        fp = str(v.get("human_fp") or "")
        h = re.sub(r"[^0-9a-f]", "", fp.split(":")[-1].lower())[:6] if fp.startswith("h1:") else ""
        g = f"g-{h}" if h else "g-"
    out = f"cv{cv}-{c}-{g}"
    # 2026-11-09（cv v0.7.0）四库版本串：钉了模型加 -m<N>；有书级代码加 -k<N>（没钉写 k-<工作副本摘要6位>）。
    # 都没有的册标签与以前逐字相同。
    if v.get("model") is not None:
        out += f"-m{v['model']}"
    if v.get("code") is not None:
        out += f"-k{v['code']}"
    elif v.get("code_digest"):
        out += f"-k-{str(v['code_digest'])[:6]}"
    return out


def check_label(label: str) -> None:
    """包标签只许 ASCII 字母、数字、`_.-`（Worker 拒收中文等，报 bad_path）。先在本地挡下，说清楚。"""
    if not LABEL_RE.match(label or ""):
        raise ValueError(f"包标签 {label!r} 不合法：只能用 ASCII 字母、数字和 _.-，以字母或数字开头，"
                         f"不超过 96 字符（如 v0.4.7-layout-prior）")
    if label == MAIN_DIR:
        raise ValueError(f"标签不能叫 {MAIN_DIR}（main 指针占用）")


MARK = ".pack.json"     # <产物根>/<册>/.pack.json：本机这份产物最后一次存包／取包是哪个标签、当时的摘要


def products_digest(root: Path, book: str) -> str:
    """一册产物的摘要：各步 `_manifest.jsonl` 内容的 sha256。manifest 只追加，跑过任何一页就变；
    取回的包解出来与存包时一字不差，所以存、取之后各记一次，之后对得上就说明没再跑过。"""
    base = Path(root) / book
    h = hashlib.sha256()
    for m in sorted(base.glob("*/_manifest.jsonl")):
        h.update(m.parent.name.encode("utf-8") + b"\0")
        h.update(m.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


def write_mark(root: Path, book: str, label: str, how: str) -> None:
    base = Path(root) / book
    if base.is_dir():
        (base / MARK).write_text(json.dumps({"label": label, "how": how, "digest": products_digest(root, book),
                                             "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
                                            ensure_ascii=False) + "\n", encoding="utf-8")


def _unchanged_since_fetch(root: Path, book: str) -> str | None:
    """本机这册产物自上次取包（铺底）以来一页都没再跑过 → 那个包的标签；否则 None。
    存出来的包就是铺底包原样换名（11-26 全唐文 055 #17657、史記 11/28/31/34：执行方空跑 0 页仍存包），
    记进 manifest 的 `unchanged_from`，标 main 时拦。"""
    try:
        mk = json.loads((Path(root) / book / MARK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if mk.get("how") == "fetch" and mk.get("label") and mk.get("digest") == products_digest(root, book):
        return str(mk["label"])
    return None


def unpacked_note(root: Path, book: str) -> str | None:
    """本机这册产物有没存进产物包的新结果 → 一句提醒；没产物、或与最后存／取的包一致 → None。
    提醒只是提醒（不挡什么）：试跑、半截的结果本来就不该存。"""
    base = Path(root) / book
    if not any(base.glob("*/_manifest.jsonl")):
        return None
    try:
        mk = json.loads((base / MARK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        mk = None
    if mk and mk.get("digest") == products_digest(root, book):
        return None
    tail = f"（上次{'存' if mk.get('how') == 'push' else '取'}的是 {mk.get('label')}，之后又跑过）" if mk else "（从没存过包）"
    return (f"本册产物还没存进产物包{tail}：正式结果跑完记得 "
            f"guji products pack push {book} --change <改动名> [--main]")


def push_products(book: str, root: Path, label: str | None = None, steps: list[str] | None = None,
                  note: str = "", src=None, change: str | None = None, vers: dict | None = None,
                  purity: dict | None = None, page_check: dict | None = None,
                  incomplete: str | None = None, purpose: str | None = None) -> dict:
    """`label` 给了就整个用它；不给就拼 `<版本三段>-<change>`（change 缺省 UTC 时刻），如 `cv0.4.7-c1-g2-layout`。
    `vers`：三样版本（`cli_products.book_versions` 读册配置算好传进来；不传只记 cv）。
    `purity`：存包前的纯净性检查（`ops/pack_purity.check`），原样记进 manifest，标 main 时看。"""
    from .._cv import core_cv_version as CV
    src = src or _client()
    if vers is None:
        ver, commit = CV.describe()
        vers = {"cv": ver, "cv_commit": commit, "corpus": None, "glyph_pin": None, "human_fp": None}
    ver, commit = vers["cv"], vers["cv_commit"]
    label = label or f"{version_label(vers)}-{change or time.strftime('%Y%m%dT%H%M', time.gmtime())}"
    check_label(label)
    ws = _ws_name()
    pre = f"{_prefix(ws, book)}/{label}"
    unchanged = None if steps else _unchanged_since_fetch(root, book)
    data, nfiles, per = _tar_book(root, book, steps)
    parts = []
    for i in range(0, max(1, len(data)), PART_BYTES):
        chunk = data[i:i + PART_BYTES]
        name = f"part-{len(parts):03d}.tgz"
        _call(src, "PUT", f"{pre}/{name}", data=chunk, content_type="application/gzip", tries=3)
        parts.append({"name": name, "bytes": len(chunk), "sha256": hashlib.sha256(chunk).hexdigest()})
    man = {"name": pre, "ws": ws, "book": book, "label": label, "cv_version": ver, "cv_commit": commit,
           "versions": vers,
           "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": note,
           "files": nfiles, "steps": per, "bytes": len(data), "parts": parts,
           "pack_sha256": hashlib.sha256(data).hexdigest()}
    if not steps or any(x in steps for x in ("rare_candidates", "glyph_candidate", "glyph_candidate_late")):
        from ..ops import index_gate        # 罕见字索引版本进包记录，验收可核（CV0 12-25）
        try:
            index_gate.verify_for_pack(book)   # 现建的索引在这里核；不符抛错、不存包
        except index_gate.IndexGateError:
            raise
        except Exception as e:  # noqa: BLE001 —— 算不出来只记，不当不符
            man.setdefault("rare_index_unverified", f"{type(e).__name__}: {e}"[:200])
        man["rare_index"] = index_gate.stamp(book)
    if purity is not None:
        man["purity"] = purity
    if page_check is not None:
        man["page_check"] = page_check
    if incomplete:                      # 没跑完的包（严格停等）：promote 一律拒，--why 也不放过；存包不拦
        man["incomplete"] = incomplete
    if purpose:                         # 试跑／回放包（--no-main 声明、对照单、没跑到定字）：promote 默认拒，换包／land 预检也拦（12-23 字貫 vol01）
        man["purpose"] = "replay"
        man["purpose_why"] = purpose
    _sp = Path(root) / book / "_splice.json"
    if _sp.is_file():                   # 拼接包：记录进 manifest，标 main 时 ops/splice_gate 核（12-25）
        try:
            man["splice"] = json.loads(_sp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            man["splice"] = {"kind": "unreadable"}
    if not steps:                       # 整册产物摘要：标 main 时与现 main 比，一样就是空跑换名（见 promote）
        man["digest"] = products_digest(root, book)
    if not steps or {"align_ref", "char_decide"} <= set(steps):     # 参校覆盖指纹（0.8.206）：运行时读 manifest 按页认登记；读不到对位数据就不写
        try:
            from ..ref_cover import pack_ref_cover
            rc = pack_ref_cover(root, book, steps)
        except Exception as e:  # noqa: BLE001 —— 算不出只记，运行时按没有指纹处理（从严）
            rc = None
            man["ref_cover_error"] = f"{type(e).__name__}: {e}"[:200]
        if rc:
            man["ref_cover"] = rc
    if unchanged:
        man["unchanged_from"] = unchanged
    _call(src, "PUT", f"{pre}/manifest.json", data=json.dumps(man, ensure_ascii=False, indent=1).encode("utf-8"),
          content_type="application/json", tries=3)
    if not steps:                       # 只打了几步的包不算整册存过
        write_mark(root, book, label, "push")
    _after_push(book, label, root, steps)   # 存包的同时把这册的人审率分子分母写进看板（不再靠事后统计脚本）；写不了只提示
    return man


#: 整册存包成功后要调的钩子，每项 ``fn(book, label, root, steps)`` 或 ``"模块:函数"``（调用时才导入）。
#: 缺省只有 ``pack_stats.record``（人审率写看板，自己不抛）。按名字晚绑定：datastore 是底层，不 import 上层的
#: ``pack_stats``（它要 ``online_lists``→``land``，12-07 拆 import 环）；测试或别的调用方可增删这张表。
AFTER_PUSH: list = ["guji_manager.pack_stats:record"]


def _after_push(book: str, label: str, root, steps) -> None:
    import importlib
    from ..ops import pack_pages as PG
    if PG.read_strict_stop(root, book):      # 严格停的包：char_decide 是铺底旧产物，不往看板写人审率（CV0 12-23）
        return
    for h in AFTER_PUSH:
        if isinstance(h, str):
            mod, _, attr = h.partition(":")
            h = getattr(importlib.import_module(mod), attr)
        h(book, label, root, steps)


def list_packs(book: str | None = None, src=None) -> list[dict]:
    src = src or _client()
    ws = _ws_name()
    pre = _prefix(ws, book) + "/" if book else f"products/{R2_WS.get(ws, ws)}/"
    rows = src._call("GET", "/v1/packs", query={"bucket": _bucket(src), "prefix": pre})["packs"]
    out = []
    for r in rows:
        if r["key"].endswith("/manifest.json"):
            try:
                m = json.loads(_call(src, "GET", r["key"], raw=True))
            except Exception:
                m = {}
            out.append({"name": r["key"][:-len("/manifest.json")], "bytes": m.get("bytes"),
                        "created": m.get("created"), "note": m.get("note", ""), "cv_version": m.get("cv_version"),
                        "versions": m.get("versions")})
    out = sorted(out, key=lambda m: m.get("created") or "")
    mains: dict[str, str | None] = {}
    for m in out:
        bk = m["name"].split("/")[2]
        if bk not in mains:
            mains[bk] = main_label(bk, src)
        m["main"] = m["name"].split("/")[-1] == mains[bk]
    return out


def _latest(book: str, src) -> str:
    rows = list_packs(book, src=src)
    if not rows:
        raise FileNotFoundError(f"R2 里没有 {book} 的产物包（guji products pack list 看看）")
    return rows[-1]["name"]


def main_pointer(book: str, src=None, ws: str | None = None) -> tuple[str, str] | None:
    """这册最新一条 main 指针 → (UTC 时刻, 标签)；没标过 → None。指针只增不改，按时刻取最新一条。
    `ws` 不给就按当前工作区认。"""
    src = src or _client()
    pre = f"{_prefix(ws or _ws_name(), book)}/{MAIN_DIR}/"
    keys = sorted(r["key"] for r in src._call("GET", "/v1/packs", query={"bucket": _bucket(src), "prefix": pre})["packs"]
                  if r["key"].endswith(".json"))
    if not keys:
        return None
    at, label = keys[-1][len(pre):-len(".json")].split("-", 1)
    return at, label


def main_record(book: str, src=None, ws: str | None = None) -> dict | None:
    """最新一条 main 指针的内容（JSON）；没标过／读不出 → None。运行时核摘要用（多一次 GET，约 0.2 秒）。"""
    src = src or _client()
    pre = f"{_prefix(ws or _ws_name(), book)}/{MAIN_DIR}/"
    keys = sorted(r["key"] for r in src._call("GET", "/v1/packs", query={"bucket": _bucket(src), "prefix": pre})["packs"]
                  if r["key"].endswith(".json"))
    if not keys:
        return None
    try:
        return json.loads(_call(src, "GET", keys[-1], raw=True))
    except (ValueError, OSError):
        return None


def main_label(book: str, src=None, ws: str | None = None) -> str | None:
    """这册 main 指针指着的标签；没标过 → None。"""
    ptr = main_pointer(book, src, ws=ws)
    return ptr[1] if ptr else None


def nonformal_reason(book: str, src=None, ws: str | None = None) -> str | None:
    """这册现行 main 包是试跑／回放包（manifest.purpose=replay，存包时声明；标 main 时用 --allow-replay 放过的也算）→ 原因；
    不是、没有 main、没有标记的旧包、查不到 → None（旧包照旧放行，查不到也不挡）。换包和 land 的预检用它。"""
    try:
        label = main_label(book, src, ws=ws)
        man = pack_manifest(book, label, ws=ws) if label else None
    except Exception:  # noqa: BLE001
        return None
    why = None
    if man and man.get("purpose") == "replay":
        why = f"{label}：{man.get('purpose_why') or '试跑／回放包'}"
    elif man:
        side = _side_purpose(book, label, src, ws)
        if side:
            why = f"{label}：{side.get('purpose_why') or '试跑／回放包'}"
    if why and _side_accepted(book, label, src, ws):      # 验收转正（pack formalize）：留了验收记录，不再当试跑包
        return None
    return why


def mark_replay(book: str, label: str, why: str, src=None, ws: str | None = None) -> dict:
    """给已存的包补「试跑／回放包」标记。包是只增不改的（manifest 重写会 409），所以标记写成旁边的 `purpose.json`（新键），
    `nonformal_reason` 读 manifest.purpose 或这个旁文件。不动包本身、不动 main 指针；写后读回核对。"""
    src = src or _client()
    pre = f"{_prefix(ws or _ws_name(), book)}/{label}"
    json.loads(_call(src, "GET", f"{pre}/manifest.json", raw=True))          # 包得存在
    rec = {"purpose": "replay", "purpose_why": why, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    _call(src, "PUT", f"{pre}/purpose.json", data=json.dumps(rec, ensure_ascii=False, indent=1).encode("utf-8"),
          content_type="application/json", tries=3)
    back = json.loads(_call(src, "GET", f"{pre}/purpose.json", raw=True))
    if back.get("purpose") != "replay":
        raise RuntimeError(f"读回没看到标记：{pre}/purpose.json")
    return back


def mark_accepted(book: str, label: str, accepted_by: str, record: str, src=None, ws: str | None = None) -> dict:
    """试跑／回放包验收后转正（GM2 12-25，SGW）：包只增不改，转正记成旁边的 `accepted.json`（谁验收、验收记录在哪）。
    有它，`nonformal_reason`（换包／land 预检）不再报这个包是试跑包，`promote` 也不再要 --allow-replay；包本身、main 指针不动。
    验收人和验收记录都必填（记录写路径／卡号／一句话结论，不许空）；写后读回核对。"""
    if not (accepted_by or "").strip() or not (record or "").strip():
        raise ValueError("转正要写清验收人（--accepted-by）和验收记录（--record：路径／卡号／验收结论）")
    src = src or _client()
    pre = f"{_prefix(ws or _ws_name(), book)}/{label}"
    json.loads(_call(src, "GET", f"{pre}/manifest.json", raw=True))          # 包得存在
    rec = {"accepted": True, "accepted_by": accepted_by.strip(), "record": record.strip(), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    _call(src, "PUT", f"{pre}/accepted.json", data=json.dumps(rec, ensure_ascii=False, indent=1).encode("utf-8"),
          content_type="application/json", tries=3)
    back = json.loads(_call(src, "GET", f"{pre}/accepted.json", raw=True))
    if not back.get("accepted"):
        raise RuntimeError(f"读回没看到验收记录：{pre}/accepted.json")
    return back


def _side_accepted(book: str, label: str, src, ws: str | None) -> dict | None:
    try:
        d = json.loads(_call(src or _client(), "GET", f"{_prefix(ws or _ws_name(), book)}/{label}/accepted.json", raw=True))
        return d if d.get("accepted") and (d.get("accepted_by") or "").strip() and (d.get("record") or "").strip() else None
    except Exception:  # noqa: BLE001 —— 没有旁文件（404）或读不到：没验收，仍按试跑包
        return None


def _side_purpose(book: str, label: str, src, ws: str | None) -> dict | None:
    try:
        d = json.loads(_call(src or _client(), "GET", f"{_prefix(ws or _ws_name(), book)}/{label}/purpose.json", raw=True))
        return d if d.get("purpose") == "replay" else None
    except Exception:  # noqa: BLE001 —— 没有旁文件（404）或读不到：当没标记
        return None


def pack_labels(book: str, src=None, ws: str | None = None) -> list[str]:
    """这册存过的包标签（有 manifest 的），按名字排序。只列键，不取各包 manifest（要详情逐个 `pack_manifest`）。"""
    src = src or _client()
    pre = f"{_prefix(ws or _ws_name(), book)}/"
    rows = src._call("GET", "/v1/packs", query={"bucket": _bucket(src), "prefix": pre})["packs"]
    tail = "/manifest.json"
    out = {r["key"][len(pre):-len(tail)] for r in rows if r["key"].startswith(pre) and r["key"].endswith(tail)}
    return sorted(x for x in out if LABEL_RE.match(x))


def pack_manifest(book: str, label: str, src=None, ws: str | None = None) -> dict:
    """一个包的 manifest。"""
    src = src or _client()
    return json.loads(_call(src, "GET", f"{_prefix(ws or _ws_name(), book)}/{label}/manifest.json", raw=True))


def _same_as_main(book: str, label: str, man: dict, src) -> str | None:
    """候选包与现 main 包的整册产物摘要（manifest 的 `digest`，存包时记）相同 → 现 main 的标签；否则 None。
    补 `unchanged_from` 的缺口：那条只认本机取包记号，换机器、记号丢了就认不出（史記 11/28/31/34 的空跑包就是这样标上 main 的）。
    任一边没记摘要（旧 manager 存的包、只打了几步的包）→ 不判，收轮检查（`round-check`）另有逐份比对。"""
    d = man.get("digest")
    if not d:
        return None
    cur = main_label(book, src)
    if not cur or cur == label:
        return None
    try:
        m2 = json.loads(_call(src, "GET", f"{_prefix(_ws_name(), book)}/{cur}/manifest.json", raw=True))
    except Exception:  # noqa: BLE001 —— 现 main 的 manifest 取不到就不判，不挡标 main
        return None
    return cur if m2.get("digest") == d else None


def _default_retired_check():
    """作废号闸的缺省检查函数；动态 import，免得 datastore → ops → uid.booktext 拉出环（test_import_cycles）。"""
    import importlib
    RG = importlib.import_module("guji_manager.ops.retired_u_gate")

    def check(b):
        ws = _ws_name()
        r = RG.classify(b, ws)
        if r["hint"]:
            import sys as _sy
            print(f"ⓘ {b}：账现行号里有 {len(r['hint'])} 个在 book-text 里是「格已删」的作废号（正常，不拦）", file=_sy.stderr)
        return RG.problems_of(b, r)
    return check


def promote(book: str, label: str, note: str = "", src=None, why: str | None = None,
            allow_mixed: bool = False, allow_pages: str | None = None, allow_why: str | None = None,
            allow_replay: str | None = None, allow_retired_u: str | None = None, retired_check=None) -> str:
    """把已存的 `<册>/<标签>` 标成 main（追加一条指针，不动包本身）。

    注意：本函数只写 R2 `main/` 指针，**不**自动触发 `guji.post_promote` 钩子（如同步看板
    `progress_volume.extra['a31.main']` / `cv.pack` / `cv_version`）；直接从 Python 调用时，
    如需同步看板，请改走 CLI `guji products pack promote` 或在之后显式调用 `online_lists.on_promote`。

    main 是正式结果，只收正式版 cv 出的包（2026-10-23 起）：正式库里包的 `cv_version` 不是三段数字
    （dev／rc／任意提交跑的 `0.5.10.dev3+g…`、`dev+g…`、带 dirty、没记版本）就拒，
    确要标给 `why`（记进指针）。实验桶里的包不查。

    存包时记了纯净性（`purity`，`ops/pack_purity`）且不纯（混版本、图源对不上）的，先照标、在指针里记一笔
    `impure`（2026-10-30 起，A32 精校前移 A2）。
    **12-17 起：代码混版本（`purity.code_mixed` 非空）的包拦**（CV0 经 GUJI-792 提、GM2 定，文渊阁批 D 按页定点重放，
    包里旧版页与新版页并存，不能落库）；确要标给 `why`。
    图源对不上、没查成仍只记不拦。以下是 10-30 当时没拦的理由：实测册 007 近期的 main 候选包（A24 全册重放）
    切分步、5-b 都是旧代码跑的，严格口径下全部「不纯」，拦就等于改了现行重跑做法，要用户先定（见 ops/pack_purity）。"""
    from .._cv import is_formal
    src = src or _client()
    check_label(label)
    if len(label) > LABEL_MAX_MAIN:
        raise ValueError(f"标签 {label!r} 太长，标 main 时不能超过 {LABEL_MAX_MAIN} 字符")
    pre = _prefix(_ws_name(), book)
    man = json.loads(_call(src, "GET", f"{pre}/{label}/manifest.json", raw=True))   # 包得先存在
    ver = man.get("cv_version")
    if _bucket(src) == "main" and not is_formal(ver) and not (why or "").strip():
        raise ValueError(f"包 {label} 是 cv {ver or '未知版本'} 出的，不是正式版，不能标 main："
                         f"发正式 tag 后在它上面重跑再存；确要标加 --why \"<理由>\"")
    if man.get("unchanged_from") and not (why or "").strip():
        raise ValueError(f"包 {label} 与铺底包 {man['unchanged_from']} 的产物一字不差（取包后本册一页都没重跑，"
                         f"多半是执行方空跑 0 页），不能标 main：重跑后再存；确要标加 --why \"<理由>\"")
    same_as = _same_as_main(book, label, man, src) if not (why or "").strip() else None
    if same_as:
        raise ValueError(f"包 {label} 的产物摘要与现 main {same_as} 一字不差（存包前本册一页都没重跑，"
                         f"多半是执行方空跑 0 页、旧包换了名），不能标 main：重跑后再存；确要标加 --why \"<理由>\"")
    if man.get("incomplete"):           # 12-23 CV0：严格停的上游包（char_decide 是铺底旧产物，步骤看着不缺、code_mixed 也不报）
        raise ValueError(f"包 {label} 是没跑完的包（incomplete：{man['incomplete']}），不能标 main，--why 也不放行：补好后以它为 base 重交，用新包标 main")
    if man.get("purpose") != "replay":
        side = _side_purpose(book, label, src, None)
        if side:
            man = {**man, "purpose": "replay", "purpose_why": side.get("purpose_why")}
    if man.get("purpose") == "replay" and not (allow_replay or "").strip() and not _side_accepted(book, label, src, None):
        raise ValueError(f"包 {label} 是试跑／回放包（{man.get('purpose_why') or '存包时声明不标 main'}），不是正式结果，不能标 main："
                         f"正式结果要另跑一版再存；验收过的先 guji products pack formalize 转正，或确要标加 --allow-replay \"<理由>\"")
    pur = man.get("purity")
    mixed = (pur or {}).get("code_mixed") or {}
    if man.get("splice") is not None and _bucket(src) == "main":
        probs = _splice_problems(book, label, man, src)       # 拼接包：只认 splice 出的、过四条检查的；--why 也不放行
        if probs:
            raise ValueError(f"包 {label} 是拼接包，不能标 main：" + "；".join(probs))
        mixed = {}                       # 页单内外各自同版 cv（都是 tag），不算代码混版本
    if mixed and not allow_mixed and not (why or "").strip() and _bucket(src) == "main":
        bits = "、".join(f"{s} {n} 页" for s, n in list(mixed.items())[:6])
        raise ValueError(f"包 {label} 存包时记了代码混版本（{bits} 的产物不是存包那版 cv 跑的），不能标 main："
                         f"整册（或这些页从头）用同一版 cv 重跑后再存；确要标加 --why \"<理由>\"")
    from ..ops import pack_pages as PG        # 存包时记的失败页／0 字页：和 push 同一个检查函数再核一遍（没记的旧包不查）
    bad = PG.blocks(man.get("page_check"), PG.parse_allow(allow_pages), allow_why)
    if bad:
        raise ValueError(f"包 {label} 存包时查出：{'；'.join(bad)}，不能标 main：重跑这些页后再存；确要放行加 "
                         f"--allow-pages <页> --allow-why \"<理由>\"")
    if man.get("page_check") is not None:      # 存包之后才写的人裁：拿存包快照对当下决定表再核（ops/stale_human.live）；没查成明说，不当通过
        from ..ops import stale_human as SH
        _snap = man["page_check"].get("snapshot")
        lv = SH.live(man.get("page_check"), SH.central_rows(_ws_name(), book) if _snap is not None else None, pages=None)
        okp = PG.parse_allow(allow_pages) if (allow_why or "").strip() else set()
        if lv["status"] == "stale" and set(lv["pages"]) - okp:
            raise ValueError(f"包 {label} 存包后又有用户人裁没体现：{lv['msg']}，不能标 main；确要放行加 --allow-pages <页> --allow-why \"<理由>\"")
        if lv["status"] == "unchecked":
            import sys as _sys
            print(f"⚠ 包 {label} 人裁新旧没查（{lv['msg']}）", file=_sys.stderr)
    if _bucket(src) == "main":     # 作废号闸（GM2 12-28）：身份账现行号落在 book-text 的 u_retired 里不许标 main
        _rp = (retired_check or _default_retired_check())(book)     # 缺省也查（12-28：freeze_register 等没注入的口子不再绕过）
        if _rp and not (allow_retired_u or "").strip():
            raise ValueError("；".join(_rp) + "。作废号不许再用：这些格要发新号（旧文本不动），不能标 main；确要标加 --allow-retired-u \"<理由>\"")
        if _rp:
            import sys as _sy
            print(f"⚠ 按理由放行作废号闸：{allow_retired_u}（{'；'.join(_rp)}）", file=_sy.stderr)
    ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    from .. import __version__ as mgr_ver
    rec = {"book": book, "label": label, "at": ts, "note": note, "manager_version": mgr_ver}   # 自检凭它认出旧 manager 标的
    import os as _os
    if _bucket(src) == "main" and _rp:            # 按理由放行的作废号：理由与清单写进指针，事后查得到
        rec["retired_u_waived"] = {"why": (allow_retired_u or "").strip(), "problems": list(_rp)[:20]}
    rec["by"] = (_os.environ.get("GUJI_ACTOR") or "").strip() or None             # 谁标的（12-28：宋书 25 开发版 cv 标 main 查不出操作人）
    if not is_formal(ver):
        rec.update(cv_version=ver, cv_override=(why or "").strip() or None)
        import sys as _s
        print(f"⚠ 非正式版 cv（{ver or '未知'}）的包 {label} 标 main，理由「{(why or '').strip()}」，操作人 {rec['by'] or '未设 GUJI_ACTOR'}，已记进指针", file=_s.stderr)
    if pur and pur.get("pure") is False:
        rec.update(impure=describe_purity(pur), impure_why=(why or "").strip() or None)
    if man.get("unchanged_from"):
        rec.update(unchanged_from=man["unchanged_from"], unchanged_why=(why or "").strip())
    if (man.get("ref_cover") or {}).get("digests"):     # 0.8.206：三份摘要进 main 指针，运行时对 manifest（CV0 12-28 定，旧指针不补）
        rec.update(digests=man["ref_cover"]["digests"], digests_v=man["ref_cover"]["v"])
    _call(src, "PUT", f"{pre}/{MAIN_DIR}/{ts}-{label}.json", data=json.dumps(rec, ensure_ascii=False).encode("utf-8"),
          content_type="application/json", tries=3)
    return f"{pre}/{label}"


def _splice_problems(book: str, label: str, man: dict, src) -> list[str]:
    """拼接包标 main 的检查（ops/splice_gate）：现场取本包和现 ★main 重算，不只信记录。查不成的项当不通过。"""
    import tempfile
    from ..ops import splice_gate as SG
    rec = man.get("splice")
    ml = main_label(book, src)
    pack_dir = main_dir = None
    human = cur = None
    with tempfile.TemporaryDirectory(prefix="splice_gate_") as td:
        try:
            if ml:
                fetch_products(book, Path(td) / "main", label=ml, force=True, src=src)
                main_dir = Path(td) / "main" / book
            fetch_products(book, Path(td) / "pack", label=label, force=True, src=src)
            pack_dir = Path(td) / "pack" / book
        except Exception:  # noqa: BLE001
            pass
        why = ""
        try:
            human, cur = _splice_human(book, (rec or {}).get("pages") or [])
        except (Exception, SystemExit) as e:  # noqa: BLE001 —— 读不到一律不当通过，原因照实带出
            human = cur = None
            why = f"读账／人裁失败：{type(e).__name__}: {str(e)[:300]}"
        return SG.check(rec, ml, pack_dir, main_dir, human, cur) + ([why] if why else [])


def _git_ledger_dir(ws: str, book: str) -> Path | None:
    """书仓为真源（git 模式）的书：账在书仓 feedback/uid，不在中心库。返回账目录；不是 git 模式返回 None。
    要读到必须 GUJI_WORKSPACE 指着这本书的书仓，且这一册的账与远端分支一致（只看本机会拿没推、过期的账放行）。"""
    import subprocess
    from .archived import git_books
    from .gitmode import local_repo, remote_ref
    repo = local_repo(ws)
    if repo is None:
        if ws in git_books():
            raise RuntimeError(f"{ws} 是书仓为真源（git 模式）：账在书仓 feedback/uid，把 GUJI_WORKSPACE 指到它的书仓检出再跑")
        return None
    rel = f"feedback/uid/{book}.jsonl"
    if not (repo / rel).is_file():
        raise RuntimeError(f"书仓里没有 {rel}：账没读到")
    ref = remote_ref(repo)
    if ref is None:
        raise RuntimeError("书仓没有远端分支，没法核本机账是不是最新的")
    r = subprocess.run(["git", "-C", str(repo), "show", f"{ref}:{rel}"], capture_output=True)
    if r.returncode != 0 or r.stdout != (repo / rel).read_bytes():
        raise RuntimeError(f"书仓本机 {rel} 与远端 {ref} 不一致：先 pull／push 对齐再标 main")
    return repo / "feedback" / "uid"


def _splice_human(book: str, pages: list[int]) -> tuple[set[int], set[int]]:
    """页单页上有人裁（level=human）的 u 集合，和账里现行的 u 集合。读不到抛异常（调用方记不通过）。
    账：git 模式的书读书仓，其余从中心库拉；人裁两种书都在中心库 text_decision（读到 0 条是正常结果）。"""
    import tempfile
    from ..decisions_client import DecisionsClient
    import importlib
    UBD = importlib.import_module("guji_manager.ops.uid_book_diff")      # 晚绑定：直接 import 会把 packs 拉进 uid.booktext／online_lists 的老环
    from ..uid.ledger import Ledger
    ws = _ws_name()
    with tempfile.TemporaryDirectory(prefix="splice_led_") as td:
        led_dir = _git_ledger_dir(ws, book)
        if led_dir is None:
            led_dir = Path(UBD.pull_ledger(ws, book, Path(td))) / "feedback" / "uid"
        led = Ledger.load(book, led_dir)
        cur_map = led.current()
        if not cur_map:
            raise RuntimeError(f"{ws} {book} 的账是空的：当作没读到")
        cur = {int(u) for u in cur_map.values()}
        ps = {int(p) for p in pages}
        page_of: dict[int, int] = {}
        for ln in led.lines:
            for u in (ln.get("map") or {}).values():
                page_of[int(u)] = int(ln.get("page"))
        dc = DecisionsClient()
        human: set[int] = set()
        cur_seq = 0
        while True:
            rows, cur_seq, more = dc.rows_page(ws, since_seq=cur_seq, level="human", book=str(book))
            for r in rows:
                u = r.get("u")
                if u is not None and page_of.get(int(u)) in ps:
                    human.add(int(u))
            if not more:
                break
    return human, cur


def fetch_products(book: str, dest_root: Path, label: str | None = None, force: bool = False, src=None,
                   steps: list[str] | None = None) -> dict:
    """取回并解到 `<dest_root>/<册>/`。目标已有该册产物时，除非 `force`，拒绝（不覆盖本机正在用的产物）。
    `steps`：只解这几步（包是整册一个 tar.gz，仍整包下载，只省解包和落盘；ZM 11-21 rulings-hits 只要 seed_admit／align_ref）。"""
    src = src or _client()
    if not label:
        label = main_label(book, src)
    name = f"{_prefix(_ws_name(), book)}/{label}" if label else _latest(book, src)
    man, bucket = _read_manifest(src, name)
    dest = Path(dest_root) / book
    if dest.exists() and any(dest.iterdir()) and not force:
        raise FileExistsError(f"{dest} 已有产物；要覆盖加 --force，或用 --to 解到别处（如对比用的空目录）")
    buf = io.BytesIO()
    # 段并发预取（11-21 ZM collect：每册取包逐段串行，单连接约 11 MB/s，是收单的大头）
    for p, chunk in zip(man["parts"], (_parts_in_order(src, name, man["parts"], bucket) if bucket else _parts_in_order(src, name, man["parts"]))):
        if hashlib.sha256(chunk).hexdigest() != p["sha256"]:
            raise ValueError(f"{name}/{p['name']} sha256 对不上，包坏了，不解")
        buf.write(chunk)
    buf.seek(0)
    if dest.exists():                       # 全部段核过 sha 才动本机产物
        shutil.rmtree(dest)
    Path(dest_root).mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=buf, mode="r:gz") as tf:
        for m in tf.getmembers():
            if not m.isfile() or m.name.startswith("/") or ".." in Path(m.name).parts or not m.name.startswith(f"{book}/"):
                raise ValueError(f"包里有不合规的路径：{m.name}")
        mem = None
        if steps:
            from ..products_io import DECIDE_STEPS, is_decide_step
            want = set(steps)
            if any(is_decide_step(s) for s in want):   # 旧包目录永远是 seed_admit/，新包是 char_decide/（cv P3）
                want |= set(DECIDE_STEPS)
            mem = [m for m in tf.getmembers() if len(Path(m.name).parts) == 2 or Path(m.name).parts[1] in want]
        if hasattr(tarfile, "data_filter"):
            tf.extractall(dest_root, members=mem, filter="data")
        else:
            tf.extractall(dest_root, members=mem)
    write_mark(dest_root, book, name.rsplit("/", 1)[-1], "fetch")
    return {"name": name, "dest": str(dest), "files": man["files"], "cv_version": man.get("cv_version")}


# ---- 生僻字 embedding 索引（Step5-b 冷建：29k 字，云上 4 核 40 分钟以上）----
# 键按内容算（checkpoint + 字体集 + 字表，`cnn_candidates.emb_index_key`），各机器同一份输入得到同一个文件名，
# 所以按文件名存取就行：`rare-index/<checkpoint 目录>/emb_<key>.npz/{part-000, manifest.json}`。

def _models_root() -> Path:
    return _cv.cv_repo() / "models"


def push_file(key: str, path: Path, src=None, gzip_level: int | None = None) -> dict:
    """把一个文件按 64 MB 分段存到 `key/part-NNN`，再写 `key/manifest.json`。

    边读边传（2026-10-20）：字体域预建件一套约 1.5 GB，整份读进内存会把小机器挤爆。
    `gzip_level` 给了就边读边压（manifest 记 `encoding: gzip`，`sha256`／`bytes` 是**解压后**原文件的）。"""
    import zlib
    src = src or _client()
    whole = hashlib.sha256()
    total = 0
    parts: list[dict] = []
    z = zlib.compressobj(gzip_level, zlib.DEFLATED, 31) if gzip_level is not None else None
    buf = bytearray()

    def send(chunk: bytes) -> None:
        name = f"part-{len(parts):03d}"
        _call(src, "PUT", f"{key}/{name}", data=bytes(chunk), tries=3)
        parts.append({"name": name, "bytes": len(chunk), "sha256": hashlib.sha256(chunk).hexdigest()})

    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(PART_BYTES), b""):
            whole.update(blk)
            total += len(blk)
            buf += z.compress(blk) if z is not None else blk
            while len(buf) >= PART_BYTES:
                send(buf[:PART_BYTES])
                del buf[:PART_BYTES]
    if z is not None:
        buf += z.flush()
    while len(buf) > PART_BYTES:
        send(buf[:PART_BYTES])
        del buf[:PART_BYTES]
    if buf or not parts:
        send(buf)
    man = {"name": key, "bytes": total, "sha256": whole.hexdigest(), "parts": parts,
           "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if z is not None:
        man["encoding"] = "gzip"
    _call(src, "PUT", f"{key}/manifest.json", data=json.dumps(man).encode("utf-8"),
          content_type="application/json", tries=3)
    return man


#: 取大文件时同时在路上的段数（每段 ≤ 64 MB，内存里最多这么多段）。云端实测（2026-10-20，读令牌）：
#: 单路约 11 MB/s，4 路合计 21 MB/s，8 路 44 MB/s——瓶颈在单连接，不在出口带宽
FETCH_THREADS = 8


def _parts_in_order(src, key: str, parts: list[dict], bucket: str | None = None):
    """按顺序逐段产出内容，后面几段并发预取（一段 64 MB 串行取，字体域 1.8 GB 要好几分钟）。"""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=FETCH_THREADS) as ex:
        futs = []
        for i, p in enumerate(parts):
            futs.append(ex.submit(_call, src, "GET", f"{key}/{p['name']}", bucket=bucket, raw=True))
            if i + 1 >= FETCH_THREADS:
                yield futs.pop(0).result()
        for f in futs:
            yield f.result()


def fetch_file(key: str, dest: Path, src=None) -> int:
    """取回 `push_file` 存的文件：逐段核 sha256、边取边写（manifest 记了 gzip 就边取边解），
    整份 sha256 对上才换到 `dest`。返回原文件字节数。"""
    import zlib
    src = src or _client()
    man, bucket = _read_manifest(src, key)
    z = zlib.decompressobj(31) if man.get("encoding") == "gzip" else None
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    whole = hashlib.sha256()
    n = 0
    try:
        with open(tmp, "wb") as out:
            for p, chunk in zip(man["parts"], (_parts_in_order(src, key, man["parts"], bucket) if bucket else _parts_in_order(src, key, man["parts"]))):
                if "sha256" in p and hashlib.sha256(chunk).hexdigest() != p["sha256"]:
                    raise ValueError(f"{key}/{p['name']} sha256 对不上，不落盘")
                blk = z.decompress(chunk) if z is not None else chunk
                whole.update(blk)
                n += len(blk)
                out.write(blk)
            if z is not None:
                tail = z.flush()
                whole.update(tail)
                n += len(tail)
                out.write(tail)
        if whole.hexdigest() != man["sha256"]:
            raise ValueError(f"{key} sha256 对不上，不落盘")
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    return n


def push_rare_indexes(src=None) -> list[str]:
    """本机 models/*/emb_*.npz 里 R2 还没有的，存上去。"""
    src = src or _client()
    have = {r["key"].rsplit("/", 1)[0] for r in
            src._call("GET", "/v1/packs", query={"bucket": _bucket(src), "prefix": "rare-index/"})["packs"]
            if r["key"].endswith("/manifest.json")}
    done = []
    for f in sorted(_models_root().glob("*/emb_*.npz")):
        key = f"rare-index/{f.parent.name}/{f.name}"
        if key not in have:
            push_file(key, f, src=src)
            done.append(key)
    return done


def fetch_rare_indexes(src=None) -> list[str]:
    """R2 里有、本机 checkpoint 目录在、文件还没有的索引，取下来。"""
    src = src or _client()
    got = []
    rows = src._call("GET", "/v1/packs", query={"bucket": _bucket(src), "prefix": "rare-index/"})["packs"]
    for r in rows:
        if not r["key"].endswith("/manifest.json"):
            continue
        key = r["key"].rsplit("/", 1)[0]
        _, ckpt, fname = key.split("/", 2)
        dest = _models_root() / ckpt / fname
        if (_models_root() / ckpt).is_dir() and not dest.exists():
            fetch_file(key, dest, src=src)
            got.append(str(dest))
    return got


# ---- 派生缓存：训好的语言模型（2026-10-20）----
# 本机缓存 `cache_root()/general_lm/<kind>-<键>.json` 的键已经按「语料内容 sha256 + 训练参数 + lm.py
# 代码指纹」算（`clustering.seeding._cached_lm`），各机器同一份输入得到同一个文件名，所以按文件名存取：
# `derived/lm/<文件名>/{part-000, manifest.json}`。取：本机没命中时自动取（要 `GUJI_DATA_TOKEN`，读令牌就够）；
# 存：手动 `guji products pack push-index`（要正式令牌），用户 10-20 定不自动推。
# 同一套按文件名存取的还有字体域预建件 `derived/fontdb/<edition>-<键>.sqlite`（gzip，一套 0.7–1.2 GB 压后），
# 取在 `glyph-db import-font`，存是 `glyph-db font-pack-push`（`clustering/font_pack.py`）。

def _lm_dir() -> Path:
    from .._cv import cache_root
    return cache_root() / "general_lm"


def fetch_derived(kind_dir: str, name: str, dest: Path) -> bool:
    """R2 里有 `derived/<kind_dir>/<name>` 就取下来（核 sha256、原子落盘）返回 True；没设令牌、
    没有这份、网络出错都返回 False（调用方接着现算，不因取不到而失败）。`GUJI_DERIVED_FETCH=0` 关掉。"""
    import os
    if not os.environ.get("GUJI_DATA_TOKEN") or os.environ.get("GUJI_DERIVED_FETCH") == "0":
        return False
    try:
        fetch_file(f"derived/{kind_dir}/{name}", Path(dest))
        return True
    except Exception:  # noqa: BLE001 —— 取不到就现算
        return False


def push_derived(src=None) -> list[str]:
    """本机训好的语言模型（`cache_root()/general_lm/*.json`）里 R2 还没有的，存上去。"""
    src = src or _client()
    have = {r["key"].rsplit("/", 1)[0] for r in
            src._call("GET", "/v1/packs", query={"bucket": _bucket(src), "prefix": "derived/lm/"})["packs"]
            if r["key"].endswith("/manifest.json")}
    done = []
    for f in sorted(_lm_dir().glob("*.json")):
        if ".tmp" in f.name or not (f.name.startswith("book-") or f.name.startswith("general-")):
            continue
        key = f"derived/lm/{f.name}"
        if key not in have:
            push_file(key, f, src=src)
            done.append(key)
    return done


# ---- HuggingFace 模型权重镜像（2026-11-03）----
# 新执行机拉不到 huggingface.co（网络），文意 L2 的 SIKU-BERT/sikuroberta 加载失败 → 全部弃权。
# 把 HF 缓存里该模型的目录（models--<组织>--<名>，含钉住 revision 的快照）打成一个 tgz，存 R2：
# `derived/hf/<组织>--<名>/<revision>.tgz/{part-000…, manifest.json}`。取回解到 HF 缓存里，
# `from_pretrained(name, revision=…)` 就直接命中，不再联网。

CTX_ENCODER = ("SIKU-BERT/sikuroberta", "bb25260d5c321924fe4fb353c09191c0aaf5c5c6")


def hf_model_key(name: str, revision: str) -> str:
    return f"derived/hf/{name.replace('/', '--')}/{revision}.v2.tgz"


def _hf_hub_cache() -> Path:
    import os
    try:
        from huggingface_hub import constants
        return Path(constants.HF_HUB_CACHE)
    except ImportError:
        home = os.environ.get("HF_HOME") or str(Path.home() / ".cache" / "huggingface")
        return Path(os.environ.get("HF_HUB_CACHE") or Path(home) / "hub")


def hf_model_cached(name: str, revision: str) -> bool:
    """HF 缓存里钉住 revision 的快照目录在、且有权重文件。"""
    snap = _hf_hub_cache() / ("models--" + name.replace("/", "--")) / "snapshots" / revision
    return snap.is_dir() and (any(snap.glob("*.safetensors")) or any(snap.glob("*.bin")))


def push_hf_model(name: str = CTX_ENCODER[0], revision: str = CTX_ENCODER[1], src=None, force: bool = False) -> str | None:
    """把本机 HF 缓存里的该模型存进 R2（要正式令牌）。R2 已有就跳过（返回 None）。本机缓存没有就先 snapshot_download。"""
    import tempfile
    src = src or _client()
    key = hf_model_key(name, revision)
    have = {r["key"] for r in src._call("GET", "/v1/packs", query={"bucket": _bucket(src), "prefix": key + "/"})["packs"]}
    if f"{key}/manifest.json" in have and not force:
        return None
    if not hf_model_cached(name, revision):
        from huggingface_hub import snapshot_download
        snapshot_download(name, revision=revision)
    mname = "models--" + name.replace("/", "--")
    snap = _hf_hub_cache() / mname / "snapshots" / revision
    with tempfile.TemporaryDirectory() as td:
        tgz = Path(td) / "m.tgz"
        # 只打钉住 revision 的快照，并把软链解成真文件（新版 HF 缓存的 blobs 可能再软链到缓存外的 xet 目录，直接打会丢权重）
        with tarfile.open(tgz, "w:gz", dereference=True) as tf:
            tf.add(snap, arcname=f"{mname}/snapshots/{revision}")
        push_file(key, tgz, src=src)
    return key


def fetch_hf_model(name: str = CTX_ENCODER[0], revision: str = CTX_ENCODER[1], src=None) -> bool:
    """HF 缓存里没有该模型就从 R2 取（核 sha256、解到 HF 缓存）。已有直接 True；没令牌／R2 没有／网络错返回 False。"""
    import os
    import tempfile
    if hf_model_cached(name, revision):
        return True
    if not (os.environ.get("GUJI_DATA_TOKEN") or src):
        return False
    key = hf_model_key(name, revision)
    cache = _hf_hub_cache()
    try:
        with tempfile.TemporaryDirectory() as td:
            tgz = Path(td) / "m.tgz"
            fetch_file(key, tgz, src=src)
            cache.mkdir(parents=True, exist_ok=True)
            with tarfile.open(tgz, "r:gz") as tf:
                tf.extractall(cache, filter="data")
    except Exception:  # noqa: BLE001 —— 取不到由调用方退回 huggingface.co
        return False
    return hf_model_cached(name, revision)


def describe_purity(purity: dict | None) -> str:
    """一句中文：给 promote 的拒绝理由、存包时的打印用。"""
    if not purity:
        return "没有纯净性记录（老包或存包时没查）"
    if purity.get("error"):
        return f"纯净性没查成：{purity['error']}"
    bits = []
    if purity.get("code_mixed"):
        bits.append("代码对不上（混版本）：" + "、".join(f"{s} {n} 页" for s, n in purity["code_mixed"].items()))
    ma = purity.get("mixed_allowed")
    if ma:
        vs = sorted({v for v in (ma.get("versions") or {}).values()})
        bits.append(f"页单放行的混版本页 {len(ma.get('pages') or [])} 页（页单 {ma.get('file')} sha256 {str(ma.get('sha256'))[:12]}…"
                    + (f"，版本 {'、'.join(vs)}" if vs else "") + "；只限单内页）")
    s = purity.get("source") or {}
    st = s.get("status")
    if st == "mismatch":
        bits.append(f"图源对不上：产物页表 r{s.get('products_rev')}，册 yaml source_rev {s.get('yaml_rev')}"
                    + (f"，原图 sha 不符 {len(s['bad_pages'])} 页（{s['bad_pages'][:5]}…）" if s.get("bad_pages") else ""))
    elif st == "unknown":
        bits.append("产物没记出自哪一版页表（_source.json 缺），原图来历不明")
    elif st == "unpinned":
        bits.append("册 yaml 没钉 source_rev（只记，不算不纯）")
    if purity.get("pure"):
        return "纯净" + (f"（{'；'.join(bits)}）" if bits else "")
    return "不纯：" + "；".join(bits)
