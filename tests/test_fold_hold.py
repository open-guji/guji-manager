import json

from guji_manager import fold_hold as F


def _hold(tmp_path, rows):
    d = tmp_path / "config"
    d.mkdir()
    (d / F.HOLD_FILE).write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return tmp_path


def test_load_and_blocks(tmp_path):
    h = F.load(_hold(tmp_path, [{"cell_key": "1:14:9:16b", "before": "2026-12-17T00:45:38Z"}, {"note": "x"}, {"cell_key": "2:1:1:1"}]))
    assert h == {"1:14:9:16b": "2026-12-17T00:45:38Z", "2:1:1:1": ""}
    key = F.cell_key("001", "14:9:16b")
    assert key == "1:14:9:16b"
    assert F.blocks(h, key, 1795917505699)                  # 11-29 点的旧票（毫秒）→ 挡
    assert not F.blocks(h, key, "2026-12-17T01:00:00Z")      # 名单之后的新票放行
    assert F.blocks(h, "2:1:1:1", "2030-01-01T00:00:00Z")     # 没写 before 一律挡
    assert not F.blocks(h, "9:9:9:9", 1)                    # 不在名单
    assert F.blocks(h, key, None)                            # 时间读不出按挡


def test_no_file_means_no_block(tmp_path):
    assert F.load(tmp_path) == {}
    assert not F.blocks(F.load(tmp_path), "1:1:1:1", 1)


def test_vote_iso_forms():
    assert F.vote_iso(1795917505699) == "2026-11-29T01:58:25"
    assert F.vote_iso(1795917505) == "2026-11-29T01:58:25"
    assert F.vote_iso("2026-11-29T01:58:25Z") == "2026-11-29T01:58:25"
