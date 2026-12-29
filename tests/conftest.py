"""测试一律不连正式中心库（2026-11-18 迁 D1 后发现：本机有 GUJI_DATA_TOKEN_PROD 时个别测试会真写看板）。"""
from guji_manager import waive as _waive
import pytest
import sys
from pathlib import Path as _P

# 共用 helper（tests/_helpers/）按 `from _helpers.x import y` 导入：tests/ 要在 sys.path 上。
# pytest 默认 prepend 导入加载本 conftest 时已放进去；这里再写明一次，换 --import-mode=importlib 也不坏。
if str(_P(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(_P(__file__).resolve().parent))

@pytest.fixture(autouse=True)
def _allow_anon_submit(monkeypatch):
    """交单要有 GUJI_JOBS_WHO（12-22 起）；测试里不设名字，统一放行匿名（专测匿名拦截的用例自己 delenv）。"""
    monkeypatch.setenv("GUJI_ALLOW_ANON_SUBMIT", "1")


@pytest.fixture(autouse=True)
def _allow_empty_codepoints(monkeypatch):
    """换包读到空码位表默认拒跑（12-25）；测试夹具大多没配码位表，统一放行（专测拒跑的用例自己 delenv）。"""
    _waive.grant(monkeypatch, "swap_allow_empty_codepoints", "测试夹具没有码位表")


@pytest.fixture(autouse=True)
def _allow_vision_only_write(monkeypatch):
    """刻形／盲看通道写事件要有看图以外的依据（12-25，GUJI-878）；各通道自己的单测只测通道本身，统一放行（tests/test_vision_only_write.py 自己 delenv）。"""
    _waive.grant(monkeypatch, "vision_only_write_ok")


@pytest.fixture(autouse=True)
def _ctx_model_not_required(monkeypatch):
    """land-web 启动要核文意模型闸的模块和索引（12-26）；测试机没有模型，统一跳过（专测它的用例自己 delenv）。"""
    monkeypatch.setenv("GUJI_CTX_MODEL_REQUIRED", "0")


@pytest.fixture(autouse=True)
def _no_ai_hold_guard_network(monkeypatch):
    """放行表删行闸（ai_hold_guard）要连 dev 取历史；测试默认关，专测它的用例自己 setenv 开。"""
    _waive.test_off(monkeypatch, "GUJI_AI_HOLD_GUARD")
    _waive.test_off(monkeypatch, "GUJI_OLDKEY_GUARD")      # 旧格号重录闸要读中心库已有人裁；测试默认关，专测它的用例自己开
    monkeypatch.setenv("GUJI_AI_HOLD_TABLES", "local")   # 名单只读本机检出，不联网取 dev（专测 ai_hold_dir 的用例自己改）


@pytest.fixture(autouse=True)
def _no_land_blank_guard(monkeypatch):
    """land 对账关卡前核书文 □（GUJI_BOOK_TEXT）；测试默认关，专测它的用例自己 setenv GUJI_LAND_BLANK_GUARD=1 并给书文。"""
    _waive.test_off(monkeypatch, "GUJI_LAND_BLANK_GUARD")
    monkeypatch.delenv("GUJI_BOOK_TEXT", raising=False)


@pytest.fixture(autouse=True)
def _fake_owner_ids(monkeypatch):
    """本人名单一律用假号（真名单不进仓，见 owner_ids）。"""
    from guji_manager import owner_ids
    monkeypatch.setenv("GUJI_OWNER_IDS", '{"member": ["FAKEMAAJ"], "anon": ["ab12cd34ef56ab78"]}')
    monkeypatch.delenv("GUJI_OWNER_IDS_FILE", raising=False)
    owner_ids.reset()
    yield
    owner_ids.reset()


@pytest.fixture(autouse=True)
def _guji_env_restore():
    """每个测试收尾把 ``GUJI_*`` 环境变量还原成开跑前的样子（排在最前：最先建、最后拆）。

    被测的命令行入口会直接写 ``os.environ``（``GUJI_WORKSPACE``、出单版包设的 ``GUJI_PRODUCTS_DIR`` 等）。
    测试里先 ``monkeypatch.delenv(k, raising=False)`` 再调这些入口并不保险：变量原本没有时 delenv 什么也不记，
    撤销时就不会删掉入口新写的值，漏给同一 worker 后面的测试（12-04 test_cli_cellvotes／test_collect 漏
    ``GUJI_PRODUCTS_DIR``，并行时 tools/zhengli 账本测试读错产物根，cv 仓 manager-suite 偶发红）。"""
    import os
    before = {k: v for k, v in os.environ.items() if k.startswith("GUJI")}
    yield
    for k in [k for k in os.environ if k.startswith("GUJI") and k not in before]:
        del os.environ[k]
    for k, v in before.items():
        if os.environ.get(k) != v:
            os.environ[k] = v


_LIVE = ("GUJI_DATA_TOKEN", "GUJI_DATA_TOKEN_PROD", "GUJI_DATA_TOKEN_READ", "GUJI_DATA_TOKEN_EXP",
         "GUJI_DATA_URL", "NEON_DATABASE_URL", "GUJI_DATA_PG_DSN")


@pytest.fixture(autouse=True)
def _no_live_central_db(monkeypatch):
    for k in _LIVE:
        monkeypatch.delenv(k, raising=False)


@pytest.fixture(autouse=True)
def _swap_no_hold(monkeypatch):
    """换包暂缓缺省全书（12-22 起）；老测试要走 do_book 换包，缺省放开。专测暂缓的用例（tests/swap/test_swap_hold.py）自己 delenv。"""
    monkeypatch.setenv("GUJI_SWAP_HOLD", "")
    from guji_manager.swap import hold_lift as _hl          # 解除前提自查缺省齐（专测它的用例 tests/swap/test_hold_lift.py 自己用真函数）
    monkeypatch.setattr(_hl, "lift_preconditions", lambda *a, **k: [])


@pytest.fixture(autouse=True)
def _admit_no_products_ok(monkeypatch):
    """多数测试没有切分产物、按原键取图；专测无产物拒绝的用例自己 delenv。"""
    _waive.grant(monkeypatch, "admit_no_products_ok")


@pytest.fixture(autouse=True)
def _no_cv_facade_leak():
    """`_cv` 门面的名字靠模块 `__getattr__` 现取。测试写 `monkeypatch.setattr(_cv, "load_book", …, raising=False)` 时，
    monkeypatch 记下的旧值是现取到的真函数，撤销时把它 setattr 回去，`_cv` 从此多了个模块级全局，
    后面的测试再在 cv 源模块上打补丁就打不到（11-29 test_cli_cellvotes → test_cli_eval 全套串行／并行才红）。
    每个测试开跑前把门面表里的名字从 `_cv` 模块字典删掉，恢复按名现取。放在开跑前而不是收尾：
    收尾先于 monkeypatch 撤销跑，删了会让撤销的 delattr 报错。"""
    from guji_manager import _cv
    g = vars(_cv)
    for name in set(_cv._FALLBACK) | set(getattr(_cv, "_LOCAL", {})):
        g.pop(name, None)
    yield


# ---- cv 仓 PR 只跑「cv 核心」（2026-12-01）：`pytest tests --cv-core` 跳过 cv_independent.txt 里与 cv 无关的文件 ----
from pathlib import Path as _Path

_CV_INDEP = _Path(__file__).with_name("cv_independent.txt")


def pytest_addoption(parser):
    parser.addoption("--cv-core", action="store_true", default=False,
                     help="只跑与 cv 相关的测试（跳过 tests/cv_independent.txt 列的文件；cv 仓 PR 用）")


def _cv_indep(config) -> set:
    s = getattr(config, "_guji_cv_indep", None)
    if s is None:
        root = _Path(config.rootpath)
        s = {(root / ln.strip()).resolve() for ln in _CV_INDEP.read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.startswith("#")}
        config._guji_cv_indep = s
    return s


def pytest_ignore_collect(collection_path, config):
    if config.getoption("--cv-core", default=False) and _Path(collection_path).resolve() in _cv_indep(config):
        return True
    return None


@pytest.fixture(autouse=True)
def _event_stub_files(request, monkeypatch):
    """推库事件模型校验（datastore.event_check，12-01）之前写的存储层测试：事件行是缺 ts／target 的桩，只测推拉、
    差分、合并机制，不测事件本身。模块里写 ``EVENT_STUBS = True`` 的放行这道校验；校验本身见 tests/test_event_check.py。"""
    if getattr(request.module, "EVENT_STUBS", False):
        monkeypatch.setenv("GUJI_ALLOW_INVALID_EVENTS", "1")


import pytest as _pytest


@_pytest.fixture(autouse=True)
def _dryguard_env_clean():
    """演练闸靠环境变量，进了演练的测试不能漏给后面的测试（GM4 12-02）。"""
    import os
    before = os.environ.get("GUJI_DRY_RUN")
    yield
    if before is None:
        os.environ.pop("GUJI_DRY_RUN", None)
    else:
        os.environ["GUJI_DRY_RUN"] = before


def _ensure_pre_push_hook(root):
    """新克隆的仓库 .git/hooks 是空的，推前检查（import 环）没装就红着也能推（12-28 总管：dev 老红的原因）。
    跑测试时发现没装就装上：只在 .git 是目录、没设 core.hooksPath、也没有 pre-push 钩子时才写，**不改动已有的个人钩子**。"""
    import os
    import subprocess
    try:
        git = os.path.join(root, ".git")
        hooks = os.path.join(git, "hooks")
        if not os.path.isdir(hooks) or os.path.exists(os.path.join(hooks, "pre-push")):
            return
        if subprocess.run(["git", "-C", root, "config", "core.hooksPath"], capture_output=True, text=True).stdout.strip():
            return
        sh = os.path.join(root, "scripts", "install_pre_push.sh")
        if os.path.isfile(sh):
            subprocess.run(["bash", sh], cwd=root, capture_output=True, timeout=20)
    except Exception:  # noqa: BLE001  装不上不影响跑测试
        pass


def pytest_configure(config):
    config.addinivalue_line("markers", "local_state: 依赖本机状态（同级仓检出、本机目录、已装的 cv 版本）；缺省跳过，设 GUJI_LOCAL_TESTS=1 才跑")
    config.addinivalue_line("markers", "needs_disk: 要本机盘余量 ≥10 GiB（盘余量门槛 guard:disk_low 会让它红）；余量不足时跳过并写明原因，不让环境红混进真红")
    import os
    if not os.environ.get("CI"):
        _ensure_pre_push_hook(str(config.rootpath))


def _repo_dirty(root):
    """仓里现有的改动和多出的文件（含 reports/ 下被 .gitignore 挡住的），跑测试前后各取一次比。"""
    import subprocess
    try:
        a = subprocess.run(["git", "-C", root, "status", "--porcelain"], capture_output=True, text=True, timeout=30).stdout.splitlines()
        b = subprocess.run(["git", "-C", root, "ls-files", "--others", "--ignored", "--exclude-standard", "--", "reports"],
                           capture_output=True, text=True, timeout=30).stdout.splitlines()
        return set(a) | {"!! " + x for x in b}
    except Exception:  # noqa: BLE001
        return set()


def pytest_sessionstart(session):
    if not hasattr(session.config, "workerinput"):          # 只在 xdist 主进程里比
        session.config._repo_dirty_before = _repo_dirty(str(session.config.rootpath))


def pytest_sessionfinish(session, exitstatus):
    """跑完测试仓里不该多出文件（12-28：reports/land_gate.jsonl 被 git add -A 带进发版提交）。多出来就让整次测试红。"""
    if hasattr(session.config, "workerinput") or not hasattr(session.config, "_repo_dirty_before"):
        return
    import os
    extra = sorted(_repo_dirty(str(session.config.rootpath)) - session.config._repo_dirty_before)
    if extra and not os.environ.get("GUJI_ALLOW_DIRTY_AFTER_TESTS"):
        print("\n✗ 测试跑完后仓里多出了文件或改动（测试不许往仓里写）：\n  " + "\n  ".join(extra), file=__import__("sys").stderr)
        session.exitstatus = 1


def pytest_collection_modifyitems(config, items):
    """依赖本机状态的测试缺省跳过（12-12 GM2 痛点：它们让各线本机、执行机上的 dev 时红时绿）。
    要跑：``GUJI_LOCAL_TESTS=1 pytest``；CI 若要覆盖同级仓检出，也在 workflow 里设这个变量。"""
    import os
    import shutil
    import tempfile
    try:
        _free = shutil.disk_usage(tempfile.gettempdir()).free
    except OSError:
        _free = None
    if _free is not None and _free < 10 * (1 << 30):
        _sd = pytest.mark.skip(reason=f"本机盘余量 {_free / (1 << 30):.1f} GiB < 10 GiB，盘余量门槛会让它红（环境问题，不是代码问题）")
        for it in items:
            if "needs_disk" in it.keywords:
                it.add_marker(_sd)
    if os.environ.get("GUJI_LOCAL_TESTS", "").strip().lower() in ("1", "true", "yes", "on"):
        return
    skip = pytest.mark.skip(reason="依赖本机状态；设 GUJI_LOCAL_TESTS=1 才跑")
    for it in items:
        if "local_state" in it.keywords:
            it.add_marker(skip)


@pytest.fixture(autouse=True)
def _allow_pending_no_cands(monkeypatch):
    """推库的 cands 闸（pending_cands_gate）：既有测试的待审条目夹具不带候选字，缺省放行；闸自己的测试用 delenv 关掉它。"""
    monkeypatch.setenv("GUJI_ALLOW_PENDING_NO_CANDS", "1")


@pytest.fixture(autouse=True)
def _land_stop_off_by_default(monkeypatch):
    """停落名单缺省会去取 manager dev（auto）；测试一律关掉，要测的用例自己设 list／auto。"""
    monkeypatch.setenv("GUJI_LAND_STOP", "off")


@pytest.fixture(autouse=True)
def _pair_clf_central_stopped_empty(monkeypatch):
    """pair_clf 停放名单的中心库读口（corpus-base:config/pair_clf_stopped.json）：测试默认读到空名单 {}，不连网；
    专测「读不到全不放」「中心名单停放」的用例自己 monkeypatch ``_central_raw``。"""
    from guji_manager import pair_clf_gate as G
    G._CENTRAL.clear()
    monkeypatch.setattr(G, "_central_raw", lambda: "{}")
    yield
    G._CENTRAL.clear()


@pytest.fixture(autouse=True)
def _legacy_norole_votes_land(monkeypatch):
    """无 role 的网站票缺省不落（12-25，voter.may_land）；其余测试里造的票大多没写 role，这里按「对账落老票」的开关跑，
    专测缺省行为的 tests/test_voter_may_land.py 自己 delenv。"""
    monkeypatch.setenv("GUJI_NOROLE_OLD_LAND", "1")


@pytest.fixture
def fake_rare_index_gate(monkeypatch):
    """存包路径上的「罕见字索引内容核对」（ops/index_gate.verify_for_pack）用假包：这些用例只测存包／对比／标 main，
    不涉及罕见字索引；干净 CI 机没有发布版向量包缓存、拉不到，真核会抛 IndexGateError（cv v0.12.41 的 CI 因此红 7 个）。
    这里只替存包那一处调用，返回「盘上没有索引表、无可核」（与真实新册同）；闸本身一点没放松，
    它的行为由 tests/test_index_gate.py 单测（含「拉不到发布版向量包」必停）。"""
    from guji_manager.ops import index_gate
    monkeypatch.setattr(index_gate, "verify_for_pack", lambda book, log=print: [])
    yield


@pytest.fixture(autouse=True)
def _land_stop_no_real_registry(monkeypatch, tmp_path_factory):
    """切换期 land_stop 把「账校准登记表」与旧名单取并集；测试默认不读仓里真实的登记表（要测并集的用例自己设 REG_F）。"""
    from guji_manager import land_stop as _LS
    from guji_manager import account_registry as _AR
    f = tmp_path_factory.mktemp("noreg") / "账校准登记表.tsv"
    _AR.write([["*", "*", "*", "机制", "EX-000", "暂停", "测试占位（无任何页／u 行）", "", "tests/conftest", "2026-12-27", "test", "停落", "test_placeholder"]], f)
    monkeypatch.setattr(_LS, "REG_F", f)


@pytest.fixture(autouse=True)
def _pending_answers_no_network():
    """条目写入层（ItemStore.add）默认会查中心库「这格有没有人答过」；测试里换成「没人答过」的替身，免得联网。
    要测拦截的用例自己再 set_answer_source（见 tests/test_pending_add_guard.py）。"""
    from guji_manager.review import pending_items as P
    P.set_answer_source(lambda data, text_id, chapter, us: {})
    yield
    P.set_answer_source(None)


@pytest.fixture(autouse=True)
def _waive_log_to_tmp(monkeypatch, tmp_path_factory):
    """一次性豁免日志缺 GUJI_WORKSPACE 时写当前目录的 reports/_waivers.tsv，测试里就会弄脏仓（0.8.199 起两次误提交）。
    没设工作区时，这一次写日志临时指到临时目录，写完恢复；设了的照旧。"""
    import os
    from guji_manager import waive
    monkeypatch.setattr(waive, "WAIVE_LOG_ONLINE", False)      # 测试里的放行不写中心库
    orig = waive._log

    def safe(gate, g):
        if os.environ.get("GUJI_WORKSPACE"):
            return orig(gate, g)
        os.environ["GUJI_WORKSPACE"] = str(tmp_path_factory.mktemp("waive_ws"))
        try:
            return orig(gate, g)
        finally:
            os.environ.pop("GUJI_WORKSPACE", None)
    monkeypatch.setattr(waive, "_log", safe)


@pytest.fixture(autouse=True)
def _reopen_metrics_no_network():
    """对账收尾的被拦指标默认不连中心库；需要的测试自己 set_sink。"""
    from guji_manager.review import reopen_metrics as RM
    RM.set_sink(lambda r: None)
    yield
    RM.set_sink(None)


@pytest.fixture(autouse=True)
def _pack_label_from_registry(monkeypatch):
    """参校覆盖登记按包标签核（collect.pack_labels_of 读 R2 main 指针，测试机没有网）：默认让现包标签＝登记里记的标签，专测标签对不上的用例自己再 monkeypatch。"""
    import json
    from guji_manager import collect as _c
    reg = json.loads((_P(_c.__file__).parent / "config" / "ref_coverage.json").read_text(encoding="utf-8")).get("books", {})
    monkeypatch.setattr(_c, "pack_labels_of", lambda book, vol: [((reg.get(book) or {}).get("packs") or {}).get(vol, {}).get("label")])
    _c._ref_state_real = getattr(_c, "_ref_state_real", _c._ref_state)      # 专测 _ref_state 本身的用例用它
    monkeypatch.setattr(_c, "_ref_state", lambda book, vol: ("old", None, None))     # 摘要路径（0.8.206）默认走旧路径，不连线上；专测摘要的用例自己再 monkeypatch


@pytest.fixture(autouse=True)
def _no_real_retired_u_check(monkeypatch):
    """标 main 的作废号闸缺省要读 book-text／中心账（12-28 起缺省开）；测试不连网，缺省检查换成空（专测的传 retired_check）。"""
    from guji_manager.datastore import packs as _pk
    monkeypatch.setattr(_pk, "_default_retired_check", lambda: (lambda book: []))


@_pytest.fixture(autouse=True)
def _consumers_no_stop_list(request, monkeypatch):
    """crop_exclude／glyphdb_admit 读不到工作区或停落名单时不放行（GM2 12-28）；别的测试没有工作区，默认当「名单里没有」，
    要测停落的文件（test_consume_held_stop）自己设工作区、用真函数。"""
    if request.module.__name__.endswith("test_consume_held_stop"):
        return
    from guji_manager.feedback import consumers as _C
    monkeypatch.setattr(_C, "_held_by_stop", lambda e: None)


@pytest.fixture(autouse=True)
def _no_remote_book_text(monkeypatch):
    """发号前会去 GitHub 查 main／dev 书文（``uid.booktext.remote_state``）；测试不上网（专测的用例自己换掉）。"""
    from guji_manager.uid import booktext as BT
    monkeypatch.setattr(BT, "remote_state", lambda *a, **kw: None)


@pytest.fixture(autouse=True)
def _swap_pairs_local(monkeypatch):
    """换包对拍表运行时从 dev 读（swap/hold_lift._latest_pairs）；测试不许联网，读仓里这份。专测取表的用例用 ``_latest_pairs.__wrapped__``。"""
    from guji_manager.swap import hold_lift as HL
    real = HL._latest_pairs
    fake = lambda: (HL.PAIRS, None)          # noqa: E731
    fake.__wrapped__ = real
    monkeypatch.setattr(HL, "_latest_pairs", fake)
