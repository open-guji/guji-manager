"""guji_manager.hooks：经入口点 `guji.hooks` 给 cv 的 `guji` 命令登记钩子（拆分 P4）。"""
from __future__ import annotations

from importlib.metadata import entry_points
from types import SimpleNamespace

from guji_manager import hooks as H


def test_entry_point_registered():
    assert any(ep.value == "guji_manager.hooks:register" for ep in entry_points(group="guji.hooks"))


def test_register_fills_all_points():
    got = {}
    H.register(SimpleNamespace(add=lambda point, fn: got.setdefault(point, []).append(fn)))
    assert set(got) == {"startup", "prepare", "finished", "status"}


def test_prepare_skips_rare_index_unless_step_runs(monkeypatch):
    monkeypatch.setattr("guji_manager.ops.index_gate.enabled", lambda: False)
    calls = []
    for name in ("ensure_glyph_pin", "ensure_model_pin", "ensure_corpus_files"):
        monkeypatch.setattr(H.prep, name, lambda book, n=name: calls.append(n))
    monkeypatch.setattr(H.prep, "ensure_rare_index", lambda book_id, jobs=1: calls.append(("rare", jobs)))
    book = SimpleNamespace(id="vol01")
    H.prepare(book, ["glyph_match"], 2)
    assert calls == ["ensure_glyph_pin", "ensure_model_pin", "ensure_corpus_files"]
    calls.clear()
    H.prepare(book, ["rare_candidates"], 3)
    assert calls[-1] == ("rare", 3)


def test_finished_packs_only_when_ok(monkeypatch):
    calls = []
    monkeypatch.setattr(H.prep, "auto_pack", lambda *a: calls.append("pack"))
    monkeypatch.setattr(H.prep, "print_unpacked", lambda book, store: calls.append("note"))
    eng = SimpleNamespace(book=SimpleNamespace(id="vol01"), store=None)
    H.finished(SimpleNamespace(), eng, ["a"], False)
    assert calls == ["note"]
    calls.clear()
    H.finished(SimpleNamespace(), eng, ["a"], True)
    assert calls == ["pack", "note"]


def test_status_rows_keys(monkeypatch):
    monkeypatch.setattr(H, "_closure_gaps", lambda b, p, s: ([], []))
    monkeypatch.setattr(H, "_vision_pending", lambda b, p, s: None)
    monkeypatch.setattr(H, "_corpus_repo_drift", lambda b: None)
    rows = H.status("vol01", [1], None)
    assert [r[0] for r in rows] == ["closure_gaps", "closure_mismatches", "vision_pending", "corpus_repo_drift", None]
    assert all(callable(r[2]) for r in rows)


def _scratch_eng(root):
    return SimpleNamespace(book=SimpleNamespace(id="vol01"), store=SimpleNamespace(root=root))


def test_scratch_run_skips_pack_backfill_and_uid(monkeypatch, tmp_path):
    """产物目录不是工作区 products（cv code_equiv 每臂的临时目录）：不存包、不回库、不入字格身份账（12-01 CV0 全唐文 001 多入 195 行）。"""
    calls = []
    monkeypatch.setattr(H.prep, "auto_pack", lambda *a: calls.append("pack"))
    monkeypatch.setattr(H.prep, "print_unpacked", lambda book, store: calls.append("note"))
    monkeypatch.setattr(H, "_uid_advance", lambda eng: calls.append("uid"))
    monkeypatch.delenv("GUJI_SCRATCH_RUN", raising=False)
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GUJI_PRODUCTS_DIR", str(tmp_path / "tmp_products"))
    H.finished(SimpleNamespace(), _scratch_eng(tmp_path / "tmp_products"), ["a"], True)
    assert calls == ["note"]
    import os
    assert os.environ["GUJI_PRODUCTS_DIR"] == str(tmp_path / "tmp_products")   # 算缺省目录时临时拿掉的变量要还原


def test_scratch_run_flags(monkeypatch, tmp_path):
    eng = _scratch_eng(tmp_path / "p")
    monkeypatch.delenv("GUJI_PRODUCTS_DIR", raising=False)
    monkeypatch.delenv("GUJI_SCRATCH_RUN", raising=False)
    assert H._scratch_run(eng) is None                       # 没改产物目录：正式跑
    monkeypatch.setenv("GUJI_SCRATCH_RUN", "1")
    assert H._scratch_run(eng)
    monkeypatch.setenv("GUJI_SCRATCH_RUN", "0")
    monkeypatch.setenv("GUJI_PRODUCTS_DIR", str(tmp_path / "elsewhere"))
    assert H._scratch_run(eng) is None                       # 明说正式产物：照旧入账


def test_products_dir_same_as_workspace_is_not_scratch(monkeypatch, tmp_path):
    from guji_manager._cv import products_root
    monkeypatch.delenv("GUJI_SCRATCH_RUN", raising=False)
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.delenv("GUJI_PRODUCTS_DIR", raising=False)
    canon = products_root()
    monkeypatch.setenv("GUJI_PRODUCTS_DIR", str(canon))
    assert H._scratch_run(_scratch_eng(canon)) is None


def test_prepare_pulls_emb_pack_for_on_demand_3c(monkeypatch):
    """按需 3c（glyph_candidate_late，CV3 12-22）同样要全字表向量包。"""
    calls = []
    monkeypatch.setattr("guji_manager.ops.index_gate.enabled", lambda: False)
    for name in ("ensure_glyph_pin", "ensure_model_pin", "ensure_corpus_files"):
        monkeypatch.setattr(H.prep, name, lambda book: None)
    monkeypatch.setattr(H.prep, "ensure_emb_pack", lambda: calls.append("emb"))
    book = SimpleNamespace(id="vol01")
    H.prepare(book, ["glyph_candidate_late"], 1)
    H.prepare(book, ["glyph_candidate"], 1)
    H.prepare(book, ["glyph_final"], 1)
    assert calls == ["emb", "emb"]
