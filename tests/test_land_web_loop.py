import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import land_web_loop as L  # noqa: E402


def test_skip_vols_parse():
    assert L.skip_vols("995ejelvk0:060;96mid1ogzk:38,28") == {"995ejelvk0": ["060"], "96mid1ogzk": ["38", "28"]}
    assert L.skip_vols("") == {}


def test_gate_windows(monkeypatch):
    t = dt.datetime(2026, 12, 5, 20, 47, tzinfo=dt.timezone.utc)
    assert L.gate("96mid1ogzk", t)                       # ZM 写库窗口
    assert L.gate("995ejelvk0", t.replace(minute=50))    # QTW 窗口
    assert L.gate("988g3f0wsu", t) == ""                 # 史記不设窗
    monkeypatch.setattr(L.vol_gate, "fetch_lock", lambda book="96mid1ogzk": ("状态：已解锁", ""))
    assert L.gate("96mid1ogzk", t.replace(minute=30)) == ""
    monkeypatch.setattr(L.vol_gate, "fetch_lock", lambda book="96mid1ogzk": (None, "x"))
    assert L.gate("96mid1ogzk", t.replace(minute=30))


def test_gate_qtw_lock(monkeypatch):
    t = dt.datetime(2026, 12, 6, 3, 20, tzinfo=dt.timezone.utc)
    seen = []
    monkeypatch.setattr(L.vol_gate, "fetch_lock", lambda book="96mid1ogzk": (seen.append(book), ("状态：锁定", ""))[1])
    assert L.gate("995ejelvk0", t)
    assert seen == ["995ejelvk0"]
