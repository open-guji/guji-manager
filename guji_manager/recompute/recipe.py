"""自动重算 W2（上）：配方回取——现行 main 包 → 产出它的任务单 → 照抄的配方；交单前预检。

设计 4.2：配方一律照抄现行 main。包 manifest 只记 ``versions``（cv、corpus、glyph_pin、code…），``--override``／``--params``／
``--book-code`` 在任务库那张单里，靠包标签回找：``result(kind='pack', name=<main 标签>)`` → ``job.spec``。

照抄规则（``from_job``，纯函数）：

- cv（40 位提交）、pipeline、params 抄单子；
- ``override``（spec 的 ``book_overrides``）抄单子，再按 manifest 补齐 ``cv_version``、``corpus``（册钉子账总号）：书层后来换了钉，
  不补就按新钉跑、混版本（批 7 手交单正是补了这两项）；单子里写了与 manifest 不同的值 → 不一致，停；
- 书级代码（``k<N>@<提交>``）：单子 ``book_code`` 有就照抄；没有时按 ``book_overrides.code``／manifest ``code`` 得 k 号，提交号留给
  ``resolve_code``（在书仓历史里找与 k<N> 清单逐文件一致的提交，同 ``guji job submit --book-code k<N>``）。
  注意 manifest 的 ``code`` 可能与单子钉的不同（批 7 的单钉 k11@33f4bb8f，包 manifest 记 k13：存包时按书仓 HEAD 记），
  所以单子优先；
- 字形库 ``glyph_pin``：manifest 有就进 override（与单子不一致也停）；
- ``manager_min`` 取单子的与 ``MANAGER_FLOOR`` 较高者。

预检另挡「配方漂移」：钉子账末行总号≠main 的号＝书线已换语料，属换配方，不出单（设计线 12-04）。

找不回（没有产出单、多张单、单子没成功、单子带放过开关）→ ``problems`` 非空，不自动，余项「配方不可复现」交书线。
"""
from __future__ import annotations

import copy
import json
import re

from .model import Recipe

#: 自动重算要求的 manager 下限（设计 4.2：#1644 双触发、#1649 @alt 别名、#1648 读回、#1641 取图）
MANAGER_FLOOR = "0.7.86"
#: cv 侧 @alt 别名修复 D 的版本：配方 cv 低于它、且受影响页有备选列的，闸里要专门核入账（W3）
CV_ALT_FIX = "0.10.26"
#: 放过开关：配方里出现任何一个都不自动
BYPASS_ENV = re.compile(r"^GUJI_.*_(DRIFT|ALLOW.*)$|^GUJI_ALLOW_")


def vkey(v) -> tuple:
    """版本串 → 可比元组（``v0.7.86``、``0.7.86+3`` 都认）。"""
    s = str(v or "").strip().lstrip("v")
    return tuple(int(x) for x in re.findall(r"\d+", s.split("+")[0])[:3]) or (0,)


def code_str(bc: dict | None) -> str | None:
    """{"k": 11, "rev": "33f4…"} → ``k11@33f4…``（W0 契约 ``Recipe.book_code`` 的写法）；没定到提交 → ``k11``。"""
    if not bc or not bc.get("k"):
        return None
    return f"k{int(bc['k'])}@{bc['rev']}" if bc.get("rev") else f"k{int(bc['k'])}"


def code_parts(s: str | None) -> tuple[int, str | None] | None:
    """``k11@33f4…``／``k11`` → (11, 提交或 None)。"""
    if not s:
        return None
    k, _, rev = str(s).lstrip("k").partition("@")
    return int(k), (rev or None)


# ---------------------------------------------------------------- 纯函数


def _int(v):
    try:
        return int(v) if v is not None and not isinstance(v, bool) else None
    except (TypeError, ValueError):
        return None


def from_job(book: str, label: str, manifest: dict, jobs: list[dict], *, at: str | None = None) -> Recipe:
    """manifest＋产出该标签的任务单（``[{id, status, spec}]``，通常一张）→ 配方。"""
    r = Recipe(vol=book, main_label=label, source_job=None, main_at=at)
    v = dict((manifest or {}).get("versions") or {})
    r.versions = v
    if not jobs:
        r.problems.append(f"任务库里找不到产出 {label} 的单（手推的包或老包）：配方不可复现")
        return r
    ok = [j for j in jobs if j.get("status") == "succeeded"]
    if len(ok) != 1:
        r.problems.append(f"产出 {label} 的单有 {len(jobs)} 张（成功 {len(ok)}）：#"
                          + "、#".join(str(j.get("id")) for j in jobs) + "，认不准是哪张")
        if not ok:
            return r
    j = ok[-1]
    s = j.get("spec") or {}
    if isinstance(s, str):
        s = json.loads(s)
    r.source_job = _int(j.get("id"))
    if (s.get("kind") or "rerun") != "rerun":
        r.problems.append(f"产出单 #{r.source_job} 是 {s.get('kind')} 单，不是 rerun")
    r.cv = s.get("cv")
    r.pipeline = s.get("pipeline")
    r.params = copy.deepcopy(s.get("params") or {})
    ov = copy.deepcopy(s.get("book_overrides") or {})
    env = s.get("env") or {}
    bad = sorted(k for k in env if BYPASS_ENV.match(str(k)))
    if bad:
        r.problems.append(f"产出单 #{r.source_job} 带放过开关 {bad}：不照抄")
    if v.get("cv_commit") and r.cv and v["cv_commit"] != r.cv:
        r.problems.append(f"包 cv 提交 {str(v['cv_commit'])[:8]} 与产出单 {str(r.cv)[:8]} 不同")
    cv_version = str(v.get("cv") or ov.get("cv_version") or "") or None

    def pin(key, want, label_):
        if want is None:
            return
        have = ov.get(key)
        if have is not None and str(have).lstrip("v") != str(want).lstrip("v"):
            r.problems.append(f"产出单 override {key}={have!r} 与包 manifest {label_}={want!r} 不同")
            return
        ov[key] = want

    pin("cv_version", cv_version, "cv")
    pin("corpus", _int(v.get("corpus")), "corpus")
    gp = _int(v.get("glyph_pin"))
    if gp is not None:
        pin("glyph_pin", gp, "glyph_pin")
    bc = s.get("book_code")
    if isinstance(bc, dict) and bc.get("k"):
        r.book_code = code_str({"k": int(bc["k"]), "rev": bc.get("rev")})
        pin("code", int(bc["k"]), "book_code.k")
        if _int(v.get("code")) not in (None, int(bc["k"])):
            r.notes.append(f"包 manifest 记 code {v.get('code')}，产出单钉 k{bc['k']}@{str(bc.get('rev'))[:8]}：照单子")
    else:
        k = _int(ov.get("code"))
        if k is None:
            k = _int(v.get("code"))
        if k is not None:
            ov["code"] = k
            r.book_code = code_str({"k": k, "rev": None})
        elif v.get("code_digest"):
            r.problems.append("包没钉书级代码号（只有工作副本摘要 k-…）：配方不可复现")
    r.override = ov
    mm = s.get("manager_min")
    r.manager_min = max([MANAGER_FLOOR, *([str(mm)] if mm else [])], key=vkey)
    if cv_version and vkey(cv_version) < vkey(CV_ALT_FIX):
        r.notes.append(f"配方 cv {cv_version} 低于 {CV_ALT_FIX}（@alt 别名修复 D）：有备选列的页闸里要专门核入账")
    if not r.cv or not r.pipeline:
        r.problems.append(f"产出单 #{r.source_job} 缺 cv 或 pipeline")
    return r


def params_vs_book(params: dict, layers: list) -> dict[str, list[str]]:
    """配方 params 里**书层没写或值不同**的键：{步.键: 说明}。``layers`` 同 ``jobs.params_note``：
    ``[[层名, {步: {键: 值}}], …]``（后层盖前层，「运行覆盖」层跳过）。都对上回空。

    比 ``params_note.not_in_book`` 严：值不同也算（设计 4.2：配方只活在那张单里，书层复现不出）。"""
    from ..jobs.params_note import _step
    have: dict[str, dict] = {}
    for name, ps in layers or []:
        if name == "运行覆盖" or not isinstance(ps, dict):
            continue
        for sid, kv in ps.items():
            if isinstance(kv, dict):
                have.setdefault(_step(sid), {}).update(kv)
    out: dict[str, list[str]] = {}
    for sid, kv in (params or {}).items():
        if not isinstance(kv, dict):
            continue
        h = have.get(_step(sid), {})
        for k, val in kv.items():
            if k not in h:
                out.setdefault(sid, []).append(f"{k}（书层没写）")
            elif h[k] != val:
                out.setdefault(sid, []).append(f"{k}（书层 {json.dumps(h[k], ensure_ascii=False)[:40]}）")
    return out


def corpus_problem(book: str, n: int | None, ledger: dict | None) -> str | None:
    """配方要的语料总号（现行 main 的）对不对得上该册钉子账（``config/corpus-pack/pins/<册>.json`` 的 rows）。

    - 账里没有这个号 → 要书线补钉；
    - 账末行（最新钉的总号）≠ main 的号 → **配方漂移**（设计线 12-04 定）：书线已换语料号，按页补跑若照抄 main
      就和书线意图不符，若改用新号又会整页重判（全唐文 001 批 7 用 87 新开待审 38 格），所以不出单、交书线人定。
    对得上 → None。"""
    if n is None:
        return None
    rows = (ledger or {}).get("rows") or []
    if not rows:
        return f"{book}：读不到语料钉子账，核不了总号 {n}"
    if not any(_int(x.get("n")) == n for x in rows):
        return f"{book}：语料钉子账里没有总号 {n}（要书线补钉）"
    last = _int(rows[-1].get("n"))
    if last is not None and last != n:
        # 方向分开写（GM4 12-22 数据驱动报告）：账领先＝书线已钉新语料号、main 包还没换到（全书换包暂缓时 15 册长期这样），
        # 属「等换包／等书线定」；账落后＝main 比账新，才是真漂移。两种都停，但 stop_gate 分开，好统计、好告警。
        kind = "账领先 main" if last > n else "账落后 main"
        return (f"{book}：配方漂移（{kind}）：语料换号 main={n} 账={last}（钉子账末行与现行 main 不同＝换配方，"
                "不在自动范围，交书线人定；不改用新总号）")
    return None


def drift_gate(problems: list[str]) -> str:
    """配方问题清单 → stop_gate：含「账领先 main」→ recipe_ledger_ahead；含「账落后 main」→ recipe_ledger_behind；其余 recipe。"""
    t = "；".join(problems or [])
    if "账领先 main" in t:
        return "recipe_ledger_ahead"
    if "账落后 main" in t:
        return "recipe_ledger_behind"
    return "recipe"


def precheck(r: Recipe, *, layers: list | None = None, corpus_ledger: dict | None = None,
             corpus_verify=None, manager_version: str | None = None) -> list[str]:
    """交单前预检（设计 4.2）；返回问题清单，空＝可交。任何一条不过就不交，余项交书线。

    - ``layers``：书层 params（``params_note.LAYERS_PROBE`` 的形状）；None＝读不到，记一条问题（不猜）；
    - ``corpus_ledger``：该册语料钉子账；``corpus_verify(book, n) -> str | None``：语料 verify，不干净回原因；
    - ``manager_version``：调度器自己的 manager 版本，低于 ``r.manager_min`` 不交。"""
    out = list(r.problems)
    cp = code_parts(r.book_code)
    if cp and not cp[1]:
        out.append(f"{r.vol}：书级代码 k{cp[0]} 还没定到书仓提交（resolve_code）")
    if layers is None:
        out.append(f"{r.vol}：读不到书层 params，核不了配方 params 是否都在书层")
    else:
        miss = params_vs_book(r.params, layers)
        if miss:
            out.append(f"{r.vol}：配方 params 书层复现不出——"
                       + "；".join(f"{s}.{'、'.join(ks)}" for s, ks in miss.items()) + "（先让书线写进书层）")
    n = _int(r.override.get("corpus"))
    p = corpus_problem(r.vol, n, corpus_ledger)
    if p:
        out.append(p)
    elif n is not None and corpus_verify is not None:
        why = corpus_verify(r.vol, n)
        if why:
            out.append(f"{r.vol}：语料总号 {n} verify 不干净（{why}）：要书线新建语料版本、整推（不能 --only）")
    if manager_version and r.manager_min and vkey(manager_version) < vkey(r.manager_min):
        out.append(f"调度器 manager {manager_version} 低于配方要求 {r.manager_min}")
    return out


# ---------------------------------------------------------------- 读库／读包


def main_history(book: str, *, ws: str, src=None) -> list[tuple[str, str]]:
    """这册全部 main 指针 [(UTC 时刻 20261202T193330Z, 标签)]，按时刻升序。指针只增不改，回放靠它取某时刻的 main。"""
    from ..datastore import packs as PK
    src = src or PK._client()
    pre = f"{PK._prefix(ws, book)}/{PK.MAIN_DIR}/"
    keys = sorted(x["key"] for x in src._call("GET", "/v1/packs", query={"bucket": PK._bucket(src), "prefix": pre})["packs"]
                  if x["key"].endswith(".json"))
    out = []
    for k in keys:
        at, label = k[len(pre):-len(".json")].split("-", 1)
        out.append((at, label))
    return out


def ptr_time(at) -> str:
    """时间（datetime、``2026-12-02T16:45:00.123Z``、``2026-12-02 16:45:00+00:00``、``20261202T164500Z``）→ main 指针的
    UTC 时刻写法 ``20261202T164500Z``。"""
    import datetime as dt
    if isinstance(at, str) and re.fullmatch(r"\d{8}T\d{6}Z", at):
        return at
    if not isinstance(at, dt.datetime):
        at = dt.datetime.fromisoformat(str(at).strip().replace("Z", "+00:00"))
    if at.tzinfo is None:
        at = at.replace(tzinfo=dt.timezone.utc)
    return at.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def main_at(history: list[tuple[str, str]], at: str | None = None) -> tuple[str, str] | None:
    """``at``（``20261202T164500Z`` 或 ISO 时间）那一刻生效的 main；None＝现在。"""
    if not history:
        return None
    if at is None:
        return history[-1]
    t = ptr_time(at)
    ok = [h for h in history if h[0] <= t]
    return ok[-1] if ok else None


def producer_jobs(jobs_conn, label: str, book_id: str | None = None) -> list[dict]:
    """任务库里产出 ``label`` 包的单：``[{id, status, spec}]``。"""
    rows = jobs_conn.q("SELECT j.id, j.status, j.spec, j.book_id FROM result r JOIN job j ON j.id = r.job_id "
                       "WHERE r.kind = 'pack' AND r.name = ? ORDER BY j.id", [label])
    if book_id:
        rows = [x for x in rows if not x.get("book_id") or x["book_id"] == book_id]
    return rows


def fetch(book: str, *, ws: str, book_id: str | None = None, at: str | None = None, jobs_conn=None,
          src=None, history=None) -> Recipe:
    """回取 ``book`` 在 ``at`` 时刻（缺省现在）main 包的配方。读不到 main、manifest、任务库都记进 problems，不抛。"""
    from ..datastore import packs as PK
    src = src or PK._client()
    try:
        hist = history if history is not None else main_history(book, ws=ws, src=src)
    except Exception as e:  # noqa: BLE001
        return Recipe(vol=book, main_label="", source_job=None, problems=[f"读不了 main 指针（{type(e).__name__}: {str(e)[:120]}）"])
    m = main_at(hist, at)
    if not m:
        return Recipe(vol=book, main_label="", source_job=None, problems=["这册没标过 main（或那一刻之前没有）"])
    t, label = m
    try:
        man = PK.pack_manifest(book, label, src, ws=ws)
    except Exception as e:  # noqa: BLE001
        return Recipe(vol=book, main_label=label, source_job=None, main_at=t,
                      problems=[f"读不了 {label} 的 manifest（{type(e).__name__}: {str(e)[:120]}）"])
    if jobs_conn is None:
        from ..jobs import d1
        jobs_conn = d1.connect()
    return from_job(book, label, man, producer_jobs(jobs_conn, label, book_id), at=t)


def resolve_code(r: Recipe, ws_path) -> Recipe:
    """书级代码只有 k 号时，在本机书仓（要完整历史）里找与 k<N> 清单一致的提交（同 ``--book-code k<N>``）。找不到记问题。"""
    cp = code_parts(r.book_code)
    if not cp or cp[1]:
        return r
    from pathlib import Path

    from ..jobs import book_code_pin as BCP
    try:
        r.book_code = code_str({"k": cp[0], "rev": BCP.resolve_rev(Path(ws_path), cp[0])})
    except BCP.PinError as e:
        r.problems.append(f"书级代码 k{cp[0]} 定不到书仓提交：{e}")
    return r


# ---------------------------------------------------------------- 预检要的书层、钉子账（读中心库，不用本机工作区）


def _one(conn, sql: str, params) -> dict | None:
    cur = conn.cursor()
    cur.execute(sql, params)
    cols = [d[0] for d in cur.description or []]
    r = cur.fetchone()
    return dict(zip(cols, r)) if r else None


def _repo_file(ws: str, path: str) -> tuple[bool, bytes | None]:
    """本机正带着书仓为真源的 ``ws``（GUJI_WORKSPACE）时，(True, 书仓里这个文件的字节或 None)；否则 (False, None)。
    git 模式的书在中心库里没有 files／books／corpus_files 行，预检读书仓文件（01-02 只走书仓）。"""
    from ..datastore import gitmode
    repo = gitmode.local_repo(ws)
    if repo is None:
        return False, None
    f = repo / path
    return True, (f.read_bytes() if f.is_file() else None)


def _file_raw(conn, ws: str, path: str) -> str | None:
    is_repo, b = _repo_file(ws, path)
    if is_repo:
        return b.decode("utf-8") if b is not None else None
    r = _one(conn, "SELECT raw FROM files WHERE ws = %s AND src_path = %s", (ws, path))
    return r["raw"] if r else None


def book_layers_db(conn, ws: str, book: str) -> list | None:
    """中心库里的书层 params：``[["基础配置", {…}], ["册 yaml", {…}]]``（同 ``params_note.LAYERS_PROBE`` 形状）。
    基础配置声明了配置组（``groups: {config: 组@版}``）时把组层放最前（组读 ``group-<组>`` 工作区的
    ``config/group/v<版>.yaml``，读不到回 None＝核不了）。册 yaml 读不到回 None。"""
    import yaml
    is_repo, b = _repo_file(ws, f"books/{book}.yaml")
    row = ({"raw": b.decode("utf-8")} if b is not None else None) if is_repo else _one(conn, "SELECT raw FROM books WHERE ws = %s AND book = %s", (ws, book))
    if not row:
        return None
    vol = yaml.safe_load(row["raw"]) or {}
    base_raw = _file_raw(conn, ws, "config/book_defaults.yaml")
    base = (yaml.safe_load(base_raw) or {}) if base_raw else {}
    layers = []
    g = ((base.get("groups") or {}) if isinstance(base, dict) else {}).get("config")
    if g:
        name, _, ver = str(g).partition("@")
        graw = _file_raw(conn, f"group-{name}", f"config/group/v{ver.lstrip('v')}.yaml")
        if graw is None:
            return None
        layers.append([f"组 {g}", (yaml.safe_load(graw) or {}).get("params") or {}])
    layers.append(["基础配置", (base.get("params") or {}) if isinstance(base, dict) else {}])
    layers.append(["册 yaml", (vol.get("params") or {}) if isinstance(vol, dict) else {}])
    return layers


def corpus_ledger_db(conn, ws: str, book: str) -> dict | None:
    """该册语料钉子账 ``config/corpus-pack/pins/<册>.json``。"""
    raw = _file_raw(conn, ws, f"config/corpus-pack/pins/{book}.json")
    return json.loads(raw) if raw else None


class _RepoShaMap:
    """书仓里文件的 sha256（按需算），接口同 ``{src_path: sha}`` 字典的 ``.get``。"""

    def __init__(self, root):
        self.root = root

    def get(self, path, default=None):
        import hashlib
        f = self.root / str(path)
        return hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else default


def corpus_verify_db(conn, ws: str):
    """返回 ``verify(book, n) -> 问题 | None``：按钉子账把总号 n 解出书库版本，拿书库清单里 ``root: ws`` 的条目
    （按 sha256）对中心库 ``corpus_files`` 的现行文件——执行机准备段按清单校验工作区文件，对不上就拒跑
    （批 7：v89 的 qtw_kanripo_grid 已被 v90/v91 改）。底库（``root: repo``）条目随 cv 仓走，这里不核
    （``ops.corpus_repo_drift`` 另报）。册层清单（``vol``）有就一并核。"""
    cache: dict = {}

    def cur_files() -> dict[str, str]:
        if "files" not in cache and _repo_file(ws, "workspace.yaml")[0]:
            import hashlib
            from ..datastore import gitmode
            root = gitmode.local_repo(ws)
            cache["files"] = _RepoShaMap(root)
        if "files" not in cache:
            c = conn.cursor()
            c.execute("SELECT src_path, sha256 FROM corpus_files WHERE ws = %s", (ws,))
            cache["files"] = {p: s for p, s in c.fetchall()}
        return cache["files"]

    def manifest(path: str) -> dict | None:
        if path not in cache:
            raw = _file_raw(conn, ws, path)
            cache[path] = json.loads(raw) if raw else None
        return cache[path]

    def verify(book: str, n: int) -> str | None:
        led = corpus_ledger_db(conn, ws, book) or {}
        row = next((x for x in led.get("rows") or [] if _int(x.get("n")) == int(n)), None)
        if row is None:
            return f"钉子账没有总号 {n}"
        mans = []
        if row.get("book") is not None:
            mans.append(f"config/corpus-pack/v{int(row['book'])}/manifest.json")
        if row.get("vol") is not None:
            mans.append(f"config/corpus-pack/vol/{book}/v{int(row['vol'])}/manifest.json")
        bad = []
        have = cur_files()
        for mp in mans:
            m = manifest(mp)
            if m is None:
                bad.append(f"读不到 {mp}")
                continue
            for it in m.get("items") or []:
                if it.get("root", "ws") != "ws":
                    continue
                cur = have.get(it.get("path"))
                if cur is None:
                    bad.append(f"{it.get('path')} 中心库里没有")
                elif cur != it.get("sha256"):
                    bad.append(f"{it.get('path')} 已改（清单 {str(it.get('sha256'))[:8]}，现 {cur[:8]}）")
        return "；".join(bad) or None

    return verify


# ---------------------------------------------------------------- W0 签名


def for_main(book: str, vol: str, *, at=None, conn=None, jobs_conn=None, src=None, history=None, ws_path=None,
             check: bool = True, corpus_verify=None, manager_version: str | None = None) -> Recipe:
    """书 ``book``（中心库工作区／书 id）册 ``vol`` 现行 main（或 ``at`` 时刻的 main，回放用）的配方，带交单前预检。

    ``ws_path``：本机书仓（完整历史），书级代码只有 k 号时用它定提交；不给且需要 → 预检记问题。
    ``check=False`` 只回取不预检。预检的问题与回取的问题一起进 ``Recipe.problems``（非空＝不交单）。"""
    r = fetch(vol, ws=book, book_id=book, at=at, jobs_conn=jobs_conn, src=src, history=history)
    if ws_path:
        resolve_code(r, ws_path)
    if not check or r.source_job is None:
        return r
    if conn is None:
        from ..datastore.connect import connect
        conn = connect()
    verify = corpus_verify if corpus_verify is not None else corpus_verify_db(conn, book)
    r.problems = precheck(r, layers=book_layers_db(conn, book, vol), corpus_ledger=corpus_ledger_db(conn, book, vol),
                          corpus_verify=verify, manager_version=manager_version)
    return r
