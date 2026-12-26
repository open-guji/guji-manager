"""字格身份账：``<feedback>/uid/<册>.jsonl``，每册一本，只追加。格式见 ``doc/参考/字格身份账.md``。

一行＝一页的一份切分入账：

    {"id": "uid-vol31-p0012-1a2b3c4d5e6f", "kind": "uid_ledger", "v": 1, "ts": "…", "src": "advance",
     "book": "vol31", "page": 12, "target": {"book": "vol31"},   # target 只给中心库 events 表的 book 列用；
                                                                  # 不写 page，免得换过图源的册推库时被页表 rev 闸拦
     "cells_sha": "<page_cells_sha 口径>" | null,
     "map": {"vol31:12:3:4": 1234, …},            # 完整格号 → u，键按读序
     "boxes": {"vol31:12:3:4": [x, y, w, h], …},  # cord 空间（左上原点），下次对照用
     "chars": {"vol31:12:3:4": "欽", …},          # 可无；字序列兜底用
     "lineage": [{"u": 9, "split_from": 8}, {"u": 7, "into": 6}, {"u": 5, "gone": true}, {"u": 10, "new": true},
                 {"u": 4, "revived": true}],             # revived：作废号复活（uid revive），盖过先前的 gone
     "via": {"iou": 300, "new": 1, …}}

读法：一页的现行状态＝该页**最后一行**；cv 按「本页当前 cells_sha」找行，同 (page, cells_sha) 多行取最后一行，
``cells_sha`` 为 null 的行 cv 不用。全册 ``u_max``＝发过的最大号（含作废的）；作废号＝各行 lineage 里的 into／gone。

进中心库：``feedback/uid/*.jsonl`` 归 uid_ledger 表（12-14 起；只追加，主键 (src_path, id)），每行一页、不会超行长上限。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

KIND = "uid_ledger"
VERSION = 1
_CELL = re.compile(r"^(?P<book>[^:]+):(?P<page>-?\d+):(?P<col>-?\d+):(?P<slot>-?\d+)(?P<sub>[a-z]*)(?:\.(?P<stack>[1-9]))?$")


class UidMissing(KeyError):
    """册有身份账，但这一格查不到 u（入账漏了，或格号不是现行切分的）。不回退格号。"""


class UidDuplicateVoided(UidMissing):
    """这一格账里明确登记过「重复格，已作废」（换包 drop_new 去掉的重复切，号已 gone）：仍是 UidMissing（落票、盖 u 照旧停），
    只有批量取号（``u_stamp.u_map``）认它、跳过并列明（GM2 12-26，脉经 5:33:4:4b、4:8:9:21）。没有这种登记的缺号一律照旧停。"""


def parse_cell(cell_id: str) -> tuple[str, int]:
    """完整格号 ``册:页:列:格[a|b]`` → (册, 页)。"""
    m = _CELL.match(cell_id)
    if not m:
        raise ValueError(f"不是完整格号（册:页:列:格）：{cell_id!r}")
    return m["book"], int(m["page"])


def default_root() -> Path:
    """``<feedback>/uid``。feedback 根照 cv（``GUJI_FEEDBACK_DIR`` > 工作区 > 仓内）；没装 cv 时只认 ``GUJI_FEEDBACK_DIR``，
    再没有就是当前目录下的 ``feedback/``（这时一般没有账，``cell_ref`` 照旧恒等）。"""
    try:
        from .._cv import feedback_root
        return Path(feedback_root()) / "uid"
    except ImportError:
        return Path(os.environ.get("GUJI_FEEDBACK_DIR") or "feedback") / "uid"


def ledger_path(book: str, root: Path | str | None = None) -> Path:
    return Path(root) / f"{book}.jsonl" if root else default_root() / f"{book}.jsonl"


def ledger_book_name(book: str, root: Path | str | None = None) -> str:
    """账里实际的册名：``book`` 原样有账就用原样；否则按数值找同号的唯一一本（001／01／1 混写，12-25 SGW：三位册号的书
    basis-supplement 全跳，因 ``_vol`` 归一成 1、账键是 001）。同号有两本以上＝册名混用，报错不猜；没有账＝原样返回（调用方走「册没账」旧路）。"""
    b = str(book)
    d = Path(root) if root else default_root()
    if (d / f"{b}.jsonl").exists():
        return b
    from ..volkey import cmp_key           # 册号比较统一走 volkey（GM4 12-25），这里只管「账目录里实际叫什么」
    if not d.is_dir() or cmp_key(b) == b and not b.isdigit():
        return b
    same = sorted(f.stem for f in d.glob("*.jsonl") if cmp_key(f.stem) == cmp_key(b))
    if len(same) > 1:
        raise ValueError(f"册 {book} 在账目录里有多个同号账 {same}，册名混用，不猜")
    return same[0] if same else b


def line_id(book: str, page: int, cells_sha: str | None, umap: dict) -> str:
    h = hashlib.sha256(json.dumps([cells_sha, umap], ensure_ascii=False, sort_keys=False).encode()).hexdigest()[:12]
    return f"uid-{book}-p{page:04d}-{h}"


def unique_id(lid: str, taken: set) -> str:
    """``lid`` 已被占用就加 ``-r2``、``-r3``…，取第一个空的。"""
    if lid not in taken:
        return lid
    n = 2
    while f"{lid}-r{n}" in taken:
        n += 1
    return f"{lid}-r{n}"


def dedup_ids(lines: list[dict]) -> list[tuple[int, str, str]]:
    """账里 id 重复的行（后出现的）就地改成 ``unique_id``。→ [(行号 1 起, 旧 id, 新 id)]。"""
    taken: set = set()
    out = []
    for i, d in enumerate(lines):
        lid = d.get("id")
        nid = unique_id(lid, taken)
        if nid != lid:
            d["id"] = nid
            out.append((i + 1, lid, nid))
        taken.add(nid)
    return out


def fix_dup_ids(book: str, root: Path | str | None = None, *, write: bool = True) -> list[tuple[int, str, str]]:
    """本地账文件里 id 重复的账行改名并写回（只换账行，别的行原样）。→ 改了哪些。"""
    led = Ledger.load(book, root)
    fixed = dedup_ids(led.lines)
    if fixed and write:
        raw = [r for r in led.path.read_text(encoding="utf-8").splitlines() if r.strip()]
        it = iter(led.lines)
        out = []
        for r in raw:
            try:
                k = json.loads(r).get("kind")
            except ValueError:
                k = None
            out.append(json.dumps(next(it), ensure_ascii=False, separators=(",", ":")) if k == KIND else r)
        tmp = led.path.with_suffix(".jsonl.tmp")
        tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
        tmp.replace(led.path)
    return fixed


def _canon_keys(d: dict, book: str, prefix: dict[str, str]) -> bool:
    """行里 map／boxes／chars 的键册段、``book``、``target.book`` 换成现名 ``book``（``prefix``：册段 → 现名）。改了返回 True。"""
    changed = False
    for f in ("map", "boxes", "chars"):
        old = d.get(f)
        if not old:
            continue
        new = {}
        for k, v in old.items():
            seg, sep, rest = k.partition(":")
            nk = f"{prefix.get(seg, seg)}:{rest}" if sep else k
            new[nk] = v
        if list(new) != list(old):
            d[f] = new
            changed = True
    if d.get("book") not in (None, book):
        d["book"] = book
        changed = True
    t = d.get("target")
    if isinstance(t, dict) and t.get("book") not in (None, book):
        t["book"] = book
        changed = True
    return changed


def _same_row(a: dict, b: dict) -> bool:
    """两行是同一页同一份切分入的同一份结果（只有 ts／by／src 不同）。"""
    keys = ("id", "page", "cells_sha", "map", "boxes", "chars", "lineage", "view", "for_sha")
    return all(a.get(k) == b.get(k) for k in keys)


def normalize_ledger(led: Ledger, *, book: str | None = None, aliases: Iterable[str] = ()) -> dict:
    """账里册名两种写法并存、同一入账被记了两次的修法（朱楓林集册 1：键 ``1:``／``01:`` 混写，87 页各两行；MBJ 12-14）。

    1. map／boxes／chars 的键册段、``book`` 都换成现名（``book``，缺省账名）；``aliases`` 是要并掉的旧册段（缺省认数值相等的写法）；
    2. 换完后**同一页相邻**两行内容完全相同（id、cells_sha、map、框、字、谱系都同，只差 ts／by）→ 只留后一行；
    3. 剩下 id 仍重复的（内容不同）交给 ``dedup_ids`` 加 ``-r<n>``，不丢行。
    只改内存里的 ``led.lines``，写盘用 ``write_ledger``。→ {"keys_renamed": 行数, "dropped": [被删行 id…], "renamed": [...]}"""
    book = book or led.book
    olds = {str(a) for a in aliases}
    for d in led.lines:                  # 键里出现、与现名数值相等的册段都并进来（``01``／``001``／``vol01``）
        for k in (d.get("map") or {}):
            seg = k.partition(":")[0]
            if seg != book and re.fullmatch(r"(?:vol|v)?0*(\d+)", seg) and re.fullmatch(r"(?:vol|v)?0*(\d+)", book) \
                    and int(re.sub(r"\D", "", seg)) == int(re.sub(r"\D", "", book)):
                olds.add(seg)
    prefix = {a: book for a in olds}
    n_keys = sum(_canon_keys(d, book, prefix) for d in led.lines)
    out: list[dict] = []
    last_by_page: dict[int, dict] = {}
    dropped: list[str] = []
    for d in led.lines:
        pg = int(d["page"])
        prev = last_by_page.get(pg)
        if prev is not None and not is_view(d) and not is_view(prev) and _same_row(prev, d):
            out.remove(prev)             # 留后者（Book 口径）
            dropped.append(prev["id"])
        out.append(d)
        if not is_view(d):
            last_by_page[pg] = d
    led.lines = out
    return {"keys_renamed": n_keys, "dropped": dropped, "renamed": dedup_ids(led.lines)}


def write_ledger(led: Ledger, *, backup: bool = True) -> Path | None:
    """整本账写回（先备份成 ``<账>.jsonl.bak-<时间>``）；非账行（别的 kind）原样保留在原位置之后。→ 备份路径。"""
    bak = None
    raw = [r for r in led.path.read_text(encoding="utf-8").splitlines() if r.strip()] if led.path.exists() else []
    if backup and led.path.exists():
        bak = led.path.with_name(led.path.name + ".bak-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S"))
        bak.write_text("\n".join(raw) + "\n", encoding="utf-8")
    others = []
    for r in raw:
        try:
            if json.loads(r).get("kind") == KIND:
                continue
        except ValueError:
            pass
        others.append(r)
    body = others + [json.dumps(d, ensure_ascii=False, separators=(",", ":")) for d in led.lines]
    tmp = led.path.with_suffix(".jsonl.tmp")
    tmp.write_text("\n".join(body) + "\n", encoding="utf-8")
    tmp.replace(led.path)
    return bak


def default_by() -> str:
    """谁写的这行：``GUJI_ACTOR``（推中心库也用它）、执行方名 ``GUJI_JOBS_WHO``，都没有就机器名。"""
    import socket
    return os.environ.get("GUJI_ACTOR") or os.environ.get("GUJI_JOBS_WHO") or socket.gethostname() or "unknown"


def make_line(book: str, page: int, cells_sha: str | None, umap: dict[str, int], *, boxes: dict | None = None,
              chars: dict | None = None, lineage: list | None = None, via: dict | None = None, src: str = "advance",
              ts: str | None = None, by: str | None = None) -> dict:
    d = {"id": line_id(book, page, cells_sha, umap), "kind": KIND, "v": VERSION,
         "ts": ts or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "src": src, "by": by or default_by(), "book": book, "page": page, "target": {"book": book},
         "cells_sha": cells_sha, "map": umap}
    if boxes:
        d["boxes"] = boxes
    if chars:
        d["chars"] = chars
    d["lineage"] = lineage or []
    if via:
        d["via"] = dict(via)
    return d


@dataclass
class Ledger:
    book: str
    path: Path
    lines: list[dict] = field(default_factory=list)

    # ── 读 ──
    @classmethod
    def load(cls, book: str, root: Path | str | None = None) -> Ledger:
        p = ledger_path(book, root)
        lines = []
        if p.exists():
            for i, raw in enumerate(p.read_text(encoding="utf-8").splitlines()):
                if raw.strip():
                    try:
                        d = json.loads(raw)
                    except ValueError as e:
                        raise ValueError(f"{p}:{i + 1}: 不是 JSON：{e}") from None
                    if d.get("kind") == KIND:
                        lines.append(d)
        return cls(book, p, lines)

    @property
    def exists(self) -> bool:
        return bool(self.lines)

    def _memo(self) -> dict:
        """按账行（条数＋最后一行）记住「页→末行」「现行格号→u」「u→格号」三张表。

        收单（``guji collect`` 的 draft）对每条人裁事件调一次 ``cell_of``／``page``，原来每次都从头排序、合并整册的账
        （殿本册 01 一趟约 2.3 万次、每次扫全册）；12-17 起 text_decision 的人裁并进事件（约 6 倍），一册 draft 从 2 分钟变 5 分钟，
        殿本整趟超 55 分钟被杀（GM4 查出、GM2 修）。账行有增减（``append``、换 ``lines``）就重算，同一账多次查只算一次。"""
        lines = self.lines
        key = (id(lines), len(lines), id(lines[-1]) if lines else 0)
        m = self.__dict__.get("_memo_")
        if m is not None and m["key"] == key:
            return m
        latest: dict[int, dict] = {}
        for d in lines:
            if not is_view(d):
                latest[int(d["page"])] = d
        cur: dict[str, int] = {}
        for _, d in sorted(latest.items()):
            cur.update({k: int(v) for k, v in d["map"].items()})
        rev: dict[int, str] = {}
        for k, v in cur.items():
            rev.setdefault(v, k)
        m = {"key": key, "latest": latest, "current": cur, "rev": rev}
        self.__dict__["_memo_"] = m
        return m

    def latest(self) -> dict[int, dict]:
        """页 → 该页最后一行（不算 ``view`` 别名行，见 ``is_view``）。"""
        return dict(self._memo()["latest"])

    def page(self, page: int) -> dict | None:
        return self._memo()["latest"].get(int(page))

    def by_sha(self, page: int, cells_sha: str) -> dict | None:
        hit = None
        for d in self.lines:
            if int(d["page"]) == int(page) and cells_sha and d.get("cells_sha") == cells_sha:
                hit = d
        return hit

    def u_max(self) -> int:
        m = 0
        for d in self.lines:
            m = max(m, int(d.get("u_max") or 0))      # 册级记录（page=0）可显式记 u_max
            for u in d.get("map", {}).values():
                m = max(m, int(u))
            for x in d.get("lineage") or []:
                m = max(m, int(x["u"]))
        return m

    def dup_cells(self) -> set[str]:
        """账里明确登记「重复格，已作废」的格（完整格号）：某行 lineage 里有 gone 的号，且该行 why 写了「重复格」并点名格号
        （例：remap-page 单的「5:33:4:4b 重复切」）。只认「现在不在现行账里」的格。"""
        import re
        out: set[str] = set()
        for d in self.lines:
            why = d.get("why") or ""
            if "重复格" not in why or not any(x.get("gone") for x in d.get("lineage") or []):
                continue
            out |= set(re.findall(r"(?<![\d:])\d+:\d+:-?\d+:-?\d+[ab]?(?![\d:])", why))
        return out - set(self.current())

    def retired(self) -> dict[int, dict]:
        """作废号：u → {u, into}／{u, gone: true}（取最后一次记的）。后来又在某页现行 map 里的不算（不该有，verify 报）。"""
        out: dict[int, dict] = {}
        for d in self.lines:
            for x in d.get("lineage") or []:
                if x.get("revived"):                  # uid revive：作废号复活回原格（看图确认新切漏了这格）
                    out.pop(int(x["u"]), None)
                elif "into" in x:
                    out[int(x["u"])] = {"u": int(x["u"]), "into": int(x["into"])}
                elif x.get("gone"):
                    out[int(x["u"])] = {"u": int(x["u"]), "gone": True}
        return out

    def retired_why(self) -> dict[int, str]:
        """作废号的可选原因码：u → why（lineage 行 ``{u, gone:true, why}``，取最后一次记的；后来复活／改记无 why 的不算）。
        不进 ``retired()``（它直接写进 char 的 u_retired，char 不许加字段）。旧账没有 why → 空。"""
        out: dict[int, str] = {}
        for d in self.lines:
            for x in d.get("lineage") or []:
                if x.get("revived") or "into" in x:
                    out.pop(int(x["u"]), None)
                elif x.get("gone"):
                    if x.get("why"):
                        out[int(x["u"])] = str(x["why"])
                    else:
                        out.pop(int(x["u"]), None)
        return out

    def current(self) -> dict[str, int]:
        """全册现行 格号 → u（各页最后一行合起来）。"""
        return dict(self._memo()["current"])

    def u_map(self, page: int | None = None, *, full: bool = False) -> dict[str, int]:
        """现行 格号 → u；``page`` 给了只取那一页。格号缺省是 book-text 的 ``a``（``页:列:格[ab]``，不带册前缀），
        ``full=True`` 带册前缀。"""
        cur = self.current() if page is None else {k: int(v) for k, v in (self.page(page) or {"map": {}})["map"].items()}
        if full:
            return cur
        n = len(self.book) + 1
        return {k[n:]: v for k, v in cur.items()}

    def page_pair(self, page: int) -> tuple[dict | None, dict | None]:
        """这一页的（上一份, 当前一份）账行；只入过一次账 → (None, 当前)；没账 → (None, None)。
        换图源／swap 出「旧切分→新切分」对照：两份的 map 按 u 对上即可（拆并见当前行的 lineage）。"""
        ds = [d for d in self.lines if int(d["page"]) == int(page) and not is_view(d)]
        if not ds:
            return None, None
        return (ds[-2] if len(ds) > 1 else None), ds[-1]

    def cell_of(self, u: int) -> str | None:
        """u 的现址（册:页:列:格）。只认主切法（advance/promote）行：``view``（alt-view 备选切法）行的格号整体偏 1–3 格，
        不进这里；写 evidence.cell_now／刻例改键一律用它，不要自己 order by ts 取每页最新一行（12-23 脉经 75 条写错的原因）。"""
        return self._memo()["rev"].get(int(u))

    def history(self, u: int) -> list[dict]:
        """u 的来历：在哪些行出现过、谱系里的事。"""
        u = int(u)
        out = []
        for d in self.lines:
            cells = [k for k, v in d["map"].items() if int(v) == u]
            ev = [x for x in d.get("lineage") or [] if int(x["u"]) == u or x.get("into") == u or x.get("split_from") == u]
            if cells or ev:
                out.append({"id": d["id"], "ts": d.get("ts"), "page": d["page"], "cells_sha": d.get("cells_sha"),
                            "cell": cells[0] if cells else None, "lineage": ev})
        return out

    # ── 写 ──
    def append(self, lines: Iterable[dict]) -> int:
        new = [d for d in lines]
        if not new:
            return 0
        taken = {d.get("id") for d in self.lines}
        for d in new:                    # 切回账上更早的某份切分时（页号＋cells_sha＋map 都同），id 会与旧行相同；
            d["id"] = unique_id(d["id"], taken)   # 中心库主键 (src_path, id) 不许重 → 加 -r<n>（QTW 11-26）
            taken.add(d["id"])
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            for d in new:
                f.write(json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n")
            f.flush()
            os.fsync(f.fileno())
        self.lines.extend(new)
        return len(new)


def is_view(d: dict) -> bool:
    """别名行（``view``）：有备选切法列的页，同一份切分在「主切法（无 @alt）」「候选列全换（@alt<候选>）」状态下的
    cells_sha → u。cv 定字步内按这些状态查账（CV0 12-02 修法 A）。u 全取自 ``for_sha`` 那一行（主行），不发号、
    不进前后链与谱系，``latest``／``page``／``page_pair``／``verify`` 的链都跳过它；cv 只按 (页, cells_sha) 读，照常查得到。"""
    return bool(d.get("view"))


def verify(led: Ledger) -> list[str]:
    """账自洽：每行 map 的 u 不重；全册现行 u 不重、都 ≤ u_max、不在作废号里；每页旧行里的 u 要么还在该页现行 map、
    要么进了作废号、要么拆并谱系里有去处（不静默丢）；into 指向的 u 现行存在。返回问题清单（空＝过）。"""
    errs: list[str] = []
    umax = led.u_max()
    ret = led.retired()
    for d in led.lines:
        vals = [int(v) for v in d["map"].values()]
        if len(vals) != len(set(vals)):
            dup = sorted(v for v in set(vals) if vals.count(v) > 1)
            errs.append(f"{d['id']}：同一行里 u 重复 {dup[:5]}")
        if any(v < 1 for v in vals):
            errs.append(f"{d['id']}：有 u < 1")
        if d.get("book") != led.book:
            errs.append(f"{d['id']}：book={d.get('book')} 与账名 {led.book} 不符")
    cur = led.current()
    seen: dict[int, str] = {}
    for k, u in cur.items():
        if u in seen:
            errs.append(f"u={u} 现行同时在 {seen[u]} 与 {k}")
        seen[u] = k
        if u > umax:
            errs.append(f"u={u}（{k}）超过 u_max={umax}")
        if u in ret:
            errs.append(f"u={u}（{k}）在作废号里又出现")
    live = set(seen)
    for u, r in ret.items():
        if "into" in r and r["into"] not in live and r["into"] not in ret:
            errs.append(f"u={u} 并进的 u={r['into']} 现行不存在")
    by_page: dict[int, list[dict]] = {}
    for d in led.lines:
        if is_view(d):                   # 别名行不进前后链；它的 u 必须都是同页主行在用的
            if any(x is not d and is_view(x) and int(x["page"]) == int(d["page"]) and x.get("view") == d.get("view")
                   and x.get("for_sha") == d.get("for_sha") and (x.get("ts") or "") > (d.get("ts") or "") for x in led.lines):
                continue                 # 同页同种同 for_sha 已有更新的别名行：旧的被取代，不再核（脉经 2 册 p42，12-23）
            main = next((x for x in reversed(led.lines) if not is_view(x) and int(x["page"]) == int(d["page"])
                         and x.get("cells_sha") == d.get("for_sha")), None)
            if main is None:
                errs.append(f"{d['id']}：别名行找不到主行（for_sha 不在账里）")
            else:
                extra = sorted({int(v) for v in d["map"].values()} - {int(v) for v in main["map"].values()})
                if extra:
                    errs.append(f"{d['id']}：别名行有主行没有的 u {extra[:5]}")
            continue
        by_page.setdefault(int(d["page"]), []).append(d)
    for pg, ds in by_page.items():
        for a, b in zip(ds, ds[1:]):
            keep = {int(v) for v in b["map"].values()}
            gone = {int(x["u"]) for x in b.get("lineage") or [] if "into" in x or x.get("gone")}
            lost = sorted({int(v) for v in a["map"].values()} - keep - gone)
            if lost:
                errs.append(f"第 {pg} 页 {a['id']} → {b['id']}：{len(lost)} 个 u 没有去处 {lost[:5]}")
    for pg, ds in by_page.items():       # 末行必须是同页 ts 最大的：旧行被合并追加到文件尾会让账错取旧切分（MBJ 册1 p113，12-16）
        newest = max(d.get("ts") or "" for d in ds)
        if (ds[-1].get("ts") or "") < newest:
            errs.append(f"第 {pg} 页末行 {ds[-1]['id']}（ts {ds[-1].get('ts')}）比同页更晚的行（ts {newest}）早："
                        f"旧行排在文件尾，现行被错取；按 ts 稳定排序后重压缩（见 memory uid-ledger-tail-order）")
    return errs
