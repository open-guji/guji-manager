"""pair_clf 自动停放（CV0 12-24 22:41Z 定，GM4 做）：读回用户点选时比一下——异体分类器（channel=pair_clf）放行的格，被**用户本人**点成了另一个字，
就把该「字对×书」写进停放名单（``config/pair_clf_stopped.json`` 或 ``GUJI_PAIR_CLF_STOPPED`` 指的文件），并列出本批这对×书的全部 pair_clf 格等撤，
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


def stop_pairs(book: str, mismatches: list[dict], path: Path, apply: bool) -> list[str]:
    """把出错的字对×书并进停放名单（只增不减）。返回新增的「书:对」。"""
    cur = {}
    try:
        cur = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    new = []
    for pr in sorted({m["pair"] for m in mismatches if m["pair"]}):
        if pr not in (cur.get(book) or []):
            cur.setdefault(book, []).append(pr)
            new.append(f"{book}:{pr}")
    if apply and new:
        path.write_text(json.dumps(cur, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return new


def add_parser(sub) -> None:
    p = sub.add_parser("pair-clf-watch", help="异体分类器放行的格被用户点成别字时，把该字对×书写进停放名单并列本批待撤清单（缺省干跑；撤由人看清单撤）")
    p.add_argument("book_name", metavar="书", help="书（工作区 id 或书名）")
    p.add_argument("vols", nargs="+", help="册")
    p.add_argument("-w", "--workspace", required=True, help="工作区目录（products/<册>、feedback/events）")
    p.add_argument("-o", "--out", default=None, help="本批待撤清单 TSV（停放字对×书的全部 pair_clf 格）")
    p.add_argument("--apply", action="store_true", help="真写停放名单（缺省干跑）")


def _cmd(a) -> None:
    os.environ["GUJI_WORKSPACE"] = str(Path(a.workspace).resolve())
    from ._cv import EventLog, feedback_root
    from .cell_at import book_id
    from .feedback.web_votes import latest_human
    from .pair_clf_gate import _STOPPED_CFG
    ws = book_id(a.book_name)
    human = latest_human(EventLog(feedback_root()).iter_all(), include_seed=False)
    cells: dict = {}
    for v in a.vols:
        d = Path(a.workspace) / "products" / v
        if not d.is_dir():
            print(f"✗ 没有 products/{v}：先 guji products pack fetch {v} -w {a.workspace}")
            continue
        cells.update(pair_clf_cells(d))
    bad = find_mismatches(cells, human)
    path = Path(os.environ.get("GUJI_PAIR_CLF_STOPPED") or _STOPPED_CFG)
    new = stop_pairs(ws, bad, path, a.apply)
    pairs = {m["pair"] for m in bad}
    batch = [dict(key=k, **c) for k, c in sorted(cells.items()) if c["pair"] in pairs]
    print(f"pair_clf 格 {len(cells)}；被用户点成别字 {len(bad)}；涉及字对 {sorted(pairs)}；新停放 {new or '无'}（{'已写' if a.apply else '干跑'} {path}）；本批待撤 {len(batch)} 格")
    for m in bad[:20]:
        print(f"  {m['key']} 包 {m['pack_char']} → 用户 {m['user_char']}（{m['pair']}，{m['event']}）")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write("格键\t字对\t包里放行字\t权重指纹\t被用户点成\n")
            um = {m["key"]: m["user_char"] for m in bad}
            for b in batch:
                f.write(f"{b['key']}\t{b['pair']}\t{b['char']}\t{b['clf']}\t{um.get(b['key'], '')}\n")
        print("待撤清单：", a.out, "（人看过再撤，命令不自动撤；撤完报书线和协调者）")


COMMANDS = {"pair-clf-watch": (add_parser, _cmd)}
