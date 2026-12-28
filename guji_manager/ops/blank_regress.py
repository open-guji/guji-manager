"""退回／撤换包检查（GM3 12-28，总管令）：两个 book-text 提交之间，哪些格「有字→□」，其中哪些没有开着的待审卡（读者看到空字没处点）。

``python3 -m guji_manager.ops.blank_regress --ws <工作区号> --old <提交> --new <提交> [--repo <book-text 目录>] [--tsv 输出]``
有「有字→□ 且没开着的卡、也没有认不出类人裁」的格就返回 1，并把能直接交书线开卡的清单写进 --tsv；没有返回 0；读不到库返回 2（不当 0）。
判卡用 card_state.open_cards、判「认不出」用 card_state.pull_decisions（原在 land_web／decision_ai_gap，已下沉免入 import 环）（同 gm3_metrics_nightly.blank_no_card_rows 的口径）。
规矩：今后任何批量退回／撤换包，退回前后各跑一次；退完当场补开卡，再放行。
次序（总管令 12-28）：**先开卡、后推**。检查在提交后、推之前；被拦时本地提交已退回、清单在 blank_no_card.tsv；
书线按清单把卡开好（待审库里有开着的卡）后原命令重跑即直接通过，不需要 --waive。
已接入（提交后自动调）：swap/booktext.do_book（换包／collect 收单／land-web／land_text 全走它）、ops/char_replace、ops/table_land、fmt_land.commit_push、swap/page_batch verify。
没接：ops/revert_blank_cells（只删 □ 格不产生有字→□，也不提交）；ai-team 里的一次性退回脚本（不在 manager 内，须在其提交后手跑本命令）。
"""
from __future__ import annotations

import argparse
import glob
import json
import subprocess
import sys
from pathlib import Path

BLANK = frozenset("□〓▣")        # 这里只认三种方块占位（旧口径不变，私用区造字不是占位）；占位全集见 real_char


def _cells(doc: dict) -> dict[int, dict]:
    out = {}
    for pg in doc.get("pages", []):
        for col in pg.get("columns", []):
            for c in col.get("cells", []):
                if c.get("u") is not None:
                    out[int(c["u"])] = {"c": c.get("c"), "a": c.get("a"), "page": pg.get("page")}
    return out


def regressed(old_doc: dict, new_doc: dict) -> list[dict]:
    """纯函数：旧提交里有字、新提交里是 □（同 u）的格。"""
    o, n = _cells(old_doc), _cells(new_doc)
    out = []
    for u, c in n.items():
        if c["c"] in BLANK and u in o and o[u]["c"] and o[u]["c"] not in BLANK:
            out.append({"u": u, "a": c["a"], "page": c["page"], "old": o[u]["c"]})
    return sorted(out, key=lambda r: r["u"])


def _show(repo: str, rev: str, path: str):
    r = subprocess.run(["git", "-C", repo, "show", f"{rev}:{path}"], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def _changed_char_files(repo: str, old: str, new: str, ws: str) -> list[str]:
    r = subprocess.run(["git", "-C", repo, "diff", "--name-only", old, new, "--", "Book"], capture_output=True, text=True)
    return [p for p in r.stdout.split("\n") if f"/{ws}/" in p and p.endswith(".char.json")]


def find(ws: str, old: str, new: str, repo: str) -> dict[str, list[dict]]:
    """{册文件名: 有字→□ 的格}。"""
    out: dict[str, list[dict]] = {}
    for p in _changed_char_files(repo, old, new, ws):
        a, b = _show(repo, old, p), _show(repo, new, p)
        if a and b:
            rs = regressed(a, b)
            if rs:
                out[Path(p).name.split(".")[0]] = rs
    return out


def no_card(ws: str, found: dict[str, list[dict]], *, cards_fn=None, nochar_fn=None) -> list[dict]:
    """给 found 里每个格判：有开着的卡／认不出类人裁→不算；其余＝无卡。cards_fn、nochar_fn 可注入（测试）。"""
    if cards_fn is None or nochar_fn is None:
        from guji_manager import card_state as CS, reader_vote as RV
        from guji_manager.decisions_client import DecisionsClient
        db = CS._d1()
        wsid = CS.ws_of(db, ws)
        if cards_fn is None:
            cards_fn = lambda us: set(CS.open_cards(db, wsid, us))        # noqa: E731  {(册, u)}
        if nochar_fn is None:
            def nochar_fn(names):
                dc = DecisionsClient()
                got = set()
                for r in CS.pull_decisions(dc, wsid, "human", CS.NOCHAR_KINDS) + CS.pull_decisions(dc, wsid, "reader", CS.NOCHAR_KINDS):
                    if RV.human_like(r) and r.get("u") is not None:
                        v = CS.vol_of(r.get("book"), names)
                        if v is not None:
                            got.add((str(v), int(r["u"])))
                return got
    cards = cards_fn([r["u"] for rs in found.values() for r in rs])
    nochar = nochar_fn(list(found))
    from guji_manager.card_state import _vnorm
    rows = []
    for vol, rs in found.items():
        for r in rs:
            k = (_vnorm(vol), r["u"])
            if k in cards:
                continue
            if any(_vnorm(b) == k[0] and u == k[1] for b, u in nochar):
                continue
            rows.append({"册": vol, **r})
    return rows


def preview(ws: str, vol: str, old_doc: dict, new_doc: dict, *, no_card_fn=None) -> list[dict]:
    """换包被前面各闸拦下时的「预告」：按这次算出的新文本（还没推）看，有字→□ 且没开着卡的格（真推前 ``guard_commit`` 会拦的那一道）。
    读不到库、出错 → 返回 []（只是预告，不当通过也不拦）。"""
    try:
        found = {vol: regressed(old_doc, new_doc)}
        if not found[vol]:
            return []
        return (no_card_fn or no_card)(ws, found)
    except Exception:  # noqa: BLE001
        return []


def write_tsv(path, ws: str, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write("ws\t册\tu\t格\t页\t旧字\n")
        for r in rows:
            f.write(f"{ws}\t{r['册']}\t{r['u']}\t{r['a']}\t{r['page']}\t{r['old']}\n")


def gate(repo, ws: str, old: str, new: str, tsv=None) -> tuple[str | None, list[dict]]:
    """退回／换包写完 book-text 提交后、推之前调：(拦截原因或 None, 无卡清单)。

    有「有字→□ 且没开着的卡」的格就拦，读不到库也拦（不当通过）。一次性放行：``--waive blank_regress_waive=<理由> --ticket <号>``。
    """
    from .. import waive as _waive
    found = find(ws, old, new, str(repo))
    if not found:
        return None, []
    try:
        rows = no_card(ws, found)
    except Exception as e:  # noqa: BLE001
        why = f"有字→□ 共 {sum(len(v) for v in found.values())} 格，读不到待审卡（{type(e).__name__}: {str(e)[:100]}），不能判，不当通过"
        return (None if _waive.reason("blank_regress_waive") else why), []
    if not rows:
        return None, []
    if tsv:
        try:
            write_tsv(tsv, ws, rows)
        except OSError:
            pass
    if _waive.reason("blank_regress_waive"):
        return None, rows
    return (f"{len(rows)} 格从有字变成 □、又没有开着的待审卡（读者看到空字没处点），涉及 {len({r['册'] for r in rows})} 册；"
            f"例：" + "；".join(f"{r['册']}册 u{r['u']} {r['a']}（旧「{r['old']}」）" for r in rows[:4])
            + "。开卡清单见 blank_no_card.tsv；先补开卡再退／换，确要放行设 --waive blank_regress_waive=<理由> --ticket <号>"), rows


def _ws_changed(repo, old: str, new: str) -> list[str]:
    r = subprocess.run(["git", "-C", str(repo), "diff", "--name-only", old, new, "--", "Book"], capture_output=True, text=True)
    out = []
    for p in r.stdout.split("\n"):
        parts = p.split("/")
        if len(parts) > 5 and p.endswith(".char.json") and parts[4] not in out:
            out.append(parts[4])
    return out


def guard_commit(repo, base: str, tsv_dir=None) -> str | None:
    """脚本自己 git commit 之后、推之前调（公共入口）：base→HEAD 里有「有字→□ 且没开着的卡」就把本地提交退回 base，返回原因；通过返回 None。
    不依赖调用方记得跑；do_book、char_replace、table_land、fmt_land 都走它。书线先开完卡再重跑即直接通过，不用放行。"""
    for ws in _ws_changed(repo, base, "HEAD"):
        why, _ = gate(repo, ws, base, "HEAD", (Path(tsv_dir) / "blank_no_card.tsv") if tsv_dir else None)
        if why:
            subprocess.run(["git", "-C", str(repo), "reset", "-q", "--hard", base], capture_output=True, text=True)
            return f"{ws}：{why}"
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ws", required=True)
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--repo", default="/home/user/book-text")
    ap.add_argument("--tsv")
    a = ap.parse_args(argv)
    found = find(a.ws, a.old, a.new, a.repo)
    n_all = sum(len(v) for v in found.values())
    try:
        rows = no_card(a.ws, found) if found else []
    except Exception as e:  # noqa: BLE001 —— 读不到库不当 0
        print(f"✗ 读不到待审卡（{type(e).__name__}: {str(e)[:100]}），不能判；不当通过", file=sys.stderr)
        return 2
    print(f"有字→□ 共 {n_all} 格（{len(found)} 册）；其中没有开着的卡 {len(rows)} 格")
    if a.tsv:
        write_tsv(a.tsv, a.ws, rows)
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
