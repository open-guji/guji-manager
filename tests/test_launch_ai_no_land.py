"""首发 blank_unbacked_ai 也照 AI不落格.tsv 出 □（GM2 12-27，汉书 20 册 207 格重判前先挡）。人裁照落。"""
import json
from pathlib import Path

from guji_manager import ai_hold as H
from guji_manager.launch import v01


def _prod(tmp_path, book="06"):
    d = tmp_path / "prod" / book / "char_decide"
    d.mkdir(parents=True)
    chars = [{"id": f"{book}:1:1:{i}", "char": c, "admit": True} for i, c in enumerate("甲乙丙丁", 1)]
    (d / "p1.json").write_text(json.dumps({"char_decide": {"columns": [{"chars": chars}]}}, ensure_ascii=False), encoding="utf-8")
    return tmp_path / "prod"


def _run(tmp_path, monkeypatch, hold_lines, human_us=()):
    f = tmp_path / "hold.tsv"
    f.write_text("\n".join(hold_lines) + "\n", encoding="utf-8")
    monkeypatch.setattr(H, "_N", f)
    prod = _prod(tmp_path)
    umap = {"1:1:1": 101, "1:1:2": 102, "1:1:3": 103, "1:1:4": 104}
    hum = [{"u": u, "kind": "confirm", "value": "x", "level": "human"} for u in human_us]
    r = v01.blank_unbacked_ai(prod, "06", "WS1", tmp_path / "out", rows_ai=[], rows_human=hum, umap=umap)
    cs = json.loads((prod / "06/char_decide/p1.json").read_text(encoding="utf-8"))["char_decide"]["columns"][0]["chars"]
    return r, {c["id"].split(":", 1)[1]: c for c in cs}


def test_by_cell_and_by_u_blanked(tmp_path, monkeypatch):
    r, c = _run(tmp_path, monkeypatch, ["WS1\t06\t1:1:1\t重判\t101", "WS1\t6\t-\t重判\t103"])
    assert r["ai_no_land"] == 2
    assert c["1:1:1"]["admit"] is False and c["1:1:1"]["pending_reason"] == "ai_no_land"
    assert c["1:1:3"]["admit"] is False
    assert c["1:1:2"]["admit"] is True and c["1:1:4"]["admit"] is True


def test_human_ruled_not_blanked(tmp_path, monkeypatch):
    r, c = _run(tmp_path, monkeypatch, ["WS1\t06\t1:1:1\t重判\t101"], human_us=[101])
    assert r["ai_no_land"] == 0 and c["1:1:1"]["admit"] is True


def test_other_vol_other_ws_untouched(tmp_path, monkeypatch):
    r, c = _run(tmp_path, monkeypatch, ["WS1\t07\t1:1:1\t别册", "WS2\t06\t1:1:2\t别书"])
    assert r["ai_no_land"] == 0 and all(x["admit"] for x in c.values())


def test_vol_padding_normalized(tmp_path, monkeypatch):
    """AI不落格.tsv 的册号有补零有不补零（6／06／006）：都认成第 06 册。"""
    r, c = _run(tmp_path, monkeypatch, ["WS1\t6\t1:1:1\t不补零\t101", "WS1\t006\t1:1:2\t补三位\t102", "WS1\t06\t1:1:3\t补两位\t103"])
    assert r["ai_no_land"] == 3 and all(c[k]["admit"] is False for k in ("1:1:1", "1:1:2", "1:1:3")) and c["1:1:4"]["admit"] is True


def test_first_launch_blocked_when_rows_lack_u(tmp_path, monkeypatch):
    """首发：名单里本册还有没填 u 的行 → 拦下点名（GM4 12-28）；别册别书的缺 u 行不挡。"""
    import pytest
    with pytest.raises(SystemExit) as e:
        _run(tmp_path, monkeypatch, ["WS1\t06\t1:1:1\t重判"])
    assert "1:1:1" in str(e.value) and "u=101" in str(e.value)
    (tmp_path / "b").mkdir()
    r, c = _run(tmp_path / "b", monkeypatch, ["WS1\t07\t1:1:1\t别册缺u", "WS2\t06\t1:1:2\t别书缺u"])
    assert r["ai_no_land"] == 0


def test_first_launch_blocked_when_u_or_key_disagree_with_pack(tmp_path, monkeypatch):
    import pytest
    # u 不在包里
    with pytest.raises(SystemExit) as e:
        _run(tmp_path, monkeypatch, ["WS1\t06\t1:1:1\t原因\t999"])
    assert "999" in str(e.value)
    # 格号在包里但 u 是别的
    (tmp_path / "b").mkdir()
    with pytest.raises(SystemExit) as e:
        _run(tmp_path / "b", monkeypatch, ["WS1\t06\t1:1:1\t原因\t102"])
    assert "101" in str(e.value)
    # 格号写成不在包里的（u 在）
    (tmp_path / "c").mkdir()
    with pytest.raises(SystemExit):
        _run(tmp_path / "c", monkeypatch, ["WS1\t06\t9:9:9\t原因\t101"])
    # 只按 u 的 - 行、u 在包里：放行
    (tmp_path / "d").mkdir()
    r, c = _run(tmp_path / "d", monkeypatch, ["WS1\t06\t-\t原因\t101"])
    assert r["ai_no_land"] == 1
