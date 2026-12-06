"""标 main 后的提示：land 对到的包落后、收尾新旧目录并存（GM2 12-06）。"""
from __future__ import annotations

import json

from guji_manager import online_lists as OL


def _ws(tmp_path, landed=None, mixed=False):
    if landed:
        f = tmp_path / "reports" / "01" / "_land" / "landed.json"
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"pack": landed}))
    if mixed:
        b = tmp_path / "products" / "01"
        (b / "char_decide").mkdir(parents=True)
        (b / "seed_admit").mkdir()
        (b / "char_decide" / "p0001.json").write_text("{}")
        (b / "seed_admit" / "p0001.json").write_text("{}")
        (b / "seed_admit" / "p0002.json").write_text("{}")
    return str(tmp_path)


def test_stale_land_hint(tmp_path, monkeypatch):
    monkeypatch.delenv("GUJI_PRODUCTS_DIR", raising=False)
    h = OL.promote_hints("01", "new", _ws(tmp_path, landed="old"))
    assert len(h) == 1 and "uid advance" in h[0] and "old" in h[0]


def test_no_hint_when_current_or_never_landed(tmp_path, monkeypatch):
    monkeypatch.delenv("GUJI_PRODUCTS_DIR", raising=False)
    assert OL.promote_hints("01", "x", _ws(tmp_path, landed="x")) == []
    assert OL.promote_hints("01", "x", None) == []


def test_mixed_dirs_hint(tmp_path, monkeypatch):
    monkeypatch.delenv("GUJI_PRODUCTS_DIR", raising=False)
    h = OL.promote_hints("01", "x", _ws(tmp_path, mixed=True))
    assert len(h) == 1 and "migrate-name" in h[0] and "另有 1 页" in h[0]
