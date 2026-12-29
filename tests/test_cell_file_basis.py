"""land-web --cell-file 的依据两列（12-28）：AI 点名填字要有看图以外的依据，事件带上它，对账关卡才认。

起因：汉书 997 张卡，点名表没有依据列，字落了、卡关不掉。
"""
import pytest

from guji_manager import ai_hold
from guji_manager import land_web as L

HEAD = "册\tu\t字\t级别\t来源\t依据类别\t依据说明\n"


def _rows(tmp_path, *lines):
    f = tmp_path / "c.tsv"
    f.write_text(HEAD + "".join(x + "\n" for x in lines), encoding="utf-8")
    return L._read_cells(f)


def _v(**kw):
    return {"_cell_file": True, "_cf_level": "ai", "_vol": "36", "vol": "36", "a": "1:1:1", "u": 7, "char": "詮",
            "_cf_src": "GM/test", "_bt_a": "1:1:1", "item": "cell-36-u7", **kw}


def _pack(monkeypatch, ref="詮", mach="詮", cands=("詮", "註")):
    monkeypatch.setattr(ai_hold, "pack_ref_char", lambda *a, **k: ref)
    monkeypatch.setattr(ai_hold, "pack_machine_char", lambda *a, **k: mach)
    monkeypatch.setattr(ai_hold, "pack_candidate_scores", lambda *a, **k: {c: 0.5 for c in cands})


def test_columns_parsed_and_validated(tmp_path):
    ent = _rows(tmp_path, "36\t7\t詮\tai\tGM/test\t整理本同字\t")[0]
    assert ent["basis_class"] == "整理本同字"
    with pytest.raises(SystemExit):
        _rows(tmp_path, "36\t7\t詮\tai\tGM/test\t看图\t")
    with pytest.raises(SystemExit):
        _rows(tmp_path, "36\t7\t詮\tai\tGM/test\t文意\t没有引文")


def test_fill_without_class_is_held(monkeypatch):
    monkeypatch.setattr(ai_hold, "user_nod_rows", lambda ws: {})
    assert "依据类别" in L.cell_file_basis_problem("ws", _v(), {"c": "□"}, True)
    assert L.cell_file_basis_problem("ws", _v(), {"c": "詮"}, False) is None      # 书文已是该字：事件照写
    assert L.cell_file_basis_problem("ws", _v(_selfrev=True), {"c": "□"}, True) is None


def test_backed_class_goes_into_event(monkeypatch):
    _pack(monkeypatch)
    v = _v(_cf_basis_class="整理本同字")
    assert L.cell_file_basis_problem("ws", v, {"c": "詮"}, False) is None
    p = L.cell_event_rows([v], "2026-12-29T00:00:00Z")[0]["payload"]
    assert (p["basis_class"], p["ref"], p["machine"], p["basis"]) == ("整理本同字", "詮", "詮", "cell_file")
    assert p["cand_scores"]


def test_class_not_matching_pack_is_held(monkeypatch):
    _pack(monkeypatch, ref="註")
    assert "核不过" in L.cell_file_basis_problem("ws", _v(_cf_basis_class="整理本同字"), {"c": "詮"}, False)


def test_nod_only_with_user_message_id(monkeypatch):
    """点名行的点头例外：册、u、字、现字对上且出处带用户消息号才认；只转引卡号的不认。"""
    row = {"vol": "36", "u": "7", "ch": "詮", "cur": "□", "batch": "b", "src": "用户答「直接改」（用户消息 cmsg_01ABCDEFGHIJKLMN）"}
    monkeypatch.setattr(ai_hold, "user_nod_rows", lambda ws: {"evt_x": row})
    assert L.cell_file_basis_problem("ws", _v(), {"c": "□"}, True) is None
    row["src"] = "GUJI-878#15363"
    assert "依据类别" in L.cell_file_basis_problem("ws", _v(), {"c": "□"}, True)
    row.update(src="用户消息 cmsg_01ABCDEFGHIJKLMN", u="8")
    assert "依据类别" in L.cell_file_basis_problem("ws", _v(), {"c": "□"}, True)
