"""执行机自检：文意 L2 编码器真构造一次（12-22 CV0：torch≥2.6 读不了官方 .bin，ctx_l2 整批悄悄弃权）。"""
import subprocess
import sys

from guji_manager.jobs import runner as R


def _fake_cv(tmp_path, *, official_ok, shard_ok=None, with_module=True):
    """造一个假的 open_guji_cv：Encoder 按开关成败，ctx_fill._local_dir 返回分片目录或抛错。"""
    pkg = tmp_path / "open_guji_cv"
    (pkg / "groups").mkdir(parents=True)
    (pkg / "clustering").mkdir()
    for d in (pkg, pkg / "groups", pkg / "clustering"):
        (d / "__init__.py").write_text("")
    if with_module:
        (pkg / "groups" / "ctx_l2.py").write_text(
            "class Encoder:\n"
            "    def __init__(self, name, revision=None, local_dir=None):\n"
            f"        if local_dir is None and not {official_ok!r}:\n"
            "            raise RuntimeError('UnpicklingError weights_only')\n"
            f"        if local_dir is not None and not {bool(shard_ok)!r}:\n"
            "            raise RuntimeError('shard bad')\n")
    (pkg / "clustering" / "ctx_fill.py").write_text(
        "def _local_dir():\n"
        + ("    return '/shards/siku'\n" if shard_ok is not None else "    raise OSError('no token')\n"))


def _run(tmp_path, fix=True):
    src = R._encoder_probe_src("m", "r", fix)
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(tmp_path)!r})\n{src}"], capture_output=True, text=True)
    return r.returncode, r.stdout.strip().splitlines()[-1]


def test_probe_ok(tmp_path):
    _fake_cv(tmp_path, official_ok=True)
    assert _run(tmp_path) == (0, "OK")


def test_probe_ok_with_shards_reports_dir(tmp_path):
    """官方权重能加载、本机也有分片：报 OK_DIR，让所有单子进程共用这份已拼好的目录（免得多进程首次并发拼分片踩踏，12-22 #30842／#30844）。"""
    _fake_cv(tmp_path, official_ok=True, shard_ok=True)
    assert _run(tmp_path) == (0, "OK_DIR /shards/siku")


def test_probe_ok_when_shard_dir_bad_stays_ok(tmp_path):
    _fake_cv(tmp_path, official_ok=True, shard_ok=False)
    assert _run(tmp_path) == (0, "OK")


def test_probe_old_cv_without_module_skips(tmp_path):
    _fake_cv(tmp_path, official_ok=True, with_module=False)
    assert _run(tmp_path) == (0, "SKIP")


def test_probe_falls_back_to_shard_dir(tmp_path):
    _fake_cv(tmp_path, official_ok=False, shard_ok=True)
    assert _run(tmp_path) == (0, "OK_DIR /shards/siku")


def test_probe_fail_reports_both(tmp_path):
    _fake_cv(tmp_path, official_ok=False, shard_ok=False)
    rc, last = _run(tmp_path)
    assert rc == 0 and last.startswith("FAIL ") and "weights_only" in last and "分片也不行" in last


def test_probe_fail_when_shard_unavailable(tmp_path):
    _fake_cv(tmp_path, official_ok=False)
    assert "取分片失败" in _run(tmp_path)[1]


def _gate(monkeypatch, out, rc=0):
    monkeypatch.setattr(R, "_run_bounded", lambda *a, **k: (rc, out))
    msgs = []
    suffix = R._encoder_gate("py", msgs.append, "tok")
    return suffix, msgs


def test_gate_sets_dir_env(monkeypatch):
    monkeypatch.setattr(R, "_ctx_env", {})
    suffix, msgs = _gate(monkeypatch, "noise\nOK_DIR /shards/siku")
    assert suffix == "+dir" and R._ctx_env == {"GUJI_CTX_ENCODER_DIR": "/shards/siku"} and msgs


def test_gate_fail_sets_strict_and_clears_on_recovery(monkeypatch):
    monkeypatch.setattr(R, "_ctx_env", {})
    suffix, _ = _gate(monkeypatch, "FAIL boom")
    assert suffix == "!noload" and R._ctx_env == {"GUJI_CV_L2_STRICT": "1"}
    suffix, _ = _gate(monkeypatch, "OK")
    assert suffix == "" and R._ctx_env == {}


def test_gate_skip_is_not_failure(monkeypatch):
    monkeypatch.setattr(R, "_ctx_env", {})
    assert _gate(monkeypatch, "SKIP")[0] == "" and R._ctx_env == {}


def test_job_env_carries_ctx_env(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(R, "_ctx_env", {"GUJI_CV_L2_STRICT": "1"})
    me = SimpleNamespace(ws=None, prep_override=None, spec={"env": {"X": "1"}}, id=1, allow_no_events=False)
    e = R.Job.env(me)
    assert e["GUJI_CV_L2_STRICT"] == "1" and e["X"] == "1"


def test_probe_says_no_shards(tmp_path):
    _fake_cv(tmp_path, official_ok=False)
    (tmp_path / "open_guji_cv" / "clustering" / "ctx_fill.py").write_text("def _local_dir():\n    return None\n")
    assert "无分片" in _run(tmp_path)[1]


def test_gate_fetches_shards_then_retries(monkeypatch, tmp_path):
    monkeypatch.setattr(R, "_ctx_env", {})
    monkeypatch.setattr(R, "VENV", tmp_path)
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "guji").write_text("")
    calls = []
    outs = iter([(0, "FAIL boom | 无分片"), (0, "fetched"), (0, "OK_DIR /shards/siku")])
    monkeypatch.setattr(R, "_run_bounded", lambda cmd, t, env=None: (calls.append(cmd), next(outs))[1])
    msgs = []
    assert R._encoder_gate("py", msgs.append, "tok") == "+dir"
    assert calls[1][1:] == ["model", "fetch"] and R._ctx_env == {"GUJI_CTX_ENCODER_DIR": "/shards/siku"}


def test_job_env_always_strict_unless_spec_overrides(monkeypatch):
    """12-22 CV0：开跑一律 GUJI_CV_L2_STRICT=1（不依赖探针），单上 env 可显式关。"""
    from types import SimpleNamespace
    monkeypatch.setattr(R, "_ctx_env", {})
    mk = lambda env: SimpleNamespace(ws=None, prep_override=None, spec={"env": env}, id=1, allow_no_events=False)
    assert R.Job.env(mk({}))["GUJI_CV_L2_STRICT"] == "1"
    assert R.Job.env(mk({"GUJI_CV_L2_STRICT": "0"}))["GUJI_CV_L2_STRICT"] == "0"


def test_encoder_failure_detection_and_recheck(monkeypatch):
    assert R._is_encoder_failure("open_guji_cv.groups.ctx_l2.EncoderUnavailable: 文意 L2 编码器不可用（SIKU）")
    assert R._is_encoder_failure("UnpicklingError: Cannot use weights_only=True with a checkpoint")
    assert not R._is_encoder_failure("KeyError: 'x'")
    monkeypatch.setattr(R, "_ml_ok_at", 12345.0)
    monkeypatch.setattr(R, "_ml_fail", (1.0, "x"))
    R._forget_ml_ok()
    assert R._ml_ok_at == 0.0 and R._ml_fail is None
