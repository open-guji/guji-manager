"""``guji collect --auto-h-batches``：定时收单自动带 H- 前缀的手写人裁批（GM4 12-03，GM2 同意）。"""
from __future__ import annotations

from types import SimpleNamespace as NS

from guji_manager import _cv
from guji_manager import collect as C


def _ev(i, batch, key="vol19:158:7:12a", level=None, actor="user", kind="confirm", unit="cell"):
    p = {"level": level or ("human" if actor == "user" else "ai")}
    return NS(id=f"e{i}", batch=batch, kind=kind, actor=actor, ts="2026-11-10T00:00", payload=p,
              target=NS(unit=unit, key=key))


def test_auto_h_batches_only_human_h_prefix_and_book(monkeypatch):
    monkeypatch.setenv("GUJI_AUTO_H_SKIP_WEB", "1")                                           # 退回不带网站票批
    evs = [_ev(1, "H-A24-rollout-fix-1025"), _ev(2, "H-web-vol19-2026-12-03-0100"),          # 网站票批（开关开着）不要
           _ev(3, "zm-ai-confirm-20261202a", level="ai", actor="model"),                     # 非 H- 不要
           _ev(4, "H-ai-guess-1", level="ai", actor="model"),                                # H- 但是 AI 钉不要
           _ev(5, "H-other-book", key="vol20:1:1:1"),                                        # 别的册不要
           _ev(6, "H-page-level", unit="page"), _ev(7, "H-ctx", kind="ctx_ruling"),          # 非格级 confirm 不要
           _ev(8, "H-A24-rollout-fix-1025~u"), _ev(9, "H-A24-rollout-fix-1025")]
    assert C.auto_h_batches("vol19", evs) == ["H-A24-rollout-fix-1025", "H-A24-rollout-fix-1025~u"]


def test_auto_h_batches_includes_web_batches_by_default(monkeypatch):
    monkeypatch.delenv("GUJI_AUTO_H_SKIP_WEB", raising=False)
    evs = [_ev(1, "H-A24-rollout-fix-1025"), _ev(2, "H-web-vol19-2026-12-03-0100"),
           _ev(3, "H-web-vol19-ai", level="ai", actor="model")]                              # AI 钉仍不要
    assert C.auto_h_batches("vol19", evs) == ["H-A24-rollout-fix-1025", "H-web-vol19-2026-12-03-0100"]


def test_batch_cells_only_counts_human(monkeypatch):
    evs = [_ev(1, "B1", key="vol19:1:1:1"), _ev(2, "B1", key="vol19:1:1:2", level="ai", actor="model")]

    class FakeLog:
        def __init__(self, *_a, **_k): ...
        def iter_all(self):
            return iter(evs)

    monkeypatch.setattr(_cv, "EventLog", FakeLog, raising=False)
    monkeypatch.setattr(_cv, "feedback_root", lambda: "/nonexistent", raising=False)
    monkeypatch.setattr(_cv, "book_bindings", lambda book, pages=None, by_u=False, **_k:
                        {e.id: {"status": "valid", "bound": e.target.key} for e in evs}, raising=False)
    monkeypatch.setattr(_cv, "bindings_usable", lambda row, ts: row["bound"] if row else None, raising=False)
    got, miss = C.batch_cells("vol19", ["B1"], None)
    assert got == {"1:1:1": "B1"} and miss == []


def test_orphan_and_env_blacklist_listed_not_taken(monkeypatch):
    evs = [_ev(1, "H-orphan-vol05-1", key="vol05:139:5:21"), _ev(2, "H-keep-1", key="vol05:1:1:1"), _ev(3, "H-bad-2", key="vol05:2:2:2")]
    sk = []
    assert C.auto_h_batches("vol05", evs, sk) == ["H-bad-2", "H-keep-1"] and sk == ["H-orphan-vol05-1"]
    monkeypatch.setenv("GUJI_AUTO_H_EXCLUDE", "H-bad-")
    sk = []
    assert C.auto_h_batches("vol05", evs, sk) == ["H-keep-1"] and sorted(sk) == ["H-bad-2", "H-orphan-vol05-1"]
