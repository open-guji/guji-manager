"""按书备齐 bench 要的资源，填进 `BenchCtx.res`／`env`（GM2 审；与任务库预检 `jobs/precheck` 共用钉子读法）。

缓存根 `$GUJI_DATA_HOME/bench-cache/`（`--cache` 可改）：
- `books/<书id>/`：书仓检出（`code/`、`workspace.yaml`、`.central.json`），中心库数据由 `guji db pull` 拉到
  `datahome/`（缓存自己的 GUJI_DATA_HOME，组配置在 `datahome/main/.borrowed/group-*`）；
- `products/<书id>/<标签>/<册>/`：产物包，按标签复用。
取不到就抛 `Missing`（说明怎么补），不出半截结果；不回退到本机别处的字形库或产物。
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

#: needs 里由 cv 运行时自己按钉子取回（模型表、语料表）的，只核取回令牌在不在
_SELF_FETCH = {"models": "GUJI_DATA_TOKEN_READ", "corpus": "GUJI_DATA_TOKEN_READ"}   # corpus 另由 `corpus()` 按钉子取齐


class Missing(Exception):
    def __init__(self, kind: str, why: str, how: str = ""):
        super().__init__(f"缺资源 {kind}：{why}" + (f"（{how}）" if how else ""))
        self.kind, self.why, self.how = kind, why, how


def guji_exe() -> str:
    """`guji` 总入口（带 manager 插件；`python -m open_guji_cv` 不载插件）。"""
    import shutil
    p = Path(sys.executable).with_name("guji")
    return str(p) if p.exists() else (shutil.which("guji") or "guji")


def cache_root(opt: str | None = None) -> Path:
    if opt:
        return Path(opt).expanduser().resolve()
    from .._cv import data_home
    return data_home() / "bench-cache"


#: 备资源前 bench-cache 所在盘至少留这么多 GB；不够就按最近使用从旧到新淘汰别的书的缓存（#18391 执行机磁盘满）
EVICT_FREE_GB = float(os.environ.get("GUJI_BENCH_FREE_GB") or 15)


def _held(cache: Path, book: str) -> bool:
    """别的进程正拿着这本书的备资源锁，或正在用它的缓存跑（`in_use` 的共享锁）。没有 fcntl 当作没人用。"""
    try:
        import fcntl
    except ImportError:                                    # pragma: no cover
        return False
    for name in (f"{book}.lock", f"{book}.use"):
        f = cache / "locks" / name
        if not f.exists():
            continue
        with open(f, "a") as fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(fh, fcntl.LOCK_UN)
    return False


@contextmanager
def in_use(cache: Path, book: str):
    """整个 bench 跑的时候（备资源＋执行）对这本书拿共享锁：同机别的 bench 单淘汰缓存时跳过它。备资源锁 `lock` 只罩备资源
    那一段，执行时书的产物、中心库副本仍在用；guard 拆成多张单并行后同机同时跑几本书，淘汰得更勤（GM2 11-30）。"""
    try:
        import fcntl
    except ImportError:                                    # pragma: no cover
        yield
        return
    d = cache / "locks"
    d.mkdir(parents=True, exist_ok=True)
    with open(d / f"{book}.use", "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_SH)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _ws_of(cache: Path, book: str) -> str | None:
    try:
        return str(json.loads((cache / "books" / book / ".central.json").read_text(encoding="utf-8")).get("ws") or "") or None
    except (OSError, ValueError):
        return None


def touch(cache: Path, book: str) -> None:
    """记一次使用（淘汰按目录 mtime 排先后）。"""
    ws = _ws_of(cache, book)
    for d in [cache / "books" / book, cache / "products" / book,
              *([p for p in (cache / "datahome").glob(f"*/{ws}") if p.is_dir()] if ws else [])]:
        try:
            os.utime(d)
        except OSError:
            pass


#: 每个 bench×书 在 `work/` 下留最近几次的中间文件（结果本身在结果目录，不在这里）
KEEP_WORK = int(os.environ.get("GUJI_BENCH_KEEP_WORK") or 2)


def prune_work(d: Path, keep: int | None = None) -> int:
    """`work/<bench>/<书>/` 下只留最新 `keep` 个（按目录名的时间戳排），返回删掉几个。`fetch` 目录不算。"""
    keep = KEEP_WORK if keep is None else keep
    if not d.is_dir():
        return 0
    runs = sorted((p for p in d.iterdir() if p.is_dir() and p.name != "fetch"), key=lambda p: p.name)
    old = runs[:-keep] if keep > 0 else runs
    for p in old:
        shutil.rmtree(p, ignore_errors=True)
    return len(old)


def prune_stale_work(cache: Path, book: str, min_age_s: float = 1800) -> int:
    """开工前清这本书在 `work/*/<书>/` 下所有 bench 已结束的旧中间文件（目录 mtime 老于 `min_age_s`，缺省 30 分钟，免得动同机
    正在跑的别的 bench）。任务库单失败／regressed 留下的 work 不再等 `evict`（它不动当前这本书）：12-20 脉经 99k3i35yww 四台执行机
    复制借库 glyph_store／data_full 时 Errno 28，满的正是这本书自己上次失败留下的 pred 副本。`fetch` 不动。返回删掉几个。"""
    import time
    n = 0
    now = time.time()
    for d in (cache / "work").glob(f"*/{book}"):
        for p in d.iterdir() if d.is_dir() else ():
            try:
                if p.is_dir() and p.name != "fetch" and now - p.stat().st_mtime >= min_age_s:
                    shutil.rmtree(p, ignore_errors=True)
                    n += 1
            except OSError:
                continue
    return n


#: bench-cache 自己占的空间上限（GB）：缺省按盘大小取 35%（14G 小盘约 5G、40G 盘 14G），与「盘剩余」两条哪条不满足都淘汰
CACHE_MAX_GB = os.environ.get("GUJI_BENCH_CACHE_MAX_GB")
CACHE_MAX_FRAC = 0.35


def _own_bytes(p: Path) -> int:
    """目录里本缓存自己占的字节：硬链接（v0.7.36 起图从 ~/.guji-data 硬链，`st_nlink>1`）删了也不腾地方，不算。"""
    n = 0
    stack = [p]
    while stack:
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError:
            continue
        with it:
            for e in it:
                try:
                    if e.is_dir(follow_symlinks=False):
                        stack.append(Path(e.path))
                    elif e.is_file(follow_symlinks=False):
                        st = e.stat(follow_symlinks=False)
                        if st.st_nlink <= 1:
                            n += st.st_blocks * 512 if hasattr(st, "st_blocks") else st.st_size
                except OSError:
                    continue
    return n


def cache_cap_gb(cache: Path) -> float:
    if CACHE_MAX_GB:
        return float(CACHE_MAX_GB)
    return shutil.disk_usage(cache).total / 2**30 * CACHE_MAX_FRAC


def evict(cache: Path, keep: str, min_free_gb: float | None = None, say=None, max_gb: float | None = None) -> int:
    """盘上剩余不到 `min_free_gb`（缺省 EVICT_FREE_GB，盘小于它的两倍时取盘的 35%），或 bench-cache 自己占的超过
    `max_gb`（缺省 `cache_cap_gb`）时，按最近使用从旧到新删别的书的缓存：`books/<书>`、`products/<书>`、
    `frozen/<书>`、`datahome/<分支>/<该书工作区>`、`work/*/<书>`，以及 `dataset-gc`、没人在跑时的 `corpus-pins`。都能重取（只多一次下载）。
    不动 `keep` 这本、不动别的进程正拿着锁或在跑的书、不动测试集稀疏检出（`dataset/`，小且各书共用）。返回删掉的条数。"""
    say = say or (lambda m: print(m, file=sys.stderr))
    if not cache.exists():
        return 0
    total = shutil.disk_usage(cache).total / 2**30
    min_free = EVICT_FREE_GB if min_free_gb is None else min_free_gb
    if min_free_gb is None and total < 2 * min_free:
        min_free = total * CACHE_MAX_FRAC                  # 14G 小盘：留 15G 永远做不到，每次都清光；改按盘的比例
    cap = cache_cap_gb(cache) if max_gb is None else max_gb

    def free() -> float:
        return shutil.disk_usage(cache).free / 2**30
    units: list[tuple[float, list[Path]]] = []
    books = {p.name for sub in ("books", "products", "frozen") for p in (cache / sub).glob("*") if p.is_dir()}
    books |= {p.name for p in (cache / "work").glob("*/*") if p.is_dir()}
    held = {b for b in books if _held(cache, b)}
    for b in books - {keep} - held:
        ws = _ws_of(cache, b)
        group = [p for p in (cache / "books" / b, cache / "products" / b, cache / "frozen" / b) if p.is_dir()]
        group += [p for p in (cache / "work").glob(f"*/{b}") if p.is_dir()]
        if not group:
            continue
        used = max(p.stat().st_mtime for p in group)        # 先后按书仓／产物目录的使用时间（touch 记）
        if ws and ws != _ws_of(cache, keep):
            group += [p for p in (cache / "datahome").glob(f"*/{ws}") if p.is_dir()]
        units.append((used, group))
    gc = cache / "dataset-gc"
    if gc.is_dir():
        units.append((gc.stat().st_mtime, [gc]))
    pins = cache / "datahome" / "bench-cache" / "corpus-pins"     # 各书共用（按 sha）；别的书在跑时可能正读，只在没人跑时清
    if pins.is_dir() and not (held - {keep}):
        units.append((pins.stat().st_mtime, [pins]))
    if free() >= min_free and cap <= 0:
        return 0
    size = None
    if free() >= min_free:
        size = _own_bytes(cache) / 2**30
        if size <= cap:
            return 0
    n = 0
    for _, group in sorted(units, key=lambda u: u[0]):
        if free() >= min_free and (size is None or size <= cap):
            break
        why = f"盘剩余不到 {min_free:.1f} GB" if free() < min_free else f"自己占的超过上限 {cap:.1f} GB"
        if size is not None:
            size -= sum(_own_bytes(p) for p in group) / 2**30
        for p in group:
            shutil.rmtree(p, ignore_errors=True)
            n += 1
        say(f"    bench-cache {why}：淘汰 {', '.join(str(p.relative_to(cache)) for p in group)}")
    return n


def _git(*a, cwd=None) -> str:
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def git_head(p: Path) -> str | None:
    try:
        return _git("rev-parse", "HEAD", cwd=p) + ("+dirty" if _git("status", "--porcelain", cwd=p) else "")
    except Exception:                                     # noqa: BLE001
        return None


@contextmanager
def env(**kv):
    old = {k: os.environ.get(k) for k in kv}
    os.environ.update({k: str(v) for k, v in kv.items()})
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


@contextmanager
def lock(cache: Path, book: str, timeout: float = 3600):
    """同机同书的备资源串行：书仓 git pull、`db pull`、钉版库建库都写缓存里同一个目录，执行机上同时领到两张 bench 单
    （或本机开两个终端）会互相踩。`fcntl.flock` 锁 `<cache>/locks/<书>.lock`，等不到报 Missing；没有 fcntl（Windows）就不锁。"""
    try:
        import fcntl
    except ImportError:                                    # pragma: no cover
        yield
        return
    import time
    d = cache / "locks"
    d.mkdir(parents=True, exist_ok=True)
    with open(d / f"{book}.lock", "w") as fh:
        t0 = time.time()
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() - t0 > timeout:
                    raise Missing("lock", f"等同书 {book} 的另一次备资源超过 {timeout:.0f} 秒") from None
                time.sleep(2)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


# ------------------------------------------------------------------ 册号
def same_vol(a, b) -> bool:
    """宽认同一册：字面相同，或去掉前缀后末段数字相同（`vol01`／`01`／`1`／`001` 同册）。只用在 bench 点册与金标对号。"""
    a, b = str(a), str(b)
    if a == b:
        return True
    ma, mb = re.findall(r"\d+", a), re.findall(r"\d+", b)
    return bool(ma and mb and re.fullmatch(r"(vol)?\d+", a) and re.fullmatch(r"(vol)?\d+", b) and int(ma[-1]) == int(mb[-1]))


def canon_vols(data: Path, plan: dict) -> tuple[dict, dict]:
    """金标 plan 的册号换成中心库册配置（`books/<册>.yaml`）的写法：同一册按数值认（口径同 cv `core.volume_id.same_volume`，
    1、01、001 同册；如脉经金标 `01`、中心库 11-27 起 `1`）。金标不改，bench 自己按 `ctx.vols` 造视图。
    返回（新 plan，{金标册号: 中心库册号}）；找不到对应册配置的照旧（后面取钉子会报缺 config）。"""
    def same_volume(a, b) -> bool:                          # 同 cv core.volume_id.same_volume（不经门面直引 cv 内部，自写一份）
        a, b = str(a), str(b)
        return a == b or (a.isdigit() and b.isdigit() and int(a) == int(b))
    files = sorted((Path(data) / "books").glob("*.yaml")) if (Path(data) / "books").is_dir() else []
    books = [f.stem for f in files]
    aliases = {b: _aliases(f) for b, f in zip(books, files)}   # 改过名的册 yaml 写 aliases: [旧名]（殿本 vol01→01，11-27）
    out, ren = {}, {}
    for v, pages in plan.items():
        if str(v) in books:
            out[v] = pages
            continue
        hit = [b for b in books if same_volume(b, v) or any(same_volume(x, v) for x in aliases[b])]
        nv = hit[0] if len(hit) == 1 else v
        if nv != v:
            ren[str(v)] = nv
        out[nv] = pages
    return out, ren


def _aliases(f: Path) -> list[str]:
    try:
        import yaml
        d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    except Exception:                                      # noqa: BLE001 —— 读不了就当没别名
        return []
    a = d.get("aliases") if isinstance(d, dict) else None
    return [str(x) for x in a] if isinstance(a, list) else []


# ------------------------------------------------------------------ 模型
def models() -> dict:
    """按 cv 自带的模型表（config/model-registry.json）把 models/ 缺的文件从 R2 补齐，同 `guji model fetch`（不给 -w）。

    bench 跑 cv 走 `python -m open_guji_cv`，不载 manager 插件、不会自己取模型；干净会话里 models/ 是空的，
    册配置开了 5a 相似度 CNN 之类（全唐文 glyph_sim_qtw_v2）的书切字一跑就缺文件。返回取回统计，进结果 env。"""
    r = subprocess.run([guji_exe(), "model", "fetch", "--json"], capture_output=True, text=True, check=False)
    if r.returncode:
        raise Missing("models", f"guji model fetch 失败：{(r.stderr or r.stdout).strip()[-300:]}",
                      "要 GUJI_DATA_TOKEN_READ：eval \"$(python3 ~/guji-dev-secret/gsecrets.py export)\"")
    try:
        d = json.loads(r.stdout[r.stdout.index("{"):])
    except ValueError:
        return {}
    if d.get("not_in_r2"):
        raise Missing("models", f"R2 里没有 {d['not_in_r2'][:3]}", "找模型负责线补传（guji model upload --execute）")
    return {k: d[k] for k in ("registry", "missing", "placed") if k in d}


# ------------------------------------------------------------------ 金标
DATASET_REPO = "https://github.com/open-guji/open-guji-dataset"


def dataset_head(repo: str = DATASET_REPO, ref: str = "HEAD") -> str:
    """测试集仓远端 `ref`（缺省默认分支 HEAD）现在的提交 sha（`git ls-remote`，不克隆）。取不到抛 `Missing`。"""
    try:
        out = subprocess.run(["git", "ls-remote", repo, ref], capture_output=True, text=True, timeout=60).stdout
    except Exception as e:                                # noqa: BLE001
        raise Missing("dataset", f"读不到测试集仓 {repo} 的 {ref}（{type(e).__name__}: {e}）") from e
    for ln in out.splitlines():
        sha, _, name = ln.partition("\t")
        if name.strip() == ref and len(sha) == 40:
            return sha
    raise Missing("dataset", f"读不到测试集仓 {repo} 的 {ref}")


def dataset_root(opt: str | None = None, *, cache: Path | None = None, rels: list[str] | None = None,
                 ref: str | None = None) -> Path:
    """测试集仓：`--dataset`、`GUJI_DATASET_DIR`、cv 旁边的 open-guji-dataset 依次找。

    都没有、又给了 `cache` 时（干净的云端会话、执行机），自动稀疏克隆到 `<cache>/dataset/`，只检出 `rels`（这次要的金标分片）
    与 `guards/`；以后同一缓存按需追加分片、`git pull` 到最新。`ref`（提交／分支／tag）钉了就检出那一版，
    且只在自动克隆的缓存里认（本机自己的测试集仓不替人切版本，钉了版却用本机仓报缺资源）。不给 `cache` 就照旧报缺资源。"""
    from .._cv import default_dataset_root
    p = Path(opt).expanduser() if opt else default_dataset_root()
    if p.exists():
        import re
        if ref and re.fullmatch(r"[0-9a-f]{7,40}", ref):   # 钉的是提交才核；分支名、tag 在本机仓上不核
            head = git_head(p) or ""
            if not head.startswith(ref):
                raise Missing("gold", f"钉了测试集仓 {ref}，本机 {p} 在 {head[:12] or '?'}",
                              f"git -C {p} checkout {ref}，或不设 GUJI_DATASET_DIR 让它自动取")
        return p.resolve()
    if opt or cache is None:
        raise Missing("gold", f"找不到测试集仓 {p}",
                      "克隆 open-guji/open-guji-dataset 到 open-guji-cv 旁边，或设 GUJI_DATASET_DIR，或 --dataset")
    return _sparse_dataset(cache, rels or [], ref)


# 金标登记成单个文件（显式表 `{书: 分片/xx.jsonl}`，如 bottom-border 的 frozen_current.jsonl）时，稀疏检出只认目录
# （cone 模式 `sparse-checkout set` 给文件报 not a directory）→ 取它所在目录。
_GOLD_FILE_EXT = {".jsonl", ".json", ".tsv", ".csv", ".yaml", ".yml", ".txt", ".parquet"}


def _sparse_dirs(rels: list[str]) -> list[str]:
    out = set()
    for r in rels:
        r = (r or "").strip("/")
        if not r:
            continue
        if Path(r).suffix.lower() in _GOLD_FILE_EXT:
            r = Path(r).parent.as_posix()
        if r and r != ".":
            out.add(r)
    # guards/ 老框架护栏；testsets/ 共用测试页集（cv #2316：金标 pages_ref 指 testsets/<书>/pages.yaml，缺了 bench 判 failed）；
    # splits/ 测试集划分（cv #2600 decide `lib=heldout` 读 splits/testset.yaml 定留出范围，缺了整跑崩，GM2 12-04 #21982）
    return sorted(out | {"guards", "splits", "testsets"})


def _sparse_dataset(cache: Path, rels: list[str], ref: str | None = None) -> Path:
    d = cache / "dataset"
    want = _sparse_dirs(rels)
    with lock(cache, "_dataset"):
        try:
            if not (d / ".git").exists():
                d.parent.mkdir(parents=True, exist_ok=True)
                _git("clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse", DATASET_REPO, str(d))
                _git("sparse-checkout", "set", *want, cwd=d)
            else:
                have = set(_git("sparse-checkout", "list", cwd=d).split())
                if set(want) - have:
                    _git("sparse-checkout", "add", *sorted(set(want) - have), cwd=d)
            # 钉了版本就取那一版（detached），否则跟到默认分支最新
            _git("fetch", "-q", "--depth", "1", "origin", ref or "HEAD", cwd=d)
            _git("checkout", "-q", "--detach", "FETCH_HEAD", cwd=d)
        except subprocess.CalledProcessError as e:
            raise Missing("gold", f"自动取测试集仓失败：{(e.stderr or '').strip()[-200:]}",
                          "要能读 open-guji/open-guji-dataset；或 --dataset 指本机副本") from e
    return d.resolve()


def dataset_loose(ds: Path, rels: list[str] | None = None) -> list[str]:
    """这次要用的金标分片里不是测试集仓已提交版本的东西（没提交的改动、未跟踪的文件）；整个目录不是 git 仓也算。
    空表＝读的是冻结版。金标要长期存进 open-guji-dataset，bench 读冻结的那份，不读本机临时文件（用户 11-29 定）。"""
    try:
        if _git("rev-parse", "--is-inside-work-tree", cwd=ds) != "true":
            return [f"{ds}（不是 git 仓）"]
    except Exception:                                     # noqa: BLE001
        return [f"{ds}（不是 git 仓）"]
    paths = sorted({r.strip("/") for r in (rels or []) if r and (ds / r.strip("/")).exists()}) or ["."]
    out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all", "--", *paths], cwd=ds,
                         capture_output=True, text=True, check=True).stdout   # 不 strip：首行开头的空格是状态位
    return [ln[3:] for ln in out.splitlines() if ln.strip()]


def gold_dir(spec, book: str, vols: list[str], ds: Path) -> Path | None:
    """这本书的金标目录；没有返回 None（→ no_gold）。册一级显式表按第一个给的册取。"""
    rel = spec.gold_rel(book, vols[0] if vols else None)
    if rel is None:
        return None
    p = ds / rel
    return p if p.exists() else None


# ------------------------------------------------------------------ 书仓与中心库
def _local_repo(book: str) -> Path | None:
    """本机已有的书仓：从它克隆，省一次网络、也不用另要凭据。

    找的地方与跑批准备（cv `scripts/rerun_prep.sh`）一致：`~/<书仓名>`（会话 add_repo 挂上的、或准备脚本克隆过的），
    再找 `GUJI_BOOKS_DIR`（缺省 `~/guji-workspace`）下的 `<书id>-*` 书仓。"""
    from ..jobs.spec import repo_book_id, ws_repo_of
    home = Path.home()
    book = repo_book_id(book)
    repo = ws_repo_of(book) or ""
    if repo and (home / repo.rsplit("/", 1)[-1] / ".git").exists():
        return home / repo.rsplit("/", 1)[-1]
    hit = [p for p in home.glob(f"{book}-*") if (p / ".git").exists() and (p / "workspace.yaml").exists()]
    if len(hit) == 1:
        return hit[0]
    root = Path(os.environ.get("GUJI_BOOKS_DIR") or home / "guji-workspace").expanduser()
    hit = [p for p in root.glob(f"{book}-*") if (p / ".git").exists()] + \
        ([root / book] if (root / book / ".git").exists() else [])
    return hit[0] if len(hit) == 1 else None


def _find_repo(book: str) -> str:
    from ..jobs import book_repo as BR
    from ..jobs.spec import repo_book_id, ws_repo_of      # 任务库登记的书仓先用（执行机上不一定有 gh 搜索权限）
    book = repo_book_id(book)                              # 殿本登记表写工作区 id siku-zongmu，书仓按书 ID 96mid1ogzk 起名
    reg = ws_repo_of(book) or ""
    if reg.startswith("guji-workspace/"):
        return reg.split("/", 1)[1]
    try:                                                   # 没登记的新书：同 job submit 按本机书仓 origin／gh 搜索自动找（GM2 12-06）
        found = BR.discover(book)
    except BR.AmbiguousRepo as e:
        raise Missing("code", f"guji-workspace 下书仓 {book}-* 找到多个：{'、'.join(e.names)}", "用 --ws 指本机书仓目录") from e
    if found:
        return found.split("/", 1)[1]
    names: list[str] = []
    for cmd in (["gh", "api", f"search/repositories?q=org:guji-workspace+{book}+in:name", "-q", ".items[].name"],
                ["gh", "api", "--paginate", "orgs/guji-workspace/repos", "-q", ".[].name"]):
        try:
            names = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.split()
        except Exception:                                  # noqa: BLE001
            continue
        if names:
            break
    hit = [n for n in names if n == book or n.startswith(f"{book}-")]
    if len(hit) != 1:
        raise Missing("code", f"guji-workspace 下书仓 {book}-* 找到 {len(hit)} 个", "用 --ws 指本机书仓目录")
    return hit[0]


def _pull_cache(book: str, p: Path) -> subprocess.CompletedProcess:
    """更新缓存里的书仓。本机有 `~/<书仓名>` 就同准备脚本先 fetch 它（会话挂上的仓才有凭据），再从它取远端 main 对齐；
    没有才直接 fetch GitHub。取法（显式引用取远端 main、取完 ls-remote 核远端）与跑批准备共用 `jobs.book_repo`。"""
    from ..jobs import book_repo as BR
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    run = lambda argv, cwd: subprocess.run(argv, cwd=cwd, capture_output=True, text=True, env=env)   # noqa: E731
    src = _local_repo(book)
    fail = lambda msg: subprocess.CompletedProcess(["git"], 1, "", msg)   # noqa: E731
    # 远端跟踪引用显式写出：检出时浅克隆／按提交取过的仓，`git fetch origin main` 不一定更新 origin/main，
    # 缓存就一直从旧引用「快进」到旧提交，报书仓没有新 k（11-29 史記 #18425：main 11-26 已有 k28，worker-34 缓存停在 k27）
    try:
        want = BR.fetch_main(src or p)
    except BR.RepoError as e:
        return fail(str(e))
    # 缓存是 bench 自己的副本，直接对齐到远端 main（reset --hard，未跟踪的不动），不快进：本机书仓 HEAD 可能带本地提交
    # （11-29 #18437 worker-7：~/<书仓> 在 002d5c3、远端 main c993545，从它克隆的缓存快进「已是最新」却不在 main 上）
    if src is not None:
        r = run(["git", "fetch", "-q", str(src), "refs/remotes/origin/main"], p)
        if r.returncode:
            return r
    r = run(["git", "reset", "-q", "--hard", want], p)
    if r.returncode:
        return r
    head = run(["git", "rev-parse", "HEAD"], p).stdout.strip()
    if want and head != want:                              # 快进完不在远端 main 上（缓存检出了别的提交／分支）：别拿它冒充最新
        return fail(f"缓存书仓 HEAD {head[:10]} 不是远端 main {want[:10]}")
    # 再问一次 GitHub 上 main 现在在哪：fetch 退出码 0 却没拿到新提交时（11-29 worker-34 两份都停在 11-24 的 k27），
    # 本地两份互相对得上也是旧的。问不到（没网）不判
    try:
        BR.check_fresh(src or p, head)
    except BR.RepoError as e:
        return fail(f"缓存{e}")
    return r


def book_ws(book: str, cache: Path, ws_opt: str | None = None, update: bool = True) -> Path:
    """书仓：给了 `--ws` 用它（不改它），否则克隆／更新到缓存。"""
    if ws_opt:
        p = Path(ws_opt).expanduser().resolve()
        if not (p / "workspace.yaml").exists():
            raise Missing("code", f"{p} 不是工作区（没有 workspace.yaml）")
        return p
    p = cache / "books" / book
    if (p / ".git").exists():
        if update:
            r = _pull_cache(book, p)
            if r.returncode:                               # 拉不动就别拿旧检出冒充最新（GM2 审 #1269）
                raise Missing("code", f"更新缓存里的书仓 {p} 失败：{(r.stderr or r.stdout).strip()[-200:]}",
                              "查网络／令牌；或 --offline 明说用缓存，或 --ws 指本机书仓")
        return p
    local = _local_repo(book)
    url = str(local) if local else f"https://github.com/guji-workspace/{_find_repo(book)}"
    p.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["git", "clone", "-q", url, str(p)], capture_output=True, text=True,
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if r.returncode:
        shutil.rmtree(p, ignore_errors=True)
        raise Missing("code", f"克隆书仓 {url} 失败：{r.stderr.strip()[-200:]}",
                      "会话里 add_repo 这个书仓，或 --ws 指本机书仓")
    if local:                                          # 远端仍指 GitHub，以后 pull 拿正式版本
        o = _git("remote", "get-url", "origin", cwd=local)
        _git("remote", "set-url", "origin", o, cwd=p)
        # 从本机书仓克隆＝拿到的是它当时的检出：它停旧（11-29 #18436 worker-34：领单前清了 bench-cache，重克隆自停在 k27 的
        # ~/<书仓>）缓存就跟着旧。克隆完照更新路径取一次远端 main、核远端，不新鲜就报缺资源
        if update:
            r = _pull_cache(book, p)
            if r.returncode:
                raise Missing("code", f"从本机书仓 {local} 克隆后更新到远端 main 失败：{(r.stderr or r.stdout).strip()[-200:]}",
                              "查网络／令牌；或 --offline 明说用本机书仓，或 --ws 指本机书仓")
    return p


def branch_data_dir(root: Path, m: dict) -> Path:
    """中心库副本里某工作区的数据目录：``<root>/<分支>/<工作区>``，分支名里的 ``/`` 转成 ``__``（同 cv
    ``core.workspace.central_data_dir``）。12-04 CV3：实验分支 ``exp/GUJI-…`` 直接拼成两层目录，本机实际是
    ``exp__GUJI-…``，bench 把书配置判成缺失。"""
    return Path(root) / str(m.get("branch") or "main").replace("/", "__") / str(m["ws"])


def data_home_for(ws: Path, cache: Path, ws_opt: str | None) -> Path:
    """给了 --ws 用本机现成的 GUJI_DATA_HOME；缓存里的书用缓存自己的 datahome。"""
    if ws_opt:
        from .._cv import data_home
        return data_home()
    return cache / "datahome"


#: 不要字形库的 bench 拉的时候跳过这些大头（史記整拉 ~900 MB、跳过后 ~130 MB、25 秒）：事件、身份账、待审单、审阅、产物派生
LIGHT_EXCLUDE = ("feedback/events/", "feedback/uid/", "feedback/consumed/", "feedback/anchor_patches/",
                 "feedback/lists/", "review/", "output/")


def central(ws: Path, dh: Path, glyph: bool, info: dict | None = None) -> Path:
    """`guji db pull` 拉册配置、语料、组配置等共享层；glyph 时整拉（连字形库与借库）**并重建 glyph.db**，否则跳过字形库与
    `LIGHT_EXCLUDE`（部分副本，push 会被拒；bench 不写库）。返回数据目录。

    glyph 时不带 `--no-rebuild`：没钉 glyph_pin 的册读的是工作区 `output/glyph.db`，带了它会拿缓存里的旧库（或空库）去量，
    正是 workcopy 缩水闸（11-18）防的那个洞（GM2 审 #1269）。钉了版的册另由 `glyph_pins` 建 `glyph-g<N>.db`。"""
    from .._cv import central_marker
    m = central_marker(ws)
    if not m:
        if glyph:
            _git_glyph_db(ws, dh, info)                    # git 模式的书仓：db pull 不建 glyph.db，这里补
        return ws                                          # 没迁中心库的旧工作区、git 模式书仓：数据就在工作区里
    cmd = [guji_exe(), "db", "pull", "-w", str(ws)]
    if not glyph:
        cmd += ["--no-rebuild", "--no-glyph"] + [x for p in LIGHT_EXCLUDE for x in ("--exclude", p)]
    e = {**os.environ, "GUJI_DATA_HOME": str(dh), "GUJI_WORKSPACE": str(ws), "PYTHONIOENCODING": "utf-8"}
    from .._cv import data_home
    from ..datastore.workcopy import REUSE_HOME_ENV
    home = data_home()
    hc = branch_data_dir(home, m)
    if info is not None:
        info["bench_copy"] = (branch_data_dir(dh, m) / ".central-state.json").is_file()
    if Path(home).resolve() != Path(dh).resolve():
        # bench 自己的一次性副本，从不 push：本地有改动（多半是上次 bench 跑出来的、或中途断了）就丢掉照中心库拉，
        # 不报「本地有 N 个文件改了还没推」整单缺资源（11-30 #18736 汉书 workspace.yaml）。--ws 用本机常用副本时不加。
        cmd.append("--force")
        e[REUSE_HOME_ENV] = str(home)                      # 本机常用副本（~/.guji-data）里同 sha 的文件和图直接用，冷拉不再全量下（11-30）
        if info is not None:
            info["home_copy"] = str(hc) if hc.is_dir() else None
        if hc.is_dir():
            # 有现成副本就不下快照、也不替库存新快照（bench 的副本是一次性的；全唐文实测存快照一项约 2–3 分钟）
            e["GUJI_DATA_SNAPSHOT"] = "0"
    if glyph:
        e["GUJI_CACHE_DIR"] = str(_pull_cache_dir())       # 重建 glyph.db 的派生特征缓存放在 bench-cache 外，清 bench-cache 不连带清它
    bench_copy = Path(home).resolve() != Path(dh).resolve()      # 一次性副本才允许自清；--ws 本机常用副本绝不动
    bd = branch_data_dir(dh, m)
    mark = Path(dh) / f".pulling-{str(m.get('branch') or 'main').replace('/', '__')}-{m['ws']}"
    if bench_copy and mark.exists():
        st = _mark_state(mark)
        if st == "alive":
            raise Missing("config", f"同一副本 {bd} 正被另一个 bench 进程拉取（标记 {mark.name}），不清不抢",
                          "等它拉完再交；确认它已死就删这个标记文件")
        if st == "foreign":
            print(f"⚠ 标记 {mark} 来自别的主机，无法判断是否还在拉，不清副本、照常拉", file=sys.stderr, flush=True)
        else:
            _clean_dirty_copy(bd, mark, info, "上次拉取被中途打断（bench 被杀／超时），副本是半拉子状态")
    if bench_copy:
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(_mark_text(), encoding="utf-8")
    r = subprocess.run(cmd, env=e, capture_output=True, text=True)
    if r.returncode and bench_copy and "FileNotFoundError" in (r.stderr or "") + (r.stdout or ""):
        # 脏副本的典型症状（脉经 #22124：books/1.yaml 缺失，01→1 改名残留）：清掉副本照中心库重拉一次，不让整单缺资源
        _clean_dirty_copy(bd, mark, info, "拉库报 FileNotFoundError，副本缺文件（多半是上次被杀留下的半拉子状态）")
        mark.write_text(_mark_text(), encoding="utf-8")
        r = subprocess.run(cmd, env=e, capture_output=True, text=True)
    if r.returncode:
        raise Missing("config", f"guji db pull 失败：{(r.stderr or r.stdout).strip()[-300:]}",
                      "要中心库读令牌（gsecrets export）；若是 FileNotFoundError，手动删 " + str(bd) + " 再重交")
    gap = stale_books(bd, str(m.get("ws") or ""))
    if gap and bench_copy:
        # 增量拉库取不到「没带 ws 的写入」（脉经 books yaml、12-27）：本机册 yaml 与中心库登记不一致就整拉一次（GUJI_DB_FORCE_FULL=1）
        print(f"⚠ bench 副本 {bd}：拉库后册 yaml 与中心库登记对不上 {gap[:4]}，整拉重试一次", file=sys.stderr, flush=True)
        if info is not None:
            info["stale_books_retry"] = gap[:8]
        r = subprocess.run(cmd, env={**e, "GUJI_DB_FORCE_FULL": "1"}, capture_output=True, text=True)
        if r.returncode:
            raise Missing("config", f"guji db pull（整拉重试）失败：{(r.stderr or r.stdout).strip()[-300:]}",
                          "要中心库读令牌（gsecrets export）")
        gap = stale_books(bd, str(m.get("ws") or ""))
    if gap:
        raise Missing("config", f"拉库后本机册 yaml 与中心库登记仍对不上：{gap[:6]}（整拉也没取到）",
                      "找中心库负责线查这几个 books/*.yaml 的登记（source_files）与 books 行是否一致")
    mark.unlink(missing_ok=True)                           # 拉完才撤标记；中途被杀标记留着，下次启动检测到就清
    if info is not None:
        info.update(_pull_stats(r.stdout))
    return bd


#: git 模式书仓里 bench 建的 glyph.db 旁边记一份来源（`output/*` 不进 git）；有这份记录才算 bench 自己建的、能重建
GIT_GLYPH_MARK = ".glyph-db-bench.json"


def _git_glyph_db(ws: Path, dh: Path, info: dict | None = None) -> None:
    """git 模式（``storage: git``）的书仓：``guji db pull`` 只拉仓，不建 `output/glyph.db`。不补的话，没钉版的 bench 读到空库，
    钉版建库也在拷字体域那步报 no such table（2027-01-01 全唐文 read-3a-sim／nearform、史記 read-3a-e2e）。

    缺库或空库就按书仓的 `output/glyph_store` 重建；以前由 bench 建的、真源又变了也重建。已有内容而不是 bench 建的库
    （``--ws`` 用的本机常用副本）绝不动：里面可能有没导出的改动。"""
    from ..datastore import gitmode
    store = Path(ws) / "output" / "glyph_store"
    if not gitmode.is_git_mode(ws) or not store.is_dir():
        return
    from ..datastore.workcopy import borrow_entries
    db, mark = Path(ws) / "output" / "glyph.db", Path(ws) / "output" / GIT_GLYPH_MARK
    borrow = borrow_entries(ws)
    sig = _store_sig(store) + (":" + json.dumps(borrow, ensure_ascii=False, sort_keys=True, default=str) if borrow else "")
    try:
        was = json.loads(mark.read_text(encoding="utf-8")).get("sig")
    except (OSError, ValueError, AttributeError):
        was = None
    if _db_has_glyphs(db) and was in (None, sig):
        return
    e = {**os.environ, "GUJI_DATA_HOME": str(dh), "GUJI_WORKSPACE": str(ws), "PYTHONIOENCODING": "utf-8",
         "GUJI_CACHE_DIR": str(_pull_cache_dir()), "GUJI_GLYPH_DB": str(db)}
    db.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(json.dumps({"sig": "building"}), encoding="utf-8")        # 先记是 bench 在建：中途被杀留下的半个库下次能认出来重建
    cmds = [[guji_exe(), "db", "pull", "-w", str(ws)]] if borrow else []      # 借库的只读副本要先拉
    cmds.append([guji_exe(), "glyph-db", "rebuild", "--no-replay", "-w", str(ws), "--store", str(store)])
    for cmd in cmds:
        r = subprocess.run(cmd, env=e, capture_output=True, text=True)
        if r.returncode:
            raise Missing("glyph_lib", f"git 书仓重建 glyph.db 失败：{(r.stderr or r.stdout).strip()[-300:]}",
                          f"手动跑 {' '.join(cmd[1:])} 看报错")
    mark.write_text(json.dumps({"sig": sig}), encoding="utf-8")
    if info is not None:
        info["git_glyph_db"] = "rebuilt"


def _store_sig(store: Path) -> str:
    """字形库真源的内容签名：所有账本文件（刻例图按名字就够，名字随实例走）。"""
    h = hashlib.sha256()
    for f in sorted(p for p in store.rglob("*") if p.is_file()):
        h.update(f.relative_to(store).as_posix().encode("utf-8"))
        if f.suffix == ".jsonl":
            h.update(hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()[:16]


def _db_has_glyphs(db: Path) -> bool:
    import sqlite3
    from contextlib import closing
    if not db.is_file():
        return False
    try:
        with closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True)) as c:
            return c.execute("SELECT 1 FROM instances LIMIT 1").fetchone() is not None
    except sqlite3.DatabaseError:
        return False


def stale_books(data: Path, ws: str) -> list[str]:
    """本机 `books/*.yaml` 与中心库登记（source_files 的 sha256）不一致的路径。读不到中心库／没有登记就当一致（核不成不挡）。
    起因 12-27 脉经：册 yaml 写入没带 ws，增量拉库取不到，旧缓存机器用旧 yaml 判字。"""
    books = Path(data) / "books"
    if not ws or not books.is_dir():
        return []
    try:
        from ..datastore import packs
        src = packs._client()
        files = sorted(books.glob("*.yaml"))
        reg = {r["src_path"]: r["sha256"] for r in src.rows("source_files", ws, cols=("src_path", "sha256"),
                                                             src_path=["books/" + f.name for f in files])}
    except Exception:                                      # noqa: BLE001 —— 读不到中心库不挡跑
        return []
    bad = []
    for f in files:
        rel = "books/" + f.name
        if rel in reg and hashlib.sha256(f.read_bytes()).hexdigest() != reg[rel]:
            bad.append(rel)
    return bad


#: 拉库标记超过这么多分钟没动就当死了（全唐文冷拉实测几分钟；会话被暂停后进程可能“活着”却永远拉不完）
PULL_MARK_STALE_MIN = int(os.environ.get("GUJI_BENCH_PULL_MARK_STALE_MIN", "45") or 45)


def _mark_text() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def _mark_state(mark: Path) -> str:
    """拉库标记的主人：alive（同主机且进程还活着，别清）｜foreign（别的主机，pid 不可比，不判不清）｜dead（同主机进程已死或标记坏了／是本进程自己的旧标记，可清）。
    老格式（只有 pid）按同主机算。"""
    try:
        txt = mark.read_text(encoding="utf-8").strip()
        host, _, pid = txt.rpartition(":")
        pid = int(pid)
    except (OSError, ValueError):
        return "dead"
    if host and host != socket.gethostname():
        return "foreign"
    if pid == os.getpid():
        return "dead"
    try:                                                    # 标记老于 PULL_MARK_STALE_MIN 分钟：拉库不该这么久，主人多半被暂停／失联后成了孤儿（12-21 #30139），当死标记清
        if time.time() - mark.stat().st_mtime > PULL_MARK_STALE_MIN * 60:
            return "dead"
    except OSError:
        return "dead"
    try:
        os.kill(pid, 0)
    except OverflowError:
        return "dead"
    except OSError as e:          # Windows 对不存在的 pid 抛 OSError(EINVAL)，不是 ProcessLookupError
        if e.errno in (errno.ESRCH, errno.EINVAL):
            return "dead"
        if e.errno in (errno.EPERM, errno.EACCES):
            return "alive"        # 进程在，只是没权限发信号
        return "alive"            # 判不了就当活着：宁可不清也不踩别人的副本
    return "alive"


def _clean_dirty_copy(bd: Path, mark: Path, info: dict | None, why: str) -> None:
    """清掉 bench 一次性副本的数据目录（只多一次下载）并明说。B7 12-05。"""
    msg = f"⚠ bench 副本 {bd}：{why}，已清掉重拉"
    print(msg, file=sys.stderr, flush=True)
    if info is not None:
        info["dirty_copy_cleaned"] = why
    shutil.rmtree(bd, ignore_errors=True)
    mark.unlink(missing_ok=True)


#: bench 拉库重建 glyph.db 时 cv 的派生特征缓存（`<此目录>/glyph-derived/<cv 代码键>.sqlite`）。全唐文实测（4 核）：
#: 缓存命中重建 61 秒、不命中 160 秒。原先跟着 bench 的书仓检出放在 bench-cache 里，低盘清 bench-cache 就没了（11-30 worker-37）。
#: 放 `~/.cache` 下：盘真不够时领单前清理（`_clean_dotcache`，大的先）照样能清；每换一版 cv 代码键就变，只留最近 2 份。
PULL_CACHE_KEEP = 2


def _pull_cache_dir() -> Path:
    d = Path(os.environ.get("GUJI_BENCH_PULL_CACHE") or (Path.home() / ".cache" / "guji-bench-pull"))
    keys = sorted((d / "glyph-derived").glob("*.sqlite"), key=lambda p: p.stat().st_mtime, reverse=True) \
        if (d / "glyph-derived").is_dir() else []
    for old in keys[PULL_CACHE_KEEP:]:
        for f in (old, old.with_name(old.name + "-journal"), old.with_name(old.name + "-wal")):
            f.unlink(missing_ok=True)
    return d


def _pull_stats(out: str) -> dict:
    """`guji db pull` 打的 JSON 里挑出能看出冷热、复用命中的几项（11-30 CV4：执行机 central 段仍 225–323 秒，要看本机副本命中没有）。"""
    try:
        d = json.loads(out[out.index("{"):])
    except (ValueError, TypeError):
        return {}
    keep = ("scan", "files", "reused", "fetched", "image_cache", "snapshot_rev", "snapshot_bytes")
    return {k: d[k] for k in keep if k in d}


def central_rev(dh: Path, ws: Path, data: Path | None = None) -> str | None:
    with env(GUJI_DATA_HOME=dh):
        from .._cv import central_rev as rev
        try:
            return rev(ws)
        except Exception:                                  # noqa: BLE001
            return None


def pins(ws: Path, dh: Path, vols) -> dict[str, dict[str, list]]:
    """各册生效的钉子与来源层：{册: {键: [值, 层名]}}，与交单预检 `guji job precheck` 同一个读法（`jobs.precheck.pins_of`，
    含配置组层 `_group`）。整份记进结果 env，事后能原样复现、也能和正式跑批对上。"""
    from ..jobs.precheck import pins_of
    out: dict[str, dict[str, list]] = {}
    with env(GUJI_WORKSPACE=ws, GUJI_DATA_HOME=dh):
        for v in vols:
            try:
                out[v] = {k: [val, src] for k, (val, src) in pins_of(v).items()}
            except Exception as e:                         # noqa: BLE001
                raise Missing("config", f"读不了册 {v} 的钉子（{type(e).__name__}: {e}）") from e
    return out


#: bench 副本改钉的备份（在 bench 缓存里，不在数据目录里：数据目录多出文件会被 `guji db pull` 当本地改动拒拉）
COPY_PIN_DIR = "copy-pin"


def copy_pin_restore(cache: Path, book: str) -> list[str]:
    """把上次 `copy_pin` 改过的文件按备份原样放回（跑完调；上次崩了没放回的，下次备资源前先调）。返回放回的路径。"""
    bk = Path(cache) / COPY_PIN_DIR / f"{book}.json"
    if not bk.exists():
        return []
    saved = json.loads(bk.read_text(encoding="utf-8"))
    back = []
    for path, text in saved.items():
        p = Path(path)
        if text is None:
            p.unlink(missing_ok=True)
        elif p.parent.is_dir():
            p.write_text(text, encoding="utf-8")
        # else：目录已不在＝副本被清过（_clean_dirty_copy／低盘清缓存），中心库版本由随后的 db pull 拉回，不再硬写
        # （否则 FileNotFoundError 且备份不删，这台执行机此后每张 bench 单都死在 prepare，12-07 w2-4/w2-11/w2-7）
        back.append(path)
    bk.unlink()
    return back


def auto_corpus_global(ws: Path, dh: Path, vols, pins_by_vol: dict) -> tuple[int | None, str]:
    """老册钉的语料只因**引擎仓文件**（`repo:` 条目，底库那层）与本机 cv 不符而会撞 CorpusDrift 时，挑本机已拉到的、
    与本机 cv 引擎文件逐个相符的最新底库号，给 `copy_pin` 用（CV0 12-14，v0.11.0 护栏 decide 系成批崩：书钉的底库里
    pairkind 是 v0.10.61 前的旧版）。返回 (底库号或 None, 说明)。

    不自动改的情况（返回 None）：有册没钉 corpus（`copy_pin` 无从改起）；钉子干净；不符的有书仓文件（`ws:`，
    要 `corpus_book` 人定）；没有相符的底库。"""
    import json as _json
    vols = list(vols)
    ns = {v: (pins_by_vol.get(v) or {}).get("corpus", [None])[0] for v in vols}
    if not vols or not all(isinstance(n, int) for n in ns.values()):
        return None, "有册没钉 corpus"
    try:
        with env(GUJI_WORKSPACE=ws, GUJI_DATA_HOME=dh):
            from .._cv import base_manifest_path, base_versions, check_files
            from .._cv import core_corpus_pin_load_manifest as load_manifest
            bad: set[str] = set()
            for v, n in ns.items():
                r = check_files(ws, load_manifest(ws, n, v))
                bad.update(r["changed"] + r["missing"])
            if not bad:
                return None, "钉子干净"
            if any(not b.startswith("repo:") for b in bad):
                return None, f"书仓语料也不符（{sorted(b for b in bad if not b.startswith('repo:'))[:3]}），要人给 corpus_book"
            for b in reversed(base_versions(ws)):
                man = _json.loads(base_manifest_path(ws, b).read_text(encoding="utf-8"))
                r = check_files(ws, {"items": man.get("items") or []})
                if not (r["changed"] or r["missing"]):
                    return b, f"引擎仓文件不符 {sorted(bad)[:3]}，改钉底库 b{b}"
            return None, "本机没有与当前 cv 引擎文件相符的底库"
    except Exception as e:                        # noqa: BLE001 —— 判不了就不自动改，照旧跑（撞了照报）
        return None, f"判不了：{type(e).__name__}: {e}"


def copy_pin(ws: Path, dh: Path, cache: Path, book: str, vols, global_ver: int | None, pins_by_vol: dict,
             book_ver: int | None = None) -> dict:
    """bench 副本改钉（CV0 12-02）：老册钉的语料（如全唐文 corpus 82、脉经 corpus 1）里引擎仓文件是旧版，cv 新版改了它们
    （#2473 variants.json）就起跑即拦。bench 在**本机缓存副本**里给这几册追加一行钉子账（全局层＝底库 `global_ver`，
    书层、册层沿用**钉子账最后一行**的——不一定是册 yaml 现行总号那行：全唐文 004 现行 82＝b32＋v89，账末行 83＝v93，
    副本改钉后是 b37＋v93。结果里 `book` 记实际用的书库号），册 yaml 的 `corpus:` 改成新总号；跑完 `copy_pin_restore` 原样放回。中心库的钉不动、不推回
    （bench 不推库；数据目录本就是部分副本，push 会被拒）。返回 {册: {from, to, global, book}}，记进结果 env。

    `book_ver`（`--arg corpus_book=N`，Book 12-05）：同时把书层换成书库 `v<N>`。老册钉的书库里书仓语料文件后来改过
    （全唐文 004–008 钉 v89，`corpus/qtw_kanripo_grid.txt` 已变）时，只换底库仍在读语料的步前撞 CorpusDrift。
    两个都可单给；都没给是调用方的错。同样只改副本。"""
    import re
    from .._cv import append_pin, book_yaml_path, corpus_pins_path, load_pins
    copy_pin_restore(cache, book)                          # 上次崩了没放回的先放回
    saved: dict[str, str | None] = {}
    out = {}
    bk = Path(cache) / COPY_PIN_DIR / f"{book}.json"
    bk.parent.mkdir(parents=True, exist_ok=True)
    try:
        with env(GUJI_WORKSPACE=ws, GUJI_DATA_HOME=dh):
            for v in vols:
                n = (pins_by_vol.get(v) or {}).get("corpus", [None])[0]
                if not isinstance(n, int):
                    raise Missing("corpus", f"册 {v} 没钉 corpus（生效值 {n!r}），副本改钉无从改起")
                pp, yp = corpus_pins_path(ws, v), book_yaml_path(v)
                for p in (pp, yp):
                    if str(p) not in saved:
                        saved[str(p)] = p.read_text(encoding="utf-8") if p.exists() else None
                bk.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")   # 先存备份再改
                rows = load_pins(ws, v)
                layers = {}
                if global_ver is not None:
                    layers["global_ver"] = global_ver
                if book_ver is not None:
                    layers["book_ver"] = book_ver
                tag = "＋".join(([f"b{global_ver}"] if global_ver is not None else [])
                               + ([f"v{book_ver}"] if book_ver is not None else []))
                last = rows[-1] if rows else {}
                last_ok = bool(rows) and (global_ver is None or last.get("global") == global_ver) \
                    and (book_ver is None or last.get("book") == book_ver)
                if last_ok and last["n"] == n:
                    out[v] = {"from": n, "to": n, "global": last.get("global"), "book": last.get("book"), "same": True}
                    continue
                if last_ok:
                    # 账末行已是要改钉的三层版本（中心库登过的试验号，如史記 03/42 总号 16＝b51＋v9，CV0 12-28；
                    # 或上次副本改钉留下的）：直接改指它，不再追加——append_pin 见三层同末行会拒（不空升），#32660 因此被拦
                    row = last
                else:
                    try:
                        row = append_pin(ws, v, from_n=None if rows else n, **layers,
                                         note=f"bench 副本 pin {tag}（不推回）")
                    except (ValueError, FileNotFoundError) as e:
                        raise Missing("corpus", f"册 {v} 副本改钉 {tag} 失败：{e}") from e
                y = yp.read_text(encoding="utf-8") if yp.exists() else ""
                line = f"corpus: {row['n']}"
                y2, k = re.subn(r"(?m)^corpus:[ \t]*\S+[ \t]*$", line, y)
                if not k:
                    y2 = y + ("" if not y or y.endswith("\n") else "\n") + line + "\n"
                yp.parent.mkdir(parents=True, exist_ok=True)
                yp.write_text(y2, encoding="utf-8")
                out[v] = {"from": n, "to": row["n"], "global": row.get("global", global_ver), "book": row.get("book")}
                if row is last:
                    out[v]["reused"] = True
    except BaseException:
        copy_pin_restore(cache, book)
        raise
    return out


def drift(ws: Path, dh: Path, pins_by_vol: dict, cv_version: str | None) -> tuple[list[str], list[str]]:
    """run 模式开跑前核钉子：返回（拦住的问题，只提醒的）。

    - 书仓 `code/` 与册钉的 `k<N>` 不一致、或没有那版清单：拦（pipeline 本身也会拒跑，早报省一趟）；
    - 册钉的 `cv_version` 与本机 cv 不同：只提醒、记进 env——bench 本来就常拿新 cv 量老书，不能拦。"""
    from ..jobs.precheck import code_problems
    bad, warn = [], []
    codes = sorted({p["code"][0] for p in pins_by_vol.values() if isinstance(p.get("code", [None])[0], int)})
    with env(GUJI_WORKSPACE=ws, GUJI_DATA_HOME=dh):
        for n in codes:
            bad += code_problems(n, ws)
    cvs = sorted({str(p["cv_version"][0]) for p in pins_by_vol.values() if p.get("cv_version", [None])[0]})
    if cv_version and cvs and cvs != [str(cv_version).lstrip("v")]:
        warn.append(f"册钉 cv_version {'、'.join(cvs)}，本机 cv {cv_version}：结果量的是本机 cv")
    return bad, warn


def glyph_pins(ws: Path, dh: Path, vols, pins_by_vol: dict | None = None) -> dict[str, int | None]:
    """各册钉的字形库版本，缺的钉版库按 `guji glyph-db pin-build` 建到工作区 `output/glyph-g<N>.db`（同执行机）。
    没钉的册（None）用 `central(glyph=True)` 重建过的现行 `output/glyph.db`。"""
    pv = pins_by_vol if pins_by_vol is not None else pins(ws, dh, vols)
    out: dict[str, int | None] = {v: pv[v]["glyph_pin"][0] for v in vols}
    for n in sorted({n for n in out.values() if isinstance(n, int)}):
        if (ws / "output" / f"glyph-g{n}.db").exists():
            continue
        e = {**os.environ, "GUJI_DATA_HOME": str(dh), "GUJI_WORKSPACE": str(ws), "PYTHONIOENCODING": "utf-8"}
        r = subprocess.run([guji_exe(), "glyph-db", "pin-build", "-w", str(ws), "--pin", str(n)], env=e,
                           capture_output=True, text=True)
        if r.returncode:
            raise Missing("glyph_lib", f"建钉版字形库 g{n} 失败：{(r.stderr or r.stdout).strip()[-300:]}")
    return out


def glyph_lib(ws: Path, pins_by_vol: dict[str, int | None], vols) -> tuple[dict, dict]:
    """bench 实际用的字形库，给 cv 写进结果 env（CV3 12-01 字段方案；CV0 定基线注记从结果 env 抄）。

    返回 (res 项, env 项)：res["glyph_lib"]＝{pin, db}，按 plan 第一册（钉 N 用 `output/glyph-g<N>.db`，没钉 None 用
    重建过的现行 `output/glyph.db`）；多册钉不同时另给 by_vol＝{册: {pin, db}}，cv 不认也不碍。env["glyph_lib_files"]＝
    manager 自记的 {库文件名: sha256 前 16 位}，cv 没写 env 时也能核出量的是哪份库（pin=None 时靠 sha 区分内容）。"""
    import hashlib

    def _db(n):
        return ws / "output" / (f"glyph-g{n}.db" if isinstance(n, int) else "glyph.db")

    vols = list(vols)
    if not vols:
        return {}, {}
    first = pins_by_vol.get(vols[0])
    res = {"pin": first if isinstance(first, int) else None, "db": str(_db(first))}
    distinct = {pins_by_vol.get(v) for v in vols}
    if len(distinct) > 1:
        res["by_vol"] = {v: {"pin": pins_by_vol.get(v) if isinstance(pins_by_vol.get(v), int) else None,
                             "db": str(_db(pins_by_vol.get(v)))} for v in vols}
    files = {}
    for n in sorted(distinct, key=lambda x: (x is None, x if isinstance(x, int) else 0)):
        f = _db(n)
        if f.is_file():
            h = hashlib.sha256()
            with open(f, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            files[f.name] = h.hexdigest()[:16]
        else:
            files[f.name] = None
    return res, files


# ------------------------------------------------------------------ 原图、产物
def raw(ws: Path, dh: Path, vol: str, pages: list[int] | None) -> int:
    """取原图落到册 yaml 的原图目录（`raw_path`）：给了页只取这些页，None＝整册（按页表）。返回新写页数。"""
    from .._cv import load_book
    from .._cv import sources as S
    from ..cli_source import _locate, _src
    with env(GUJI_WORKSPACE=ws, GUJI_DATA_HOME=dh):
        bk = load_book(vol)
        if pages is not None and all(bk.raw_path(p).exists() for p in pages):
            return 0
        src = _src()
        book_id, v = _locate(src, S, vol)
        table = S.read_table(src, book_id, v, bk.source_rev)
        if pages is None:
            pages = [x["page"] for x in table["pages"]]
        need = [p for p in pages if not bk.raw_path(p).exists()]
        if not need:
            return 0
        want = set(need)
        table = {**table, "pages": [x for x in table["pages"] if x["page"] in want]}
        got = {x["page"] for x in table["pages"]}
        if got != want:
            raise Missing("raw", f"{vol} 页表 r{table['rev']:03d} 没有这些页：{sorted(want - got)}")
        return S.pull(src, table, bk.raw_path)["written"]


def products(ws: Path, book: str, vol: str, cache: Path, label: str | None = None) -> tuple[Path, str]:
    """取产物包到 `products/<书>/<标签>/<册>/`，返回（包根，标签）。缺省标签＝main 指针。"""
    from ..datastore import packs as P
    with env(GUJI_WORKSPACE=ws):                            # 包键按工作区标记取工作区名
        try:
            lab = label or P.main_label(vol)
        except Exception as e:                             # noqa: BLE001
            raise Missing("products", f"{book}/{vol} 读不到产物包登记（{type(e).__name__}: {e}）",
                          "要中心库读令牌") from e
        if not lab:
            raise Missing("products", f"{book}/{vol} 没有标过 main 的产物包", "用 --label 指一个包")
        root = cache / "products" / book / lab
        if not (root / vol).exists():
            # 先取到临时目录、取完整了再改名：中途断了不留半截目录给下次当完整的用（GM2 审 #1269）
            tmp = root.parent / f".tmp-{lab}-{os.getpid()}"
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
            try:
                P.fetch_products(vol, tmp, label=lab)
                root.mkdir(parents=True, exist_ok=True)
                os.replace(tmp / vol, root / vol)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    return root, lab


# ------------------------------------------------------------------ 语料
def _pinned_corpus(items: list, differ: list, dh: Path, vol: str, n: int) -> dict:
    """工作区文件与册钉清单 sha 不符的本书语料（root=ws）→ {清单路径: 评测私有目录里的钉版文件}。
    按清单 sha 经 `BlobCache.ensure` 取 R2 blob，复制到 `<dh>/bench-cache/corpus-pins/<sha>/<原文件名>`（保留后缀，
    语料读取按后缀认格式）。R2 上取不到的不放进结果，调用方照旧报缺资源。"""
    import shutil
    from .._cv import BlobCache, WorkerSource
    want = [i for i in items if i["path"] in set(differ) and i["root"] == "ws"]
    if not want:
        return {}
    cache = BlobCache()
    cache.ensure(WorkerSource(), [i["sha256"] for i in want], ext="txt")
    out = {}
    for i in want:
        if not cache.has(i["sha256"]):
            continue
        dst = Path(dh) / "bench-cache" / "corpus-pins" / i["sha256"] / Path(i["path"]).name
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_suffix(dst.suffix + f".tmp{os.getpid()}")
            shutil.copyfile(cache.path(i["sha256"]), tmp)
            os.replace(tmp, dst)
        out[i["path"]] = dst
    return out


def corpus(ws: Path, dh: Path, vols, pins_by_vol: dict) -> tuple[dict, dict]:
    """按各册**生效的** `corpus:` 总号（`pins_of`，同交单预检：册 yaml／基础配置里写的那个，不看钉子账最后一行——
    W1 回滚后最后一行不是现行值）展开三层清单（cv `core.corpus_pin.load_manifest`），本机缺的按清单 sha 从 R2 取回
    （`guji corpus fetch` 同一实现 `ops.corpus_pack.fetch_blobs`）。没钉 corpus 的册不猜，报缺资源。

    返回（res，env）：res＝{pin, by_vol: {册: {pin, book_corpus, general_corpus}}, book_corpus, general_corpus}，
    book_corpus＝本书 reference 语料（工作区／中心库整理本），general_corpus＝引擎自带通用语料（`corpus/external/`）；
    env＝{册: {pin, items, digest}}，digest 是清单（root, path, sha256）的哈希。"""
    from .._cv import _base, _not_corpus
    from .._cv import core_corpus_pin_load_manifest as load_manifest
    from ..ops.corpus_pack import fetch_blobs
    by_vol, envv = {}, {}
    with env(GUJI_WORKSPACE=ws, GUJI_DATA_HOME=dh):
        for v in vols:
            n = (pins_by_vol.get(v) or {}).get("corpus", [None])[0]
            if not isinstance(n, int):
                raise Missing("corpus", f"册 {v} 没钉 corpus（生效值 {n!r}），不知道用哪版语料", "册配置写 corpus: N")
            try:
                got = fetch_blobs(ws, n, v)
                man = load_manifest(ws, n, v)
            except (FileNotFoundError, ValueError) as e:
                raise Missing("corpus", f"册 {v} 的语料 corpus {n} 清单读不了：{e}", "先 guji db pull（缓存里应已拉过）") from e
            items = [i for i in man["items"] if not _not_corpus(i["root"], i["path"])]
            # 册钉的是 v{n}，工作区里的文件可能已是更新版（如 004 钉 v82、工作区已 v90）：评测要的是钉的那版，
            # 所以工作区文件与清单 sha 不符的**本书语料**按清单 sha 从 R2 blob 取到评测私有目录用，不读也不改工作区文件；
            # 引擎仓（repo 根）文件不符仍报缺资源（那是引擎自带的，不该有本机改动）。
            pinned = _pinned_corpus(items, got["differ_not_overwritten"], dh, v, n)
            bad = [x for x in got["differ_not_overwritten"] if x not in pinned]
            if got["not_in_r2"] or bad:
                raise Missing("corpus", f"册 {v} corpus {n}：R2 缺 {len(got['not_in_r2'])} 个、本机内容与清单不符 "
                              f"{len(bad)} 个（{(bad or got['not_in_r2'])[:3]}）",
                              "R2 缺的找该书负责线 guji corpus upload；不符的删缓存重取")
            miss = [i["path"] for i in items if i["path"] not in pinned
                    and not (_base(i["root"], i["path"], ws) / i["path"]).exists()]
            if miss:
                raise Missing("corpus", f"册 {v} corpus {n} 取完仍缺 {len(miss)} 个文件：{miss[:3]}")

            def paths(root):
                return [str(pinned.get(i["path"]) or (_base(i["root"], i["path"], ws) / i["path"])) for i in items
                        if i["group"] == "reference" and i["root"] == root]
            by_vol[v] = {"pin": n, "book_corpus": paths("ws"), "general_corpus": paths("repo")}
            import hashlib
            dig = hashlib.sha256(json.dumps(sorted((i["root"], i["path"], i["sha256"]) for i in items),
                                            ensure_ascii=False).encode()).hexdigest()[:16]
            envv[v] = {"pin": n, "items": len(items), "digest": dig}     # 清单内容哈希：同号不同内容一眼看出
    uniq = lambda xs: list(dict.fromkeys(xs))                       # noqa: E731
    res = {"pin": sorted({x["pin"] for x in by_vol.values()}), "by_vol": by_vol,
           "book_corpus": uniq(p for x in by_vol.values() for p in x["book_corpus"]),
           "general_corpus": uniq(p for x in by_vol.values() for p in x["general_corpus"])}
    return res, envv


# ------------------------------------------------------------------ 按步冻结包（cv #2379，CV2 12-01 托 GM2 接）
#: 索引在测试集仓 `testsets/<书>/frozen/after-<大步>/<指纹12>.json`，包体在 R2 按 sha256 内容寻址（同模型文件）。
#: bench 跑哪一大步，就从上一大步之后的冻结包起跑：切字类从 after-layout、识字类从 after-cut、定字类从 after-read。
FROZEN_STAGES = ("layout", "cut", "read", "decide")
#: 出口闸不在 pipeline.stages 里（同 cv frozen_pack.GATES），按大步点名
_GATE_STAGE = {"border_detect_gate": "layout", "cut_gate": "cut", "column_gate": "cut", "row_segment_gate": "cut",
               "decide_gate": "decide", "near_form_guard": "decide"}


def _step_stage() -> dict[str, str]:
    from .._cv import load_pipeline
    try:
        st = load_pipeline("keben_body_v2").stages
    except Exception:                                     # noqa: BLE001  旧 cv 没有四大步分组：不认冻结包
        return dict(_GATE_STAGE)
    out = {s: k for k, v in st.items() for s in v}
    return {**_GATE_STAGE, **out}


def frozen_stage(spec, args: dict | None = None) -> str | None:
    """这个 bench 该从哪一大步之后的冻结包起跑（`layout`／`cut`／`read`），不用冻结包返回 None。

    依次认：`--arg frozen=<大步|none>`；登记表 `BenchSpec.frozen`（cv 以后加，旧 cv 没有）；按 `steps` 推——
    取其中最靠前的大步，用它上一大步的包（第一大步的 bench 从原图跑，不用）。只读现成产物的 bench（mode=read）不用。"""
    v = (args or {}).get("frozen")
    if v is None:
        v = getattr(spec, "frozen", None)
    if v is not None:
        v = str(v).strip().removeprefix("after-")
        if v in ("", "none", "off", "0", "false"):
            return None
        if v not in FROZEN_STAGES[:-1]:
            raise Missing("frozen", f"冻结包大步写错：{v!r}（只认 layout／cut／read／none）")
        return v
    if getattr(spec, "mode", "run") != "run":
        return None
    m = _step_stage()
    idx = [FROZEN_STAGES.index(m[s]) for s in (spec.steps or ()) if m.get(s) in FROZEN_STAGES]
    return FROZEN_STAGES[min(idx) - 1] if idx and min(idx) > 0 else None


def testset_dir(ds: Path, book: str) -> Path | None:
    """测试集仓里这本书的 `testsets/<短名>/`：目录名就是书 id，或 pages.yaml 的 `book_id` 是它（殿本短工作区 id 先换成书 ID）。"""
    root = Path(ds) / "testsets"
    if (root / book / "pages.yaml").is_file():
        return root / book
    from ..jobs.spec import repo_book_id
    want = {book, repo_book_id(book)}
    import yaml
    for f in sorted(root.glob("*/pages.yaml")):
        try:
            bid = str((yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("book_id") or "")
        except Exception:                                 # noqa: BLE001
            continue
        if bid in want:
            return f.parent
    return None


def _frozen_mod():
    """cv 的 `eval.frozen_pack`；cv 早于 #2379（没有这个模块，`testset.check_frozen` 也不认按指纹分的索引目录）返回 None。"""
    from .. import _cv
    try:
        F = _cv.frozen_pack_mod
    except (ImportError, AttributeError):
        return None
    return F if hasattr(F, "load_indexes") and hasattr(F, "fetch") else None


def frozen_skip(idx_dir: Path) -> dict[str, dict[str, list[str]]]:
    """索引目录里 `partial_steps` 记的步、没有该步产物的页：`{册: {页: [缺的步…]}}`（cv `frozen_pack.has_step` 判）。
    bench 对这些页记 skipped——不计分、不记 0、不记通过。"""
    F = _frozen_mod()
    if F is None:
        return {}
    out: dict[str, dict[str, list[str]]] = {}
    for m in F.load_indexes(idx_dir):
        for vol, steps in (m.get("partial_steps") or {}).items():
            for p in m.get("pages") or []:
                if str(p["vol"]) != str(vol):
                    continue
                miss = sorted(s for s in steps if not F.has_step(m, vol, p["page"], s))
                if miss:
                    out.setdefault(str(vol), {})[str(int(p["page"]))] = miss
    return out


def frozen(ds: Path, book: str, stage: str, cache: Path, offline: bool = False) -> tuple[Path, Path, dict] | None:
    """取这本书 after-<stage> 的冻结包：→（索引目录, 解开的根（下有 `products/<册>/<step>/`）, 进 env 的摘要）。
    测试集仓里这本书没有这一大步的包返回 None（bench 照旧从现行产物起跑）。

    包体按索引里的 sha256 经 guji-data Worker 从 R2 取（读令牌即可：`GUJI_DATA_TOKEN`，没有就用 `GUJI_DATA_TOKEN_READ`），
    本机缓存（`GUJI_DATA_CACHE`，缺省 ~/.cache/guji-data）有就不再下；核 sha 后解到 `<cache>/frozen/<书>/after-<大步>-<合指纹>/`，
    同一组指纹解过就复用。取不到、sha 不符都抛 Missing（不回退到现行产物）。"""
    td = testset_dir(ds, book)
    idx_dir = td / "frozen" / f"after-{stage}" if td else None
    if idx_dir is None or not idx_dir.is_dir():
        return None
    F = _frozen_mod()
    if F is None:                                          # 老 cv 不认冻结包：不填 res，照旧从现行产物起跑（不然老框架核缺页会误判）
        print(f"    ⚠ 本机 cv 早于 #2379（没有 eval.frozen_pack），不取 {book} after-{stage} 冻结包", file=sys.stderr)
        return None
    indexes = F.load_indexes(idx_dir)
    if not indexes:
        return None
    import hashlib
    fps = sorted(str(m["fingerprint"]) for m in indexes)
    # 缓存键带上各包体 sha256：页表加页后指纹（只看各步 self_hash）不变、包体却换了，只按指纹认会一直用旧目录，
    # 新加的页全被当缺页（12-01 CV2 报朱楓林集跳过 7 页）
    packs = sorted(f"{m['fingerprint']}:{m['pack']['sha256']}" for m in indexes)
    tag = hashlib.sha256(",".join(packs).encode()).hexdigest()[:12]
    root = cache / "frozen" / book / f"after-{stage}-{tag}"
    done = root / ".done"
    if done.is_file():
        try:
            had = json.loads(done.read_text(encoding="utf-8")).get("packs")
        except (ValueError, OSError):
            had = None
        if had != packs:                                   # 旧版留下的（没记包体 sha）或对不上：重解
            shutil.rmtree(root, ignore_errors=True)
    if not done.is_file():
        try:
            import zstandard  # noqa: F401
        except ModuleNotFoundError as e:
            raise Missing("frozen", "解冻结包要 zstandard，管线环境没装",
                          "uv pip install zstandard（执行方领单前自检会补装）") from e
        if not offline and not os.environ.get("GUJI_DATA_TOKEN") and os.environ.get("GUJI_DATA_TOKEN_READ"):
            os.environ["GUJI_DATA_TOKEN"] = os.environ["GUJI_DATA_TOKEN_READ"]   # 只读令牌就够取 R2 包体
        tmp = root.with_name(root.name + ".tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            for m in indexes:
                if offline:
                    from .._cv import BlobCache
                    B, sha = BlobCache(), m["pack"]["sha256"]
                    if not B.has(sha):
                        raise Missing("frozen", f"离线、本机缓存没有冻结包 {m['fingerprint']}（{sha[:12]}…）")
                    F.unpack(m, Path(B.path(sha)).read_bytes(), tmp)
                else:
                    F.fetch(m, tmp)
        except Missing:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        except (FileNotFoundError, ValueError, SystemExit, OSError) as e:
            shutil.rmtree(tmp, ignore_errors=True)
            raise Missing("frozen", f"{book} after-{stage} 冻结包取不到：{e}",
                          "要能经 guji-data Worker 读 R2（GUJI_DATA_TOKEN／GUJI_DATA_TOKEN_READ）；包体缺了找出包的线（第一二步 CV2）补传") from e
        except Exception as e:                            # noqa: BLE001  CentralError 等
            shutil.rmtree(tmp, ignore_errors=True)
            raise Missing("frozen", f"{book} after-{stage} 冻结包取不到：{type(e).__name__}: {e}") from e
        shutil.rmtree(root, ignore_errors=True)
        root.parent.mkdir(parents=True, exist_ok=True)
        tmp.rename(root)
        done.write_text(json.dumps({"fingerprints": fps, "packs": packs}, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = {"stage": stage, "dir": str(idx_dir.relative_to(ds)) if idx_dir.is_relative_to(ds) else str(idx_dir),
               "fingerprints": fps, "packs": {m["fingerprint"]: m["pack"]["sha256"][:12] for m in indexes},
               "packed_by_cv": sorted({str(m.get("packed_by_cv")) for m in indexes}),
               "pages": sum(len(m.get("pages") or []) for m in indexes),
               "partial_steps": {k: v for m in indexes for k, v in (m.get("partial_steps") or {}).items()},
               # 冻结包从哪份产物包打的（册 → {book_id, pack}）：护栏总表据此查出包的单子，认「单子层开关未入书层」
               "sources": {str(v): {"book_id": x.get("book_id"), "pack": x.get("pack")}
                           for m in indexes for v, x in (m.get("sources") or {}).items() if isinstance(x, dict)}}
    return idx_dir, root, summary


# ------------------------------------------------------------------ 5b 评测集（原 eval/bench_bundle，GM4 交来）
def bench5b() -> Path:
    """5b 评测集 `cache/glyph_bench`、`cache/oov_bench`（不进数据集仓）：已有就用，否则按钉死的 sha 核对冻结包
    `train_bundle.zip` 再解（`eval/bench_bundle.py`，P2 删老框架时搬进本模块）。包不在或 sha 不符报缺资源，不拿别的凑。
    返回 cv 仓的 `cache/` 目录（集落在那里，老评测器也读它）。"""
    from ..eval import bench_bundle as BB
    ok, why = BB.ensure_bench()
    if not ok:
        raise Missing("bench5b", why, f"把 guji-workspace/_shared/train_bundle.zip 放到 {BB.bundle_path()}，或设 GUJI_TRAIN_BUNDLE")
    return BB._repo() / "cache"


# ------------------------------------------------------------------ 环境类
def check_env(needs) -> list[Missing]:
    out = []
    for n in needs:
        if n in _SELF_FETCH and not (os.environ.get(_SELF_FETCH[n]) or os.environ.get("GUJI_DATA_TOKEN")):
            out.append(Missing(n, f"没有 {_SELF_FETCH[n]}", "eval \"$(python3 ~/guji-dev-secret/gsecrets.py export)\""))
        if n in ("torch", "gpu"):
            try:
                import torch
                if n == "gpu" and not torch.cuda.is_available():
                    out.append(Missing("gpu", "没有 GPU"))
            except ImportError:
                out.append(Missing("torch", "没装 torch", "uv pip install -e \"open-guji-cv[torch]\""))
        if n == "ocr":
            try:
                import rapidocr_onnxruntime  # noqa: F401
            except ImportError:
                out.append(Missing("ocr", "没装 rapidocr-onnxruntime"))
    return out
