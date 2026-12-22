import sys, types
from guji_manager.uid import promote as P


def _patch(monkeypatch, main):
    import guji_manager.uid as U
    import guji_manager.datastore.packs as PK
    monkeypatch.setattr(PK, "main_label", lambda book, *a, **k: main)
    monkeypatch.setattr(U, "canon_book", lambda b: b)
    monkeypatch.setattr(U, "enabled", lambda b: True)
    monkeypatch.setattr(U, "book_enabled", lambda: True)
    monkeypatch.setattr(P, "_db", lambda *a, **k: (True, ""))


def test_non_main_label_blocked_when_pushing(monkeypatch, tmp_path):
    _patch(monkeypatch, "main-A")
    r = P.sync("07", "alt-a5", str(tmp_path), push=True)
    assert r["status"] == "blocked_non_main" and r["main"] == "main-A"


def test_non_main_label_ok_without_push(monkeypatch, tmp_path):
    _patch(monkeypatch, "main-A")
    import guji_manager.datastore.packs as PK
    monkeypatch.setattr(PK, "fetch_products", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("reached fetch")))
    try:
        P.sync("07", "alt-a5", None, push=False)
    except RuntimeError as e:
        assert "reached fetch" in str(e)          # 没被 blocked_non_main 拦，往下走到取包


def test_allow_non_main_passes_guard(monkeypatch, tmp_path):
    _patch(monkeypatch, "main-A")
    import guji_manager.datastore.packs as PK
    monkeypatch.setattr(PK, "fetch_products", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("reached fetch")))
    try:
        P.sync("07", "alt-a5", str(tmp_path), push=True, allow_non_main=True)
    except RuntimeError as e:
        assert "reached fetch" in str(e)


def test_main_unreadable_blocks_when_pushing_but_not_local(monkeypatch, tmp_path):
    _patch(monkeypatch, "main-A")
    import guji_manager.datastore.packs as PK

    def boom(*a, **k):
        raise SystemExit("缺环境变量 GUJI_DATA_TOKEN")
    monkeypatch.setattr(PK, "main_label", boom)
    r = P.sync("07", "L1", str(tmp_path), push=True)
    assert r["status"] == "blocked_main_unreadable"
    monkeypatch.setattr(PK, "fetch_products", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("reached fetch")))
    try:
        P.sync("07", "L1", None, push=False)                      # 不推库的试验路径照旧
    except RuntimeError as e:
        assert "reached fetch" in str(e)
