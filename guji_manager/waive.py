# -*- coding: utf-8 -*-
"""一次性豁免（GM3 12-27，用户同意：安全闸不留 env 关闭口，要放行只走命令行并留痕）。

用法（任一 guji 命令都可带，会在入口处从 argv 里摘掉）::

    guji swap book-text … --waive swap_page_waive=表格页整页删，已看图 --ticket GUJI-1234

* 门名＝原来那个 env 去掉 ``GUJI_`` 前缀、转小写（``GUJI_SWAP_PAGE_WAIVE`` → ``swap_page_waive``）；可重复 ``--waive``。
* ``--ticket`` 必给（Jira 号或总管令消息号）；缺了直接退出，不放行。
* 每次放行都在 ``<GUJI_WORKSPACE>/reports/_waivers.tsv`` 留一行（时间、门、理由、票、命令），有效期只此一次运行（子进程经 ``_GUJI_WAIVERS`` 继承）。
* **旧 env 不再生效**：只要还设着旧的 ``GUJI_*_WAIVE／_OK／…``，调用到那道闸时报错并说明新用法，不悄悄失效。
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

PASS_ENV = "_GUJI_WAIVERS"      # 父进程→子进程：JSON {"gate": {"why":…, "ticket":…}}；只由本模块写

_GRANTS: dict[str, dict] = {}
_LOADED = False
_LOGGED: set[str] = set()
_ARGV_TICKET = ""


class WaiveError(SystemExit):
    pass


def gate_env(gate: str) -> str:
    return "GUJI_" + gate.upper()


def _die(msg: str):
    print(f"✗ {msg}", file=sys.stderr)
    raise WaiveError(2)


_EMPTY_WORDS = frozenset({"测试", "test", "tests", "ok", "okay", "无", "没有", "同上", "需要", "要", "临时", "放行", "放行一下", "先放行", "不知道",
                          "随便", "todo", "tbd", "xxx", "none", "n/a", "na", "试试", "试一下", "看看", "急", "紧急", "有事", "理由", "原因", "因为"})


def bad_reason(why: str) -> str:
    """理由太空返回说明，合格返回空串：去掉空白与标点后至少 4 个字；不许是「测试／同上／放行」这类空话，也不许同一个字重复。"""
    core = "".join(ch for ch in (why or "") if ch.isalnum())
    if len(core) < 4:
        return f"理由太短（去掉标点空白后要至少 4 个字，现在 {len(core)} 个）：写清为什么要放行这一次"
    if core.lower() in _EMPTY_WORDS or len(set(core)) == 1 or core.isdigit():
        return "理由是空话（测试、同上、放行之类）：写清为什么要放行这一次、涉及哪册哪格"
    return ""


def _extract_argv(argv: list[str]) -> tuple[list[str], dict[str, str], str]:
    rest: list[str] = []
    gates: dict[str, str] = {}
    ticket = ""
    it = iter(range(len(argv)))
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--waive", "--ticket") and i + 1 < len(argv):
            v = argv[i + 1]
            if a == "--ticket":
                ticket = v.strip()
            else:
                g, _, why = v.partition("=")
                gates[g.strip()] = why.strip()
            i += 2
            continue
        if a.startswith("--ticket="):
            ticket = a.split("=", 1)[1].strip()
        elif a.startswith("--waive="):
            g, _, why = a.split("=", 1)[1].partition("=")
            gates[g.strip()] = why.strip()
        else:
            rest.append(a)
        i += 1
    return rest, gates, ticket


def load(argv: list[str] | None = None, *, strip_sys_argv: bool = True) -> None:
    """入口处调一次：摘掉 argv 里的 --waive／--ticket，登记本次运行的豁免；再合并父进程传来的。"""
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    src = sys.argv[1:] if argv is None else argv
    global _ARGV_TICKET
    rest, gates, ticket = _extract_argv(src)
    _ARGV_TICKET = ticket
    if gates:
        if not ticket:
            _die("--waive 要同时给 --ticket <Jira 号或总管令消息号>：一次性豁免必须有出处，没放行")
        for g, why in gates.items():
            if not why:
                _die(f"--waive {g}= 后面要写理由")
            if (_m := bad_reason(why)):
                _die(f"--waive {g}：{_m}")
            _GRANTS[g] = {"why": why, "ticket": ticket}
        os.environ[PASS_ENV] = json.dumps(_GRANTS, ensure_ascii=False)
    if argv is None and strip_sys_argv and (gates or ticket):
        sys.argv[1:] = rest
    try:
        for g, d in json.loads(os.environ.get(PASS_ENV) or "{}").items():
            _GRANTS.setdefault(g, d)
    except ValueError:
        pass


def _legacy(gate: str) -> None:
    env = gate_env(gate)
    if os.environ.get(env) not in (None, ""):
        _die(f"旧的环境变量 {env} 已不再生效（安全闸不留 env 关闭口）。一次性放行请改用命令行：--waive {gate}=<理由> --ticket <号>")


def reason(gate: str) -> str:
    """这道闸本次是否被豁免：被豁免返回理由（留痕），没有返回空串。"""
    load()
    _legacy(gate)
    g = _GRANTS.get(gate)
    if not g:
        return ""
    if gate not in _LOGGED:
        _LOGGED.add(gate)
        _log(gate, g)
    return g["why"]


def on(gate: str) -> bool:
    return bool(reason(gate))


_TEST_OFF: dict[str, bool] = {}


def refuse_off(key: str, env: str | None = None, off: tuple = ("0", "off", "false", "no")) -> bool:
    """安全闸是否开着（恒 True，除测试夹具）。关闭口已删（GM3 12-27，用户同意：要关只能发新版）：
    旧 env 还设成「关」就报错说明，不悄悄失效也不悄悄关。``env`` 默认同 ``key``（反向开关如 GUJI_NO_X 才另给）。"""
    e = env or key
    v = os.environ.get(e)
    if v is not None and v.strip().lower() in off:
        _die(f"{e}={v}：这道安全闸的关闭口已删（要关须发新版 manager）；请去掉这个环境变量")
    return not _TEST_OFF.get(key, False)


def test_off(monkeypatch, key: str) -> None:
    """只给测试夹具：在测试里关掉某道闸（只在 pytest 进程里有效）。"""
    assert "pytest" in sys.modules, "test_off 只能在测试里用"
    monkeypatch.setitem(_TEST_OFF, key, True)


def test_on(monkeypatch, key: str) -> None:
    monkeypatch.setitem(_TEST_OFF, key, False)


def internal(gate: str, why: str) -> None:
    """代码内部的程序化放行（如 reanchor 补锚照抄旧框）：不要 ticket，但留痕。"""
    load()
    _GRANTS.setdefault(gate, {"why": why, "ticket": "内部放行"})     # 票号中心库要至少 3 个字


def add(gate: str, why: str) -> None:
    """命令行里原有的专用放行参数（如 ``swap book-text --waive-hold 理由``）走这里：同样要 --ticket、同样留痕、子进程继承。"""
    load()
    if (_m := bad_reason(why)):
        _die(f"放行 {gate}：{_m}")
    ticket = next((g["ticket"] for g in _GRANTS.values()), "") or _ARGV_TICKET
    if not ticket:
        _die(f"放行 {gate} 要同时给 --ticket <Jira 号或总管令消息号>：一次性豁免必须有出处，没放行")
    _GRANTS[gate] = {"why": why, "ticket": ticket}
    os.environ[PASS_ENV] = json.dumps(_GRANTS, ensure_ascii=False)


def export_env(env: dict | None = None) -> dict:
    """给子进程用：把本次豁免放进它的环境（只用于本模块的继承，不是旧 env）。"""
    env = dict(os.environ if env is None else env)
    if _GRANTS:
        env[PASS_ENV] = json.dumps(_GRANTS, ensure_ascii=False)
    return env


_SECRET_PREFIXED = re.compile(r"(?i)(bearer\s+[A-Za-z0-9._~+/=-]{8,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{16,}|AGE-SECRET-KEY-[A-Z0-9]+|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,})")
_LONG_TOKEN = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z0-9+/=_-]{24,}(?![A-Za-z0-9_])")     # 24 位以上连续字母数字：令牌形态
_HEX16 = re.compile(r"(?<![0-9A-Za-z])[0-9a-f]{16}(?![0-9A-Za-z])")                        # 匿名号形态
_MEMBER_CODE = re.compile(r"(?<![0-9A-Za-z])[A-Z0-9]{8}(?![0-9A-Za-z])")                  # 会员号形态：8 位大写字母数字
_ENV_ASSIGN = re.compile(r"\b([A-Z][A-Z0-9_]*(?:TOKEN|SECRET|KEY|PASSWORD|PASSWD)[A-Z0-9_]*)=\S+")


def scrub(text: str, *, ticket: bool = False) -> str:
    """豁免记录写库／落盘前的过滤（GM2 12-28，总管令）：理由和命令里可能带令牌、会员号、匿名号、本人名。
    一律替换成代称：令牌→「[令牌]」，会员号／匿名号→「[号]」，本人名→「用户」。
    ``ticket=True``（票号字段）：票号本身（GUJI-1234、cmsg_…）要留，只过滤带前缀的令牌和本人的号。"""
    s = str(text or "")
    s = _ENV_ASSIGN.sub(lambda m: f"{m.group(1)}=[令牌]", s)
    s = _SECRET_PREFIXED.sub("[令牌]", s)
    try:
        from . import owner_ids as _o
        for c in sorted(_o.member_codes() | _o.anon_ids(), key=len, reverse=True):
            s = re.sub(re.escape(c), "[号]", s, flags=re.I)
        for nm in sorted((x for x in _o.owner_bys() if not x.startswith(("member:", "anon:"))), key=len, reverse=True):    # 本人在裁定 by 里的名字，来自本人名单
            s = re.sub(re.escape(nm), "用户", s, flags=re.I)
    except Exception:  # noqa: BLE001 —— 本人名单读不到也要过滤通用形态（令牌、8 位大写、16 位十六进制）
        pass
    if not ticket:
        s = _LONG_TOKEN.sub("[令牌]", s)
        s = _HEX16.sub("[号]", s)
        s = _MEMBER_CODE.sub("[号]", s)
    return s


WAIVE_LOG_ONLINE = True    # /v1/waive_log 随中心库 v0.2.2 上线（12-28）；False 时只写本机 _waivers.tsv（测试夹具用）


def _post_log(gate: str, g: dict) -> None:
    """豁免记录写中心库：全部字段先 scrub；写失败只告警，不拦（本机 tsv 仍在）。"""
    if not WAIVE_LOG_ONLINE:
        return
    try:
        from . import __version__
        import importlib      # 晚绑定：decisions_client 已经 import waive，这里不能再静态 import 回去（import 环检查）
        # 各字段长度上限同 Worker waivelog.ts，超了整条拒收
        importlib.import_module(__package__ + ".decisions_client").DecisionsClient().waive_log_post(
            gate=gate[:64], why=scrub(g["why"])[:500], ticket=scrub(g["ticket"], ticket=True)[:120],
            ts=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), cmd=scrub(" ".join(sys.argv[:3]))[:200],
            machine=scrub(os.environ.get("GUJI_MACHINE") or "")[:64], actor=scrub(os.environ.get("GUJI_ACTOR") or "")[:64],
            manager_version=__version__[:32])
    except Exception as e:  # noqa: BLE001
        print(f"⚠ 豁免记录没写进中心库（{type(e).__name__}），本机 _waivers.tsv 有记录", file=sys.stderr)


def _log(gate: str, g: dict) -> None:
    print(f"⚠ 一次性豁免：{gate}（理由：{scrub(g['why'])}；票：{scrub(g['ticket'], ticket=True)}）", file=sys.stderr)
    try:
        root = Path(os.environ.get("GUJI_WORKSPACE") or ".")
        f = root / "reports" / "_waivers.tsv"
        f.parent.mkdir(parents=True, exist_ok=True)
        new = not f.exists()
        with f.open("a", encoding="utf-8") as fh:
            if new:
                fh.write("time\tgate\twhy\tticket\tcmd\n")
            cmd = scrub(" ".join(sys.argv[:3])).replace("\t", " ")
            fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\t{gate}\t{scrub(g['why']).replace(chr(9), ' ')}\t{scrub(g['ticket'], ticket=True)}\t{cmd}\n")
    except OSError:
        pass
    _post_log(gate, g)


# --- 测试用 ---
def grant(monkeypatch, gate: str, why: str = "测试", ticket: str = "TEST-0") -> None:
    global _LOADED
    _LOADED = True
    if not str(why).strip():
        monkeypatch.delitem(_GRANTS, gate, raising=False)
        return
    monkeypatch.setitem(_GRANTS, gate, {"why": str(why).strip(), "ticket": ticket})


def revoke(monkeypatch, gate: str) -> None:
    global _LOADED
    _LOADED = True
    monkeypatch.delitem(_GRANTS, gate, raising=False)
