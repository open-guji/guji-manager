"""bench 拉库后册 yaml 与中心库登记对不上要查出来（12-27 脉经：旧缓存机增量拉不到没带 ws 的 yaml 改动）。"""
import hashlib
import types

from guji_manager.bench import resources as R


class _Src:
    def __init__(self, reg):
        self.reg = reg

    def rows(self, table, ws, cols=(), src_path=None):
        return [{"src_path": p, "sha256": self.reg[p]} for p in (src_path or []) if p in self.reg]


def _setup(tmp_path, monkeypatch, local: dict, reg: dict):
    (tmp_path / "books").mkdir()
    for n, txt in local.items():
        (tmp_path / "books" / n).write_text(txt, encoding="utf-8")
    from guji_manager.datastore import packs
    monkeypatch.setattr(packs, "_client", lambda: _Src({k: hashlib.sha256(v.encode()).hexdigest() for k, v in reg.items()}))


def test_stale_books_reports_mismatch(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, {"1.yaml": "corpus: 3\n", "2.yaml": "corpus: 8\n"},
           {"books/1.yaml": "corpus: 4\n", "books/2.yaml": "corpus: 8\n"})
    assert R.stale_books(tmp_path, "ws1") == ["books/1.yaml"]


def test_stale_books_ok_and_unregistered_ignored(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, {"1.yaml": "a\n", "9.yaml": "x\n"}, {"books/1.yaml": "a\n"})
    assert R.stale_books(tmp_path, "ws1") == []


def test_stale_books_center_unreadable_does_not_block(tmp_path, monkeypatch):
    (tmp_path / "books").mkdir()
    (tmp_path / "books" / "1.yaml").write_text("a\n")
    from guji_manager.datastore import packs

    def boom():
        raise RuntimeError("no token")
    monkeypatch.setattr(packs, "_client", boom)
    assert R.stale_books(tmp_path, "ws1") == []


def test_stroke_moves_not_tracked():
    """笔画归属表是切分管线重算的中间产物，不进库、不算没推的改动（12-28）。"""
    from guji_manager.datastore import scope
    assert scope.classify("corpus/stroke_moves/06.jsonl") is None
    assert scope.classify("corpus/other/06.jsonl") == "corpus_files"
