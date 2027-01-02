# -*- coding: utf-8 -*-
"""日报：人裁写了但被 cv 换图源闸（RevGate）丢掉、同 u 又没有别的行顶着的格数（GM2 12-24）。只读。

用法：python -m guji_manager.ops.gate_gap [<工作区ID>…]   不给就查所有设了 source_rev 的书（现为康熙、史記、殿本）。退出码：cv 口径的「带字悬空」或「顶替字不同冲突」不为 0 才是 1（dropped／dangling 含页级事件，不是丢裁定数）。
口径：对每册设了 source_rev 的册，读 level=human／reader 的 confirm 行，用 cv 的 row_to_event_dict 还原，再过 RevGate；
被丢的按事件 id（去 ``~`` 后缀）和 u 看有没有别的行放行（衍生行 ~q~r／~u／~ra 算顶替）。悬空＝一条都没放行。"""
from __future__ import annotations

import collections
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def _book_page(target: dict) -> tuple:
    """同 cv core.event_files._book_page（私有名，不走门面；口径一致）。"""
    book, page = target.get("book"), target.get("page")
    if book and page is not None:
        return book, page
    parts = str(target.get("key") or "").removeprefix("v2:").split(":")
    if len(parts) >= 2 and parts[1].isdigit():
        return book or parts[0], int(parts[1])
    return book, page


def _shape(e: dict):
    p = e.get("payload") or {}
    return (p.get("v"), p.get("shape"))


def _git_repo(ws: str, work: Path) -> Path | None:
    """书仓为真源（git 模式）的书：books/、feedback/events、feedback/uid 在书仓里，中心库的行已清（events 表读会报 GitModeError）。
    把这三处稀疏克隆（只读）到 work/gitrepo/<ws>，返回书仓根；不是 git 书返回 None。要书仓读令牌；克隆不了抛 GitModeError，不当空。"""
    try:
        from ..datastore import archived, gitmode
        if ws not in archived.git_books():
            return None
    except Exception:  # noqa: BLE001 —— 读不到登记就按老路走
        return None
    root = work / "gitrepo" / ws
    if not (root / ".git").exists():
        gitmode.lender_copy(ws, root, paths=("books", "feedback/events", "feedback/uid"))
    return root


def _repo_events(root: Path):
    """书仓 feedback/events/*.jsonl 里 level=human 的事件（同 D1 events 表 raw）。"""
    for f in sorted((root / "feedback" / "events").glob("*.jsonl")):
        for ln in f.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            try:
                e = json.loads(ln)
            except ValueError:
                continue
            if (e.get("payload") or {}).get("level") == "human":
                yield e


def _events_rows(db, ws: str):
    """中心库 events 表里 level=human 的事件（cutline、collate_verdict、verdict 等页级／非单字裁定，cv 的 dropped_rulings 也算它们）。"""
    from ..land_web import q
    rev = 0
    while True:
        rows = q(db, "SELECT rev, raw FROM events WHERE ws = ? AND level = 'human' AND rev > ? ORDER BY rev LIMIT 2000", [ws, rev])
        if not rows:
            return
        for r in rows:
            yield json.loads(r["raw"])
        rev = rows[-1]["rev"]


def _ledger_dir(ws: str, work: Path) -> Path | None:
    """身份账（``feedback/uid/``）只读拉到临时目录。读口缺省开着「无 source_rev＋u 唯一同格」档（cv ``revgate_allow_u_enabled``），
    这里不给账目录就走不到那一档，会把读口其实采信的网站票、拆归一行算成丢失（12-29 殿本多报悬空 75、冲突 28）。拉不到返回 None。"""
    wsdir = work / f"ws_{ws}"
    wsdir.mkdir(parents=True, exist_ok=True)
    (wsdir / ".central.json").write_text(json.dumps({"ws": ws, "branch": "main"}), encoding="utf-8")
    (wsdir / "workspace.yaml").write_text(f"id: {ws}\n", encoding="utf-8")
    env = dict(os.environ, GUJI_DATA_HOME=str(work / "data"))
    try:
        subprocess.run([sys.executable, "-m", "open_guji_cv.cli_v2", "db", "pull", "-w", str(wsdir), "--only", "feedback/uid/",
                        "--no-rebuild", "--no-glyph"], capture_output=True, text=True, env=env, timeout=600, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    fb = work / "data" / "main" / ws / "feedback"
    return fb if (fb / "uid").is_dir() else None


def scan_ws(ws: str, with_events: bool = True) -> dict:
    """三分（CV2 12-24）：悬空（被丢、同 u 没有别的过闸行）／顶替字不同（同 u 有过闸行但字或种类不同，仍会丢人裁）／顶替同字。
    覆盖 text_decision 全部种类（confirm、seg_defect、not_a_char、damaged…）和 events 表的 human 事件（cutline 等）；
    口径与 cv core/dropped_rulings 对齐：u 取 payload.u 或锚 u，没有 u 的页级事件被丢就算悬空。"""
    from .._cv import decision_row_to_event as row_to_event_dict, RevGate
    from ..ai_hold import blocked_human
    from ..decisions_client import DecisionsClient
    from ..land_web import _d1, q
    db, c = _d1(), DecisionsClient(branch="main")
    d, bks = Path(tempfile.mkdtemp()), []
    repo = _git_repo(ws, Path(tempfile.mkdtemp()))
    if repo is not None:
        book_rows = [{"book": f.stem, "raw": f.read_text(encoding="utf-8")} for f in sorted((repo / "books").glob("*.yaml"))]
    else:
        book_rows = q(db, "SELECT book, raw FROM books WHERE ws = ?", [ws])
    for r in book_rows:
        if re.search(r"^source_rev:", r.get("raw") or "", re.M):
            (d / f"{r['book']}.yaml").write_text(r["raw"], encoding="utf-8")
            bks.append(str(r["book"]))
    if not bks:
        return {"ws": ws, "gated_books": 0, "dangling": 0}
    from .._cv import revgate_allow_u_enabled
    if repo is not None:
        fb = (repo / "feedback") if (repo / "feedback" / "uid").is_dir() and revgate_allow_u_enabled() else None
    else:
        fb = _ledger_dir(ws, Path(tempfile.mkdtemp())) if revgate_allow_u_enabled() else None
    g = RevGate(d, feedback_dir=fb, allow_u=True) if fb else RevGate(d)
    live_ids: set = set()
    live_u: dict = collections.defaultdict(lambda: collections.defaultdict(set))   # 册 → u → {(v, shape)}
    dropped: dict = {}                                                              # base id → (册, 批, 格键, 种类, 字, u, 来源)
    live_ts: dict = {}                                                              # (册, u, 种类, 字) → 过闸行最晚时间
    def feed(e: dict, src: str, book_hint: str | None = None, tier: str = ""):
        p = e.get("payload") or {}
        if p.get("level") != "human":
            return
        t = e.get("target") or {}
        b = (_book_page(t)[0] or "") or (book_hint or "")
        b = str(b)
        if b not in bks:
            return
        u = p.get("u") if isinstance(p.get("u"), int) else (t.get("anchor") or {}).get("u")
        u = u if isinstance(u, int) and not isinstance(u, bool) else None
        base = str(e.get("id")).split("~", 1)[0]
        if g.admits_dict(e):
            live_ids.add(base)
            if u is not None:
                live_u[b][u].add(_shape(e))
                k = (b, u) + _shape(e)
                live_ts[k] = max(live_ts.get(k, ""), str(e.get("ts") or ""))
        else:
            dropped[base] = (b, e.get("batch"), t.get("key"), p.get("v"), p.get("shape"), u, src, str(e.get("ts") or ""), tier, p.get("level"))
    # 12-25 读量（GM4 报：12-24 殿本逐册逐页拉 3,237 万行）：先 level 后 book——cache=True 时该 ws 的这个 level 只整本拉一遍（按 seq 索引），
    # 本机按册筛；反过来（先 book 后 level）缓存每次换 level 都会重拉。
    for lv in ("human", "reader"):
        for b in bks:
            since = 0
            while True:
                rows, nxt, more = c.rows_page(ws, since_seq=since, level=lv, book=b, limit=1000, cache=True)
                for x in rows:
                    try:
                        from ..decision_ai_gap import human_tier
                        feed(row_to_event_dict(x), "text_decision", b, human_tier(x) if x.get("level") == "human" else "读者票")
                    except Exception:  # noqa: BLE001
                        continue
                if not more:
                    break
                since = nxt
    if with_events:
        for e in (_repo_events(repo) if repo is not None else _events_rows(db, ws)):
            feed(e, "events")
    dang, diff, same, held = [], [], 0, []
    for base, v in dropped.items():
        b, batch, key, kind, shape, u, src = v[:7]
        if u is not None and blocked_human(ws, b, int(u)):
            held.append(v)
            continue
        if base in live_ids:
            same += 1
        elif u is not None and live_u[b].get(u):
            if (kind, shape) in live_u[b][u]:
                same += 1
            else:
                lv = sorted(live_u[b][u])
                diff.append(v + ([f"{k[0]}:{k[1]}@{live_ts.get((b, u) + k, '')}" for k in lv],))
        else:
            dang.append(v)
    per = collections.defaultdict(lambda: [0, 0, 0, 0])
    for v in dropped.values():
        per[v[0]][0] += 1
    for v in dang:
        per[v[0]][1] += 1
    for v in diff:
        per[v[0]][2] += 1
    for v in held:
        per[v[0]][3] += 1
    # cv 口径（CV0/CV4 12-24）：只算「有字 confirm＋格级无字类」，按格去重；被丢票严格早于顶替行＝用户后来改了主意，不算；
    # 切线、seg_defect、skip、collate 等页级／切分意见只提示。总数 dropped／dangling 含所有种类，**不是丢裁定数**，别对外引用。
    counted_kinds = {"confirm", "figure", "unrec", "not_a_char", "damaged"}
    cell = lambda v: (v[0], v[5] if v[5] is not None else v[2])
    real_dang = {cell(v) for v in dang if v[3] in counted_kinds and v[4] is not None or v[3] in counted_kinds - {"confirm"}}
    def _later(v):                                            # 被丢票不早于所有过闸顶替行（同时、更晚、没时间）才算冲突
        lts = [x.split("@", 1)[1] for x in v[10]]
        return not (v[7] and lts and all(v[7] < t for t in lts if t))
    conflict = [v for v in diff if v[3] in counted_kinds and _later(v)]
    changed_mind = [v for v in diff if v[3] in counted_kinds and not _later(v)]
    return {"ws": ws, "gated_books": len(bks), "认u档": bool(fb),
            "cv口径_带字及格级无字悬空_格数": len(real_dang),
            "cv口径_顶替字不同_冲突（被丢票不早于顶替行）": len(conflict),
            "cv口径_顶替字不同_用户后改主意（不算）": len(changed_mind),
            "dropped": len(dropped), "dangling": len(dang), "covered_diff": len(diff),
            "covered_same": same, "held": len(held),
            "按册[被丢,悬空,顶替字不同,有意挡住]": {b: x for b, x in sorted(per.items())},
            "悬空_按种类": dict(collections.Counter(v[3] for v in dang).most_common(10)),
            "悬空_按批": dict(collections.Counter(v[1] for v in dang).most_common(15)),
            "_diff_rows": [list(map(str, v)) for v in diff], "_dang_rows": [list(map(str, v)) for v in dang]}


def _need_actor() -> str | None:
    """没带线名（GUJI_ACTOR）就拒跑：12-24 殿本 gate_gap 不带线名反复跑 1,929 次／3,237 万行，来源拆不出（GM4 读量报告）。
    通过时把来源头设成「<线名>/gate_gap」（Worker 按它分组用量）。返回线名；没有返回 None。"""
    actor = re.sub(r"[^A-Za-z0-9_.:-]", "", (os.environ.get("GUJI_ACTOR") or "").strip())[:30]
    if not actor:
        return None
    os.environ["GUJI_SRC"] = f"{actor}/gate_gap"
    return actor


def main(argv=None) -> int:
    if _need_actor() is None:
        print("✗ 没设 GUJI_ACTOR（线名）：gate_gap 拒跑，读库来源要能认出是谁（来源头写「<线名>/gate_gap」）。"
              "用法：GUJI_ACTOR=<线名> python -m guji_manager.ops.gate_gap [<工作区ID>…]；整本会话里别反复跑，要逐册看就加工作区ID、一趟出全部。", file=sys.stderr)
        return 2
    from ..land_web import _d1, q
    wss = list(argv if argv is not None else sys.argv[1:])
    if not wss:
        wss = [r["ws"] for r in q(_d1(), "SELECT DISTINCT ws FROM books WHERE raw LIKE '%source_rev:%'")]
        try:        # 书仓为真源的书中心库里没有 books 行：逐本看书仓里有没有设 source_rev（01-02 史記因此没进每日 gate_gap）
            from ..datastore import archived as _ar
            for w in sorted(_ar.keep_live(sorted(_ar.git_books()))):
                if w in wss or not re.fullmatch(r"[0-9a-z]{10}", w):
                    continue
                _r = _git_repo(w, Path(tempfile.mkdtemp()))
                if _r and any(re.search(r"^source_rev:", f.read_text(encoding="utf-8"), re.M) for f in (_r / "books").glob("*.yaml")):
                    wss.append(w)
        except Exception as e:  # noqa: BLE001 —— 补不出来不挡原有的几本，但要说
            print(f"[gate_gap] 书仓书清单没补成：{type(e).__name__}: {str(e)[:150]}", file=sys.stderr)
    out = [scan_ws(w) for w in wss]
    if os.environ.get("GATE_GAP_ROWS"):
        json.dump(out, open(os.environ["GATE_GAP_ROWS"], "w", encoding="utf-8"), ensure_ascii=False)
    for o in out:
        o_ = {k: v for k, v in o.items() if not k.startswith("_")}
        print(json.dumps(o_, ensure_ascii=False, indent=1))
    return 1 if any(o.get("cv口径_带字及格级无字悬空_格数") or o.get("cv口径_顶替字不同_冲突（被丢票不早于顶替行）") for o in out) else 0


if __name__ == "__main__":
    sys.exit(main())
