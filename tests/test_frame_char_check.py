from guji_manager import frame_char_check as f


def test_verdict_ok_by_machine_or_ref():
    assert f.verdict("害", "害", "永") == "ok"
    assert f.verdict("害", "永", "害") == "ok"


def test_verdict_mismatch_when_both_differ():
    assert f.verdict("害", "永", "永") == "mismatch"


def test_verdict_weak_and_unknown():
    assert f.verdict("害", "永", "") == "weak"
    assert f.verdict("害", "", "") == "unknown"


def test_mode_default_and_env(monkeypatch):
    monkeypatch.delenv("GUJI_FRAMECHECK", raising=False)
    assert f.mode() == "warn"
    monkeypatch.setenv("GUJI_FRAMECHECK", "reject")
    assert f.mode() == "reject"
    monkeypatch.setenv("GUJI_FRAMECHECK", "x")
    assert f.mode() == "warn"


class _Fake(f.FrameChecker):
    def __init__(self, key, machine, ref):
        self._k, self._m, self._r = key, machine, ref

    def key_of(self, vol, u):
        return self._k

    def machine_and_ref(self, vol, key):
        return self._m, self._r


def test_gate_reject_only_in_reject_mode(monkeypatch):
    fc = _Fake("01:3:1:1", "永", "永")
    monkeypatch.setenv("GUJI_FRAMECHECK", "warn")
    assert f.gate(fc, "01", 5, "害") is None
    assert "框图自检" in f.note(fc, "01", 5, "害")
    monkeypatch.setenv("GUJI_FRAMECHECK", "reject")
    assert "框图自检不过" in f.gate(fc, "01", 5, "害")
    assert f.gate(fc, "01", 5, "永") is None
    monkeypatch.setenv("GUJI_FRAMECHECK", "off")
    assert f.gate(fc, "01", 5, "害") is None


def test_unknown_key_not_blocked(monkeypatch):
    monkeypatch.setenv("GUJI_FRAMECHECK", "reject")
    assert f.gate(_Fake(None, "", ""), "01", 5, "害") is None
