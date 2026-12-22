"""执行方领单前的 ML 环境自检（_ml_env_gate）：缺依赖补装、拉不到权重或超时就不领单，并退避重试。"""
import sys

from guji_manager.jobs import runner as R


def _setup(monkeypatch, results):
    """results：按调用顺序依次返回的 (rc, out)；返回调用记录。"""
    calls = []
    it = iter(results)
    monkeypatch.delenv("GUJI_JOBS_SKIP_ML_CHECK", raising=False)
    monkeypatch.delenv("GUJI_DATA_TOKEN", raising=False)       # 缺省不走 R2 镜像，R2 路径单独测
    monkeypatch.delenv("GUJI_DATA_TOKEN_READ", raising=False)
    monkeypatch.setattr(R, "_ml_ok_at", 0.0)
    monkeypatch.setattr(R, "_ml_fail", None)
    monkeypatch.setattr(R, "SKLEARN_PIN", "")                  # 缺省测试不管 scikit-learn；钉版本单独测
    monkeypatch.setattr(R, "_find_uv", lambda: "uv")
    monkeypatch.setattr(R, "_encoder_gate", lambda *a, **k: "")        # 编码器真构造另在 test_jobs_runner_encoder_gate 测
    monkeypatch.setattr(R, "_run_bounded", lambda cmd, timeout, env=None: (calls.append(cmd), next(it))[1])
    return calls


def test_ok(monkeypatch):
    calls = _setup(monkeypatch, [(0, ""), (0, "/x")])
    assert R._ml_env_gate(lambda *_: None) is None
    assert not any(c[0] == "uv" for c in calls)


def test_missing_installs(monkeypatch):
    calls = _setup(monkeypatch, [(0, "transformers anthropic"), (0, ""), (0, "/x")])
    assert R._ml_env_gate(lambda *_: None) is None
    assert any(c[0] == "uv" and "transformers>=4.40,<5.28" in c for c in calls)


def test_install_fail_blocks_and_backs_off(monkeypatch):
    calls = _setup(monkeypatch, [(0, "transformers"), (-9, "超过 600 秒被杀")])
    msg = R._ml_env_gate(lambda *_: None)
    assert "补装失败" in msg
    n = len(calls)
    assert R._ml_env_gate(lambda *_: None) == msg      # 退避期内不重跑
    assert len(calls) == n


def test_weights_fail_blocks(monkeypatch):
    _setup(monkeypatch, [(0, ""), (1, "offline")])
    assert "权重" in R._ml_env_gate(lambda *_: None)


def test_r2_mirror_first(monkeypatch):
    calls = _setup(monkeypatch, [(0, ""), (0, "")])
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "t")
    assert R._ml_env_gate(lambda *_: None) is None
    assert "fetch_hf_model" in calls[-1][-1] and len(calls) == 2     # R2 取到就不再走 huggingface.co


def test_r2_miss_falls_back_to_hf(monkeypatch):
    calls = _setup(monkeypatch, [(0, ""), (1, "no"), (0, "/x")])
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "t")
    assert R._ml_env_gate(lambda *_: None) is None
    assert "snapshot_download" in calls[-1][-1]


def test_sklearn_pin_reinstalls_wrong_version(monkeypatch):
    """影子模型 1.9.1 训练，执行机装了 1.10.0 会整册 char_decide 全败（12-10 SGW）：版本不符就重装钉版本。"""
    calls = _setup(monkeypatch, [(0, "scikit-learn=1.10.0"), (0, ""), (0, "/x")])
    monkeypatch.setattr(R, "SKLEARN_PIN", "1.9.1")
    assert R._ml_env_gate(lambda *_: None) is None
    assert any(c[0] == "uv" and "scikit-learn==1.9.1" in c for c in calls)


def test_sklearn_pin_ok_no_install(monkeypatch):
    calls = _setup(monkeypatch, [(0, "scikit-learn=1.9.1"), (0, "/x")])
    monkeypatch.setattr(R, "SKLEARN_PIN", "1.9.1")
    assert R._ml_env_gate(lambda *_: None) is None
    assert not any(c[0] == "uv" for c in calls)


def test_bounded_kills_on_timeout():
    rc, out = R._run_bounded([sys.executable, "-c", "import time;time.sleep(30)"], 1)
    assert rc == -9


def test_caps_records_versions(monkeypatch):
    _setup(monkeypatch, [(0, "torch=2.5.1 transformers=4.46.3 anthropic=2.3.0 zstandard=0.23 onnxruntime=1.20.1"), (0, "/x")])
    monkeypatch.setattr(R, "_ml_caps", "")
    assert R._ml_env_gate(lambda *_: None) is None
    assert R._ml_caps == "ml:torch2.5.1,tf4.46.3,ort1.20.1,enc:" + R.CTX_ENCODER[1][:8]


def test_missing_onnxruntime_installs(monkeypatch):
    """cv 3f glyph_ocr（#2614）要 onnxruntime：执行方缺了领单前补装，能力串记 ortnew。"""
    calls = _setup(monkeypatch, [(0, "torch=2.5.1 transformers=4.46.3 anthropic=2.3.0 zstandard=0.23 onnxruntime"), (0, ""), (0, "/x")])
    monkeypatch.setattr(R, "_ml_caps", "")
    assert R._ml_env_gate(lambda *_: None) is None
    assert any(c[0] == "uv" and "onnxruntime>=1.17" in c and "torch>=2.0" not in c for c in calls)
    assert ",ortnew," in R._ml_caps


def test_caps_marks_fresh_install(monkeypatch):
    _setup(monkeypatch, [(0, "torch=2.5.1 transformers anthropic=2.3.0"), (0, ""), (0, "/x")])
    monkeypatch.setattr(R, "_ml_caps", "")
    assert R._ml_env_gate(lambda *_: None) is None
    assert R._ml_caps.startswith("ml:torch2.5.1,tfnew,")


def test_caps_kept_empty_on_fail(monkeypatch):
    _setup(monkeypatch, [(0, ""), (1, "offline")])
    monkeypatch.setattr(R, "_ml_caps", "")
    R._ml_env_gate(lambda *_: None)
    assert R._ml_caps == ""


def test_clean_hf_cache_resets_ml_gate(monkeypatch, tmp_path):
    (tmp_path / "huggingface").mkdir()
    (tmp_path / "huggingface" / "w.bin").write_bytes(b"x" * 10)
    monkeypatch.setattr(R, "_DOTCACHE", tmp_path)
    monkeypatch.setattr(R, "_ml_ok_at", 123.0)
    free = iter([0.0, 0.0, 99.0])
    monkeypatch.setattr(R, "_free_gb", lambda: next(free, 99.0))
    R._clean_dotcache(lambda *_: None)
    assert not (tmp_path / "huggingface").exists()
    assert R._ml_ok_at == 0.0


def test_font_gate_fetches_once_and_never_blocks(monkeypatch, tmp_path):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "guji").write_text("")
    calls = []
    monkeypatch.delenv("GUJI_JOBS_SKIP_ML_CHECK", raising=False)
    monkeypatch.setenv("GUJI_DATA_TOKEN", "t")
    monkeypatch.setattr(R, "VENV", tmp_path)
    monkeypatch.setattr(R, "_font_ok_at", 0.0)
    monkeypatch.setattr(R, "_run_bounded", lambda cmd, timeout, env=None: (calls.append(cmd), (1, "not_in_r2"))[1])
    assert R._font_gate(lambda *_: None) is None          # 失败也不挡领单
    assert calls and calls[0][1:] == ["font", "fetch"]
    n = len(calls)
    assert R._font_gate(lambda *_: None) is None          # 退避期内不重跑
    assert len(calls) == n
    monkeypatch.setattr(R, "_font_ok_at", 0.0)
    monkeypatch.setattr(R, "_run_bounded", lambda cmd, timeout, env=None: (calls.append(cmd), (0, "{}"))[1])
    R._font_gate(lambda *_: None)
    assert R._font_ok_at > 0 and len(calls) == n + 1
