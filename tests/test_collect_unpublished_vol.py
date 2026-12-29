from guji_manager.collect import _vol_never_published


def test_never_published(tmp_path):
    d = tmp_path / "default"
    d.mkdir()
    assert not _vol_never_published(d, "2")          # 书都没取到：照旧挡住
    (d / "index.json").write_text("{}")
    (d / "1.char.json").write_text("{}")
    assert _vol_never_published(d, "2")
    assert not _vol_never_published(d, "1")
    (d / "02.cord.json").write_text("{}")             # 只缺一半不算未首发
    assert not _vol_never_published(d, "2")
