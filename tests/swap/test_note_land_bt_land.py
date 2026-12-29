"""CV0 12-29：书文落成后看板记 bt.land（据以落的包标签；补丁 kind=patch），scada ILK-13 拿它比 a31.main。"""
import json
import sys
import types

from guji_manager import online_lists as OL
from guji_manager.swap import booktext as B


class _Con:
    def __init__(self, sink):
        self.sink = sink

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, args):
        self.sink.append((sql, args))


def _fake_cv(monkeypatch, sink):
    m = types.ModuleType("guji_manager._cv")
    m.connect = lambda: _Con(sink)
    monkeypatch.setitem(sys.modules, "guji_manager._cv", m)


def test_record_land_writes_extra(monkeypatch):
    sink = []
    _fake_cv(monkeypatch, sink)
    monkeypatch.setenv("GUJI_DATA_TOKEN", "x")
    monkeypatch.setattr(OL, "board_ident", lambda book, ws=None: ("bid1", "03"))
    OL.record_land("03", "cv0.12.20-r2", kind="patch", source="land-web", commit="abcdef1234567890")
    (sql, (bid, ch, payload, who)), = sink
    assert "put_volume" in sql and (bid, ch, who) == ("bid1", "03", "A31")
    rec = json.loads(payload)["extra"]["bt.land"]
    assert rec["label"] == "cv0.12.20-r2" and rec["kind"] == "patch" and rec["source"] == "land-web"
    assert rec["commit"] == "abcdef123456" and rec["at"].endswith("Z")


def test_record_land_never_raises_and_skips_without_token(monkeypatch):
    monkeypatch.delenv("GUJI_DATA_TOKEN", raising=False)
    monkeypatch.delenv("GUJI_DATA_SQLITE", raising=False)
    monkeypatch.setattr(OL, "board_ident", lambda *a, **k: 1 / 0)
    OL.record_land("03", "x", kind="swap")      # 不抛
    OL.record_land("03", "", kind="swap")


def test_note_land_reads_pack_label(tmp_path, monkeypatch):
    d = tmp_path / "products" / "03"
    d.mkdir(parents=True)
    (d / ".pack.json").write_text(json.dumps({"label": "cv0.12.21-main"}), encoding="utf-8")
    monkeypatch.setattr(B, "pack_dir_of", lambda ws, ch: d)
    got = []
    monkeypatch.setattr(OL, "record_land", lambda book, lab, **k: got.append((book, lab, k["kind"], k["source"])))
    B.note_land(tmp_path, "03", "03", merge=True, source="land-text", commit="c1")
    B.note_land(tmp_path, "03", "03", merge=False, source="land-web")
    assert got == [("03", "cv0.12.21-main", "swap", "land-text"), ("03", "cv0.12.21-main", "patch", "land-web")]
    monkeypatch.setattr(B, "pack_dir_of", lambda ws, ch: None)
    B.note_land(tmp_path, "03", "03", merge=True)      # 没包目录：只提示，不记
    assert len(got) == 2
