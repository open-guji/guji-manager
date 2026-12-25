from guji_manager.charnorm import no_codepoints_declared as N


def test_declared_only_when_written(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "books").mkdir()
    assert N(tmp_path, "6") == ""                      # 没写
    (tmp_path / "config" / "book_defaults.yaml").write_text("codepoints: {}\n", encoding="utf-8")
    assert N(tmp_path, "6") == ""
    (tmp_path / "books" / "6.yaml").write_text("no_codepoints: 本书无码位表\n", encoding="utf-8")
    assert N(tmp_path, "6") == "本书无码位表"
    assert N(tmp_path, "7") == ""                      # 别的册不沾


def test_unreadable_or_blank_is_not_declared(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "book_defaults.yaml").write_text("no_codepoints: ''\n", encoding="utf-8")
    assert N(tmp_path, None) == ""
    (tmp_path / "config" / "book_defaults.yaml").write_text(": : bad\n[", encoding="utf-8")
    assert N(tmp_path, None) == ""
    assert N(None, "6") == ""
