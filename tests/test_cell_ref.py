from guji_manager.cell_ref import cell_of, cell_ref


def test_identity_for_now():
    assert cell_ref("vol21:11:7:3") == "vol21:11:7:3" and cell_of(cell_ref("vol21:11:7:3a")) == "vol21:11:7:3a"


def test_cell_ref_cells_sha_does_not_borrow_same_number_main_cell(tmp_path):
    """没入账的备选切法（重放包）与主切法同号：传 cells_sha 就不借同号主格的 u（后汉书 05:222:7:18b，CV4 12-22）。"""
    import pytest
    from guji_manager.cell_ref import UidMissing, clear_cache
    from guji_manager.uid.ledger import Ledger, make_line
    B = "bk"
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 222, "main+p", {f"{B}:222:7:18b": 34302})])
    clear_cache()
    assert cell_ref(f"{B}:222:7:18b", root=tmp_path) == 34302                       # 不传：行为不变（会借）
    assert cell_ref(f"{B}:222:7:18b", root=tmp_path, cells_sha="main+p") == 34302   # 同 sha：对
    with pytest.raises(UidMissing):
        cell_ref(f"{B}:222:7:18b", root=tmp_path, cells_sha="alt7+p")                 # 备选包 sha 没入账：不回退
