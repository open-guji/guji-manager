"""页图缺了从源件现做（12-24）。"""
from __future__ import annotations

import io
import zipfile

from PIL import Image

from guji_manager.datastore import sources as S


def _source(tmp_path):
    z = tmp_path / "x_tif.zip"
    with zipfile.ZipFile(z, "w") as f:
        for leaf in (1, 2):
            buf = io.BytesIO()
            Image.new("L", (40, 30), 40 * leaf).save(buf, "TIFF")
            f.writestr(f"x_{leaf:04d}.tif", buf.getvalue())
    data = z.read_bytes()
    return z, {"key": "s1", "file": z.name, "sha256": S.sha256(data), "r2": "source/orig/abcdef/01/x_tif.zip"}


def _fetch(z):
    return lambda rec, dest: dest.write_bytes(z.read_bytes())


def test_rebuild_matches_build_from_zip(tmp_path):
    z, rec = _source(tmp_path)
    pages, blobs = S.build_from_zip(z, splits={2: [{"part": "a", "crop": [0, 0, 20, 30]}, {"part": "b", "crop": [20, 0, 20, 30]}]})
    table = S.new_table("abcdef", "01", ws=None, book=None, sources=[rec], pages=pages)
    got = S.rebuild_pages(None, table, set(blobs), workdir=tmp_path / "c", fetch_source=_fetch(z))
    assert got == blobs


def test_rebuild_skips_manual_and_mismatch(tmp_path):
    z, rec = _source(tmp_path)
    pages, blobs = S.build_from_zip(z)
    pages[0] = {**pages[0], "ops": [{"manual": "换图"}]}
    pages[1] = {**pages[1], "sha256": "0" * 64}
    table = S.new_table("abcdef", "01", ws=None, book=None, sources=[rec], pages=pages)
    assert S.rebuild_pages(None, table, {p["sha256"] for p in pages}, workdir=tmp_path / "c", fetch_source=_fetch(z)) == {}


def test_pull_rebuilds_missing_pages(tmp_path, monkeypatch):
    from guji_manager._cv import BlobCache
    z, rec = _source(tmp_path)
    pages, blobs = S.build_from_zip(z)
    table = S.new_table("abcdef", "01", ws=None, book=None, sources=[rec], pages=pages)
    table["rev"] = 1
    cache = BlobCache(tmp_path / "blobs")
    monkeypatch.setattr(cache, "ensure", lambda src, need, **kw: {"missing": sorted(need)})
    real = S.rebuild_pages
    monkeypatch.setattr(S, "rebuild_pages", lambda src, t, shas: real(src, t, shas, workdir=tmp_path / "c", fetch_source=_fetch(z)))
    res = S.pull(None, table, lambda pg: tmp_path / "raw" / f"{pg}.png", cache=cache)
    assert res["written"] == 2 and (tmp_path / "raw" / "1.png").read_bytes() == blobs[pages[0]["sha256"]]
