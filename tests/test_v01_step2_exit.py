"""2d 出口判停闸里的 2b 切分硬闸、2d 按对分类器两项（launch/step2_exit.py）。"""
from __future__ import annotations

import json

from guji_manager import seg_hardgate
from guji_manager.launch import step2_exit as S

PAIR_ON = {"effective": {"params": {"glyph_match": {"stages": {"pair": {"model": "models/x/pair_clf.json"}}}}}}


def _evidence(ws, pack):
    seg_hardgate.record(ws, "01", pack=pack, col_exact=0.98, pinned_exact=1.0, seg_open=0, zoom=1.0, zoom_note="逐格看过")


def test_hardgate_missing_is_a_problem(tmp_path):
    bad = S.hardgate_problems(tmp_path, "01", "p1")
    assert bad and "没有切分硬闸证据" in bad[0]


def test_hardgate_must_measure_this_pack(tmp_path):
    _evidence(tmp_path, "p0")
    bad = S.hardgate_problems(tmp_path, "01", "p1")
    assert len(bad) == 1 and "p0" in bad[0] and "p1" in bad[0]
    _evidence(tmp_path, "p1")
    assert S.hardgate_problems(tmp_path, "01", "p1") == []


def test_pair_problems():
    assert S.pair_problems(PAIR_ON) == []
    assert S.pair_problems({"effective": {"params": {}}})


def test_check_blocks_and_waives(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(S, "effective_config", lambda *a: PAIR_ON)
    out = tmp_path / "out"
    assert S.check("py", tmp_path, "01", "p1", {}, out) is False
    assert "2b 切分硬闸没过" in capsys.readouterr().out
    assert S.check("py", tmp_path, "01", "p1", {}, out, allow_no_hardgate="人定放行") is True
    doc = json.loads((out / "step2_exit.json").read_text(encoding="utf-8"))
    assert doc["2b"]["waived"] == "人定放行" and doc["2d"] == {"problems": [], "waived": ""}


def test_check_fails_closed_when_config_unreadable(tmp_path, monkeypatch):
    def boom(*a):
        raise RuntimeError("no books/")

    monkeypatch.setattr(S, "effective_config", boom)
    _evidence(tmp_path, "p1")
    assert S.check("py", tmp_path, "01", "p1", {}, tmp_path / "out") is False
