"""冷拉中心库复用本机现成副本（11-30 CV0：执行机 bench 冷拉全唐文 4–10 分钟，大头是 8.2 万张字形图）。"""
from __future__ import annotations

import os
from hashlib import sha256

from guji_manager.datastore import workcopy as W
from guji_manager.datastore.materialize import _seed_cache


class _Cache:
    def __init__(self, root):
        self.root = root

    def path(self, sha):
        return self.root / "sha256" / sha[:2] / f"{sha}.png"

    def has(self, sha):
        return self.path(sha).exists()


def test_seed_cache_links_matching_images_only(tmp_path):
    good, bad = b"png-good", b"png-edited"
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "a.png").write_bytes(good)
    (tmp_path / "home" / "b.png").write_bytes(bad)                 # 本机改过、sha 对不上：不链，照旧向 R2 要
    sa, sb = sha256(good).hexdigest(), sha256(b"png-orig").hexdigest()
    cache = _Cache(tmp_path / "cache")
    reuse = lambda rel: (tmp_path / "home" / rel) if (tmp_path / "home" / rel).is_file() else None  # noqa: E731
    n = _seed_cache({"a.png": sa, "b.png": sb, "c.png": "0" * 64}, reuse, cache)
    assert n == 1 and cache.has(sa) and not cache.has(sb)
    assert os.stat(cache.path(sa)).st_ino == os.stat(tmp_path / "home" / "a.png").st_ino   # 硬链，不多占盘
    assert (tmp_path / "home" / "a.png").read_bytes() == good


def test_reuse_home_data(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "main" / "w1").mkdir(parents=True)
    mine = tmp_path / "bench" / "main" / "w1"
    monkeypatch.delenv(W.REUSE_HOME_ENV, raising=False)
    assert W._reuse_home_data({"ws": "w1"}, mine) is None
    monkeypatch.setenv(W.REUSE_HOME_ENV, str(home))
    assert W._reuse_home_data({"ws": "w1", "branch": "main"}, mine) == home / "main" / "w1"
    assert W._reuse_home_data({"ws": "w2"}, mine) is None                     # 本机没有这部书的副本
    assert W._reuse_home_data({"ws": "w1"}, home / "main" / "w1") is None     # 就是自己
