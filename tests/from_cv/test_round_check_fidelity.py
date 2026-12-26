# -*- coding: utf-8 -*-
"""判据 E（字形保真率）的判灯：错例是硬信号，下界是置信度信号。

2026-09-06 踩的坑：原先 `FIDELITY_GREEN=0.99` 与 `FIDELITY_MIN_AUDIT=50` 自相矛盾
——Wilson 下界在小样本上天然保守，50 条**全对**的下界也只有 0.9286，要 ≥0.99 得
全对 400 条。于是「攒够了 50 条、一条没错」却仍然亮红，判据把自己锁死了。
"""

from __future__ import annotations

import pytest

from guji_manager.eval import round_check as rc


def test_wilson_low_is_conservative_on_small_samples():
    """全对时下界随样本量爬升——这就是阈值必须照着定的那条曲线。"""
    assert rc._wilson_low(50, 50) == pytest.approx(0.9286, abs=1e-3)
    assert rc._wilson_low(150, 150) == pytest.approx(0.975, abs=1e-3)
    assert rc._wilson_low(400, 400) == pytest.approx(0.990, abs=1e-3)
    assert rc._wilson_low(0, 0) == 0.0


def test_yellow_threshold_is_below_full_marks_at_min_audit():
    """**门槛必须低于「达到最小样本量且全对」的下界**，否则判据自锁。

    这条断言就是那个坑的护栏：谁把 FIDELITY_YELLOW 调到 0.9286 以上，
    或把 MIN_AUDIT 调低而不同步降门槛，这里立刻失败。
    """
    low_at_min = rc._wilson_low(rc.FIDELITY_MIN_AUDIT, rc.FIDELITY_MIN_AUDIT)
    assert rc.FIDELITY_YELLOW < low_at_min, (
        f"攒够 {rc.FIDELITY_MIN_AUDIT} 条且全对时下界 {low_at_min:.4f}，"
        f"却低于黄灯线 {rc.FIDELITY_YELLOW} —— 判据自锁，人不知道还要做什么")
    assert rc.FIDELITY_GREEN > rc.FIDELITY_YELLOW


def _fid(hit, n, errors=()):
    """按 form_fidelity 的判灯逻辑算灯（不碰产物）。"""
    low = rc._wilson_low(hit, n)
    if errors:
        return rc.RED
    if n < rc.FIDELITY_MIN_AUDIT:
        return "none"
    return rc.GREEN if low >= rc.FIDELITY_GREEN else (
        rc.YELLOW if low >= rc.FIDELITY_YELLOW else rc.RED)


def test_one_error_is_red_regardless_of_sample_size():
    """放行档判错 = 往字形库塞错字形且会自我复制，一条都不能有。"""
    assert _fid(999, 1000, errors=[{"id": "x"}]) == rc.RED
    assert _fid(4, 5, errors=[{"id": "x"}]) == rc.RED


def test_below_min_audit_shows_no_light():
    assert _fid(20, 20) == "none"
    assert _fid(49, 49) == "none"


def test_full_marks_at_min_audit_is_yellow_not_red():
    """本次实测那一档：50/50 = 100%，下界 0.929 → 黄（够用，但样本还少）。"""
    assert _fid(50, 50) == rc.YELLOW


def test_enough_samples_all_correct_is_green():
    assert _fid(150, 150) == rc.GREEN
    assert _fid(400, 400) == rc.GREEN


def test_rare_char_recall_excludes_never_only_edges(tmp_path, monkeypatch):
    """rare_char_recall 不把 never_only 风险边（侯/候、揚/楊、㐊/㐋）计为命中；真实异体（爲/為、晩/晚）仍算命中。"""
    import json
    import sys
    import types
    from guji_manager import _cv

    try:
        from guji_manager._cv import variant_edge
    except (ImportError, AttributeError):
        pytest.skip("装的 cv 无 variant_edge")

    cases = [("侯", "候"), ("揚", "楊"), ("㐊", "㐋"), ("爲", "為"), ("晩", "晚")]
    for a, b in cases[:3]:
        assert variant_edge(a, b).never_only
    for a, b in cases[3:]:
        ve = variant_edge(a, b)
        assert ve.has_edge and not ve.never_only

    ds = tmp_path / "rare-char"
    ds.mkdir()
    lines = [json.dumps({"input": {"patch": f"{i}"}, "expected": {"char": g}}, ensure_ascii=False)
             for i, (g, _) in enumerate(cases)]
    (ds / "items.jsonl").write_text("\n".join(lines), encoding="utf-8")

    fake_cv2 = types.SimpleNamespace(IMREAD_GRAYSCALE=0)
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2)
    monkeypatch.setattr(rc, "cv_imread", lambda path, flags: object())
    monkeypatch.setitem(_cv.__dict__, "cnn_candidates_shared", lambda: types.SimpleNamespace(available=True))
    preds = {f"{i}": [{"char": p}] for i, (_, p) in enumerate(cases)}
    monkeypatch.setitem(_cv.__dict__, "rare_for", lambda img, k: preds.pop(next(iter(preds))))

    got = rc.rare_char_recall(root=tmp_path)
    assert got["n"] == 5 and got["hit"] == 2 and got["rate"] == pytest.approx(0.4)


def test_rare_char_recall_falls_back_when_variant_edge_missing(tmp_path, monkeypatch):
    import json
    import sys
    import types
    from guji_manager import _cv

    ds = tmp_path / "rare-char"
    ds.mkdir()
    (ds / "items.jsonl").write_text(
        json.dumps({"input": {"patch": "0"}, "expected": {"char": "爲"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    fake_cv2 = types.SimpleNamespace(IMREAD_GRAYSCALE=0)
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2)
    monkeypatch.setattr(rc, "cv_imread", lambda path, flags: object())
    monkeypatch.delitem(_cv.__dict__, "variant_edge", raising=False)
    monkeypatch.delitem(_cv.__dict__, "are_variants", raising=False)

    def fake_getattr(name):
        if name == "cnn_candidates_shared":
            return lambda: types.SimpleNamespace(available=True)
        if name == "rare_for":
            return lambda img, k: [{"char": "為"}]
        if name == "are_variants":
            return lambda a, b: {a, b} == {"爲", "為"}
        raise AttributeError(name)

    monkeypatch.setattr(_cv, "__getattr__", fake_getattr)
    got = rc.rare_char_recall(root=tmp_path)
    assert got["n"] == 1 and got["hit"] == 1 and got["rate"] == 1.0

