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
from .output.annotation_merge import (apply_decisions, apply_glyph_marks, decisions_from_votes, flat_cells, glyph_marks_from_votes,
                                      preserve_human)
from .u_migrate import book_of_prefix
from .util import vcs
from .voter import voter_by


def fmt_votes(rows: list[dict]) -> list[dict]:
    """网站票 → 带 fmt 的会员／本人最新票（按条目取最新一票，同 land-web；fmt 在那张票上才算）。"""
    return [v for v in latest_votes(rows) if isinstance(v.get("fmt"), dict) and _landable_voter(v)]


def glyph_votes(rows: list[dict]) -> list[dict]:
    """网站票 → 字形标记要看的票：本条目里有任一会员／本人的定字票勾了「异体字形」（approx）或「磨损、污渍」（no_glyph_lib），
    就把这个条目所有会员／本人票都交出去（谁最新、与最新同字的票有没有勾，由 `glyph_marks_from_votes` 判）。"""
    by_item: dict[str, list[dict]] = {}
    for r in rows:
        v = r.get("value") or {}
        if v.get("item") and _landable_voter(v):
            by_item.setdefault(v["item"], []).append(v)
    return [v for vs in by_item.values() if any(x.get("approx") is True or x.get("no_glyph_lib") is True for x in vs) for v in vs]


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
    try:
        _base = _git(wt, "rev-parse", "HEAD").strip()
    except RuntimeError:                      # 还没有提交的新仓：没有「旧」可比
        _base = ""
    _git(wt, "-c", "user.name=guji-manager", "-c", "user.email=guji-manager@users.noreply.github.com", "commit", "-q", "-m", msg)
    from .ops import blank_regress as _BR
    _why = _BR.guard_commit(wt, _base) if _base else None
    if _why:
        print(f"  ✗ 没推：{_why}", file=sys.stderr)
        return False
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
    gvotes = glyph_votes(rows)
    names = book_names(db, ws)
    cur = current_items(db, ws, {v["item"] for v in votes} | {v["item"] for v in gvotes})
    for v in votes + gvotes:
        it = cur.get(v.get("item"))
        if not isinstance(v.get("u"), int) and it and it.get("u") is not None:
            v["u"] = int(it["u"])
        v["by"] = voter_by(v)
        v["_vol"] = book_of_prefix(str(v.get("vol") or ""), names) if v.get("vol") else None
    by_vol: dict[str, list[dict]] = {}
    gby_vol: dict[str, list[dict]] = {}
    for src, dst in ((votes, by_vol), (gvotes, gby_vol)):
        for v in src:
            if v["_vol"] in names and (not vols or v["_vol"] in vols):
                dst.setdefault(v["_vol"], []).append(v)
    for vol in gby_vol:
        by_vol.setdefault(vol, [])
    res: dict = {"book": text_id, "fmt_votes": len(votes), "glyph_votes": len(gvotes), "vols": {}, "skipped": Counter()}
    if not by_vol:
        res["note"] = "没有带 fmt 或字形勾选的会员票" if not (votes or gvotes) else "票的册对不上工作区"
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
        new, grep = apply_glyph_marks(new, char, glyph_marks_from_votes(gby_vol.get(vol, [])))
        rep = {**rep, "glyph_added": grep["added"], "glyph_unchanged": grep["unchanged"], "glyph_removed": grep["removed"], "glyph_skipped": grep["skipped"][:5]}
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


def import_export(text_id: str, vol: str, export_dir: Path, *, apply: bool = False,
                  root: Path = Path.home() / "land-web", book_text_url: str | None = None) -> dict:
    """cv 重新找框后的标注层（导出目录里的 NNN.annotation.json）→ book-text 标注层。人写的条目带回（人＞cv）。
    只在导出的 char 与 book-text 现行 char 同格同 u 时用（字格没变，只补标注）；格号变了的走 swap。"""
    from .textid import require_text_id
    text_id = require_text_id(text_id, what="书 ID")
    wt = partial_clone(root / "book-text", book_text_url or "https://github.com/open-guji/book-text")
    d = bt_dir(text_id)
    all_names = [Path(n).name[:-len(".char.json")] for n in _git(wt, "ls-tree", "--name-only", "HEAD", d + "/").split() if n.endswith(".char.json")]
    s = vol_stem(all_names, vol)
    if not s:
        return {"status": "book-text 没有这一册"}
    sparse_vols(wt, text_id, [], [s])
    char = json.loads((wt / d / f"{s}.char.json").read_text(encoding="utf-8"))
    ann_p = wt / d / f"{s}.annotation.json"
    old = json.loads(ann_p.read_text(encoding="utf-8")) if ann_p.exists() else None
    exp_ann = json.loads(next(Path(export_dir).glob("*.annotation.json")).read_text(encoding="utf-8"))
    exp_char = json.loads(next(Path(export_dir).glob("*.char.json")).read_text(encoding="utf-8"))
    ku = lambda c: [(x.get("a"), x.get("u")) for x in flat_cells(c)]
    if ku(char) != ku(exp_char):
        return {"status": "字格与导出不同（要走 swap 换格）", "book_text_cells": len(ku(char)), "export_cells": len(ku(exp_char))}
    new, rep = preserve_human(exp_ann, old, char)
    res = {"vol": vol, "old_entries": len((old or {}).get("annotations", [])) if old else 0,
           "new_entries": len((new or {}).get("annotations", [])) if new else 0, **rep}
    if new == old:
        return {**res, "status": "无变化"}
    check = _bt_check(wt)
    if new is not None and check:
        bad = check(char, new)
        if bad:
            return {**res, "status": "F-OV-21 不过，不写", "problems": [str(x) for x in bad[:5]]}
    if not apply:
        return {**res, "status": "待写"}
    ae.write(ann_p, new)
    idx_p = wt / d / "index.json"
    idx = json.loads(idx_p.read_text(encoding="utf-8"))
    for c in idx.get("chapters", []):
        if str(c.get("file")) == s:
            c["annotation_file"] = ann_p.name
    idx_p.write_text(json.dumps(idx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    res["pushed"] = commit_push(wt, [str(idx_p.relative_to(wt)), str(ann_p.relative_to(wt))],
                                f"{text_id} {vol} 标注层：cv 重新识别圈／书名框（只补标注，字格不变）")
    return {**res, "status": "已写"}


def add_parser(sub) -> None:
    p = sub.add_parser("fmt-land", help="网站判字卡「字外的框」「异体字形」「磨损、污渍」票 → book-text 标注层（人＞cv；缺省干跑）")
    p.add_argument("text_id", help="书 ID（如 988mhdsvsz）")
    p.add_argument("--apply", action="store_true", help="真写：提交并推 book-text dev")
    p.add_argument("--vols", nargs="+", default=None, help="只落这些册（工作区册名）")
    p.add_argument("--ws", default=None, help="中心库工作区（缺省＝书 ID）")
    p.add_argument("--root", default=str(Path.home() / "land-web"), help="book-text 部分克隆放哪（与 land-web 共用）")
    p.add_argument("--from-export", default=None, help="导入 cv 导出目录里的标注层（需同时给 --vols 一个册；字格须与 book-text 一致）")


def cmd_fmt_land(a) -> int:
    if getattr(a, "from_export", None):
        if not a.vols or len(a.vols) != 1:
            raise SystemExit("--from-export 要配 --vols <一个册>")
        res = import_export(a.text_id, a.vols[0], Path(a.from_export), apply=a.apply, root=Path(a.root))
        print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
        return 1 if str(res.get("status", "")).startswith("F-OV") else 0
    res = run(a.text_id, apply=a.apply, vols=set(a.vols) if a.vols else None, root=Path(a.root), ws=a.ws)
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    bad = [v for v in res.get("vols", {}).values() if str(v.get("status", "")).startswith("F-OV")]
    return 1 if bad or (a.apply and res.get("files") and not res.get("pushed")) else 0


COMMANDS = {"fmt-land": (add_parser, cmd_fmt_land)}
