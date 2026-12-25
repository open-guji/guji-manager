"""land-web 读 AI 事件载荷：_ev.p 被库裁成 v／shape／level／by／channel／note 时，extra 顶层的 ctx／machine／cand 并进来（12-25 KX），同名键以 _ev.p 为准。"""
import json
import sqlite3

SQL = "json_patch(json_remove(extra, '$._ev'), COALESCE(json_extract(extra, '$._ev.p'), '{}'))"


def _pj(extra):
    c = sqlite3.connect(":memory:")
    return json.loads(c.execute(f"SELECT {SQL} FROM (SELECT ? AS extra)", [json.dumps(extra)]).fetchone()[0])


def test_top_level_evidence_merged_and_p_wins():
    pj = _pj({"ctx": {"L": "甲乙丙丁", "R": "戊己庚辛"}, "machine": "去", "cand": "去法", "basis_class": "机器首选同字",
              "_ev": {"p": {"shape": "去", "level": "ai", "note": "n", "basis_class": "文意"}}})
    assert pj["ctx"]["L"] == "甲乙丙丁" and pj["machine"] == "去" and pj["cand"] == "去法"
    assert pj["shape"] == "去" and pj["basis_class"] == "文意"


def test_no_ev_p():
    assert _pj({"ctx": {"L": "a"}, "_ev": {}}) == {"ctx": {"L": "a"}}


def test_land_web_uses_merge():
    import guji_manager.land_web as lw
    from pathlib import Path
    assert "json_patch(json_remove(extra, '$._ev')" in Path(lw.__file__).read_text(encoding="utf-8")
