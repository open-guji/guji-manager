"""scripts/collect_all.py：定时收单缺省按读票游标只收新票的册（GM4 12-02 提速），COLLECT_FULL=1 回全量。"""
import importlib.util
from pathlib import Path


def _mod():
    f = Path(__file__).resolve().parents[1] / "scripts" / "collect_all.py"
    spec = importlib.util.spec_from_file_location("collect_all_script", f)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_run_collect_flags(monkeypatch):
    m = _mod()
    got = []
    monkeypatch.setattr(m, "sh", lambda cmd, env=None, **k: got.append(cmd) or (0, ""))
    m.run_collect(Path("/w"), "b1", "/bt", {}, [])
    assert "--new-votes-only" in got[-1] and "--fresh" not in got[-1]
    m.run_collect(Path("/w"), "b1", "/bt", {"COLLECT_FULL": "1"}, [])
    assert "--fresh" in got[-1] and "--new-votes-only" not in got[-1]
