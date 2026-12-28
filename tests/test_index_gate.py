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
    monkeypatch.setattr(G, "enabled", lambda: False)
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


def test_table_source_and_verify_for_pack(monkeypatch, tmp_path):
    import json
    import numpy as np
    chars = list("天地玄")
    mat = np.eye(3, 4, dtype=np.float32)
    pk = _pack(chars, mat)
    pk.version = "emb-a"
    f = tmp_path / "emb_k.npz"
    _save(f, chars, mat)
    assert G.table_source(f, pk) == "现建"
    (tmp_path / "emb_k.npz.source.json").write_text(json.dumps({"emb": "emb-a"}))
    assert G.table_source(f, pk) == "拉取"
    monkeypatch.setattr(G, "_BOOK_STAMP", {})
    monkeypatch.setattr(G, "verify_book", lambda book, pack=None: [
        {"table": "base", "n": 3, "expect": 3, "digest": "d", "source": "现建", "ok": True, "why": ""}])
    G.verify_for_pack("b")
    assert G._BOOK_STAMP["b"][0]["source"] == "现建"
    monkeypatch.setattr(G, "verify_book", lambda book, pack=None: [
        {"table": "base", "n": 2, "expect": 3, "digest": "d", "source": "现建", "ok": False, "why": "条数"}])
    with pytest.raises(G.IndexGateError, match="不存包"):
        G.verify_for_pack("b")


def test_pull_missing_skips_when_chars_outside_pack(monkeypatch, tmp_path):
    import numpy as np
    from guji_manager import _cv
    chars = list("天地")
    pk = SimpleNamespace(version="emb-a", failed=set(), index={"天": 0, "地": 1}, mat=np.eye(2, 4, dtype=np.float32))

    def mat_(cs, compute=None):
        miss = [c for c in cs if c not in pk.index]
        if miss:
            raise KeyError("包外 " + "".join(miss))
        return np.stack([pk.mat[pk.index[c]] for c in cs]), list(cs)
    pk.materialize = mat_
    saved = []
    inst = SimpleNamespace(emb_index_key=lambda cs: ("k", tmp_path / f"emb_{len(cs)}.npz", None))
    from guji_manager.ops import index_gate as mod
    monkeypatch.setattr(_cv, "book_charsets", lambda b, c: (tuple("天地"), tuple("天地龘"), None))
    monkeypatch.setattr(_cv, "book_corpus", lambda b: None)
    monkeypatch.setattr(_cv, "clustering_cnn_candidates", SimpleNamespace(
        CnnCandidates=lambda ckpt=None: inst, DEFAULT_CKPT=None,
        _save_emb_index=lambda f, m, n: saved.append((f.name, len(n)))))
    got = mod.pull_missing("b", pack=pk, log=lambda *a, **k: None)
    assert got == ["base"] and saved == [("emb_2.npz", 2)]


def test_verify_book_stops_when_release_pack_unavailable(monkeypatch):
    """拉不到发布版向量包 → 停（IndexGateError），不放行：存包测试用假包绕开这一核，闸本身仍是这条行为。"""
    from guji_manager._cv import clustering_emb_pack as emb_pack
    monkeypatch.setattr(emb_pack, "load_current", lambda *a, **k: None)
    with pytest.raises(G.IndexGateError, match="拉不到发布版向量包"):
        G.verify_book("whatever")
    monkeypatch.setattr(G, "enabled", lambda: True)
    with pytest.raises(G.IndexGateError):
        G.verify_for_pack("whatever")
