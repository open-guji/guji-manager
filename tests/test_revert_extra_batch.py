from guji_manager import land_web as L


def test_revert_file_batch_column(tmp_path):
    f = tmp_path / "r.tsv"
    f.write_text("册\t格号\tu\t现字\t原字\t原因\t出处\t线名\t批\n04\t1a\t5\t千\t干\t依据不足\tmsg1\tKX\tkx-a, kx-b\n", encoding="utf-8")
    (c,) = L.read_revert_file(str(f))
    assert c["batches"] == ["kx-a", "kx-b"]


def test_revert_file_batch_optional(tmp_path):
    f = tmp_path / "r.tsv"
    f.write_text("册\t格号\tu\t现字\t原字\t原因\t出处\t线名\n04\t1a\t5\t千\t干\t依据不足\tmsg1\tKX\n", encoding="utf-8")
    assert L.read_revert_file(str(f))[0]["batches"] == []
