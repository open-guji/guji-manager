import datetime as dt
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("land_web_loop", Path(__file__).resolve().parents[1] / "scripts" / "land_web_loop.py")
loop = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loop)


def test_console_round(monkeypatch):
    calls = []
    monkeypatch.setattr(loop, "gate", lambda b: "锁着" if b == "locked" else "")
    monkeypatch.setattr(loop, "console_ids", lambda b, days, now: [f"w_{i}" for i in range(70)] if b == "a" else [])
    monkeypatch.setattr(loop, "one", lambda b, skips, t, allow, event_ids=None: calls.append((b, len(event_ids))) or {"rc": 0})
    now = dt.datetime(2026, 12, 29, tzinfo=dt.timezone.utc)
    state: dict = {}
    monkeypatch.delenv("LAND_WEB_CONSOLE", raising=False)
    assert loop.console_round(["a"], state, {}, {}, 9, now) == [] and not calls          # 缺省关
    monkeypatch.setenv("LAND_WEB_CONSOLE", "1")
    monkeypatch.setenv("LAND_WEB_CONSOLE_BOOKS", "a,b,locked")
    loop.console_round(["a"], state, {"b": ["*"]}, {}, 9, now)
    assert calls == [("a", 60), ("a", 10)]
    assert set(state["_console"]) == {"a"}                                                # 整本暂停、锁着的不记，下轮再看
    calls.clear()
    loop.console_round(["a"], state, {}, {}, 9, now + dt.timedelta(minutes=10))
    assert not [c for c in calls if c[0] == "a"]                                          # 一小时内不重查
