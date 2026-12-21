# -*- coding: utf-8 -*-
"""网站判字卡「字外的框」（票里的 `fmt`）落进 book-text 标注层（``guji fmt-land``，用户 12-20）。

判字分「识字」和「识格式」两件独立的事：字由 ``land-web`` 落进 char，框由这里落进 ``NNN.annotation.json``（guji-format spec 11）。

    读票（web_inbox，同 land-web：按条目取最新一票、只收会员／本人票）→ 留带 `fmt` 且带 u 的
      → 按 u 在 book-text dev 找格（部分克隆，只检出涉及的册）
      → ``output.annotation_merge.apply_decisions``：人＞cv；选「无」撤 cv 误检；叠格圈框整组；text 按 char 现字重算
      → 过 book-text 的 F-OV-21 检查（scripts/annotation_check，有就跑）→ 写文件、改章条目 `annotation_file` → 提交推 dev

标注层不编内容版本（spec 11 §五），所以不升 text_version、不走 do_book；只提交这一两个文件。幂等：没变化的册不提交。
缺省干跑，``--apply`` 才推。
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
from collections import Counter
from pathlib import Path

from .land_web import (_d1, _git, _landable_voter, bt_dir, book_names, current_items, latest_votes, partial_clone, sparse_vols,
                       u_index, vol_stem, ws_of)
from .output import annotation_export as ae
from .output.annotation_merge import apply_decisions, decisions_from_votes
from .u_migrate import book_of_prefix
from .util import vcs
from .voter import voter_by


def fmt_votes(rows: list[dict]) -> list[dict]:
    """网站票 → 带 fmt 的会员／本人最新票（按条目取最新一票，同 land-web；fmt 在那张票上才算）。"""
    return [v for v in latest_votes(rows) if isinstance(v.get("fmt"), dict) and _landable_voter(v)]


def _bt_check(wt: Path):
    """book-text 的 F-OV-21 检查函数（scripts/annotation_check.annotation_problems）；取不到返回 None。"""
    p = wt / "scripts" / "annotation_check.py"
    if not p.exists():
        return None
    sys.path[:0] = [str(wt / "scripts"), str(wt / "scripts" / "book-text")]
    try:
        spec = importlib.util.spec_from_file_location("bt_annotation_check", p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m.annotation_problems
    except Exception:  # noqa: BLE001 —— 检查脚本依赖缺了就退回 schema 校验（ae.write 自带）
        return None


def commit_push(wt: Path, files: list[str], msg: str) -> bool:
    """只提交这几个文件、推 dev；被拒（别人先推了）就取最新 dev 变基后再推一次。返回推上没有。"""
    _git(wt, "add", "--", *files)
    _git(wt, "-c", "user.name=guji-manager", "-c", "user.email=guji-manager@users.noreply.github.com", "commit", "-q", "-m", msg)
    for _ in (1, 2):
        if vcs.git(wt, "push", "-q", "origin", "HEAD:dev", check=False, harden=False).returncode == 0:
            return True
        _git(wt, "fetch", "-q", "--depth", "50", "origin", "+refs/heads/dev:refs/remotes/origin/dev")
        _git(wt, "rebase", "-q", "refs/remotes/origin/dev")
    return False


def run(text_id: str, *, apply: bool = False, vols: set[str] | None = None, root: Path = Path.home() / "land-web",
        book_text_url: str | None = None, ws: str | None = None, rows: list[dict] | None = None) -> dict:
    from .feedback import web_inbox
    from .textid import require_text_id
    text_id = require_text_id(text_id, what="书 ID")
    t0 = time.time()
    db = _d1()
    ws = ws or ws_of(db, text_id)
    if rows is None:
        rows, _ = web_inbox.fetch("cellreview", book=text_id)
    votes = fmt_votes(rows)
    names = book_names(db, ws)
    cur = current_items(db, ws, {v["item"] for v in votes})
    for v in votes:
        it = cur.get(v.get("item"))
        if not isinstance(v.get("u"), int) and it and it.get("u") is not None:
            v["u"] = int(it["u"])
        v["by"] = voter_by(v)
        v["_vol"] = book_of_prefix(str(v.get("vol") or ""), names) if v.get("vol") else None
    by_vol: dict[str, list[dict]] = {}
    for v in votes:
        if v["_vol"] in names and (not vols or v["_vol"] in vols):
            by_vol.setdefault(v["_vol"], []).append(v)
    res: dict = {"book": text_id, "fmt_votes": len(votes), "vols": {}, "skipped": Counter()}
    if not by_vol:
        res["note"] = "没有带 fmt 的会员票" if not votes else "票的册对不上工作区"
        res["skipped"] = dict(res["skipped"])
        return res
    root.mkdir(parents=True, exist_ok=True)
    wt = partial_clone(root / "book-text", book_text_url or "https://github.com/open-guji/book-text")
    d = bt_dir(text_id)
    all_names = [Path(n).name[:-len(".char.json")] for n in _git(wt, "ls-tree", "--name-only", "HEAD", d + "/").split() if n.endswith(".char.json")]
    stems = {vol: vol_stem(all_names, vol) for vol in by_vol}
    sparse_vols(wt, text_id, [], [s for s in stems.values() if s])
    check = _bt_check(wt)
    idx_p = wt / d / "index.json"
    idx = json.loads(idx_p.read_text(encoding="utf-8")) if idx_p.exists() else None
    changed: list[str] = []
    for vol, vs in sorted(by_vol.items()):
        s = stems[vol]
        if not s or idx is None:
            res["skipped"]["book-text 没有这一册"] += len(vs)
            continue
        char = json.loads((wt / d / f"{s}.char.json").read_text(encoding="utf-8"))
        if not char.get("pages") or not u_index(char):
            res["skipped"]["册没有字格编号 u"] += len(vs)
            continue
        ann_p = wt / d / f"{s}.annotation.json"
        old = json.loads(ann_p.read_text(encoding="utf-8")) if ann_p.exists() else None
        new, rep = apply_decisions(old, char, decisions_from_votes(vs))
        if new == old:
            res["vols"][vol] = {**rep, "status": "无变化"}
            continue
        if new is not None and check:
            bad = check(char, new)
            if bad:
                res["vols"][vol] = {**rep, "status": "F-OV-21 不过，不写", "problems": [str(x) for x in bad[:5]]}
                continue
        res["vols"][vol] = {**rep, "status": "待写" if not apply else "已写"}
        if not apply:
            continue
        ae.write(ann_p, new)
        for c in idx.get("chapters", []):
            if str(c.get("file")) == s:
                if new is None:
                    c.pop("annotation_file", None)
                else:
                    c["annotation_file"] = ann_p.name
        changed += [str(ann_p.relative_to(wt))]
    if apply and changed:
        idx_p.write_text(json.dumps(idx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        res["pushed"] = commit_push(wt, [str(idx_p.relative_to(wt)), *changed],
                                    f"{text_id} 标注层：网站判字卡格式票落定（fmt-land）{len(changed)} 册")
        res["files"] = changed
    res["skipped"] = dict(res["skipped"])
    res["secs"] = round(time.time() - t0, 1)
    return res


def add_parser(sub) -> None:
    p = sub.add_parser("fmt-land", help="网站判字卡「字外的框」票 → book-text 标注层（人＞cv；缺省干跑）")
    p.add_argument("text_id", help="书 ID（如 988mhdsvsz）")
    p.add_argument("--apply", action="store_true", help="真写：提交并推 book-text dev")
    p.add_argument("--vols", nargs="+", default=None, help="只落这些册（工作区册名）")
    p.add_argument("--ws", default=None, help="中心库工作区（缺省＝书 ID）")
    p.add_argument("--root", default=str(Path.home() / "land-web"), help="book-text 部分克隆放哪（与 land-web 共用）")


def cmd_fmt_land(a) -> int:
    res = run(a.text_id, apply=a.apply, vols=set(a.vols) if a.vols else None, root=Path(a.root), ws=a.ws)
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    bad = [v for v in res.get("vols", {}).values() if str(v.get("status", "")).startswith("F-OV")]
    return 1 if bad or (a.apply and res.get("files") and not res.get("pushed")) else 0


COMMANDS = {"fmt-land": (add_parser, cmd_fmt_land)}
