"""机器注册表 machine（store_d1）：登记冲突、心跳认 uuid、pool 决定重型单、排空不领单。在本机 SQLite 上跑同一份 schema_d1.sql。"""
from __future__ import annotations

import pytest

from guji_manager.jobs import d1, store_d1 as SD


@pytest.fixture(autouse=True)
def _reset_table_cache():
    SD._MACHINE_TABLE.update(ok=False, no_until=0.0)
    yield
    SD._MACHINE_TABLE.update(ok=False, no_until=0.0)


@pytest.fixture()
def conn():
    c = d1.connect({"driver": "sqlite", "path": ":memory:"})
    text = open(__import__("guji_manager.jobs", fromlist=["x"]).__file__.replace("__init__.py", "schema_d1.sql"),
                encoding="utf-8").read()
    c.batch([(s.strip(), []) for s in text.split(";\n") if s.strip() and not s.strip().startswith("--")])
    yield c
    c.close()


def _m(**kw):
    return {"id": "srv-gcp-1", "uuid": "u-1", "env_kind": "server", "provider": "gcp", "pool_default": "heavy",
            "caps": ["torch", "heavy"], "cpu_cores": 8, "mem_gb": 16.0, **kw}


def test_register_conflict_and_pool_kept(conn):
    SD.machine_register(conn, _m())
    with pytest.raises(SD.MachineConflict):
        SD.machine_register(conn, _m(uuid="u-2"))
    SD.machine_set(conn, "srv-gcp-1", pool="light")
    SD.machine_register(conn, _m(pool_default="heavy"))        # 再登记不覆盖管理员设的 pool
    assert SD.machine_policy(conn, "srv-gcp-1")["pool"] == "light"


def test_cloud_machine_can_take_over_id_but_server_cannot(conn):
    cc = dict(id="cc-C-1", uuid="u-a", env_kind="claude-cloud", provider="anthropic", pool_default="light")
    SD.machine_register(conn, cc)
    with pytest.raises(SD.MachineConflict):
        SD.machine_register(conn, {**cc, "uuid": "u-b"})                    # 没带 takeover：照旧拒
    SD.machine_register(conn, {**cc, "uuid": "u-b", "takeover": True})      # 容器重置后接管
    assert conn.q("SELECT machine_uuid FROM machine WHERE id = 'cc-C-1'")[0]["machine_uuid"] == "u-b"
    SD.machine_register(conn, _m())
    with pytest.raises(SD.MachineConflict):
        SD.machine_register(conn, _m(uuid="u-x", takeover=True))            # srv 不认 takeover


def test_report_needs_matching_uuid(conn):
    SD.machine_register(conn, _m())
    SD.machine_report(conn, {"id": "srv-gcp-1", "uuid": "u-1", "disk_free_gb": 33.0})
    with pytest.raises(SD.MachineUnknown):
        SD.machine_report(conn, {"id": "srv-gcp-1", "uuid": "bad", "disk_free_gb": 1.0})
    with pytest.raises(SD.MachineUnknown):
        SD.machine_report(conn, {"id": "srv-gcp-9", "uuid": "u-1"})


def test_bad_id_rejected(conn):
    with pytest.raises(ValueError):
        SD.machine_register(conn, _m(id="worker-3"))


def test_heavy_rules(conn):
    SD.machine_register(conn, _m())
    pol = lambda: SD.machine_policy(conn, "srv-gcp-1")
    assert SD.machine_heavy(pol(), "srv-gcp-1") is True                 # heavy
    SD.machine_set(conn, "srv-gcp-1", pool="auto")
    assert SD.machine_heavy(pol(), "srv-gcp-1") is True                 # auto + gcp + caps heavy
    SD.machine_set(conn, "srv-gcp-1", pool="light")
    assert SD.machine_heavy(pol(), "srv-gcp-1") is False
    SD.machine_register(conn, _m(id="cc-A-1", uuid="u-cc", provider="anthropic", pool_default="light",
                                 env_kind="claude-cloud", caps=["torch", "heavy"]))
    SD.machine_set(conn, "cc-A-1", pool="auto")
    assert SD.machine_heavy(SD.machine_policy(conn, "cc-A-1"), "cc-A-1") is False   # 云端不是 gcp／home
    assert SD.machine_heavy(None, "w2-old") is True                     # 未登记：退回前缀
    assert SD.machine_heavy(None, "worker-1") is False


def test_drained_machine_claims_nothing(conn):
    SD.machine_register(conn, _m(pool_default="light"))
    SD.machine_set(conn, "srv-gcp-1", enabled=0)
    assert SD.claim(conn, "srv-gcp-1") is None


def test_no_machine_table_does_not_break_or_hang():
    """新版先发、表后建：没有 machine 表时领单照旧、machine 命令明确报「先 init」，都不去撞 no such table。"""
    c = d1.connect({"driver": "sqlite", "path": ":memory:"})
    text = open(__import__("guji_manager.jobs", fromlist=["x"]).__file__.replace("__init__.py", "schema_d1.sql"),
                encoding="utf-8").read()
    stmts = [s.strip() for s in text.split(";\n") if s.strip() and not s.strip().startswith("--")]
    c.batch([("DROP TABLE IF EXISTS machine", [])])      # d1.connect 的本机 SQLite 会自动建全套表，这里拆掉 machine 模拟「表还没建」
    SD._MACHINE_TABLE.update(ok=False, no_until=0.0)
    assert SD.machine_policy(c, "w2-1") is None
    assert SD.claim(c, "w2-1") is None            # 队列空，但不能抛 no such table
    for call in (lambda: SD.machine_ls(c), lambda: SD.machine_show(c, "srv-gcp-1"),
                 lambda: SD.machine_set(c, "srv-gcp-1", pool="light"),
                 lambda: SD.machine_register(c, _m()), lambda: SD.machine_report(c, {"id": "srv-gcp-1", "uuid": "u"})):
        with pytest.raises(SD.MachineTableMissing):
            call()
    c.batch([(s, []) for s in stmts if "TABLE IF NOT EXISTS machine" in s])      # 建表后立刻可用
    assert SD.machine_ls(c) == []
    c.close()


def test_ls_online_follows_worker_heartbeat(conn):
    """云端机没有看门：machine.seen_at 停在登记时刻，在线要看同名 worker 的 seen_at。"""
    SD.machine_register(conn, _m(id="cc-C-2", uuid="u-c", env_kind="claude-cloud", provider="anthropic"))
    conn.batch([("UPDATE machine SET seen_at = strftime('%Y-%m-%dT%H:%M:%fZ','now','-2 hours') WHERE id = 'cc-C-2'", [])])
    assert SD.machine_ls(conn)[0]["online"] is False                  # 没有 worker 在报到
    SD.worker_seen(conn, "cc-C-2", state="idle")
    r = SD.machine_ls(conn)[0]
    assert r["online"] is True
    assert r["seen_at"].isoformat()[:19] == str(r["worker_seen_at"]).replace(" ", "T")[:19]
    assert not isinstance(r["seen_at"], str)                          # 12-10：曾是字符串，_fmt_time 崩


def test_fmt_time_accepts_str_and_datetime():
    from guji_manager.jobs.cli import _fmt_time
    assert _fmt_time("2026-12-10T08:00:00.000Z") == "12-10 00:00"
    assert _fmt_time(None) == "-"
