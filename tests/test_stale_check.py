import json
from guji_manager.ops import stale_check as SC


def _w(p, rows):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def test_stale_check_keys_by_book_vol_u(tmp_path):
    root = tmp_path
    S = root / "output/glyph_store"
    _w(S / "instances/a.jsonl", [{"instance_id": "v2:03:1:1:1", "label": "甲"}, {"instance_id": "v2:03:1:1:2", "label": "乙"}])
    _w(S / "exemplars.jsonl", [{"instance_id": "v2:03:1:1:1"}, {"instance_id": "v2:03:1:1:2"}])
    _w(S / "admissions.jsonl", [{"instance_id": "v2:03:1:1:1", "provenance": "human", "evidence": "{}"},
                                {"instance_id": "v2:03:1:1:2", "provenance": "human", "evidence": "{}"}])
    _w(root / "feedback/uid/03.jsonl", [{"kind": "uid_ledger", "page": 1, "ts": "t", "map": {"03:1:1:1": 7, "03:1:1:2": 8}}])
    # 003 前导零册名；u=7 的最晚人裁字「丙」≠库标「甲」；另一册的同 u 不影响
    _w(root / "feedback/decisions/003.jsonl", [
        {"id": "e1", "cell_key": "003:1:1:1", "u": 7, "level": "human", "kind": "confirm", "value": "丙", "ts": "2026-12-25T00:00:00Z",
         "submitted_by": "sheldon", "extra": {"_ev": {"p": {"via": "cluster_follow"}}}},
        {"id": "e2", "cell_key": "09:1:1:1", "u": 7, "level": "human", "kind": "confirm", "value": "丁", "ts": "2026-12-25T00:00:00Z", "submitted_by": "sheldon"}])
    out = tmp_path / "o.tsv"
    c = SC.run("ws", str(root), str(out), looks={"v2:03:1:1:1": "甲"})
    assert c.get("决定格无刻例（未覆盖）") == 1          # 09 册的 u=7 不会错配到 03 册刻例
    rows = out.read_text(encoding="utf-8").splitlines()
    assert len(rows) == 2 and "整簇带出" in rows[1] and "库标＝图，人裁进金标待更正" in rows[1]
