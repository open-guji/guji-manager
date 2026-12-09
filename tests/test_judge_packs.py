"""切点判官结果缓存随册存 R2（datastore/judge_packs.py，2026-12-08）：取、存、只存本单碰过的、删旧。不连网，假 Worker。"""
from __future__ import annotations

import os
import tarfile
import time

import pytest

from guji_manager.datastore import judge_packs as JP

FP = "abcdef012345_f64"


class FakeSrc:
    branch = "main"

    def __init__(self):
        self.objs: dict[str, bytes] = {}

    def _call(self, method, path, query=None, data=None, raw=False, **kw):
        if path == "/v1/packs":
            pre = query["prefix"]
            return {"packs": [{"key": k, "bytes": len(v)} for k, v in sorted(self.objs.items()) if k.startswith(pre)]}
        key = path[len("/v1/packs/"):]
        if method == "PUT":
            self.objs[key] = data
            return {}
        if method == "DELETE":
            self.objs.pop(key, None)
            return {}
        return self.objs[key]


def _name(i: int) -> str:
    h = f"{i:032x}"
    return f"{h[:2]}/{h}.npz"


def _write(root, i: int, data: bytes | None = None, old: bool = False):
    p = root / FP / _name(i)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data or f"win{i}".encode())
    if old:
        t = time.time() - 3600
        os.utime(p, (t, t))
    return p


def _manifests(src):
    return sorted(k for k in src.objs if k.endswith("/manifest.json"))


def test_roundtrip_only_new_and_drop_old(tmp_path, monkeypatch):
    src = FakeSrc()
    a = tmp_path / "a" / "_judge"
    a.mkdir(parents=True)
    _write(a, 99, old=True)                                    # 别册留在同一缓存根里的：不带
    with pytest.raises(SystemExit):
        JP.push_book("ws", "001", src=src, root=a)             # 没取回记录不存
    assert JP.pull_book("ws", "001", src=src, root=a)["packs"] == 0
    assert JP.push_book("ws", "001", src=src, root=a)["packs"] == 0     # 本单没新算，不存
    for i in range(3):
        _write(a, i)
    r = JP.push_book("ws", "001", src=src, root=a)
    assert (r["packs"], r["files"], r["new"]) == (1, 3, 3)
    assert len(_manifests(src)) == 1

    b = tmp_path / "b" / "_judge"
    r = JP.pull_book("ws", "001", src=src, root=b)
    assert (r["packs"], r["files"], r["new"]) == (1, 3, 3)
    for i in range(3):
        assert (b / FP / _name(i)).read_bytes() == (a / FP / _name(i)).read_bytes()
    assert not (b / FP / _name(99)).exists()
    assert JP.push_book("ws", "001", src=src, root=b)["packs"] == 0     # 全命中：不重存

    time.sleep(1.1)                                              # 时刻键精确到秒
    _write(b, 3)
    r = JP.push_book("ws", "001", src=src, root=b)
    assert (r["packs"], r["files"], r["new"], r["dropped"]) == (1, 4, 1, 1)   # 取回的 ∪ 本单新算；旧的删掉
    assert len(_manifests(src)) == 1
    c = tmp_path / "c" / "_judge"
    assert JP.pull_book("ws", "001", src=src, root=c)["files"] == 4
    assert JP.pull_book("ws", "002", src=src, root=c)["packs"] == 0     # 别册没有


def test_unpack_rejects_bad_names(tmp_path):
    t = tmp_path / "x.tar"
    with tarfile.open(t, "w") as tf:
        f = tmp_path / "evil"
        f.write_bytes(b"x")
        tf.add(f, arcname="../evil.npz")
    with pytest.raises(ValueError):
        JP.unpack(t, tmp_path / "d")
    assert not (tmp_path / "evil.npz").exists()


def test_unpack_keeps_existing(tmp_path):
    root = tmp_path / "_judge"
    p = _write(root, 1, b"mine")
    t = tmp_path / "x.tar"
    JP.build_tar({_name(1): p, _name(2): _write(tmp_path / "src", 2)}, t)
    p.write_bytes(b"mine")
    names, wrote = JP.unpack(t, root / FP)
    assert sorted(names) == [_name(1), _name(2)] and wrote == 1
    assert p.read_bytes() == b"mine"


def test_pull_skips_same_pack_already_here(tmp_path):
    src = FakeSrc()
    a = tmp_path / "a" / "_judge"
    a.mkdir(parents=True)
    JP.pull_book("ws", "001", src=src, root=a)
    _write(a, 1)
    JP.push_book("ws", "001", src=src, root=a)
    b = tmp_path / "b" / "_judge"
    assert JP.pull_book("ws", "001", src=src, root=b)["packs"] == 1
    gets = []
    orig = src._call
    src._call = lambda m, p, **kw: (gets.append((m, p)), orig(m, p, **kw))[1]
    r = JP.pull_book("ws", "001", src=src, root=b)
    assert r["skipped"] == 1 and r["packs"] == 0
    assert [g for g in gets if g[1] != "/v1/packs"] == []       # 只 LIST，不 GET 段
    _write(b, 2)
    assert JP.push_book("ws", "001", src=src, root=b)["files"] == 2   # 跳过的那份仍算「取回的」
