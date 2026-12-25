"""网站投票人（voter）的短标识。

voter 两种形（网站 #924 起）：匿名是 16 位十六进制（随机）；登录会员是成员 uid＝36 位 UUIDv7（跨设备同一个）。
manager 多处只拿 voter 前几位当身份（意见 id 尾巴、刷票同源、去重、人裁事件里的「意见来源」）。UUIDv7 开头 12 位是
毫秒时间戳，前 6 位相同的范围约 4.6 小时，同一阵注册的会员会撞；所以 UUID 形改取尾部随机段（去掉连字符后的后 16 位）。
匿名形原样不动，已有的 id、事件文字都不变。网站公开接口给的 ``who``（短标识）要用同一规则：``voter_tag(voter)[:6]``。
"""
from __future__ import annotations

import os
import re

_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


#: 会员号（网站 docs/membership.md）：8 位＝7 位随机＋1 位校验，Crockford Base32 去 I L O U；与网站 `codeCheckChar` 同算法。
_CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_CODE_WEIGHTS = (1, 3, 5, 7, 9, 11, 13)


def is_member_code(voter: str | None) -> bool:
    """是不是会员号（紧凑形，大写、无横线，校验位对）。匿名 voter 是 16 位十六进制，长度就不同，不会混。"""
    c = voter or ""
    if len(c) != 8 or any(ch not in _CODE_ALPHABET for ch in c):
        return False
    return _CODE_ALPHABET[sum(w * _CODE_ALPHABET.index(ch) for w, ch in zip(_CODE_WEIGHTS, c[:7])) % 32] == c[7]


def is_member(voter: str | None) -> bool:
    """登录会员的票：新形＝会员号（8 位），旧形＝成员 uid（UUIDv7，11-27 前有数小时的票）。"""
    return bool(voter) and (bool(_UUID.match(voter)) or is_member_code(voter))


def voter_tag(voter: str | None) -> str:
    """取短标识用的串：会员 uid 取去连字符后的后 16 位（随机段），其余原样。调用方再按需截前 6／16 位。"""
    v = voter or ""
    if _UUID.match(v):
        return v.replace("-", "").lower()[-16:]
    return v


#: 用户本人的网站身份名单不在仓里：见 ``owner_ids``（读不到即报错）。本人的票／人裁按「用户本人」统计，不单列待确认。
def is_owner_by(by) -> bool:
    """裁定事件 ``payload.by`` 是不是用户本人：精确等于本人写法之一（GM2 12-06：不做子串匹配；匿名号比完整 16 位）。"""
    from .owner_ids import owner_bys
    return str(by or "").strip() in owner_bys()


def is_reader_anon(v: dict) -> bool:
    """非本人登记的匿名读者号（16 位小写十六进制）投的票：就算落字，事件也只记读者级，不升 human（CV0 12-25）。
    会员票不在此列（用户 12-06：member:* 一律算人裁）。"""
    from .owner_ids import owner_anon_map
    voter = str(v.get("voter") or "")
    return bool(re.fullmatch(r"[0-9a-f]{16}", voter)) and voter not in owner_anon_map()


def vote_reviewer(by: str | None, default: str | None) -> str | None:
    """网页票事件的 ``reviewer``：``by`` 里没有本人写法就记投票人本身，不记跑批时给的名字（缺省 sheldon）。"""
    parts = [p for p in str(by or "").split("、") if p]
    if not parts or any(is_owner_by(p) for p in parts):
        return default
    return str(by)


def voter_ident(v: dict) -> str:
    """一票的投票人身份：网站会员号迁移（11-27，36 位 uid → 8 位会员号）后的票带 ``voter_prev``＝原 uid，
    按原值认，与迁移前已导入的票、人裁事件「意见来源」对得上；没有 ``voter_prev`` 就是 ``voter``。"""
    return str(v.get("voter_prev") or v.get("voter") or "")


def voter_by(v: dict) -> str:
    """裁定事件 ``payload.by`` 里这位投票人的写法：会员＝``member:<会员号>``（紧凑形，后台按号反查邮箱）；
    旧 uid 形（没迁成会员号的）＝``member:<uid 随机段 16 位>``；匿名＝``anon:<voter 前 16 位>``。
    会员号只认票上现在的 ``voter``（不取 ``voter_prev``：那是迁移前的 uid）。"""
    voter = str(v.get("voter") or "")
    if is_member_code(voter):
        return f"member:{voter}"
    if is_member(voter):
        return f"member:{voter_tag(voter)}"
    return f"anon:{voter_tag(voter_ident(v))[:16]}"


#: 票上 ``role``（网站 cellreview 12-12 起按 session cookie 记下投票人当时的会员角色，匿名写 ``anon``）里，能让票直接落字的角色。
#: 用户 12-12 定：匿名、reader 的票不自动落字（留在意见里等 editor 确认）；reviewer、editor、admin 的票自动落。
STAFF_ROLES: frozenset[str] = frozenset({"reviewer", "editor", "admin"})


ANON_WAIT_WHY = "匿名票（无 role 的老票）：用户 12-12「匿名票不自动落」与 12-19「不冲突就落」冲突，等用户定"


def is_unvetted_anon(v: dict) -> bool:
    """网站匿名读者号（16 位小写十六进制）的票，且不是用户本人确认过的匿名号。12-23 起这类票（无 role 的老票）暂不自动落，
    原票照留不作废，等用户在 12-12 与 12-19 两条之间定（Web 去问）。AI 名的票、会员票、本人匿名号不算。"""
    import os
    if os.environ.get("GUJI_LAND_WEB_ANON_NOROLE", "") in ("1", "true", "yes"):   # 用户答复后放开＝12-19 旧口径
        return False
    voter = str(v.get("voter") or "")
    if not re.fullmatch(r"[0-9a-f]{16}", voter):
        return False
    from .owner_ids import owner_anon_map
    return voter not in owner_anon_map()


ANON_OLD_LAND_ENV = "GUJI_ANON_OLD_LAND"       # =1 才放开「无 role 的匿名老票」落字（缺省关；用户 12-24 20:13／20:27Z 答复：不冲突的落、冲突的列单；GM4 跑批时显式给）
#: 12-10 01:39–01:51Z 的票不是用户本人投的（用户 12-24 答复），不当本人票；放开后也不自动落，由 GM4 逐票核对后点名落
NOT_OWNER_WINDOW_MS = (1796866740000, 1796867519999)
ANON_WINDOW_WHY = "匿名票：12-10 01:39–01:51Z 的票不是用户本人投的，不自动落，逐票核对（用户 12-24）"


def anon_old_open() -> bool:
    import os
    return os.environ.get(ANON_OLD_LAND_ENV, "").strip() == "1"


ANON_NUMBER_WHY = "匿名票：这个号在 12-10 01:39–01:51Z 时间窗里投过票，用户说那段不是本人投的，这个号的票一律不自动落，逐票核对（用户 12-24）"
ANON_LOOKUP_WHY = "匿名票：查不到 12-10 01:39–01:51Z 时间窗里是哪个号投的（中心库读失败），拒落"
_WINDOW_ISO = ("2026-12-10T01:39:00Z", "2026-12-10T01:52:00Z")     # 时间窗：投票时刻（中心库网站票行的 ts 就是投票时刻）；窗口本身可以进仓，号值不进仓
_window_voters_cache: frozenset[str] | None = None


def _central_window_voters() -> frozenset[str]:
    """运行时从中心库查：12-10 01:39–01:51Z 时间窗里投网站票的号（所有书、逐 ws 读）。号值只在内存里，不落盘、不打印。读失败就抛。"""
    from .datastore.d1conn import HttpBackend
    be = HttpBackend()
    _, rs = be.read("SELECT ws FROM workspaces ORDER BY ws", [])
    out: set[str] = set()
    for (ws,) in rs:
        _, rows = be.read("SELECT DISTINCT json_extract(extra, '$._vote.voter') FROM text_decision WHERE ws = ? AND source = 'web_ballot' AND ts >= ? AND ts < ?",
                          [ws, _WINDOW_ISO[0], _WINDOW_ISO[1]])
        out |= {str(r[0]).strip().lower() for r in rows if r and r[0]}
    return frozenset(out)


def window_voters() -> frozenset[str]:
    """时间窗里的号（缓存一次；测试可把 ``_window_voters_cache`` 或本函数换掉）。读失败抛 RuntimeError。"""
    global _window_voters_cache
    if _window_voters_cache is None:
        try:
            _window_voters_cache = _central_window_voters()
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"{type(e).__name__}") from None
    return _window_voters_cache


def anon_old_blocked(v: dict) -> str | None:
    """无 role 的匿名老票现在能不能自动落：能＝None，不能＝原因。没放开（缺省）＝等用户定；放开后：①票自己落在 12-10 01:39–01:51Z 时间窗里；
    ②或投票号就是窗口里投票的那个号（运行时从中心库查出，所有书一样，号值不存任何地方）；③或查不到窗口里是哪个号——都不自动落（查不到＝拒落，不放过）。
    放开只放「能不能进快道」；与库里人裁冲突的票照旧由 classify 的「匿名票与已有人裁不一致，不覆盖」拦下并列单，停落名单、AI 不盖人裁等闸不变。"""
    if "role" in v or not is_unvetted_anon(v):
        return None
    if not anon_old_open():
        return ANON_WAIT_WHY
    try:
        ts = int(float(v.get("ts") or 0))
    except (TypeError, ValueError):
        ts = 0
    if NOT_OWNER_WINDOW_MS[0] <= ts <= NOT_OWNER_WINDOW_MS[1]:
        return ANON_WINDOW_WHY
    try:
        wv = window_voters()
    except RuntimeError:
        return ANON_LOOKUP_WHY
    if str(v.get("voter") or "").strip().lower() in wv:
        return ANON_NUMBER_WHY
    return None


def is_owner_vote(v: dict) -> bool:
    """票是用户本人投的（登记的本人会员号／匿名号，或事件提交人记成本人）。本人名单读不到会抛错，调用方按「认不出」处理。
    放在 voter 里、web_votes 去调它：反过来 voter 调 web_votes 会成 import 环（test_import_cycles）。"""
    from . import owner_ids as O
    voter = str(v.get("voter") or "")
    return voter in O.member_codes() or voter in O.anon_ids() or voter in O.owner_anon_map() or is_owner_by(v.get("_by")) \
        or is_owner_by(f"member:{voter}") or is_owner_by(f"anon:{voter}")


def may_land(v: dict) -> bool:
    """这一票能不能不经 editor 确认直接落字（写人裁事件、改 book-text）。

    票上没有 ``role``＝12-12 以前的老票，照旧（行为不变，已落的不回头改）；有 ``role``＝只有会员且角色是 reviewer／editor／admin 才算。
    AI 名的票（``voter_by`` 是 AI 名）不在这里管：它们本来就不经网站落，由 collect 的放行闸挂起。"""
    if "role" not in v:
        # 无 role＝网站 12-12 以前的老票。服务端 12-12 起按登录身份写 role（请求体不采信、只有 /v1/web/vote 一条写路径，Web 12-25 答），之后无 role 的新票为 0，
        # 所以「无 role 不落」改成缺省（根治核查 14.6：读者单人意见不得批量升人裁）；要对账落老票的一趟显式设 GUJI_NOROLE_OLD_LAND=1（GM4）。
        if os.environ.get("GUJI_NOROLE_OLD_LAND") != "1":
            try:                                                 # 用户本人的会员号／匿名号的老票也没有 role：先按提交者认本人，本人照旧（GM4 12-25：殿本 488＋983 张）
                if not is_owner_vote(v):
                    return False
            except Exception:                                    # noqa: BLE001  本人名单读不到＝认不出本人，宁拦不放
                return False
        return anon_old_blocked(v) is None              # 12-23：无 role 的匿名号老票暂停自动落；12-24 起 GUJI_ANON_OLD_LAND=1 才放开（排除 12-10 01:39–01:51Z），本人匿名号照旧
    return v.get("role") in STAFF_ROLES and is_member(str(v.get("voter") or ""))
