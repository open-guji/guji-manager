from guji_manager import online_lists as OL


def test_main_cv_version(monkeypatch):
    from guji_manager.datastore import packs
    monkeypatch.setattr(packs, "pack_manifest", lambda b, l, ws=None: {"cv_version": "0.12.1"})
    assert OL._main_cv_version("03", "x", "w") == "0.12.1"
    monkeypatch.setattr(packs, "pack_manifest", lambda b, l, ws=None: {"cv_version": "0.11.30.dev1+gabc"})
    assert OL._main_cv_version("03", "x", "w") is None
    def boom(*a, **k):
        raise RuntimeError("no r2")
    monkeypatch.setattr(packs, "pack_manifest", boom)
    assert OL._main_cv_version("03", "x", "w") is None
