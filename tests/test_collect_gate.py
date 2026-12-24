import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import collect_gate as G  # noqa: E402

NOW = dt.datetime(2026, 12, 7, 10, 0, tzinfo=dt.timezone.utc)


def st(seq, pending=(), hours_ago=1.0):
    return {"cursor": {"seq": seq, "pending": list(pending)}, "full": (NOW - dt.timedelta(hours=hours_ago)).isoformat()}


def test_skip_when_no_new_votes():
    assert G.decide(st(100), 100, NOW, 6)
    assert G.decide(st(100), 90, NOW, 6)


def test_run_when_new_votes_pending_stale_or_unknown():
    assert G.decide(st(100), 101, NOW, 6) == ""          # 有新票
    assert G.decide(st(100, ["03"]), 100, NOW, 6) == ""  # 有欠收的册
    assert G.decide(st(100, hours_ago=7), 100, NOW, 6) == ""   # 到整跑间隔
    assert G.decide(None, 100, NOW, 6) == ""             # 没有闸状态（首轮／缓存丢了）
    assert G.decide(st(100), None, NOW, 6) == ""         # 读不到票号
    assert G.decide({"cursor": {"seq": "x"}, "full": NOW.isoformat()}, 1, NOW, 6) == ""


def test_mark_and_check_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("COLLECT_GATE_DIR", str(tmp_path / "gate"))
    cur = tmp_path / "ws" / "sjws" / "reports" / "_collect" / "inbox_cursor"
    cur.mkdir(parents=True)
    (cur / "988g3f0wsu.json").write_text(json.dumps({"seq": 5, "pending": []}), encoding="utf-8")
    G.cmd_mark("988g3f0wsu", tmp_path / "ws")
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setattr(G, "max_seq", lambda book: 5)
    G.cmd_check("988g3f0wsu")
    monkeypatch.setattr(G, "max_seq", lambda book: 6)
    G.cmd_check("988g3f0wsu")
    assert out.read_text().splitlines() == ["skip=true", "skip=false"]


def test_stale_alarm():
    assert G.stale(st(100, hours_ago=6), 105, NOW, 4)          # 有新票、6 小时没跑通：告警
    assert G.stale(st(100, pending=["03"], hours_ago=5), 100, NOW, 4)   # 有欠收的册
    assert not G.stale(st(100, hours_ago=6), 100, NOW, 4)      # 没票等着：不告警
    assert not G.stale(st(100, hours_ago=1), 105, NOW, 4)      # 刚跑过
    assert not G.stale(None, 105, NOW, 4) and not G.stale(st(100, hours_ago=9), None, NOW, 4)
