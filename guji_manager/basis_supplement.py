"""补依据统一命令（CV0 22:50Z 令，GM4 写；书线补 AI 事件依据只用它，不用旧脚本重写事件）。

输入清单（TSV，表头：书、册、u、AI字、basis_class、说明、出处）：每行一格。u 只在同书同册内唯一，所以**书＋册＋u** 一起核。
默认干跑，``--apply`` 才写。只追加补依据的记录（对该格现行 AI 级 confirm 追加一条同字同级的新 confirm，载荷＝老载荷＋basis_class／basis／ref／supplement_of），
**不改字、不改级别、不盖人裁、不改老事件**；AI 字或 u 对不上（该册该 u 没有这个 AI 字的 AI 事件）就跳过并列出；已有用户人裁的格跳过。写前备份已有的事件文件、写后读回；可重复跑不重写。

规矩（依据常量见 ``basis_class``）：
- basis_class 只收六类；其他值拒收。
- 说明、出处都必须有；文意要有引文（说明里带「…」）；用户定口径的出处必须含文件路径或消息号（原话出处）。
- 整理本字（ref）由命令从现行包取，不收手填；整理本同字只认同一个字（登记的同义不算同字）；机器首选同字同样对包核，核不上不写。
- 同义异体对：文意、全书固定写法、整理本同字、机器首选同字都不收；「机器测量」只收过了 pair_clf 过关清单的；「用户定口径」附出处才收。
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import sys
import time
from pathlib import Path

from . import basis_class as BC

COLS = ("书", "册", "u", "AI字", "basis_class", "说明", "出处")
#: 可选列：机器测量用于「没过 pair_clf 清单的同义异体」（户/戸 这类，CV0 23:16Z）时三样必填
MEAS_COLS = ("分类器版本", "概率", "核数表")
OUT_COLS = ("书", "册", "u", "AI字", "basis_class", "结果", "原因", "老事件", "新事件")


_CLS_CHANNEL = {BC.WENYI: ("wenyi", True), BC.FIXED: ("fixed_form", True), BC.REF_SAME: ("ref_same", False),
                BC.MACHINE_SAME: ("machine_top", False), BC.MEASURE: ("glyph_lib", False)}


def _basis_code(cls: str) -> str:
    """补依据事件的 basis：写 ai_basis.json 登记过的代码（旧自由文本_basis_class映射），中文说明放 basis_note（GM3 12-28 写入闸登记）。"""
    from . import ai_basis as AB
    return AB.table().get("旧自由文本_basis_class映射", {}).get(cls, cls)


def _basis_prov(cls: str, ai: str, old) -> dict:
    """补依据事件的 payload.prov（GM3 12-27）：通道按 basis_class 映射，全部 backfill（事后补记，blind 一律 null）；
    原事件的候选字取原载荷，取不到就不写。用户定口径记 human＋who=owner＋backfill，不编批准消息号。"""
    from . import prov as _prov
    pl0 = getattr(old, "payload", None)
    pl0 = pl0 if isinstance(pl0, dict) else {}
    cands = ((pl0.get("prov") or {}).get("cands") if isinstance(pl0.get("prov"), dict) else None) or pl0.get("cands")
    if cls == BC.USER_RULE:
        src, by = _prov.src("human", ai, indep=True, who="owner", backfill=True), "human"
    else:
        k, indep = _CLS_CHANNEL.get(cls, ("unknown", False))
        src, by = _prov.src(k, ai, indep=indep, backfill=True), "model"
    return _prov.build_prov([src], by=by, blind=None, view="none", cands=cands if isinstance(cands, (list, tuple, str)) else None)


def _vol(v) -> str:
    s = str(v).strip()
    return str(int(s)) if s.isdigit() else s


def read_list(path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        miss = [c for c in COLS if c not in (rd.fieldnames or [])]
        if miss:
            raise SystemExit(f"✗ 清单缺列 {miss}（表头须有 {list(COLS)}）")
        return [{k: (v or "").strip() for k, v in r.items()} for r in rd if any((v or "").strip() for v in r.values())]


def _ws_of(ctx):
    return getattr(ctx, "ws", None)


def _ev_vol(e, ws: str | None = None) -> str:
    """事件的册号。老事件 book 字段误写成书 ID（ws）时（汉书 R-hanshu-gemini-maj-1220，WYG 12-25）改从别的字段取：
    格键首段（4 段「册:页:列:格」）、anchor.vol／book；取不出返回 ""（单列不写，不猜）。"""
    book = str(getattr(e.target, "book", None) or "")
    if not book or (ws and book == str(ws)):          # book 为空（史記旧事件 395 格）或误写成书 ID：从格键首段／anchor 取
        return _vol_from_fields(e) or ""
    return _vol(book)


def _vol_from_fields(e) -> str | None:
    key = str(getattr(e.target, "key", None) or "")
    parts = key.split(":")
    if len(parts) >= 4 and parts[0].isdigit():
        return _vol(parts[0])
    anc = getattr(e.target, "anchor", None) or {}
    for k in ("vol", "volume", "book"):
        v = str(anc.get(k) or "")
        if v.isdigit():
            return _vol(v)
    return None


def _same_vol(a, b) -> bool:
    """册号混写（1／01／001／vol01）视为同册，比对事件与清单行时用（GM4 12-24）。"""
    from .volkey import cmp_key
    return cmp_key(a) == cmp_key(b)



def _ledger_key_of_u(vol: str, old_key: str, u) -> str | None:
    """身份账里 u 现在对应的格键（和旧键同页才认；账里该 u 不唯一或不在同页＝None）。键形与旧键一致（带不带册前缀）。"""
    try:
        from .u_stamp import export_uids
        from .uid.ledger import ledger_book_name
        ex = export_uids(ledger_book_name(str(vol))) or {}
        parts = str(old_key).split(":")
        pg = parts[-3] if len(parts) >= 3 else None
        hit = [k for k, v in (ex.get("map") or {}).items() if str(v) == str(u)]
        out = []
        for k in hit:
            kp = str(k).split(":")
            if len(kp) >= 3 and kp[-3] == pg:
                bare = ":".join(kp[-3:])
                out.append(bare if len(parts) == 3 else f"{parts[0]}:{bare}")
        return out[0] if len(out) == 1 else None
    except Exception:  # noqa: BLE001
        return None


def _target_update_for_key(key: str) -> dict:
    """改用现行格键时目标要一起改的字段：key，以及能从键里取出的 page／col／slot（只改 key 会留旧列号，SGW 12-25）。"""
    kp = str(key).split(":")
    upd = {"key": key}
    if len(kp) == 4 and kp[1].isdigit() and kp[2].isdigit() and kp[3].rstrip("ab").isdigit():
        upd.update(page=int(kp[1]), col=int(kp[2]), slot=int(kp[3].rstrip("ab")))
    return upd


def _is_ai_level(e) -> bool:
    """补依据命令读 AI 级事件：``event_level`` 认 ai，或事件自带 ``level=ai``（source=llm 的老事件 event_level 一律当模型判断返回 None，
    12-24 按 CV0 清单改级的 187 行脉经事件就是这样，补依据读口认不出；CV0 12-25 定：只改这个读口，basis_class 仍过现行核验）。"""
    from .feedback.levels import event_level
    if event_level(e) == "ai":
        return True
    p = getattr(e, "payload", None) or {}
    return str(p.get("level") or "") == "ai"          # 待补的老事件本来没有 basis_class，所以只看 payload.level=ai（脉经 8 格；补写件仍过现行核验）


def _ev_u(e):
    return (getattr(e.target, "anchor", None) or {}).get("u")


def ctx_key_match(e, ctx, vol, u) -> bool:
    """无 u 事件是否指向这个 u 的格：按事件格键对书文现址（只用来给提示，不用来写）。取不到＝True（宁可多提示）。"""
    try:
        got = ctx.cur(vol, u)
        return got is None or str(e.target.key).split(":", 1)[-1] == got[0]
    except Exception:  # noqa: BLE001
        return True


class Ctx:
    """取数接口（测试里换替身）：现行 book-text 的字、包里的整理本字／机器首选、pair_clf 过关清单。"""

    def __init__(self, ws: str):
        self.ws = ws
        self._vols: dict = {}
        self._pp: dict = {}
        self._db = None

    def cur(self, vol: str, u: int):
        from .cell_at import Vol
        if vol not in self._vols:
            self._vols[vol] = Vol(self.ws, vol)
        return self._vols[vol].by_u.get(int(u))          # (址, 字) 或 None

    def central_ai_ids(self, vol: str) -> set | None:
        """中心库该册 level=ai 的事件 id 集（本地老事件没写 level 时，以中心库同格级别为准；读不到＝None，不猜）。"""
        cache = self.__dict__.setdefault("_cai", {})
        if vol in cache:
            return cache[vol]
        out = None
        try:
            from .decisions_client import DecisionsClient
            dc = DecisionsClient()
            ids: set = set()
            ok = False
            for bk in dict.fromkeys([str(vol), str(vol).zfill(2), str(vol).zfill(3)]):
                cur = 0
                while True:
                    rows, cur, more = dc.rows_page(self.ws, since_seq=cur, level="ai", book=bk)
                    ok = True
                    ids.update(str(r.get("id")) for r in rows)
                    if not more:
                        break
            out = ids if ok else None
        except Exception:  # noqa: BLE001
            out = None
        cache[vol] = out
        return out

    def card_open(self, vol: str, u: int) -> bool:
        """这格的待审卡还开着吗（开着＝书文现字可能只是换包填的占位，不能当「已落」）。读不到中心库＝当开着（宁可挡）。"""
        try:
            if self._db is None:
                from .land_web import _d1
                self._db = _d1()
            from .land_web import open_cards, _vnorm
            return (_vnorm(vol), int(u)) in open_cards(self._db, self.ws, [u])
        except Exception:  # noqa: BLE001
            return True

    def vol_unlanded(self, vol: str) -> bool:
        """这册在 book-text 里一格都没有（还没首发入库）。"""
        self.cur(vol, -1)
        return not self._vols[vol].by_u

    def unlanded_ok(self, vol: str, key: str, u: int) -> bool:
        from . import ai_hold as H
        return H._unlanded_u_ok(self.ws, vol, H._bare_key(key) or "", u)

    def pack_cands(self, vol, key, u):
        from . import ai_hold as H
        return H.pack_candidates(self.ws, vol, key, u)

    def pack_cand_scores(self, vol, key, u):
        from . import ai_hold as H
        return H.pack_candidate_scores(self.ws, vol, key, u)

    def pack_ref(self, vol, key, u):
        from . import ai_hold as H
        return H.pack_ref_char(self.ws, vol, key, u)

    def pack_machine(self, vol, key, u):
        from . import ai_hold as H
        return H.pack_machine_char(self.ws, vol, key, u)

    def pack_matched_id(self, vol, key, u):
        from . import ai_hold as H
        return H.pack_matched_id(self.ws, vol, key, u)

    def pack_problem(self, vol) -> str | None:
        """这册的现行包为什么不能信（None＝可信）；带取包命令，让书线照做。"""
        from . import ai_hold as H
        if vol in self._pp:
            return self._pp[vol]
        self._pp[vol] = self._pack_problem(vol)
        return self._pp[vol]

    def recheck(self, vols) -> list[str]:
        """写之前再核一次（不带缓存）：这些册的包标签还是不是中心 main、有没有被改；返回有问题的册和原因。"""
        from . import ai_hold as H
        bad = []
        for v in sorted(vols):
            d = H._pack_vol_dir(self.ws, v)
            why = "本机没有该册包" if d is None else H._pack_main_problem(self.ws, d)
            if why:
                bad.append(f"{v}：{why}")
        return bad

    def _pack_problem(self, vol) -> str | None:
        from . import ai_hold as H
        d = H._pack_vol_dir(self.ws, vol)
        fetch = f"guji products pack fetch {vol} -w <工作区目录，目录名以 {self.ws} 开头>"
        if d is None:
            return f"本机没有该册包（products/{vol}）。请先取现行包：{fetch}"
        why = H._pack_main_problem(self.ws, d)
        return f"{why}。请先取现行包：{fetch}（取回后别再跑这一册）" if why else None

    def clf_ok(self, pair: str) -> bool:
        from . import pair_clf_gate as G
        fp, ok = G._read_passlist()
        return bool(fp and (self.ws, G._pairkey(pair)) in ok)


def _variant(a: str, b: str) -> bool:
    from . import ai_hold as H
    return len(a) == 1 and len(b) == 1 and a != b and H.registered_variant(a, b)


def _tongjia_chars() -> frozenset:
    try:
        from .near_pairs import non_variant_chars
        return non_variant_chars()
    except Exception:  # noqa: BLE001
        return frozenset()


def _tongjia_pair(a: str, b: str) -> bool:
    try:
        from .near_pairs import non_variant_pairs
        return any(set(p) == {a, b} for p in non_variant_pairs())
    except Exception:  # noqa: BLE001
        return False


def _scores_only_plan(row, old, op, ai, vol, u, ctx, central_ai):
    """已补过依据的「文意」事件只缺 cand_scores 时，只补这一项（GM4 12-28 令，排 0.8.205）：
    不动字、级别、依据类别、引文、整理本字、机器首选；补出来的事件载荷＝老载荷＋cand_scores＋来源三字段，别的键一概不碰。
    补记录不等于放行：写入闸对这类事件的放不放行不因这条补记而变（测试钉住）。"""
    key = str(getattr(old.target, "key", "") or "").strip()
    if not key:
        return "跳过", "老事件 target.key 为空，取不到这一格的现行包候选分数，不补", old.id, None
    pp = ctx.pack_problem(vol) if hasattr(ctx, "pack_problem") else None
    if pp:
        return "跳过", f"文意事件补 cand_scores 要对现行包取分数，但包不能信：{pp}", old.id, None
    sc = (getattr(ctx, "pack_cand_scores", None) or (lambda *a: None))(vol, key, u)
    if not sc or ai not in sc:
        return "跳过", "现行包里取不到放行字的候选分数：cand_scores 写不全，闸会拒，不写（GM3 12-28）", old.id, None
    cand = str(op.get("cand") or "")
    scores = {c: sc[c] for c in dict.fromkeys(ai + cand) if c in sc}
    from . import ai_basis as _AB
    bad = _AB.scores_problem(ai, cand, scores)
    if bad:
        return "跳过", f"候选分数补不全：{bad}", old.id, None
    from .feedback.levels import provenance, event_level
    who = os.environ.get("GUJI_ACTOR") or os.environ.get("GUJI_JOBS_WHO") or "unknown"
    prov = provenance("ai" if central_ai else event_level(old), f"basis-supplement/{who}", "script")
    pl = {**op, **prov, "source": "basis_supplement", "cand_scores": scores, "scores_only": True,
          "supplement_of": op.get("supplement_of") or old.id,
          "note": f"补 cand_scores（原事件 {old.id}）：{str(op.get('note') or '')[:200]}"}
    _ob = str(getattr(old.target, "book", "") or "")
    fixed = (_ev_vol(old, _ws_of(ctx)) or vol) if (not _ob or _ob == str(_ws_of(ctx) or "\0")) else None
    return "写", "", old.id, {"old": old, "payload": pl, "book": fixed, "key": None}


def check_row(row: dict, events: list, ctx: Ctx, now: str):
    """→ (结果, 原因, 老事件, 新事件载荷 或 None)。结果：写／跳过／拒收。纯逻辑，不写任何东西。"""
    from .feedback.levels import event_level, settles_cell
    cls, ai, expl, src = row.get("basis_class", ""), row.get("AI字", ""), row.get("说明", ""), row.get("出处", "")
    vol, u = _vol(row.get("册", "")), row.get("u", "")
    if not BC.valid_class(cls):
        return "拒收", f"basis_class「{cls}」不在六类里（{'、'.join(BC.ALL_CLASSES)}）", "", None
    if not u.isdigit() or not vol or not ai or len(ai) != 1:
        return "拒收", "册／u／AI字（单字）填写不全", "", None
    u = int(u)
    from . import land_stop as _ls
    _stop = _ls.check_by_u(_ws_of(ctx), vol, u)
    if _stop:
        return "拒收", f"停落名单：{_stop}（按 u 补依据也拦；页核过、名单行撤掉后再补）", "", None
    if not expl or not src:
        return "拒收", "说明和出处都要有", "", None
    if cls in BC.NEEDS_QUOTE and not ("「" in expl and "」" in expl):
        return "拒收", "文意要有引文（说明里用「…」引出判断所据的原文）", "", None
    from .ai_hold import _SRC_OK
    if cls in BC.NEEDS_SOURCE and not _SRC_OK.search(src):
        return "拒收", "用户定口径的出处要含文件路径或消息号（原话出处）", "", None
    mine = [e for e in events if e.kind == "confirm" and _same_vol(_ev_vol(e, _ws_of(ctx)), vol) and _ev_u(e) is not None and int(_ev_u(e)) == u]
    if any(settles_cell(e) and event_level(e) == "human" for e in mine):
        return "跳过", "该格已有用户人裁，不用补", "", None
    ais = sorted((e for e in mine if _is_ai_level(e) and (e.payload or {}).get("shape") == ai), key=lambda e: e.ts)
    central_ai = False
    if not ais:
        # 老事件（如 11-27 史記 SJ-ai-release，actor=model、payload 没有 level）本地认不出 AI 级：以中心库同格 level=ai 为准；两边都没有仍拒
        cand = [e for e in mine if (e.payload or {}).get("shape") == ai and not (e.payload or {}).get("level") and event_level(e) != "human" and getattr(e, "actor", None) != "user"]      # actor=user 的无级别老事件按人裁看，不借中心库级别升成 AI（总管 12-25）
        cids = ctx.central_ai_ids(vol) if cand and hasattr(ctx, "central_ai_ids") else None
        ais = sorted((e for e in cand if cids and e.id in cids), key=lambda e: e.ts)
        central_ai = bool(ais)
    if not ais:
        nou = [e for e in events if e.kind == "confirm" and _same_vol(_ev_vol(e, _ws_of(ctx)), vol) and _ev_u(e) is None and event_level(e) == "ai"
               and (e.payload or {}).get("shape") == ai and str(getattr(e.target, "key", "")) and ctx_key_match(e, ctx, vol, u)]
        if nou:
            return "跳过", f"因没 u 跳过：该册有 {len(nou)} 条没有 u 的 AI 事件（AI字同）；先跑 guji uid anchor-fill --ai 补 u，再补依据", "", None
        return "跳过", "AI字或 u 对不上：该册该 u 没有这个 AI 字的 AI 级事件", "", None
    old = ais[-1]
    op = old.payload or {}
    # 补记是一条时间为现在的新事件：同格若有比老事件更晚、字不同的任何裁定事件，补记会变成最新、把字翻回旧字（GM4 12-28 复核）→ 跳过并报
    later = [e for e in mine if e is not old and str(e.ts) > str(old.ts) and (e.payload or {}).get("shape") != ai]      # 没有字形值的更晚事件（跳过、图形类）也算：不知道它定了什么，不补（GM4 1907）
    if later:
        e0 = later[-1]
        return "跳过", f"同格有比老事件更晚、字不同或无字形值的裁定事件（「{(e0.payload or {}).get('shape') or '无字形值'}」，{e0.id}），补记会变成最新而把字翻回「{ai}」，不补，请书线核", old.id, None
    key_from = None
    if cls == BC.WENYI and op.get("basis_class") == BC.WENYI and op.get("supplement_of") and not op.get("cand_scores"):
        return _scores_only_plan(row, old, op, ai, vol, u, ctx, central_ai)
    if op.get("basis_class") == cls and op.get("supplement_of"):
        if not (cls in (BC.REF_SAME, BC.MACHINE_SAME) and not op.get("cand_scores")):     # 已补的 ref_same／machine_same 还缺 cand_scores 的要再补一条（闸一律要 cand_scores，GM3 12-28）
            return "跳过", "已补过（现行 AI 事件已带同类别）", old.id, None
    got = ctx.cur(vol, u)
    if got is None:
        if not ctx.vol_unlanded(vol):
            return "跳过", "u 在现行 book-text 该册里找不到（可能已退役）", old.id, None
        # 本册还没首发入库：没有书文现字，改按现行 main 包＋身份账对 u；只写依据、不放字（书文现字记为空）
        _k = str(old.target.key)
        if not ctx.unlanded_ok(vol, _k, u):
            # 抄件格键旧（同页同 u，列号差 ±1 等）：按身份账 u→现行格键，同页、唯一、且现行格键过身份账核，才改用现行键（SGW 12-25 001 册 41 格；payload 记 key_from）
            _nk = _ledger_key_of_u(vol, _k, u)
            if not _nk or not ctx.unlanded_ok(vol, _nk, u):
                return "跳过", "本册未入书文，且按身份账对不上这个 u 的格（或现行包不能信），先 guji products pack fetch 再核", old.id, None
            key_from, _k = _k, _nk
        got = (_k, "")
    addr, cur = got
    fill_key = None
    if not str(getattr(old.target, "key", "") or "").strip():
        # 老事件（~u 批，按 u 写的）target.key 为空：按 u 到现行账取当前格号填上，别抄行里的旧 cell_key；取不到就单列不写（SJ 12-25：from-events 缺 cellKey）
        if not addr:
            return "拒收", "老事件 target.key 为空，且按 u 在现行账里取不到当前格号，不写（先查这个 u 在现行 book-text 的位置）", old.id, None
        a = str(addr)
        if a.count(":") == 2:
            pre = next((str(e.target.key).split(":")[0] for e in events if getattr(e.target, "key", None) and str(e.target.key).count(":") == 3
                        and _same_vol(_ev_vol(e, _ws_of(ctx)), vol)), None)
            if not pre:                                                  # 同册没有带前缀的旧键：册前缀写法跟包目录名（史記 01、全唐文 001），再不行用清单行的册写法
                try:
                    from . import ai_hold as _H
                    _d = _H._pack_vol_dir(_ws_of(ctx), vol)
                    pre = _d.name if _d is not None else None
                except Exception:  # noqa: BLE001
                    pre = None
            pre = pre or str(row.get("册") or vol)
            a = f"{pre}:{a}"
        fill_key = a
    card_open = bool((getattr(ctx, "card_open", None) or (lambda *a: False))(vol, u))      # 卡开着：现字不当「已落」（CV0 12-25）
    key = str(old.target.key) if got[0] == str(old.target.key) or not str(got[0]) else str(got[0])
    ref = ctx.pack_ref(vol, key, u)
    mach = ctx.pack_machine(vol, key, u)
    if cls in (BC.REF_SAME, BC.MACHINE_SAME) and (ref if cls == BC.REF_SAME else mach) is None:
        pp = ctx.pack_problem(vol) if hasattr(ctx, "pack_problem") else None
        if pp:
            return "跳过", f"{cls}要对现行包核，但包不能信：{pp}", old.id, None
    if cls == BC.REF_SAME and ref is None:
        from . import ai_hold as H
        _sh = H.pack_shift_suspect(ctx.ws, vol, key, u) if hasattr(ctx, "ws") else None
        if _sh:
            return "跳过", _sh + "（整理本、机器首选、AI 字会一起错，不是三个独立依据；CV0 12-25）", old.id, None
    if cls == BC.REF_SAME and ref != ai:
        return "跳过", f"整理本字（取自现行包）「{ref or '包里这格取不到'}」≠ AI 字「{ai}」，整理本同字只认同一个字", old.id, None
    if cls == BC.MACHINE_SAME and mach != ai:
        return "跳过", f"机器首选（取自现行包）「{mach or '包里这格取不到'}」≠ AI 字「{ai}」", old.id, None
    # 收紧口径（MJ 脉经2 抽样 12-25，GM4 拟、CV0／GM2／GM3 定）：
    # ① 通假／异义表里的字：整理本同字、机器首选同字都不够，要「文意」附引文，且包里机器首选也是该字（两样齐）；
    # ② 整理本同字／机器首选同字：机器候选前 4 里有 AI 字的登记异体或通假对字的，不收（字形不稳，请书线看图）
    tj = _tongjia_chars()
    keep_only = False
    if cls == BC.WENYI and not (ref and mach):      # 12-28 写入闸登记：文意类要带整理本字和机器首选（单字），包里取不到的格不写（GM3／总管令）
        return "跳过", f"文意类补依据要带整理本字和机器首选，现行包取到的是 整理本「{ref or '取不到'}」、机首「{mach or '取不到'}」，缺的格不写", old.id, None
    if ai in tj and cls == BC.WENYI and mach != ai:
        return "跳过", f"「{ai}」在通假／异义表里：文意之外机器首选也必须是该字（现行包机器首选「{mach or '读不到'}」），不放", old.id, None
    if cls in (BC.REF_SAME, BC.MACHINE_SAME):
        # 整理本同字／机器首选同字能不能收：和到期干跑、首发检查共用 ai_hold.backing_verdict（GM3 12-25，GM2 要求不留两份内联逻辑）
        from . import ai_hold as H
        cands = (getattr(ctx, "pack_cands", None) or (lambda *a: None))(vol, key, u)
        vd = H.backing_verdict(cls, ai, cur, ref, mach, cands, variant=_variant, tongjia_chars=tj, tongjia_pair=_tongjia_pair, card_open=card_open)
        if not vd["ok"]:
            return "跳过", vd["reason"], old.id, None
        keep_only = vd["landed_only"]
    if cls == BC.MACHINE_SAME:
        # 刻例自证（CV0 12-25）：机器首选命中的刻例就是这一格自己的 → 自己证自己，不算依据，缺省拒收
        from . import ai_hold as H
        mid = (getattr(ctx, "pack_matched_id", None) or (lambda *a: None))(vol, key, u)
        if mid and H.exemplar_is_self(mid, key):
            return "跳过", f"机器首选命中的刻例「{mid}」就是本格自己（自证，不算依据）", old.id, None
    others = {x for x in (cur, ref, mach, op.get("ref"), op.get("machine")) if x and x != ai}
    var = sorted(x for x in others if _variant(ai, x))
    landed_only: dict = {}
    if var:
        if cls == BC.MACHINE_SAME and mach == ai and cur == ai and not card_open and not keep_only:
            keep_only = True                          # 同义异体而 AI 字＝机器首选、书文已落：只保留不新放（CV0 12-25）
        elif cls in BC.NOT_FOR_SYNONYM_VARIANT and not keep_only:
            return "跳过", f"「{ai}」与「{'、'.join(var)}」是登记过的同义异体对，{cls}不收（只有机器测量过 pair_clf 清单、或用户定口径附出处）", old.id, None
        if cls == BC.MEASURE and not any(ctx.clf_ok(ai + x) for x in var):
            # 没过清单的同义异体（户/戸 类）：只收「书文现字已经是 AI 字」的、版本／概率／核数表三样齐的；这条记录不让闸放行任何新格（landed_only）
            if cur != ai or card_open:
                return "跳过", f"同义异体对「{ai}{var[0]}」不在 pair_clf 过关清单里，且书文现字「{cur}」不是 AI 字，机器测量不收（只认已落字的格）", old.id, None
            miss = [c for c in MEAS_COLS if not (row.get(c) or "").strip()]
            if miss:
                return "拒收", f"同义异体对不在 pair_clf 清单里：机器测量要附 {'、'.join(MEAS_COLS)}，缺 {'、'.join(miss)}", old.id, None
            try:
                pr = float(row["概率"])
            except ValueError:
                return "拒收", "概率不是数", old.id, None
            if not (0 <= pr <= 1):
                return "拒收", "概率要在 0~1", old.id, None
            landed_only = {"landed_only": True, "classifier_version": row["分类器版本"], "prob": pr, "check_table": row["核数表"]}
    if keep_only:
        landed_only = {**landed_only, "landed_only": True, "keep_only": True}
        expl = "（同义异体／候选含异体，只保留不新放）" + expl
    from .feedback.levels import provenance
    # 补写件自己带齐来源三字段（老事件可能是 ~u／~r 抄件、没有三字段；批名 ~basis 不在豁免里）：级别照老事件、不升级；
    # by 写明是补依据命令、谁补的；channel=script
    who = os.environ.get("GUJI_ACTOR") or os.environ.get("GUJI_JOBS_WHO") or "unknown"
    prov = provenance("ai" if central_ai else event_level(old), f"basis-supplement/{who}", "script")
    pl = {**op, **landed_only, **prov, "source": "basis_supplement", "basis_class": cls, "basis": _basis_code(cls), "basis_note": f"{expl}（出处：{src}）", "supplement_of": op.get("supplement_of") or old.id,
          "note": f"补依据（原事件 {old.id}）：{str(op.get('note') or '')[:200]}"}
    pl["prov"] = _basis_prov(cls, ai, old)
    if cls in (BC.REF_SAME, BC.MACHINE_SAME):          # 字对类型：从候选＋整理本字＋机器首选按登记表算（闸会复算核对，GM3 12-28）
        try:
            from . import ai_basis as _AB2
            _pc = (getattr(ctx, "pack_cands", None) or (lambda *a: None))(vol, key, u) or []      # 候选来源：原事件载荷 cand＋现行包机器候选前 4＋整理本字＋机器首选；包里读不到候选就不填（闸会拒），不默认「无异字」
            if not _pc and not pl.get("cand"):
                return "跳过", "候选取不到（原事件没带 cand、现行包也读不到机器候选）：字对类型算不了，不默认算无异字，请挂待审", old.id, None
            pl["cand"] = "".join(dict.fromkeys(str(pl.get("cand") or "") + "".join(_pc)))      # 包里的候选并进载荷 cand：闸复算 pair_kind 只看载荷，两边要同一份
            _sc = (getattr(ctx, "pack_cand_scores", None) or (lambda *a: None))(vol, key, u)
            if not _sc or ai not in _sc:
                return "跳过", "现行包里取不到放行字的候选分数：cand_scores 写不全，闸会拒，不写（GM3 12-28）", old.id, None
            pl["cand_scores"] = {c: _sc[c] for c in dict.fromkeys(ai + pl["cand"]) if c in _sc}       # 候选分数一并写进载荷（含放行字自己；闸按分差判「有竞争候选」，一律要 cand_scores，GM3 12-28）
            _ws = getattr(ctx, "ws", None)
            if _ws:
                pl["ws"] = _ws                              # 带上书（工作区 id）：闸按书核书级混用字组（殿本士土），载荷与闸同一份（GM3 12-28）
            pl["pair_kind"] = _AB2.pair_kind(ai, _AB2.relevant_cands(ai, pl["cand"], pl.get("cand_scores"), _ws) + str(pl.get("ref") or ref or "") + str(pl.get("machine") or mach or ""), _ws)
        except Exception:      # noqa: BLE001  登记表读不到就不填，闸会拒（从严）
            pass
    if ref:
        pl["ref"] = ref
    elif cls != BC.REF_SAME:
        pl.pop("ref", None)               # 手填的整理本字不当依据；包里取不到就不留
    if mach and cls in (BC.MACHINE_SAME, BC.WENYI):
        pl["machine"] = mach
    _ob = str(getattr(old.target, "book", "") or "")
    fixed = (_ev_vol(old, _ws_of(ctx)) or vol) if (not _ob or _ob == str(_ws_of(ctx) or "\0")) else None      # book 空或写成书 ID：补写件写正确册号（取不出就用清单行的册）
    if fixed:
        pl["vol_from"] = f"老事件 book 字段为空或是书 ID，册号按格键／anchor／清单行取得：{fixed}"
    if key_from:
        pl["key_from"] = key_from
    return "写", "", old.id, {"old": old, "payload": pl, "book": fixed, "key": (key if key_from else None) or fill_key}


#: 决定接口（worker service/decision.ts ID_RE）的 id 规则：ASCII、≤80 字符。老批名带汉字／过长时补写件的 id 用批名短哈希代替
_ID_OK = __import__("re").compile(r"^[A-Za-z0-9_.:~-]{1,80}$")


def content_fp(old_id: str, cls: str, ai: str) -> str:
    """补写件的内容指纹（老事件 id＋依据类别＋AI 字）。序号来自本机镜像的 latest_seq，别的会话也往同一批写，会撞号，库按同 id 静默忽略（MJ 12-25 脉经 13 格）；
    id 里带这个指纹后，不同内容不会同号，同内容重写＝同 id（幂等）。"""
    import hashlib
    return hashlib.sha1(f"{old_id}|{cls}|{ai}".encode("utf-8")).hexdigest()[:8]


def safe_event_id(batch: str, seq: int, fp: str | None = None) -> str:
    """补写件的事件 id：``evt_<批>_<序号>`` 合接口规则就照旧；不合（批名含汉字或太长）改成 ``evt_h<批名 sha1 前 12 位>~basis_<序号>``，
    同一批同一序号重跑 id 不变。批名（batch 字段）和 supplement_of 照旧指向老批，撤批连带撤补写仍按 batch／supplement_of 认，不靠 id。"""
    sfx = f"-{fp}" if fp else ""
    eid = f"evt_{batch}_{seq:06d}{sfx}"
    if _ID_OK.match(eid):
        return eid
    import hashlib
    return f"evt_h{hashlib.sha1(batch.encode('utf-8')).hexdigest()[:12]}~basis_{seq:06d}{sfx}"


def _write_check(log, e) -> str | None:
    """新事件写入前的校验（同 ``EventLog.append``：严格来源三字段；同 datastore.event_check：模型／级别组合）；不过返回原因。"""
    if str(getattr(e.target, "unit", "cell") or "cell") == "cell" and not str(getattr(e.target, "key", "") or "").strip():
        return "单字决定的 target.key 为空（写进去 from-events 会缺 cellKey 整批报错）"         # 干跑与真写同一道检查（SJ 12-25）
    if not _ID_OK.match(str(e.id)):
        return f"事件 id「{e.id}」不合决定接口规则（ASCII、≤80）"
    try:
        if hasattr(log, "_strict_provenance"):
            log._strict_provenance([e])
    except ValueError as ex:
        return str(ex)[:200]
    try:
        from .datastore.event_check import check_event
        d = e.model_dump(mode="json") if hasattr(e, "model_dump") else None
        return check_event(d) if d else None
    except Exception as ex:  # noqa: BLE001
        return f"校验器出错：{ex}"[:200]


def _require_tongjia_table() -> None:
    if not _tongjia_chars():
        raise SystemExit("✗ 通假／异义表（non_variant_pairs）读不到或为空：补依据的通假字那一条没法核，一律不写。装包缺 config/non_variant_pairs.json？请升到带 package-data 修复的 manager（0.8.147）")


def run(rows: list[dict], log, ws: str, ctx: Ctx, apply: bool, out_path: Path | None = None, now: str | None = None) -> list[dict]:
    from ._cv import make_event
    _require_tongjia_table()
    now = now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    events = list(log.iter_all())
    res, new_evs, seq_of = [], [], {}
    from . import ai_hold as H
    _sess = H.pack_session()          # 一册读一次、标签核一次；写之前再核一次（下面 apply 段）
    _sess.__enter__()
    for r in rows:
        outc, why, oid, plan = check_row(r, events, ctx, now)
        nid = ""
        if plan:
            old = plan["old"]
            b = f"{old.batch}~basis"
            if b not in seq_of:
                seq_of[b] = log.latest_seq(b)
            seq_of[b] += 1
            _tg = old.target.model_copy(update={"book": plan["book"]}) if plan.get("book") else old.target      # 老事件 book 写成书 ID：补写件写正确册号
            if plan.get("key"):                                                                                  # 抄件格键旧、按身份账改用现行格键（payload.key_from 记旧键）
                _upd = _target_update_for_key(plan["key"])
                _tg = _tg.model_copy(update=_upd)
            e = make_event(b, seq_of[b], "confirm", _tg, plan["payload"], actor=old.actor, ts=now)
            _sid = safe_event_id(b, seq_of[b], content_fp(old.id, plan['payload'].get('basis_class', ''), str(plan['payload'].get('shape', ''))))
            if _sid != e.id:
                e = e.model_copy(update={"id": _sid})
            bad = _write_check(log, e)               # 干跑也过写入时的同一道来源／模型校验，免得干跑说可写、真写才拒
            if bad:
                seq_of[b] -= 1
                res.append({"书": r.get("书", ""), "册": r.get("册", ""), "u": r.get("u", ""), "AI字": r.get("AI字", ""),
                            "basis_class": r.get("basis_class", ""), "结果": "拒收", "原因": f"写入校验不过：{bad}", "老事件": oid, "新事件": ""})
                continue
            new_evs.append(e)
            events.append(e)                      # 同一清单里重复的行，第二次会看到「已补过」
            nid = e.id
        res.append({"书": r.get("书", ""), "册": r.get("册", ""), "u": r.get("u", ""), "AI字": r.get("AI字", ""),
                    "basis_class": r.get("basis_class", ""), "结果": outc, "原因": why, "老事件": oid, "新事件": nid})
    _sess.__exit__(None, None, None)
    if apply and new_evs and hasattr(ctx, "recheck"):
        need = {_vol(getattr(e.target, 'book', None) or '') for e in new_evs if (e.payload or {}).get("basis_class") in (BC.REF_SAME, BC.MACHINE_SAME)}
        bad = ctx.recheck(need) if need else []
        if bad:
            raise SystemExit("✗ 写之前再核包：" + "；".join(bad) + "。一条都没写；请先取现行包再跑")
    if apply and new_evs:
        files = sorted({log.batch_path(e.batch) for e in new_evs})
        bdir = Path(log.events_dir).parent / ".backup-basis" / time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        bdir.mkdir(parents=True, exist_ok=True)
        for f in files:                           # 写前备份：已有的事件文件原样拷；新批文件不存在＝回滚时删它
            if f.exists():
                shutil.copy2(f, bdir / f.name)
        log.append(new_evs)
        from ._cv import EventLog
        back = {e.id for e in EventLog(log.root if hasattr(log, "root") else log.events_dir.parent).iter_all()}
        miss = [e.id for e in new_evs if e.id not in back]
        if miss:
            raise SystemExit(f"✗ 读回缺 {len(miss)} 条：{miss[:3]}…（备份在 {bdir}）")
        print(f"已写 {len(new_evs)} 条新事件，读回核对通过；备份 {bdir}；文件 " + " ".join(str(f) for f in files) + f"；下一步 guji decision push {ws}（先加 --dry-run 数一下；这些是决定行，不用 from-events）")
    if out_path:
        with open(out_path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=OUT_COLS, delimiter="\t")
            w.writeheader()
            w.writerows(res)
    return res


def add_parser(sub) -> None:
    p = sub.add_parser("basis-supplement", help="给 AI 级事件补依据（basis_class）：只追加记录，不改字不改级别；缺省干跑（CV0 12-24，GM4）")
    p.add_argument("list", help="清单 TSV，表头：书、册、u、AI字、basis_class、说明、出处")
    p.add_argument("-w", "--workspace", required=True, help="该书工作区目录（要拉过 feedback/events；包要在 products/<册>）")
    p.add_argument("-o", "--out", default=None, help="结果表 TSV（缺省打印汇总）")
    p.add_argument("--apply", action="store_true", help="真写（缺省干跑）")


def _cmd(a) -> None:
    os.environ["GUJI_WORKSPACE"] = str(Path(a.workspace).resolve())
    from ._cv import EventLog, feedback_root
    from .cell_at import book_id
    rows = read_list(a.list)
    books = {book_id(r["书"]) for r in rows}
    if len(books) != 1:
        raise SystemExit(f"✗ 一份清单只许一本书（拿到 {sorted(books)}）：按书分开跑")
    ws = books.pop()
    log = EventLog(feedback_root())
    res = run(rows, log, ws, Ctx(ws), a.apply, Path(a.out) if a.out else None)
    from collections import Counter
    print(f"{'真写' if a.apply else '干跑（加 --apply 才写）'}：{dict(Counter(r['结果'] for r in res))}")
    for r in res:
        if r["结果"] != "写":
            print(f"  {r['结果']} {r['册']}:{r['u']} {r['AI字']} — {r['原因']}")


COMMANDS = {"basis-supplement": (add_parser, _cmd)}
