"""出包前检查：字体齐、罕见字索引版本对上发布版，否则停单（CV0 12-25）。"""
from types import SimpleNamespace

import pytest

from guji_manager import hooks as H
from guji_manager.ops import index_gate as G


def _st(monkeypatch, seq):
    it = iter(seq)
    monkeypatch.setattr(G, "state", lambda: next(it))


def _s(cur="emb-a", pub=("emb-a",), miss=()):
    return {"current": cur, "published": list(pub), "fonts_missing": list(miss),
            "ok": not miss and cur in pub}


def test_ok_passes(monkeypatch):
    _st(monkeypatch, [_s()])
    assert G.ensure(log=lambda *a, **k: None)["ok"]


def test_missing_font_fetched_then_ok(monkeypatch):
    _st(monkeypatch, [_s(cur="emb-x", miss=["fonts/a.ttf"]), _s()])
    got = []
    G.ensure(log=lambda *a, **k: None, fetch=lambda kind: got.append(kind) or {"not_in_r2": []})
    assert got == ["font"]


def test_fetch_fails_stops(monkeypatch):
    _st(monkeypatch, [_s(cur="emb-x", miss=["fonts/a.ttf"])])

    def boom(kind):
        raise OSError("no token")
    with pytest.raises(G.IndexGateError, match="取不回"):
        G.ensure(log=lambda *a, **k: None, fetch=boom)


def test_still_missing_after_fetch_stops(monkeypatch):
    _st(monkeypatch, [_s(cur="emb-x", miss=["fonts/a.ttf"]), _s(cur="emb-x", miss=["fonts/a.ttf"])])
    with pytest.raises(G.IndexGateError, match="字体仍缺"):
        G.ensure(log=lambda *a, **k: None, fetch=lambda kind: {"not_in_r2": ["a"]})


def test_version_mismatch_stops(monkeypatch):
    _st(monkeypatch, [_s(cur="emb-new", pub=("emb-a",))])
    with pytest.raises(G.IndexGateError, match="对不上发布版"):
        G.ensure(log=lambda *a, **k: None)


def test_unknown_state_stops(monkeypatch):
    def boom():
        raise RuntimeError("x")
    monkeypatch.setattr(G, "state", boom)
    with pytest.raises(G.IndexGateError, match="算不出来"):
        G.ensure(log=lambda *a, **k: None)


def test_check_only_for_rare_steps(monkeypatch):
    monkeypatch.setattr(G, "ensure", lambda log=print: pytest.fail("不该检查"))
    assert G.check(["glyph_match"]) is None
    monkeypatch.setenv("GUJI_INDEX_GATE", "0")
    assert G.check(["rare_candidates"]) is None


def test_prepare_exits_when_gate_fails(monkeypatch):
    for name in ("ensure_glyph_pin", "ensure_model_pin", "ensure_corpus_files"):
        monkeypatch.setattr(H.prep, name, lambda book, n=name: None)
    monkeypatch.setattr(H.prep, "ensure_rare_index", lambda *a, **k: pytest.fail("不许往下建"))
    _st(monkeypatch, [_s(cur="emb-new")])
    with pytest.raises(SystemExit) as e:
        H.prepare(SimpleNamespace(id="v"), ["rare_candidates"], 1)
    assert e.value.code == 2


def test_stamp_records_version(monkeypatch):
    monkeypatch.setattr(G, "_STAMP", {})
    _st(monkeypatch, [_s()])
    assert G.stamp() == {"version": "emb-a", "published": ["emb-a"], "fonts_missing": 0, "ok": True}
    monkeypatch.setattr(G, "_STAMP", {})
    monkeypatch.setattr(G, "state", lambda: (_ for _ in ()).throw(RuntimeError("x")))
    assert "unknown" in G.stamp()


def _pack(chars, mat, failed=()):
    return SimpleNamespace(index={c: i for i, c in enumerate(chars)}, mat=mat, failed=set(failed))


def _save(path, names, mat):
    import numpy as np
    np.savez(path, mat=mat.astype(np.float32), chars=np.array(names))


def test_verify_table_content(tmp_path):
    import numpy as np
    rng = np.random.default_rng(0)
    chars = list("天地玄黃宇宙")
    mat = rng.normal(size=(6, 8)).astype(np.float32)
    pk = _pack(chars, mat, failed=["宙"])
    cs = tuple(chars)
    ok = tmp_path / "ok.npz"
    _save(ok, chars[:5], mat[:5] + 0.003)        # int8 量化级的差，放行
    r = G.verify_table(ok, cs, pk)
    assert r["ok"] and r["n"] == 5 and r["expect"] == 5 and r["digest"]
    cut = tmp_path / "cut.npz"
    _save(cut, chars[:3], mat[:3])
    assert not G.verify_table(cut, cs, pk)["ok"]                # 缺行
    bad = tmp_path / "bad.npz"
    m2 = mat[:5].copy()
    m2[1] += 0.5                                                # 残缺字体：均值向量整体偏
    _save(bad, chars[:5], m2)
    r = G.verify_table(bad, cs, pk)
    assert not r["ok"] and r["bad_rows"] == 1
    assert G.verify_table(tmp_path / "none.npz", cs, pk)["why"] == "索引文件不在"
