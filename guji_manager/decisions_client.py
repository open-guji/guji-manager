"""文本决定（单字、一段）的薄客户端：只转发 guji-data Worker 的 ``/v1/decision/*``，**规则不在这里**。

Sheldon 12-12：单字人裁（原 events 里 kind=confirm）搬进 Worker 的 ``text_decision`` 表，「落定」口径、谁算人裁、是否确定
全写在 Worker ``worker/src/service/decision.ts`` 一处。manager／cv 里要读写决定的代码一律调本文件，**不要再写**
``FROM events``、``kind='confirm'``、``level IN (...)``。

    from guji_manager.decisions_client import DecisionsClient
    dc = DecisionsClient()                                   # 缺省连 main；实验分支 DecisionsClient(branch="exp/GUJI-…")
    for d in dc.iter(ws="siku-zongmu", book="02", confirmed=True):   # 自动翻页，d 是 dict（驼峰键，同 Worker）
        ...
    dc.submit(ws, book, u=123, kind="confirm", value="於", by="land-web", source="web_vote")   # 脚本身份：level=machine，自动确定
    dc.submit(..., caller_kind="model", by="claude-sgw")                                       # 模型：level=ai
    dc.to_land(ws, book)                                     # 已确定、还没落进 book-text 的（consumed=0）
    dc.mark_consumed(ws, ids, ver="book-text@<sha>")         # 落到 dev 之后才调

鉴权：``Authorization: Bearer <令牌>``，令牌取 ``databases.toml`` 的 [central]（``GUJI_DATA_TOKEN`` 等，401 自动换下一把）；
写要正式令牌（main 令牌），读 ``GUJI_DATA_TOKEN_READ`` 够。请求要带 User-Agent（本文件已带）。
幂等：``submit`` 带 ``id`` 重发不会重复（同 (ws, id) 返回已有行）；不带 id 由 Worker 生成。
翻页：``list_page`` 回 ``(rows, next)``，``next`` 填进下次的 ``after``；``iter`` 帮你循环。
"""
from __future__ import annotations
from . import human_legacy
from . import waive as _waive

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Iterator

UA = "guji-manager-decisions"
PAGE = 1000


def _src_header() -> str:
    """请求来源标签（读护栏要求 x-guji-src；12-23 04Z decision/list 首页拆不出来源，GM4）：命令名＋线名（GUJI_ACTOR），≤64 字符。"""
    import re
    try:
        from .datastore.d1conn import query_src
        base = query_src()
    except Exception:  # noqa: BLE001
        base = "manager"
    who = os.environ.get("GUJI_ACTOR") or ""
    return re.sub(r"[^A-Za-z0-9_.:/-]", "", f"{who}/{base}" if who else base)[:64] or "manager"


class IdCollision(ValueError):
    """同 id 不同内容：库里已有这个 id，这次的内容不同，没写进去。``ids`` 是撞号的 id。"""
    ids: list = []


class DecisionError(RuntimeError):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(f"决定接口 {status} {code}：{message}")
        self.status, self.code = status, code


def check_no_fake_human(d: dict, caller_kind: str = "script") -> None:
    """AI／脚本写的决定禁填 ``source=human``（SCADA 12-20：source 是「谁判的」的自述，填 human 会让下游把机器裁定当人裁读）。
    ``level`` 显式是 human（人裁，经 main 令牌代落）不在此限；其余（没带 level 时按 caller_kind：script→machine、model→ai；
    或 level 为 ai／machine／model）带 source=human 一律拒。"""
    if str(d.get("source") or "").strip().lower() != "human":
        return
    lv = d.get("level")
    if lv == "human" or (lv is None and caller_kind == "human"):
        return
    raise ValueError(f"决定 id={d.get('id')!r} 的 source=human 但写入者是 {lv or caller_kind}（脚本／AI）：机器写的 text_decision 不能自称 human；"
                     f"人裁请带 level=human 由人确认后代落，机器的 source 写脚本名（如 land-web、claude-xxx）")


_USER_NAME_RE = re.compile(r"^(anon:sheldon|sheldon(-[a-z])?)$", re.I)      # 库里本人的显示名（不分大小写）；会员号、匿名号从 owner_ids 读（名单不写进代码）。显示名是调用方自填的，只能当线索，见 human_origin_problem
_HUMAN_REF = re.compile(r"^(cmsg_[0-9A-Za-z]{10,}|GUJI-\d+)$")
_PICK_KEYS = ("selection", "cluster", "voters", "_vote", "prov", "gid", "request_id", "backfill_from", "artifact", "chat", "user_answer", "doc_id")
_AUTH = re.compile(r"authori[sz]ed|(?:用户|用戶)[^。，,;；]{0,6}(?:授权|授權)|授权写|授權寫", re.I)          # 自称授权（「用戶明確授權」中间可以夹几个字）
_CLAIMS = re.compile(r"authori[sz]ed|用户授权|用戶授權|授权写|授權寫|同意|聊天|见聊天|用户说", re.I)
_PROV_STR = re.compile(r"^(cg_[0-9A-Za-z_]{6,}|cmsg_[0-9A-Za-z]{10,}|GUJI-\d+)$")
_HUMAN_WARNED = [0]
_OWNER_WARNED = [False]


def _human_origin_cfg() -> dict:
    try:
        import json as _j
        from pathlib import Path as _P
        return _j.loads((_P(__file__).parent / "config" / "human_origin.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _owner_kind(who: str) -> str | None:
    """"list"＝owner_ids 名单里的本人会员号／匿名号；"name"＝库里本人显示名（调用方自填，只当线索）；None＝非本人（别的 member:*／anon:*、读者票）。
    名单读不到：只认显示名并在 stderr 说一次（从严）。真正的身份判断在 Worker（写入令牌），manager 这侧只查凭据字段，不自己认人。"""
    try:
        from . import owner_ids as _oi
        if who in _oi.owner_bys() and not _USER_NAME_RE.match(who):
            return "list"
        if who.startswith("anon:") and len(who) >= 13 and any(a.startswith(who[5:].lower()) for a in _oi.anon_ids()):
            return "list"                                         # 匿名号常写前 8 位
    except Exception as e:  # noqa: BLE001
        if not _OWNER_WARNED[0]:
            _OWNER_WARNED[0] = True
            import sys
            print(f"⚠ 读不到本人名单（{type(e).__name__}），human 写入出处核只认显示名，其余按非本人从严", file=sys.stderr)
    return "name" if _USER_NAME_RE.match(who) else None


def _leaves(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from _leaves(x)
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from _leaves(x)
    elif v is not None and not isinstance(v, bool):
        yield v


_URL = re.compile(r"^https?://[^/\s]+\.[^/\s]+", re.I)
_ID_ASCII = re.compile(r"^[\w:./#~-]{4,}$", re.A)                      # 纯 ASCII 的 id
_ID_PREFIXED = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*:[\w.:/#~-]+$")   # 「英文前缀:…」，冒号后可以是汉字（web_pair:偽僞:…、shaoli:倪）


def _pick_str_ok(k: str, v: str) -> bool:
    """一个字符串像不像凭据：链接、消息号／票号／簇号，或 id（「本人确认」「总管转达1」「本人:确认」这类话不算）。只验格式。"""
    t = v.strip()
    if len(t) < 4 or t.lower() in ("none", "null", "todo", "tbd", "n/a") or _CLAIMS.search(t):
        return False                                       # 含「授权／同意／聊天」之类措辞的不算点选记录（GM4 1845：prov="用户授权" 不得放行）
    if t.startswith("evt_"):
        return False                                       # 事件号只认查得到原始点选的（_evt_verified），不按格式放行
    if k == "prov":
        return bool(_PROV_STR.match(t))
    if t.lower().startswith(("http:", "https:")):
        return bool(_URL.match(t))                          # 光「http://」不算
    if _PROV_STR.match(t) or _ID_PREFIXED.match(t):
        return True
    if k in ("selection", "artifact"):
        return False                                       # 这两个键只认链接或「集合:记录」
    return bool(_ID_ASCII.match(t)) and bool(re.search(r"[0-9:]", t)) and not t.isdigit()


def _voters_ok(v) -> bool:
    """voters：``{"member": n, "anon": m}`` 计数之和 > 0，或非空的投票人列表（每项带 by）。"""
    if isinstance(v, dict):
        ns = [v.get(x) for x in ("member", "anon")]
        return sum(n for n in ns if isinstance(n, int) and not isinstance(n, bool)) > 0
    if isinstance(v, (list, tuple)):
        return any(isinstance(x, dict) and str(x.get("by") or "").strip() for x in v)
    return False


def _pick_val_ok(k: str, v) -> bool:
    if k == "voters":
        return _voters_ok(v)
    if isinstance(v, (dict, list)):
        # 结构化记录：至少一个叶子按字符串同样的规则过（prov 是溯源字段，只认里面真有簇号／消息号／票号的）
        return any(isinstance(x, str) and _pick_str_ok("prov" if k == "prov" else "", x) for x in _leaves(v))
    return isinstance(v, str) and _pick_str_ok(k, v)


_EVT_REF = re.compile(r"^evt_[0-9A-Za-z_-]{6,}$")
_CLICKS: dict[tuple, list] = {}


def _click_events(ws: str, ref: str) -> list:
    """中心库里 id＝``ref`` 或在批 ``ref`` 之下（``ref_…``）的逐格人裁事件 → [(u, value, submitted_by, channel, book)]。读不到抛错。"""
    if (ws, ref) not in _CLICKS:
        from .char_track import _http_query
        _CLICKS[(ws, ref)] = _http_query(
            "SELECT u, value, submitted_by, json_extract(extra, '$._ev.p.channel'), book FROM text_decision "
            "WHERE ws = ? AND (id = ? OR (id >= ? AND id < ?)) AND level = 'human' AND unit = 'cell'", [ws, ref, ref + "_", ref + "`"])
    return _CLICKS[(ws, ref)]


def _rulings_at(ws: str, u: int, cell_key: str | None) -> list:
    """中心库里这一格的人裁（含已确认的读者票）→ [(book, kind, value, ts)]，给历史行放过前核「后来有没有改过」。读不到抛错。"""
    from .char_track import _http_query
    rows = _http_query(
        "SELECT book, kind, value, ts FROM text_decision WHERE ws = ? AND (u = ? OR (u IS NULL AND cell_key = ?)) "
        "AND (level = 'human' OR (level = 'reader' AND confirmed = 1))", [ws, int(u), cell_key or ""])
    return [tuple(r.get(k) for k in ("book", "kind", "value", "ts")) if isinstance(r, dict) else tuple(r) for r in rows]


def _evt_verified(d: dict, ref: str) -> bool:
    """事件号（或批号）要在事件库里查得到**本人对同一格、同一个字**的点选：同 ws、同册、同 u（u 只在册内唯一），提交人是本人，且不是点名落字派生的行。
    查不到、缺 ws／册／u、事件没带册号、读库失败都不算。"""
    norm_vol = lambda v: str(v).lower().removeprefix("vol").lstrip("0") or "0"      # noqa: E731  同 review.settle_sync.norm_vol（这里不 import 它，免得成环）
    ws, u = d.get("ws"), d.get("u")
    book = d.get("book") or (str(d.get("cellKey") or d.get("cell_key") or "").split(":", 1)[0] if ":" in str(d.get("cellKey") or d.get("cell_key") or "") else "")
    if not ws or u is None or not book:
        return False
    book = norm_vol(book)
    try:
        rows = _click_events(str(ws), ref)
    except Exception as e:  # noqa: BLE001
        import sys
        print(f"⚠ 核原始点选事件失败（{type(e).__name__}），{ref} 不算出处", file=sys.stderr)
        return False
    value = d.get("value")
    for eu, ev, by, channel, eb in rows:
        if eu is None or int(eu) != int(u) or not eb or norm_vol(eb) != book or channel == "cell_file" or not _owner_kind(str(by or "")):
            continue
        if value in (None, "") or ev == value:       # 写入带字时，事件也要是同一个字（事件没给字＝切坏／残坏票，不能为某个字作证）
            return True
    return False


def _human_ref_ok(ref, d: dict | None = None) -> bool:
    """``extra.human_ref``：一个 cmsg_／GUJI- 串或原始点选事件号 evt_…（要查得到，见 _evt_verified），或非空且每项都合格的列表。"""
    refs = ref if isinstance(ref, (list, tuple)) else [ref]
    if not refs or not all(isinstance(x, str) for x in refs):
        return False
    refs = [x.strip() for x in refs]
    return all(_HUMAN_REF.match(x) or (d is not None and _EVT_REF.match(x) and _evt_verified(d, x)) for x in refs)


def _pick_record_ok(ex: dict) -> bool:
    """点选记录核内容：键在且值像样（_pick_val_ok：字符串要像 id／链接／集合:记录，含授权类措辞不算；dict／list 非空）。**只验结构，不核记录真在库里**。"""
    return any(_pick_val_ok(k, ex.get(k)) for k in _PICK_KEYS)


def human_origin_problem(d: dict, by: str | None = None, today=None) -> tuple[str, str] | None:
    """level=human 的写入出处核（ZM 1827／GM4 1831、1845／CV0 1854；全唐文 647 行 user-authorized/AGY 只在备注称「用户授权」就写成人裁）。
    凭据＝``extra.human_ref``（cmsg_ 消息号、GUJI- 票，或查得到本人点选的 evt_ 事件号／批号；可以是列表）或点选记录（_PICK_KEYS 里某键内容像样，见 _pick_val_ok：含授权类措辞的、prov 不是
    cg_／cmsg_／GUJI-、selection／artifact 不是链接或「集合:记录」的都不算）；**不从 note／batch 里捡；都只验格式／结构，不核真伪**。
    历史行（12-28 前写进库的用户裁定）逐行登记在 ``config/human_origin_legacy.tsv``，全对上的放过（``human_legacy``）。
    谁算本人：owner_ids 名单里的会员号／匿名号（读者票、别的会员不算）直接过；库里显示名（sheldon 系，不分大小写）是调用方自填的，只当线索——
    有凭据过，没凭据**只告警、不硬拦**（专用令牌落地前：显示名下 console／网站点选等通道还没带凭据，近 7 天约 1,700 条；真正的身份判断在 Worker）。
    → ("block", 原因)：没凭据且（自称授权，或非本人账号过了转拦日 enforce_from）；("warn", 原因)：非本人没凭据的过渡期告警；
      ("warn_name", 原因)：本人显示名没凭据（只告警）；None＝过。"""
    if d.get("level") != "human":
        return None
    who = str(d.get("by") or d.get("submittedBy") or d.get("submitted_by") or by or "")
    kind = _owner_kind(who)
    if kind == "list":
        return None
    ex = d.get("extra") if isinstance(d.get("extra"), dict) else {}
    ref = ex.get("human_ref")
    if _human_ref_ok(ref, d) or _pick_record_ok(ex) or human_legacy.registered(d, _rulings_at):
        return None
    rest = json.dumps({k: v for k, v in ex.items() if k != "_ev"}, ensure_ascii=False)
    claims = _AUTH.search(" ".join([who, str(d.get("source") or ""), str(d.get("confirmedBy") or d.get("confirmed_by") or ""), str(d.get("note") or ""), rest]))
    import datetime as _dt
    t = today or _dt.datetime.now(_dt.timezone.utc).date()
    ef = _human_origin_cfg().get("enforce_from")
    late = bool(ef) and t >= _dt.date.fromisoformat(ef)
    why = (f"决定 id={d.get('id')!r} level=human 提交人 {who!r} 没有凭据：extra 里没有 human_ref（用户原话消息号 cmsg_… 或 Jira 票 GUJI-n）"
           f"也没有像样的点选记录；备注里写「用户授权」不算。请带 extra.human_ref 或点选记录（只验格式，不核真伪）")
    if claims:
        return ("block", why)
    if kind == "name":
        return ("warn_name", why)
    return ("block" if late else "warn", why)


def check_human_origin(d: dict, by: str | None = None) -> None:
    r = human_origin_problem(d, by)
    if r is None:
        return
    if r[0] == "block":
        raise ValueError(r[1])
    _HUMAN_WARNED[0] += 1
    if _HUMAN_WARNED[0] <= 5:
        import sys
        print("⚠ " + r[1] + f"（过渡期告警，{_human_origin_cfg().get('enforce_from')} 起转拦）", file=sys.stderr)


def check_target_ints(d: dict) -> None:
    """``extra._ev.target`` 里的 page／col／slot 必须是整数（或没有）：夹注的 a／b 在 key 里，不进 slot；字符串写进去，
    cv 读事件时 Event 校验过不了，整本书的重跑会卡在「人裁自检」（12-23 后汉书／汉书 5 条 sanshi-gold-1222，CV1 报）。"""
    ex = d.get("extra")
    t = ((ex.get("_ev") or {}).get("target")) if isinstance(ex, dict) and isinstance(ex.get("_ev"), dict) else None
    if not isinstance(t, dict):
        return
    for k in ("page", "col", "slot"):
        v = t.get(k)
        if v is not None and (isinstance(v, bool) or not isinstance(v, int)):
            raise ValueError(f"决定 {d.get('id') or d.get('cellKey')} 的 extra._ev.target.{k}={v!r} 不是整数（夹注 a／b 只放 key，不进 slot）")


def check_target_required(d: dict) -> None:
    """``extra._ev.target`` 有信封就必须带 cv EventTarget 的必填字段 ``step`` 和 ``key``：缺了，cv 读决定还原事件时
    ``EventTarget`` 校验抛 ValidationError，整本书的收单停掉（12-24 殿本 collect 连败四次：target 只剩 ``{anchor: {u, source_rev}}``，
    Field required）。写入口就拒，报出前 5 个 id；没信封（网站票）的不查。"""
    ex = d.get("extra")
    ev = ex.get("_ev") if isinstance(ex, dict) else None
    t = ev.get("target") if isinstance(ev, dict) else None
    if not isinstance(t, dict):
        return
    miss = [k for k in ("step", "key") if t.get(k) is None]
    if miss:
        raise ValueError(f"决定 {d.get('id') or d.get('cellKey')} 的 extra._ev.target 缺必填字段 {miss}（cv 读口还原事件会失败，整本书收单停摆）")


def check_book_matches_key(d: dict) -> None:
    """book 必须等于 cellKey 首段（12-22：汉书 174 条 book 写成三位补零／书 ID，按册读漏裁定；全库普查 40 万行只有这类 211 条不符）。
    只比字面，不假定位数（康熙等书三位、两位并存）；没有 cellKey 或格键里没有「:」的（非单字格）不查。"""
    key = str(d.get("cellKey") or d.get("cell_key") or "")
    if ":" not in key:
        return
    head = key.split(":", 1)[0]
    book = str(d.get("book") if d.get("book") is not None else "")
    if book != head:
        raise ValueError(f"决定 id={d.get('id')!r} 的 book={book!r} 与 cellKey={key!r} 首段 {head!r} 不一致：book 填册号（同格键首段），不是书 ID、也不要补零")


def fix_book_from_key(d: dict) -> bool:
    """批量写用：book 与 cellKey 首段不符时不整批拒，改成首段并告警（12-22：事件 target.book 填了书 ID，cv/console 的正常推库不该被一条卡住）。
    返回是否改了。单条 ``submit`` 仍直接拒（脚本直写，错了当场知道）。"""
    try:
        check_book_matches_key(d)
        return False
    except ValueError as e:
        key = str(d.get("cellKey") or d.get("cell_key") or "")
        old = d.get("book")
        d["book"] = key.split(":", 1)[0]
        print(f"⚠ {e}；批量写已把 book 自动改成 {d['book']!r}（原 {old!r}）")
        return True


_SRC_REVS: dict[str, dict[str, int]] = {}
_BOOK_NAMES: dict[str, list[str]] = {}


def book_spellings(book: str) -> list[str]:
    """一个册在库里可能的写法（1／01／001；非数字册名原样）。查库按册取决定、裁定、卡都走它，
    不要再各处 ``lstrip("0")`` 或 ``zfill`` 自己拼（三位册号的书 001 被 lstrip 成 1，库里读到 0 条，并号闸等于没查，GM2 12-27）。"""
    b = str(book)
    if not b.isdigit():
        return [b]
    out = []
    n = str(int(b))
    for x in (b, n, n.zfill(2), n.zfill(3)):
        if x not in out:
            out.append(x)
    return out


def _norm_book(b: str) -> str:
    b = str(b)
    return str(int(b)) if b.isdigit() else b


def normalize_book(d: dict, ws: str | None = None, names: list[str] | None = None) -> bool:
    """旧册名（002 而不是 2）归一成现行册名（12-24 脉经 c8-own-vote-backfill-1223 写成旧名；cv 虽按数值认名，别的读口不一定）。
    book 不在该工作区现行册名里、但按数字恰对上一个现行册 → 改 book、cellKey 首段、extra._ev.target.book／key，并出声（stderr）。
    对不上或查不到册名（没令牌）不动。恒开（关闭口 12-28 删）。返回是否改了。"""
    import os
    import sys
    if not _waive.refuse_off("GUJI_NO_BOOK_NORM", off=("1", "true", "yes", "on")):
        return False
    ws = d.get("ws") or ws
    book = str(d.get("book") or "")
    if not ws or not book:
        return False
    if names is None:
        if ws not in _BOOK_NAMES:
            try:
                import importlib
                _BOOK_NAMES[ws] = importlib.import_module("guji_manager.artifact_human").book_names(ws)
            except (Exception, SystemExit) as e:  # noqa: BLE001
                _BOOK_NAMES[ws] = []
                print(f"⚠ 查不到 {ws} 的现行册名（{type(e).__name__}），本次写入没做册名归一", file=sys.stderr)
        names = _BOOK_NAMES[ws]
    if not names or book in names:
        return False
    hit = [n for n in names if _norm_book(n) == _norm_book(book)]
    if len(hit) != 1:
        return False
    new = hit[0]
    d["book"] = new
    for k in ("cellKey", "cell_key"):
        key = d.get(k)
        if isinstance(key, str) and key.split(":", 1)[0] == book:
            d[k] = new + key[len(book):]
    ex = d.get("extra") if isinstance(d.get("extra"), dict) else None
    tg = ((ex or {}).get("_ev") or {}).get("target") if ex else None
    if isinstance(tg, dict):
        if tg.get("book") == book:
            tg["book"] = new
        if isinstance(tg.get("key"), str) and tg["key"].split(":", 1)[0] == book:
            tg["key"] = new + tg["key"][len(book):]
    print(f"⚠ {d.get('id')}：旧册名 {book!r} 已归一成现行册名 {new!r}", file=sys.stderr)
    return True


def check_source_rev(d: dict, ws: str | None = None) -> None:
    """册 yaml 设了 source_rev 的书：带事件信封（extra._ev）的决定，锚缺 source_rev 就补当前值并出声（stderr）；没信封的人裁／读者决定只出声。
    cv 读口换图源闸（RevGate）会静默丢掉锚缺 source_rev 的事件（12-24 康熙整簇 295 格、殿本 690 格悬空）；写入口不再默不作声。
    查不到册配置（没令牌／连不上）不拦写入，只提示一次。GUJI_NO_SRCREV_CHECK=1 关闭。"""
    import os
    import sys
    if not _waive.refuse_off("GUJI_SRCREV_CHECK", env="GUJI_NO_SRCREV_CHECK", off=("1", "true", "yes", "on")) or d.get("unit", "cell") != "cell":
        return
    ws = d.get("ws") or ws
    book = str(d.get("book") or "")
    if not ws or not book:
        return
    if ws not in _SRC_REVS:
        try:
            import importlib
            # 晚绑定：artifact_human 拉进一大串模块，静态 import 会把 decisions_client 并进老环（tests/test_import_cycles）
            _SRC_REVS[ws] = importlib.import_module("guji_manager.artifact_human").book_source_revs(ws)
        except (Exception, SystemExit) as e:  # noqa: BLE001  没令牌时 _d1 会 SystemExit
            _SRC_REVS[ws] = {}
            print(f"⚠ 查不到 {ws} 的册 source_rev（{type(e).__name__}），本次写入没做锚检查", file=sys.stderr)
    rev = _SRC_REVS[ws].get(book)
    if rev is None:
        return
    ex = d.get("extra") if isinstance(d.get("extra"), dict) else None
    ev = ex.get("_ev") if ex else None
    if isinstance(ev, dict) and isinstance(ev.get("target"), dict):
        a = ev["target"].setdefault("anchor", {}) if isinstance(ev["target"].get("anchor", {}), dict) else None
        if a is not None and a.get("source_rev") is None:
            a["source_rev"] = rev
            print(f"⚠ {d.get('id')}：册 {book} 的 source_rev={rev}，锚缺，已补（否则 cv 换图源闸会静默丢掉这条人裁）", file=sys.stderr)
    elif str(d.get("level") or "") in ("human", "reader"):
        print(f"⚠ {d.get('id')}：册 {book} 设了 source_rev，这条决定没有事件信封，cv 读口按锚 {{u}} 还原，可能被换图源闸丢掉；请改用带信封的写法（guji decision from-artifact）", file=sys.stderr)



def cv_actors() -> frozenset[str]:
    """cv 读口认的事件 actor 取值（从 cv 的 Event 模型读，不另抄一份）；读不到 cv 返回空集（不检查）。"""
    try:
        import typing
        from ._cv import Event  # type: ignore
        return frozenset(typing.get_args(Event.model_fields["actor"].annotation))
    except Exception:  # noqa: BLE001
        try:
            import typing
            from ._cv import feedback_events_mod as _fe
            Event = _fe.Event
            return frozenset(typing.get_args(Event.model_fields["actor"].annotation))
        except Exception:  # noqa: BLE001
            return frozenset()


#: 决定行（text_decision.kind）的合法取值：cv 的事件 Kind，加上决定行自己用的网站／无字类（figure、unrec、seg_defect、nochar_ack；
#: 12-24 近两日 9 本书实测都在用，cv 读口按 payload.v 还原、事件 kind 恒为 confirm，不会因它们失败）。
ROW_KINDS_EXTRA = frozenset({"figure", "unrec", "seg_defect", "nochar_ack"})
#: level 合法取值（CV0 12-24）：human／ai／machine／reader；入口还收 model（Worker 当 ai），不拒。
LEVELS_OK = frozenset({"human", "ai", "machine", "reader", "model"})


def cv_kinds() -> frozenset[str]:
    try:
        import typing
        from ._cv import feedback_events_mod as _fe
        Event = _fe.Event
        return frozenset(typing.get_args(Event.model_fields["kind"].annotation)) | ROW_KINDS_EXTRA
    except Exception:  # noqa: BLE001
        return frozenset()


def check_values(decisions: list[dict]) -> None:
    """写入口取值检查（CV0 12-24：不认的值直接拒收，报错里写明合法值）：``extra._ev.actor``（user／model／align）、``level``、``kind``。
    cv 读口见到不认的值整步失败（汉书 hs-title-imgblind-1224 的 actor="ai"）。target 的 page／col／slot 整数检查见 ``check_target_ints``。
    没带的键不查（旧行、没写 level 的不拒）。取值从 cv 读，读不到 cv 就跳过那一项。"""
    check_actor(decisions)
    kinds = cv_kinds()
    bad = []
    for d in decisions:
        if d.get("level") not in (None, "") and d["level"] not in LEVELS_OK:
            bad.append((d.get("id"), "level", d["level"]))
        if kinds and d.get("kind") not in (None, "") and d["kind"] not in kinds:
            bad.append((d.get("id"), "kind", d["kind"]))
    if bad:
        raise ValueError(f"{len(bad)} 条决定取值不合法（cv 读口会整步失败）：{bad[:5]}；level 合法值 {sorted(LEVELS_OK)}；kind 合法值 {sorted(kinds)}")


def check_actor(decisions: list[dict]) -> None:
    """决定里 ``extra._ev.actor`` 必须是 cv 认的取值（user／model／align）：写成别的（如 "ai"），cv 读口 ``Event.model_validate`` 会让
    整步失败（12-24 汉书批 hs-title-imgblind-1224 的 72 条 actor="ai"，从切字起重跑整步失败）。写入口就拒，列前 5 条。"""
    ok = cv_actors()
    if not ok:
        return
    bad = []
    for d in decisions:
        ex = d.get("extra")
        ev = ex.get("_ev") if isinstance(ex, dict) else None
        if isinstance(ev, dict) and "actor" in ev and ev["actor"] not in ok:
            bad.append((d.get("id"), ev["actor"]))
    if bad:
        raise ValueError(f"{len(bad)} 条决定的 extra._ev.actor 不在 cv 认的取值 {sorted(ok)} 里（cv 读口会整步失败）：{bad[:5]}；人写 user，模型／AI 写 model")



class DecisionsClient:
    def __init__(self, branch: str = "main", base: str | None = None, token: str | None = None):
        from . import dbconfig
        self.branch = branch
        self.base = (base or dbconfig.url("central") or "https://data.open-guji.com").rstrip("/")
        self.tokens = [token] if token else dbconfig.tokens("central", branch=branch)
        if not self.tokens:
            names = "／".join(dbconfig.token_names("central", branch=branch))
            raise SystemExit(f"连中心库要令牌（{names}；见 databases.toml [central]）")
        self.token = self.tokens[0]
        self.more = False

    # ── 底层 ────────────────────────────────────────────────────────────────
    def _call(self, method: str, path: str, *, query: dict | None = None, body: dict | None = None, retry: bool = True) -> dict:
        q = {"branch": self.branch, **{k: v for k, v in (query or {}).items() if v is not None}}
        url = f"{self.base}{path}?{urllib.parse.urlencode(q)}"
        data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
        tries = 5 if retry else 1
        i = 0
        while True:
            req = urllib.request.Request(url, data=data, method=method, headers={
                "authorization": f"Bearer {self.token}", "content-type": "application/json", "user-agent": UA,
                "x-guji-src": _src_header()})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    return json.loads(r.read())
            except urllib.error.HTTPError as e:
                try:
                    j = json.loads(e.read())
                except ValueError:
                    j = {}
                if (e.code == 401 or (e.code == 403 and method == "POST")) and self._next_token():  # 只读令牌写会 403，换下一把
                    continue
                if (e.code == 429 or e.code >= 500) and i + 1 < tries:
                    time.sleep(min(30.0, 2.0 * 2 ** i)); i += 1; continue
                raise DecisionError(e.code, j.get("error", ""), j.get("message", "")) from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if i + 1 < tries:
                    time.sleep(min(30.0, 2.0 * 2 ** i)); i += 1; continue
                raise DecisionError(0, "network", str(e)) from e

    def _next_token(self) -> bool:
        i = self.tokens.index(self.token)
        if i + 1 >= len(self.tokens):
            return False
        self.token = self.tokens[i + 1]
        return True

    # ── 读 ──────────────────────────────────────────────────────────────────
    @staticmethod
    def _drop_held(ws: str, rows: list[dict]) -> list[dict]:
        """账校准登记表机制 human_batch_hold：暂缓批的 level=human 行不当人裁读出（取值、统计、刻例入库、考题标签、ever_human_or_reader、user_ruled
        都走这里；协调者 12-28，全唐文 H-qtw-r14-promote-1228 647 行）。只在读口排除，库里事件不动；暂缓期间书文现字另由 char_freeze 冻结。"""
        try:
            from .account_registry import batch_holds
            held = batch_holds("human_batch_hold", ws)
        except Exception:  # noqa: BLE001  登记表读不出：不静默放开，也不让读口整体失败——按没有暂缓走（登记表读不出时 land_stop 本身也会停）
            return rows
        if not held:
            return rows
        return [r for r in rows if not (r.get("batch") in held and r.get("level") in ("human", None))]

    def list_page(self, ws: str, *, book: str | None = None, u: int | None = None, item: str | None = None, by: str | None = None,
                  level: str | None = None, confirmed: bool | None = None, consumed: bool | None = None,
                  limit: int = PAGE, after: str | None = None) -> tuple[list[dict], str | None]:
        if u is not None and not book:      # u 是每册各自编号：只传 ws＋u 会把别册同号的决定串进来（CV4 12-24 踩的坑）；带 u 必须带册
            raise ValueError("DecisionsClient.list_page：带 u 必须同时给 book（u 每册各自编号，不带册会串册）")
        if book and u is not None and str(book).isdigit() and after is None:
            # 单格查：册在库里有 25／025 两种写法，只查一种会漏用户本人票（12-28 殿本 25 册 u19549 的本人 figure 票存在 '25'，匿名票存在 '025'）：各写法都查、合并
            allr: list[dict] = []
            for bk in book_spellings(book):
                j = self._call("GET", "/v1/decision/list", query={
                    "ws": ws, "book": bk, "u": u, "item": item, "by": by, "level": level, "limit": limit, "after": None,
                    "confirmed": None if confirmed is None else int(confirmed), "consumed": None if consumed is None else int(consumed)})
                allr += self._drop_held(ws, j["decisions"])
            return allr, None
        j = self._call("GET", "/v1/decision/list", query={
            "ws": ws, "book": book, "u": u, "item": item, "by": by, "level": level, "limit": limit, "after": after,
            "confirmed": None if confirmed is None else int(confirmed), "consumed": None if consumed is None else int(consumed)})
        return self._drop_held(ws, j["decisions"]), j.get("next")

    # 按册取（book=…）：服务端是「(ws,level) 索引按 rowid 扫、book 在回表后才滤」，每页都可能扫完该 ws 该级别的全部行
    # （12-23 04Z decision/list 首页 612 次×约 6 万行的来源，GM4）。所以按册取改成：同一进程内把 (ws,level) 整本不带 book
    # 拉一遍缓存起来（页界走 rowid 索引，每页只读 1000 行），之后各册在本机筛；缓存 45 秒（多册循环够用，又不至于读到太旧的）。
    _WS_CACHE: dict = {}
    _WS_CACHE_TTL = 45.0

    def _ws_level_rows(self, ws: str, level: str) -> list[dict]:
        import time as _t
        key = (self.base if hasattr(self, "base") else "", ws, level, getattr(self, "branch", None))
        hit = DecisionsClient._WS_CACHE.get(key)
        if hit and _t.monotonic() - hit[0] < self._WS_CACHE_TTL:
            return hit[1]
        rows: list[dict] = []
        cur = 0
        while True:
            j = self._call("GET", "/v1/decision/list", query={"ws": ws, "format": "row", "since_seq": cur, "level": level, "limit": PAGE})
            rows += j["rows"]
            nxt = int(j["next_seq"])
            if not j["more"]:
                break
            if nxt <= cur:
                raise DecisionError(0, "no_progress", f"since_seq 翻页不前进（{cur}）")
            cur = nxt
            _t.sleep(0.2)
        rows = self._drop_held(ws, rows)
        DecisionsClient._WS_CACHE.clear()          # 只留一份，省内存
        DecisionsClient._WS_CACHE[key] = (_t.monotonic(), rows)
        return rows

    def rows_page(self, ws: str, *, since_seq: int = 0, level: str | None = None, book: str | None = None,
                  limit: int = PAGE, cache: bool = False) -> tuple[list[dict], int, bool]:
        """原始表行（snake_case，extra 已解成对象，带 ``seq``＝落库序号）按落库先后翻页：``db pull`` 落本地 decisions/ 用。
        返回 (rows, next_seq, more)；下一页把 next_seq 当 since_seq。

        ``cache=True``（缺省关）且给了 ``book``＋``level`` 时走进程内缓存（见上），结果与服务端按册取逐行一致，最长旧 45 秒。
        只给「同进程内连着查很多册、读到旧一点无妨」的只读统计用；凡是先查有没有人裁再决定写的，一律不要开。"""
        if cache and book and level and limit > 1:
            allr = self._ws_level_rows(ws, level)
            out = [r for r in allr if int(r.get("seq") or 0) > since_seq and _norm_book(r.get("book")) == _norm_book(book)]
            page = out[:limit]
            more = len(out) > limit
            nxt = int(page[-1]["seq"]) if page else since_seq
            return page, nxt, more
        j = self._call("GET", "/v1/decision/list", query={"ws": ws, "format": "row", "since_seq": since_seq, "level": level, "book": book, "limit": limit})
        return j["rows"], int(j["next_seq"]), bool(j["more"])

    def changes(self, ws: str, since: int = 0, *, limit: int = 1000, compact: bool = True) -> dict:
        """决定行变更流（Worker v0.2.0，CV0 12-25）：``GET /v1/decision/changes``，按 ws 取 ``seq > since`` 的变更。
        返回 ``{epoch, purged_upto, min_seq, first_seq, max_seq, cursor, has_more, changes:[{seq, op=i/u/d, id, row}]}``；
        i／u 带现行整行（同 rows_page 的行形、无 seq），d 或 row=null 是删；游标是单独的变更序号，不是 rowid；没有 book 参数。"""
        return self._call("GET", "/v1/decision/changes", query={"ws": ws, "since": since, "limit": min(int(limit), 1000), "compact": 1 if compact else None})

    def iter_since_ingested(self, ws: str, since: str, *, backoff_ms: int = 2000, limit: int = PAGE, **filters) -> Iterator[dict]:
        """按入库时间（``ingestedAt``，Worker v0.1.32）晚于 ``since``（ISO）翻页；同毫秒多行会在页界上漏，所以每次下一页回退 ``backoff_ms``
        重取、按 id 去重。行带 ``ingestedAt``、``book``、``cellKey``、``u``。"""
        from datetime import datetime, timedelta, timezone
        seen: set[str] = set()
        cur = since
        while True:
            q = {"ws": ws, "since_ingested": cur, "limit": limit, **{k: v for k, v in filters.items() if v is not None}}
            j = self._call("GET", "/v1/decision/list", query=q)
            rows = j["decisions"]
            for r in rows:
                if r["id"] not in seen:
                    seen.add(r["id"])
                    yield r
            nxt = j.get("next_ingested") or j.get("nextIngested")
            if not (j.get("more") and nxt):
                return
            t = datetime.fromisoformat(str(nxt).replace("Z", "+00:00")) - timedelta(milliseconds=backoff_ms)
            new = t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"
            if new <= cur:
                # 一整页都落在回退窗口内（批量导入同一两秒入库很多行）：回退会原地踏步，改按页尾时刻本身往前走；
                # 页尾那一毫秒若还有没取完的行会漏，只在这种批量页发生，且比整趟抛错好（12-14 全唐文回放 6 天窗口实测撞到）
                new = str(nxt)
                if new <= cur:
                    raise DecisionError(0, "no_progress", f"since_ingested 翻页不前进（{cur}）")
            cur = new

    def iter_ballots(self, ws: str, since_seq: int = 0) -> Iterator[dict]:
        """网站精校票（Worker v0.1.37 起存 text_decision：source=web_ballot、level=reader 的读者行，整张票在 ``extra._vote``，原键在 ``extra._key``）。
        按落库序号 ``seq`` 翻页；每行是原始表行（snake_case）。"""
        cur = since_seq
        while True:
            rows, cur, more = self.rows_page(ws, since_seq=cur, level="reader")
            for r in rows:
                if r.get("source") == "web_ballot":
                    yield r
            if not more:
                return

    def iter_book(self, ws: str, book: str, **filters) -> Iterator[dict]:
        """同 ``iter``，但册名认 1／01／001 各种写法（``book_spellings``），按决定 id 去重。"""
        seen: set = set()
        for b in book_spellings(book):
            for d in self.iter(ws, book=b, **filters):
                if d.get("id") in seen:
                    continue
                seen.add(d.get("id"))
                yield d

    def iter(self, ws: str, *, cache: bool = False, ttl: float | None = None, **filters) -> Iterator[dict]:
        """按条件翻页取决定（驼峰键）。``cache=True``（缺省关）且只给了 book（没给 u／item）时：服务端「ws＋book 按 ts 排序」没有
        对应索引，每页都要先扫该 ws 再滤册（12-23 04Z decision/list 首页 ~1030 次、每次 ~6 万行，逐册遍历的来源，GM4）；
        改成同进程内把这个 ws（同样的其余过滤）不带 book 按 ts 索引整本拉一遍缓存 45 秒、本机按册筛。
        结果与服务端一致，最长旧 45 秒；先查有没有人裁再决定写的调用点不要开。"""
        if cache and filters.get("book") and filters.get("u") is None and not filters.get("item"):
            book = str(filters["book"])
            rest = {k: v for k, v in filters.items() if k != "book" and v is not None}
            for d in self._ws_decisions(ws, rest, ttl):
                if str(d.get("book")) == book:
                    yield d
            return
        after = None
        while True:
            rows, after = self.list_page(ws, after=after, **filters)
            yield from rows
            if not after:
                return

    _DEC_CACHE: dict = {}

    def _ws_decisions(self, ws: str, rest: dict, ttl: float | None = None) -> list[dict]:
        import time as _t
        key = (self.base, ws, self.branch, tuple(sorted(rest.items())))
        hit = DecisionsClient._DEC_CACHE.get(key)
        if hit and _t.monotonic() - hit[0] < (ttl if ttl is not None else self._WS_CACHE_TTL):
            return hit[1]
        out, after = [], None
        while True:
            rows, after = self.list_page(ws, after=after, **rest)
            out += rows
            if not after:
                break
            _t.sleep(0.2)
        for k in [k for k in DecisionsClient._DEC_CACHE if k[:3] != key[:3]]:      # 只清别的工作区：同一 ws 的 human／reader 两份要并存，否则逐册轮流读两级时每册都整本重拉（ZM 12-25，31 册跑了 5 分钟没完）
            del DecisionsClient._DEC_CACHE[k]
        DecisionsClient._DEC_CACHE[key] = (_t.monotonic(), out)
        return out

    def to_land(self, ws: str, book: str) -> list[dict]:
        """已确定、还没落进 book-text 的决定（consumed=0）。存量（consumed 为空）不在内，存量仍靠逐格比对落地。
        Worker 单次最多回 5000 条；回满时 ``self.more`` 为 True——落完这批、``mark_consumed`` 之后再调一次取下一批。"""
        j = self._call("GET", "/v1/decision/to-land", query={"ws": ws, "book": book})
        self.more = bool(j.get("more"))
        return j["decisions"]

    # ── 写 ──────────────────────────────────────────────────────────────────
    def submit(self, ws: str, book: str, *, u: int | None, kind: str, value: str = "", unit: str = "cell", by: str = "manager",
               caller_kind: str = "script", u2: int | None = None, sub: str | None = None, cell_key: str | None = None,
               item: dict | None = None, note: str = "", source: str = "", batch: str = "", extra: dict | None = None,
               id: str | None = None, ts: str | None = None, level: str | None = None, confirmed: bool | None = None,
               confirmed_by: str | None = None) -> dict:
        """写一条决定。``caller_kind``：script（level=machine）、model（level=ai）；人（会员）的票由网站边缘函数带会员身份写，不走这里。
        ``id``／``ts`` 只给搬迁与重放用（沿用原事件 id 与时间）；带 id 重发幂等。
        ``level``（human／ai／machine／model／reader）、``confirmed``、``confirmed_by`` 只有 main 令牌能带：人裁、落字等不由身份推出的写法用它；
        不带就按 caller_kind 定（script→machine 已确定，model→ai 已确定）。``by`` 是提交人（存 submitted_by）。"""
        check_no_fake_human({"id": id, "source": source, "level": level}, caller_kind)
        check_human_origin({"id": id, "source": source, "level": level, "note": note, "batch": batch, "extra": extra, "confirmedBy": confirmed_by,
                            "ws": ws, "book": book, "cellKey": cell_key, "u": u, "value": value}, by)
        _nb = {"ws": ws, "book": book, "cellKey": cell_key, "id": id, "extra": dict(extra) if extra else extra}
        if normalize_book(_nb, ws):
            book, cell_key, extra = _nb["book"], _nb["cellKey"], _nb["extra"]
        check_book_matches_key({"id": id, "book": book, "cellKey": cell_key})
        check_target_ints({"id": id, "cellKey": cell_key, "extra": extra})
        check_target_required({"id": id, "cellKey": cell_key, "extra": extra})
        extra = dict(extra) if extra else extra
        _d = {"id": id, "ws": ws, "book": book, "unit": unit, "level": level, "extra": extra}
        check_source_rev(_d)
        extra = _d["extra"]
        _d["kind"] = kind
        check_values([_d])
        body = {"caller": {"kind": caller_kind, "id": by}, "ws": ws, "book": book, "unit": unit, "u": u, "kind": kind, "value": value,
                "u2": u2, "sub": sub, "cellKey": cell_key, "item": item, "note": note, "source": source, "batch": batch,
                "extra": extra or {}, "id": id, "ts": ts, "level": level, "confirmed": confirmed, "confirmedBy": confirmed_by}
        if level is not None or confirmed is not None:
            body["by"] = by          # 显式级别时，提交人如实写 by；否则 by 只是 caller.id
        got = self._call("POST", "/v1/decision/submit", body={k: v for k, v in body.items() if v is not None},
                         retry=id is not None)["decision"]
        if id is not None and isinstance(got, dict) and str(got.get("id")) == str(id):     # 同 id 幂等＝已有的原样返回：内容不同要报错，不能当写成了
            diff = [f for f in ("kind", "value", "u") if f in got and self._norm_val(got.get(f)) != self._norm_val({"kind": kind, "value": value, "u": u}[f])]
            if diff:
                ex = IdCollision(f"决定 {id} 与库里同 id 但内容不同（{diff}），没有写进去")
                ex.ids = [id]
                raise ex
        return got

    def submit_many(self, decisions: list[dict], *, by: str = "manager", caller_kind: str = "script") -> dict:
        """批量写（每批 ≤500，自动切）。``decisions`` 每项同 Worker 入参（ws、book、unit、u、kind、value、cellKey、extra、id、ts、level、confirmed、by…）；
        带 id 同 id 幂等，可放心重发。返回 {submitted, inserted}。"""
        tot = {"submitted": 0, "inserted": 0}
        check_values(decisions)
        _bad = []
        for d in decisions:
            try:
                check_human_origin(d, by)
            except ValueError as _e:
                _bad.append(f"{d.get('id')}")
        if _bad:                                   # 整批停，但列全部违规行 id（GM4 1831）
            raise ValueError(f"{len(_bad)} 条 level=human 写入没有出处（非本人账号、无 extra.human_ref／点选记录），整批不写；id：{'、'.join(_bad[:50])}{'…' if len(_bad) > 50 else ''}")
        for d in decisions:
            check_no_fake_human(d, caller_kind)
            check_target_ints(d)
            check_target_required(d)
            normalize_book(d)
            fix_book_from_key(d)
            check_source_rev(d)
        for i in range(0, len(decisions), 500):
            r = self._call("POST", "/v1/decision/submit-many", body={"caller": {"kind": caller_kind, "id": by}, "decisions": decisions[i:i + 500]},
                           retry=all(d.get("id") for d in decisions[i:i + 500]))
            tot["submitted"] += r["submitted"]; tot["inserted"] += r["inserted"]
            if r["inserted"] < r["submitted"]:                  # 有行没进：同 id 幂等＝库里已有。内容必须相同才算重复写，否则报错（12-25 脉经 13 格被静默吞）
                self.check_same_id_same_content(decisions[i:i + 500])
            if r.get("rejected"):            # Worker 对「不合格的行」列在 rejected（PR 261，partial 模式）：调用方必须处理，不能当成功
                tot.setdefault("rejected", []).extend(r["rejected"])
        return tot

    #: 比「同一条决定」用的字段（库里 list 回的是 camelCase，提交入参也是；两边缺省都按空）
    _SAME_FIELDS = ("book", "u", "u2", "kind", "value", "cellKey", "level")

    @staticmethod
    def _norm_val(v):
        return "" if v is None else (int(v) if isinstance(v, bool) is False and isinstance(v, (int, float)) else str(v))

    def check_same_id_same_content(self, decisions: list[dict]) -> int:
        """提交后核一遍：同 id 在库里已有时，内容（册、u、种类、字、格键、级别）必须与这次提交的相同，不同就抛 ``IdCollision``，
        不许静默当成重复写。序号来自本机镜像、别的会话同时写同一批时会算出同一个 id（脉经 13 格被吞）。返回核对过的条数。"""
        from collections import defaultdict
        by_key: dict[tuple, list[dict]] = defaultdict(list)
        for d in decisions:
            if d.get("id") and d.get("ws") and d.get("book") and d.get("u") is not None:
                by_key[(d["ws"], d["book"], int(d["u"]))].append(d)
        clash, checked = [], 0
        for (ws, book, u), ds in by_key.items():
            have = {str(x.get("id")): x for x in self.list_page(ws, book=book, u=u)[0]}
            for d in ds:
                x = have.get(str(d["id"]))
                if x is None:
                    continue
                checked += 1
                diff = [f for f in self._SAME_FIELDS if f in d and self._norm_val(d.get(f)) != self._norm_val(x.get(f))]
                if diff:
                    clash.append((d["id"], d.get("cellKey"), diff))
        if clash:
            ex = IdCollision(f"{len(clash)} 条决定与库里同 id 但内容不同，没有写进去（库按同 id 静默忽略）：{clash[:5]}。"
                              f"换 id 再写（id 里带内容指纹，见 event_ids.fp_id）")
            ex.ids = [c[0] for c in clash]
            raise ex
        return checked

    def annotate(self, ws: str, ids: list[str], patch: dict) -> int:
        """给已有决定行的 extra 合并白名单键（目前只有 ``follow``，见 follow_mark）。不改 value／level／u／cellKey。需要 Worker
        ``/v1/decision/annotate``；返回实际改的条数。"""
        raise RuntimeError("annotate 暂未启用：中心库不加标记接口（CV0 12-25），跟随格只用名单")
        n = 0
        for i in range(0, len(ids), 500):
            n += self._call("POST", "/v1/decision/annotate", body={"ws": ws, "ids": ids[i:i + 500], "patch": patch}, retry=True)["updated"]
        return n

    def confirm(self, ws: str, id: str, *, member_id: str, role: str) -> dict:
        """reviewer 以上确认一条未确定的意见（已被确认回 409）。"""
        return self._call("POST", "/v1/decision/confirm", body={"caller": {"kind": "member", "id": member_id, "role": role}, "ws": ws, "id": id},
                          retry=False)["decision"]

    def mark_consumed(self, ws: str, ids: list[str], ver: str) -> int:
        """落到 dev 之后才调。一次最多 500 个；返回实际更新条数。"""
        n = 0
        for i in range(0, len(ids), 500):
            n += self._call("POST", "/v1/decision/consumed", body={"ws": ws, "ids": ids[i:i + 500], "ver": ver}, retry=False)["updated"]
        return n

    def reset_consumed(self, ws: str, ids: list[str]) -> int:
        """撤回「已落地」标记（兜底核对发现标了但 book-text 里没有）。返回实际改回的条数。"""
        n = 0
        for i in range(0, len(ids), 500):
            n += self._call("POST", "/v1/decision/consumed", body={"ws": ws, "ids": ids[i:i + 500], "reset": True}, retry=False)["reset"]
        return n

    def confirm_many(self, ws: str, items: list[dict]) -> int:
        """脚本替会员确认读者行（Worker v0.1.38，只认 main 令牌）：``items=[{id, by}]``，by＝投票人会员号。
        只改还没确认的读者行，返回实际确认的条数。一次最多 500 条。"""
        n = 0
        for i in range(0, len(items), 500):
            n += self._call("POST", "/v1/decision/confirm-many", body={"ws": ws, "items": items[i:i + 500]}, retry=False)["confirmed"]
        return n

    def void(self, ws: str, *, ids: list[str] | None = None, book: str | None = None, keys: list[str] | None = None,
             us: list[int] | None = None, batch: str | None = None, dry_run: bool = True,
             by: str | None = None, reason: str | None = None, ticket: str | None = None,
             approval: str | None = None) -> dict:
        """撤决定（硬删，Worker v0.1.31，只认 main 令牌，每次最多 5000 行）。返回 ``{matched, deleted, ids}``。**缺省只演练**。

        **真删（dry_run=False）必须给 ``reason``、``ticket``（删单号）、``approval``（批准出处）**（CV0 12-25）：缺任一样抛
        ``hard_delete.HardDeleteRefused``、不发请求；三样拼成「原因｜删单 …｜批准 …」写进撤销留档的 reason，记录里不写会员号。

        ``by``／``reason`` 随请求送去，记进 Worker 的撤销留档 decision_void_log（Worker ≥ 留档版起，删前先留整行，
        可 ``void_log``／``restore`` 查与恢复）。真删（dry_run=False）时强烈建议都给：谁撤的、为什么。"""
        if not dry_run:
            from .hard_delete import record_text
            if not str(by or "").strip():
                from .hard_delete import HardDeleteRefused
                raise HardDeleteRefused("硬删人裁必须给 by（谁删的）")
            reason = record_text(reason, ticket, approval)
        body = {"ws": ws, "ids": ids, "book": book, "keys": keys, "us": us, "batch": batch, "dry_run": dry_run, "by": by, "reason": reason}
        return self._call("POST", "/v1/decision/void", body={k: v for k, v in body.items() if v is not None}, retry=False)

    def waive_log_post(self, *, gate: str, why: str, ticket: str, **opt) -> dict:
        """豁免记录写库（CV0 #339：POST /v1/waive_log，main 令牌；gate／why／ticket 必填，重发同一条回原 id；带号返回 400 waive_has_ids）。"""
        body = {"gate": gate, "why": why, "ticket": ticket}
        for k in ("ts", "cmd", "machine", "actor", "manager_version", "book", "vol"):
            if opt.get(k) not in (None, ""):
                body[k] = opt[k]
        return self._call("POST", "/v1/waive_log", body=body, retry=False)

    def waive_log_get(self, *, since: str | None = None, gate: str | None = None, after_id: int | None = None, limit: int | None = None) -> dict:
        q = {k: v for k, v in {"since": since, "gate": gate, "after_id": after_id, "limit": limit}.items() if v is not None}
        return self._call("GET", "/v1/waive_log", query=q)

    def void_log(self, ws: str, *, id: str | None = None, void_batch: str | None = None, book: str | None = None,
                 u: int | None = None, include_restored: bool = False, limit: int | None = None) -> dict:
        """查撤销留档（只读，main 令牌）：``{count, rows:[{id, row, void_by, reason, void_batch, at, restored_at}]}``。"""
        q = {"ws": ws, "id": id, "void_batch": void_batch, "book": book, "u": u, "limit": limit,
             "include_restored": "1" if include_restored else None}
        return self._call("GET", "/v1/decision/void-log", query=q)

    def restore(self, ws: str, *, ids: list[str] | None = None, void_batch: str | None = None, dry_run: bool = True) -> dict:
        """把撤销留档里的行放回 text_decision（main 令牌）：``{matched, restored, skipped_existing, ids}``。**缺省只演练**。
        放回的是原样有效的决定（含当时的 level／confirmed），要不要恢复由调用方判断。"""
        body = {"ws": ws, "ids": ids, "void_batch": void_batch, "dry_run": dry_run}
        return self._call("POST", "/v1/decision/restore", body={k: v for k, v in body.items() if v is not None}, retry=False)
