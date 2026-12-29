"""`guji cellvotes`：网站精校页投票 → 人裁事件（M10 精校，2026-10-21）。逻辑在 `feedback/web_votes.py`。

    guji cellvotes draft vol04 --site-book 96mid1ogzk --chapter 004 --items --cord <book-text>/…/default/004.cord.json \
        --out <目录> -w <工作区>                   # 只读：出 drafts.jsonl（可写的）、held.tsv（挂起的）、report.md
                                                  # 另出 recheck.tsv：挂起里回网站再看的格（推翻旧裁、意见不一致、
                                                  # 说无字又给字、格位变了），交 republish.py prep --recheck
    guji cellvotes migrate vol04 --cells <old_new_cells/vol04.tsv[.gz]> --source-rev <新页表rev> --out <目录> -w <工作区>
                                                  # 换图源迁票（GUJI-748）：只读，按格级对照表把每格最新人裁（和给了 --rev 的票）
                                                  # 迁到新格，出 events.jsonl／votes.jsonl／pending.tsv（没迁的）／report.md
    guji cellvotes rebase vol05 --book-id 96mid1ogzk --source-rev 4 --out <目录> -w <工作区>
                                                  # 换图源（页号格号不变，只换像素）后的人裁事件换算：只读，锚里的框按页表 from_rev.H
                                                  # 换到新页、source_rev 改成新页表 rev，出 events.jsonl（id 加 ~r）／pending.tsv／report.md
    guji cellvotes write vol04 <目录> --batch H-web-vol04-2026-10-20 --reviewer Sheldon -w <工作区>
                                                  # 写进数据目录（锚按现行产物算）并消费；推库另跑 guji db sync

先 `guji db pull -w <工作区>`（票、人裁都从数据目录读），再把涉及的页跑到 seed_admit（锚要用现行产物）。
票缺省读中心库网站收件箱 web_inbox（`--from-inbox`，`GET /v1/web/inbox`，D1 是网站票的真源；令牌用中心库读令牌 GUJI_DATA_TOKEN 等，
不用网站令牌）。离线用 `--from <文件>`（jsonl，或管理读接口原样存下的 JSON）。网站 KV 已不再写入，`--from-kv`、`GUJI_VOTES_FROM=kv`
2026-11-29 退役（给了报错）。

`--cord` 是**出单那一版**的 book-text 格框（rev 对应的文本版本，如 004-r3 ↔ 004 0.2.2）。拿它和现行
cell_shrink 的框比，对不上的格挂起，不写——现行 cv 重切过的列，旧格号已经不是读者看到的那个字。
不给 `--cord` 就要显式 `--no-box-check`（自己担保产物没重切过）。

**`--pack <标签>`（GUJI-730 P1-1）**：出单时 `republish.py push --sync` 把那一版产物存成包 `rev-<rev>`。
draft 给 `--pack rev-004-r6`，就取回这个包当产物根（缓存在 `<产物根>/../_packs/<标签>/`），锚和格位都按出单版算，
不用重跑、格号也不会漂；`--cord` 可省。草稿 meta 记下产物根，write 自动用同一份。

**按条目读票（现行，sheldon 11-10 起；2026-11-29 起是唯一的读法）**：网站按条目记的票（收件箱 `cr:i:`，或离线快照
`feedback/lists/web/<site-book>/items.jsonl`）。每票按条目 id 换成条目**现在**的格号，其余同上——换单不丢票。
`--chapter` 给章号（没有整张单了，`--rev` 只是个标签串、也能用来推章号）；`--pack` 给现行单的产物包。write 时这些条目标 `resolved`（记事件 id）。
按单版记的旧票（`cr:<rev>:…`）的读法 2026-11-29 删了：旧票 986 张已逐张核对，21 张未落地的认定作废（`u_void` 记档），票本身只读留在库里。
`--from <文件>` 不给 `--items` 时仍读文件里按格号记的票（离线用）。
"""
from __future__ import annotations
from .products_io import RULING_STEP

import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path

DEFAULT_SOURCE = "网站精校意见"


def _print(s: str = "") -> None:
    sys.stdout.write(s + "\n")


def _chap(args) -> str:
    """章号：``--chapter``（没有整张单后的写法），或旧写法 ``--rev 004-r3`` 的前半。"""
    return str(args.chapter) if getattr(args, "chapter", None) else str(args.rev).split("-r")[0]


def _item_votes(args) -> tuple[list[dict], str]:
    """按条目记的票 → 按现行格号记的票（a＝条目现在的格号，rev＝--rev）。条目找不到的丢掉（计数）。"""
    from ._cv import feedback_root
    from ._cv import load_votes
    from .review import pending_items as P
    if _live(args):
        raw, where = _live_items(args), _live_where(args, items=True)
    else:
        p = Path(args.from_file) if args.from_file else feedback_root() / "lists" / "web" / args.site_book / "items.jsonl"
        if not p.exists():
            raise SystemExit(f"没有 {p}（先 guji db pull；票刚投、还没同步就用 --from-inbox）")
        raw, where = load_votes(p), str(p)
    chap = _chap(args)
    store = P.ItemStore.open(feedback_root().parent, args.site_book, chap)
    out, lost = [], 0
    mine = [v for v in raw if str(v.get("vol") or "").zfill(3) == chap.zfill(3)]
    args._n_item_raw, args._item_lost = len(mine), 0      # --allow-empty 要核：这一章条目票原始条数
    for v in mine:
        it = store.items.get(v.get("item") or "")
        if it is None:
            lost += 1
            continue
        out.append({**v, "a": it["cell"], "rev": args.rev, "item": it["id"],
                    "vote_rev": v.get("rev") or args.rev, "vote_a": v.get("a") or it["cell"]})
    args._item_lost = lost
    rw = _released_wrong_votes(args, chap) if _live(args) else []
    ud = _unk_desc_votes(args, chap) if _live(args) else []
    out += rw + ud
    args._n_item_raw += len(rw) + len(ud)
    where += f"；放行不一致票 {len(rw)} 条" if rw else ""
    where += f"；补描述票 {len(ud)} 条" if ud else ""
    return out, f"{where}：条目票 {len(out)} 条" + (f"（{lost} 条找不到条目，丢掉）" if lost else "")


def _live(args) -> bool:
    """当场读全网站票：中心库 web_inbox（``--from-inbox``，缺省；D1 是网站票的真源）。网站 KV 已不再写入，``--from-kv`` 与
    ``GUJI_VOTES_FROM=kv`` 已退役（2026-11-29 清理），给了就报错，免得悄悄读别的来源。``--from 文件`` 读离线票文件，不算当场读。"""
    if getattr(args, "from_kv", False) or (os.environ.get("GUJI_VOTES_FROM") or "").strip().lower() == "kv":
        raise SystemExit("--from-kv／GUJI_VOTES_FROM=kv 已退役（网站不再写 KV）：票读中心库收件箱，用 --from-inbox（缺省）")
    if not getattr(args, "from_inbox", False) and not getattr(args, "from_file", None):
        args.from_inbox = True
    return bool(getattr(args, "from_inbox", False))


def _inbox_rows(args) -> list[dict]:
    """收件箱里本书的精校票（一次读全，缓存在 args 上；现行只读其中按条目的 ``cr:i:``，旧的按单版键本模块不读）。"""
    rows = getattr(args, "_inbox_rows", None)
    if rows is None:
        from .feedback import web_inbox as WI
        rows, seq = WI.fetch("cellreview", args.site_book, token_env=getattr(args, "inbox_token_env", None))
        args._inbox_rows, args._inbox_seq = rows, seq
    return rows


def _live_items(args) -> list[dict]:
    from .feedback import web_inbox as WI
    return WI.item_votes(_inbox_rows(args), args.site_book)


def _live_where(args, items: bool = True) -> str:
    return f"中心库网站收件箱 web_inbox（按条目，seq≤{getattr(args, '_inbox_seq', 0)}）"


def _votes(args) -> tuple[list[dict], str]:
    """票从哪来：``--from <文件>``（离线，没给 --items 时按文件里的格号票读）；否则一律按条目读（收件箱 ``cr:i:``，缺省；
    或 ``--items`` 配 ``--from`` 读条目票快照）。按单版的旧票（``cr:<rev>:``）的读法 2026-11-29 删了：旧票 986 张已逐张核对、
    21 张未落地的认定作废（u_void 记档），见 ai-team 审计报告。"""
    from ._cv import load_votes
    if args.from_file and not getattr(args, "items", False):
        return load_votes(Path(args.from_file)), f"文件 {args.from_file}"
    args.items = True
    return _item_votes(args)


# 核格位（``_box_checker``）与主产物根（``_MAIN_ROOT``）挪到了 feedback/web_votes.py（12-07 拆反指边：collect 不再
# import CLI 模块）；旧名留着。``_MAIN_ROOT`` 是同一个列表对象，``_use_pack`` 改它两边都看得到。
from .feedback.web_votes import MAIN_ROOT as _MAIN_ROOT  # noqa: E402
from .feedback.web_votes import blank_ink_ids as _blank_ink_ids  # noqa: E402,F401
from .feedback.web_votes import box_checker as _box_checker  # noqa: E402


def _use_pack(book: str, label: str) -> Path:
    """取回出单版产物包当产物根（已取过就复用），并设 GUJI_PRODUCTS_DIR，之后读产物、算锚都走它。"""
    from ._cv import products_root
    from ._cv import packs as PK
    pr = products_root()
    base = pr.parent.parent if pr.parent.name == "_packs" else pr.parent   # 已经指到某个包时，回到原产物根旁边
    root = base / "_packs" / label
    if pr.parent.name != "_packs":
        _MAIN_ROOT[0] = pr           # 出单版包只含重跑过的页；没重跑的页格位没变，核格位时退回这个主产物根
    if not (root / book).is_dir() or not any((root / book).iterdir()):
        info = PK.fetch_products(book, root, label=label, force=True)
        _print(f"已取出单版产物包 {info['name']} → {root}")
    os.environ["GUJI_PRODUCTS_DIR"] = str(root)
    return root


def _route(t, out: Path, rev: str) -> dict:
    """票按去向分流（A34 11-08）：text＝改文本批（□→字，走 1.x revise）；structure＝切分类（切坏无字、错位、破损、
    带备注的看不出），写成按页按列的清单交切分线（A22/A31）；exclude＝无字（排除名单）；recheck＝推翻旧裁回网站复审。
    人裁事件照常全写进中心库（切分线自己去库里按批次找），这里只给出人读的去向清单 route.md 与 structure.tsv。"""
    text, structure, exclude, held = [], [], [], []
    for d in t.drafts:
        v, pl = d.payload.get("v"), d.payload
        note = "；".join(x.get("note") or "" for x in d.votes if x.get("note"))
        shown = next((x.get("shown") for x in d.votes if x.get("shown")), "")
        if d.held:
            held.append((d.a, d.held))
        elif v == "confirm":
            text.append((d.a, pl.get("shape", "")))
        elif v == "seg_defect":
            if pl.get("shape"):
                text.append((d.a, pl["shape"]))
            structure.append((d.a, "切坏" + ("（字对，已入文本批）" if pl.get("shape") else "（无字）"), shown, note))
        elif v == "damaged":
            structure.append((d.a, "破损/无整页坐标", shown, note))
        elif v == "not_a_char":
            exclude.append(d.a)
        elif v == "nochar_ack":
            structure.append((d.a, "判无字人确认（结案、不写文本、不排除；2b 补空位钉候选）", shown, note))
    for a, why in t.skipped:
        if "看不出" in why:                    # 与已有人裁一致等跳过项不进清单（那是重跑 draft 时的幂等）
            structure.append((a, "看不出/错位：" + why, "", ""))
    from .opinions.schema import cell_key
    structure.sort(key=lambda r: cell_key(r[0]))
    with open(out / "structure.tsv", "w", encoding="utf-8") as f:
        f.write("页\t列\t格\t类\t页面显示字\t备注\n")
        for a, kind, shown, note in structure:
            pg, col, slot = a.split(":")
            f.write(f"{pg}\t{col}\t{slot}\t{kind}\t{shown}\t{note}\n")
    L = [f"# {rev} 票的去向", "", f"- 改文本批：{len(text)} 格（□→字，走 1.x revise 一批一 PR）",
         f"- 切分类清单：{len(structure)} 格（structure.tsv，按页按列；事件已写中心库，切分线按批次自取）",
         f"- 无字（排除名单，需 --include-none）：{len(exclude)} 格", f"- 挂起：{len(held)} 格", ""]
    pages: dict[str, list] = {}
    for a, kind, shown, note in structure:
        pages.setdefault(a.split(":")[0], []).append(f"{a} {kind}")
    if pages:
        L.append("## 切分类按页")
        for pg in sorted(pages, key=int):
            L.append(f"- 第 {pg} 页（{len(pages[pg])} 格）：" + "；".join(pages[pg]))
    (out / "route.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    return {"text": len(text), "structure": len(structure), "exclude": len(exclude), "held": len(held)}


def _confirm_empty(args, where: str) -> dict:
    """``--allow-empty``：这张单确实没人投（殿本 21–99 册旧单，ZM 11-18）。只认刚从网站读全的结果：
    必须 ``--from-inbox``（数据目录里的票文件可能是没同步的旧副本），按条目读到的这一章是 0 条，
    且没有「条目找不到」被丢掉的票。读接口失败会直接抛错，走不到这里，所以守卫防的读票断连不会被放过去。"""
    if not _live(args) or getattr(args, "from_file", None):
        raise SystemExit(f"读到 0 票（{where}）：--allow-empty 只认 --from-inbox 当场读全的结果，不认票文件")
    n_item = getattr(args, "_n_item_raw", None)
    if n_item is None:                                  # 没走过条目读（比如给了 --from 之外的路径）就补读一次
        _item_votes(args)
        n_item = getattr(args, "_n_item_raw", None)
    lost = getattr(args, "_item_lost", 0)
    if n_item or lost:
        raise SystemExit(f"读到 0 条可用票，但网站上按条目 {n_item or 0} 条"
                         f"（条目找不到 {lost} 条）：不是零票，别用 --allow-empty")
    at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _print(f"确认零票：{args.site_book} {args.rev} 按条目 0 条（{at} 从网站读全），照出空草稿")
    return {"by_item": 0, "read_at": at, "site": "web_inbox"}


HOLLOW = ("□", "〓")


def _hollow(ch) -> bool:
    """阙字／待定的占位（□、〓）：book-text 现格是占位、或读者当时看到的是占位时，「显示字≠现字」是正常的
    （待定格被人裁／机器补成字，或反过来），不能据此判格号错位（用户 11-23 经总管定）。两边都是实字且不同才挡。"""
    return ch in HOLLOW


def _load_old_sheet_discard(site_book: str | None) -> set[tuple]:
    """书线定了作废的旧单票：``<feedback>/lists/old_sheet_discard/<站上书 id>.tsv``，每行 现格、投票时格、投票时单、票（同 old_sheet.tsv 前四列，
    可带表头；其余列不看）。命中的旧单票不并入、不再列进 old_sheet.tsv（GM4 11-30，朱楓林集 43 条）。"""
    if not site_book:
        return set()
    try:
        from ._cv import feedback_root
        f = feedback_root() / "lists" / "old_sheet_discard" / f"{site_book}.tsv"
        out = set()
        for ln in f.read_text(encoding="utf-8").splitlines():
            c = ln.split("\t")
            if len(c) >= 4 and c[0] != "现格" and c[0].strip():
                out.add(tuple(x.strip() for x in c[:4]))
        return out
    except OSError:
        return set()


def _rw_rows(args) -> list[dict]:
    """收件箱里本书的 released_wrong 行（缓存在 args 上，与 ``_inbox_rows`` 同法）。"""
    rows = getattr(args, "_rw_rows", None)
    if rows is None:
        from .feedback import web_inbox as WI
        try:
            rows, _ = WI.fetch("released_wrong", args.site_book, token_env=getattr(args, "inbox_token_env", None))
        except SystemExit as e:
            # Worker 还没认 kind=released_wrong 时回 HTTP 400（12-04 殿本 21–25 册收单因此整条挂掉）：当没有这类票；别的错照抛
            if "HTTP 400" not in str(e):
                raise
            print("（Worker 暂不认 kind=released_wrong（HTTP 400），本趟按没有放行不一致票处理）")
            rows = []
        args._rw_rows = rows
    return rows


def _released_wrong_votes(args, chap: str) -> list[dict]:
    """网站「与 AI 放行不一致」票（web_inbox kind=released_wrong，无条目；Book 12-04 定稿字段表，Web PR#1000）：
    字段 book、vol、a、u、choice（char／ai_confirm_none／released_unsure）、chosen_char（给字时）、note、ts、voter。
    转成同条目票一样的票（带 u、``released_wrong``）：u 优先、a 与 u 不一致以 u 为准，u 对不上的拒收（triage 里挂起）。
    ``choice=none`` 一律不收（会删格），在 latest_votes 里丢弃计数。"""
    from .feedback import web_inbox as WI
    rows = _rw_rows(args)
    out = []
    for v in WI.by_value(rows):
        if str(v.get("book") or "") != str(args.site_book) or str(v.get("vol") or "").zfill(3) != chap.zfill(3):
            continue
        out.append({**{k: v.get(k) for k in ("u", "choice", "ts", "voter", "note", "a")},
                    "book": args.site_book, "rev": args.rev, "vote_rev": args.rev,
                    **({"char": v["chosen_char"]} if v.get("chosen_char") else {}),
                    "released_wrong": True})
    return out


def _unk_desc_votes(args, chap: str) -> list[dict]:
    """网站「补描述」卡的票（web_inbox kind=cellreview、键 ``ud:<书>:<册三位>:<u>:<voter>``、value.kind=unk_desc，无条目；Web #1022/#1023）：
    字段 book、vol、a、u、choice（unrec／figure／damaged）、unk（unrec 的部件描述）、alt（figure 的说明）、ts、voter。
    转成带 u 的票（``unk_desc``）：u 优先、u 对不上拒收（triage 里挂起）。unrec 在已有「无法识别」的格上是**更新描述**，不算与已有人裁一致。"""
    from .feedback import web_inbox as WI
    pre = f"ud:{args.site_book}:"
    out = []
    for r in WI.live_rows(_inbox_rows(args)):
        v = r.get("value") or {}
        if not str(r["key"]).startswith(pre) or v.get("kind") != "unk_desc":
            continue
        if str(v.get("vol") or "").zfill(3) != chap.zfill(3) or v.get("choice") not in ("unrec", "figure", "damaged"):
            continue
        out.append({**{k: v.get(k) for k in ("u", "choice", "ts", "voter", "note", "a", "unk", "alt")},
                    "book": args.site_book, "rev": args.rev, "vote_rev": args.rev, "unk_desc": True})
    return out


def _split_old_sheet(book: str, rev: str, raw: list[dict], human: dict, items: dict | None = None, shown_now: dict | None = None,
                     discard: set | None = None, same=None) -> tuple[list[dict], list[tuple]]:
    """条目票里投在旧单上的（``vote_rev`` 不是现行单 ``rev``）拿出来，**图没变的**并回现行票，**图变了的**不写。

    ZM 11-19（v0.4.68）：vol01 r9／r15／r16 单上投的票，格号是当年的切分；拿现行包同号格的框建锚写成新事件，
    88:1:12a 写成「領」（现格图是保）。当时一律挡下旧单票。GM4 11-23（用户定「永远是新结果覆盖旧的」）：条目 id 按图块
    指纹认，条目还在、没有 ``fp_changed``（图没换）、没被人工撤下，它就还是读者当年看的那块图，票的含义没变，按条目**现格**落
    （``items`` 给了才判；票上记 ``_old_rev``，报告里分开数）。仍挡下、交人看的（特殊需要分析）：条目 ``fp_changed``、
    人工撤下、条目找不到。旧单票遇到更新的人裁不再跳过，同格同人后到的覆盖先到的（``latest_votes``）。
    ``same``：比字用的同字判法（``charnorm.CharNorm.same``，按书码位表归一；殿本 19:114:3:3 妃／𡚱 12-03：页面显示字「妃」与现格「𡚱」
    只差码位，不能当「格号对不上」挡下）；不给按字面比。
    返回 (现行单的票＋并回的旧单票, [(现格, 投票时格, 投票时单, 票, 当年人裁事件或 None, 挡下原因)])。"""
    same = same or (lambda a, b: a == b)
    cur, old = [], []
    for v in raw:
        vr = v.get("vote_rev")
        if not vr or vr == rev:
            cur.append(v)
            continue
        it = (items or {}).get(v.get("item") or "")
        why = ""
        if items is None:
            why = "旧单票（没给条目表，不判）"
        elif it is None:
            why = "条目找不到"
        elif it.get("fp_changed"):
            why = "条目 fp_changed（图块变了，需人看）"
        elif it.get("state") == "withdrawn":
            why = "条目被人工撤下"
        elif v.get("vote_a") and v.get("vote_a") != it.get("cell"):
            # ZM 11-23（vol01 职名页 11-20 改号后旧单条目票落到邻格）：条目现格≠投票时的格，说明这之间改过格号，
            # 条目存的格号不一定是换好的；没有对照表换号就不落，列进报告
            why = f"条目格号变过（投票时 {v.get('vote_a')}→现 {it.get('cell')}），要按对照表换号，不自动落"
        elif shown_now is None:
            why = "没给现行 book-text 的字表（--char-json），格号核不了，旧单票不自动并入"
        elif not _hollow(shown_now.get(it.get("cell"))) and (
                not v.get("shown") or (not same(shown_now.get(it.get("cell")), v["shown"]) and not _hollow(v["shown"]))):
            # 页面显示字（读者当时看到的）必须等于 book-text 现格的字：格号改过（ZM 11-23 vol01 职名页）时对不上，不落
            why = f"页面显示字「{v.get('shown') or '无'}」≠book-text 现格字「{shown_now.get(it.get('cell')) or '无'}」，格号对不上"
        if not why:
            cur.append({**v, "_old_rev": vr})
            continue
        if why.startswith("页面显示字") and v.get("choice") == "char" and v.get("char") \
                and shown_now and same(shown_now.get(it.get("cell")), v["char"]):
            continue       # 票的字已经就是 book-text 现格的字：无事可落，也不用交人看（vol13/14 曰日、已巳 这类）
        e = human.get(f"{book}:{v.get('vote_a')}")
        tag = v.get("choice", "") + (("=" + v["char"]) if v.get("char") else "")
        if discard and (str(v.get("a")), str(v.get("vote_a")), str(vr), tag) in discard:
            continue       # 书线定了作废（old_sheet_discard），不挡下、不列报告
        old.append((v.get("a"), v.get("vote_a"), vr, tag, getattr(e, "id", None) if e is not None else None, why))
    return cur, old


def _bound_only(book: str, human: dict, votes: list[dict]) -> tuple[dict, list[tuple[str, str]]]:
    """``latest_human`` 里有票的格，只留在现行产物根（出单版包）上绑定有效、且就绑在这一格的人裁。

    ZM 11-19：vol02 75:7:11、vol18 33:4:7a／70:6:16 的旧人裁是迁移锚（``~q~r~r``），现行绑定不生效，格子照样上单待审；
    用户又投了同字，draft 判「与已有人裁一致」跳过，票就永远落不进去。绑不上的旧人裁在这里拿掉：同字票照写新事件
    （带新锚），推翻也不再算「推翻已有人裁」。只看有票的页（绑定按页缓存）。算不出绑定表时退回旧口径并醒目提示。
    返回 (过滤后的 human, [(格, 原因)])。"""
    from ._cv import bindings_usable, book_bindings
    pre = f"{book}:"
    voted = {v["a"] for v in votes if v.get("a")}
    cand = {k: e for k, e in human.items() if k.startswith(pre) and k[len(pre):] in voted}
    if not cand:
        return human, []
    pages = sorted({int(k[len(pre):].split(":")[0]) for k in cand})
    try:
        rows = book_bindings(book, pages=pages)
    except Exception as e:  # noqa: BLE001
        _print(f"⚠ 绑定表算不出来（{type(e).__name__}: {e}）：「与已有人裁一致」退回按格号判，迁移锚等没生效的旧人裁可能被误判一致；"
               f"先 guji db pull、确认产物根有 {book} 的 Step3 再重跑 draft")
        return human, []
    try:                                  # 定字人裁再按 seed_admit 的口径核（绑定之外还有撤库标记、被推翻、换图源 rev 不符）
        from ._cv import human_chars
        try:                              # 只重绑有票的几页（全书重绑 QTW 004 要 30 多分钟）；旧版 cv 没有 pages 参数就退回全书
            hc = human_chars(book, pages=pages)
        except TypeError:
            hc = human_chars(book)
    except Exception as e:  # noqa: BLE001
        _print(f"⚠ human_chars 算不出来（{type(e).__name__}: {e}）：只按绑定表核")
        hc = None
    from .charnorm import load_norm
    same = load_norm(book).same
    out, gone = dict(human), []
    for k, e in cand.items():
        r = rows.get(e.id)
        cell = bindings_usable(r, getattr(e, "ts", None))
        why = None
        if cell != k:
            why = f"{(r or {}).get('status', '无绑定')}" + (f"→{cell}" if cell else "")
        elif hc is not None and (e.payload or {}).get("shape") and (e.payload or {}).get("v") in ("confirm", "seg_defect"):
            got = hc.get(k)
            if got is None or not same(got, e.payload["shape"]):
                why = f"seed_admit 不采信（现行人裁字 {got or '无'}）"
        if why:
            out.pop(k)
            gone.append((k[len(pre):], why))
    return out, gone


def _ts_s(x) -> float:
    """票的 ts（网站毫秒时间戳）或事件的 ts（ISO 字符串）→ 秒。"""
    if isinstance(x, (int, float)):
        return x / 1000 if x > 1e11 else float(x)
    try:
        return dt.datetime.fromisoformat(str(x).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _yield_to_newer_human(book: str, votes: list[dict], human: dict) -> tuple[list[dict], list[tuple]]:
    """「按新的判定结果走」（用户 11-23）：票比这格现行人裁**早**（票的时间 < 人裁事件时间），票让位，不写、不推翻，
    只列进 ``stale_votes.tsv``（旧单上较早的票最常见）。票比人裁晚才照常走（一致跳过／推翻）。
    返回 (留下的票, [(格, 票, 票时间, 人裁事件, 人裁时间)])。

    ``human`` 里每格最后一条钉可能是 AI 钉（``latest_human`` 口径＝人裁＋AI 钉）；AI 钉比票新也**不**让位
    （confirm-ya-1128-a 的 AI 钉「柳」曾盖过更早的人裁票「栁」，落了 AI 字，12-04 修）。"""
    from .feedback.levels import counts_as_human
    keep, out = [], []
    for v in votes:
        e = human.get(f"{book}:{v['a']}")
        # 人裁>AI（用户 11-26，QTW 总览 12-04 定栁/柳是 bug）：只有更新的**人裁**才让位；比票新的 AI 钉不让位，票照常走（一致跳过／推翻）
        if e is not None and counts_as_human(e) and _ts_s(v.get("ts") or 0) < _ts_s(getattr(e, "ts", 0)):
            if v.get("choice") == "char" and v.get("char") and v["char"] == (getattr(e, "payload", None) or {}).get("shape"):
                continue                                  # 票的字就是现行人裁的字（多半是这票自己落的）：不冲突，不报
            tag = v.get("choice", "") + (("=" + v["char"]) if v.get("char") else "")
            out.append((v["a"], tag, str(v.get("ts")), getattr(e, "id", ""), str(getattr(e, "ts", ""))))
        else:
            keep.append(v)
    return keep, out


def cmd_draft(args) -> None:
    from ._cv import feedback_root
    from ._cv import EventLog
    from ._cv import latest_human, latest_votes, recheck_rows, triage
    pack_root = _use_pack(args.book, args.pack) if args.pack else None
    if not args.cord and not args.no_box_check and not pack_root:
        raise SystemExit("要给 --cord（出单那一版 book-text 的 <册>.cord.json）或 --pack（出单版产物包），或显式 --no-box-check")
    raw, where = _votes(args)
    human_all = latest_human(EventLog(feedback_root()).iter_all())
    item_tab = None
    if getattr(args, "items", False):
        from .review import pending_items as P
        item_tab = P.ItemStore.open(feedback_root().parent, args.site_book, _chap(args)).items
    shown_now = None
    if getattr(args, "char_json", None):
        from .swap.booktext import _chars
        shown_now = {a_: x.get("c") for a_, x in _chars(json.loads(Path(args.char_json).read_text(encoding="utf-8")))}
    from .charnorm import codepoints_of, load_norm
    try:                                   # 同 collect：直接读数据目录的码位表，cv 找不到册时别退成字面比
        _extra = codepoints_of(feedback_root().parent, args.book)
    except BaseException:  # noqa: BLE001  （读不到工作区会 SystemExit）
        _extra = {}
    raw, old = _split_old_sheet(args.book, args.rev, raw, human_all, item_tab, shown_now,
                                 _load_old_sheet_discard(getattr(args, "site_book", None)),
                                 same=load_norm(args.book, _extra).same)
    n_old_in = sum(1 for v in raw if v.get("_old_rev"))
    if n_old_in:
        _print(f"旧单上投的条目票 {n_old_in} 条：条目图没变，按条目现格并入（永远新结果覆盖旧的）")
    if old:
        _print(f"旧单上投的条目票 {len(old)} 条仍挡下（图变了／撤下／找不到条目，需人看，见 old_sheet.tsv）："
               + "；".join(sorted({o[5] for o in old})))
    empty_ok = None
    if not raw and old:
        empty_ok = {"only_old_sheet": len(old)}
    elif not raw:
        if not getattr(args, "allow_empty", False):
            raise SystemExit(f"读到 0 票（{where}）：核对 --rev／--site-book／--items，别拿空草稿往下走"
                             f"（确实没人投、要照换单：加 --from-inbox --allow-empty）")
        empty_ok = _confirm_empty(args, where)
    votes, dropped = latest_votes(raw, args.site_book, args.rev, u_any_rev=True)   # 带 u 的旧 rev 票也收（T2）
    from .feedback import landing_policy as LP
    policy = LP.get_policy(getattr(args, "policy", None))
    votes, waiting = LP.apply_policy(policy, votes, args.site_book)       # 落票策略：按审阅人身份决定自动落还是等多人（缺省 auto＝都落）
    if waiting:
        _print(f"落票策略 {policy.name}：{len(waiting)} 格没到门槛，不落（票留在收件箱，条目仍开着；见 waiting.tsv）")
    human = human_all
    human, unbound = _bound_only(args.book, human, votes) if not getattr(args, "no_bind_check", False) else (human, [])
    votes, stale = _yield_to_newer_human(args.book, votes, human)
    if stale:
        _print(f"票比现行人裁早 {len(stale)} 格：按新的判定结果走，票让位不写（见 stale_votes.tsv）")
    if unbound:
        _print(f"旧人裁在现行产物上没生效（绑定不是 valid／rebound 到本格）{len(unbound)} 格：不算「已有人裁」，这些格的票照写新事件"
               + "（" + "、".join(f"{a} {why}" for a, why in unbound[:8]) + ("…" if len(unbound) > 8 else "") + "）")
    try:                                      # 册名折叠名单：点名格的旧票不写事件（脉经 1:14:9:16b，12-23）；对所有书生效
        from . import fold_hold as _FH
        from .config_lint import data_dir as _dd
        _hold = _FH.load(_dd(None))
    except Exception:  # noqa: BLE001
        _hold = {}
    if _hold:
        _held = [v for v in votes if _FH.blocks(_hold, _FH.cell_key(args.book, str(v.get("a") or "")), v.get("ts"))]
        if _held:
            _print(f"册名折叠名单挡下旧票 {len(_held)} 张（不写事件）：" + "、".join(sorted({str(v.get('a')) for v in _held})[:8]))
            votes = [v for v in votes if v not in _held]
    check = _box_checker(args.book, Path(args.cord), args.tol) if args.cord else None
    from .charnorm import load_norm
    ai_exempt = None
    if getattr(args, "ai_exempt", None):
        if not str(getattr(args, "ai_exempt_basis", "") or "").strip():
            raise SystemExit("--ai-exempt 要配 --ai-exempt-basis（依据），并在 ai-team 豁免登记表登一行")
        ai_exempt = (args.ai_exempt, args.ai_exempt_basis)
    t = triage(votes, args.book, human, include_none=args.include_none, check=check,
               same=load_norm(args.book).same, ai_exempt=ai_exempt)
    # 整张单已撤，没有「投票时那张单」可读：待审原因一律 unknown
    for d in t.drafts:
        if d.payload:
            d.payload["pending_reason"] = "unknown"

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    source = f"{args.source}（{args.rev}）"
    with open(out / "drafts.jsonl", "w", encoding="utf-8") as f:
        for d in t.ready:
            f.write(json.dumps(d.row(source), ensure_ascii=False) + "\n")
    with open(out / "vote_ts.tsv", "w", encoding="utf-8") as f:       # 收单查“投票之后书文改过没有”用
        for d in t.ready:
            ts = max((_ts_s(v.get("ts") or 0) for v in d.votes), default=0)
            if ts:
                f.write(f"{d.a}\t{dt.datetime.fromtimestamp(ts, dt.timezone.utc):%Y-%m-%dT%H:%M:%SZ}\n")
    with open(out / "held.tsv", "w", encoding="utf-8") as f:
        f.write("格位\t拟写\t理由\t票\n")
        for d in t.held:
            f.write(f"{d.a}\t{json.dumps(d.payload, ensure_ascii=False)}\t{d.held}\t"
                    f"{'；'.join(v['choice'] + (('=' + v['char']) if v.get('char') else '') for v in d.votes)}\n")
    with open(out / "old_sheet.tsv", "w", encoding="utf-8") as f:
        f.write("现格\t投票时格\t投票时单\t票\t当年人裁\t挡下原因\n")
        for row in old:
            f.write("\t".join(x or "" for x in row) + "\n")
    with open(out / "stale_votes.tsv", "w", encoding="utf-8") as f:
        f.write("格位\t票\t票时间\t现行人裁\t人裁时间\n")
        for row in stale:
            f.write("\t".join(row) + "\n")
    with open(out / "waiting.tsv", "w", encoding="utf-8") as f:
        f.write("格位\t原因\t票\n")
        for a_, why, vs in waiting:
            f.write(f"{a_}\t{why}\t" + "；".join(f"{v.get('voter')}:{v.get('choice')}{('=' + v['char']) if v.get('char') else ''}" for v in vs) + "\n")
    rc = recheck_rows(t)
    with open(out / "recheck.tsv", "w", encoding="utf-8") as f:
        f.write("格位\t说明\t旧人裁\t旧人裁的字\t旧人裁时间\n")
        for r in rc:
            f.write("\t".join(r) + "\n")
    n_over = sum(1 for d in t.ready if d.payload.get("overrides"))
    meta = {"book": args.book, "site_book": args.site_book, "rev": args.rev, "votes_from": where,
            "recheck": len(rc), "overrides": n_over,
            "cord": str(args.cord) if args.cord else None, "pack": args.pack, "items": bool(getattr(args, "items", False)),
            "products_root": str(pack_root) if pack_root else None, "n_raw": len(raw), "n_votes": len(votes),
            "dropped": dropped, "old_sheet": len(old), "old_landed": n_old_in,
            "policy": policy.name, "waiting": len(waiting), "stale_votes": len(stale), "ready": len(t.ready), "held": len(t.held), "skipped": t.skipped,
            **({"empty_confirmed": empty_ok} if empty_ok else {})}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [f"# {args.book} 网页投票 → 事件草稿（{args.rev}）", "",
             f"- 票：{where}；原始 {len(raw)} 条，有效 {len(votes)} 条，丢弃 {dropped or 0}",
             f"- 格位核对：{('对 ' + str(args.cord)) if args.cord else ('产物即出单版包 ' + args.pack) if args.pack else '未核（--no-box-check）'}",
             f"- **可写 {len(t.ready)} 格**（drafts.jsonl，其中在复审单上有意推翻旧人裁 {n_over} 格），挂起 {len(t.held)} 格（held.tsv），"
             f"跳过 {len(t.skipped)} 格",
             f"- 挂起里回网站再看的 {len(rc)} 格（recheck.tsv，交 `republish.py prep --recheck`）", "",
             "| 格位 | 拟写 | 状态 |", "|---|---|---|"]
    for d in t.drafts:
        what = d.payload.get("shape") or d.payload.get("quality") or d.payload.get("reason") or ""
        lines.append(f"| {d.a} | {d.payload.get('v', '')} {what} | {d.held or '可写'} |")
    for a, why in t.skipped:
        lines.append(f"| {a} | — | 跳过：{why} |")
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _print(f"{where}：有效 {len(votes)} 条 → 可写 {len(t.ready)}（推翻旧裁 {n_over}）、挂起 {len(t.held)}"
           f"（回网站再看 {len(rc)}）、跳过 {len(t.skipped)}")
    for d in t.held:
        _print(f"  挂起 {d.a}：{d.held}")
    r = _route(t, out, args.rev)
    _print(f"去向：改文本 {r['text']}、切分类 {r['structure']}、无字 {r['exclude']}、挂起 {r['held']}")
    _print(f"→ {out}/drafts.jsonl、held.tsv、report.md、route.md、structure.tsv")


def _in_ai_session() -> bool:
    """当前进程是不是 AI 会话（Claude Code 会话会设 ``CLAUDECODE``／``CLAUDE_CODE_SESSION_ID``）。"""
    return bool(os.environ.get("CLAUDECODE") or os.environ.get("CLAUDE_CODE_SESSION_ID"))


def ai_voter_gate(meta: dict, rows: list[dict]) -> list[str]:
    """写票硬闸（2026-12-02，CV0／协调者定）：AI 会话从**离线票文件**（``--from``）写票时，投票人名必须带 ``-AI``，
    否则按命名约定会被记成人裁（史記 SJ-cmp-1201 26 条、SJ-wiki-1130 18 条就是这样进库的）。
    返回不合规行的格号；票来自中心库网站收件箱（真人在网站上投的）不查。"""
    if not _in_ai_session() or str(meta.get("votes_from") or "").startswith("中心库网站收件箱"):
        return []
    from .feedback.levels import is_ai_by
    bad = []
    for r in rows:
        bys = [b for b in str(r.get("by") or "").split("、") if b]
        if r.get("level") == "human" or not bys or not all(is_ai_by(b) for b in bys):
            bad.append(str(r.get("id") or "?"))
    return bad


from .decision_consume import drop_already_written, drop_unchanged_confirms  # noqa: E402


def _existing_decisions(book: str, confirms: bool = False) -> list[dict]:
    """中心库该册的决定行（读失败返回空＝不去重，宁可重写不漏写）。"""
    try:
        from pathlib import Path as _P
        from ._cv import workspace_id
        from .decisions_client import DecisionsClient
        ws = workspace_id(_P(os.environ.get("GUJI_WORKSPACE") or "."))
        dc = DecisionsClient()
        out = []
        for b in {book, book.lstrip("0") or book, book.zfill(2)}:
            out += [d for d in dc.iter(ws, book=b) if confirms or d.get("kind") != "confirm"]
        return out
    except BaseException as e:  # noqa: BLE001
        _print(f"⚠ 跨批去重读不到中心库决定（{type(e).__name__}）：不去重")
        return []


def cmd_write(args) -> None:
    from ._cv import batches_root, feedback_root, verdicts_root
    from ._cv import EventLog
    from ._cv import GoldStore
    from ._cv import ProductStore
    from ._cv import BatchStore
    from ._cv import write_events
    out = Path(args.dir)
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    if meta["book"] != args.book:
        raise SystemExit(f"草稿是 {meta['book']} 的，不是 {args.book}")
    if meta.get("products_root"):            # 草稿按出单版产物包算的，锚也要按它算
        os.environ["GUJI_PRODUCTS_DIR"] = meta["products_root"]
        _print(f"产物根：出单版包 {meta.get('pack')}（{meta['products_root']}）")
    rows = [json.loads(line) for line in (out / "drafts.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    skip = {k.strip() for k in os.environ.get("GUJI_CELLVOTES_SKIP_KEYS", "").split(",") if k.strip()}
    if skip:                                 # 临时跳过个别格（旧切分下的插入格票等，账里没有这一格会让整批写不进）；只丢这几张，其余照写
        kept = [r for r in rows if not any(str(r.get("id", "")) == k or str(r.get("id", "")).endswith(":" + k) for k in skip)]
        if len(kept) != len(rows):
            _print(f"（GUJI_CELLVOTES_SKIP_KEYS：跳过 {len(rows) - len(kept)} 格：{'、'.join(sorted(skip))}）")
        rows = kept
    if not rows:
        _print("没有可写的格")
        return
    if any((r.get("v") or (r.get("payload") or {}).get("v")) not in (None, "confirm") for r in rows):
        rows, dup = drop_already_written(args.book, rows, _existing_decisions(args.book))
        if dup:
            _print(f"（跨批去重：{len(dup)} 格的同类同字票中心库已有，不重写：{'、'.join(dup[:6])}{'…' if len(dup) > 6 else ''}）")
        if not rows:
            _print("没有可写的格（都已在库）")
            return
    if os.environ.get("GUJI_CELLVOTES_REWRITE_CONFIRM") != "1" and any(
            (r.get("v") or (r.get("payload") or {}).get("v")) == "confirm" for r in rows):
        ex = _existing_decisions(args.book, confirms=True)
        if ex:                                   # 读不到库就不去重（宁可重写）
            rows, dup = drop_unchanged_confirms(rows, ex)
            if dup:
                _print(f"（confirm 兜底去重：{len(dup)} 格中心库最新人裁已是同字，不重写：{'、'.join(dup[:6])}{'…' if len(dup) > 6 else ''}；"
                       "要带新锚重写设 GUJI_CELLVOTES_REWRITE_CONFIRM=1）")
            if not rows:
                _print("没有可写的格（都已在库）")
                return
    from .retired_env import reject as _reject_env
    _reject_env("GUJI_CELLVOTES_ALLOW_HUMAN_FILE", "用户亲手点选的票走 `guji decision from-artifact`；AI 自判的票把投票人写成 <名字>-AI")
    bad = ai_voter_gate(meta, rows)
    if bad:
        raise SystemExit(f"AI 会话从票文件写票，{len(bad)} 格的投票人名不带 -AI（会被记成人裁）：{'、'.join(bad[:10])}"
                         f"{' …' if len(bad) > 10 else ''}。AI 自判请把投票人写成 <名字>-AI（记 level=ai）；"
                         "用户亲手点选的票走 `guji decision from-artifact`。")
    if not getattr(args, "no_cache_check", False):
        _check_patch_cache(args.book, rows)
    # 幂等键：同一份草稿重跑 write 不重复写（控制台写入路径按 payload.request_id 判重）
    rid = "cellvotes-" + hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
    res = write_events(EventLog(feedback_root()), BatchStore(batches_root()), GoldStore(verdicts_root()),
                       ProductStore(None), batch=args.batch, step=RULING_STEP, unit="cell", kind="confirm",
                       events=rows, request_id=rid, consume=not args.no_consume, reviewer=args.reviewer)
    _print(json.dumps(res, ensure_ascii=False, indent=1))
    if args.no_consume and not res.get("duplicate"):
        _exclude_now(args.batch, rows)
    if meta.get("items") and not res.get("duplicate"):
        _resolve_items(meta, rows, res, args.reviewer or "")
    if not res.get("duplicate"):
        _print("已写进数据目录；推库：guji db sync -w <工作区>（写中心库前先报告、等点头）")


def _draft_pages(rows: list[dict]) -> list[int]:
    """草稿行 id 形如 `vol15:25:4:11a`（册:页:列:格），旧草稿可能不带册前缀（`25:4:11a`）；取页号，解析不了的跳过。"""
    out = set()
    for r in rows:
        parts = str(r.get("id") or "").split(":")
        pg = parts[1] if len(parts) == 4 else parts[0] if len(parts) == 3 else ""
        if pg.isdigit():
            out.add(int(pg))
    return sorted(out)


def _check_patch_cache(book: str, rows: list[dict]) -> None:
    """写人裁前核本地字块缓存是不是对着当前产物根切的（ZM 11-17 框架建议 2）。

    事件锚的内容指纹按本地 `char_patch` 缓存算；重切后换了产物根（出单版包）却没重建缓存，
    会**静默**写出指纹不符的锚（绑定 status=review，人裁不生效）。这里对草稿涉及的页跑
    `cache verify --fix`：有戳的页免查；查出错位就清掉这些页的缓存并拒写，提示先重建再写。
    引擎起不来（没有册配置、测试环境）只提示一句，不挡。"""
    pages = _draft_pages(rows)
    if not pages:
        return
    try:
        from ._cv import _engine, default_pipeline_id, load_book
        from .ops.cache_verify import verify_book
        eng = _engine(book, default_pipeline_id(load_book(book)), quiet=True)
        res = verify_book(eng, pages, fix=True, log=lambda *_: None)
    except Exception as e:                               # noqa: BLE001
        _print(f"（没核字块缓存：{type(e).__name__}: {e}；重切过的册写前请自己 `guji cache verify --book {book} --fix`）")
        return
    if res.get("bad_columns"):
        pg = ",".join(str(p) for p in res.get("bad_pages") or [])
        raise SystemExit(
            f"字块缓存与当前产物根对不上：{len(res.get('bad_pages') or [])} 页、{res['bad_columns']} 列（已清掉这些页的缓存）。\n"
            f"照这样写出的锚指纹会不符。先重建：guji cache warm --book {book} --pages {pg}（产物根同本次 write），"
            f"再重跑这条 write；确知无碍可加 --no-cache-check")


EXCLUDE_VS = ("figure", "unrec", "not_a_char", "damaged")


def _exclude_now(batch: str, rows: list[dict]) -> None:
    """`--no-consume` 也要把图形／无字／破损票写进排除名单（只跑 `crop_exclude` 一个消费者）。

    名单才是「不进库、不再出审查卡」的执行者：以前 `--no-consume` 连它一起跳过，图形票落了事件，
    格子下一轮照样回待审单，用户在网站上又标一遍（ZM 11-16，019 的 5 格图形）。金标、产物失效等
    其余消费者仍按 `--no-consume` 不跑。"""
    if not any(r.get("v") in EXCLUDE_VS for r in rows):
        return
    from ._cv import EventLog, feedback_root
    from .feedback.consumers import route_and_consume
    out = route_and_consume(EventLog(feedback_root()), batch, only={"crop_exclude"})
    n = sum(r.get("added", 0) for r in out.get("results", []))
    errs = [x for r in out.get("results", []) for x in r.get("errors") or []]
    _print(f"排除名单（图形／无字／破损）：新增 {n} 格" + (f"；出错 {errs[:3]}" if errs else ""))
    if errs:
        raise SystemExit("✗ 写排除名单出错（事件已落，补跑：guji events route <批次>）")


def _resolve_items(meta: dict, rows: list[dict], res: dict, by: str) -> None:
    """落了票的条目标 resolved（待审条目化），并重导整张单。"""
    from ._cv import feedback_root
    from .review import pending_items as P
    data = feedback_root().parent
    store = P.ItemStore.open(data, meta["site_book"], meta["rev"].split("-r")[0])
    def cell(r: dict) -> str:
        # 草稿行（``Draft.row``）只有 ``id``（``vol04:15:8:20``），没有 ``a``：11-19 前这里只认 ``a``，条目一条都没结（ZM 收单要手工 pending resolve）
        return r.get("a") or P.norm_cell(r.get("id") or "")

    ids = dict(zip([cell(r) for r in rows], res.get("ids") or [None] * len(rows)))
    n = 0
    import os as _os
    from .review.settle_sync import named_close_filter                   # 点名关也走统一依据判断（GM4 #25）
    _want = [h["id"] for r in rows if cell(r) for h in store.find(cell(r)) if h["state"] == "open"]
    _ws = _os.environ.get("GUJI_WORKSPACE")
    _nf = named_close_filter(_ws or ".", data, meta["site_book"], meta["rev"].split("-r")[0], store, _want) if _want else (set(), {})
    if _nf is None:
        _print("⚠ 落票后结案：依据读不到（没有工作区标记或库读不到），条目不关；补跑：guji pending resolve（同样要依据）")
        return
    _ok_named, _refused = _nf
    if _refused:
        _print(f"落票后结案：{len(_refused)} 格没有合格依据，条目不关（{'、'.join(sorted(set(_refused.values()))[:4])}）")
    for r in rows:
        if not cell(r):
            continue
        hit = [x for x in store.find(cell(r)) if x["state"] in ("open", "withdrawn")]
        if hit and hit[0]["id"] not in _ok_named:
            continue
        if hit:
            store.resolve(hit[0]["id"], by=by or "cellvotes", event=ids.get(cell(r)) or "", why=f"落票 {meta['rev']}")
            n += 1
    if n:
        store.save()
        _print(f"条目标已裁 {n} 条")


def cmd_migrate(args) -> None:
    """换图源迁票提案（逻辑在 `feedback/cell_migrate.py`）。只读：不写事件、不写库。"""
    from ._cv import feedback_root
    from ._cv import cell_migrate as M
    from ._cv import EventLog
    from ._cv import latest_votes
    miss = [k for k in ("cells", "source_rev", "out") if not getattr(args, k)]
    if miss:
        raise SystemExit("migrate 要 " + "、".join("--" + k.replace("_", "-") for k in miss))
    rows = M.load_table(args.cells)
    if args.events:
        from ._cv import Event
        events = [Event.model_validate_json(line) for f in args.events
                  for line in Path(f).read_text(encoding="utf-8").splitlines() if line.strip()]
        where = "、".join(args.events)
    else:
        events = [e for e in EventLog(feedback_root()).iter_all(raw=True)   # 迁移读旧页号的事件：不过页表 rev 判据
                  if e.target.key.startswith(args.book + ":")]
        where = f"数据目录 {feedback_root()}"
    bindings = json.loads(Path(args.bind).read_text(encoding="utf-8")) if args.bind else None
    res = M.migrate_events(events, rows, args.book, args.source_rev, min_iou=args.min_iou, bindings=bindings)
    if args.site_book and args.rev:
        raw, vwhere = _votes(args)
        votes, _ = latest_votes(raw, args.site_book, args.rev)
        M.migrate_votes(votes, rows, args.book, args.source_rev, min_iou=args.min_iou, new_rev=args.new_rev, result=res)
        where += f"；票 {vwhere}"
    M.write_report(res, Path(args.out), cells_path=str(args.cells), extra={"人裁来源": where})
    pe = sum(res.reasons("人裁").values())
    _print(f"人裁 {res.n_events_in} → 迁出 {len(res.events)}、合并 {res.n_merged}、没迁 {pe}；"
           f"票 {res.n_votes_in} → 迁出 {len(res.votes)}、没迁 {sum(res.reasons('票').values())}  → {args.out}/report.md")


def cmd_ledger(args) -> None:
    """换图页人裁出账：新旧两版页表里图变了的页，其上每条人裁都要有去处（迁到／回待审／作废），合计须等于原条数；对不上 exit 1。
    只读。先 `cellvotes migrate --out <目录>`，再 `cellvotes ledger vol04 --book-id <书> --old-rev A --source-rev B --report <目录>`。"""
    import re
    from ._cv import feedback_root
    from ._cv import EventLog
    from .datastore import sources as S
    from .feedback import page_ledger as L
    miss = [k for k in ("book_id", "old_rev", "source_rev") if not getattr(args, k)]
    if miss:
        raise SystemExit("ledger 要 " + "、".join("--" + k.replace("_", "-") for k in miss))
    m = re.fullmatch(r"vol(\d+)", args.book)
    if not m:
        raise SystemExit(f"ledger 的册 id 要像 vol05：{args.book}")
    vol, src = S.norm_vol(m[1]), S._client()
    old = S.read_table(src, args.book_id, vol, int(args.old_rev))
    new = S.read_table(src, args.book_id, vol, int(args.source_rev))
    changed = L.changed_pages(old, new)
    if args.events:
        events = [json.loads(line) for f in args.events for line in Path(f).read_text(encoding="utf-8").splitlines() if line.strip()]
    else:
        events = [e.model_dump(mode="json") for e in EventLog(feedback_root()).iter_all(raw=True)]
    hits = L.human_on_changed(events, args.book, changed)
    moved, pend = L.read_report(Path(args.report)) if args.report else (None, None)
    led = L.account(hits, moved, pend)
    msg = L.message(args.book, changed, led, bool(args.report))
    oth = L.others_on_changed(events, args.book, changed)
    if oth:
        msg += "；另有非人裁事件（不计入出账）：" + "、".join(f"{k} {n}" for k, n in sorted(oth.items()))
    if args.pins:
        pins = [json.loads(x) for x in Path(args.pins).read_text(encoding="utf-8").splitlines() if x.strip()]
        msg += f"；整列手钉落在换图页上 {L.pins_on_changed(pins, changed)} 条（按列号绑，换图后要整体改号）"
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        with open(out / "ledger.tsv", "w", encoding="utf-8") as f:
            f.write("事件id\t旧格键\t页\t去处\t锚特征\t理由\n")
            for r in led["rows"]:
                f.write(f"{r['id']}\t{r['key']}\t{r['page']}\t{r['dest']}\t{r['锚特征']}\t{r['理由']}\n")
        (out / "changed_pages.json").write_text(json.dumps(changed, ensure_ascii=False, indent=1), encoding="utf-8")
    _print(msg)
    if led["total"] and (not args.report or not led["ok"]):
        raise SystemExit(1)


def cmd_rebase(args) -> None:
    """换图源（页号格号不变）后的人裁事件换算提案（逻辑在 `feedback/source_rebase.py`）。只读：不写事件、不写库。"""
    import re
    from ._cv import feedback_root
    from ._cv import EventLog
    from .datastore import sources as S
    from .feedback import source_rebase as R
    miss = [k for k in ("book_id", "source_rev", "out") if not getattr(args, k)]
    if miss:
        raise SystemExit("rebase 要 " + "、".join("--" + k.replace("_", "-") for k in miss))
    m = re.fullmatch(r"vol(\d+)", args.book)
    if not m:
        raise SystemExit(f"rebase 的册 id 要像 vol05：{args.book}")
    vol, src = S.norm_vol(m[1]), S._client()
    if args.events:
        events = [json.loads(line) for f in args.events
                  for line in Path(f).read_text(encoding="utf-8").splitlines() if line.strip()]
        where = "、".join(args.events)
    else:
        events = [e.model_dump(mode="json") for e in EventLog(feedback_root()).iter_all(raw=True)]   # 读旧页号：不过页表 rev 闸
        where = f"数据目录 {feedback_root()}"

    def get_table(rev: int):
        try:
            return S.read_table(src, args.book_id, vol, rev)
        except FileNotFoundError:
            return None

    try:
        from ._cv import book_source_rev_compat
        compat = tuple(book_source_rev_compat(args.book))
    except (ImportError, AttributeError):      # cv 还没有 source_rev_compat（#2515 前）：没有兼容 rev
        compat = ()
    excl: tuple = ()
    if compat:
        try:
            from ._cv import book_source_rev_compat_exclude_pages
            excl = tuple(book_source_rev_compat_exclude_pages(args.book))
        except (ImportError, AttributeError):  # 有兼容 rev 却读不到排除页：宁可不认兼容（照常迁），不把排除页当已采信
            compat = ()
    res = R.rebase_events(events, args.book, int(args.source_rev), get_table, compat=compat, compat_exclude_pages=excl)
    R.write_report(res, Path(args.out), extra={"事件来源": where})
    _print(f"事件 {res.n_in} → 迁出 {len(res.events)}、不迁 {sum(res.skipped.values())}、待办 {len(res.pending)}  → {args.out}/report.md")


def add_parser(sub) -> None:
    p = sub.add_parser("cellvotes", help="网站精校页投票 → 人裁事件：draft（只读出草稿）| write（写入并消费）| migrate（换图源迁票提案，只读）| rebase（页号不变的换图源：人裁锚换算提案，只读）")
    p.add_argument("action", choices=["draft", "write", "migrate", "rebase", "ledger"])
    p.add_argument("book", help="cv 册 id，如 vol04")
    p.add_argument("dir", nargs="?", default=None, help="write：draft 的输出目录")
    p.add_argument("--site-book", help="draft：网站书 id，如 96mid1ogzk")
    p.add_argument("--chapter", default=None, help="draft：章号 NNN（按条目收票；缺省按 --rev 推）")
    p.add_argument("--rev", help="draft：标签串（如 004-r3 或 004-items）；整张单已撤，它只用来标「这一趟」和推章号，给了 --chapter 可不给")
    p.add_argument("--cord", default=None, help="draft：出单那一版 book-text 的 <册>.cord.json")
    p.add_argument("--policy", default=None, help="draft：落票策略（auto 缺省＝有会员或 AI 名的票就落、只有匿名票的格不落；quorum:N＝高等级一票即定、其余要 N 人同一结论；也读 GUJI_LANDING_POLICY）")
    p.add_argument("--char-json", default=None, help="draft --items：现行 book-text 的 <册>.char.json；旧单条目票并入前核「页面显示字＝现格字」（格号改过的对不上，不落）；不给则旧单票一律不并入")
    p.add_argument("--no-box-check", action="store_true", help="draft：不核格位（自己担保产物没重切过）")
    p.add_argument("--no-bind-check", action="store_true",
                   help="draft：「与已有人裁一致」不核旧人裁在现行产物上的绑定（缺省核：绑不上的旧人裁不算已有，票照写）")
    p.add_argument("--pack", default=None, help="draft：出单版产物包标签（republish 存的 rev-<rev>），取回当产物根，免重跑")
    p.add_argument("--tol", type=float, default=8.0, help="draft：格框容差（像素，缺省 8）")
    p.add_argument("--include-none", action="store_true", default=True, help="draft：「无字」也写（2026-11-10 起缺省就写，此项保留兼容）")
    p.add_argument("--no-none", dest="include_none", action="store_false", help="draft：「无字」票不写（挂起）")
    p.add_argument("--from", dest="from_file", default=None, help="draft：票从文件读")
    p.add_argument("--from-kv", action="store_true", help="（已退役，网站不再写 KV；给了报错）票读中心库收件箱用 --from-inbox")
    p.add_argument("--from-inbox", action="store_true",
                   help="draft：票读中心库网站收件箱 web_inbox（GET /v1/web/inbox；读令牌 GUJI_DATA_TOKEN 等）；缺省就是它")
    p.add_argument("--inbox-token-env", default=None, help="draft --from-inbox：读令牌的环境变量（缺省依次试 GUJI_DATA_TOKEN、_PROD、_READ）")
    p.add_argument("--allow-empty", action="store_true",
                   help="draft：确实没人投（0 票）也出空草稿，好照常换单；只认 --from-inbox 当场读全、按条目是 0 条")
    p.add_argument("--items", action="store_true", help="draft：读按条目记的票（换成条目现在的格号；--rev 给现行单）")
    p.add_argument("--ai-exempt", default=None, choices=["码位归一", "乱码修复"],
                   help="draft：投票人全是 AI 名的票缺省挂起（AI 来路要过放行闸，GM2 12-03）；只有不改字义的这两类可豁免照写")
    p.add_argument("--ai-exempt-basis", default=None, help="draft --ai-exempt：豁免依据（写进 payload.exempt_basis）")
    p.add_argument("--source", default=DEFAULT_SOURCE, help="draft：写进 payload.source 的来源说明")
    p.add_argument("--out", default=None, help="draft：输出目录")
    p.add_argument("--batch", default=None, help="write：批次名，如 H-web-vol04-2026-10-20")
    p.add_argument("--reviewer", default=None, help="write：裁决人（投票的人）")
    p.add_argument("--cells", default=None, help="migrate：格级对照表 old_new_cells/<册>.tsv（可 .gz）；旧格取出单那一版")
    p.add_argument("--events", action="append", default=None, help="migrate：旧人裁事件 jsonl（可重复）；缺省读数据目录")
    p.add_argument("--source-rev", default=None, help="migrate：新页表 rev，写进迁移事件 anchor.source_rev")
    p.add_argument("--bind", default=None, help="migrate：旧 main 上的现行绑定 JSON（{事件 id: {bound, status}}，"
                                                "`bindings.book_bindings` 的输出）；给了就按绑定格查表，没认上格的不迁")
    p.add_argument("--min-iou", type=float, default=0.5, help="migrate：IoU 门槛，低于它的不迁（缺省 0.5）")
    p.add_argument("--new-rev", default=None, help="migrate：迁出的票改写成这个待审单 rev（缺省不改）")
    p.add_argument("--book-id", default=None, help="rebase：网站书 id（页表在 R2 的 <书>/<册>/r<rev>.json），如 96mid1ogzk")
    p.add_argument("--old-rev", default=None, help="ledger：旧页表 rev（新的用 --source-rev）")
    p.add_argument("--pins", default=None, help="ledger：manual-cells 的 items.jsonl，单列落在换图页上的整列手钉条数")
    p.add_argument("--report", default=None, help="ledger：migrate --out 的输出目录（读 id_map.tsv、pending.tsv）；不给＝还没迁，有人裁就停")
    p.add_argument("--no-consume", action="store_true", help="write：只写不消费")
    p.add_argument("--no-cache-check", action="store_true",
                   help="write：不核本地字块缓存（缺省对草稿涉及的页跑 cache verify --fix，缓存与产物根对不上就拒写）")


def cmd_cellvotes(args) -> None:
    from .feedback.lenient_events import install as _skip_bad_events
    _skip_bad_events()                       # guji collect 设了 GUJI_EVENTS_SKIP_INVALID 才生效（读事件跳过坏行、记报告）
    if args.action == "draft":
        if getattr(args, "chapter", None) and not args.rev:
            args.rev = f"{args.chapter}-items"        # 整张单已撤：内部仍要一个标记串，用它认「这一趟按条目收」
        missing = [k for k in ("site_book", "rev", "out") if not getattr(args, k)]
        if missing:
            raise SystemExit("draft 要 " + "、".join("--" + k.replace("_", "-") for k in missing))
        cmd_draft(args)
    elif args.action == "migrate":
        cmd_migrate(args)
    elif args.action == "rebase":
        cmd_rebase(args)
    elif args.action == "ledger":
        cmd_ledger(args)
    else:
        if not args.dir or not args.batch or not args.reviewer:
            _print("错误：write 要 <目录> --batch --reviewer（缺：" + "、".join(
                n for n, v in (("<目录>", args.dir), ("--batch", args.batch), ("--reviewer", args.reviewer)) if not v) + "）")
            raise SystemExit(2)         # 非零退出码，脚本里别把一行用法当成功
        cmd_write(args)


#: 并进 `guji` 的子命令（同插件接口 `guji.commands`；cv 侧由 `cli_v2.MANAGER_CLI_MODULES` 登记，拆分 P1）
COMMANDS = {"cellvotes": (add_parser, cmd_cellvotes)}
