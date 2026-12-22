"""close-check 1d：读 cv 写的 _deps.json（12-22 CV4/GM2）。"""
import json
from types import SimpleNamespace

from guji_manager.ops import close_check as C


def _store(tmp_path, d=None):
    (tmp_path / "b1").mkdir()
    if d is not None:
        (tmp_path / "b1" / "_deps.json").write_text(json.dumps(d), encoding="utf-8")
    return SimpleNamespace(root=tmp_path)


def test_missing_file_skips(tmp_path):
    assert C._deps("b1", _store(tmp_path))["status"] == C.SKIP


def test_ok_passes(tmp_path):
    it = C._deps("b1", _store(tmp_path, {"ctx_lm": "off", "l2": {"ry": "ok@/x"}, "torch": "2.16.0"}))
    assert it["status"] == C.PASS


def test_unavailable_fails(tmp_path):
    it = C._deps("b1", _store(tmp_path, {"ctx_lm": "off", "l2": {"ry": "unavailable:encoder_load_failed", "rm": "ok@/x"}}))
    assert it["status"] == C.FAIL and "l2.ry" in it["detail"] and "rm" not in it["detail"]


def test_bad_json_errors(tmp_path):
    s = _store(tmp_path)
    (tmp_path / "b1" / "_deps.json").write_text("{", encoding="utf-8")
    assert C._deps("b1", s)["status"] == C.ERROR
