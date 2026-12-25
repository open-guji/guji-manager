"""v0.1 反推待审原因：没有字形库就拒写（不把字类格标成 stage_missing）。"""
import pytest

from guji_manager.launch import v01 as V


def test_gate_refuses_without_glyphdb(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "nohome"))
    monkeypatch.delenv("GUJI_V01_ALLOW_NO_GLYPHDB", raising=False)
    with pytest.raises(SystemExit) as e:
        V.gate(tmp_path / "products", "001", tmp_path / "ws", "98y4ks162q", tmp_path / "out")
    assert "字形库" in str(e.value)
