# -*- coding: utf-8 -*-
"""交单前对版预检：册的语料钉、组配置与本单 cv 对不对得上（CV0 12-15，WYG 规划线问「怎么提前避免整批失败」）。

## 为什么要有

12-14/15 文渊阁组配置升到 @19（``glyph_match.stages.pair`` 指组共用分类器 ``models/pair_clf_wyg/pair_clf.json``，
cv 要 ≥ 含模型表 ``pair_clf_wyg`` 的版本），各线拿旧 cv 标签整批交单；后汉书册 yaml 还钉语料总号 4（底库 b40），
而新 cv 的 ``config/variants/confusable_human.json``、``config/dicts/variants.pairkind.tsv`` 已改（b41 才收）。
两类错都要到执行机 prep 才报（``glyph_match.stages.pair.model 找不到``／``CorpusDrift``），32 册白排队白失败。

这两类错交单时就能看出来：册配置、组配置、钉子账、语料清单都在中心库，目标 cv 是一个 git 提交。
``guji job submit``（含 ``--dry-run``、``submit-round``）在入库前按**本单的册、本单的 cv 提交**核三件事，
有一件不过就拒交（``--no-precheck`` 跳过）：

1. **语料钉对版**：册生效的 ``corpus: N``（单子 ``--corpus``／override ＞ 册 yaml ＞ 基础配置）按钉子账解成
   底库 ``b<M>``＋书库 ``v<K>``＋册层；底库清单里随 cv 仓走的条目（``root: repo``）按 sha256 对**目标 cv 提交**里的同名文件，
   工作区条目对中心库 ``corpus_files``——就是执行机 ``require_pin_clean`` 的口径，改了／缺了即 ``CorpusDrift``。
   钉子账里没有这个总号也拒（prep 一样会停）。``corpus_dev: true`` 的册不核（cv 也跳过）。
2. **配置引用的仓内文件**：组层、基础配置、册 yaml、单子 params 里写的 ``models/…``、``config/…``、``corpus/…`` 路径，
   在目标 cv 提交的树里、它的模型登记表／语料登记表里（执行机准备时按登记从 R2 取回）、或中心库这部书／这个组／底库的
   数据目录里，至少有一处；都没有＝执行机取不回，开跑报「找不到」（@19 的 pair_clf_wyg 配 v0.10.73 就是这条）。
3. **用目标 cv 解析参数**：在本机 cv 仓按目标提交建一份工作树（缓存在 ``~/.cache/guji/cv-trees/``），子进程只 import 那份代码，
   把各层 params 按 cv 自己的 ``book_config.merge``＋``rehome_params`` 合好，逐步构造参数类（``GlyphMatchParams`` 等）。
   构造报错（不认识的键、没注册的字组、已删的开关写 true……）＝拒；报「找不到某文件」而该文件第 2 条已核到登记的，只提示
   （本机没取回，执行机会取回）。目标 cv 不认的参数键（pydantic 静默丢掉）只提示，不拦。

核不成（连不上中心库、本机没有 cv 仓或取不到目标提交、子进程起不来）只提示、放过，与册名、base 包预检同一口径。
不核书仓 ``code/defaults.yaml``（套书缺省在书仓 git 里、不在中心库；书级代码另由 ``code_hash`` 拒跑）。
"""
from __future__ import annotations

from guji_manager.waive import on as _waive_on

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

#: 要核的单子种类：这几种会按册配置在执行机上跑 cv（bench／roundcheck／uidsync 不读册的语料与参数）
GATE_KINDS = frozenset({"rerun", "ab", "eval", "command"})

#: 配置里像仓内／数据目录相对路径的字符串（只认这三个根，免得把页码、字头之类误当路径）
_PATH_RE = re.compile(r"^(models|config|corpus)/[^\s:*?\"<>|]+$")

TREES_DIR = Path(os.environ.get("GUJI_CV_TREES") or (Path.home() / ".cache" / "guji" / "cv-trees"))


@dataclass
class GateResult:
    problems: list[str] = field(default_factory=list)     # 拒交
    warnings: list[str] = field(default_factory=list)     # 只提示
    checked: list[str] = field(default_factory=list)      # 核过哪几项（打一行让人知道核了）

    def ok(self) -> bool:
        return not self.problems


# ---------------------------------------------------------------- 中心库读法


def _rows(cur, sql: str, args) -> list:
    cur.execute(sql, list(args))
    return cur.fetchall()


class _RepoShas:
    """git 模式、有书仓检出时的「路径 → sha256」：只认书仓里现有的文件（按需读、按需 ``git show``），不看 D1 的旧登记。"""

    def __init__(self, view):
        self.view, self._c = view, {}

    def get(self, path, default=None):
        if path not in self._c:
            self._c[path] = self.view.local_sha(path)
        return self._c[path] if self._c[path] is not None else default

    def __contains__(self, path):
        return self.get(path) is not None

    def __getitem__(self, path):
        v = self.get(path)
        if v is None:
            raise KeyError(path)
        return v


def corpus_fetch(view):
    """退役键核页开关表用的读法：git 模式书的 ``corpus/<rel>`` 在书仓里（D1 的 files 行已迁走，Worker /v1/files 取不到，
    旧写法因此只告警、页开关里的退役键没核，2027-01-01）：本机有书仓检出就读书仓，其余照旧读中心库。"""
    from .retired_check import fetch_corpus_text

    def _f(ws: str, rel: str):
        if getattr(view, "git_mode", False) and ws == view.ws and view.git_dir is not None:
            t = view.raw(ws, f"corpus/{rel}")
            if t is not None:
                return t
        return fetch_corpus_text(ws, rel)
    return _f


def fetch_ws_config(ws_repo: str, dest: Path) -> Path | None:
    """交单端浅取书仓：只落 config／books 到工作树（其余文件按需 ``git show``）。取不到回 None（调用方降为警告）。
    ``ws_repo`` 写 owner/repo（走 gh／https），或本机路径（测试）。"""
    dest = Path(dest)
    url = ws_repo if Path(ws_repo).exists() else f"https://github.com/{ws_repo}.git"
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    envs = []
    if token and url.startswith("https://github.com/"):      # 令牌走 GIT_CONFIG_* 环境变量，不放命令行（ps 看得见）
        import base64
        try:
            n = int(os.environ.get("GIT_CONFIG_COUNT") or 0)         # 环境里已有的 GIT_CONFIG_* 条目（代理配置等）留着，在后面追加
        except ValueError:
            n = 0
        e = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_COUNT=str(n + 1), **{
            f"GIT_CONFIG_KEY_{n}": "http.extraheader",
            f"GIT_CONFIG_VALUE_{n}": "Authorization: Basic " + base64.b64encode(f"x-access-token:{token}".encode()).decode()})
        envs.append(e)
    envs.append(dict(os.environ, GIT_TERMINAL_PROMPT="0"))   # 带令牌被拒（令牌对这个仓无权限会 403）就去掉令牌再试一次：公开仓不需要
    for env in envs:
        try:
            shutil.rmtree(dest, ignore_errors=True)
            r = subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout", url, str(dest)],
                               capture_output=True, text=True, timeout=300, env=env)
            if r.returncode != 0:
                continue
            subprocess.run(["git", "-C", str(dest), "sparse-checkout", "set", "--no-cone", "/config/", "/books/"],
                           capture_output=True, timeout=60, env=env)
            r = subprocess.run(["git", "-C", str(dest), "checkout", "-q", "HEAD"], capture_output=True, text=True, timeout=300, env=env)
            if r.returncode == 0:
                return dest
        except (subprocess.SubprocessError, OSError):
            continue
    return None


class CentralView:
    """一部书在中心库里的配置视图（只读，按需取、进程内缓存）。``cur`` 是 d1conn 游标（``?`` 占位）。"""

    def __init__(self, cur, ws: str, git_dir: Path | None = None, git_mode: bool = False):
        """``git_mode``：本册所在工作区是书仓为真源（D1 的 files／books 行已迁走，只剩 source_files 的 sha 登记）；
        ``git_dir``：本机的书仓检出（没有就 None）。git 模式的本书文件先读书仓，书仓没有再读 D1，都没有才算「没有」
        （12-31 起晋书 12、宋书 15、三国志 05 交单被误拦「读不到 manifest」，01-01）。"""
        self.cur, self.ws = cur, ws
        self.git_dir, self.git_mode = git_dir, git_mode
        self._files: dict[tuple[str, str], str | None] = {}
        self._lists: dict[tuple[str, str], set[str]] = {}
        self.unverified: list[str] = []       # git 模式但本机没有书仓、只能凭 source_files 认「在」而没核内容的路径

    def _local_bytes(self, ws: str, path: str) -> bytes | None:
        """书仓检出（本机真检出，或交单端浅取的 config／books）里这个文件的内容；检出里没有回 None。
        浅取只落 config／books 到工作树，其余路径（语料文件）按需 ``git show HEAD:<路径>`` 取单个 blob。"""
        if self.git_dir is None or ws != self.ws:
            return None
        f = Path(self.git_dir) / path
        if f.is_file():
            return f.read_bytes()
        if (Path(self.git_dir) / ".git").exists():
            r = subprocess.run(["git", "-C", str(self.git_dir), "show", f"HEAD:{path}"], capture_output=True)
            if r.returncode == 0:
                return r.stdout
        return None

    def local_sha(self, path: str) -> str | None:
        b = self._local_bytes(self.ws, path)
        return hashlib.sha256(b).hexdigest() if b is not None else None

    def registered(self, ws: str, path: str) -> bool:
        """git 模式书的文件登记在 source_files（sha），D1 的 files 表没有行。"""
        if not self.git_mode or ws != self.ws or self.git_dir is not None:
            return False
        return bool(_rows(self.cur, "SELECT 1 FROM source_files WHERE ws = ? AND src_path = ? LIMIT 1", (ws, path)))

    def raw(self, ws: str, path: str) -> str | None:
        k = (ws, path)
        if k not in self._files:
            loc = self._local_bytes(ws, path)
            if loc is not None:
                self._files[k] = loc.decode("utf-8")
            elif self.git_dir is not None and ws == self.ws:
                self._files[k] = None            # 有书仓检出：书仓里没有就是没有，source_files 的旧登记不算
            else:
                r = _rows(self.cur, "SELECT raw FROM files WHERE ws = ? AND src_path = ?", (ws, path))
                self._files[k] = r[0][0] if r else None
        return self._files[k]

    def has(self, ws: str, path: str) -> bool:
        """中心库 ``ws`` 里有没有这个文件，或以它为目录前缀的文件（模型目录写法）。"""
        if self.raw(ws, path) is not None:
            return True
        if self.git_mode and ws == self.ws:
            if self.git_dir is not None:
                if self._local_bytes(ws, path.rstrip("/")) is not None or (Path(self.git_dir) / path.rstrip("/")).exists():
                    return True
                r = subprocess.run(["git", "-C", str(self.git_dir), "ls-tree", "-r", "--name-only", "HEAD", "--", path.rstrip("/")],
                                   capture_output=True, text=True) if (Path(self.git_dir) / ".git").exists() else None
                return bool(r and r.returncode == 0 and r.stdout.strip())     # 有书仓检出就以它为准
            k2 = path.rstrip("/")
            if _rows(self.cur, "SELECT 1 FROM source_files WHERE ws = ? AND (src_path = ? OR src_path LIKE ?) LIMIT 1",
                     (ws, k2, k2 + "/%")):
                return True
        k = (ws, path.rstrip("/"))
        if k not in self._lists:              # 整理本等语料在 corpus_files 表；目录写法按前缀认
            got: set[str] = set()
            for tbl in ("files", "corpus_files"):
                r = _rows(self.cur, f"SELECT src_path FROM {tbl} WHERE ws = ? AND (src_path = ? OR src_path LIKE ?) LIMIT 1",
                          (ws, k[1], k[1] + "/%"))
                got |= {x[0] for x in r}
                if got:
                    break
            self._lists[k] = got
        return bool(self._lists[k])

    def config_paths(self, ws: str) -> set[str]:
        """中心库 ``ws`` 里 config／models 下的全部文件路径（探针报「找不到」时认「配置里没写、cv 代码缺省引用」的文件，如 glyph_match.stages.pair 缺省的
        config/groups/pair_clf.json；refs_check 只扫配置里写出来的路径，看不到这类）。"""
        k = (ws, "\0config_paths")
        if k not in self._lists:
            got: set[str] = set()
            for pre in ("config/", "models/"):
                got |= {x[0] for x in _rows(self.cur, "SELECT src_path FROM files WHERE ws = ? AND src_path LIKE ? LIMIT 20000", (ws, pre + "%"))}
                if self.git_mode and ws == self.ws:
                    got |= {x[0] for x in _rows(self.cur, "SELECT src_path FROM source_files WHERE ws = ? AND src_path LIKE ? LIMIT 20000", (ws, pre + "%"))}
                    if self.git_dir is not None and (Path(self.git_dir) / pre.rstrip("/")).is_dir():
                        got |= {f.relative_to(self.git_dir).as_posix() for f in (Path(self.git_dir) / pre.rstrip("/")).rglob("*") if f.is_file()}
            self._lists[k] = got
        return self._lists[k]

    def vol_yaml(self, vol: str) -> dict | None:
        import yaml
        r = _rows(self.cur, "SELECT raw FROM books WHERE ws = ? AND book = ?", (self.ws, vol))
        if r:
            raw = r[0][0]
        else:
            raw = self.raw(self.ws, f"books/{vol}.yaml") if self.git_mode else None   # git 模式：册 yaml 在书仓
            if raw is None:
                return None
        d = yaml.safe_load(raw) or {}
        return d if isinstance(d, dict) else {}

    def yaml_file(self, ws: str, path: str) -> dict | None:
        import yaml
        raw = self.raw(ws, path)
        if raw is None:
            return None
        d = yaml.safe_load(raw) or {}
        return d if isinstance(d, dict) else {}

    def json_file(self, ws: str, path: str) -> dict | None:
        raw = self.raw(ws, path)
        return json.loads(raw) if raw else None

    def corpus_files(self) -> dict[str, str]:
        if not hasattr(self, "_cf"):
            # 书库／册层清单的 ws 条目有两处：整理本等在 corpus_files；config/groups/*.json 等小文件在 files（sha 记在 source_files）。
            # 只查前者会把 groups 条目都报「中心库里没有」（殿本 12-20 重落 28 p5 交单预检误拦）
            sf = _rows(self.cur, "SELECT src_path, sha256 FROM source_files WHERE ws = ? AND src_path LIKE 'config/%'", (self.ws,))
            self._cf = dict(sf)
            self._cf.update(_rows(self.cur, "SELECT src_path, sha256 FROM corpus_files WHERE ws = ?", (self.ws,)))
            if self.git_mode and self.git_dir is not None:      # git 模式：书仓现行文件为准（source_files 是迁出时的旧登记），按需取
                self._cf = _RepoShas(self)
        return self._cf


def config_layers(view: CentralView, vol: str) -> tuple[list[tuple[str, dict]], str | None, list[str]]:
    """中心库里这册的配置层（低 → 高）：[(层名, 整层字典)]、组 ws（没有组为 None）、读不到的说明。
    同 cv ``book_config.layers`` 的次序：组 < 基础配置 < 册 yaml（套书缺省 code/defaults.yaml 在书仓，不在这里）。"""
    notes: list[str] = []
    base = view.yaml_file(view.ws, "config/book_defaults.yaml") or {}
    vy = view.vol_yaml(vol)
    if vy is None:
        notes.append(f"中心库 {view.ws} 没有册 {vol} 的 yaml")
        vy = {}
    layers: list[tuple[str, dict]] = []
    gws = None
    g = ((base.get("groups") or {}) if isinstance(base.get("groups"), dict) else {}).get("config")
    if g:
        name, _, ver = str(g).partition("@")
        gws = f"group-{name}"
        gy = view.yaml_file(gws, f"config/group/v{ver.lstrip('v')}.yaml")
        if gy is None:
            notes.append(f"读不到配置组 {g}（中心库 {gws} 的 config/group/v{ver.lstrip('v')}.yaml）：执行机拉库同样拉不到")
        else:
            layers.append((f"组 {g}", gy))
    layers.append(("基础配置", base))
    layers.append(("册 yaml", vy))
    return layers, gws, notes


def volume_groups_check(layers: list[tuple[str, dict]], tree, vol: str, res, ref: str) -> None:
    """册 yaml 写了 ``groups:`` 而目标 cv 不许（cv 0.12.55 起拉库后即报 BookConfigError，#32768/#32769）→ 交单时就拒。
    归哪个组写在 ``config/book_defaults.yaml``；``--override`` 也改不了组。老 cv 静默忽略册 yaml 的 ``groups:``，不拦。"""
    vy = next((ly for name, ly in layers if name == "册 yaml"), None)
    if not isinstance(vy, dict) or "groups" not in vy:
        return
    if "里不许写 groups:".encode() in (tree.blob("open_guji_cv/core/book_config.py") or b""):
        res.problems.append(f"{vol}：中心库 books/{vol}.yaml 里写了 groups:，cv {ref} 不许（归哪个组写在 config/book_defaults.yaml），"
                            "执行机拉库后就会停")


def effective(layers: list[tuple[str, dict]], key: str, overrides: dict | None = None):
    """顶层键的生效值与来源层（单子 book_overrides 最高）。"""
    v, src = None, ""
    for name, ly in layers:
        if isinstance(ly, dict) and key in ly:
            v, src = ly[key], name
    if overrides and key in overrides:
        v, src = overrides[key], "单子 override"
    return v, src


def _int(v):
    try:
        return int(str(v).lstrip("bvck")) if v is not None and not isinstance(v, bool) else None
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- 目标 cv 提交


class CvTree:
    """本机 cv 仓里的某个提交：列文件、读文件 sha、读登记表（不检出）。"""

    def __init__(self, repo: Path, commit: str):
        self.repo, self.commit = Path(repo), commit

    def _git(self, *args, data: bytes | None = None) -> bytes | None:
        from ..util import vcs
        try:
            r = vcs.git(self.repo, *args, check=False, text=False, input=data, timeout=300)
        except Exception:  # noqa: BLE001
            return None
        return r.stdout if r.returncode == 0 else None

    @property
    def paths(self) -> set[str]:
        if not hasattr(self, "_paths"):
            out = self._git("ls-tree", "-r", "--name-only", "--full-tree", self.commit)
            self._paths = set(out.decode("utf-8", "surrogateescape").splitlines()) if out else set()
        return self._paths

    def has(self, path: str) -> bool:
        p = path.rstrip("/")
        return p in self.paths or any(x.startswith(p + "/") for x in self.paths)

    def blob(self, path: str) -> bytes | None:
        return self._git("cat-file", "blob", f"{self.commit}:{path}")

    def registry_paths(self) -> set[str]:
        """模型登记表与语料登记表里的路径（执行机准备时按登记从 R2 取回）。"""
        if not hasattr(self, "_reg"):
            out: set[str] = set()
            for rel in ("config/model-registry.json", "config/corpus-registry.json"):
                raw = self.blob(rel)
                try:
                    items = json.loads(raw).get("items", []) if raw else []
                except ValueError:
                    items = []
                out |= {str(it["path"]) for it in items if isinstance(it, dict) and it.get("path")}
            self._reg = out
        return self._reg

    def registered(self, path: str) -> bool:
        p = path.rstrip("/")
        return any(r == p or r.startswith(p + "/") for r in self.registry_paths())

    def corpus_files(self) -> dict[str, str]:
        from ..ops.corpus_repo_drift import ItemsUnreadable, _ref_files
        if not hasattr(self, "_cf"):
            self.items_unreadable = False
            try:
                self._cf = _ref_files(self.repo, self.commit, strict=True)
            except ItemsUnreadable:
                self._cf, self.items_unreadable = {}, True      # 读不出目标自己的 ITEMS：不报缺文件，提示升本机 cv
        return self._cf


def _near_hint(bad: list[str]) -> str:
    from ..ops.corpus_repo_drift import near_hint
    return near_hint(bad)


@lru_cache(maxsize=8)
def _tree(repo: str, commit: str) -> CvTree:
    """同一进程（submit-round 逐册交）同一提交只列一次树、读一次语料文件。"""
    return CvTree(Path(repo), commit)


def local_cv_repo() -> Path | None:
    try:
        from .._cv import core_corpus_pin_REPO_ROOT as root
    except Exception:  # noqa: BLE001
        return None
    root = Path(root)
    return root if (root / ".git").exists() else None


@lru_cache(maxsize=8)
def ensure_commit(repo: str, commit: str) -> bool:
    """本机 cv 仓有这个提交；没有就按提交号浅取一次（GitHub 认按 sha 取）。"""
    from ..util import vcs

    def have() -> bool:
        r = vcs.git(repo, "cat-file", "-e", f"{commit}^{{commit}}", check=False, timeout=60)
        return r.returncode == 0
    if have():
        return True
    # 全量克隆按 sha 取要连祖先一起取：--depth 1 会把整个仓标成浅克隆，之后 seg_fix_check 的 merge-base 在目标提交处断掉，
    # 修复明明是祖先也判「不含」（12-17 三国志线交 v0.11.26 被拒：4cb9af5/db0a0ff/9fd4508a 都在 v0.11.26 祖先里；CV0）
    if _shallow(repo):
        vcs.git(repo, "fetch", "-q", "--depth", "1", "origin", commit, check=False, timeout=600)
    else:
        vcs.git(repo, "fetch", "-q", "origin", commit, check=False, timeout=600)
    return have()


def _shallow(repo) -> bool:
    from ..util import vcs
    return vcs.git(repo, "rev-parse", "--is-shallow-repository", check=False, timeout=60).stdout.strip() == "true"


# ---------------------------------------------------------------- 0. 切分修复版本下限

#: 重跑要含的切分修复（GM2 12-16，GUJI-793「文渊阁重跑单交单前切分预检」）：(提交前缀, 说明, 适用配置组)。
#: 单子 steps 区间含 row_segment 且册在适用组里，目标 cv 提交必须以这些提交为祖先，否则重跑出的切分仍带已知问题——
#: 整批白跑、待审切分类不降（CV2 GUJI-792；总计划 A2.1 / A2.3 / A2.5）。新修复发版后往这里加一行。
SEG_FIXES: list[tuple[str, str, str]] = [
    ("4cb9af5", "列尾版框带被当成末格（row_segment 的 frame_edge 开臂；v0.11.15 起）", "wenyuange"),
    ("db0a0ff", "列尾版框带成末格的补修（v0.11.15 起）", "wenyuange"),
    ("9fd4508a", "夹注列 ALIGN 误报（seg check；v0.11.15 前后）", "wenyuange"),
]
#: 各组切分修复的「含这些修复的最早 cv 版本 tag」：发版时修复常是 cherry-pick（哈希不同、内容等价，12-16 v0.11.16 误报），
#: 目标 cv 含该 tag 即视为修复齐；不含才逐个按提交哈希核（没发版的 dev 提交）。
SEG_MIN_TAG = {"wenyuange": "v0.11.15"}
#: 各修复的内容标志（文件, 代码里的名字）：rc 分支摘来的修复 sha 与 dev 不同，按祖先认会误拒，按内容认（12-22，同补锚）。
#: 标志在目标 cv 的这个文件里就算带；没有再按 tag／祖先认。新修复往 SEG_FIXES 加一行时，有可认的名字就在这里加一行。
SEG_MARKERS: dict[str, tuple[str, bytes]] = {
    "4cb9af5": ("open_guji_cv/seg/profile.py", b"frame_edge_rules"),
    "db0a0ff": ("open_guji_cv/seg/profile.py", b"end_band_clamp"),
    "9fd4508a": ("open_guji_cv/eval/seg_screen.py", b"jiazhu_ref_mismatch"),
}
_PRE_SEG_STEPS = ("border_detect", "border_detect_gate", "column_gate", "cell_shrink", "row_segment")


def _spans_row_segment(spec: dict) -> bool:
    st = spec.get("steps") or {}
    frm, to = st.get("from"), st.get("to")
    if frm and frm not in _PRE_SEG_STEPS:
        return False
    if to and to in _PRE_SEG_STEPS and _PRE_SEG_STEPS.index(to) < _PRE_SEG_STEPS.index("row_segment"):
        return False
    return True


def _is_ancestor(repo: Path, fix: str, commit: str) -> bool | None:
    """fix（提交号或 tag）是 commit 的祖先？None＝本机认不出 fix，或本机是浅克隆、历史不够判（只提示，不拦）。"""
    from ..util import vcs
    try:
        def have() -> bool:
            return vcs.git(repo, "cat-file", "-e", f"{fix}^{{commit}}", check=False, timeout=60).returncode == 0
        if not have():
            if re.fullmatch(r"v\d+(\.\d+)*", fix):
                vcs.git(repo, "fetch", "-q", "origin", f"refs/tags/{fix}:refs/tags/{fix}", check=False, timeout=600)
            else:
                vcs.git(repo, "fetch", "-q", "--depth", "1", "origin", fix, check=False, timeout=600)
            if not have():
                return None
        def anc() -> bool:
            return vcs.git(repo, "merge-base", "--is-ancestor", fix, commit, check=False, timeout=120).returncode == 0
        if anc():
            return True
        if _shallow(repo):
            # 浅克隆（多半是旧版 ensure_commit 按 --depth 1 取过目标提交）：补全历史再判一次，补不全才只提示（CV0 12-17）
            vcs.git(repo, "fetch", "-q", "--unshallow", "origin", check=False, timeout=900)
            if anc():
                return True
            return None if _shallow(repo) else False
        return False
    except Exception:  # noqa: BLE001
        return None


def seg_fix_check(repo: Path, commit: str, ref: str, vol: str, gws: str | None, spec: dict, res: GateResult, tree: "CvTree | None" = None) -> None:
    if not gws or not _spans_row_segment(spec):
        return
    group = gws.removeprefix("group-")
    todo = [f for f in SEG_FIXES if f[2] == group]
    if not todo:
        return
    tag = SEG_MIN_TAG.get(group)
    if tag and _is_ancestor(repo, tag, commit):
        res.checked.append(f"切分修复齐（含 cv {tag}）")
        return
    missing = []
    for fix, desc, _g in todo:
        mk = SEG_MARKERS.get(fix)
        if mk and tree is not None:
            blob = tree.blob(mk[0])
            if blob is not None and mk[1] in blob:
                continue                                   # 按内容认：摘来的修复也算带
        r = _is_ancestor(repo, fix, commit)
        if r is None:
            res.warnings.append(f"本机认不出切分修复提交 {fix}（{desc}），没核目标 cv {ref} 含不含")
        elif not r:
            missing.append(f"{fix} {desc}")
    if missing and os.environ.get("GUJI_SEG_FIX_WAIVE") == "1":
        res.warnings.append(f"{vol}：目标 cv {ref} 不含 {group} 组的切分修复（已豁免 --waive-seg-fix）：" + "；".join(missing))
    elif missing:
        res.problems.append(f"{vol}：目标 cv {ref} 不含 {group} 组已知的切分修复，从 row_segment 起重跑切分仍带这些问题：" + "；".join(missing)
                            + "（换含修复的 cv 版，如 ≥ v0.11.15；新修复带来别的回退、确要用旧 cv 交加 --waive-seg-fix；其余预检也不要加 --no-precheck）")
    else:
        res.checked.append("切分修复齐")


# ---------------------------------------------------------------- 0c. 底包预检误判（cv base_check 切片）

#: base_check 误判修复的内容标志（cv dev 28bf789d9／57084d51，12-23；v0.12.20 起带）：切片含「本步之前的全部步」
BASE_CHECK_FIX_MARKERS = (b"order_all", b"slice_steps")
_BASE_GATE_UPSTREAM = ("border_detect", "border_detect_gate")


def base_check_bug_check(tree, ref: str, spec: dict, vol: str, res: GateResult) -> None:
    """目标 cv 带 base_check（v0.12.18 起）却没带切片修复，又从 border_detect_gate 之后的步起跑：执行机的底包预检会把整册底包判成
    「上游产物变了」而失败（出口闸 border_detect_gate 的可选上游 page_survey 被切掉、指纹变了；12-23 汉书 #31349／#31352 等，
    #31403／#31414）。按内容认（文件里有没有 order_all／slice_steps），不按 sha。cv 带修复的正式版发出后这条可以去掉。"""
    frm = (spec.get("steps") or {}).get("from")
    if not frm or frm in _BASE_GATE_UPSTREAM or tree is None:
        return
    blob = tree.blob("open_guji_cv/base_check.py")
    if blob is None or any(m in blob for m in BASE_CHECK_FIX_MARKERS):
        return                                   # 这个 cv 没有 base_check（预检自己会跳过），或已带修复
    res.problems.append(
        f"{vol}：目标 cv {ref} 的底包预检（base_check）有已知误判——从 {frm} 起跑要铺底包，执行机上会把整册底包判成「上游产物变了」而失败。"
        f"换带修复的 cv（dev 含 28bf789d／57084d51，或之后的正式版），或从 border_detect 起、不带底包交")


# ---------------------------------------------------------------- 0b. 网站票补锚（页表修订闸）

#: 补锚修复的内容标志：cv 里有这个函数就是带了补锚（rc 分支摘来的提交 sha 与 dev 上不同，不能按 sha 认，12-22 #30938／#30939 误拒）
REV_ANCHOR_MARKER = ("open_guji_cv/core/decision_rows.py", b"_stamp_web_rev")
#: 退一步：认不出标志文件时，目标 cv 版本不低于它（rc/v0.12.16 补锚小版）就当带了
REV_ANCHOR_MIN = (0, 12, 16)


def has_rev_anchor(tree: "CvTree | None", ref: str | None, commit: str | None) -> tuple[bool | None, str]:
    """目标 cv 带不带补锚修复，按内容认：→（True/False/None＝认不出, 依据）。
    ①标志函数在 `core/decision_rows.py` 里 → 带；②标志文件读得到却没有标志：版本 ≥ 0.12.16 仍算带（函数可能改过名），更旧才算不带；
    ③标志文件读不到（旧 cv 没有这个文件、或没有本机 cv 仓）：版本 ≥ 0.12.16 算带，更旧或认不出版本 → 认不出。"""
    from . import submit_light as SL
    path, needle = REV_ANCHOR_MARKER
    blob = tree.blob(path) if tree is not None else None
    ver = SL.cv_tuple(ref) or SL.cv_tuple(SL._cv_tag(ref, commit))
    if blob is not None and needle in blob:
        return True, f"cv 里有 {needle.decode()}"
    if ver and ver >= REV_ANCHOR_MIN:
        return True, f"cv 版本 {'.'.join(map(str, ver))} ≥ 0.12.16"
    if blob is not None:
        return False, "cv 的 decision_rows 里没有补锚函数，版本也低于 0.12.16"
    return (False, f"cv 版本 {'.'.join(map(str, ver))} 低于 0.12.16，且读不到 decision_rows") if ver else (None, "读不到 decision_rows，也认不出 cv 版本")


_BEFORE_DECIDE = _PRE_SEG_STEPS + ("column_warp", "column_band", "column_end", "column_geometry", "page_survey", "invert_detect",
                                   "seal_detect", "glyph_match")


def _reaches_decide(spec: dict) -> bool:
    """单子的步区间含定字收尾（char_decide）：从更早的步起跑也算（#30778 是 border_detect→尾）；只跑到更早的步为止才不算。"""
    to = (spec.get("steps") or {}).get("to")
    return not (to and to in _BEFORE_DECIDE)


def central_no_rev_n(ws: str, vol: str) -> int | None:
    """中心库决定表里该册人裁行中，锚里（extra._ev.target.anchor）没有 source_rev 的条数；按 ws＋册分页读（索引），问不到 → None。"""
    try:
        from ..decisions_client import DecisionsClient
        dc, n, seq = DecisionsClient(), 0, 0
        while True:
            rows, seq, more = dc.rows_page(str(ws), since_seq=seq, level="human", book=str(vol), cache=True)
            for r in rows:
                an = ((((r.get("extra") or {}).get("_ev") or {}).get("target") or {}).get("anchor") or {})
                if an.get("source_rev") is None:
                    n += 1
            if not more:
                return n
    except BaseException:  # noqa: BLE001
        return None


def rev_anchor_check(tree, commit: str, ref: str, vol: str, spec: dict, res: GateResult,
                     view: CentralView | None = None, vol_yaml: dict | None = None) -> None:
    """册 yaml 写了 source_rev、本册有锚里没 source_rev 的人裁（网站票），而目标 cv 不含补锚修复 → 拒。交单时现查，对所有书生效；
    补锚按内容认（`has_rev_anchor`），不按 sha；查不到只警告不拦。"""
    if view is None or not _reaches_decide(spec) or (vol_yaml or {}).get("source_rev") is None:
        return
    ok, why = has_rev_anchor(tree, ref, commit)
    if ok is None:
        res.warnings.append(f"{vol}：认不出目标 cv {ref} 带不带网站票补锚修复（{why}），册 yaml 写了 source_rev，本册网站票可能被页表修订闸丢")
        return
    if ok:
        res.checked.append(f"网站票补锚修复齐（{why}）")
        return
    n = central_no_rev_n(view.ws, vol)
    if n is None:
        res.warnings.append(f"{vol}：册 yaml 写了 source_rev，目标 cv {ref} 不含补锚修复，问不到中心库有几条人裁没带 source_rev（没核，不拦）")
    elif n == 0:
        res.checked.append("本册人裁都带 source_rev，补锚不影响")
    elif _waive_on("rev_anchor_waive"):
        res.warnings.append(f"{vol}：目标 cv {ref} 不含补锚修复（{why}），本册至少 {n} 条人裁会被页表修订闸丢（已豁免 --waive rev_anchor_waive）")
    else:
        res.problems.append(f"{vol}：目标 cv {ref} 不含网站票补锚修复（{why}）：本册至少有 {n} 条人裁锚里没 source_rev（按决定表信封估的下限，闸实际丢的更多，康熙 03 估 43、实丢 185），会被页表修订闸整批丢，"
                            "单子成功但人裁不生效（12-22 康熙 03 #30766／#30778 各丢 178／185 条）。换含修复的 cv（≥ v0.12.16 或 rc/v0.12.16 补锚小版）；"
                            "确要先跑（不看人裁结果）加 --waive rev_anchor_waive=<理由> --ticket <号>，别用 --no-precheck（会连别的预检一起跳过）")


# ---------------------------------------------------------------- 1. 语料钉


def reslope_check(spec: dict, ref: str, layers, extra, vol: str, res: GateResult) -> None:
    """cv v0.12.17 的 border_detect.bottom_bar_reslope 缺省开会丢正文（全上古文 001 有 5 页 12 列末字被切掉），v0.12.18 改回缺省关（CV0 12-23）。
    目标 cv 是 0.12.17、本单会重跑 border_detect、而册配置／单子都没把它写成 false → 提醒（只提醒，不拦）。"""
    m = re.match(r"v?(\d+)\.(\d+)\.(\d+)", str(ref or ""))
    if not m or tuple(int(x) for x in m.groups()) != (0, 12, 17):
        return
    st = spec.get("steps") or {}
    if st.get("from") and st["from"] not in ("layout", "page_split", "border_detect"):
        return
    to = st.get("to")
    if to and to in ("layout", "page_split"):
        return
    off = False
    for _n, ly in list(layers) + [(n, {"params": (y.get("params") if n == "单子 override" else y)}) for n, y in extra]:
        bd = (((ly or {}).get("params") or {}).get("border_detect") if isinstance(ly, dict) else None) or {}
        if isinstance(bd, dict) and "bottom_bar_reslope" in bd:
            off = bd["bottom_bar_reslope"] is False
    if not off:
        res.warnings.append(f"{vol}：目标 cv {ref} 的 border_detect.bottom_bar_reslope 缺省开，会把列末字切掉（全上古文 001 有 5 页 12 列）：册配置或单子 params 先写 "
                            f"params.border_detect.bottom_bar_reslope: false，或等 0.12.18（缺省已改回关）；不写也能交，只提醒")


#: border_detect.vline_overrides 每页列表元素可写 [x_上, x_下] 两点的第一个 cv 版本（CV 12-24 说 v0.12.25；以实际发版为准，发了再核）
VLINE_PAIR_MIN = (0, 12, 25)


def vline_pair_check(spec: dict, ref: str, commit: str, layers, extra, vol: str, res: GateResult) -> None:
    """册 yaml／单子里 vline_overrides 用了两点写法（元素是 [x_上, x_下]），而目标 cv 低于认这种写法的版本：旧 cv 把它当单个数字，
    要么报错要么取错线。只在本单会重跑 border_detect 时拦（从后面步起跑不读这个键）。"""
    st = spec.get("steps") or {}
    if st.get("from") and st["from"] not in ("layout", "page_split", "border_detect"):
        return
    from . import submit_light as SL
    ver = SL.cv_tuple(ref) or SL.cv_tuple(SL._cv_tag(ref, commit))
    if ver and ver >= VLINE_PAIR_MIN:
        return
    for n, ly in list(layers) + [(n, {"params": (y.get("params") if n == "单子 override" else y)}) for n, y in extra]:
        bd = (((ly or {}).get("params") or {}).get("border_detect") if isinstance(ly, dict) else None) or {}
        vo = bd.get("vline_overrides") if isinstance(bd, dict) else None
        if not isinstance(vo, dict):
            continue
        pages = sorted(str(k) for k, v in vo.items() if isinstance(v, (list, tuple)) and any(isinstance(e, (list, tuple)) for e in v))
        if pages:
            vtxt = ".".join(map(str, ver)) if ver else "认不出版本"
            res.problems.append(
                f"{vol}：{n} 的 border_detect.vline_overrides 用了两点写法 [x_上, x_下]（页 {','.join(pages[:6])}{'…' if len(pages) > 6 else ''}），"
                f"目标 cv {ref}（{vtxt}）低于 {'.'.join(map(str, VLINE_PAIR_MIN))}，旧版本不认两点、会当单个数字读错线；"
                f"换 ≥{'.'.join(map(str, VLINE_PAIR_MIN))} 的 cv，或把这几页改回单个数字")
            return


_EARLY_PM = ("layout", "page_split", "border_detect", "row_segment")


def pagemap_check(spec: dict, layers, extra, vol: str, res: GateResult) -> None:
    """册配置开了 row_segment.page_map: strict（自动配页）、而本单只交很少几页（<3）并要重跑 row_segment：自动配页要拿前后页的列窗口
    对齐参照文本，只交一页容易配不上（12-23 CV0：全唐文 104 p132 单页补跑 0/1 失败，要带前后页）。只提醒、不拦、不自动补页——
    自动带上的页不改它们的产物和编号，这一点现在没有 cv 选项能保证，做不到就不替人加页。"""
    pg = str(spec.get("pages") or "all")
    if pg == "all":
        return
    from ..ops.pack_pages import parse_allow
    pages = parse_allow(pg)
    if not pages or len(pages) >= 3:
        return
    st = spec.get("steps") or {}
    if st.get("from") and st["from"] not in _EARLY_PM:
        return
    pm = None
    for _n, ly in list(layers) + [(n, {"params": (y.get("params") if n == "单子 override" else y)}) for n, y in extra]:
        rs = (((ly or {}).get("params") or {}).get("row_segment") if isinstance(ly, dict) else None) or {}
        if isinstance(rs, dict) and "page_map" in rs:
            pm = rs["page_map"]
    if pm != "strict":
        return
    lo, hi = min(pages), max(pages)
    res.warnings.append(f"{vol}：册配置 row_segment.page_map 是 strict（自动配页），本单只交 {len(pages)} 页（{pg}）要重跑 row_segment；"
                        f"自动配页要用前后页的列窗口对齐参照文本，单页容易 0/1 配不上而失败。建议 pages 带上前后各 2 页（如 {max(1, lo - 2)}-{hi + 2}）；"
                        f"多带的页会被重跑、产物和编号可能变，要不动它们就得等 cv 出「只配页不重切」的选项（没有）")


from .spec import STEP_NEEDS  # noqa: E402


def needs_deps_for(spec: dict, layout: str | None) -> list[str]:
    """本单区间（steps.from→to）里会跑到的步需要哪些包。自由版式缺省管线链里才有 line_ocr；从 glyph_match 等后面步起跑的不需要。"""
    from ..recompute.triggers import step_order
    pipe = str(spec.get("pipeline") or "guji_default")
    if "@" not in pipe and layout and pipe == "guji_default":
        pipe = f"guji_default@{layout}"
    order = list(step_order(pipe))
    st = spec.get("steps") or {}
    lo = order.index(st["from"]) if st.get("from") in order else 0
    hi = order.index(st["to"]) if st.get("to") in order else len(order) - 1
    out: list[str] = []
    for step in order[lo:hi + 1]:
        for pkg in STEP_NEEDS.get(step, ()):
            if pkg not in out:
                out.append(pkg)
    return out


def needs_check(spec: dict, layers, ov: dict, vol: str, res: GateResult) -> None:
    """把会跑的步要的包写进 spec.needs_deps（不进 spec_hash）；机器表里没有一台装了就告警（12-23 #31341 字貫自由版式 line_ocr：执行机没装 paddleocr）。"""
    lay, _src = effective(layers, "layout", ov)
    try:
        from .._cv import seg_set_mod
        pl = seg_set_mod.split_ref(spec.get("pipeline"))[1]
    except Exception:  # noqa: BLE001
        pl = None
    try:
        need = needs_deps_for(spec, pl or lay)
    except Exception:  # noqa: BLE001 —— 步序读不到就不加（不拦）
        return
    if not need:
        spec.pop("needs_deps", None)
        return
    spec["needs_deps"] = need
    have = machines_with_deps(need)
    if have is not None and not have:
        res.warnings.append(
            f"{vol}：这单要跑 {'、'.join(s for s, p in STEP_NEEDS.items() if set(p) & set(need))}，需要装了 {'、'.join(need)} 的执行机，"
            f"任务库机器表里一台都没有（没记录的按没有算）：交了也会一直排队。先装好一台，或从识字步（glyph_match）起交")


def machines_with_deps(need: list[str]):
    """机器表 ml_deps 里装了全部 need 的机器名；读不到机器表返回 None。ml_deps 形如 torch=2.1,paddleocr=-（- 或缺＝没装）。"""
    try:
        from .store import connect
        conn = connect()
        rows = conn.q("SELECT id, ml_deps FROM machine WHERE ml_deps IS NOT NULL", [])
    except Exception:  # noqa: BLE001
        return None
    out = []
    for r in rows:
        d = dict(kv.split("=", 1) for kv in str(r["ml_deps"]).split(",") if "=" in kv)
        if all(d.get(p, "-") not in ("-", "", "?") for p in need):
            out.append(r["id"])
    return out


def layout_check(spec: dict, layers, ov: dict, vol: str, res: GateResult) -> None:
    """交单的 --pipeline（旧链 id 或 guji_default@版式）定的版式，和册配置的版式不一致：拒交（12-23 CV0：拿 keben_body_v2 交字貫 vol01，
    册配置 layout: free 被静默盖掉，走了 grid 链，有的页报错、有的页悄悄切错）。缺省管线就是 keben_body_v2，所以不写 --pipeline 的单也会撞。
    册配置没明写 layout、只靠旧 `pipeline:`／seg_set 推出的版式：只告警不拒。确要覆盖：--waive-layout "理由"（记进单子 waivers）。"""
    try:
        from .. import _cv
        SEG_SET_LAYOUT, split_ref = _cv.seg_set_mod.SEG_SET_LAYOUT, _cv.seg_set_mod.split_ref
        _base, pl = split_ref(spec.get("pipeline"))
    except Exception:  # noqa: BLE001 —— 管线引用不认得由别处报
        return
    if pl is None:
        return
    lay, lsrc = effective(layers, "layout", ov)
    derived = None
    if not lay:
        for key in ("pipeline", "seg_set"):
            v, vsrc = effective(layers, key, ov)
            if not v:
                continue
            try:
                derived = split_ref(v)[1] if key == "pipeline" else SEG_SET_LAYOUT.get(str(v))
            except Exception:  # noqa: BLE001
                derived = None
            if derived:
                lsrc = f"{vsrc} 的 {key}: {v}"
                break
    book_lay = lay or derived
    if not book_lay or book_lay == pl:
        return
    msg = (f"{vol}：--pipeline {spec.get('pipeline')}（缺省也是它）定的版式是 {pl}，而册配置{'写的' if lay else '推出的'}版式是 {book_lay}（{lsrc}）："
           f"两边不一致，册配置会被静默盖掉、走错链。改成 --pipeline guji_default（版式取册配置）或 guji_default@{book_lay}；"
           f"确要用 {pl} 版式跑，加 --waive-layout \"理由\"")
    w = (spec.get("waivers") or {}).get("layout")
    if w:
        res.warnings.append(msg + f"。已放行：{w.get('why')}（{w.get('by')}）")
    elif lay:
        res.problems.append(msg)
    else:
        res.warnings.append(msg + "。（册配置没明写 layout，只告警；建议在册配置写 layout:）")


#: 某个 cv 版本起要求的语料底库下限（CV0：v0.12.32 配 b48，v0.12.34 配 b49）；底库低于它，执行机语料对不上，交单就拦
CV_BASE_FLOOR = {(0, 12, 32): 48, (0, 12, 34): 49}
#: 不能用的 cv 版本 → 该换的版本（v0.12.31 没有配套底库）
CV_SKIP = {(0, 12, 31): "v0.12.32", (0, 12, 34): "v0.12.35"}


def cv_base_floor_check(ref: str, commit: str, g, vol: str, n, res: GateResult) -> None:
    """目标 cv 版本对底库的硬要求：v0.12.31 直接提示换 v0.12.32；≥v0.12.32 而册的语料钉指向的底库 < b48，给一句明白的报错（而不是等执行机报 CorpusDrift）。
    认不出 cv 版本（只有提交号）就不核——其余对版由逐文件 sha 比对兜底。"""
    from . import submit_light as SL
    ver = SL.cv_tuple(ref) or SL.cv_tuple(SL._cv_tag(ref, commit))
    if not ver:
        return
    vtxt = ".".join(map(str, ver))
    if ver in CV_SKIP:
        res.problems.append(f"{vol}：目标 cv {vtxt} 不能用它交单（v0.12.31 没有配套语料底库；v0.12.34 夹注读序有错，CV0 12-25）；换 {CV_SKIP[ver]}（并把册的语料钉改到配套底库）")
        return
    need = [b for v, b in CV_BASE_FLOOR.items() if ver >= v]
    if need and g is not None and g < max(need):
        fv = ".".join(map(str, max(v for v in CV_BASE_FLOOR if ver >= v)))
        res.problems.append(
            f"{vol}：目标 cv {vtxt} 要配语料底库 ≥b{max(need)}（v{fv} 起），而册的语料总号 {n} 指的是底库 b{g}：执行机起跑会语料对不上（CorpusDrift）。"
            f"先 guji db pull --force 拿到 b{max(need)}，guji corpus pin --vol {vol} --global-ver {max(need)} 并改册 yaml corpus、推库；或换一个与 b{g} 对版的 cv")


def corpus_check(view: CentralView, tree: CvTree, vol: str, layers, overrides: dict, res: GateResult, ref: str = "") -> None:
    n_raw, src = effective(layers, "corpus", overrides)
    dev, _ = effective(layers, "corpus_dev", overrides)
    n = _int(n_raw)
    if n is None:
        return
    if dev:
        res.warnings.append(f"{vol}：corpus_dev: true，语料钉不核（cv 同样跳过校验）")
        return
    res.checked.append(f"语料 corpus {n}（{src}）")
    led = view.json_file(view.ws, f"config/corpus-pack/pins/{vol}.json")
    rows = (led or {}).get("rows") or []
    if view.git_mode and view.git_dir is None and not rows:
        # 钉子账在书仓里、D1 已迁走（source_files 只有 sha）：别退回「总号＝书库版本」的旧做法（晋书 12、宋书 15 因此被误拦）
        res.warnings.append(f"{vol}：书仓为真源（git 模式）而本机没有书仓检出、交单端也没取到书仓，钉子账读不到，语料钉（总号 {n}）没核；"
                            "在书仓里交单（GUJI_WORKSPACE 指书仓）可核全")
        return
    if rows:
        row = next((r for r in rows if _int(r.get("n")) == n), None)
        if row is None:
            res.problems.append(f"{vol}：钉子账里没有总号 {n}（有 {[r.get('n') for r in rows]}）：先 guji corpus pin --vol {vol} 登上并推库")
            return
        g, b, v = _int(row.get("global")), _int(row.get("book")), _int(row.get("vol"))
    else:                                       # 没有钉子账：旧做法，N 就是书库版本、底库取它清单里写的 base
        b, v = n, None
        bm = view.json_file(view.ws, f"config/corpus-pack/v{n}/manifest.json")
        g = _int((bm or {}).get("base"))
    from .._cv import _not_corpus
    cv_base_floor_check(ref, tree.commit, g, vol, n, res)
    # 底库：随 cv 仓走的条目对目标 cv 提交
    if g is not None:
        man = view.json_file("corpus-base", f"config/corpus-base/b{g}/manifest.json")
        if man is None:
            res.problems.append(f"{vol}：语料总号 {n} 指底库 b{g}，中心库 corpus-base 里没有它的清单")
        else:
            want = {it["path"]: it["sha256"] for it in man.get("items", [])
                    if it.get("root") == "repo" and not _not_corpus("repo", it["path"])}
            have = tree.corpus_files()
            if want and not have and getattr(tree, "items_unreadable", False):
                res.warnings.append(f"{vol}：本机 cv 旧于目标版本（读不出目标 {tree.commit[:10]} 的语料清单 ITEMS），底库 b{g} 没核；先把本机 cv 升到目标版本再交")
            elif want and not have:
                res.warnings.append(f"{vol}：读不出目标 cv {tree.commit[:10]} 的仓内语料文件，底库 b{g} 没核")
            else:
                changed = sorted(p for p, s in want.items() if p in have and have[p] != s)
                missing = sorted(p for p in want if p not in have)
                if changed or missing:
                    bad = changed + missing
                    res.problems.append(
                        f"{vol}：语料总号 {n}（底库 b{g}）与目标 cv {tree.commit[:10]} 的仓内语料文件对不上"
                        f"（改了 {len(changed)}、缺 {len(missing)}：{'、'.join(bad[:6])}{' …' if len(bad) > 6 else ''}），"
                        f"{_near_hint(bad)}执行机起跑必撞 CorpusDrift。先 guji db pull --force 拿到与这版 cv 对应的新底库，"
                        f"guji corpus pin --vol {vol} --global-ver <新底库号> 并改册 yaml corpus、推库；或换一个与 b{g} 对版的 cv")
    # 书库／册层：工作区条目对中心库现行文件
    cur = view.corpus_files()
    mans = []
    if b is not None:
        mans.append(f"config/corpus-pack/v{b}/manifest.json")
    if v is not None:
        mans.append(f"config/corpus-pack/vol/{vol}/v{v}/manifest.json")
    bad = []
    for mp in mans:
        m = view.json_file(view.ws, mp)
        if m is None:
            if view.registered(view.ws, mp):       # git 模式、本机没有书仓：清单在 source_files 登记着，内容读不到，不误拦
                res.warnings.append(f"{vol}：书仓为真源（git 模式）而本机没有书仓检出，清单 {mp} 只认得登记在库，条目没逐个核；"
                                    "在书仓里交单（GUJI_WORKSPACE 指书仓）可核全")
                continue
            bad.append(f"读不到 {mp}")
            continue
        for it in m.get("items") or []:
            if it.get("root", "ws") != "ws":
                continue
            c = cur.get(it.get("path"))
            if c is None:
                bad.append(f"{it.get('path')} 中心库里没有")
            elif c != it.get("sha256"):
                bad.append(f"{it.get('path')} 已改")
    if bad:
        res.problems.append(f"{vol}：语料总号 {n} 的书库／册层清单与中心库现行文件不符（{'；'.join(bad[:5])}{' …' if len(bad) > 5 else ''}）："
                            f"要书线 guji corpus build 出新版本、pin 改钉后推库")


# ---------------------------------------------------------------- 2. 配置引用的文件


def iter_paths(obj, where: str = ""):
    """配置里所有像相对路径的字符串：(位置, 路径)。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from iter_paths(v, f"{where}.{k}" if where else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from iter_paths(v, f"{where}[{i}]")
    elif isinstance(obj, str) and _PATH_RE.match(obj.strip()):
        yield where, obj.strip()


def resolvable(path: str, tree: CvTree, view: CentralView, gws: str | None) -> str | None:
    """能在哪儿找到：仓内／登记表／中心库数据目录；都没有回 None。"""
    if tree.has(path):
        return "cv 仓内"
    if tree.registered(path):
        return "cv 登记表（执行机从 R2 取回）"
    for ws in (view.ws, gws, "corpus-base"):
        if ws and view.has(ws, path):
            return f"中心库 {ws}"
    return None


def refs_check(view: CentralView, tree: CvTree, gws: str | None, vol: str, layers, extra: list[tuple[str, dict]],
               res: GateResult) -> dict[str, str]:
    """返回 {路径: 找到的地方}（探针分类用）。"""
    found: dict[str, str] = {}
    seen: set[str] = set()
    n = 0
    for name, ly in [*layers, *extra]:
        for where, p in iter_paths((ly or {}).get("params") if name != "单子 params" else ly):
            n += 1
            if p in seen:
                continue
            seen.add(p)
            at = resolvable(p, tree, view, gws)
            if at:
                found[p] = at
            elif p.startswith("models/"):         # 模型只随 cv 走（仓内或登记表）：目标 cv 没有就一定取不回
                res.problems.append(f"{vol}：{name} 的 {where} 引用 {p}，目标 cv {tree.commit[:10]} 的仓内、模型登记表里都没有："
                                    f"执行机准备时取不回，开跑报找不到（组配置要求更高 cv 时多半是这条，换满足组要求的 cv 正式版）")
            else:                                 # config/、corpus/ 也可能在书仓 git 里（中心库之外），只提示
                res.warnings.append(f"{vol}：{name} 的 {where} 引用 {p}，目标 cv 仓内／登记表、中心库数据目录都没找到"
                                    f"（若在书仓 git 里可忽略；否则开跑会报找不到）")
    if n:
        res.checked.append(f"配置引用文件 {len(seen)} 个")
    return found


# ---------------------------------------------------------------- 3. 用目标 cv 解析参数

PROBE = r'''
import json, os, sys
inp = json.load(sys.stdin)
import open_guji_cv
out = {"cv_file": open_guji_cv.__file__, "errors": {}, "unknown_steps": [], "unknown_keys": {}, "n": 0}
try:
    from open_guji_cv.core.book_config import merge
    from open_guji_cv.core.pipeline import rehome_params
    from open_guji_cv.core.step import STEPS
    import open_guji_cv.steps  # noqa: F401  注册各步
except Exception as e:
    out["fatal"] = f"{type(e).__name__}: {e}"
    print("@@PROBE@@" + json.dumps(out, ensure_ascii=False)); sys.exit(0)
try:    # 收尾步新旧键（seed_admit／char_decide）每层先各自并成现在生效的名字再叠，同 cv 自己合层（book_config._fold_admit_layer）；老 cv 没有这个函数就不折叠
    from open_guji_cv.core.decide_names import fold_admit_params
except Exception:
    fold_admit_params = lambda p: p
eff = {}
try:
    for name, ly in inp["layers"]:
        eff = merge(eff, {"params": fold_admit_params(ly or {})})
    params = rehome_params(eff.get("params") or {})
    for sid, kv in rehome_params(fold_admit_params(inp.get("overrides") or {})).items():
        tgt = params.setdefault(sid, {})
        for k, v in kv.items():
            if v is None: tgt.pop(k, None)
            else: tgt[k] = v
except Exception as e:
    out["errors"]["(合层)"] = f"{type(e).__name__}: {e}"
    params = {}
for sid, kv in params.items():
    if sid not in STEPS:
        out["unknown_steps"].append(sid); continue
    cls = STEPS[sid].spec.params
    if cls is None or not isinstance(kv, dict):
        continue
    kv = {k: v for k, v in kv.items() if v is not None}
    unk = sorted(set(kv) - set(getattr(cls, "model_fields", {})))
    if unk:
        out["unknown_keys"][sid] = unk
    out["n"] += 1
    try:
        cls(**kv)
    except Exception as e:
        out["errors"][sid] = f"{type(e).__name__}: {str(e)[:600]}"
print("@@PROBE@@" + json.dumps(out, ensure_ascii=False))
'''


_PLACEHOLDERS = ".guji-gate-placeholders"


def _link_data(tree_dir: Path, src_root: Path) -> None:
    """工作树没有的模型、字体、外部语料（不进 git、按登记从 R2 取回）：本机装的 cv 已取回的，逐项软链过来。
    上次留的占位空文件先清掉（本机后来取回了就换成真的）。"""
    ph = tree_dir / _PLACEHOLDERS
    if ph.is_file():
        for rel in ph.read_text(encoding="utf-8").splitlines():
            f = tree_dir / rel
            if rel and f.is_file() and not f.is_symlink() and f.stat().st_size == 0:
                f.unlink()
        ph.unlink()
    for sub in ("models", "fonts", "corpus/external"):
        s = src_root / sub
        if not s.is_dir():
            continue
        d = tree_dir / sub
        d.mkdir(parents=True, exist_ok=True)
        for item in s.iterdir():
            t = d / item.name
            if not t.exists() and not t.is_symlink():
                try:
                    t.symlink_to(item)
                except OSError:
                    pass


def placeholders(tree_dir: Path, paths: list[str]) -> None:
    """已核到在目标 cv 登记表、本机却没取回的文件：在工作树里放空文件占位，让参数类往下构造、核到后面的键
    （sim_model 缺权重时 stages 一个键都核不到）。只放在工作树自己的目录里，软链进来的（本机 cv 的）目录不碰。"""
    done = []
    root = tree_dir.resolve()
    for rel in paths:
        f = tree_dir / rel
        if f.exists() or f.is_symlink():
            continue
        par, ok = f.parent, True
        while par != tree_dir and par != par.parent:
            if par.is_symlink():
                ok = False
                break
            par = par.parent
        if not ok or root not in f.parent.resolve().parents and f.parent.resolve() != root:
            continue
        f.parent.mkdir(parents=True, exist_ok=True)
        f.touch()
        done.append(rel)
    if done:
        with open(tree_dir / _PLACEHOLDERS, "a", encoding="utf-8") as fh:
            fh.write("".join(x + "\n" for x in done))


def worktree(repo: Path, commit: str) -> Path | None:
    """目标提交的工作树（按提交号缓存，多次交单复用）。"""
    from ..util import vcs
    d = TREES_DIR / commit[:12]
    if (d / "open_guji_cv").is_dir():
        r = vcs.git(d, "rev-parse", "HEAD", check=False, timeout=60)
        if r.returncode == 0 and r.stdout.strip() == commit:
            _link_data(d, repo)
            return d
        vcs.git(repo, "worktree", "remove", "--force", str(d), check=False, timeout=120)
    TREES_DIR.mkdir(parents=True, exist_ok=True)
    vcs.git(repo, "worktree", "prune", check=False, timeout=60)
    r = vcs.git(repo, "worktree", "add", "--detach", "-f", str(d), commit, check=False, timeout=600)
    if r.returncode != 0 or not (d / "open_guji_cv").is_dir():
        return None
    _link_data(d, repo)
    return d


_PROBE_CACHE: dict[str, dict] = {}


def run_probe(tree_dir: Path, layers: list[list], overrides: dict) -> dict:
    key = hashlib.sha256(json.dumps([str(tree_dir), layers, overrides], sort_keys=True, ensure_ascii=False,
                                    default=str).encode()).hexdigest()
    if key in _PROBE_CACHE:
        return _PROBE_CACHE[key]
    import tempfile
    env = {**os.environ, "PYTHONPATH": str(tree_dir) + os.pathsep + os.environ.get("PYTHONPATH", ""),
           "GUJI_CV_ROOT": str(tree_dir), "GUJI_GLYPH_DB": str(Path(tempfile.gettempdir()) / "guji-gate-none" / "glyph.db"),
           "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("GUJI_BOOK_OVERRIDE", None)
    with tempfile.TemporaryDirectory() as ws:      # 空工作区：书自己的文件不在本机，由第 2 条按中心库核
        env["GUJI_WORKSPACE"] = ws
        try:
            r = subprocess.run([sys.executable, "-c", PROBE], input=json.dumps({"layers": layers, "overrides": overrides},
                               ensure_ascii=False, default=str), capture_output=True, text=True, env=env, timeout=900,
                               cwd=ws)
        except Exception as e:  # noqa: BLE001
            out = {"fatal": f"{type(e).__name__}: {e}"}
            _PROBE_CACHE[key] = out
            return out
    line = next((ln for ln in reversed(r.stdout.splitlines()) if ln.startswith("@@PROBE@@")), None)
    out = json.loads(line[len("@@PROBE@@"):]) if line else {"fatal": (r.stderr or r.stdout).strip()[-600:] or f"退出码 {r.returncode}"}
    _PROBE_CACHE[key] = out
    return out


_ERR_PATH_RE = re.compile(r"((?:models|config|corpus)/[^\s'\"，。；：（）()]+)")


def probe_check(tree_dir: Path, vol: str, layers, overrides: dict, found: dict[str, str], res: GateResult, ref: str) -> None:
    lys = [[name, (ly or {}).get("params") or {}] for name, ly in layers]
    placeholders(tree_dir, [p for p, at in found.items() if at.startswith("cv 登记表")])
    out = run_probe(tree_dir, lys, overrides)
    if out.get("fatal"):
        res.warnings.append(f"{vol}：用目标 cv {ref} 解析参数没跑成（{out['fatal'][:300]}），这项没核")
        return
    if not str(out.get("cv_file", "")).startswith(str(tree_dir)):
        res.warnings.append(f"{vol}：解析参数时 import 到的不是目标 cv 工作树（{out.get('cv_file')}），这项没核")
        return
    res.checked.append(f"目标 cv 解析参数 {out.get('n', 0)} 步")
    for sid, err in (out.get("errors") or {}).items():
        paths = [p.rstrip(".,") for p in _ERR_PATH_RE.findall(err)]
        # 「找不到」的是已核到登记／中心库的文件（本机没取回、探针用空工作区）：不算目标 cv 的问题
        if paths and all(any(p.endswith(f) or f.endswith(p) for f in found) for p in paths):
            # 读的是已核到登记／中心库的文件（本机没取回只放了空占位、探针用空工作区）：不算目标 cv 的问题
            res.warnings.append(f"{vol}：{sid} 参数要读 {'、'.join(paths)}，本机没有真文件（已核到在 {found.get(paths[0]) or '登记'}，"
                                f"执行机会取回），这步参数没核到底（{err[:160]}）")
            continue
        short = re.sub(r"\s*\[type=.*?\]|\s*For further information visit \S+", "", err)
        res.problems.append(f"{vol}：目标 cv {ref} 构造 {sid} 参数报错——{' '.join(short.split())[:400]}")
    if out.get("unknown_steps"):
        res.warnings.append(f"{vol}：配置里写了目标 cv {ref} 没有的步骤 {out['unknown_steps']}（不生效）")
    for sid, keys in (out.get("unknown_keys") or {}).items():
        res.warnings.append(f"{vol}：目标 cv {ref} 的 {sid} 不认这些键，会被静默忽略：{'、'.join(keys)}（组配置要求更高 cv 时多半是这条）")


# ---------------------------------------------------------------- 入口


def check(spec: dict, *, conn=None, probe: bool = True, only_pins: bool = False, ws_dir: Path | str | None = None) -> GateResult:
    """按单子（``SP.normalize`` 之后：``cv`` 是 40 位提交、``cv_ref`` 原文）核这一册。"""
    from .book_check import find_ws
    from . import spec as SP
    res = GateResult()
    vol, commit, ref = spec.get("book"), str(spec.get("cv") or ""), str(spec.get("cv_ref") or spec.get("cv") or "")
    if spec.get("kind") not in GATE_KINDS or not vol or not re.fullmatch(r"[0-9a-f]{40}", commit):
        return res
    repo = local_cv_repo()
    if repo is None:
        res.warnings.append("本机没有 cv 仓检出（核目标 cv 要用），对版预检没做")
        return res
    if not ensure_commit(str(repo), commit):
        res.warnings.append(f"本机 cv 仓取不到目标提交 {ref}（{commit[:10]}），对版预检没做")
        return res
    tree = _tree(str(repo), commit)
    glob = spec.get("ws_glob") or SP.DEFAULT_WS_GLOB
    own = conn is None
    _tmp = None
    try:
        if own:
            from ..datastore.connect import connect
            conn = connect()
        cur = conn.cursor()
        cur.execute("SELECT ws, dir FROM workspaces")
        ws = find_ws([(r[0], r[1]) for r in cur.fetchall()], glob)
        if ws is None:
            res.warnings.append(f"中心库认不出 {glob} 的工作区，对版预检没做")
            return res
        from ..datastore import archived as _arch, gitmode as _gm
        git_mode = ws in _arch.git_books(conn)
        rw = _gm._repo_and_ws() if git_mode else None
        git_dir = rw[0] if rw and rw[1] == ws else None
        if git_mode and git_dir is None and ws_dir is not None and _gm.is_git_mode(ws_dir):   # 调用方（执行机准备段）已取好书仓
            git_dir = Path(ws_dir)
        if git_mode and git_dir is None and spec.get("ws_repo"):       # 本机没有书仓检出：按单子的 ws_repo 浅取 config／books 来核
            import tempfile
            _tmp = tempfile.mkdtemp(prefix="guji-gate-ws-")
            git_dir = fetch_ws_config(spec["ws_repo"], Path(_tmp) / "repo")
            if git_dir is None:
                shutil.rmtree(_tmp, ignore_errors=True)
                _tmp = None
        view = CentralView(cur, ws, git_dir=git_dir, git_mode=git_mode)
        if git_mode and view.git_dir is None and only_pins:      # 执行机准备段：取不到书仓就拦（交单端只警告，以免网络不通挡交单）
            res.problems.append(f"{vol}：书仓为真源（git 模式）而这台机器取不到书仓，语料钉核不了；先把书仓取好（书仓凭据），不跑准备和后面各步")
        elif git_mode and view.git_dir is None:
            res.warnings.append(f"{vol}：书仓为真源（git 模式）而本机没有书仓检出（GUJI_WORKSPACE 没指向它）：基础配置、册 yaml、钉子账在 D1 里已迁走，"
                                "可能读空，语料与配置引用的核对不完整；请在书仓里交单")
        layers, gws, notes = config_layers(view, vol)
        res.problems += [f"{vol}：{x}" for x in notes]
        volume_groups_check(layers, tree, vol, res, ref)
        ov = dict(spec.get("book_overrides") or {})
        corpus_check(view, tree, vol, layers, ov, res, ref)
        if only_pins:          # 执行机准备段再核一遍（#32025：语料钉对不上 cv，跑了 20 分钟才在 glyph_match 前 CorpusDrift）：只核语料钉与退役键
            from . import retired_check as RC
            _x = []
            if isinstance(ov.get("params"), dict):
                _x.append(("单子 override", {"params": ov["params"]}))
            if isinstance(spec.get("params"), dict):
                _x.append(("单子 params", spec["params"]))
            RC.check(res, table=RC.load_table(tree.blob("open_guji_cv/core/retired_params.py")), vol=vol, ref=ref,
                     layers=layers, ov=ov, extra=_x, ws=view.ws, gws=gws, fetch=corpus_fetch(view))
            return res
        seg_fix_check(repo, commit, ref, vol, gws, spec, res, tree)
        rev_anchor_check(tree, commit, ref, vol, spec, res, view, view.vol_yaml(vol))
        base_check_bug_check(tree, ref, spec, vol, res)
        if probe:                                # 现行包带挪界旗而库里没表：从 row_segment 起的局部重跑不收（stroke_guard）
            from . import stroke_guard as SG

            def _table_in_db(rel, _cur=cur, _ws=view.ws, _v=view):
                if _v.git_mode:                    # git 模式：笔画表在书仓（本机没有书仓就认 source_files 登记）
                    return _v.has(_ws, rel)
                try:
                    return bool(_rows(_cur, "SELECT 1 FROM corpus_files WHERE ws=? AND src_path=? LIMIT 1", [_ws, rel]))
                except BaseException:  # noqa: BLE001
                    return None
            SG.check(spec, view.ws, vol, _table_in_db, res)
        extra = []
        if isinstance(ov.get("params"), dict):
            extra.append(("单子 override", {"params": ov["params"]}))
        if isinstance(spec.get("params"), dict):
            extra.append(("单子 params", spec["params"]))
        from . import submit_light as SL        # 同层并写 char_decide／seed_admit（SCADA 12-20）
        _bad = SL.dual_decide([(n, (ly or {}).get("params")) for n, ly in layers]
                              + [(n, (ly.get("params") if n == "单子 override" else ly)) for n, ly in extra])
        if _bad:
            res.problems.append(f"{vol}：{'、'.join(_bad)} 同时写了 char_decide 和 seed_admit（同一收尾步的新旧名，cv #2033 改名）："
                                f"合层时以谁为准看 cv 版本，会静默丢一边的参数；只留 char_decide 一份再交")
        from . import retired_check as RC      # 目标 cv 已退役的键（#32022）；表按单子钉的 cv 提交读
        RC.check(res, table=RC.load_table(tree.blob("open_guji_cv/core/retired_params.py")), vol=vol, ref=ref,
                 layers=layers, ov=ov, extra=extra, ws=view.ws, gws=gws, fetch=corpus_fetch(view))
        layout_check(spec, layers, ov, vol, res)
        needs_check(spec, layers, ov, vol, res)
        reslope_check(spec, ref, layers, extra, vol, res)
        pagemap_check(spec, layers, extra, vol, res)
        vline_pair_check(spec, ref, commit, layers, extra, vol, res)
        found = refs_check(view, tree, gws, vol, layers, extra, res)
        # 配置里没写、cv 代码缺省引用的文件（探针构造参数时才报「找不到」）：中心库这部书／组里有就算已核到
        for _ws in (view.ws, gws):
            if _ws:
                for _p in view.config_paths(_ws):
                    found.setdefault(_p, f"中心库 {_ws}")
    except BaseException as e:  # noqa: BLE001 —— 没配连库（SystemExit）也接住
        res.warnings.append(f"连不上中心库或读配置出错（{type(e).__name__}: {str(e)[:200]}），对版预检没做完")
        return res
    finally:
        if _tmp:
            shutil.rmtree(_tmp, ignore_errors=True)
        if own and conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass
    if probe and os.environ.get("GUJI_SUBMIT_PROBE", "1") != "0":
        td = worktree(repo, commit)
        if td is None:
            res.warnings.append(f"建不了目标 cv {ref} 的工作树，参数解析没核")
        else:
            overrides = {}
            for _n, ly in extra:
                p = ly.get("params") if _n == "单子 override" else ly
                for sid, kv in (p or {}).items():
                    if isinstance(kv, dict):
                        overrides.setdefault(sid, {}).update(kv)
            probe_check(td, vol, layers, overrides, found, res, ref)
    return res


# ── bench 单的 --params（12-24 #31466 read-3b-near 写了 glyph_near、#31470 read-final 根本不吃 params，都是派到机器才失败）──
BENCH_PROBE = r"""
import json, sys, re, inspect
req = json.loads(sys.stdin.read())
out = {}
try:
    from open_guji_cv.eval import bench as B
    specs = B.expand([req["id"]])
    res = []
    for s in specs:
        d = {"id": s.id, "mode": "unknown"}
        keys = getattr(s, "params_keys", None)                 # cv 以后若在 BenchSpec 里写明（None 不是「不吃」）
        accepts = getattr(s, "accepts_params", None)
        if accepts is False:
            d.update(mode="refuse", why="BenchSpec.accepts_params=False")
        elif keys:
            d.update(mode="keys", keys=sorted(keys), why="BenchSpec.params_keys")
        else:
            try:
                fn = inspect.getsource(s.run)
            except Exception:
                fn = ""
            if re.search(r"if ctx\.params:\s*\n\s*raise NotImplementedError", fn):
                d.update(mode="refuse", why="run 里 `if ctx.params: raise NotImplementedError`")
            else:
                ks = []
                for v in (s.args or {}).values():
                    ks += re.findall(r"--params\s*认\s*([A-Za-z_][A-Za-z0-9_]*)", str(v))
                if ks:
                    d.update(mode="keys", keys=sorted(set(ks)), why="bench args 说明里「--params 认 …」")
        res.append(d)
    out["specs"] = res
except KeyError as e:
    out["unknown_bench"] = str(e)[:200]
except Exception as e:
    out["fatal"] = f"{type(e).__name__}: {e}"[:300]
print("@@BENCH@@" + json.dumps(out, ensure_ascii=False))
"""


def bench_params_check(spec: dict) -> GateResult:
    """kind=bench 且写了 bench.params：在单子钉的 cv 工作树里读 bench 登记表，看这个 bench 吃不吃 --params、认哪些键
    （只读 cv 版本里的信息：BenchSpec.accepts_params／params_keys、run 里拒收 params 的写法、args 说明里「--params 认 X」，
    manager 不另抄支持表）。拒收或键不认 → problems；读不到、cv 没写明 → 只告警，不拦。"""
    res = GateResult()
    b = spec.get("bench") or {}
    params = b.get("params")
    if spec.get("kind") != "bench" or not params or not isinstance(params, dict):
        return res
    commit = str(spec.get("cv") or "")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        res.warnings.append("bench 带 params，但单子 cv 不是 40 位提交，没核 bench 认不认这些参数")
        return res
    repo = local_cv_repo()
    if repo is None or not ensure_commit(str(repo), commit):
        res.warnings.append(f"未核：读不到单子钉的 cv {commit[:10]}（本机没有 cv 仓或取不到该提交），bench {b.get('id')} 认不认 params 没查")
        return res
    d = worktree(Path(repo), commit)
    if d is None:
        res.warnings.append("未核：建不了目标 cv 工作树，bench params 没查")
        return res
    import tempfile
    env = {**os.environ, "PYTHONPATH": str(d) + os.pathsep + os.environ.get("PYTHONPATH", ""), "GUJI_CV_ROOT": str(d),
           "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("GUJI_BOOK_OVERRIDE", None)
    with tempfile.TemporaryDirectory() as ws:
        env["GUJI_WORKSPACE"] = ws
        try:
            r = subprocess.run([sys.executable, "-c", BENCH_PROBE], input=json.dumps({"id": b.get("id")}), capture_output=True,
                               text=True, env=env, timeout=300, cwd=ws)
        except Exception as e:  # noqa: BLE001
            res.warnings.append(f"未核：读 cv 的 bench 登记表没跑成（{type(e).__name__}），bench params 没查")
            return res
    line = next((ln for ln in reversed(r.stdout.splitlines()) if ln.startswith("@@BENCH@@")), None)
    out = json.loads(line[len("@@BENCH@@"):]) if line else {"fatal": (r.stderr or r.stdout).strip()[-300:] or f"退出码 {r.returncode}"}
    if out.get("fatal") or out.get("unknown_bench"):
        res.warnings.append(f"未核：{out.get('fatal') or out.get('unknown_bench')}（bench params 没查）")
        return res
    for sp in out.get("specs") or []:
        if sp["mode"] == "refuse":
            res.problems.append(f"bench {sp['id']} 不吃 --params（{sp.get('why')}），单子写了 params {sorted(params)}：去掉 params，"
                                "改代码前后比用 --against")
        elif sp["mode"] == "keys":
            bad = sorted(set(params) - set(sp["keys"]))
            if bad:
                res.problems.append(f"bench {sp['id']} 的 --params 只认 {sp['keys']}（{sp.get('why')}），单子里有不认的键 {bad}")
        else:
            res.warnings.append(f"未核：cv 没写明 bench {sp['id']} 认哪些 params 键（BenchSpec 没有支持表），params {sorted(params)} 没查")
    return res


BENCH_GOLD_PROBE = r"""
import json, sys
from pathlib import Path
req = json.loads(sys.stdin.read())
out = {}
try:
    from open_guji_cv.eval import bench as B
    book, vols, ds = req["book"], req.get("vols") or [], req.get("ds")
    res = []
    for s in B.expand([req["id"]]):
        d = {"id": s.id, "nogold": bool(getattr(s, "nogold", False))}
        rels = [r for r in ([s.gold_rel(book, v) for v in vols] if vols else [s.gold_rel(book)]) if r]
        if isinstance(s.gold, dict) and isinstance(s.gold.get(book), dict) and not vols:
            rels = list(s.gold[book].values())
        d["rels"] = rels
        d["rel_none"] = (s.gold_rel(book, vols[0] if vols else None) is None)
        if ds is not None and not d["nogold"]:
            g = None if d["rel_none"] else Path(ds) / s.gold_rel(book, vols[0] if vols else None)
            d["gold_exists"] = bool(g and g.exists())
            if d["gold_exists"] and getattr(s, "plan", None):
                try:
                    plan = s.plan(g, book, vols)
                    d["plan_n"] = len(plan) if plan is not None else None
                except Exception as e:
                    d["plan_err"] = type(e).__name__
        res.append(d)
    out["specs"] = res
except Exception as e:
    out["fatal"] = type(e).__name__ + ": " + str(e)[:200]
print("@@GOLD@@" + json.dumps(out, ensure_ascii=False))
"""


def bench_gold_check(spec: dict) -> GateResult:
    """kind=bench：这本书有没有这个 bench 要的金标，没有就不收单（EXE1 12-24：#31895／#31891 的 cut-2d、cut-2e-frame 跑到执行机上才被
    「无数据：没有金标」拦下，白占一台机）。在单子钉的 cv 工作树里读 bench 登记表算出金标路径，再看测试集仓（稀疏取，只取这几个分片）里有没有、
    按册分片的 bench 点名的册能不能配上分片。bench 自己标 nogold 的不查。读不到（没 cv 仓、取不到测试集仓）只告警不拦。"""
    res = GateResult()
    b = spec.get("bench") or {}
    book = b.get("book")
    if spec.get("kind") != "bench" or not b.get("id") or not book:
        return res
    commit = str(spec.get("cv") or "")
    repo = local_cv_repo() if re.fullmatch(r"[0-9a-f]{40}", commit) else None
    if repo is None or not ensure_commit(str(repo), commit):
        res.warnings.append(f"未核：读不到单子钉的 cv {commit[:10]}，bench {b.get('id')} 在 {book} 上有没有金标没查")
        return res
    d = worktree(Path(repo), commit)
    if d is None:
        res.warnings.append("未核：建不了目标 cv 工作树，bench 金标没查")
        return res
    import tempfile

    def probe(ds):
        env = {**os.environ, "PYTHONPATH": str(d) + os.pathsep + os.environ.get("PYTHONPATH", ""), "GUJI_CV_ROOT": str(d),
               "PYTHONDONTWRITEBYTECODE": "1"}
        env.pop("GUJI_BOOK_OVERRIDE", None)
        with tempfile.TemporaryDirectory() as ws:
            env["GUJI_WORKSPACE"] = ws
            r = subprocess.run([sys.executable, "-c", BENCH_GOLD_PROBE], capture_output=True, text=True, env=env, timeout=300, cwd=ws,
                               input=json.dumps({"id": b["id"], "book": book, "vols": b.get("vols") or [], "ds": ds}))
        line = next((ln for ln in reversed(r.stdout.splitlines()) if ln.startswith("@@GOLD@@")), None)
        return json.loads(line[len("@@GOLD@@"):]) if line else {"fatal": (r.stderr or r.stdout).strip()[-200:] or f"退出码 {r.returncode}"}

    try:
        first = probe(None)
        if first.get("fatal"):
            res.warnings.append(f"未核：{first['fatal']}（bench 金标没查）")
            return res
        rels = sorted({r for sp in first.get("specs") or [] if not sp.get("nogold") for r in sp.get("rels") or []})
        if not rels and not any(sp.get("rel_none") and not sp.get("nogold") for sp in first.get("specs") or []):
            return res
        from ..bench import resources as R
        ds = None
        if rels:
            ds = str(R.dataset_root(None, cache=R.cache_root(None), rels=rels, ref=b.get("dataset") or None))
        second = probe(ds or str(Path(tempfile.gettempdir()) / "_no_dataset_"))
    except BaseException as e:  # noqa: BLE001 —— 查不到（含 SystemExit、网络）只告警
        res.warnings.append(f"未核：查 bench 金标没跑成（{type(e).__name__}: {str(e)[:120]}）")
        return res
    if second.get("fatal"):
        res.warnings.append(f"未核：{second['fatal']}（bench 金标没查）")
        return res
    for sp in second.get("specs") or []:
        if sp.get("nogold"):
            continue
        if sp.get("rel_none"):
            res.problems.append(f"bench {sp['id']} 在书 {book} 上没有金标（登记表里没有这本书／这些册），不收单：换有金标的书，或先建金标")
        elif not sp.get("gold_exists"):
            res.problems.append(f"bench {sp['id']} 在书 {book} 的金标目录在测试集仓里不存在（{', '.join(sp.get('rels') or [])}），不收单")
        elif sp.get("plan_n") == 0:
            res.problems.append(f"bench {sp['id']} 在书 {book} 的金标里配不上点名的册 {b.get('vols') or '（整书）'}（plan 为空），"
                                "跑到执行机上会报「无数据：没有金标」，不收单")
    return res


def render(res: GateResult, vol: str) -> str:
    L = []
    if res.checked:
        L.append(f"对版预检 {vol}：" + "，".join(res.checked))
    L += [f"⚠ {w}" for w in res.warnings]
    if res.problems:
        L.append(f"✗ 对版预检 {len(res.problems)} 处不过，执行机 prep 会失败：")
        L += [f"  - {p}" for p in res.problems]
    return "\n".join(L)


def main_central(a) -> int:
    """`--book-id` 模式：不读本机工作区，按中心库逐册做交单同款的对版预检（`jobs/submit_gate.py`）。"""
    from . import spec as SP
    from .book_check import fetch_books
    from .precheck import parse_books
    if not a.cv:
        raise SystemExit("--book-id 模式要给 --cv（本轮要交的 cv 标签／提交）")
    commit = SP.resolve_cv(str(a.cv))
    glob = f"{a.book_id}-*"
    from ..datastore.connect import connect
    with connect() as conn:
        got = fetch_books(conn.cursor(), glob)
        if got is None:
            raise SystemExit(f"中心库认不出书 {a.book_id}")
        books = parse_books(a.books, sorted(n for n, _ in got[1]))
        if not books:
            raise SystemExit("--books 没解出册")
        bad = 0
        for b in books:
            ov = {"corpus": int(str(a.corpus).lstrip("bv"))} if a.corpus else {}
            spec = {"kind": "rerun", "book": b, "cv": commit, "cv_ref": a.cv, "ws_glob": glob, "book_overrides": ov}
            g = check(spec, conn=conn)
            print(render(g, b) or f"对版预检 {b}：没核（见上）")
            bad += bool(g.problems)
    print(f"\n{'✗' if bad else '✓'} {len(books)} 册对版预检，{bad} 册不过" + ("（交单会被拒）" if bad else ""))
    return 1 if bad else 0
