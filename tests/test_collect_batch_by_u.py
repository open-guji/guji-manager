"""``guji collect --batch``：批次人裁按 u 绑格（CV4 12-02，CV0 定）。

殿本 210 格人裁因「图指纹对不上」被绑定表判 review、collect 不落；`book_bindings(..., by_u="prefer")` 按字格身份账 u 绑回原格。
这里只测 collect 把 by_u="prefer" 传给 cv、并按绑定行取格；真书里 5 个样例格的落点见 PR 说明的 dry-run。
"""
from __future__ import annotations

from types import SimpleNamespace as NS

from guji_manager import _cv
from guji_manager import collect as C

#: 殿本 A/B 的 5 个样例格（ai-team domain/CV/A24/ab-human-u-1201）：格号 → 人裁字
CASES = {"vol19:158:7:12a": "額", "vol15:130:2:8": "注", "vol20:170:9:20": "聱", "vol15:44:6:2": "國", "vol01:1:5:2": "策"}


def _ev(i, key):
    return NS(id=f"evt{i}", batch="B1", kind="confirm", ts="2026-11-10T00:00", actor="user", payload={"level": "human"}, target=NS(unit="cell", key=key))


def _install(monkeypatch, by_u_status):
    """by_u_status: 传入 by_u 的值 → 该值下各事件的绑定状态；记下每次调用的 kwargs。"""
    calls = []
    evs = [_ev(i, k) for i, k in enumerate(CASES)]

    class FakeLog:
        def __init__(self, *_a, **_k): ...
        def iter_all(self):
            return iter(evs)

    def fake_bindings(book, pages=None, by_u=False, **_k):
        calls.append(by_u)
        st = by_u_status(by_u)
        return {e.id: {"status": st, "bound": e.target.key} for e in evs}

    monkeypatch.setattr(_cv, "EventLog", FakeLog, raising=False)
    monkeypatch.setattr(_cv, "feedback_root", lambda: "/nonexistent", raising=False)
    monkeypatch.setattr(_cv, "book_bindings", fake_bindings, raising=False)
    monkeypatch.setattr(_cv, "bindings_usable", lambda row, ts: row["bound"] if row and row["status"] in ("valid", "rebound") else None, raising=False)
    return calls


def test_batch_cells_binds_by_u_prefer(monkeypatch):
    calls = _install(monkeypatch, lambda by_u: "valid" if by_u == "prefer" else "review")
    got = {}
    for book in ("vol19", "vol15", "vol20", "vol01"):
        out, miss = C.batch_cells(book, ["B1"], None)
        assert not miss
        got.update({f"{book}:{k}": v for k, v in out.items()})
    assert set(calls) == {"prefer"}                                # 传了 by_u="prefer"
    assert set(got) == set(CASES)                                  # 5 个样例格都落到各自原格


def test_without_by_u_the_cells_would_be_review(monkeypatch):
    """反证：不传 by_u（老行为）这 5 格全是 review，不落——collect 修之前的现象。"""
    _install(monkeypatch, lambda by_u: "valid" if by_u == "prefer" else "review")
    from guji_manager._cv import book_bindings, bindings_usable  # noqa: F401
    rows = _cv.book_bindings("vol15", pages=[1])
    assert all(r["status"] == "review" for r in rows.values())


def test_old_cv_without_by_u_falls_back(monkeypatch):
    """cv < 0.10.5 的 book_bindings 不认 by_u：batch_cells 退回老调法，不整批判「绑定表算不出来」（GM2 审 #1590 补）。"""
    _install(monkeypatch, lambda by_u: "valid")
    evs_bind = _cv.book_bindings

    def old_bindings(book, pages=None, **k):
        if "by_u" in k:
            raise TypeError("book_bindings() got an unexpected keyword argument 'by_u'")
        return evs_bind(book, pages=pages)

    monkeypatch.setattr(_cv, "book_bindings", old_bindings, raising=False)
    out, miss = C.batch_cells("vol15", ["B1"], None)
    assert not miss and set(out) == {"130:2:8", "44:6:2"}
