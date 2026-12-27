"""缺省持久缓存目录超上限就清空冷启动（12-16，SGW 006/007/012 反复失联）。"""
from guji_manager.jobs import runner as R


def _job(env=None):
    j = object.__new__(R.Job)
    j.spec = {"env": env or {}}
    j.evs = []
    j.ev = lambda msg, **kw: j.evs.append((msg, kw))
    return j


def _mk(tmp_path, monkeypatch, mb):
    monkeypatch.setattr(R, "_DOTCACHE", tmp_path)
    monkeypatch.delenv("GUJI_CACHE_DIR", raising=False)
    monkeypatch.setenv("GUJI_JOBS_CACHE_CAP_GB", "0.001")   # ≈1 MB
    d = tmp_path / "guji-jobs-cache"
    d.mkdir()
    (d / "x.bin").write_bytes(b"0" * mb * 1048576)
    return d


def test_over_cap_cleared(tmp_path, monkeypatch):
    d = _mk(tmp_path, monkeypatch, 3)
    j = _job()
    j._cap_cache_dir()
    assert not d.exists() and j.evs[0][1].get("level") == "warn"


def test_under_cap_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "_DOTCACHE", tmp_path)
    monkeypatch.delenv("GUJI_CACHE_DIR", raising=False)
    monkeypatch.setenv("GUJI_JOBS_CACHE_CAP_GB", "8")
    d = tmp_path / "guji-jobs-cache"
    d.mkdir()
    (d / "x").write_bytes(b"0")
    _job()._cap_cache_dir()
    assert d.exists()


def test_custom_dir_untouched(tmp_path, monkeypatch):
    d = _mk(tmp_path, monkeypatch, 3)
    _job({"GUJI_CACHE_DIR": "/tmp/other"})._cap_cache_dir()
    assert d.exists()


def test_resources_has_disk():
    d = R._resources()
    assert d["disk_free_gb"] >= 0


def test_cap_cache_runs_before_judge_pull_not_after():
    """缓存上限清理必须在取回判官包之前（pull_judge 开头），不能在 run_pipeline 里：后者会把刚取回的 .pull 记录清掉（#32159）。"""
    import inspect
    from guji_manager.jobs import runner as R
    assert "_cap_cache_dir()" in inspect.getsource(R.Job.pull_judge)
    assert "_cap_cache_dir()" not in inspect.getsource(R.Job.run_pipeline)
