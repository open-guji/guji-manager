"""脉经 5:33:4:4b／4:8:9:21 型：账里登记过「重复格，已作废」的格，批量取号跳过并列明；没登记的缺号照旧停；--only-pages 范围外缺号只告警（GM2 12-26）。"""
import pytest

from guji_manager.uid.ledger import Ledger, UidMissing, make_line

B = "5"


def _ledger(tmp_path, monkeypatch):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 33, "S", {f"{B}:33:4:4a": 100, f"{B}:33:4:4b": 101}),
                make_line(B, 34, "S", {f"{B}:34:1:1": 200})])
    d = make_line(B, 33, "S", {f"{B}:33:4:4a": 100}, lineage=[{"u": 101, "gone": True}], src="remap-page")
    d["why"] = "按明列映射单改账：换包时去掉的重复格（5:33:4:4b 重复切），书文不收"
    led.append([d])
    from guji_manager import cell_ref
    monkeypatch.setattr(cell_ref, "_ledger", lambda book: Ledger.load(book, tmp_path))
    monkeypatch.setattr("guji_manager.cell_ref._ledger", lambda book: Ledger.load(book, tmp_path))
    return led


def test_dup_cells_registered(tmp_path, monkeypatch):
    led = _ledger(tmp_path, monkeypatch)
    assert led.dup_cells() == {"5:33:4:4b"}


def test_u_map_skips_registered_dup_and_stops_others(tmp_path, monkeypatch, capsys):
    _ledger(tmp_path, monkeypatch)
    from guji_manager import u_stamp
    m = u_stamp.u_map(B, ["33:4:4a", "33:4:4b"])
    assert m == {"33:4:4a": 100} and "重复格" in capsys.readouterr().err
    with pytest.raises(UidMissing):
        u_stamp.u_map(B, ["33:4:4a", "33:9:9"])             # 没登记的缺号照旧停


def test_u_map_only_pages_out_of_scope_warn(tmp_path, monkeypatch, capsys):
    _ledger(tmp_path, monkeypatch)
    from guji_manager import u_stamp
    m = u_stamp.u_map(B, ["34:1:1", "33:9:9"], scope_pages={34})
    assert m == {"34:1:1": 200} and "范围外" in capsys.readouterr().err
    with pytest.raises(UidMissing):                         # 范围内缺号照旧停
        u_stamp.u_map(B, ["34:1:1", "33:9:9"], scope_pages={33})
