import pytest

from guji_manager.util import jsonio as J


def test_read_json_default(tmp_path):
    f = tmp_path / "a.json"
    assert J.read_json(f, {}) == {}                 # 没有
    f.write_text("", encoding="utf-8")
    assert J.read_json(f) is None                   # 0 字节
    f.write_text("{bad", encoding="utf-8")
    assert J.read_json(f, 1) == 1                   # 写坏了
    f.write_text('{"字": 1}', encoding="utf-8")
    assert J.read_json(f) == {"字": 1}


def test_write_json_atomic(tmp_path):
    f = tmp_path / "d" / "a.json"
    J.write_json_atomic(f, {"字": [1, 2]})
    assert f.read_text(encoding="utf-8") == '{\n "字": [\n  1,\n  2\n ]\n}\n'
    assert not (tmp_path / "d" / "a.json.tmp").exists()
    J.write_json_atomic(f, {"b": 1, "a": 2}, indent=None, sort_keys=True)
    assert f.read_text(encoding="utf-8") == '{"a": 2, "b": 1}\n'


def test_write_text_atomic_cleans_tmp_on_error(tmp_path, monkeypatch):
    f = tmp_path / "a.txt"
    f.write_text("old", encoding="utf-8")

    def boom(*a):
        raise OSError("disk full")
    monkeypatch.setattr(J.os, "replace", boom)
    with pytest.raises(OSError):
        J.write_text_atomic(f, "new")
    assert f.read_text(encoding="utf-8") == "old"
    assert not (tmp_path / "a.txt.tmp").exists()


def test_jsonl_roundtrip(tmp_path):
    f = tmp_path / "x" / "a.jsonl"
    assert J.write_jsonl(f, [{"字": 1}, {"b": 2}]) == 2
    assert f.read_text(encoding="utf-8") == '{"字": 1}\n{"b": 2}\n'
    f.write_text(f.read_text(encoding="utf-8") + "\n  \n", encoding="utf-8")
    assert J.read_jsonl(f) == [{"字": 1}, {"b": 2}]
    assert J.read_jsonl(tmp_path / "none.jsonl", missing_ok=True) == []
    with pytest.raises(OSError):
        J.read_jsonl(tmp_path / "none.jsonl")


def test_tsv_roundtrip(tmp_path):
    f = tmp_path / "t" / "a.tsv"
    J.write_tsv(f, [{"a": "字", "b": 1, "extra": "x"}], ["a", "b"])
    assert f.read_bytes() == "a\tb\r\n字\t1\r\n".encode()
    assert J.read_tsv(f) == [{"a": "字", "b": "1"}]
    J.write_tsv(f, [{"k": "v"}], lineterminator="\n")
    assert f.read_text(encoding="utf-8") == "k\nv\n"
    J.write_tsv(f, [])
    assert f.read_text(encoding="utf-8") == ""
