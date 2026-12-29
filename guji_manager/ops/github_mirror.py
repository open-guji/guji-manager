"""语料库、模型的 GitHub 副本自动同步（2026-12-29，R2 搬 GitHub 第一批的后续）。

背景：语料库、模型、字体除了在 R2（按 sha 存）还有私有仓库副本，为的是查版本历史、书多了不被 R2 读写卡住。
- ``open-guji-core/guji-corpus``：每个工作区一条分支（``corpus-base``、``book-<书 id>``），一个版本一个提交；
  main 上的 ``versions.tsv``（标签 提交号 说明）和 ``sha-index.tsv``（sha 路径 提交号，读取回退用）记账。
- ``open-guji-core/guji-models``：main 上 ``registry/``、``model-pack/<书 id>/``、cv 登记的模型和字体原路径。

R2 发布是主路径，这里**只是最大努力的旁路**：失败只警告、记进待补队列，绝不让 R2 发布或 ``guji db push`` 失败。
- 钩子：``guji db push`` 之后（本机有新的 ``config/corpus-pack/v<N>``、``corpus-base/b<N>``、``model-pack/m<N>`` 清单）、
  ``guji model|font upload --execute`` 之后自动调。
- ``guji mirror status``：对照中心库清单和副本，列出漏了哪些版；``guji mirror sync [--ws 书]``：补推。
- 关：``GUJI_GITHUB_MIRROR=0``。仓库地址只在下面 ``REPOS`` 一处，或环境变量 ``GUJI_GITHUB_MIRROR_REPOS="语料仓,模型仓"``。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPOS = {"corpus": "open-guji-core/guji-corpus", "models": "open-guji-core/guji-models"}
QUEUE = "pending.json"


def repos() -> dict:
    v = os.environ.get("GUJI_GITHUB_MIRROR_REPOS")
    if v:
        a, b = [x.strip() for x in v.split(",")]
        return {"corpus": a, "models": b}
    return dict(REPOS)


def enabled() -> bool:
    return os.environ.get("GUJI_GITHUB_MIRROR", "1") != "0" and bool(_token())


def _token() -> str:
    for k in ("GUJI_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(k):
            return os.environ[k]
    return ""


_READY: set[str] = set()      # 同一进程里每个仓只拉一次（推完 main 与远端一致）


def _base_url() -> str:
    return os.environ.get("GUJI_GITHUB_MIRROR_URL_BASE", "https://github.com")   # 测试时指到本机 bare 仓


def _root() -> Path:
    return Path(os.environ.get("GUJI_GITHUB_MIRROR_DIR") or Path.home() / ".cache" / "guji-github-mirror")


def label_of(kind: str, ws: str, n: int) -> tuple[str, str]:
    """(版本标签, 分支)。kind: base（全局底库 b<N>）、book（书库 v<N>）、model（模型包 m<N>）。"""
    if kind == "base":
        return f"base-b{n}", "corpus-base"
    if kind == "book":
        return f"{ws}-v{n}", f"book-{ws}"
    return f"{ws}-m{n}", "main"


def kind_of_path(ws: str, src_path: str) -> tuple[str, int] | None:
    m = re.fullmatch(r"config/(corpus-base/b|corpus-pack/v|model-pack/m)(\d+)/manifest\.json", src_path)
    if not m:
        return None
    k = {"corpus-base/b": "base", "corpus-pack/v": "book", "model-pack/m": "model"}[m.group(1)]
    if k == "book" and ws == "corpus-base":
        k = "base"
    return k, int(m.group(2))


class Repo:
    """本机缓存里的一个仓库克隆；git 认证用请求头，令牌不出现在命令行输出和远程地址里。"""

    def __init__(self, name: str):
        self.name = name
        self.dir = _root() / name.replace("/", "__")

    def git(self, *a, check=True) -> subprocess.CompletedProcess:
        basic = base64.b64encode(f"x-access-token:{_token()}".encode()).decode()
        cmd = ["git", "-C", str(self.dir), "-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}",
               "-c", "user.name=guji-mirror", "-c", "user.email=guji@users.noreply.github.com", *a]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if check and r.returncode:
            raise RuntimeError(f"git {a[0]} 失败：{r.stderr.strip()[:300].replace(_token(), '***')}")
        return r

    def ready(self) -> None:
        if self.name in _READY:
            return
        _READY.add(self.name)
        if not (self.dir / ".git").exists():
            self.dir.parent.mkdir(parents=True, exist_ok=True)
            basic = base64.b64encode(f"x-access-token:{_token()}".encode()).decode()
            r = subprocess.run(["git", "-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}", "clone", "-q",
                                f"{_base_url()}/{self.name}", str(self.dir)], capture_output=True, text=True)
            if r.returncode:
                raise RuntimeError(f"克隆 {self.name} 失败：{r.stderr.strip()[:200].replace(_token(), '***')}")
        self.git("fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*")
        self.git("checkout", "-q", "-f", "main")
        self.git("reset", "-q", "--hard", "origin/main")

    def branch_exists(self, br: str) -> bool:
        return self.git("rev-parse", "-q", "--verify", f"refs/remotes/origin/{br}", check=False).returncode == 0

    def versions(self) -> set[str]:
        p = self.dir / "versions.tsv"
        return {ln.split("\t")[0] for ln in p.read_text(encoding="utf-8", errors="replace").splitlines() if ln} if p.exists() else set()


def _wipe(d: Path) -> None:
    for f in d.iterdir():
        if f.name != ".git":
            shutil.rmtree(f) if f.is_dir() else f.unlink()


def _blobs(items: list[dict]) -> dict[str, Path]:
    """sha → 本机缓存文件（R2 优先，缺的 cv 自带 GitHub 回退）；取不到的不在结果里。"""
    from .._cv import BlobCache, WorkerSource
    shas = sorted({it["sha256"] for it in items if it.get("sha256")})
    cache = BlobCache()
    cache.ensure(WorkerSource(), shas, ext="txt")
    return {s: cache.path(s) for s in shas if cache.has(s)}


def _append(path: Path, lines: list[str]) -> None:
    old = path.read_text() if path.exists() else ""
    path.write_text(old + "".join(x + "\n" for x in lines))


def mirror_version(kind: str, ws: str, n: int, manifest: dict) -> str:
    """把一个版本放进副本并推送。已有就跳过。返回 ``skip``／``pushed``；失败抛 RuntimeError。"""
    cfg = repos()
    label, branch = label_of(kind, ws, n)
    repo = Repo(cfg["models" if kind == "model" else "corpus"])
    repo.ready()
    if label in repo.versions():
        return "skip"
    items = [it for it in manifest.get("items", []) if it.get("sha256")]
    blobs = _blobs(items)
    note = (manifest.get("note") or "").replace("\n", " ")[:200]
    meta = {k: v for k, v in manifest.items() if k != "items"}
    if kind == "model":
        base = repo.dir / "model-pack" / ws
        base.mkdir(parents=True, exist_ok=True)
        (base / f"m{n}.manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
        miss = []
        for it in items:
            if it["sha256"] in blobs:
                dst = base / "files" / it["path"]
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(blobs[it["sha256"]], dst)
            else:
                miss.append(it["path"])
        repo.git("add", "-A")
        repo.git("commit", "-q", "--allow-empty", "-m", f"{label}: {note}" + (f"（缺 {len(miss)} 个文件，不在 R2）" if miss else ""))
        sha = repo.git("rev-parse", "HEAD").stdout.strip()
        _append(repo.dir / "sha-index.tsv", [f"{it['sha256']}\tmodel-pack/{ws}/files/{it['path']}\t{sha}" for it in items if it["sha256"] in blobs])
        _append(repo.dir / "versions.tsv", [f"{label}\t{sha}\t{note[:80]}"])
        repo.git("add", "-A")
        repo.git("commit", "-q", "-m", f"索引：{label}")
        repo.git("push", "-q", "origin", "main")
        return "pushed"
    # 语料：每个工作区一条分支，一个版本一个提交（内容整份重建，和首次搬迁一致）
    if repo.branch_exists(branch):
        repo.git("checkout", "-q", "-f", "-B", branch, f"origin/{branch}")
    else:
        repo.git("checkout", "-q", "--orphan", branch)
        repo.git("rm", "-rfq", "--ignore-unmatch", ".", check=False)
    _wipe(repo.dir)
    miss = set()
    for it in items:
        if it["sha256"] in blobs:
            dst = repo.dir / it["path"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(blobs[it["sha256"]], dst)
        else:
            miss.add(it["path"])
    (repo.dir / "MANIFEST_META.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    (repo.dir / "MISSING.txt").write_text("\n".join(sorted(miss)) + "\n")
    repo.git("add", "-A")
    repo.git("commit", "-q", "--allow-empty", "-m", f"{branch} {n}: {note}")
    sha = repo.git("rev-parse", "HEAD").stdout.strip()
    repo.git("push", "-q", "origin", f"HEAD:refs/heads/{branch}")
    repo.git("checkout", "-q", "-f", "main")
    repo.git("reset", "-q", "--hard", "origin/main")
    _append(repo.dir / "versions.tsv", [f"{label}\t{sha}\t{branch} {n}: {note[:80]}"])
    seen = {ln.split("\t")[0] for ln in (repo.dir / "sha-index.tsv").read_text().splitlines()} if (repo.dir / "sha-index.tsv").exists() else set()
    _append(repo.dir / "sha-index.tsv", [f"{it['sha256']}\t{it['path']}\t{sha}" for it in items if it["sha256"] in blobs and it["sha256"] not in seen])
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", f"索引：{label}")
    repo.git("push", "-q", "origin", "main")
    return "pushed"


# ---------- 待补队列（失败时记一笔，看得出漏了哪版）----------
def _queue_path() -> Path:
    return _root() / QUEUE


def _queue_load() -> dict:
    p = _queue_path()
    return json.loads(p.read_text()) if p.exists() else {}


def _queue_save(q: dict) -> None:
    _queue_path().parent.mkdir(parents=True, exist_ok=True)
    _queue_path().write_text(json.dumps(q, ensure_ascii=False, indent=1))


def _try(kind: str, ws: str, n: int, manifest: dict, out: dict) -> None:
    label = label_of(kind, ws, n)[0]
    q = _queue_load()
    try:
        out[label] = mirror_version(kind, ws, n, manifest)
        q.pop(label, None)
    except Exception as e:  # noqa: BLE001  旁路：任何失败都只警告
        out[label] = f"失败：{e}"
        q[label] = {"kind": kind, "ws": ws, "n": n, "error": str(e)[:300]}
        print(f"⚠️  GitHub 副本没推上（R2 不受影响，稍后 `guji mirror sync` 补推）：{label}：{str(e)[:160]}", file=sys.stderr)
    _queue_save(q)


def after_push(ws_dir: Path, ws_id: str | None = None) -> dict:
    """``guji db push`` 之后调：本机数据目录里的新清单推进副本。没有新版本时不碰网络。"""
    if not enabled():
        return {}
    try:
        from ..datastore.workcopy import data_dir
        data = Path(data_dir(Path(ws_dir)))
    except Exception:  # noqa: BLE001
        return {}
    ws = ws_id or Path(ws_dir).name
    done = _queue_load().get("_done", [])
    out: dict = {}
    todo = []
    for p in sorted((data / "config").glob("*/*/manifest.json")) if (data / "config").exists() else []:
        k = kind_of_path(ws, str(p.relative_to(data)).replace(os.sep, "/"))
        if not k:
            continue
        label = label_of(k[0], ws, k[1])[0]
        if label not in done:
            todo.append((k, label, p))
    for (kind, n), label, p in todo:
        try:
            man = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        _try(kind, ws, n, man, out)
        if not out[label].startswith("失败"):
            q = _queue_load()
            q["_done"] = sorted(set(q.get("_done", [])) | {label})
            _queue_save(q)
    return out


def after_upload_registry(kind: str) -> dict:
    """``guji model|font upload --execute`` 之后：cv 登记表里的文件放进 guji-models（models/ fonts/ 原路径）。"""
    if not enabled():
        return {}
    try:
        from .._cv import BlobCache, WorkerSource  # noqa: F401
        import open_guji_cv
        cfg = Path(open_guji_cv.__file__).resolve().parent.parent / "config" / f"{kind}-registry.json"
        reg = json.loads(cfg.read_text())
        repo = Repo(repos()["models"])
        repo.ready()
        items = reg["items"]
        blobs = _blobs(items)
        changed = 0
        for it in items:
            if it["sha256"] in blobs:
                dst = repo.dir / it["path"]
                if not dst.exists() or hashlib.sha256(dst.read_bytes()).hexdigest() != it["sha256"]:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(blobs[it["sha256"]], dst)
                    changed += 1
        (repo.dir / "registry").mkdir(exist_ok=True)
        shutil.copyfile(cfg, repo.dir / "registry" / f"{kind}-registry.json")
        repo.git("add", "-A")
        if repo.git("diff", "--cached", "--quiet", check=False).returncode == 0:
            return {kind: "skip"}
        repo.git("commit", "-q", "-m", f"{kind} 登记表更新（{changed} 个文件变动）")
        sha = repo.git("rev-parse", "HEAD").stdout.strip()
        have = {ln.split("\t")[0] for ln in (repo.dir / "sha-index.tsv").read_text().splitlines()}
        _append(repo.dir / "sha-index.tsv", [f"{it['sha256']}\t{it['path']}\t{sha}" for it in items if it["sha256"] in blobs and it["sha256"] not in have])
        repo.git("add", "-A")
        repo.git("commit", "-q", "-m", f"索引：{kind} 登记表")
        repo.git("push", "-q", "origin", "main")
        return {kind: "pushed"}
    except Exception as e:  # noqa: BLE001
        print(f"⚠️  GitHub 副本没推上（R2 不受影响，稍后重跑 upload 或 `guji mirror sync`）：{kind} 登记表：{str(e)[:160]}", file=sys.stderr)
        q = _queue_load()
        q[f"registry-{kind}"] = {"kind": "registry", "which": kind, "error": str(e)[:300]}
        _queue_save(q)
        return {kind: f"失败：{e}"}


# ---------- 对照中心库、补推 ----------
def central_manifests(ws: str | None = None) -> list[tuple[str, str, int]]:
    """中心库里所有（工作区, 种类, 版本号）。只读 src_path，不取正文。"""
    from ..bench.release_sample import sql_query
    wss = [ws] if ws else [r[0] for r in sql_query("select ws from workspaces")]
    out = []
    for w in wss:
        for pat in ("config/corpus-pack/v%/manifest.json", "config/corpus-base/b%/manifest.json", "config/model-pack/m%/manifest.json"):
            for (sp,) in sql_query("select src_path from files where ws=? and src_path like ?", [w, pat]):
                k = kind_of_path(w, sp)
                if k:
                    out.append((w, k[0], k[1]))
    return out


def status(ws: str | None = None) -> dict:
    cfg = repos()
    have = {}
    for key in ("corpus", "models"):
        r = Repo(cfg[key])
        r.ready()
        have[key] = r.versions()
    allv = have["corpus"] | have["models"]
    missing = [label_of(k, w, n)[0] for w, k, n in central_manifests(ws) if label_of(k, w, n)[0] not in allv]
    q = {k: v for k, v in _queue_load().items() if k != "_done"}
    return {"missing": sorted(missing), "queue": q, "mirrored": len(allv)}


def sync(ws: str | None = None, execute: bool = False) -> dict:
    from ..bench.release_sample import sql_query
    st = status(ws)
    out = {"missing": st["missing"], "results": {}}
    if not execute or not st["missing"]:
        return out
    want = set(st["missing"])
    for w, k, n in central_manifests(ws):
        label = label_of(k, w, n)[0]
        if label not in want:
            continue
        sp = {"base": f"config/corpus-base/b{n}/manifest.json", "book": f"config/corpus-pack/v{n}/manifest.json",
              "model": f"config/model-pack/m{n}/manifest.json"}[k]
        rows = sql_query("select raw from files where ws=? and src_path=?", [w, sp])
        if rows:
            _try(k, w, n, json.loads(rows[0][0]), out["results"])
    return out
