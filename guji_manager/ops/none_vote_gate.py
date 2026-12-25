"""收点选页后的「都不是／看不清」漏挂闸（GM4 12-25；检查器是 GM2 的 none_vote_check，这里只管接线）。

三处收票入口收完后各调一次：pick2 votes、refvotes、decision from-artifact（整簇／聚类判页，用 ``--none-tsv``）。
- 漏挂＞0：stderr 大字报警，返回码 3（调用方照这个码退出，写库在报警之前已完成，不回滚）。
- 读不到书文／没有该 u／没给 ws／查库失败：一律当失败，返回码 4，**不静默通过**。
- 只读，不改书文、不开卡；开卡由人看了清单后用 ``python -m guji_manager.ops.none_vote_check --open --apply``。
- 每次把查过的点选存一份规范 tsv 到 ``$GUJI_NONE_VOTE_DIR``（缺省 ``~/.guji/none_vote/``），每日检查 ``scripts/none_vote_daily.py`` 重跑。
书文检出根：参数 > GUJI_BOOK_TEXT_ROOT > GUJI_BOOK_TEXT（收单 workflow 设的）。点选表要带 ts（UTC，如 2026-12-25T20:00:00Z），否则会把任何人裁都当「后来有人裁」而少报。"""
from __future__ import annotations

import csv
import json
import os
import sys
import tempfile
import time
from pathlib import Path

SAVE_COLS = ("ws", "册", "页:列:格", "u", "点选", "被否字", "ts")


def _root(book_text: str | None) -> str | None:
    return book_text or os.environ.get("GUJI_BOOK_TEXT_ROOT") or os.environ.get("GUJI_BOOK_TEXT")


def save_dir() -> Path:
    return Path(os.environ.get("GUJI_NONE_VOTE_DIR") or Path.home() / ".guji" / "none_vote")


def _save(votes: list[dict], label: str) -> Path | None:
    if not votes:
        return None
    try:
        d = save_dir()
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"{time.strftime('%Y%m%dT%H%M%S')}-{label}.tsv"
        with open(f, "w", encoding="utf-8", newline="") as o:
            w = csv.writer(o, delimiter="\t")
            w.writerow(SAVE_COLS)
            for v in votes:
                w.writerow([v.get("ws") or "", v["vol"], v["cell"], v["u"], v["choice"], v.get("rejected") or "", v.get("ts") or ""])
        return f
    except OSError as e:
        print(f"（没存点选表，每日检查看不到这批：{e}）", file=sys.stderr)
        return None


def gate_votes(votes: list[dict], *, ws: str | None = None, book_text: str | None = None, label: str = "gate", save: bool = True) -> int:
    """votes＝none_vote_check 的点选字典列表（ws/vol/cell/u/choice/rejected/ts）。返回 0／3／4。"""
    from . import none_vote_check as N
    if not votes:
        return 0
    root = _root(book_text)
    if not root or not Path(root).is_dir():
        print(f"⚠⚠ 漏挂检查没做：读不到 book-text 检出（{root!r}；设 GUJI_BOOK_TEXT_ROOT 或 GUJI_BOOK_TEXT）——这批「都不是／看不清」没人核，按失败处理", file=sys.stderr)
        return 4
    by_ws: dict[str, list] = {}
    for v in votes:
        w = v.get("ws") or ws
        if not w:
            print("⚠⚠ 漏挂检查没做：点选没有 ws（给 --ws）——按失败处理", file=sys.stderr)
            return 4
        v["ws"] = w
        by_ws.setdefault(w, []).append(v)
    rows = []
    try:
        for w, vs in by_ws.items():
            rows += N.check(w, vs, root)
    except Exception as e:                      # 查库／读书文失败不能静默放过
        print(f"⚠⚠ 漏挂检查失败：{type(e).__name__}: {e}——按失败处理", file=sys.stderr)
        return 4
    if save:
        _save(votes, label)
    leaks = [r for r in rows if r[7].startswith("漏挂")]
    unread = [r for r in rows if r[7].startswith("读不到书文")]
    cnt: dict = {}
    for r in rows:
        cnt[r[7]] = cnt.get(r[7], 0) + 1
    print("点选「都不是／看不清」漏挂检查：" + "、".join(f"{k} {n}" for k, n in sorted(cnt.items())) + f"（共 {len(rows)} 格）", file=sys.stderr)
    rc = 0
    if leaks:
        rc = 3
        print(f"⚠⚠⚠ 报警：{len(leaks)} 格点了「都不是／看不清」，书文还是被否的字、又没挂待审也没后续人裁：", file=sys.stderr)
        for r in leaks[:40]:
            print(f"   {r[0]} 册{r[1]} {r[2]} u{r[3]} {r[4]} 被否「{r[5]}」书文「{r[6]}」→{r[7]}", file=sys.stderr)
        print("   处理：看清单后 python -m guji_manager.ops.none_vote_check --open --apply（只开卡，书文不动）", file=sys.stderr)
    if unread:
        rc = 4 if not rc else rc
        print(f"⚠⚠ {len(unread)} 格读不到书文／没有该 u，没法核（按失败处理，不当没事）：" + "；".join(f"册{r[1]} {r[2]} u{r[3]}" for r in unread[:20]), file=sys.stderr)
    return rc


def gate_events(events: list[dict], *, ws: str | None = None, book_text: str | None = None, label: str = "events") -> int:
    """pick2／refvotes 的 build_events 输出（内存里的事件）。"""
    from . import none_vote_check as N
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
        f.write("\n".join(json.dumps(e, ensure_ascii=False) for e in events))
        p = f.name
    try:
        votes = N.votes_from_events(p)
    finally:
        os.unlink(p)
    return gate_votes(votes, ws=ws, book_text=book_text, label=label)


def gate_tsv(path: str, *, ws: str | None = None, book_text: str | None = None, label: str = "tsv") -> int:
    from . import none_vote_check as N
    return gate_votes(N.votes_from_tsv(path), ws=ws, book_text=book_text, label=label)
