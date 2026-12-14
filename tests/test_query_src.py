"""D1 查询来源标签：header 里带命令名／上下文名，字符干净、长度受限。"""
import sys

from guji_manager.datastore import d1conn


def test_query_src_from_argv(monkeypatch):
    monkeypatch.delenv("GUJI_SRC", raising=False)
    monkeypatch.setattr(sys, "argv", ["/usr/bin/guji", "db", "pull", "-w", "x"])
    assert d1conn.query_src() == "guji.db.pull"


def test_query_src_env_and_context(monkeypatch):
    monkeypatch.setenv("GUJI_SRC", "executor-7")
    monkeypatch.setattr(sys, "argv", ["guji"])
    assert d1conn.query_src() == "executor-7"
    with d1conn.query_source("vol_rows"):
        assert d1conn.query_src() == "executor-7:vol_rows"
    assert d1conn.query_src() == "executor-7"


def test_query_src_sanitized(monkeypatch):
    monkeypatch.setenv("GUJI_SRC", "a b*/;" + "z" * 100)
    s = d1conn.query_src()
    assert len(s) <= 48 and not any(c in s for c in " *;")
