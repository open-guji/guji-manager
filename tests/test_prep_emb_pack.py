"""ensure_emb_pack：跑 glyph_candidate 前拉全字表向量包，失败只提示不挡跑批。"""
import sys
import types

from guji_manager.ops import prep


def _fake(monkeypatch, load):
    import guji_manager._cv as cv
    mod = types.SimpleNamespace(load_current=load)
    monkeypatch.setattr(cv, "clustering_emb_pack", mod, raising=False)
    monkeypatch.delenv("GUJI_NO_RARE_INDEX_PREP", raising=False)


def test_hit(monkeypatch):
    _fake(monkeypatch, lambda: object())
    assert prep.ensure_emb_pack(lambda *a, **k: None) is True


def test_missing_and_error_never_raise(monkeypatch):
    msgs = []
    _fake(monkeypatch, lambda: None)
    assert prep.ensure_emb_pack(lambda m, **k: msgs.append(m)) is False
    def boom():
        raise OSError("net")
    _fake(monkeypatch, boom)
    assert prep.ensure_emb_pack(lambda m, **k: msgs.append(m)) is False
    assert len(msgs) == 2


def test_switch_off(monkeypatch):
    _fake(monkeypatch, lambda: (_ for _ in ()).throw(AssertionError))
    monkeypatch.setenv("GUJI_NO_RARE_INDEX_PREP", "1")
    assert prep.ensure_emb_pack() is False
