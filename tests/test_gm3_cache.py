import os
import time
from pathlib import Path

import pytest

from guji_manager import gm3_cache as C


def _mk(root: Path, rel: str, kb: int, age: int):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * kb * 1024)
    t = time.time() - age
    os.utime(p, (t, t))
    return p


def test_trim_deletes_oldest_and_keeps_in_use(tmp_path):
    _mk(tmp_path, "prod/ws/01/a.json", 600, 300)      # 最旧
    _mk(tmp_path, "prod/ws/02/a.json", 600, 200)
    _mk(tmp_path, "pages/p1.png", 600, 100)
    keep = {tmp_path / "prod/ws/01"}                   # 最旧但在用：不删
    freed = C.trim(tmp_path, keep=keep, max_gb=1000 / 1024 / 1024)   # 上限约 1000KB
    assert (tmp_path / "prod/ws/01").exists()
    assert not (tmp_path / "prod/ws/02").exists()      # 次旧先删
    assert freed >= 600 * 1024


def test_room_false_when_disk_low(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GM3_CACHE_MIN_FREE_GB", "1000000")
    assert C.room(tmp_path) is False
    assert "[gm3_cache]" in capsys.readouterr().err
    monkeypatch.setenv("GM3_CACHE_MIN_FREE_GB", "0")
    assert C.room(tmp_path) is True


def test_trim_expires_unused_even_under_cap(tmp_path):
    old = _mk(tmp_path, "prod/ws/01/a.json", 1, 0)
    _mk(tmp_path, "prod/ws/02/a.json", 1, 0)
    t = time.time() - 4 * 86400
    os.utime(old.parent, (t, t))
    os.utime(old, (t, t))
    C.trim(tmp_path, max_gb=1, ttl_days=3)
    assert not (tmp_path / "prod/ws/01").exists()
    assert (tmp_path / "prod/ws/02").exists()
    os.utime(tmp_path / "prod/ws/02", (t, t))
    C.trim(tmp_path, max_gb=1, ttl_days=0)              # 0＝不按时间清
    assert (tmp_path / "prod/ws/02").exists()


def test_require_room_stops_when_disk_low(tmp_path, monkeypatch):
    monkeypatch.setenv("GM3_CACHE_MIN_FREE_GB", "1000000")
    with pytest.raises(SystemExit):
        C.require_room(tmp_path)
