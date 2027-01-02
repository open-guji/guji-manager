"""scripts/collect_all.py：定时收单缺省按读票游标只收新票的册（GM4 12-02 提速），COLLECT_FULL=1 回全量。"""
import importlib.util
import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _restore_git_env():
    """collect_all.main() 用 os.environ.setdefault 补 GIT_AUTHOR_NAME 等，漏到同一 xdist worker 后面的测试里
    （test_text_change_audit 的提交作者变成 guji-collect-all，被归「收单」，KeyError 其它手工——CI 偶红的根因）：每个测试后还原。"""
    keys = ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL")
    before = {k: os.environ.get(k) for k in keys}
    yield
    for k, v in before.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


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


def test_ledger_lines():
    num = lambda r, k: int(r.get(k) or 0)
    led = [{"册": "004", "收件箱票": "50", "有效票": "5", "旧单挡下": "1", "票早于人裁": "2", "写人裁": "0", "已一致": "5", "写book-text": "0"},
           {"册": "006", "收件箱票": "0"},
           {"册": "027", "收件箱票": "3", "票早于人裁": "2"}]
    out = _mod().ledger_lines(led, num)
    assert out[0].startswith("  票账")
    assert any("册 004" in l and "收件箱票 50" in l and "让位 2" in l for l in out)
    assert not any("册 006" in l for l in out)             # 全 0 的册不列
    assert out[-1] == "  - 合计：收件箱票 53｜旧单挡下 1｜有效票 5｜让位 4｜写人裁 0｜已一致 5｜写book-text 0"
    assert _mod().ledger_lines([], num) == ["  票账：本趟没有册进 collect"]


def test_glyph_shrink_guard_selfheal(monkeypatch, tmp_path):
    """collect 被字形库缩水保护挡下：强拉一次后重跑，重跑成功则整轮不标红（GM4 12-03）。"""
    m = _mod()
    calls = {"run": 0, "pull": []}
    ws = tmp_path / "ws"
    runs = ws / "reports" / "_collect" / "runs"
    runs.mkdir(parents=True)
    monkeypatch.setattr(m, "books_with_votes", lambda ex: {"b1": 3})
    monkeypatch.setattr(m, "ws_index", lambda: {"b1": ("b1", "b1-x")})
    monkeypatch.setattr(m, "ensure_workspace", lambda *a, **k: ws)
    monkeypatch.setattr(m, "sh", lambda cmd, env=None, **k: calls["pull"].append(cmd) or (0, ""))

    def fake_run(ws_, book_id, bt, env, extra):
        calls["run"] += 1
        if calls["run"] == 1:
            return 1, "导出字形库会让账本缩水，已还原、没推"
        (runs / "x.ledger.tsv").write_text("册\t状态\n合计\t\n", encoding="utf-8")
        return 0, ""
    monkeypatch.setattr(m, "run_collect", fake_run)
    monkeypatch.setattr("sys.argv", ["collect_all", "--ws-root", str(tmp_path), "--no-publish"])
    assert m.main() in (None, 0)
    assert calls["run"] == 2
    assert any("--force" in c for c in calls["pull"])






def test_sync_failed_reads_latest_run_json(tmp_path):
    """推库（db sync／书仓 git push）失败在结果 json 里记成 blocked＋why；job 必须能据此标红（01-01 康熙 403 报成功）。"""
    import json
    m = _mod()
    runs = tmp_path / "reports" / "_collect" / "runs"
    runs.mkdir(parents=True)
    assert m.sync_failed(tmp_path) is False
    (runs / "20270101T010101.json").write_text(json.dumps({"03": {"status": "synced"}}), encoding="utf-8")
    assert m.sync_failed(tmp_path) is False
    (runs / "20270101T020202.json").write_text(json.dumps({"04": {"status": "blocked", "why": "guji db sync 四次都失败，原命令再跑｜✗ 推送重试 4 次仍失败：403"}}), encoding="utf-8")
    assert m.sync_failed(tmp_path) is True
    (runs / "20270101T020202" ).mkdir()
    (runs / "20270101T020202" / "04.result.json").write_text("{}", encoding="utf-8")
    assert m.sync_failed(tmp_path) is True
