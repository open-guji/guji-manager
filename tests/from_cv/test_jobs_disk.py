"""执行方磁盘：job 目录结束即删，领单前清旧的 job 目录、空间不够就不领单（writes 不碰缓存）。"""
from guji_manager.jobs import runner as R


def test_clean_job_dirs_removes_only_job_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "HOME", tmp_path)
    (tmp_path / "job1589-a1").mkdir()
    (tmp_path / "job1589-a1" / "x.bin").write_bytes(b"x" * 1000)
    (tmp_path / "job1590-a2").mkdir()
    (tmp_path / "worker.log").write_text("keep")
    (tmp_path / "cache").mkdir()
    R._clean_job_dirs()
    assert not (tmp_path / "job1589-a1").exists()
    assert not (tmp_path / "job1590-a2").exists()
    assert (tmp_path / "worker.log").exists()
    assert (tmp_path / "cache").is_dir()


def test_disk_gate_passes_when_enough_space(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "HOME", tmp_path)
    monkeypatch.setattr(R, "MIN_FREE_GB", 0)
    assert R._disk_gate() is None


def test_disk_gate_refuses_when_short(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "HOME", tmp_path)
    monkeypatch.setattr(R, "MIN_FREE_GB", 10 ** 9)
    msg = R._disk_gate()
    assert msg and "不领单" in msg


def test_failed_job_keeps_only_run_log_and_prunes(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "HOME", tmp_path)
    monkeypatch.setattr(R, "FAILED_LOGS", tmp_path / "failed-logs")
    monkeypatch.setattr(R, "FAILED_LOGS_KEEP", 2)
    for i in range(3):
        d = tmp_path / f"job{i}-a1"
        d.mkdir()
        (d / "run.log").write_text("log")
        (d / "big.bin").write_bytes(b"x" * 100)
        R._retire_dir(d, "failed", i, 1)
        assert not d.exists()
    names = sorted(p.name for p in (tmp_path / "failed-logs").iterdir())
    assert len(names) == 2


def test_succeeded_job_dir_is_removed_entirely(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "HOME", tmp_path)
    monkeypatch.setattr(R, "FAILED_LOGS", tmp_path / "failed-logs")
    d = tmp_path / "job9-a1"
    d.mkdir()
    (d / "run.log").write_text("log")
    R._retire_dir(d, "succeeded", 9, 1)
    assert not d.exists()
    assert not (tmp_path / "failed-logs").exists()


def test_disk_gate_clears_caches_before_refusing(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "HOME", tmp_path)
    uv = tmp_path / "uv"; uv.mkdir(); (uv / "x").write_text("x")
    monkeypatch.setattr(R, "_CACHES", (uv,))
    monkeypatch.setattr(R, "MIN_FREE_GB", 10 ** 9)
    msg = R._disk_gate(say=lambda *_: None)
    assert msg and "不领单" in msg
    assert not uv.exists()


def _mk_ws(root, name, pins, *, manifests=()):
    """造一个工作区：books/*.yaml 钉 pins，config/glyph-pack/g<N>/manifest.json 给 manifests。"""
    ws = root / name
    (ws / "books").mkdir(parents=True)
    (ws / "output").mkdir()
    for i, p in enumerate(pins):
        (ws / "books" / f"v{i}.yaml").write_text(f"id: v{i}\nglyph_pin: {p}\n")
    for n in manifests:
        d = ws / "config" / "glyph-pack" / f"g{n}"
        d.mkdir(parents=True)
        (d / "manifest.json").write_text('{"digest": "x"}')
    return ws


def _patch_pins(monkeypatch, tmp_path, pins_by_ws):
    """pins_in_use 不开 cv 引擎：按工作区查表；manifest 按文件在不在。"""
    from guji_manager.ops import glyph_snapshot as GS
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(GS, "pins_in_use", lambda ws: {n: ["b"] for n in pins_by_ws[Path(ws)]})


from pathlib import Path  # noqa: E402


def test_prune_keeps_pinned_deletes_rebuildable_old(tmp_path, monkeypatch):
    ws = _mk_ws(tmp_path, "wsrepo", [3], manifests=(1, 2, 3))
    for n in (1, 2, 3):
        (ws / "output" / f"glyph-g{n}.db").write_bytes(b"x" * 1000)
    (ws / "output" / "glyph.db").write_bytes(b"live")
    _patch_pins(monkeypatch, tmp_path, {ws: [3]})
    freed = R._prune_glyph_dbs(say=lambda *_: None)
    assert freed == 2000
    assert not (ws / "output" / "glyph-g1.db").exists()
    assert not (ws / "output" / "glyph-g2.db").exists()
    assert (ws / "output" / "glyph-g3.db").exists()
    assert (ws / "output" / "glyph.db").exists()


def test_prune_keeps_old_db_without_manifest(tmp_path, monkeypatch):
    ws = _mk_ws(tmp_path, "wsrepo", [3], manifests=(3,))
    (ws / "output" / "glyph-g1.db").write_bytes(b"x")
    _patch_pins(monkeypatch, tmp_path, {ws: [3]})
    assert R._prune_glyph_dbs(say=lambda *_: None) == 0
    assert (ws / "output" / "glyph-g1.db").exists()


def test_prune_keeps_everything_when_pins_unreadable(tmp_path, monkeypatch):
    ws = _mk_ws(tmp_path, "wsrepo", [], manifests=(1,))
    (ws / "output" / "glyph-g1.db").write_bytes(b"x")
    from guji_manager.ops import glyph_snapshot as GS
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    def boom(_):
        raise RuntimeError("bad yaml")
    monkeypatch.setattr(GS, "pins_in_use", boom)
    assert R._prune_glyph_dbs(say=lambda *_: None) == 0
    assert (ws / "output" / "glyph-g1.db").exists()


def test_prune_finds_nested_book_workspaces(tmp_path, monkeypatch):
    ws = _mk_ws(tmp_path / "guji-workspace", "96mid-book", [18], manifests=(1, 18))
    (ws / "output" / "glyph-g1.db").write_bytes(b"x" * 10)
    (ws / "output" / "glyph-g18.db").write_bytes(b"y" * 10)
    _patch_pins(monkeypatch, tmp_path, {ws: [18]})
    assert R._prune_glyph_dbs(say=lambda *_: None) == 10
    assert not (ws / "output" / "glyph-g1.db").exists()
    assert (ws / "output" / "glyph-g18.db").exists()


def test_disk_gate_prunes_old_glyph_dbs(tmp_path, monkeypatch):
    ws = _mk_ws(tmp_path, "wsrepo", [2], manifests=(1, 2))
    (ws / "output" / "glyph-g1.db").write_bytes(b"x")
    _patch_pins(monkeypatch, tmp_path, {ws: [2]})
    monkeypatch.setattr(R, "HOME", tmp_path)
    monkeypatch.setattr(R, "MIN_FREE_GB", 0)
    assert R._disk_gate(say=lambda *_: None) is None
    assert not (ws / "output" / "glyph-g1.db").exists()


def test_prune_keep_recent_ignores_yaml_and_manifest(tmp_path, monkeypatch):
    import os
    ws = _mk_ws(tmp_path, "wsrepo", [1, 2, 3, 4, 5])      # 都被钉，且没有任何清单
    for n in range(1, 6):
        f = ws / "output" / f"glyph-g{n}.db"
        f.write_bytes(b"x" * 10)
        os.utime(f, (1000 + n, 1000 + n))
    _patch_pins(monkeypatch, tmp_path, {ws: [1, 2, 3, 4, 5]})
    assert R._prune_glyph_dbs(say=lambda *_: None) == 0             # 缺省档：全在用，不动
    assert R._prune_glyph_dbs(say=lambda *_: None, keep_recent=2) == 30
    left = sorted(p.name for p in (ws / "output").glob("glyph-g*.db"))
    assert left == ["glyph-g4.db", "glyph-g5.db"]


def test_disk_gate_escalates_to_keep_recent_only_when_short(tmp_path, monkeypatch):
    ws = _mk_ws(tmp_path, "wsrepo", [1, 2, 3, 4])
    for n in range(1, 5):
        (ws / "output" / f"glyph-g{n}.db").write_bytes(b"x")
    _patch_pins(monkeypatch, tmp_path, {ws: [1, 2, 3, 4]})
    monkeypatch.setattr(R, "HOME", tmp_path)
    monkeypatch.setattr(R, "MIN_FREE_GB", 0)
    monkeypatch.setattr(R, "GLYPH_DB_KEEP_RECENT", 1)
    R._disk_gate(say=lambda *_: None)
    assert len(list((ws / "output").glob("glyph-g*.db"))) == 4      # 空间够，不动
    monkeypatch.setattr(R, "MIN_FREE_GB", 10 ** 9)
    R._disk_gate(say=lambda *_: None)
    assert len(list((ws / "output").glob("glyph-g*.db"))) == 1


def test_prune_data_home_only_clean_oldest_first(tmp_path, monkeypatch):
    """盘不够时只删没有本地改动的中心库副本，从最久没动的删起，够了就停；有改动、判不清的不动（#18391）。"""
    import os
    from pathlib import Path
    import guji_manager.datastore.workcopy as W
    home = tmp_path / "home"
    dh = tmp_path / "dh"
    wss = {}
    for i, name in enumerate(["old", "dirty", "new", "broken"]):
        ws = home / name
        (ws / "output").mkdir(parents=True)
        (ws / ".central.json").write_text("{}", encoding="utf-8")
        (ws / "output" / "glyph.db").write_bytes(b"x")
        d = dh / "main" / name
        d.mkdir(parents=True)
        (d / "f.bin").write_bytes(b"y" * 10)
        os.utime(d, (1000 + i, 1000 + i))
        wss[name] = (ws, d)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(W, "data_dir", lambda ws: dh / "main" / Path(ws).name)
    monkeypatch.setattr(W, "read_state", lambda d: None if d.name == "broken" else {"glyph_db_fp": "fp"})
    monkeypatch.setattr(W, "local_changes", lambda ws, g: ["feedback/x"] if Path(ws).name == "dirty" else [])
    import guji_manager.ops.central_glyph as CG
    monkeypatch.setattr(CG, "glyph_hooks", lambda ws: type("H", (), {"fingerprint": staticmethod(lambda p: "fp")})())
    deleted = []
    free = {"gb": 1.0}
    monkeypatch.setattr(R, "_free_gb", lambda: free["gb"])
    real = R.shutil.rmtree

    def rm(p, **k):
        deleted.append(Path(p).name)
        real(p, **k)
        free["gb"] += 3
    monkeypatch.setattr(R.shutil, "rmtree", rm)
    n = R._prune_data_home(lambda m: None, target_gb=5)
    # broken 读不出状态跳过；old 先删（+3→4 仍不够），dirty 有改动跳过，new 再删（→7 够了）
    assert n == 2 and deleted == ["old", "new"]
    assert wss["dirty"][1].exists() and wss["broken"][1].exists()
    assert not (wss["old"][0] / "output" / "glyph.db").exists() and (wss["dirty"][0] / "output" / "glyph.db").exists()


def test_prune_data_home_keeps_unexported_glyph_db(tmp_path, monkeypatch):
    from pathlib import Path
    import guji_manager.datastore.workcopy as W
    import guji_manager.ops.central_glyph as CG
    home = tmp_path / "home"
    ws = home / "a"
    (ws / "output").mkdir(parents=True)
    (ws / ".central.json").write_text("{}", encoding="utf-8")
    (ws / "output" / "glyph.db").write_bytes(b"x")
    d = tmp_path / "dh" / "main" / "a"
    d.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(W, "data_dir", lambda w: d)
    monkeypatch.setattr(W, "read_state", lambda x: {"glyph_db_fp": "old"})
    monkeypatch.setattr(W, "local_changes", lambda w, g: [])
    monkeypatch.setattr(CG, "glyph_hooks", lambda w: type("H", (), {"fingerprint": staticmethod(lambda p: "new")})())
    monkeypatch.setattr(R, "_free_gb", lambda: 1.0)
    assert R._prune_data_home(lambda m: None, target_gb=5) == 0 and d.exists()


def test_disk_gate_clears_rest_of_dotcache_last_biggest_first(tmp_path, monkeypatch):
    """_CACHES 清完还不够：~/.cache 其余的（pip、huggingface…）大的先清，够了就停；符号链接不跟（11-29 worker-7 剩 4.8G）。"""
    monkeypatch.setattr(R, "HOME", tmp_path)
    monkeypatch.setattr(R, "_CACHES", ())
    dc = tmp_path / "dotcache"
    (dc / "pip").mkdir(parents=True); (dc / "pip" / "a").write_bytes(b"x" * 300)
    (dc / "huggingface").mkdir(); (dc / "huggingface" / "m").write_bytes(b"x" * 100)
    keep = tmp_path / "book-repo"; keep.mkdir(); (keep / "experiments").mkdir()
    (dc / "link").symlink_to(keep)
    monkeypatch.setattr(R, "_DOTCACHE", dc)
    monkeypatch.setattr(R, "MIN_FREE_GB", 5)
    monkeypatch.setattr(R, "_free_gb", lambda: 10 if not (dc / "pip").exists() else 0)   # 清完最大的 pip 就够了
    monkeypatch.setattr(R, "_clean_job_dirs", lambda: None)
    monkeypatch.setattr(R, "_prune_glyph_dbs", lambda *a, **k: None)
    monkeypatch.setattr(R, "SWEEP_FREE_GB", 0)
    R._clean_dotcache(say=lambda *_: None)
    assert not (dc / "pip").exists() and (dc / "huggingface").exists()   # 大的先清，够了就停
    assert keep.exists() and (keep / "experiments").exists()      # 符号链接指的书仓不动
