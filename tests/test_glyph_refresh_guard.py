"""刻例换图守卫（GM2 12-22）：殿本 12-06 把邻格的图换进来的情形都应被拦下。"""
from __future__ import annotations

import cv2
import numpy as np
import pytest

import open_guji_cv.steps  # noqa: F401
from open_guji_cv.clustering.glyph_db import GlyphDB
from guji_manager.ops import glyph_refresh as GR


def _png(kind: str, jitter: int = 0) -> bytes:
    img = np.full((80, 80), 255, np.uint8)
    if kind == "box":
        cv2.rectangle(img, (10 + jitter, 10), (70, 70), 0, 6)
    elif kind == "cross":
        cv2.line(img, (10, 40 + jitter), (70, 40), 0, 6)
        cv2.line(img, (40 + jitter, 10), (40, 70), 0, 6)
    else:
        cv2.line(img, (10, 10 + jitter), (70, 70), 0, 6)
    return cv2.imencode(".png", img)[1].tobytes()


@pytest.fixture
def dbp(tmp_path):
    p = tmp_path / "g.db"
    g = GlyphDB(p)
    for i in range(3):      # 「口」：3 个稳定人裁刻例
        assert g.admit_instance(f"v2:b:1:{i + 1}:1", "口", _png("box", i), provenance="human", edition_tag="b", page="1", col=i + 1, idx=1)
    # 被测实例：库里这张（旧图）是对的口
    assert g.admit_instance("v2:b:2:1:1", "口", _png("box", 3), provenance="human", edition_tag="b", page="2", col=1, idx=1)
    g.conn.commit()
    g.close()
    return p


def _rows(png, u="u1", key="v2:b:2:1:1"):
    return [{"key": key, "char": "口", "u": u, "png": png}]


def _cell_of(u):
    return {"u1": "b:2:1:1"}.get(u)


def test_neighbour_char_image_blocked(dbp):        # 换成邻格的「叉」：比旧图差 → 拦
    r = GR.run(dbp, _rows(_png("cross")), cell_of_u=_cell_of)
    assert r[0]["verdict"] == "block" and r[0]["reason"] == "worse"


def test_same_char_image_passes(dbp):
    r = GR.run(dbp, _rows(_png("box", 2)), cell_of_u=_cell_of)
    assert r[0]["verdict"] == "refresh"


def test_no_u_or_u_mismatch_blocked(dbp):
    assert GR.run(dbp, _rows(_png("box", 2), u=None), cell_of_u=_cell_of)[0]["reason"] == "no_u"
    assert GR.run(dbp, _rows(_png("box", 2), u="u9"), cell_of_u=_cell_of)[0]["reason"] == "u_mismatch"
    assert GR.run(dbp, _rows(_png("box", 2), u="u1", key="v2:b:2:2:1"), cell_of_u=_cell_of)[0]["reason"] in ("u_mismatch", "no_instance")


def test_no_stable_exemplar_blocked(tmp_path):
    p = tmp_path / "g2.db"
    g = GlyphDB(p)
    assert g.admit_instance("v2:b:2:1:1", "口", _png("box"), provenance="human", edition_tag="b", page="2", col=1, idx=1)
    g.conn.commit(); g.close()
    assert GR.run(p, _rows(_png("box", 2)), cell_of_u=_cell_of)[0]["reason"] == "no_stable"


def test_dry_run_default_and_apply_keeps_old(dbp, tmp_path):
    new = _png("box", 2)
    GR.run(dbp, _rows(new), cell_of_u=_cell_of, out_dir=tmp_path / "o")
    import sqlite3
    sha0 = GR.sha(sqlite3.connect(dbp).execute("SELECT patch_png FROM instances WHERE instance_id='v2:b:2:1:1'").fetchone()[0])
    r = GR.run(dbp, _rows(new), cell_of_u=_cell_of, apply=True, out_dir=tmp_path / "o")
    assert r[0]["verdict"] == "refreshed"
    assert (tmp_path / "o" / "old_png" / f"{sha0}.png").is_file() and (tmp_path / "o" / "refresh_plan.tsv").is_file()
    assert GR.sha(sqlite3.connect(dbp).execute("SELECT patch_png FROM instances WHERE instance_id='v2:b:2:1:1'").fetchone()[0]) != sha0


def test_apply_needs_out_dir(dbp):
    with pytest.raises(ValueError):
        GR.run(dbp, _rows(_png("box", 2)), cell_of_u=_cell_of, apply=True)


def test_stable_excludes_1206_batches_and_ref_png(dbp):
    import sqlite3
    c = sqlite3.connect(dbp)
    c.execute("UPDATE instances SET updated_at='2026-12-06T11:25:17+00:00' WHERE instance_id='v2:b:1:1:1'")
    c.commit()
    assert len(GR.stable_pngs(c, "v2:b:2:1:1", "口")) == 2
    assert len(GR.stable_pngs(c, "v2:b:2:1:1", "口", exclude_prefixes=())) == 3
    snap = {"v2:b:1:2:1": _png("cross")}          # 钉住快照里只有一个实例有原图，且图与库里现图不同
    got = GR.stable_pngs(c, "v2:b:2:1:1", "口", ref_png=snap.get)
    assert got == [_png("cross")]


def test_compare_blocks_worse_and_passes_better():
    st = [_png("box", 0), _png("box", 1)]
    assert GR.compare(_png("box", 3), _png("cross"), st, lambda x: x)[2] == "worse"
    assert GR.compare(_png("cross"), _png("box", 3), st, lambda x: x)[2] == "ok"
