"""账 vs 书文 逐册对账（GM2，12-22；总管令：每日对账指标，先只读，先后汉书、史記、汉书）。

比较中心库身份账（``feedback/uid/<册>.jsonl`` 各页最新一行）与 book-text 的 ``<册>.char.json``（缺省 dev 分支，``--branch main`` 看 main），
按册出数、按原因分类，输出 TVQ jsonl（CV0 接入契约 v0.2）＋明细 tsv。**全程只读**：账用 ``guji db pull --only`` 拉到本机临时目录，
book-text 走 raw.githubusercontent.com；按册分段、册与册之间错峰（缺省 3 秒），不扫全表。

原因分类（每个有差异的格只记一类，按下面顺序判）：
  U_RETIRED_REUSED   书里这格的 u 在账里已作废（into／gone）——真撞号（17 格那类）
  BOOK_U_UNLEDGERED  书里这格的 u 账里从没有过——书侧发号没登账（含 u 超过账 u_max 的）
  U_MOVED            同一个 u 账里在别的格——换包后格位挪了、账没跟上
  CELL_U_DIFF        同一格两边的 u 不同，且两个 u 都还在账里别处/书里别处——各自发号
  LEDGER_ONLY_CELL   格只在账里（书里没有这格）
  BOOK_ONLY_CELL     格只在书里（账里没有这格，书里没带 u 也算这一类的另一半，见 BOOK_NO_U）
  BOOK_NO_U          书里这格没有 u
  PAGE_BOOK_SHORT_CELL 账有、书里没有，且这页书文不到账的一半（页没落或被换包清了；按页数看 PAGES_BOOK_SHORT，不混进格差）
  FORM_ONLY          只是口径不同：册名写法（01／1）、叠格后缀 .n 两边写法不一致——**不算真错位**
  BLANK_CELL         （--products 才有）账有书无但是空格：包标无墨／整页空／列首列尾——不算真错位，依据见 blank_cells.py
  U_MOVED_OTHER_END  （--products 才有）账有书无，但这个 u 书文在别的格有字（字没缺，是挪格，书侧已按 U_MOVED 计）
  INK_NO_TEXT        （--products 才有）账有书无且包里这格有字：有墨无字，真缺字，进真错位并列清单
  给了 --products 后，LEDGER_ONLY_CELL／PAGE_BOOK_SHORT_CELL 里剩下的就是「判不出」（要看图），不并进空格。
真错位 = 前五类（含 LEDGER_ONLY/BOOK_ONLY 的是「格有无」差，单独计），口径差 FORM_ONLY 单独计。

指标（tag ``BOOK.<ws>.<册>.UID.<名>``，window=``all``，只告警）：
  LEDGER_BOOK_DIFF_CELLS（=前五类各格数之和，不含 FORM_ONLY）、BOOK_U_UNLEDGERED_CELLS、U_RETIRED_REUSED_CELLS、
  U_MOVED_CELLS、CELL_U_DIFF_CELLS、LEDGER_ONLY_CELLS、BOOK_ONLY_CELLS、BOOK_NO_U_CELLS、FORM_ONLY_CELLS、
  PAGES_BOOK_SHORT（账该页 ≥20 格而书文该页不到一半的页数，多半是换包把页清空，后汉书 04 的 130／92／94 页就是；detail 列页号）、
  UMAX_BOOK_OVER_LEDGER（书 u_max 减账 u_max，>0 才是反超；value 可为负）；
  BOOK_LACK_CELLS／BOOK_LACK_PAGES（切分认出了字、书文没有格，见 ``book_lack``；>0 就要看图处理）、BOOK_FRAME_PAGES（页框整体对不上）。

用法：
  python -m guji_manager.ops.uid_book_diff --ws 988g25ri0x --vols 02 03 04 --out /tmp/uid_diff
  python -m guji_manager.ops.uid_book_diff --ws 988g25ri0x --all-vols --out /tmp/uid_diff --jsonl metrics/2026-12-23.jsonl
需要本机装 open-guji-cv（有 ``guji`` 命令）和令牌环境（GUJI_DATA_TOKEN）。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

from ..uid import booktext as BT
from ..uid.adopt import bt_cells
from ..uid.ledger import Ledger

SRC = "uid_book_diff@v1"
_STACK = re.compile(r"\.[1-9]$")
CLASSES = ("U_RETIRED_REUSED", "BOOK_U_UNLEDGERED", "U_MOVED", "CELL_U_DIFF", "LEDGER_ONLY_CELL", "BOOK_ONLY_CELL",
           "BOOK_NO_U", "PAGE_BOOK_SHORT_CELL", "FORM_ONLY", "BLANK_CELL", "INK_NO_TEXT", "U_MOVED_OTHER_END")


def _git_ledger_root(ws: str, work: Path) -> Path | None:
    """书仓为真源（git 模式）的书：账在书仓 ``feedback/uid/``、中心库里的行已清，``guji db pull`` 会报「已登记为书仓为真源」。
    这种书把书仓的 feedback/uid 稀疏克隆（只读）到 work/data/main/<ws>，返回数据根；不是 git 书返回 None。
    要书仓读令牌（gitmode.TOKEN_ENV）；克隆不了就抛 GitModeError，不退回读中心库的空账（01-01、01-02 每日档后汉书、史記、三国志因此缺数）。"""
    try:
        from ..datastore import archived, gitmode
        if ws not in archived.git_books():
            return None
    except Exception:  # noqa: BLE001 —— 读不到登记就按老路走
        return None
    root = work / "data" / "main" / ws
    if not (root / ".git").exists():
        gitmode.lender_copy(ws, root, paths=("feedback/uid",))
    return root


def pull_ledger(ws: str, vol: str, work: Path) -> Path:
    """拉一册的账到 work/<ws>/；返回数据根（含 feedback/uid/<册>.jsonl）。只读：``guji db pull --only`` 单文件。"""
    g = _git_ledger_root(ws, work)
    if g is not None:
        return g
    wsdir = work / f"ws_{ws}"
    wsdir.mkdir(parents=True, exist_ok=True)
    (wsdir / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
    (wsdir / "workspace.yaml").write_text(f"id: {ws}\n", encoding="utf-8")
    env = dict(os.environ, GUJI_DATA_HOME=str(work / "data"))
    r = subprocess.run(["guji", "db", "pull", "-w", str(wsdir), "--only", f"feedback/uid/{vol}.jsonl", "--no-rebuild"],
                       capture_output=True, text=True, env=env, timeout=600)
    if r.returncode != 0:
        raise RuntimeError(f"guji db pull 失败（{ws} {vol}）：{(r.stderr or r.stdout)[-300:]}")
    return work / "data" / "main" / ws


def list_ledger_vols(ws: str, work: Path) -> list[str]:
    g = _git_ledger_root(ws, work)
    if g is not None:
        return sorted(p.stem for p in (g / "feedback" / "uid").glob("*.jsonl"))
    wsdir = work / f"ws_{ws}"
    wsdir.mkdir(parents=True, exist_ok=True)
    (wsdir / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
    (wsdir / "workspace.yaml").write_text(f"id: {ws}\n", encoding="utf-8")
    env = dict(os.environ, GUJI_DATA_HOME=str(work / "data"))
    r = subprocess.run(["guji", "db", "pull", "-w", str(wsdir), "--only", "feedback/uid/", "--no-rebuild"],
                       capture_output=True, text=True, env=env, timeout=1800)
    if r.returncode != 0:
        raise RuntimeError(f"guji db pull 失败（{ws} 账目录）：{(r.stderr or r.stdout)[-300:]}")
    d = work / "data" / "main" / ws / "feedback" / "uid"
    return sorted(p.stem for p in d.glob("*.jsonl"))


def lack_records(ws: str, vol: str, rows: list[dict], ts: str, branch: str) -> list[dict]:
    """书文缺字（``book_lack``）三个指标：缺字格、缺字页、页框对不上页。缺字页 >0 就该处理。"""
    lack = [r for r in rows if r["kind"] == "lack"]
    frame = [r["page"] for r in rows if r["kind"] == "frame"]

    def one(name: str, value: int, unit: str, pages: list) -> dict:
        return {"ts": ts, "tag": f"BOOK.{ws}.{vol}.UID.{name}", "value": value, "unit": unit, "window": "all", "n": value,
                "quality": "GOOD", "src": SRC, "detail": {"branch": branch, "pages": pages[:60]}}
    return [one("BOOK_LACK_CELLS", sum(r["n"] for r in lack), "cells", [r["page"] for r in lack]),
            one("BOOK_LACK_PAGES", len(lack), "pages", [r["page"] for r in lack]),
            one("BOOK_FRAME_PAGES", len(frame), "pages", frame)]


def fetch_char(ws: str, vol: str, branch: str) -> dict | None:
    """book-text 一册的 char.json（raw）；两种章号写法都试；404 返回 None，网络失败抛 BookTextUnreadable。"""
    from ..online_lists import book_text_dir
    d = f"{book_text_dir('', ws).lstrip('/')}/default"
    base = f"https://raw.githubusercontent.com/open-guji/book-text/{branch}"
    for c in BT.chapter_names(vol):
        raw = BT._fetch(f"{d}/{c}.char.json", base=base, strict=True)
        if raw is not None:
            ch = json.loads(raw)
            ch["_path"] = f"{d}/{c}.char.json"
            return ch
    return None


_HALF = re.compile(r"(?<=\d)[ab](?=(\.[1-9])?$)")


def slot(a: str) -> str:
    """格位：去掉夹注半格后缀 a／b（和叠格后缀不计）。:2、:2a、:2b 同一格位（并成一格的夹注拆成 a／b 后账键没跟着改，12-28 殿本 21:225）。"""
    return _HALF.sub("", _STACK.sub("", a))


def _letter(a: str) -> str | None:
    m = _HALF.search(_STACK.sub("", a))
    return m.group(0) if m else None


def same_slot(a: str | None, b: str | None) -> bool:
    """同格位且至少一边是整格（:2 对 :2a／:2b）；两边都是半格但 a／b 不同（:2a 对 :2b）是真挪位，仍不算。"""
    if not (a and b and slot(a) == slot(b)):
        return False
    la, lb = _letter(a), _letter(b)
    return la is None or lb is None or la == lb


def _form(a: str) -> str:
    """去掉叠格后缀，只留「页:列:格[ab]」。"""
    return _STACK.sub("", a)


def diff_vol(led: Ledger, char: dict, judge=None) -> dict:
    """账（各页最新行）与书（char）对账。返回 {counts, rows, u_max_ledger, u_max_book}。"""
    cells, bt_ret, bt_umax = bt_cells(char)
    book_a2u: dict[str, int] = {}
    book_no_u: list[str] = []
    for pg in char.get("pages") or []:
        for col in pg.get("columns") or []:
            for x in col.get("cells") or []:
                a = x.get("a")
                if not a:
                    continue
                if isinstance(x.get("u"), int):
                    book_a2u[a] = x["u"]
                else:
                    book_no_u.append(a)
    n = len(led.book) + 1
    led_a2u = {k[n:]: int(u) for k, u in led.current().items()}
    led_u2a = {u: a for a, u in led_a2u.items()}
    book_u2a = {u: a for a, u in book_a2u.items()}
    ret = led.retired()
    known = set(led_u2a) | set(ret)
    for d in led.lines:                                   # 账里出现过的所有 u（含已挪走的历史号）
        known.update(int(u) for u in (d.get("map") or {}).values())
        known.update(int(x["u"]) for x in d.get("lineage") or [])
    led_umax = led.u_max()
    pg_l, pg_b = Counter(a.split(":")[0] for a in led_a2u), Counter(a.split(":")[0] for a in book_a2u)
    short = sorted((int(pg) for pg, nl in pg_l.items() if nl >= 20 and pg_b.get(pg, 0) < nl * 0.5), key=int)
    short_set = {str(x) for x in short}
    form_u: dict[str, set[int]] = {}                       # 叠格后缀不计的格号 → 账里的 u（口径差判断用）
    for a, u in led_a2u.items():
        form_u.setdefault(_form(a), set()).add(u)
    book_form = {_form(a) for a in book_a2u}
    book_slot_u: dict[str, set[int]] = {}
    for _a, _u in book_a2u.items():
        book_slot_u.setdefault(slot(_a), set()).add(_u)
    led_slot_u: dict[str, set[int]] = {}
    for _a, _u in led_a2u.items():
        led_slot_u.setdefault(slot(_a), set()).add(_u)

    def slot_ok(a_led: str, a_book: str) -> bool:
        """同格位、且账与书文这一格位上的 u 集合完全相同才算只是写法不同；一边一个号、一边两个号（两字并一格或被拆开）不是，仍拦。"""
        return same_slot(a_led, a_book) and led_slot_u.get(slot(a_led)) == book_slot_u.get(slot(a_book))
    rows: list[tuple[str, str, str, str]] = []            # (类, 格, 账 u, 书 u)
    for a, bu in sorted(book_a2u.items()):
        lu = led_a2u.get(a)
        if lu == bu:
            continue
        if bu in ret:
            rows.append(("U_RETIRED_REUSED", a, str(lu or ""), str(bu)))
        elif bu not in known or bu > led_umax:
            rows.append(("BOOK_U_UNLEDGERED", a, str(lu or ""), str(bu)))
        elif bu in led_u2a and led_u2a[bu] != a and slot_ok(led_u2a[bu], a):
            rows.append(("FORM_ONLY", a, str(lu or ""), f"{bu}→账在{led_u2a[bu]}（同格位，整格／半格写法不同，按 u 落）"))
        elif bu in led_u2a and led_u2a[bu] != a:
            rows.append(("U_MOVED", a, str(lu or ""), f"{bu}→账在{led_u2a[bu]}"))
        elif lu is None:
            rows.append(("FORM_ONLY" if bu in form_u.get(_form(a), ()) else "BOOK_ONLY_CELL", a, "", str(bu)))
        else:
            rows.append(("CELL_U_DIFF", a, str(lu), str(bu)))
    for a, lu in sorted(led_a2u.items()):
        if a not in book_a2u and a not in book_no_u:
            kind = None
            if a.split(":")[0] in short_set:                   # 整页书文几乎空：多半页没落或被换包清了，单列，不混进格差
                kind = "PAGE_BOOK_SHORT_CELL"
            elif _form(a) in book_form and lu in {book_a2u[b] for b in book_a2u if _form(b) == _form(a)}:
                kind = "FORM_ONLY"
            elif lu in book_slot_u.get(slot(a), ()) and led_slot_u.get(slot(a)) == book_slot_u.get(slot(a)):   # 同格位、u 集合相同：整格／半格写法不同（:2 对 :2a），不算缺格
                kind = "FORM_ONLY"
            else:
                kind = "LEDGER_ONLY_CELL"
            why = ""
            if judge is not None and kind != "FORM_ONLY":      # 用包产物把「账有书无」里的空格／有墨无字分出来（SJ 12-24）
                if lu in book_u2a:                             # 这个 u 书文在别的格有字：字没缺，是挪格（书侧已按 U_MOVED 计）
                    kind, why = "U_MOVED_OTHER_END", f"u 在书文 {book_u2a[lu]}"
                else:
                    v, why = judge(a)
                    kind = {"blank": "BLANK_CELL", "ink": "INK_NO_TEXT"}.get(v, kind)
            rows.append((kind, a, str(lu), why))
    for a in book_no_u:
        rows.append(("BOOK_NO_U", a, str(led_a2u.get(a, "")), ""))
    counts = Counter(r[0] for r in rows)
    return {"counts": counts, "rows": rows, "pages_book_short": short, "u_max_ledger": led_umax, "u_max_book": max(int(char.get("u_max") or 0), bt_umax),
            "n_book": len(book_a2u) + len(book_no_u), "n_ledger": len(led_a2u)}


def book_commit_ts(path: str, branch: str) -> str:
    """book-text 该册 char.json 在分支上最近一次提交时间（谁新谁旧的参照）。读本机克隆（环境变量 BOOK_TEXT_REPO，
    缺省 ~/open-guji/book-text，要有够深的历史）；取不到返回空串，「谁新」就留空，不猜。"""
    repo = os.environ.get("BOOK_TEXT_REPO") or os.path.expanduser("~/open-guji/book-text")
    if not path or not os.path.isdir(repo):
        return ""
    r = subprocess.run(["git", "-C", repo, "log", "-1", "--format=%cI", f"origin/{branch}", "--", path], capture_output=True, text=True)
    t = r.stdout.strip() if r.returncode == 0 else ""
    if not t:
        return ""
    return dt.datetime.fromisoformat(t).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def page_slices(led: Ledger, char: dict, book_ts: str) -> list[dict]:
    """逐页比账与书的格键集合：键集合相同＝同一次切分；不同则列出各差几格、谁新谁旧。
    谁新：账该页最新行的 ts 与书该册最近提交时间比（只是参照，不是定论）。"""
    n = len(led.book) + 1
    last: dict[int, dict] = {}
    for d in led.lines:
        if d.get("page") is not None:
            last[int(d["page"])] = d
    book_keys: dict[int, set] = {}
    for pg in char.get("pages") or []:
        ks = {x["a"] for col in pg.get("columns") or [] for x in col.get("cells") or [] if x.get("a")}
        book_keys[int(pg["page"])] = ks
    out = []
    for pg in sorted(set(last) | set(book_keys)):
        d = last.get(pg)
        lk = {k[n:] for k in (d.get("map") or {})} if d else set()
        bk = book_keys.get(pg, set())
        if lk == bk:
            continue
        only_l, only_b = len(lk - bk), len(bk - lk)
        lts = (d or {}).get("ts", "")
        if not lk:
            kind = "LEDGER_PAGE_EMPTY_BOOK_HAS"           # 账最新行 0 格、书有格：补回页没登账之类
        elif len(bk) < len(lk) * 0.5:
            kind = "BOOK_PAGE_SHORT"
        else:
            kind = "SLICE_DIFF"
            ch = d.get("chars")
            if only_b == 0 and ch is not None:             # 账有、书没有的格全是包里没认出字的空格＝书文不收空格，口径差
                miss = [k for k in (d.get("map") or {}) if k[n:] in lk - bk]
                if all(not ch.get(k) for k in miss):
                    kind = "SLICE_BLANK_ONLY"
            elif only_b == 0:
                kind = "SLICE_DIFF_NO_CHARS"                # 旧账行没存字，分不出空格，单列
        # 谁新：书文 char 里没有切分包版本记录，文件提交时间又是最近一次任何改动（不是该页切分的时间），
        # 所以不下结论，留给人按「账最新行时间／包标签」判。只有书该册最近提交早于账该页行才能肯定账更新。
        newer = "账新" if (lts and book_ts and lts > book_ts) else ""
        out.append({"page": pg, "kind": kind, "n_ledger": len(lk), "n_book": len(bk), "only_ledger": only_l, "only_book": only_b,
                    "ledger_ts": lts, "ledger_src": (d or {}).get("src", ""), "ledger_label": (d or {}).get("label", ""), "newer": newer})
    return out


def tvq(ws: str, vol: str, res: dict, ts: str, branch: str) -> list[dict]:
    c = res["counts"]
    real = sum(c.get(k, 0) for k in ("U_RETIRED_REUSED", "BOOK_U_UNLEDGERED", "U_MOVED", "CELL_U_DIFF", "LEDGER_ONLY_CELL", "BOOK_ONLY_CELL", "BOOK_NO_U", "INK_NO_TEXT"))
    n = res["n_book"]
    base = {"ts": ts, "window": "all", "unit": "cells", "quality": "GOOD", "src": SRC, "n": n}

    def one(name: str, value, unit: str = "cells", **extra):
        d = {**base, "tag": f"BOOK.{ws}.{vol}.UID.{name}", "value": value, "unit": unit,
             "detail": {"branch": branch, "n_ledger": res["n_ledger"], "n_book": n, **extra}}
        if n < 20:
            d["quality"] = "UNCERTAIN"
        return d
    out = [one("LEDGER_BOOK_DIFF_CELLS", real)]
    for k, name in (("U_RETIRED_REUSED", "U_RETIRED_REUSED_CELLS"), ("BOOK_U_UNLEDGERED", "BOOK_U_UNLEDGERED_CELLS"),
                    ("U_MOVED", "U_MOVED_CELLS"), ("CELL_U_DIFF", "CELL_U_DIFF_CELLS"), ("LEDGER_ONLY_CELL", "LEDGER_ONLY_CELLS"),
                    ("BOOK_ONLY_CELL", "BOOK_ONLY_CELLS"), ("BOOK_NO_U", "BOOK_NO_U_CELLS"), ("PAGE_BOOK_SHORT_CELL", "PAGE_BOOK_SHORT_CELLS"), ("FORM_ONLY", "FORM_ONLY_CELLS"), ("BLANK_CELL", "BLANK_CELLS"), ("INK_NO_TEXT", "INK_NO_TEXT_CELLS"), ("U_MOVED_OTHER_END", "U_MOVED_OTHER_END_CELLS")):
        out.append(one(name, c.get(k, 0)))
    sl = res.get("slices") or []
    for kind, name in (("SLICE_DIFF", "SLICE_DIFF_PAGES"), ("SLICE_BLANK_ONLY", "SLICE_BLANK_ONLY_PAGES"), ("SLICE_DIFF_NO_CHARS", "SLICE_DIFF_NO_CHARS_PAGES"), ("LEDGER_PAGE_EMPTY_BOOK_HAS", "LEDGER_EMPTY_BOOK_HAS_PAGES"), ("BOOK_PAGE_SHORT", "BOOK_PAGE_SHORT_PAGES")):
        out.append(one(name, sum(1 for x in sl if x["kind"] == kind), "pages", pages=[x["page"] for x in sl if x["kind"] == kind][:60]))
    out.append(one("PAGES_BOOK_SHORT", len(res["pages_book_short"]), "pages", pages=res["pages_book_short"][:60]))
    out.append(one("UMAX_BOOK_OVER_LEDGER", res["u_max_book"] - res["u_max_ledger"], "count",
                   u_max_book=res["u_max_book"], u_max_ledger=res["u_max_ledger"]))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ws", required=True, help="工作区 id＝book-text 书 id（如后汉书 988g25ri0x）")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--vols", nargs="+", help="册名（账文件名，如 02 03 04）")
    g.add_argument("--all-vols", action="store_true", help="账目录里所有册")
    ap.add_argument("--branch", default="dev", help="book-text 分支（缺省 dev；main 看已标 main 的）")
    ap.add_argument("--out", required=True, help="明细 tsv 输出目录")
    ap.add_argument("--jsonl", default=None, help="TVQ jsonl 追加到这个文件（缺省只写 --out 里的）")
    ap.add_argument("--sleep", type=float, default=3.0, help="册与册之间的间隔秒数（错峰，缺省 3）")
    ap.add_argument("--work", default=None, help="账拉取的临时目录（缺省建一个）")
    ap.add_argument("--products", default=None, help="包产物根目录（<根>/<册>/<步骤>/pNNNN.json）；给了就把账有书无的格分成 空格 BLANK_CELL／有墨无字 INK_NO_TEXT／判不出（原类）")
    a = ap.parse_args(argv)
    work = Path(a.work or tempfile.mkdtemp(prefix="uid_book_diff_"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    vols = list_ledger_vols(a.ws, work) if a.all_vols else a.vols
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    allrec: list[dict] = []
    summary = []
    for i, vol in enumerate(vols):
        if i:
            time.sleep(a.sleep)
        try:
            root = pull_ledger(a.ws, vol, work) if not a.all_vols else work / "data" / "main" / a.ws
            led = Ledger.load(vol, root / "feedback" / "uid")
            if not led.exists:
                print(f"{vol}：账不存在／空，跳过", file=sys.stderr)
                continue
            char = fetch_char(a.ws, vol, a.branch)
        except Exception as e:  # noqa: BLE001
            print(f"{vol}：读不到（{type(e).__name__}：{e}）→ MISSING，不写 0", file=sys.stderr)
            allrec.append({"ts": ts, "tag": f"BOOK.{a.ws}.{vol}.UID.LEDGER_BOOK_DIFF_CELLS", "value": None, "n": None, "window": "all",
                           "unit": "cells", "quality": "MISSING", "src": SRC, "detail": {"branch": a.branch, "err": type(e).__name__}})
            continue
        if char is None:
            print(f"{vol}：book-text {a.branch} 没有这册，跳过", file=sys.stderr)
            continue
        judge = None
        if a.products:
            from .blank_cells import judge_fn
            judge = judge_fn(a.products, vol)
        res = diff_vol(led, char, judge)
        res["slices"] = page_slices(led, char, book_commit_ts(char.get("_path", ""), a.branch))
        with open(out / f"{a.ws}-{vol}-{a.branch}-slices.tsv", "w", encoding="utf-8") as f:
            f.write("页\t类\t账格数\t书格数\t仅账\t仅书\t账最新行ts\t来源\t包标签\t谁新\n")
            for x in res["slices"]:
                f.write("\t".join(str(x[k]) for k in ("page", "kind", "n_ledger", "n_book", "only_ledger", "only_book", "ledger_ts", "ledger_src", "ledger_label", "newer")) + "\n")
        allrec += tvq(a.ws, vol, res, ts, a.branch)
        try:
            from .book_lack import fetch_book
            cord = fetch_book(a.ws, vol, "cord", a.branch)
        except Exception as e:  # noqa: BLE001
            cord = None
            print(f"{vol}：cord 读不到（{type(e).__name__}），缺字页没查", file=sys.stderr)
        if cord is not None:
            from .book_lack import _skip, check_vol
            lack = check_vol(led, char, cord, _skip(vol))
            allrec += lack_records(a.ws, vol, lack, ts, a.branch)
            with open(out / f"{a.ws}-{vol}-{a.branch}-lack.tsv", "w", encoding="utf-8") as f:
                f.write("页\t类\t缺字数\t例\n")
                for x in lack:
                    f.write(f"{x['page']}\t{x['kind']}\t{x['n']}\t{' '.join(x['eg'])}\n")
        with open(out / f"{a.ws}-{vol}-{a.branch}.tsv", "w", encoding="utf-8") as f:
            f.write("类\t格\t账u\t书u\n")
            for r in res["rows"]:
                f.write("\t".join(r) + "\n")
        c = res["counts"]
        real = sum(v for k, v in c.items() if k not in ("FORM_ONLY", "PAGE_BOOK_SHORT_CELL", "BLANK_CELL", "U_MOVED_OTHER_END"))
        summary.append((vol, res["n_ledger"], res["n_book"], real, dict(c), res["u_max_ledger"], res["u_max_book"]))
        print(f"{vol}：账 {res['n_ledger']} 格 书 {res['n_book']} 格 差 {real}（{dict(c)}） u_max 账 {res['u_max_ledger']} 书 {res['u_max_book']}")
    if a.all_vols:                                        # 整部书的缺字页合计，看板上一个数看积了多少
        for name in ("BOOK_LACK_PAGES", "BOOK_LACK_CELLS", "BOOK_FRAME_PAGES"):
            rs = [r for r in allrec if r["tag"].endswith(f".UID.{name}")]
            if rs:
                total = sum(r["value"] for r in rs)
                allrec.append({**rs[0], "tag": f"BOOK.{a.ws}.ALL.UID.{name}", "value": total, "n": total,
                               "detail": {"branch": a.branch, "vols": [r["tag"].split(".")[2] for r in rs if r["value"]]}})
    p = out / f"{a.ws}-{a.branch}-metrics.jsonl"
    with open(p, "w", encoding="utf-8") as f:
        for r in allrec:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    if a.jsonl:
        with open(a.jsonl, "a", encoding="utf-8") as f:
            for r in allrec:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"→ {p}（{len(allrec)} 行）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
