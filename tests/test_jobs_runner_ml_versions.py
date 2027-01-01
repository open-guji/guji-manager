"""每次尝试记管线 venv 的 torch／transformers 版本；缺 torch 时补装钉 2.15.0（CV0 2027-01-01：执行机混装 2.15／2.16）。"""
from guji_manager.jobs import runner as R


def test_ml_versions_joins_probe_output(monkeypatch):
    monkeypatch.setattr(R, "_run_bounded", lambda cmd, timeout, env=None: (0, "torch=2.15.0+cpu\ntransformers=5.27.1\n"))
    assert R._ml_versions() == "torch=2.15.0+cpu transformers=5.27.1"


def test_ml_versions_empty_on_failure(monkeypatch):
    monkeypatch.setattr(R, "_run_bounded", lambda cmd, timeout, env=None: (1, "boom"))
    assert R._ml_versions() == ""


def test_torch_pin_default():
    assert R.TORCH_PIN == "2.15.0"
