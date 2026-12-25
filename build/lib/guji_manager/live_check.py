"""`guji live-check <text_id> [--vol N …]`：「已上站」自检（GM4 12-06，Book 派单下一步可修复 #7）。

出 v0.1 后、对外说「已上站」之前跑。三项都过才许说：
1. book-text **main** 上这一册 char/cord 文件在、index.json 登记了这一章（只在 dev 不算）；
2. IIIF manifest（data.openguji.com/iiif/<书>/<册>/manifest.json）返回 200 且 canvas 数 ≥ 章页数；
3. 网站待审接口读得回（读者侧，走 Worker /v1/web/pending-doc）；给出读回的待审格数（册号写法试 01／001／1，都答「无」算读不回）。
任一项不齐退出码 1，并逐项写明读了哪个分支／哪个 URL。只读，不写库。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from .util import vcs

BOOK_TEXT = "https://github.com/open-guji/book-text"
MANIFEST = "https://data.openguji.com/iiif/{text_id}/{vol}/manifest.json"


def bt_dir(text_id: str) -> str:
    return f"Book/{text_id[-3]}/{text_id[-2]}/{text_id[-1]}/{text_id}/default"


def page_count(pages: str | None) -> int | None:
    """章 `pages` 字段（`1-68`、`5`、`1-3,7-9`）→ 页数；认不出返回 None。"""
    if not pages or not re.fullmatch(r"[\d\-,\s]+", str(pages)):
        return None
    n = 0
    for part in str(pages).split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            n += int(b) - int(a) + 1
        elif part:
            n += 1
    return n


def vol_variants(n: int) -> list[str]:
    """册号在 IIIF／待审接口里的写法：两位、三位（全唐文）、不补位，都试。"""
    out = [f"{n:02d}", f"{n:03d}", str(n)]
    return list(dict.fromkeys(out))


def _git(cwd, *a) -> str:
    p = vcs.git(cwd, *a, check=False, harden=False)
    if p.returncode:
        raise RuntimeError(f"git {' '.join(a[:2])} 失败：{(p.stderr or p.stdout).strip()[-300:]}")
    return p.stdout


def read_branch(repo: Path, branch: str, text_id: str) -> tuple[dict | None, set[str]]:
    """某分支上该书 default 的 index.json（解析后）与文件名集合。书在该分支没有则 (None, 空集)。"""
    d = bt_dir(text_id)
    ref = f"refs/remotes/origin/{branch}"
    names = {x.rsplit("/", 1)[-1] for x in _git(repo, "ls-tree", "-r", "--name-only", ref, d + "/").splitlines()
             if x.count("/") == d.count("/") + 1}
    if "index.json" not in names:
        return None, names
    return json.loads(_git(repo, "show", f"{ref}:{d}/index.json")), names


def _get(url: str, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "guji-live-check"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception as e:  # 网络层
        return 0, str(e).encode()


def check_manifest(text_id: str, n: int, need_pages: int | None, get=_get) -> tuple[bool, str]:
    tried = []
    for v in vol_variants(n):
        url = MANIFEST.format(text_id=text_id, vol=v)
        st, body = get(url)
        tried.append(f"{url}→{st}")
        if st == 200:
            try:
                k = len(json.loads(body).get("items") or [])
            except Exception:
                return False, f"{url} 返回 200 但不是 manifest JSON"
            if need_pages and k < need_pages:
                return False, f"{url} 只有 {k} 个 canvas，章要 {need_pages} 页"
            return True, f"{url} 200，{k} 个 canvas"
    return False, "manifest 都读不到：" + "；".join(tried)


def check_site(text_id: str, n: int, pending=None) -> tuple[bool, str]:
    """待审接口读得回（Worker /v1/web/pending-doc，12-24 起；found=false＝这写法下没有待审，换下一种册号写法再试；读失败不当成没有）。
    `pending(text_id, vol)` 缺省 `pending_doc.fetch_pending_doc`（测试注入）。"""
    from .pending_doc import PendingDocError, fetch_pending_doc
    pending = pending or fetch_pending_doc
    tried = []
    for v in vol_variants(n):
        try:
            d = pending(text_id, v)
        except PendingDocError as e:
            tried.append(f"{v}→{e}")
            continue
        if d.get("found") is False:
            tried.append(f"{v}→无（found=false）")      # 「无」多半是册号写法不对，换下一种写法再试
            continue
        items = d.get("items") or d.get("cells") or d.get("pending") or []
        k = len(items) if hasattr(items, "__len__") else "?"
        return True, f"pending-doc {text_id}/{v} 读回待审 {k} 格"
    return False, "网站待审接口读不回：" + "；".join(tried)


def check_vol(text_id: str, ch: dict, main_idx: dict | None, main_files: set[str], get=_get, pending=None) -> list[tuple[str, bool, str]]:
    n = ch.get("n")
    res: list[tuple[str, bool, str]] = []
    want = [ch.get(k) for k in ("char_file", "cord_file") if ch.get(k)] or [f"{ch.get('file')}.char.json", f"{ch.get('file')}.cord.json"]
    missing = [f for f in want if f not in main_files]
    mch = next((c for c in (main_idx or {}).get("chapters", []) if c.get("n") == n), None)
    if main_idx is None:
        res.append(("main", False, "book-text main 上没有这本书（index.json 不在）：只在 dev，没合 main"))
    elif missing or mch is None:
        why = (f"缺文件 {missing}" if missing else "") + ("；index.json 没登记这一章" if mch is None else "")
        res.append(("main", False, "book-text main 上" + why.strip("；")))
    else:
        sv = ch.get("text_version")
        res.append(("main", True, f"main 有 {want}，index 登记 text_version={mch.get('text_version')}（dev 为 {sv}）"))
    res.append(("manifest", *check_manifest(text_id, n, page_count(ch.get("pages")), get)))
    res.append(("site", *check_site(text_id, n, pending)))
    return res


def run(text_id: str, vols: set[int] | None = None, repo: Path | None = None, get=_get) -> int:
    tmp = None
    if repo is None:
        tmp = tempfile.mkdtemp(prefix="livecheck-")
        repo = Path(tmp)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        _git(repo, "remote", "add", "origin", BOOK_TEXT)
        for b in ("dev", "main"):
            _git(repo, "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", f"+refs/heads/{b}:refs/remotes/origin/{b}")
    dev_idx, _ = read_branch(repo, "dev", text_id)
    if dev_idx is None:
        print(f"✗ book-text dev 上没有 {text_id}（读了 {bt_dir(text_id)}/index.json）")
        return 1
    main_idx, main_files = read_branch(repo, "main", text_id)
    bad = 0
    for ch in dev_idx.get("chapters", []):
        if vols and ch.get("n") not in vols:
            continue
        for name, ok, msg in check_vol(text_id, ch, main_idx, main_files, get):
            print(f"{'✓' if ok else '✗'} {text_id} 第{ch.get('n')}册 {name}：{msg}")
            bad += not ok
    print("全部通过，可以说「已上站」" if not bad else f"✗ {bad} 项不齐：不许说「已上站」")
    return 1 if bad else 0


def add_parser(sub) -> None:
    p = sub.add_parser("live-check", help="「已上站」自检：book-text main 有该册、IIIF manifest 200、网站待审读得回（只读）")
    p.add_argument("text_id")
    p.add_argument("--vol", type=int, nargs="*", help="只查这些册（缺省 dev index 里所有章）")
    p.add_argument("--repo", help="已有的 book-text 克隆（要有 origin/dev、origin/main）；缺省临时无 blob 克隆")


def cmd_live_check(a) -> int:
    from .textid import require_text_id
    a.text_id = require_text_id(a.text_id, what="书 ID")
    rc = run(a.text_id, set(a.vol) if a.vol else None, Path(a.repo) if a.repo else None)
    if rc:
        sys.exit(rc)      # 外层 guji 不一定取子命令返回值
    return rc


COMMANDS = {"live-check": (add_parser, cmd_live_check)}
