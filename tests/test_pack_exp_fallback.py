"""实验分支取包：实验桶没有就回落读 main 桶（只读），main 分支照旧只读 main 桶（GUJI-780，12-01）。"""
import hashlib
import io
import json
import tarfile

import pytest

from guji_manager.datastore import packs as PK


def _pack(book: str) -> tuple[bytes, dict]:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        data = b'{"x": 1}'
        ti = tarfile.TarInfo(f"{book}/align_ref/p0001.json")
        ti.size = len(data)
        tf.addfile(ti, io.BytesIO(data))
    blob = buf.getvalue()
    return blob, {"parts": [{"name": "part-000.tgz", "sha256": hashlib.sha256(blob).hexdigest()}], "files": 1}


class FakeSrc:
    def __init__(self, branch, store):
        self.branch, self.store, self.calls = branch, store, []

    def _call(self, method, path, query=None, raw=False, **kw):
        b = query["bucket"]
        key = path.split("/v1/packs/", 1)[1].replace("%2F", "/")
        self.calls.append((method, b, key))
        if (b, key) not in self.store:
            raise RuntimeError("中心库 404 not_found: 没有包")
        return self.store[(b, key)]


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setattr(PK, "_ws_name", lambda: "w1")
    monkeypatch.setattr(PK, "_bucket", lambda src: "exp" if src.branch.startswith("exp/") else "main")
    return tmp_path


def test_exp_falls_back_to_main(ws, capsys):
    blob, man = _pack("01")
    key = "products/w1/01/lab"
    store = {("main", key + "/manifest.json"): json.dumps(man).encode(), ("main", key + "/part-000.tgz"): blob}
    src = FakeSrc("exp/GUJI-1-x", store)
    out = PK.fetch_products("01", ws / "p", label="lab", src=src)
    assert (ws / "p" / "01" / "align_ref" / "p0001.json").read_bytes() == b'{"x": 1}'
    assert out["files"] == 1
    assert all(m == "GET" for m, _, _ in src.calls)                  # 只读，不回写实验桶
    assert ("GET", "exp", key + "/manifest.json") in src.calls
    assert ("GET", "main", key + "/part-000.tgz") in src.calls
    assert "读自 main 桶" in capsys.readouterr().err


def test_main_branch_no_fallback(ws):
    src = FakeSrc("main", {})
    with pytest.raises(RuntimeError, match="404"):
        PK.fetch_products("01", ws / "p", label="lab", src=src)
    assert [b for _, b, _ in src.calls] == ["main"]


def test_exp_hit_stays_in_exp(ws, capsys):
    blob, man = _pack("01")
    key = "products/w1/01/lab"
    store = {("exp", key + "/manifest.json"): json.dumps(man).encode(), ("exp", key + "/part-000.tgz"): blob}
    src = FakeSrc("exp/GUJI-1-x", store)
    PK.fetch_products("01", ws / "p", label="lab", src=src)
    assert {b for _, b, _ in src.calls} == {"exp"}
    assert "读自 main 桶" not in capsys.readouterr().err
