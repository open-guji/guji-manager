"""切点判官缓存存取 R2（datastore/judge_share.py，12-08）：用内存假 Worker，不连网。"""
import os
import time

from guji_manager.datastore import judge_share as JS

FP = "abcdef012345_f64"


class FakePacks:
    def __init__(self):
        self.store, self.gets, self.puts = {}, 0, 0

    def _call(self, src, method, key, bucket=None, **kw):
        if method == "PUT":
            self.puts += 1
            self.store[key] = kw["data"]
        elif method == "GET":
            self.gets += 1
            return self.store[key]
        elif method == "DELETE":
            del self.store[key]


class FakeSrc:
    def __init__(self, packs):
        self.p = packs

    def _call(self, method, path, query=None, **kw):
        pre = query["prefix"]
        return {"packs": [{"key": k, "bytes": len(v)} for k, v in sorted(self.p.store.items()) if k.startswith(pre)]}


def _setup(monkeypatch, tmp_path, name, packs):
    root = tmp_path / name / "_judge"
    monkeypatch.setattr(JS, "_root", lambda: root)
    monkeypatch.setattr(JS, "_weights_prefix", lambda: "abcdef012345")
    monkeypatch.setattr(JS, "_ctx", lambda write: (FakeSrc(packs), packs))
    monkeypatch.setattr("guji_manager.datastore.packs._ws_name", lambda: "ws1")
    return root


def _w(root, h, data=b"npz"):
    p = root / FP / h[:2] / f"{h}.npz"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def h(i):
    return f"{i:032x}"


def test_roundtrip_two_machines_and_skip(monkeypatch, tmp_path):
    packs = FakePacks()
    a = _setup(monkeypatch, tmp_path, "a", packs)
    assert JS.pull("b1")["pulled"] == 0                       # R2 空
    for i in range(3):
        _w(a, h(i))
    r = JS.push("b1")
    assert r["new"] == 3 and r["segs"] == 1 and packs.puts == 1
    # 机器 B：取回
    b = _setup(monkeypatch, tmp_path, "b", packs)
    r = JS.pull("b1")
    assert r["pulled"] == 1 and r["files"] == 3
    assert {p.name for p in (b / FP).rglob("*.npz")} == {h(i) + ".npz" for i in range(3)}
    # 再取：最新一致，零 GET
    g = packs.gets
    assert JS.pull("b1")["up_to_date"] == 1 and packs.gets == g
    # B 没新窗口（只命中）：不存
    p = packs.puts
    for i in range(3):
        os.utime(b / FP / h(i)[:2] / f"{h(i)}.npz", None)
    assert "没有新算" in JS.push("b1")["skipped"] or JS.push("b1")["new"] == 0
    assert packs.puts == p


def test_new_windows_merge_with_other_machines_and_prune_old(monkeypatch, tmp_path):
    packs = FakePacks()
    a = _setup(monkeypatch, tmp_path, "a", packs)
    JS.pull("b1")
    _w(a, h(1))
    JS.push("b1")
    time.sleep(1.1)                                           # UTC 秒级时刻要不同
    b = _setup(monkeypatch, tmp_path, "b", packs)
    JS.pull("b1")
    _w(b, h(2))
    JS.push("b1")
    keys = [k for k in packs.store if k.startswith("judge/ws1/b1/")]
    assert len({k.split("/")[-1].split(".")[0] for k in keys}) == 1      # 每册每指纹只留最新一份
    # A 并行算了 h(3)，存之前发现 R2 更新：并进再存，h(1) h(2) h(3) 都在
    a = _setup(monkeypatch, tmp_path, "a", packs)
    _w(a, h(3))
    time.sleep(1.1)
    st = JS._load_state("ws1", "b1")
    JS.push("b1")
    c = _setup(monkeypatch, tmp_path, "c", packs)
    JS.pull("b1")
    assert {p.name for p in (c / FP).rglob("*.npz")} == {h(i) + ".npz" for i in (1, 2, 3)}


def test_switch_off_and_bad_names(monkeypatch, tmp_path):
    packs = FakePacks()
    a = _setup(monkeypatch, tmp_path, "a", packs)
    JS.pull("b1")
    _w(a, h(1))
    monkeypatch.setenv("GUJI_JUDGE_SHARE", "0")
    assert JS.push("b1")["skipped"] and JS.pull("b1")["skipped"] and packs.puts == 0
    import io, tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        ti = tarfile.TarInfo("../evil.npz"); ti.size = 1
        tf.addfile(ti, io.BytesIO(b"x"))
    try:
        JS._unpack(buf.getvalue(), tmp_path / "x")
        assert False
    except ValueError:
        pass


def test_segments_split(monkeypatch, tmp_path):
    monkeypatch.setattr(JS, "SEG_BYTES", 10)
    packs = FakePacks()
    a = _setup(monkeypatch, tmp_path, "a", packs)
    JS.pull("b1")
    for i in range(4):
        _w(a, h(i), b"x" * 8)
    r = JS.push("b1")
    assert r["segs"] == 2          # 8+8 ≥10 → 每两个一段
    _setup(monkeypatch, tmp_path, "b", packs)
    assert JS.pull("b1")["files"] == 4
