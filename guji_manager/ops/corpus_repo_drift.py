"""钉的语料号与所钉 cv 仓内语料文件对不上：换钉、交单前、`guji status` 时先报出来（GM2 11-30，CV0 要）。

## 为什么要有

语料清单（底库 ``b<M>``＋书库 ``v<N>``＋册层，册 yaml ``corpus: N`` 是总号）里有一半条目是 **cv 仓内文件**
（``root: repo``：``config/dicts/variants*.tsv``、``config/variants/*.json``、``config/groups/*/*``、字表、IDS……，
见 cv ``core/corpus_pin.ITEMS``）。cv 发版改了这些文件，而书只升了 ``cv_version`` 没出新语料号，
真开跑读语料的步时 cv ``require_pin_clean`` 才抛 ``CorpusDrift`` 拒跑（史記钉语料 12＋cv 0.10.3、
#2241 A/B 断在 char_decide；全唐文 11-29 同类）。``guji status`` 那里 cv 只警告一句「清单与当前文件不符」，
不说是 cv 仓内文件、也不说该重出语料号。

这里只读：取册的总号清单里 ``root: repo`` 的条目，按 **sha256** 跟所钉 cv 里的同名文件比（不靠版本号推断）：

* 所钉 cv 就是本机装的 cv（版本号相同）→ 直接读工作树；
* 不同、本机 cv 仓有 ``v<版本>`` 标签 → 读该标签里的文件（``git cat-file``），换钉前就能看出来；
* 都取不到 → 退回比本机装的 cv，并在结果里写明比的是哪个。

结果分三类：改了（sha 不同）、缺了（清单有、cv 里没有）——这两类开跑必撞 ``CorpusDrift``；
新增（cv 里有、清单没登记）——cv 只警告不拒跑，顺带列出。**只提示不拦**：precheck 进 warnings（不改退出码），
status 进报告项。各书自己 ``guji corpus build``（必要时先 ``build-base``）出新号、改钉。
"""
from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from pathlib import Path

from ..util import vcs

SHOW = 6


def _glob_re(pat: str) -> re.Pattern:
    """``Path.glob`` 通配 → 正则（``**/`` 任意层目录、``*`` 不跨 /、``?`` 单字符），给 git 列出的路径匹配用。"""
    out, i = "", 0
    while i < len(pat):
        if pat.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pat.startswith("**", i):
            out += ".*"
            i += 2
        elif pat[i] == "*":
            out += "[^/]*"
            i += 1
        elif pat[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pat[i])
            i += 1
    return re.compile(out + r"\Z")


def _repo_patterns() -> list[str]:
    from .._cv import ITEMS
    return [pat for _g, root, pat in ITEMS if root == "repo"]


CORPUS_PIN = "open_guji_cv/core/corpus_pin.py"


class ItemsUnreadable(Exception):
    """读不出目标提交自己的 corpus_pin.ITEMS。"""


def _target_patterns(repo: Path, commit: str) -> list[str] | None:
    """目标提交自己的 `core/corpus_pin.ITEMS` 里根为 repo 的通配（只读源码、不 import）；读不出返回 None。
    交单预检按目标提交过滤文件，不能用本机装的 cv 的 ITEMS（本机 cv 旧于 0.12.17 时没有 near_groups 条目，
    把目标里的 near_groups 文件当成缺的，12-23 QTW、CV0 误报「缺 6 个」）。"""
    import ast
    raw = _git(repo, "cat-file", "blob", f"{commit}:{CORPUS_PIN}")
    if not raw:
        return None
    try:
        tree = ast.parse(raw.decode("utf-8", "replace"))
    except SyntaxError:
        return None
    for node in tree.body:
        tgt = node.targets[0] if isinstance(node, ast.Assign) and node.targets else getattr(node, "target", None)
        if isinstance(tgt, ast.Name) and tgt.id == "ITEMS" and getattr(node, "value", None) is not None:
            try:
                items = ast.literal_eval(node.value)
            except (ValueError, SyntaxError):
                return None
            return [p for _g, root, p in items if root == "repo"] or None
    return None


def _is_repo_corpus(rel: str, patterns: list[str] | None = None) -> bool:
    from .._cv import _not_corpus
    pats = patterns if patterns is not None else _repo_patterns()
    return not _not_corpus("repo", rel) and any(_glob_re(p).match(rel) for p in pats)


def _git(repo: Path, *args: str, data: bytes | None = None) -> bytes | None:
    try:
        r = vcs.git(repo, *args, check=False, text=False, input=data, timeout=120, harden=False)
    except Exception:  # noqa: BLE001 —— 没装 git、不是仓：退回比工作树
        return None
    return r.stdout if r.returncode == 0 else None


def _resolve_ref(repo: Path, cv: str) -> str | None:
    for ref in (f"refs/tags/v{cv}", f"refs/tags/{cv}", cv):
        out = _git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        if out:
            return out.decode().strip()
    return None


REGISTRY = "config/corpus-registry.json"


def _registry_items(raw: bytes | None, patterns: list[str] | None = None) -> dict[str, str]:
    """cv ``config/corpus-registry.json`` 里的 {路径: sha256}：``corpus/external/*`` 自 cv #2725 起不进 git、按登记存 R2，
    树里（标签、工作树）永远没有这些文件，不能算缺；以登记的 sha 为准（真取回时 cv 自会按 sha 校验）。"""
    if not raw:
        return {}
    try:
        import json
        items = json.loads(raw).get("items", [])
    except Exception:  # noqa: BLE001
        return {}
    return {it["path"]: it["sha256"] for it in items
            if isinstance(it, dict) and it.get("path") and it.get("sha256") and _is_repo_corpus(it["path"], patterns)}


def _ref_files(repo: Path, commit: str, strict: bool = False) -> dict[str, str]:
    """标签里语料类仓内文件的 {相对路径: sha256}（一次 ls-tree＋cat-file --batch）；git 里没有、登记在 R2 的并进来。
    通配先取目标提交自己的 ITEMS；读不出时 strict＝抛 ItemsUnreadable（交单预检：不拿本机旧 cv 的表去量），否则退回本机装的 cv 的。"""
    pats = _target_patterns(repo, commit)
    if pats is None and strict and _git(repo, "cat-file", "-e", f"{commit}:{CORPUS_PIN}") is not None:
        raise ItemsUnreadable(commit)         # 文件在、读不出 ITEMS；文件根本没有＝目标早于 ITEMS 这套机制，退回本机的表
    reg = _registry_items(_git(repo, "cat-file", "blob", f"{commit}:{REGISTRY}"), pats)
    res = _ref_git_files(repo, commit, pats)
    for p, s in reg.items():
        res.setdefault(p, s)
    return res


def _ref_git_files(repo: Path, commit: str, patterns: list[str] | None = None) -> dict[str, str]:
    out = _git(repo, "ls-tree", "-r", "--full-tree", commit, "--", "config", "corpus")
    if out is None:
        return {}
    blobs: list[tuple[str, str]] = []
    for line in out.decode("utf-8", "surrogateescape").splitlines():
        meta, _, path = line.partition("\t")
        parts = meta.split()
        if len(parts) == 3 and parts[1] == "blob" and _is_repo_corpus(path, patterns):
            blobs.append((path, parts[2]))
    if not blobs:
        return {}
    raw = _git(repo, "cat-file", "--batch", data="".join(f"{oid}\n" for _p, oid in blobs).encode())
    if raw is None:
        return {}
    res, pos = {}, 0
    for path, _oid in blobs:
        nl = raw.index(b"\n", pos)
        size = int(raw[pos:nl].split()[2])
        body = raw[nl + 1: nl + 1 + size]
        res[path] = hashlib.sha256(body).hexdigest()
        pos = nl + 1 + size + 1
    return res


def _tree_files() -> dict[str, str]:
    """本机装的 cv 工作树里语料类仓内文件（与 cv `collect` 的 repo 根同一套通配）。"""
    from .._cv import _not_corpus
    from .._cv import core_corpus_pin_REPO_ROOT as root
    root = Path(root)
    res = {}
    for pat in _repo_patterns():
        for p in sorted(root.glob(pat)):
            rel = p.relative_to(root).as_posix()
            if p.is_file() and rel not in res and not _not_corpus("repo", rel):
                res[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    reg = root / REGISTRY
    for p, sha in _registry_items(reg.read_bytes() if reg.is_file() else None).items():
        res.setdefault(p, sha)
    return res


def installed_cv() -> str:
    from .corpus_pack import _cv_version
    return _cv_version()


@lru_cache(maxsize=16)
def cv_files(cv: str | None) -> tuple[dict[str, str], str]:
    """所钉 cv 的语料类仓内文件 {路径: sha256}，与「比的是哪个 cv」的说明。"""
    here = installed_cv()
    want = (cv or "").lstrip("v")
    if not want or want == here:
        return _tree_files(), f"本机 cv {here}"
    from .._cv import core_corpus_pin_REPO_ROOT as root
    commit = _resolve_ref(Path(root), want)
    if commit:
        files = _ref_files(Path(root), commit)
        if files:
            return files, f"cv {want}（标签 {commit[:10]}）"
    return _tree_files(), f"本机 cv {here}（本机 cv 仓没有 v{want} 标签，退回比装着的；换钉后在 {want} 上再核一次）"


def drift(ws: Path, corpus: int, vol: str | None, cv: str | None) -> dict:
    """{changed, missing, extra, against, n_repo}；清单读不到 → {"error": …}。"""
    from .._cv import core_corpus_pin_load_manifest as load_manifest
    try:
        man = load_manifest(ws, corpus, vol)
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}
    want = {it["path"]: it["sha256"] for it in man.get("items", []) if it.get("root") == "repo"}
    from .._cv import _not_corpus
    want = {p: s for p, s in want.items() if not _not_corpus("repo", p)}
    have, against = cv_files(cv)
    return {"changed": sorted(p for p, s in want.items() if p in have and have[p] != s),
            "missing": sorted(p for p in want if p not in have),
            "extra": sorted(p for p in have if p not in want) if want else [],
            "against": against, "n_repo": len(want)}


NEAR_GROUPS = "config/near_groups/"


def near_hint(bad: list[str]) -> str:
    """不符的文件全是形近字组登记表（``config/near_groups/``，cv v0.12.16 起进底库清单）时的一句说明：
    要么钉的底库是新的而这版 cv 太旧，要么这版 cv 带登记表而钉的底库不对；cv 的 CorpusDrift 报错里会写明该钉的底库号。"""
    if bad and all(b.startswith(NEAR_GROUPS) or b.startswith("repo:" + NEAR_GROUPS) for b in bad):
        return ("（只有形近字组登记表 config/near_groups/ 对不上：钉的底库与这版 cv 的登记表版本不配，"
                "按 cv 报错里写的底库号 guji corpus pin --global-ver <号> 改钉，或换成与底库同版的 cv）")
    return ""


def message(vol: str, corpus: int, d: dict) -> str | None:
    """一行提示（没问题 → None）。新增文件单独不报（cv 只警告），跟在改了/缺了后面带一句。"""
    if d.get("error") or not (d.get("changed") or d.get("missing")):
        return None
    bad = d["changed"] + d["missing"]
    parts = []
    if d["changed"]:
        parts.append(f"改了 {len(d['changed'])}")
    if d["missing"]:
        parts.append(f"缺 {len(d['missing'])}")
    tail = f"…另 {len(bad) - SHOW} 个" if len(bad) > SHOW else ""
    extra = f"；另 cv 新增未登记 {len(d['extra'])} 个" if d.get("extra") else ""
    return (f"{vol}：钉的语料 corpus {corpus} 早于{d['against']}的仓内语料文件（{'、'.join(parts)}：{'、'.join(bad[:SHOW])}{tail}{extra}）。"
            f"{near_hint(bad)}读语料的步开跑会撞 CorpusDrift——请本书重出语料号（cv 仓文件改了要先 guji corpus build-base 出底库，再 guji corpus build／pin 改钉）")


def check_books(rows: list[dict], ws: Path | None, cv: str | None = None) -> list[str]:
    """precheck 用：rows 是 `precheck.check` 的 [{book, pins}]。同一清单（总号＋册层）＋同一 cv 只算一次。
    cv 给了（交单 --cv）就按它比，否则按各册生效的 cv_version。"""
    if ws is None:
        return []
    out, seen = [], {}
    for r in rows:
        n = (r["pins"].get("corpus") or (None, ""))[0]
        if not isinstance(n, int):
            continue
        want_cv = cv or (r["pins"].get("cv_version") or (None, ""))[0]
        d = drift(ws, n, r["book"], want_cv)
        key = (n, tuple(d.get("changed", ())), tuple(d.get("missing", ())), d.get("against"))
        m = message(r["book"], n, d)
        if not m:
            continue
        if key in seen:                     # 同一批差异只列一次，后面的册并进去
            seen[key].append(r["book"])
            continue
        seen[key] = [r["book"]]
        out.append(key)
    msgs = []
    for key in out:
        vols = seen[key]
        r0 = vols[0]
        n = key[0]
        d = {"changed": list(key[1]), "missing": list(key[2]), "extra": [], "against": key[3]}
        label = r0 if len(vols) == 1 else f"{r0} 等 {len(vols)} 册（{'、'.join(vols) if len(vols) <= 6 else '、'.join(vols[:3]) + ' … ' + vols[-1]}）"
        msgs.append(message(label, n, d))
    return msgs


def for_status(book: str) -> dict | None:
    """status 报告项：本册钉了 corpus 时按生效 cv_version 比；没钉 → None。"""
    from .._cv import workspace_root
    from ..jobs.precheck import pins_of
    p = pins_of(book)
    n = (p.get("corpus") or (None, ""))[0]
    if not isinstance(n, int):
        return None
    cv = (p.get("cv_version") or (None, ""))[0]
    d = drift(workspace_root(), n, book, cv)
    d.update(book=book, corpus=n, cv=cv)
    return d


def print_status(d: dict | None) -> None:
    if not d or d.get("error"):
        return
    m = message(d["book"], d["corpus"], d)
    if m:
        print(f"  ⚠ 语料号过旧（报告项，不挡）：{m}")
