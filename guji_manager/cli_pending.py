"""`guji pending`：待审条目（一格一条，设计 doc/4-迭代/设计-待审条目化.md）。

    guji pending ls vol04 -w <工作区> [--state open|withdrawn|resolved|closed|all] [--json]
    guji pending show vol04 <条目 id 或格号> -w <工作区>          # 当前版本与全部改动记录
    guji pending withdraw vol04 <条目、格号或 u<号>…> --why "…" [--dry-run] -w <工作区>   # 撤下（机器下一轮不会自己放回）；重切后格号变了用 u<号> 找
    guji pending restore  vol04 <条目或格号…> --why "…" -w <工作区>   # 放回
    guji pending note vol04 <条目或格号> "说明" -w <工作区>           # 改卡片头说明；空串删掉
    guji pending set  vol04 <条目或格号> --field ctx='{"c":"曰"}' -w <工作区>   # 改卡片字段（JSON 值；null 删）
    guji pending add  vol04 <格号> --note "…" (--recheck | --reason <原因名>) [--src script:xx] -w <工作区>   # 加复审格（只按这几格查身份账盖 u，账里没有的不盖）
    guji pending import vol04 -w <工作区>                         # 从现行整张单导入（可重复执行，只动有变化的）
    guji pending reconcile vol04 --sheet <新出的 pending.json> [--fps <格号→指纹.json>] --src rev:<rev> -w <工作区>
                                                                  # 机器一轮：按新单逐格比，只动有变化的条目
    guji pending cands vol04 --cards <vol04.cards.cands.json> -w <工作区>   # 把 `guji audit cands` 的候选列表 cands/1 并进开着的条目（只追加新 ver）
    guji pending readers vol04 -w <工作区> [--dry-run]            # 把意见池里待定的读者改字意见并进条目（同 u 的并候选，没有的开一条，src=human:reader）；land 之后再跑一次
    guji pending notes vol04 -w <工作区> [--dry-run]              # 按（册，u）把中心库 ai_notes 的 AI 摘要重挂到开着的条目（notes 后写、没再 land 的册）
    guji pending remap vol04 [--apply] -w <工作区>                # 重切后老条目→新格：按身份账 u 反查，默认只列；--apply 撤老开新（不动人裁、不绕 u 闸）
    guji pending compact all -w <工作区> [--keep <条目 id 表>] [--apply]
                                                                  # 压缩条目历史（全部章）：每条只留现行版，复审过的和表里（讨论过的）整条留；缺省只报
    guji pending audit vol04 -w <工作区> [--sheet <候选单.json>] [--norm <码位归一.json>]
                                                                  # 单子体检：不该进判字单的格（机器无字当推翻人裁、失效旧人裁当被推翻、
                                                                  # 锚点格混在判字单…）；有「拦」的类退出码 1。republish push 上线前也跑它

改条目之后跑 `guji db sync -w <工作区>`；加 `--sync` 顺带同步并触发网站 proofing-sync（只发这一章）；
整张单已撤（11-28）：条目是唯一真源，不再导出整张 pending.json，网站由条目现拼。
条目文件在数据目录 `feedback/lists/pending/<书>/<章>.items.jsonl`（只追加），随 `guji db sync` 进中心库。
"""
from __future__ import annotations
from . import waive as _waive

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .review import pending_items as P

WEB_REPO = "open-guji/kaiyuanguji-web"


def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("pending", help="待审条目（一格一条）：列、撤下、放回、改说明、加复审、导入、reconcile")
    p.add_argument("action", choices=["ls", "show", "remap", "withdraw", "restore", "note", "set", "add", "resolve", "cands", "cands-top",
                                      "notes", "readers", "import", "reconcile", "audit", "compact", "visible",
                                      "submit-check"])
    # compact 整个工作区一起做，位置写 all：解析成空串，入口的「带册号要有 books/<册>.yaml」检查才不会拦它
    p.add_argument("book", type=lambda s: "" if s == "all" else s, help="册号（如 vol04）；compact、submit-check 写 all")
    p.add_argument("refs", nargs="*", help="条目 id 或格号；note 的最后一个是说明")
    p.add_argument("--text-id", default=None, help="book-text 书 id（缺省取工作区目录名 <id>-<书名> 的 id）")
    p.add_argument("--chapter", default=None, help="章号 NNN（缺省按册配置推）")
    p.add_argument("--data", default=None, help="数据目录（缺省按工作区找）")
    p.add_argument("--state", default="open")
    p.add_argument("--json", action="store_true")
    p.add_argument("--why", default="")
    p.add_argument("--by", default=None, help="谁改的（缺省 GUJI_ACTOR）")
    p.add_argument("--note", default=None, help="add：卡片头说明")
    p.add_argument("--recheck", action="store_true", help="add：标复审格")
    p.add_argument("--reopen-reason", default=None, help="add：该格已有人裁时重开 ask_again 复审卡必填——写清为什么现在要再问（新依据）；会写到卡面「您已选过X，现因Y请复看」。没有新依据就别开，已有人裁的格默认拦下（GM4 12-27：12-25 后新开 recheck 里 279 张落在已有人裁格上）")
    p.add_argument("--recheck-intent", choices=["verify_landed", "ask_again"], default=None, help="add --recheck 必填：开卡意图（verify_landed＝只核对落没落；ask_again＝请人再看，对账不自动关）")
    p.add_argument("--recheck-origin", default=None, help="add --recheck 可选：复审来源原因码（^[a-z0-9_]{1,64}$，如 blind_retracted／human_unsure／special_ask；不填则按 reopen_reason 等自动推断）")
    p.add_argument("--expect-u", action="append", default=[], metavar="格号=u",
                   help="add：这格现行身份账里的 u 必须等于它，不等就拒（可重复）。重开已撤裁定的卡用，防 u 跨册撞号开错卡（GM4 12-23）")
    p.add_argument("--from-void", action="store_true",
                   help="add：这批是『裁定已撤→重开待审』；每个格号都必须带 --expect-u 格号=u（册由位置参数给），只给 u 或只给格号都拒")
    p.add_argument("--no-cands", action="store_true", help="add：不给新开的卡现算候选字 cands/1（缺省自动：前置条件齐了才算，缺了跳过并说明）")
    p.add_argument("--cand", action="append", default=[], metavar="字",
                   help="add：手工指定候选字（可重复，按给出的次序）；自动候选算不出（字块墨淡、笔画断开）时用。必须同时给 --cand-by 说明谁给的候选；有手工候选就不再现算自动候选")
    p.add_argument("--per-cell", default=None, metavar="JSON",
                   help="add：逐格的说明与手工候选 {格号: {note, cand, cand_by}}，一条命令开一批（不用每张单起一次）；给了的键盖掉 --note／--cand")
    p.add_argument("--cand-by", default=None, help="add --cand 必填：候选是谁给的、凭什么（人／书线，如「SJ 书线看图」）；记进 cands.by 与每个候选的 src.by")
    p.add_argument("--reason", default=None, help="add：待审原因名（PendingReason 值）；新开的卡必给（复审卡旧条目带着原因时可省）")
    p.add_argument("--allow-unknown", action="store_true", help="add：明知说不清原因也要挂（落 unknown；要同时给 --unknown-why 写理由）")
    p.add_argument("--allow-no-u", action="store_true", dest="allow_no_u",
                   help="add：账里查不到格的 u 也照开（缺省拒绝：没 u 的卡对账、落票都配不上事件）。先 guji db pull --only feedback/uid/ 把身份账取下来；只有殿本无 u 格这类确实没账的才加")
    p.add_argument("--unknown-why", default=None, help="add --allow-unknown 时必填：为什么说不清原因（写进 pending_reason_detail，结果里报数）")
    p.add_argument("--field", action="append", default=[], help="set：键=JSON 值")
    p.add_argument("--src", default=None, help="add／reconcile：来源（rev:<rev>、pack:<标签>、script:<名>…）")
    p.add_argument("--event", default="", help="resolve：落成的人裁事件 id")
    p.add_argument("--resolved-level", default="", choices=["", "ai"], help="resolve：AI 放行后关卡写 ai（doc.resolved_level=ai，网站可区分「AI 放行」与人裁；--why 要以「AI 放行」开头）")
    p.add_argument("--pipeline", default=None, help="cands：管线（缺省同 `guji audit`）")
    p.add_argument("--cards", default=None, help="cands：并入现成的 `guji audit cands` 输出；不给就对本章开着的条目现算")
    p.add_argument("--sheet", default=None, help="reconcile：新出的整张 pending.json")
    p.add_argument("--fps", default=None, help="reconcile：{格号: 图块指纹} 的 json")
    p.add_argument("--norm", default=None, help="audit：码位归一表 json {另一码位: 本书码位}")
    p.add_argument("--keep-missing", action="store_true", help="reconcile：新单上没有的开着条目不关")
    p.add_argument("--book-text", default=None, help="add／reconcile／submit-check：book-text 仓路径（缺省读环境 GUJI_BOOK_TEXT）；reconcile 给了，书文里仍是 □ 的格不关卡")
    p.add_argument("--tsv", default=None, help="submit-check：网站会拒的卡逐张写到这个 tsv")
    p.add_argument("--sync", action="store_true", help="改完 guji db sync 并触发网站发布这一章")
    p.add_argument("--apply", action="store_true", help="remap／compact：真写（缺省只列计划）")
    p.add_argument("--close-kind", default=None, choices=["duplicate", "cell_gone", "misplaced", "self_withdrawn"],
                   help="resolve：非裁定关卡的出口（不冒充已裁定，单独计数，机器核）：duplicate 重复卡（要 --keep-card）、cell_gone 格已不存在（账上查无）、"
                        "misplaced 挂错格（要 --keep-card 指正确那张）、self_withdrawn 书线撤回自己挂的卡；说明写 --why")
    p.add_argument("--keep-card", default=None, help="resolve --close-kind duplicate／misplaced：留下的那张（条目 id 或格号），必须还开着")
    p.add_argument("--keep", default=None, help="compact：整条历史保留的条目 id，一行一个")
    p.add_argument("--dry-run", action="store_true", help="只看结果，不写")


def _loc(a) -> tuple[Path, str, str, Path | None]:
    w = getattr(a, "workspace", None) or os.environ.get("GUJI_WORKSPACE")   # -w 由 cv 给带 book 的子命令统一加
    ws = Path(w).resolve() if w else None
    if a.data:
        data = Path(a.data)
    else:
        if ws is None:
            sys.exit("✗ 要 -w <工作区> 或 --data <数据目录>")
        from ._cv import data_root
        data = Path(data_root(ws) or ws)
    from .review.pending_items import text_id_of_ws
    text_id = a.text_id
    if not text_id and ws:
        from .online_lists import ident       # 先认册配置的 book_id，再认 workspace.yaml／目录名里像书 id 的
        text_id = ident(a.book, str(ws))[0] or text_id_of_ws(ws)
    if text_id:
        from .textid import require_text_id
        text_id = require_text_id(text_id, what="--text-id" if a.text_id else "推出的书 id")
    if not text_id:
        sys.exit("✗ 推不出 book-text 书 id（册配置没有 book_id，workspace.yaml 的 id 和目录名都不像 10 位书 id）：给 --text-id")
    chapter = a.chapter
    if not chapter:
        from ._cv import chapter_of
        chapter = chapter_of(a.book, None)
    if not chapter:
        sys.exit(f"✗ {a.book} 推不出章号：给 --chapter NNN")
    return data, text_id, chapter, ws


def _brief(r: dict) -> str:
    d = r.get("doc") or {}
    why = ",".join(d.get("why") or []) if isinstance(d.get("why"), list) else str(d.get("why") or "")
    extra = (" 图变" if r.get("fp_changed") else "") + (f" 「{d['note']}」" if d.get("note") else "")
    u = f"u{r['u']}" if r.get("u") is not None else "-"     # 事件顶层没有 u、只在 target.anchor.u；条目上的 u 单列（反馈清单 A3）
    return f"{r['id']}\t{r['cell']}\t{u}\t{r['state']}\tv{r['ver']}\t{why}{extra}"




def _publish(a, ws: Path | None, chapter: str, data: Path | None = None) -> None:
    if not a.sync:
        print(f"还要：guji db sync -w {ws or '<工作区>'}（加 --sync 会顺带触发网站发布这一章）")
        return
    if ws is None:
        print("⚠ 没给工作区，没 sync")
        return
    p = subprocess.run([sys.executable, "-m", "open_guji_cv.cli_v2", "db", "sync", "-w", str(ws)],
                       env={**os.environ, "GUJI_WORKSPACE": str(ws)})
    if p.returncode:
        print("✗ guji db sync 失败，没触发网站发布")
        return
    if not shutil.which("gh"):
        print("⚠ 没有 gh：网站等每日定时发布，或手动跑 proofing-sync.yml")
        return
    base = ["gh", "workflow", "run", "proofing-sync.yml", "-R", WEB_REPO, "--ref", "main",
            "-f", "target=production", "-f", "parts=publish", "-f", "dry_run=false"]
    if subprocess.run(base + ["-f", f"only={a.text_id_resolved}/{chapter}"]).returncode:
        subprocess.run(base)


def _audit(a, data: Path, text_id: str, chapter: str) -> int:
    from .review import sheet_audit as SA
    src = Path(a.sheet) if a.sheet else P.sheet_path(data, text_id, chapter)
    if not src.exists():
        sys.exit(f"✗ 没有单子：{src}")
    norm = json.loads(Path(a.norm).read_text(encoding="utf-8")) if a.norm else None
    doc = json.loads(src.read_text(encoding="utf-8"))
    fs = SA.audit_sheet(doc, norm)
    for f in fs:
        print(f.line())
    n = SA.summary(fs)
    print(f"# {a.book} {doc.get('rev', '?')}：判字单 {len(doc.get('cells') or [])} 格，另有锚点格 {len(doc.get('anchor_cells') or [])}；"
          + ("、".join(f"{k} {v}" for k, v in n.items()) if n else "体检通过"))
    return 1 if any(f.block for f in fs) else 0


def _item_us(a, doc: dict) -> dict[str, int] | None:
    """册有字格身份账：单上各格 → u（开／对条目时盖 u；11-26 史記 r2 换单开的 304 条没 u）。没账或读不到 → None（照旧认单上自带的 u）。"""
    book = getattr(a, "book", None)
    if not book:
        return None
    from .u_stamp import u_map_lenient
    us, miss = u_map_lenient(book, [c.get("cell") or "" for c in doc.get("cells") or []])
    if miss:
        print(f"⚠ {book} 现行身份账里没有 {len(miss)} 格（如 {miss[:3]}），这几条不盖 u；切字后没入账就先 guji uid advance {book}",
              file=sys.stderr)
    return us or None


def _alt_from_products(ws, book: str, cell: str, k: int = 10, u=None) -> list[dict] | None:
    """手挂的卡补 `alt`（相似字候选；网站读 alt、不读 cands，GM4 12-06）：取本机产物包里这一格 3a（glyph_match）的候选。

    没有产物包／没有这一格返回 None（调用方提示先 `guji products pack fetch <册>`）。只排 3a 候选，不现算字块图相似度
    （那是 land 的 audit alt 的活；land 会按图重算并盖掉）。"""
    try:
        page = int(P.norm_cell(cell).split(":")[0])
        p = Path(ws) / "products" / book / "glyph_match" / f"p{page:04d}.json"
        if not p.is_file():
            return None
        cid = f"{book}:{P.norm_cell(cell)}"
        from .ai_hold import pack_id_for
        cid = pack_id_for(book, cell, u, Path(ws) / "products" / book)
        if cid is None:
            return None            # 备选列或账里取不到这个 u：不取候选（CV0 12-25）
        from .alt_cut import page_alt_cols, pick_columns
        ci = json.loads(p.read_text(encoding="utf-8"))["glyph_match"]
        # 备选切法列取 alt_columns 那份（CV3 12-22）：同号的备选格和主切法格不是同一格，只读 columns 会取到别格的候选
        for col in pick_columns(ci, page_alt_cols(Path(ws) / "products" / book, page)):
            for ch in col["chars"]:
                if ch.get("id") == cid:
                    cand = ch.get("candidates") or []
                    if not cand:
                        return None
                    top = cand[0][0]
                    return [{"c": c, "s": s, "p": "" if i == 0 else top, "src": "near"} for i, (c, s) in enumerate(cand[:k])]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return None


def cands_missing_cells(store, done: list[dict]) -> list[str]:
    """这次新开的条目里仍没有候选（`doc.cands.list` 空）的格号：叠格无读字照推库闸的例外不算。"""
    ids = {d["id"] for d in done}
    out = []
    for r in store.by_state("open"):
        if r["id"] not in ids:
            continue
        doc = r.get("doc") or {}
        if "." in str(r.get("cell") or "") and not (doc.get("stack") or {}).get("ring_char"):
            continue
        if not (doc.get("cands") or {}).get("list"):
            out.append(r["cell"])
    return out


def _warn_cands_missing(a, store, done: list[dict]) -> None:
    miss = cands_missing_cells(store, done)
    if miss:
        print(f"✗ 新开的 {len(miss)} 格没有候选字 cands/1：{' '.join(miss[:8])}{' …' if len(miss) > 8 else ''}；"
              f"推库闸会拒推（空表一律拒）。先查 r5 权重／向量包／字体或格号漂移，再 guji pending cands {a.book}，补好再 db sync",
              file=sys.stderr)


def _manual_cands(a) -> dict | None:
    """--cand 手工候选 → cands/1（记明是人给的：by＝``manual@<谁>``，每个候选 src.manual=1、src.by）。没给返回 None。"""
    chars = [c.strip() for c in (getattr(a, "cand", None) or []) if c and c.strip()]
    if not chars:
        return None
    who = (getattr(a, "cand_by", None) or "").strip()
    if not who:
        sys.exit("✗ --cand 手工候选要同时给 --cand-by \"谁给的、凭什么\"（记进 cands.by，网站和复盘靠它分清人给的与算出来的）")
    bad = [c for c in chars if len(c) != 1]
    if bad:
        sys.exit(f"✗ --cand 每个候选必须是单个字：{bad}")
    seen: list[str] = []
    for c in chars:
        if c not in seen:
            seen.append(c)
    return {"v": "cands/1", "by": f"manual@{who}", "top": len(seen), "p_other": None,
            "list": [{"c": c, "p": None, "fam": c, "src": {"manual": 1, "by": who}} for c in seen]}


def _per_cell(a) -> dict[str, dict]:
    """`--per-cell` 文件 → {格号: {note?, cands?}}。格号不在本次 refs 里、候选不合规都整批拒。"""
    path = getattr(a, "per_cell", None)
    if not path:
        return {}
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    refs = {P.norm_cell(r) for r in a.refs}
    out: dict[str, dict] = {}
    for cell, v in raw.items():
        c = P.norm_cell(cell)
        if c not in refs:
            sys.exit(f"✗ --per-cell 里的格号不在本次格号里：{cell}")
        d = {"note": v["note"]} if v.get("note") else {}
        if "needs_human" in v:                     # 「只认人裁」与「网站要显示」（recheck）分开记；现在只记不用，放行口径没变
            d["needs_human"] = bool(v["needs_human"])
        if v.get("recheck_origin"):
            d["recheck_origin"] = str(v["recheck_origin"])
        if v.get("cand"):
            d["cands"] = _manual_cands(argparse.Namespace(cand=[v["cand"]], cand_by=v.get("cand_by")))
        out[c] = d
    return out


def _prior_reason(store, ref: str, u) -> str:
    """这格（同格号或同 u）旧条目上最近一次有实际内容的待审原因；没有返回空串。"""
    cell = P.norm_cell(ref)
    old = [x for x in store.items.values() if x["cell"] == cell or (u is not None and x.get("u") == u)]
    for x in sorted(old, key=lambda x: str(x.get("at") or ""), reverse=True):
        pr = str((x.get("doc") or {}).get("pending_reason") or "").strip()
        if pr and pr not in ("unknown", "recheck"):
            return pr
    return ""


def _human_for_reopen(a, ws, store, us: dict) -> dict:
    """重开复审卡（--recheck，或同格有过落定旧条目会自动标复审）时取这些格的现行人裁字，候选里要带上它（SJ 12-25）。
    读不到（查库失败、认不出中心库工作区）＝不许重开：不带人裁字的候选一点就盖掉人裁。普通新卡不查。"""
    cells = [r for r in a.refs if a.recheck or any(x["cell"] == P.norm_cell(r) and x["state"] in ("resolved", "closed") for x in store.items.values())]
    if not cells:
        return {}
    u_of = [us.get(P.norm_cell(r)) for r in cells]
    u_of = [u for u in u_of if u is not None]
    if not u_of:
        return {}
    try:
        from ._cv import central_marker, workspace_root
        from .review.answers import central_wsid
        from .review.cands_human import human_chars_by_u
        wsid = central_wsid(ws, marker=central_marker, root_fn=workspace_root)
        if not wsid:
            raise RuntimeError("认不出中心库工作区")
        return human_chars_by_u(wsid, u_of, getattr(a, "book", None))
    except Exception as e:  # noqa: BLE001
        sys.exit(f"✗ 读不到这些格的现行人裁字（{type(e).__name__}: {e}），不重开复审卡：不带人裁字的候选一点就会盖掉人裁；查好再重开")


_KIND_ZH = {"confirm": "选定", "unrec": "认不出", "damaged": "坏字", "nochar_ack": "无字", "not_a_char": "非字",
            "seg_defect": "切分错", "figure": "图形"}


def _prior_answers(a, ws, store, us: dict) -> dict:
    """{u: 最新一条作答}：该册这些格有没有人答过（用户本人／编辑；含认不出、坏字、无字、非字、切分错、图形，及用户本人账号的读者票）。
    只在重开 ask_again 复审卡时查；查不到（读库出错、认不出中心库工作区）＝不许重开（宁缺勿盖）。公用查法见 review/answers.py（书＋册＋u）。"""
    if not (getattr(a, "recheck", False) and getattr(a, "recheck_intent", None) == "ask_again") or not getattr(a, "book", None) or not ws:
        return {}
    u_of = sorted({u for u in (us.get(P.norm_cell(r)) for r in a.refs) if u is not None})
    if not u_of:
        return {}
    try:
        from ._cv import central_marker, workspace_root
        from .review.answers import central_wsid
        from .char_track import _http_query
        from .review.answers import answers_by_u, answered
        wsid = central_wsid(ws, marker=central_marker, root_fn=workspace_root)
        if not wsid:
            raise RuntimeError("认不出中心库工作区")
        got = answers_by_u(wsid, a.book, u_of, lambda sql: _http_query(sql, []))
        return {u: answered(d) for u, d in got.items() if answered(d)}
    except Exception as e:  # noqa: BLE001
        sys.exit(f"✗ 读不到这些格有没有人答过（{type(e).__name__}: {e}），不重开复审卡；查好再重开")


def _plain_add_settled(a, ws, us: dict) -> tuple[dict, set]:
    """普通卡（没标复审）开在「同格有过落定决定」的格上，网站读口会藏起它（Web 12-24），开着却没人看得到（12-27 史記 4、脉经 1 张只有旧 AI 裁定）。
    返回 ({u: 人／用户本人最新作答}, {有 AI 级落定行的 u})：前者要拦（别开看不见的卡），后者自动标复审。
    读不到中心库／认不出工作区＝不查并提示（不挡手工挂卡；只有已答的才拦）。"""
    book = getattr(a, "book", None)
    if not book or not ws:
        return {}, set()
    u_all = sorted({u for u in (us.get(P.norm_cell(r)) for r in a.refs) if u is not None})
    if not u_all:
        return {}, set()
    try:
        from ._cv import central_marker, workspace_root
        from .review.answers import central_wsid
        from .char_track import _http_query
        from .review.answers import ai_settled_us, answers_by_u, answered
        wsid = central_wsid(ws, marker=central_marker, root_fn=workspace_root)
        if not wsid:
            return {}, set()
        run = lambda sql: _http_query(sql, [])  # noqa: E731
        got = answers_by_u(wsid, book, u_all, run)
        return {u: answered(d) for u, d in got.items() if answered(d)}, ai_settled_us(wsid, book, u_all, run)
    except Exception as e:  # noqa: BLE001
        print(f"⚠ 读不到这些格有没有落定决定（{type(e).__name__}: {e}）：没检查普通卡会不会被网站藏起，开完请自己核（guji pending visible）", file=sys.stderr)
        return {}, set()


def _prior_label(ans: dict) -> str:
    z = _KIND_ZH.get(ans.get("kind"), ans.get("kind") or "?")
    return f"「{ans['value']}」" if ans.get("kind") == "confirm" and ans.get("value") else z


def _reopen_blocked(a, us: dict, prior: dict) -> str:
    """已有人答过（用户本人／编辑，任何 kind）的格，重开 ask_again 复审卡必须写 --reopen-reason，否则拦下。
    verify_landed（只核对落没落、不请人再选）不拦；「请选定」「对账」等程序化开卡不走这条命令。"""
    if not prior or getattr(a, "recheck_intent", None) != "ask_again" or getattr(a, "reopen_reason", None):
        return ""
    hit = [f"{r}（已答：{_prior_label(prior[us[P.norm_cell(r)]])}）" for r in a.refs
           if us.get(P.norm_cell(r)) is not None and us[P.norm_cell(r)] in prior]
    if not hit:
        return ""
    return (f"✗ 这些格已有人答过，不能直接重开 ask_again 复审卡：{'；'.join(hit[:8])}{' …共%d格' % len(hit) if len(hit) > 8 else ''}。"
            "有新依据就加 --reopen-reason \"为什么现在要再问\"（卡面会写「您已答过X，现因Y请复看」）；没有就别开。只想核对落没落用 --recheck-intent verify_landed。")


def _restore_blocked(a, ws, store) -> str:
    """`pending restore`：把撤下的卡放回网站，同样不许落在用户已答的格上（12-24～26 ZM 的自动放行脚本就是用 withdraw＋restore
    把用户答过「无字」的格一遍遍重挂；12-27 ZM-切分线补）。有新依据加 --reopen-reason。读库出错＝拦。"""
    if getattr(a, "reopen_reason", None) or not getattr(a, "book", None) or not ws:
        return ""
    cell_u: dict[str, int] = {}
    for r in a.refs:
        it = store.items.get(r) or next((x for x in store.items.values() if x["cell"] == P.norm_cell(r)), None)
        if it is not None and it.get("u") is not None:
            cell_u[r] = int(it["u"])
    if not cell_u:
        return ""
    try:
        from ._cv import central_marker, workspace_root
        from .review.answers import central_wsid
        from .char_track import _http_query
        from .review.answers import answers_by_u, answered
        wsid = central_wsid(ws, marker=central_marker, root_fn=workspace_root)
        if not wsid:
            raise RuntimeError("认不出中心库工作区")
        got = answers_by_u(wsid, a.book, sorted(set(cell_u.values())), lambda sql: _http_query(sql, []))
    except Exception as e:  # noqa: BLE001
        return f"✗ 读不到这些格有没有人答过（{type(e).__name__}: {e}），不放回待审；查好再放"
    hit = [f"{r}（已答：{_prior_label(answered(got[u]))}）" for r, u in cell_u.items() if u in got and answered(got[u])]
    if not hit:
        return ""
    return (f"✗ 这些格已有人答过，不能放回网站待审：{'；'.join(hit[:8])}{' …共%d格' % len(hit) if len(hit) > 8 else ''}。"
            "有新依据（换了更清楚的图、修了切分）才加 --reopen-reason \"为什么现在要再问\"。")


def _attach_cands_to_added(a, store, done: list[dict], by, human: dict | None = None) -> None:
    """手挂／复审卡也带候选字 cands/1（CV3 12-21：复审卡只补 alt、没 cands，网站上没有图像候选）。

    只算这次新开的条目；前置条件（CNN 权重、全字表向量包）缺了或现算出错都只告警、不拦 add（同 land 的自动口径）。"""
    if not getattr(a, "book", None) or not done:
        return
    try:
        from ._cv import cands_prereq_missing, cli_v2
        why = cands_prereq_missing()
        if why:
            print(f"ⓘ 不现算候选字 cands/1：{why}；之后可 guji pending cands {a.book}", file=sys.stderr)
            return
        from .review.cands_attach import attach, cands_for_cards, cards_of_items
        from .review.cands_merge import merge_cands
        eng = cli_v2._engine(a.book, getattr(a, "pipeline", None) or cli_v2.DEFAULT_PIPELINE, quiet=True)
        items = [r for r in store.by_state("open") if r["id"] in {d["id"] for d in done}]
        cards = cards_of_items(a.book, items)
        attach(cards, cands_for_cards(a.book, cards, ctx=eng.ctx, log=lambda m: print(m, file=sys.stderr)))
        if human:
            from .review.cands_human import inject_human
            k = inject_human(cards, human)
            if k:
                print(f"ⓘ {k} 张卡的候选里补入了现行人裁字（重开复审卡，GM2 12-25）")
        res = merge_cands(store, cards, by=by or "script:cands-merge", why="新开卡并入候选字 cands/1（CV3）",
                          fresh={d["id"] for d in done})
        print("ⓘ 候选字 cands/1：" + "、".join(f"{k} {v}" for k, v in res.items() if v))
    except Exception as e:                      # 候选是附加信息：算不出不拦开卡
        print(f"⚠ 没并入候选字 cands/1（{type(e).__name__}: {e}）；之后可 guji pending cands {a.book}", file=sys.stderr)


def check_expect_u(refs, us: dict, expect: list[str], from_void: bool) -> None:
    """重开待审的防呆（GM4 12-23）：u 每册自己编号，不同册会撞号，只按 u 找卡会开到别册的格上。
    ``--from-void`` 时每个格号都得给 ``--expect-u 格号=u``；给了就要和现行身份账里这格的 u 相等，缺账也拒。违规抛 SystemExit。"""
    want: dict[str, int] = {}
    for e in expect or []:
        cell, sep, u = str(e).rpartition("=")
        if not sep or not cell or not u.strip().isdigit():
            raise SystemExit(f"✗ --expect-u 要写成 格号=u（如 27:6:13=5527），收到 {e!r}")
        want[P.norm_cell(cell)] = int(u)
    for r in refs:
        c = P.norm_cell(r)
        if from_void and c not in want:
            raise SystemExit(f"✗ --from-void 重开必须同时给册和 u：{r} 没有 --expect-u {r}=<u>（u 每册自编，只按 u 会撞到别册）")
        if c in want and us.get(c) != want[c]:
            raise SystemExit(f"✗ {r}：现行身份账里这格的 u 是 {us.get(c)}，不是你要的 {want[c]}——册或格号可能给错了，不开卡")
    extra = set(want) - {P.norm_cell(r) for r in refs}
    if extra:
        raise SystemExit(f"✗ --expect-u 给了不在本次格号里的格：{sorted(extra)[:5]}")


def _add_us(a) -> dict[str, int]:
    """`pending add`：只按**这几格**查现行身份账盖 u（GM2 12-04，CV0 转总管：一页的 UidMissing 不拖住整册）。

    逐格宽松查（`u_map_lenient`），不碰本册别的格、别的页：账里有这一格就盖它现行的 u（与 #1701
    ``PendingUidRefused`` 同口径，盖的 u 必在账里且格号现指它，推库过闸）；账里没有这一格（如殿本无 u 四格）
    照旧不盖、只提示，条目照开（闸不拦没带 u 的条目）。册没账 → 空，同以前。"""
    if not getattr(a, "book", None):
        return {}
    from .u_stamp import u_map_lenient
    cells = [P.norm_cell(r) for r in a.refs]
    us, miss = u_map_lenient(a.book, cells)
    if miss:
        msg = (f"{a.book} 现行身份账里没有 {' '.join(miss[:5])}{' …' if len(miss) > 5 else ''}"
               f"（本机没取身份账就先 guji db pull --only feedback/uid/ --vol {a.book}；重切后没入账先 guji uid advance {a.book}）")
        if not getattr(a, "allow_no_u", False):
            # 12-25：没 u 的卡不进事件对账（settle 只按有 u 的条目取事件）、落票也配不上；本书 46 张卡都因本机没拉身份账而悄悄开成无 u
            raise SystemExit(f"✗ {msg}：不开卡。确实没账的格才加 --allow-no-u")
        print(f"⚠ {msg}：这几条不盖 u（--allow-no-u）", file=sys.stderr)
    return us


def _book_cells(a, text_id: str, chapter: str) -> dict[int, str]:
    """书文 origin/dev 里本册的 {u: 格号}。拉不到、读不到、读出来是空的都直接停（判不了方向就不挪）。"""
    from .review import submit_guard as SG
    from .swap.card_remap import doc_cells
    repo = a.book_text or os.environ.get("GUJI_BOOK_TEXT")
    if not repo:
        sys.exit("✗ 要书文仓（--book-text <目录> 或 GUJI_BOOK_TEXT）：只按账挪会挪错，不挪")
    if subprocess.run(["git", "-C", str(repo), "fetch", "-q", "origin", "dev"], capture_output=True).returncode != 0:
        sys.exit(f"✗ {repo} 拉不到 origin/dev，书文可能是旧的，不挪")
    doc = SG.char_doc(repo, text_id, chapter, local_fallback=False)
    cells = doc_cells(doc) if doc else {}
    if not cells:
        sys.exit(f"✗ 读不到书文 {text_id}/{chapter} 的 char.json（origin/dev），不挪")
    return cells


def _remap(a, store, ws, chapter, data, by) -> int:
    """重切后老条目→新格（GM2 12-06，Book 派单 9）。身份账和书文一致的才挪；没账的册没法反查。"""
    from .cell_ref import _ledger
    led = _ledger(a.book)
    if led is None or not led.exists:
        sys.exit(f"✗ {a.book} 没有字格身份账，没法按 u 反查（要先 guji uid advance {a.book}）")
    inv = {v: k for k, v in led.current().items()}        # 一次反表，别逐条 O(n) 扫
    def cell_of_u(u):
        c = inv.get(int(u))
        return c.split(":", 1)[1] if c and c.count(":") == 3 else c
    plan = P.plan_remap(store, cell_of_u, _book_cells(a, store.text_id, chapter).get)
    print(f"{a.book} {store.text_id}/{chapter}：要挪 {len(plan['move'])}，新格已有同 u {len(plan['done'])}，不用动 {plan['same']}，"
          f"书文落后等换包 {len(plan['lag'])}，判不出 {len(plan['unknown'])}，无 u {len(plan['no_u'])}，"
          f"账和书文都没有 {len(plan['retired'])}，新格被别的 u 占着 {len(plan['conflict'])}")
    if plan["lag"]:
        print("  ⓘ 书文落后的（卡跟账，换书文后自然对上，不要挪）："
              + "、".join(f"{r['id']} u{r['u']} {r['cell']}" for r, _l, _b in plan["lag"][:10]))
    if plan["unknown"]:
        for r, l, b in plan["unknown"]:
            print(f"  ✗ 判不出\t{r['id']}\tu{r['u']}\t卡 {r['cell']}\t账 {l}\t书文 {b}")
        print("✗ 有判不出的卡（卡、账、书文三处对不拢），一张都没写；先查清这几张")
        return 2
    for r, new in plan["move"] + plan["done"]:
        print(f"  {r['state']}\t{r['cell']} → {new}\tu{r['u']}\t{r['id']}")
    for r, new, h in plan["conflict"]:
        print(f"  ✗ 冲突\t{r['cell']} → {new}（u{r['u']}）被 {h['id']}（u{h.get('u')}）占着，不动，人看")
    for r in plan["retired"]:
        print(f"  ⚠ u{r['u']} 账和书文都没有\t{r['cell']}\t{r['id']}（不动，人决定撤不撤）")
    if plan["no_u"]:
        print(f"  ⓘ 无 u 的 {len(plan['no_u'])} 条无法反查（如 {' '.join(r['cell'] for r in plan['no_u'][:5])}）")
    if not a.apply:
        print("（只列计划；--apply 才写）" if P.REMAP_WRITE else f"（只列计划。{P.REMAP_OFF_MSG}）")
        return 0
    if not P.REMAP_WRITE:
        print(f"✗ {P.REMAP_OFF_MSG}")
        return 2
    if not plan["move"] and not plan["done"]:
        return 0
    P.apply_remap(store, plan, by=by or "script:pending-remap", why=a.why or "重切后格号变了，按 u 撤老开新")
    print(f"条目追加 {store.save()} 行 → {store.path}")
    _publish(a, ws, chapter, data)
    return 0


def _compact(a) -> int:
    w = getattr(a, "workspace", None) or os.environ.get("GUJI_WORKSPACE")
    if a.data:
        data = Path(a.data)
    elif w:
        from ._cv import data_root
        data = Path(data_root(Path(w).resolve()) or w)
    else:
        sys.exit("✗ 要 -w <工作区> 或 --data <数据目录>")
    if a.book:
        sys.exit("✗ compact 是整个工作区一起做的：册号位置写 all")
    keep = {x.strip() for x in Path(a.keep).read_text(encoding="utf-8").split() if x.strip()} if a.keep else set()
    rep = P.compact_data(data, keep, apply=a.apply and not a.dry_run)
    print(f"条目文件 {rep['files']} 个，要改 {len(rep['changed'])} 个；行 {rep['rows_before']} → {rep['rows_after']}，"
          f"{rep['bytes_before'] / 1e6:.1f} MB → {rep['bytes_after'] / 1e6:.1f} MB")
    if a.apply and not a.dry_run:
        print("已改本地文件。还要：guji db sync（先确认被压掉的版本已另存）")
    else:
        print("只是试算；加 --apply 才改本地文件")
    return 0



def _frame_added(a, ws, store, done, us, by) -> None:
    """手挂的卡也带页图框 `box`（bbox、wh、cells_sha）和 `page_sha`（GM2 12-24，GM4：256 张待落网站票对不回页图位置）。
    按 u 取现行切分的框（同 land 的 frames_of／item_reframe），取不到的格不写、不猜；只加顶层字段，不动 doc、状态、卡号。
    `GUJI_ITEM_BOX=0` 关。"""
    import os
    if not _waive.refuse_off("GUJI_ITEM_BOX") or not getattr(a, "book", None):
        return
    try:
        from .land import frames_of
        bt, tid = getattr(a, "book_text", None) or os.environ.get("GUJI_BOOK_TEXT"), getattr(store, "text_id", None)
        sha = None
        if bt and tid:
            from .exclusion_page import sha_of_cord
            sha = sha_of_cord(bt, tid)
        else:
            print("ⓘ 没配 GUJI_BOOK_TEXT（或 --book-text）：卡框的页图没法和书文比", file=sys.stderr)
        boxes = frames_of(a.book, {r["cell"]: r["u"] for r in done if isinstance(r.get("u"), int)}, **({"cord_sha": sha} if sha else {}))
    except Exception as e:  # noqa: BLE001 —— 框是附带信息，取不到不挡挂卡
        print(f"ⓘ 页图框没取到，卡上不带框（{type(e).__name__}: {e}）", file=sys.stderr)
        return
    from .web_sha import valid_page_sha
    n = 0
    bad_sha = 0
    for r in done:
        box = boxes.get(P.norm_cell(r["cell"]))
        if not box:
            continue
        raw_cs = box.get("cells_sha")
        cs = valid_page_sha(raw_cs)
        if raw_cs and not cs:
            box = {k: v for k, v in box.items() if k != "cells_sha"}
            bad_sha += 1
        extra = {"box": box}
        if cs:
            extra["page_sha"] = cs
        cur = store.items[r["id"]]
        if cs:
            extra["doc"] = {**(cur.get("doc") or {}), "page_sha": cs}      # doc 里也留一份（Web 12-24）
        store.put(cur, op="frame", by=by, why="手挂卡带页图框（按 u，现行切分）", **extra)
        n += 1
    if bad_sha:
        print(f"⚠ {bad_sha} 张卡的页状态戳不合规（未通过白名单校验），已省略 page_sha／cells_sha", file=sys.stderr)
    miss = len(done) - n
    print(f"ⓘ 页图框：{n}/{len(done)} 张卡带了框" + (f"（{miss} 张没取到，原因多半是本机没有该册现行产物或账里没有这个 u）" if miss else ""), file=sys.stderr)

def _blank_cells_in_book_text(repo, text_id: str, chapter: str):
    from .review.blank_guard import blank_cells_in_book_text
    return blank_cells_in_book_text(repo, text_id, chapter)


def _submit_check(a) -> int:
    """全库开着的卡按网站提交校验清点（只读中心库；`review/submit_guard`）。有交不上的退出码 1。"""
    from .char_track import _http_query
    from .review import submit_guard as SG
    repo = a.book_text or os.environ.get("GUJI_BOOK_TEXT")
    if not repo:
        sys.exit("✗ submit-check 要 --book-text 或 GUJI_BOOK_TEXT（book-text 检出，读 origin/dev）")
    rows, last = [], ""
    while True:
        where, params = "state = 'open' AND u IS NOT NULL AND item_id > ?", [last]
        if a.text_id:
            where += " AND book = ?"
            params.append(a.text_id)
        page = _http_query(f"SELECT item_id, book, vol, cell, u, reason, src FROM pending_live WHERE {where} ORDER BY item_id LIMIT 5000", params)
        rows += page
        if len(page) < 5000:
            break
        last = page[-1][0]
    by_vol: dict = {}
    for i, book, vol, cell, u, reason, src in rows:
        by_vol.setdefault((book, vol), []).append({"id": i, "book": book, "vol": vol, "cell": cell, "u": u, "reason": reason, "src": src})
    bad, unread = [], []
    for (book, vol), cards in sorted(by_vol.items()):
        b = SG.load(repo, book, vol)
        if b is None:
            unread.append((book, vol, len(cards)))
            continue
        bad += SG.check(b, cards)
    per: dict = {}
    for x in bad:
        per[(x["book"], x["kind"])] = per.get((x["book"], x["kind"]), 0) + 1
    print(f"开着带 u 的卡 {len(rows)} 张；网站会拒 {len(bad)} 张；书文读不到、没核 {sum(n for *_, n in unread)} 张（{len(unread)} 册）")
    for (book, kind), n in sorted(per.items()):
        print(f"  {book} {kind}: {n}")
    if a.tsv:
        cols = ["id", "book", "vol", "cell", "u", "kind", "detail", "reason", "src"]
        Path(a.tsv).write_text("".join("\t".join(str(x.get(c, "")) for c in cols) + "\n" for x in [dict(zip(cols, cols)), *bad]), encoding="utf-8")
        print(f"逐张 → {a.tsv}")
    return 1 if bad else 0


def _report_unsubmittable(a, store, text_id: str, chapter: str) -> None:
    """对账后报：本章开着的卡里网站会拒几张（只报，不撤卡）。指标 review/unsubmittable_open，读不到书文记「缺」。"""
    from .review import reopen_metrics as _RM, submit_guard as SG
    b = SG.load(a.book_text or os.environ.get("GUJI_BOOK_TEXT"), text_id, chapter)
    bad = None if b is None else SG.check(b, store.by_state("open"))
    if bad:
        print(f"⚠ 网站会拒 {len(bad)} 张开着的卡（用户交不上；书文没换包就先换包，卡格号过时就改卡）：" + "；".join(x["detail"] for x in bad[:10]), file=sys.stderr)
    if not a.dry_run:
        _RM.emit_changed(store.text_id, chapter, "unsubmittable_open", "开着但网站提交校验会拒的卡数", None if bad is None else len(bad), "count",
                         {"cells": [x["cell"] for x in (bad or [])[:20]]})


def cmd_pending(a) -> int:
    if a.action == "compact":
        return _compact(a)
    if a.action == "submit-check":
        return _submit_check(a)
    if not a.book:
        sys.exit("✗ 只有 compact 能写 all，别的动作要给册号")
    data, text_id, chapter, ws = _loc(a)
    a.text_id_resolved = text_id
    if a.action == "audit":
        return _audit(a, data, text_id, chapter)
    store = P.ItemStore.open(data, text_id, chapter)
    by = a.by or os.environ.get("GUJI_ACTOR", "")
    act = a.action
    if act == "ls":
        states = P.STATES if a.state == "all" else tuple(a.state.split(","))
        rows = store.by_state(*states)
        if a.json:
            print(json.dumps(rows, ensure_ascii=False, indent=1))
        else:
            for r in rows:
                print(_brief(r))
            n = store.counts()
            print(f"# {text_id}/{chapter}：" + "、".join(f"{k} {v}" for k, v in n.items()))
        return 0
    if act == "show":
        for ref in a.refs:
            for r in store.find(ref):
                print(json.dumps(r, ensure_ascii=False, indent=1))
                print("## 改动记录")
                for line in store.path.read_text(encoding="utf-8").splitlines():
                    x = json.loads(line)
                    if x["id"] == r["id"]:
                        print(f"v{x['ver']}\t{x['at']}\t{x['op']}\t{x.get('by', '')}\t{x.get('why', '')}")
        return 0
    if act == "remap":
        return _remap(a, store, ws, chapter, data, by)
    if act == "readers":
        return _readers(a, store, ws, chapter, data, text_id, by)
    if act in ("import", "reconcile"):
        fps = json.loads(Path(a.fps).read_text(encoding="utf-8")) if a.fps else None
        if act == "import":
            sheet = P.sheet_path(data, text_id, chapter)
            if not sheet.exists():
                sys.exit(f"✗ 没有现行单：{sheet}")
            doc = json.loads(sheet.read_text(encoding="utf-8"))
            us = _item_us(a, doc)
            res = P.import_sheet(store, doc, by=by, fps=fps, us=us)
        else:
            if not a.sheet:
                sys.exit("✗ reconcile 要 --sheet <新出的 pending.json>")
            doc = json.loads(Path(a.sheet).read_text(encoding="utf-8"))
            us = _item_us(a, doc)
            keep_blank = _blank_cells_in_book_text(getattr(a, "book_text", None) or os.environ.get("GUJI_BOOK_TEXT"), text_id, chapter)
            hb = None
            if keep_blank is not None and not a.keep_missing:       # 没有合格裁定的卡不自动关（GM2 12-28）；读不到库＝一张也不关
                from .land import _skip_page_basis                    # 与 land 同一口径：登记不出书文的页照旧关，有人裁／读不到库的不关
                from .review.settle_sync import close_basis_checker as basis_checker
                hb = _skip_page_basis(basis_checker(ws, data, text_id, chapter, store), a.book)
            res = P.reconcile(store, doc.get("cells") or [], src=a.src or "pipeline", fps=fps,
                              by=by, close_missing=(not a.keep_missing) and keep_blank is not None, us=us,
                              keep_blank=keep_blank or frozenset(), has_basis=hb)
            if keep_blank is None and not a.keep_missing:
                print("ⓘ 没关任何「新单没列」的卡（书文 □ 核不了）；配好 GUJI_BOOK_TEXT 后重跑 reconcile 即可补关", file=sys.stderr)
        print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in res.items()}, ensure_ascii=False))
        _report_unsubmittable(a, store, text_id, chapter)
        if not a.dry_run:                        # 指标：对账真写了才记（含 0）；没跑就没有这一行，监控侧记「缺」
            from .review import reopen_metrics as _RM
            _RM.write(store.text_id, chapter, res)
            _RM.write_no_basis(store.text_id, chapter, res)
        if res.get("被拦（已有人答过）"):
            print(f"⚠ 被拦 {len(res['被拦（已有人答过）'])} 格（已有人答过、没写晚于作答的重问理由，没开／没重开）：{' '.join(res['被拦（已有人答过）'][:30])}")
        if res.get("撤下仍判待审"):
            print(f"ⓘ 人工撤下、机器仍判待审 {len(res['撤下仍判待审'])} 格（保持撤下）：{' '.join(res['撤下仍判待审'][:20])}")
        if res.get("图变"):
            print(f"ⓘ 格号对上、图块指纹变了 {len(res['图变'])} 格（条目照旧，标 fp_changed）：{' '.join(res['图变'][:20])}")
        if a.dry_run:
            print("（--dry-run，没写）")
            return 0
        print(f"条目追加 {store.save()} 行 → {store.path}")
        _publish(a, ws, chapter, data)
        return 0
    if act == "notes":
        from .review.dian_trace import load_book_notes
        from .review.notes_merge import merge_notes
        idx = load_book_notes(data / "feedback" / "notes", a.book)
        res = merge_notes(store, idx, a.book, by=by or "script:notes-merge", why=a.why or "重挂 ai_notes AI 分析摘要")
        print(f"{a.book} {text_id}/{chapter}：notes {len({id(v) for v in idx.values()})} 行；"
              + "、".join(f"{k} {v}" for k, v in res.items()))
        if a.dry_run:
            print("（--dry-run，没写）")
            return 0
        print(f"条目追加 {store.save()} 行 → {store.path}")
        _publish(a, ws, chapter, data)
        return 0
    if act == "visible":
        # 本机开着的卡网站读口读得到吗（Web 12-24：同格有过落定决定的普通卡不显示，要标 recheck）：db sync 之后跑，读不到逐张列出
        from .pending_doc import fetch_pending_doc_n
        site = fetch_pending_doc_n(text_id, int(chapter), timeout=40)
        shown = {str(c.get("cell") or c.get("id")) for c in site.get("cells") or []}
        want = [r for r in store.by_state("open") if not a.refs or r["cell"] in a.refs or r["id"] in a.refs]
        miss = [r for r in want if r["cell"] not in shown]
        print(f"{a.book} {text_id}/{chapter}：本机开着 {len(want)} 张，网站读得到 {len(want) - len(miss)} 张，读不到 {len(miss)} 张")
        for r in miss:
            print(f"  ✗ {r['cell']}\t{r['id']}\t{'已标复审' if (r.get('doc') or {}).get('recheck') else '没标复审（旧落定决定盖住了？补标：guji pending add 同格 --recheck --recheck-intent ask_again）'}")
        return 1 if miss else 0
    if act == "cands-top":
        # 候选表有候选而 top 缺／0（卡面只剩「还有 N 个」）：只改 top=min(3, 候选数)，别的字段不动（QTW 12-23）
        from .review.cands_field import fix_top
        n = 0
        for r in store.by_state("open"):
            c2, ch = fix_top((r.get("doc") or {}).get("cands"))
            if ch:
                n += 1
                if not a.dry_run:
                    store.set_fields(r["id"], {"cands": c2}, by=by or "script:cands-top", why=a.why or "cands.top 缺／0 改成 min(3, 候选数)")
        print(f"{a.book} {text_id}/{chapter}：top 缺或 0 而有候选 {n} 张" + ("（--dry-run，没写）" if a.dry_run else ""))
        if a.dry_run or not n:
            return 0
        print(f"条目追加 {store.save()} 行 → {store.path}")
        _publish(a, ws, chapter, data)
        return 0
    if act == "cands":
        from .review.cands_merge import merge_cands
        if a.cards:
            doc = json.loads(Path(a.cards).read_text(encoding="utf-8"))
            cards = doc["cards"] if isinstance(doc, dict) else doc
        else:
            # 缺省：对本章开着的条目现算（要工作区、该册 main 包、r5 全字表向量包：guji cache pull-rare-index）
            from .review.cands_attach import attach, cands_for_cards, cards_of_items
            from ._cv import cands_prereq_missing, cli_v2
            try:
                why_missing = cands_prereq_missing()
            except Exception:  # noqa: BLE001 —— 旧 cv 没这个名字：不预查，照旧往下走
                why_missing = None
            if why_missing:
                sys.exit(f"✗ 现算候选字的前置条件不齐：{why_missing}")
            eng = cli_v2._engine(a.book, a.pipeline or cli_v2.DEFAULT_PIPELINE, quiet=True)
            cards = cards_of_items(a.book, store.by_state("open"))
            attach(cards, cands_for_cards(a.book, cards, ctx=eng.ctx, log=lambda m: print(m, file=sys.stderr)))
            from .review.cands_attach import ring_cards
            cards += ring_cards(a.book, store.by_state("open"))      # 叠格卡：圈内读字作候选
        stamps = us_now = None
        if not a.cards and ws is not None:
            # 现算那一刻的页状态戳（只给「条目已有 page_sha」的旧卡换戳用，merge_cands 里确认还是同一格才换）
            try:
                from .feedback.pending_cells import page_stamps
                from .land import products_of
                from .u_stamp import u_map_lenient
                cells_o = [r["cell"] for r in store.by_state("open") if r.get("page_sha")]
                pages = {int(c.split(":")[0]) for c in cells_o}
                by_pg = page_stamps(products_of(ws), a.book, pages) if pages else {}
                stamps = {c: by_pg[int(c.split(":")[0])] for c in cells_o if int(c.split(":")[0]) in by_pg}
                us_now = u_map_lenient(a.book, cells_o)[0] if stamps else None
            except Exception as e:  # noqa: BLE001 —— 戳是附加信息：取不到就不刷，不挡候选字
                print(f"ⓘ 页状态戳没取到，不刷戳（{type(e).__name__}: {e}）", file=sys.stderr)
                stamps = us_now = None
        res = merge_cands(store, cards, by=by or "script:cands-merge",
                          why=a.why or "补候选字 cands/1（CV3）", stamps=stamps, us_now=us_now)
        res_show = {k: (len(v) if isinstance(v, list) else v) for k, v in res.items()}
        print(f"{a.book} {text_id}/{chapter}：" + "、".join(f"{k} {v}" for k, v in res_show.items()))
        if res.get("戳未刷"):
            print(f"ⓘ {len(res['戳未刷'])} 格页状态戳没刷（条目没 u、或 u 与现行账里这格不同，不确定还是同一格）：{' '.join(res['戳未刷'][:20])}")
        if a.dry_run:
            print("（--dry-run，没写）")
            return 0
        print(f"条目追加 {store.save()} 行 → {store.path}")
        _publish(a, ws, chapter, data)
        return 0
    # 人工操作
    try:
        if act == "withdraw":
            done = [store.withdraw(r, by=by, why=a.why) for r in a.refs]
        elif act == "restore":
            _rb = _restore_blocked(a, ws, store)
            if _rb:
                sys.exit(_rb)
            try:
                done = [store.restore(r, by=by, why=a.why) for r in a.refs]
            except P.ReopenRefused as e:
                sys.exit(f"✗ {e}")
        elif act == "note":
            if len(a.refs) != 2:
                sys.exit("✗ note 写成：guji pending note <册> <条目或格号> \"说明\"")
            done = [store.note(a.refs[0], a.refs[1], by=by, why=a.why)]
        elif act == "set":
            fields = {}
            for kv in a.field:
                k, _, v = kv.partition("=")
                fields[k.strip()] = json.loads(v) if v.strip() else None
            done = [store.set_fields(r, fields, by=by, why=a.why) for r in a.refs]
        elif act == "add":
            if a.recheck and getattr(a, "recheck_intent", None) not in ("verify_landed", "ask_again"):
                sys.exit("✗ --recheck 要写 --recheck-intent verify_landed（只为核对裁定落没落）或 ask_again（请人再看，对账不自动关）")
            doc = {**({"note": a.note} if a.note else {}), **({"recheck": True, "recheck_intent": a.recheck_intent} if a.recheck else {})}
            if getattr(a, "recheck_origin", None):
                origin = str(a.recheck_origin).strip()
                if not P.RECHECK_ORIGIN_RE.fullmatch(origin):
                    sys.exit(f"✗ --recheck-origin {origin!r} 不合法：须匹配 ^[a-z0-9_]{{1,64}}$")
                doc["recheck_origin"] = origin
            if a.reason:                          # GUJI-788：手挂的待审单必须带原因，不留 unknown（GM2 12-11）
                if str(a.reason).strip() == "recheck":
                    sys.exit("✗ --reason recheck 已废弃：复审请用 --recheck --recheck-intent <verify_landed|ask_again> --recheck-origin <来源> [--reason <真实原因>]")
                from .review.pending_reason import PendingReason
                try:
                    doc["pending_reason"] = PendingReason(a.reason).value
                except ValueError:
                    sys.exit(f"✗ --reason {a.reason} 不是待审原因名（见 guji_manager/review/pending_reasons.yaml）")
            if "pending_reason" not in doc and not a.recheck and not a.allow_unknown:
                sys.exit("✗ 手挂待审单要带原因：--recheck（复审）或 --reason <原因名>（如 ref_ocr_diff、lib_unrecognized）；"
                         "确实说不清才加 --allow-unknown（会落 unknown，报表里算 bug）")
            if "pending_reason" not in doc and (not a.recheck or a.allow_unknown):
                if not (getattr(a, "unknown_why", None) or "").strip():
                    sys.exit("✗ --allow-unknown 要同时给 --unknown-why \"为什么说不清原因\"（理由进 pending_reason_detail；12-23 殿本攒了 64 张 unknown，以后要带理由）")
                doc["pending_reason"] = "unknown"
                doc["pending_reason_detail"] = "手挂说不清：" + a.unknown_why.strip()
                print(f"⚠ 本次 {len(a.refs)} 张待审卡以 unknown 挂上（理由：{a.unknown_why.strip()}）——请尽快归到已有原因", file=sys.stderr)
            manual = _manual_cands(a)
            if manual:
                doc["cands"] = manual
            per_cell = _per_cell(a)
            us = _add_us(a)
            check_expect_u(a.refs, us, getattr(a, "expect_u", None), getattr(a, "from_void", False))
            from .review import submit_guard as SG
            _refused = SG.why_blocked(getattr(a, "book_text", None), text_id, chapter, a.refs, us, P.norm_cell)
            if _refused and not _waive.on(SG.WAIVE):
                sys.exit(f"✗ 这些卡挂上去网站也交不上（和网站提交校验同一规则）：{'；'.join(_refused[:8])}{' …共%d格' % len(_refused) if len(_refused) > 8 else ''}。"
                         f"书文这页没按现行身份账换包就先换包（swap／land-text），卡格号写错就换对的格号；确要先挂：--waive {SG.WAIVE}=<理由> --ticket <号>")
            was_out = {r["id"] for r in store.by_state("withdrawn")}
            human_now = _human_for_reopen(a, ws, store, us)
            prior = _prior_answers(a, ws, store, us)
            _blocked = _reopen_blocked(a, us, prior)
            if _blocked:
                sys.exit(_blocked)
            _plain_ans, _plain_ai = ({}, set()) if doc.get("recheck") else _plain_add_settled(a, ws, us)
            _hid = [r for r in a.refs if us.get(P.norm_cell(r)) in _plain_ans]
            if _hid:
                sys.exit(f"✗ 这些格已有人答过，普通卡开了网站也不显示（读口把有落定决定的普通卡藏起）：{'；'.join(_hid[:8])}{' …共%d格' % len(_hid) if len(_hid) > 8 else ''}。"
                         "有新依据要再问：--recheck --recheck-intent ask_again --reopen-reason \"为什么现在要再问\"；没有就别开。")
            if a.recheck and not doc.get("pending_reason"):      # 复审也要带原因：没给 --reason 时只有旧条目带着原因才放过（GM 12-29：三史九千多张复审卡原因是空的）
                lack = [r for r in a.refs if not _prior_reason(store, r, us.get(P.norm_cell(r)))]
                if lack:
                    sys.exit(f"✗ 这些复审卡没有原因可沿用：{'；'.join(lack[:8])}{' …共%d格' % len(lack) if len(lack) > 8 else ''}。"
                             "给 --reason <原因名>；确实说不清：--allow-unknown --unknown-why \"为什么\"")
            done = []
            no_alt = []
            for r in a.refs:
                d = {**doc, **per_cell.get(P.norm_cell(r), {})}
                if d.get("pending_reason") in (None, "unknown") and not a.reason:     # 旧条目带着真原因就沿用，别盖成 unknown
                    _pr = _prior_reason(store, r, us.get(P.norm_cell(r)))
                    if _pr:
                        d["pending_reason"] = _pr
                        d.pop("pending_reason_detail", None)
                _old = [x for x in store.items.values() if x["cell"] == P.norm_cell(r) and x["state"] in ("resolved", "closed")]
                if _old and not d.get("recheck"):      # 同格有过落定决定：普通卡网站不显示，重开必须标复审（Web 12-24 16:00Z）
                    d["recheck"] = True
                    d["recheck_intent"] = d.get("recheck_intent") or "ask_again"
                    print(f"ⓘ {r} 同格有过落定的旧条目，自动标复审（ask_again），网站才会显示", file=sys.stderr)
                if not d.get("recheck") and us.get(P.norm_cell(r)) in _plain_ai:      # 只有旧 AI 级落定：普通卡网站不显示，自动标复审（12-27，进 0.8.198）
                    d["recheck"] = True
                    d["recheck_intent"] = d.get("recheck_intent") or "ask_again"
                    print(f"ⓘ {r} 同格有 AI 级的旧落定决定，普通卡网站不显示，自动标复审（ask_again）", file=sys.stderr)
                _pa = prior.get(us.get(P.norm_cell(r)))
                if _pa and getattr(a, "reopen_reason", None):          # 卡面写明已答和重开理由（GM4 12-27）
                    d["reopen_prior"] = {"kind": _pa.get("kind"), "value": _pa.get("value"), "ts": _pa.get("ts"), "reason": a.reopen_reason.strip()}
                    d["note"] = f"您已答过{_prior_label(_pa)}，现因：{a.reopen_reason.strip()}，请复看" + (f"｜{d['note']}" if d.get("note") else "")
                alt = _alt_from_products(ws, a.book, r, u=us.get(P.norm_cell(r))) if getattr(a, "book", None) and ws else None
                if alt:
                    d["alt"] = alt
                else:
                    no_alt.append(r)
                done.append(store.add(r, d, by=by, why=a.why, src=a.src or f"human:{by or '?'}", u=us.get(P.norm_cell(r)),
                                      reopen=True, reopen_reason=getattr(a, "reopen_reason", None) or None))
            if no_alt:
                print(f"⚠ {' '.join(no_alt[:5])}{' …' if len(no_alt) > 5 else ''} 没出 alt（本机没有 products/{a.book}/glyph_match 这页）：卡上只有现字，"
                      f"先 guji products pack fetch {a.book} 再重开，或 land 时由 audit alt 补", file=sys.stderr)
            if not a.dry_run:
                _frame_added(a, ws, store, done, us, by)
            auto = [x for x in done if not per_cell.get(P.norm_cell(x["cell"]), {}).get("cands")]     # 带手工候选的不现算
            if manual and not a.dry_run:
                print(f"ⓘ 手工候选字 {''.join(c['c'] for c in manual['list'])}（{manual['by']}）；不再现算自动候选")
            elif not getattr(a, "no_cands", False) and not a.dry_run:
                _attach_cands_to_added(a, store, auto, by, human_now)
                _warn_cands_missing(a, store, auto)
            elif getattr(a, "no_cands", False) and not a.dry_run:
                print("⚠ --no-cands：这批新开卡没有候选字，推库闸会拒推；之后务必 guji pending cands " + str(getattr(a, "book", "<册>")), file=sys.stderr)
            for r in done:                    # 同格复用旧 id（ZM 12-04）：说清楚是重开了已撤的那条，不是新开
                if r["id"] in was_out:
                    print(f"ℹ {r['cell']} 原有已撤条目 {r['id']}，已重开（沿用旧 id）")
        elif act == "resolve":
            if a.resolved_level == "ai" and not (a.event and str(a.why or "").startswith("AI 放行")):
                raise SystemExit("✗ --resolved-level ai 要同时给 --event <裁定事件 id> 和以「AI 放行」开头的 --why")
            from . import land_stop as _ls
            _held = []
            for r in a.refs:                  # 停落名单（换图页 u 绑错，CV0 12-25）：名单页上的格不关卡（关卡＝按 u 认定已落）
                _it = store._one(r)
                _pp = str(_it.get("cell") or "").split(":")
                try:
                    _pg = int(_pp[1] if len(_pp) >= 4 else _pp[0])     # 带册号的 4 段格号：页是第二段
                except ValueError:
                    _pg = None
                _w = _ls.check(text_id, chapter.lstrip("0") or "0", _pg, _it.get("u"))
                if _w:
                    _held.append(f"{_it.get('cell')}：{_w}")
            if _held:
                raise SystemExit(_held_message(_held))
            _bb = None if getattr(a, "close_kind", None) else _blank_resolve_block(a, ws, text_id, chapter, [store._one(r) for r in a.refs])      # 非裁定关不要求有人确认缺字
            if _bb:
                raise SystemExit("✗ 书文里这些格仍是 □，又没有人确认缺字（认不出／坏字／无字／非字／图），不许关卡（12-25 三史 8,000 多张卡就这样被关、□ 留在书文里，GM2 12-27）：\n  "
                                 + "\n  ".join(_bb[:10]) + (f"\n  …共 {len(_bb)} 格" if len(_bb) > 10 else "")
                                 + "\n  要关：先把裁定字落进书文；确是缺字就先请人在网站上选「认不出／无字」。")
            if getattr(a, "close_kind", None):
                from .review import settle_sync as _SS
                if not (a.why or "").strip():
                    raise SystemExit("✗ --close-kind 要 --why 写明说明")
                _keep = store._one(a.keep_card) if getattr(a, "keep_card", None) else None
                _hh = None
                _hb = None
                if a.close_kind in ("self_withdrawn", "duplicate", "misplaced"):
                    _chk = _SS.close_basis_checker(ws, data, text_id, chapter, store)
                    if _chk is None and a.close_kind != "self_withdrawn":
                        raise SystemExit("✗ 关卡依据读不到（中心库／登记表／书文），重复／挂错格卡不关；稍后再试")
                    _hh = _chk.human if _chk else None
                    _hb = _chk if _chk else None
                _bad = []
                for r in a.refs:
                    _it = store._one(r)
                    _w = _SS.nonruling_close_check(a.close_kind, _it, store, keep=_keep, text_id=text_id, chapter=chapter, data=data, by=os.environ.get("GUJI_ACTOR", ""), has_human=_hh, has_basis=_hb)
                    if _w:
                        _bad.append(f"{_it.get('cell')}：{_w}")
                if _bad:
                    raise SystemExit("✗ 非裁定关卡核不过：\n  " + "\n  ".join(_bad[:10]))
                _lab = _SS.NONRULING_KINDS[a.close_kind]
                done = []
                for r in a.refs:
                    _it = store._one(r)
                    done.append(store.put(_it, op="resolve", by=by, state="resolved", why=f"非裁定关（{_lab}）：{a.why}" + (f"；留 {_keep['id']}" if _keep else ""),
                                          doc={**(_it.get("doc") or {}), "review": "nonruling", "close_kind": a.close_kind}))
                print(f"ⓘ 非裁定关（{_lab}）{len(done)} 张，不算已裁定，单独计数")
            else:
                from .review.settle_sync import named_close_filter            # 手工点名关也走统一依据判断（GM4 #25）；点名只多一份名单，不免依据
                _ids = [store._one(r)["id"] for r in a.refs]
                _nf = named_close_filter(ws, data, text_id, chapter, store, _ids)
                if _nf is None:
                    raise SystemExit("✗ 关卡依据读不到（中心库／登记表／书文），不关；稍后再试")
                if _nf[1]:
                    raise SystemExit("✗ 这些条目没有合格依据，不许关（只认本人单点裁定且字已落进书文、AI 级要第二依据、暂缓批不关）：\n  "
                                     + "\n  ".join(f"{store.items[i].get('cell')}：{c}" for i, c in list(_nf[1].items())[:10])
                                     + "\n  正当的非裁定关（重复卡／格已不存在／挂错格／撤回自己挂的卡）用 --close-kind。")
                done = [store.resolve(r, by=by, event=a.event, why=a.why, level=a.resolved_level) for r in a.refs]
        else:
            raise AssertionError(act)
    except (KeyError, ValueError) as e:
        sys.exit(f"✗ {e.args[0] if e.args else e}")
    for r in done:
        print(_brief(r))
    if a.dry_run:
        print("（--dry-run，没写）")
        return 0
    store.save()
    _publish(a, ws, chapter, data)
    return 0


_MISSING_KINDS = ("unrec", "damaged", "nochar_ack", "not_a_char", "figure")


def _blank_resolve_block(a, ws, text_id: str, chapter: str, items: list[dict]) -> list[str]:
    """关卡前核：书文该格仍是 □（非图／unk），且没有用户或编辑确认缺字（认不出／坏字／无字／非字／图）→ 拦（12-27 总管令）。
    读不到书文＝提示、不拦（对账那条路读不到会整步跳过，这里是人工命令，不让它因读不到而卡死）；读不到中心库＝按没人确认算（宁拦勿放）。"""
    blank = _blank_cells_in_book_text(getattr(a, "book_text", None), text_id, chapter)
    if not blank:
        return []
    hit = [it for it in items if it.get("cell") in blank or P.norm_cell(it.get("cell") or "") in blank]
    if not hit:
        return []
    sure: set = set()
    try:
        from ._cv import central_marker, workspace_root
        from .review.answers import central_wsid
        from .char_track import _http_query
        from .review.answers import answers_by_u
        wsid = central_wsid(ws, marker=central_marker, root_fn=workspace_root)
        us = sorted({int(it["u"]) for it in hit if it.get("u") is not None})
        if wsid and us:
            got = answers_by_u(wsid, getattr(a, "book", None) or chapter, us, lambda sql: _http_query(sql, []))
            for u, d in got.items():
                if any((d.get(k) or {}).get("kind") in _MISSING_KINDS for k in ("owner", "human")):
                    sure.add(u)
    except Exception as e:  # noqa: BLE001
        print(f"⚠ 读不到有没有人确认缺字（{type(e).__name__}: {str(e)[:80]}）：按没人确认处理", file=sys.stderr)
    return [f"{it.get('cell')}（{it.get('id')}）" for it in hit if it.get("u") not in sure]


def _held_message(held: list[str]) -> str:
    """关卡被停落名单闸拦下的提示。「格在名单里」和「名单读不到」是两回事（12-27 汉书线 gh 没权限取不到名单，却被告知要撤名单行）：
    前者要页核过、名单行撤掉才能关；后者什么也别撤，换到能读 manager dev 名单的环境（gh 对 open-guji/guji-manager 有读权限）再关。读不到仍然拦。"""
    listed = [h for h in held if "在停落名单" in h]
    unread = [h for h in held if h not in listed]
    parts = []
    if listed:
        parts.append("✗ 这些格在停落名单里，卡不关（页核过、名单行撤掉后再关）：" + "；".join(listed[:10]))
    if unread:
        parts.append("✗ 停落名单没读到，所以这些卡不关（宁缺勿盖；不是说它们在名单里，**不要去撤名单行**）：" + "；".join(unread[:10])
                     + "。换到 gh 能读 open-guji/guji-manager 的环境重跑（或设好 GUJI_LAND_STOP_DIR 指向最新名单目录）。")
    return "\n".join(parts)


def _readers(a, store, ws, chapter, data, text_id, by) -> int:
    """读者改字意见 → 条目（review/reader_items.py）。意见池读数据目录 feedback/lists/opinions/<书>/。"""
    from .opinions.store import open_store
    from .opinions.ingest import vol3
    from .review import reader_items as R
    pool = open_store(text_id, root=Path(data) / "feedback" / "lists" / "opinions")
    want = vol3(chapter)
    ops = [o for o in pool.opinions.values() if o.vol == want]
    res = R.sync(store, ops, pool.statuses(), by=by, dry_run=a.dry_run)
    print(f"{text_id}/{chapter}：读者改字意见 {len(ops)} 条 → 开 {len(res['开'])}、并 {len(res['并'])}、不变 {res['不变']}、跳过 {len(res['跳过'])}")
    for k in ("开", "并", "跳过"):
        for x in res[k]:
            print(f"  {k}\t{x}")
    if a.dry_run:
        print("（--dry-run，没写）")
        return 0
    if store.save():
        _publish(a, ws, chapter, data)
    return 0


COMMANDS = {"pending": (add_parser, cmd_pending)}
