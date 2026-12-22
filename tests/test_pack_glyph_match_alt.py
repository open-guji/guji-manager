"""final_review.pack._load_steps：glyph_match 的库首位对备选切法列要读 alt_columns（CV3 12-22），不能只读 columns。"""
import json
from guji_manager.final_review import pack


def _w(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def test_alt_column_reads_alt_columns(tmp_path, monkeypatch):
    root = tmp_path / "pk" / "01"
    gm = {"glyph_match": {"columns": [{"col": 3, "chars": [{"id": "01:1:3:1", "candidates": [{"char": "主"}]}]}],
                          "alt_columns": [{"col": 3, "alt_id": "a1", "chars": [{"id": "01:1:3:1", "candidates": [{"char": "备"}]}]}]}}
    _w(root / "glyph_match" / "p0001.json", gm)
    monkeypatch.setattr(pack, "decide_pages", lambda r: [], raising=True)
    import guji_manager.alt_cut as AC
    monkeypatch.setattr(AC, "page_alt_cols", lambda r, p: AC.alt_cols_of_raw([3]))
    _, _, _, g = pack._load_steps(str(tmp_path / "pk"), "01")
    assert g["01:1:3:1"]["candidates"][0]["char"] == "备"
    monkeypatch.setattr(AC, "page_alt_cols", lambda r, p: AC.alt_cols_of_raw([]))
    _, _, _, g = pack._load_steps(str(tmp_path / "pk"), "01")
    assert g["01:1:3:1"]["candidates"][0]["char"] == "主"
