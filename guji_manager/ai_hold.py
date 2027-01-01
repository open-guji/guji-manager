"""暂不落的 AI 级裁定批次（tools/dianjiao/ai_hold/暂不落AI批次.tsv：ws、批次 fnmatch、原因、谁放开）。GM2 12-22，QTW 要。
管 manager 自己落 AI 字的路：land-web --include-ai（event_votes）、decision ai-gap／consumed-sweep --ai 的「可补」名单。
人裁（level=human／reader）永远不受影响。cv 重放／collect 读裁定库那条路不过这里（要在那边另跳）。"""
from __future__ import annotations

from fnmatch import fnmatchcase
import json
from pathlib import Path
from . import ai_hold_dir as _ahd

from . import reader_vote as RV

_F = Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "ai_hold" / "暂不落AI批次.tsv"


def hold_rules() -> list[tuple[str, str, str]]:
    out = []
    try:
        for ln in _ahd.read_text(_F).splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 2:
                out.append((c[0], c[1], c[2] if len(c) > 2 else ""))
    except OSError:
        pass
    return out


SUPPLEMENT_SUFFIX = "~basis"            # basis-supplement 命令（GM4）补写事件的批名＝老批名＋这个后缀


def base_batch(batch: str | None) -> str | None:
    """补依据事件的批名「老批名~basis」还原成老批名；按批名认的地方（暂不落名单、已复核批登记）一律先还原，免得补写让登记过的批变成没登记、或绕过暂不落。"""
    b = str(batch) if batch else batch
    return b[:-len(SUPPLEMENT_SUFFIX)] if b and b.endswith(SUPPLEMENT_SUFFIX) else b


#: 单格放行判定（land_stop.ai_cell_allowed 登记进来；用注入而不是 import，免得 ai_hold↔land_stop 成环）
CELL_RELEASE = None


def held(ws: str, batch: str | None, level: str | None = "ai", *, vol=None, u=None, char: str | None = None) -> str | None:
    """这条 AI 级裁定该不该暂不落：命中返回原因，否则 None。人裁不拦。
    给了 vol／u／char 时：这一格在 ``AI单格放行.tsv``（书＋册＋u＋字都对得上）里就放过本道闸（整书停、只放逐格名单；GM2 12-27，总管令）。
    只放过这一道批次闸，停落页、已复核批、依据等其余闸照跑（放行处另按页状态戳核）；不给 vol／u／char 就同从前。"""
    if level in ("human", "reader") or not batch:
        return None
    batch = base_batch(batch)
    if batch and batch.endswith("~u"):          # decision_fill／u-migrate 的补 u 抄件（批名＋~u）：按老批名认暂不落，免得精确批名的行被抄件绕过（GM2 12-25）
        batch = batch[:-2]
    for w, pat, why in hold_rules():
        if w == ws and fnmatchcase(str(batch), pat):
            if vol is not None and u is not None and char and CELL_RELEASE is not None:
                try:
                    if CELL_RELEASE(ws, vol, u, char):
                        return None
                except (OSError, ValueError, KeyError):
                    pass                                  # 单格表读不到＝不放行，照停
            return why or "暂不落"
    return None


_J = _F.with_name("夹注格AI暂停.txt")


def jiazhu_ai_mode() -> str:
    """夹注格（a/b）AI 放行门模式：``open``（off／解除）、``conditional``（conditional／条件：满足格级证据条件即放）、
    ``stop``（硬停，连点名批与条件放行也不放）、``on``（缺省／其他：只认点名批）。读不到文件按 ``on``（fail-closed）。"""
    try:
        for ln in _ahd.read_text(_J).splitlines():
            t = ln.strip().lower()
            if not t or t.startswith("#"):
                continue
            if t in ("off", "解除"):
                return "open"
            if t in ("conditional", "条件"):
                return "conditional"
            if t == "stop":
                return "stop"
            return "on"
    except OSError:
        pass
    return "on"


def jiazhu_ai_hard_stop() -> bool:
    """夹注格 AI 落字全停：``夹注格AI暂停.txt`` 里有一行 ``stop``（CV4 查 a/b 落反期间，CV0 12-24 728）。
    ``on`` 只是「过检查的才落」，``stop`` 连过检查的、点名批的都不落；人裁／读者票不受影响。"""
    return jiazhu_ai_mode() == "stop"


def jiazhu_ai_paused() -> bool:
    """夹注格（a/b）的 AI 级放行是否处于受控模式（``on``／``conditional``／``stop`` 为 True；``off``／``解除`` 为 False）。
    **缺省暂停**；land-web 落字、pending-settle 对账关卡都问这一个函数。人裁／读者票不受影响。"""
    return jiazhu_ai_mode() != "open"


from .jiazhu_batch_list import (      # 名单文件；读取在叶子模块 jiazhu_batch_list（release_write_guard 也要读，不能互相导入）
    LIST_FILE as _JB,
    RECHECK_BATCH_LIST_FILE as _RB,
    RECHECK_ORIGIN_LIST_FILE as _RO,
)


def jiazhu_batch_cell_ok(ch: str, p, batch=None) -> tuple[bool, str]:
    """点名批次里的每一格仍过代码检查（GM2 12-23 审 221f70db）：点名只决定「哪批可以走」。
    刻形／异体事件（``basis=carved_form``）：``release_write_guard.carved_form_problem``（库首位＝看图＝写入字）＋上下文真字 ≥ MIN_CTX；
    两路盲看事件（``basis=blind2``）：``release_write_guard.blind2_problem``（两路读字＝写入字＋答案文件与封存 sha256＋对照全对＋批名在名单）＋上下文真字 ≥ MIN_CTX＋无待审标记；
    其余：``jiazhu_ai_allowed``（上下文＋第二证据＋非异体）。``batch``：调用方的批名，给了就须与载荷里的一致。"""
    import json as _j
    if isinstance(p, str):
        try:
            p = _j.loads(p)
        except ValueError:
            p = {}
    p = dict(p or {})
    if p.get("basis") == "carved_form":
        from .release_write_guard import carved_form_problem
        why = carved_form_problem({**p, "shape": ch})
        if why:
            return False, why
        try:
            from .ctx_window import MIN_CTX
        except ImportError:
            MIN_CTX = 4
        c = p.get("ctx") or {}
        if not isinstance(c, dict):        # 12-25 殿本 AI 批有 ctx 写成字符串的事件：当没带上下文，不放（原先 .get 崩了整本）
            c = {}
        if _real_n(c.get("L", "")) + _real_n(c.get("R", "")) < MIN_CTX:
            return False, "刻形通道半格：事件没带足够上下文，不放"
        return True, "刻形通道"
    if p.get("basis") == "blind2":
        from .release_write_guard import blind2_problem
        why = blind2_problem({**p, "shape": ch}, batch=batch, batch_open=jiazhu_batch_open)
        if why:
            return False, why
        try:
            from .ctx_window import MIN_CTX
        except ImportError:
            MIN_CTX = 4
        c = p.get("ctx") or {}
        if not isinstance(c, dict):        # 12-25 殿本 AI 批有 ctx 写成字符串的事件：当没带上下文，不放（原先 .get 崩了整本）
            c = {}
        if _real_n(c.get("L", "")) + _real_n(c.get("R", "")) < MIN_CTX:
            return False, "两路盲看半格：事件没带足够上下文，不放"
        if p.get("hold_flag") or str(p.get("pending_reason") or "").startswith(("variant_tie", "iron_near_pair", "diff_hold")):
            return False, "卡上有 variant_tie／iron_near_pair／diff_hold 标记"
        from .release_write_guard import collocation_conflict
        why = collocation_conflict(ch, str(c.get("L") or ""), str(c.get("R") or ""))
        if why:
            return False, f"前后字搭配矛盾：{why}"
        return True, "两路盲看通道"
    return jiazhu_ai_allowed(ch, p)


def _runtime_list(path):
    """放行名单按 ai_hold_dir 的口径取（缺省读 manager dev 最新版，不只读版本自带那份）；名单读不到＝None，调用方按不在名单。"""
    try:
        return _ahd.resolve(path)
    except _ahd.TablesUnavailable:
        return None


def jiazhu_batch_open(batch) -> bool:
    """夹注格 AI 暂停期间，点名批次（``夹注格AI放行批.txt``，一行一个批名，# 注释）的 AI 放行照常落（GM3 12-23：康熙 03/04 册 KX 逐格看图＋CV4 独立抽看的名单批，
    不整册放开；批名精确匹配，``~`` 之后的分片后缀不计）。人裁高于 AI 的规则不变，撤放行名单仍拦。"""
    from .jiazhu_batch_list import batch_listed
    f = _runtime_list(_JB)
    return bool(f) and batch_listed(batch, f)


def recheck_batch_listed(batch) -> bool:
    """复审格 AI 放行批次名单（``复审AI放行批.txt``，精确匹配，剥离 ``~`` 分片后缀；读不到＝不在名单）。
    U2 方案 B：对于 ``a/b`` 夹注半格，本名单不绕过 ``jiazhu_batch_open`` / ``夹注格AI暂停.txt``。"""
    from .jiazhu_batch_list import recheck_batch_listed as _rbl
    f = _runtime_list(_RB)
    return bool(f) and _rbl(batch, f)


def recheck_origin_allowed(origin) -> bool:
    """复审格 AI 放行原因名单（``复审AI放行原因.txt``，精确匹配 ``^[a-z0-9_]{1,64}$``；读不到＝不放行）。"""
    from .jiazhu_batch_list import recheck_origin_allowed as _roa
    f = _runtime_list(_RO)
    return bool(f) and _roa(origin, f)


def is_jiazhu_key(key) -> bool:
    import re
    return bool(re.search(r"[ab]$", str(key or "")))


_N = _F.with_name("AI不落格.tsv")


def ai_no_land_cells(ws: str, vol: str) -> set[str]:
    """书线核图后给的「AI 字不落」格（``AI不落格.tsv``：ws、册、格号〔页:列:格，无册前缀〕、原因）。册号 '4'／'04'／'004' 按数字对。
    和 ``撤放行格.tsv`` 不同：这里按格号排除，不管 AI 给什么字。"""
    out: set[str] = set()
    try:
        for ln in _ahd.read_text(_N).splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 3 and c[0] == ws and _same_vol(c[1], vol):
                out.add(c[2].strip())
    except OSError:
        pass
    return out


def ai_no_land_us(ws: str, vol: str) -> set[int]:
    """``AI不落格.tsv`` 的第 5 列（可选）u：按（册, u）排除，格号变了（补整列、换包平移）也认得出同一格（GM4 12-23，GM2 查出五册整列平移后按格号会错位）。
    没有第 5 列的旧行只靠格号。册号 '4'／'04'／'004' 按数字对。"""
    out: set[int] = set()
    try:
        for ln in _ahd.read_text(_N).splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 5 and c[0] == ws and _same_vol(c[1], vol) and c[4].strip().isdigit():
                out.add(int(c[4]))
    except OSError:
        pass
    return out


def ai_no_land_missing_u(ws: str, vol: str) -> list[tuple]:
    """``AI不落格.tsv`` 里本册（ws、册）没有 u 列的行 → [(格号, 原因)]。册首发前必须补上 u：只按格号挡，换包、补整列后格号一变就静默失效
    （GM4 12-28；首发之后书文里的格才有 u，所以首发那一步拦下点名，补完再放）。"""
    out = []
    try:
        for ln in _ahd.read_text(_N).splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 3 and c[0] == ws and _same_vol(c[1], vol) \
                    and not (len(c) >= 5 and c[4].strip().isdigit()):
                out.append((c[2].strip(), c[3].strip()[:40] if len(c) > 3 else ""))
    except OSError:
        pass
    return out


def ai_no_land_rows(ws: str, vol: str) -> list[tuple]:
    """``AI不落格.tsv`` 本册（ws、册）里带 u 的行 → [(格号, u)]（格号可为 ``-``，只按 u 挡）。首发时拿它核现行包（GM4 12-28：u 来自待审卡不来自书文）。"""
    out = []
    try:
        for ln in _ahd.read_text(_N).splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 5 and c[0] == ws and _same_vol(c[1], vol) and c[4].strip().isdigit():
                out.append((c[2].strip(), int(c[4])))
    except OSError:
        pass
    return out


def ai_no_land_stale(cells_of) -> list[tuple]:
    """``AI不落格.tsv`` 里「格号和 u 两头都对不上现行书文」的行（GM4 12-28：格号过期、没有 u 就静默失效，要报警不能静默放过）。
    ``cells_of(ws, vol)`` → ``{格号: u}``（现行书文）；读不到这一册返回 None（册还没首发等，不算过期）。
    判定：格号不在现行书文里，且（行没有 u，或该 u 也不在现行书文里）→ 这行已经挡不住任何格，报出来。
    格号不在但 u 还在＝靠 u 仍挡得住（不报）。→ [(ws, 册, 格号, u 或 "")]。"""
    out = []
    cache: dict = {}
    try:
        lines = _ahd.read_text(_N).splitlines()
    except OSError:
        return out
    for ln in lines:
        c = ln.split("\t")
        if not ln.strip() or ln.startswith("#") or len(c) < 3:
            continue
        ws, vol, key = c[0], c[1], c[2].strip()
        u = c[4].strip() if len(c) >= 5 and c[4].strip().isdigit() else ""
        k = (ws, str(int(vol)) if vol.isdigit() else vol)
        if k not in cache:
            cache[k] = cells_of(ws, vol)
        m = cache[k]
        if m is None:
            continue
        if key in m:
            continue
        if u and int(u) in set(v for v in m.values() if v is not None):
            continue
        out.append((ws, vol, key, u))
    return out


_R = _F.with_name("撤放行格.tsv")


def retracted(ws: str, book: str) -> dict[int, frozenset]:
    """已撤放行的 AI 字 {u: {旧字}}（``撤放行格.tsv``：ws、册、u、旧字逗号分隔）。册号 '60'／'060' 按数字对。"""
    out: dict[int, set] = {}
    try:
        for ln in _ahd.read_text(_R).splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 4 and c[0] == ws and _same_vol(c[1], book):
                out.setdefault(int(c[2]), set()).update(x for x in c[3].split(",") if x)
    except OSError:
        pass
    return {u: frozenset(v) for u, v in out.items()}


_PH = _F.with_name("分形待点选不换.tsv")


def pair_holds(ws: str, book: str) -> dict[str, frozenset]:
    """已定「按刻形分」、还没点选完的字对：现行文本是旧字、新包字是新字（逗号分隔）时，没有人裁／手改保护的格保持旧字
    （``分形待点选不换.tsv``：ws、册（* 或册号，按数字对）、旧字、新字、原因）。→ {旧字: {新字}}。点选完成后删对应行。
    起因：撤了归一（變→𬽠 等）后，机器原读法露出来，没有裁定的格换包会被改（全唐文 061 重算 13 格，QTW 12-29）。"""
    out: dict[str, set] = {}
    try:
        for ln in _ahd.read_text(_PH).splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 4 and c[0] == ws and (c[1] == "*" or _same_vol(c[1], book)):
                out.setdefault(c[2], set()).update(x for x in c[3].split(",") if x)
    except OSError:
        pass
    return {k: frozenset(v) for k, v in out.items()}


def _same_vol(a: str, b: str) -> bool:
    return a == b or (a.isdigit() and b.isdigit() and int(a) == int(b))


def guard_problem() -> str | None:
    """放行／不落表删行闸（``ai_hold_guard``）的结论；没问题 None。读不出来（含模块出错）＝按有问题处理，不放。"""
    try:
        from . import ai_hold_guard as G
        return G.problem()
    except Exception as e:  # noqa: BLE001
        return f"删行闸出错（{type(e).__name__}: {str(e)[:60]}），不落"


def block_new(ws: str, book: str, client=None) -> dict[int, frozenset]:
    """换包／land 落文本前的拦字表 {u: {不许从新包写进来的字}}：①已撤放行的旧字（``retracted``）；
    ②该 ws 在暂不落名单里有规则时，本册命中名单批次的 AI 级 confirm 值（同 u 无人裁才拦）。名单为空、读不到库就只剩①。"""
    _g = guard_problem()
    if _g:
        raise RuntimeError(f"放行／不落表删行闸：{_g}；换包／落字停下，等人核")     # 换包、落字取拦字表时同一道闸
    out = {u: set(v) for u, v in retracted(ws, book).items()}
    if any(w == ws for w, _p, _r in hold_rules()):
        try:
            from .decisions_client import DecisionsClient
            dc = client or DecisionsClient()
            from .volkey import spellings
            names = set(spellings(book))

            def pull(level):
                rows = []
                for b in names:
                    cur = 0
                    while True:
                        page, cur, more = dc.rows_page(ws, since_seq=cur, level=level, book=b)
                        rows += [r for r in page if r.get("kind") == "confirm" and r.get("u") is not None]
                        if not more:
                            break
                return rows
            hum = {int(r["u"]) for lv in ("human", "reader") for r in pull(lv) if lv == "human" or RV.reader_confirmed({**r, "level": "reader"})}
            for r in pull("ai"):
                if r.get("value") and int(r["u"]) not in hum and held(ws, r.get("batch"), "ai"):
                    out.setdefault(int(r["u"]), set()).add(r["value"])
        except Exception as e:  # noqa: BLE001 —— 读不到库（400、5xx、超时都一样）：这道闸读不到就不落，抛出，调用方停下重试，不退回已撤清单继续放（GM3 12-23）
            if getattr(e, "status", getattr(e, "code", None)) == 400:
                raise
            raise RuntimeError(f"拦字表读中心库失败（{type(e).__name__}: {e}），不落，稍后重试") from e
    return {u: frozenset(v) for u, v in out.items()}


_REV = _F.with_name("已复核批.tsv")


def reviewed_batches(ws: str) -> dict[str, str]:
    """已复核的 AI 放行批 {批名: 复核人}（``已复核批.tsv``，精确批名）。定时收单只对这些批带 --include-ai。"""
    out = {}
    try:
        for ln in _ahd.read_text(_REV).splitlines():
            c = ln.split("\t")
            # 第 6、7 列＝书线同意人、依据位置，空着不生效（旧行标「旧例」）：登记＝定时收单自动落书文，要有书线点头的出处
            if ln.strip() and not ln.startswith("#") and len(c) >= 7 and c[0] == ws and c[5].strip() and c[6].strip():
                out[c[1]] = c[2]
    except OSError:
        pass
    return out


def is_reviewed(ws: str, batch: str | None) -> bool:
    """先按完整批名精确查（登记「X~basis」只放 X~basis，不让老名 X 跟着放开），查不到再还原成老名查（老名登记过，~basis 照旧算复核）。"""
    if not batch:
        return False
    rb = reviewed_batches(ws)
    return str(batch) in rb or base_batch(batch) in rb


def ai_auto_landable(ws: str, r: dict | None) -> tuple[bool, str]:
    """结构化 AI 裁定（如 3a 文意裁定）是否可免登 ``已复核批.tsv`` 自动认领。

    只替代「按批名手动登记白名单」这一层；``暂不落AI批次.tsv`` 黑名单、``AI不落格.tsv``、
    ``撤放行格.tsv``、``ai_overwrite_hold``（GUJI-886）、人裁永远优先、开卡时间闸等照旧生效。
    无合法 ``basis_class`` 的历史老批仍须走 ``已复核批.tsv``。
    """
    if not isinstance(r, dict):
        return False, "决定行不是对象"
    batch = r.get("batch")
    vol = r.get("book") or r.get("vol")
    u = r.get("u")
    ch = str(r.get("shape") or r.get("value") or r.get("char") or "")
    key = r.get("k") or r.get("cell_key") or r.get("cellKey") or r.get("a") or ""
    if held(ws, batch, "ai", vol=vol, u=u, char=ch):
        return False, "命中暂不落AI批次黑名单"
    pj = r.get("pj") if "pj" in r else r.get("extra")
    if isinstance(pj, str):
        try:
            pj = json.loads(pj)
        except ValueError:
            pj = {}
    pj = pj if isinstance(pj, dict) else {}
    ev_p = (pj.get("_ev") or {}).get("p") if isinstance(pj.get("_ev"), dict) else {}
    ev_p = ev_p if isinstance(ev_p, dict) else {}
    cls = pj.get("basis_class") or ev_p.get("basis_class") or r.get("basis_class")
    if not BC.valid_class(cls):
        return False, "缺少合法 basis_class（历史老批须登已复核批）"
    basis_note = str(pj.get("basis_note") or ev_p.get("basis_note") or r.get("basis_note") or "")
    if cls == BC.WENYI:
        if not _QUOTE_RE.search(basis_note):
            return False, "文意类缺少原文引句「…」（≥4 字）"
    elif cls == BC.USER_RULE:
        if not basis_note.strip():
            return False, "用户定口径缺少依据出处"
    elif cls in (BC.REF_SAME, BC.MACHINE_SAME):
        ref = pj.get("ref") or ev_p.get("ref")
        mach = pj.get("machine") or ev_p.get("machine")
        if not ch or not basis_class_backed(cls, ch, ref, mach, basis_note):
            return False, f"{cls} 缺少匹配的目标字依据"
    if is_jiazhu_key(key) and jiazhu_ai_paused():
        if jiazhu_ai_hard_stop():
            return False, "夹注格(a/b)AI全停"
        ok_jz, why_jz = (jiazhu_batch_cell_ok(ch, pj, batch=batch) if jiazhu_batch_open(batch)
                         else jiazhu_ai_allowed(ch, pj))
        if not ok_jz:
            return False, why_jz
    return True, f"structured:{cls}"


def held_vols(ws: str) -> dict[str, str]:
    """暂缓册 {册: 原因}：账校准登记表里 机制=skip_vol_hold、状态=暂停 的行（覆盖对象＝册号；12-27 起不再读 暂缓册.tsv）。"""
    from . import account_registry as _R
    return _R.vol_holds("skip_vol_hold", ws)


_BH = _F.with_name("不落人裁格.tsv")


def blocked_human(ws: str, book: str, u: int) -> str | None:
    """这格的人裁不许 land-web 落（``不落人裁格.tsv``：ws、册、u、原因）：人裁记录本身不改，只拦落字。解除＝删那一行。命中返回原因。"""
    try:
        for ln in _ahd.read_text(_BH).splitlines():
            c = ln.split("\t")
            if ln.strip() and not ln.startswith("#") and len(c) >= 3 and c[0] == ws and _same_vol(c[1], book) and c[2].strip() == str(u):
                return c[3] if len(c) > 3 else "不落"
    except OSError:
        pass
    return None


#: 易混对（GM3 12-23，总管 12-23 定）：只有「机器首选相同」这一条第二证据时，属这些对的不算第二证据
EASY_CONFUSED_PAIRS = frozenset(frozenset(x) for x in ("丸九", "太大", "干千", "正止", "己已", "已巳", "己巳", "日曰", "戌戍", "千于", "未末", "祇祗", "侯候"))
_PLACEHOLDERS = "〓□▣○"


def _real_n(s: str) -> int:
    return sum(1 for c in (s or "") if c not in _PLACEHOLDERS and not c.isspace())


def jiazhu_ai_allowed(ch: str, p: dict | None, *, variants=None) -> tuple[bool, str]:
    """夹注半格（a/b）的 AI 级放行，满足下面全部条件才解除暂停、照用户 12-10「C 全放开」落字（GM3 12-23，总管令）：
    ① 事件载荷带 ``ctx``（写入时判断所用的前后文），L+R 真字 ≥ ``MIN_CTX``——也就是在带空上下文闸的版本上写出的，老事件没有 ctx＝不放；
    ② 第二证据：AI 字等于整理本字（``ref``）；或等于机器首选（``machine``）且与其他候选字不构成易混对（丸九、太大、干千、正止…）；
       （12-27 起 glyph_wenyi 通道对夹注关闭，见下 §25）
    ③ 不是异体对（登记表 variant）、没有 hold_flag（variant_tie／iron_near_pair）、没有 diff_hold。
    人裁压着的格由 land-web 自己的「AI 不盖人裁」处理，这里不管。返回 (放不放, 原因)。"""
    p = p or {}
    if isinstance(p, str):
        import json as _j
        try:
            p = _j.loads(p)
        except ValueError:
            p = {}
    if not ch:
        return False, "没有字"
    try:
        from .ctx_window import MIN_CTX
    except ImportError:
        MIN_CTX = 4
    c = p.get("ctx") or {}
    if not isinstance(c, dict):        # 12-25 殿本 AI 批有 ctx 写成字符串的事件：当没带上下文，不放（原先 .get 崩了整本）
        c = {}
    if _real_n(c.get("L", "")) + _real_n(c.get("R", "")) < MIN_CTX:
        return False, "事件没带足够上下文（老事件或空上下文），半格不放"
    if p.get("hold_flag") or str(p.get("pending_reason") or "").startswith(("variant_tie", "iron_near_pair", "diff_hold")):
        return False, "卡上有 variant_tie／iron_near_pair／diff_hold 标记"
    # glyph_wenyi（文意＋看图）通道对夹注关闭（用户 12-24「AI 看图不算放行依据」，GM3 12-27）：夹注只走 §25（整理本同字＋两路文意）
    ref, mach = (p.get("ref") or ""), (p.get("machine") or "")
    from .cand_gate import ref_missing_hold                  # 整理本字不在候选里、放行字又≠整理本字：候选缺字，任何第二证据都不放（CV3 713）
    _why = ref_missing_hold(ch, ref, p.get("cand"))
    if _why:
        return False, _why
    others = {x for x in (ref, mach, *(p.get("cand") or "")) if x and x != ch and x not in _PLACEHOLDERS}
    if variants is None:
        try:
            from .near_pairs import registry_variant_pairs
            variants = registry_variant_pairs()
        except Exception:  # noqa: BLE001
            variants = frozenset()
    if any(frozenset((ch, x)) in variants for x in others):
        return False, "与其他候选互为异体，须看图"
    # §25（CV0 12-25，用户 GUJI-817）：整理本同字之外，还要「文意两路都高把握同字、非专名」成立（glyph_wenyi 通道上面已处理）；
    # §25 第二证据本是二选一；「剔刻例后字形库首选仍同字且领先≥0.02」那条不是漏了、是载荷里没有重比首选与分差（口径没变，见 doc AI放行规则 §25），取得到之前走那条的按不放（GM3 12-27，0.8.199）。只凭整理本／机器首选同字不放。
    if not (ref and ch == ref and ref not in _PLACEHOLDERS):
        return False, "没有第二证据（AI 字不是整理本字）"
    routes = p.get("routes") or []
    if p.get("basis") == "wenyi_2lu" and isinstance(routes, list) and len(routes) >= 2 and all(
            isinstance(q, dict) and q.get("char") == ch and q.get("conf") == "high" and not q.get("both") and not q.get("isname") for q in routes[:2]):
        ms = [str(q.get("model") or p.get("model") or "").strip().lower() for q in routes[:2]]
        if all(ms):                       # 读得到两路的模型就要核：同一模型两路只算一份文意证据（用户 12-22；GM3＋GM4 12-28）；读不到不拦（老事件按原样）
            from .release_write_guard import _same_model_all
            if _same_model_all(ms):
                return False, "文意两路是同一个模型，只算一份文意证据，缺 §25 第二证据（要两个不同模型各判一路）"
        return True, "AI 字＝整理本字，且文意两路高把握同字（§25）"
    return False, "只有整理本同字，缺 §25 第二证据（文意两路高把握同字，或字形领先≥0.02——载荷查不到）"


# ── 书线「本书自审」放行（GM2 12-24，默认关；MJ 转述用户 12-24「具体的字你自己（审）」，启用前要消息出处＋CV0／GM3 无异议）──
_SELF = _F.with_name("书线看图放行格.tsv")
SELF_REVIEW_ENV = "GUJI_SELF_REVIEW"       # 逗号分隔的书 ID（ws），只对这些书启用；不设＝清单有行也不生效；没有「全开」写法（Book／协调者 12-24：先只试脉经）
SELF_REVIEW_BASIS_OK = frozenset({"整理本同字", "参校同字", "上下文文意", "机器首选同字"})   # 自审登记的独立依据类别（看图只作佐证）
SELF_REVIEW_OK = "看清"                     # 看图结论只认这一个；看不清／存疑的不放，进待审


import re as _re

_SRC_OK = _re.compile(r"[/\\]|\.(?:tsv|png|jpe?g|md|json|pdf|txt)\b|cmsg_\w+|evt_\w+|GUJI-\d+", _re.I)


def pair_blocked(a: str, b: str) -> str | None:
    """自审路径的同义异体／混用字闸（GM4 12-24）：两字是异体对（cv 异体关系、形近字组登记表 variant）、在同一拆判字组、或是易混对（EASY_CONFUSED_PAIRS）→ 返回原因，
    一律拒、转待审；要不要放由总负责定。读不到 cv／登记表也拒（宁拦不放）。"""
    if not a or not b or a == b:
        return None
    if frozenset((a, b)) in EASY_CONFUSED_PAIRS:
        return f"「{a}」「{b}」是易混对"
    try:
        from ._cv import SHAPE_GROUPS, are_variants
        from .near_pairs import registry_variant_pairs
        if are_variants(a, b) or frozenset((a, b)) in registry_variant_pairs():
            return f"「{a}」「{b}」是异体对"
        if any(a in g.members and b in g.members for g in SHAPE_GROUPS.values()):
            return f"「{a}」「{b}」在同一拆判（混用）字组"
    except Exception as e:  # noqa: BLE001
        return f"异体／混用字闸读不到（{type(e).__name__}），不放"
    return None


def self_review_enabled(ws: str) -> bool:
    import os
    return ws in {x.strip() for x in os.environ.get(SELF_REVIEW_ENV, "").split(",") if x.strip()}


def self_review_rows(ws: str) -> dict[tuple[str, int], dict]:
    """书线看过原图的逐格清单 ``书线看图放行格.tsv``：ws、册、u、字、现字、看图结论、复核会话、依据出处（用户原话或消息出处）、日期。
    列必须齐全（缺任何一列不生效）；没有通配、不按批；同 (册, u) 以最后一行为准。夹注格（a/b）这一类不进（等 CV0 第二证据口径）。"""
    out: dict[tuple[str, int], dict] = {}
    try:
        for ln in _ahd.read_text(_SELF).splitlines():
            c = [x.strip() for x in ln.split("\t")]
            if not ln.strip() or ln.startswith("#") or len(c) < 8 or c[0] != ws or not all(c[:8]) or not c[2].isdigit() or len(c[3]) != 1:
                continue
            if not _SRC_OK.search(c[7]):         # 依据出处必须含文件路径或消息号（GM4 12-24），否则登记不生效
                continue
            out[(str(int(c[1])) if c[1].isdigit() else c[1], int(c[2]))] = {"ch": c[3], "cur": c[4], "concl": c[5], "session": c[6], "src": c[7],
                                                                           "checker": c[9] if len(c) > 9 else "",   # 抽查人：可空、不影响放行，只用来核「抽查人≠登记会话」
                                                                           "ref": c[10] if len(c) > 10 else "",     # 登记时整理本字（该处整理本没字写「-」）：事件载荷没带 ref 时用它核候选缺字闸
                                                                           "cand": c[11] if len(c) > 11 else "",    # 登记时的候选字串（整理本字≠放行字时必填）
                                                                           "basis": c[12] if len(c) > 12 else "",   # 独立依据类别：整理本同字／参校同字／上下文文意（看图只作佐证，不算依据；用户 12-24 13:44 PST）
                                                                           "basis_note": c[13] if len(c) > 13 else "",
                                                                           "machine": c[14] if len(c) > 14 else ""}   # 登记时机器首选（依据写「机器首选同字」时必填，和包里的机器首选机械比对）   # 上下文文意要写出处（文件路径或消息号）
    except OSError:
        pass
    return out


def self_reviewed(ws: str, book: str, u, char: str, key: str | None = None, cur: str | None = None, p=None) -> tuple[bool, str]:
    """这个 AI 字（册 book 的 u、字 char）有没有书线看图登记。启用开关没开、夹注格、u 不是整数、字对不上、结论不是「看清」、
    给了现字而与登记的现字对不上（换包／改字后过期），一律不放，原因写回。返回 (放行?, 原因)。"""
    if not self_review_enabled(ws):
        return False, "本书自审没对这本书启用"
    _g = guard_problem()
    if _g:
        return False, f"放行／不落表删行闸：{_g}"
    if is_jiazhu_key(key):
        return False, "夹注半格不走本书自审（等第二证据口径）"
    if char in "己已巳":                    # 图上分不出（脉经 AI 格核查 12-24：抽 76 格，己／已／巳 7 格看不出），走文意，不走自审
        return False, "己／已／巳图上分不出，不走本书自审，走文意"
    try:
        u = int(u)
    except (TypeError, ValueError):
        return False, "u 不是整数"
    b = str(int(book)) if str(book).isdigit() else str(book)
    row = self_review_rows(ws).get((b, u))
    if row is None:
        return False, "不在书线看图放行格清单"
    if row["ch"] != char:
        return False, f"登记字「{row['ch']}」≠ 裁定字「{char}」"
    if row["concl"] != SELF_REVIEW_OK:
        return False, f"看图结论「{row['concl']}」不是「{SELF_REVIEW_OK}」"
    if cur is not None and row["cur"] != cur:
        return False, f"登记的现字「{row['cur']}」≠ 书文现字「{cur}」（登记过期）"
    why = pair_blocked(char, cur if cur is not None else row["cur"])
    if why:
        return False, f"{why}，自审不放，转待审"
    # 独立依据（用户 12-24 13:44 PST「AI 只看图认字不算放行依据」，适用所有书、所有 AI 放行；CV0 21:51Z 定：这是固定要求，写死，不随 vision_only_basis 表放宽而取消）：
    # 登记必须另有一条看图以外的依据——整理本／参校本同字，或上下文文意（写出处）；看图只作佐证。
    cat = row.get("basis") or ""
    if cat not in SELF_REVIEW_BASIS_OK:
        return False, f"缺独立依据（AI 只看图认字不算放行依据；登记表第 13 列要写 {'／'.join(sorted(SELF_REVIEW_BASIS_OK))}，现为「{cat or '空'}」），自审不放，转待审"
    if cat == "上下文文意" and not _SRC_OK.search(row.get("basis_note") or ""):
        return False, "上下文文意要在第 14 列写出处（文件路径或消息号），自审不放，转待审"
    # 12-24（GM4／协调者核）：自审路径也过候选缺字闸，并核放行字与整理本字、机器首选的同义异体／混用对。
    # 依据（整理本字 ref、候选 cand、机器首选 machine）取事件载荷 p，载荷没带的用登记表第 11、12 列；两处都没有＝核不了，不放、单列（GM3 12-24：缺键不落，不能当作通过）。
    if isinstance(p, str):
        import json as _j
        try:
            p = _j.loads(p)
        except ValueError:
            p = None
    pd = p if isinstance(p, dict) else {}
    ref = pd["ref"] if "ref" in pd else (row.get("ref") or None)
    if ref == "-":                                   # 登记表里「-」＝该处整理本没字
        ref = ""
    cand = pd.get("cand") or row.get("cand") or ""
    if ref is None:
        return False, "缺整理本字依据（事件载荷和登记表都没带 ref；该处整理本没字写「-」），自审不放，转待审"
    from .cand_gate import is_real, ref_missing_hold
    if (row.get("basis") or "") == "机器首选同字":      # 机器首选同字：登记表手填的机器首选要＝放行字，且和包里的机器首选机械比对一致（包读不到＝不信）；对同义异体不算数（上面已一律拒）
        mc = pd.get("machine") or row.get("machine") or ""
        if mc != char or pack_machine_char(ws, book, key, u) != mc:
            return False, f"独立依据写「机器首选同字」，但机器首选「{mc or '空'}」≠ 放行字「{char}」或与现行包的机器首选对不上（包里读不到也不信），自审不放，转待审"
    if (row.get("basis") or "") in ("整理本同字", "参校同字") and ref != char:
        return False, f"独立依据写「{row.get('basis')}」，但整理本／参校本字「{ref or '空'}」≠ 放行字「{char}」，自审不放，转待审"
    from .near_pairs import non_variant_chars
    if char in non_variant_chars():                  # 通假／异义对（0.8.142）：文意之外机器首选也必须是放行字；整理本同字不算依据；读不到首选不放（CV0 12-24 22:29Z）
        _mc = pd.get("machine") or registry_machine_trusted(ws, book, u, key) or ""
        why = tongjia_hold(char, _mc, cur if cur is not None else row.get('cur'))
        if why:
            return False, f"{why}，自审不放，转待审"
    if is_real(ref) and ref != char and not cand:
        return False, "缺候选依据（整理本字≠放行字，载荷和登记表都没带 cand），自审不放，转待审"
    why = ref_missing_hold(char, ref if is_real(ref) else "", cand)
    if why:
        return False, f"{why}，自审不放，转待审"
    # 登记过的同义异体对，自审一律拒收转待审：文意、整理本同字、参校同字都不算它的独立依据，只按字形判（GUJI-869；CV0 21:51Z）。
    # 放行字与书文现字、整理本字、机器首选、候选里任何一个是登记的同义异体对，都拒。
    for nm, o in (("书文现字", cur if cur is not None else row.get("cur")), ("整理本字", ref if is_real(ref) else ""), ("机器首选", pd.get("machine") or ""), *((f"候选「{c}」", c) for c in (cand or ""))):
        if o and len(o) == 1 and o != char and registered_variant(char, o, include_tongjia=(nm == "书文现字")):   # 与书文现字的通假对仍拦（不改现字）；与整理本／首选／候选的通假对交 tongjia_hold 看首选
            return False, f"「{char}」「{o}」是登记过的同义异体对（{nm}），同义异体只按字形判，自审一律不收，转待审"
    if cand and char not in cand:                     # 放行字自己不在候选里：机器没把这个字当过候选，整理本没字也不能放（GM2 12-24，脉经 6:51:7:19 匱、6:52:10:11 檀）
        return False, f"放行字「{char}」不在候选「{cand}」里，自审不放，转待审"
    for nm, o in (("ref", ref if is_real(ref) else ""), ("machine", pd.get("machine") or "")):
        if o and len(o) == 1 and o != char:
            why = pair_blocked(char, o)
            if why:
                return False, f"{why}（与{'整理本字' if nm == 'ref' else '机器首选'}），自审不放，转待审"
    return True, ""


def _pack_vol_dir(ws: str, book: str):
    """工作区里该书该册的产物目录 ``<工作区>/products/<册>``；工作区取环境变量 GUJI_WORKSPACE（目录名以 ws 开头）或 GUJI_WORKSPACE_ROOT（缺省 /home/user/guji-workspace）下以 ws 开头的唯一目录。找不到＝None。"""
    import os
    from pathlib import Path
    cands = []
    w = os.environ.get("GUJI_WORKSPACE")
    if w and Path(w).name.startswith(str(ws)):
        cands.append(Path(w))
    root = Path(os.environ.get("GUJI_WORKSPACE_ROOT", "/home/user/guji-workspace"))
    try:
        cands += sorted(d for d in root.iterdir() if d.is_dir() and d.name.startswith(str(ws)))
    except OSError:
        pass
    vol = str(book).zfill(2) if str(book).isdigit() and len(str(book)) < 2 else str(book)
    for d in cands:
        for n in dict.fromkeys((vol, str(book), str(book).zfill(2), str(book).zfill(3))):
            if (d / "products" / n).is_dir():
                return d / "products" / n
    return None


_PACK_SESSION: dict | None = None


class pack_session:
    """批量读包时的册级缓存（CV0／协调者 12-24：书线清单动辄上千格，一格 1.4 秒多半是每格都重读 book-text 和重核标签）：
    ``with pack_session():`` 里，一册的 book-text 索引只读一次、本机包与中心 main 标签只核一次（结果记在会话里）。
    **写之前要在会话外再核一次**（``_pack_main_problem`` 不带缓存）。出了 with 缓存即丢，不影响别的调用方（自审、落字照旧每次核）。"""

    def __enter__(self):
        global _PACK_SESSION
        self._prev, _PACK_SESSION = _PACK_SESSION, {}
        return self

    def __exit__(self, *a):
        global _PACK_SESSION
        _PACK_SESSION = self._prev


def _cur_addr(ws: str, book: str, u) -> str | None:
    """按 u 取书文现址（统一取格工具 cell_at：u→现址，核不上＝None，绝不取邻格）。测试里 monkeypatch。"""
    try:
        from .cell_at import Vol, book_id
        if _PACK_SESSION is not None:
            v = _PACK_SESSION.get(("vol", ws, str(book)))
            if v is None:
                v = _PACK_SESSION[("vol", ws, str(book))] = Vol(book_id(ws), str(book))
        else:
            v = Vol(book_id(ws), str(book))
        got = v.by_u.get(int(u))
        return got[0] if got else None
    except Exception:  # noqa: BLE001
        return None


def vol_unlanded(ws: str, book: str) -> bool:
    """这册在 book-text 里一格都没有（还没首发入库）。读不到＝False（按已入书文处理，更严）。"""
    try:
        from .cell_at import Vol, book_id
        if _PACK_SESSION is not None:
            v = _PACK_SESSION.get(("vol", ws, str(book)))
            if v is None:
                v = _PACK_SESSION[("vol", ws, str(book))] = Vol(book_id(ws), str(book))
        else:
            v = Vol(book_id(ws), str(book))
        return not v.by_u
    except Exception:  # noqa: BLE001
        return False


def _unlanded_u_ok(ws: str, book: str, bare: str, u) -> bool:
    """未首发的册没有书文现址可对：改按身份账（u_map）核「格键↔u」，对不上＝False，绝不取邻格。"""
    if not vol_unlanded(ws, book):
        return False
    try:
        from .u_stamp import u_map
        from .uid.ledger import ledger_book_name
        return int(u_map(ledger_book_name(str(book)), [bare]).get(bare)) == int(u)
    except Exception:  # noqa: BLE001
        return False


def _bare_key(key: str | None) -> str | None:
    parts = str(key or "").split(":")
    if len(parts) == 4:
        parts = parts[1:]
    return ":".join(parts) if len(parts) == 3 else None


_UID_INV: dict = {}


def _uid_ledger(book: str) -> dict | None:
    """册的身份账现行切分的 {u: 格号（不带册前缀）}；册没账＝None（调用方走按格号的老路）。按账文件修改时间缓存。"""
    try:
        import importlib       # 晚绑定：ai_hold 不能静态 import cell_ref／uid.ledger（会拉进 import 环，test_import_cycles）
        _ledger = importlib.import_module("guji_manager.cell_ref")._ledger
        ledger_book_name = importlib.import_module("guji_manager.uid.ledger").ledger_book_name
        led = _ledger(ledger_book_name(str(book)))
        if led is None or not led.exists:
            return None
        k = (led.book, getattr(led, "path", None) and led.path.stat().st_mtime_ns)
        hit = _UID_INV.get(k)
        if hit is None:
            hit = _UID_INV[k] = {int(u): c for c, u in led.u_map().items()}
        return hit
    except Exception:  # noqa: BLE001
        return None


def _pack_cell(ws: str, book: str, key: str | None, u) -> tuple | None:
    """(册产物目录, 包里的格 id)。u 给了：书文现址（按 u）必须＝事件的格键，否则 None（防 a/b 取反、错格、换包后串格）；没给 u 不核（只供测试）。"""
    a = _bare_key(key)
    d = _pack_vol_dir(ws, book)
    if not a or d is None:
        return None
    # 按 u 对包（CV0 12-25 1094）：有些册书文是旧切分、包已重切，格号对不上。册有身份账：包里的格 ＝ 账现行切分里这个 u 的格号，
    # 取不到 u、账里没有这个 u 一律停（None），不退回按格号。册没有账的书照旧按格号＋书文现址核。
    led = _uid_ledger(book)
    if led is not None:
        if u is None:
            return None
        a = led.get(int(u))
        if not a:
            return None
    elif u is not None and _cur_addr(ws, book, u) != a and not _unlanded_u_ok(ws, book, a, u):
        return None
    if _PACK_SESSION is not None:
        k = ("main", ws, str(d))
        if k not in _PACK_SESSION:
            _PACK_SESSION[k] = _pack_main_problem(ws, d)
        bad = _PACK_SESSION[k]
    else:
        bad = _pack_main_problem(ws, d)
    if bad:                 # 读的包必须是中心库现行 main 包原样（CV0／协调者 12-24 22:13Z）：副本包、旧包、读不到标签一律不信
        return None
    if _alt_col_of(d, a):
        # 备选切法列：包里这列的格号（首格 slot=-1）和书文（主切号）差一格，按书文地址取会取到邻格（CV4 1159，GM3 12-25）。
        # 有身份账时 a 已是账现行行（定字后 @altN 那份）里这个 u 的格号＝包里的备选号，位置映射就是 u；只要账这页现行行确实是
        # 备选切法（cells_sha 的切分部分带 @alt）就放行；册没账（按书文地址取）或账这页不是备选切法一律照旧停（GM2 12-25）。
        if led is None or "@alt" not in (_uid_page_sha(book, a) or ""):
            return None
    return d, f"{d.name}:{a}"


def _uid_page_sha(book: str, a: str) -> str | None:
    """账现行行（该页）的 cells_sha 切分部分（「+」前）；读不到＝None。a＝页:列:格。"""
    try:
        import importlib
        _ledger = importlib.import_module("guji_manager.cell_ref")._ledger
        ledger_book_name = importlib.import_module("guji_manager.uid.ledger").ledger_book_name
        led = _ledger(ledger_book_name(str(book)))
        line = led.page(int(a.split(":")[0])) if led is not None else None
        return str((line or {}).get("cells_sha") or "").split("+", 1)[0] or None
    except Exception:  # noqa: BLE001
        return None


def pack_cell_id_of_u(ws: str, book: str, u) -> str | None:
    """唯一的「册＋u → 包里格 id」换算（CV0 12-25）：u 经身份账现行行取格号（备选列＝备选号），再加产物目录名作前缀；
    没 u、册没账、账里没这个 u、读的包不是现行 main、备选列但账这页不是备选切法 → None（停，不取邻格，不退回书文地址）。"""
    if u is None:
        return None
    led = _uid_ledger(book)
    if led is None:
        return None
    a = led.get(int(u))
    d = _pack_vol_dir(ws, book)
    if not a or d is None:
        return None
    if _alt_col_of(d, a) and "@alt" not in (_uid_page_sha(book, a) or ""):
        return None
    return f"{d.name}:{a}"


def pack_id_for(vol: str, cell: str, u, d) -> str | None:
    """工具读包用：（册，格号 cell＝页:列:格 或 册:页:列:格，u）→ 包里的格 id（册:页:列:格）；None＝停（不猜）。
    有 u 且册有身份账：取账现行行里这个 u 的格号（备选页＝备选号），备选列还要账这页现行行确实是备选切法；账里没有这个 u → None。
    没 u／册没账：按给的格号，但在备选列上一律停（号可能差一格）。d＝包的册目录（GM3 12-25，判据同 pack_cell_id_of_u）。"""
    vol = str(vol)
    parts = str(cell).split(":")
    bare = ":".join(parts[-3:])
    led = _uid_ledger(vol)
    if led is None:
        return f"{vol}:{bare}"      # 册没账：书文地址＝包地址，保持原行为（取包的一方照旧按号并认备选列）
    if u is not None:
        a = led.get(int(u))
        if not a:
            return None
    else:
        a = bare
        if _alt_col_of(d, a):
            return None         # 册有账但没 u：备选列上的号不能当包里的号用（CV0 12-25）
    if not alt_key_ok(d, vol, a):
        return None
    return f"{vol}:{a}"


def alt_key_ok(d, vol: str, a: str) -> bool:
    """账现行行取来的格号 a（页:列:格）能不能直接拿去查包 d：不在备选列＝能；在备选列，只有账这页现行行确实是备选切法（@alt）才能。"""
    return (not _alt_col_of(d, a)) or "@alt" in (_uid_page_sha(vol, a) or "")


def _alt_col_of(d, a: str) -> bool:
    """格 ``a``（页:列:格，不带册号）所在列在包里是不是改用备选切法的列。读不到页＝False（不影响没有备选的册）。"""
    try:
        from .alt_cut import page_alt_cols
        parts = a.split(":")
        return int(parts[1]) in page_alt_cols(Path(d), int(parts[0]))
    except Exception:  # noqa: BLE001
        return False


_MAIN_LABEL_CACHE: dict = {}


def _central_main_label(ws: str, vol: str) -> str | None:
    """中心库这册现行 main 包标签（进程内缓存 5 分钟）；读不到＝None。"""
    import time
    k = (ws, vol)
    hit = _MAIN_LABEL_CACHE.get(k)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    try:
        from .datastore.packs import main_label
        lab = main_label(vol, ws=ws)
    except Exception:  # noqa: BLE001
        return None
    if lab:
        _MAIN_LABEL_CACHE[k] = (time.time(), lab)
    return lab


def _pack_main_problem(ws: str, d) -> str | None:
    """本机 ``products/<册>`` 是不是中心库现行 main 包原样：``.pack.json`` 记的标签＝中心 main 标签，且取回后一页没再跑过（摘要对得上）。
    不是／读不到标签／读不到中心 main → 原因（调用方当不信、拒收）。"""
    import json as _json
    try:
        mk = _json.loads((d / ".pack.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "本机包没有取包标记（.pack.json），不知道是哪个包"
    try:
        from .datastore.packs import products_digest
        if mk.get("digest") != products_digest(d.parent, d.name):
            return "本机包取回／存出之后又跑过（副本包），不是 main 原样"
    except Exception:  # noqa: BLE001
        return "读不到本机包摘要"
    main = _central_main_label(ws, d.name)
    if not main:
        return "读不到中心库现行 main 标签"
    if mk.get("label") != main:
        return f"本机包是 {mk.get('label')}，中心 main 是 {main}（旧包或副本）"
    return None


def shift_suspect_chars() -> frozenset:
    """圈号错位疑只认的字（config ref_coord_tier.json 的 shift_suspect_chars，缺省「宋」；env GUJI_SHIFT_SUSPECT_CHARS=甲乙 覆盖，空串＝关闭）。
    全书扫描 185 格命中里 178 格是「宋」，其余 7 格是真重复字（氊、主…），不能拦。"""
    import os as _os
    v = _os.environ.get("GUJI_SHIFT_SUSPECT_CHARS")
    if v is not None:
        return frozenset(v.strip())
    try:
        import json as _json
        return frozenset("".join(_json.loads((Path(__file__).resolve().parent / "config" / "ref_coord_tier.json").read_text(encoding="utf-8")).get("shift_suspect_chars", ["宋"])))
    except Exception:  # noqa: BLE001
        return frozenset("宋")


def shift_run_cells(mach: dict, ref: dict, min_run: int = 3, max_shift: int = 2) -> dict:
    """列平移（CV0 12-25 1126）：整理本整段相对包里错开一两格。mach／ref：{格 id: 字}（同一页，id 形如 册:页:列:格[ab]）。
    判法按列（页、列、a／b 侧同组）：把格按格序排；某格 s 的包字（放行字流，读不到才用机器首选流）≠整理本，且包字＝整理本里 s+e 格的字（e 是 ±1、±2，前后都认）；
    同一 e、格序相邻、连续 ≥ min_run 格才算一段平移。短于 min_run（两字互换这类，如 翟／瞿）不算。→ {格 id: 方向 e}。只数两边都有字的格。"""
    cols: dict = {}
    for cid in mach:
        m = _re.match(r"(.*):(\d+):(\d+):(-?\d+)([ab]?)$", cid)
        if m:
            cols.setdefault((m.group(1), m.group(2), m.group(3), m.group(5)), {})[int(m.group(4))] = cid
    out: dict = {}
    for (head, pg, col, sub), slots0 in cols.items():
        # 备选切法列首格 slot 记 −1、主切从 1 起：按列内次序（序号 0,1,2…）比，不拿格号算差（CV4 1159）
        order = sorted(slots0)
        slots = {i: slots0[k] for i, k in enumerate(order)}
        ids = {i: f"{head}:{pg}:{col}:{k}{sub}" for i, k in enumerate(order)}
        def rc(s):
            return (ref.get(ids[s]) or None) if s in ids else None
        flag: dict = {}
        for s, cid in slots.items():
            mc, rr = mach.get(cid), rc(s)
            if not mc or not rr or mc == rr:
                continue
            for e in range(-max_shift, max_shift + 1):
                if e and rc(s + e) == mc:
                    flag.setdefault(s, set()).add(e)
        for e in range(-max_shift, max_shift + 1):
            if not e:
                continue
            run: list = []
            for s in sorted(flag) + [None]:
                if s is not None and e in flag[s] and (not run or s == run[-1] + 1):
                    run.append(s)
                    continue
                if len(run) >= min_run:
                    for x in run:
                        out[slots[x]] = e
                run = [s] if s is not None and e in flag[s] else []
    return out


def _page_streams(d, pg: int):
    """一页的 ({格 id: 机器首选字}, {格 id: 整理本字})；读不到抛异常。"""
    import json as _json
    from .alt_cut import page_alt_cols, pick_columns, align_ref_alt
    from .ref_read import ref_chars
    gm = _json.loads((Path(d) / "glyph_match" / f"p{pg:04d}.json").read_text(encoding="utf-8"))["glyph_match"]
    mach: dict = {}
    for col in pick_columns(gm, page_alt_cols(Path(d), pg)):
        for c in col.get("chars", []):
            cands = c.get("candidates") or []
            x = cands[0] if cands else None
            ch = (x.get("char") if isinstance(x, dict) else x[0]) if x else None
            mach[c["id"]] = ch if isinstance(ch, str) and len(ch) == 1 else None
    ref = ref_chars(align_ref_alt(Path(d), f"p{pg:04d}.json"), list(mach))
    return mach, ref


def _coord_ref(d, pg: int) -> dict:
    """包里 align_ref 的坐标对位整理本字流 {格 id: 字}（cv 的 p_ref／context 用的就是它；公共读法 ref_chars 会按 chars 路径修正，所以平移要看这一份）。"""
    import json as _json
    from .alt_cut import align_ref_alt           # 备选切法的列换成 alt_draft.coord，号和 char_decide／glyph_match 的备选列一套
    raw = align_ref_alt(Path(d), f"p{pg:04d}.json")
    return {x["id"]: x.get("ref_char") for x in raw.get("coord") or [] if x.get("id")}


def _final_stream(d, pg: int, fallback: dict) -> dict:
    """包里 char_decide 的放行字流 {格 id: 字}（平移判的是放行字相对整理本错开；读不到就退回机器首选流）。"""
    import json as _json
    try:
        from .products_io import decide_page_dir, layer as _layer
        raw = _json.loads((decide_page_dir(d, None, f"p{pg:04d}") / f"p{pg:04d}.json").read_text(encoding="utf-8"))
        out = {}
        for c in (_layer(raw) or {}).get("columns") or []:
            for ch in c.get("chars") or []:
                v = ch.get("char")
                if ch.get("id") and isinstance(v, str) and len(v) == 1:
                    out[ch["id"]] = v
        return out or fallback
    except Exception:  # noqa: BLE001
        return fallback


def col_shift_in_dir(d, cid: str) -> str | None:
    """列平移（整理本整段错开一两格，CV0 12-25 1126）：本格在平移段里 ⇒ 返回原因，整理本字不当依据（机器首选本身是对的，不动）。读不到＝None。"""
    try:
        pg = int(cid.split(":")[1])
        m, r = _page_streams(d, pg)
        fin = _final_stream(d, pg, m)
        hits = shift_run_cells(fin, _coord_ref(d, pg))
        if cid not in hits:
            hits = shift_run_cells(fin, r)
        e = hits.get(cid)
        pre = cid.rsplit(":", 1)[0]
        side = cid[-1] if cid[-1] in "ab" else ""
        nums = [int(k.rsplit(":", 1)[1].rstrip("ab")) for k in hits
                if k.rsplit(":", 1)[0] == pre and (k[-1] if k[-1] in "ab" else "") == side]
        start = min(nums) if nums else None
    except Exception:  # noqa: BLE001
        return None
    if not e:
        return None
    return f"整理本整段错位（从第{start}格起错开，可能是该格附近切分错）：本列连续 ≥3 格机器首选＝整理本{'后' if e > 0 else '前'}{abs(e)}格的字，整理本这一段错开了，不当依据"


def shift_suspect_in_dir(d, cid: str, ref: str | None = None, mach: str | None = None) -> str | None:
    """整理本错位疑（圈号格，CV0／GM3 12-25）：校记开头「○」整理本没有，对位把后一格的字对到了圈格上，机器首选又把圈读成同一个字，
    于是「整理本同字＋机器首选同字」两条都假（汉书 39:60:8:9a、41:147:5:7b、31:87:5:16a，图上是圈）。
    判法：本格整理本字＝机器首选字＝X，而同列相邻一格（前或后，夹注同 a／b 侧）整理本无字、机器首选也读成 X ⇒ 返回原因，否则 None。
    只收紧：命中的格，整理本同字和机器首选同字都不当依据（pack_ref_char／pack_machine_char 返回 None）。真叠字（往往、○○）相邻格整理本有字，不命中。"""
    try:
        ref = ref_char_in_dir(d, cid) if ref is None else ref
        mach = machine_char_in_dir(d, cid) if mach is None else mach
        if not ref or ref != mach or ref not in shift_suspect_chars():
            return None
        head, pg, col, tail = cid.split(":")[0], cid.split(":")[1], cid.split(":")[2], cid.split(":")[3]
        m = _re.match(r"(\d+)([ab]?)$", tail)
        if not m:
            return None
        slot, sub = int(m.group(1)), m.group(2)
        for dlt in (1, -1):
            if slot + dlt < 1:
                continue
            nid = f"{head}:{pg}:{col}:{slot + dlt}{sub}"
            if ref_char_in_dir(d, nid) is None and machine_char_in_dir(d, nid) == mach:
                return f"整理本错位疑：本格整理本、机器首选都是「{ref}」，相邻格 {pg}:{col}:{slot + dlt}{sub} 整理本无字、机器首选也读「{mach}」（圈号格被对成邻格的字）"
    except Exception:  # noqa: BLE001
        return None
    return None


COLSHIFT_MIN_N = 6          # 一列至少这么多格两边都有字才判
COLSHIFT_MIN_RATE = 0.6     # 错开 s 格后整理本＝机器首选的比例至少这么高
COLSHIFT_MIN_GAIN = 0.3     # 且比不错开（s=0）高出这么多


def column_ref_shifts(pairs: dict[int, tuple[str | None, str | None]]) -> int:
    """一列里整理本相对机器首选整体错开几格：``pairs`` ＝ {格序号: (整理本字, 机器首选字)}。
    对 s∈{-2,-1,1,2} 算「第 i 格机器首选 == 第 i+s 格整理本」的比例，同 s=0 比：最好的 s 比例 ≥COLSHIFT_MIN_RATE 且比 s=0 高 ≥COLSHIFT_MIN_GAIN、
    且参与比较的格 ≥COLSHIFT_MIN_N ⇒ 返回 s（≠0）；否则 0。纳兰词 v0.12.36（12-25 CV0）：整页第 6 列整理本位置错开一两格，p_ref／context 放了错字。"""
    def rate(sh):
        n = ok = 0
        for i, (_r, m) in pairs.items():
            r2 = (pairs.get(i + sh) or (None, None))[0]
            if m and r2:
                n += 1
                ok += (m == r2)
        return n, (ok / n if n else 0.0)
    n0, r0 = rate(0)
    best, bs, bn = 0.0, 0, 0
    for sh in (-2, -1, 1, 2):
        n, r = rate(sh)
        if n >= COLSHIFT_MIN_N and r > best:
            best, bs, bn = r, sh, n
    return bs if bs and best >= COLSHIFT_MIN_RATE and best - r0 >= COLSHIFT_MIN_GAIN else 0


def ref_shift_cols_in_dir(d, pg: int) -> dict[str, int]:
    """包目录 ``d`` 第 ``pg`` 页里「整理本整列错开」的列：{格号前缀 页:列: 错开格数}。读不到＝空。夹注半格（a／b）按各自一侧分列比。"""
    out: dict[str, int] = {}
    try:
        import json as _json
        from .alt_cut import page_alt_cols, pick_columns, align_ref_alt
        from .ref_read import ref_chars
        d = Path(d)
        ci = _json.loads((d / "glyph_match" / f"p{int(pg):04d}.json").read_text(encoding="utf-8"))["glyph_match"]
        mach: dict[str, str | None] = {}
        for col in pick_columns(ci, page_alt_cols(d, int(pg))):
            for c in col.get("chars", []):
                cands = c.get("candidates") or []
                x = cands[0] if cands else None
                ch = (x.get("char") if isinstance(x, dict) else x[0]) if x else None
                mach[c["id"]] = ch if isinstance(ch, str) and len(ch) == 1 else None
        rf = ref_chars(align_ref_alt(d, f"p{int(pg):04d}.json"), list(mach))
        cols: dict[tuple, dict] = {}
        for cid, m in mach.items():
            mm = _re.match(r"(.*:\d+:\d+):(\d+)([ab]?)$", cid)
            if not mm:
                continue
            cols.setdefault((mm.group(1), mm.group(3)), {})[int(mm.group(2))] = ((rf.get(cid) or None), m)
        for (pre, side), pairs in cols.items():
            sh = column_ref_shifts(pairs)
            if sh:
                out[pre + (":" + side if side else "")] = sh
    except Exception:  # noqa: BLE001
        return {}
    return out


def ref_shift_col_of(d, cid: str) -> int:
    """格 ``cid`` 所在列整理本整列错开几格（0＝没错开或读不到）。"""
    try:
        parts = cid.split(":")
        mm = _re.match(r"(\d+)([ab]?)$", parts[3])
        key = ":".join(parts[:3]) + (":" + mm.group(2) if mm and mm.group(2) else "")
        return ref_shift_cols_in_dir(d, int(parts[1])).get(key, 0)
    except Exception:  # noqa: BLE001
        return 0


def shift_suspect_cells(d) -> set[str]:
    """整册包里所有「整理本错位疑」的格（不带册前缀的格号 页:列:格），按页批量读（换包用，逐格读太慢）。读不到的页跳过。"""
    import json as _json
    from .alt_cut import page_alt_cols, pick_columns, align_ref_alt
    from .ref_read import ref_chars
    d = Path(d)
    chars = shift_suspect_chars()
    out: set[str] = set()
    for gm in sorted((d / "glyph_match").glob("p*.json")):
        try:
            pg = int(gm.stem[1:])
            ci = _json.loads(gm.read_text(encoding="utf-8"))["glyph_match"]
            mach: dict = {}
            for col in pick_columns(ci, page_alt_cols(d, pg)):
                for c in col.get("chars", []):
                    cands = c.get("candidates") or []
                    x = cands[0] if cands else None
                    ch = (x.get("char") if isinstance(x, dict) else x[0]) if x else None
                    mach[c["id"]] = ch if isinstance(ch, str) and len(ch) == 1 else None
            rf = ref_chars(align_ref_alt(d, f"p{pg:04d}.json"), list(mach))
        except Exception:  # noqa: BLE001
            continue
        shcols = ref_shift_cols_in_dir(d, pg)          # 整列整理本错开：整列都算疑（换包不拿它当整理本依据）
        if shcols:
            for cid in mach:
                mm0 = _re.match(r"(.*:\d+:\d+):(\d+)([ab]?)$", cid)
                if mm0 and (mm0.group(1) + (":" + mm0.group(3) if mm0.group(3) else "")) in shcols:
                    out.add(cid.split(":", 1)[1])
        _fin = _final_stream(d, pg, mach)
        out.update(c.split(":", 1)[1] for c in shift_run_cells(_fin, rf))
        try:
            out.update(c.split(":", 1)[1] for c in shift_run_cells(_fin, _coord_ref(d, pg)))
        except Exception:  # noqa: BLE001
            pass
        for cid, m in mach.items():
            r = rf.get(cid) or None
            if not r or r != m or r not in chars:
                continue
            mm = _re.match(r"(.*):(\d+)([ab]?)$", cid)
            if not mm:
                continue
            for dl in (1, -1):
                nid = f"{mm.group(1)}:{int(mm.group(2)) + dl}{mm.group(3)}"
                if nid in mach and not (rf.get(nid) or None) and mach[nid] == m:
                    out.add(cid.split(":", 1)[1])
                    break
    return out


def pack_shift_suspect(ws: str, book: str, key: str | None, u=None) -> str | None:
    """这格是不是「整理本错位疑」（见 shift_suspect_in_dir）；读不到包＝None。"""
    try:
        pc = _pack_cell(ws, book, key, u)
        return (shift_suspect_in_dir(*pc) or col_shift_in_dir(*pc)) if pc else None
    except Exception:  # noqa: BLE001
        return None


def pack_ref_char(ws: str, book: str, key: str | None, u=None) -> str | None:
    """现行产物包里该格的整理本字（align_ref：chars→coord，备选切法按 alt 列换格）。格按 u 取书文现址对到包里的格 id（夹注半格带 a/b 后缀，同一把尺）；
    包没有、格对不上、u 与格键对不上、没字，一律 None（当不信）。"""
    try:
        pc = _pack_cell(ws, book, key, u)
        if not pc:
            return None
        if shift_suspect_in_dir(*pc) or col_shift_in_dir(*pc):          # 圈号格错位／整列平移：这个「整理本字」是邻格的，当不信（12-25）
            return None
        if ref_shift_col_of(pc[0], pc[1]):     # 整列整理本错开一两格（纳兰词 v0.12.36，CV0 12-25）：本列的「整理本字」当不信
            return None
        return ref_char_in_dir(*pc)
    except Exception:  # noqa: BLE001
        return None


def ref_char_in_dir(d, cid: str) -> str | None:
    """包目录 ``d`` 里格 ``cid`` 的整理本字（pack_ref_char 的取字核心；换包用它读**新包**，不要求新包已是 main）。读不到＝None。"""
    try:
        from .alt_cut import align_ref_alt
        from .ref_read import ref_chars
        return ref_chars(align_ref_alt(d, f"p{int(cid.split(':')[1]):04d}.json"), [cid]).get(cid) or None
    except Exception:  # noqa: BLE001
        return None


def pack_machine_char(ws: str, book: str, key: str | None, u=None) -> str | None:
    """现行产物包里该格的机器首选字（字形匹配 glyph_match 候选第一名，备选切法列同读）；读不到＝None。"""
    try:
        pc = _pack_cell(ws, book, key, u)
        if not pc:
            return None
        if shift_suspect_in_dir(*pc):          # 圈号格错位：机器把圈读成邻格字，两条依据都不当（12-25）
            return None
        return machine_char_in_dir(*pc)
    except Exception:  # noqa: BLE001
        return None


def machine_char_in_dir(d, cid: str) -> str | None:
    """包目录 ``d`` 里格 ``cid`` 的机器首选字（pack_machine_char 的取字核心，换包读新包用）；读不到＝None。"""
    try:
        import json as _json
        from .alt_cut import page_alt_cols, pick_columns          # 备选切法的列同 final_review.pack._load_steps 的读法（不 import 它，免得拉进 import 环）
        pg = int(cid.split(":")[1])
        ci = _json.loads((d / "glyph_match" / f"p{pg:04d}.json").read_text(encoding="utf-8"))["glyph_match"]
        gm = {c["id"]: c for col in pick_columns(ci, page_alt_cols(d, pg)) for c in col.get("chars", [])}
        cands = (gm.get(cid) or {}).get("candidates") or []
        x = cands[0] if cands else None
        ch = (x.get("char") if isinstance(x, dict) else x[0]) if x else None
        return ch if isinstance(ch, str) and len(ch) == 1 else None
    except Exception:  # noqa: BLE001
        return None



def backing_verdict(cls: str, new: str, cur: str | None, ref: str | None, mach: str | None, cands, *, variant=None, tongjia_chars=None, tongjia_pair=None, card_open: bool = False) -> dict:
    """「整理本同字」「机器首选同字」两类依据能不能收：补依据命令、到期后重挂前的干跑、首发检查**共用这一个判断**（GM3 12-25，GM4 ff4031d5＋CV0 定稿）。
    输入都是闸自己从现行包取的：``ref`` 整理本字、``mach`` 机器首选、``cands`` 机器候选前 4（读不到＝None）、``cur`` 书文现字（未首发的册＝空）。
    返回 ``{ok, landed_only, reason}``：
      · 整理本同字要 ref==new，机器首选同字要 mach==new；
      · new 在通假／异义表里：两类都不收（要文意附引文＋机器首选也是该字）；
      · 候选前 4 里有 new 的登记异体／通假对字，或 ref／mach／cur 里有与 new 的同义异体：同字说明不了刻的是哪个形，不收；
        唯一例外（CV0）：cls=机器首选同字、mach==new 且书文现字 cur==new（已落）→ ok 且 landed_only=True（只保留不新放；到期时本格机器首选仍是这个字就不退，重跑后变了按没依据）。
        未首发的册 cur 为空，没有「已落」，不适用这条例外；
        ``card_open``：这格的待审卡还开着（CV0 12-25：换包会把有字图证据的机器首选填进 □，卡保持打开，填的字不是定下的字）→ 现字不算「已落」，两条例外都不适用；
      · ``TOPK_MIN_SCORE`` 预留：机器首选单独作依据可能偏松，GM4 在按分数分档查，现不加分数线。"""
    from .basis_class import REF_SAME, MACHINE_SAME
    if cls not in (REF_SAME, MACHINE_SAME):
        return {"ok": True, "landed_only": False, "reason": ""}
    variant = variant or (lambda a, b: len(a) == 1 and len(b) == 1 and a != b and registered_variant(a, b))
    if tongjia_chars is None:
        from .near_pairs import non_variant_chars
        tongjia_chars = non_variant_chars()
    if tongjia_pair is None:
        from .near_pairs import non_variant_pairs
        _tp = non_variant_pairs()
        tongjia_pair = lambda a, b: frozenset((a, b)) in _tp or any(set(p) == {a, b} for p in _tp)   # noqa: E731
    got = ref if cls == REF_SAME else mach
    if got != new:
        return {"ok": False, "landed_only": False, "reason": f"{'整理本字' if cls == REF_SAME else '机器首选'}（取自现行包）「{got or '包里这格取不到'}」≠ AI 字「{new}」"}
    landed = cur == new and not card_open          # 卡还开着＝现字只是换包填的占位，不算已落
    if new in tongjia_chars and cls == MACHINE_SAME and mach == new and landed:
        return {"ok": True, "landed_only": True, "reason": "机器首选同字（通假／异义表字，只保留不新放）"}
    if new in tongjia_chars:
        return {"ok": False, "landed_only": False, "reason": f"「{new}」在通假／异义表里：{cls}不够，要「文意」（附引文）并且机器首选也是该字"}
    close = [c for c in (cands or []) if c != new and (variant(new, c) or tongjia_pair(new, c))]
    var = sorted({x for x in (cur, ref, mach) if x and x != new and variant(new, x)})
    if close or var:
        if cls == MACHINE_SAME and mach == new and landed:
            return {"ok": True, "landed_only": True, "reason": "机器首选同字（同义异体，只保留不新放）"}
        who = "、".join(close + var)
        return {"ok": False, "landed_only": False, "reason": f"「{new}」与「{who}」是登记的同义异体或通假对字（候选前 4 或整理本／机器首选／现字里有）：{cls}不收，请书线看图重判"}
    return {"ok": True, "landed_only": False, "reason": ""}

def pack_candidates(ws: str, book: str, key: str | None, u=None, n: int = 4) -> list[str] | None:
    """现行产物包里该格机器候选的前 n 个字（glyph_match）；读不到＝None。补依据命令用它看候选里有没有登记异体／通假对字。"""
    sc = pack_candidate_scores(ws, book, key, u, n)
    return None if sc is None else list(sc)


def pack_candidate_scores(ws: str, book: str, key: str | None, u=None, n: int = 4) -> dict[str, float] | None:
    """同 pack_candidates，带分数：{字: 分数}（按分数从高到低）；读不到＝None。候选异体「有没有竞争」要看分差（ai_basis.relevant_cands），事件载荷 cand_scores 用它写。"""
    try:
        pc = _pack_cell(ws, book, key, u)
        if not pc:
            return None
        d, cid = pc
        import json as _json
        from .alt_cut import page_alt_cols, pick_columns
        pg = int(cid.split(":")[1])
        ci = _json.loads((d / "glyph_match" / f"p{pg:04d}.json").read_text(encoding="utf-8"))["glyph_match"]
        gm = {c["id"]: c for col in pick_columns(ci, page_alt_cols(d, pg)) for c in col.get("chars", [])}
        out: dict[str, float] = {}
        for x in ((gm.get(cid) or {}).get("candidates") or [])[:n]:
            ch = x.get("char") if isinstance(x, dict) else x[0]
            sc = x.get("score") if isinstance(x, dict) else (x[1] if len(x) > 1 else None)
            if isinstance(ch, str) and len(ch) == 1 and ch not in out:
                out[ch] = float(sc) if isinstance(sc, (int, float)) else 0.0
        return out
    except Exception:  # noqa: BLE001
        return None


def pack_matched_id(ws: str, book: str, key: str | None, u=None) -> str | None:
    """现行产物包里该格机器首选认出时命中的刻例 id（glyph_match.matched_id）；读不到或没有＝None。刻例自证检查用（CV0 12-25）。"""
    try:
        pc = _pack_cell(ws, book, key, u)
        if not pc:
            return None
        d, cid = pc
        import json as _json
        from .alt_cut import page_alt_cols, pick_columns
        pg = int(cid.split(":")[1])
        ci = _json.loads((d / "glyph_match" / f"p{pg:04d}.json").read_text(encoding="utf-8"))["glyph_match"]
        gm = {c["id"]: c for col in pick_columns(ci, page_alt_cols(d, pg)) for c in col.get("chars", [])}
        return (gm.get(cid) or {}).get("matched_id") or None
    except Exception:  # noqa: BLE001
        return None


def exemplar_is_self(matched_id: str | None, cell_key: str | None) -> bool:
    """刻例 id（v2:<册>:<页>:<列>:<格>[a|b]）是不是这一格自己：册号按数值、页列格相同（子格 a/b 不分）。"""
    if not matched_id or not cell_key:
        return False
    m = str(matched_id).split(":")
    c = str(cell_key).split(":")
    if len(m) != 5 or m[0] != "v2" or len(c) != 4:
        return False
    norm = lambda x: (str(int(x)) if str(x).isdigit() else str(x).rstrip("ab"))  # noqa: E731
    try:
        return int(m[1]) == int(c[0]) and int(m[2]) == int(c[1]) and int(m[3]) == int(c[2]) and norm(m[4].rstrip("ab")) == norm(c[3].rstrip("ab"))
    except ValueError:
        return False


def pack_unreadable(ws: str, book: str, key: str | None, u=None) -> bool:
    """这格的整理本字、机器首选都读不到现行包（没取包、包不是中心 main 原样、u 与格键对不上、包里没有）：land-web 单列计数「读不到现行包（整格不落）」。"""
    return pack_ref_char(ws, book, key, u) is None and pack_machine_char(ws, book, key, u) is None and not pack_shift_suspect(ws, book, key, u)   # 错位疑的格包读得到，不算「读不到」


def registry_basis_class(ws: str, book: str, u) -> str | None:
    """自审登记表（书线看图放行格.tsv）该格「独立依据」列折成 basis_class：整理本同字／参校同字→整理本同字（闸再对包核 ref），机器首选同字、
    上下文文意→文意。表里没有、别的值＝None。"""
    try:
        b = str(int(book)) if str(book).isdigit() else str(book)
        row = self_review_rows(ws).get((b, int(u)))
    except (TypeError, ValueError):
        return None
    cat = (row or {}).get("basis") or ""
    return {"整理本同字": "整理本同字", "参校同字": "整理本同字", "机器首选同字": "机器首选同字", "上下文文意": "文意"}.get(cat)


def registry_machine_trusted(ws: str, book: str, u, key: str | None) -> str | None:
    """自审登记表「机器首选」列与现行包的机器首选机械比对：一致才返回；缺列、包里没有、不一致都是 None。"""
    try:
        b = str(int(book)) if str(book).isdigit() else str(book)
        row = self_review_rows(ws).get((b, int(u)))
    except (TypeError, ValueError):
        return None
    reg = (row or {}).get("machine") or ""
    if not reg or reg == "-":
        return None
    pk = pack_machine_char(ws, book, key, u)
    return reg if pk and pk == reg else None


def registry_ref_trusted(ws: str, book: str, u, key: str | None) -> str | None:
    """自审登记表手填的整理本字，和现行包里的整理本字机械比对：一致才返回（可以当整理本同字依据传给「AI 不改书文已有字」闸），
    包里没有或不一致返回 None（留待审）。登记表是人手填的，不直接信（GM3 12-24）。"""
    try:
        b = str(int(book)) if str(book).isdigit() else str(book)
        row = self_review_rows(ws).get((b, int(u)))
    except (TypeError, ValueError):
        return None
    reg = (row or {}).get("ref") or ""
    if not reg or reg == "-":
        return None
    pk = pack_ref_char(ws, book, key, u)
    return reg if pk and pk == reg else None


# ── AI 不改书文已有字（CV0 12-24 21:17Z；21:20Z 补：己已巳放开、同义异体不论通道都留现字）──
#: 这几种看图／刻形通道本来就是要改字（异义字）；但碰到登记过的同义异体对时一样留现字
AI_OVERWRITE_OK_BASIS = frozenset({"vision", "carved_form", "blind2", "jiazhu_song"})
#: 「只靠 AI 看图」的依据（用户 12-24 13:44 PST 在 A20 答「AI 只看图认字不算放行依据」，CV0 21:44Z 转述；范围待 CV0 给原文）：这几类事件的 basis 没有整理本／参校本同字就不放。
#: 一处可改的表：config/ref_coord_tier.json 的 ``vision_only_basis``（列表），或环境变量 ``GUJI_VISION_ONLY_BASIS=a,b``（空串＝一条都不算）；都没有用上面的缺省。
#: 事件载荷（pj）的结构化字段 basis_class 取这两个值之一，才不算「只靠 AI 看图」；自由文本（basis_note／note／reason）一概不认，没有该字段的旧事件按只看图
NOT_VISION_ONLY_CLASS = frozenset({"文意", "全书固定写法"})   # 只用于下面「改现字按文意规矩走」的映射；有没有依据以 basis_class_backed 为准   # 结构化字段 basis_class 的固定值（GM2／GM3 12-24）；说明文字只作展示，不参与判断


def vision_only_basis() -> frozenset:
    """「只靠 AI 看图」的依据类别。**只许加严不许放宽**（CV0 21:51Z）：缺省表（AI_OVERWRITE_OK_BASIS）永远在里面，配置文件与环境变量
    ``GUJI_VISION_ONLY_BASIS`` 只能往里加类别，写空串或少写都删不掉缺省那四类。
    与入库侧 ``ai_evidence``（CV3）的差别（CV0 12-24 定）：落书文（本函数、``vision_only_unbacked``）只把表里的类别当「只看图」；入库侧对表里没有的 basis 按「没依据」处理，比落书文严。
    结构化字段 ``basis_class``（「文意」「全书固定写法」，``NOT_VISION_ONLY_CLASS``）落书文这边认；说明文字（basis_note／note／reason）一律不参与判断（子串会把「文意不明」放过）。入库侧（CV3 ai_evidence）只收文意、整理本同字、机器首选同字三类依据，不收「全书固定写法」，只认 basis、ref、machine；入库侧机器首选取 payload.machine，不核包。"""
    import os
    extra: set[str] = set()
    env = os.environ.get("GUJI_VISION_ONLY_BASIS")
    if env:
        extra |= {x.strip() for x in env.split(",") if x.strip()}
    try:
        from .cand_gate import _tier_cfg
        cfg = _tier_cfg().get("vision_only_basis")
        if isinstance(cfg, list):
            extra |= {str(x) for x in cfg}
    except Exception:  # noqa: BLE001
        pass
    return AI_OVERWRITE_OK_BASIS | frozenset(extra)
#: 己已巳：用户 12-23 定「含义不同的形近字，文意高把握就放」（ai-team 通用/待审与裁定-现行口径.md「用户原话要点」，所有书一样）；CV0 12-24 21:20Z 只放这一组，日曰等其他字组不放
OVERWRITE_WENYI_GROUP = frozenset("己已巳")


def _is_placeholder_char(ch: str) -> bool:
    return all(c in "□〓▣" or 0xE000 <= ord(c) <= 0xF8FF or ord(c) >= 0xF0000 for c in ch)


def registered_variant(a: str, b: str, include_tongjia: bool = True) -> bool:
    """登记过的同义异体对（cv 异体关系、形近字组登记表 variant）；读不到就当「是」（宁拦不放）。"""
    try:
        from ._cv import are_variants
        from .near_pairs import registry_variant_pairs
        pr = frozenset((a, b))
        if len(a) == 1 and len(b) == 1:
            from .cand_gate import keep_existing_exempt
            if keep_existing_exempt(a, b):               # 先排混用字组（cv wenyi.json mixed）：只按文意，不当同义异体（CV0 12-24）
                return False
        # 通假／异义对（config/non_variant_pairs.json：薑姜、齊齋、解懈、渴竭、醫翳、液掖等）0.8.141 整类照旧拦（CV0 12-24 22:29Z）：刻本常刻「解」作「懈」，
        # 只按文意会把刻的字改成本字；要机器首选同字才放的做法放 0.8.142（清单改读 cv 的 config/dicts/non_variant_pairs.json）。这里不再因清单返回 False。
        if not include_tongjia:
            from .near_pairs import non_variant_pairs
            if pr in non_variant_pairs():                # 通假／异义对不是同义异体：这些对的放行看机器首选（tongjia_hold），不在这里拦
                return False
        if pr in registry_variant_pairs():
            return True
        if are_variants(a, b):
            return True
        return cv_hold_pair(a, b)
    except Exception:  # noqa: BLE001
        return True


def cv_hold_pair(a: str, b: str) -> bool:
    """cv 的「异体拦」白名单（seed_admit_pick.is_variant_hold_pair，cv v0.12.32 起）：同属 near 组但要当同义异体拦的五对（賓賔、宫宮、塡填、宼寇、候𠉀），
    cv 的 is_variant_pair 总规则不认它们。manager 的异体闸再问一遍；旧版 cv 没有这个函数＝不报错、当 False（那时靠 are_variants／登记表）。"""
    try:
        from ._cv import is_variant_hold_pair
    except Exception:  # noqa: BLE001
        return False
    try:
        return bool(is_variant_hold_pair(a, b))
    except Exception:  # noqa: BLE001
        return True


def tongjia_hold(new: str, machine: str | None, cur: str | None = None) -> str | None:
    """通假／异义对（non_variant_pairs：解懈、渴竭、醫翳、薑姜、齊齋…）的放行（CV0 12-24 22:29Z，0.8.142）：AI 字 ``new`` 只要是这张表里某一对的成员，
    文意之外**机器识字首选（``machine``）也必须是这个字**才放；首选是另一个字＝按刻的字挂待审；读不到首选也不放。整理本同字只作参考、不算依据
    （整理本常改成本字）。混用字组（己已巳等，cv wenyi.json mixed）不在此表，照旧文意高把握就放。返回不放原因，None＝可放。
    读不到通假表＝不触发（registered_variant 那边读不到会偏严拦），表由 near_pairs.non_variant_pairs 供。"""
    if not new or len(new) != 1:
        return None
    try:
        from .near_pairs import non_variant_chars
        chars = non_variant_chars()
    except Exception:  # noqa: BLE001
        chars = frozenset()
    if not chars:      # 两份清单（cv 的、本仓的）都读不到／为空：未登记为异体的通假对会只凭文意放过，所以从严——改现有字的 AI 决定一律不放（补 □ 不受影响）
        if cur is None or (cur and cur != new and not _is_placeholder_char(cur)):
            return "通假／异义清单读不到，AI 改书文已有的字一律不放，挂待审"
        return None
    if new not in chars:
        return None
    if not machine:
        return f"「{new}」在通假／异义对里：读不到机器首选，不放，挂待审（首选须与文意同字才放）"
    if machine != new:
        return f"「{new}」在通假／异义对里：机器首选是「{machine}」≠ 文意字「{new}」，按刻的字挂待审（整理本同字不算依据）"
    return None


from . import basis_class as BC                    # 六类常量与补依据命令共用（GM4，CV0 22:50Z 定稿），不在这里另写
BASIS_CLASSES = BC.ALL_CLASSES
#: 同义异体也有效的类别：用户定口径（附出处）、机器测量（限过了 pair_clf 名单的分类器，要单独判）；前四类（BC.NOT_FOR_SYNONYM_VARIANT）对同义异体无效
VARIANT_OK_CLASSES = frozenset(BC.ALL_CLASSES) - frozenset(BC.NOT_FOR_SYNONYM_VARIANT)


def pair_clf_listed(book: str | None, a: str, b: str) -> bool:
    """机器测量用于同义异体：这本书这一对在 CV3 过关清单（cv config/groups/pair_clf_passlist.tsv，**唯一一份**，由 pair_clf_gate 读）里过了关、没被停放。
    读不到清单／没书号／没过关＝False（CV0 22:37Z 规矩①：manager 不另存名单）。"""
    try:
        from . import pair_clf_gate as G
        fp, ok = G._read_passlist()
        return bool(book and fp and not G._stopped(book, a + b) and (str(book), G._pairkey(a + b)) in ok)
    except Exception:  # noqa: BLE001
        return False


def basis_class_backed(basis_class: str | None, new: str, ref: str | None = None, machine: str | None = None, basis_note: str | None = None) -> bool:
    """这条 AI 决定有没有「看图以外的依据」：只看 ``basis_class``（六类之一）。整理本同字、机器首选同字由闸对着包再核——``ref``／``machine`` 必须是
    **闸自己从现行包读到的**值，不是事件自称的；整理本同字只认同一个字（``ref == new``），登记同义不算同字；用户定口径要附出处；
    其余类别（文意、全书固定写法、机器测量）认字段本身。不在六类里、没有字段＝没依据。"""
    if not BC.valid_class(basis_class):
        return False
    if basis_class == BC.REF_SAME:
        return bool(ref and ref == new)
    if basis_class == BC.MACHINE_SAME:
        return bool(machine and machine == new)
    if basis_class in BC.NEEDS_SOURCE:
        return bool(basis_note and _SRC_OK.search(str(basis_note)))
    return True


def vision_only_unbacked(basis: str, new: str, ref: str | None, same=None, machine: str | None = None, basis_class: str | None = None, basis_note: str | None = None) -> bool:
    """这条 AI 决定是不是「只靠看图」：依据类别在 vision_only_basis 表里，且没有 ``basis_class`` 六类依据（见 ``basis_class_backed``）。
    land-web、collect、对账结案（review/settle_sync）共用这一处，免得「不落字」和「卡被关掉」两边口径不一。"""
    if not new or basis not in vision_only_basis():
        return False
    return not basis_class_backed(basis_class, new, ref, machine, basis_note)


_NOD = _F.with_name("用户点头放行格.tsv")


def user_nod_rows(ws: str) -> dict[str, dict]:
    """用户逐批点过头的逐格例外（``用户点头放行格.tsv``，GM2 12-24）：``{事件id: 行}``。不用前缀通配，只认事件 id＋册＋u＋AI 字＋书文现字全对上的那一行。"""
    out: dict[str, dict] = {}
    try:
        for ln in _ahd.read_text(_NOD).splitlines():
            if not ln.strip() or ln.startswith("#"):
                continue
            c = ln.split("\t")
            if len(c) >= 10 and c[0] == ws:
                out[c[1]] = {"vol": c[2], "u": c[3], "ch": c[4], "cur": c[5], "batch": c[6], "src": c[7], "ts": c[8], "variant": c[9].strip() == "1"}
    except OSError:
        pass
    return out


def user_nod(ws: str, event_id, vol, u, new: str, cur: str) -> dict | None:
    """这条 AI 事件有没有用户点头的逐格例外；册、u、AI 字、书文现字（写 * 的不限）任一项对不上＝没有。"""
    row = user_nod_rows(ws).get(str(event_id or ""))
    if not row:
        return None
    norm = lambda x: str(int(x)) if str(x).isdigit() else str(x)   # noqa: E731
    if norm(row["vol"]) != norm(vol) or str(row["u"]) != str(u) or row["ch"] != new:
        return None
    if row["cur"] == "□":                    # 汉书标题 72 格：书文不在 dev、没有旧字，只认现字为 □／空（占位）；是别的字＝有人改过，拦下来看（CV0 22:10Z）
        if cur and not _is_placeholder_char(cur):
            return None
    elif row["cur"] != "*" and row["cur"] != (cur or ""):
        return None
    return row


_QUOTE_RE = _re.compile(r"「[^」]{4,}」")


def wenyi_overwrite_books() -> frozenset:
    """开了「AI 文意改书文已有字」的书（按书配置，缺省空＝没有书开）：书性质表＋规则表（行为 ai.overwrite_wenyi）。
    书 id 与 land-web 传给闸的 ``book`` 同口径（工作区书号）。
    用户 12-24 只答了「含义不同的形近字、AI 文意很有把握、和整理本不同」，没明说可改掉书文已有的字——要用户在 GUJI-886 明确后才开（协调者 12-25）。"""
    import os
    try:
        from .cand_gate import _policy_books, no_env_override
        no_env_override("GUJI_AI_OVERWRITE_WENYI_BOOKS")
        return frozenset(_policy_books("ai.overwrite_wenyi"))
    except Exception:  # noqa: BLE001
        return frozenset()


def wenyi_overwrite_why(cur, new, *, book=None, basis_class=None, basis_note=None, machine=None, ow_ev=None, human=None) -> str | None:
    """这本书开了「文意改现字」时，AI 文意字 ``new`` 能不能改掉书文现字 ``cur``：**None＝可以改**；否则返回第一个不满足的条件。
    五个条件缺一不可（读不到＝不满足，宁拦不放）：
    ① 不是同义异体、通假／异义对（这两类在调用本函数前已拦，机器首选不同字的通假对也已拦）；
    ② ``basis_class=文意``，依据说明里带原文引句（「…」≥4 字）——文意要能被复核；
    ③ 多路一致且高把握：文意路 conf=high 且字＝new，语言模型路字＝new 且 p≥0.9，有看图读法的每一路也都读 new（没有看图读法不扣）；
    ④ 本格没有人裁／读者票（``human`` 必须明确是 False；None＝不知道＝不放）；
    ⑤ 图上不是清楚的现字：现行包里机器首选字≠现字（机器首选就是现字＝整理本、参校本、机器都读成现字时，刻本本身就是这个字的可能最大，
       那是刻本异文，不是认错；读不到机器首选＝不放）。"""
    if not (book and str(book) in wenyi_overwrite_books()):
        return "该书没开「文意改现字」"
    if basis_class != BC.WENYI or not _QUOTE_RE.search(basis_note or ""):
        return "文意改现字要 basis_class=文意且依据里带原文引句「…」"
    ev = ow_ev or {}
    w, lm = ev.get("wenyi") or {}, ev.get("lm") or {}
    if not (w.get("char") == new and w.get("conf") == "high" and lm.get("char") == new and isinstance(lm.get("p"), (int, float)) and lm["p"] >= 0.9):
        return "文意路、语言模型路没有都在高把握下读出同一个字"
    if any(r.get("char") != new for r in (ev.get("vision_reads") or []) if isinstance(r, dict)):
        return "有看图读法与 AI 字不同"
    if human is not False:
        return "本格有人裁／读者票（或查不到）"
    if not machine or machine == cur:
        return "图上是清楚的现字（机器首选＝现字或读不到）：疑刻本异文，留现字挂待审"
    return None


def _overwrite_scope_why(book, cell, cur, new) -> str | None:
    """缺省（行为 ai.overwrite_exempt_only=真；只有开了 ai.overwrite_wenyi 的书为假）：整理本同字＋看图类通道改书文现字，只有账校准登记表 ai_overwrite_exempt 逐格例外才放（GUJI-886、GM2 12-27）。
    返回原因＝留现字挂待审；None＝照旧。登记表读不出＝没有例外。"""
    try:
        from . import book_policy as _bp
        if not _bp.behavior(book).get("ai.overwrite_exempt_only", True):
            return None
    except (OSError, ValueError):
        pass                                   # 读不到性质表：按缺省（仅登记格），宁拦不放
    try:
        from .cand_gate import keep_existing_exempt     # 登记过的混用字组（wenyi.json mixed：己已巳、日曰等）：用户明确除外，照常
        if keep_existing_exempt(cur, new, book=book):
            return None
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import account_registry as _ar
        row = _ar.overwrite_exempt(str(book or "")).get(tuple(str(x) for x in (cell or ("", "")))[:2] + (str(new), str(cur)))
    except Exception:  # noqa: BLE001  登记表读不出：宁拦不放
        row = None
    if row is not None:
        return None
    return f"改书文现字只认登记表逐格例外：「{cur}」→「{new}」不在 ai_overwrite_exempt 里，留现字挂待审（GUJI-886）"


def ai_overwrite_hold(cur: str, new: str, basis: str = "", *, selfrev: bool = False, same=None, book: str | None = None, ref: str | None = None, nod: dict | None = None, machine: str | None = None, basis_class: str | None = None, basis_note: str | None = None, landed_only: bool = False, ow_ev: dict | None = None, human: bool | None = None, cell: tuple | None = None) -> str | None:
    """AI 级事件要把书文已有字 ``cur`` 改成 ``new``：该不该留现字。返回原因（留现字挂待审）或 None（可以改）。
    ``cur`` 为空／占位（□ 补字）、两字相同（码位归一后同字）：None。登记过的同义异体对：不论通道（含看图、刻形、两路盲看、夹注宋、本书自审）一律留现字；
    看图／刻形／两路盲看／夹注宋通道只有「整理本／参校本同字」这条独立依据时才可改或补 □（AI 只看图不算依据，用户 12-24）；己已巳组内的文意放行可改（其余字组的文意放行留现字）。"""
    import os
    if os.environ.get("GUJI_AI_OVERWRITE") is not None:
        raise SystemExit("GUJI_AI_OVERWRITE 已取消（12-27，用户同意取消安全检查的临时关闭口）：不再能一键放开 AI 改书文现字；逐格例外请登记到账校准登记表")
    _g = guard_problem()
    if _g:
        return f"放行／不落表删行闸：{_g}"          # 「挡」类表被大量删行或取不到基线：AI 级落字整轮不落（人裁、读者票不走这里）
    if landed_only and new and cur != new and not (same is not None and cur and same(cur, new)):
        # 「只补记已落的字」的补写事件（GM4 basis-supplement landed_only，户/戸类机器测量）：书文现字≠AI 字时绝不靠它放行，补 □ 也不行
        return f"补记事件只认已落的字（landed_only）：书文现字「{cur or '空'}」≠ AI 字「{new}」，不能靠它放行，挂待审"
    if new and cur != new and not (same is not None and cur and same(cur, new)) and vision_only_unbacked(basis, new, ref, same, machine, basis_class, basis_note):
        # AI 只看图认字不算放行依据（用户 12-24，CV0 经 A20 转述）：看图／刻形／两路盲看／夹注宋这几条通道，AI 字必须另有独立依据——整理本或参校本同字（``ref``）；
        # 补 □ 也一样。没有（``ref`` 空或与 AI 字不同）＝留现字／留 □ 挂待审。
        return f"AI 只看图认字不算放行依据：整理本／参校本字「{ref or '空'}」≠ AI 字「{new}」，没有独立依据，挂待审（用户 12-24）"
    if new and cur != new and not (same is not None and cur and same(cur, new)) and not nod:
        _why_tj = tongjia_hold(new, machine, cur)           # 通假／异义对：机器首选也必须同字（0.8.142）；用户点头的逐格例外免
        if _why_tj:
            return _why_tj
    if new and len(new) == 1 and (not cur or _is_placeholder_char(cur)):
        # 补 □ 也守「异体照字形」（用户定；CV0 12-25 异体对历史放行 101 格收尾）：AI 字与整理本字／机器首选是登记的同义异体对时，文意、多数票都分不出刻的是哪个形，
        # 不算依据，不新放，挂待审；只有用户定口径（附出处）、过了 pair_clf 名单的机器测量、用户逐批点头明点异体对才放。已落的格（cur==new）不走这里。
        _vs = sorted({x for x in (ref, machine) if x and len(x) == 1 and x != new and registered_variant(new, x)})
        if _vs and not (basis_class == BC.USER_RULE and basis_class_backed(basis_class, new, basis_note=basis_note)) \
                and not (basis_class == BC.MEASURE and pair_clf_listed(book, new, _vs[0])) and not (nod and nod.get("variant")):
            return f"「{new}」与{'整理本字' if ref in _vs else '机器首选'}「{'、'.join(_vs)}」是登记过的同义异体对，补 □ 只凭文意／多数票不放，挂待审（异体照字形）"
    if not cur or not new or _is_placeholder_char(cur) or cur == new or (same is not None and same(cur, new)):
        return None
    if len(cur) == 1 and len(new) == 1 and registered_variant(cur, new):
        if basis_class == BC.USER_RULE and basis_class_backed(basis_class, new, basis_note=basis_note):
            return None                                # 用户定口径（附原话出处）：同义异体也有效
        if basis_class == BC.MEASURE and pair_clf_listed(book, cur, new):
            return None                                # 机器测量里过了 pair_clf 名单的分类器：可用于同义异体
        if nod and nod.get("variant"):               # 用户点头里明确点到这批异体对（逐格登记，CV0 21:51Z）：才放
            return None
        return f"「{cur}」「{new}」是登记过的同义异体对，AI 不改书文现字，留现字挂待审"
    if (basis_class == BC.MEASURE and new and cur != new and not (same is not None and cur and same(cur, new)) and not nod
            and not (cur and pair_clf_listed(book, cur, new))):
        # 机器测量只认已落字的格（户／戸 33 格，CV0 12-24）：已落＝书文现字已是这个字，上面 cur==new 就放过了；新放要这本书过了 CV3 过关清单、含这个字（名单现为空＝新格放不了）
        return f"机器测量只认已落字的格：这本书的 CV3 过关清单里没有「{cur}」→「{new}」这一对，不能新放，挂待审"
    if nod:                                          # 用户逐批点过头的逐格例外：只免「AI 文意不改现字」这一道
        return None
    if basis_class in NOT_VISION_ONLY_CLASS and basis in vision_only_basis():
        basis = "wenyi"                    # 依据说明写了文意／全书固定写法：改现字按文意的规矩走（混用字组可改，其余留现字）
    if basis in AI_OVERWRITE_OK_BASIS or basis in vision_only_basis():
        _w = _overwrite_scope_why(book, cell, cur, new)
        if _w:
            return _w
    if basis in AI_OVERWRITE_OK_BASIS or basis in vision_only_basis():                  # 本书自审（selfrev）也要过闸：自审里按文意改现字的同样拦（GM3 12-24，CV0 令）
        return None
    _ow = wenyi_overwrite_why(cur, new, book=book, basis_class=basis_class, basis_note=basis_note, machine=machine, ow_ev=ow_ev, human=human)
    if _ow is None:
        return None                                    # 按书开的「文意改现字」：条件全齐才放（缺省没有书开，见 wenyi_overwrite_why）
    from .cand_gate import keep_existing_exempt        # 混用字组：cv wenyi.json wenyi_kind=mixed 的 global 组（未末 partial、其他形近异义组不算）
    if keep_existing_exempt(cur, new, book=book):
        return None
    return f"AI 文意不改书文已有字：现字「{cur}」≠ AI 字「{new}」，留现字挂待审（CV0 12-24）" + (f"；文意改现字未过：{_ow}" if book and str(book) in wenyi_overwrite_books() else "")
