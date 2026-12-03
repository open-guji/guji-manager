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
