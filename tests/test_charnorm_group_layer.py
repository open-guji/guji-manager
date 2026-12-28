"""GUJI-906：manager 读码位表与 cv 同序同层（组 < config/codepoints.yaml < book_defaults < 册 yaml），lenient／strict 共用一个读法。"""
import pytest

from guji_manager import charnorm as C


def _ws(tmp_path, with_group=True, group_body="codepoints: {別: 别, a: b}"):
    (tmp_path / "config" / "group").mkdir(parents=True)
    (tmp_path / "books").mkdir()
    (tmp_path / "config" / "book_defaults.yaml").write_text("groups: {config: wenyuange@27}\ncodepoints: {x: y}\n", encoding="utf-8")
    (tmp_path / "config" / "codepoints.yaml").write_text("codepoints: {a: c}\n", encoding="utf-8")
    (tmp_path / "books" / "01.yaml").write_text("codepoints: {x: z}\n", encoding="utf-8")
    if with_group:
        (tmp_path / "config" / "group" / "v27.yaml").write_text(group_body + "\n", encoding="utf-8")
    return tmp_path


def test_group_is_lowest_layer_and_both_readers_agree(tmp_path):
    d = _ws(tmp_path)
    want = {"別": "别", "a": "c", "x": "z"}      # 组的 a:b 被 codepoints.yaml 的 a:c 盖；基础 x:y 被册 x:z 盖
    assert C.codepoints_of(d, "01") == want
    assert C.codepoints_strict(d, "01") == want


def test_no_group_copy_is_same_as_before(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "group_file", lambda d, ref: (d / "config" / "group" / f"v{ref[1]}.yaml") if (d / "config" / "group" / f"v{ref[1]}.yaml").is_file() else None)   # 不借 cv 的副本，测试自带
    d = _ws(tmp_path, with_group=False)
    assert C.codepoints_of(d, "01") == {"a": "c", "x": "z"}
    assert C.codepoints_strict(d, "01") == {"a": "c", "x": "z"}


def test_strict_raises_on_bad_group_table_lenient_skips(tmp_path):
    d = _ws(tmp_path, group_body="codepoints: [1, 2]")
    with pytest.raises(C.CodepointTableError):
        C.codepoints_strict(d, "01")
    assert C.codepoints_of(d, "01") == {"a": "c", "x": "z"}


def test_group_ref_of():
    assert C.group_ref_of("groups: {config: wenyuange@27}") == ("wenyuange", 27)
    assert C.group_ref_of("groups: {glyph: [wyg]}") is None and C.group_ref_of("") is None


def test_required_norm_expects_group_file_from_marker(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "group_file", lambda d, ref: None)
    d = _ws(tmp_path, with_group=False)
    (d / C.NORM_MARKER).write_text('{"expected": ["config/group/v27.yaml"]}', encoding="utf-8")
    with pytest.raises(C.NormMissing):
        C.required_norm(d, "01")
