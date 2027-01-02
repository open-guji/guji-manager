"""书仓为真源的存储模式（git 模式，12-31 Sheldon 定：书仓为真源，D1 只留网站与跨书索引）。

工作区 ``workspace.yaml`` 里有一行 ``storage: git`` 就是 git 模式：

- 数据（books／feedback／review／config／corpus／output/glyph_store）直接放在工作区仓里，**不建** ``.central.json``，
  走 core 的旧布局（路径函数见不到标记就指工作区根）；
- ``guji db pull`` ＝ ``git pull --rebase``；``db push`` ＝ 提交数据目录的改动再 ``git push``（失败重试，
  追加类文件各写入方写自己的分片文件，不会撞行）；``db sync`` ＝ 先 pull 再 push；
- 网站要读写的表（pending_live、text_decision 读者票、web_inbox 等）仍在 D1，由 collect／land-web 照旧读写；
- ``guji db to-git`` 把一个 D1 模式的工作区一次性迁成 git 模式（先拉全、逐文件核对字节、再改 yaml）。

回退：``workspace.yaml`` 去掉 ``storage: git`` 即回 D1 模式（D1 里的旧行迁出后保留只读期，见方案文档）。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path


#: 进书仓的数据范围（同 workcopy.SCOPE，字形库账本在 GS 之内）
WS_YAML = "workspace.yaml"
DATA_SCOPE = ("books/", "feedback/", "review/", "config/", "corpus/", "output/glyph_store/")  # 同 workcopy.SCOPE（不 import：d1conn 要用本模块）
#: 单文件上限：GitHub 100MB 硬限，留余量；超了要拆分片
MAX_FILE_BYTES = 90 * 1024 * 1024
_STORAGE_RE = re.compile(r"^storage:\s*git\b", re.M)


class GitModeError(RuntimeError):
    pass


def is_git_mode(ws_dir: Path | str | None) -> bool:
    """``workspace.yaml`` 有 ``storage: git`` 一行（顶格）就是 git 模式。"""
    if ws_dir is None:
        return False
    f = Path(ws_dir) / WS_YAML
    try:
        return bool(_STORAGE_RE.search(f.read_text(encoding="utf-8")))
    except OSError:
        return False


def _git(ws_dir: Path, *args: str, check: bool = True, timeout: int = 900) -> subprocess.CompletedProcess:
    ident = ["-c", "user.name=guji-manager", "-c", "user.email=guji-manager@users.noreply.github.com"]   # 变基要提交者身份（CI／新机器没配）
    tok = os.environ.get(TOKEN_ENV)
    auth: list[str] = []
    if tok and args and args[0] in ("push", "pull", "fetch"):
        # Actions 里环境变量已有 book-text 用的 github.com extraheader（GH_FULL_ACCESS_TOKEN，对书仓只读）：推拉书仓要用书仓令牌，
        # 不然 check_push_access 过了、真推却 403（01-01 康熙）。先清空再设。
        import base64
        hdr = "AUTHORIZATION: basic " + base64.b64encode(f"x-access-token:{tok}".encode()).decode()
        auth = ["-c", "http.https://github.com/.extraheader=", "-c", f"http.https://github.com/.extraheader={hdr}"]
    r = subprocess.run(["git", "-C", str(ws_dir), *ident, *auth, *args], capture_output=True, text=True, timeout=timeout)
    if check and r.returncode != 0:
        msg = (r.stderr or r.stdout).strip()[:400]
        raise GitModeError(f"git {' '.join(args[:3])} 失败：{msg.replace(tok, '***') if tok else msg}")
    if tok and r.returncode != 0:
        r.stderr = (r.stderr or "").replace(tok, "***")
    return r


def _scope_args(ws_dir: Path) -> list[str]:
    out = []
    for p in DATA_SCOPE:
        rel = p.rstrip("/")
        if not (Path(ws_dir) / rel).exists():
            continue
        # 整条路径被 .gitignore 挡住的跳过（旧书仓的 .gitignore 有 `output/`），免得 git add 报错
        if subprocess.run(["git", "-C", str(ws_dir), "check-ignore", "-q", rel], capture_output=True).returncode == 0:
            continue
        out.append(rel)
    return out


def _oversize(ws_dir: Path) -> list[tuple[str, int]]:
    out = []
    for rel in _scope_args(ws_dir):
        base = Path(ws_dir) / rel
        files = [base] if base.is_file() else [p for p in base.rglob("*") if p.is_file()]
        for p in files:
            n = p.stat().st_size
            if n > MAX_FILE_BYTES:
                out.append((str(p.relative_to(ws_dir)), n))
    return out


def status(ws_dir: Path) -> dict:
    ws_dir = Path(ws_dir)
    dirty = [l for l in _git(ws_dir, "status", "--porcelain", "--", *(_scope_args(ws_dir) or ["."])).stdout.splitlines() if l.strip()]
    head = _git(ws_dir, "rev-parse", "--short", "HEAD", check=False).stdout.strip()
    return {"mode": "git", "head": head, "changed_files": len(dirty), "sample": dirty[:10]}


def pull(ws_dir: Path) -> dict:
    ws_dir = Path(ws_dir)
    before = _git(ws_dir, "rev-parse", "HEAD", check=False).stdout.strip()
    _git(ws_dir, "pull", "--rebase", "--autostash", "-q")
    after = _git(ws_dir, "rev-parse", "HEAD").stdout.strip()
    return {"mode": "git", "pulled": before != after, "head": after[:10]}


#: 只在本机有用、不该进书仓的运行文件（写库锁、单字决定拉取状态）。01-02 汉书首轮真收把它们提交进了书仓
LOCAL_ONLY_PATTERNS = ("**/.write.lock", "feedback/decisions/")


def untrack_local_only(ws_dir: Path | str) -> list[str]:
    """本机运行文件记进 ``.git/info/exclude``（不碰书仓自己的 .gitignore），已被提交的从索引里摘掉（文件留在本机）。返回摘掉的路径。"""
    ws_dir = Path(ws_dir)
    ex = ws_dir / ".git" / "info" / "exclude"
    if ex.parent.parent.is_dir():
        ex.parent.mkdir(parents=True, exist_ok=True)
        have = ex.read_text(encoding="utf-8") if ex.is_file() else ""
        add = [p for p in LOCAL_ONLY_PATTERNS if p not in have.splitlines()]
        if add:
            with ex.open("a", encoding="utf-8") as f:
                f.write("\n" + "\n".join(add) + "\n")
    tracked = [p for p in _git(ws_dir, "ls-files", "-z", "--", "*.write.lock", "feedback/decisions/", check=False).stdout.split("\0") if p]
    if tracked:
        _git(ws_dir, "rm", "--cached", "-q", "--ignore-unmatch", "--", *tracked, check=False)
    return tracked


def push(ws_dir: Path, *, dry_run: bool = False, message: str | None = None, retries: int = 4, only: list[str] | None = None) -> dict:
    ws_dir = Path(ws_dir)
    big = _oversize(ws_dir)
    if big:
        raise GitModeError("单文件超过 90MB，GitHub 推不上去，请按册拆成分片：" + "；".join(f"{p}（{n >> 20}MB）" for p, n in big[:5]))
    scope = _scope_args(ws_dir)
    if only:            # --only：只提交点名的路径（须在数据范围内）
        ok = [p for p in only if any(p.rstrip("/").startswith(x) or x.startswith(p.rstrip("/") + "/") for x in (d.rstrip("/") for d in DATA_SCOPE))]
        scope = [p.rstrip("/") for p in ok if (ws_dir / p.rstrip("/")).exists()]
    if not scope:
        return {"mode": "git", "committed": False, "note": "没有数据目录"}
    if not dry_run:
        untrack_local_only(ws_dir)
    dirty = _git(ws_dir, "status", "--porcelain", "-uall", "--", *scope).stdout.splitlines()     # -uall：新目录逐文件数（不加则一个目录算一行，提交信息里的数目偏小）
    if dry_run:
        return {"mode": "git", "dry_run": True, "changed_files": len(dirty), "sample": dirty[:10]}
    committed = False
    if dirty:
        actor = os.environ.get("GUJI_ACTOR") or os.environ.get("USER") or "guji"
        _git(ws_dir, "add", "-A", "--", *scope)
        msg = message or f"db push（git 模式）：{len(dirty)} 个文件 · {actor} · {time.strftime('%Y-%m-%d %H:%M:%SZ', time.gmtime())}"
        _git(ws_dir, "commit", "-q", "-m", msg)
        committed = True
    ahead = _git(ws_dir, "rev-list", "--count", "@{u}..HEAD", check=False).stdout.strip()
    last = ""
    for i in range(retries):
        r = _git(ws_dir, "push", "-q", check=False)
        if r.returncode == 0:
            return {"mode": "git", "committed": committed, "pushed": True, "ahead_before": ahead, "head": _git(ws_dir, "rev-parse", "--short", "HEAD").stdout.strip()}
        last = (r.stderr or r.stdout).strip()[:300]
        # 被拒多半是别人先推了：变基后重推（追加类文件各写分片，变基不会冲突）
        rb = _git(ws_dir, "pull", "--rebase", "--autostash", "-q", check=False)
        if rb.returncode != 0:
            _git(ws_dir, "rebase", "--abort", check=False)
            raise GitModeError(f"变基冲突，请人工处理（同一文件被两边改了）：{(rb.stderr or rb.stdout).strip()[:300]}")
        time.sleep(min(2 ** i, 8))
    raise GitModeError(f"推送重试 {retries} 次仍失败：{last}")


def sync(ws_dir: Path, *, dry_run: bool = False) -> dict:
    res = {"pull": pull(ws_dir)}
    res["push"] = push(ws_dir, dry_run=dry_run)
    return res


def _sha(p: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def migrate_from_data_dir(ws_dir: Path, data_dir: Path, *, exclude: tuple[str, ...] = ("feedback/lists/proofing/", "feedback/decisions/")) -> dict:
    """把已拉好的数据目录（D1 模式的本机副本）搬进工作区仓、逐文件核对字节，再在 workspace.yaml 写 ``storage: git``。

    调用方先 ``db pull`` 拉全（含 --exclude 同一组前缀）；这里只搬、核对、改 yaml、不提交不推送。"""
    ws_dir, data_dir = Path(ws_dir), Path(data_dir)
    if not data_dir.is_dir():
        raise GitModeError(f"数据目录不存在：{data_dir}")
    if is_git_mode(ws_dir):
        raise GitModeError("工作区已经是 git 模式")
    n = size = 0
    for top in DATA_SCOPE:
        src = data_dir / top.rstrip("/")
        if not src.exists():
            continue
        files = [src] if src.is_file() else [p for p in src.rglob("*") if p.is_file()]
        for p in files:
            rel = p.relative_to(data_dir).as_posix()
            if any(rel.startswith(x) for x in exclude):
                continue
            dst = ws_dir / rel
            if dst.exists() and _sha(dst) != _sha(p):
                raise GitModeError(f"工作区里已有同名且内容不同的文件，不覆盖：{rel}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
            if _sha(dst) != _sha(p):
                raise GitModeError(f"复制后核对不一致：{rel}")
            n += 1
            size += p.stat().st_size
    gi = ws_dir / ".gitignore"
    if gi.is_file():  # 旧书仓忽略整个 output/，字形库账本在 output/glyph_store/，要让它进 git
        t = gi.read_text(encoding="utf-8")
        if not re.search(r"^feedback/decisions/\s*$", t, re.M):   # 单字决定在 D1 text_decision，本机 decisions/ 只是拉下来的缓存和待推的出口，不进 git
            t = t.rstrip("\n") + "\n# 单字决定的本机缓存（真源在中心库 text_decision，db pull 拉、db push 推）\nfeedback/decisions/\n"
            gi.write_text(t, encoding="utf-8")
        if re.search(r"^output/\s*$", t, re.M):
            t = re.sub(r"^output/\s*$", "output/*\n!output/glyph_store/", t, flags=re.M)
            gi.write_text(t, encoding="utf-8")
    marker = ws_dir / ".central.json"
    if marker.exists():
        marker.unlink()
    y = ws_dir / WS_YAML
    text = y.read_text(encoding="utf-8")
    y.write_text(text.rstrip("\n") + "\nstorage: git   # 书仓为真源（12-31）；去掉这行回 D1 模式\n", encoding="utf-8")
    return {"mode": "git", "files": n, "bytes": size}


#: 登记 git_ws 前不必和 source_files 对的前缀（同 to-git 的 exclude：不进 git 的本机缓存）；tbl=workspaces 的 workspace.yaml 书仓自己有
REGISTER_SKIP = ("feedback/lists/proofing/", "feedback/decisions/")


def remote_ref(ws_dir: Path) -> str | None:
    """先 fetch，再取当前分支的上游（没有就 origin/HEAD、origin/main）：登记 git_ws 要以**远端**为准，本机 HEAD 可能没推。"""
    ws_dir = Path(ws_dir)
    _git(ws_dir, "fetch", "-q", "origin", check=False)
    for ref in ("@{u}", "origin/HEAD", "origin/main"):
        r = _git(ws_dir, "rev-parse", "--verify", "-q", ref + "^{commit}", check=False)
        if r.returncode == 0 and r.stdout.strip():
            return ref
    return None


def check_repo_vs_d1(ws_dir: Path, rows, ref: str = "HEAD") -> list[str]:
    """书仓**已提交**的文件（``ref``，登记时传远端分支；不看工作树——被 .gitignore 挡住的文件工作树里有、``ref`` 里没有）和中心库登记逐个比。
    ``rows``：[(src_path, sha256, tbl)]（source_files、corpus_files、anchor_patches_meta 的都放进来）。返回问题清单（空＝放行）。
    汉书 01-01 热切换只进了 19 个文件、约 430 个被忽略挡掉，D1 旧行随后没了（事故）。"""
    import hashlib
    ws_dir = Path(ws_dir)
    r = _git(ws_dir, "ls-tree", "-r", "-z", "--name-only", ref, check=False)      # -z：中文路径不被转义成 \346\xxx
    if r.returncode != 0:
        return [f"书仓 {ref} 读不到：{(r.stderr or r.stdout).strip()[:200]}"]
    have = set(r.stdout.split("\0"))
    missing, differ = [], []
    for path, sha, tbl in rows:
        if tbl == "workspaces" or any(path.startswith(x) for x in REGISTER_SKIP):
            continue
        if path not in have:
            missing.append(path)
            continue
        b = subprocess.run(["git", "-C", str(ws_dir), "show", f"{ref}:{path}"], capture_output=True)
        if b.returncode != 0 or hashlib.sha256(b.stdout).hexdigest() != sha:
            differ.append(path)
    out = []
    if missing:
        out.append(f"中心库登记了而书仓 {ref} 里没有的 {len(missing)} 个（多半被 .gitignore 挡了）：{'、'.join(missing[:5])}{' …' if len(missing) > 5 else ''}")
    if differ:
        out.append(f"书仓 {ref} 里和中心库登记的 sha 不同的 {len(differ)} 个：{'、'.join(differ[:5])}{' …' if len(differ) > 5 else ''}")
    return out


# ---- git 模式下的读口：身份账（uid_ledger）、整文件登记（source_files）读书仓文件，不连 D1 ----
_ID_RE = re.compile(r"^id:\s*['\"]?([A-Za-z0-9._-]+)", re.M)
_LOCAL_TABLES = {"uid_ledger", "source_files"}
_MEM: dict = {}


def _repo_and_ws() -> tuple[Path, str] | None:
    w = os.environ.get("GUJI_WORKSPACE")
    if not w or not is_git_mode(w):
        return None
    try:
        m = _ID_RE.search((Path(w) / WS_YAML).read_text(encoding="utf-8"))
    except OSError:
        return None
    return (Path(w), m.group(1)) if m else None


def _load_mem(repo: Path, ws: str):
    """把 feedback/uid/*.jsonl 装进内存 SQLite（uid_ledger、source_files 两张表，列同 D1）；文件没变就复用。"""
    import hashlib
    import json
    import sqlite3
    d = repo / "feedback" / "uid"
    files = sorted(d.glob("*.jsonl")) if d.is_dir() else []
    key = (str(repo), tuple((f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in files))
    hit = _MEM.get("k")
    if hit and hit[0] == key:
        return hit[1]
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE uid_ledger (ws TEXT, src_path TEXT, id TEXT, src_line INT, book TEXT, ts TEXT, raw TEXT,"
               " rev INT, row_sha TEXT, ingested_at TEXT, page INT, cells_sha TEXT, PRIMARY KEY (src_path, id))")
    db.execute("CREATE TABLE source_files (ws TEXT, src_path TEXT, tbl TEXT, sha256 TEXT, bytes INT, n_lines INT, final_newline INT,"
               " PRIMARY KEY (ws, src_path))")
    for f in files:
        rel = f"feedback/uid/{f.name}"
        data = f.read_bytes()
        lines = data.decode("utf-8").split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        rows = []
        for i, raw in enumerate(lines, 1):
            if not raw.strip():
                continue
            try:
                j = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(j, dict):
                continue
            rows.append((ws, rel, j.get("id"), i, j.get("book") or f.stem, j.get("ts"), raw, 0,
                         hashlib.sha256(raw.encode()).hexdigest(), None, j.get("page"), j.get("cells_sha")))
        db.executemany("INSERT OR REPLACE INTO uid_ledger VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        db.execute("INSERT OR REPLACE INTO source_files VALUES (?,?,?,?,?,?,?)",
                   (ws, rel, "uid_ledger", hashlib.sha256(data).hexdigest(), len(data), len(lines), int(data.endswith(b"\n"))))
    _MEM["k"] = (key, db)
    return db


def local_read(sql: str, params) -> tuple[list, list] | None:
    """git 模式的书：只碰 uid_ledger／source_files 且第一个参数是本书工作区号的读语句，改读书仓文件。
    不是这类语句返回 None，调用方照旧连 D1。"""
    if "uid_ledger" not in sql and "feedback/uid" not in sql:
        return None
    rw = _repo_and_ws()
    if rw is None or not params or params[0] != rw[1]:
        return None
    tables = {t.lower() for t in re.findall(r"\b(?:from|join)\s+([A-Za-z_]\w*)", sql, re.I)}
    if not tables or not tables <= _LOCAL_TABLES or re.match(r"\s*(insert|update|delete|replace)\b", sql, re.I):
        return None
    db = _load_mem(*rw)
    cur = db.execute(sql, list(params))
    cols = [c[0] for c in cur.description] if cur.description else []
    return cols, [tuple(r) for r in cur.fetchall()]


#: 书仓为真源的书在中心库里不再有行的「只在流水线里用」的表：读它们等于读空（01-02 Sheldon：书数据读写只走书仓）
PIPELINE_TABLES = frozenset({"events", "uid_ledger", "ctx_ruling", "verdicts", "consumed", "anchors", "list_rows", "file_chunks"})
_GIT_WS_CACHE: set[str] | None = None


def _git_ws_set(backend) -> set[str]:
    global _GIT_WS_CACHE
    if _GIT_WS_CACHE is None:
        j = backend._post({"query": {"sql": "SELECT key FROM db_meta WHERE key LIKE 'git_ws:%'", "params": []}}, retry=True)
        _GIT_WS_CACHE = {r[0][len("git_ws:"):] for r in j.get("rows") or []}
    return _GIT_WS_CACHE


def _str_params(params) -> set[str]:
    import json as _j
    out: set[str] = set()
    for p in params or []:
        if isinstance(p, str):
            out.add(p)
            if p.startswith("["):              # json_each(?) 传的列表
                try:
                    out |= {x for x in _j.loads(p) if isinstance(x, str)}
                except ValueError:
                    pass
    return out


def guard_pipeline_read(sql: str, params, backend) -> None:
    """读语句碰流水线表、且参数里有书仓为真源的工作区号＝读错地方：直接报错，不回空结果（空结果会被当成「这书没有数据」）。
    迁移核对脚本读这些表要绕过时，直接走 ``backend._post``（不经 ``read``）。"""
    if not params:
        return
    tables = {t.lower() for t in re.findall(r"\b(?:from|join)\s+([A-Za-z_]\w*)", sql, re.I)}
    if not tables & PIPELINE_TABLES:
        return
    vals = _str_params(params)
    if not vals:
        return
    hit = sorted(vals & _git_ws_set(backend))
    if hit:
        raise GitModeError(f"工作区 {','.join(hit)} 的 {','.join(sorted(tables & PIPELINE_TABLES))} 数据在书仓里，中心库没有：不读 D1，"
                           "请读书仓文件（GUJI_WORKSPACE 指书仓）")


def ignore_decisions(ws_dir: Path | str) -> None:
    """保证书仓不会提交 feedback/decisions（本机缓存）：.gitignore 没写就记进 .git/info/exclude。"""
    ws_dir = Path(ws_dir)
    if _git(ws_dir, "check-ignore", "-q", "feedback/decisions/x.jsonl", check=False).returncode == 0:
        return
    ex = ws_dir / ".git" / "info" / "exclude"
    if ex.parent.parent.is_dir():
        ex.parent.mkdir(parents=True, exist_ok=True)
        with ex.open("a", encoding="utf-8") as f:
            f.write("\nfeedback/decisions/\n")


# ---- 网站要读的表（待审条目）从书仓同步进 D1 ----
WEB_PATHS = ("feedback/lists/pending/", "feedback/notes/")   # notes＝ai_notes：待审页的 AI 摘要块读它
_SYNCED_REF = "guji-web-synced"


def _changed_web_files(ws_dir: Path) -> list[str]:
    """上次同步（``refs/guji/web-synced``）以来改过的待审文件；没记录就是全部。"""
    base = _git(ws_dir, "rev-parse", "--verify", "-q", f"refs/guji/{_SYNCED_REF}", check=False).stdout.strip()
    if base:
        out = _git(ws_dir, "diff", "--name-only", base, "HEAD", "--", *WEB_PATHS, check=False).stdout.split("\n")
    else:
        out = _git(ws_dir, "ls-files", "--", *WEB_PATHS).stdout.split("\n")
    wt = _git(ws_dir, "status", "--porcelain", "-uall", "--", *WEB_PATHS).stdout.splitlines()
    out += [l[3:] for l in wt if len(l) > 3]
    return sorted({p.strip() for p in out if p.strip()})


def web_sync(ws_dir: Path, *, runner, only: list[str] | None = None, dry_run: bool = False) -> dict:
    """把书仓里待审条目的新增行推进 D1（网站 pending_live 读它）。

    做法：在临时数据目录里先从 D1 拉这几个文件当基准，再把书仓里的版本盖上去，用现成的 ``db push --only`` 推差异
    （只追加、带版本守卫）。书仓是真源：D1 里这些行只是给网站读的派生，不会往书仓回写。"""
    import tempfile
    # runner＝cli_db.only_workspace，由调用方传进来（本模块被 d1conn 引用，不能反过来 import CLI，免得 import 环）
    ws_dir = Path(ws_dir)
    rw = _repo_and_ws() if os.environ.get("GUJI_WORKSPACE") == str(ws_dir) else None
    ws_id = rw[1] if rw else _ID_RE.search((ws_dir / WS_YAML).read_text(encoding="utf-8")).group(1)
    files = list(only) if only else _changed_web_files(ws_dir)
    files = [f for f in files if any(f.startswith(p) for p in WEB_PATHS) and (ws_dir / f).is_file()]
    if not files:
        return {"mode": "git", "web_sync": "nothing", "files": 0}
    with tempfile.TemporaryDirectory(prefix="guji-websync-") as tmp:
        tmp = Path(tmp)
        shadow_ws = tmp / "ws"
        data = tmp / "home" / "main" / ws_id
        shadow_ws.mkdir()
        data.mkdir(parents=True)
        text = (ws_dir / WS_YAML).read_text(encoding="utf-8")
        (shadow_ws / WS_YAML).write_text(_STORAGE_RE.sub("# storage: git", text), encoding="utf-8")
        (shadow_ws / ".central.json").write_text('{"ws": "%s", "branch": "main"}' % ws_id, encoding="utf-8")
        old = os.environ.get("GUJI_DATA_HOME")
        os.environ["GUJI_DATA_HOME"] = str(tmp / "home")
        try:
            runner("pull", shadow_ws, files, force=True)
            for f in files:
                (data / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ws_dir / f, data / f)
            res = runner("push", shadow_ws, files, dry_run=dry_run)
        finally:
            if old is None:
                os.environ.pop("GUJI_DATA_HOME", None)
            else:
                os.environ["GUJI_DATA_HOME"] = old
    if not dry_run:
        _git(ws_dir, "update-ref", f"refs/guji/{_SYNCED_REF}", "HEAD")
    return {"mode": "git", "web_sync": res, "files": len(files)}


def local_repo(ws: str) -> Path | None:
    """本机当前工作区（GUJI_WORKSPACE）是这个工作区号的 git 模式书仓就返回它的路径。"""
    rw = _repo_and_ws()
    return rw[0] if rw and rw[1] == ws else None


def local_ws() -> str | None:
    """本机当前工作区（GUJI_WORKSPACE）是 git 模式的书就返回它的工作区号，否则 None。"""
    rw = _repo_and_ws()
    return rw[1] if rw else None


def audit_scope(wss: list[str], git_wss: set[str], say=print) -> list[str]:
    """跨书审计要过哪些书：D1 里有账的书，去掉 git 模式的（账在各自书仓，Actions 里读不到）；
    本机正好带着某本 git 书的书仓（GUJI_WORKSPACE）就把它加进来，读口会改读书仓文件。"""
    mine = local_ws()
    skipped = sorted(w for w in git_wss if w != mine)
    if skipped:
        say(f"[审计] git 模式的书账在书仓，这里不审：{' '.join(skipped)}")
    out = [w for w in wss if w not in git_wss or w == mine]
    if mine and mine in git_wss and mine not in out:
        out.append(mine)
    return sorted(out)


# ---- Actions 里带书仓跑（GUJI_WORKSPACE_TOKEN；01-01） ----
WS_ORG = "guji-workspace"
TOKEN_ENV = "GUJI_WORKSPACE_TOKEN"     # 对 guji-workspace 组织书仓有 contents:write；放 open-guji/guji-manager 的 Actions Secrets


def actions_ready() -> bool:
    """Actions 里配了书仓令牌＝git 模式的书不再整本跳过，而是克隆书仓带着跑。"""
    return bool(os.environ.get(TOKEN_ENV))


def repo_of(ws_id: str, dir_name: str = "") -> str:
    """工作区 → 书仓名（``guji-workspace/<仓名>`` 的仓名）。中心库 workspaces.dir 是老目录名（史記 sjws、辽史 ws_liao、
    脉经 mai-jing、北行日錄带中文…），不等于仓名；以 ``jobs.spec.WS_REPOS``（按书号，短工作区名先换书号）为准，
    没登记再按书号在组织里找一个以「书号-」开头的仓，都没有才退回 dir_name。"""
    import importlib
    SP = importlib.import_module("guji_manager.jobs.spec")        # 晚绑定：不给 datastore 添 import 环
    r = SP.ws_repo_of(ws_id or "")
    if r:
        return r.split("/", 1)[1]
    bid = SP.repo_book_id(ws_id or "")
    tok = os.environ.get(TOKEN_ENV)
    if tok and bid:
        import json as _j
        import urllib.request
        try:
            for page in range(1, 6):
                rq = urllib.request.Request(f"https://api.github.com/orgs/{WS_ORG}/repos?per_page=100&page={page}",
                                            headers={"authorization": f"Bearer {tok}", "user-agent": "guji-manager"})
                rows = _j.load(urllib.request.urlopen(rq, timeout=30))
                for x in rows:
                    if x["name"] == bid or x["name"].startswith(bid + "-"):
                        return x["name"]
                if len(rows) < 100:
                    break
        except Exception:  # noqa: BLE001 —— 查不到就退回 dir_name
            pass
    return dir_name


def lender_copy(ws_id: str, root: Path | str, *, paths: tuple[str, ...] = ("output/glyph_store",), org: str = WS_ORG) -> str:
    """被借的工作区已是书仓书（字形库账本在它的书仓里、中心库没有）：把它书仓的 ``paths`` 稀疏克隆（或拉最新）到 ``root``，
    当只读借库副本用（``root/output/glyph_store``）。返回书仓 HEAD 的前 10 位（进借库签名，变了才重建 glyph.db）。
    01-02 朱楓林集借全唐文字形库：借库只认中心库 → 「借到 0 行」，收单停下。"""
    import base64
    root = Path(root)
    repo = repo_of(ws_id)
    tok = os.environ.get(TOKEN_ENV)
    cfg = ["-c", "http.https://github.com/.extraheader="]
    if tok:
        hdr = "AUTHORIZATION: basic " + base64.b64encode(f"x-access-token:{tok}".encode()).decode()
        cfg += ["-c", f"http.https://github.com/.extraheader={hdr}"]
    url = f"https://github.com/{org}/{repo}.git"

    def run(*a, **k):
        r = subprocess.run(["git", *cfg, *a], capture_output=True, text=True, timeout=1800, **k)
        if r.returncode:
            raise GitModeError(f"借库 {ws_id}（书仓 {repo}）{a[0]} 失败：" + (r.stderr or "")[-300:].replace(tok or "\0", "***"))
        return r.stdout.strip()
    if not (root / ".git").exists():
        if root.exists():
            shutil.rmtree(root)
        root.parent.mkdir(parents=True, exist_ok=True)
        run("clone", "-q", "--filter=blob:none", "--sparse", url, str(root))
        run("-C", str(root), "sparse-checkout", "set", *paths)
    else:
        run("-C", str(root), "fetch", "-q", "origin")
        run("-C", str(root), "reset", "-q", "--hard", "origin/HEAD")
    return run("-C", str(root), "rev-parse", "HEAD")[:10]


def clone_or_pull(ws_dir: Path | str, repo: str, *, org: str = WS_ORG) -> Path:
    """把 ``org/repo`` 克隆（或拉最新）到 ``ws_dir``；令牌只走环境变量，不写进 ``.git/config``。返回 ``ws_dir``。"""
    import base64
    tok = os.environ.get(TOKEN_ENV)
    if not tok:
        raise GitModeError(f"没有 {TOKEN_ENV}，克隆不了书仓")
    ws_dir = Path(ws_dir)
    hdr = "AUTHORIZATION: basic " + base64.b64encode(f"x-access-token:{tok}".encode()).decode()
    # 收单步环境里已有一个 github.com 的 extraheader（book-text 用）：同键再追加会发两个 Authorization 头，GitHub 回 400。
    # 先传空值清掉，再传自己的，请求里只剩这一个。
    cfg = ["-c", "http.https://github.com/.extraheader=", "-c", f"http.https://github.com/.extraheader={hdr}"]
    url = f"https://github.com/{org}/{repo}.git"
    if (ws_dir / ".git").exists():
        bad = unsaved(ws_dir)
        if bad.startswith("有 ") and "个提交没推上去" in bad:
            # 只是提交没推上去（上一趟推送被拒等）：先推，推上去就当干净；推不出去照旧报错，不丢这些提交（01-01 康熙卡死）
            r = subprocess.run(["git", "-C", str(ws_dir), *cfg, "push", "-q", "origin", "HEAD"], capture_output=True, text=True, timeout=900)
            if r.returncode == 0:
                bad = unsaved(ws_dir)
            else:
                bad = f"{bad}；补推失败：{(r.stderr or '')[-200:].replace(tok, '***')}"
        if bad:
            raise GitModeError(f"书仓缓存里有没推上去的改动，不覆盖：{bad}")
        subprocess.run(["git", "-C", str(ws_dir), *cfg, "fetch", "-q", "origin"], check=True, capture_output=True, timeout=900)
        subprocess.run(["git", "-C", str(ws_dir), "reset", "-q", "--hard", "origin/HEAD"], check=True, capture_output=True, timeout=300)
    else:
        ws_dir.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["git", *cfg, "clone", "-q", url, str(ws_dir)], capture_output=True, text=True, timeout=1800)
        if r.returncode:
            raise GitModeError("克隆书仓失败：" + (r.stderr or "")[-300:].replace(tok, "***"))
    # 推送也要令牌：只给这个仓的本地配置一个 pushurl 之外的办法——用环境变量 GIT_CONFIG_* 由调用方带（见 collect-all.yml）
    return ws_dir


def ws_id_of(ws_dir: Path | str) -> str:
    """工作区号：中心库模式读 ``.central.json`` 的 ``ws``；git 模式书仓没有标记，读 ``workspace.yaml`` 的 ``id``。
    都读不到抛 OSError／ValueError／KeyError（调用方按「认不出」处理，不放行）。"""
    import json
    ws_dir = Path(ws_dir)
    f = ws_dir / ".central.json"
    if f.is_file():
        return str(json.loads(f.read_text(encoding="utf-8"))["ws"])
    if is_git_mode(ws_dir):
        import yaml                                   # 不 import .pull：gitmode 进 import 环白名单外的大环
        doc = yaml.safe_load((ws_dir / "workspace.yaml").read_text(encoding="utf-8")) or {}
        return str(doc.get("id") or ws_dir.name)
    raise FileNotFoundError(f)


def check_push_access(ws_dir: Path | str) -> None:
    """收单开收前先核：令牌对这个书仓有没有**推送**权限（克隆只要读权限，推送被拒要等收完才发现，01-01 康熙 403）。
    ``git push --dry-run`` 会走 receive-pack 握手，没写权限时同样回 403；不改远端。没权限抛 GitModeError。"""
    import base64
    tok = os.environ.get(TOKEN_ENV)
    ws_dir = Path(ws_dir)
    cfg: list[str] = []
    if tok:
        hdr = "AUTHORIZATION: basic " + base64.b64encode(f"x-access-token:{tok}".encode()).decode()
        cfg = ["-c", "http.https://github.com/.extraheader=", "-c", f"http.https://github.com/.extraheader={hdr}"]
    r = subprocess.run(["git", "-C", str(ws_dir), *cfg, "push", "--dry-run", "-q", "origin", "HEAD"],
                       capture_output=True, text=True, timeout=300)
    if r.returncode:
        msg = ((r.stderr or r.stdout) or "").strip()[-300:]
        if tok:
            msg = msg.replace(tok, "***")
        raise GitModeError(f"书仓没有推送权限（收完推不上去，不开收）：{msg}")


def unsaved(ws_dir: Path | str) -> str:
    """书仓工作区里还没推上去的东西（未提交改动、未推提交）；干净返回空串。读不出来也当有（宁可报错别删）。"""
    ws_dir = Path(ws_dir)
    scope = _scope_args(ws_dir)      # 只看数据范围：收单自己写的 reports/ 等不算「没推的改动」
    dirty = []
    if scope:
        st = _git(ws_dir, "status", "--porcelain", "--", *scope, check=False)
        if st.returncode:
            return "git status 失败"
        dirty = [l for l in st.stdout.splitlines() if l.strip()]
    if dirty:
        return f"未提交 {len(dirty)} 处（如 {dirty[0][:60]}）"
    ahead = _git(ws_dir, "rev-list", "--count", "@{u}..HEAD", check=False)
    if ahead.returncode == 0 and ahead.stdout.strip() not in ("", "0"):
        return f"有 {ahead.stdout.strip()} 个提交没推上去"
    return ""
