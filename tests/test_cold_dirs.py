from datetime import datetime, timedelta, timezone

import pytest

from guji_manager.jobs import cold_dirs as C


@pytest.fixture()
def env(tmp_path, monkeypatch):
    root = tmp_path / "tmp"
    root.mkdir()
    monkeypatch.setattr(C, "roots", lambda: [root])
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(C.Path, "home", classmethod(lambda cls: tmp_path / "home"))
    C._checked.clear()
    return root


def _mk(root, name, job, files=("glyph_pin/x.bin", "run.json", "run.log")):
    d = root / name
    for f in files:
        p = d / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * 10)
    if job is not None:
        C.mark(d, job)
    return d


def _ago(h):
    return (datetime.now(timezone.utc) - timedelta(hours=h)).isoformat()


def test_succeeded_cleaned_and_logs_kept(env, tmp_path):
    d = _mk(env, "guji-cold-v35-010", 1)
    freed = C.clean(lambda i: {"status": "succeeded"}, say=lambda *_: None)
    assert freed > 0 and not d.exists()
    keep = tmp_path / "home" / "guji-cold-keep" / "guji-cold-v35-010"
    assert (keep / "run.json").exists() and (keep / "run.log").exists() and not (keep / "x.bin").exists()


def test_running_unknown_unmarked_not_touched(env):
    a = _mk(env, "guji-cold-a", 1)
    b = _mk(env, "guji-cold-b", 2)
    c = _mk(env, "guji-cold-c", None)                     # 没标记
    d = _mk(env, "other-dir", 3)                          # 不是 guji-cold-*
    jobs = {1: {"status": "running"}, 2: None, 3: {"status": "succeeded"}}
    C.clean(lambda i: jobs.get(i), say=lambda *_: None)
    assert a.exists() and b.exists() and c.exists() and d.exists()


def test_failed_kept_48h_then_cleaned(env):
    young = _mk(env, "guji-cold-y", 1)
    old = _mk(env, "guji-cold-o", 2)
    jobs = {1: {"status": "failed", "finished_at": _ago(10)}, 2: {"status": "failed", "finished_at": _ago(50)}}
    C.clean(lambda i: jobs[i], say=lambda *_: None)
    assert young.exists() and not old.exists()


def test_pressure_cleans_failed_oldest_first_and_stops(env):
    import os
    a = _mk(env, "guji-cold-a", 1)
    b = _mk(env, "guji-cold-b", 2)
    os.utime(a, (1, 1))                                   # a 更旧
    jobs = {1: {"status": "failed", "finished_at": _ago(1)}, 2: {"status": "failed", "finished_at": _ago(1)}}
    C.PRESSURE_GB, old = 15.0, C.PRESSURE_GB
    try:
        # 盘紧且清完一个就够（free 14.9999 GiB + 释放字节折算后 ≥ 15）：只清最旧的
        freed = C.clean(lambda i: jobs[i], say=lambda *_: None, free_gb=14.99999999)
    finally:
        C.PRESSURE_GB = old
    assert freed > 0 and not a.exists() and b.exists()


def test_checked_throttle(env):
    d = _mk(env, "guji-cold-t", 1)
    calls = []
    C.clean(lambda i: calls.append(i) or {"status": "running"}, say=lambda *_: None)
    C.clean(lambda i: calls.append(i) or {"status": "succeeded"}, say=lambda *_: None)    # 5 分钟内不再问
    assert calls == [1] and d.exists()


def test_mark_only_for_cold_dirs(tmp_path):
    assert C.mark(tmp_path / "x", 1) is False
    assert C.mark(tmp_path / "guji-cold-z", 1) is True and (tmp_path / "guji-cold-z" / C.MARK).exists()


def test_drop_own_only_marked_own_dir(tmp_path, monkeypatch):
    from guji_manager.jobs import cold_dirs as C
    monkeypatch.setenv("HOME", str(tmp_path))
    d = tmp_path / "guji-cold-x-1"
    d.mkdir()
    (d / "big.bin").write_bytes(b"0" * 1000)
    (d / "r.json").write_text("{}")
    C.mark(d, 5, 1)
    assert C.drop_own(d, 6, lambda m: None) == 0 and d.exists()          # 别的单的标记不删
    assert C.drop_own(d, 5, lambda m: None) > 0 and not d.exists()
    e = tmp_path / "guji-cold-nomark"
    e.mkdir()
    assert C.drop_own(e, 5, lambda m: None) == 0 and e.exists()           # 没标记不碰
    f = tmp_path / "other"
    f.mkdir()
    (f / ".guji-job").write_text('{"job": 5}')
    assert C.drop_own(f, 5, lambda m: None) == 0 and f.exists()           # 非 guji-cold- 前缀不碰
    assert C.drop_own(None, 5) == 0


def test_clean_after_job_cleans_cold_book_bench(tmp_path, monkeypatch):
    from guji_manager.jobs import runner as R, cold_dirs as C
    monkeypatch.delenv("GUJI_JOBS_KEEP_ARTIFACTS", raising=False)
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "dh"))
    monkeypatch.setenv("GUJI_DATA_CACHE", str(tmp_path / "none"))
    cold = tmp_path / "guji-cold-t-9"
    cold.mkdir()
    (cold / "a").write_bytes(b"1" * 10)
    C.mark(cold, 9, 1)
    ws = tmp_path / "ws"
    for rel in ("cache", "products", "data_full"):
        (ws / rel / "01").mkdir(parents=True)
        (ws / rel / "01" / "x").write_text("x")
    (ws / "cache" / "_judge").mkdir()
    work = tmp_path / "dh" / "bench-cache" / "work" / "decide" / "bk"
    (work / "20260101").mkdir(parents=True)
    (work / "20260101" / "f").write_text("x")

    class Stub:
        id = 9
        ws = str(tmp_path / "ws")
        spec = {"kind": "bench", "book": "01", "env": {"GUJI_CACHE_DIR": str(cold)}, "bench": {"id": "decide", "book": "bk"}}
    R.Job._clean_after_job(Stub(), "failed")
    assert not cold.exists() and not work.exists()
    assert not (ws / "cache" / "01").exists() and not (ws / "products" / "01").exists()
    assert (ws / "cache" / "_judge").exists()                              # 非册号目录不动


def test_prune_keep_age_and_cap(tmp_path, monkeypatch):
    import os
    import time
    from guji_manager.jobs import cold_dirs as C
    root = tmp_path / "guji-cold-keep"
    root.mkdir()
    for name, age_d, sz in (("old", 20, 10), ("a", 3, 700), ("b", 2, 700), ("c", 1, 700)):
        d = root / name
        d.mkdir()
        (d / "x").write_bytes(b"0" * sz)
        t = time.time() - age_d * 86400
        os.utime(d, (t, t))
    monkeypatch.setattr(C, "KEEP_MAX_GB", 1500 / 2**30)          # 只放得下两个 700 字节的
    n = C.prune_keep(lambda m: None, root)
    names = sorted(p.name for p in root.iterdir())
    assert n == 2 and names == ["b", "c"]                         # old 超龄、a 最旧超量
    assert C.prune_keep(lambda m: None, tmp_path / "none") == 0


def test_kept_artifacts_hold_and_expire(tmp_path, monkeypatch):
    from guji_manager.jobs import runner as R
    monkeypatch.setattr(R, "HOME", tmp_path / "home")
    monkeypatch.delenv("GUJI_JOBS_KEEP_ARTIFACTS", raising=False)
    monkeypatch.setenv("GUJI_DATA_CACHE", str(tmp_path / "none"))
    monkeypatch.setattr(R, "_prune_data_home", lambda *a, **k: 0)
    monkeypatch.setattr(R, "_prune_cold_keep", lambda: 0)
    ws = tmp_path / "ws"
    (ws / "products" / "01").mkdir(parents=True)
    (ws / "products" / "01" / "x").write_text("x")

    class Stub:
        id = 3
        pushed = False
        ws = str(tmp_path / "ws")
        spec = {"kind": "rerun", "book": "01", "output": {"pack": True}, "env": {}}
    R.Job._clean_after_job(Stub(), "failed")
    assert (ws / "products" / "01").exists()                      # 要存包没存成：留着给重试
    assert R._kept_load()[0]["book"] == "01"
    R._clean_kept_artifacts(lambda m: None)
    assert (ws / "products" / "01").exists()                      # 没满 24 小时
    rows = R._kept_load()
    rows[0]["at"] -= 25 * 3600
    R._kept_save(rows)
    R._clean_kept_artifacts(lambda m: None)
    assert not (ws / "products" / "01").exists() and R._kept_load() == []


def test_prune_data_home_keep_recent_skips_unsaved(tmp_path, monkeypatch):
    import os
    import time
    from pathlib import Path
    from guji_manager.jobs import runner as R
    import guji_manager.datastore.workcopy as W
    wss = []
    for i, name in enumerate(("w1", "w2", "w3", "w4")):
        ws = tmp_path / name
        d = tmp_path / "data" / name
        d.mkdir(parents=True)
        (d / "f").write_text("x")
        t = time.time() - (10 - i) * 100                          # w4 最新
        os.utime(d, (t, t))
        wss.append((ws, d))
    monkeypatch.setattr(R, "_workspace_roots", lambda: [w for w, _ in wss])
    monkeypatch.setattr(W, "data_dir", lambda ws: tmp_path / "data" / Path(ws).name)
    monkeypatch.setattr(R, "_central_unsaved", lambda ws: "有没推的改动" if Path(ws).name == "w1" else None)
    monkeypatch.setattr(W, "local_changes", lambda ws, g=None: [])
    out = []
    n = R._prune_data_home(out.append, keep_recent=1, protect=tmp_path / "w2")
    left = sorted(p.name for p in (tmp_path / "data").iterdir())
    assert left == ["w1", "w2", "w4"] and n == 1                  # w4 最新留、w2 受保护留、w1 有未推改动留、w3 删
    assert any("w1" in m and "不清" in m for m in out)


def test_sweep_all_in_use_fresh_and_unmarked(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys
    import time
    from guji_manager.jobs import cold_dirs as C
    monkeypatch.setattr(C, "roots", lambda: [tmp_path])
    monkeypatch.setattr(C, "FRESH_S", 60)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    def mk(name, age=600, marker=None, size=100):
        d = tmp_path / name
        d.mkdir()
        (d / "f.bin").write_bytes(b"0" * size)
        (d / "r.json").write_text("{}")
        if marker is not None:
            C.mark(d, marker, 1)
        t = time.time() - age
        os.utime(d, (t, t))
        return d
    unmarked = mk("guji-cold-old")                      # 没标记的旧目录：也清
    done = mk("guji-cold-done", marker=1)
    fresh = mk("guji-cold-fresh", age=5)                # 刚建：宽限期内不清
    busy = mk("guji-cold-busy")
    running = mk("guji-cold-running", marker=2)
    junk = mk("guji-snap-x", age=7 * 3600)              # 登记的其余临时目录：超龄且没人用才清
    young = mk("guji-snap-y", age=3600)
    other = mk("unrelated-dir")                         # 没登记的前缀不碰
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], env={**os.environ, "GUJI_CACHE_DIR": str(busy)})
    try:
        time.sleep(0.3)
        out = []
        C.sweep_all(out.append, lambda i: {"status": "running" if i == 2 else "succeeded"})
    finally:
        p.kill()
        p.wait()
    gone = {d.name for d in (unmarked, done, fresh, busy, running, junk, young, other) if not d.exists()}
    assert gone == {"guji-cold-old", "guji-cold-done", "guji-snap-x"}
    assert any("有进程在用" in m and "busy" in m for m in out)
    assert (tmp_path / "home" / "guji-cold-keep" / "guji-cold-old" / "r.json").exists()    # json 先拷出去


def test_prune_backs_up_allowed_leftovers_and_names_files(tmp_path, monkeypatch):
    """清副本前：被放行的本机不一致文件（uid 账行）要列进日志并备份；核对出错不清；未推改动的原因点名文件。"""
    import time
    from pathlib import Path
    from guji_manager.jobs import runner as R
    import guji_manager.datastore.workcopy as W
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    ws = tmp_path / "w1"
    d = tmp_path / "data" / "w1"
    (d / "feedback" / "uid").mkdir(parents=True)
    (d / "feedback" / "uid" / "1.jsonl").write_text('{"id":"a","by":"cc-B-47"}\n')
    monkeypatch.setattr(R, "_workspace_roots", lambda: [ws])
    monkeypatch.setattr(W, "data_dir", lambda w: d)
    monkeypatch.setattr(R, "_central_unsaved", lambda w: None)
    monkeypatch.setattr(W, "local_changes", lambda w, g=None: ["feedback/uid/1.jsonl"])
    monkeypatch.setattr(R, "HOME", tmp_path)          # 算盘余用；CI 上没有 ~/.guji-jobs
    out = []
    assert R._prune_data_home(out.append, keep_recent=0) == 1
    assert not d.exists()
    bk = list((home / ".guji-prune-backup" / "w1").glob("*/feedback/uid/1.jsonl"))
    assert len(bk) == 1 and "cc-B-47" in bk[0].read_text()
    assert any("feedback/uid/1.jsonl" in m and "已备份" in m for m in out)
    # 核对不一致文件出错 → 不清
    d.mkdir(parents=True)
    (d / "f").write_text("x")
    def boom(w, g=None):
        raise SystemExit("没有同步状态")
    monkeypatch.setattr(W, "local_changes", boom)
    out2 = []
    assert R._prune_data_home(out2.append, keep_recent=0) == 0 and d.exists()
    assert any("不清" in m for m in out2)


def test_central_unsaved_names_dirty_files(tmp_path, monkeypatch):
    from guji_manager.jobs import runner as R
    import guji_manager.datastore.workcopy as W
    d = tmp_path / "data"
    d.mkdir()
    monkeypatch.setattr(W, "data_dir", lambda w: d)
    monkeypatch.setattr(W, "read_state", lambda data: {"glyph_db_fp": None})
    monkeypatch.setattr(W, "local_changes", lambda w, g=None: ["books/1.yaml", "feedback/lists/x.jsonl"])
    monkeypatch.setattr(R, "_uid_leftover_only", lambda *a: False)
    why = R._central_unsaved(tmp_path / "ws")
    assert why.startswith("有没推的改动") and "books/1.yaml" in why


def _prune_setup(tmp_path, monkeypatch):
    from pathlib import Path
    from guji_manager.jobs import runner as R
    import guji_manager.datastore.workcopy as W
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    ws = tmp_path / "w1"
    d = tmp_path / "data" / "w1"
    (d / "feedback" / "uid").mkdir(parents=True)
    (d / "feedback" / "uid" / "1.jsonl").write_text('{"id":"a","by":"cc-B-47"}\n')
    monkeypatch.setattr(R, "_workspace_roots", lambda: [ws])
    monkeypatch.setattr(W, "data_dir", lambda w: d)
    monkeypatch.setattr(R, "_central_unsaved", lambda w: None)
    monkeypatch.setattr(W, "local_changes", lambda w, g=None: ["feedback/uid/1.jsonl"])
    return R, d, home


def test_prune_blocked_when_disk_too_small_reports_note(tmp_path, monkeypatch):
    R, d, home = _prune_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(R, "_free_gb", lambda: 0.5)
    out = []
    assert R._prune_data_home(out.append, keep_recent=0) == 0 and d.exists()
    assert any("盘余" in m and "不够备份" in m for m in out)
    assert "盘会一直满" in R.hb_note("") and "w1" in R.hb_note("")
    R.PRUNE_NOTE.clear()               # 心跳备注带上，看板上看得到
    assert not (home / ".guji-prune-backup").exists()


def test_prune_sha_mismatch_removes_leftover_and_keeps_copy(tmp_path, monkeypatch):
    R, d, home = _prune_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(R, "_free_gb", lambda: 100.0)
    real = R._sha_file
    monkeypatch.setattr(R, "_sha_file", lambda p: "x" if "guji-prune-backup" in str(p) else real(p))
    out = []
    assert R._prune_data_home(out.append, keep_recent=0) == 0 and d.exists()
    assert not list((home / ".guji-prune-backup").glob("*/*")) if (home / ".guji-prune-backup").exists() else True
    assert any("备份失败" in m and "sha" in m for m in out)


def test_prune_purges_old_backups(tmp_path, monkeypatch):
    import os
    import time
    R, d, home = _prune_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(R, "_free_gb", lambda: 100.0)
    old = home / ".guji-prune-backup" / "w9" / "20261201T000000Z"
    old.mkdir(parents=True)
    t = time.time() - 8 * 86400
    os.utime(old, (t, t))
    out = []
    R._prune_data_home(out.append, keep_recent=0)
    assert not old.exists()


def test_purge_only_timestamp_dirs_and_notes_per_ws(tmp_path, monkeypatch):
    import os
    import time
    R, d, home = _prune_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(R, "_free_gb", lambda: 100.0)
    bk = home / ".guji-prune-backup" / "w9"
    old, other = bk / "20261201T000000Z", bk / "keep-me"
    old.mkdir(parents=True); other.mkdir()
    t = time.time() - 9 * 86400
    for q in (old, other):
        os.utime(q, (t, t))
    R.PRUNE_NOTE.clear()
    R.PRUNE_NOTE["blocked-ws"] = "清副本被拦：blocked-ws 盘余不够"
    R._prune_data_home(lambda m: None, keep_recent=0)
    assert not old.exists() and other.exists()                          # 只删时间戳目录
    assert "blocked-ws" in R.hb_note("") and "w1：1 个文件" in R.hb_note("")   # 后一个成功不冲掉前一个被拦的
    assert "备份目录里还有" in R.hb_note("")
    R.PRUNE_NOTE.clear()


def _replicas(tmp_path, monkeypatch, names, free):
    """造几份副本（``names`` 从旧到新，新旧写在状态文件的 ``at`` 里，目录 mtime 故意反着）；盘余＝``free``（GB，按剩几份算）。"""
    import os
    from pathlib import Path
    from guji_manager.jobs import runner as R
    import guji_manager.datastore.workcopy as W
    data = tmp_path / "data"
    for i, name in enumerate(names):
        d = data / name
        d.mkdir(parents=True)
        W.write_state(d, rev=1)
        st = W.read_state(d)
        st["at"] = f"2026-12-{10 + i:02d}T00:00:00+00:00"
        (d / W.STATE).write_text(__import__("json").dumps(st))
        os.utime(d, (1000.0 * (len(names) - i),) * 2)
    monkeypatch.setattr(R, "_workspace_roots", lambda: [tmp_path / n for n in names])
    monkeypatch.setattr(W, "data_dir", lambda ws: data / Path(ws).name)
    monkeypatch.setattr(R, "_central_unsaved", lambda ws: None)
    monkeypatch.setattr(W, "local_changes", lambda ws, g=None: [])
    monkeypatch.setattr(R, "SWEEP_FREE_GB", 10.0)
    monkeypatch.setattr(R, "_free_gb", lambda: free(sum(1 for d in data.iterdir())))
    return R, data


def test_prune_data_home_extra_replicas_kept_while_disk_above_floor(tmp_path, monkeypatch):
    R, data = _replicas(tmp_path, monkeypatch, ("w1", "w2", "w3", "w4", "w5"), lambda n: 100.0)
    out = []
    assert R._prune_data_home(out.append, keep_recent=4, protect=tmp_path / "w5") == 1
    assert sorted(p.name for p in data.iterdir()) == ["w2", "w3", "w4", "w5"]      # 按状态时间清最久没用的，不按目录 mtime
    assert any("留 4 份" in m and "下限" in m for m in out)


def test_prune_data_home_below_floor_drops_extras_but_keeps_two(tmp_path, monkeypatch):
    R, data = _replicas(tmp_path, monkeypatch, ("w1", "w2", "w3", "w4"), lambda n: 3.0)
    assert R._prune_data_home(lambda m: None, keep_recent=8, protect=tmp_path / "w4") == 2
    assert sorted(p.name for p in data.iterdir()) == ["w3", "w4"]


def test_prune_data_home_stops_once_back_above_floor(tmp_path, monkeypatch):
    R, data = _replicas(tmp_path, monkeypatch, ("w1", "w2", "w3", "w4"), lambda n: 100.0 if n <= 3 else 3.0)
    assert R._prune_data_home(lambda m: None, keep_recent=8, protect=tmp_path / "w4") == 1
    assert sorted(p.name for p in data.iterdir()) == ["w2", "w3", "w4"]


def test_replica_used_marker_size_cache_and_report(tmp_path, monkeypatch):
    R, data = _replicas(tmp_path, monkeypatch, ("w1", "w2", "w3"), lambda n: 50.0)
    (data / "w1" / "f").write_bytes(b"0" * 2000)
    assert R._prune_data_home(lambda m: None, keep_recent=3, protect=tmp_path / "w1") == 0
    assert (data / "w1" / R.REPLICA_USED).exists()                       # 本单那份记为刚用过
    assert max(R._replicas())[1] == tmp_path / "w1"
    first = R._replica_bytes(tmp_path / "w1", data / "w1")
    (data / "w1" / "g").write_bytes(b"0" * 5000)
    assert R._replica_bytes(tmp_path / "w1", data / "w1") == first       # 状态没变：用缓存
    msg, d = R._replica_report()
    assert "3 份" in msg and "下限" in msg and set(d["replicas"]["sizes_gb"]) == {"w1", "w2", "w3"}
    empty = tmp_path / "data" / "w9"
    empty.mkdir()
    R._replica_touch(empty)
    assert not list(empty.iterdir())                                      # 没有同步状态的空目录不写标记
