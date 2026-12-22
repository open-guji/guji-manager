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


def test_pending_alt_from_products_reads_alt_columns(tmp_path, monkeypatch):
    from guji_manager import cli_pending as CP
    import guji_manager.alt_cut as AC
    gm = {"glyph_match": {"columns": [{"col": 3, "chars": [{"id": "04:1:3:1", "candidates": [["主", 0.9]]}]}],
                          "alt_columns": [{"col": 3, "alt_id": "a1", "chars": [{"id": "04:1:3:1", "candidates": [["备", 0.9]]}]}]}}
    _w(tmp_path / "products" / "04" / "glyph_match" / "p0001.json", gm)
    monkeypatch.setattr(AC, "page_alt_cols", lambda r, p: AC.alt_cols_of_raw([3]))
    assert CP._alt_from_products(tmp_path, "04", "1:3:1")[0]["c"] == "备"
    monkeypatch.setattr(AC, "page_alt_cols", lambda r, p: AC.alt_cols_of_raw([]))
    assert CP._alt_from_products(tmp_path, "04", "1:3:1")[0]["c"] == "主"


def test_glyph_match_columns_helper_gives_one_current_copy_per_id(tmp_path, monkeypatch):
    """统一取列函数：备选列同号格只给现行一份（collect._cell_rulings 现在走它；以前递归扫整个文件，主切法那份会覆盖／混进来）。"""
    from guji_manager import collect as C
    import guji_manager.alt_cut as AC
    gm = {"glyph_match": {"columns": [{"col": 3, "chars": [{"id": "01:1:3:1", "candidates": [["主", 0.9]]}]}],
                          "alt_columns": [{"col": 3, "alt_id": "a1", "chars": [{"id": "01:1:3:1", "candidates": [["备", 0.9]]}]}]}}
    _w(tmp_path / "glyph_match" / "p0001.json", gm)
    monkeypatch.setattr(AC, "page_alt_cols", lambda r, p: AC.alt_cols_of_raw([3]))
    got = {}
    gmcols = AC.glyph_match_columns(json.loads((tmp_path / "glyph_match" / "p0001.json").read_text(encoding="utf-8")), tmp_path, 1)
    for col in gmcols:
        for o in col["chars"]:
            got[o["id"]] = {c[0] for c in o["candidates"][:5]}
    assert got == {"01:1:3:1": {"备"}}


def _cell_rulings_run(tmp_path, monkeypatch, alt_cols, ruling_char):
    """整体跑 collect._cell_rulings：一页里主切法和备选列同号格 01:1:3:1，库候选不同（主＝主、备＝备）。"""
    from guji_manager import collect as C
    import guji_manager.alt_cut as AC
    gm = {"glyph_match": {"columns": [{"col": 3, "chars": [{"id": "01:1:3:1", "candidates": [["主", 0.9]]}]}],
                          "alt_columns": [{"col": 3, "alt_id": "a1", "chars": [{"id": "01:1:3:1", "candidates": [["备", 0.9]]}]}]}}
    _w(tmp_path / "glyph_match" / "p0001.json", gm)
    monkeypatch.setattr(AC, "page_alt_cols", lambda r, p: AC.alt_cols_of_raw(alt_cols))
    k = "01:1:3:1"
    rest = {k: {"char": ruling_char, "group": "g", "prompt_ver": "v", "conf": "high", "ctx": {"left": "左左", "right": "右右"}}}
    asks = [{"cell": k, "group": "g", "ver": "v", "l": "左左", "r": "右右"}]
    out, notes = {}, []
    C._cell_rulings(tmp_path, rest, asks, {}, out, notes)
    return out, notes


def test_cell_rulings_gate_uses_current_alt_copy(tmp_path, monkeypatch):
    # 备选列：库候选是「备」，裁定「备」放；裁定「主」（主切法那份的候选）不放
    out, notes = _cell_rulings_run(tmp_path, monkeypatch, [3], "备")
    assert out and list(out.values())[0][0] == "备", notes
    out, notes = _cell_rulings_run(tmp_path, monkeypatch, [3], "主")
    assert not out and any("不是整理本字、库前五或组员" in n for n in notes)


def test_cell_rulings_gate_unchanged_on_pages_without_alt_cols(tmp_path, monkeypatch):
    # 没有备选列的页：与改前相同，取主切法那份（「主」放、「备」不放）
    out, notes = _cell_rulings_run(tmp_path, monkeypatch, [], "主")
    assert out and list(out.values())[0][0] == "主", notes
    out, notes = _cell_rulings_run(tmp_path, monkeypatch, [], "备")
    assert not out
