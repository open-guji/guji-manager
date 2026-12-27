"""资源常数表（config/resources.json＋resources.get）：缺省值不变、环境变量覆盖、类型照缺省、没登记的名字报错。"""
import pytest

from guji_manager import resources as R

#: 12-27 迁入时各读口的原缺省（改动前代码里写死的值）；以后要改缺省就改 json 并同步这里，让改值留痕
ORIGINAL = {"LAND_MIN_FREE_GB": 3.0, "PUBLISH_MIN_HOURS": 3.0, "UPLOAD_BATCH_WORKERS": 4, "JOBS_SLOW_S": 3.0, "JOBS_SLOW_ROWS": 20000,
            "JOBS_REAP_EVERY": 5, "JOBS_IDLE_EVERY": 5, "JOBS_FAIL_NOTIFY_MIN": 5.0, "JOBS_DONE_NOTIFY_MIN": 2.0, "JOBS_LEASE_MIN": 4,
            "JOBS_LOST_FREE": 10, "JOBS_BACKOFF_MIN": 5, "FETCH_TIMEOUT": 600.0, "FETCH_MIN_FREE_GB": 10.0}


def test_defaults_unchanged(monkeypatch):
    for k in ORIGINAL:
        monkeypatch.delenv("GUJI_" + k, raising=False)
    assert {k: R.get(k) for k in ORIGINAL} == ORIGINAL
    assert set(R.table()) == set(ORIGINAL)


def test_env_overrides_with_default_type(monkeypatch):
    monkeypatch.setenv("GUJI_JOBS_LEASE_MIN", "9")
    monkeypatch.setenv("GUJI_FETCH_TIMEOUT", "30")
    assert R.get("JOBS_LEASE_MIN") == 9 and isinstance(R.get("JOBS_LEASE_MIN"), int)
    assert R.get("FETCH_TIMEOUT") == 30.0 and isinstance(R.get("FETCH_TIMEOUT"), float)
    monkeypatch.setenv("GUJI_JOBS_LEASE_MIN", "")
    assert R.get("JOBS_LEASE_MIN") == 4


def test_unknown_name_raises():
    with pytest.raises(KeyError):
        R.get("NO_SUCH_CONSTANT")
