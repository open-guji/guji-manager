"""入账时参考 book-text 已发的号（主线程 11-25 口径）。

book-text 的改字工具（``char_edits``、manager 意见修订 B′）会自己发 ``u = u_max + 1``，下次 ``advance`` 之前账里没有这一格。所以：

1. **发号下限**：``advance`` 发新号从 ``max(账 u_max, char 顶层 u_max, char 里最大的 u)`` 往上发，作废号取账与 char ``u_retired`` 的并集，
   绝不发出 book-text 已用过的号。
2. **认领**：这一页本来要发新号（``new``／``split_from``）的格，若与 book-text 里「账上还没有的 u」那一格框对得上
   （IoU ≥ 0.5；或中心距近且同字），就用 book-text 的 u 入账，谱系记 ``src: "book-text"``。

book-text 位置：``GUJI_BOOK_TEXT``（缺省同 ``online_lists``）；本机没有仓就从 GitHub raw main 取这一章（带缓存）。书 id／章号按册配置（``online_lists.ident``）。
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .match import IOU_MIN, iou, xywh_to_box


@dataclass
class BookTextState:
    path: str
    u_max: int = 0
    retired: set[int] = field(default_factory=set)
    #: 作废号并入了谁（u_retired 里 {u, into}）；{u, gone} 与旧写法（纯数字）不在内
    retired_into: dict[int, int] = field(default_factory=dict)
    #: 来路记明的作废号（u_retired 里 {u, into} 或 {u, gone}）；其余（纯数字、只在 dev 的）来路没记
    retired_known: set[int] = field(default_factory=set)
    # 页 → [(u, box x0y0x1y1 或 None, 字)]
    cells: dict[int, list[tuple[int, tuple | None, str | None]]] = field(default_factory=dict)
    #: 从 GitHub 取（本机没有仓）时，dev 分支这一章的发号下限；dev 上已发的号 main 里还没有，只看 main 会发出同一个号
    dev_floor: int = 0
    #: u → 书文里的格号（页:列:格，不含册号）；同一 u 书文里只有一格才收
    u2a: dict[int, str] = field(default_factory=dict)

    def floor(self) -> int:
        top = max((u for cs in self.cells.values() for u, _, _ in cs), default=0)
        return max(self.u_max, top, max(self.retired, default=0), self.dev_floor)


class ReviveInRetired(RuntimeError):
    """要在账里复活的号在 book-text 的 u_retired 里（book-text 校验 check_u_continuity：作废号不许复活）。拒写，要发新号。"""


def check_revive(book: str, us, bt: "BookTextState | None", *, where: str = "", absent: bool = False) -> None:
    """账里写 revived（作废号复活）之前必须过这一关（advance／uid revive／sync 经 advance）。

    - 复活的号在 book-text（main 的 ``u_retired``，取远程时并上 dev 的）里 → 抛 ``ReviveInRetired``，提示发新号；
    - 读不到 book-text（``bt is None``）而又要复活 → 一样停（同发号：不知道书文作废了谁，不悄悄放行）。
    - ``absent=True``：已确认 book-text（main、dev）里没有这册（``load`` 返回 None，真读不到会抛 BookTextUnreadable，不走这里）。
      没出过书文的新册没有书文作废号，作废与否只看账自己的退役记录 → 放行（12-27 全上古 001 #32047 两句话自相矛盾）。
    （12-28 删了逃生口 GUJI_UID_SKIP_RETIRED_CHECK：程序自己分清「book-text 确认没有这册」和「读不到」；旧变量设着就报错。）"""
    from ..retired_env import reject as _reject_env
    _reject_env("GUJI_UID_SKIP_RETIRED_CHECK", "不用设：新书／没出过书文的册程序自己放行（absent），读不到书文仍停")
    us = {int(u) for u in us}
    if bt is None and absent:
        if us:
            import sys as _sys
            print(f"ⓘ {book}{where}：book-text 确认没有这册（读取没出错，是新书／没出过书文），复活 {len(us)} 个号只按账自己的退役记录判，放行", file=_sys.stderr)
        return
    if not us:
        return
    tag = f"{book}{where}"
    if bt is None:
        raise ReviveInRetired(f"{tag}：要复活 {sorted(us)[:8]}，但读不到 book-text，没法确认它们不在 u_retired 里（作废号不许复活）：停下；"
                              "读到书文后再跑")
    bad = sorted(us & bt.retired)
    if bad:
        raise ReviveInRetired(f"{tag}：这 {len(bad)} 个号在 book-text 的 u_retired 里（作废号不许复活）：{bad[:12]}{'…' if len(bad) > 12 else ''}；"
                              "这些格要发新号（发号下限取账、dev、main 的最大值），不要复活")


class GoneWithText(ReviveInRetired):
    """这次入账要退役的 u 在书文里还挂着字，又没有逐格写明原因的放行清单：拒推（三史 12-24 错号：同一个字没配上就换了新号）。"""


def gone_with_text(book: str, gone, bt: "BookTextState | None", *, listed: dict[int, str] | None = None) -> list[tuple[int, int, str]]:
    """要退役（gone 或并入 into，12-28 起）的 u 里，书文 char 里还挂着字（非空、非占位）的：[(u, 页, 字)]，扣掉放行清单里写了理由的。"""
    if bt is None:
        return []
    have = {u: (pg, c) for pg, cs in bt.cells.items() for u, _b, c in cs if c and c not in ("□", "〓", "▣", "？")}
    listed = listed or {}
    return sorted((u, have[u][0], have[u][1]) for u in {int(x) for x in gone} if u in have and not (listed.get(u) or "").strip())


def load_gone_list(path: str | None) -> dict[int, str]:
    """放行清单 TSV：u<TAB>理由（理由必填；有表头行也行）。env ``GUJI_UID_GONE_LIST``。"""
    out: dict[int, str] = {}
    if not path:
        return out
    for ln in open(path, encoding="utf-8").read().splitlines():
        f = ln.split("\t")
        if len(f) >= 2 and f[0].strip().isdigit() and f[1].strip():
            out[int(f[0])] = f[1].strip()
    return out


def check_gone_with_text(book: str, gone, bt: "BookTextState | None", *, dry_run: bool = False) -> list[tuple[int, int, str]]:
    """推账前：退役 u 在书文里挂着字就逐格列出并拒推（dry_run 只返回，不抛）。只有 ``GUJI_UID_GONE_LIST`` 逐格写明理由的才放行。"""
    bad = gone_with_text(book, gone, bt, listed=load_gone_list(os.environ.get("GUJI_UID_GONE_LIST")))
    if bad and not dry_run:
        lst = "、".join(f"u{u}（第 {pg} 页「{c}」）" for u, pg, c in bad[:15])
        raise GoneWithText(f"{book}：这次要退役 {len(bad)} 个 u，书文里还挂着字：{lst}{'…' if len(bad) > 15 else ''}。"
                           "同一个字没配上就换新号会让书文错位；先补配（书文字序＋整列对齐）把旧 u 接到新格，"
                           "确要退的，用 GUJI_UID_GONE_LIST=<TSV：u<TAB>理由> 逐格写明原因再推")
    return bad


class BookTextUnreadable(RuntimeError):
    """book-text 的 main 或 dev 有一边取不到：发号下限不全，停下，不悄悄只用账或只用一边。"""


def from_char(char: dict, cord: dict | None, path: str = "") -> BookTextState:
    box_of = {x["a"]: x["box"] for pg in (cord or {}).get("pages") or [] for x in pg.get("cells") or [] if x.get("box")}
    st = BookTextState(path=path, u_max=int(char.get("u_max") or 0), dev_floor=int(char.get("_dev_floor") or 0),
                       retired={int(x["u"] if isinstance(x, dict) else x) for x in char.get("u_retired") or []}
                       | {int(u) for u in char.get("_dev_retired") or []},
                       retired_into={int(x["u"]): int(x["into"]) for x in char.get("u_retired") or [] if isinstance(x, dict) and x.get("into") is not None},
                       retired_known={int(x["u"]) for x in char.get("u_retired") or [] if isinstance(x, dict) and (x.get("gone") or x.get("into") is not None)})
    for pg in char.get("pages") or []:
        out = []
        for col in pg.get("columns") or []:
            for x in col.get("cells") or []:
                if isinstance(x.get("u"), int):
                    out.append((x["u"], xywh_to_box(box_of.get(x["a"])), x.get("c")))
                    st.u2a[x["u"]] = x["a"] if x["u"] not in st.u2a else ""
        st.cells[int(pg["page"])] = out
    return st


def chapter_names(ch: str) -> list[str]:
    """章号的几种写法：册配置给的、三位、两位、不补零（史記册配置没写 chapter_width 时给两位 ``01``，book-text 实际是 ``001``）。"""
    out = [ch]
    if ch.isdigit():
        n = int(ch)
        out += [f"{n:03d}", f"{n:02d}", str(n)]
    return list(dict.fromkeys(out))


def required(led) -> bool:
    """这册的账是从 book-text 建的（有 ``src: init`` 的页行）：book-text 里有这册、它的改字工具会自己发号，
    入账必须参考它，找不到就不能静默跳过（否则新号可能撞上 book-text 已发的号）。"""
    return any((d.get("src") == "init" and int(d.get("page") or 0) > 0) or d.get("src_init") for d in led.lines)


#: 本机没有 book-text 仓时，从 GitHub raw 取（仓公开，默认分支 main）；``GUJI_BOOK_TEXT_RAW`` 可改
RAW_BASE = "https://raw.githubusercontent.com/open-guji/book-text/main"


def _cache_dir() -> Path:
    return Path(os.environ.get("GUJI_BOOK_TEXT_CACHE") or Path.home() / ".cache" / "guji" / "book-text")


def _fetch(rel: str, timeout: float = 30, *, base: str | None = None, strict: bool = False) -> bytes | None:
    """取 ``<RAW>/<rel>``：每次先上网取（u_max 要新），成功写缓存；404 → None；网络失败退回缓存（没有也 None）。

    ``strict``：网络失败不退缓存，抛 ``BookTextUnreadable``（取 dev 下限用，取不到不能悄悄少一边）。"""
    import urllib.error
    import urllib.request
    cache = _cache_dir() / (f"{base.rsplit('/', 1)[-1]}/{rel}" if base else rel)
    url = f"{base or os.environ.get('GUJI_BOOK_TEXT_RAW') or RAW_BASE}/{rel}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "guji-manager"}), timeout=timeout) as r:
            data = r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        data = None
    except (urllib.error.URLError, OSError):
        data = None
    if data is None:
        if strict:
            raise BookTextUnreadable(f"取不到 {url}（网络失败）：发号下限要同时取 dev 和 main，缺一边就停")
        return cache.read_bytes() if cache.exists() else None
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(cache.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(cache)
    return data


def _dev_state(rel: str) -> tuple[int, list[int]]:
    """同 ``_dev_floor``，另给 dev 上 u_retired 的号（复活检查要并上 dev 的作废名单）。"""
    if os.environ.get("GUJI_BOOK_TEXT_RAW"):
        return 0, []
    base = RAW_BASE.rsplit("/", 1)[0] + "/dev"
    raw = _fetch(rel, base=base, strict=True)
    if raw is None:
        return 0, []
    c = json.loads(raw)
    return from_char(c, None).floor(), sorted(from_char(c, None).retired)


def _dev_floor(rel: str) -> int:
    """同一章在 dev 分支的发号下限（顶层 u_max、最大 u、u_retired 最大）。dev 没有这章返回 0；取不到抛 ``BookTextUnreadable``。
    ``GUJI_BOOK_TEXT_RAW`` 改了源（测试／镜像）时不另取。"""
    if os.environ.get("GUJI_BOOK_TEXT_RAW"):
        return 0
    base = RAW_BASE.rsplit("/", 1)[0] + "/dev"
    raw = _fetch(rel, base=base, strict=True)
    if raw is None:
        return 0
    return from_char(json.loads(raw), None).floor()


def _remote(bid: str, ch: str, edition: str) -> tuple[dict, dict | None, str] | None:
    from ..online_lists import book_text_dir
    d = f"{book_text_dir('', bid).lstrip('/')}/{edition}"
    # 网络失败（含 5xx）一律抛 BookTextUnreadable：取不到不等于「没有这章」，不能悄悄只看账发号（12-22 总管令，17 格撞号同类）。
    # 只有 404（main 和 dev 都没有这章）才算确认没出过书文。GUJI_BOOK_TEXT_RAW 改了源（测试／镜像）时沿用旧行为。
    strict = not os.environ.get("GUJI_BOOK_TEXT_RAW")
    for c in chapter_names(ch):
        raw = _fetch(f"{d}/{c}.char.json", strict=strict)
        if raw is None:
            continue
        kraw = _fetch(f"{d}/{c}.cord.json", strict=strict)
        char = json.loads(raw)
        char["_dev_floor"], char["_dev_retired"] = _dev_state(f"{d}/{c}.char.json")
        return char, (json.loads(kraw) if kraw else None), f"{os.environ.get('GUJI_BOOK_TEXT_RAW') or RAW_BASE}/{d}/{c}.char.json"
    if strict:                                          # main 没有：dev 上有（还没合进 main）也要当下限，不能当「没书文」
        dev_base = RAW_BASE.rsplit("/", 1)[0] + "/dev"
        for c in chapter_names(ch):
            raw = _fetch(f"{d}/{c}.char.json", base=dev_base, strict=True)
            if raw is None:
                continue
            kraw = _fetch(f"{d}/{c}.cord.json", base=dev_base, strict=True)
            char = json.loads(raw)
            return char, (json.loads(kraw) if kraw else None), f"{dev_base}/{d}/{c}.char.json"
    return None


def load_raw(book: str, ws: str | None = None, repo: str | None = None,
             edition: str = "default") -> tuple[dict, dict | None, str] | None:
    """按册配置找到 book-text 现行的 ``(char, cord, 路径)``；找不到返回 None。找法同 ``load``。"""
    try:
        from ..online_lists import _cfg, book_text_dir, ident
        bid, ch = ident(book, ws or os.environ.get("GUJI_WORKSPACE"))
        if not (bid and ch):
            return None
        root = repo or _cfg()["book_text"]
        if not repo and not Path(root, "Book").is_dir():
            return _remote(bid, ch, edition)
        d = Path(book_text_dir(root, bid)) / edition
        cp = next((d / f"{c}.char.json" for c in chapter_names(ch) if (d / f"{c}.char.json").exists()), None)
        if cp is None:
            return None
        ch = cp.name[:-len(".char.json")]
        char = json.loads(cp.read_text(encoding="utf-8"))
        kp = d / f"{ch}.cord.json"
        cord = json.loads(kp.read_text(encoding="utf-8")) if kp.exists() else None
        return char, cord, str(cp)
    except BookTextUnreadable:
        raise
    except Exception as e:  # noqa: BLE001 —— 读不到不等于没有：不再悄悄返回 None 让调用方只看账发号（12-22 总管令）
        raise BookTextUnreadable(f"{book} 的 book-text 读不到（{type(e).__name__}：{e}）：发号下限不全，停下；"
                                 "确认这册没出过书文才可以 --no-book-text") from e


def load_raw_or_absent(book: str, ws: str | None = None, repo: str | None = None, edition: str = "default"):
    """``load_raw``，但本机没有时再去 GitHub（main、dev）确认：返回 ``(raw, absent)``。
    raw 有＝读到了；raw None 且 absent=True＝main、dev 都确认没有这册书文（404）；读不到／查不清抛 BookTextUnreadable（照旧停）。
    给了 ``repo``（本机仓）却没有这章时，不能只凭本机说没有：还要问远程。"""
    r = load_raw(book, ws, repo, edition)
    if r is not None:
        return r, False
    from ..online_lists import ident
    try:
        bid, ch = ident(book, ws or os.environ.get("GUJI_WORKSPACE"))
    except Exception as e:  # noqa: BLE001
        raise BookTextUnreadable(f"{book}：查不到书／章标识（{type(e).__name__}：{e}），没法确认书文有没有") from e
    if not (bid and ch):
        raise BookTextUnreadable(f"{book}：册配置里没有书／章标识，没法确认书文有没有")
    r2 = _remote(bid, ch, edition)          # 网络错误抛 BookTextUnreadable；main、dev 都 404 才返回 None
    return (r2, False) if r2 is not None else (None, True)


def load(book: str, ws: str | None = None, repo: str | None = None, edition: str = "default") -> BookTextState | None:
    """按册配置找到 book-text 的 char＋cord；找不到返回 None。

    找法：给了 ``repo``（``--book-text``）只看它；否则本机有 book-text 仓（``GUJI_BOOK_TEXT``，缺省同 ``online_lists``）就看本机，
    本机没有仓才从 GitHub raw（main 分支）只取这一章的 char＋cord，缓存在 ``~/.cache/guji/book-text``（取不到网时用缓存）。
    这样标 main 的机器不用另配 book-text（主线程 11-25）。"""
    r = load_raw(book, ws, repo, edition)
    return from_char(*r) if r else None


def remote_state(book: str, ws: str | None = None, edition: str = "default") -> BookTextState | None:
    """GitHub 上 main、dev 的这章书文；两边都没有、或册配置里没有书／章标识返回 None；取不到抛 ``BookTextUnreadable``。"""
    from ..online_lists import ident
    try:
        bid, ch = ident(book, ws or os.environ.get("GUJI_WORKSPACE"))
    except Exception:  # noqa: BLE001 —— 没有册配置：查不了远程，沿用只看本机
        return None
    if not (bid and ch):
        return None
    r = _remote(bid, ch, edition)
    return from_char(*r) if r else None


def with_remote(book: str, bt: "BookTextState | None") -> "BookTextState | None":
    """发号前对齐远程。本机仓只是当前检出的那一份，可能缺这章、落后、没有 dev 上新发的号（史記表格格的号只在书文里，
    账上没有，12-28）：本机没读到就用远程的；读到本机的，发号下限再并上远程 main、dev。"""
    if bt is not None and (not bt.path or bt.path.startswith("http")):
        return bt                                    # 本来就是远程取的（已含 dev），或调用方自己拼的
    r = remote_state(book)
    if r is None:
        return bt
    if bt is None:
        return r
    bt.dev_floor = max(bt.dev_floor, r.floor())
    return bt


def issue_floor(led, bt: "BookTextState | None") -> int:
    """发号下限的唯一入口：账 u_max 与 book-text（main＋dev）下限取大。advance 发号、换包／落书文写 char 顶层 u_max 都走它，
    各处不再各算各的（17 格撞号：书侧只看书、账侧只看账）。"""
    return max(led.u_max(), bt.floor() if bt else 0)


def ledger_u_max(book: str, root=None) -> int:
    """这册账的 u_max；本机没有账（或读不出）返回 0（不挡，只是不帮着抬）。换包／落书文用它抬 char 顶层 u_max。"""
    try:
        from .ledger import Ledger
        led = Ledger.load(book, root)
        return led.u_max() if led.exists else 0
    except Exception:  # noqa: BLE001
        return 0


def _adopt_allowed(line: dict) -> bool:
    """核过图、点名放行的页（与入账字对照闸同一对环境变量）。"""
    ok = {p.strip() for p in os.environ.get("GUJI_UID_CHAR_OK", "").split(",") if p.strip()}
    return str(line.get("page")) in ok and bool(os.environ.get("GUJI_UID_CHAR_WHY"))


def _check_adopt_shift(line: dict, cut, cand) -> None:
    """认领前核平移：book-text 的框可能是换图前的坐标，整页对新切分有系统平移时不许按框认领（12-25）。"""
    from .match import Cell
    from .shift import suspect_shift
    if _adopt_allowed(line):
        return
    est = suspect_shift([Cell(str(u), b, c) for u, b, c in cand if b], cut.cells)
    if est:
        raise SystemExit(f"✗ {line.get('book')}：第 {line.get('page')} 页 book-text 的框对现行切分整页平移 dx={est[0]:g} dy={est[1]:g}"
                         "（页图换过、书文还在旧图上），按框认领会绑到邻格；这页没入账。先按平移量对位，核过图确实无误才设 "
                         "GUJI_UID_CHAR_OK=<页> 和 GUJI_UID_CHAR_WHY=<理由>")


def _check_adopt_chars(line: dict, new_chars: dict, book_chars: dict, adopted_us: set) -> None:
    """认领来的号抽字比对：号上的书文字与格上认出的字不一致过多就拒（阈值同 ``char_gate``）。"""
    from .char_gate import CharMismatch, page_mismatch
    if not adopted_us or os.environ.get("GUJI_UID_CHAR_GATE") == "0" or _adopt_allowed(line):
        return
    from types import SimpleNamespace
    cut = SimpleNamespace(cells=[SimpleNamespace(id=k, c=v) for k, v in new_chars.items()])
    sub = {"map": {k: u for k, u in line["map"].items() if u in adopted_us}}
    bad, n, ex = page_mismatch(sub, cut, {u: c for u, c in book_chars.items() if c})
    from . import char_gate as G
    if n >= G.MIN_CMP and bad >= G.MIN_BAD and bad / n >= G.FRAC:
        raise CharMismatch(str(line.get("book")), {line.get("page"): (bad, n, ex)})


def adopt(line: dict, cut, bt: BookTextState, known: set[int]) -> int:
    """把本行里要发新号的格，换成 book-text 已发、账上还没有的 u（框对得上的）。就地改 ``line``，返回认领格数。"""
    cand = [(u, b, c) for u, b, c in bt.cells.get(int(line["page"]), []) if u not in known]
    if not cand:
        return 0
    fresh = {x["u"]: x for x in line["lineage"] if x.get("new") or "split_from" in x}
    if not fresh:
        return 0
    cell_of_u = {u: k for k, u in line["map"].items()}
    box = {c.id: c.box for c in cut.cells}
    ch = {c.id: c.c for c in cut.cells}
    _check_adopt_shift(line, cut, cand)
    pairs = []
    for nu in fresh:
        k = cell_of_u.get(nu)
        nb = box.get(k)
        if nb is None:
            continue
        for bu, bb, bc in cand:
            if bb is None or (bc and ch.get(k) == ""):     # 有字的 book-text 格不让空格认领（同 match 第 0 条）
                continue
            s = iou(nb, bb)
            if s >= IOU_MIN:
                pairs.append((-s, nu, bu))
            elif bc and ch.get(k) == bc:
                d = (((nb[0] + nb[2]) - (bb[0] + bb[2])) ** 2 + ((nb[1] + nb[3]) - (bb[1] + bb[3])) ** 2) ** .5 / 2
                if d < 0.6 * max(nb[2] - nb[0], nb[3] - nb[1], bb[2] - bb[0], bb[3] - bb[1]):
                    pairs.append((1 + d, nu, bu))      # 排在所有 IoU 配对之后
    used_n: set[int] = set()
    used_b: set[int] = set()
    n = 0
    for _, nu, bu in sorted(pairs):
        if nu in used_n or bu in used_b:
            continue
        used_n.add(nu)
        used_b.add(bu)
        line["map"][cell_of_u[nu]] = bu
        x = fresh[nu]
        x["u"] = bu
        x["src"] = "book-text"
        n += 1
    _check_adopt_chars(line, ch, {bu: bc for bu, _bb, bc in cand}, {line["map"][cell_of_u[nu]] for nu in used_n})
    if n:
        v = line.setdefault("via", {})
        v["book_text"] = v.get("book_text", 0) + n
    return n
