from guji_manager.jobs import store_d1 as D


class _C:
    def q(self, *a, **k):
        return [{"id": "cc-C-15", "enabled": 1, "seen_at": None, "worker_seen_at": "2026-12-28T01:45:00Z", "worker_state": "idle",
                 "manager_version": "0.7.158", "worker_runner": "45a40107d m0.8.203 p0.8.202 torch=2"},
                {"id": "x", "enabled": 1, "seen_at": None, "worker_seen_at": None, "worker_state": None,
                 "manager_version": "0.7.1", "worker_runner": None}]


def test_machine_ls_takes_runner_and_prep_versions_from_worker(monkeypatch):
    monkeypatch.setattr(D, "_need_machine_table", lambda c: None)
    rows = {r["id"]: r for r in D.machine_ls(_C())}
    a = rows["cc-C-15"]
    assert (a["manager_version"], a["prep_manager_version"], a["manager_version_table"]) == ("0.8.203", "0.8.202", "0.7.158")
    assert rows["x"]["manager_version"] == "0.7.1" and rows["x"]["prep_manager_version"] is None
