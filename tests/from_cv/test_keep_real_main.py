"""导出 main() 真跑一遍：新结果槽位是图／□、书文（--prev-char）是真字 → 写出的 char.json 里是书文字，并写 <章>.keep_real.tsv（GM3 12-28 审 GM2 94c4c851 时补）。"""
import json

from test_figures import BOOK, PAGE, FIG_ID, _book_ws, _confirm, _page_image, _store_with_figure, META


def _run(tmp_path, monkeypatch, prev_c, waive="", prev_unk=None):
    import guji_manager.u_stamp as us
    from guji_manager.output import guji_format_export as gx
    from guji_manager import waive as W
    from open_guji_cv.feedback.events import EventLog  # noqa: F401
    from guji_manager.feedback.consumers import crop_exclude
    _book_ws(tmp_path, monkeypatch)
    _store_with_figure(tmp_path)
    lst = tmp_path / "crop_exclusions.jsonl"
    crop_exclude([(_confirm(FIG_ID, {"v": "figure", "alt": "一个圈"}), None)], list_path=str(lst))
    monkeypatch.setenv("GUJI_EXCLUSIONS", str(lst))
    monkeypatch.setenv("GUJI_FEEDBACK_DIR", str(tmp_path / "feedback"))
    key = f"{PAGE}:2:5"
    monkeypatch.setattr(us, "export_uids", lambda book: {"map": {f"{PAGE}:{c}": n for n, c in enumerate(["1:2", "1:3", "1:4a", "1:4b", "1:5a", "1:5b", "2:1", "2:2", "2:3", "2:4", "2:5"], 1)} | {key: 77}, "u_max": 77, "u_retired": []})
    monkeypatch.setattr(gx, "stale_uid_pages", lambda *a, **k: [])
    prev = {"pages": [{"page": PAGE, "columns": [{"col": 2, "cells": [{"a": key, "u": 77, "c": prev_c, **({"unk": prev_unk} if prev_unk else {})}]}]}]}
    pf = tmp_path / "prev.char.json"
    pf.write_text(json.dumps(prev, ensure_ascii=False), encoding="utf-8")
    if waive:
        monkeypatch.setattr(W, "reason", lambda name: waive if name == "swap_blank_ok" else "")
    imgs = tmp_path / "imgs"
    imgs.mkdir()
    _page_image().save(imgs / f"{PAGE}.png")
    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"defaults": META}, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "new"
    rc = gx.main(["--products", str(tmp_path / "products"), "--book", BOOK, "--chapter", "002", "--meta", str(meta), "--pages", str(PAGE),
                  "--format", "char-cord", "--text-version", "0.1.3", "--no-fetch", "--prev-char", str(pf), "--out", str(out), "--page-images", str(imgs)])
    return rc, out, key


def _cell(out, key):
    ch = json.loads((out / "002.char.json").read_text(encoding="utf-8"))
    return next(c for p in ch["pages"] for col in p["columns"] for c in col["cells"] if c["a"] == key)


def test_main_keeps_book_text_char_and_writes_report(tmp_path, monkeypatch, capsys):
    rc, out, key = _run(tmp_path, monkeypatch, "瀄")
    cell = _cell(out, key)
    assert cell["c"] == "瀄" and "fig" not in cell and "unk" not in cell
    rep = (out / "002.keep_real.tsv").read_text(encoding="utf-8")
    assert "留书文字" in rep and key in rep and "瀄" in rep


from tests import blank_table_helper as BT


def test_main_allowed_blank_needs_book_vol_u(tmp_path, monkeypatch):
    BT.make(monkeypatch, tmp_path, [("tbook", "002", 77, "生效")])
    rc, out, key = _run(tmp_path, monkeypatch, "瀄", waive="tbook:002:77=用户逐格看图确认框里没字")
    assert "fig" in _cell(out, key) or _cell(out, key)["c"] != "瀄"          # 书＋册＋u 三项全对：允许变空，不回写


def test_main_same_u_other_volume_or_book_not_allowed(tmp_path, monkeypatch):
    BT.make(monkeypatch, tmp_path, [("tbook", "003", 77, "生效"), ("other", "002", 77, "生效")])
    rc, out, key = _run(tmp_path, monkeypatch, "瀄", waive="tbook:003:77=别册同号;other:002:77=别书同号;77=只写u")
    assert _cell(out, key)["c"] == "瀄"                                         # 别册、别书同号、只写 u 的都不放行


def test_main_allowed_blank_by_real_ws_id_not_dir_name(tmp_path, monkeypatch):
    """允许表写工作区 id（workspace.yaml 的 id）要能放行；GUJI_WORKSPACE 目录名（这里叫 ws）不当 id。"""
    import guji_manager.datastore.packs as P
    monkeypatch.setattr(P, "_ws_name", lambda: "988g3f0wsu")
    BT.make(monkeypatch, tmp_path, [("988g3f0wsu", "002", 77, "生效"), ("ws", "002", 77, "生效")])
    rc, out, key = _run(tmp_path, monkeypatch, "瀄", waive="988g3f0wsu:002:77=用户逐格看图确认框里没字")
    assert _cell(out, key)["c"] != "瀄"
    (tmp_path / "b").mkdir()
    rc, out2, key = _run(tmp_path / "b", monkeypatch, "瀄", waive="ws:002:77=按目录名写的")
    assert _cell(out2, key)["c"] == "瀄"


def test_main_pending_status_or_missing_table_raises(tmp_path, monkeypatch):
    """表里状态不是「生效」、或表读不到：waive 点名报错，不放行。"""
    import pytest
    BT.make(monkeypatch, tmp_path, [("tbook", "002", 77, "待确认")])
    with pytest.raises(RuntimeError, match="不在允许变空表里或状态不是"):
        _run(tmp_path, monkeypatch, "瀄", waive="tbook:002:77=想放行")
    monkeypatch.setenv("GUJI_BLANK_OK_TABLE", str(tmp_path / "没有这个文件.tsv"))
    with pytest.raises(RuntimeError, match="读不到"):
        _run(tmp_path / "x", monkeypatch, "瀄", waive="tbook:002:77=想放行")


def test_main_prev_real_char_with_unk_written_back_without_unk_passes_schema(tmp_path, monkeypatch):
    """书文现格是「真字＋unk 无法识别」（史記 02 u49392 型）：写回只留真字、去 unk，过 char schema（rc 0），报告写一行「原带无法识别标记」。"""
    rc, out, key = _run(tmp_path, monkeypatch, "瀄", prev_unk="无法识别")
    cell = _cell(out, key)
    assert rc == 0 and cell["c"] == "瀄" and "unk" not in cell and "fig" not in cell
    rep = (out / "002.keep_real.tsv").read_text(encoding="utf-8")
    assert "去掉unk" in rep and "无法识别" in rep and key in rep


def test_main_book_text_blank_cell_exits_zero(tmp_path, monkeypatch):
    """书文这格本来就是 □（用户判认不出）：走 main 退出码 0，不误判没留住。"""
    rc, out, key = _run(tmp_path, monkeypatch, "□")
    assert rc == 0
