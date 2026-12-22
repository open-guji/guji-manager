"""评测陈旧只认 CV0 的判定（metrics jsonl 的 _STALE 行）；读不到＝未知，不当新鲜。"""
import json

from guji_manager.bench import stale_feed as SF


def _w(root, name, rows):
    d = root / "domain" / "CV" / "CV0" / "metrics"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_family_and_load(tmp_path):
    assert [SF.family_of(b) for b in ("cut-gate", "decide-gate", "layout", "read-3a-page", "near-form-admit")] == \
        ["CUT", "DEC", "LAY", "READ", None]
    _w(tmp_path, "2026-12-21.jsonl", [{"ts": "a", "tag": "BOOK.b1.ALL.BENCH.CUT_STALE", "value": 2}])
    _w(tmp_path, "2026-12-22.jsonl", [
        {"ts": "2026-12-22T08:00:00Z", "tag": "BOOK.b1.ALL.BENCH.CUT_STALE", "value": 0},
        {"ts": "2026-12-22T08:00:00Z", "tag": "BOOK.b1.ALL.BENCH.DEC_STALE", "value": None, "detail": {"nobase": True}},
        {"ts": "2026-12-22T08:00:00Z", "tag": "BOOK.b1.ALL.BENCH.CUT_AGE_D", "value": 3}])
    f = SF.load(tmp_path)
    assert SF.stale_of(f, "b1", "cut-gate") == 0                # 取最新一天的文件
    assert SF.stale_of(f, "b1", "decide") is None and f[("b1", "DEC")]["nobase"]      # 无基线＝未知
    assert SF.stale_of(f, "b2", "cut-gate") is None             # 没这一行＝未知
    assert SF.stale_of(f, "b1", "near-form-admit") is None      # 族不在判定里


def test_unreadable_is_unknown(tmp_path):
    assert SF.load(tmp_path) is None and SF.stale_of(None, "b1", "cut-gate") is None
