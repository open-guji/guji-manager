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


def test_machine_is_self_by_coordinate_and_score():
    assert f.machine_is_self("01:3:4:9", "v2:01:3:4:9", 0.97) is True        # 赢的刻例就是本格
    assert f.machine_is_self("01:3:4:9", "v2:1:3:4:9", 0.97) is True         # 册名数字按数值
    assert f.machine_is_self("01:3:4:9", "v2:02:162:4:3", 0.999) is False    # 赢的是别格：不算自证
    assert f.machine_is_self("01:3:4:9", None, 0.9991) is True               # 查不出赢家、分近 1.0：当自证
    assert f.machine_is_self("01:3:4:9", None, 0.98) is False


def test_self_match_machine_does_not_count_as_evidence():
    # 机器首选是自证（读成空）、整理本又不同 → 只剩一路，不是 ok（weak）
    assert f.verdict("害", "", "永") == "weak"
    # 自证读成空、整理本同字 → ok（靠整理本）
    assert f.verdict("害", "", "害") == "ok"


def test_same_char_excludes_never_only_edges():
    """仅含 NEVER_SOURCES 的风险边（侯/候、揚/楊、㐊/㐋）不算同字，真实异体（爲/為、晩/晚）保留。"""
    import pytest

    try:
        from guji_manager._cv import variant_edge
    except (ImportError, AttributeError):
        pytest.skip("装的 cv 无 variant_edge")

    for a, b in (("侯", "候"), ("揚", "楊"), ("㐊", "㐋")):
        assert variant_edge(a, b).never_only
        assert f.same_char(a, b) is False and f.same_char(b, a) is False
        assert f.verdict(a, b, b) == "mismatch"
    for a, b in (("爲", "為"), ("晩", "晚")):
        ve = variant_edge(a, b)
        assert ve.has_edge and not ve.never_only
        assert f.same_char(a, b) is True and f.same_char(b, a) is True
        assert f.verdict(a, b, b) == "ok"


def test_same_char_falls_back_when_variant_edge_missing(monkeypatch):
    from guji_manager import _cv

    monkeypatch.delitem(_cv.__dict__, "variant_edge", raising=False)
    monkeypatch.delitem(_cv.__dict__, "are_variants", raising=False)

    def no_ve(name):
        if name == "are_variants":
            return lambda a, b: {a, b} == {"爲", "為"}
        raise AttributeError(name)

    monkeypatch.setattr(_cv, "__getattr__", no_ve)
    assert f.same_char("爲", "為") is True
    assert f.same_char("侯", "候") is False

