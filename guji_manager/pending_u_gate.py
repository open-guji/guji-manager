"""待审条目 u 在账闸（GM4 12-03，起因殿本 38:66 待审错位）。

开着的待审条目（state=open）若带 u，该 u 必须在该册字格身份账（``feedback/uid/<册>.jsonl``）里、没作废（gone／into），
且条目的格号现在就指这个 u。不符就是条目带了一份没入账（或已被换掉）的切分的编号：落上网站会错位。
land --apply 前、``db push``／``db sync --only`` 推含待审条目的文件前都核（推库只拦库里还没有的新行，存量照留）。

没账的册、没带 u 的条目不拦（旧口径照旧）。紧急逃生：land ``--allow-unledgered`` 或环境变量 ``GUJI_DB_ALLOW_UNLEDGERED=1``，
用了须报协调者。参考脚本 ai-team domain/文本/降待审/殿本/pending_u_audit.py。
"""
from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

ALLOW_ENV = "GUJI_DB_ALLOW_UNLEDGERED"
PENDING_SUFFIX = ".items.jsonl"

OVER_MAX = "u 超过账的 u_max（没入账的切分）"
GONE = "u 已作废（gone／into）"
NOT_IN_LEDGER = "u 不在账里"
MISMATCH = "格号与账不一致"


def _bare(cell: str) -> str:
    """`vol38:66:4:1`／`38:66:4:1` → `66:4:1`；已是不带册的原样。"""
    c = str(cell).strip()
    return c.split(":", 1)[1] if c.count(":") == 3 else c


class LedgerView:
    """一册账的现行视图：格号（不带册）→ u、u_max、作废号、历来出现过的 u。"""

    def __init__(self, cur: dict[str, int], u_max: int, retired: set[int], seen: set[int]):
        self.cur, self.u_max, self.retired, self.seen = cur, u_max, retired, seen

    @classmethod
    def load(cls, uid_root: Path, chapter: str) -> LedgerView | None:
        from .uid.ledger import Ledger
        c = str(chapter)
        names = [c, c.lstrip("0") or "0", c.zfill(2), c.zfill(3)]
        for n in dict.fromkeys(names):
            if (Path(uid_root) / f"{n}.jsonl").exists():
                led = Ledger.load(n, uid_root)
                if not led.exists:
                    return None
                seen: set[int] = set()
                for d in led.lines:
                    seen |= {int(v) for v in (d.get("map") or {}).values()}
                return cls({_bare(k): int(v) for k, v in led.current().items()}, led.u_max(),
                           set(led.retired()), seen)
        return None

    def reason(self, cell: str, u: int) -> str | None:
        if u > self.u_max:
            return OVER_MAX
        if u in self.retired:
            return GONE
        if u not in self.seen:
            return NOT_IN_LEDGER
        if self.cur.get(_bare(cell)) != u:
            return MISMATCH
        return None


def check_rows(rows: Iterable[tuple[int, dict]], view: LedgerView | None) -> list[dict]:
    """``rows``＝(行号, 条目版本)，按文件顺序。每条条目取最后一版；open 且带 u 的逐个核。没账→不拦。"""
    if view is None:
        return []
    last: dict[str, tuple[int, dict]] = {}
    for line, r in rows:
        if r.get("id") and r.get("cell"):
            last[r["id"]] = (line, r)
    out = []
    for iid, (line, r) in sorted(last.items(), key=lambda x: x[1][0]):
        u = r.get("u")
        if r.get("state") != "open" or not isinstance(u, int) or isinstance(u, bool):
            continue
        why = view.reason(r["cell"], u)
        if why:
            out.append({"id": iid, "line": line, "cell": r["cell"], "u": u, "why": why,
                        "ledger_u": view.cur.get(_bare(r["cell"]))})
    return out


def check_store(store, uid_root: Path, only_changed_vs=None) -> list[dict]:
    """land 用：``store`` 是 ItemStore（plan 之后）；给了 ``only_changed_vs``（对账前的 store）就只核这次新开／改过的条目。"""
    view = LedgerView.load(uid_root, store.chapter)
    old = getattr(only_changed_vs, "items", None) if only_changed_vs is not None else None
    rows = []
    for i, (iid, r) in enumerate(store.items.items()):
        if old is not None and old.get(iid) == r:
            continue
        rows.append((i, r))
    return check_rows(rows, view)


def check_file(path: Path, uid_root: Path) -> list[dict]:
    """推库用：一个 ``<章>.items.jsonl`` 文件。"""
    chapter = Path(path).name[: -len(PENDING_SUFFIX)]
    view = LedgerView.load(uid_root, chapter)
    if view is None:
        return []
    rows = []
    for i, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines()):
        if raw.strip():
            try:
                rows.append((i, json.loads(raw)))
            except ValueError:
                continue
    return check_rows(rows, view)


def is_pending_rel(rel: str) -> bool:
    p = PurePosixPath(rel).parts
    return len(p) == 5 and p[:3] == ("feedback", "lists", "pending") and p[4].endswith(PENDING_SUFFIX)


def check_changed(data: Path, rels: Iterable[str]) -> list[dict]:
    """推库闸：这次要推的路径里的待审条目文件，逐个核；每条违规带 ``path``、``line``（0 起的行号＝库表主键 src_line，同 scope 的 enumerate）。"""
    data = Path(data)
    out = []
    for rel in sorted(rels):
        f = data / rel
        if is_pending_rel(rel) and f.exists():
            out += [{**v, "path": rel} for v in check_file(f, data / "feedback" / "uid")]
    return out


def message(found: list[dict]) -> str:
    head = "; ".join(f"{v.get('path', '')} 格 {v['cell']} u{v['u']}（{v['why']}"
                     + (f"，账里该格是 u{v['ledger_u']}" if v.get("ledger_u") is not None else "") + "）"
                     for v in found[:6])
    return (f"{len(found)} 条开着的待审条目的 u 与字格身份账对不上，拒绝落上网站（会错位，殿本 38:66 12-03）：{head}"
            f"{' …' if len(found) > 6 else ''}。多半是带着没入账／没标 main 的切分去 land：先 `guji uid advance <册>` 入账或换回 main 包重算；"
            f"紧急确要照推：land 加 --allow-unledgered（或设 {ALLOW_ENV}=1），用了须报协调者")
