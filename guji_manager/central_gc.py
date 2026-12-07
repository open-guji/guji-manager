"""中心库定期清理（2026-11-02，A31；方案见 ai-team 通用/中心库维护方案.md）。

现在只清一类：**R2 正式桶里不再有用的产物包**（``pack/products/<工作区>/<册>/<标签>/``）。
产物包只增不改，每重跑一次存一份，殿本 99 册 1800 多份、14 GB，九成以上没人再取。

每册保留（任一条成立就留）：

1. 现行 main（main 指针最新一条）和它之前的 ``--keep-mains`` 份 main（回退用，缺省 1）；
2. 冻结记录（``feedback/lists/freeze/<册>.jsonl`` 的 ``pack``）点名的包；
3. 线上单（``feedback/lists/proofing/<书>/<章>.pending.json``）的 ``cv_commit`` 对得上的最新一份包；
4. ``--keep-days`` 天内存的包（缺省 14，留给对比和返工）；
5. 任务库里排队／在跑的任务点名的包（``base``／``compare_to``），以及这些任务依赖的任务存的包；
6. 标签以 ``freeze-`` 开头的包；
7. 测试集仓（open-guji-dataset）各 bench 分片 ``bench.yaml`` 点名的冻结包：``snapshot_packs``（``{册: 标签}``、
   ``{册: {ws, pack}}`` 或 ``[{ws, vol, pack}]``；以后冻结包都写这里），以及 ``books: [{ws, vol, pack}]``（decide-bench 的写法）。
   bench 的冻结快照多是冻结当时的 main 包，换两次 main 就过了第 1 条（11-28 rough-bench 冻结包被清，CV4）。
   读不了测试集仓时 ``--apply`` 拒删。

其余列为可删。缺省只列清单（``--out`` 写 TSV），``--apply`` 才删，要正式令牌（``GUJI_DATA_TOKEN_PROD``）。
main 指针（``main-ptr/``）、非 products 前缀（原图、字体库、模板索引）、实验桶一律不动。

    python -m guji_manager.central_gc [--ws siku-zongmu] [--keep-days 14] [--keep-mains 1] [--out 清单.tsv]
    python -m guji_manager.central_gc --apply --from-list 清单.tsv      # 照已审过的清单删
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

MAIN_DIR = "main-ptr"


@dataclass
class Pack:
    ws: str
    book: str
    label: str
    bytes: int = 0
    keys: list[str] = field(default_factory=list)
    created: str | None = None
    cv_commit: str | None = None
    keep: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"products/{self.ws}/{self.book}/{self.label}"


def _src(write: bool = False):
    from ._cv import WorkerSource
    tok = os.environ.get("GUJI_DATA_TOKEN_PROD" if write else "GUJI_DATA_TOKEN_READ") or os.environ.get("GUJI_DATA_TOKEN")
    if not tok:
        raise SystemExit("缺令牌：只列清单要 GUJI_DATA_TOKEN_READ，--apply 要 GUJI_DATA_TOKEN_PROD")
    return WorkerSource(token=tok, branch="main")


def list_packs(src, ws: str | None = None) -> tuple[dict[tuple, Pack], dict[tuple, list[str]]]:
    """R2 正式桶 products/ 下的包 → {(ws, 册, 标签): Pack}；main 指针 → {(ws, 册): [按时刻排的标签]}。"""
    pre = f"products/{ws}/" if ws else "products/"
    rows = src._call("GET", "/v1/packs", query={"bucket": "main", "prefix": pre})["packs"]
    packs: dict[tuple, Pack] = {}
    ptrs: dict[tuple, list[tuple[str, str]]] = {}
    for r in rows:
        p = r["key"].split("/")
        if len(p) < 5 or p[0] != "products":
            continue
        w, bk = p[1], p[2]
        if p[3] == MAIN_DIR:
            stem = p[4][:-len(".json")] if p[4].endswith(".json") else p[4]
            at, _, label = stem.partition("-")
            ptrs.setdefault((w, bk), []).append((at, label))
            continue
        k = (w, bk, p[3])
        pk = packs.setdefault(k, Pack(w, bk, p[3]))
        pk.bytes += int(r["bytes"])
        pk.keys.append(r["key"])
    mains = {k: [lb for _, lb in sorted(v)] for k, v in ptrs.items()}
    return packs, mains


def read_manifests(src, packs: dict[tuple, Pack], workers: int = 16) -> None:
    def one(pk: Pack):
        if f"{pk.name}/manifest.json" not in pk.keys:
            return
        try:
            m = json.loads(src._call("GET", "/v1/packs/" + f"{pk.name}/manifest.json", query={"bucket": "main"}, raw=True))
        except Exception:                               # noqa: BLE001 —— 读不到就当没有时刻，按「不知道几时存的」处理（不删）
            pk.created = None
            pk.keep.append("manifest 读不到")
            return
        pk.created = m.get("created")
        pk.cv_commit = m.get("cv_commit")
    with cf.ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, packs.values()))


def _file_rows(conn, like: str):
    """files 表按路径前缀取行；大文件（``body_r2=1``）的 raw 不在表里，去 R2 取原文。doc 一律从 raw 解析（files.doc 11-24 起停写）。"""
    for ws, path, raw, body_r2, sha in conn.execute(
            "SELECT ws, src_path, raw, body_r2, sha256 FROM files WHERE src_path LIKE %s", (like,)):
        if body_r2 and not raw:
            backend = getattr(conn, "backend", None)
            if backend is None or not hasattr(backend, "get_body"):
                raise RuntimeError(f"{ws}:{path} 原文在 R2（body_r2），本连接取不到")
            raw = backend.get_body(sha)
        try:
            doc = json.loads(raw) if raw else None
        except ValueError:
            doc = None
        yield ws, path, raw, doc


def job_refs(conn=None) -> set[tuple[str, str]] | None:
    """任务库里排队／在跑的单点名的产物包 → {(册, 标签)}；读不了返回 None。

    任务库是单独的库（美国机 Postgres 或 D1 guji-jobs），不在中心库里：按 ``databases.toml`` 的 ``[jobs]`` 连。
    """
    jobs: set[tuple[str, str]] = set()
    try:
        if conn is None:
            from .jobs import store as S
            conn = S.connect()
        q = ("SELECT j.book, j.spec FROM jobs.job j WHERE j.status IN ('queued', 'running')")
        live = [(b, s) for b, s in conn.execute(q).fetchall()]
        dep_ids = set()
        for b, s in live:
            s = s if isinstance(s, dict) else json.loads(s or "{}")
            for k in ("base", "compare_to"):
                v = s.get(k)
                if isinstance(v, str) and v != "main":
                    jobs.add((b, v))
                elif isinstance(v, dict) and v.get("job"):
                    dep_ids.add(int(v["job"]))
        if dep_ids:
            for (name,) in conn.execute("SELECT name FROM jobs.result WHERE kind='pack' AND job_id = ANY(%s)",
                                        (sorted(dep_ids),)).fetchall():
                jobs.add(("*", name))
    except (Exception, SystemExit) as e:                  # noqa: BLE001 —— 没令牌、连不上
        print(f"⚠️ 读不了任务库（{type(e).__name__}: {str(e)[:120]}）：不按任务保留", file=sys.stderr)
        return None
    return jobs


def db_refs(conn, jobs_conn=None) -> dict:
    """点名产物包的地方：冻结记录、线上单的 cv_commit（中心库），排队／在跑的任务（任务库）。

    ``jobs`` 为 None 表示任务库读不了（``--apply`` 据此拒删）。
    """
    freeze: set[str] = set()
    lines = [raw for _ws, _path, raw, _doc in _file_rows(conn, "feedback/lists/freeze/%")]       # 迁移前的整文件行
    lines += [r[0] for r in conn.execute(                                                          # 逐行表（GM4 11-26 起）
        "SELECT raw FROM list_rows WHERE src_path LIKE %s", ("feedback/lists/freeze/%",))]
    for raw in lines:
        for line in (raw or "").splitlines():
            try:
                p = json.loads(line).get("pack")
            except ValueError:
                continue
            if p:
                freeze.add(p.strip("/"))
    online: dict[tuple, str] = {}      # (ws, 册号三位) → cv_commit
    for ws, path, _raw, doc in _file_rows(conn, "feedback/lists/proofing/%.pending.json"):
        m = re.search(r"/(\w+)\.pending\.json$", path)
        commit = (doc or {}).get("cv_commit") if isinstance(doc, dict) else None
        if m and commit:
            online[(ws, m.group(1))] = commit
    return {"freeze": freeze, "online": online, "jobs": job_refs(jobs_conn)}


DATASET_REPO = "https://github.com/open-guji/open-guji-dataset"


def _snap_entries(doc) -> list[tuple[str | None, str, str]]:
    """一份 bench.yaml → [(ws 或 None, 册, 包标签)]。"""
    out: list[tuple[str | None, str, str]] = []
    if not isinstance(doc, dict):
        return out

    def add(ws, vol, pack):
        if vol is not None and isinstance(pack, str) and pack:
            out.append((str(ws) if ws else None, str(vol), pack.strip("/").rsplit("/", 1)[-1]))
    sp = doc.get("snapshot_packs")
    if isinstance(sp, dict):
        for vol, v in sp.items():
            if isinstance(v, str):
                add(None, vol, v)
            elif isinstance(v, dict):
                add(v.get("ws"), v.get("vol", vol), v.get("pack") or v.get("label"))
    elif isinstance(sp, list):
        for v in sp:
            if isinstance(v, dict):
                add(v.get("ws"), v.get("vol"), v.get("pack") or v.get("label"))
    for v in doc.get("books") or []:
        if isinstance(v, dict) and v.get("pack"):
            add(v.get("ws"), v.get("vol"), v["pack"])
    return out


def bench_snapshot_refs(root=None, cache=None) -> set[tuple[str | None, str, str]] | None:
    """测试集仓里所有 ``bench.yaml`` 点名的冻结包 → {(ws 或 None, 册, 标签)}；读不了返回 None。

    本机有测试集仓（``GUJI_DATASET_DIR`` 或 cv 旁边的 open-guji-dataset）就读工作副本；没有就无内容克隆
    （``--filter=blob:none --no-checkout``）到 ``cache``（缺省 ``$GUJI_DATA_HOME/bench-cache/dataset-gc``），
    只按需取 bench.yaml 这几个文件，取默认分支最新。"""
    import subprocess
    from pathlib import Path

    import yaml
    try:
        if root is None:
            from ._cv import default_dataset_root
            root = default_dataset_root()
        root = Path(root)
        docs: list[str] = []
        if root.exists():
            docs = [q.read_text(encoding="utf-8") for q in sorted(root.glob("**/bench.yaml")) if ".git" not in q.parts]
        else:
            if cache is None:
                from ._cv import data_home
                cache = data_home() / "bench-cache" / "dataset-gc"
            cache = Path(cache)

            def git(*a):
                return subprocess.run(["git", *a], cwd=cache if (cache / ".git").exists() else None,
                                      capture_output=True, text=True, check=True).stdout
            if not (cache / ".git").exists():
                cache.parent.mkdir(parents=True, exist_ok=True)
                git("clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout", DATASET_REPO, str(cache))
            else:
                git("fetch", "-q", "--depth", "1", "origin", "HEAD")
                git("update-ref", "HEAD", "FETCH_HEAD")
            names = [n for n in git("ls-tree", "-r", "--name-only", "HEAD").splitlines()
                     if n == "bench.yaml" or n.endswith("/bench.yaml")]
            docs = [git("show", f"HEAD:{n}") for n in names]
        refs: set[tuple[str | None, str, str]] = set()
        for t in docs:
            refs.update(_snap_entries(yaml.safe_load(t)))
        return refs
    except Exception as e:                                # noqa: BLE001 —— 没网、没权限、yaml 坏了
        print(f"⚠️ 读不了测试集仓的 bench.yaml（{type(e).__name__}: {str(e)[:160]}）：不按 bench 冻结包保留",
              file=sys.stderr)
        return None


def _vol_key(book: str) -> str:
    # 定宽三位（尾部数字 zfill(3)），与比较键／R2 键口径不同，见 `guji_manager/volkey.py`。
    m = re.search(r"(\d+)$", book)
    return m.group(1).zfill(3) if m else book


def plan(packs: dict[tuple, Pack], mains: dict[tuple, list[str]], refs: dict, *, keep_days: int = 14,
         keep_mains: int = 1, now: datetime | None = None) -> list[Pack]:
    """给每份包标上保留理由（``keep``）；返回可删的（没有任何理由的）。"""
    now = now or datetime.now(timezone.utc)
    cut = (now - timedelta(days=keep_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    by_book: dict[tuple, list[Pack]] = {}
    for pk in packs.values():
        by_book.setdefault((pk.ws, pk.book), []).append(pk)
    for (ws, bk), items in by_book.items():
        hist = mains.get((ws, bk), [])
        cur = hist[-1] if hist else None
        prev = set(hist[-1 - keep_mains:-1]) if keep_mains > 0 and len(hist) > 1 else set()
        commit = refs["online"].get((ws, _vol_key(bk)))
        online_pick = None
        if commit:
            cand = sorted((p for p in items if p.cv_commit == commit), key=lambda p: p.created or "")
            online_pick = cand[-1].label if cand else None
        for pk in items:
            if pk.label == cur:
                pk.keep.append("现行 main")
            elif pk.label in prev:
                pk.keep.append("上一份 main")
            if pk.name in refs["freeze"] or pk.label.startswith("freeze-"):
                pk.keep.append("冻结")
            if pk.label == online_pick:
                pk.keep.append("线上单所用版本")
            if pk.created is None or pk.created >= cut:
                pk.keep.append(f"{keep_days} 天内" if pk.created else "不知存于何时")
            jobs = refs.get("jobs") or set()
            if (bk, pk.label) in jobs or ("*", pk.label) in jobs:
                pk.keep.append("排队任务要用")
            snaps = refs.get("bench") or set()
            if (ws, bk, pk.label) in snaps or (None, bk, pk.label) in snaps:
                pk.keep.append("bench 冻结包")
    return sorted((p for p in packs.values() if not p.keep), key=lambda p: (p.ws, p.book, p.created or ""))


def write_list(path: str, drop: list[Pack]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["ws", "book", "label", "bytes", "created", "files"])
        for p in drop:
            w.writerow([p.ws, p.book, p.label, p.bytes, p.created or "", len(p.keys)])


def apply(src, drop: list[Pack], workers: int = 8) -> tuple[int, int]:
    """逐个删包里的对象（manifest 最后删，删一半断了下次还认得出是包）。返回 (删掉的对象数, 字节)。"""
    def one(pk: Pack) -> int:
        keys = sorted(pk.keys, key=lambda k: k.endswith("/manifest.json"))
        for k in keys:
            src._call("DELETE", "/v1/packs/" + k, query={"bucket": "main"})
        return len(keys)
    n = 0
    with cf.ThreadPoolExecutor(workers) as ex:
        for got in ex.map(one, drop):
            n += got
    return n, sum(p.bytes for p in drop)


def summary(packs: dict[tuple, Pack], drop: list[Pack]) -> dict:
    tot = sum(p.bytes for p in packs.values())
    gone = sum(p.bytes for p in drop)
    why: dict[str, int] = {}
    for p in packs.values():
        for k in p.keep:
            why[k] = why.get(k, 0) + 1
    return {"packs": len(packs), "bytes": tot, "drop_packs": len(drop), "drop_bytes": gone,
            "keep_packs": len(packs) - len(drop), "keep_reasons": why,
            "books": len({(p.ws, p.book) for p in packs.values()})}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="guji-manager central-gc", description=__doc__.split("\n\n")[0])
    ap.add_argument("--ws", default=None, help="只看这个工作区（缺省全部）")
    ap.add_argument("--keep-days", type=int, default=14)
    ap.add_argument("--keep-mains", type=int, default=1, help="现行 main 之外再留几份旧 main")
    ap.add_argument("--out", default=None, help="可删清单写成 TSV")
    ap.add_argument("--from-list", default=None, help="--apply 时只删这份清单里、且现在仍判为可删的包")
    ap.add_argument("--apply", action="store_true", help="真删（要 GUJI_DATA_TOKEN_PROD）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    src = _src(write=a.apply)
    packs, mains = list_packs(src, a.ws)
    read_manifests(src, packs)
    from ._cv import connect
    with connect() as conn:
        refs = db_refs(conn)
    refs["bench"] = bench_snapshot_refs()
    drop = plan(packs, mains, refs, keep_days=a.keep_days, keep_mains=a.keep_mains)
    if a.from_list:
        with open(a.from_list, encoding="utf-8") as f:
            listed = {(r["ws"], r["book"], r["label"]) for r in csv.DictReader(f, delimiter="\t")}
        drop = [p for p in drop if (p.ws, p.book, p.label) in listed]
    if a.out:
        write_list(a.out, drop)
    s = summary(packs, drop)
    if a.apply:
        if not a.from_list:
            raise SystemExit("--apply 要配 --from-list（先出清单、给用户看过再删）")
        if refs["jobs"] is None:
            raise SystemExit("--apply 要能读任务库（排队／在跑的单点名的包不能删）：先配好 [jobs] 的令牌")
        if refs["bench"] is None:
            raise SystemExit("--apply 要能读测试集仓 bench.yaml（bench 冻结包不能删）：克隆 open-guji-dataset 或设 GUJI_DATASET_DIR")
        n, b = apply(src, drop)
        s["deleted_objects"], s["deleted_bytes"] = n, b
    if a.json:
        print(json.dumps(s, ensure_ascii=False, indent=1))
    else:
        print(f"产物包 {s['packs']} 份（{s['books']} 册）{s['bytes'] / 1e9:.2f} GB；"
              f"可删 {s['drop_packs']} 份 {s['drop_bytes'] / 1e9:.2f} GB，留 {s['keep_packs']} 份")
        print("保留理由：" + "、".join(f"{k} {v}" for k, v in sorted(s["keep_reasons"].items(), key=lambda x: -x[1])))
        if a.apply:
            print(f"已删 {s['deleted_objects']} 个对象，{s['deleted_bytes'] / 1e9:.2f} GB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
