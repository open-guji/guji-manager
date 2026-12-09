import hashlib

from guji_manager.util.hashing import sha256_bytes, sha256_file


def test_sha256_bytes():
    assert sha256_bytes(b"abc") == hashlib.sha256(b"abc").hexdigest()


def test_sha256_file_chunked(tmp_path):
    data = b"x" * 3000 + "古籍".encode()
    f = tmp_path / "a.bin"
    f.write_bytes(data)
    want = hashlib.sha256(data).hexdigest()
    assert sha256_file(f) == want
    assert sha256_file(str(f), chunk=7) == want     # 分块边界不影响结果


def test_sha256_file_empty(tmp_path):
    f = tmp_path / "e"
    f.write_bytes(b"")
    assert sha256_file(f) == hashlib.sha256(b"").hexdigest()
