"""0.8.206：读排除名单时护住真字（用户 12-28，认不出不改字）。真实 12 格的形状见 ai-team 书文真字却在排除名单-1228.tsv。"""
import json
from types import SimpleNamespace as NS

from guji_manager.feedback import figures as F


def _row(unk=None, alt=None):
    ev = []
    if unk:
        ev.append(f"unk={unk}")
    if alt:
        ev.append(f"alt={alt}")
    return {"reason": "figure", "evidence": ev}


def _ev(key, v, ts, **p):
    return NS(kind="confirm", payload={"v": v, **p}, target=NS(key=key), ts=ts, id=f"e{ts}", level="human", actor="user", seq=1)


def _patch(monkeypatch, rows, evs):
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "load_exclusions", lambda path: rows, raising=False)
    monkeypatch.setattr(cv, "default_path", lambda: "x", raising=False)
    monkeypatch.setattr(cv, "iter_events_readonly", lambda log: evs, raising=False)
    monkeypatch.setattr(cv, "EventLog", lambda: None, raising=False)
    monkeypatch.setattr(cv, "replay_key", lambda e: e.ts, raising=False)
    monkeypatch.setattr("guji_manager.feedback.levels.counts_as_pin", lambda e: True)


def test_unrec_cell_with_real_text_char_is_skipped_and_reported(monkeypatch):
    _patch(monkeypatch, {"022:146:5:12": _row(unk="无法识别")}, [])
    sk = []
    out = F.figure_cells("022", text_char_of=lambda k: "䴬", skipped=sk)
    assert out == {} and sk == ["022:146:5:12"]


def test_unrec_cell_with_placeholder_text_still_unk(monkeypatch):
    _patch(monkeypatch, {"022:146:5:12": _row(unk="无法识别")}, [])
    out = F.figure_cells("022", text_char_of=lambda k: "□")
    assert isinstance(out["022:146:5:12"], F.UnkDesc)                  # 书文本来是 □：照旧标 unk


def test_real_nonchar_figure_still_written_even_if_text_has_char(monkeypatch):
    _patch(monkeypatch, {"022:1:1:1": _row(alt="图形符号")}, [])
    out = F.figure_cells("022", text_char_of=lambda k: "字")
    assert out == {"022:1:1:1": "图形符号"}                             # 真非字（符号、篆字）照旧


def test_unreadable_text_char_does_not_crash_and_keeps_old_behavior(monkeypatch):
    _patch(monkeypatch, {"022:146:5:12": _row(unk="无法识别")}, [])
    def boom(k): raise OSError("x")
    out = F.figure_cells("022", text_char_of=boom)
    assert "022:146:5:12" in out


def test_later_human_char_overrides_old_exclusion_row(monkeypatch):
    k = "035:143:1:14"
    _patch(monkeypatch, {k: _row()}, [_ev(k, "figure", "2026-12-05"), _ev(k, "confirm", "2026-12-20", shape="隸")])
    sk = []
    assert F.figure_cells("035", skipped=sk) == {} and sk == [k]


def test_figure_after_char_still_excluded(monkeypatch):
    k = "035:143:1:14"
    _patch(monkeypatch, {k: _row()}, [_ev(k, "confirm", "2026-12-01", shape="隸"), _ev(k, "figure", "2026-12-20")])
    assert k in F.figure_cells("035")
