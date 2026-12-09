"""机器注册表 machine（store_d1）：登记冲突、心跳认 uuid、pool 决定重型单、排空不领单。在本机 SQLite 上跑同一份 schema_d1.sql。"""
from __future__ import annotations

import pytest

from guji_manager.jobs import d1, store_d1 as SD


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


def test_claim_works_before_machine_table_exists():
    """新版先发、表后建：没有 machine 表时领单不报错，按旧前缀规则。"""
    c = d1.connect({"driver": "sqlite", "path": ":memory:"})
    text = open(__import__("guji_manager.jobs", fromlist=["x"]).__file__.replace("__init__.py", "schema_d1.sql"),
                encoding="utf-8").read()
    stmts = [s.strip() for s in text.split(";\n") if s.strip() and not s.strip().startswith("--")]
    c.batch([(s, []) for s in stmts if "TABLE IF NOT EXISTS machine" not in s])
    SD._MACHINE_MISSING_UNTIL = 0.0
    assert SD.machine_policy(c, "w2-1") is None
    SD._MACHINE_MISSING_UNTIL = 0.0
    assert SD.claim(c, "w2-1") is None            # 队列空，但不能抛 no such table
    SD._MACHINE_MISSING_UNTIL = 0.0                # 别让这次的缓存影响别的测试
    c.close()
