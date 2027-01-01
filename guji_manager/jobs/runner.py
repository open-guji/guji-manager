"""执行方：从任务库领单，按 spec 一口气跑完（准备 → 铺底 → 检查 → 跑 → 对比 → 存包），每步记进库。

只在云端执行会话里跑（Default 环境：/opt/guji-cv-seed 是 cv 检出、/opt/guji-venv 是装好的环境）。
本模块自己从另一份检出（/opt/guji-runner，跟 dev）运行：任务要的 cv 版本切的是 seed，不会把执行方自己切没了。
任务的每条命令都用 /opt/guji-venv/bin/guji、去掉 PYTHONPATH 跑，所以跑的是任务点名的那版 cv。

不推中心库、不标 main、不改仓库；存包只用 `--change`（缺省 job<号>）。凭据只从本进程环境取，不写进库与日志。
"""
from __future__ import annotations
from guji_manager import resources as _res

from .. import _cv  # cv_repo()：本文件原在 cv 包里，按 __file__ 找 cv 仓
import hashlib
import json
import os
import random
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import board as BOARD
from . import items as bench_items
from . import book_repo as BR
from . import exit_trace as XT
from . import guard as GD
from . import release_pick as RP
from . import safe_checkout as SC
from .._cv import jobs_spec as SP
from .._cv import jobs_store as S
from .notify import notify_submitters
from ..products_io import decide_dir as _decide_dir

SEED = Path(os.environ.get("GUJI_JOBS_SEED", "/opt/guji-cv-seed"))
VENV = Path(os.environ.get("GUJI_JOBS_VENV", "/opt/guji-venv"))
HOME = Path(os.environ.get("GUJI_JOBS_HOME", str(Path.home() / ".guji-jobs")))
RUNNER_ROOT = _cv.cv_repo()       # 执行方自己的 cv 检出（rerun_prep.sh 取这里的，跟 dev）
HEARTBEAT_S = 60
#: 跑单时每这么多拍顺手收回一次别家过期的领单（`reap` 原先只在两单之间跑，长单期间失联单要等很久才退回排队）
REAP_EVERY = int(os.environ.get("GUJI_JOBS_REAP_EVERY", "5"))
IDLE_BOARD_S = 300           # 空闲执行方刷新看板的节流（秒）
#: rerun_prep.sh 里失败多半是网络／库的段（失败了换个会话重试）；其余段（钉子账、建字形库、语料校验…）是配置问题
#: 准备 db-pull 段遇 D1 过载的重试次数／基础等待秒（第 n 次等 n×基础×抖动）；GUJI_PREP_OVERLOAD_RETRIES=0 关
PREP_OVERLOAD_RETRIES = int(os.environ.get("GUJI_PREP_OVERLOAD_RETRIES") or 3)
PREP_OVERLOAD_WAIT_S = float(os.environ.get("GUJI_PREP_OVERLOAD_WAIT_S") or 30)
_D1_OVERLOAD = re.compile(r"overloaded|too many resources|CPU time limit|\b50[0-4]\b|\b429\b|d1_overloaded|internal", re.I)
_PREP_ENV_PARTS = {"cv", "克隆工作区", "db-pull", "取原图", "模板索引", "基线包"}
#: 准备脚本输出里这些错是配置问题（不是网络／库），换会话重试也一样
_CONFIG_ERR = re.compile(r"\bBookConfigError\b|\bRetiredParamError\b|/books/[^/'\s]+\.yaml'?: No such file")
#: 配置里写了已退役的参数键（cv `core/retired_params`）：重排到哪台机器都一样，记 blocked 等书线删键，不自动重排（#32022）
_RETIRED_ERR = re.compile(r"RetiredParamError:\s*(?P<where>.+?)：(?P<key>[A-Za-z0-9_]+\.[A-Za-z0-9_]+) 从 cv (?P<since>\S+) 起已退役，行为固定为 (?P<fixed>[^（\s]+)")
#: 拉完库还找不到册 yaml＝册名不对（改过名、交错书），不是网络（11-28 北行 #18319 bxgb→1、殿本 #18292 01≠vol01 各白领三次）
_NO_BOOK_YAML = re.compile(r"/books/([^/'\s]+)\.yaml'?: No such file")
_TOKEN_RE = re.compile(r"(TOKEN|SECRET|KEY|PASS|DSN)[A-Z_]*=\S+|postgres(ql)?://\S+|Bearer \S+", re.I)


_venv_cv_cache: dict[tuple, Path | None] = {}


def _venv_cv_root() -> Path | None:
    """管线 venv（跑 guji 命令、语料校验的那个 python）实际 import 的 cv 检出；问不出（没装 cv、不是 git 仓）返回 None。

    不能用 RUNNER_ROOT：runner 进程自己的 python 可能不是管线 venv（12-28 cc-C-17：runner 报的 cv 是 open-guji-cv 的 9b37d570，
    管线 venv 指的却是 /opt/guji-cv-seed）。cc-C-9 的管线 venv 装了 /home/user/open-guji-cv，只切种子仓，管线和语料校验读的
    仍是 dev（#32297、#32215）。"""
    key = (str(VENV),)
    if key not in _venv_cv_cache:
        root = None
        try:
            out = subprocess.run([str(VENV / "bin" / "python"), "-I", "-c",
                                  "import importlib.util as u;print(u.find_spec('open_guji_cv').origin)"],
                                 capture_output=True, text=True, timeout=60).stdout.strip()
            cand = Path(out).resolve().parents[1] if out else None
            if cand and (cand / ".git").exists():
                root = cand
        except (OSError, subprocess.SubprocessError, IndexError, AttributeError):
            pass
        _venv_cv_cache[key] = root
    return _venv_cv_cache[key]


def _seed() -> Path:
    """切 cv、核对、准备脚本用的 cv 检出：GUJI_JOBS_SEED 显式设了听它的，否则是管线 venv 实际 import 的那份，
    再问不出才退回 SEED（退回和显式设值与 venv 实际用的不同，都由 Job.verify_cv 报 warn／停）。"""
    if os.environ.get("GUJI_JOBS_SEED"):
        return SEED
    return _venv_cv_root() or SEED


def _ws_remote_head(ws_repo: str) -> str | None:
    """书仓 origin/main 的当前提交（ls-remote，不下载）。取不到返回 None：这种情况不复用旧准备，照常跑准备脚本去同步。"""
    try:
        r = subprocess.run(["git", "ls-remote", f"https://github.com/{ws_repo}", "refs/heads/main"],
                           capture_output=True, text=True, timeout=60,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.SubprocessError):
        return None
    out = r.stdout.split()
    return out[0] if r.returncode == 0 and out else None


def resolve_ws_repo(sp: dict) -> str | None:
    """这单的工作区仓：单子存的 ws_repo 优先；空的（提交时没映射上、或书 ID 后来才登记）就按册 ID 现查 WS_REPOS。
    都没有返回 None（老总仓 open-guji/guji-workspace 已于 2026-12-05 下线，没有兜底目录）。"""
    return sp.get("ws_repo") or SP.ws_repo_of(SP.book_id(sp) or "") or None


def _resolve_commit(repo, ref: str) -> str:
    """把 cv 钉（可能是 tag 对象号，如 v0.12.20 的 81352b14，而提交号是 55d2f19a）解成提交号再与 HEAD 比（EXE1 #31559）；解不出原样返回。"""
    try:
        r = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return ref
    out = r.stdout.strip()
    return out if r.returncode == 0 and out else ref


class StageError(Exception):
    """一段没过。`env` 为真表示多半是网络／库的毛病，换个会话重试；否则是配置或代码问题，等人看。"""

    def __init__(self, outcome: str, msg: str, code: int | None = None, env: bool = False):
        super().__init__(msg)
        self.outcome, self.code, self.env = outcome, code, env


#: cv pipeline 某步这批页全失败（或 --strict-pages 下有页失败）的退出码（cv #2322 `cli_v2.EXIT_STEP_FAILED`）
EXIT_STEP_FAILED = 4
#: cv 逐步失败行「✗ row_segment：188/188 页失败（p1、p2…）；首条错误：…」（汇总行「✗ 有步骤整步失败…」不算）
_STEP_ALL_FAILED = re.compile(r"^✗ (?!有步骤)\S+：\d+/\d+ 页失败")


def _why(lines: list[str], code: int | None = None) -> str:
    """失败输出里最能说明原因的一行。有 traceback 取它最后一行异常；没有 traceback 只认 ✗／SystemExit 行；
    都没有就直说「返回码 N，无 traceback」并带最后一行（#31211：输出里表头「RuntimeError: 字按通道」被当成了真错）。全文在日志里。"""
    keep = [ln.rstrip() for ln in lines if ln.strip()]
    tb = max((i for i, ln in enumerate(keep) if ln.startswith("Traceback (most recent call last)")), default=None)
    if tb is not None:
        rest = keep[tb + 1:]
        for i, ln in enumerate(rest):          # 最后一个 traceback 帧之后第一行顶格的才是异常本身（类型＋一句原因）；
            if not ln.startswith((" ", "\t")):  # 其后的「✗ 某步返回码 1」之类汇总行不是原因（#32025 通知里只剩它）
                tail = next((x.strip() for x in rest[i + 1:] if x.startswith("✗")), "")
                return redact(ln.strip()[:600] + (f"（{tail[:150]}）" if tail else ""))
    else:
        for ln in reversed(keep[-200:]):
            t = ln.strip()
            if re.match(r"^(✗|SystemExit)", t):
                return redact(t)[:1500]
    last = f"；末行：{redact(keep[-1].strip())[:300]}" if keep else "（没有输出）"
    return (f"返回码 {code}，无 traceback" if code is not None else "无 traceback") + last


# 连库、连桥断了（Neon 休眠、443 桥掉线）：DB 包装层重连 6 次仍不通时异常会冒到这里，算环境类，换个会话再试
_CONN_ERRORS = {"OperationalError", "InterfaceError", "ConnectionClosed", "ConnectionClosedError", "ConnectionClosedOK"}


def _is_conn_error(e: BaseException) -> bool:
    return any(c.__name__ in _CONN_ERRORS for c in type(e).__mro__)


# 瞬时错误：读超时（socket 超时，中心库回得慢，urllib／http.client 报 TimeoutError「The read operation timed out」），
# 以及中心库 5xx（500／502／503／504，服务端抖动，client.CentralError 带状态码）。4xx（403、404…）是配置或权限问题，不算瞬时。
_TRANSIENT_RE = re.compile(r"read operation timed out|timed out|TimeoutError|CentralError: 5\d\d\b", re.I)


def _is_transient_timeout(msg: str) -> bool:
    """名字沿用旧的（超时）；现在也认中心库 5xx。"""
    return bool(_TRANSIENT_RE.search(msg or ""))


class StrictPinStop(StageError):
    """收尾前补账严格停（退出码 4）：平移页没补上账而页上有带 u 不带框的钉。上游产物照常存包，单标失败，补锚后从 char_decide 重交。"""


class Cancelled(Exception):
    pass


def redact(s: str) -> str:
    """进日志、事件、任务库前打码：先走老规则（保持原输出形状），再走 secret_mask（按值的形状和变量名补漏：
    github_pat_／ghp_、JWT、URL 里的 user:令牌@、GUJI_API 这类名字不含 TOKEN 的；GUJI-846）。"""
    from ..secret_mask import mask
    return mask(_TOKEN_RE.sub(lambda m: m.group(0).split("=")[0] + "=***" if "=" in m.group(0) else "***", s))


def _token(name: str) -> str | None:
    v = os.environ.get(name)
    if v and v.startswith("$"):                 # 面板里写成 $GUJI_DATA_TOKEN_PROD 的字面量
        v = os.environ.get(v.strip("${}"))
    return v or None


# 问本单 cv 收尾步现在叫什么（11-28 GM2：原先查 `core.step.STEPS`，可那是空注册表、步模块没导入前恒为空，
# 护栏在执行方从没触发过）。cv ≥0.9.14 有 decide_names.ADMIT_STEP_ACTIVE；更老的 cv 没有，就是 seed_admit。
DECIDE_STEP = "char_decide"
DECIDE_NAME_PROBE = ("try:\n from open_guji_cv.core.decide_names import ADMIT_STEP_ACTIVE as a\n"
                     "except ImportError:\n a = 'seed_admit'\nprint(a)")


#: 本单 cv 的管线步骤顺序与这册有没有字格身份账（A/B、rerun 两臂在 char_decide 前补入账用；GM2 12-03）
UID_SPLIT_PROBE = (
    "import sys, json\n"
    "from guji_manager._cv import load_book\n"
    "from guji_manager.pipeline_ref import pipeline_for\n"
    "from guji_manager.uid import enabled\n"
    "from guji_manager.uid.ledger import ledger_path\n"
    "b, pid = sys.argv[1], sys.argv[2]\n"
    "pl = pipeline_for(load_book(b), pid)\n"
    "print(json.dumps({'enabled': bool(enabled(b)), 'ledger': str(ledger_path(b)), 'steps': list(pl.steps),"
    " 'stages': {k: list(v) for k, v in (getattr(pl, 'stages', None) or {}).items()}}))\n")


def _uid_stash_path(ledger: Path) -> Path:
    import hashlib
    return HOME / "uid-prejob" / (hashlib.sha1(str(ledger).encode()).hexdigest()[:16] + ".bin")


def uid_ledger_restore_stale(ledger: Path) -> bool:
    """上一单在临时改字格身份账期间被杀（没走到 finally 还原）：用暂存的原账放回。有暂存才动，返回有没有还原。
    暂存放在 ~/.guji-jobs/uid-prejob/（不在数据目录里，不会被当成本机改动）。2026-12-22 三国志册 16：账留着本单的临时改动。"""
    st = _uid_stash_path(ledger)
    none = st.with_suffix(".none")
    if st.is_file():
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_bytes(st.read_bytes())
        st.unlink()
        return True
    if none.is_file():
        ledger.unlink(missing_ok=True)
        none.unlink()
        return True
    return False


def uid_ledger_stash(ledger: Path) -> bytes | None:
    """临时改账之前把原账暂存（先还原上一单没还原的）；返回原账字节（没有账为 None）。"""
    uid_ledger_restore_stale(ledger)
    backup = ledger.read_bytes() if ledger.is_file() else None
    st = _uid_stash_path(ledger)
    st.parent.mkdir(parents=True, exist_ok=True)
    if backup is None:
        st.with_suffix(".none").write_bytes(b"")
    else:
        tmp = st.with_suffix(".tmp")
        tmp.write_bytes(backup)
        os.replace(tmp, st)
    return backup


def uid_ledger_put_back(ledger: Path, backup: bytes | None) -> None:
    if backup is None:
        ledger.unlink(missing_ok=True)
    else:
        ledger.write_bytes(backup)
    st = _uid_stash_path(ledger)
    st.unlink(missing_ok=True)
    st.with_suffix(".none").unlink(missing_ok=True)


def uid_split_plan(steps: list[str], stages: dict, frm: str | None, to: str | None,
                   decide: str = "char_decide") -> tuple[str | None, bool] | None:
    """这次跑的步骤段含不含收尾 `decide`：不含 → None；含 → (`decide` 前一步或 None, 要不要拆两段)。
    `frm`／`to` 可写步骤名或大步名（大步取首／末步）。认不出的名字 → None（照旧一次跑完）。"""
    if decide not in steps:
        return None

    def idx(name, last):
        if name in steps:
            return steps.index(name)
        grp = [x for x in (stages or {}).get(name) or [] if x in steps]
        return steps.index(grp[-1] if last else grp[0]) if grp else None
    i = idx(frm, False) if frm else 0
    j = idx(to, True) if to else len(steps) - 1
    if i is None or j is None:
        return None
    k = steps.index(decide)
    if not (i <= k <= j):
        return None
    return (steps[k - 1], True) if i < k else (None, False)


#: 本执行方认得的单型（新单型要同时在这里和 run() 里接上）
RUNNABLE_KINDS = ("rerun", "ab", "eval", "command", "roundcheck", "uidsync", "bench")


def _check_kind(kind) -> None:
    """不认的单型记 blocked、说清楚，不当失败重试：交单方的 manager 比本执行方新（11-28 #18365 kind=bench 落到旧执行方，
    掉进 command 分支遍历 run=None 报 TypeError）。执行方空闲时会自更新，之后 `guji job retry` 即可。"""
    if kind not in RUNNABLE_KINDS:
        from .. import __version__ as mv
        raise StageError("blocked", f"本执行方（manager {mv}）不认 kind={kind!r}：交单方的 manager 更新；"
                                    "等执行方自更新后 guji job retry")



def _ws_id_of(ws) -> str:
    """工作区号：中心库模式读 ``.central.json`` 的 ``ws``；git 模式书仓没有这个标记，读 ``workspace.yaml`` 的 ``id``
    （旧写法只认标记，git 书的人裁核对全部「问不到」而被放过，2027-01-01）。都读不到抛 OSError／ValueError／KeyError。"""
    ws = Path(ws)
    f = ws / ".central.json"
    if f.is_file():
        return str(json.loads(f.read_text(encoding="utf-8"))["ws"])
    from ..datastore.gitmode import is_git_mode
    if is_git_mode(ws):
        from ..datastore.pull import workspace_id
        return str(workspace_id(ws))
    raise FileNotFoundError(f)

class Job:
    """跑一条单。`db` 是主线程的库连接（`store.DB`，断线自动重连）；心跳另开一条连接在后台线程里。"""

    def __init__(self, job: dict, attempt: dict, db: S.DB, *, dry: bool = False):
        self.job, self.att, self.db, self.dry = job, attempt, db, dry
        self.spec = job["spec"]
        self.id, self.aid = job["id"], attempt["id"]
        self.dir = HOME / f"job{self.id}-a{attempt['n']}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log = (self.dir / "run.log").open("a", encoding="utf-8")
        self.stage = "claimed"
        self.progress: str | None = None
        self.proc: subprocess.Popen | None = None
        self.cancel = threading.Event()
        self.ws: str | None = None
        self.prep_override: dict = {}     # 准备脚本记进运行覆盖的改值（corpus／glyph_pin／cv_version；旧 tag 改本机册 yaml 时为空）
        self._stop = threading.Event()
        self.lease_lost = False           # 心跳发现租约已被收回（失联后单已退回排队），不是有人叫停
        self._resume_lock = threading.Lock()
        self.resumed = 0                  # 冻结醒来后重新领回、接着跑的次数

    def _try_resume(self, db) -> bool:
        """租约过期（整机冻结醒来）但单还在排队、没被别的执行方领走：本机按单号重新领回，换成新的领单号接着跑，
        不杀正在跑的子进程、不从准备段从头来（12-17 CV0，EXE2 报 cc-C 每轮冻结、单子反复从头跑到失联次数用完）。
        已被别处领走、已记失败或取消、领不回 → False（照旧停手）。（开关 GUJI_JOBS_NO_RESUME 12-28 已删，设了报错）。"""
        from ..retired_env import reject as _rej
        _rej("GUJI_JOBS_NO_RESUME", "不用设：租约过期后领回恒开")
        lock = getattr(self, "_resume_lock", None)
        if lock is None or getattr(self, "dry", False):
            return False
        with lock:
            try:
                if db(S.heartbeat, self.aid, stage=self.stage, progress=self.progress) != "lost":
                    return True             # 另一条线程刚续上
                got = db(S.claim, S.who(), session=cloud_session_id(), only=self.id)
            except Exception as e:  # noqa: BLE001 —— 领不回就照旧停手
                self._w(f"[续跑] 重新领回 #{self.id} 失败：{e}")
                return False
            if not (isinstance(got, (tuple, list)) and len(got) == 2):
                return False
            _job, att = got
            old = self.att.get("n")
            self.att, self.aid = att, att["id"]
            self.resumed += 1
            try:
                self.ev(f"整机冻结醒来：上次领单（第 {old} 次）租约已过期，单还在排队、没人领走，本机重新领回（第 {att['n']} 次）"
                        f"接着跑，不从头来", level="warn", data={"resumed_from": old, "attempt": att["n"]})
            except Exception:       # noqa: BLE001
                pass
            return True

    # ── 心跳 ──
    def _res_sample(self) -> None:
        """每拍心跳读一次资源，记峰值（可用内存最低、cgroup 内存最高、盘余最低）；低于阈值写 warn（每 10 分钟最多一条）。
        12-22 脉经 6 #30810 在派单机上整机重启、日志停在「进行中 27 分钟」查不出原因：原来每 3 拍才采一次，尖峰落在两次采样之间。"""
        try:
            d = _resources()
        except Exception:  # noqa: BLE001 —— 只是观测
            return
        pk = self.__dict__.setdefault("_res_peak", {})
        for k, f in (("mem_avail_mb", min), ("disk_free_gb", min), ("cg_mem_mb", max)):
            if k in d:
                pk[k] = f(pk[k], d[k]) if k in pk else d[k]
        low = []
        if "mem_avail_mb" in d and d["mem_avail_mb"] < RES_WARN_MEM_MB:
            low.append(f"可用内存 {d['mem_avail_mb']} MB（低于 {RES_WARN_MEM_MB}）")
        if "disk_free_gb" in d and d["disk_free_gb"] < RES_WARN_DISK_GB:
            low.append(f"盘余 {d['disk_free_gb']} GB（低于 {RES_WARN_DISK_GB:g}）")
        now = time.monotonic()
        if low and now - self.__dict__.get("_res_warn_at", -1e9) > 600:
            self._res_warn_at = now
            self.ev("资源告警：" + "；".join(low) + f"；本单至今峰值 {pk}", level="warn", data={**d, "peak": dict(pk)})

    def _res_log_start(self) -> None:
        """密采样（每 20 秒落盘，见 res_log）；开机后第一张单顺带把上一次开机的最后采样读出来记进事件。"""
        if self.dry:
            return
        try:
            from . import res_log as RL
            global _BOOT_TAIL_DONE
            if not _BOOT_TAIL_DONE:
                _BOOT_TAIL_DONE = True
                tail = RL.last_boot_tail(HOME / "res-log.jsonl")
                if tail:
                    self.ev("整机重启前的资源：" + RL.summarize(tail) + "；" + RL.wait_gap_text(HOME / "wait-log.jsonl", tail), level="warn",
                            data={"boot_tail": tail["tail"], "kernel": RL.kernel_hint()})
            smp = RL.Sampler(HOME / "res-log.jsonl", _resources, lambda: (self.id, self.stage))
            self._res_smp = smp.start()
        except Exception as e:  # noqa: BLE001 —— 只是观测
            self._w(f"[资源] 密采样没起来（忽略）：{e}")

    def _res_report(self) -> None:
        """记一条本机资源现状（盘剩余、可用内存、cgroup 内存用量／上限）进事件，失联后在任务库读得到最后一次值（12-16，Ops 要）。"""
        try:
            d = _resources()
            pk = self.__dict__.get("_res_peak") or {}
            if pk:
                d = {**d, "min_mem_avail_mb": pk.get("mem_avail_mb"), "min_disk_free_gb": pk.get("disk_free_gb"),
                     "peak_cg_mem_mb": pk.get("cg_mem_mb")}
                d = {k: v for k, v in d.items() if v is not None}
            self.ev("资源 " + "，".join(f"{k} {v}" for k, v in d.items()), data=d)
        except Exception as e:  # noqa: BLE001 —— 只是观测
            self._w(f"[资源] 读取失败（忽略）：{e}")

    def _beat(self) -> None:
        db = S.DB(self.db.factory)
        n = 0
        while not self._stop.wait(HEARTBEAT_S):
            n += 1
            try:
                # 先续租（查租约归属），再写看板：整机暂停醒来后租约已被收回、单在别处重跑时，要立刻停手，
                # 不能先被看板写中心库（可能卡几分钟）拖住，更不能再报「我在跑这单」
                why = db(S.heartbeat, self.aid, stage=self.stage, progress=self.progress,
                         seen={"name": S.who(), "state": "busy", "job_id": self.id})   # 续租＋报到（D1 上一次请求）
                if why != "lost":
                    BOARD.publish(db)
                    self._res_sample()
                    if n == 1 or n % RES_EVERY == 0:
                        self._res_report()
                    # 派单机没有空闲轮询（work() 里的机器表心跳不跑），在跑单时顺手刷新机器表的磁盘／版本（本身每 10 分钟才发一次）
                    _machine_beat(db, S.who(), say=lambda *_a, **_k: None)
                if REAP_EVERY > 0 and n % REAP_EVERY == 0 and why != "lost":
                    try:
                        for jid, st in db(S.reap):
                            self._w(f"[心跳] 顺手收回过期领单 #{jid} → {st}")
                    except Exception as e:      # noqa: BLE001 —— 收回失败不影响本单
                        self._w(f"[心跳] 收回过期领单失败：{e}")
                if why == "lost" and self._try_resume(db):
                    continue
                if why:
                    self.lease_lost = self.lease_lost or why == "lost"
                    self.cancel.set()
                    if self.proc and self.proc.poll() is None:
                        os.killpg(self.proc.pid, signal.SIGTERM)
            except Exception as e:      # noqa: BLE001 —— 断网时下一拍再续；租约 10 分钟，断几拍不丢单
                self._w(f"[心跳失败] {e}")
        try:
            db.close()
        except Exception:               # noqa: BLE001
            pass

    def _w(self, line: str) -> None:
        # 日志在 run() 收尾时关掉；心跳线程若还在最后一拍里写日志会撞 ValueError（I/O operation on closed file，cc-B-31 12-10），
        # 并且它是在 except 里写的、会连带让线程崩。关了就不写。
        try:
            if self.log.closed:
                return
            self.log.write(redact(line).rstrip("\n") + "\n")
            self.log.flush()
        except ValueError:
            return

    def ev(self, msg: str, *, level: str = "info", secs: float | None = None, data: dict | None = None) -> None:
        self._w(f"[{self.stage}] {msg}")
        self.db(S.event, self.id, self.aid, self.stage, redact(msg), level=level, secs=secs, data=data)

    # ── 跑一条命令 ──
    def env(self, *, write: bool = False) -> dict:
        e = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV")}
        e.update(PYTHONIOENCODING="utf-8", PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK="True")
        e["PATH"] = f"{VENV / 'bin'}:{e.get('PATH', '')}"
        if getattr(self, "_force_full_pull", False):
            e["GUJI_DB_FORCE_FULL"] = "1"       # 本机配置核对不过后的那一次重做准备：整拉，不走增量（增量看不见 ws 为空的变更行，--force 也一样）
        tok = _token("GUJI_DATA_TOKEN_PROD") if write else (_token("GUJI_DATA_TOKEN") or _token("GUJI_DATA_TOKEN_READ"))
        if tok:
            e["GUJI_DATA_TOKEN"] = tok
        if self.ws:
            e["GUJI_WORKSPACE"] = self.ws
        e["GUJI_JOBS_SEED"] = str(_seed())      # 准备脚本的 SEED 与跑管线用的是同一份 cv
        if self.prep_override:            # 准备时的改值：本会话所有 guji 命令都按它读册配置（不改册 yaml）
            e["GUJI_BOOK_OVERRIDE"] = json.dumps(self.prep_override, ensure_ascii=False)
        if self.spec.get("no_reuse"):
            e["GUJI_NO_REUSE"] = "1"
        # 同机各单共享一个持久缓存目录（CV0 12-08）：缺省 ~/.cache/guji-jobs-cache，免得每单冷启动重建派生特征／稀见字索引；
        # 放 ~/.cache 下，低盘时 `_clean_dotcache` 照样能清。环境或单上已设 GUJI_CACHE_DIR 的不覆盖。
        if not e.get("GUJI_CACHE_DIR") and not (self.spec.get("env") or {}).get("GUJI_CACHE_DIR"):
            e["GUJI_CACHE_DIR"] = str(jobs_cache_dir(self.spec))
        if getattr(self, "allow_no_events", False):   # 新册中心库无 events 目录：当空事件照跑（12-09，Book 要）
            e["GUJI_ALLOW_NO_EVENTS"] = "1"
        # 文意 L2 编码器加载不了时一律报错、不悄悄弃权（12-22 CV0：不依赖自检探针的结果——探针过了之后 torch 被升级、cv<0.12.12／0.12.13–14 没有开跑前检查，
        # 都会静默少一路文意，且弃权后否决放行通道失效、可能误放）。只在真走到 L2 小头判字时才会抛，没配 L2 的书不受影响；单上 env 写 0 可显式关
        e["GUJI_CV_L2_STRICT"] = "1"
        e.update(_ctx_env)                    # 文意 L2 编码器自检的结果（GUJI_CTX_ENCODER_DIR／GUJI_CV_L2_STRICT），单上 env 在下面可覆盖
        e["GUJI_JOB_ID"] = str(self.id)       # 跑批耗时记录（core/perf.py）带上单号，guji perf 能按单查
        e["_GUJI_DECISIONS_STRICT"] = "1"     # 内部传递（12-28 去掉 GUJI_ 前缀，外面设旧名报错）； db pull 拉决定失败按失败算（cli_db._decisions_pull），不许只警告（12-22 #30289）
        e.update(self.spec.get("env") or {})
        # GUJI_ALLOW_NO_EVENTS 只由执行方按「拉库后 events 目录真没有」自己放行（_allow_no_events_if_missing），
        # 单上／环境里写的一律不认（12-10，KX #23479：单上带了它，人裁读不到也照跑，体检不报）
        if not getattr(self, "allow_no_events", False):
            e.pop("GUJI_ALLOW_NO_EVENTS", None)
        # 推库操作人：单上带了 GUJI_ACTOR（如 A31）就照旧；没带就缺省填执行方名字（GUJI_JOBS_WHO）
        if not e.get("GUJI_ACTOR") and os.environ.get("GUJI_JOBS_WHO"):
            e["GUJI_ACTOR"] = os.environ["GUJI_JOBS_WHO"]
        return e

    def sh(self, argv: list[str], *, write: bool = False, ok=(0,), outcome: str = "failed", abort_on=None) -> str:
        """跑一条命令（不经 shell），输出进日志，最后一行当进展。返回全部输出。"""
        if self.cancel.is_set():
            raise Cancelled()
        self._w("$ " + " ".join(shlex.quote(a) for a in argv))
        if self.dry:
            return ""
        self.proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     env=self.env(write=write), cwd=str(self.dir), start_new_session=True,
                                     encoding="utf-8", errors="replace")
        buf: list[str] = []
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            buf.append(line)
            self._w(line)
            if line.strip():
                self.progress = redact(line.strip())[:300]
            if abort_on is not None and abort_on[0].search(line):
                # 页级失败整单不算成功、不存包：这一类失败（底包产物过期）是确定的，继续跑只是白占机器（12-22 #31150 一张 20 分钟）
                self._abort_proc()
                msg = redact(line.strip())[:300]
                self.ev(f"提前停止：{abort_on[1]}；触发行：{msg}", level="warn")
                raise StageError(outcome, f"{abort_on[1]}（本单已提前停止，不再跑后面的页）：{msg}", 1)
        code = self.proc.wait()
        self.proc = None
        self.last_code = code
        if self.cancel.is_set():
            raise Cancelled()
        out = "".join(buf)
        self._last_out = out
        if code not in ok:
            self._fail_tail(argv, code, buf)
            raise StageError(outcome, f"{argv[0].rsplit('/', 1)[-1]} {' '.join(argv[1:3])} 退出码 {code}：{_why(buf, code)}",
                             code)
        return out

    def _abort_proc(self) -> None:
        try:
            if self.proc and self.proc.poll() is None:
                os.killpg(self.proc.pid, signal.SIGTERM)
                try:
                    self.proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    os.killpg(self.proc.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass
        self.proc = None

    def _fail_tail(self, argv: list[str], code: int, buf: list[str]) -> None:
        """命令失败时把输出尾部（最后 20 行非空）和退出信号记进单子事件（12-22 #30599 OOM 只剩一行「返回码 1」，查不出）。
        负的退出码＝被信号杀（-9＝SIGKILL，OOM 常见）；128+N 也提示。完整日志仍只在执行方机器上。"""
        try:
            import signal as _sig
            sig = -code if code < 0 else (code - 128 if 128 < code < 160 else None)
            name = _sig.Signals(sig).name if sig else None
            tail = [ln.rstrip() for ln in buf if ln.strip()][-20:]
            head = f"{argv[0].rsplit('/', 1)[-1]} {' '.join(argv[1:3])} 退出码 {code}" + (f"（被信号 {name} 杀，常见是内存不够）" if name else "")
            res = _resources()
            self.ev(head + f"；资源 {res}；输出尾 20 行：\n" + redact("\n".join(tail))[-3500:], level="warn")
        except Exception:  # noqa: BLE001 —— 记不上不碍失败流程
            pass

    def _tail_event(self, title: str, text: str, n: int = 40) -> None:
        try:
            tail = [ln.rstrip() for ln in (text or "").splitlines() if ln.strip()][-n:]
            if tail:
                self.ev(f"{title}（共 {len(tail)} 行）：\n" + redact("\n".join(tail))[-4000:], level="warn")
        except Exception:  # noqa: BLE001
            pass

    def guji(self, *args: str, **kw) -> str:
        return self.sh([str(VENV / "bin" / "guji"), *args], **kw)

    def step(self, name: str, fn) -> None:
        self.stage = name
        t0 = time.time()
        self.ev("开始")
        try:
            why = self.db(S.heartbeat, self.aid, stage=name, progress=None)
        except Exception:               # noqa: BLE001
            why = ""
        if why == "lost" and self._try_resume(self.db):
            why = ""
        if why:
            # 租约已被收回（整机暂停后醒来，单已退回排队或在别的执行方上重跑）或有人叫停：这一步不再开跑，
            # 尤其不能再存包（会和重跑的那份各存一个包）
            self.lease_lost = self.lease_lost or why == "lost"
            self.cancel.set()
            raise Cancelled()
        fn()
        self.ev("完成", secs=round(time.time() - t0, 1))

    def _cancel_reason(self) -> str:
        """「有人要求停下」带上是谁：取任务库里最近一条 cancel 事件（「QTW 要求停下」），取不到就照旧（11-26 执行方问 #17802 谁停的）。"""
        try:
            d = self.db(S.detail, self.id) or {}
            ev = [e for e in d.get("events") or [] if e.get("stage") == "cancel"]
            if ev and ev[-1].get("msg"):
                return str(ev[-1]["msg"])[:200]
        except Exception:               # noqa: BLE001
            pass
        return "有人要求停下"

    # ── 各阶段 ──
    def central_rev(self) -> int | None:
        """中心库当前 rev（字形库重建、语料更新都会推进它）。取不到返回 None，此时不复用准备。"""
        try:
            from .._cv import WorkerSource
            return int(WorkerSource().status())
        except Exception:               # noqa: BLE001
            return None

    def _pin_gate(self, sp: dict) -> None:
        """准备段开头再核一遍交单预检里的语料钉与退役键（交单没走预检——`--no-precheck`、脚本直写任务库——的单也拦得住）。
        不符 → blocked，写明哪个钉对哪版底库、怎么改；读不到清单、连不上中心库、取不到目标 cv 只告警（开关 GUJI_PREP_PIN_GATE 12-28 已删，设了报错）。"""
        from ..retired_env import reject as _reject_env
        _reject_env("GUJI_PREP_PIN_GATE", "不用设：准备段钉检查恒开")
        if self.dry:
            return
        ws_dir = None
        ws_repo = resolve_ws_repo(sp) if sp.get("book") else None
        if ws_repo:                     # git 模式的书：钉子账、清单在书仓里（D1 已迁走），先取书仓再核；取不到不挡（闸按 ws_repo 浅取或降为警告）
            try:
                ws_dir, _how = BR.ensure(ws_repo)
            except Exception as e:  # noqa: BLE001
                self.ev(f"准备前取书仓失败（{type(e).__name__}: {str(e)[:120]}），语料钉只能凭 D1／浅取核", level="warn")
        try:
            from . import submit_gate as SG
            g = SG.check(sp, probe=False, only_pins=True, ws_dir=ws_dir)
        except Exception as e:  # noqa: BLE001 —— 核不成不挡跑，照旧往下
            self.ev(f"准备前核语料钉没做成：{type(e).__name__}: {str(e)[:200]}", level="warn")
            return
        for w in g.warnings:
            self.ev(f"准备前核语料钉：{w[:300]}", level="warn")
        if g.problems:
            raise StageError("blocked", "对版预检不过（交单时没核到），不跑准备和后面各步；书线改好配置后重交，不会自动重排："
                             + "；".join(g.problems)[:1500])

    @staticmethod
    def _prep_keys(sp: dict) -> "re.Pattern":
        """准备脚本会改的册 yaml 键：cv_version 永远跟单的 cv；corpus、glyph_pin 只有单上用 --corpus／--glyph-pin 覆盖时才改。
        比对时只去掉这些行，别的（含没被覆盖的 corpus、glyph_pin）一行不排除：册 6 那次出错的正是 corpus。"""
        ov = sp.get("book_overrides") or {}
        keys = ["cv_version"] + [k for k in ("corpus", "glyph_pin") if k in ov]
        return re.compile(r"^(" + "|".join(keys) + r"):.*$", re.M)

    def _local_cfg_diff(self, sp: dict) -> list[str]:
        """拉库后本机这册的配置文件与中心库登记的是否一致：册 yaml（去掉准备脚本自己改的 cv_version／corpus／glyph_pin 三行）、
        基础配置 config/book_defaults.yaml、册 yaml 指的页开关文件。返回不一致的路径。起因 #32054（脉经册 6，cc-B-48）：
        交单预检和准备前钉子闸读中心库（corpus 10＝b51），本机册 yaml 却还是旧的（corpus 9），到 glyph_match 才 CorpusDrift。
        读不到中心库／本机文件就返回空（核不成不挡跑，只记 warn）。"""
        if self.dry or not sp.get("book"):
            return []
        try:
            data = Path(self._cv_roots()[1]).parent
            vol = f"books/{sp['book']}.yaml"
            if not (data / vol).is_file():
                return []
            import yaml as _yaml
            doc = _yaml.safe_load((data / vol).read_text(encoding="utf-8")) or {}
            rels = [vol, "config/book_defaults.yaml"]
            ps = doc.get("page_switches")
            if isinstance(ps, str) and ps.strip():
                rels.append("corpus/" + ps.strip())
            from ..datastore import packs
            src = packs._client()
            reg = {r["src_path"]: r["sha256"] for r in src.rows("source_files", data.name, cols=("src_path", "sha256"),
                                                                 src_path=rels)}
            bad: list[str] = []
            for rel in rels:
                f = data / rel
                if rel not in reg or not f.is_file():
                    continue
                if rel == vol:
                    row = next(iter(src.rows("books", data.name, cols=("src_path", "raw"), src_path=[rel])), None)
                    pk = self._prep_keys(sp)
                    mine = hashlib.sha256(pk.sub("", f.read_text(encoding="utf-8")).encode()).hexdigest()
                    theirs = hashlib.sha256(pk.sub("", (row or {}).get("raw", "")).encode()).hexdigest()
                    if row is not None and mine != theirs:
                        bad.append(rel)
                elif hashlib.sha256(f.read_bytes()).hexdigest() != reg[rel]:
                    bad.append(rel)
            return bad
        except Exception as e:  # noqa: BLE001 —— 核不成不挡跑
            self.ev(f"拉库后核本机配置没做成：{type(e).__name__}: {str(e)[:200]}", level="warn")
            return []

    def _prep_sh(self, argv: list[str]) -> str:
        """跑准备脚本。db-pull 段遇中心库 D1 过载（503／overloaded／429）时本机退避重试，不立刻退回排队：
        退回排队等于换一台机器整个准备重来、还给库再加一轮压力（12-22 #30342 一晚三次）。db pull 按本机副本增量拉，
        重跑接着已落下的继续，不是整库重来。每次重试写 warn 事件（好统计过载次数）。"""
        for i in range(PREP_OVERLOAD_RETRIES + 1):
            try:
                return self.sh(argv, outcome="failed")
            except StageError as e:
                try:
                    log = (self.dir / "run.log").read_text(encoding="utf-8", errors="replace")
                except OSError:
                    log = ""
                heads = re.findall(r"^== (\S+)", log, re.M)
                if i >= PREP_OVERLOAD_RETRIES or (heads[-1:] != ["db-pull"]) or not _D1_OVERLOAD.search(f"{e}\n{log[-1500:]}"):
                    raise
                wait = PREP_OVERLOAD_WAIT_S * (i + 1) * random.uniform(0.7, 1.4)       # 抖动：别让一批机器同一秒重试
                self.ev(f"准备 db-pull 遇中心库过载，{wait:.0f} 秒后重试（第 {i + 1}/{PREP_OVERLOAD_RETRIES} 次）", level="warn")
                time.sleep(wait)
        raise AssertionError("unreachable")          # pragma: no cover

    def prep(self) -> None:
        sp = self.spec
        if sp.get("book"):
            self._pin_gate(sp)          # 语料钉对不上目标 cv、或配置写了退役键：必败，不跑准备脚本和前面几步，记 blocked
        # 复用签名带上中心库 rev：同一 cv 换了新字形库（指纹变）后，旧工作区不能再拿来出包（QTW r6 册07 事件）
        rev = self.central_rev() if sp.get("book") else None
        # 书仓 origin/main 的提交也进签名：书级代码（code/）在仓里更新后（如 SJ k8），旧检出不能再凭「同一配置」跳过准备
        ws_repo = resolve_ws_repo(sp) if sp.get("book") else None
        ws_head = _ws_remote_head(ws_repo) if ws_repo else None
        sig = json.dumps({**{k: sp.get(k) for k in ("book", "cv", "book_overrides", "pin_args", "ws_glob", "ws_repo")},
                          "central_rev": rev, "ws_head": ws_head}, sort_keys=True)
        mark = HOME / "prepped.json"
        try:
            last = json.loads(mark.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            last = {}
        if sp.get("book") and rev is not None and ws_head is not None and last.get("sig") == sig and last.get("ws") \
                and Path(last["ws"]).is_dir() and _has_source_images(last["ws"], sp["book"]) and self._cv_head_ok():
            self.ws = last["ws"]
            self.prep_override = last.get("override") or {}
            self.prep_human_n = last.get("human_n")
            self.ev(f"本会话已按同一配置备过（{sp['book']} cv {sp['cv'][:7]}），跳过准备")
            return
        if not sp.get("book"):          # eval／command 不带册：只切 cv
            self.checkout()
            return
        argv = ["bash", str(_prep_script()), sp["book"], "--cv", sp["cv"],
                "--ws-glob", sp["ws_glob"]]
        ws_repo = resolve_ws_repo(sp)
        if ws_repo:
            self.ensure_book_repo(ws_repo)
            argv += ["--ws-repo", ws_repo]
        ov = sp.get("book_overrides") or {}
        if "corpus" in ov:
            argv += ["--corpus", str(ov["corpus"])]
        if "glyph_pin" in ov:
            argv += ["--glyph-pin", str(ov["glyph_pin"])]
        if sp.get("pin_args"):
            argv += ["--pin-args", sp["pin_args"]]
        if last:                        # 本会话备过别的：先把本机册配置、钉子账还原
            argv.append("--reset")
        if not self.dry:                # 先记「改过了」：准备半路失败，下一张单也要先还原
            mark.write_text(json.dumps({"sig": None, "ws": None}), encoding="utf-8")
        try:
            out = self._prep_sh(argv)
        except StageError as e:
            # 准备脚本每段先打「== 段名」：拉库、取图这类是环境问题（换会话重试），钉子账、建库、语料校验是配置问题（不重试）
            log = (self.dir / "run.log").read_text(encoding="utf-8", errors="replace")
            heads = re.findall(r"^== (\S+)", log, re.M)
            part = heads[-1] if heads else "?"
            # 网络／库段里报的配置错（册 yaml 写了这版 cv 不认的东西）换会话重试也必败，不算环境类（11-25 全唐文 052／054）
            env = part in _PREP_ENV_PARTS and not _CONFIG_ERR.search(str(e))
            hint = ""
            m = _NO_BOOK_YAML.search(str(e))
            if m:
                hint = (f"；中心库这部书没有册 {m.group(1)}：多半是册名写错或已改名（看 books/*.yaml 的 aliases），"
                        f"改 --book 重交（新版 guji job submit 交单时会核册名）")
            # 只有「== 段名」一行时看不出原因（12-08/12-10 cv 段退出码 128）：把日志里最后 8 行非空输出（含 git 的 stderr）一并记进错误
            tail = " ⏎ ".join(redact(ln.strip())[:200] for ln in [x for x in log.splitlines() if x.strip()][-8:])
            raise StageError("failed", f"准备「{part}」段失败：{e}{hint}；日志末尾：{tail}", e.code, env=env) from None
        m = re.search(r"^WS=(\S+)", out, re.M)
        self.ws = m.group(1) if m else self.ws
        m = re.search(r"^OVERRIDE=(.*)$", out, re.M)
        if m and m.group(1).strip():
            try:
                self.prep_override = json.loads(m.group(1))
            except ValueError:
                raise StageError("failed", f"准备脚本报的运行覆盖不是 JSON：{m.group(1)[:200]}") from None
        if not self.dry and not self.ws:
            raise StageError("failed", "准备脚本没报出工作区（WS=）")
        bad = self._local_cfg_diff(sp)
        if bad and "--reset" not in argv:
            # 增量拉库漏了这些文件（中心库有新版、本机还是旧的）：带 --reset 整个还原重来一遍，仍不一致才停
            self.ev(f"拉库后本机 {'、'.join(bad)} 与中心库不一致，带 --reset 并整拉重做准备", level="warn")
            self._force_full_pull = True
            try:
                out = self._prep_sh(argv + ["--reset"])
            finally:
                self._force_full_pull = False
            m = re.search(r"^WS=(\S+)", out, re.M)
            self.ws = m.group(1) if m else self.ws
            m = re.search(r"^OVERRIDE=(.*)$", out, re.M)
            if m and m.group(1).strip():
                self.prep_override = json.loads(m.group(1))
            bad = self._local_cfg_diff(sp)
        if bad:
            raise StageError("failed", f"拉库（含 --reset、整拉）后本机 {'、'.join(bad)} 仍与中心库登记不一致，不跑；"
                                       f"多半是中心库里行与登记对不上，报 GM2", 1, env=True)
        human = re.search(r"人裁 \S+：.*", out)
        if human:
            self.ev(human.group(0)[:500])
        self.prep_human_n = prep_human_count(out)
        self.prep_cv_old = "本单钉的 cv 太旧，读不到单字人裁" in out      # cli_db._decisions_pull 在旧 cv 上跳过拉决定时的话
        parts = prep_parts(out)
        if parts:            # 准备分段耗时进任务库（`guji perf top --remote` 拆 prep 用；prep 占执行机时约三成，11-25）
            self.ev("准备分段：" + "，".join(f"{k} {v}s" for k, v in parts.items()), data={"prep_parts": parts})
        pi = prep_pull_info(out)
        if pi:
            self.ev("拉库：" + ("增量" if pi.get("scan") == "incremental" else f"整拉（{pi.get('pull_why') or '?'}）")
                    + (f"，取了 {pi['fetched']} 个文件" if "fetched" in pi else "")
                    + (f"，改动 {pi['changed_files']} 个" if "changed_files" in pi else ""), data={"prep_pull": pi})
        mark.write_text(json.dumps({"sig": sig, "ws": self.ws, "override": self.prep_override, "human_n": self.prep_human_n,
                                    "at": time.time()},
                                   ensure_ascii=False), encoding="utf-8")

    def pin_book_code(self) -> None:
        """spec `book_code`：把书仓 code/ 换成钉的提交、核与 k<N> 清单一致（`book_code_pin.swap`）；收尾 `unpin_book_code` 还原。"""
        bc = self.spec["book_code"]
        if self.dry:
            self.ev(f"（演练）书级代码 code/ 换成书仓提交 {bc['rev'][:10]}（k{bc['k']}）")
            return
        from . import book_code_pin as BCP
        self.code_pinned = True                  # 先记：换到一半失败也要还原
        try:
            msg = BCP.swap(Path(self.ws or "."), bc["rev"], bc["k"])
        except (BCP.PinError, OSError, subprocess.SubprocessError) as e:
            raise StageError("failed", f"钉书级代码失败：{redact(str(e))[-500:]}") from None
        self.db(S.add_result, self.id, self.aid, "check", "book_code", data={"k": bc["k"], "rev": bc["rev"]})
        self.ev(msg, data={"book_code": bc})

    def unpin_book_code(self) -> None:
        if not getattr(self, "code_pinned", False):
            return
        from . import book_code_pin as BCP
        try:
            BCP.restore(Path(self.ws or "."))
            self.code_pinned = False
            self._w("[runner] 书级代码 code/ 已还原回书仓 HEAD")
        except Exception as e:  # noqa: BLE001 —— 还原失败只记；下一张单的准备段会 reset 书仓
            self._w(f"[runner] ⚠ 书级代码 code/ 还原失败（下一张单准备时会 reset）：{e}")

    def ensure_book_repo(self, ws_repo: str) -> None:
        """准备脚本之前先把书仓取好（与 bench 取资源共用 `book_repo`）：缺仓浅克隆 main，已有按显式引用取远端 main
        并 ls-remote 核对（11-29 漢書 #18431 缺仓、史記 #18425 停旧）。读不了的私有仓明确报「缺凭据」，不另找办法取。
        2026-12-05 起老总仓下线，不再有退回旧总仓的路径。"""
        if self.dry:
            return
        try:
            d, how = BR.ensure(ws_repo)
        except BR.RepoError as e:
            hint = ("；这台执行机没有读这个书仓的凭据，要用户决定是否给执行机加读权限（或换有权限的执行机），"
                    "执行方不要手动绕过" if e.kind == "auth" else "；换会话重试")
            raise StageError("failed", f"准备「取书仓」失败：{e}{hint}", env=e.kind != "auth") from None
        self.ev(f"书仓 {ws_repo} {'已浅克隆' if how == 'cloned' else '已取到远端 main'}（{d}）")

    def checkout(self) -> None:
        cv = self.spec["cv"]
        try:
            self.sh(["git", "-C", str(_seed()), "fetch", "-q", "--tags", "origin", cv], outcome="failed")
        except StageError as e:
            e.env = True
            raise
        if self.dry:
            self.sh(["git", "-C", str(_seed()), "checkout", "-q", cv], outcome="failed")
            return
        # 未跟踪文件挡路（如 R2 取回的 models/ 被要切的版本跟踪）：只备份、移走报出的那几个再切，备份路径进日志
        if self.cancel.is_set():
            raise Cancelled()
        self._w(f"$ safe_checkout {_seed()} {cv}")
        try:
            SC.clean_tracked(_seed(), say=lambda m: self.ev(m[:500], level="warn"))   # 上次切到一半留下的改动（12-17）
            SC.checkout(_seed(), cv, say=lambda m: self.ev(m[:500]))
        except SC.CheckoutError as e:
            raise StageError("failed", f"git checkout {cv} 失败：{redact(str(e))[-500:]}") from None

    def _cv_head_ok(self) -> bool:
        """跳过准备的前提之一：cv 种子仓现在就是单上钉的提交。备过之后种子仓可能被动过（执行方自更新把它 merge --ff-only
        到了 origin/dev；机器重启回到镜像版——#32027／#32028），签名相同也不能跳：不一致就走完整准备（含切 cv）。
        verify_cv 照旧把关。读不出 HEAD 当作不一致。"""
        if self.dry or not self.spec.get("cv"):
            return True
        head = subprocess.run(["git", "-C", str(_seed()), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        want = _resolve_commit(_seed(), str(self.spec["cv"]))
        if head and head == want:
            return True
        self.ev(f"cv 种子仓现在在 {(head or '?')[:12]}，单要 {want[:12]}（备过之后被动过，多半是自更新快进或机器重启）：不跳过准备，走完整准备",
                level="warn")
        return False

    def verify_cv(self) -> None:
        if self.dry:
            return
        head = subprocess.run(["git", "-C", str(_seed()), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        want = _resolve_commit(_seed(), str(self.spec["cv"]))
        used = _venv_cv_root()
        if used is None:
            self.ev(f"管线 venv 实际用的 cv 目录问不出，按 {_seed()} 核对（不保证是管线真用的那份）", level="warn")
        elif used.resolve() != _seed().resolve():
            ghead = subprocess.run(["git", "-C", str(used), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
            raise StageError("failed", f"管线 venv 实际用的 cv 目录 {used}（{ghead[:12]}）不是切版本的 {_seed()}（{head[:12]}）："
                                       f"单要 {want[:12]}。装机装错目录，按重建处理；GUJI_JOBS_SEED 别另设",
                             env=True)
        if head != want:
            raise StageError("failed", f"cv 没切对：要 {want[:12]}，装的是 {head[:12]}")
        ver = subprocess.run([str(VENV / "bin" / "python"), "-c",
                              "from open_guji_cv.core.cv_version import describe;print(describe()[0] or '')"],
                             capture_output=True, text=True, env=self.env(), cwd=str(self.dir)).stdout.strip()
        self.cv_ver = ver
        self.ev(f"cv {head[:12]}（{ver or '版本未知'}）", data={"commit": head, "version": ver})

    def base(self) -> None:
        label = self.spec["base"]
        args = ["products", "pack", "fetch", self.spec["book"], "--force", "-w", self.ws or ""]
        if label != "main":
            args += ["--label", label]
        out = self.guji(*args, outcome="failed")
        m = re.search(r"已取：(\S+)", out)
        self.ev(f"铺底包 {m.group(1) if m else label}")
        prod, fb = self._cv_roots()
        n = _clear_local_derived(prod, fb, self.spec["book"])
        if n:
            self.ev(f"清本机派生物 {n} 处（人裁绑定缓存、切分旧备份），按刚铺的底重算")

    def base_check(self) -> None:
        """铺好底包、开算之前：用本单的 cv 判底包上游产物过期没有（`cv base_check.stale_upstream`，CV2 12-23）。
        过期 → 失败，原因写页号和该从哪步重交，不自动改步骤（#31045／#31049／#31150／#31080 StaleRenderError）；
        cv 没有这个函数、预检自己出错（含超时）→ 只告警，照常跑。耗时随这一步的「完成 secs」记进事件。"""
        if self.dry:
            return
        sp = self.spec
        prod, _fb = self._cv_roots()
        argv = [str(VENV / "bin" / "python"), "-m", "guji_manager.jobs.base_probe", sp["book"], "--base", prod,
                "--from", sp["steps"]["from"], "--pages", str(sp.get("pages") or "")]
        if sp.get("pipeline"):
            argv += ["--pipeline", sp["pipeline"]]
        t0 = time.time()
        try:
            env = self.env()
            # 单子上的 book_overrides（glyph_pin 等）要和准备时的改值一起给预检：正式跑 --override 会并上它们（_run_pipeline），
            # 预检只带准备时的改值，少了 glyph_pin 就不用钉版字形库快照，borrow_fingerprint 现算得不同，凡改了这类键又铺底包的单子都被误拦（#33254）
            _ov = {**(getattr(self, "prep_override", None) or {}), **(sp.get("book_overrides") or {})}
            if _ov:
                env["GUJI_BOOK_OVERRIDE"] = json.dumps(_ov, ensure_ascii=False)
            r = subprocess.run(argv, capture_output=True, text=True, env=env, cwd=str(self.dir), timeout=BASE_CHECK_TIMEOUT_S)
        except (OSError, subprocess.TimeoutExpired) as e:
            self.ev(f"底包预检没跑成（{type(e).__name__}），照常跑", level="warn")
            return
        secs = round(time.time() - t0, 1)
        try:
            d = json.loads((r.stdout.strip().splitlines() or ["{}"])[-1])
        except ValueError:
            d = {}
        if r.returncode == 0:
            self.ev(f"底包预检：全部新鲜（{secs} 秒）", secs=secs)
            return
        if r.returncode == 3 or "skipped" in d:
            self.ev(f"底包预检跳过：{d.get('skipped') or '本 cv 没有该函数'}", level="info")
            return
        if r.returncode != 1 or not d.get("stale_pages") and not d.get("size_mismatch") and not d.get("steps"):
            err = d.get("error") or redact(r.stderr.strip()[-300:])
            self.ev(f"底包预检出错（{secs} 秒），照常跑：{err}", level="warn")
            return
        first = d.get("first_stale_step") or "（未定）"
        pages = d.get("stale_pages") or sorted(int(k) for k in (d.get("size_mismatch") or {}))
        msg = (f"底包过期：铺底包的上游产物与本单 cv 不符，有问题的页 {len(pages)} 页（{pages[:20]}{'…' if len(pages) > 20 else ''}），"
               f"最早出问题的步 {first}，请从 {first} 起重交（本单不自动改步骤）；预检用了 {secs} 秒")
        self.ev(msg, level="warn", data={"base_check": {k: d.get(k) for k in ("first_stale_step", "stale_pages", "steps", "size_mismatch")}, "secs": secs})
        # 12-23：这是单子的问题（起步步骤选得太晚），不是这台机器的毛病：记成「拦下」而不是「失败」，
        # 派单器看近 30 分钟 failed 的短 attempt 给机器冷却，#31227 把 cc-B-27 冷却了，同册下一张只好去别台整拉。
        raise StageError("blocked", msg, 1)

    def _cv_roots(self) -> tuple[str, str]:
        """按本单环境问 cv 这台机器的产物根、人裁根（11-27：迁到中心库的工作区有 ``.central.json``，
        人裁绑定缓存在 ``~/.guji-data/<分支>/<工作区>/feedback/``、实验分支的产物也不在工作区下，
        不能按 ``<工作区>/feedback``、``<工作区>/products`` 猜）。问不到就退回工作区下。"""
        ws = Path(self.ws or ".")
        dflt = (str(ws / "products"), str(ws / "feedback"))
        if self.dry:
            return dflt
        code = ("from open_guji_cv.core.workspace import products_root,feedback_root;"
                "print(products_root());print(feedback_root())")
        try:
            r = subprocess.run([str(VENV / "bin" / "python"), "-c", code], capture_output=True, text=True,
                               env=self.env(), cwd=str(self.dir), timeout=120)
            lines = [x.strip() for x in r.stdout.splitlines() if x.strip()]
            if r.returncode == 0 and len(lines) >= 2:
                return lines[-2], lines[-1]
        except Exception:  # noqa: BLE001
            pass
        self.ev("问不到 cv 的产物根／人裁根，按工作区下清", level="warn")
        return dflt

    def uid_sync(self, strict: bool = False) -> None:
        """刚铺的底是 main 包：这册字格身份账要是没入过这份切分，就入账并推中心库（标 main 钩子会漏，11-25）。
        rerun／ab 里失败只记一笔、不挡，**只入本机账、不推中心库**；uidsync 单（``strict``）失败即单失败，入账后推库。"""
        label = self.spec["base"] if self.spec["base"] != "main" else None
        args = (["uid", "sync", self.spec["book"], "-w", self.ws or "", "--local"] + (["--label", label] if label else [])
                + (["--reconfirm"] if strict else [])       # uidsync 单：包已对过也记一笔，自检才不重复交单
                # 试验单（rerun／ab）只在本机对账、不拉不推中心库：中心账只由标 main、uidsync 单、人工 advance 写
                # （12-22 康熙 03：A20 的对照单 base=main，用旧 main 包把 KX 补好的 8 页盖回去）
                + ([] if strict else ["--no-push"]))
        try:
            out = self.guji(*args, write=True)
        except StageError as e:
            if strict:
                raise
            self.ev(f"字格身份账补入账失败（不挡本单）：{e}", level="warn")
            return
        line = (out.strip().splitlines() or [""])[-1]
        self.ev(f"字格身份账：{line[:300]}")

    def checks(self) -> None:
        want = (self.spec.get("checks") or {}).get("human_chars")
        if want is None:
            return
        if not self.spec.get("base"):
            # 从头跑（没有铺底包）：开跑前还没有 Step3 切分产物，人裁绑定必然是 0，比了只会误拦（QTW r8，11-03）。
            # 绑定能不能对上要等 Step3 之后才看得出，这里只记一条结果、不拦。
            self.db(S.add_result, self.id, self.aid, "check", "human_chars",
                    data={"want": want, "got": None, "skipped": "no_base"})
            self.ev(f"人裁绑定检查跳过：从头跑、没有铺底包（单上写应为 {want}）")
            return
        code = ("import sys;from open_guji_cv.feedback.lookup import human_chars;"
                "print(len(human_chars(sys.argv[1])))")
        out = self.sh([str(VENV / "bin" / "python"), "-c", code, self.spec["book"]], outcome="blocked")
        got = int(out.strip().splitlines()[-1]) if out.strip() else -1
        self.db(S.add_result, self.id, self.aid, "check", "human_chars", data={"want": want, "got": got})
        if not self.dry and got != want:
            raise StageError("blocked", f"人裁绑定后 {got} 格，单上写应为 {want}：不跑，先查人裁事件／字块图")
        self.ev(f"人裁 {got} 格，对上")

    def glyph_recheck(self) -> None:
        """改钉字形库后只点名受影响的格（`guji recheck --glyph-diff <旧号>`，见 cv doc/参考/受控重跑.md 第五节）；
        接着的 pipeline 不加 --force，只重算点名的格和它们的下游。"""
        sp = self.spec
        out = self.guji("recheck", sp["book"], "--glyph-diff", str(sp["glyph_diff"]), "-w", self.ws or "")
        tail = "\n".join(out.strip().splitlines()[-8:])
        self.db(S.add_result, self.id, self.aid, "output", "recheck", data={"tail": redact(tail)[-2000:]})
        self.ev(f"按 g{sp['glyph_diff']}→g{sp['book_overrides'].get('glyph_pin')} 点名受影响的格")

    def _migrate_decide_name(self) -> None:
        """cv 改名版（收尾 Step 叫 char_decide，cv #2033）配上还是 `seed_admit/` 的老册：先原地改名换指纹，再跑 pipeline。

        不迁就跑，cv 会把收尾判缺失、整册重算（出过 v0.1 的册等于违规重跑，CV4 11-28）。只在本机产物
        有 `seed_admit/`、没有 `char_decide/`、且本单 cv 的 STEPS 里有 char_decide 时迁；迁移只改名、结果不变。"""
        if self.dry:
            return
        prod, _fb = self._cv_roots()
        base = Path(prod) / self.spec["book"]
        if not (base / "seed_admit").is_dir() or (base / "char_decide").is_dir():
            return
        r = subprocess.run([str(VENV / "bin" / "python"), "-c", DECIDE_NAME_PROBE], capture_output=True, text=True,
                           env=self.env(), cwd=str(self.dir), timeout=120)
        if r.returncode != 0:
            self.ev("问不到本单 cv 收尾步现名，没迁 seed_admit/：" + redact(r.stderr.strip()[-300:]), level="warn")
            return
        if r.stdout.strip().splitlines()[-1:] != ["char_decide"]:
            return                       # 旧 cv：收尾仍叫 seed_admit，不用迁
        # 走 `python -m open_guji_cv`，不走 bin/guji-cv：执行方 venv 的 guji-cv 脚本是装种子 cv 时生成的，切 cv 不重装，
        # 旧脚本指向 `open_guji_cv.__main__:main`，新 cv 没有这个名（#18361 ImportError，11-28）
        # -w 必给（cv 带册命令不读 GUJI_WORKSPACE 兜底，#18364）；--pipeline 跟本单同一条，指纹按它换算
        if not self.ws:
            raise StageError("failed", "收尾改名要 -w <工作区>，本单准备段没报出工作区：不迁、不跑（免得 cv 报缺 -w 退出 2）")
        out = self.sh([str(VENV / "bin" / "python"), "-m", "open_guji_cv", "decide", "migrate-name", self.spec["book"],
                       "-w", self.ws, "--pipeline", self.spec.get("pipeline") or "keben_body_v2"], write=True)
        self.ev("收尾目录 seed_admit/→char_decide/ 原地改名（cv 改名版配老册，免整册重算）："
                + redact(out.strip().splitlines()[-1] if out.strip() else "")[:300])

    def _params_not_in_book(self) -> None:
        """单子 params 覆盖了书层没写的键：记一笔、打警告，不拦（CV0 12-01，见 `params_note`）。读不到书层只记一笔。"""
        from . import params_note as PN
        sp = self.spec
        if self.dry or not self.ws:
            return
        r = subprocess.run([str(VENV / "bin" / "python"), "-c", PN.LAYERS_PROBE, sp["book"]], capture_output=True,
                           text=True, env=self.env(), cwd=str(self.dir), timeout=120)
        ls = PN.parse_probe(r.stdout) if r.returncode == 0 else None
        if ls is None:
            self.ev("读不到书层配置，没核单子 params 是否已入书层：" + redact((r.stderr or r.stdout).strip()[-300:]),
                    level="warn")
            return
        miss = PN.not_in_book(sp.get("params"), ls)
        self.params_miss = miss
        if miss:
            self.db(S.add_result, self.id, self.aid, "check", "params_not_in_book",
                    data={"book": sp["book"], "keys": miss})
            self.ev(PN.message(sp["book"], miss), level="warn")

    def _central_events_rows(self) -> int | None:
        """中心库里本工作区 events 表有没有行（只取 1 行；按本单环境的分支）：1／0，问不到 None。
        db pull 会把有行的工作区落成 ``feedback/events/``；本机目录缺而库里有＝没拉全（12-17 EXE2）。"""
        try:
            ws_id = _ws_id_of(self.ws or ".")
        except (OSError, ValueError, KeyError, TypeError):
            return None
        try:
            from .._cv import WorkerSource
            e = self.env()
            src = WorkerSource(token=e.get("GUJI_DATA_TOKEN"), branch=e.get("GUJI_DATA_BRANCH") or None)
            r = src._call("GET", "/v1/tables/events", query=src._q(ws=str(ws_id), limit=1, cols="src_path"))
            return len((r or {}).get("rows") or [])
        except Exception:  # noqa: BLE001 —— 问不到按 None（调用方退回重排）
            return None

    def _allow_no_events_if_missing(self) -> None:
        """本机没有 feedback/events 目录时，先问中心库这个工作区到底有没有事件，再决定（12-17 CV0，EXE2 报后汉书／三国志）：
        - 库里有事件而本机没落下 → 先 ``guji db pull`` 补拉一次；还没有就记环境类失败、退回重排，**不空跑**；
        - 库里确实没有（新书／新册；或 12-12 起人裁全在 decisions/、events 表本来就空）→ 照跑，`GUJI_ALLOW_NO_EVENTS=1`
          只在这时由执行方自己放（单上／环境里带的一律不认，12-10 KX #23479；env() 会剔掉）；
        - 问不到中心库 → 环境类失败退回重排（宁可换个会话再试，也不赌「没有」）。
        原有的「准备段报人裁 N 条却连 decisions/ 也没有」照旧退回重排（#27278，12-16）。"""
        if self.dry:
            return
        sp_env = (self.spec.get("env") or {})
        if "GUJI_ALLOW_NO_EVENTS" in sp_env:
            self.ev("单上的 GUJI_ALLOW_NO_EVENTS 不再认（执行机按拉库后 events 目录有无自己判）", level="warn")
        _prod, fb = self._cv_roots()
        ev_dir = Path(fb) / "events"
        n_ev, n_dec = _count_files(ev_dir), _count_files(Path(fb) / "decisions")
        self.ev(f"人裁目录 db-pull 后：{ev_dir} {'有 ' + str(n_ev) + ' 个文件' if ev_dir.is_dir() else '不存在'}，"
                f"decisions/ {n_dec} 个文件；准备段报人裁 {getattr(self, 'prep_human_n', None)} 条",
                data={"events_dir": ev_dir.is_dir(), "events_files": n_ev, "decisions_files": n_dec,
                      "prep_human": getattr(self, "prep_human_n", None)})
        if ev_dir.is_dir():
            return
        n = getattr(self, "prep_human_n", None)
        if n and not n_dec:
            # 准备段说读到了人裁，目录却没落下来＝db-pull 半截（#27278，12-16）：当空事件照跑会让框位移、结果与对照单不一致。
            # 记成环境类失败，换个会话重排（env=True）
            raise StageError("failed", f"准备段报人裁 {n} 条，但 {ev_dir} 不存在（decisions/ 也没有）：多半 db-pull 没落完整，"
                                       f"不当空事件照跑，退回重排", env=True)
        rows = self._central_events_rows()
        if rows:
            if not self.ws:
                raise StageError("failed", f"中心库这个工作区有事件，本机却没有 {ev_dir}，又没有工作区可补拉：退回重排", env=True)
            self.ev(f"中心库这个工作区有事件，本机却没有 {ev_dir}：先补拉一次（guji db pull）", level="warn")
            try:
                self.guji("db", "pull", "-w", self.ws, outcome="failed")
            except StageError as e:
                raise StageError("failed", f"中心库有事件而本机没有 events 目录，补拉失败：{e}；不空跑，退回重排",
                                 env=True) from None
            if ev_dir.is_dir():
                self.ev(f"补拉后 {ev_dir} 有 {_count_files(ev_dir)} 个文件，照常跑")
                return
            raise StageError("failed", f"中心库这个工作区有事件，补拉后本机仍没有 {ev_dir}：不空跑，退回重排", env=True)
        if rows is None:
            raise StageError("failed", f"本机没有 {ev_dir}，又问不到中心库这个工作区有没有事件：不赌「没有」，退回重排",
                             env=True)
        self.allow_no_events = True
        if n_dec:
            self.ev(f"中心库这个工作区没有事件表行（本机无 events/ 属正常）；人裁在 decisions/（{n_dec} 个文件）照常读")
        else:
            self.ev(f"中心库这个工作区没有任何事件、本机也没有 decisions/：按新书／新册无人裁照跑", level="warn")

    def _report_decide_noop(self, out: str) -> None:
        """定字收尾几步全是「新鲜，跳过」、而该册在现行 main 包之后有新裁定 → warn 并记结果 decide_noop：这一单没有吃进新裁定
        （新裁定不进指纹，没带 force 的重放会空跑，包与上一版一字不差，12-22 康熙 03 #29125）。只报告，不挡单。"""
        if self.dry:
            return
        try:
            hit = _stale_rulings(out)
            unj = _stale_unjudged(out)
            failed = _stale_read_failed(out)
            if hit:                               # cv 自己认出的：页清单直接取它
                pages = {k: sorted(v) for k, v in hit.items()}
                self.db(S.add_result, self.id, self.aid, "check", "decide_noop",
                        data={"stale_rulings": sum(len(v) for v in pages.values()), "stale_ruling_pages": pages,
                              "stale_rulings_unjudged": unj, "force": bool(self.spec.get("force")), "source": "cv"})
                self.ev("没有吃进新裁定（cv 报）：" + "；".join(f"{k} 页 {compress_pages(v)}" for k, v in pages.items())
                        + " 判新鲜跳过，而本机有晚于这些页产物的定字裁定；重放要带 force（交单别用 --no-force）"
                        + (f"；另有 {unj} 条判不了，需人看" if unj else ""), level="warn")
                return
            if unj:                               # 只有判不了的：不算空跑，也不能不报
                self.db(S.add_result, self.id, self.aid, "check", "decide_noop",
                        data={"stale_rulings": 0, "stale_rulings_unjudged": unj, "force": bool(self.spec.get("force")), "source": "cv"})
                self.ev(f"有 {unj} 条晚于产物的定字裁定判不了是否吃进（格号对不上产物，重切或按 u 绑），需人看；不算空跑", level="warn")
                return
            if failed:
                self.ev("cv 读裁定失败、本册跳过警告不可用，退回按「定字收尾全跳过＋中心库有新裁定」判", level="warn")
            steps = _decide_all_skipped(out)           # 旧 cv 没有这条警告：按「定字收尾全跳过＋中心库该册有新裁定」兜底
            if not steps:
                return
            from . import submit_light as SL
            n = SL._new_decisions_since_main(self.spec)
            if not n:
                return
            self.db(S.add_result, self.id, self.aid, "check", "decide_noop", data={"steps": steps, "force": bool(self.spec.get("force"))})
            self.ev("没有吃进新裁定：" + "、".join(steps) + " 全部「新鲜，跳过」，而该册在现行 main 包之后有新裁定；"
                    "包与上一版一字不差，不能只当成功看。重放要带 force（交单别用 --no-force）", level="warn")
        except Exception as e:  # noqa: BLE001 —— 只是读回
            self.ev(f"新裁定空跑检查失败（忽略）：{e}", level="warn")

    def _report_human_bind(self) -> None:
        """跑完读回：人裁事件读到几条、char_decide 里绑上几格、没绑上的按状态数（12-10，KX #23479：479 条全 unanchored、
        0 格放行，单子却 succeeded、没人看得出）。读到人裁而一格都没绑上 → warn 并记结果 human_bind.warn。只报告，不挡单。"""
        if self.dry:
            return
        from . import human_bind as HB
        try:
            prod, fb = self._cv_roots()
            _pg = str(self.spec.get("pages") or "all")
            from ..ops.pack_pages import parse_allow as _pa
            ran = None if _pg == "all" else (_pa(_pg) or None)      # 只跑部分页的单：只数本单页上的人裁
            st = HB.stats(Path(prod) / self.spec["book"], Path(fb) / "events", self.spec["book"], pages=ran)
        except Exception as e:  # noqa: BLE001 —— 只是读回
            self.ev(f"人裁绑定读回失败（忽略）：{e}", level="warn")
            return
        try:
            r = subprocess.run([str(VENV / "bin" / "python"), "-c", HB.REVGATE_PROBE], capture_output=True, text=True,
                               env=self.env(), cwd=str(self.dir), timeout=120)
            mode = HB.mode_from_probe(r.stdout) if r.returncode == 0 else None
            gd = HB.revgate_dropped(mode, _decide_dir(prod, self.spec["book"]), Path(fb) / "events", self.spec["book"])
            if mode == "stamped":
                self.db(S.add_result, self.id, self.aid, "check", "rev_gate_dropped", data={"unknown": True})
                self.ev("页表闸丢人裁条数：未知。目标 cv 有补锚但没有丢弃清单（_revgate_dropped.json），按原件数会把已补锚的也算丢；"
                        "要看丢票请用带清单的 cv", level="warn")
        except Exception as e:  # noqa: BLE001 —— 只是读回
            gd = None
            self.ev(f"页表修订闸丢人裁读回失败（忽略）：{e}", level="warn")
        if gd:
            self.db(S.add_result, self.id, self.aid, "check", "rev_gate_dropped", data=gd)
            self.ev(HB.gate_message(gd), level="warn")
        if st is None:
            return
        self.db(S.add_result, self.id, self.aid, "check", "human_bind", data=st)
        msg, warn = HB.message(st)
        self.ev(msg, level="warn" if warn else "info")

    def _cap_cache_dir(self) -> None:
        """缺省持久缓存目录超 GUJI_JOBS_CACHE_CAP_GB（缺省 8）就整个清掉再冷启动（12-16，SGW 006/007/012 反复失联查因：
        缓存只增不清 3.5→18 GB，疑盘满/内存被回收）。单上或环境自设的 GUJI_CACHE_DIR 不动；设 0 关。"""
        if (self.spec.get("env") or {}).get("GUJI_CACHE_DIR") or os.environ.get("GUJI_CACHE_DIR"):
            return
        try:
            n_old = drop_legacy_cache_vols(_DOTCACHE / "guji-jobs-cache")
            if n_old:
                self.ev(f"清掉旧布局的按册号缓存目录 {n_old} 个（0.8.127 起缓存按书 ID 分，旧目录不再读）")
        except OSError as e:
            self.ev(f"清旧缓存目录出错（忽略）：{e}", level="warn")
        try:
            cap = float(os.environ.get("GUJI_JOBS_CACHE_CAP_GB") or 8)
            p = _DOTCACHE / "guji-jobs-cache"
            if cap <= 0 or not p.is_dir() or p.is_symlink():
                return
            gb = _du(p) / 2**30
            if gb > cap:
                self.ev(f"缓存目录 {p} 已 {gb:.1f} GB，超上限 {cap:g} GB，清空后冷启动", level="warn")
                shutil.rmtree(p, ignore_errors=True)
        except Exception as e:  # noqa: BLE001 —— 清缓存失败不碍跑
            self.ev(f"缓存上限检查出错（忽略）：{e}", level="warn")

    def _clean_after_job(self, outcome: str) -> None:
        """单子结束就清大头（用户 12-22：跑完一张单应把大部分内容删掉，机器有问题靠重建不靠手修）。结果已落库，下面都是可重建的：
        本单冷启动缓存目录、该册 cache／products／data_full、bench 的中间目录、图缓存修剪到留量。每一项出错只记不拦。
        不动：工作区仓、册 yaml、feedback、output、``~/.guji-data`` 里的中心库副本（热启动用；盘紧时领单前另清）。
        原先只在「成功且存包」时清册产物、冷缓存要等下一轮领单才清、失败单什么都不清。GUJI_JOBS_KEEP_ARTIFACTS=1 不清（调试）。"""
        if os.environ.get("GUJI_JOBS_KEEP_ARTIFACTS") == "1":
            return
        sp = self.spec
        steps = []
        def cold():
            from . import cold_dirs
            d = (sp.get("env") or {}).get("GUJI_CACHE_DIR") or os.environ.get("GUJI_CACHE_DIR")
            return cold_dirs.drop_own(d, self.id, _say_clean)
        steps.append(cold)
        steps.append(lambda: __import__("guji_manager.jobs.cold_dirs", fromlist=["x"]).sweep_all(_say_clean, _cold_lookup[0]))
        wants_pack = bool((sp.get("output") or {}).get("pack"))
        pushed = bool(getattr(self, "pushed", False))
        hold = bool(self.ws and sp.get("book") and wants_pack and not pushed and outcome != "cancelled")
        if self.ws and sp.get("book") and hold:
            _kept_add(self.ws, sp["book"])          # 要存包却没存成：产物留给重试，满 KEPT_HOURS 小时没人用再清（_clean_kept_artifacts）
            _say_clean(f"单 #{self.id} 结束（{outcome}）但包没存成，保留 {sp['book']} 的产物 {KEPT_HOURS:g} 小时给重试")
        elif self.ws and sp.get("book"):
            _kept_drop(self.ws, sp["book"])
            def book():
                freed = _clean_book_artifacts(self.ws, sp["book"])
                if freed:
                    _say_clean(f"单 #{self.id} 结束（{outcome}），清本机工作区里 {sp['book']} 的 cache／products／data_full（不含执行机共享的 guji-jobs-cache），释放 {freed / 2**20:.0f} MB")
                return freed
            steps.append(book)
        if sp.get("kind") == "bench" and (sp.get("bench") or {}).get("book"):
            def bench():
                b = sp["bench"]
                root = _bench_cache_root() / "work" / str(b.get("id")) / str(b["book"])
                if root.is_dir() and not root.is_symlink():
                    sz = _du(root)
                    shutil.rmtree(root, ignore_errors=True)
                    _say_clean(f"单 #{self.id} 结束，清 bench 中间目录 {root}（{sz / 2**20:.0f} MB）")
                    return sz
                return 0
            steps.append(bench)
        steps.append(_clean_blob_cache)
        if outcome == "failed":
            _bench_cache_mark_failed()
        def _say_ev(msg: str) -> None:
            _say_clean(msg)
            try:
                self.ev(msg)             # 同时记进单子日志
            except Exception:  # noqa: BLE001
                pass
        steps.append(lambda: _clean_bench_cache_low(_say_ev, self.id))
        if self.ws and sp.get("book"):
            steps.append(lambda: _prune_data_home(_say_ev, keep_recent=DATA_HOME_KEEP, protect=Path(self.ws)))
        steps.append(_prune_cold_keep)
        for fn in steps:
            try:
                fn()
            except Exception as e:  # noqa: BLE001 —— 清理出错不碍单子结局
                _say_clean(f"单 #{self.id} 结束清理出错（忽略）：{e}")

    def _log_cache_dir(self) -> None:
        """开跑记一行持久缓存目录现状（有无、几项、多大），读回「GUJI_CACHE_DIR 是否持久」不必上机器 ls（T2，12-09）。"""
        d = (self.spec.get("env") or {}).get("GUJI_CACHE_DIR") or os.environ.get("GUJI_CACHE_DIR") or str(jobs_cache_dir(self.spec))
        try:
            from . import cold_dirs
            cold_dirs.mark(d, self.id, getattr(self, "n", None))      # guji-cold-* 目录写单号标记，之后才清得了
        except Exception as e:  # noqa: BLE001
            self.ev(f"写冷启动目录标记出错（忽略）：{e}", level="warn")
        try:
            p = Path(d)
            if not p.is_dir():
                self.ev(f"缓存目录 {d} 不存在（本单是冷启动，首建）")
                return
            n = sum(1 for _ in p.iterdir())
            mb = _du(p) / 1048576
            self.ev(f"缓存目录 {d} 已有 {n} 项、{mb:.0f} MB（热启动）")
        except Exception as e:  # noqa: BLE001 —— 只是读回，出错不碍跑
            self.ev(f"缓存目录 {d} 读不了（忽略）：{e}", level="warn")

    def _central_human_decisions(self, book: str) -> int | None:
        """中心库决定表里这一册 level=human 的行数（只问有没有：取 1 行，有就报 1）；问不到回 None。"""
        try:
            ws_id = _ws_id_of(self.ws or ".")
            from ..decisions_client import DecisionsClient
            e = self.env()
            rows, _nxt, _more = DecisionsClient(branch=e.get("GUJI_DATA_BRANCH") or "main",
                                                token=e.get("GUJI_DATA_TOKEN")).rows_page(str(ws_id), level="human",
                                                                                           book=book, limit=1)
            return len(rows)
        except Exception:  # noqa: BLE001
            return None

    def _gate_old_cv_decisions(self) -> None:
        """准备段读到 0 条人裁、决定表里却有人裁就不许跑（12-22，QTW 全唐文 040/037/051 钉 cv v0.10.57：#30306 准备段
        「人裁 0 条」，decisions/040.jsonl 有 168 条 human confirm——12-12 起单字人裁搬进 text_decision，cv ≤0.10.67 只读
        events/，人判的格回成机器字，单子还 succeeded）。

        按实际读到的条数判，不看 cv 版本（CV0 12-22：中间版本没核全）：准备段报 0，且本机 ``decisions/<册>.jsonl`` 有
        level=human 的 confirm 行；本机没有这个文件（拉决定失败或执行机 manager 太旧没拉，#30179/#30222 decisions/ 0 个文件）
        就问中心库有没有。拦住记成配置类失败。豁免：单上 ``env.GUJI_ALLOW_OLD_CV_DECISIONS=1``（确认这些人裁与本单无关）。"""
        if self.dry:
            return
        sp = self.spec
        book = sp.get("book")
        if not book or str(((sp.get("env") or {}).get("GUJI_ALLOW_OLD_CV_DECISIONS")) or "") == "1":
            return
        if getattr(self, "prep_human_n", None) != 0 and not getattr(self, "prep_cv_old", False):
            return                                         # None＝没读到数；非 0＝cv 读得到人裁；旧 cv 跳过了拉决定则一律往下核
        _prod, fb = self._cv_roots()
        f = Path(fb) / "decisions" / f"{book}.jsonl"
        n = 0
        where = str(f)
        if f.is_file():
            with f.open(encoding="utf-8") as fh:
                for ln in fh:
                    if '"human"' in ln and '"confirm"' in ln:
                        try:
                            r = json.loads(ln)
                        except ValueError:
                            continue
                        if r.get("level") == "human" and r.get("kind") == "confirm":
                            n += 1
        else:
            c = self._central_human_decisions(str(book))
            if c is None:
                if getattr(self, "prep_cv_old", False):
                    # 旧 cv 跳过了拉决定，「没人裁」只能由中心库答；问不到不能当 0 条照跑，按环境类失败重排
                    raise StageError("failed", f"本单钉的 cv 太旧读不到决定表，又问不到中心库 {book} 有没有人裁（网络或 D1 报错）：不照跑，退回重排", env=True)
                self.ev(f"本机没有 {f}，也问不到中心库决定表有没有人裁（准备段报 0 条）：不拦，请人核", level="warn")
                return
            n, where = c, "中心库决定表"
            if n and getattr(self, "prep_cv_old", False):
                # 不是拉库失败：钉的 cv 本来就读不到决定表。必败的配置错误，不要当环境类重排（12-22 #30517 白排两次）
                raise StageError("failed", f"册 {book} 中心库决定表里有人裁，而本单钉的 cv（{str(sp.get('cv'))[:12]}）太旧、读不到人裁"
                                           f"（需要 cv ≥0.10.68）：请升 cv 钉后重新交单；确认这些人裁与本单无关再在单上加 env.GUJI_ALLOW_OLD_CV_DECISIONS=1")
            if n:
                # 本机没有这册的决定文件而库里有人裁＝这次 db pull 没把决定拉下来（`cli_db._decisions_pull` 失败只警告：
                # 12-22 03:3x 中心库 CPU 超限，#30289 康熙 04：同册 01:51 那次拉到 6 个文件、人裁 953）。不是旧 cv 的毛病：
                # 记成环境类失败换个会话重排（重排会重做准备段），不要当配置错误等人看
                raise StageError("failed", f"准备段读到人裁 0 条，本机没有 {f}，而中心库决定表里有人裁：多半这次 db pull 没把决定拉下来"
                                           f"（拉决定失败只警告），退回重排；若重排后文件在、仍读 0 条才按旧 cv 拦", env=True)
        if n:
            raise StageError("failed", f"准备段读到人裁 0 条，但 {book} 的{where if where.startswith('中心库') else '决定表（' + where + '）'}里有人裁"
                                       f"（{n}{'+' if where.startswith('中心库') else ''} 条）：这版 cv（{str(sp.get('cv'))[:12]}）"
                                       f"多半不认决定表（cv ≤0.10.67 只读 events/），会把人判过的格当没人裁。换认决定表的 cv 重跑"
                                       f"（等 CV0 定哪个版本）；确认与本单无关再在单上加 env.GUJI_ALLOW_OLD_CV_DECISIONS=1")

    def _central_human_all(self, book: str) -> int | None:
        """中心库决定表这一册 level=human 的全部行数（翻页数；人裁一册通常几百到几千行）；问不到回 None。"""
        try:
            ws_id = _ws_id_of(self.ws or ".")
            from ..decisions_client import DecisionsClient
            e = self.env()
            dc = DecisionsClient(branch=e.get("GUJI_DATA_BRANCH") or "main", token=e.get("GUJI_DATA_TOKEN"))
            n, seq = 0, 0
            while True:
                rows, seq, more = dc.rows_page(str(ws_id), since_seq=seq, level="human", book=book)
                n += len(rows)
                if not more:
                    return n
        except Exception:  # noqa: BLE001
            return None

    def _verify_decisions_complete(self) -> None:
        """本机 decisions/<册>.jsonl 的人裁行数要不少于中心库该册的（12-22 #30289：只漏一部分、读到的不是 0 时，
        「读 0 条」闸放得过去）。少了：先整刷一次（decision pull --full）再数，仍少或没拉成就记环境类失败退回重排——
        准备段已按旧的数跑过，整刷后也得重排才能重做准备段，所以整刷只为让下一次不再缺。"""
        if self.dry or not self.ws:
            return
        book = self.spec.get("book")
        if not book:
            return
        central = self._central_human_all(str(book))
        if central is None:
            self.ev("问不到中心库决定表，没法核对本机决定条数（不拦）", level="warn")
            return
        _prod, fb = self._cv_roots()
        f = Path(fb) / "decisions" / f"{book}.jsonl"

        def local_n() -> int:
            n = 0
            if f.is_file():
                with f.open(encoding="utf-8") as fh:
                    for ln in fh:
                        if '"human"' in ln:
                            try:
                                n += json.loads(ln).get("level") == "human"
                            except ValueError:
                                continue
            return n
        n = local_n()
        if n >= central:
            return
        self.ev(f"本机决定文件里人裁 {n} 条，中心库 {central} 条：少了，整刷一次再看", level="warn")
        try:
            ws_id = _ws_id_of(self.ws)
            self.guji("decision", "pull", str(ws_id), "--full", outcome="failed")
        except (StageError, OSError, ValueError, KeyError) as e:
            self.ev(f"整刷决定失败：{e}", level="warn")
        else:
            # 12-22 #30776（康熙 03）：中心库把 36 条人裁就地改了册名（003→03），rowid 不变，增量游标取不到，
            # 每次退回重排都换一台旧游标的机器、又缺同样 36 条，反复失败。整刷成功后再数一遍：齐了（本机≥中心库）就往下跑——
            # 这一步在 cv 起跑前，cv 读 decisions/ 是在后面各步，准备段只做环境准备，用不到决定行数；仍少才退回重排。
            n2 = local_n()
            if n2 >= central:
                self.ev(f"整刷后本机人裁 {n2} 条、中心库 {central} 条：齐了，继续（整刷前 {n} 条）", level="warn")
                return
            n = n2
        raise StageError("failed", f"本机决定文件人裁 {n} 条、中心库 {central} 条（{book}）：db pull 没把决定拉全，"
                                   f"已整刷一次，退回重排（重排会重做准备段）", env=True)

    def gate_glyph_store(self) -> None:
        """准备段之后：册钉了字形库（glyph_pin: N，单子 book_overrides 或册配置）却没有建出 ``output/glyph-g<N>.db``，就马上失败并写清缺什么、
        怎么补（SGW 12-20：工作区字形库缺了到跑起来才报）。新书没钉字形库的不拦；读不到钉子、读不到工作区只告警。"""
        if self.dry:
            return
        sp = self.spec
        book = sp.get("book")
        if not book or not self.ws:
            return
        try:
            n = (sp.get("book_overrides") or {}).get("glyph_pin")
            if n is None:
                from .precheck import pins_of
                with _scoped_env(GUJI_WORKSPACE=self.ws):
                    n = pins_of(str(book)).get("glyph_pin", (None, ""))[0]
            if n is None:
                return
            n = int(str(n).lstrip("gG"))
            db = Path(self.ws) / "output" / f"glyph-g{n}.db"
            if db.is_file() and db.stat().st_size > 0:
                return
        except Exception as e:  # noqa: BLE001 —— 检查自己出错只告警
            self.ev(f"字形库检查没做（不拦）：{type(e).__name__}: {e}", level="warn")
            return
        raise StageError("failed", f"册 {book} 钉了字形库 g{n}，但工作区没有 {db}（或是 0 字节）：准备段「建字形库」没成。"
                                   f"补法：在这台机器 guji db pull -w {self.ws} --force 重拉中心库后重建，或查 run.log 里 == 建字形库 那段的报错；"
                                   f"新书还没有字形库就把册 yaml 的 glyph_pin 去掉", env=True)

    def gate_no_geom(self) -> None:
        """准备段之后、铺底包之前：按单子的页范围核「缺 geom 的整列钉」，有就马上失败，不白跑前面各步（12-22 #30712：脉经 p47 两条钉
        没 geom，旧版 manager 交单没预检）。判据同交单预检 ``submit_light.nogeom_check``；带 manual_nogeom: allow／waivers.no_geom 的放行；
        检查自己出错（读不到钉文件、问不到中心库）只告警不拦。"""
        if self.dry:
            return
        sp = self.spec
        try:
            from . import submit_light as SL
            if not SL.replay_hits_row_segment(sp) or SL.allows_nogeom(sp) or (sp.get("waivers") or {}).get("no_geom"):
                return
            rows = None
            _prod, fb = self._cv_roots()
            f = Path(fb) / SL.MANUAL_CELLS_PATH.split("feedback/", 1)[-1]
            if f.is_file():
                rows = []
                for ln in f.read_text(encoding="utf-8").splitlines():
                    if ln.strip():
                        try:
                            rows.append(json.loads(ln))
                        except ValueError:
                            continue
            else:
                rows = SL._central_manual_cells(sp)
            if rows is None:
                self.ev("无 geom 钉检查没做：本机没有 manual-cells 文件、也问不到中心库", level="warn")
                return
            msg = SL.nogeom_check(sp, getattr(self, "cv_ver", None) or str(sp.get("cv_ref") or ""), rows, None)
        except Exception as e:  # noqa: BLE001 —— 检查自己出错只告警
            self.ev(f"无 geom 钉检查出错（不拦）：{type(e).__name__}: {e}", level="warn")
            return
        if msg:
            raise StageError("failed", msg + "。（本单交单时没拦住：交单方 manager 旧于 0.8.87 或没写 submitted_with，请升级 manager 再交；"
                                              "补 geom 或带 manual_nogeom: allow 重交）")

    def run_pipeline(self) -> None:
        sp = self.spec
        self._allow_no_events_if_missing()
        self._gate_old_cv_decisions()
        self._verify_decisions_complete()
        self._log_cache_dir()          # 缓存超上限的清理在 pull_judge 开头（judge 阶段之前），这里不再清：否则会把刚取回的判官包和 .pull 记录一起清掉
        self._migrate_decide_name()
        frm, to = sp["steps"]["from"], sp["steps"]["to"]
        plan = self._uid_split(frm, to)
        if plan is None:
            out = self._pipeline_once(frm, to)
        else:
            # 两臂副本在收尾前先入字格身份账（CV0／CV4 12-03）：执行机不自动 advance（hooks._uid_advance 见 GUJI_JOB_ID 就跳过），
            # 切分变了的页 cells_sha 不在账上，带 u 的无框人裁在 char_decide 里悄悄丢、看着像「少放行」。
            # 只写本机账、跑完原样放回：本单不推中心库，下一张单 db pull 也不见本地改动。
            prev, split, ledger = plan
            backup = uid_ledger_stash(ledger)
            try:
                out = self._pipeline_once(frm, prev) if split else ""
                if not split or not re.search(r"⚠ (\d+) 页失败", out):
                    self._uid_advance_local()
                    out += "\n" + self._pipeline_once(DECIDE_STEP if split else frm, to)
            finally:
                if not self.dry:
                    uid_ledger_put_back(ledger, backup)
        self._check_pipeline_out(out)
        self._check_unbound_human(out)
        self._clear_strict_stop_if_done(to)
        self._report_human_bind()
        self._report_decide_noop(out)

    def _check_unbound_human(self, out: str) -> None:
        """cv 报「人裁过半没绑上现格」（本机缺这册切分产物）：整册单的结果不可用，不报成功（#31329 12-23：警告只在日志里，单子 succeeded）。
        只跑部分页的单，别的页没有产物、人裁本来就绑不上（#31329 是 62,157 两页），只记一笔提示，不拦。"""
        from . import human_bind as HB
        w = HB.unbound_warning(out)
        if not w or self.dry:
            return
        book, n, bad = w
        if str(self.spec.get("pages") or "all") != "all":
            self.ev(f"cv 报 {n} 条人裁里 {bad} 条没绑上现格：本单只跑 {self.spec.get('pages')} 页，其余页没有产物，属正常，不影响本单页", level="info")
            return
        from ..retired_env import reject as _rej
        _rej("GUJI_JOBS_ALLOW_UNBOUND_HUMAN", "不用设：人裁没绑上现格超过一半就拦；确是本机缺产物请补齐后重跑")
        self.db(S.add_result, self.id, self.aid, "check", "human_unbound", data={"book": book, "events": n, "unbound": bad})
        raise StageError("blocked", f"结果不可用：整册单里 {n} 条人裁有 {bad} 条没绑上现格（超过一半），多半是本机缺这册的切分产物"
                                    f"（row_segment／cells）；先补齐产物再重跑，不要用这单的结果放行或打分", 2)

    def _clear_strict_stop_if_done(self, to) -> None:
        """底包铺回来的 _strict_stop.json：本次一直跑到收尾（to 为空）、_check_pipeline_out 通过、补账没严格停（严格停会抛 StrictPinStop、到不了这里）才删；
        没跑到收尾（to 给了）、跑失败、又严格停都不删（CV0 12-23：不删则补锚重交的新包永远标不了 main）。"""
        if to or self.dry:
            return
        try:
            from ..ops import pack_pages as _PG
            if _PG.clear_strict_stop(self._cv_roots()[0], self.spec["book"]):
                self.ev("底包带的严格停标记已清（本次跑完收尾、补账没再严格停）")
        except Exception as e:  # noqa: BLE001
            self.ev(f"清严格停标记出错（新包仍会被拦标 main）：{type(e).__name__}: {e}", level="error")

    def _uid_split(self, frm, to):
        """→ None（照旧一次跑完）或 (收尾前一步, 要不要拆两段, 账文件)。册没启用 u、这段不含收尾、问不到 cv 都是 None。"""
        if self.dry:
            return None
        sp = self.spec
        try:
            r = subprocess.run([str(VENV / "bin" / "python"), "-c", UID_SPLIT_PROBE, sp["book"], sp["pipeline"]],
                               capture_output=True, text=True, env=self.env(), cwd=str(self.dir), timeout=300)
        except (OSError, subprocess.TimeoutExpired) as e:
            self.ev(f"问不到本单管线步骤／字格身份账（{type(e).__name__}），收尾前不补入账", level="warn")
            return None
        if r.returncode != 0:
            self.ev("问不到本单管线步骤／字格身份账，收尾前不补入账：" + redact(r.stderr.strip()[-300:]), level="warn")
            return None
        try:
            d = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return None
        if not d.get("enabled"):
            return None
        p = uid_split_plan(d.get("steps") or [], d.get("stages") or {}, frm, to, DECIDE_STEP)
        if p is None:
            return None
        return p[0], p[1], Path(d["ledger"])

    def _uid_advance_local(self) -> None:
        sp = self.spec
        # 疑似换图平移的页只跳过那几页，不让一页拖得整册不入账（CV0 12-23：汉书12 p36 一页可疑，p20 带 u 裁定绑丢）
        args = ["uid", "advance", sp["book"], "-w", self.ws or "", "--skip-shift-suspect", "--strict-shift-pins"]
        sr = (sp.get("shift_revs") or {}).get(str(sp["book"]))
        if sr:                                  # 单子写了「册：旧rev:新rev」：平移从两版页表算，一趟跑完（0.8.111）
            args += ["--shift-revs", sr]
        if sp.get("pages") and sp["pages"] != "all":
            args += ["--pages", sp["pages"]]
        try:
            out = self.guji(*args)
        except StageError as e:
            if e.code == 4 and "严格模式停" in str(e):
                self.db(S.add_result, self.id, self.aid, "check", "uid_advance", data={"ok": False, "strict_stop": True, "error": redact(str(e))[-1000:]})
                try:                       # 机器可读标记：存包记进 page_check.strict_stop，promote／标 main 同一个 pack_pages.blocks 拒绝
                    from ..ops import pack_pages as _PG
                    _m = re.search(r"平移页 \[([\d, ]*)\]，带 u 不带框的钉 \[([^\]]*)\]", str(e))
                    _pgs = [int(x) for x in re.findall(r"\d+", _m.group(1))] if _m else []
                    _pins = re.findall(r"'([^']+)'", _m.group(2)) if _m else []
                    _PG.write_strict_stop(self._cv_roots()[0], sp["book"], _pgs, _pins, redact(str(e))[-300:])
                except Exception as e2:  # noqa: BLE001
                    self.ev(f"严格停标记没写成（存包后 promote 就拦不住）：{type(e2).__name__}: {e2}", level="error")
                self.ev(f"收尾前补入字格身份账严格停：{redact(str(e))[-500:]}。上游产物先存包（缺 char_decide 起各步，不可标 main／换包），"
                        "补锚（guji uid anchor-fill）或给平移表入账后，以该包为 base 从 char_decide 重交", level="error")
                raise StrictPinStop("failed", f"严格模式：平移页上有带 u 不带框的钉，没入账（不继续 char_decide）：{redact(str(e))[-600:]}", 4)
            if e.code == 3 and ("跳过平移页" in str(e) or "还原被挡页" in str(e)):      # 其余页已入账，只有点名的页没入：不算失败（CV0 12-23／12-28）
                def _pages_of(mark):
                    m = re.search(mark + r" \[([\d, ]*)\]", str(e))
                    return [int(x) for x in re.findall(r"\d+", m.group(1))] if m else []
                pages, blocked = _pages_of("跳过平移页"), _pages_of("还原被挡页")
                self.db(S.add_result, self.id, self.aid, "check", "uid_advance",
                        data={"ok": "partial", "shift_skipped": pages, **({"restore_blocked": blocked} if blocked else {})})
                why = ([f"跳过平移页 {pages}（换了页图，要 --shift／--shift-revs 单入这些页）"] if pages else []) + (
                    [f"退回旧切分、还原被挡页 {blocked}（书线定怎么处理）"] if blocked else [])
                self.ev(f"收尾前补入字格身份账：已入账，{'；'.join(why)}。这一步只写本机、跑完还原，没进正式账", level="warn")
                return
            self.db(S.add_result, self.id, self.aid, "check", "uid_advance", data={"ok": False, "error": redact(str(e))[-1000:]})
            self.ev(f"收尾前补入字格身份账失败（不挡本单，带 u 的人裁可能丢）：{redact(str(e))[-300:]}", level="warn")
            return
        line = (out.strip().splitlines() or [""])[-1]
        self.db(S.add_result, self.id, self.aid, "check", "uid_advance", data={"ok": True, "tail": redact(out)[-1000:]})
        self.ev(f"收尾前补入字格身份账（只写本机、跑完还原）：{redact(line)[:300]}")

    def _pipeline_once(self, frm, to) -> str:
        sp = self.spec
        args = ["pipeline", sp["pipeline"], sp["book"], "-w", self.ws or "", "--pages", sp["pages"], "--no-pack"]
        if frm:
            args += ["--from", frm]
        if to:
            args += ["--to", to]
        if sp["force"]:
            args.append("--force")
        if sp.get("params"):
            args += ["--params", json.dumps(sp["params"], ensure_ascii=False)]
            self._params_not_in_book()
        # 册级覆盖在内存里叠：准备时的改值（cv_version 等）＋需求单的 book_overrides，合成一份给 --override
        # （旧版 cv 的 --override 会顶掉环境变量里的，所以这里自己合，不靠 CLI 合）
        ov = {**self.prep_override, **(sp.get("book_overrides") or {})}
        if ov:
            args += ["--override", json.dumps(ov, ensure_ascii=False)]
        return self.guji(*args, abort_on=STALE_ABORT, ok=(0, EXIT_STEP_FAILED))

    def _check_pipeline_out(self, out: str) -> None:
        sp = self.spec
        lines = [ln for ln in out.strip().splitlines() if not re.match(r"^\s*\S+ p\d+: 完成", ln)]
        tail = "\n".join(lines[-20:])
        self.db(S.add_result, self.id, self.aid, "output", "pipeline", data={"tail": redact(tail)[-4000:]})
        # 页级失败不算成功（2026-11-09 Ops：人裁格字块图缺、human_chars 报错，页记 failed，单子却 succeeded）。
        # cv 的 pipeline 页失败时返回 0，只打「⚠ N 页失败」行；这里看到就判单子失败
        first = _first_page_failures(out)
        if first:
            self.db(S.add_result, self.id, self.aid, "output", "first_failures",
                    data={"lines": [redact(x) for x in first]})
            self.log.write("[run] 各步第一条失败页：\n  " + "\n  ".join(first) + "\n")
            self.log.flush()
        if getattr(self, "last_code", 0) == EXIT_STEP_FAILED:
            bad = [redact(ln.strip())[:300] for ln in out.splitlines() if _STEP_ALL_FAILED.match(ln.strip())]
            raise StageError("failed", "pipeline 有步骤这批页全失败（退出码 4）：" + ("；".join(bad[:4]) or _why(out.splitlines())),
                             EXIT_STEP_FAILED)
        m = re.search(r"⚠ (\d+) 页失败[^\n]*", out)
        if m:
            head = f"；最先：{redact(first[0])[:300]}" if first else ""
            raise StageError("failed", f"pipeline 有 {m.group(1)} 页失败（页级失败不算成功）：{redact(m.group(0))[:300]}{head}")
        # 一页都没跑不算成功（11-26 全唐文 055 #17657：复用准备后原图没了，13 步全「0 页」却存了包，
        # 包里是旧底包原样换名，下一张从 row_segment 起的单 #17802 全册上游缺失；史記 11/28/31/34 同）。
        # 不论 --pages 给的是 all 还是页段：cv 的「== 步：N 页」数的是要跑的页（新鲜跳过的也算），全 0 只能是页没解析出来
        if _zero_page_run(out):
            raise StageError("failed", f"pipeline 每一步都是「0 页」（--pages {sp['pages']}）：本册一页都没跑"
                                       "（多半本机原图或页表缺），不存包；换会话重跑")

    def run_commands(self) -> None:
        for i, argv in enumerate(self.spec["run"] or []):
            a = [x.replace("{book}", self.spec.get("book") or "").replace("{ws}", self.ws or "") for x in argv]
            self.progress = " ".join(a)[:300]
            out = self.guji(*a)
            self.db(S.add_result, self.id, self.aid, "output", f"run{i + 1}: {' '.join(a)[:200]}",
                         data={"tail": redact(out)[-6000:]})

    def run_roundcheck(self, rc: dict | None = None) -> None:
        """收轮检查（`guji round-check`，见 guji_manager/round_check.py）：只读，结果写回任务结果，不存包。
        台账、放行清单随单带来（交单时从 ai-team 取），这里落成文件再交给命令。"""
        sp = self.spec
        rc = rc or sp["roundcheck"]
        out = self.dir / "roundcheck"
        args = ["round-check", sp["book"], "-w", self.ws or "", "--pack", rc["pack"], "--main", rc["main"],
                "--out", str(out), "--job"]
        if rc.get("ledger"):
            p = self.dir / "ledger.tsv"
            p.write_text(rc["ledger"], encoding="utf-8")
            args += ["--ledger", str(p), "--ledger-book", rc["ledger_book"]]
        if rc.get("allow"):
            p = self.dir / "allow.tsv"
            p.write_text(rc["allow"], encoding="utf-8")
            args += ["--allow", str(p)]
        if sp.get("pages") and sp["pages"] != "all":
            args += ["--pages", sp["pages"]]
        if rc.get("body"):
            args += ["--body"]
        for k, v in (rc.get("config") or {}).items():
            v = ",".join(v) if isinstance(v, list) else (str(v).lower() if isinstance(v, bool) else v)
            args += ["--set", f"{k}={v}"]
        self.guji(*args)
        if self.dry:
            return
        s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
        s["ledger_src"] = rc.get("ledger_src") or s.get("ledger_src")

        def text(p: Path, cap: int = 200_000) -> str | None:
            return p.read_text(encoding="utf-8")[:cap] if p.is_file() else None
        from ..round_check import verdict_line
        self.db(S.add_result, self.id, self.aid, "check", "seg_gate",
                data={**s["gate"], "text": text(out / "seg-gate" / "gate.md")})
        self.db(S.add_result, self.id, self.aid, "check", "seg_gate_undecided",
                data={"text": text(out / "seg-gate" / "切分未定.tsv")})
        self.db(S.add_result, self.id, self.aid, "check", "seg_premain",
                data={**s["premain"], "text": text(out / "premain.tsv")})
        self.db(S.add_result, self.id, self.aid, "diff", f"vs {s.get('main')}", location=None,
                data={"report_head": text(out / "diff" / "report.md", 6000)})
        self.db(S.add_result, self.id, self.aid, "output", "pending_by_reason",
                data={"by_layer": s["pending"]["by_layer"], "total": s["pending"]["total"],
                      "text": text(out / "pending_by_reason.tsv")})
        self.db(S.add_result, self.id, self.aid, "output", "pending_layers", data={"text": text(out / "layers.tsv", 400_000)})
        if (out / "cells.tsv").is_file():                  # 逐格待审表（同 pending-stats cells.tsv，suggest --cells 用）
            self.db(S.add_result, self.id, self.aid, "output", "pending_cells", data={"text": text(out / "cells.tsv", 800_000)})
        # 逐列清单与人裁掉格明细也写回结果（原来只有汇总，清单留在执行机本地取不回，SGW 12-20 要逐列核）
        for name, rel in (("columns_tsv", "diff/columns.tsv"), ("human_lost", "人裁掉格.tsv")):
            if (out / rel).is_file():
                self.db(S.add_result, self.id, self.aid, "output", name, data={"text": text(out / rel, 800_000)})
        line = verdict_line(s)
        self.db(S.add_result, self.id, self.aid, "output", "roundcheck", data={"summary": s, "line": line})
        self.ev(line)
        self.rc_summary = s

    def bench_argv(self) -> list[str]:
        """kind=bench：拼 `guji bench run` 参数。结果落本单目录 bench-results/；资源缓存用本机共享的
        `$GUJI_DATA_HOME/bench-cache`（取资源层有同机同书锁，同机两张单不会抢）。"""
        b = self.spec["bench"]
        # --drop-work：有结论的这次中间文件跑完就删（执行机小盘，guard 拆单后一机连跑多本书，GM2 11-30）
        a = ["bench", "run", b["id"], "--book", b["book"], "--out", str(self.dir / "bench-results"), "--drop-work"]
        if b["vols"]:
            a += ["--vol", ",".join(b["vols"])]
        if b["params"]:
            a += ["--params", json.dumps(b["params"], ensure_ascii=False, sort_keys=True)]
        for k, v in b["args"].items():
            a += ["--arg", f"{k}={v}"]
        if b["label"]:
            a += ["--label", b["label"]]
        if b["dataset"]:
            a += ["--dataset-ref", b["dataset"]]
        if b["publish"]:
            a += ["--publish"] + (["--baseline"] if b["baseline"] else []) + (["--note", b["note"]] if b["note"] else [])
        return a

    def run_bench(self) -> None:
        """跑一个 benchmark（`guji bench run`），结果写回任务结果；不存包、不推库（`--publish` 只写 bench_runs 一张表）。

        退出码 0＝ok／no_gold／skipped，1＝regressed 或跑崩：两者都先把结果写回，再按 result.json 的 status 定单的结局——
        ok／regressed／no_gold 算成功（结论照实在结果里），skipped（本机缺资源）记 blocked，failed 记 failed。
        例外：出的结果**全是** no_gold（这本书没有金标）记 blocked「无数据」，免得被当成跑过、两臂无差（CV0 2026-12-23）。"""
        b = self.spec["bench"]
        root = self.dir / "bench-results"
        try:
            run_out = self.guji(*self.bench_argv(), ok=(0, 1), write=bool(b["publish"]))
        except StageError as e:
            self._bench_keep(root, getattr(self, "_last_out", ""), f"失败（{e}）")   # 失败也先留 score 输出和 bench-*.jsonl，再清目录
            if e.code == 3:
                m = self._bench_counts(getattr(self, "_last_out", ""))
                raise StageError("failed", "bench 跑完、判定不过（返回码 3，不是跑崩）" + (f"：{m}" if m else "")
                                 + f"；{str(e)[:300]}", 3) from e
            raise
        if self.dry:
            return
        outs = sorted(root.glob("*/*/*/result.json"), key=lambda p: p.stat().st_mtime)
        if not outs:
            raise StageError("failed", f"guji bench run 没写出 result.json（{root}）")
        worst = None
        states = set()
        rank = {"ok": 0, "no_gold": 1, "regressed": 2, "skipped": 3, "failed": 4}
        for rj in outs:                                     # @套名会出好几份
            d = json.loads(rj.read_text(encoding="utf-8"))
            rdir = rj.parent        # 注意不要叫 out：下面「跑崩」要用 guji bench run 的输出文本（原先被它顶成 Path，留现场 TypeError）
            rep = rdir / "report.md"
            items = rdir / "items.jsonl"
            txt = items.read_text(encoding="utf-8") if items.is_file() else ""
            self.db(S.add_result, self.id, self.aid, "output", f"bench {d['bench']} · {d['book']}",
                    data={"result": d, "report": rep.read_text(encoding="utf-8")[:20_000] if rep.is_file() else None,
                          **bench_items.pack(txt)})
            pv = (d.get("primary") or {})
            self.ev(f"{d['bench']} · {d['book']}：{d['status']}  {pv.get('name')}={pv.get('value')}  n={d.get('n')}"
                    + (f"（{d['reason'][:200]}）" if d.get("reason") else ""))
            states.add(d["status"])
            if worst is None or rank.get(d["status"], 4) > rank.get(worst["status"], 4):
                worst = d
        if states == {"no_gold"}:
            raise StageError("blocked", f"无数据：没有金标，什么也没量（{worst.get('reason', '')[:300]}；结果已写回）")
        if worst["status"] == "skipped":
            raise StageError("blocked", f"缺资源，没跑：{worst.get('reason', '')[:500]}（结果已写回；补齐后 guji job retry）")
        if worst["status"] == "failed":
            # bench 子进程崩了：result 里的 reason 只剩一句 CalledProcessError（#30663／#30666 看不到真错），把 guji bench run 输出末尾 40 行记进事件
            self._tail_event("guji bench run 输出尾 40 行", run_out, 40)
            self._bench_keep(root, run_out, "跑崩")
            raise StageError("failed", f"bench 跑崩：{worst.get('reason', '')[:500]}")

    @staticmethod
    def _bench_counts(text: str) -> str:
        """从 bench 输出里取 wrong_admit、缺格两个数（取不到就空）。"""
        out = []
        m = re.search(r"wrong_admit\D{0,4}(\d+)", text or "")
        if m:
            out.append(f"wrong_admit={m.group(1)}")
        m = re.search(r"缺格\D{0,4}(\d+)", text or "")
        if m:
            out.append(f"缺格={m.group(1)}")
        return "、".join(out)

    def _bench_keep(self, root: Path, text: str, tag: str) -> None:
        """bench 类单不论成败，清目录前先把完整 score 输出和 bench-*.jsonl 写进任务结果（先过令牌遮盖，随任务结果保留）。"""
        if self.dry:
            return
        try:
            files = {}
            for pat in ("**/bench-*.jsonl", "**/score*.txt", "**/score*.json"):
                for f in sorted(root.glob(pat))[:20] + sorted(self.dir.glob(pat.replace("**/", "")))[:5]:
                    if f.is_file() and f.name not in files:
                        files[f.name] = redact(f.read_text(encoding="utf-8", errors="replace"))
            d = {"tag": tag, "score_output": bench_items.pack(redact(text or ""))}
            for n, t in list(files.items())[:10]:
                d.setdefault("files", {})[n] = bench_items.pack(t)
            self.db(S.add_result, self.id, self.aid, "output", f"bench 现场（{tag[:40]}）", data=d)
        except Exception as e:  # noqa: BLE001 —— 留不上不碍原来的结局
            import traceback
            self.ev(f"bench 现场没留上：{type(e).__name__}: {str(e)[:200]}", level="warn",
                    data={"traceback": redact("".join(traceback.format_exception(e))[-3000:])})

    def _compare_label(self) -> str:
        c = self.spec["compare_to"]
        if isinstance(c, dict):
            packs = self.db(S.results, c["job"], "pack")
            if not packs:
                raise StageError("blocked", f"compare_to 任务 #{c['job']} 没有存包结果")
            return packs[-1]["name"]
        return c

    def compare(self) -> None:
        label = self._compare_label()
        root = self.dir / "cmp"
        args = ["products", "pack", "fetch", self.spec["book"], "--to", str(root), "--force", "-w", self.ws or ""]
        if label != "main":
            args += ["--label", label]
        self.guji(*args, outcome="failed")
        out_dir = self.dir / "diff"
        self.guji("products", "diff", self.spec["book"], "--a", str(root), "--out", str(out_dir), "-w", self.ws or "")
        rep = out_dir / "report.md"
        text = rep.read_text(encoding="utf-8") if rep.is_file() else ""
        self.diff_dir = out_dir
        self.db(S.add_result, self.id, self.aid, "diff", f"vs {label}", location=str(rep),
                     data={"report_head": text[:6000]})
        self.ev(f"已和 {label} 对比")

    def push(self) -> None:
        sp = self.spec
        br = os.environ.get("GUJI_JOBS_BRANCH")
        change = sp["output"].get("change") or (f"job{self.id}" + (f"-{br}" if br and br != "main" else ""))
        if self.att["n"] > 1:
            change += f"-a{self.att['n']}"
        note = (sp["output"].get("note") or sp.get("why") or "").strip()
        miss = getattr(self, "params_miss", None)
        if miss:                                          # 护栏总表认这个前缀，把冻结包漂移归「单子层开关未入书层」
            from . import params_note as PN
            note = f"{note}；{PN.NOTE_TAG}{PN.fmt(miss)}".lstrip("；")
        note = f"{note}（任务 #{self.id}）".strip()
        args = ["products", "pack", "push", sp["book"], "--change", change, "--note", note, "-w", self.ws or ""]
        if getattr(self, "diff_dir", None):
            args += ["--report", str(self.diff_dir)]
        if sp.get("pages") and sp["pages"] != "all":
            args += ["--pages", str(sp["pages"])]             # 只重跑部分页：存包检查只拦本单跑的页（12-23 #31235）
        nm = _no_main_reason(sp)
        if nm:
            args += ["--no-main", nm]                         # 试跑／回放／没跑到定字：新册首包也不自动标 main（12-23 字貫 vol01）
        try:
            out = self.guji(*args, write=True, outcome="failed")
        except StageError as e:
            if e.code == 2 and "不存：" in str(e):             # 存包页检查没过＝数据问题，重跑不会变好：记 blocked、不自动回队
                raise StageError("blocked", f"存包页检查没过（数据问题，不自动重跑）：{str(e)[:600]}", 2) from e
            raise
        m = re.search(r"已存：(\S+?)（([^）]*)）", out)
        name = m.group(1) if m else None
        label = name.rsplit("/", 1)[-1] if name else f"?-{change}"
        self.db(S.add_result, self.id, self.aid, "pack", label, location=name and f"r2:{name}",
                     data={"change": change, "info": m.group(2) if m else None})
        self.ev(f"已存包 {label}" + (f"（{m.group(2)}）" if m else ""))
        mz = re.search(r"待核 0 字页 (\d+) 页（([^）]*)）", out)
        if mz:                                            # 包存了但有待核 0 字页：不标 main／换包，单子里记一笔
            self.ev(f"⚠ 待核 0 字页 {mz.group(1)} 页（{mz.group(2)}）：包已存，不能标 main／换包，先看原图登记空白或重切")
            self.db(S.add_result, self.id, self.aid, "check", "pending_zero", data={"pack": label, "pages": mz.group(2)})   # kind 只能是 pack/diff/check/output/file（任务库约束，0.8.128 #31547 栽过）
        self.pushed = True
        self.pack_label = label

    def auto_finish(self) -> None:
        """跑单收尾：对现役 main 做收轮检查（含逐格比对、切分闸、标 main 前硬检查），通过且 `finish.promote` 就标 main
        （标 main 的联动照旧：轮次、字格身份账、上过站的册自动 land）。没通过只记一行结论。
        一律不让本单失败：包已经存好，收尾出错只记事件，人再手工补（`guji pipeline round-check`、`pack promote`）。"""
        fin = self.spec["finish"]
        label = getattr(self, "pack_label", None)
        if not getattr(self, "pushed", False) or not label or label.startswith("?"):
            self.ev("没有存下包，不做收尾检查")
            return
        self.rc_summary = None
        try:
            self.run_roundcheck({"pack": label, "main": fin["main"], "ledger_book": fin.get("ledger_book")})
        except StageError as e:
            self.ev(f"收尾检查没跑成（不挡单；没有现役 main 的首跑册请手工标 main）：{str(e)[:300]}")
            return
        s = getattr(self, "rc_summary", None)
        if self.dry or not s:
            return
        if not s.get("pass"):
            self.ev("收轮检查未通过，不自动标 main；看上一条结论，修好后手工 round-check 再标")
            return
        if not fin.get("promote", True):
            self.ev("收轮检查通过；finish.promote=false，不自动标 main")
            return
        try:
            out = self.guji("products", "pack", "promote", self.spec["book"], "--label", label, "-w", self.ws or "", write=True)
        except StageError as e:
            self.ev(f"检查通过，但标 main 没成（不挡单，手工补）：{str(e)[:300]}")
            return
        self.ev(f"检查通过，已自动标 main：{label}｜{out.strip().splitlines()[0] if out.strip() else ''}")

    def push_patches(self) -> None:
        """存产物包之后把这册 R2 上还没有的字块页包存上去（`datastore/patch_packs.py`，2026-11-25），
        下次别的容器单跑识字、定字时整页取回，不再冷算。失败只记一笔，不挡单（字块包只是缓存）。"""
        if os.environ.get("GUJI_PATCH_PUSH", "1") in ("0", "false", "no", "off"):
            return
        try:
            out = self.guji("cache", "push-patches", "--book", self.spec["book"], "-w", self.ws or "", write=True)
        except StageError as e:
            self.ev(f"字块包没存上（不挡单）：{str(e)[:300]}")
            return
        m = re.search(r"字块包：(.+)", out)
        self.ev(m.group(1).strip() if m else "字块包已存")

    def pull_judge(self) -> None:
        """开跑前整册取回切点判官结果缓存（`datastore/judge_packs.py`，用户 12-08 定放 R2 共用）。
        这一段不含 row_segment 就不取；失败只记一笔，不挡单（缓存只管快慢，不改产物）。"""
        self._cap_cache_dir()          # 先按上限清缓存目录，再取判官包；放在取回之后清会把 _judge/.pull-*.json 清掉，push-judge 就报「没有取回记录」（#32159）
        sp = self.spec
        rng = f"{sp['steps'].get('from') or ''}:{sp['steps'].get('to') or ''}"
        self.judge_pulled = False
        try:
            out = self.guji("cache", "pull-judge", "--book", sp["book"], "--range", rng,
                            "--pipeline", sp.get("pipeline") or "", "-w", self.ws or "")
        except StageError as e:
            self.ev(f"判官包没取到（不挡单，现算）：{str(e)[:300]}")
            return
        m = re.search(r"判官包：(.+)", out)
        msg = m.group(1).strip() if m else "判官包已取"
        # 取回记录（.pull-*.json）只在真取了时才写；「不含 row_segment」「已关」两种没写，收尾就不存（#2224 后复查：
        # 12-08～12-11 只跑下游的单在存包段报「没有取回记录」345 次，每次白起一个子进程约 10 s）
        self.judge_pulled = not ("不含 row_segment" in msg or "已关" in msg)
        self.ev(msg)

    def push_judge(self) -> None:
        """存包之后把本单新算的判官窗口连同取回的一起存 R2（`GUJI_JUDGE_SHARE=0` 关）。失败只记一笔，不挡单。"""
        if os.environ.get("GUJI_JUDGE_SHARE", "1") in ("0", "false", "no", "off"):
            return
        if not getattr(self, "judge_pulled", False):
            self.ev("本单没取判官包（没跑 row_segment 或取包失败），不存")
            return
        try:
            out = self.guji("cache", "push-judge", "--book", self.spec["book"], "-w", self.ws or "", write=True)
        except StageError as e:
            self.ev(f"判官包没存上（不挡单）：{str(e)[:300]}")
            return
        m = re.search(r"判官包：(.+)", out)
        self.ev(m.group(1).strip() if m else "判官包已存")

    # ── 总流程 ──
    def run(self) -> str:
        hb = threading.Thread(target=self._beat, daemon=True)
        hb.start()
        self._res_log_start()
        sp = self.spec
        outcome, err, code = "succeeded", None, None
        from .. import __version__ as mver
        # 本进程载入的版本（不是磁盘检出的）：准备段打的 guji-manager <提交号> 是磁盘的，两者可能不同（#18377）
        self.log.write(f"[runner] 执行方进程 guji-manager {mver}\n")
        self.log.flush()
        # 每次尝试记下管线 venv 的 torch／transformers 版本（CV0 01-01：执行机混装 torch 2.15／2.16，嵌入末位不同、不进指纹，
        # 机器表只记当前版本，事后查不出哪次跑在哪个版本上）。只记不拦，查不到不影响跑单。
        try:
            deps = _ml_versions()
            if deps:
                self.ev(f"管线依赖 {deps}", data={"ml_versions": deps})
        except Exception:  # noqa: BLE001
            pass
        try:
            _check_kind(sp.get("kind"))
            self.step("prep", self.prep)
            self.step("cv", self.verify_cv)
            if sp["kind"] == "uidsync":
                self.step("base", self.base)
                self.step("uid", lambda: self.uid_sync(strict=True))
            elif sp["kind"] in ("rerun", "ab"):
                self.step("nogeom", self.gate_no_geom)
                self.step("glyphstore", self.gate_glyph_store)
                if sp.get("book_code"):
                    self.step("code", self.pin_book_code)
                if sp["base"]:
                    self.step("base", self.base)
                    if sp["base"] == "main":
                        self.step("uid", self.uid_sync)
                    if (sp.get("steps") or {}).get("from"):
                        self.step("basecheck", self.base_check)
                self.step("check", self.checks)
                if sp.get("glyph_diff") is not None:
                    self.step("recheck", self.glyph_recheck)
                self.step("judge", self.pull_judge)
                self.step("run", self.run_pipeline)
            elif sp["kind"] == "roundcheck":
                self.step("run", self.run_roundcheck)
            elif sp["kind"] == "bench":
                self.step("run", self.run_bench)
            elif sp["kind"] in ("command", "eval"):
                if sp.get("checks"):
                    self.step("check", self.checks)
                self.step("run", self.run_commands)
            if sp.get("compare_to"):
                self.step("compare", self.compare)
            if sp["output"].get("pack") and sp.get("book"):
                self.step("push", self.push)
                if sp["kind"] in ("rerun", "ab"):
                    self.step("patches", self.push_patches)
                    self.step("judgepush", self.push_judge)
                if sp["kind"] == "rerun" and sp.get("finish") and getattr(self, "pushed", False):
                    self.step("finish", self.auto_finish)
        except StrictPinStop as e:
            outcome, err, code = e.outcome, f"{self.stage}：{e}", e.code
            try:                                    # 上游产物照常存包，标明不可标 main／换包；单仍标失败
                if sp["output"].get("pack") and sp.get("book"):
                    sp["output"]["note"] = "【严格停·缺 char_decide 起各步，不可标 main／换包】" + str(sp["output"].get("note") or "")
                    self.step("push", self.push)
            except Exception as e2:  # noqa: BLE001
                self.ev(f"严格停后存上游包失败：{type(e2).__name__}: {e2}", level="warn")
        except Cancelled:
            outcome, err = "cancelled", ("租约已失：失联后这次领单已被收回，单已退回排队" if self.lease_lost
                                         else self._cancel_reason())
        except StageError as e:
            outcome, err, code = e.outcome, f"{self.stage}：{e}", e.code
            _ret = _RETIRED_ERR.search(str(e)) if outcome == "failed" else None
            if _ret:           # 配置错：不是环境，也不是代码问题；blocked＋写明键名和改法，提交方删键后重交
                e.env, outcome = False, "blocked"
                err = (f"{self.stage}：配置写了已退役的参数键 {_ret['key']}（{_ret['where']}；cv {_ret['since']} 起退役，固定为 {_ret['fixed']}）："
                       f"请书线删掉这一行后重交，不会自动重排；原报错：{str(e)[:300]}")
            if _is_encoder_failure(str(e)):
                # 文意 L2 编码器在本机加载不了（严格模式抛的）：本会话的毛病，换个会话重排；并让下一轮自检立刻重试探针、不等 30 分钟缓存
                e.env = True
                _forget_ml_ok()
            if _is_missing_pack(self.stage, str(e)) or _is_pack_exists(self.stage, str(e)):
                pass                # R2 里没有这册的底包：重排到哪台机器都一样，算终态失败，不当环境失败（#31095 会一直换机器重试）
            elif e.env or (self.stage in ("base", "push") and e.outcome == "failed"):
                # 取包、存包、拉库多是网络／库的毛病，换个会话再试；读超时是中心库一时慢，另记瞬时，不计入连续环境失败
                err = (S.TRANSIENT if _is_transient_timeout(str(e)) else "环境：") + err
        except Exception as e:          # noqa: BLE001 —— 执行方自己的错也要落库，不能让单永远挂着
            outcome, err = "failed", f"{self.stage}：执行方出错 {type(e).__name__}: {e}"
            if _is_conn_error(e):
                err = "环境：" + err        # 连库断了不是 pipeline 的错，换个会话再试
        finally:
            self._stop.set()
            smp = self.__dict__.get("_res_smp")
            if smp:
                smp.stop()
            if self.proc and self.proc.poll() is None:
                os.killpg(self.proc.pid, signal.SIGTERM)
            self.unpin_book_code()
            hb.join(timeout=20)         # 先等心跳线程收工再关日志（它最后一拍可能还在写 run.log）
        try:
            rep = _replica_report()     # 要在收尾前记：收尾后的清理日志进不了任务库
            if rep:
                self.ev(rep[0], data=rep[1])
        except (Exception, SystemExit) as e:  # noqa: BLE001 —— 记不上不碍收尾
            self._w(f"记本机副本现状出错（忽略）：{e}")
        self.log.close()
        tail = redact((self.dir / "run.log").read_text(encoding="utf-8", errors="replace")[-8000:])
        self.env_failed = bool(err and err.startswith("环境："))
        self.transient = bool(err and err.startswith(S.TRANSIENT))
        self.db(S.finish, self.id, self.aid, outcome, error=err and redact(err)[:4000], exit_code=code,
                 log_tail=tail)
        _retire_dir(self.dir, outcome, self.id, self.att["n"])     # 结果（含日志尾巴）已落库、产物已推完
        self._clean_after_job(outcome)
        return outcome


# 执行方相关的 cv 路径。注意：jobs 模块拆分 P5（cv #1055）后已搬去本包，cv dev 上不再有 open_guji_cv/jobs；
# 这里列了不存在的路径，git rev-parse 整体失败，_runner_outdated 就永远判不出 cv 侧的更新。
_RUNNER_PATHS = ("scripts/rerun_prep.sh", "scripts/guji_jobs.sh")

#: 准备脚本的副本目录（rerun_prep.sh 与它调用的 ensure_manager.sh 一起放这里）
PREP_DIR = HOME / "prep"


def prep_human_count(out: str) -> int | None:
    """准备脚本输出里「人裁 <册>：按编号 N」各行的 N 之和；没有这种行回 None（12-16，#27278）。"""
    ns = [int(n) for n in re.findall(r"人裁 \S+：按编号 (\d+)", out)]
    return sum(ns) if ns else None


def _count_files(d: Path) -> int:
    """目录下的普通文件数（递归）；目录不存在回 0。"""
    try:
        return sum(1 for f in d.rglob("*") if f.is_file()) if d.is_dir() else 0
    except OSError:
        return 0


def prep_pull_info(out: str) -> dict:
    """准备脚本输出里「== db-pull」段 `guji db pull` 打的报告：增量还是整拉（scan）、整拉的原因（pull_why）、取了多少文件
    （fetched）、库里改了多少个（changed_files）。没有就回空表。12-22 读回 db-pull 段时 98y4ks162q 看不出为什么没走增量。"""
    i = out.find("== db-pull")
    if i < 0:
        return {}
    seg = out[i:]
    j = seg.find("\n== ", 3)
    seg = seg[:j] if j > 0 else seg
    got: dict = {}
    for key in ("scan", "pull_why"):
        m = re.search(rf'"{key}":\s*"([^"]*)"', seg)
        if m:
            got[key] = m.group(1)
    for key in ("fetched", "changed_files", "patched", "reused"):
        m = re.search(rf'"{key}":\s*(\d+)', seg)
        if m:
            got[key] = int(m.group(1))
    return got if "scan" in got else {}


def prep_parts(out: str) -> dict[str, int]:
    """准备脚本末尾「== 准备耗时」段（`rerun_prep.sh` 的 `t` 记的各段：cv、db-pull、取原图、模板索引…）→ {段: 秒}。
    同名段（重试）累加；没有这一段（老脚本、dry）回空。"""
    i = out.rfind("== 准备耗时")
    if i < 0:
        return {}
    parts: dict[str, int] = {}
    for line in out[i:].splitlines()[1:]:
        m = re.match(r"^(\S+)\s+(\d+)s\s*$", line)
        if not m:
            break
        parts[m.group(1)] = parts.get(m.group(1), 0) + int(m.group(2))
    return parts


def _prep_script() -> Path:
    """准备脚本取 cv dev 的最新副本，不跟 --cv 的 checkout 走：旧 tag（如 43af102）里的准备脚本没有后来的修复
    （2026-11-09 #1746：准备跑的是 43af102 的脚本，工作区没 code/ 照样过了）。取不到 origin/dev 就退回执行方检出里的那份。"""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        # 显式写跟踪引用：只 `fetch origin dev` 时检出若没配跟踪规则，origin/dev 不动，拿到的是旧脚本（同 #18425 书仓停旧）
        subprocess.run(["git", "-C", str(RUNNER_ROOT), "fetch", "-q", "origin", "+refs/heads/dev:refs/remotes/origin/dev"],
                       capture_output=True,
                       timeout=120, env=env, check=True)
        PREP_DIR.mkdir(parents=True, exist_ok=True)
        for name in ("rerun_prep.sh", "ensure_manager.sh"):
            r = subprocess.run(["git", "-C", str(RUNNER_ROOT), "show", f"origin/dev:scripts/{name}"],
                               capture_output=True, timeout=30, check=True)
            (PREP_DIR / name).write_bytes(r.stdout)
        return PREP_DIR / "rerun_prep.sh"
    except (OSError, subprocess.SubprocessError):
        return RUNNER_ROOT / "scripts" / "rerun_prep.sh"


def _reexec_argv() -> list[str]:
    """自更新后用原参数 exec 自己。老执行方是 `python -m open_guji_cv.jobs …` 起的，那个入口已没有，换成 guji_manager.jobs。"""
    argv = list(sys.orig_argv)
    for i in range(1, len(argv) - 1):
        if argv[i] == "-m" and argv[i + 1] == "open_guji_cv.jobs":
            argv[i + 1] = "guji_manager.jobs"
    return argv
_outdated_checked_at = 0.0


def _runner_outdated() -> bool:
    """dev 上执行方相关的代码（jobs 模块、准备脚本、启动器）和本执行方检出的不一样了没有。10 分钟查一次。

    执行方进程常驻几个小时，代码是起来时载入的；有修复合进 dev 后，空闲时自己退出，线程重新 start 就换上新代码。
    只在两张单之间查，不打断在跑的单。查不了（断网）当作没更新。
    """
    global _outdated_checked_at
    if time.time() - _outdated_checked_at < 600 or not (RUNNER_ROOT / ".git").exists():
        return False
    _outdated_checked_at = time.time()

    def tree(rev: str) -> list[str] | None:
        try:
            r = subprocess.run(["git", "-C", str(RUNNER_ROOT), "rev-parse", *[f"{rev}:{p}" for p in _RUNNER_PATHS]],
                               capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return None
        return r.stdout.split() if r.returncode == 0 else None

    try:
        subprocess.run(["git", "-C", str(RUNNER_ROOT), "fetch", "-q", "origin", "dev"], capture_output=True,
                       timeout=120, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.SubprocessError):
        return False
    new, cur = tree("origin/dev"), tree("HEAD")
    return bool(new and cur and new != cur) or _manager_outdated()


#: 执行方的 jobs 代码 2026-11-04 起在 guji-manager（拆分 P3）：执行机经 ensure_manager 把它可编辑装在一份检出里、跟 main。
#: 常驻进程载入的是起来时那份，所以 main 有新版本时也要空闲中换代码，同 cv 的 runner 检出。
#: 只管 ensure_manager 管的那份（GUJI_MANAGER_DIR，缺省 /opt/guji-manager-seed）：开发机上自己的检出不去动它。
MANAGER_ROOT = Path(__file__).resolve().parents[2]


def _managed() -> bool:
    want = Path(os.environ.get("GUJI_MANAGER_DIR") or "/opt/guji-manager-seed")
    return (MANAGER_ROOT / ".git").exists() and want.exists() and want.resolve() == MANAGER_ROOT


#: 本进程起来时载入的 guji_manager 目录树号（`work()` 开头记）。比「本进程的代码」和 origin/main，不比磁盘：
#: 准备脚本里的 ensure_manager 会先把磁盘检出切到 main，磁盘等于 origin/main 而进程还是旧代码
#: （11-28 worker-6 进程 0.7.14、磁盘 0.7.16，不认 manager_min 照领 #18377/#18378，跑的还是缺 -w 的旧 migrate-name）。
_LOADED_MANAGER_TREE: str | None = None


def _tree_of(rev: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(MANAGER_ROOT), "rev-parse", f"{rev}:guji_manager"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() or None if r.returncode == 0 else None


_venv_mgr_cache: dict[tuple, str | None] = {}


def _venv_manager_version() -> str | None:
    """准备段／管线实际用的 manager 版本（VENV 里的 guji_manager.__version__）；和 runner 进程自己的版本分开报。读不出回 None。"""
    key = (str(VENV),)
    if key not in _venv_mgr_cache:
        v = None
        try:
            r = subprocess.run([str(VENV / "bin" / "python"), "-c", "import guji_manager as m;print(m.__version__)"],
                               capture_output=True, text=True, timeout=30,
                               env={k: x for k, x in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV")})
            out = (r.stdout or "").strip().splitlines()
            if r.returncode == 0 and out and re.fullmatch(r"[0-9][0-9A-Za-z.+-]*", out[-1]):
                v = out[-1]
        except (OSError, subprocess.SubprocessError):
            v = None
        _venv_mgr_cache[key] = v
    return _venv_mgr_cache[key]


def _remember_loaded_manager() -> None:
    """记下本进程载入的代码对应的树号。只在受管检出（ensure_manager 那份）上记；读不出就留 None，退回比磁盘 HEAD。"""
    global _LOADED_MANAGER_TREE
    if _managed():
        _LOADED_MANAGER_TREE = _tree_of("HEAD")


TARGET_FILE = "guji_manager/config/self_claim_target.json"      # dev 上的「自领机目标版本」名单（改了即生效，不用发版）


def _target_version(worker: str, text: str | None) -> tuple[tuple[int, int, int] | None, str]:
    """名单文本 → (本机目标版本三元组, 说明)；规则在 release_pick（准备段的 ensure_manager.sh 共用同一份）。"""
    kind, target, note = RP.decide(worker, text)
    return target, note


def _checkout_version() -> tuple[int, int, int] | None:
    """受管检出（MANAGER_ROOT）现在的版本：pyproject 里的 version；读不出来返回 None（新机器、非受管）。"""
    try:
        m = re.search(r'^version *= *"([^"]+)"', (MANAGER_ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    except OSError:
        return None
    return RP.parse_ver(m.group(1)) if m else None


def _fetch_release(env: dict, floor: tuple[int, int, int] | None = None) -> None:
    """把应跟的正式 tag（vX.Y.Z，不含 rc）取到 FETCH_HEAD；远端一个正式 tag 都没有才退回 main。

    应跟的 tag＝最新正式 tag 与「自领机目标版本」名单（dev 上 ``TARGET_FILE``）里本机目标的较小者（先看单机条目、再看 default）：
    先放一台就是给它单独写更高的版本，放开就是把 default 改上去。名单读不到、格式坏、没有 default 一律跟最新 tag，并打一行说明。

    12-22：manager v0.8.73 合 main 到打 tag 之间，执行机跟 main 的 HEAD 不在任何 tag 上，cv 的 ensure_manager.sh 里
    `git describe --exact-match` 退出 128（四台准备「cv」段失败）。现在只认已打的正式 tag，发版合并到打 tag 的空档里
    执行机停在上一版。显式取这个 tag（种子仓平时不跟着拉 tag，本机最新 tag 常停在很旧的版本）。
    失败抛 CalledProcessError／OSError，由调用方当作拉不到。"""
    r = subprocess.run(["git", "-C", str(MANAGER_ROOT), "ls-remote", "--tags", "origin", "refs/tags/v*"],
                       capture_output=True, text=True, timeout=120, env=env, check=True)
    tags = RP.parse_tags(r.stdout.splitlines())
    text = None
    try:
        subprocess.run(["git", "-C", str(MANAGER_ROOT), "fetch", "-q", "--depth", "1", "origin", "dev"],
                       capture_output=True, timeout=120, env=env, check=True)
        t = subprocess.run(["git", "-C", str(MANAGER_ROOT), "show", f"FETCH_HEAD:{TARGET_FILE}"],
                           capture_output=True, text=True, timeout=60, env=env)
        text = t.stdout if t.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        text = None
    try:
        who = S.who()
    except Exception:  # noqa: BLE001
        who = ""
    best, note = RP.pick(tags, who, text, _checkout_version(), floor)
    SELF_UPDATE_NOTE[0] = note
    if note and note != _LAST_TARGET_NOTE[0]:
        _LAST_TARGET_NOTE[0] = note
        print(f"[自更新] {note}" + (f"；本次跟 {best}" if best else ""), flush=True)
    ref = f"refs/tags/{best}" if best else "main"
    subprocess.run(["git", "-C", str(MANAGER_ROOT), "fetch", "-q", "--depth", "1", "origin", ref],
                   capture_output=True, timeout=120, env=env, check=True)


_LAST_TARGET_NOTE: list = [""]


def hb_note(base: str) -> str:
    """心跳备注：原备注（密钥仓）加上选版本的异常说明（名单读不到／保持本机版本／低于最低版本升级）；正常的「目标版本…」不写。"""
    if PRUNE_NOTE:
        base = f"{base or ''}｜" + "；".join(PRUNE_NOTE.values())
        base = base[:300]
    nb = _backup_dirs_count()
    if nb:
        base = f"{base or ''}｜备份目录里还有 {nb} 份清副本备份（~/.guji-prune-backup）"[:340]
    n = SELF_UPDATE_NOTE[0]
    if n and any(k in n for k in ("保持本机", "升到", "读不出来", "比所有正式 tag 都旧")):
        return f"{base or ''}｜自更新：{n}"[:300]
    return base
#: 最近一次选版本的说明（名单读不到／保持本机版本／低于最低版本升级），心跳备注带上它
SELF_UPDATE_NOTE: list = [""]


def _manager_outdated() -> bool:
    """本进程载入的 manager 代码落后 origin/main 没有（ensure_manager 可编辑安装的那份；别的装法如开发机检出、wheel 不管）。

    比的是起来时记下的树号（`_LOADED_MANAGER_TREE`），没记才比磁盘 HEAD：磁盘可能已被准备脚本切新，进程没换。"""
    if not _managed():
        return False
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        _fetch_release(env)
    except (OSError, subprocess.SubprocessError):
        return False
    cur = _LOADED_MANAGER_TREE or _tree_of("HEAD")
    tip = _tree_of("FETCH_HEAD")
    return bool(cur and tip and cur != tip)


#: 自更新 exec 时传给新进程的目标（runner HEAD + manager HEAD），新进程发现仍过期就不再 exec（见 work）
REEXEC_KEY_ENV = "GUJI_JOBS_REEXEC_KEY"


def _update_key() -> str | None:
    """当前两个检出的 HEAD 组成的标识：自更新前后比对用。读不出来返回 None。"""
    def head(root: Path, rev: str = "HEAD") -> str | None:
        try:
            r = subprocess.run(["git", "-C", str(root), "rev-parse", "--short=12", rev], capture_output=True,
                               text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return None
        return r.stdout.strip() or None if r.returncode == 0 else None
    rh = head(RUNNER_ROOT)
    mh = head(MANAGER_ROOT) if _managed() else "-"
    return f"{rh}+{mh}" if rh and mh else None


def _refresh_manager() -> bool:
    """把本包检出切到 origin/main（同 cv `scripts/ensure_manager.sh`）。可编辑安装，exec 之后就是新代码。

    返回是否真的切到了：checkout 失败（如本地有改动）或切完 guji_manager 目录的树仍不等于 FETCH_HEAD 都算没成。
    旧版本忽略了 checkout 的失败，于是「已拉新代码」照常 exec，而代码没换，下一个进程又判过期，一直循环。"""
    if not _managed():
        return True
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        _fetch_release(env)
        r = subprocess.run(["git", "-C", str(MANAGER_ROOT), "checkout", "-q", "--detach", "FETCH_HEAD"],
                           capture_output=True, text=True, timeout=60, env=env)
        if r.returncode != 0:
            print(f"[runner 自更新] manager 检出切到 origin/main 失败：{(r.stderr or r.stdout).strip()[-400:]}", flush=True)
            return False
        ids = subprocess.run(["git", "-C", str(MANAGER_ROOT), "rev-parse", "HEAD:guji_manager", "FETCH_HEAD:guji_manager"],
                             capture_output=True, text=True, timeout=30).stdout.split()
    except (OSError, subprocess.SubprocessError) as e:
        print(f"[runner 自更新] manager 检出：{type(e).__name__}: {str(e)[:300]}", flush=True)
        return False
    if len(ids) != 2 or ids[0] != ids[1]:
        print("[runner 自更新] manager 切换后 guji_manager 目录仍和 origin/main 不一样", flush=True)
        return False
    return True


#: 自更新 merge 的超时（秒）。落后几百个提交时 checkout 慢，原来 120 秒偏紧
REFRESH_TIMEOUT_S = int(os.environ.get("GUJI_JOBS_REFRESH_TIMEOUT_S") or 300)


def _refresh_runner() -> bool:
    """把执行方自己的检出快进到 origin/dev（并把 guji-manager 检出切到 main）。只有 HEAD 真的等于 origin/dev 才算成（否则 exec 完还会判定过期、来回折腾）。

    失败原因（merge 的 stderr、超时）写进日志，不再静默：11-18 多台 runner 同时「拉不动」自退，检出其实是干净的 detached HEAD，
    当时看不出是超时还是 merge 报错。"""
    if not _refresh_manager():
        return False
    try:
        # 未跟踪文件挡路（如 config/groups/wu/rules.yaml 新进 dev 跟踪）：同 Job.checkout，只备份、移走报出的那几个再试
        say = lambda m: print(m[:800], flush=True)      # noqa: E731
        try:
            SC.run(RUNNER_ROOT, ["merge", "--ff-only", "-q", "origin/dev"], label="自更新 merge --ff-only origin/dev",
                   say=say, timeout=REFRESH_TIMEOUT_S)
            merged = True
        except SC.CheckoutError as e:
            merged = False
            print(f"[runner 自更新] git merge --ff-only origin/dev 失败：{str(e)[-400:]}", flush=True)
        if not merged:
            # 准备脚本会把这个检出切到单上钉的 cv（tag、rc 头、功能分支提交），HEAD 于是不在 origin/dev 的祖先线上，
            # ff 必败。检出是执行方自用的、工作区干净时（没有未提交改动）直接切到 origin/dev 的 detached HEAD，不丢任何东西。
            # 只对 detached HEAD 这么做：在分支上有本地提交（人手改过 runner 检出）一律不动，免得丢提交
            br = subprocess.run(["git", "-C", str(RUNNER_ROOT), "symbolic-ref", "-q", "HEAD"],
                                capture_output=True, text=True, timeout=30)
            st = subprocess.run(["git", "-C", str(RUNNER_ROOT), "status", "--porcelain", "--untracked-files=no"],
                                capture_output=True, text=True, timeout=60)
            if br.returncode == 0 or st.returncode != 0 or st.stdout.strip():
                print("[runner 自更新] 检出在分支上、有未提交改动或状态读不了，不切换", flush=True)
                return False
            try:
                SC.checkout(RUNNER_ROOT, "origin/dev", extra=("-q", "--detach"), say=say, timeout=REFRESH_TIMEOUT_S)
            except SC.CheckoutError as e:
                print(f"[runner 自更新] git checkout --detach origin/dev 失败：{str(e)[-400:]}", flush=True)
                return False
            print("[runner 自更新] HEAD 不在 origin/dev 线上（多半是上一单钉的 cv），已切到 origin/dev", flush=True)
        head = subprocess.run(["git", "-C", str(RUNNER_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=30).stdout.strip()
        tip = subprocess.run(["git", "-C", str(RUNNER_ROOT), "rev-parse", "origin/dev"], capture_output=True, text=True,
                             timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError) as e:
        print(f"[runner 自更新] {type(e).__name__}: {str(e)[:300]}", flush=True)
        return False
    if not (head and head == tip):
        print(f"[runner 自更新] merge 后 HEAD {head[:8]} 不等于 origin/dev {tip[:8]}", flush=True)
    return bool(head) and head == tip


def _self_update() -> tuple[str, str | None]:
    """判过期后拉新：返回 ("exec"|"loop"|"fail", 拉新后的目标)。

    循环保护比的是**拉新之后**的目标（runner HEAD + manager HEAD）和本进程 exec 时带来的目标：一样才说明拉新没换到
    任何东西、exec 了还是同一份代码（"loop"，不 exec）。v0.7.17 及以前拿拉新**之前**的磁盘提交号比，自更新起来的进程
    磁盘不动就永远等于自己的目标，上游再发版也判成循环、不再 exec（11-28 v0.7.19 发后 13 台停在 0.7.18）。"""
    (HOME / "runner_fresh").unlink(missing_ok=True)     # 让下一次 start 一定刷新，不受 10 分钟节流
    if not _refresh_runner():
        return "fail", None
    new_key = _update_key()
    if new_key and os.environ.get(REEXEC_KEY_ENV) == new_key:
        return "loop", new_key
    return "exec", new_key


def _runner_commit() -> str | None:
    try:
        return subprocess.run(["git", "-C", str(RUNNER_ROOT), "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True, timeout=10).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


#: 机器表心跳间隔（秒）：每台机把「本进程实际跑的 manager 版本」报到 machine 表，派单按它判断（gm 0.7.140 起要求 ≥）。
MACHINE_BEAT_S = int(os.environ.get("GUJI_MACHINE_BEAT_S") or 600)
_machine_beat_next: float = 0.0


def _machine_uuid() -> str | None:
    """本机登记用的 uuid：与 guji-register 同一查找顺序（/var/lib/guji-server/uuid，再 ~/.guji-server/uuid）。没有就不报。"""
    for p in (Path("/var/lib/guji-server/uuid"), Path.home() / ".guji-server" / "uuid"):
        try:
            if p.is_file():
                return p.read_text(encoding="utf-8").strip() or None
        except OSError:
            continue
    return None


_ML_REPORT_PKGS = ("torch", "paddleocr", "paddlepaddle", "onnxruntime", "transformers")


def _no_main_reason(sp: dict) -> str | None:
    """本单的包不该由「新册首包」规则自动标 main 的原因：输出里 no_main、没跑到定字（steps.to 早于 char_decide）、对照／比较单。"""
    out = sp.get("output") or {}
    if out.get("no_main"):
        return str(out["no_main"]) if isinstance(out["no_main"], str) else "单子声明 output.no_main"
    if sp.get("compare_to"):
        return "对照单"
    to = (sp.get("steps") or {}).get("to")
    if to:
        try:
            from ..recompute.triggers import step_order, norm_step
            order = list(step_order(sp.get("pipeline")))
            if norm_step(to) in order and "char_decide" in order and order.index(norm_step(to)) < order.index("char_decide"):
                return f"没跑到定字（止于 {to}）"
        except Exception:  # noqa: BLE001
            pass
    return None


def _ml_report() -> dict:
    """心跳可选字段（SCADA 12-20）：ml_deps（torch／paddleocr 等版本，没装记 -）、sklearn_ver。读包元数据、不 import 重库；
    派单侧据此避开缺依赖或旧版本的机器。任何一步出错都只少报，不影响心跳。"""
    from importlib import metadata as md

    def ver(pkg: str) -> str | None:
        try:
            return md.version(pkg)
        except md.PackageNotFoundError:
            return None
        except Exception:  # noqa: BLE001
            return "?"
    try:
        from .spec import known_deps
        deps = ",".join(f"{p}={ver(p) or '-'}" for p in dict.fromkeys((*_ML_REPORT_PKGS, *known_deps())))
        return {"ml_deps": deps, "sklearn_ver": ver("scikit-learn")}
    except Exception:  # noqa: BLE001
        return {}


def _machine_beat(db, worker: str, say=print, force: bool = False) -> None:
    """机器表心跳：刷新 machine.manager_version（＋磁盘），让机器表始终跟本机实际运行的版本一致。
    只在 D1 任务库、执行方名是机器 id（srv-／wsl-／cc-N）且本机已有 uuid 时报；未登记或报不上只记一行，下一轮再报。"""
    global _machine_beat_next
    now = time.time()
    if not force and now < _machine_beat_next:
        return
    _machine_beat_next = now + MACHINE_BEAT_S
    if S.backend() != "d1" or not re.fullmatch(r"(srv|wsl|cc|gemini)-[A-Za-z0-9]+-[0-9]+", worker or ""):
        return
    uid = _machine_uuid()
    if not uid:
        return
    from ..retired_env import startup_note as _rnote
    _rnote(say)                                    # 已退役变量还设着：每次心跳在执行方日志里记名字（不含值）
    from .. import __version__ as mver
    try:
        free = round(shutil.disk_usage(str(HOME)).free / 2 ** 30, 1)
    except OSError:
        free = None
    try:
        db(S.machine_report, {"id": worker, "uuid": uid, "manager_version": mver, "disk_free_gb": free, **_ml_report()})
    except Exception as e:  # noqa: BLE001 —— 心跳失败不影响领单
        say(f"机器表心跳没成（{type(e).__name__}），下一轮再报")


def work(*, once: bool = False, until_empty: bool = True, idle_minutes: float = 0, poll_s: int | None = None,
         only: int | None = None, kinds: list[str] | None = None, dry: bool = False, say=print,
         token: str | None = None) -> int:
    """领单跑单。缺省跑到队列空就退出；`idle_minutes` 给了就空闲这么久才退（常驻执行方用，见 doc 第「执行方」节）。

    每个执行方一个名字（GUJI_JOBS_WHO），在 jobs.worker 登记：空闲时每次轮询报到一次，领到单记 busy 和单号，
    退出记 stopped。同一台机只许一个执行方（本机锁），多开执行方就多开会话。

    空闲轮询：缺省每 `poll_s` 秒（Postgres 30、D1 60）一次领单请求，报到并在同一次里（`claim(seen=…)`）；
    D1 上收回过期领单与通知提交人每 `IDLE_EVERY` 轮才做一次（D1 按请求计费，40 个执行方空闲时每天约 6 万次）。
    """
    HOME.mkdir(parents=True, exist_ok=True)
    lock = (HOME / "worker.lock").open("w")
    import fcntl
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        say("本机已有一个执行方在跑（~/.guji-jobs/worker.lock），不另起")
        return 0
    worker = S.who()
    session = cloud_session_id()                      # 派单用：云端会话号（session_…）写进 worker.session
    db = S.DB()
    d1 = S.backend() == "d1"
    if poll_s is None:
        poll_s = 60 if d1 else 30
    loops = 0
    done = 0
    warned_loop = False
    idle_since = time.time()
    from .. import __version__ as mver
    _remember_loaded_manager()
    _pv = _venv_manager_version()
    rc = f"{_runner_commit() or '?'} m{mver}" + (f" p{_pv}" if _pv else "")   # m＝runner 进程的版本，p＝准备段（管线 venv）的版本；# 带上本执行方 manager 版本：`guji job workers` 一眼看全执行机的版本（GM2 11-23 普查）
    warned = None
    warned_pre = None
    warned_sec = None
    secrets_chk = 0.0
    secrets_rf = 0.0
    warned_rf = None
    shown_caps = None                    # 已写进 worker.runner 的 ML 能力串
    env_streak = 0                       # 连续几单环境类失败：本会话自己的毛病（令牌、网络）会让它一路失败，到 3 就暂停
    db(S.worker_seen, worker, state="idle", session=session, runner=rc, done=0, started=True, note=hb_note(_sec_note[0]))
    _machine_beat(db, worker, say, force=True)     # 上线即报一次：重起后机器表马上是新版本
    from ..retired_env import reject as _rej
    _rej("GUJI_JOBS_NO_RECLAIM", "不用设：启动收回本进程上个没收尾的单恒开")
    if not dry:
        try:
            for jid, st in db(S.reclaim_own, worker, session=session) or []:
                say(f"收回本执行方上个进程没收尾的 #{jid} → {st}（不等租约过期）")
        except Exception as e:  # noqa: BLE001 —— 收不回就照旧等租约过期
            say(f"收回旧领单没成（{type(e).__name__}），照旧等租约过期")
    say(f"执行方 {worker} 上线（runner {rc or '?'}，空闲 {idle_minutes or 0} 分钟后退出）")
    XT.start(HOME, say)                  # 报上次存活／退出原因，装 SIGTERM/SIGHUP 处理，起存活时间戳
    try:
        while True:
            try:
                loops += 1
                slow_tick = not d1 or loops % IDLE_EVERY == 1     # D1：收回、通知每几轮一次
                if not d1:
                    for jid, st in db(S.reap):
                        say(f"收回 #{jid} → {st}")
                if not (once or only or dry) and _runner_outdated():
                    # 走到这里手上没单（上一张单已收尾，这一张还没领）：可以换代码了。
                    # 拉新代码后用原命令行自己 exec 一次，不退出等人重起；拉不动才照旧退出。
                    what, new_key = _self_update()
                    if what == "loop":
                        if not warned_loop:
                            say(f"执行方代码仍判为过期（目标 {new_key}），但本进程已是按它自更新的，不再 exec，继续用现有代码跑")
                            warned_loop = True
                    elif what == "exec":
                        say("执行方代码在 dev 上有更新，空闲中，已拉新代码，用原参数重新 exec 自己")
                        db(S.worker_seen, worker, state="idle", session=session, done=done, note=hb_note(_sec_note[0]))
                        lock.close()                                    # 释放本机锁，新进程自己拿
                        sys.stdout.flush()
                        if new_key:
                            os.environ[REEXEC_KEY_ENV] = new_key       # 新进程据此识别「自更新后仍过期」的循环
                        os.execv(sys.executable, _reexec_argv())
                    else:
                        say("执行方代码在 dev 上有更新，但拉不动（本地有改动或分叉），退出让执行方线程重新 start")
                        return done
                if time.time() - secrets_rf >= 600:           # 取密钥仓最新 main 重新导出环境（只告警不拒单；不打印值），十分钟一次
                    secrets_rf = time.time()
                    try:
                        from . import secrets_age as _SA
                        _res = _SA.refresh_env()
                        _sec_note[0] = _SA.refresh_note(_res)
                        if _sec_note[0] != warned_rf:
                            say(f"密钥仓：{_sec_note[0]}" + ("" if _res.get("ok") and _res.get("owner") else "（⚠ 取不到或没有本人名单）"))
                            warned_rf = _sec_note[0]
                    except Exception as e:  # noqa: BLE001 —— 刷新本身出错不影响领单
                        _sec_note[0] = f"密钥刷新出错（{type(e).__name__}）"
                if time.time() - secrets_chk >= 3600:         # 密钥仓落后检查（只告警不拦单，只报天数不碰值）：每小时一次
                    secrets_chk = time.time()
                    try:
                        from .secrets_age import warning as _sec_warn
                        w = _sec_warn()
                        if w and w != warned_sec:
                            say(f"⚠️ {w}")
                        warned_sec = w
                    except Exception as e:  # noqa: BLE001 —— 检查本身出错不影响领单
                        say(f"密钥仓落后检查没跑成（{type(e).__name__}）")
                skip_books = None
                pre = _preflight()                  # 读不了缺省书私仓：只不领那部书的单，别的书照领（12-06 w2-2/4/15 空转 11 小时）
                if pre:
                    skip_books = pre[0]
                    if pre[1] != warned_pre:
                        say(f"不领 {','.join(skip_books)} 的单：{pre[1]}；其余书的单照领")
                        warned_pre = pre[1]
                else:
                    warned_pre = None
                _cold_lookup[0] = lambda i: db(S.get, i)        # 冷启动缓存清理按单号问任务库
                bad = _ml_env_gate(say) or _font_gate(say) or _disk_gate(say)
                if not bad and not (once or only or dry):
                    # 用过 guard 的机器：会话没在守着（本轮快结束、马上冻结）就不领新单（12-17，EXE2 cc-C 领单后中位 5 分钟失联）
                    g_ok, g_why = GD.guard_ok(worker=worker)
                    bad = None if g_ok else g_why
                if bad and only:
                    say(f"不领 #{only}：{bad}")       # 派单（run-one）不空等：立刻退出让中转站改派
                    return done
                if bad:
                    # 本会话缺东西（多半是没挂 guji-workspace 私仓）：不领单，免得把每条单的重试次数在几秒内耗光
                    if bad != warned:
                        say(f"不领单：{bad}")
                        warned = bad
                    # 自检已过、只是被 guard 等挡着时也把能力串报上去（cc-C-6 12-22：guard 停了，caps 一直空，看上去像没自检）
                    caps_kw = {"runner": f"{rc} {_ml_caps}"} if _ml_caps and _ml_caps != shown_caps else {}
                    db(S.worker_seen, worker, state="idle", session=session, done=done, note=bad, **caps_kw)
                    if caps_kw:
                        shown_caps = _ml_caps
                    time.sleep(poll_s)
                    continue
                if warned:
                    say(f"自检通过，开始领单（磁盘剩余 {_free_gb():.1f} GB）")
                    warned = None
                    db(S.worker_seen, worker, state="idle", session=session, done=done, note=hb_note(_sec_note[0]))
                if _ml_caps and _ml_caps != shown_caps:
                    # 能力探针：把自检查到的 torch／transformers 版本和文意 L2 权重写进 worker.runner，`guji job workers` 一眼看全（11-30 CV4/A20 要）
                    db(S.worker_seen, worker, state="idle", session=session, done=done, runner=f"{rc} {_ml_caps}")
                    shown_caps = _ml_caps
                _machine_beat(db, worker, say)              # 每 MACHINE_BEAT_S 秒一次，平时不发请求
                got = db(S.claim, worker, session=session, affinity=_last_book(), kinds=kinds, only=only,
                         seen={"session": session, "done": done, "note": f"token={token}" if token else (pre[1] if pre else "")},
                         reap_too=d1 and slow_tick, skip_books=skip_books)
                if got is None:
                    _maybe_uid_audit(say)
                    _maybe_uid_checku(say)
                    # 空闲时不碰中心库（看板写在中心库；当初是怕 40 个执行方每 5 分钟写一次让 Neon 不休眠，11-05 用户定，迁 D1 后照旧省读写）；
                    # 看板在领单、收尾、心跳与交单时更新
                    if slow_tick:
                        notify_submitters(db, say)  # 最后一条是被依赖拦下的（reap 标的），没有执行方收尾，在这里补发
                    if (until_empty and not idle_minutes) or time.time() - idle_since > idle_minutes * 60:
                        say(f"没有可跑的单，退出（本轮跑了 {done} 条）")
                        return done
                    time.sleep(poll_s)
                    continue
                job, att = got                  # 领单那次已报到 busy＋单号
                say(f"领到 #{job['id']} {job['kind']} {job['book'] or ''}：{SP.summary(job['spec'])}")
                if token:                       # 派单确认：中转站读这条事件（或 worker.note）确认执行机真的接了单
                    db(S.event, job["id"], att["id"], "claim", f"派单确认 token={token}")
                if only:
                    _progress_ticker(db, job["id"], say)
                BOARD.publish(db, force=True)
                jobrun = Job(job, att, db, dry=dry)
                outcome = jobrun.run()
                if getattr(jobrun, "transient", False):
                    pass                                # 瞬时超时：不计入、也不清零连续环境失败
                elif getattr(jobrun, "env_failed", False):
                    env_streak += 1
                else:
                    env_streak = 0
                _remember_book(job.get("book_id") or SP.book_id({}))   # 记书 ID：同一本书的单优先领（册号跨书重名）
                say(f"#{job['id']} → {outcome}")
                notify_submitters(db, say)
                done += 1
                db(S.worker_seen, worker, state="idle", session=session, done=done)
                BOARD.publish(db, force=True)
                idle_since = time.time()
                if once or only:
                    return done
                if env_streak >= ENV_STREAK_PAUSE:
                    note = f"连续 {env_streak} 单环境类失败，暂停领单 {ENV_PAUSE_MIN} 分钟，请检查本会话（数据令牌、网络、工作区仓）"
                    say(note)
                    db(S.worker_seen, worker, state="idle", session=session, done=done, note=note)
                    time.sleep(ENV_PAUSE_MIN * 60)
                    env_streak = 0
                    idle_since = time.time()
                    db(S.worker_seen, worker, state="idle", session=session, done=done, note=hb_note(_sec_note[0]))
            except Exception as e:  # noqa: BLE001 —— 连库断了（DB 重试也耗尽）不能让执行方整个退出
                if not _is_conn_error(e):
                    raise
                say(f"连库断了（{type(e).__name__}），{CONN_RETRY_S} 秒后再试：{str(e)[:200]}")
                time.sleep(CONN_RETRY_S)
                continue
    except BaseException as e:
        XT.mark_reason(f"异常退出 {type(e).__name__}: {str(e)[:200]}")
        raise
    finally:
        try:
            db(S.worker_seen, worker, state="stopped", session=session, done=done)
            BOARD.publish(db, force=True)
        except Exception:       # noqa: BLE001 —— 断网时退出就不报了，过几分钟自然算离线
            pass


def cloud_session_id() -> str | None:
    """本会话在云端的会话号（`session_…`，中转站 `--cloud` 只认这个）。
    优先 GUJI_SESSION_ID；云端容器里取 CLAUDE_CODE_REMOTE_SESSION_ID（`cse_…`，与 `session_…` 同号只换前缀）；
    都没有才退到本地会话号 CLAUDE_CODE_SESSION_ID（UUID，发不了消息，只作标识）。"""
    e = os.environ
    v = e.get("GUJI_SESSION_ID") or e.get("CLAUDE_CODE_REMOTE_SESSION_ID")
    if v:
        return "session_" + v[4:] if v.startswith("cse_") else v
    return e.get("CLAUDE_CODE_SESSION_ID")


PROGRESS_TICK_S = int(os.environ.get("GUJI_RUNONE_TICK_S") or 540)


def _progress_ticker(db, job_id: int, say) -> None:
    """派单跑单（run-one）时每约 9 分钟在前台打一行进度，让执行机会话看得到、保持本轮不结束。"""
    import threading

    def loop():
        t0 = time.time()
        while True:
            time.sleep(PROGRESS_TICK_S)
            try:
                j = db(S.get, job_id)
                if not j or j.get("status") != "running":
                    return
                say(f"#{job_id} 进行中 {int((time.time() - t0) / 60)} 分钟：{j.get('stage') or ''} {j.get('progress') or ''}")
            except Exception:       # noqa: BLE001 —— 读不到就下一轮再打
                pass
    threading.Thread(target=loop, daemon=True).start()


#: 空闲执行方几秒做一次字格身份账自检（``guji uid audit --submit``：有账书的 main 包没入账就交 uidsync 单）；0 关
UID_AUDIT_S = int(os.environ.get("GUJI_UID_AUDIT_S") or 4 * 3600)
_uid_audit_next: float | None = None


def _maybe_uid_audit(say=print) -> None:
    """空闲时到点就跑一次自检。各执行方首次时刻随机错开；多台同时交同一册同一标签的单，任务库按指纹记 duplicate。
    失败只打一行，不影响领单。"""
    global _uid_audit_next
    if UID_AUDIT_S <= 0:
        return
    now = time.time()
    if _uid_audit_next is None:
        import random
        _uid_audit_next = now + random.uniform(0, UID_AUDIT_S)
        return
    if now < _uid_audit_next:
        return
    _uid_audit_next = now + UID_AUDIT_S
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV")}
    tok = _token("GUJI_DATA_TOKEN") or _token("GUJI_DATA_TOKEN_READ")
    if tok:
        env["GUJI_DATA_TOKEN"] = tok
    try:
        r = subprocess.run([str(VENV / "bin" / "guji"), "uid", "audit", "--submit"], capture_output=True, text=True,
                           timeout=900, env=env)
        tail = [x for x in (r.stdout + r.stderr).splitlines() if x.startswith(("字格身份账自检", "交单", "缺："))]
        say("；".join(tail[-6:]) if tail else f"字格身份账自检退出码 {r.returncode}")
    except (OSError, subprocess.SubprocessError) as e:
        say(f"字格身份账自检没跑成：{e}")


#: 人裁 check-u 定时报告（秒；缺省 0＝不跑）。只在一台执行方上开，免得每台各发一遍通知（11-25 主导线程定：只报不改）
UID_CHECKU_S = int(os.environ.get("GUJI_UID_CHECKU_S", "0"))
_uid_checku_next: float | None = None


def _maybe_uid_checku(say=print) -> None:
    global _uid_checku_next
    if UID_CHECKU_S <= 0:
        return
    now = time.time()
    if _uid_checku_next is not None and now < _uid_checku_next:
        return
    _uid_checku_next = now + UID_CHECKU_S
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV", "GUJI_WORKSPACE")}
    tok = _token("GUJI_DATA_TOKEN") or _token("GUJI_DATA_TOKEN_READ")
    if tok:
        env["GUJI_DATA_TOKEN"] = tok
    try:
        r = subprocess.run([str(VENV / "bin" / "guji"), "uid", "check-u-report", "--notify", "--roots", str(HOME.parent)],
                           capture_output=True, text=True, timeout=3600, env=env)
        tail = [x for x in (r.stdout + r.stderr).splitlines() if x.startswith(("check-u", "  通知"))]
        say("；".join(tail[-8:]) if tail else f"人裁 check-u 报告退出码 {r.returncode}")
    except (OSError, subprocess.SubprocessError) as e:
        say(f"人裁 check-u 报告没跑成：{e}")


# 待审条目对账（pending-settle）不再由执行方任务程序顺带跑（12-27 GM2：srv-gcp-1 没人能登录、开关查不到、读不回；
# 改在 GM4 收单侧 collect-all.yml 的『待审对账』步跑，只留一处，日志看得见）。环境变量 GUJI_PENDING_SETTLE_S 作废，不再读。


ENV_STREAK_PAUSE = 3
#: D1 上空闲时每几轮领单才顺手收回过期领单、通知提交人
IDLE_EVERY = _res.get("JOBS_IDLE_EVERY")
#: 连库全断时，执行方整体重试前等这么久（秒）
CONN_RETRY_S = int(os.environ.get("GUJI_JOBS_CONN_RETRY_S") or 60)
ENV_PAUSE_MIN = 30
WORKSPACE_REPO = "https://github.com/" + SP.WS_REPOS[SP.book_id({})]      # 缺省书的工作区仓
_preflight_ok_at = 0.0


#: 领单前至少要有这么多剩余空间（GB）：准备要克隆工作区、取原图、跑 pipeline
MIN_FREE_GB = float(os.environ.get("GUJI_JOBS_MIN_FREE_GB") or 5)   # 11-28 由 3 提到 5：执行机可写约 40G，3G 起跑的大单半路写满（#18391）
#: 失败单只留 run.log，在 failed-logs 里留最近这么多份
FAILED_LOGS = HOME / "failed-logs"
FAILED_LOGS_KEEP = 20


def _retire_dir(d: Path, outcome: str, job_id: int, n: int) -> None:
    """单子结束：失败的只留 run.log（移到 failed-logs，超过 20 份删最旧的），其余目录整个删。"""
    log = d / "run.log"
    if outcome == "failed" and log.is_file():
        FAILED_LOGS.mkdir(parents=True, exist_ok=True)
        shutil.move(str(log), str(FAILED_LOGS / f"job{job_id}-a{n}.log"))
        kept = sorted(FAILED_LOGS.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in kept[FAILED_LOGS_KEEP:]:
            old.unlink(missing_ok=True)
    shutil.rmtree(d, ignore_errors=True)


#: 存包后图缓存留多少 GB（按最近用到的留，CV0 12-10）。0＝像以前一样整个清掉。盘紧（剩余不到 SWEEP_FREE_GB）时也整个清。
BLOB_CACHE_KEEP_GB = float(os.environ.get("GUJI_JOBS_BLOB_CACHE_KEEP_GB") or 6)


#: 要存包却没存成的单，产物留这么多小时给重试，之后（没人用）再清
KEPT_HOURS = float(os.environ.get("GUJI_JOBS_KEPT_HOURS") or 24)
#: 单子结束后 ``$GUJI_DATA_HOME/<分支>/<工作区>`` 中心库副本最多留最近用到的几份（含本单的）；有没推改动的不删、报出来
DATA_HOME_KEEP = int(os.environ.get("GUJI_JOBS_DATA_HOME_KEEP") or 2)
#: 这几份之内照旧无条件留；超出的那些只在盘余够下限时才留（下限＝``SWEEP_FREE_GB``＋本机最大一份副本，见 ``_prune_data_home``）
DATA_HOME_ALWAYS = 2


def _kept_file() -> Path:
    return HOME / "kept-artifacts.json"


def _kept_load() -> list[dict]:
    try:
        v = json.loads(_kept_file().read_text(encoding="utf-8"))
        return v if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def _kept_save(rows: list[dict]) -> None:
    try:
        _kept_file().parent.mkdir(parents=True, exist_ok=True)
        _kept_file().write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _kept_add(ws, book: str) -> None:
    rows = [r for r in _kept_load() if not (r.get("ws") == str(ws) and r.get("book") == book)]
    rows.append({"ws": str(ws), "book": book, "at": time.time()})
    _kept_save(rows)


def _kept_drop(ws, book: str) -> None:
    rows = _kept_load()
    keep = [r for r in rows if not (r.get("ws") == str(ws) and r.get("book") == book)]
    if len(keep) != len(rows):
        _kept_save(keep)


def _clean_kept_artifacts(say=print) -> int:
    """领单前：保留满 KEPT_HOURS 小时的未存包产物清掉（期间重试成功存包的，那张单结束时已 _kept_drop）。"""
    rows, left, freed = _kept_load(), [], 0
    for r in rows:
        if time.time() - float(r.get("at") or 0) < KEPT_HOURS * 3600:
            left.append(r)
            continue
        try:
            freed += _clean_book_artifacts(r["ws"], r["book"])
        except Exception as e:  # noqa: BLE001
            say(f"清保留产物 {r.get('book')} 出错（忽略）：{e}")
    if len(left) != len(rows):
        _kept_save(left)
        say(f"保留的未存包产物已满 {KEPT_HOURS:g} 小时，清 {len(rows) - len(left)} 册，释放 {freed / 2**20:.0f} MB")
    return freed


def _prune_cold_keep() -> int:
    from . import cold_dirs
    return cold_dirs.prune_keep(_say_clean)


@__import__("contextlib").contextmanager
def _scoped_env(**kv):
    old = {k: os.environ.get(k) for k in kv}
    os.environ.update({k: str(v) for k, v in kv.items()})
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _bench_cache_root() -> Path:
    return Path(os.environ.get("GUJI_DATA_HOME") or (Path.home() / ".guji-data")) / "bench-cache"


def _clean_blob_cache() -> int:
    """存包成功后修剪本机图缓存（``$GUJI_DATA_CACHE``，缺省 ``~/.cache/guji-data``：按 sha 去重的图副本），返回释放的字节数。

    原先每单存包后整个删掉（v0.6.3 #837，防盘满）：下一单的 ``db pull``／``source pull`` 要的刻例图、原图就全得从
    blob.open-guji.com 重下。12-08、12-09 每天约 350–400 万次 GET 来自执行方（Book 12-10 催办），每单 db-pull 80–360 秒。
    现在按最近用到（atime／mtime 取大）从旧往新删，只留 ``BLOB_CACHE_KEEP_GB``；剩余空间不到 ``SWEEP_FREE_GB`` 时照旧整个清。
    人裁、工作区数据在 ``$GUJI_DATA_HOME``（缺省 ``~/.guji-data``），不碰。设 GUJI_JOBS_KEEP_ARTIFACTS=1 不清（调试用）。"""
    if os.environ.get("GUJI_JOBS_KEEP_ARTIFACTS") == "1":
        return 0
    root = Path(os.environ.get("GUJI_DATA_CACHE") or (Path.home() / ".cache" / "guji-data"))
    if not root.is_dir() or root.is_symlink():
        return 0
    keep = BLOB_CACHE_KEEP_GB * 2**30
    try:
        tight = _free_gb() < SWEEP_FREE_GB
    except OSError:
        tight = True
    if keep <= 0 or tight:
        size = sum(f.stat().st_size for f in root.rglob("*") if f.is_file() and not f.is_symlink())
        shutil.rmtree(root, ignore_errors=True)
        return size
    files = []
    for f in root.rglob("*"):
        try:
            if f.is_file() and not f.is_symlink():
                st = f.stat()
                files.append((max(st.st_atime, st.st_mtime), st.st_size, f))
        except OSError:
            continue
    total = sum(sz for _, sz, _ in files)
    freed = 0
    for _, sz, f in sorted(files, key=lambda x: x[0]):
        if total - freed <= keep:
            break
        try:
            f.unlink()
            freed += sz
        except OSError:
            continue
    return freed


def _say_clean(msg: str) -> None:
    print(msg, flush=True)


_STEP_PAGES = re.compile(r"^== \S+ .*?：(\d+) 页", re.MULTILINE)
_STEP_PAGE_LINE = re.compile(r"^\[\d+/\d+\]\s+\d+%\s+(\S+) p\d+: (.*)$", re.MULTILINE)
def compress_pages(pages) -> str:
    from .auto_pages import compress
    return compress(pages)


_STALE_RULINGS = re.compile(r"\[stale_rulings\]\s+(\S+)\s+p(\d+)")     # cv（CV2 38a7b453）新鲜跳过时的警告行首关键字
_DECIDE_STEP_IDS = ("char_decide", "seed_admit", "context_decide", "cell_state", "group_decision", "decide_gate")


def _stale_rulings(out: str) -> dict[str, list[int]]:
    """cv 的 `[stale_rulings] <步> pN: … 条晚于这页产物的定字裁定没进产物` 警告行 → {步: [页…]}（页被判新鲜跳过、本机有晚于产物的裁定、
    产物里没吃进才报）。只数「判出没吃进」的行；只有「另有 N 条…未判」的行不算（见 _stale_unjudged）。
    正式接口是 cv 报告的 stale_rulings／stale_ruling_pages，但 pipeline 跑批不开 --json（会改收尾钩子），这里认同关键字的日志行。"""
    got: dict[str, list[int]] = {}
    for ln in out.splitlines():
        m = _STALE_RULINGS.search(ln)
        if m and "晚于这页产物" in ln:
            got.setdefault(m.group(1), [])
            if int(m.group(2)) not in got[m.group(1)]:
                got[m.group(1)].append(int(m.group(2)))
    return got


def _stale_unjudged(out: str) -> int:
    """cv 警告行里「另有 N 条…未判」（格号对不上产物、判不了是否吃进的裁定）的条数合计。"""
    n = 0
    for ln in out.splitlines():
        if "[stale_rulings]" in ln and "未判" in ln:
            m = re.search(r"另有\s*(\d+)\s*条", ln)
            n += int(m.group(1)) if m else 0
    return n


def _stale_read_failed(out: str) -> bool:
    """cv 读裁定出错、本册警告不可用（`[stale_rulings] 读裁定失败，本册警告不可用`）。"""
    return "[stale_rulings] 读裁定失败" in out


def _decide_all_skipped(out: str) -> list[str]:
    """pipeline 输出里定字收尾那几步（char_decide／cell_state／group_decision／decide_gate…）的页行：
    出现过、且全是「新鲜，跳过」→ 返回这些步名（排序）；有一页真跑过、或没出现这几步 → []。"""
    seen: dict[str, bool] = {}
    for sid, rest in _STEP_PAGE_LINE.findall(out):
        if sid in _DECIDE_STEP_IDS:
            seen[sid] = seen.get(sid, True) and ("新鲜，跳过" in rest)
    return sorted(seen) if seen and all(seen.values()) else []


_PAGE_FAIL = re.compile(r"^(?:\[\d+/\d+\]\s+\d+%\s+)?(\S+) (p\d+): ((?:失败|阻塞|✗|出错|报错).*)$")


def _zero_page_run(out: str) -> bool:
    """pipeline 输出里各步的「== 步 …：N 页」全是 0（至少有一行）→ True。"""
    ns = [int(x) for x in _STEP_PAGES.findall(out)]
    return bool(ns) and not any(ns)


def _first_page_failures(out: str, limit: int = 8) -> list[str]:
    """每步第一条失败／阻塞页的原文（按出现先后，最多 limit 条）。全页失败时日志尾巴只剩最后一步的阻塞行，
    最先出事那一步的原因被冲掉（11-26 全唐文 #17802：row_segment 188 页全失败，尾巴里只见 seed_admit 阻塞）。"""
    seen: dict[str, str] = {}
    for ln in out.splitlines():
        m = _PAGE_FAIL.match(ln.strip())
        if m and m.group(1) not in seen:
            seen[m.group(1)] = f"{m.group(1)} {m.group(2)}: {m.group(3)}"[:400]
            if len(seen) >= limit:
                break
    return list(seen.values())


def _clear_local_derived(products: str, feedback: str, book: str) -> int:
    """铺底后清这一册在本机的派生物，免得结果随机器而变（11-26 史記 03 #17918：worker-46 上
    16 格没锚框的旧人裁被落成 human，别处复算是 unanchored）：
    - ``<人裁根>/bindings/<册>/``：人裁绑定按页缓存，只按切分 sha＋事件签名判新鲜，不含 cv 版本，换 cv 后会沿用旧算法的结果；
    - ``<产物根>/<册>/<步>.bak-*``、``<步>/_prev``：绑定会拿它们找「当时那一版」的框，本机残留的旧备份会让旧人裁绑上。
    两个根按 cv 的解析取（``Runner._cv_roots``），中心库工作区的人裁根不在工作区下。都可重建。返回清掉的处数。"""
    if not products or not feedback or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", book or ""):
        return 0
    hits = [Path(feedback) / "bindings" / book]
    prod = Path(products) / book
    if prod.is_dir():
        hits += [d for d in prod.iterdir() if d.is_dir() and ".bak-" in d.name]
        hits += [d / "_prev" for d in prod.iterdir() if d.is_dir()]
    n = 0
    for d in hits:
        if d.is_dir() and not d.is_symlink():
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    return n


def _has_source_images(ws: str, book: str) -> bool:
    """本机工作区里这一册的原图（`guji source pull` 取到 data_full/<册>/）还在。
    跳过准备前要核：原图被清掉后 `--pages all` 会解析成 0 页（11-26 全唐文 055 #17657）。"""
    d = Path(ws) / "data_full" / book
    try:
        return d.is_dir() and any(f.is_file() for f in d.rglob("*"))
    except OSError:
        return False


def _clean_book_artifacts(ws: str, book: str) -> int:
    """成功存包后清这一册在工作区里的 cache/<册>、products/<册> 和 data_full/<册>，返回释放的字节数。

    cache 是派生图（列图、字块），products 是跑单时从中心库 fetch 来的副本，data_full 是 `guji source pull` 从 CDN 取的原图，
    包已推完，下一张单会重新生成、fetch 或 pull（原图的真源在中心库）。
    只删这三个目录下以册号命名的子目录：``cache/_judge``、``cache/glyph-derived`` 这类非册号目录、工作区仓、
    册 yaml、feedback、output 都不动。路径必须落在工作区的 cache、products 之内。
    设 GUJI_JOBS_KEEP_ARTIFACTS=1 可关掉（调试用）。"""
    if os.environ.get("GUJI_JOBS_KEEP_ARTIFACTS") == "1":
        return 0
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", book or ""):
        return 0
    root = Path(ws)
    freed = 0
    for rel in ("cache", "products", "data_full"):
        base = (root / rel).resolve()
        d = (base / book).resolve()
        if d.parent != base or not d.is_dir() or d.is_symlink():
            continue
        size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file() and not f.is_symlink())
        shutil.rmtree(d, ignore_errors=True)
        freed += size
    return freed


#: 空间不够时依次清的本地缓存（可重建，总授权里的「清本地缓存」）：先 uv，还不够再 guji-data
_CACHES = (Path.home() / ".cache" / "uv", Path.home() / ".cache" / "guji-data",
           # bench 资源缓存（书仓检出、产物包、中心库副本）都能重取；领单前才清，不在跑单时动（#18391）
           Path(os.environ.get("GUJI_DATA_HOME") or (Path.home() / ".guji-data")) / "bench-cache")


#: 上面清完还不够时，`~/.cache` 下其余的（pip、huggingface、torch 等，都能重下）逐个清（11-29 worker-7：清了 bench-cache 剩 4.8G，
#: ~/.cache 占 3.0G 不领单）。书仓目录（含未跟踪的 experiments/、perf/）与 `.guji-data` 中心库副本不在这里，绝不整个删
_DOTCACHE = Path.home() / ".cache"


RES_WARN_MEM_MB = int(os.environ.get("GUJI_JOBS_WARN_MEM_MB") or 1500)       # 可用内存低于它写资源告警
RES_WARN_DISK_GB = float(os.environ.get("GUJI_JOBS_WARN_DISK_GB") or 3)      # 盘余低于它写资源告警
_BOOT_TAIL_DONE = False
BASE_CHECK_TIMEOUT_S = int(os.environ.get("GUJI_BASE_CHECK_TIMEOUT_S") or 1200)   # 底包预检最长等多久，超时只告警照常跑
#: 底包产物与现在的代码／册配置对不上（cv 的 StaleRenderError）：出现一次就停，别跑完整册再失败
STALE_ABORT = (re.compile(r"StaleRenderError"),
               "铺底包里 column_warp 产物与本单 cv 不符（StaleRenderError），要从 column_warp 起整册重跑，不能只跑 char_decide")
RES_EVERY = int(os.environ.get("GUJI_JOBS_RES_EVERY") or 3)    # 每几拍心跳记一次资源事件



def _is_missing_pack(stage: str, msg: str) -> bool:
    """铺底时 R2 里根本没有这册（这个标签）的包：确定性的缺料，换机器重排没用。"""
    return stage == "base" and "R2 里没有" in msg and "产物包" in msg


def _is_pack_exists(stage: str, msg: str) -> bool:
    """存包 409「已存在，只增不改」：同名包早就存过（多半是同参数的重复单），重排还是同一个名字，算终态失败，不当环境失败。"""
    return stage == "push" and "409 exists" in msg and "已存在" in msg


def _resources() -> dict:
    """盘剩余 GB、MemAvailable MB、cgroup 内存用量／上限 MB（读不到的键省略）。"""
    d: dict = {}
    try:
        d["disk_free_gb"] = round(_free_gb(), 1)
    except OSError:
        d["disk_free_gb"] = round(shutil.disk_usage(Path.home()).free / 2**30, 1)
    try:
        for ln in open("/proc/meminfo"):
            if ln.startswith("MemAvailable:"):
                d["mem_avail_mb"] = int(ln.split()[1]) // 1024
                break
    except OSError:
        pass
    for base in ("/sys/fs/cgroup", "/sys/fs/cgroup/memory"):
        try:
            cur = Path(base, "memory.current" if base.endswith("cgroup") else "memory.usage_in_bytes").read_text().strip()
            lim = Path(base, "memory.max" if base.endswith("cgroup") else "memory.limit_in_bytes").read_text().strip()
            d["cg_mem_mb"] = int(cur) // 1048576
            if lim.isdigit() and int(lim) < 2**50:
                d["cg_limit_mb"] = int(lim) // 1048576
            break
        except (OSError, ValueError):
            continue
    return d


def _du(p: Path) -> int:
    if p.is_file() or p.is_symlink():
        return p.lstat().st_size
    return sum(f.lstat().st_size for f in p.rglob("*") if f.is_file() and not f.is_symlink())


def _clean_dotcache(say=print) -> None:
    """`~/.cache` 下的子目录／文件按大小从大到小清，够了就停。跳过符号链接（不跟出去删别处）。"""
    global _ml_ok_at
    if not _DOTCACHE.is_dir() or _DOTCACHE.is_symlink():
        return
    items = []
    for c in _DOTCACHE.iterdir():
        if c.is_symlink():
            continue
        try:
            items.append((_du(c), c))
        except OSError:
            continue
    for size, c in sorted(items, key=lambda t: -t[0]):
        if _free_gb() >= MIN_FREE_GB:
            return
        say(f"磁盘剩余 {_free_gb():.1f} GB，低于 {MIN_FREE_GB:g} GB，清可重下的缓存 {c}（{size / 2**30:.1f} GB）")
        if c.name in ("huggingface", "torch"):
            # 文意 L2 权重在这里：清了要作废 ML 自检的 30 分钟免查，下次领单前重拉，免得这期间的单 ctx_l2 全部 abstain:no_encoder
            _ml_ok_at = 0.0
        if c.is_dir():
            shutil.rmtree(c, ignore_errors=True)
        else:
            c.unlink(missing_ok=True)


def _free_gb() -> float:
    return shutil.disk_usage(HOME).free / 2**30


def _clean_job_dirs() -> None:
    """删本机所有 job 工作目录（每台机同时只一个执行方，不在跑的都是旧的）；checkout-bak 里超过 14 天的备份一并删。"""
    for d in HOME.glob("job*-a*"):
        if d.is_dir():
            shutil.rmtree(d, ignore_errors=True)
    cut = time.time() - 14 * 86400
    for d in (HOME / "checkout-bak").glob("*"):
        try:
            if d.is_dir() and not d.is_symlink() and d.stat().st_mtime < cut:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def _glyph_pin_dbs() -> list[tuple[Path, Path, int]]:
    """本机所有工作区 output/ 下的钉版字形库 ``glyph-g<N>.db``：[(工作区根, 库文件, N)]。
    工作区在 ~/<仓>（仓根即工作区）或 ~/<仓>/<书目录>（旧总仓）。"""
    out = []
    home = Path.home()
    for pat in ("*/output/glyph-g*.db", "*/*/output/glyph-g*.db"):
        for f in home.glob(pat):
            m = re.fullmatch(r"glyph-g(\d+)\.db", f.name)
            if m and f.is_file():
                out.append((f.parent.parent, f, int(m.group(1))))
    return out


#: 空间不够、按册 yaml 清完还不够时，每个工作区只留最近修改的这几个钉版库
GLYPH_DB_KEEP_RECENT = 3


def _prune_glyph_dbs(say=print, keep_recent: int | None = None) -> int:
    """删各工作区里没人用的旧钉版字形库，返回释放的字节数。可重建的缓存（总授权里的「清本地缓存」）。

    缺省：只保留该工作区各册 yaml 当前钉住的版本；其余的，本机有 g<N> 清单（config/glyph-pack/g<N>/manifest.json）
    才删。读不出在用号（读 yaml 出错）的工作区不删。
    ``keep_recent=K``（空间不够时的第二档）：不看 yaml 和本机清单，每个工作区只留最近修改的 K 个。
    钉版库是中心库快照（一个号只写一次）的本地建物，下一张单准备阶段 db pull 后 ``ensure_pins`` 会重建，
    代价是重建的几分钟。领单前才跑，本机同时只一个执行方，没有在跑的单。"""
    from .._cv import core_glyph_pin_load_manifest as load_manifest
    from .._cv import pins_in_use
    found = _glyph_pin_dbs()
    doomed: list[tuple[Path, Path, int, str]] = []
    if keep_recent is not None:
        by_ws: dict[Path, list] = {}
        for ws, f, n in found:
            by_ws.setdefault(ws, []).append((f.stat().st_mtime, ws, f, n))
        for items in by_ws.values():
            items.sort(key=lambda t: t[0], reverse=True)
            doomed += [(ws, f, n, f"只留最近 {keep_recent} 个") for _, ws, f, n in items[keep_recent:]]
    else:
        keep_cache: dict[Path, set[int] | None] = {}
        for ws, f, n in found:
            if ws not in keep_cache:
                try:
                    keep_cache[ws] = set(pins_in_use(ws))
                except Exception:       # noqa: BLE001 —— 算不出来就当都在用
                    keep_cache[ws] = None
            keep = keep_cache[ws]
            if keep is None or n in keep:
                continue
            try:
                if load_manifest(ws, n) is None:
                    continue
            except Exception:           # noqa: BLE001
                continue
            doomed.append((ws, f, n, f"册 yaml 没钉 g{n}"))
    freed = 0
    for ws, f, n, why in doomed:
        size = 0
        for g in (f, f.with_name(f.name + "-wal"), f.with_name(f.name + "-shm")):
            try:
                size += g.stat().st_size
                g.unlink()
            except OSError:
                pass
        if size:
            say(f"清旧字形库 {f}（{size / 2**20:.0f} MB，{why}，可从中心库重建）")
        freed += size
    return freed


#: 领单前空间低于这么多 GB 时，扫掉各工作区里所有册的 cache／products／data_full（缺省 8；0＝不扫）
SWEEP_FREE_GB = float(os.environ.get("GUJI_JOBS_SWEEP_GB") or 10)   # 12-20 由 8 提到 10：cc-C 机跑 roundcheck 时盘余掉到 5.8–6.8G（Ops，#29735/#29778）
#: 扫一遍后（不论清出多少）这么多秒内不再扫；空闲执行方每个轮询周期都过 _disk_gate
SWEEP_COOLDOWN_S = int(os.environ.get("GUJI_JOBS_SWEEP_COOLDOWN_S") or 600)
_sweep_at = 0.0


def _workspace_roots() -> list[Path]:
    """本机各工作区根（有 `.central.json` 标记）：~/<仓> 或 ~/<仓>/<书目录>。"""
    home = Path.home()
    out: list[Path] = []
    for pat in ("*/.central.json", "*/*/.central.json"):
        out += [f.parent for f in home.glob(pat) if f.is_file()]
    return out


def _sweep_book_dirs(say=print) -> int:
    """领单前把各工作区里所有册的 cache/<册>、products/<册>、data_full/<册> 清掉，返回释放的字节数。

    本机同时只一个执行方，领单前没有在跑的单；这些目录都可重建（派生图、从中心库 fetch 的副本、`guji source pull` 的原图），
    只有同册连续两单时多花一次重建。成功存包后只清了那一册；失联、失败的单和更早的册会一直残留，这里补上。
    只删「册号」命名的子目录（册号取自数据目录里 books/<册>.yaml），`cache/_judge` 这类非册号目录不动。"""
    freed = 0
    data_home = Path(os.environ.get("GUJI_DATA_HOME") or (Path.home() / ".guji-data"))
    for ws in _workspace_roots():
        try:
            wsid = json.loads((ws / ".central.json").read_text(encoding="utf-8")).get("ws")
        except (OSError, ValueError):
            continue
        if not wsid or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", str(wsid)):
            continue
        books = {y.stem for y in data_home.glob(f"*/{wsid}/books/*.yaml")}
        for rel in ("cache", "products", "data_full"):
            base = (ws / rel).resolve()
            if not base.is_dir():
                continue
            for d in base.iterdir():
                if d.name not in books or d.is_symlink() or not d.is_dir() or d.resolve().parent != base:
                    continue
                size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file() and not f.is_symlink())
                shutil.rmtree(d, ignore_errors=True)
                freed += size
                if size:
                    say(f"清 {rel}/{d.name}（{size / 2**20:.0f} MB，可重建）")
    return freed





def drop_legacy_cache_vols(root: Path) -> int:
    """0.8.127 前缓存按册号直接放在 guji-jobs-cache/<册>/；现在在 guji-jobs-cache/<书 ID>/<册>/，旧目录不再读，白占盘。
    只删名字像册号的子目录（纯数字或 vol 加数字），其它（书 ID 目录、_judge 等非册目录）不动。返回删掉几个。"""
    n = 0
    if not root.is_dir() or root.is_symlink():
        return 0
    for d in root.iterdir():
        if d.is_dir() and not d.is_symlink() and re.fullmatch(r"(vol)?\d{1,4}", d.name):
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    return n

from .secrets_age import LAST_NOTE as _sec_note      # 同一个列表对象


def jobs_cache_dir(spec: dict) -> Path:
    """缺省持久缓存目录：~/.cache/guji-jobs-cache/<书 ID>。cv 的字块缓存只按册号分目录（<缓存>/<册>/…），不同书的 001 共用一处会
    被 cv 里按册号直读、不验页戳的几处（铁证、刻例缓存兜底、anchor、rare_panel）读到别的书的字图（12-24 CV0 急件，拦 cv v0.12.21）。
    按书 ID 分一层就不再混书。任务没带书（command／eval）仍用根目录。"""
    base = _DOTCACHE / "guji-jobs-cache"
    try:
        bid = SP.book_id(spec)
    except Exception:  # noqa: BLE001
        bid = None
    d = base / bid if bid and spec.get("book") else base
    exp = _exp_key(spec)
    return d / f"exp-{exp}" if exp and d != base else d


def _exp_key(spec: dict) -> str | None:
    """试跑／实验配置的任务：book_overrides、pin_args、params、glyph_diff、book_code 任一非空，就按它们的哈希分一层独立缓存目录，不和常规单共用该书的缓存（CV0 令「自动、别让人手设」）。
    常规单（这些都空）返回 None，仍用书目录。注：12-25 纳兰词 172:6 脏列图的真因（CV2 查）是列图不读 seg pin、页戳只比字符串不核图字节，修法在 cv 的缓存层，不在这里。"""
    parts = {k: spec.get(k) for k in ("book_overrides", "pin_args", "params", "glyph_diff", "book_code") if spec.get(k)}
    if not parts:
        return None
    return hashlib.sha1(json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:8]

def _uid_leftover_only(ws: Path, data: Path, dirty: list[str]) -> bool:
    """没推的改动全是 feedback/uid/*.jsonl，且这些文件里「库里没有的行」都是执行机跑单自己写的本机账（rerun／ab 的 uid 步
    ``--no-push`` 只入本机、不推中心库，12-24 史記副本 cc-B-33 因此一直报「有没推的改动」）：不算没推。
    真有别人写的、库里没有的行（by 不是 cc- 开头的执行机名），仍判没推。读库失败按没推处理。"""
    if not dirty or not all(re.fullmatch(r"feedback/uid/[^/]+\.jsonl", d) for d in dirty):
        return False
    try:
        from ..char_track import _http_query as Q
        wsid = _ws_id_of(ws)
        for rel in dirty:
            rows = []
            for ln in (Path(data) / rel).read_bytes().splitlines():
                if ln.strip():
                    rows.append(json.loads(ln))
            ids = [r["id"] for r in rows if r.get("id")]
            have: set[str] = set()
            for i in range(0, len(ids), 70):
                ch = ids[i:i + 70]
                have |= {r[0] for r in Q(f"SELECT id FROM uid_ledger WHERE ws=? AND src_path=? AND id IN ({','.join('?' * len(ch))})",
                                         [wsid, rel] + ch)}
            for r in rows:
                if r.get("id") not in have and not str(r.get("by") or "").startswith("cc-"):
                    return False
        return True
    except Exception:  # noqa: BLE001 —— 判不清就按没推
        return False

def _central_unsaved(ws: Path) -> str | None:
    """中心库检出 ``ws`` 有没推回中心库的东西（相对基准的本地改动、glyph.db 没导出的改动）就返回原因；都没有返回 None。
    读不出同步状态或判不清也返回原因（判不清就不删）。"""
    from ..datastore.workcopy import data_dir, fp_same, local_changes, read_state
    try:
        data = data_dir(ws)
        st = read_state(data)
        if st is None:
            try:
                if data.is_dir() and not any(f.is_file() for f in data.rglob("*")):
                    return None               # 空目录：没有任何东西可丢（12-24 cc-B-26 993dm79nup），直接可清
            except OSError:
                pass
            return "没有同步状态，判不清"
        dirty = local_changes(ws, None)
        if dirty and not _uid_leftover_only(ws, data, dirty):
            names = "、".join(dirty[:5]) + (f" 等共 {len(dirty)} 个" if len(dirty) > 5 else "")
            return f"有没推的改动（{names}）"          # 点名是哪些文件（12-28：同一份副本 0.8.203 报有、0.8.204 清了，当时日志没写是什么）
        db = ws / "output" / "glyph.db"
        if db.exists():
            from ..ops.central_glyph import glyph_hooks
            if not fp_same(glyph_hooks(ws).fingerprint(db), st.get("glyph_db_fp")):
                return "glyph.db 有没导出的改动"
    except (Exception, SystemExit) as e:  # noqa: BLE001 —— 判不清就不删
        return f"判不清（{type(e).__name__}: {str(e)[:120]}）"
    return None


#: 书仓检出超过这么多天没被领单／取资源用到，空间紧时可删（能从远端原样重克隆、本机没有未推内容的才删）
REPO_STALE_DAYS = float(os.environ.get("GUJI_JOBS_REPO_STALE_DAYS") or 14)
#: 盘余仍低于门槛时第二轮清书仓检出的年龄下限（天）：只清这么久没用的，仍须没有未推内容
REPO_STALE_DAYS_TIGHT = float(os.environ.get("GUJI_JOBS_REPO_STALE_DAYS_TIGHT") or 2)


def _repo_unsaved(d: Path) -> str | None:
    """书仓检出 ``d`` 本机有没推上去的东西就返回原因；没有返回 None。执行机没有 GitHub 凭据，推不上去，只能不删。
    要求：工作区干净（无改动、无未跟踪文件）、没有只在本地的提交、没有 stash；中心库检出还要 `_central_unsaved` 为空；
    无中心库标记的，连被 .gitignore 忽略的文件也不能有（那可能是没入库的产物）。"""
    def git(*a: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(d), *a], capture_output=True, text=True, timeout=300)
    try:
        r = git("status", "--porcelain")
        if r.returncode != 0:
            return "git status 出错"
        if r.stdout.strip():
            return "有未提交或未跟踪的改动"
        r = git("rev-list", "--branches", "--tags", "--not", "--remotes", "--count")
        if r.returncode != 0 or r.stdout.strip() != "0":
            return "有只在本地的提交"
        if git("stash", "list").stdout.strip():
            return "有 stash"
        if (d / ".central.json").is_file():
            return _central_unsaved(d)
        if any(ln.startswith("!!") for ln in git("status", "--porcelain", "--ignored").stdout.splitlines()):
            return "有被忽略的文件（无中心库标记，判不清是不是没入库的产物）"
    except (OSError, subprocess.SubprocessError) as e:  # noqa: BLE001
        return f"判不清（{type(e).__name__}）"
    return None


def _book_repo_clones() -> list[Path]:
    """本机书仓检出（``~/<仓名>``，origin 指向 WS_REPOS 登记的书仓）。别的仓（manager、cv 等）不碰。"""
    want = {BR.url_of(r).removesuffix(".git").rstrip("/") for r in SP.WS_REPOS.values()}
    out: list[Path] = []
    for d in Path.home().iterdir():
        if d.is_symlink() or not (d / ".git").is_dir():
            continue
        try:
            url = subprocess.run(["git", "-C", str(d), "remote", "get-url", "origin"], capture_output=True,
                                 text=True, timeout=30).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            continue
        if url.removesuffix(".git").rstrip("/") in want:
            out.append(d)
    return out


def _prune_stale_repos(say=print, target_gb: float | None = None, min_days: float | None = None) -> int:
    """空间不够时，按最近使用时间从旧往新删长期不用的书仓检出（``~/<仓名>``），到 ``target_gb`` 为止；返回删了几个。
    只删 ``REPO_STALE_DAYS`` 天以上没用到、且 `_repo_unsaved` 判定没有未推内容的。下一张用到这本书的单准备时会重新浅克隆。
    领单前才跑，本机没有在跑的单，不会删到在用的检出。"""
    target = SWEEP_FREE_GB if target_gb is None else target_gb
    now = time.time()
    cands = []
    for d in _book_repo_clones():
        used = BR.last_used(d)
        if now - used >= (REPO_STALE_DAYS if min_days is None else min_days) * 86400:
            cands.append((used, d))
    n = 0
    for used, d in sorted(cands):
        if _free_gb() >= target:
            break
        why = _repo_unsaved(d)
        if why:
            say(f"书仓检出 {d} 长期不用但不清：{why}")
            continue
        before = _free_gb()
        shutil.rmtree(d, ignore_errors=True)
        n += 1
        say(f"磁盘紧：清长期不用的书仓检出 {d}（{(now - used) / 86400:.0f} 天没用，释放约 {_free_gb() - before:.1f} GB，"
            f"下次用到时重新克隆）")
    return n


#: worker.log 超过这么多 MB 就截掉前面，只留最后 LOG_KEEP_MB（systemd 用 >> 追加写，截断后写入仍接在新文件尾）
LOG_MAX_MB = float(os.environ.get("GUJI_JOBS_LOG_MAX_MB") or 50)
LOG_KEEP_MB = float(os.environ.get("GUJI_JOBS_LOG_KEEP_MB") or 10)


def _rotate_worker_log(say=print) -> int:
    """worker.log 太大就截到最后 LOG_KEEP_MB，返回截掉的字节数。领单前空闲时跑，不在跑单时动。"""
    p = Path.home() / ".guji-jobs" / "worker.log"
    try:
        size = p.stat().st_size
    except OSError:
        return 0
    if size <= LOG_MAX_MB * 2**20:
        return 0
    keep = int(LOG_KEEP_MB * 2**20)
    with p.open("rb") as f:
        f.seek(max(0, size - keep))
        tail = f.read()
    if size > keep:
        i = tail.find(b"\n")            # 从一整行开始，免得开头是半行
        if i >= 0:
            tail = tail[i + 1:]
    with p.open("r+b") as f:
        f.truncate(0)
        f.write(tail)
    say(f"worker.log 超过 {LOG_MAX_MB:g} MB，截掉前面，只留最后约 {LOG_KEEP_MB:g} MB（释放 {(size - len(tail)) / 2**20:.0f} MB）")
    return size - len(tail)


#: 清副本前备份目录保留天数、备份盘余底线（GB，另加备份总大小×2）
PRUNE_BACKUP_DAYS = 7
PRUNE_BACKUP_FLOOR_GB = 2.0
#: 因备份不成而没清副本的说明，心跳备注带上它（看板上才看得到，不只是本机日志）
PRUNE_NOTE: dict = {}          # 工作区名 → 说明（按工作区记，后一个工作区成功不冲掉前一个被拦的）
_BACKUP_DIR_RE = re.compile(r"^\d{8}T\d{6}Z$")


def _backup_dirs_count() -> int:
    root = Path.home() / ".guji-prune-backup"
    try:
        return sum(1 for w in root.iterdir() if w.is_dir() for d in w.iterdir() if d.is_dir() and _BACKUP_DIR_RE.match(d.name))
    except OSError:
        return 0


def _purge_old_backups(say) -> None:
    root = Path.home() / ".guji-prune-backup"
    if not root.is_dir():
        return
    cut = time.time() - PRUNE_BACKUP_DAYS * 86400
    for wsd in root.iterdir():
        for d in (wsd.iterdir() if wsd.is_dir() else []):
            try:
                if d.is_dir() and _BACKUP_DIR_RE.match(d.name) and d.stat().st_mtime < cut:      # 只删时间戳命名的备份目录，别的不碰
                    shutil.rmtree(d, ignore_errors=True)
                    say(f"清掉超过 {PRUNE_BACKUP_DAYS} 天的清副本备份 {d}")
            except OSError:
                pass


def _sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def _backup_leftover(ws: Path, data: Path, say) -> bool:
    """清副本前最后一道：``_central_unsaved`` 判「没有未推改动」时仍可能有被放行的本机文件（执行机自己写的 uid 账行）。
    这里把相对基准不一致的文件逐个列进日志、原样备份到 ``~/.guji-prune-backup/<工作区>/<时刻>/``（保留 7 天），
    备份前核盘余（备份总大小×2＋底线）、备份后逐个比 sha，任何一步不成就删残片、返回 False（不清），并写进心跳备注。
    没有不一致的文件返回 True。"""
    from ..datastore.workcopy import local_changes
    try:
        dirty = local_changes(ws, None)
    except (Exception, SystemExit) as e:  # noqa: BLE001 —— 看不清就不清
        say(f"中心库副本 {data} 不清：清前核对不一致文件出错（{type(e).__name__}: {str(e)[:100]}）")
        PRUNE_NOTE[Path(ws).name] = f"清副本被拦：{Path(ws).name} 核对不一致文件出错"
        return False
    if not dirty:
        PRUNE_NOTE.pop(Path(ws).name, None)
        return True
    files = [Path(data) / rel for rel in dirty]
    total = sum(f.stat().st_size for f in files if f.is_file())
    need = total * 2 / 2**30 + PRUNE_BACKUP_FLOOR_GB
    free = _free_gb()
    if free < need:
        say(f"中心库副本 {data} 不清：{len(dirty)} 个文件与基准不一致（共 {total} 字节），盘余 {free:.1f} GB 不够备份（需要 {need:.1f} GB）：{'、'.join(dirty[:10])}")
        PRUNE_NOTE[Path(ws).name] = f"清副本被拦：盘余 {free:.1f} GB 不够备份 {Path(ws).name} 的 {len(dirty)} 个文件（{total} 字节），盘会一直满，请人看"
        return False
    dst = Path.home() / ".guji-prune-backup" / Path(ws).name / time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    try:
        for rel, src in zip(dirty, files):
            if src.is_file():
                (dst / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst / rel)
        for rel, src in zip(dirty, files):
            if src.is_file() and _sha_file(src) != _sha_file(dst / rel):
                raise OSError(f"备份后 sha 不等：{rel}")
    except OSError as e:
        shutil.rmtree(dst, ignore_errors=True)
        say(f"中心库副本 {data} 不清：{len(dirty)} 个文件与基准不一致，备份失败，已删残片（{e}）")
        PRUNE_NOTE[Path(ws).name] = f"清副本被拦：{Path(ws).name} 备份失败（{str(e)[:80]}）"
        return False
    expire = time.strftime("%Y-%m-%d", time.gmtime(time.time() + PRUNE_BACKUP_DAYS * 86400))
    PRUNE_NOTE[Path(ws).name] = f"清副本已备份 {Path(ws).name}：{len(dirty)} 个文件 {total} 字节，{expire} 后自动删"
    say(f"中心库副本 {data}：清前有 {len(dirty)} 个文件与基准不一致（视为执行机本机账行，已放行），共 {total} 字节，已备份并核对 sha 一致：{dst}（保留 {PRUNE_BACKUP_DAYS} 天）：{'、'.join(dirty[:10])}{' 等' if len(dirty) > 10 else ''}")
    return True


#: 副本根目录下的两个本机小文件（点开头，不归中心库管、不进清单）：单子结束时间、副本大小缓存
REPLICA_USED = ".replica-used"
REPLICA_SIZE = ".replica-size.json"


def _replica_state_at(data: Path) -> str | None:
    from ..datastore.workcopy import read_state
    try:
        at = (read_state(data) or {}).get("at")
    except (Exception, SystemExit):  # noqa: BLE001
        return None
    return str(at) if at else None


def _replica_last_used(data: Path) -> float:
    """中心库副本最近一次用到的时刻：状态文件的 ``at``（拉取／推送）与单子结束时记的 ``REPLICA_USED`` 取晚者
    （同机连跑跳过拉库的单不刷新 ``at``）；都没有退回目录 mtime。不只看目录 mtime：清副本前算清单会改写目录里的
    sha 缓存，查过一遍的旧副本会显得像刚用过。"""
    from datetime import datetime
    got: list[float] = []
    at = _replica_state_at(data)
    if at:
        try:
            got.append(datetime.fromisoformat(at).timestamp())
        except ValueError:
            pass
    try:
        got.append((data / REPLICA_USED).stat().st_mtime)
    except OSError:
        pass
    return max(got) if got else data.stat().st_mtime


def _replica_touch(data: Path) -> None:
    """记下这份副本刚被一张单用过。没有同步状态的不写（写了空目录就不再算空目录，永远清不掉）。"""
    if _replica_state_at(data) is None:
        return
    try:
        (data / REPLICA_USED).touch()
    except OSError:
        pass


def _replica_bytes(ws: Path, data: Path) -> int:
    """一份副本清掉能腾出的字节数：数据目录＋工作区的 glyph.db。数据目录大小按状态 ``at`` 缓存，没拉没推不重扫。"""
    at = _replica_state_at(data)
    cache = data / REPLICA_SIZE
    n = None
    try:
        got = json.loads(cache.read_text(encoding="utf-8"))
        if at and got.get("at") == at:
            n = int(got["bytes"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    if n is None:
        n = sum(f.stat().st_size for f in data.rglob("*") if f.is_file() and not f.is_symlink())
        if at:
            try:
                cache.write_text(json.dumps({"at": at, "bytes": n}), encoding="utf-8")
            except OSError:
                pass
    db = Path(ws) / "output" / "glyph.db"
    return n + (db.stat().st_size if db.exists() else 0)


def _replicas() -> list[tuple[float, Path, Path]]:
    """本机中心库副本：(最近用到的时刻, 工作区, 数据目录)。"""
    from ..datastore.workcopy import data_dir
    out = []
    for ws in _workspace_roots():
        try:
            data = data_dir(ws)
        except SystemExit:
            continue
        if data.is_dir():
            out.append((_replica_last_used(data), ws, data))
    return out


def _replica_floor(cands: list) -> float:
    """超过 ``DATA_HOME_ALWAYS`` 份时要留的盘余（GB）：清扫线＋本机最大一份副本（下一单换书整拉一份后仍在清扫线以上）。"""
    return SWEEP_FREE_GB + max((_replica_bytes(c[1], c[2]) for c in cands), default=0) / 2**30


def _replica_report() -> tuple[str, dict] | None:
    """单子收尾前记一笔本机副本现状（份数、各多大、盘余、下限），看保留策略的效果用；清副本在收尾之后，那时写不进任务库。"""
    cands = _replicas()
    if not cands:
        return None
    sizes = {Path(c[1]).name: round(_replica_bytes(c[1], c[2]) / 2**30, 2) for c in cands}
    free, floor = round(_free_gb(), 1), round(_replica_floor(cands), 1)
    msg = (f"中心库本机副本 {len(sizes)} 份（{'，'.join(f'{k} {v:.1f} GB' for k, v in sizes.items())}），"
           f"盘余 {free:.1f} GB，上限 {DATA_HOME_KEEP}，下限 {floor:.1f} GB")
    return msg, {"replicas": {"sizes_gb": sizes, "free_gb": free, "keep": DATA_HOME_KEEP, "floor_gb": floor}}


def _prune_data_home(say=print, target_gb: float | None = None, keep_recent: int | None = None, protect: Path | None = None) -> int:
    """盘不够时删本机工作区在 ``$GUJI_DATA_HOME/<分支>/<工作区>`` 的中心库副本（执行机上常 4–14 GB），返回删了几个。

    只删**能从中心库原样拉回**的：相对上次拉取／推送的基准没有本地改动（`local_changes`），且工作区 glyph.db
    没有未导出的改动（指纹等于状态里记的）。有改动的、读不出状态的、本机找不到对应工作区的一律不动。
    按副本最近一次拉取／推送从旧到新删，到 `target_gb` 为止；同时删该工作区的 glyph.db（派生的，下次 `db pull` 重建）。
    下一张这本书的单在准备阶段 `guji db pull` 会整份拉回（多花几分钟）。#18391 起执行机连着盘满。

    ``keep_recent``（单子结束后调，用户 12-22）：最多留最近用到的 N 份（``protect`` 那份工作区一定留），其余照上面的规矩删——
    有没推改动的、判不清的不删，并在日志里点名报出来。N 大于 ``DATA_HOME_ALWAYS`` 时，多出来的那几份只在盘余不低于
    下限（``SWEEP_FREE_GB``＋本机最大一份副本的大小：下一单换书整拉一份后仍在清扫线以上）时才留，不够就从最久没用的清起。"""
    target = SWEEP_FREE_GB if target_gb is None else target_gb
    _purge_old_backups(say)
    if protect is not None:                      # 单子结束后调的：本单这份记为刚用过
        for c in _replicas():
            if Path(c[1]) == Path(protect):
                _replica_touch(c[2])
    cands = _replicas()
    n = 0
    order = sorted(cands, key=lambda c: c[0])
    extra_ids: set[int] = set()                  # 留在 N 份以内、但盘紧时可清的
    floor = 0.0
    if keep_recent is not None:
        newest = sorted(order, key=lambda c: c[0], reverse=True)
        keep = max(keep_recent, 0)
        keep_ids = {id(c) for c in newest[:min(keep, DATA_HOME_ALWAYS)]}
        extra_ids = {id(c) for c in newest[:keep]} - keep_ids
        if extra_ids:
            floor = _replica_floor(cands)
        order = [c for c in order if id(c) not in keep_ids and not (protect is not None and Path(c[1]) == Path(protect))]
    for c in order:
        _, ws, data = c
        if keep_recent is None and _free_gb() >= target:
            break
        if id(c) in extra_ids and _free_gb() >= floor:
            continue
        why = _central_unsaved(ws)
        if why:
            say(f"中心库副本 {data} 不清：{why}")
            PRUNE_NOTE.pop(Path(ws).name, None)          # 不是备份的事（有真未推改动），已在日志里点名
            continue
        if _backup_leftover(ws, data, say) is False:
            continue
        size = sum(f.stat().st_size for f in data.rglob("*") if f.is_file() and not f.is_symlink())
        shutil.rmtree(data, ignore_errors=True)
        db = ws / "output" / "glyph.db"
        if db.exists():
            size += db.stat().st_size
            db.unlink()
        n += 1
        say(f"{'清' if keep_recent is not None else '磁盘不够：清'}中心库本机副本 {data}（{size / 2**30:.1f} GB，没有本地改动，下次 db pull 拉回）")
    if extra_ids:
        left = sum(1 for c in cands if c[2].is_dir())
        say(f"中心库本机副本留 {left} 份（上限 {keep_recent}），盘余 {_free_gb():.1f} GB，下限 {floor:.1f} GB")
    return n


def _clean_cold(say, lookup) -> None:
    """临时目录 /tmp/guji-cold-* 等：没进程在用、对应单不在排队／在跑就清（不分成败、不看有没有标记）；盘紧(<15 GiB)再清默认持久缓存（可重建）。"""
    from . import cold_dirs
    try:
        cold_dirs.sweep_all(say, lookup)         # 所有不在用的 guji-cold-*（含没标记的旧目录）和登记过的临时目录，不分单状态
        if _free_gb() < cold_dirs.PRESSURE_GB:
            p = _DOTCACHE / "guji-jobs-cache"
            if p.is_dir() and not p.is_symlink():
                say(f"磁盘剩余 {_free_gb():.1f} GiB，低于 {cold_dirs.PRESSURE_GB:g}，清默认持久缓存 {p}（派生特征，可重建）")
                shutil.rmtree(p, ignore_errors=True)
    except Exception as e:  # noqa: BLE001 —— 清缓存失败不碍领单
        say(f"清冷启动缓存出错（忽略）：{e}")


_cold_lookup: list = [None]      # work() 每轮放进来的 单号→job 行 查询（测试里不设＝不清冷启动缓存）


def _disk_gate(say=print) -> str | None:
    """领单前查剩余空间：先清旧的 job 目录和没人钉的旧字形库；还不够依次清 uv、guji-data、bench-cache 缓存，再清 ~/.cache 其余
    可重下的（大的先）；都清了还不够就返回原因（不领单）。"""
    _clean_job_dirs()
    _clean_kept_artifacts(say)
    _clean_cold(say, _cold_lookup[0])
    try:
        _rotate_worker_log(say)
    except OSError as e:        # noqa: BLE001 —— 截日志失败不碍领单
        say(f"截 worker.log 出错（忽略）：{e}")
    try:
        _prune_glyph_dbs(say)
        if _free_gb() < MIN_FREE_GB:        # 册 yaml 钉的版本多（殿本各册钉号不一），上面清不够：只留最近用的几个
            _prune_glyph_dbs(say, keep_recent=GLYPH_DB_KEEP_RECENT)
    except Exception as e:      # noqa: BLE001 —— 清缓存失败不碍领单
        say(f"清旧字形库出错（忽略）：{e}")
    global _sweep_at
    if (SWEEP_FREE_GB and _free_gb() < SWEEP_FREE_GB and os.environ.get("GUJI_JOBS_KEEP_ARTIFACTS") != "1"
            and time.time() - _sweep_at >= SWEEP_COOLDOWN_S):
        # 冷却：空闲执行方每个轮询周期都过这里，清不出空间（剩 7.9G、没有可清的册目录）时不能每次都重扫一遍、每次都打日志
        _sweep_at = time.time()
        try:
            before = _free_gb()
            freed = _sweep_book_dirs(say)
            if freed:
                say(f"磁盘剩余 {before:.1f} GB，低于 {SWEEP_FREE_GB:g} GB，已清各册 cache／products／data_full，释放 {freed / 2**20:.0f} MB")
            else:
                say(f"磁盘剩余 {before:.1f} GB，低于 {SWEEP_FREE_GB:g} GB，但各册目录里没有可清的；{SWEEP_COOLDOWN_S // 60} 分钟内不再重扫"
                    f"（高于 {MIN_FREE_GB:g} GB 照常领单）")
        except Exception as e:  # noqa: BLE001
            say(f"清各册目录出错（忽略）：{e}")
        if _free_gb() < SWEEP_FREE_GB:
            try:
                _prune_stale_repos(say, SWEEP_FREE_GB)      # 长期不用、无未推内容的书仓检出：可重克隆，先于 bench 缓存清
                if _free_gb() < SWEEP_FREE_GB:              # 还不够：放宽到 2 天没用的（别的书的检出，下次用到再浅克隆）
                    _prune_stale_repos(say, SWEEP_FREE_GB, min_days=REPO_STALE_DAYS_TIGHT)
            except Exception as e:  # noqa: BLE001
                say(f"清长期不用的书仓检出出错（忽略）：{e}")
        if _free_gb() < SWEEP_FREE_GB:
            bc = _CACHES[-1]                    # bench-cache：全是能重取的资源，比中心库副本先清
            if bc.exists():
                say(f"磁盘剩余 {_free_gb():.1f} GB，低于 {SWEEP_FREE_GB:g} GB，清 {bc}")
                shutil.rmtree(bc, ignore_errors=True)
        if _free_gb() < SWEEP_FREE_GB:
            try:
                _prune_data_home(say, SWEEP_FREE_GB)
            except Exception as e:  # noqa: BLE001
                say(f"清中心库本机副本出错（忽略）：{e}")
    for cache in _CACHES:
        if _free_gb() >= MIN_FREE_GB:
            return None
        if cache.exists():
            say(f"磁盘剩余 {_free_gb():.1f} GB，低于 {MIN_FREE_GB:g} GB，清缓存 {cache}")
            shutil.rmtree(cache, ignore_errors=True)
    if _free_gb() < MIN_FREE_GB:
        try:
            _clean_dotcache(say)
        except Exception as e:  # noqa: BLE001 —— 清缓存失败不碍判断
            say(f"清 ~/.cache 出错（忽略）：{e}")
    free = _free_gb()
    if free >= MIN_FREE_GB:
        return None
    # 口径同 `df -h ~` 的「可用」（statvfs f_bavail，GiB），不是 du 估算；空闲时每轮重查，回到门槛以上就自动领单
    return (f"磁盘剩余 {free:.1f} GB（{HOME} 所在盘，同 df 可用），低于 {MIN_FREE_GB:g} GB"
            f"（已清 job 目录和缓存，仍不够），不领单；每轮重查，请扩盘或清盘")


#: 单子收尾时盘余低于它，就清 bench-cache（能重取的资源缓存）：rerun／ab 单平时不碰它，几单下来占 12–16 GB，
#: 不清余量就掉到领单门槛附近（EXE1 12-27：cc-B-13／31／50／54 手清后 13–15 GB → 29–31 GB）。常数，不设开关。
BENCH_CACHE_LOW_FREE_GB = 15.0      # 仅用于日志对照：收尾清理不再看盘余（用户规矩：跑完一单清掉大部分内容）
BENCH_CACHE_KEEP_GB = 3.0           # 收尾后 bench-cache 最多留这么多（最近用过的，同书同册下一单大概率还要用）
BENCH_CACHE_KEEP_FAILED_H = 24          # 本机上次有单失败后这么多小时内留着现场（查因用）
_BENCH_FAILED_MARK = ".failed-at"


def _bench_cache_mark_failed() -> None:
    root = _bench_cache_root()
    try:
        root.mkdir(parents=True, exist_ok=True)
        (root / _BENCH_FAILED_MARK).write_text(str(int(time.time())), encoding="utf-8")
    except OSError:
        pass


def _other_run_ones(own_id: int | None) -> list[int]:
    """本机上除 ``own_id`` 外还活着的 run-one 单号（HOME/run-one-<号>.pid；进程在且命令行含 run-one 才算）。读不出就当有（-1）。"""
    out: list[int] = []
    try:
        for f in HOME.glob("run-one-*.pid"):
            try:
                jid = int(f.stem.split("-")[-1])
                pid = int(f.read_text().strip())
            except (OSError, ValueError):
                continue
            if jid == own_id:
                continue
            try:
                cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
            except OSError:
                continue
            if "run-one" in cmd and str(jid) in cmd:
                out.append(jid)
    except Exception:  # noqa: BLE001
        return [-1]
    return out


def _clean_bench_cache_low(say, own_id: int | None = None, *, busy=None) -> int:
    """单子收尾时把 bench-cache 清到 BENCH_CACHE_KEEP_GB 以内（只留最近用过的几项），不看盘余——用户规矩：跑完一单就清掉大部分内容
    （12-28 cc-B-47 留 13 GB、cc-B-27 留 10 GB：旧版只在盘余 < 15 GB 才清，收尾时盘早已回升，条件永远碰不到）。返回释放字节数。
    不清的情况：本机还有别的 run-one 在跑（可能正在用）；本机 24 小时内有单失败（现场留着）；bench 的中间目录 work/ 不动
    （那里是 bench 单自己的未收尾内容，由 bench 单收尾时清）。只动 bench-cache，不碰产物包、feedback、output 和工作区。
    清了多少都写进日志（含留下多少）。"""
    root = _bench_cache_root()
    if not root.is_dir() or root.is_symlink():
        return 0
    free = _free_gb()
    if busy is None:
        busy = _other_run_ones(own_id)
    if busy:
        say(f"盘余 {free:.1f} GB，本机还有别的单在跑（{busy}），不清 bench-cache")
        return 0
    try:
        age_h = (time.time() - (root / _BENCH_FAILED_MARK).stat().st_mtime) / 3600
    except OSError:
        age_h = None
    if age_h is not None and age_h < BENCH_CACHE_KEEP_FAILED_H:
        say(f"盘余 {free:.1f} GB，本机 {age_h:.1f} 小时前有单失败，现场留 {BENCH_CACHE_KEEP_FAILED_H} 小时，不清 bench-cache")
        return 0
    items = []
    for child in root.iterdir():
        if child.name in ("work", _BENCH_FAILED_MARK) or child.is_symlink():
            continue
        try:
            items.append((child.stat().st_mtime, child, _du(child) if child.is_dir() else child.stat().st_size))
        except OSError:
            continue
    items.sort(key=lambda t: t[0], reverse=True)        # 最近用过的在前，先留
    cap = int(BENCH_CACHE_KEEP_GB * 2**30)
    kept = 0
    freed = 0
    for _mt, child, sz in items:
        if kept + sz <= cap:
            kept += sz
            continue
        shutil.rmtree(child, ignore_errors=True) if child.is_dir() else child.unlink(missing_ok=True)
        freed += sz
    say(f"收尾清 bench-cache：释放 {freed / 2**20:.0f} MB，留 {kept / 2**20:.0f} MB（上限 {BENCH_CACHE_KEEP_GB:g} GB），盘余 {_free_gb():.1f} GB")
    return freed


def _preflight() -> tuple[list[str], str] | None:
    """执行方领单前自检：返回 (读不了的书 ID 列表, 说明)，None 是都齐。通过后 10 分钟内不再查。

    缺省书（四库总目）的工作区仓是私仓，会话没挂（add_repo）时 git 要账号，那部书的单会在准备阶段失败。
    只把那部书的单挡在领单之外（`claim(skip_books=…)`），别的书（全唐文、脉经等公开仓）照领；
    以前这里整机不领单，w2-2/4/15 因此空转 11 小时（2026-12-06 MJ 报）。已克隆过的（~/<仓名> 在）不查。
    挂上之后不用重启执行方，下一轮轮询自动开始领单。
    """
    global _preflight_ok_at
    repos = [WORKSPACE_REPO]
    if time.time() - _preflight_ok_at < 600 or any((Path.home() / r.rsplit("/", 1)[-1] / ".git").is_dir() for r in repos):
        return None
    err = None
    for repo in repos:
        try:
            r = subprocess.run(["git", "ls-remote", "-q", repo, "HEAD"], capture_output=True, text=True,
                               timeout=60, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        except (OSError, subprocess.SubprocessError) as e:
            err = err or f"读不了 {repo.split('github.com/')[-1]}（{e}）"
            continue
        if not r.returncode:
            _preflight_ok_at = time.time()
            return None
    return [SP.book_id({})], err or f"本会话读不了 {WORKSPACE_REPO.split('github.com/')[-1]} 私仓（请在会话里 add_repo）"


# 文意 L2/L3 要的重依赖和 SIKU-BERT 权重（pyproject 的 torch／llm extra）。缺了管线不报错、只会让 ctx_l2／ctx_llm 全部弃权
# （abstain:no_encoder／no_api_key），待审单就偏多（2026-11-01 史記 02 册：835 条变 1181 条）。所以执行方领单前就查，缺了先补，补不上就不领单。
from .._cv import CTX_ENCODER   # (模型名, 钉住的 revision)；R2 镜像见 packs.fetch_hf_model
_ML_PKGS = ("torch", "transformers", "anthropic", "zstandard", "onnxruntime", "scikit-learn")   # zstandard：bench 解按步冻结包（cv #2379）
# onnxruntime：cv 3f glyph_ocr 外部单字 OCR（cv #2614，缺省关，全唐文 12-04 要开）。册配置开了却没装，cv 起跑预检拒跑、单白白失败；
# 所以执行方领单前一并补装（模型文件 glyph_ocr_unicode 由 pipeline 起跑前按 cv 模型表自动从 R2 取，不用这里管）
# scikit-learn 钉版本：影子模型（HistGradientBoosting 等）是 1.9.1 训练的，装 1.10.0 会 ShadowModelError 整册 char_decide 全败
# （12-10 SGW #23625 在 cc-B-33 176/176 页败）。自检发现版本不符就重装钉版本；GUJI_JOBS_SKLEARN_PIN 可改，设成空串＝不钉。
SKLEARN_PIN = os.environ.get("GUJI_JOBS_SKLEARN_PIN", "1.9.1")
TORCH_PIN = os.environ.get("GUJI_JOBS_TORCH_PIN", "2.15.0")   # 缺 torch 时补装的版本（01-01 执行机统一 2.15.0+cpu）


def _ml_versions() -> str:
    """管线 venv 里 torch／transformers 的版本，如「torch=2.15.0+cpu transformers=5.27.1」；查不到回空串。
    读包元数据、不 import torch（同 `_ml_probe_src`）。"""
    py = str(VENV / "bin" / "python")
    src = ("from importlib import metadata as m\n"
           "for p in ('torch','transformers'):\n"
           "    try: print(f'{p}={m.version(p)}')\n"
           "    except Exception: print(f'{p}=-')\n")
    rc, out = _run_bounded([py, "-c", src], 30)
    return " ".join(out.split()) if rc == 0 else ""
_ML_IMPORT = {"scikit-learn": "sklearn"}      # 包名（pip／元数据）与 import 名不同的：find_spec 要用 import 名，版本才用包名（0.8.0 用 find_spec("scikit-learn") 永远判缺，每轮重装）
_ml_ok_at = 0.0
_ml_caps = ""                                 # 上次自检通过时的能力串，如「ml:torch2.5.1,tf4.46.3,ort1.20.1,enc:bb25260d」；没跑过／跳过为空
_ctx_env: dict[str, str] = {}                 # 自检得出、要加进每个单子进程的环境变量（见 _encoder_gate）
_ml_fail: tuple[float, str] | None = None     # (时间, 原因)：失败后 10 分钟内不再重试，直接复用这条原因，免得每个轮询周期都重跑安装
ML_INSTALL_TIMEOUT_S = 600
ML_RETRY_S = 600


ENCODER_FAIL_MARKS = ("EncoderUnavailable", "GUJI_CV_L2_STRICT 已开", "文意 L2 编码器不可用", "Cannot use weights_only=True")


def _is_encoder_failure(text: str) -> bool:
    return any(m in text for m in ENCODER_FAIL_MARKS)


def _forget_ml_ok() -> None:
    """让下一轮领单前自检重新探测（清掉 30 分钟通过缓存和失败退避）。"""
    global _ml_ok_at, _ml_fail
    _ml_ok_at, _ml_fail = 0.0, None


def _ml_probe_src() -> str:
    """管线 venv 里跑的探测脚本：缺的只印包名，有的印「包名=版本」（读包元数据，不 import torch）。"""
    return ("import importlib.util as u,importlib.metadata as md\n"
            "def v(m):\n try: return md.version(m) or '?'\n except Exception: return '?'\n"
            "I=%r\n"
            "print(' '.join(m if u.find_spec(I.get(m, m)) is None else m+'='+v(m) for m in %r))" % (_ML_IMPORT, _ML_PKGS))


def _run_bounded(cmd: list[str], timeout: int, env: dict | None = None) -> tuple[int, str]:
    """跑子进程，超时就连整个进程组一起杀（uv 会拉子进程），返回 (rc, 输出末尾)。超时 rc＝-9。"""
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             start_new_session=True, env={**os.environ, **(env or {})})
    except OSError as e:
        return 127, str(e)
    try:
        out, _ = p.communicate(timeout=timeout)
        return p.returncode, (out or "").strip()[-300:]
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        out, _ = p.communicate()
        return -9, f"超过 {timeout} 秒被杀；" + (out or "").strip()[-200:]


def _find_uv() -> str | None:
    return shutil.which("uv") or next((str(x) for x in (Path.home() / ".local/bin/uv", Path("/usr/local/bin/uv")) if x.exists()), None)


def _encoder_probe_src(name: str, rev: str, fix: bool) -> str:
    """管线 venv 里试构造文意 L2 编码器（`open_guji_cv.groups.ctx_l2.Encoder`，ctx_l2 实际用的就是它）。
    印最后一行：SKIP（这版 cv 没有该模块，不算失败）／OK／OK_DIR <目录>（fix 时：官方权重加载失败，改用 R2 safetensors 分片目录才行）／FAIL <原因>。
    背景（12-22 CV0）：官方仓只有旧 .bin，torch≥2.6 默认 weights_only 读不了，ctx_l2 会整批悄悄弃权 abstain:no_encoder，
    弃权后「否决放行」的通道也不起作用，文意组里本该拦的字可能被放；HF 缓存里有权重不等于能加载，所以自检要真构造一次。"""
    return (
        "import sys\n"
        "try:\n"
        " from open_guji_cv.groups import ctx_l2 as M\n"
        "except Exception:\n"
        " print('SKIP'); sys.exit(0)\n"
        "NAME, REV, FIX = %r, %r, %r\n"
        "def t(d=None):\n"
        " try:\n"
        "  M.Encoder(NAME, REV, local_dir=d) if d else M.Encoder(NAME, REV)\n"
        "  return None\n"
        " except Exception as e:\n"
        "  return type(e).__name__ + ': ' + ' '.join(str(e).split())[:160]\n"
        "e = t()\n"
        "if e is None:\n"
        " if FIX:\n"
        "  try:\n"
        "   from open_guji_cv.clustering import ctx_fill\n"
        "   d = ctx_fill._local_dir()\n"
        "   if d and t(str(d)) is None:\n"
        "    print('OK_DIR ' + str(d)); sys.exit(0)\n"
        "  except Exception:\n"
        "   pass\n"
        " print('OK'); sys.exit(0)\n"
        "if FIX:\n"
        " d = None\n"
        " try:\n"
        "  from open_guji_cv.clustering import ctx_fill\n"
        "  d = ctx_fill._local_dir()\n"
        " except Exception as x:\n"
        "  e += ' | 取分片失败 ' + type(x).__name__ + ': ' + ' '.join(str(x).split())[:80]\n"
        " if not d and ' | 取分片失败' not in e:\n"
        "  e += ' | 无分片'\n"
        " if d:\n"
        "  e2 = t(str(d))\n"
        "  if e2 is None:\n"
        "   print('OK_DIR ' + str(d)); sys.exit(0)\n"
        "  e += ' | 分片也不行 ' + e2\n"
        "print('FAIL ' + e)\n" % (name, rev, fix))


def _encoder_gate(py: str, say, tok: str | None) -> str:
    """试构造文意 L2 编码器，补好／记下要传给单子进程的环境变量。返回能力串后缀（空＝没问题或这版 cv 没有该模块）。
    官方权重加载不了但 R2 分片可以：自动设 GUJI_CTX_ENCODER_DIR（权重逐位相同，不改判定）；
    都不行：设 GUJI_CV_L2_STRICT=1——用到文意 L2 的书整步报错而不是悄悄弃权（可能误放），不用 L2 的书不受影响。
    永不挡领单。"""
    global _ctx_env
    name, rev = CTX_ENCODER
    env = {"GUJI_DATA_TOKEN": tok} if tok else {}
    if os.environ.get("GUJI_CTX_ENCODER_DIR"):
        env["GUJI_CTX_ENCODER_DIR"] = os.environ["GUJI_CTX_ENCODER_DIR"]
    rc, out = _run_bounded([py, "-c", _encoder_probe_src(name, rev, True)], ML_INSTALL_TIMEOUT_S, env)
    last = (out.strip().splitlines() or [""])[-1]
    if rc == 0 and last.startswith("FAIL ") and "无分片" in last:
        # 本机没有 models/ctx_siku_v1 的 safetensors 分片（cc-C-16／cc-C-20 12-22 实测：第一版只会「取」不会「下」）：
        # 按 cv 自带模型表补一次（不带 -w），再试
        guji = VENV / "bin" / "guji"
        if guji.exists():
            rc2, out2 = _run_bounded([str(guji), "model", "fetch"], ML_INSTALL_TIMEOUT_S, env)
            say(f"补 ctx_siku 分片 `guji model fetch`：rc {rc2} {out2[-120:]}")
            rc, out = _run_bounded([py, "-c", _encoder_probe_src(name, rev, True)], ML_INSTALL_TIMEOUT_S, env)
            last = (out.strip().splitlines() or [""])[-1]
    if rc == 0 and last in ("OK", "SKIP"):
        _ctx_env = {}
        return ""
    if rc == 0 and last.startswith("OK_DIR "):
        d = last[len("OK_DIR "):].strip()
        _ctx_env = {"GUJI_CTX_ENCODER_DIR": d}
        say(f"文意 L2 编码器官方权重加载不了，已改用 R2 分片目录 {d}（GUJI_CTX_ENCODER_DIR 随单传给 pipeline）")
        return "+dir"
    _ctx_env = {"GUJI_CV_L2_STRICT": "1"}
    why = last[len("FAIL "):] if last.startswith("FAIL ") else f"rc {rc} {out[-160:]}"
    say(f"文意 L2 编码器加载不了：{why}；用到 L2 的单会报错（GUJI_CV_L2_STRICT=1），不再悄悄弃权")
    return "!noload"


def _ml_env_gate(say=print) -> str | None:
    """领单前查管线 venv 里的 torch／transformers／anthropic／zstandard／onnxruntime 和 SIKU-BERT 权重；缺依赖就 uv pip install，权重就预拉进 HF 缓存。
    返回缺什么（None 是都齐）；通过后 30 分钟内不再查。失败不挂住：每步都有超时（超时杀整个进程组），
    失败原因返回给调用方（写进 workers 的 note），10 分钟后再试。测试里直接 monkeypatch 本函数。"""
    global _ml_ok_at, _ml_fail, _ml_caps
    from ..retired_env import reject as _reject_env
    _reject_env("GUJI_JOBS_SKIP_ML_CHECK", "（已删）测试里 monkeypatch _ml_env_gate／_font_gate；执行机上不要设")
    if time.time() - _ml_ok_at < 1800:
        return None
    if _ml_fail and time.time() - _ml_fail[0] < ML_RETRY_S:
        return _ml_fail[1]

    def fail(msg: str) -> str:
        global _ml_fail
        _ml_fail = (time.time(), msg)
        say(f"ML 环境自检未过（{ML_RETRY_S // 60} 分钟后重试）：{msg}")
        return msg

    py = str(VENV / "bin" / "python")
    # 缺的只印名字，有的印「名=版本」（读包元数据，不 import torch）；版本进能力串
    probe = _ml_probe_src()
    rc, out = _run_bounded([py, "-c", probe], 60)
    if rc:
        return fail(f"管线 venv 的 python 跑不了（{VENV}）：{out}")
    vers = dict(t.split("=", 1) for t in out.split() if "=" in t)
    miss = [t for t in out.split() if "=" not in t]
    if SKLEARN_PIN and "scikit-learn" not in miss and vers.get("scikit-learn") != SKLEARN_PIN:
        say(f"scikit-learn 版本 {vers.get('scikit-learn')} ≠ 钉的 {SKLEARN_PIN}，重装")
        miss.append("scikit-learn")
    if miss:
        uv = _find_uv()
        if not uv:
            rc, out = _run_bounded([sys.executable, "-m", "pip", "install", "-q", "--user", "uv"], 300)
            uv = _find_uv()
            if not uv:
                return fail(f"管线环境缺 {' '.join(miss)}，且找不到 uv、装 uv 也失败：{out}")
        say(f"管线环境缺 {' '.join(miss)}，补装中（最长 {ML_INSTALL_TIMEOUT_S} 秒）…")
        idx = ["--extra-index-url", "https://download.pytorch.org/whl/cpu", "--index-strategy", "unsafe-best-match"] if "torch" in miss else []
        spec = {"transformers": "transformers>=4.40,<5.28", "anthropic": "anthropic>=2.3", "torch": f"torch=={TORCH_PIN}",   # 钉 2.15.0（CV0 01-01：执行机统一一个版本，2.16 嵌入末位不同、旧 cv 读不了 SIKU 旧 .bin）；只在缺时才装，已装的不因此重装
                "zstandard": "zstandard>=0.22", "onnxruntime": "onnxruntime>=1.17",
                "scikit-learn": f"scikit-learn=={SKLEARN_PIN}" if SKLEARN_PIN else "scikit-learn"}
        rc, out = _run_bounded([uv, "pip", "install", "-q", "--no-progress", "--python", py, *idx, *[spec[m] for m in miss]],
                               ML_INSTALL_TIMEOUT_S, {"UV_HTTP_TIMEOUT": "60"})
        if rc:
            return fail(f"管线环境缺 {' '.join(miss)}，补装失败（rc {rc}）：{out}")
        say(f"补装完成：{' '.join(miss)}")
    name, rev = CTX_ENCODER
    # 执行机常拉不到 huggingface.co（2026-11-03），先从 R2（经 guji-data Worker，443 通）取权重镜像解进 HF 缓存；取不到再走 HF
    tok = os.environ.get("GUJI_DATA_TOKEN") or os.environ.get("GUJI_DATA_TOKEN_READ")
    if tok:
        r2 = "from guji_manager.datastore.packs import fetch_hf_model as f;raise SystemExit(0 if f(%r, %r) else 1)" % (name, rev)
        rc, out = _run_bounded([py, "-c", r2], ML_INSTALL_TIMEOUT_S, {"GUJI_DATA_TOKEN": tok, "PYTHONPATH": str(_cv.cv_repo())})
        if not rc:
            _ml_ok_at, _ml_fail, _ml_caps = time.time(), None, _caps(vers, miss, rev) + _encoder_gate(py, say, tok)
            return None
        say(f"R2 上没取到 {name} 权重镜像（rc {rc}）{out}，改走 huggingface.co")
    dl = "from huggingface_hub import snapshot_download as d;print(d(%r, revision=%r))" % (name, rev)
    rc, out = _run_bounded([py, "-c", dl], ML_INSTALL_TIMEOUT_S, {"HF_HUB_DOWNLOAD_TIMEOUT": "60", "HF_HUB_ETAG_TIMEOUT": "30"})
    if rc:
        return fail(f"拉不到文意 L2 权重 {name}（rc {rc}，查网络 huggingface.co）：{out}")
    _ml_ok_at, _ml_fail, _ml_caps = time.time(), None, _caps(vers, miss, rev) + _encoder_gate(py, say, tok)
    return None


_font_ok_at = 0.0
FONT_FETCH_TIMEOUT_S = 600
FONT_RETRY_S = 600
FONT_OK_S = 6 * 3600     # 字体档按 sha 取、已有的不重下，成功后 6 小时内不再查（换 cv 版本重启执行方也会重查）


def _font_gate(say=print) -> None:
    """领单前补字体：cv v0.10.37 起字体出 git（#2725），缺了要 `guji font fetch` 从 R2 取回 fonts/；缺字体时
    glyph_candidate 等步骤整页失败（CV3 查 12-08：1425 页）。永远不挡领单（商业字体不上 R2，fetch 退出码 1 是常态），
    失败只记一行日志、10 分钟后再试；成功后 6 小时内不再查。返回值恒为 None。"""
    global _font_ok_at
    if time.time() - _font_ok_at < FONT_OK_S:
        return None
    guji = VENV / "bin" / "guji"
    if not guji.exists():
        return None
    tok = os.environ.get("GUJI_DATA_TOKEN") or os.environ.get("GUJI_DATA_TOKEN_READ")
    if not tok:
        _font_ok_at = time.time() - FONT_OK_S + FONT_RETRY_S
        return None
    rc, out = _run_bounded([str(guji), "font", "fetch"], FONT_FETCH_TIMEOUT_S, {"GUJI_DATA_TOKEN": tok})
    if rc:
        say(f"补字体 `guji font fetch` 未全成（rc {rc}，{FONT_RETRY_S // 60} 分钟后重试，不挡领单）：{out[-160:]}")
        _font_ok_at = time.time() - FONT_OK_S + FONT_RETRY_S
    else:
        _font_ok_at = time.time()
    return None


def _caps(vers: dict, installed: list, rev: str) -> str:
    """能力串：torch／transformers／onnxruntime 版本＋文意 L2 权重 revision 前 8 位。本轮刚补装的记「new」（版本下次自检再填）。"""
    def one(m, tag):
        return tag + (vers.get(m) or ("new" if m in installed else "?"))
    return f"ml:{one('torch', 'torch')},{one('transformers', 'tf')},{one('onnxruntime', 'ort')},enc:{rev[:8]}"


#: 自领连续领到同一本书满这么多张，就不再优先它，直到领到别的书
AFFINITY_MAX_STREAK = 8


def _book_streak() -> tuple[str | None, int]:
    """(上一单的书 ID, 连续领了它几张)。"""
    try:
        got = (HOME / "last_book").read_text(encoding="utf-8").split()
        return (got[0], int(got[1]) if len(got) > 1 else 1) if got else (None, 0)
    except (OSError, ValueError):
        return None, 0


def _last_book() -> str | None:
    book, n = _book_streak()
    return book if n < AFFINITY_MAX_STREAK else None


def _remember_book(book: str | None) -> None:
    if book:
        last, n = _book_streak()
        (HOME / "last_book").write_text(f"{book} {n + 1 if book == last else 1}", encoding="utf-8")
