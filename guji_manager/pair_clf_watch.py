"""pair_clf 自动停放（CV0 12-24 22:41Z 定，GM4 做）：读回用户点选时比一下——异体分类器（channel=pair_clf）放行的格，被**用户本人**点成了另一个字，
就把该「字对×书」写进中心库停放名单（corpus-base:config/pair_clf_stopped.json，全局一份，只增；本地文件和环境变量只许再加），并列出本批这对×书的全部 pair_clf 格等撤，
报书线和协调者。**撤是人看过清单再撤，不自动撤**；本命令只写停放名单（缺省干跑，``--apply`` 才写）和清单。回库照旧挡（released_by_pair_form）。

只认 human 级的点选（``event_level == human``）；AI 事件、种子不算。比的是产物包 seed_admit 里每格的 ``evidence.pair_clf_admit.{pair,char}``
与该格现行最新人裁字（``latest_human``，按 u 跟格号）。
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def pair_clf_cells(products_vol_dir: Path) -> dict[str, dict]:
    """产物包一册里靠分类器放行的格：{格键 "vol:页:列:格": {char, pair, clf}}。"""
    from .products_io import decide_pages
    from .review.reasons import _load_layer
    out: dict[str, dict] = {}
    for f in sorted(decide_pages(products_vol_dir)):
        seed = _load_layer(f, "seed_admit")
        for col in (seed or {}).get("columns", []):
            for ch in col.get("chars", []):
                ev = (ch.get("evidence") or {}).get("pair_clf_admit")
                if ev and (ch.get("channel") == "pair_clf" or ch.get("admit")):
                    pr = ev.get("pair")
                    out[str(ch["id"])] = {"char": ev.get("char") or ch.get("char"),
                                          "pair": "".join(pr) if isinstance(pr, (list, tuple)) else str(pr or ""), "clf": ev.get("clf")}
    return out


def _norm(key: str) -> tuple:
    p = str(key).split(":")
    return (int(p[0]) if p and p[0].isdigit() else p[0], *p[1:])


def find_mismatches(cells: dict, human: dict) -> list[dict]:
    """``human``：{格键: 最新人裁事件}（``latest_human`` 的结果）。→ 被用户点成别字的 pair_clf 格。"""
    from .feedback.levels import event_level
    hm = {_norm(k): e for k, e in human.items()}
    out = []
    for k, c in cells.items():
        e = hm.get(_norm(k))
        if e is None or event_level(e) != "human":
            continue
        shape = (e.payload or {}).get("shape")
        if shape and shape != c["char"]:
            out.append({"key": k, "pair": c["pair"], "pack_char": c["char"], "user_char": shape, "event": e.id, "clf": c["clf"]})
    return out


def merge_stop(cur: dict, book: str, mismatches: list[dict]) -> tuple[dict, list[str]]:
    """只增：把出错的字对×书并进名单。返回（新名单, 新增的「书:对」）。"""
    out = {k: list(v) for k, v in cur.items()}
    new = []
    for pr in sorted({m["pair"] for m in mismatches if m["pair"]}):
        if pr not in out.get(book, []):
            out.setdefault(book, []).append(pr)
            new.append(f"{book}:{pr}")
    return out, new


def write_central(merged: dict, *, sync=None) -> None:
    """写中心库 corpus-base:config/pair_clf_stopped.json（同补框排除名单）：写前读回、写后读回，只增。
    做法：临时工作区目录（.central.json 指 corpus-base）里放这份文件，``db sync --only`` 推上去。"""
    import tempfile
    from . import pair_clf_gate as G
    before = G.central_stopped(fresh=True)
    if before is None:
        raise SystemExit("✗ 中心库停放名单读不到或格式坏：不写（不能把『没读到』当『空名单』）；首次建名单加 --init")
    _write(merged, before, sync)


def _write(merged: dict, before: dict, sync=None) -> None:
    import tempfile
    from . import pair_clf_gate as G
    for k, v in before.items():
        if not set(v) <= set(merged.get(k, [])):
            raise SystemExit(f"✗ 新名单少了中心库里已有的停放（{k}）：只许增不许减，不写")
    from .datastore.workcopy import CENTRAL_MARKER, central_data_dir
    with tempfile.TemporaryDirectory() as td:
        ws = Path(td)
        (ws / CENTRAL_MARKER).write_text(json.dumps({"ws": G.STOP_WS, "branch": "main"}), encoding="utf-8")
        dd = central_data_dir(G.STOP_WS, "main")
        f = Path(dd) / G.STOP_PATH
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(merged, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        from .land import db_only
        rc = (sync or db_only)(ws, "sync", [G.STOP_PATH])
        if rc:
            raise SystemExit(f"✗ 推中心库失败（rc={rc}）")
    after = G.central_stopped(fresh=True)
    if after is None or any(not set(v) <= set(after.get(k, [])) for k, v in merged.items()):
        raise SystemExit("✗ 写后读回对不上：中心库名单没有包含刚写的内容，请查")


def run_watch(book: str, vols: list[str], workspace: str, *, apply: bool = False, out: str | None = None, init: bool = False,
              say=print) -> dict:
    """读回用户点选后调的入口（定时任务用）：一本书、给定各册。返回 {cells, bad, new, batch}。"""
    os.environ["GUJI_WORKSPACE"] = str(Path(workspace).resolve())
    from ._cv import EventLog, feedback_root
    from .cell_at import book_id
    from .feedback.web_votes import latest_human
    from . import pair_clf_gate as G
    ws = book_id(book)
    cells: dict = {}
    for v in vols:
        d = Path(workspace) / "products" / v
        if not d.is_dir():
            say(f"✗ 没有 products/{v}：先 guji products pack fetch {v} -w {workspace}")
            continue
        cells.update(pair_clf_cells(d))
    if not cells:
        say(f"{ws}：这几册没有分类器放行的格，不用比")
        return {"cells": 0, "bad": [], "new": [], "batch": []}
    human = latest_human(EventLog(feedback_root()).iter_all(), include_seed=False)
    bad = find_mismatches(cells, human)
    cur = G.central_stopped(fresh=True)
    if cur is None and not init:
        raise SystemExit("✗ 中心库停放名单读不到或格式坏：不写；首次建名单加 --init")
    merged, new = merge_stop(cur or {}, ws, bad)
    if apply and (new or (cur is None and init)):
        _write(merged, cur or {})
    pairs = {m["pair"] for m in bad}
    batch = [dict(key=k, **c) for k, c in sorted(cells.items()) if c["pair"] in pairs]
    say(f"{ws}：pair_clf 格 {len(cells)}；被用户点成别字 {len(bad)}；涉及字对 {sorted(pairs)}；新停放 {new or '无'}（{'已写中心库' if apply else '干跑'}）；待撤 {len(batch)} 格")
    for m in bad[:20]:
        say(f"  {m['key']} 包 {m['pack_char']} → 用户 {m['user_char']}（{m['pair']}，{m['event']}）")
    if out and batch:
        with open(out, "w", encoding="utf-8") as f:
            f.write("格键\t字对\t包里放行字\t权重指纹\t被用户点成\n")
            um = {m["key"]: m["user_char"] for m in bad}
            for b in batch:
                f.write(f"{b['key']}\t{b['pair']}\t{b['char']}\t{b['clf']}\t{um.get(b['key'], '')}\n")
        say("待撤清单：", out, "（人看过再撤，命令不自动撤；撤完报书线和协调者）")
    return {"cells": len(cells), "bad": bad, "new": new, "batch": batch}


def add_parser(sub) -> None:
    p = sub.add_parser("pair-clf-watch", help="异体分类器放行的格被用户点成别字时，把该字对×书写进停放名单并列本批待撤清单（缺省干跑；撤由人看清单撤）")
    p.add_argument("book_name", metavar="书", help="书（工作区 id 或书名）")
    p.add_argument("vols", nargs="+", help="册")
    p.add_argument("-w", "--workspace", required=True, help="工作区目录（products/<册>、feedback/events）")
    p.add_argument("-o", "--out", default=None, help="本批待撤清单 TSV（停放字对×书的全部 pair_clf 格）")
    p.add_argument("--apply", action="store_true", help="真写中心库停放名单（缺省干跑）")
    p.add_argument("--init", action="store_true", help="中心库还没有名单时首次建（写 {}）；平时读不到名单就拒写")


def _cmd(a) -> None:
    run_watch(a.book_name, a.vols, a.workspace, apply=a.apply, out=a.out, init=a.init)


COMMANDS = {"pair-clf-watch": (add_parser, _cmd)}
