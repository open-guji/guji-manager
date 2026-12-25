"""collect._pull：db pull 被挡且只有 glyph_store 文件不一致时，备份后 --force；别的文件不一致不动。"""
from pathlib import Path

from guji_manager import collect


def _setup(monkeypatch, tmp_path, changed):
    data = tmp_path / "main" / "ws1"
    for c in changed:
        f = data / c
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x", encoding="utf-8")
    calls = []

    def fake_run(cmd, env, tries=1):
        calls.append(list(cmd))
        return 1 if "--force" not in cmd and len(calls) == 1 else 0

    monkeypatch.setattr(collect, "_run", fake_run)
    import guji_manager.datastore.workcopy as wc
    monkeypatch.setattr(wc, "local_changes", lambda ws, glyph=None: list(changed))
    monkeypatch.setattr(wc, "data_dir", lambda ws: data)
    return calls, data


def test_only_glyph_store_forces_with_backup(monkeypatch, tmp_path):
    calls, data = _setup(monkeypatch, tmp_path, ["output/glyph_store/instances/v2.jsonl"])
    assert collect._pull(str(tmp_path / "w"), {}, 1) == 0
    assert any("--force" in c for c in calls)
    baks = list(data.parent.glob("glyph-bak-*"))
    assert baks and (baks[0] / "output/glyph_store/instances/v2.jsonl").is_file()


def test_other_files_not_forced(monkeypatch, tmp_path):
    calls, _ = _setup(monkeypatch, tmp_path, ["output/glyph_store/instances/v2.jsonl", "config/book_defaults.yaml"])
    assert collect._pull(str(tmp_path / "w"), {}, 1) == 1
    assert not any("--force" in c for c in calls)


def _setup2(monkeypatch, tmp_path, changed, sync_rc):
    calls, data = _setup(monkeypatch, tmp_path, changed)

    def fake_run(cmd, env, tries=1):
        calls.append(list(cmd))
        if "sync" in cmd:
            return sync_rc
        return 1 if len(calls) == 1 else 0

    monkeypatch.setattr(collect, "_run", fake_run)
    calls.clear()
    return calls


def test_consumed_ledgers_synced_then_pulled(monkeypatch, tmp_path):
    calls = _setup2(monkeypatch, tmp_path, ["feedback/consumed/gold_add.jsonl", "feedback/consumed/crop_exclude.jsonl"], 0)
    assert collect._pull(str(tmp_path / "w"), {}, 1) == 0
    kinds = [("sync" if "sync" in c else "pull") for c in calls]
    assert kinds == ["pull", "sync", "pull"]
    assert not any("--force" in c for c in calls)


def test_ledger_sync_fails_no_force(monkeypatch, tmp_path):
    calls = _setup2(monkeypatch, tmp_path, ["feedback/consumed/gold_add.jsonl", "output/glyph_store/instances/v2.jsonl"], 1)
    assert collect._pull(str(tmp_path / "w"), {}, 1) == 1
    assert not any("--force" in c for c in calls)
