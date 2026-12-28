"""中心库定字人裁按 u 跟到 book-text 现格（land-web 与 collect 共用的取裁定函数；放底层模块、不引本包任何模块，免得 collect↔land_web 成环）。"""
from __future__ import annotations

import json
from pathlib import Path


def is_valid_human_row(r: dict, ballots: bool) -> bool:
    """这条决定行算不算「有效人裁」：普通册段文件里 level=human；三位册段（网站票）文件里被会员确认的读者票。
    land-web、collect、void_retire 共用这一条口径。"""
    if r.get("level") == "human":
        return True                    # 补记行（bf:…，level=human）也落在别的册名写法的文件里（001／03 类），不能只认读者票
    return bool(ballots and r.get("confirmed") and r.get("level") == "reader")


def spelling_files(data: Path, vol: str) -> list[tuple[Path, bool]]:
    """本册决定表文件：[(路径, 是不是别的册名写法)]。册名按数值认（03／003／3 同册），本册自己的写法排第一。
    别的写法里 level=human 的补记行和被会员确认的网站票都算（见 ``is_valid_human_row``）。"""
    d = Path(data) / "feedback" / "decisions"
    from .volkey import number_key
    want = number_key(vol) if str(vol).isdigit() else None
    out: list[tuple[Path, bool]] = []
    if (d / f"{vol}.jsonl").exists():
        out.append((d / f"{vol}.jsonl", False))
    if want is not None and d.is_dir():
        for f in sorted(d.glob("*.jsonl")):
            if f.stem != str(vol) and f.stem.isdigit() and number_key(f.stem) == want:
                out.append((f, True))
    return out


def iter_valid_human(data: Path, vol: str, exclude_ids=frozenset()):
    """逐条给出本册有效人裁行（confirm、值是单字、不在 exclude_ids）：先册段文件，再三位册段的已确认读者票。"""
    for f, ballots in spelling_files(data, vol):
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            v = r.get("value")
            if r.get("kind") == "confirm" and is_valid_human_row(r, ballots) and isinstance(v, str) and len(v) == 1 \
                    and r.get("id") not in exclude_ids:
                yield r


_MIXED: list | None = None


def _same_mixed_group(a: str, b: str) -> bool:
    """a、b 是不是同一混用字组（cv 登记，己已巳、日曰、千干、戌戍、土士、天夭…）。读不到登记时退回己已巳。"""
    global _MIXED
    if _MIXED is None:
        try:
            from ._cv import wenyi_groups
            _MIXED = [set(c) for c in wenyi_groups().values()]
        except Exception as e:  # noqa: BLE001
            import sys
            print(f"⚠ 读不到 cv 混用字组登记（{type(e).__name__}: {e}），reading 暂只认己已巳，其它混用组按 value 落——请查 cv 版本", file=sys.stderr)
            return a in "己已巳" and b in "己已巳"       # 不缓存，下一次再试
    return any(a in c and b in c for c in _MIXED)


def human_u_follow(data: Path, vol: str, char_doc: dict, same=None, exclude_ids=frozenset()) -> dict:
    """中心库定字人裁按 u 跟到 book-text 现格（u 不随切分变；``load_human`` 按格号读，改过切分的旧格读不到）。
    每个 u 取最新一条人裁（level=human 的 confirm，或三位册段文件里被会员确认的网站票，值是单字）。
    ``exclude_ids``：不算数的行 id（u_void 作废的事件；增量 decision pull 取不到中心库已硬删的行，本机旧行会留着，要 --full 才剔）。
    返回 {follow: {现格: 人裁字}（现文本字与人裁一致）, diff: [(现格, 人裁字, 现文本字)], lost: [(u, 裁时格号, 字)]（u 已不在现文本）,
    no_u: [(裁时格号, 字)]（人裁没带 u，只能按格号读）}。"""
    eq = same or (lambda p, q: p == q)
    best: dict[int, tuple[str, str, str]] = {}
    no_u: dict[str, tuple[str, str]] = {}
    for f, ballots in spelling_files(data, vol):
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            v = r.get("value")
            ok = is_valid_human_row(r, ballots)
            if r.get("kind") != "confirm" or not ok or not isinstance(v, str) or len(v) != 1 or r.get("id") in exclude_ids:
                continue
            ck = f"{vol}:{str(r.get('cell_key') or '').split(':', 1)[-1]}"
            rd = (r.get("extra") or {}).get("reading")
            if isinstance(rd, str) and len(rd) == 1 and rd != v and _same_mixed_group(v, rd):
                v = rd       # 所有混用字组同一段（12-27 由只认己已巳推广）；老事件「看着像 X、读作 Y」两栏：Y 才是人按上下文定的字（同 cv human_chars 口径）
            u, ts = r.get("u"), str(r.get("ts") or "")
            if isinstance(u, int) and u > 0:
                if u not in best or ts >= best[u][0]:
                    best[u] = (ts, v, ck)
            elif r.get("cell_key"):
                if ck not in no_u or ts >= no_u[ck][0]:
                    no_u[ck] = (ts, v)
    cur = {x.get("u"): (a, x.get("c")) for p_ in char_doc.get("pages", []) for col in p_.get("columns", []) for a, x in
           ((c["a"], c) for c in col.get("cells", [])) if x.get("u") is not None}
    follow, diff, lost = {}, [], []
    for u, (_, ch, ck) in sorted(best.items()):
        if u not in cur:
            lost.append((u, ck, ch))
            continue
        a, t = cur[u]
        (follow.__setitem__(a, ch) if eq(t, ch) else diff.append((a, ch, t)))
    return {"follow": follow, "diff": diff, "lost": lost, "no_u": sorted((k, v[1]) for k, v in no_u.items())}


def rehung_ok(evidence, decision_valid: bool, cause: str) -> bool:
    """撤因是「页表 rev／换切分」（stale）时，刻例已改挂到迁移副本（evidence.rebind_from）、且所挂事件在决定表里现行有效
    （人裁行，id 等于 evidence.event）→ 不算「已撤事件上仍记 human」。真撤（real）一律不算 ok：原事件被判错撤，副本也不可信。
    每日计数（tools/gm4_monitor）与 ops/void_retire 共用这一个判断（GM2 12-23，协调者定）。"""
    import json as _j
    if cause != "stale":
        return False
    if isinstance(evidence, str):
        try:
            evidence = _j.loads(evidence)
        except Exception:  # noqa: BLE001
            return False
    return bool((evidence or {}).get("rebind_from")) and bool(decision_valid)


#: 用户（本人／会员）投的「非字」票：切坏／认不出／残坏。AI 字在这类票之后不落，除非这页之后重切过（GM3 12-25，协调者定：所有 AI 落字路径同一判断）
NONCHAR_TICKET_KINDS = ("seg_defect", "unrec", "damaged")


BOX_TOL = 3     # 框四个数（x,y,w,h，像素）任一变化超过它才算框变了（KX 12-25：账里有新切分行≠框真的变了）


def _box_of_u(line: dict, u: int):
    """账行里这个 u 的框 [x,y,w,h]；行里没有这个 u（格作废／合并）返回 None。"""
    m = line.get("map") or {}
    bx = line.get("boxes") or {}
    for addr, uu in m.items():
        if uu == u:
            return bx.get(addr)
    return None


def ledger_recut_after(vol: str, page: int | None, ts: str, u: int | None = None) -> bool:
    """这一格在 ts 之后重切过。给了 u：比票时现行行与之后各行里**这个 u 的框**（任一数变化超过 BOX_TOL 像素，或这个 u 在之后某行没了＝重切；
    账里只多一行、框没变不算）。没给 u、或票时行里找不到这个 u 的框：退回比页的切分指纹。读不到账／页＝False（按没重切算，保守）。"""
    try:
        import importlib
        _ledger = importlib.import_module("guji_manager.cell_ref")._ledger
        lb = importlib.import_module("guji_manager.uid.ledger")
        led = _ledger(lb.ledger_book_name(str(vol)))
        if led is None or page is None:
            return False
        rows = [d for d in led.lines if int(d["page"]) == int(page) and not lb.is_view(d)]
        before = [d for d in rows if str(d.get("ts") or "") <= ts]
        after = [d for d in rows if str(d.get("ts") or "") > ts]
        if not after:
            return False
        if u is not None and before:
            b0 = _box_of_u(before[-1], int(u))
            if b0 is not None:
                for d in after:
                    b1 = _box_of_u(d, int(u))
                    if b1 is None or any(abs(float(x) - float(y)) > BOX_TOL for x, y in zip(b0, b1)):
                        return True
                return False
        base = str((before[-1] if before else {}).get("cells_sha") or "").split("+", 1)[0]
        return any(str(d.get("cells_sha") or "").split("+", 1)[0] != base for d in after)
    except Exception:  # noqa: BLE001
        return False


def nonchar_ticket_block(v: dict, nc_prior: dict, recut=None) -> str | None:
    """同 u 有用户切坏／认不出／残坏票、且票之后这一页没重切过：AI 字不落，留待审（只认字票的闸漏了这三种）。返回原因或 None。"""
    key = (v.get("_vol"), int(v["u"])) if isinstance(v.get("u"), int) else None
    u = int(v["u"]) if isinstance(v.get("u"), int) else None
    if recut is None:
        def recut(vol, page, ts):                       # noqa: E306
            return ledger_recut_after(vol, page, ts, u)
    for t in (nc_prior or {}).get(key) or ():
        if not recut(v.get("_vol"), t.get("page"), t.get("ts") or ""):
            return f"同 u 有用户「{t['kind']}」票（{str(t.get('ts') or '')[:10]}）且之后没有重切，AI 字不落，留待审"
    return None


def nonchar_tickets_local(data: Path, vol: str) -> dict[tuple, list]:
    """本机决定表里每个（册, u）的用户非字票 [{kind, ts, page}]（level=human／reader，不论确认与否；各册名写法都读）。collect／换包用。"""
    out: dict[tuple, list] = {}
    last_char: dict[tuple, str] = {}
    for f, _b in spelling_files(data, vol):
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("level") not in ("human", "reader") or not isinstance(r.get("u"), int):
                continue
            if r.get("kind") == "confirm" and isinstance(r.get("value"), str) and r["value"].strip():
                k_ = (vol, int(r["u"]))                                  # 用户后来点了字：取用户最新一票，旧非字票不再拦
                last_char[k_] = max(last_char.get(k_, ""), str(r.get("ts") or ""))
                continue
            if r.get("kind") not in NONCHAR_TICKET_KINDS:
                continue
            parts = str(r.get("cell_key") or "").split(":")
            try:
                page = int(parts[1])
            except (IndexError, ValueError):
                page = None
            out.setdefault((vol, int(r["u"])), []).append({"kind": r["kind"], "ts": r.get("ts") or "", "page": page})
    return drop_superseded(out, last_char)


def drop_superseded(tickets: dict, last_char: dict) -> dict:
    """用户在非字票之后又点了字（任一 level=human／reader 的 confirm 带字，ts 更晚）：以点的字为准，这张非字票不再拦 AI。"""
    out = {}
    for k, ts in tickets.items():
        keep = [t for t in ts if str(t.get("ts") or "") >= str(last_char.get(k, ""))]
        if keep:
            out[k] = keep
    return out


def nonchar_held_cells(data: Path, vol: str, char_doc: dict, cells, recut=None) -> dict[str, str]:
    """``cells``（现格号集合）里，同 u 有用户非字票且之后没重切的格 → {格: 原因}。collect 的 AI 落字、换包填 □ 共用。"""
    tk = nonchar_tickets_local(data, vol)
    if not tk:
        return {}
    want = set(cells)
    out: dict[str, str] = {}
    for p_ in char_doc.get("pages", []):
        for col in p_.get("columns", []):
            for c in col.get("cells", []):
                if c.get("a") in want and isinstance(c.get("u"), int):
                    why = nonchar_ticket_block({"_vol": vol, "u": c["u"]}, tk, recut)
                    if why:
                        out[c["a"]] = why
    return out


def nonchar_ruled(ws, vol: str, new_char: dict) -> set:
    """换包填 □ 用：同 u 有用户切坏／认不出／残坏票且之后没重切的新格号（并进 fill_pending_blanks 的 ruled，不填首选字）。读不到＝空集。"""
    try:
        from .datastore.workcopy import data_dir
        cells = [c.get("a") for p_ in new_char.get("pages", []) for col in p_.get("columns", []) for c in col.get("cells", []) if c.get("a")]
        return set(nonchar_held_cells(data_dir(ws), str(vol), new_char, cells))
    except (Exception, SystemExit):  # noqa: BLE001
        return set()
