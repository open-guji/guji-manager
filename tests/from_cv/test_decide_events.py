"""收尾步事件读口与待审格对两个收尾名并认（原 cv `tests/decide/test_decide_name_compat.py` 中
`feedback/decide_events`、`feedback/pending_cells` 的部分，12-07 随模块搬来）。自造产物与事件。"""
import json
from pathlib import Path

from open_guji_cv.feedback.events import EventTarget, make_event
from open_guji_cv.products.kinds.recog import AdmitRec, ColumnAdmit, PageAdmit
from open_guji_cv.products.manifest import ManifestEntry
from open_guji_cv.products.store import ProductStore

from guji_manager.feedback.decide_events import decided_view, invalidate_final, ruling_by_u
from guji_manager.feedback.pending_cells import machine_pending

BOOK = "vol01"


def _page(page=1) -> PageAdmit:
    ev = {"ask": {"group": "日曰", "left": "子", "right": "云"}, "vis_ctx": {"v": 1, "cand": ["曰"]}}
    return PageAdmit(page=page, n_auto=1, n_review=1, columns=[ColumnAdmit(col=1, chars=[
        AdmitRec(id=f"{BOOK}:{page}:1:1", slot=1, admit=True, char="曰", channel="match_ref", provenance="match", evidence=ev),
        AdmitRec(id=f"{BOOK}:{page}:1:2", slot=2, admit=False, doubts=["abstain:group"], evidence=ev)])])


def _write_old(root: Path, pages=(1, 2)) -> ProductStore:
    st = ProductStore(root)
    for p in pages:
        _, sha = st.write(BOOK, "seed_admit", f"p{p:04d}", {"seed_admit": _page(p)})
        st.manifest(BOOK, "seed_admit").put(ManifestEntry(key=f"p{p:04d}", fingerprint=f"fp{p}", sha256=sha, params_hash="ph",
                                                          upstream={"glyph_match": "g"}))
    return st


def test_pending_cells_reads_both_dirs_and_has_reason_fields(tmp_path):
    _write_old(tmp_path)
    cells, n_review, every = machine_pending(tmp_path, BOOK)
    assert [c["cell"] for c in cells] == ["1:1:2", "2:1:2"] and n_review == 2
    for c in cells:                                                       # 值本版一律 None，字段在（P3a-1）
        assert c["pending_reason"] is None and c["pending_reason_detail"] is None and c["form_src"] is None
    (tmp_path / BOOK / "seed_admit").rename(tmp_path / BOOK / "char_decide")
    for f in (tmp_path / BOOK / "char_decide").glob("p*.json"):           # 页键也换新名
        f.write_text(json.dumps({"char_decide": json.loads(f.read_text(encoding="utf-8"))["seed_admit"]}), encoding="utf-8")
    cells2, n2, every2 = machine_pending(tmp_path, BOOK)
    assert cells2 == cells and n2 == n_review and every2 == every


# ── 事件读口：新旧事件名查询结果相同 ─────────────────────────────────

def _ev(batch, seq, step, cell, ts, u=None, v="a"):
    return make_event(batch, seq, "confirm", EventTarget(step=step, unit="cell", key=cell, book=BOOK), {"v": v, **({"u": u} if u else {})}, ts=ts)


def test_event_queries_same_for_old_and_new_step_name():
    old = [_ev("b1", 1, "seed_admit", f"{BOOK}:1:1:1", "2026-11-01T00:00:00", u=5, v="x"),
           _ev("b1", 2, "seed_admit", f"{BOOK}:1:1:2", "2026-11-01T00:00:01", v="y")]
    new = [_ev("b1", 1, "char_decide", f"{BOOK}:1:1:1", "2026-11-01T00:00:00", u=5, v="x"),
           _ev("b1", 2, "char_decide", f"{BOOK}:1:1:2", "2026-11-01T00:00:01", v="y")]
    flat = lambda d: {k: (e.payload, e.ts) for k, e in d.items()}
    assert flat(decided_view(old)) == flat(decided_view(new)) and len(decided_view(old)) == 2
    assert flat(ruling_by_u(old)) == flat(ruling_by_u(new)) == flat(ruling_by_u(old + new)) and (BOOK, 5) in ruling_by_u(old)


def test_later_wins_across_names_both_directions():
    cell = f"{BOOK}:1:1:1"
    a = _ev("b1", 1, "seed_admit", cell, "2026-11-01T00:00:00", v="old")
    b = _ev("b2", 1, "char_decide", cell, "2026-11-02T00:00:00", v="new")
    assert decided_view([a, b])[cell].payload["v"] == "new"                # 后到的新名盖旧名
    assert decided_view([b, a])[cell].payload["v"] == "new"                # 与到达顺序无关，按 ts
    c = _ev("b3", 1, "seed_admit", cell, "2026-11-03T00:00:00", v="newest")
    assert decided_view([a, b, c])[cell].payload["v"] == "newest"          # 后到的旧名也盖新名
    other = _ev("b4", 1, "align_ref", cell, "2026-11-09T00:00:00", v="zzz")
    assert decided_view([a, b, other])[cell].payload["v"] == "new"         # 别的步的事件不混进来


def test_invalidate_hits_both_dirs(tmp_path):
    st = _write_old(tmp_path)
    st.manifest(BOOK, "char_decide").put(ManifestEntry(key="p0001", fingerprint="f", sha256="s"))
    assert invalidate_final(st, BOOK, "p0001", "人裁") == ["char_decide", "seed_admit"]
    assert st.manifest(BOOK, "seed_admit").get("p0001").invalidated and st.manifest(BOOK, "char_decide").get("p0001").invalidated
    assert invalidate_final(st, BOOK, "p0009", "x") == []                  # 没产物的页：没什么可失效


def test_products_io_invalidate_uses_local_copy(tmp_path):
    from guji_manager import products_io
    st = _write_old(tmp_path)
    assert products_io.invalidate_decide(st, BOOK, "p0001", "人裁") is True
    assert products_io.invalidate_decide(st, BOOK, "p0009", "x") is False

